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
from triage.pricing import PricingTable, UnknownModelError
from triage.simulate.batch import (
    baseline_model,
    check_unique_task_ids,
    resolve_targets,
    run_replay,
)
from triage.simulate.estimate import estimate_cost
from triage.simulate.eval_judge import run_judge
from triage.simulate.models import (
    CandidateOutcome,
    CandidateSummary,
    CostEstimate,
    ReplayTask,
    SimulationResult,
)
from triage.simulate.replay_load import load_replays
from triage.simulate.result import summarise_run
from triage.simulate.stats import DEFAULT_MIN_REQUESTS, too_few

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
    # `--noise-floor`: also replay each task on its original model, graded by the same judge.
    noise_floor: bool = False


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


def _judge(requested: str | None, targets: Sequence[str], pricing: PricingTable) -> str | None:
    """The grader: never one of the tested models, so it can't favour its own answers.

    Only real candidates count here. The noise floor's replay of an original model never
    changes the pick; when the grader is that model, the report says so instead.
    """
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


def _check_baselines(tasks: Sequence[ReplayTask], pricing: PricingTable) -> None:
    """The noise floor replays each original model, so each must be known and priced."""
    unknown = set()
    for task in tasks:
        try:
            baseline_model(task, pricing)
        except UnknownModelError:
            unknown.add(task.baseline_model)
    if unknown:
        raise ValueError(
            "--noise-floor replays each request's original model, but "
            f"{', '.join(sorted(unknown))} has no price in pricing.yaml"
        )


def plan(
    path: str,
    targets: Sequence[str],
    *,
    judge_model: str | None,
    sample: int | None,
    seed: int,
    pricing: PricingTable,
    realtime: bool = False,
    noise_floor: bool = False,
) -> SimulationPlan:
    """Resolve the models, load and sample the replay file, and estimate the spend.

    Models are checked before the file is read. Raises `PlanError` for any input problem.
    `noise_floor` also replays each task on its original model, which must be priced.
    """
    issues: list[IngestIssue] = []
    try:
        resolved = resolve_targets(targets, pricing)
        judge = _judge(judge_model, resolved, pricing)
        replays = load_replays(path)
        issues = list(replays.issues)
        tasks = _select_tasks(replays.tasks, replays.source, sample=sample, seed=seed)
        if noise_floor:
            _check_baselines(tasks, pricing)
        priced = {"judge_model": judge, "noise_floor": noise_floor}
        cost = estimate_cost(tasks, resolved, pricing, realtime=realtime, **priced)
        batch_cost = estimate_cost(tasks, resolved, pricing, **priced) if realtime else None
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
        noise_floor=noise_floor,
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
            noise_floor=plan.noise_floor,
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

    result = summarise_run(
        plan.tasks,
        outcomes,
        targets=plan.targets,
        judge=plan.judge,
        pricing=pricing,
        judge_cost=judge_cost,
        realtime=plan.realtime,
        source=plan.source,
    )
    return SimulationRun(outcomes=outcomes, result=result, judge_error=judge_error)


def below_pass_rate(
    result: SimulationResult, minimum: float, min_requests: int = DEFAULT_MIN_REQUESTS
) -> list[CandidateSummary]:
    """Targets with enough graded requests whose measured pass rate falls short of `minimum`.

    Targets with fewer than `min_requests` graded are left to `too_few_tested`.
    """
    return [
        row
        for row in result.overall
        if not too_few(row.n, min_requests) and minimum > (row.pass_rate.p_hat or 0.0)
    ]


def too_few_tested(
    result: SimulationResult, min_requests: int = DEFAULT_MIN_REQUESTS
) -> list[CandidateSummary]:
    """Targets with fewer than `min_requests` graded requests: not a pass, not a fail."""
    return [row for row in result.overall if too_few(row.n, min_requests)]
