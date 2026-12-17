"""The simulate report's headline tiles: biggest safe saving, the riskier bigger one, totals.

With `--usage` the picks and totals are real dollars over the usage log's period; without
it they compare savings per 1,000 requests.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from statistics import median

from triage.models import Seen
from triage.report.format import span
from triage.report.simulate_rows import FeatureView, ResultRow, Tested, _View
from triage.simulate.volume import UsageVolume


class Pick(_View):
    """A headline switch: which feature, from what, to what, and how much it saves."""

    feature: FeatureView
    tested: Tested


class Headline(_View):
    features: int
    safe_features: int
    biggest_safe: Pick | None  # largest dollar saving that passed the bar
    biggest_any: Pick | None  # largest dollar saving overall, when it isn't proven safe
    # Largest saving whose answers mostly held (pass rate at or above the bar) but whose
    # likely range dips under it: shown when nothing is proven safe.
    biggest_borderline: Pick | None = None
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


def _borderline(rows: Sequence[ResultRow], bar: float, raw: bool) -> Pick | None:
    close = [
        r
        for r in rows
        if r.tested.verdict == "below" and (r.tested.summary.pass_rate.p_hat or 0) >= bar
    ]
    return _pick(close, raw)


def headline(
    features: Sequence[FeatureView],
    rows: Sequence[ResultRow],
    requests: int,
    volume: UsageVolume | None,
    bar: float = 0.9,
) -> Headline:
    raw = volume is not None and any(r.tested.traffic_saving is not None for r in rows)
    safe_rows = [r for r in rows if r.tested.verdict == "holds"]
    biggest_safe, biggest_any = _pick(safe_rows, raw), _pick(rows, raw)
    biggest_borderline = None if biggest_safe else _borderline(rows, bar, raw)
    if biggest_any is not None and biggest_any.tested.verdict == "holds":
        biggest_any = None  # the safe tile already shows it
    if biggest_any is not None and biggest_borderline is not None:
        if biggest_any.tested == biggest_borderline.tested:
            biggest_any = None  # the borderline tile already shows it
    any_shares = [
        max(t.saving_share for t in f.tested if t.saving_share is not None)
        for f in features
        if any(t.saving_share is not None for t in f.tested)
    ]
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
        biggest_borderline=biggest_borderline,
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
