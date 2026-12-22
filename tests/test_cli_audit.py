"""Milestone 3 `triage audit <file>` command."""

import re
from decimal import Decimal

import pytest
from typer.testing import CliRunner

from tests.conftest import AUDIT_FIXTURES, M3_PRICING
from triage.cli import app
from triage.pricing import PRICING_ENV_VAR
from triage.report.format import usd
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
    assert "Nothing flagged" in (tmp_path / MD).read_text(encoding="utf-8")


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
    assert "Nothing flagged" in md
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


@pytest.mark.parametrize(
    ("flags", "verdict"), [((), "too_few"), (("--min-requests", "5"), "holds")]
)
def test_audit_with_too_few_simulated_requests_never_holds(
    tmp_path, switch_pricing, flags, verdict
):
    _write_sim(tmp_path / "sim", "summarise", n=5, passes=5)
    out = tmp_path / "out"
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"),
        *("-o", str(out), "--with-simulation", str(tmp_path / "sim")),
        *("--min-pass-rate", "0.8", *flags),
    )
    assert result.exit_code == 0, result.output
    saved = load_audit(out)
    rated = [s for s in saved.switch_candidates if s.evidence is not None]
    assert rated and rated[0].evidence.verdict == verdict
    md = (out / MD).read_text(encoding="utf-8")
    assert ("too few tested (5 of 20)" in md) == (verdict == "too_few")


def test_min_requests_needs_with_simulation(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--min-requests", "5")
    assert result.exit_code != 0
    assert "--with-simulation" in result.output
    assert not (tmp_path / MD).exists()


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


# ================================================================ --since/--until


def test_audit_since_long_ago_keeps_everything(tmp_path):
    bleed = str(AUDIT_FIXTURES / "bleed.jsonl")
    result = audit(bleed, "--output-dir", str(tmp_path), "--since", "2000-01-01")
    assert result.exit_code == 0, result.output
    saved = load_audit(tmp_path)
    assert usd(saved.total_spend) == "$1.75"
    assert saved.window is not None and saved.window.until is None
    md = (tmp_path / MD).read_text(encoding="utf-8")
    assert "Window: 2000-01-01 00:00 to latest (UTC)" in md
    assert "Window: 2000-01-01 00:00 to latest (UTC)" in (tmp_path / HTML).read_text("utf-8")


def test_audit_without_window_has_no_window_line(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "--output-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert "Window:" not in (tmp_path / MD).read_text(encoding="utf-8")
    assert "Window:" not in (tmp_path / HTML).read_text(encoding="utf-8")
    assert load_audit(tmp_path).window is None


def test_audit_future_since_gives_empty_report(tmp_path):
    bleed = str(AUDIT_FIXTURES / "bleed.jsonl")
    result = audit(bleed, "--output-dir", str(tmp_path), "--since", "2999-01-01")
    assert result.exit_code == 0, result.output
    md = (tmp_path / MD).read_text(encoding="utf-8")
    assert "$0.00" in md and "Nothing flagged" in md
    assert load_audit(tmp_path).rows == 0


def test_audit_window_warns_about_untimed_rows(tmp_path):
    log = tmp_path / "log.jsonl"
    log.write_text(
        '{"model": "test-flat", "input_tokens": 10, "timestamp": "2026-11-20T00:00:00Z"}\n'
        '{"model": "test-flat", "input_tokens": 10}\n',
        encoding="utf-8",
    )
    result = audit(str(log), "--output-dir", str(tmp_path), "--until", "2027-01-01")
    assert result.exit_code == 0, result.output
    assert "1 row without a timestamp excluded" in result.output
    assert "1 row without a timestamp was excluded" in (tmp_path / MD).read_text("utf-8")
    assert load_audit(tmp_path).excluded_untimed == 1


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--since", "last tuesday"], "cannot read time"),
        (["--until", "7y"], "cannot read time"),
        (["--since", "99999999999d"], "too far in the past"),
        (["--since", "2026-11-20", "--until", "2026-11-20"], "must be before"),
    ],
)
def test_audit_bad_window_fails_cleanly(tmp_path, args, message):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "--output-dir", str(tmp_path), *args)
    assert result.exit_code == 1
    assert message in result.output
    assert "Traceback" not in result.output
    assert not (tmp_path / MD).exists()


