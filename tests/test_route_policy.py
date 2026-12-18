"""Threshold choice, routed quality, cost and the curve: plain Python, no model."""

from decimal import Decimal

import pytest

from triage.route.data import LabelledRequest
from triage.route.policy import (
    curve,
    operating_point,
    oracle,
    pick_threshold,
    route_all,
    route_mask,
    routed_quality,
)


def _req(i: int, passed: bool, cand="0.001", orig="0.010") -> LabelledRequest:
    return LabelledRequest(
        task_id=f"t{i}",
        text=f"request {i}",
        passed=passed,
        candidate_cost=None if cand is None else Decimal(cand),
        original_cost=None if orig is None else Decimal(orig),
    )


def test_pick_threshold_is_the_most_permissive_that_holds_the_bar():
    scores = [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05]
    passed = [True, True, True, True, False, True, False, False, False, False]
    # Routing down to 0.4 fails one of ten (90%); adding 0.3 would make it 80%.
    assert pick_threshold(scores, passed, 0.9) == pytest.approx(0.35)
    assert pick_threshold(scores, passed, 1.0) == pytest.approx(0.55)


def test_pick_threshold_routes_everything_when_all_pass():
    assert pick_threshold([0.2, 0.9, 0.5], [True, True, True], 0.95) == 0.0


def test_pick_threshold_routes_nothing_when_the_top_request_breaks_the_bar():
    assert pick_threshold([0.9, 0.2], [False, True], 0.9) is None
    assert pick_threshold([], [], 0.9) is None


def test_pick_threshold_keeps_tied_scores_together():
    # The two 0.8s must be routed together: one of them fails, which breaks a 100% bar.
    assert pick_threshold([0.9, 0.8, 0.8], [True, True, False], 1.0) == pytest.approx(0.85)


def test_route_mask_and_quality():
    routed = route_mask([0.9, 0.5, 0.1], 0.5)
    assert routed == [True, True, False]
    assert route_mask([0.9], None) == [False]
    assert routed_quality(routed, [True, False, False]) == pytest.approx(2 / 3)


def test_operating_point_counts_kept_requests_as_passing_and_prices_both_models():
    requests = [_req(0, True), _req(1, False), _req(2, False), _req(3, True)]
    point = operating_point([True, True, False, False], requests)
    assert point.routed == 2 and point.share_routed == 0.5
    assert point.quality.successes == 3 and point.quality.n == 4
    assert point.cost is not None
    assert point.cost.original_per_1k == Decimal("10.000")
    assert point.cost.routed_per_1k == Decimal("5.5")  # (1 + 1 + 10 + 10) / 4 per request
    assert point.cost.saving_share == pytest.approx(0.45)


def test_operating_point_prices_only_requests_with_both_costs():
    requests = [_req(0, True), _req(1, True, orig=None)]
    point = operating_point([True, True], requests)
    assert point.cost is not None and point.cost.priced == 1
    unpriced = operating_point([True], [_req(0, True, cand=None)])
    assert unpriced.cost is None


def test_oracle_and_route_all():
    requests = [_req(0, True), _req(1, False), _req(2, True), _req(3, False)]
    best = oracle(requests)
    assert best.share_routed == 0.5 and best.quality.p_hat == 1.0
    every = route_all(requests)
    assert every.share_routed == 1.0 and every.quality.p_hat == 0.5


def test_curve_sweeps_from_everything_to_nothing():
    points = curve([0.95, 0.6, 0.3], [True, True, False])
    assert points[0].threshold == 0.0 and points[0].share_routed == 1.0
    assert points[-1].threshold == 1.0 and points[-1].share_routed == 0.0
    assert points[-1].quality == 1.0
    assert [p.share_routed for p in points] == sorted(
        (p.share_routed for p in points), reverse=True
    )
