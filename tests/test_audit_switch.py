"""Cheaper model candidates: repricing on `audit.downgrade_targets` and their reporting."""

from decimal import Decimal

import pytest
from typer.testing import CliRunner

from tests.conftest import AUDIT_FIXTURES, M3_PRICING
from tests.test_audit_bleed import rec, table_with
from triage.audit import run_audit
from triage.cli import app
from triage.ingest import load
from triage.models import UsageRecord
from triage.pricing import PRICING_ENV_VAR, PricingTable
from triage.report.builder import render_html, render_markdown

# test-flat ($2/$10 per MTok) moves to test-cliff ($1/$5, $5/$25 above 100k prompt tokens).
TARGETS = "top_n: 5\n  downgrade_targets:\n    test-flat: test-cliff"


@pytest.fixture
def switch_table(tmp_path) -> PricingTable:
    return table_with(tmp_path, "top_n: 5", TARGETS)


# ================================================================ repricing


def test_downgrade_cost_reprices_same_tokens(real_table):
    r = UsageRecord(model="claude-opus-5", input_tokens=1_000_000, output_tokens=100_000)
    d = real_table.downgrade_cost(r)
    assert d is not None
    assert d.target == "claude-sonnet-5-5"
    assert d.cost == Decimal(2) + Decimal(1)  # $2/MTok in, $10/MTok out
    assert not d.fast_dropped


def test_downgrade_cost_applies_target_cliff(real_table):
    r = UsageRecord(model="claude-sonnet-4-6", input_tokens=150_000)
    d = real_table.downgrade_cost(r)
    assert d is not None and d.target == "claude-haiku-5-5"
    assert d.cost == Decimal("0.075")  # Haiku 5.5's long-context rate: $0.50/MTok


def test_downgrade_drops_fast_mode_only_when_target_lacks_it(real_table):
    r = UsageRecord(model="claude-opus-5", input_tokens=1_000_000, speed="fast")
    d = real_table.downgrade_cost(r)
    assert d is not None and d.fast_dropped and d.cost == Decimal(2)
    fable = UsageRecord(model="claude-fable-5-2", input_tokens=1_000_000, speed="fast")
    d = real_table.downgrade_cost(fable)  # claude-opus-5-5 offers fast mode (2x)
    assert d is not None and not d.fast_dropped and d.cost == Decimal(8)


def test_no_target_for_cheapest_family(real_table):
    assert real_table.downgrade_cost(UsageRecord(model="claude-haiku-5-5", input_tokens=1)) is None


def test_no_targets_configured(m3_table):
    assert m3_table.downgrade_cost(rec(input_tokens=1)) is None
    assert run_audit([rec(input_tokens=1_000)], m3_table).switch_candidates == []


def test_unknown_target_rejected(tmp_path):
    with pytest.raises(ValueError, match="downgrade_targets.test-flat"):
        table_with(tmp_path, "top_n: 5", "top_n: 5\n  downgrade_targets:\n    test-flat: nope")


# ================================================================ candidates


def test_candidates_grouped_by_feature(switch_table):
    records = [
        rec(input_tokens=50_000, output_tokens=200, feature="chat"),
        rec(input_tokens=50_000, output_tokens=400, feature="chat"),
        rec(input_tokens=1_000_000, feature="tag", service_tier="priority"),  # $0 now: skipped
        rec("test-cliff", input_tokens=1_000_000, feature="tag"),  # no target for its family
    ]
    result = run_audit(records, switch_table)
    (c,) = result.switch_candidates
    assert (c.feature, c.model, c.target, c.requests, c.avg_output_tokens) == (
        "chat",
        "test-flat",
        "test-cliff",
        2,
        300,
    )
    assert float(c.current_cost) == pytest.approx(0.206)
    assert float(c.target_cost) == pytest.approx(0.103)
    assert c.saving_share == pytest.approx(0.5)
    assert result.total_switch_savings == c.estimated_savings


def test_candidate_skipped_when_target_costs_more(switch_table):
    # 200k prompt tokens: test-cliff's long-context rate ($5) beats test-flat's $2.
    assert run_audit([rec(input_tokens=200_000)], switch_table).switch_candidates == []


def test_aggregated_rows_count_their_requests(switch_table):
    agg = rec(input_tokens=1_000_000, output_tokens=1_000, request_count=10, feature="bulk")
    (c,) = run_audit([agg], switch_table).switch_candidates
    assert c.requests == 10 and c.avg_output_tokens == 100


def test_switch_savings_not_added_to_estimated_savings(switch_table):
    records = load(AUDIT_FIXTURES / "bleed.jsonl").records
    plain = run_audit(records, PricingTable.load(M3_PRICING))
    result = run_audit(records, switch_table)
    assert result.total_estimated_savings == plain.total_estimated_savings
    assert result.total_switch_savings > 0


def test_actions_include_untested_switches(switch_table):
    result = run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, switch_table)
    switches = [a for a in result.top_actions if a.detector == "model_switch"]
    assert switches and all(a.untested for a in switches)
    assert all(not a.untested for a in result.top_actions if a.detector != "model_switch")
    assert "test-cliff" in switches[0].detail


# ================================================================ rendering


def test_reports_show_candidates_as_untested(switch_table):
    result = run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, switch_table)
    html, md = render_html(result), render_markdown(result)
    assert "<h2>Cheaper model candidates</h2>" in html
    assert "Switch to cheaper models</div>" in html
    assert "## Cheaper model candidates" in md and "_(untested)_" in md
    assert "Savings can overlap" in md


def test_reports_omit_section_without_candidates(m3_table):
    result = run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, m3_table)
    assert "Cheaper model candidates" not in render_html(result)
    assert "Cheaper model candidates" not in render_markdown(result)


def test_fast_mode_note(real_table):
    records = [rec("claude-opus-5", input_tokens=10_000, speed="fast", feature="review")]
    md = render_markdown(run_audit(records, real_table))
    assert "(without fast mode)" in md


def test_cli_summary_row(tmp_path, monkeypatch):
    p = tmp_path / "pricing.yaml"
    p.write_text(M3_PRICING.read_text(encoding="utf-8").replace("top_n: 5", TARGETS), "utf-8")
    monkeypatch.setenv(PRICING_ENV_VAR, str(p))
    out = CliRunner().invoke(
        app, ["audit", str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path)]
    )
    assert out.exit_code == 0, out.output
    assert "Switch to cheaper models" in out.output
