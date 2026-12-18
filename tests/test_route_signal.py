"""The no-skill baseline, the signal test and the one decision route.json and the report share."""

from math import comb

import pytest

from triage.route.signal import (
    SIGNAL_ALPHA,
    auc,
    decide,
    fewer_failures_p,
    no_skill_quality,
    signal_check,
)


def test_random_routing_keeps_quality_by_the_share_left_alone():
    # Send a random 30% to a model that passes 70%: 30% x 30% = 9% of requests fail.
    assert no_skill_quality(0.3, 0.7) == pytest.approx(0.91)
    assert no_skill_quality(0.0, 0.2) == 1.0
    assert no_skill_quality(1.0, 0.8) == pytest.approx(0.8)


def test_auc_ranks_passes_above_failures():
    assert auc([0.9, 0.8, 0.2, 0.1], [True, True, False, False]) == 1.0
    assert auc([0.1, 0.2, 0.8, 0.9], [True, True, False, False]) == 0.0
    assert auc([0.5, 0.5, 0.5, 0.5], [True, False, True, False]) == 0.5  # ties count half
    assert auc([0.9, 0.1], [True, True]) is None


def test_fewer_failures_p_is_the_exact_hypergeometric_tail():
    # 10 requests, 3 fail; route 3 at random: P(no failure among them) = C(7,3) / C(10,3).
    assert fewer_failures_p(10, 3, 3, 0) == pytest.approx(comb(7, 3) / comb(10, 3))
    assert fewer_failures_p(10, 3, 3, 3) == pytest.approx(1.0)
    assert fewer_failures_p(10, 3, 10, 3) == pytest.approx(1.0)  # routing all is no choice
    # Routing 8 of 10 with 3 failures must route at least one of them.
    assert fewer_failures_p(10, 3, 8, 0) == 0.0
    with pytest.raises(ValueError):
        fewer_failures_p(10, 3, 11, 0)


def test_a_router_that_routes_only_passes_learned_something():
    passed = [True] * 70 + [False] * 30
    scores = [0.9] * 70 + [0.1] * 30
    routed = [s > 0.5 for s in scores][:50] + [False] * 50  # 50 passes, no failures
    check = signal_check(scores, routed, passed)
    assert check.learned and check.p_value < SIGNAL_ALPHA
    assert check.auc == 1.0
    assert check.random_quality == pytest.approx(1 - 0.5 * 0.3)


def test_routing_with_the_base_failure_rate_is_no_signal():
    passed = [i % 10 >= 3 for i in range(100)]  # 70% pass, failures spread evenly
    routed = [i < 30 for i in range(100)]  # 30 routed, 9 of them fail: exactly the base rate
    check = signal_check([0.5] * 100, routed, passed)
    assert not check.learned and check.p_value > 0.5
    nothing = signal_check([0.5] * 100, [False] * 100, passed)
    assert nothing.p_value is None and not nothing.learned


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (dict(cv_routed=0, learned=False, threshold=0.7, shipped_routed=12), "keep_no_threshold"),
        (dict(cv_routed=30, learned=False, threshold=0.6, shipped_routed=25), "keep_no_signal"),
        (dict(cv_routed=5, learned=True, threshold=0.9, shipped_routed=0), "keep_shipped_none"),
        (dict(cv_routed=5, learned=True, threshold=None, shipped_routed=0), "keep_shipped_none"),
        (dict(cv_routed=60, learned=True, threshold=0.4, shipped_routed=58), "route"),
    ],
)
def test_decide_keeps_unless_the_evidence_and_the_shipped_router_agree(args, expected):
    decision, threshold = decide(route_all_quality=0.7, min_quality=0.9, **args)
    assert decision == expected
    assert threshold == (args["threshold"] if expected == "route" else None)


def test_decide_sends_everything_when_that_alone_clears_the_bar():
    decision, threshold = decide(
        cv_routed=100,
        learned=False,
        route_all_quality=0.95,
        min_quality=0.9,
        threshold=0.0,
        shipped_routed=100,
    )
    assert (decision, threshold) == ("route_all", 0.0)