def test_ingest_window_filters_preview_counts():
    bleed = str(AUDIT_FIXTURES / "bleed.jsonl")
    everything = runner.invoke(app, ["ingest", bleed, "--since", "2000-01-01"])
    assert everything.exit_code == 0, everything.output
    assert "Window" in everything.output
    nothing = runner.invoke(app, ["ingest", bleed, "--since", "2999-01-01"])
    assert nothing.exit_code == 0, nothing.output
    empty_rows = re.compile(r"Rows\W+0\W*$", re.MULTILINE)
    assert empty_rows.search(nothing.output)
    assert not empty_rows.search(everything.output)


def test_ingest_bad_window_fails_cleanly():
    result = runner.invoke(app, ["ingest", str(AUDIT_FIXTURES / "bleed.jsonl"), "--since", "x"])
    assert result.exit_code == 1
    assert "cannot read time" in result.output


# --------------------------------------------------------------------------- CI gate


def test_gate_breach_exits_1_after_writing_reports(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--max-savings", "0")
    assert result.exit_code == 1, result.output
    for name in (MD, HTML, JSON):
        assert (tmp_path / name).is_file()
    assert "--max-savings" in result.output
    assert "summarise instructions" in result.output


def test_gate_just_over_exact_savings_is_a_breach(tmp_path):
    first = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path))
    assert first.exit_code == 0, first.output
    savings = load_audit(tmp_path).total_estimated_savings
    at = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--max-savings", str(savings)
    )
    assert at.exit_code == 0, at.output
    under = str(savings - Decimal("0.000000000001"))
    over = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--max-savings", under)
    assert over.exit_code == 1, over.output


def test_gate_huge_limits_exit_0(tmp_path):
    result = audit(
        str(AUDIT_FIXTURES / "bleed.jsonl"),
        "-o",
        str(tmp_path),
        "--max-savings",
        "1000000",
        "--max-spend",
        "1000000",
        "--max-switch-savings",
        "1000000",
    )
    assert result.exit_code == 0, result.output
    assert "gate:" not in result.output


def test_gate_max_spend_breach(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--max-spend", "$1")
    assert result.exit_code == 1, result.output
    assert "--max-spend" in result.output


@pytest.mark.parametrize("bad", ["abc", "-1"])
def test_gate_rejects_invalid_limits(tmp_path, bad):
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(tmp_path), "--max-savings", bad)
    assert result.exit_code != 0
    assert "--max-savings" in result.output
    assert not (tmp_path / MD).exists()  # rejected before any work


def test_gate_clean_fixture_passes_a_zero_limit(tmp_path):
    result = audit(str(AUDIT_FIXTURES / "clean.jsonl"), "-o", str(tmp_path), "--max-savings", "0")
    assert result.exit_code == 0, result.output
    assert (tmp_path / MD).is_file()


def test_several_simulation_runs_each_add_their_own_features(tmp_path, switch_pricing):
    """Runs that tested different features combine; each keeps its own verdict."""
    _write_sim(tmp_path / "a", "summarise", n=50, passes=49)
    _write_sim(tmp_path / "b", "classify", n=50, passes=10)
    out = tmp_path / "out"
    with_both = ["--with-simulation", str(tmp_path / "a"), "--with-simulation", str(tmp_path / "b")]

    bar = ["--min-pass-rate", "0.8"]
    result = audit(str(AUDIT_FIXTURES / "bleed.jsonl"), "-o", str(out), *with_both, *bar)

    assert result.exit_code == 0, result.output
    saved = load_audit(out)
    verdicts = {s.feature: s.evidence.verdict for s in saved.switch_candidates if s.evidence}
    assert verdicts.get("summarise") == "holds"
    if "classify" in {s.feature for s in saved.switch_candidates}:
        assert verdicts.get("classify") == "below"
    assert str(tmp_path / "a") in saved.simulation_source
    assert str(tmp_path / "b") in saved.simulation_source
