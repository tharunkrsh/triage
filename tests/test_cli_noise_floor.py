"""`triage simulate --noise-floor` and `triage report` end to end, against the fake Batch API."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.simulate_fakes import (
    FakeAnthropic,
    default_responder,
    fixture_perfect_responder,
    forbid_client,
    install_client,
    is_judge_request,
    succeeded,
    text_block,
    verdict_json,
)
from triage.cli import app
from triage.report.json_out import SIMULATE_JSON, load_simulation
from triage.report.outcomes_out import OUTCOMES_JSONL, load_outcomes_file

REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
SONNET, HAIKU, OPUS = "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"
VALID_TASKS = 4
MD, HTML = "triage-simulate.md", "triage-simulate.html"

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)
    monkeypatch.chdir(tmp_path)


def _drifting_opus(custom_id, params):
    """Opus answers the summary differently when asked again, and the judge fails it."""
    if is_judge_request(params):
        if "opus again" in json.dumps(params.get("messages")):
            return succeeded(params["model"], text_block(verdict_json(False, 2, "drifted")))
        return default_responder(custom_id, params)
    if params["model"] == OPUS and not params.get("tools"):
        return succeeded(OPUS, text_block("opus again: another summary"))
    return fixture_perfect_responder(custom_id, params)


def _simulate(*args: str):
    return runner.invoke(app, ["simulate", str(REPLAY), *args])


def _paid_run(monkeypatch, out: Path, *extra: str):
    install_client(monkeypatch, FakeAnthropic(_drifting_opus))
    result = _simulate("-m", SONNET, "-m", HAIKU, "--noise-floor", "-o", str(out), *extra)
    assert result.exit_code == 0, result.output
    return result


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- estimate


def test_dry_run_labels_the_noise_floor_and_never_builds_a_client(monkeypatch):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", HAIKU, "--noise-floor", "--dry-run")

    assert result.exit_code == 0, result.output
    assert attempts == []
    assert "noise floor judge" in result.output
    assert result.output.count("noise floor ") >= 3  # Opus, Sonnet 4.6 and Haiku originals
    assert "Noise floor: 8 extra requests" in result.output
    assert "Dry run: nothing was submitted." in result.output


def test_realtime_warning_names_the_noise_floor_share(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", HAIKU, "--noise-floor", "--realtime", "--dry-run")

    assert result.exit_code == 0, result.output
    assert "for the noise floor" in " ".join(result.output.split())


def test_without_the_flag_nothing_mentions_a_noise_floor(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", HAIKU, "--dry-run")

    assert "noise floor" not in result.output.lower()


# --------------------------------------------------------------------------- paid run


def test_paid_run_reports_the_noise_floor_apart_from_the_candidates(monkeypatch, tmp_path):
    result = _paid_run(monkeypatch, tmp_path)
    output = " ".join(result.output.split())

    summary = load_simulation(tmp_path)
    assert summary.targets == [SONNET, HAIKU]
    assert summary.judge_model == OPUS  # Sonnet is tested; the noise floor doesn't change it
    assert {r.model for r in summary.overall} == {SONNET, HAIKU}
    assert all(r.model in (SONNET, HAIKU) for r in summary.summaries)
    floors = {r.feature: r for r in summary.noise_floor}
    assert floors["summarise"].model == OPUS and floors["summarise"].passes == 0
    assert floors["extract"].model == "claude-sonnet-4-6"

    saved = load_outcomes_file(tmp_path)
    assert len(saved.outcomes) == VALID_TASKS * 3
    assert sum(o.noise_floor for o in saved.outcomes) == VALID_TASKS

    assert "Noise floor (your current model against itself; the bar stays):" in output
    assert "Opus 5.5 agrees with itself 0% of the time" in output
    assert "may be lenient" in output  # the Opus judge graded Opus's own replays
    markdown = _read(tmp_path / MD)
    assert "## Noise floor" in markdown
    assert "drifted" not in markdown  # noise-floor misses are not failure examples
    assert "→ Opus 5.5" not in markdown  # an original model is never offered as a switch
    assert "→ Sonnet 4.6" not in markdown


def test_report_rebuilds_noise_floor_reports_byte_for_byte(monkeypatch, tmp_path):
    run_dir, rebuilt = tmp_path / "run", tmp_path / "rebuilt"
    _paid_run(monkeypatch, run_dir)
    attempts = forbid_client(monkeypatch)

    result = runner.invoke(
        app, ["report", str(run_dir), "--replay", str(REPLAY), "-o", str(rebuilt)]
    )

    assert result.exit_code == 0, result.output
    assert attempts == []
    assert "Noise floor" in result.output
    assert _read(rebuilt / MD) == _read(run_dir / MD)
    assert _read(rebuilt / HTML) == _read(run_dir / HTML)


def test_report_refuses_noise_floor_outcomes_without_a_noise_floor_summary(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path)
    envelope = json.loads(_read(tmp_path / SIMULATE_JSON))
    envelope["result"]["noise_floor"] = []
    (tmp_path / SIMULATE_JSON).write_text(json.dumps(envelope), encoding="utf-8")

    result = runner.invoke(app, ["report", str(tmp_path)])

    assert result.exit_code == 1
    assert "noise floor" in result.output
    assert OUTCOMES_JSONL in result.output
