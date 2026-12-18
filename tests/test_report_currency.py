"""The reports' $/£ switch: rate from pricing.yaml, amounts that carry their USD value."""

import re
from pathlib import Path

from tests.conftest import AUDIT_FIXTURES, M3_PRICING
from tests.simulate_fakes import make_outcome
from triage.audit import run_audit
from triage.ingest import load
from triage.pricing import PRICING_ENV_VAR, PricingTable
from triage.report import audit as audit_report
from triage.report import simulate as sim_report
from triage.simulate.summarize import summarize_simulation


def _simulation_html():
    outcomes = [make_outcome(f"t{i}", det=True, projected="0.002") for i in range(3)]
    return sim_report.render_html(summarize_simulation(outcomes, targets=["claude-sonnet-5-5"]))


def test_rate_and_date_come_from_pricing_yaml():
    fx = PricingTable.load().config.currency
    assert fx is not None and 0 < fx.gbp_per_usd < 1
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", fx.as_of)


def test_simulate_report_offers_the_switch_and_tags_amounts():
    html = _simulation_html()

    fx = PricingTable.load().config.currency
    assert f'data-gbp-per-usd="{fx.gbp_per_usd}"' in html
    assert 'data-currency="GBP"' in html
    assert re.search(r'<span class="money" data-usd="[0-9.]+">\$[0-9.,]+</span>', html)
    assert f"{fx.gbp_per_usd} GBP per USD" in html  # the rate is disclosed


def test_amounts_inside_charts_use_tspan_never_span(monkeypatch):
    monkeypatch.setenv(PRICING_ENV_VAR, str(M3_PRICING))
    result = run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, PricingTable.load())
    monkeypatch.delenv(PRICING_ENV_VAR)

    for html in (audit_report.render_html(result), _simulation_html()):
        for svg in re.findall(r"<svg\b.*?</svg>", html, re.DOTALL):
            assert "<span" not in svg  # an HTML span inside SVG breaks out of the chart


def test_no_switch_without_a_configured_rate(monkeypatch):
    monkeypatch.setenv(PRICING_ENV_VAR, str(M3_PRICING))  # test pricing has no currency block
    assert PricingTable.load().config.currency is None

    html = _simulation_html()

    assert "data-gbp-per-usd=" not in html
    assert 'data-currency="GBP"' not in html  # no switch button


def test_markdown_stays_plain_dollars():
    outcomes = [make_outcome(f"t{i}", det=True, projected="0.002") for i in range(3)]
    markdown = sim_report.render_markdown(
        summarize_simulation(outcomes, targets=["claude-sonnet-5-5"])
    )
    assert "<span" not in markdown and "$" in markdown


def test_shipped_pricing_yaml_has_the_currency_block():
    text = (Path(__file__).parents[1] / "pricing.yaml").read_text(encoding="utf-8")
    assert "currency:" in text and "gbp_per_usd:" in text


def test_the_writer_uses_the_rate_it_is_given_not_the_pricing_file(monkeypatch):
    monkeypatch.setenv(PRICING_ENV_VAR, str(M3_PRICING))  # this file has no rate at all
    outcomes = [make_outcome(f"t{i}", det=True, projected="0.002") for i in range(3)]
    result = summarize_simulation(outcomes, targets=["claude-sonnet-5-5"])
    rate = PricingTable.load(Path(__file__).resolve().parents[1] / "pricing.yaml").config.currency

    shown = sim_report.render_html(result, currency=rate)
    hidden = sim_report.render_html(result, currency=None)

    assert f'data-gbp-per-usd="{rate.gbp_per_usd}"' in shown
    assert 'data-currency="GBP"' not in hidden
