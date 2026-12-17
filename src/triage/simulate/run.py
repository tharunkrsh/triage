"""The simulate workflow: `plan` a run offline, then `execute` it against an API client.

`plan` makes no network calls; it validates the inputs and prices the run. `execute` takes
the client as an argument, so the real Anthropic SDK and the offline test fake are
interchangeable. Neither prints: the CLI decides what the user sees.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from triage.ingest.base import IngestIssue
from triage.ingest.replay import load_replays
from triage.pricing import PricingTable, UnknownModelError
from triage.simulate.batch import check_unique_task_ids, resolve_targets, run_replay
from triage.simulate.estimate import estimate_cost
from triage.simulate.eval_judge import run_judge
from triage.simulate.insights import feature_insights
from triage.simulate.models import (
    MIXED_MODELS,
    CandidateOutcome,
    CandidateSummary,
    CostEstimate,
    ReplayTask,
    SimulationResult,
)
from triage.simulate.summarize import summarize_simulation

# (kind, batch_id), with kind "replay" or "judge"; called as soon as a batch is submitted.
OnSubmit = Callable[[str, str], None]

# `plan(judge_model=AUTO_JUDGE)` grades with the first of these that isn't being tested,
# so the grader never scores its own answers.
AUTO_JUDGE = "auto"
JUDGE_PREFERENCE = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5")


class PlanError(ValueError):
    """A run that cannot be planned. `issues` are the replay-file warnings found first."""

    def __init__(self, message: str, issues: Sequence[IngestIssue] = ()) -> None:
        super().__init__(message)
        self.issues = list(issues)


class ReplayError(RuntimeError):
    """The replay batch failed (SDK, auth or network); nothing was summarised."""


class SimulationPlan(BaseModel):
    """Everything a paid run will do, decided and priced before any client exists."""

    model_config = ConfigDict(frozen=True)

    source: str
    tasks: list[ReplayTask]  # after --sample, in file order
    total_tasks: int  # before --sample
    targets: list[str]  # canonical model IDs
    judge: str | None  # canonical judge model, or None for deterministic checks only
    issues: list[IngestIssue]  # skipped replay-file rows
    cost: CostEstimate  # at the prices this run will pay
    realtime: bool = False  # Messages API at standard price instead of the Batch API
    batch_cost: CostEstimate | None = None  # realtime only: the same run on the Batch API


class SimulationRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    outcomes: list[CandidateOutcome]
    result: SimulationResult
    judge_error: str | None = None  # set when the judge failed; the replay results stand


def _select_tasks(
    tasks: Sequence[ReplayTask], source: str, *, sample: int | None, seed: int
) -> list[ReplayTask]:
    """Validate the loaded tasks and apply `--sample`, keeping file order."""
    if not tasks:
        raise ValueError(f"no replayable tasks in {source}")
    check_unique_task_ids(tasks)
    if sample is None or sample >= len(tasks):
        return list(tasks)
    # Seeded, so a dry run prices exactly the tasks the paid run will submit.
    chosen = sorted(random.Random(seed).sample(range(len(tasks)), sample))
    return [tasks[i] for i in chosen]


def _logged_models(
    tasks: Sequence[ReplayTask], pricing: PricingTable
) -> dict[tuple[str | None, str | None], str]:
    """The production model of each (feature, prompt_version) slice, or "mixed"."""
    seen: dict[tuple[str | None, str | None], set[str]] = {}
    for task in tasks:
        try:
            model = pricing.resolve(task.baseline_model)  # aliases count as one model
        except UnknownModelError:
            model = task.baseline_model  # unpriced, but still what production ran
        seen.setdefault((task.feature, task.prompt_version), set()).add(model)
    return {key: min(names) if len(names) == 1 else MIXED_MODELS for key, names in seen.items()}


def _baseline_costs(
    tasks: Sequence[ReplayTask], pricing: PricingTable
) -> tuple[dict[tuple[str | None, str | None], Decimal], Decimal | None]:
    """Mean logged cost per task at standard rates: per slice, and over every task.

    Tasks without `baseline_usage`, or on an unpriced model, are left out of the means.
    """
    costs: dict[tuple[str | None, str | None], list[Decimal]] = {}
    for task in tasks:
        if task.baseline_usage is None:
            continue
        try:
            usage = task.baseline_usage.model_copy(update={"is_batch": False})
            cost = pricing.cost(usage).total
        except UnknownModelError:
            continue
        costs.setdefault((task.feature, task.prompt_version), []).append(cost)
    every = [cost for group in costs.values() for cost in group]
    overall = sum(every, Decimal(0)) / len(every) if every else None
    return {key: sum(group, Decimal(0)) / len(group) for key, group in costs.items()}, overall


def _judge(requested: str | None, targets: Sequence[str], pricing: PricingTable) -> str | None:
    """The grader: never one of the tested models, so it can't favour its own answers."""
    if requested is None:
        return None
    if requested == AUTO_JUDGE:
        free = [m for m in JUDGE_PREFERENCE if pricing.resolve(m) not in targets]
        if not free:
            raise ValueError("every default grader is being tested; pass --judge-model")
        return pricing.resolve(free[0])
    judge = pricing.resolve(requested)
    if judge in targets:
        raise ValueError(
            f"the grader {judge} is also being tested and would grade its own answers; "
            "pick a different --judge-model"
        )
    return judge


