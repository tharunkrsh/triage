"""SVG geometry for the route report: share routed against routed quality, held out.

One chart answers one question: how much traffic can go to the cheaper model before quality
drops below the bar? The curve sweeps one threshold over the held-out scores; dots mark the
chosen router (with its 95% range), a perfect router, sending everything, and sending nothing;
a dashed line joins the last two: random routing, the no-skill baseline a router must beat.
Same frame, safe zone and label placement as the simulate charts; the template only draws it.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict

from triage.report.simulate_charts import (
    FRAME,
    Box,
    Frame,
    Label,
    Tick,
    label_box,
    place_label,
)
from triage.route.models import RouteMetrics
from triage.simulate.models import WilsonInterval

RADIUS = 6
CAP = 5
X_SHARES = (0.0, 0.25, 0.5, 0.75, 1.0)

Role = Literal["router", "oracle", "all", "none"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RouteMark(_Model):
    role: Role
    text: str
    x: float
    y: float
    y_low: float | None  # the 95% range, only for the router
    y_high: float | None
    label: Label


class RouteChart(_Model):
    frame: Frame
    path: str  # SVG polyline points of the curve
    no_skill: tuple[float, float, float, float]  # x1, y1, x2, y2: random routing
    marks: list[RouteMark]
    grid: list[Tick]  # y gridlines
    x_ticks: list[Tick]
    safe_y: float
    safe_text: str


def _floor(lowest: float) -> float:
    """The y axis starts at the 10% step below everything drawn (at most 90%)."""
    return max(0.0, min(0.9, math.floor(lowest * 10 - 1e-9) / 10))


def build_route_chart(metrics: RouteMetrics, frame: Frame = FRAME) -> RouteChart:
    point, bar = metrics.point, metrics.min_quality
    lows = [p.quality for p in metrics.curve]
    lows += [metrics.route_all.quality.p_hat or 0.0, point.quality.low, bar]
    y0 = _floor(min(lows))

    def y_of(rate: float) -> float:
        return frame.y((rate - y0) / (1 - y0))

    def x_of(share: float) -> float:
        return frame.x(share)

    pts = sorted((p.share_routed, p.quality) for p in metrics.curve)
    path = " ".join(f"{x_of(s)},{y_of(q)}" for s, q in [(0.0, 1.0), *pts])
    every = metrics.route_all
    spots: list[tuple[Role, str, float, float]] = [
        ("router", f"Router {point.share_routed:.0%}", point.share_routed, _p(point.quality)),
        ("oracle", "Perfect router", metrics.oracle.share_routed, _p(metrics.oracle.quality)),
        ("all", "Route everything", every.share_routed, _p(every.quality)),
        ("none", "Route nothing", 0.0, 1.0),
    ]
    obstacles = [
        Box(x_of(s) - RADIUS - 1, y_of(q) - RADIUS - 1, x_of(s) + RADIUS + 1, y_of(q) + RADIUS + 1)
        for _, _, s, q in spots
    ]
    # Keep labels off the curve and the no-skill line: a thin box along each segment.
    corners = [(x_of(s), y_of(q)) for s, q in [(0.0, 1.0), *pts]]
    no_skill = (x_of(0.0), y_of(1.0), x_of(1.0), y_of(_p(every.quality)))
    segments = list(zip(corners, corners[1:], strict=False))
    segments.append((no_skill[:2], no_skill[2:]))
    for (xa, ya), (xb, yb) in segments:
        steps = max(1, int(max(abs(xb - xa), abs(yb - ya)) // 8))
        for k in range(steps + 1):
            cx, cy = xa + (xb - xa) * k / steps, ya + (yb - ya) * k / steps
            obstacles.append(Box(cx - 2, cy - 2, cx + 2, cy + 2))
    marks = []
    for role, text, share, rate in spots:
        x, y = x_of(share), y_of(rate)
        label = place_label(frame, x, y, text, obstacles)
        obstacles.append(label_box(label, text))
        ci = point.quality if role == "router" else None
        marks.append(
            RouteMark(
                role=role,
                text=text,
                x=x,
                y=y,
                y_low=None if ci is None else y_of(ci.low),
                y_high=None if ci is None else y_of(ci.high),
                label=label,
            )
        )
    steps = [y0 + k * (1 - y0) / 4 for k in range(5)]
    return RouteChart(
        frame=frame,
        path=path,
        no_skill=no_skill,
        marks=marks,
        grid=[Tick(pos=y_of(r), text=f"{r:.0%}") for r in steps],
        x_ticks=[Tick(pos=x_of(s), text=f"{s:.0%}") for s in X_SHARES],
        safe_y=y_of(bar),
        safe_text=f"Quality bar: {bar:.0%}+",
    )


def _p(interval: WilsonInterval) -> float:
    return interval.p_hat if interval.p_hat is not None else 0.0
