"""Real spend per feature from a usage log (`simulate --usage`) and the raw-dollar report."""

import re
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from tests.simulate_fakes import make_outcome
from triage.models import UsageRecord
from triage.pricing import PricingTable
from triage.report import simulate as sim_report
from triage.simulate.models import MIXED_MODELS
from triage.simulate.summarize import summarize_simulation
from triage.simulate.volume import UsageVolume, usage_volume

HAIKU, SONNET, OPUS = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"
T0 = datetime(2026, 11, 18, 9, tzinfo=UTC)


def record(feature, model=OPUS, *, tokens=1_000_000, day=0, tier=None):
    return UsageRecord(
        model=model,
        input_tokens=tokens,
        output_tokens=0,
        feature=feature,
        timestamp=T0.replace(day=18 + day),
        service_tier=tier,
    )


@pytest.fixture
def pricing():
    return PricingTable.load()


def test_spend_is_summed_per_feature_and_model(pricing):
    records = [
        record("chat"),
        record("chat"),
        record("chat", HAIKU),
        record("search", day=3),
        record(None),  # no feature: cannot be matched to a replay slice
    ]

    volume = usage_volume(records, pricing)

    one = pricing.cost(records[0]).total
    assert volume.spend["chat"][OPUS] == pytest.approx(2 * one)
    assert volume.spend["chat"][HAIKU] == pytest.approx(pricing.cost(records[2]).total)
    assert set(volume.spend) == {"chat", "search"}
    assert volume.first == T0 and volume.last == T0.replace(day=21)


def test_priority_tier_is_left_out_like_in_the_audit(pricing):
    volume = usage_volume([record("chat", tier="priority")], pricing)

    assert volume.spend == {}


def test_feature_spend_falls_back_to_the_whole_feature_when_mixed():
    volume = UsageVolume(spend={"chat": {OPUS: Decimal(3), HAIKU: Decimal(1)}})

    assert volume.feature_spend("chat", OPUS) == 3
    assert volume.feature_spend("chat", MIXED_MODELS) == 4
    assert volume.feature_spend("chat", None) == 4
    assert volume.feature_spend("chat", SONNET) is None
    assert volume.feature_spend("other", OPUS) is None


def _result(passes=60):
    outcomes = [
        *[make_outcome(f"t{i}", HAIKU, det=i < passes, projected="0.001") for i in range(60)],
        *[make_outcome(f"t{i}", SONNET, det=True, projected="0.004") for i in range(60)],
    ]
    result = summarize_simulation(
        outcomes,
        targets=[HAIKU, SONNET],
        logged_models={("summarise", "v1"): OPUS},
        baseline_costs={("summarise", "v1"): Decimal("0.010")},
    )
    return result, outcomes


VOLUME = UsageVolume(
    spend={"summarise": {OPUS: Decimal("200")}},
    first=T0,
    last=T0.replace(day=24),
)


def test_headline_tiles_use_real_dollars_with_usage():
    result, outcomes = _result()

    html = sim_report.render_html(result, outcomes, usage=VOLUME)
    markdown = sim_report.render_markdown(result, outcomes, usage=VOLUME)

    # Haiku is 90% cheaper on a feature that spent $200: $180 over the log's period.
    text = re.sub(r"<[^>]+>", "", html)
    # 7 calendar days of usage, so about 30/7 of that a month.
    assert "$180.00 saved over 18–24 Nov 2026 · about $771.43 a month" in text
    assert "With safe, quality-held downgrades" in html
    assert "$ saved, 18–24 Nov 2026" in html
    assert "| Biggest safe saving, quality held | $180.00 saved over 18–24 Nov 2026" in markdown
    assert "(about $771.43 a month)" in markdown


def test_without_usage_the_tiles_stay_per_1000_requests():
    result, outcomes = _result()

    html = sim_report.render_html(result, outcomes)

    assert "per 1,000 requests</small>" in html
    assert "quality-held downgrades" not in html


def test_a_usage_log_without_the_feature_falls_back_to_per_1000():
    result, outcomes = _result()
    unrelated = UsageVolume(spend={"other": {OPUS: Decimal(5)}}, first=T0, last=T0)

    html = sim_report.render_html(result, outcomes, usage=unrelated)

    assert "per 1,000 requests</small>" in html
    assert "saved over" not in html
