"""What the simulate report shows, worked out once: savings, verdicts, charts, failure groups.

The templates only lay this out. Costs are per 1,000 requests at standard API rates, so they
read as money rather than fractions of a cent. A switch passes when its measured pass rate
reaches the quality bar; the 95% likely range is shown beside it. Fewer graded requests than
the minimum is "too few tested", never a pass.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from triage.pricing import PricingTable
from triage.report.format import model_name
from triage.report.simulate_charts import Point, build_chart
from triage.report.simulate_failures import FailureGroup, group_failures
from triage.report.simulate_headline import Headline, headline
from triage.report.simulate_next import NextStep, next_steps
from triage.report.simulate_noise import NoiseFloorView, noise_floor_views
from triage.report.simulate_rows import (
    FeatureView,
    ResultRow,
    Tested,
    _View,
    by_saving,
    make_tested,
    with_traffic,
)
from triage.simulate.models import (
    CandidateOutcome,
    CandidateSummary,
    ReplayTask,
    SimulationResult,
)
from triage.simulate.stats import DEFAULT_MIN_REQUESTS
from triage.simulate.volume import UsageVolume


class _Any:
    """`SimulationView.step` without a feature: any step of the kind matches."""


ANY_FEATURE = _Any()
DEFAULT_BAR = 0.9  # without --min-pass-rate: 90% of requests, at the low end of the range
FEATURE_CARDS = 6  # charted features; the rest fold away so 50 features stay readable


class SimulationView(_View):
    bar: float
    min_requests: int = DEFAULT_MIN_REQUESTS  # graded requests a switch needs to pass
    headline: Headline
    features: list[FeatureView]  # biggest saving first
    rows: list[ResultRow]  # every tested switch, biggest dollar saving first
    overall: list[Tested]
    failures: list[FailureGroup]
    failure_count: int
    any_errored: bool
    untagged: str = "All requests"
    raw: bool = False  # real-dollar savings available (`--usage`)
    next: list[NextStep] = []  # plain-English steps for the top of the report
    noise_floor: list[NoiseFloorView] = []  # `--noise-floor`: each original against itself

    def step(self, kind: str, tag: str | None | _Any = ANY_FEATURE) -> NextStep | None:
        """The first next step of `kind`, for the summary tiles.

        With `tag`, only a step about that raw feature tag (None = untagged requests).
        """
        for s in self.next:
            if s.kind == kind and (isinstance(tag, _Any) or s.tag == tag):
                return s
        return None

    @property
    def cards(self) -> list[FeatureView]:
        return self.features[:FEATURE_CARDS]

    @property
    def more_cards(self) -> list[FeatureView]:
        return self.features[FEATURE_CARDS:]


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


def untagged_label(result: SimulationResult) -> str:
    """What to call requests without a feature tag: everything, or the untagged rest."""
    tagged = any(row.feature for row in result.summaries)
    return "Untagged requests" if tagged else "All requests"


def _features(
    result: SimulationResult, bar: float, volume: UsageVolume | None, min_requests: int
) -> list[FeatureView]:
    untagged = untagged_label(result)
    floors = {(row.feature, row.prompt_version): row for row in result.noise_floor}
    groups: dict[tuple[str | None, str | None], list[CandidateSummary]] = {}
    for row in result.summaries:
        groups.setdefault((row.feature, row.prompt_version), []).append(row)
    views = []
    for (feature, version), rows in groups.items():
        current = rows[0].logged_model
        spend = None if volume is None else volume.feature_spend(feature, current)
        tested = sorted(
            (with_traffic(make_tested(r, current, bar, min_requests), spend) for r in rows),
            key=by_saving,
            reverse=True,
        )
        base = tested[0].current_cost
        views.append(
            FeatureView(
                feature=feature or untagged,
                tag=feature,
                prompt_version=version,
                current=current,
                current_cost=base,
                tested=tested,
                chart=_chart(tested, current, base, bar),
                noise_floor=floors.get((feature, version)),
            )
        )
    return sorted(views, key=lambda f: f.best_saving, reverse=True)


def build_view(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    bar: float | None = None,
    tasks: Sequence[ReplayTask] = (),
    volume: UsageVolume | None = None,
    volumes: Mapping[str, int] | None = None,
    pricing: PricingTable | None = None,
    min_requests: int | None = None,
) -> SimulationView:
    """`pricing` prices the caching and Batch API steps (default: the bundled table).

    `min_requests` is the graded requests a switch needs before it can pass (default 20).

    Noise-floor outcomes never reach the failures or the next steps' failure analysis: they
    are the original model, not a cheaper one.
    """
    pricing = pricing if pricing is not None else PricingTable.load()
    floor = [o for o in outcomes if o.noise_floor]
    outcomes = [o for o in outcomes if not o.noise_floor]
    level = DEFAULT_BAR if bar is None else bar
    minimum = DEFAULT_MIN_REQUESTS if min_requests is None else min_requests
    features = _features(result, level, volume, minimum)
    pairs = [ResultRow(feature=f, tested=t) for f in features for t in f.tested]
    raw = volume is not None and any(r.tested.traffic_saving is not None for r in pairs)
    rows = sorted(pairs, key=lambda r: by_saving(r.tested, raw), reverse=True)
    if raw:  # real dollars outrank per-1,000 figures for the card order too
        features.sort(key=lambda f: max(by_saving(t, raw) for t in f.tested), reverse=True)
    failures, count = group_failures(
        outcomes, {t.task_id: t for t in tasks}, untagged_label(result)
    )
    requests = max((s.n + s.errored for s in result.overall), default=0)
    return SimulationView(
        bar=level,
        min_requests=minimum,
        headline=(top := headline(features, rows, requests, volume, level)),
        features=features,
        rows=rows,
        overall=[make_tested(row, None, level, minimum) for row in result.overall],
        failures=failures,
        failure_count=count,
        any_errored=any(row.errored for row in [*result.summaries, *result.overall]),
        raw=top.raw,
        untagged=untagged_label(result),
        next=next_steps(features, level, outcomes, tasks, volumes, pricing),
        noise_floor=noise_floor_views(features, result.judge_model, floor),
    )
