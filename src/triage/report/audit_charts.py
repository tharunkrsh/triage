"""SVG geometry for the audit report: spend by model family (donut) and over time (stacked bars).

Templates draw the marks; this module only computes coordinates, colours and labels.
Colours follow the family, never its rank, so a family keeps its colour across charts.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from triage.audit.models import SpendShare, TimeBucket, TimeUnit

# Fixed categorical slots (CSS --series-N). Other families take the remaining slots in
# order of spend; past the last slot they share the neutral "other" colour (slot 0).
_KNOWN_FAMILIES = ("opus", "sonnet", "haiku", "fable", "mythos")
_SLOTS = 8
_MIN_LABEL_SHARE = 0.03  # smaller slices get no callout; they are listed under the chart
_MAX_X_LABELS = 8
_STEP = {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}


def family_name(family: str) -> str:
    return family[:1].upper() + family[1:]


def family_slots(families: Sequence[str]) -> dict[str, int]:
    """`families` ordered by spend, descending."""
    slots = {f: i + 1 for i, f in enumerate(_KNOWN_FAMILIES)}
    free = iter(range(len(_KNOWN_FAMILIES) + 1, _SLOTS + 1))
    return {f: slots.get(f) or next(free, 0) for f in families}


class LegendItem(NamedTuple):
    name: str
    slot: int
    spend: Decimal
    share: float


class Slice(NamedTuple):
    name: str
    slot: int
    path: str  # an annular sector; empty for the whole ring (one family)
    label_x: float  # where the callout text starts (or ends, when anchor is "end")
    label_y: float
    show_label: bool
    share: float
    spend: Decimal
    anchor: str = "start"  # text-anchor of the callout
    leader: str = ""  # polyline points from the ring out to the callout text


class Pie(NamedTuple):
    """A donut: total in the middle, each family labelled beside its own slice."""

    size: int  # height of the drawing; the width leaves room for the callouts
    radius: int
    slices: list[Slice]
    legend: list[LegendItem]  # families too small for a callout, listed under the chart
    width: int = 0
    cx: float = 0.0
    cy: float = 0.0
    inner: float = 0.0  # hole radius
    total: Decimal = Decimal(0)


def _point(cx: float, cy: float, r: float, angle: float) -> tuple[float, float]:
    return cx + r * math.cos(angle), cy + r * math.sin(angle)


def _sector(cx: float, cy: float, r: float, ri: float, a0: float, a1: float) -> str:
    large = 1 if a1 - a0 > math.pi else 0
    (ox0, oy0), (ox1, oy1) = _point(cx, cy, r, a0), _point(cx, cy, r, a1)
    (ix0, iy0), (ix1, iy1) = _point(cx, cy, ri, a0), _point(cx, cy, ri, a1)
    return (
        f"M {ox0:.2f} {oy0:.2f} A {r} {r} 0 {large} 1 {ox1:.2f} {oy1:.2f} "
        f"L {ix1:.2f} {iy1:.2f} A {ri} {ri} 0 {large} 0 {ix0:.2f} {iy0:.2f} Z"
    )


def _spread(ys: list[float], gap: float, lo: float, hi: float) -> list[float]:
    """Callout y positions on one side, moved apart just enough not to overlap."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = list(ys)
    prev = lo - gap
    for i in order:
        out[i] = max(out[i], prev + gap)
        prev = out[i]
    over = prev - hi
    if over > 0:  # pushed off the bottom: shift the whole side up
        out = [y - over for y in out]
    return out


def build_pie(shares: Sequence[SpendShare], size: int = 240) -> Pie | None:
    """Largest family first, from 12 o'clock clockwise; a hole of ~60% for the total."""
    parts = sorted((s for s in shares if s.spend > 0), key=lambda s: s.spend, reverse=True)
    total = sum(float(s.spend) for s in parts)
    if not parts or total <= 0:
        return None
    slots = family_slots([s.key for s in parts])
    width = size + 250  # room for callouts either side
    cx, cy = width / 2, size / 2
    r = size / 2 - 14
    ri = round(r * 0.6, 1)
    angle = -math.pi / 2
    raw: list[tuple[SpendShare, float, float, float]] = []
    for s in parts:
        frac = float(s.spend) / total
        raw.append((s, frac, angle, angle + frac * math.tau))
        angle += frac * math.tau
    # Callouts: a short spoke out of the ring, then a level run to the text.
    mids = [(a0 + a1) / 2 for _, _, a0, a1 in raw]
    right = [math.cos(m) >= 0 for m in mids]
    ys = [_point(cx, cy, r + 16, m)[1] for m in mids]
    for side in (True, False):
        idx = [i for i in range(len(raw)) if right[i] == side and raw[i][1] >= _MIN_LABEL_SHARE]
        spread = _spread([ys[i] for i in idx], 40, 18, size - 18)
        for i, y in zip(idx, spread, strict=True):
            ys[i] = y
    slices: list[Slice] = []
    for i, (s, frac, a0, a1) in enumerate(raw):
        path = "" if frac >= 0.9999 else _sector(cx, cy, r, ri, a0, a1)
        sx, sy = _point(cx, cy, r + 3, mids[i])
        ex = cx + (r + 22) * (1 if right[i] else -1)
        tx = ex + (6 if right[i] else -6)
        show = frac >= _MIN_LABEL_SHARE
        leader = f"{sx:.1f},{sy:.1f} {ex:.1f},{ys[i]:.1f}" if show and path else ""
        if not path:  # one family: the label sits beside the ring
            tx, ys[i] = cx + r + 16, cy
        slices.append(
            Slice(
                family_name(s.key),
                slots[s.key],
                path,
                tx,
                ys[i],
                show,
                frac,
                s.spend,
                "start" if right[i] or not path else "end",
                leader,
            )
        )
    legend = [
        LegendItem(sl.name, sl.slot, sl.spend, sl.share) for sl in slices if not sl.show_label
    ]
    spent = sum((s.spend for s in parts), Decimal(0))
    return Pie(size, int(r), slices, legend, width, cx, cy, ri, spent)


