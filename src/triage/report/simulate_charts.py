"""SVG geometry for the simulate report: one quality-vs-cost chart per feature.

Each chart answers one question: which cheaper model still lands in the safe zone? Cost runs
left to right ("more expensive"), pass rate bottom to top ("higher quality"). The current
production model is a dashed line at its cost, because the replay doesn't grade it.
Everything is computed here in viewBox units; `templates/simulate.html.j2` only draws it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict

RADIUS = 6
CAP = 5  # half-width of a range-bar end cap
LOW_N = 5  # ranges from fewer graded tasks are drawn dashed
GRID_RATES = (0.0, 0.25, 0.5, 0.75, 1.0)
CHAR_WIDTH = 7.0  # generous estimate for the 12px label font
_ASCENT, _DESCENT, _GAP = 10, 3, 10
_LABEL_OFFSETS = (4, -12, 20, -28, 36, -44, 52, -60, 68)  # baseline relative to the point

Verdict = Literal["holds", "below", "unrated", "current"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Frame(_Model):
    """viewBox size and the plot area inside it."""

    width: int = 560
    height: int = 300
    left: int = 56
    right: int = 536
    top: int = 28
    bottom: int = 244
    pad: int = 14

    def x(self, share: float) -> float:
        return round(self.left + self.pad + share * (self.right - self.left - 2 * self.pad), 2)

    def y(self, rate: float) -> float:
        return round(self.bottom - rate * (self.bottom - self.top), 2)


FRAME = Frame()


class Label(_Model):
    x: float
    y: float
    anchor: Literal["start", "end"]


class Mark(BaseModel):
    """One tested model: a dot at its pass rate with its likely range as a vertical bar."""

    model_config = ConfigDict(frozen=True)

    model: str
    text: str  # the label drawn beside the dot
    verdict: Verdict
    x: float
    y: float
    y_low: float
    y_high: float
    low_n: bool
    label: Label


class Tick(_Model):
    pos: float
    text: str
    value: float | None = None  # USD, for the report's $/£ switch


class SliceChart(_Model):
    frame: Frame
    marks: list[Mark]
    grid: list[Tick]  # y: pass-rate gridlines
    x_ticks: list[Tick]
    safe_y: float  # top of the plot down to here is the safe zone
    safe_text: str
    current_x: float | None  # the production model's cost, if known
    current_text: str


class Point(NamedTuple):
    """What the chart needs from one tested model."""

    model: str
    text: str
    verdict: Verdict
    cost: Decimal  # per 1,000 requests
    rate: float  # point estimate, 0 when nothing was graded
    low: float
    high: float
    n: int


class _Box(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float

    def overlaps(self, other: _Box) -> bool:
        return (
            self.x0 < other.x1 and other.x0 < self.x1 and self.y0 < other.y1 and other.y0 < self.y1
        )


def label_box(label: Label, text: str) -> _Box:
    width = len(text) * CHAR_WIDTH
    x0 = label.x if label.anchor == "start" else label.x - width
    return _Box(x0, label.y - _ASCENT, x0 + width, label.y + _DESCENT)


def _place_label(frame: Frame, x: float, y: float, text: str, obstacles: list[_Box]) -> Label:
    """The first spot beside the dot that stays in the plot and clear of other marks."""
    sides = ("start", "end") if x <= (frame.left + frame.right) / 2 else ("end", "start")
    inside: list[tuple[Label, _Box]] = []
    for offset in _LABEL_OFFSETS:
        for anchor in sides:
            dx = _GAP if anchor == "start" else -_GAP
            label = Label(x=round(x + dx, 2), y=round(y + offset, 2), anchor=anchor)
            box = label_box(label, text)
            if box.x0 >= frame.left and box.x1 <= frame.right:
                if box.y0 >= frame.top and box.y1 <= frame.bottom:
                    inside.append((label, box))
    for label, box in inside:
        if not any(box.overlaps(other) for other in obstacles):
            return label
    if inside:
        return inside[0][0]
    return Label(x=frame.left + 4, y=max(y - 12, frame.top + _ASCENT), anchor="start")


def nice_ceiling(value: float) -> float:
    if value <= 0:
        return 1.0
    exp = 10 ** math.floor(math.log10(value))
    return next(f * exp for f in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if f * exp >= value)


def _money(value: float) -> str:
    if value == 0:
        return "$0"
    if value >= 10:
        return f"${value:,.0f}"
    return f"${value:,.2f}" if value >= 0.1 else f"${value:.3g}"


def build_chart(
    points: Sequence[Point],
    *,
    current_cost: Decimal | None,
    current_text: str,
    bar: float,
    frame: Frame = FRAME,
) -> SliceChart:
    """Lay out one feature's tested models against its current model's cost."""
    costs = [float(p.cost) for p in points]
    if current_cost is not None:
        costs.append(float(current_cost))
    x_max = nice_ceiling(max(costs, default=0.0) * 1.08)

    def x_of(cost: float) -> float:
        return frame.x(cost / x_max)

    spots = [(p, x_of(float(p.cost))) for p in points]
    obstacles = [
        _Box(
            x - RADIUS - 1,
            frame.y(p.rate) - RADIUS - 1,
            x + RADIUS + 1,
            frame.y(p.rate) + RADIUS + 1,
        )
        for p, x in spots
    ]
    current_x = None if current_cost is None else x_of(float(current_cost))
    if current_x is not None:  # keep labels off the current-model line
        obstacles.append(_Box(current_x - 2, frame.top, current_x + 2, frame.bottom))
    marks = []
    for p, x in spots:
        y = frame.y(p.rate)
        label = _place_label(frame, x, y, p.text, obstacles)
        obstacles.append(label_box(label, p.text))
        marks.append(
            Mark(
                model=p.model,
                text=p.text,
                verdict=p.verdict,
                x=x,
                y=y,
                y_low=frame.y(p.low),
                y_high=frame.y(p.high),
                low_n=p.n < LOW_N,
                label=label,
            )
        )
    return SliceChart(
        frame=frame,
        marks=marks,
        grid=[Tick(pos=frame.y(rate), text=f"{rate:.0%}") for rate in GRID_RATES],
        x_ticks=[
            Tick(pos=x_of(x_max * k / 2), text=_money(x_max * k / 2), value=x_max * k / 2)
            for k in range(3)
        ],
        safe_y=frame.y(bar),
        safe_text=f"Safe zone: {bar:.0%}+",
        current_x=current_x,
        current_text=current_text,
    )
