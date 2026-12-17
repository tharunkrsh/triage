"""`triage.audit.gate`: Decimal-exact CI limits on audit totals."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from triage.audit.gate import GateLimits, audit_gate, money, parse_limit
from triage.audit.models import AuditResult, CliffGroup, SwitchCandidate, UncachedRepeat

TINY = Decimal("0.000000000001")
SAVINGS = Decimal("0.960004000000")
SPEND = Decimal("1.745005000000")
SWITCH = Decimal("0.300000000000")


def _result() -> AuditResult:
    repeat = UncachedRepeat(
        system_prompt_hash="sha256:abc",
        label="support-prompt",
        model="test-flat",
        requests=4,
        cacheable_tokens=2000,
        current_cost=Decimal("0.8"),
        cached_cost=Decimal("0.279996"),
        estimated_savings=Decimal("0.520004"),
    )
    cliff = CliffGroup(
        feature="classify",
        model="test-cliff",
        threshold=100_000,
        requests=1,
        avg_prompt_tokens=120_000,
        actual_cost=Decimal("0.9"),
        estimated_savings=Decimal("0.44"),
    )
    switch = SwitchCandidate(
        feature="summarize",
        model="test-flat",
        target="test-cheap",
        requests=10,
        avg_output_tokens=300,
        current_cost=Decimal("0.5"),
        target_cost=Decimal("0.2"),
        estimated_savings=SWITCH,
    )
    return AuditResult(
        top_n=5,
        total_spend=SPEND,
        total_estimated_savings=SAVINGS,
        total_switch_savings=SWITCH,
        uncached_repeats=[repeat],
        cliff_groups=[cliff],
        switch_candidates=[switch],
    )


@pytest.mark.parametrize(
    ("field", "actual"),
    [("max_savings", SAVINGS), ("max_spend", SPEND), ("max_switch_savings", SWITCH)],
)
def test_strictly_greater_than_with_decimal_precision(field, actual):
    result = _result()
    assert audit_gate(result, GateLimits(**{field: actual + TINY})) == []
    assert audit_gate(result, GateLimits(**{field: actual})) == []  # exactly at: no breach
    breaches = audit_gate(result, GateLimits(**{field: actual - TINY}))
    assert len(breaches) == 1
    assert money(actual) in breaches[0]
    assert money(actual - TINY) in breaches[0]


def test_no_limits_never_breach():
    assert audit_gate(_result(), GateLimits()) == []


def test_switch_savings_do_not_count_toward_max_savings():
    result = _result().model_copy(
        update={"total_estimated_savings": Decimal(0), "uncached_repeats": [], "cliff_groups": []}
    )
    assert audit_gate(result, GateLimits(max_savings=Decimal(0))) == []
    (breach,) = audit_gate(result, GateLimits(max_switch_savings=Decimal(0)))
    assert "--max-switch-savings" in breach
    assert "summarize" in breach


def test_savings_message_names_metric_and_top_non_switch_action():
    (breach,) = audit_gate(_result(), GateLimits(max_savings=Decimal("0.5")))
    assert "avoidable spend" in breach and "--max-savings" in breach
    assert "support-prompt" in breach  # the largest fix, not the switch candidate
    assert "summarize" not in breach


def test_message_without_any_action_still_reports_the_breach():
    result = AuditResult(top_n=5, total_spend=Decimal("2"))
    (breach,) = audit_gate(result, GateLimits(max_spend=Decimal("1")))
    assert "total spend $2.00 exceeds --max-spend $1.00" == breach


def test_several_limits_give_several_messages():
    limits = GateLimits(max_savings=Decimal(0), max_spend=Decimal(0), max_switch_savings=Decimal(0))
    breaches = audit_gate(_result(), limits)
    assert len(breaches) == 3
    assert ["--max-savings" in b for b in breaches] == [True, False, False]


@pytest.mark.parametrize("bad", [Decimal(-1), Decimal("NaN"), Decimal("Infinity")])
def test_limits_reject_negative_and_non_finite(bad):
    with pytest.raises(ValidationError):
        GateLimits(max_spend=bad)


def test_limits_are_frozen():
    limits = GateLimits(max_spend=Decimal(1))
    with pytest.raises(ValidationError):
        limits.max_spend = Decimal(2)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("50", Decimal(50)),
        ("$0.25", Decimal("0.25")),
        (" 1,000 ", Decimal(1000)),
        ("0.000000000001", TINY),
    ],
)
def test_parse_limit(text, value):
    assert parse_limit(text) == value


@pytest.mark.parametrize("text", ["abc", "", "-1", "nan", "inf", "1e"])
def test_parse_limit_rejects(text):
    with pytest.raises(ValueError):
        parse_limit(text)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("106.7102725"), "$106.71"),
        (Decimal("0.960004000000"), "$0.96"),
        (Decimal("0.005"), "$0.01"),  # half-up, not banker's rounding
        (Decimal(50), "$50.00"),
        (Decimal("1234.5"), "$1,234.50"),
        (Decimal("0.0001"), "<$0.01"),
        (Decimal("0E-12"), "$0.00"),
    ],
)
def test_money_rounds_to_two_decimal_places(value, text):
    assert money(value) == text
