"""What the simulate report shows, worked out once: savings, verdicts, charts, failure groups.

The templates only lay this out. Costs are per 1,000 requests at standard API rates, so they
read as money rather than fractions of a cent. A downgrade is "safe" when the low end of its
95% range reaches the quality bar.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from triage.report.format import model_name
from triage.report.simulate_charts import Point, SliceChart, build_chart
from triage.simulate.models import CandidateOutcome, CandidateSummary, SimulationResult

DEFAULT_BAR = 0.9  # without --min-pass-rate: 90% of requests, at the low end of the range
PER = 1000  # requests per quoted cost
_MAX_EXCERPT = 300

Verdict = Literal["holds", "below", "unrated", "current"]


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tested(_View):
    """One model replayed on one feature (or on everything, for the overall rows)."""

    summary: CandidateSummary
    cost: Decimal  # per 1,000 requests on this model
    current_cost: Decimal | None  # per 1,000 requests on the production model
    saving_share: float | None  # fraction cheaper than the production model
    saving: Decimal | None  # dollars saved per 1,000 requests
    verdict: Verdict


class FeatureView(_View):
    feature: str
    prompt_version: str | None
    current: str | None  # production model id, MIXED_MODELS or None
    current_cost: Decimal | None
    tested: list[Tested]
    chart: SliceChart | None


class FailureGroup(_View):
    model: str
    feature: str
    reason: str
    excerpt: str
    task_ids: list[str]


class Headline(_View):
    features: int
    safe_features: int
    biggest: tuple[FeatureView, Tested] | None  # largest safe saving in dollars
    best_value: str | None  # cheapest model on the frontier, over every feature
    requests: int  # distinct replayed requests


class SimulationView(_View):
    bar: float
    headline: Headline
    features: list[FeatureView]
    overall: list[Tested]
    failures: list[FailureGroup]
    failure_count: int
    any_errored: bool


def _verdict(row: CandidateSummary, current: str | None, bar: float) -> Verdict:
    if current is not None and row.model == current:
        return "current"
    if not row.n:
        return "unrated"
    return "holds" if row.pass_rate.low >= bar else "below"


def _tested(row: CandidateSummary, current: str | None, bar: float) -> Tested:
    cost = row.projected_cost_per_task * PER
    base = None if row.baseline_cost_per_task is None else row.baseline_cost_per_task * PER
    verdict = _verdict(row, current, bar)
    compare = base is not None and base > 0 and verdict != "current"
    return Tested(
        summary=row,
        cost=cost,
        current_cost=base,
        saving_share=float(1 - cost / base) if compare and base else None,
        saving=base - cost if compare and base is not None else None,
        verdict=verdict,
    )


def _chart(tested: Sequence[Tested], current: str | None, base: Decimal | None, bar: float):
    points = [
        Point(
            model=t.summary.model,
            text=model_name(t.summary.model),
            verdict=t.verdict,
            cost=t.cost,
            rate=t.summary.pass_rate.p_hat or 0.0,
            low=t.summary.pass_rate.low,
            high=t.summary.pass_rate.high,
            n=t.summary.n,
        )
        for t in tested
        if t.summary.n and t.verdict != "current"
    ]
    if not points:
        return None
    return build_chart(
        points, current_cost=base, current_text=f"Now: {model_name(current)}", bar=bar
    )


def _features(result: SimulationResult, bar: float) -> list[FeatureView]:
    groups: dict[tuple[str | None, str | None], list[CandidateSummary]] = {}
    for row in result.summaries:
        groups.setdefault((row.feature, row.prompt_version), []).append(row)
    views = []
    for (feature, version), rows in groups.items():
        current = rows[0].logged_model
        tested = [_tested(row, current, bar) for row in rows]
        base = tested[0].current_cost
        views.append(
            FeatureView(
                feature=feature or "(no feature)",
                prompt_version=version,
                current=current,
                current_cost=base,
                tested=tested,
                chart=_chart(tested, current, base, bar),
            )
        )
    return views


def _failures(outcomes: Sequence[CandidateOutcome]) -> tuple[list[FailureGroup], int]:
    """Identical failures (same model, feature and reason) collapse into one row."""
    groups: dict[tuple[str, str, str], tuple[str, list[str]]] = {}
    count = 0
    for o in outcomes:
        if o.status == "succeeded" and o.passed is not False:
            continue
        count += 1
        reason, excerpt = _failure_text(o)
        key = (o.model, o.feature or "(no feature)", reason)
        groups.setdefault(key, (excerpt, []))[1].append(o.task_id)
    rows = [
        FailureGroup(model=m, feature=f, reason=r, excerpt=e, task_ids=ids)
        for (m, f, r), (e, ids) in groups.items()
    ]
    rows.sort(key=lambda g: (-len(g.task_ids), g.feature, g.model))
    return rows, count


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_EXCERPT else text[:_MAX_EXCERPT] + "…"


def _failure_text(outcome: CandidateOutcome) -> tuple[str, str]:
    """A plain reason, and what the model answered."""
    if outcome.status != "succeeded":
        return f"The request {outcome.status} (no answer to grade)", ""
    reasons = []
    if outcome.det is not None:
        reasons += [_check_text(c.name, c.detail) for c in outcome.det.checks if not c.passed]
    if outcome.judge is not None and not outcome.judge.passed:
        reasons.append(f"Grader scored it {outcome.judge.score}/5: {outcome.judge.rationale}")
    excerpt = ""
    if (response := outcome.response) is not None:
        calls = " ".join(f"{c.name}({c.input})" for c in response.tool_calls)
        excerpt = f"{response.text} {calls}".strip()
    return _clip("; ".join(dict.fromkeys(reasons))), _clip(excerpt)


_CHECKS = {
    "json_parse": "Answer was not valid JSON",
    "json_schema": "JSON did not match the expected fields",
    "tool_call": "Did not call the expected tool",
}


def _check_text(name: str, detail: str | None) -> str:
    if name == "json_schema" and detail and detail.startswith("skipped"):
        return _CHECKS["json_parse"]
    return _CHECKS.get(name, f"{name}: {detail or 'failed'}")


def _headline(result: SimulationResult, features: Sequence[FeatureView]) -> Headline:
    safe = [(f, t) for f in features for t in f.tested if t.verdict == "holds"]
    with_saving = [(f, t) for f, t in safe if t.saving is not None and t.saving > 0]
    frontier = [s for s in result.overall if s.on_frontier]
    best = min(frontier, key=lambda s: s.projected_cost_per_task, default=None)
    return Headline(
        features=len(features),
        safe_features=len({(f.feature, f.prompt_version) for f, _ in safe}),
        biggest=max(with_saving, key=lambda ft: ft[1].saving or 0, default=None),
        best_value=None if best is None else best.model,
        requests=max((s.n + s.errored for s in result.overall), default=0),
    )


def build_view(
    result: SimulationResult, outcomes: Sequence[CandidateOutcome], bar: float | None = None
) -> SimulationView:
    level = DEFAULT_BAR if bar is None else bar
    features = _features(result, level)
    failures, count = _failures(outcomes)
    rows = [*result.summaries, *result.overall]
    return SimulationView(
        bar=level,
        headline=_headline(result, features),
        features=features,
        overall=[_tested(row, None, level) for row in result.overall],
        failures=failures,
        failure_count=count,
        any_errored=any(row.errored for row in rows),
    )
