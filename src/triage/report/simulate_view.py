"""What the simulate report shows, worked out once: savings, verdicts, charts, failure groups.

The templates only lay this out. Costs are per 1,000 requests at standard API rates, so they
read as money rather than fractions of a cent. A switch is "safe" when the low end of its
95% likely range reaches the quality bar.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict

from triage.report.format import model_name
from triage.report.simulate_charts import Point, SliceChart, build_chart
from triage.report.simulate_failures import FailureGroup, group_failures
from triage.simulate.models import (
    CandidateOutcome,
    CandidateSummary,
    ReplayTask,
    SimulationResult,
)

DEFAULT_BAR = 0.9  # without --min-pass-rate: 90% of requests, at the low end of the range
PER = 1000  # requests per quoted cost
FEATURE_CARDS = 6  # charted features; the rest fold away so 50 features stay readable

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
    tested: list[Tested]  # biggest saving first
    chart: SliceChart | None

    @property
    def best_saving(self) -> Decimal:
        return max((t.saving for t in self.tested if t.saving is not None), default=Decimal(0))


class Pick(_View):
    """A headline switch: which feature, from what, to what, and how much it saves."""

    feature: FeatureView
    tested: Tested


class ResultRow(_View):
    feature: FeatureView
    tested: Tested


class Headline(_View):
    features: int
    safe_features: int
    biggest_safe: Pick | None  # largest dollar saving that passed the bar
    biggest_any: Pick | None  # largest dollar saving overall, when it isn't proven safe
    typical_safe_share: float | None  # median of each feature's best safe saving
    requests: int  # distinct replayed requests


class SimulationView(_View):
    bar: float
    headline: Headline
    features: list[FeatureView]  # biggest saving first
    rows: list[ResultRow]  # every tested switch, biggest dollar saving first
    overall: list[Tested]
    failures: list[FailureGroup]
    failure_count: int
    any_errored: bool

    @property
    def cards(self) -> list[FeatureView]:
        return self.features[:FEATURE_CARDS]

    @property
    def more_cards(self) -> list[FeatureView]:
        return self.features[FEATURE_CARDS:]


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


def _by_saving(t: Tested) -> tuple[bool, Decimal]:
    return (t.saving is not None, t.saving if t.saving is not None else Decimal(0))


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
        tested = sorted((_tested(r, current, bar) for r in rows), key=_by_saving, reverse=True)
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
    return sorted(views, key=lambda f: f.best_saving, reverse=True)


def _pick(rows: Sequence[ResultRow]) -> Pick | None:
    with_saving = [r for r in rows if r.tested.saving is not None and r.tested.saving > 0]
    if not with_saving:
        return None
    best = max(with_saving, key=lambda r: r.tested.saving or Decimal(0))
    return Pick(feature=best.feature, tested=best.tested)


def _headline(
    features: Sequence[FeatureView], rows: Sequence[ResultRow], requests: int
) -> Headline:
    safe_rows = [r for r in rows if r.tested.verdict == "holds"]
    biggest_safe, biggest_any = _pick(safe_rows), _pick(rows)
    if biggest_any is not None and biggest_any.tested.verdict == "holds":
        biggest_any = None  # the safe tile already shows it
    best_safe_shares = [
        max(t.saving_share for t in f.tested if t.verdict == "holds" and t.saving_share is not None)
        for f in features
        if any(t.verdict == "holds" and t.saving_share is not None for t in f.tested)
    ]
    return Headline(
        features=len(features),
        safe_features=len({(r.feature.feature, r.feature.prompt_version) for r in safe_rows}),
        biggest_safe=biggest_safe,
        biggest_any=biggest_any,
        typical_safe_share=median(best_safe_shares) if best_safe_shares else None,
        requests=requests,
    )


def build_view(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    bar: float | None = None,
    tasks: Sequence[ReplayTask] = (),
) -> SimulationView:
    level = DEFAULT_BAR if bar is None else bar
    features = _features(result, level)
    rows = sorted(
        (ResultRow(feature=f, tested=t) for f in features for t in f.tested),
        key=lambda r: _by_saving(r.tested),
        reverse=True,
    )
    failures, count = group_failures(outcomes, {t.task_id: t for t in tasks})
    requests = max((s.n + s.errored for s in result.overall), default=0)
    return SimulationView(
        bar=level,
        headline=_headline(features, rows, requests),
        features=features,
        rows=rows,
        overall=[_tested(row, None, level) for row in result.overall],
        failures=failures,
        failure_count=count,
        any_errored=any(row.errored for row in [*result.summaries, *result.overall]),
    )
