"""Turn replay tasks and their outcomes into a `SimulationResult`, with no API client.

`execute` calls this after paying for the replay and the judge; anything that already has the
outcomes (a re-rendered report, a noise-floor row, a router evaluation) calls it the same way,
so every path derives its numbers from one function.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from triage.pricing import PricingTable, UnknownModelError
from triage.simulate.insights import feature_insights
from triage.simulate.models import MIXED_MODELS, CandidateOutcome, ReplayTask, SimulationResult
from triage.simulate.summarize import summarize_noise_floor, summarize_simulation

Slice = tuple[str | None, str | None]  # (feature, prompt_version)


def logged_models(tasks: Sequence[ReplayTask], pricing: PricingTable) -> dict[Slice, str]:
    """The production model of each (feature, prompt_version) slice, or "mixed"."""
    seen: dict[Slice, set[str]] = {}
    for task in tasks:
        try:
            model = pricing.resolve(task.baseline_model)  # aliases count as one model
        except UnknownModelError:
            model = task.baseline_model  # unpriced, but still what production ran
        seen.setdefault((task.feature, task.prompt_version), set()).add(model)
    return {key: min(names) if len(names) == 1 else MIXED_MODELS for key, names in seen.items()}


def baseline_costs(
    tasks: Sequence[ReplayTask], pricing: PricingTable
) -> tuple[dict[Slice, Decimal], Decimal | None]:
    """Mean logged cost per task at standard rates: per slice, and over every task.

    Tasks without `baseline_usage`, or on an unpriced model, are left out of the means.
    """
    costs: dict[Slice, list[Decimal]] = {}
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


def summarise_run(
    tasks: Sequence[ReplayTask],
    outcomes: Sequence[CandidateOutcome],
    *,
    targets: Sequence[str],
    judge: str | None,
    pricing: PricingTable,
    judge_cost: Decimal = Decimal(0),
    realtime: bool = False,
    source: str | None = None,
) -> SimulationResult:
    """Pass rates, costs against the logged baseline, and per-feature insights for one run.

    Noise-floor outcomes (`noise_floor=True`) are summarised on their own, per feature, and
    never mixed into the candidate rows; only their spend joins the run's total.
    """
    candidates = [o for o in outcomes if not o.noise_floor]
    floor = [o for o in outcomes if o.noise_floor]
    baselines, baseline_overall = baseline_costs(tasks, pricing)
    logged = logged_models(tasks, pricing)
    result = summarize_simulation(
        candidates,
        targets=targets,
        logged_models=logged,
        baseline_costs=baselines,
        baseline_overall=baseline_overall,
        judge_model=judge,
        judge_cost=judge_cost,
        source=source,
        realtime=realtime,
        insights=feature_insights(tasks, candidates, pricing),
    )
    if not floor:
        return result
    return result.model_copy(
        update={
            "noise_floor": summarize_noise_floor(floor, logged),
            "total_sim_cost": result.total_sim_cost + sum((o.sim_cost for o in floor), Decimal(0)),
        }
    )
