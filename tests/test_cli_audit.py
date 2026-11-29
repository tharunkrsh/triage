"""Milestone 3 `triage audit <file>` command."""

from decimal import Decimal

import pytest
from typer.testing import CliRunner

from tests.conftest import AUDIT_FIXTURES, M3_PRICING
from triage.cli import app
from triage.pricing import PRICING_ENV_VAR
from triage.report.builder import usd
from triage.report.json_out import load_audit, write_simulation_json
from triage.simulate.models import CandidateSummary, SimulationResult
from triage.simulate.stats import wilson_interval

runner = CliRunner()
MD = "triage-audit.md"
HTML = "triage-audit.html"
JSON = "triage-audit.json"


@pytest.fixture(autouse=True)
def _m3_pricing(monkeypatch):
    monkeypatch.setenv(PRICING_ENV_VAR, str(M3_PRICING))


def audit(*args: str):
    return runner.invoke(app, ["audit", *args])


def test_audit_writes_markdown_and_html(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "--output-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    md = (tmp_path / MD).read_text(encoding="utf-8")
    html = (tmp_path / HTML).read_text(encoding="utf-8")
    for text in (md, html):
        assert "$1.75" in text
        assert "550,000" in text
        assert "sha256:repeat-a" in text
        assert "req_cliff_over" in text
    # Terminal summary.
    assert "$1.75" in result.output
    assert MD in result.output and HTML in result.output


def test_audit_writes_json_by_default(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "--output-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert JSON in result.output
    saved = load_audit(tmp_path)
    assert usd(saved.total_spend) == "$1.75"
    assert saved.uncached_repeats


def test_audit_no_json_skips_the_json_report(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "--output-dir", str(tmp_path), "--no-json")
    assert result.exit_code == 0, result.output
    assert (tmp_path / MD).is_file()
    assert not (tmp_path / JSON).exists()
    assert JSON not in result.output


def test_audit_defaults_to_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = audit(str(AUDIT_FIXTURES / "clean.jsonl"))
    assert result.exit_code == 0, result.output
    assert (tmp_path / MD).is_file()
    assert (tmp_path / HTML).is_file()
    assert "No bleed findings" in (tmp_path / MD).read_text(encoding="utf-8")


def test_audit_console_export(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "console_aggregated.csv"), "--output-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    md = (tmp_path / MD).read_text(encoding="utf-8")
    assert "$17.25" in md
    assert "1,100,000" in md  # priority tokens
    assert "key_fast" in md


def test_audit_empty_file(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "empty.jsonl"), "--output-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    md = (tmp_path / MD).read_text(encoding="utf-8")
    assert "$0.00" in md
    assert "No bleed findings" in md
    assert (tmp_path / HTML).is_file()


def test_audit_missing_file(tmp_path):
    result = audit("nope.jsonl", "--output-dir", str(tmp_path))
    assert result.exit_code == 1
    assert "no such file" in result.output
    assert not (tmp_path / MD).exists()


def test_audit_listed_in_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "audit" in result.output


# ================================================================ aliases


def test_audit_aliases_file_and_flag(tmp_path):
    names = tmp_path / "names.yaml"
    names.write_text(
        "api_keys:\n  key_a: Prod backend\nworkspaces:\n  ws_2: Legal\n", encoding="utf-8"
    )
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"),
        "-o",
        str(tmp_path),
        "--aliases",
        str(names),
        "--alias",
        "key_b=Batch jobs",
    )
    assert result.exit_code == 0, result.output
    md = (tmp_path / MD).read_text(encoding="utf-8")
    for name in ("Prod backend", "Legal", "Batch jobs"):
        assert f"| {name} |" in md


@pytest.mark.parametrize("args", [("--alias", "no-equals"), ("--aliases", "missing.yaml")])
def test_audit_bad_aliases_fail_cleanly(tmp_path, args):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), *args)
    assert result.exit_code != 0
    assert "Traceback" not in result.output
    assert not (tmp_path / MD).exists()


# --------------------------------------------------------------------------- --with-simulation

# test-flat moves to test-cliff, so bleed.jsonl yields cheaper-model candidates.
_SWITCH_TARGETS = "top_n: 5\n  downgrade_targets:\n    test-flat: test-cliff"


@pytest.fixture
def switch_pricing(tmp_path, monkeypatch):
    p = tmp_path / "pricing.yaml"
    text = M3_PRICING.read_text(encoding="utf-8").replace("top_n: 5", _SWITCH_TARGETS)
    p.write_text(text, encoding="utf-8")
    monkeypatch.setenv(PRICING_ENV_VAR, str(p))


def _write_sim(directory, feature: str, *, n: int, passes: int):
    directory.mkdir(parents=True, exist_ok=True)
    row = CandidateSummary(
        feature=feature,
        prompt_version=None,
        model="test-cliff",
        n=n,
        passes=passes,
        pass_rate=wilson_interval(passes, n),
        sim_cost=Decimal(0),
        projected_cost_per_task=Decimal("0.001"),
        cost_per_success=None,
        logged_model="test-flat",
    )
    result = SimulationResult(targets=["test-cliff"], summaries=[row])
    return write_simulation_json(result, "replay.jsonl", directory)


def test_audit_with_simulation_adds_quality(tmp_path, switch_pricing):
    _write_sim(tmp_path / "sim", "summarise", n=50, passes=49)
    out = tmp_path / "out"
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"),
        "-o",
        str(out),
        "--with-simulation",
        str(tmp_path / "sim"),
        "--min-pass-rate",
        "0.8",
    )
    assert result.exit_code == 0, result.output
    md = (out / MD).read_text(encoding="utf-8")
    assert "| Quality |" in md
    assert "Quality evidence:" in md
    assert "quality holds" in md
    assert "n=50" in md
    assert "<th>Quality</th>" in (out / HTML).read_text(encoding="utf-8")
    saved = load_audit(out)
    rated = [s for s in saved.switch_candidates if s.evidence is not None]
    assert rated and rated[0].evidence.verdict == "holds"
    assert saved.simulation_source is not None
    assert "Switches with simulated quality" in result.output


def test_min_pass_rate_needs_with_simulation(tmp_path):
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--min-pass-rate", "0.5"
    )
    assert result.exit_code != 0
    assert "--with-simulation" in result.output
    assert not (tmp_path / MD).exists()


def test_with_simulation_bad_file(tmp_path):
    bad = tmp_path / "triage-simulate.json"
    bad.write_text('{"kind": "audit"}', encoding="utf-8")
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--with-simulation", str(bad)
    )
    assert result.exit_code == 1
    assert "error:" in result.output
    assert "Traceback" not in result.output


def test_with_simulation_missing_file(tmp_path):
    missing = tmp_path / "nowhere"
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--with-simulation", str(missing)
    )
    assert result.exit_code == 1
    assert "no triage simulate JSON" in result.output