def plan(
    path: str,
    targets: Sequence[str],
    *,
    judge_model: str | None,
    sample: int | None,
    seed: int,
    pricing: PricingTable,
    realtime: bool = False,
) -> SimulationPlan:
    """Resolve the models, load and sample the replay file, and estimate the spend.

    Models are checked before the file is read. Raises `PlanError` for any input problem.
    """
    issues: list[IngestIssue] = []
    try:
        resolved = resolve_targets(targets, pricing)
        judge = _judge(judge_model, resolved, pricing)
        replays = load_replays(path)
        issues = list(replays.issues)
        tasks = _select_tasks(replays.tasks, replays.source, sample=sample, seed=seed)
        cost = estimate_cost(tasks, resolved, pricing, judge_model=judge, realtime=realtime)
        batch_cost = (
            estimate_cost(tasks, resolved, pricing, judge_model=judge) if realtime else None
        )
    except (OSError, UnknownModelError, ValueError) as exc:
        raise PlanError(str(exc), issues) from exc
    return SimulationPlan(
        source=replays.source,
        tasks=tasks,
        total_tasks=len(replays.tasks),
        targets=resolved,
        judge=judge,
        issues=issues,
        cost=cost,
        realtime=realtime,
        batch_cost=batch_cost,
    )


def execute(
    plan: SimulationPlan,
    client: object,
    pricing: PricingTable,
    *,
    on_submit: OnSubmit | None = None,
) -> SimulationRun:
    """Replay, judge and summarise. Paid: every call goes through `client`.

    A replay failure raises `ReplayError`. A judge failure does not: the replay results are already
    paid for, so they are summarised without verdicts and `judge_error` says why.
    """

    def announcer(kind: str) -> Callable[[str], None] | None:
        return None if on_submit is None else lambda batch_id: on_submit(kind, batch_id)

    try:
        outcomes = run_replay(
            client,
            plan.tasks,
            plan.targets,
            pricing,
            on_submit=announcer("replay"),
            realtime=plan.realtime,
        )
    except Exception as exc:  # SDK, auth and network errors all end the run the same way
        raise ReplayError(str(exc)) from exc
    judge_cost, judge_error = Decimal(0), None
    if plan.judge is not None:
        try:
            judged = run_judge(
                client,
                plan.tasks,
                outcomes,
                plan.judge,
                pricing,
                on_submit=announcer("judge"),
                realtime=plan.realtime,
            )
            outcomes, judge_cost = judged.outcomes, judged.cost
        except Exception as exc:  # SDK, auth and network errors alike
            judge_error = f"judge failed, reports have no verdicts: {exc}"

    baselines, baseline_overall = _baseline_costs(plan.tasks, pricing)
    result = summarize_simulation(
        outcomes,
        targets=plan.targets,
        logged_models=_logged_models(plan.tasks, pricing),
        baseline_costs=baselines,
        baseline_overall=baseline_overall,
        judge_model=plan.judge,
        judge_cost=judge_cost,
        source=plan.source,
    )
    result = result.model_copy(
        update={
            "insights": feature_insights(plan.tasks, outcomes, pricing),
            "realtime": plan.realtime,
        }
    )
    return SimulationRun(outcomes=outcomes, result=result, judge_error=judge_error)


def below_pass_rate(result: SimulationResult, minimum: float) -> list[CandidateSummary]:
    """Targets whose 95% Wilson lower bound falls short of `minimum`."""
    return [row for row in result.overall if minimum > row.pass_rate.low]
