"""SVG geometry for the audit report: spend by model family (pie) and over time (stacked bars).

Templates draw the marks; this module only computes coordinates, colours and labels.
Colours follow the family, never its rank, so a family keeps its colour across charts.
"""

from __future__ import annotations

import math
import re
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
_MIN_LABEL_SHARE = 0.08  # pie slices smaller than this get no in-slice percentage
_MAX_X_LABELS = 8
_STEP = {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}


# Mirrors `insights_sql.FAMILY` (checked by a test) for display of single model ids.
_FAMILY = re.compile(r"claude-(?:[0-9]+-)*([a-z]+)")


def model_family(model: str) -> str:
    m = _FAMILY.match(model)
    return m.group(1) if m else model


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
    path: str  # empty for a full circle
    label_x: float
    label_y: float
    show_label: bool
    share: float
    spend: Decimal


class Pie(NamedTuple):
    size: int
    radius: int
    slices: list[Slice]
    legend: list[LegendItem]


def _point(c: float, r: float, angle: float) -> tuple[float, float]:
    return c + r * math.cos(angle), c + r * math.sin(angle)


def build_pie(shares: Sequence[SpendShare], size: int = 220) -> Pie | None:
    parts = [s for s in shares if s.spend > 0]
    total = sum(float(s.spend) for s in parts)
    if not parts or total <= 0:
        return None
    slots = family_slots([s.key for s in parts])
    c, r = size / 2, size / 2 - 4
    angle = -math.pi / 2
    slices: list[Slice] = []
    for s in parts:
        frac = float(s.spend) / total
        end = angle + frac * math.tau
        if frac >= 0.9999:
            path = ""
        else:
            (x0, y0), (x1, y1) = _point(c, r, angle), _point(c, r, end)
            large = 1 if frac > 0.5 else 0
            path = (
                f"M {c:.1f} {c:.1f} L {x0:.2f} {y0:.2f} A {r} {r} 0 {large} 1 {x1:.2f} {y1:.2f} Z"
            )
        lx, ly = (c, c) if not path else _point(c, r * 0.62, (angle + end) / 2)
        name = family_name(s.key)
        show = frac >= _MIN_LABEL_SHARE
        slices.append(Slice(name, slots[s.key], path, lx, ly, show, frac, s.spend))
        angle = end
    legend = [LegendItem(sl.name, sl.slot, sl.spend, sl.share) for sl in slices]
    return Pie(size, int(r), slices, legend)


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
    buckets: Sequence[TimeBucket], unit: TimeUnit, width: int = 760, height: int = 260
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

    left, top, bottom, right = 56, 12, 40, 8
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
    y_ticks = [Tick(y_of(y_max * k / 4), _usd_tick(y_max * k / 4)) for k in range(5)]
    legend = [LegendItem(family_name(f), slots[f], family_spend[f], 0.0) for f in stack_order]
    return Timeline(width, height, left, top, plot_w, plot_h, bars, y_ticks, x_ticks, legend, unit)
