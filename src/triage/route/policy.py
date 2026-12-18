"""Routing rules and their scores, in plain Python: threshold choice, quality, cost, curve.

A request is routed to the cheaper model when its score is at least the threshold. Routed
quality counts every request: a routed one passes when the candidate passed it, one left on
the original passes by definition (the original's answer is the reference).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from triage.route.data import LabelledRequest
from triage.route.models import CurvePoint, OperatingPoint, RouteCost
from triage.simulate.stats import wilson_interval

PER = Decimal(1000)
CURVE_STEPS = 20  # thresholds 0, 0.05, ..., 1 on the curve


def routed_quality(routed: Sequence[bool], passed: Sequence[bool]) -> float:
    """Share of requests that pass after routing (1.0 for an empty set)."""
    if not passed:
        return 1.0
    fails = sum(1 for r, p in zip(routed, passed, strict=True) if r and not p)
    return 1.0 - fails / len(passed)


def pick_threshold(
    scores: Sequence[float], passed: Sequence[bool], min_quality: float
) -> float | None:
    """The most permissive threshold whose routed quality on these requests reaches the bar.

    Routing more can only add failures, so the scores are walked from the highest down while
    the bar still holds. The threshold sits halfway between the lowest score routed and the
    next one down (0.0 when everything is routed). None when even the single most confident
    group of requests breaks the bar: route nothing.
    """
    if len(scores) != len(passed):
        raise ValueError("scores and passed differ in length")
    if not scores:
        return None
    n = len(scores)
    levels = sorted(set(scores), reverse=True)
    fails_at: dict[float, int] = {}
    for s, p in zip(scores, passed, strict=True):
        if not p:
            fails_at[s] = fails_at.get(s, 0) + 1
    fails = 0
    best: int | None = None
    for i, level in enumerate(levels):
        fails += fails_at.get(level, 0)
        if 1.0 - fails / n < min_quality:
            break
        best = i
    if best is None:
        return None
    if best == len(levels) - 1:
        return 0.0
    return (levels[best] + levels[best + 1]) / 2


def route_mask(scores: Sequence[float], threshold: float | None) -> list[bool]:
    return [threshold is not None and s >= threshold for s in scores]


def _cost(routed: Sequence[bool], requests: Sequence[LabelledRequest]) -> RouteCost | None:
    original = Decimal(0)
    after = Decimal(0)
    priced = 0
    for r, req in zip(routed, requests, strict=True):
        if req.original_cost is None or req.candidate_cost is None:
            continue
        priced += 1
        original += req.original_cost
        after += req.candidate_cost if r else req.original_cost
    if not priced:
        return None
    original_1k, after_1k = original / priced * PER, after / priced * PER
    saving = None if original_1k == 0 else float(1 - after_1k / original_1k)
    return RouteCost(
        priced=priced, original_per_1k=original_1k, routed_per_1k=after_1k, saving_share=saving
    )


def operating_point(routed: Sequence[bool], requests: Sequence[LabelledRequest]) -> OperatingPoint:
    """Share routed, routed quality with its Wilson 95% interval, and cost per 1,000."""
    if len(routed) != len(requests):
        raise ValueError("routed and requests differ in length")
    n = len(requests)
    passes = sum(1 for r, req in zip(routed, requests, strict=True) if not r or req.passed)
    count = sum(routed)
    return OperatingPoint(
        routed=count,
        n=n,
        share_routed=count / n if n else 0.0,
        quality=wilson_interval(passes, n),
        cost=_cost(routed, requests),
    )


def oracle(requests: Sequence[LabelledRequest]) -> OperatingPoint:
    """A perfect router: exactly the requests the candidate passes go to it."""
    return operating_point([r.passed for r in requests], requests)


def route_all(requests: Sequence[LabelledRequest]) -> OperatingPoint:
    return operating_point([True] * len(requests), requests)


def curve(scores: Sequence[float], passed: Sequence[bool]) -> list[CurvePoint]:
    """Share routed against routed quality as one threshold sweeps from 0 to 1."""
    n = len(scores)
    points = []
    for step in range(CURVE_STEPS + 1):
        threshold = step / CURVE_STEPS
        routed = route_mask(scores, threshold)
        points.append(
            CurvePoint(
                threshold=threshold,
                share_routed=sum(routed) / n if n else 0.0,
                quality=routed_quality(routed, passed),
            )
        )
    return points
