"""`triage report`: rebuild the simulate reports from a saved run, with no client at all.

The saved run comes from `triage simulate` against the fake Batch API, so these tests also
cover the outcomes file the paid command writes.
"""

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
from triage.report.outcomes_out import OUTCOMES_JSONL, load_outcomes, load_outcomes_file

REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"
VALID_TASKS = 4
MD, HTML = "triage-simulate.md", "triage-simulate.html"

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)
    monkeypatch.chdir(tmp_path)


def _haiku_misses(custom_id, params):
    """Haiku answers text tasks off the point and the judge fails those answers, so the
    report has failure examples (with rationales) to compare."""
    if is_judge_request(params):
        if "haiku says" in json.dumps(params.get("messages")):
            return succeeded(
                params["model"], text_block(verdict_json(False, 2, "misses the point"))
            )
        return default_responder(custom_id, params)
    if params["model"] == HAIKU and not params.get("tools"):
        return succeeded(HAIKU, text_block("haiku says: something else"))
    return fixture_perfect_responder(custom_id, params)


def _paid_run(monkeypatch, out: Path, *extra: str):
    client = FakeAnthropic(_haiku_misses)
    install_client(monkeypatch, client)
    result = runner.invoke(
        app, ["simulate", str(REPLAY), "-m", SONNET, "-m", HAIKU, "-o", str(out), *extra]
    )
    assert result.exit_code == 0, result.output
    return result


def _report(*args: str):
    return runner.invoke(app, ["report", *args])


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- simulate writes it


def test_paid_run_writes_one_outcome_per_task_and_model(monkeypatch, tmp_path):
    out = tmp_path / "run"
    result = _paid_run(monkeypatch, out)

    saved = load_outcomes_file(out)
    assert len(saved.outcomes) == VALID_TASKS * 2
    assert {o.model for o in saved.outcomes} == {SONNET, HAIKU}
    assert saved.header.judge_model == load_simulation(out).judge_model == OPUS
    assert any(o.judge is not None and not o.judge.passed for o in saved.outcomes)
    assert all(o.response is not None for o in saved.outcomes)
    assert OUTCOMES_JSONL in result.output


def test_no_json_still_writes_the_outcomes(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path, "--no-json")

    assert not (tmp_path / SIMULATE_JSON).exists()
    assert len(load_outcomes(tmp_path)) == VALID_TASKS * 2


def test_no_outcomes_skips_them(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path, "--no-outcomes")

    assert (tmp_path / SIMULATE_JSON).is_file()
    assert not (tmp_path / OUTCOMES_JSONL).exists()


# --------------------------------------------------------------------------- report rebuilds it


@pytest.mark.parametrize(
    "flags",
    [[], ["--min-pass-rate", "0.04", "--volume", "summarise=40,000"]],
    ids=["defaults", "bar-and-volume"],
)
def test_report_rebuilds_the_same_reports_without_a_client(monkeypatch, tmp_path, flags):
    run_dir, rebuilt = tmp_path / "run", tmp_path / "rebuilt"
    _paid_run(monkeypatch, run_dir, *flags)
    attempts = forbid_client(monkeypatch)

    result = _report(str(run_dir), "--replay", str(REPLAY), "-o", str(rebuilt), *flags)

    assert result.exit_code == 0, result.output
    assert attempts == []
    assert "misses the point" in _read(run_dir / HTML)  # failure examples are compared too
    assert _read(rebuilt / HTML) == _read(run_dir / HTML)
    assert _read(rebuilt / MD) == _read(run_dir / MD)
    assert not (rebuilt / SIMULATE_JSON).exists()  # only md and html are rebuilt
    assert not (rebuilt / OUTCOMES_JSONL).exists()


def test_report_without_replay_still_renders_in_place(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path)
    before = _read(tmp_path / SIMULATE_JSON)
    (tmp_path / HTML).unlink()
    attempts = forbid_client(monkeypatch)

    result = _report(str(tmp_path))

    assert result.exit_code == 0, result.output
    assert attempts == []
    assert "Haiku 5.5" in _read(tmp_path / HTML)
    assert _read(tmp_path / SIMULATE_JSON) == before


def test_report_changes_the_bar(monkeypatch, tmp_path):
    run_dir = tmp_path / "run"
    _paid_run(monkeypatch, run_dir)
    forbid_client(monkeypatch)

    result = _report(str(run_dir), "--min-pass-rate", "0.25", "-o", str(tmp_path / "low"))

    assert result.exit_code == 0, result.output
    assert _read(tmp_path / "low" / HTML) != _read(run_dir / HTML)
    assert "25%" in _read(tmp_path / "low" / MD)


def test_report_accepts_the_json_file_itself(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path)
    forbid_client(monkeypatch)

    assert _report(str(tmp_path / SIMULATE_JSON)).exit_code == 0


# --------------------------------------------------------------------------- bad input


def test_missing_folder_is_a_clean_error(tmp_path):
    result = _report(str(tmp_path / "nope"))

    assert result.exit_code == 1
    assert "no such folder" in result.output


def test_missing_outcomes_says_so(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path, "--no-outcomes")

    result = _report(str(tmp_path))

    assert result.exit_code == 1
    assert "no triage outcomes file" in result.output
    assert "Traceback" not in result.output


def test_missing_summary_json_says_so(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path, "--no-json")

    result = _report(str(tmp_path))

    assert result.exit_code == 1
    assert "no triage simulate JSON" in result.output


def test_corrupt_outcomes_is_a_clean_error(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path)
    (tmp_path / OUTCOMES_JSONL).write_text("{not json\n", encoding="utf-8")

    result = _report(str(tmp_path))

    assert result.exit_code == 1
    assert "invalid header line" in result.output


def test_outcomes_from_another_run_are_refused(monkeypatch, tmp_path):
    first, second = tmp_path / "a", tmp_path / "b"
    _paid_run(monkeypatch, first)
    install_client(monkeypatch, FakeAnthropic(fixture_perfect_responder))
    result = runner.invoke(app, ["simulate", str(REPLAY), "-m", OPUS, "-o", str(second)])
    assert result.exit_code == 0, result.output
    (first / OUTCOMES_JSONL).write_bytes((second / OUTCOMES_JSONL).read_bytes())

    result = _report(str(first))

    assert result.exit_code == 1
    assert "different runs" in result.output


def test_missing_replay_file_is_a_clean_error(monkeypatch, tmp_path):
    _paid_run(monkeypatch, tmp_path)

    result = _report(str(tmp_path), "--replay", str(tmp_path / "gone.jsonl"))

    assert result.exit_code == 1
    assert "gone.jsonl" in result.output


@pytest.mark.parametrize("bad", ["summarise", "summarise=0", "=5"])
def test_bad_volume_is_a_usage_error(tmp_path, bad):
    assert _report(str(tmp_path), "--volume", bad).exit_code == 2
