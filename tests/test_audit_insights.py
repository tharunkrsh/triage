"""Grouped findings, spend over time, model families and aliases in `run_audit`."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import AUDIT_FIXTURES
from tests.test_audit_bleed import T0, rec, repeats, table_with
from triage.audit import run_audit
from triage.ingest import load


def cliff(feature: str, tokens: int, at: datetime, key: str = "key_b"):
    return rec("test-cliff", input_tokens=tokens, feature=feature, timestamp=at, api_key_id=key)


# ================================================================ cliff groups


def test_cliff_requests_grouped_by_feature(m3_table):
    records = [
        cliff("classify", 100_001, T0),
        cliff("classify", 120_000, T0 + timedelta(days=2), key="key_c"),
        cliff("classify", 100_500, T0 + timedelta(days=2, hours=0, minutes=5)),
        cliff("extract", 150_000, T0 + timedelta(hours=5)),
        cliff("classify", 90_000, T0),  # under the threshold: not a finding
    ]
    result = run_audit(records, m3_table)
    assert len(result.haiku_cliff) == 4
    groups = {g.feature: g for g in result.cliff_groups}
    assert set(groups) == {"classify", "extract"}
    g = groups["classify"]
    assert g.requests == 3
    assert g.avg_prompt_tokens == round((100_001 + 120_000 + 100_500) / 3)
    assert g.api_keys == ["key_b", "key_c"]
    assert g.seen.first == T0 and g.seen.last == T0 + timedelta(days=2, minutes=5)
    assert g.seen.peak_hour == 9
    assert float(g.estimated_savings) == pytest.approx(
        sum(float(f.estimated_savings) for f in result.haiku_cliff if f.feature == "classify")
    )


def test_cliff_details_carry_feature_and_time(m3_table):
    (finding,) = run_audit([cliff("classify", 100_001, T0)], m3_table).haiku_cliff
    assert finding.feature == "classify" and finding.timestamp == T0


def test_cliff_without_feature_or_time(m3_table):
    result = run_audit([rec("test-cliff", input_tokens=100_001)], m3_table)
    (g,) = result.cliff_groups
    assert g.feature == "(unknown)"
    assert g.seen.first is None and g.seen.peak_hour is None


# ================================================================ max_tokens groups


def mt(max_tokens: int, output: int, feature: str = "chat", at: datetime = T0):
    return rec(output_tokens=output, max_tokens=max_tokens, feature=feature, timestamp=at)


def test_max_tokens_grouped_by_setting_with_suggestion(m3_table):
    # ratio 4: 4,000 > 4 * 100 flags; 4,000 > 4 * 1,500 does not. Headroom 2 (pricing.yaml).
    t = m3_table
    records = [mt(4_000, 100), mt(4_000, 200), mt(4_000, 1_500), mt(8_000, 100, feature="other")]
    groups = {(g.feature, g.max_tokens): g for g in run_audit(records, t).max_tokens_groups}
    g = groups[("chat", 4_000)]
    assert (g.requests, g.total_requests) == (2, 3)
    # The suggestion uses the largest output across *every* request with the setting.
    assert g.max_output_tokens == 1_500
    assert g.unused_tokens == 3_900 + 3_800
    assert g.suggested_max_tokens is None  # pricing_m3.yaml has no max_tokens_headroom


def test_suggestion_uses_configured_headroom(tmp_path):
    t = table_with(tmp_path, "top_n: 5", "top_n: 5\n  max_tokens_headroom: 2")
    records = [mt(4_000, 100), mt(4_000, 300), mt(1_000, 400)]
    groups = {g.max_tokens: g for g in run_audit(records, t).max_tokens_groups}
    assert groups[4_000].suggested_max_tokens == 600
    # No suggestion when it would not lower the setting (not flagged here anyway).
    assert 1_000 not in groups


def test_suggestion_omitted_when_not_lower(tmp_path):
    t = table_with(tmp_path, "top_n: 5", "top_n: 5\n  max_tokens_headroom: 10")
    (g,) = run_audit([mt(4_000, 500)], t).max_tokens_groups
    assert g.suggested_max_tokens is None  # 500 * 10 >= 4,000


# ================================================================ spend over time


@pytest.mark.parametrize(
    ("span", "unit"),
    [
        (timedelta(hours=5), "hour"),
        (timedelta(days=10), "day"),
        (timedelta(days=28), "day"),
        (timedelta(days=29), "week"),
        (timedelta(days=400), "week"),
    ],
)
def test_time_unit_follows_span(m3_table, span, unit):
    records = [rec(input_tokens=1_000, timestamp=T0), rec(input_tokens=1_000, timestamp=T0 + span)]
    assert run_audit(records, m3_table).time_unit == unit


def test_spend_over_time_by_family(m3_table):
    records = [
        rec("test-flat", input_tokens=1_000_000, timestamp=T0),
        rec("test-cliff", input_tokens=1_000, timestamp=T0 + timedelta(days=5)),
        rec("test-flat", input_tokens=1_000_000),  # no timestamp
    ]
    result = run_audit(records, m3_table)
    assert result.time_unit == "day"
    assert [(b.start.date(), b.family) for b in result.spend_over_time] == [
        (T0.date(), "test-flat"),
        ((T0 + timedelta(days=5)).date(), "test-cliff"),
    ]
    assert result.spend_over_time[0].start.tzinfo is not None
    assert float(result.untimed_spend) == pytest.approx(2.0)


def test_empty_audit_has_no_series(m3_table):
    result = run_audit([], m3_table)
    assert result.spend_over_time == [] and result.cliff_groups == result.max_tokens_groups == []
    assert result.concentration.by_family == []


# ================================================================ families


def test_concentration_by_family_merges_versions(real_table):
    records = [
        rec("claude-opus-5", input_tokens=1_000_000),
        rec("claude-opus-5-5", input_tokens=1_000_000),
        rec("claude-haiku-5-5", input_tokens=1_000_000),
    ]
    shares = run_audit(records, real_table).concentration.by_family
    assert [s.key for s in shares] == ["opus", "haiku"]
    assert sum(s.share for s in shares) == pytest.approx(1.0)


def test_concentration_by_family_groups_aliases_dated_and_old_style_ids(real_table):
    records = [
        rec("fable-5-2", input_tokens=1_000_000),  # alias of claude-fable-5-2
        rec("claude-sonnet-4-6", input_tokens=1_000_000),
        rec("claude-3-5-sonnet-20241022", input_tokens=1_000_000),  # old-style id
        rec("claude-3-haiku-20240307", input_tokens=1_000_000),
    ]
    assert {s.key for s in run_audit(records, real_table).concentration.by_family} == {
        "fable",
        "sonnet",
        "haiku",
    }


def test_family_of_non_claude_id_is_the_id(m3_table):
    result = run_audit([rec("test-flat", input_tokens=1, timestamp=T0)], m3_table)
    assert [s.key for s in result.concentration.by_family] == ["test-flat"]
    assert [b.family for b in result.spend_over_time] == ["test-flat"]


# ================================================================ aliases


def test_aliases_rename_and_merge_keys(m3_table):
    records = load(AUDIT_FIXTURES / "bleed.jsonl").records
    plain = run_audit(records, m3_table).concentration.by_api_key
    named = run_audit(records, m3_table, {"key_a": "Prod", "key_b": "Prod"}).concentration
    assert [s.key for s in named.by_api_key][0] == "Prod"
    assert float(named.by_api_key[0].spend) == pytest.approx(
        sum(float(s.spend) for s in plain if s.key in {"key_a", "key_b"})
    )


def test_aliases_name_workspaces_and_prompts(m3_table):
    records = repeats(3, workspace_id="ws_1", api_key_id="key_a", feature="chat")
    result = run_audit(records, m3_table, {"ws_1": "Legal", "sha256:p": "chat prompt v2"})
    assert [s.key for s in result.concentration.by_workspace] == ["Legal"]
    (finding,) = result.uncached_repeats
    assert finding.system_prompt_hash == "sha256:p"  # the raw id is kept for tracing
    assert finding.label == "chat prompt v2"
    assert finding.features == ["chat"] and finding.api_keys == ["key_a"]
    assert result.top_actions[0].subject == "chat prompt v2"


def test_uncached_seen_span(m3_table):
    (finding,) = run_audit(repeats(3, gap=timedelta(minutes=2)), m3_table).uncached_repeats
    assert finding.seen.first == T0
    assert finding.seen.last == T0 + timedelta(minutes=4)
    assert finding.seen.peak_hour == 9
    assert finding.seen.first.tzinfo == UTC


def test_peak_hour_ties_go_to_earliest(m3_table):
    records = [
        cliff("classify", 100_001, T0 + timedelta(hours=h)) for h in (5, 5, 2, 2, 7)
    ]  # 14:00 x2, 11:00 x2, 16:00 x1
    for _ in range(3):  # stable across runs, not an arbitrary tie-break
        (g,) = run_audit(records, m3_table).cliff_groups
        assert g.seen.peak_hour == 11
