"""The simulate report's headline tiles: biggest safe saving, the riskier bigger one, totals.

With `--usage` the picks and totals are real dollars over the usage log's period; without
it they compare savings per 1,000 requests.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from statistics import median

from triage.models import Seen
from triage.report.format import model_name, span
from triage.report.simulate_rows import FeatureView, ResultRow, Tested, _View
from triage.simulate.volume import UsageVolume


class Pick(_View):
    """A headline switch: which feature, from what, to what, and how much it saves."""

    feature: FeatureView
    tested: Tested


class Answer(_View):
    """The report title's one-line answer to "Can a cheaper model do the job?"."""

    passed: bool
    text: str  # "Haiku 5.5 can take over invoice-extraction", after "Yes:" or "No:"
    # No switch passed, but a cheaper one had too few graded requests to judge: "Not yet:".
    too_few: bool = False

    @property
    def word(self) -> str:
        if self.passed:
            return "Yes:"
        return "Not yet:" if self.too_few else "No:"


class Headline(_View):
    answer: Answer | None = None  # None when nothing was graded against a bar
    features: int
    safe_features: int
    biggest_safe: Pick | None  # largest dollar saving that passed the bar
    biggest_any: Pick | None  # largest dollar saving overall, when it didn't pass
    # Median of each feature's best saving among all tested switches, proven safe or not.
    typical_any_share: float | None = None
    typical_safe_share: float | None  # median of each feature's best safe saving
    requests: int  # distinct replayed requests
    raw: bool = False  # True with --usage: picks and totals are real dollars
    total_safe: Decimal | None = None  # every feature's best safe switch, real dollars
    period: str | None = None  # the usage log's time span, e.g. '18–24 Nov 2026'
    # Multiply a saving over `period` by this for an estimated 30-day figure.
    monthly_factor: Decimal | None = None


def _amount(t: Tested, raw: bool) -> Decimal | None:
    return t.traffic_saving if raw else t.saving


def _pick(rows: Sequence[ResultRow], raw: bool) -> Pick | None:
    with_saving = [r for r in rows if (_amount(r.tested, raw) or 0) > 0]
    if not with_saving:
        return None
    best = max(with_saving, key=lambda r: _amount(r.tested, raw) or Decimal(0))
    return Pick(feature=best.feature, tested=best.tested)


def _not_yet(few: Sequence[ResultRow]) -> Answer:
    """No switch passed, but cheaper ones had too few graded requests to say either way."""
    if len(few) == 1:
        t, feature = few[0].tested, few[0].feature.feature
        text = f"{t.label[0].lower()}{t.label[1:]} to judge {model_name(t.summary.model)}"
        return Answer(passed=False, too_few=True, text=f"{text} on {feature}")
    minimum = few[0].tested.min_requests
    return Answer(
        passed=False,
        too_few=True,
        text=f"too few tested to judge {len(few)} switches; each needs {minimum:,} graded requests",
    )


def _answer(rows: Sequence[ResultRow], best: Pick | None, features: int) -> Answer | None:
    graded = [r for r in rows if r.tested.verdict in ("holds", "below")]
    few = [r for r in rows if r.tested.verdict == "too_few" and (r.tested.saving or 0) > 0]
    if not graded and not few:
        return None
    winners = {
        (r.feature.feature, r.feature.prompt_version)
        for r in graded
        if r.tested.verdict == "holds" and (r.tested.saving or 0) > 0
    }
    if best is not None and len(winners) == 1:
        new = model_name(best.tested.summary.model)
        return Answer(passed=True, text=f"{new} can take over {best.feature.feature}")
    if winners:
        return Answer(
            passed=True, text=f"{len(winners)} of {features} features can move to a cheaper model"
        )
    if few:
        return _not_yet(few)
    tested = {(r.feature.feature, r.feature.current) for r in graded}
    if any(current is None for _, current in tested):
        return None  # no logged original model: nothing to compare a saving against
    if len(tested) == 1:
        ((feature, current),) = tested
        return Answer(passed=False, text=f"keep {feature} on {model_name(current)}")
    return Answer(passed=False, text="no cheaper model passed; keep your current models")


def headline(
    features: Sequence[FeatureView],
    rows: Sequence[ResultRow],
    requests: int,
    volume: UsageVolume | None,
    bar: float = 0.9,
) -> Headline:
    raw = volume is not None and any(r.tested.traffic_saving is not None for r in rows)
    safe_rows = [r for r in rows if r.tested.verdict == "holds"]
    # Too few tested is not "quality fell short": it stays out of the riskier tiles.
    judged = [r for r in rows if r.tested.verdict != "too_few"]
    biggest_safe, biggest_any = _pick(safe_rows, raw), _pick(judged, raw)
    if biggest_any is not None and biggest_any.tested.verdict == "holds":
        biggest_any = None  # the safe tile already shows it
    judged_shares = [
        [t.saving_share for t in f.tested if t.verdict != "too_few" and t.saving_share is not None]
        for f in features
    ]
    any_shares = [max(shares) for shares in judged_shares if shares]
    best_safe_shares = [
        max(t.saving_share for t in f.tested if t.verdict == "holds" and t.saving_share is not None)
        for f in features
        if any(t.verdict == "holds" and t.saving_share is not None for t in f.tested)
    ]
    return Headline(
        answer=_answer(rows, biggest_safe, len(features)),
        features=len(features),
        safe_features=len({(r.feature.feature, r.feature.prompt_version) for r in safe_rows}),
        biggest_safe=biggest_safe,
        biggest_any=biggest_any,
        typical_any_share=median(any_shares) if any_shares else None,
        typical_safe_share=median(best_safe_shares) if best_safe_shares else None,
        requests=requests,
        raw=raw,
        total_safe=_total_safe(features) if raw else None,
        period=_period(volume) if raw else None,
        monthly_factor=_monthly_factor(volume) if raw else None,
    )


def _total_safe(features: Sequence[FeatureView]) -> Decimal:
    """What switching every feature to its best safe option would have saved."""
    best = [
        max(
            (t.traffic_saving for t in f.tested if t.verdict == "holds" and t.traffic_saving),
            default=Decimal(0),
        )
        for f in features
    ]
    return sum((b for b in best if b > 0), Decimal(0))


def _monthly_factor(volume: UsageVolume | None) -> Decimal | None:
    """30 days over the calendar days the usage log covers (18–24 Nov counts as 7)."""
    if volume is None or volume.first is None or volume.last is None:
        return None
    days = (volume.last.date() - volume.first.date()).days + 1
    return Decimal(30) / Decimal(days)


def _period(volume: UsageVolume | None) -> str | None:
    if volume is None or volume.first is None:
        return None
    return span(Seen(first=volume.first, last=volume.last))