# --------------------------------------------------------------------------- spend over time


class Segment(NamedTuple):
    name: str
    slot: int
    y: float
    height: float
    spend: Decimal


class Bar(NamedTuple):
    x: float
    width: float
    label: str
    total: Decimal
    segments: list[Segment]


class Tick(NamedTuple):
    pos: float
    label: str
    value: float | None = None  # USD, for the report's $/£ switch


class Timeline(NamedTuple):
    width: int
    height: int
    left: int
    top: int
    plot_w: int
    plot_h: int
    bars: list[Bar]
    y_ticks: list[Tick]
    x_ticks: list[Tick]
    legend: list[LegendItem]
    unit: TimeUnit


def nice_ceiling(value: float) -> float:
    if value <= 0:
        return 1.0
    exp = 10 ** math.floor(math.log10(value))
    return next(f * exp for f in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if f * exp >= value)


def bucket_label(start: datetime, unit: TimeUnit) -> str:
    if unit == "hour":
        return f"{start.day} {start:%b %H}:00"
    return f"{'w/c ' if unit == 'week' else ''}{start.day} {start:%b}"


def _usd_tick(value: float) -> str:
    return f"${value:,.0f}" if value >= 10 else f"${value:,.2f}".rstrip("0").rstrip(".")


def build_timeline(
    buckets: Sequence[TimeBucket], unit: TimeUnit, width: int = 600, height: int = 250
) -> Timeline | None:
    if not buckets:
        return None
    by_start: dict[datetime, dict[str, Decimal]] = defaultdict(dict)
    family_spend: dict[str, Decimal] = defaultdict(Decimal)
    for b in buckets:
        by_start[b.start][b.family] = b.spend
        family_spend[b.family] += b.spend
    families = sorted(family_spend, key=lambda f: family_spend[f], reverse=True)
    slots = family_slots(families)
    stack_order = sorted(families, key=lambda f: (slots[f] or _SLOTS + 1, f))

    starts, cursor, last = [], min(by_start), max(by_start)
    while cursor <= last:  # fill empty buckets so gaps in time stay visible
        starts.append(cursor)
        cursor += _STEP[unit]

    left, top, bottom, right = 56, 22, 40, 8  # top: room for the total above a full bar
    plot_w, plot_h = width - left - right, height - top - bottom
    totals = [sum(by_start.get(s, {}).values(), Decimal(0)) for s in starts]
    y_max = nice_ceiling(float(max(totals)))
    slot_w = plot_w / len(starts)
    bar_w = max(1.0, min(slot_w * 0.7, 48))

    def y_of(value: float) -> float:
        return top + plot_h - value / y_max * plot_h

    bars: list[Bar] = []
    for i, (start, total) in enumerate(zip(starts, totals, strict=True)):
        x = left + i * slot_w + (slot_w - bar_w) / 2
        running, segments = 0.0, []
        for fam in stack_order:
            spend = by_start.get(start, {}).get(fam, Decimal(0))
            if spend <= 0:
                continue
            y1, y0 = y_of(running), y_of(running + float(spend))
            running += float(spend)
            h = max(y1 - y0 - 2, 0.5)  # 2px surface gap between stacked segments
            segments.append(Segment(family_name(fam), slots[fam], y0, h, spend))
        bars.append(Bar(x, bar_w, bucket_label(start, unit), total, segments))

    every = max(1, math.ceil(len(starts) / _MAX_X_LABELS))
    x_ticks = [Tick(b.x + b.width / 2, b.label) for b in bars[::every]]
    y_ticks = [Tick(y_of(y_max * k / 4), _usd_tick(y_max * k / 4), y_max * k / 4) for k in range(5)]
    legend = [LegendItem(family_name(f), slots[f], family_spend[f], 0.0) for f in stack_order]
    return Timeline(width, height, left, top, plot_w, plot_h, bars, y_ticks, x_ticks, legend, unit)
