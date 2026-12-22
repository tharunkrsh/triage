"""`triage simulate` end to end against the fake Batch API.

Seam contract: the command builds the client with `batch.create_client`, so the fake replaces it
here. Planning and execution themselves are tested directly in test_simulate_run.py.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.simulate_fakes import (
    SAMPLING_PARAMS,
    FakeAnthropic,
    errored,
    fixture_perfect_responder,
    forbid_client,
    install_client,
    is_judge_request,
)
from triage.cli import app
from triage.pricing import PricingTable
from triage.report.format import usd
from triage.report.json_out import load_simulation
from triage.simulate import run
from triage.simulate.stats import wilson_interval

REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS_ID = "claude-opus-5-5"
VALID_TASKS = 4  # replay.jsonl also holds invalid rows
REPORTS = ("triage-simulate.md", "triage-simulate.html")
JSON_REPORT = "triage-simulate.json"

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)
    monkeypatch.chdir(tmp_path)


def _expected_plan(*targets, judge_model=run.AUTO_JUDGE):
    """The plan the CLI should be printing, computed directly."""
    return run.plan(
        str(REPLAY),
        list(targets),
        judge_model=judge_model,
        sample=None,
        seed=0,
        pricing=PricingTable.load(),
    )


def _client(monkeypatch, responder=fixture_perfect_responder) -> FakeAnthropic:
    client = FakeAnthropic(responder)
    install_client(monkeypatch, client)
    return client


def _simulate(*args, replay: Path = REPLAY):
    return runner.invoke(app, ["simulate", str(replay), *args])


def _reports_exist(directory: Path) -> bool:
    return all((directory / name).is_file() for name in REPORTS)


# --------------------------------------------------------------------------- dry run


def test_dry_run_needs_no_key_and_never_constructs_a_client(monkeypatch, tmp_path):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "-m", HAIKU, "--dry-run")

    assert result.exit_code == 0, result.output
    assert attempts == []
    cost = _expected_plan(SONNET, HAIKU).cost
    assert [line.requests for line in cost.lines] == [VALID_TASKS, VALID_TASKS, VALID_TASKS * 2]
    assert usd(cost.expected_usd) in result.output
    assert usd(cost.upper_bound_usd) in result.output
    assert "estimate" in result.output.lower()
    assert not any((tmp_path / name).exists() for name in (*REPORTS, JSON_REPORT))


def test_dry_run_reports_skipped_rows(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--dry-run")

    assert "warning" in result.output.lower()


def test_dry_run_does_not_apply_the_pass_rate_gate(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--dry-run", "--min-pass-rate", "0.99")

    assert result.exit_code == 0, result.output


# --------------------------------------------------------------------------- judge model


def test_judge_model_is_resolved_before_estimating(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--judge-model", "opus-5-5", "--dry-run")

    assert result.exit_code == 0, result.output
    assert "claude-opus-5-5" in result.output


def test_default_grader_is_never_a_tested_model(monkeypatch):
    forbid_client(monkeypatch)

    sonnet_tested = _simulate("-m", SONNET, "--dry-run")
    haiku_tested = _simulate("-m", HAIKU, "--dry-run")

    assert sonnet_tested.exit_code == 0 and haiku_tested.exit_code == 0
    assert "claude-opus-5-5" in sonnet_tested.output  # Sonnet is tested: Opus grades
    assert "claude-sonnet-5-5 *" in haiku_tested.output or "judge" in haiku_tested.output


@pytest.mark.parametrize("extra", [["--dry-run"], []], ids=["dry-run", "paid"])
def test_unknown_judge_model_fails_upfront(monkeypatch, tmp_path, extra):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--judge-model", "claude-nope", *extra)

    assert result.exit_code == 1, result.output
    assert "claude-nope" in result.output
    assert attempts == []
    assert not any((tmp_path / name).exists() for name in (*REPORTS, JSON_REPORT))


@pytest.mark.parametrize("extra", [[], ["--judge-model", "claude-nope"]])
def test_no_judge_ignores_the_judge_model(monkeypatch, extra):
    forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge", "--dry-run", *extra)

    assert result.exit_code == 0, result.output
    assert "candidate" in result.output
    assert "judge" not in result.output


def test_no_judge_submits_only_the_candidate_batch(monkeypatch):
    client = _client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge")

    assert result.exit_code == 0, result.output
    assert len(client.batches.create_calls) == 1
    assert not any(is_judge_request(r["params"]) for r in client.batches.requests)


# --------------------------------------------------------------------------- other input errors


@pytest.mark.parametrize("extra", [["--dry-run"], []], ids=["dry-run", "paid"])
def test_unknown_target_model_fails_upfront(monkeypatch, extra):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", "claude-nope", *extra)

    assert result.exit_code == 1, result.output
    assert "claude-nope" in result.output
    assert attempts == []


@pytest.mark.parametrize("content", [None, ""], ids=["missing", "empty"])
def test_unusable_replay_file_fails_without_a_client(monkeypatch, tmp_path, content):
    attempts = forbid_client(monkeypatch)
    path = tmp_path / "input.jsonl"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    result = _simulate("-m", SONNET, replay=path)

    assert result.exit_code == 1, result.output
    assert attempts == []


def test_a_target_model_is_required():
    assert _simulate("--dry-run").exit_code == 2


@pytest.mark.parametrize("value", ["-0.1", "1.5", "75"])
def test_min_pass_rate_must_be_a_proportion(monkeypatch, value):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--min-pass-rate", value)

    assert result.exit_code == 2
    assert attempts == []


# --------------------------------------------------------------------------- full run


def test_run_shows_the_estimate_before_spending(monkeypatch):
    client = _client(monkeypatch)

    def refuse(**kwargs):
        raise RuntimeError("stop at submission")

    monkeypatch.setattr(client.batches, "create", refuse)

    result = _simulate("-m", SONNET)

    assert result.exit_code != 0
    assert "replay failed: stop at submission" in result.output
    cost = _expected_plan(SONNET).cost
    assert usd(cost.expected_usd) in result.output
    assert usd(cost.upper_bound_usd) in result.output


def test_run_replays_judges_and_writes_reports(monkeypatch, tmp_path):
    client = _client(monkeypatch)
    out = tmp_path / "nested" / "out"

    result = _simulate("-m", "sonnet-5-5", "-m", HAIKU, "-o", str(out))

    assert result.exit_code == 0, result.output
    assert len(client.batches.create_calls) == 2  # candidates, then judge
    judged = [r for r in client.batches.requests if is_judge_request(r["params"])]
    assert len(judged) == VALID_TASKS * 2
    assert len(client.batches.requests) == VALID_TASKS * 4
    for request in client.batches.requests:
        assert SAMPLING_PARAMS.isdisjoint(request["params"])
    assert _reports_exist(out)
    markdown = (out / REPORTS[0]).read_text(encoding="utf-8")
    html = (out / REPORTS[1]).read_text(encoding="utf-8")
    for report in (markdown, html):
        assert "Sonnet 5.5" in report  # readable names; raw ids stay in the JSON
        assert "Haiku 5.5" in report
        assert REPLAY.name in report
    assert "<svg" in html
    saved = load_simulation(out)
    assert saved.targets == [SONNET, HAIKU]
    assert JSON_REPORT in result.output


def test_no_json_skips_the_json_report(monkeypatch, tmp_path):
    _client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge", "--no-json")

    assert result.exit_code == 0, result.output
    assert _reports_exist(tmp_path)
    assert not (tmp_path / JSON_REPORT).exists()


def test_reports_default_to_the_working_directory(monkeypatch, tmp_path):
    _client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge")

    assert result.exit_code == 0, result.output
    assert _reports_exist(tmp_path)


# --------------------------------------------------------------------------- pass-rate gate

# With --no-judge only the two deterministically checked fixture tasks are graded.
_LOW_2_OF_2 = wilson_interval(2, 2).low


@pytest.mark.parametrize(
    ("minimum", "code"),
    [
        (None, 0),
        (0.0, 0),
        (_LOW_2_OF_2, 0),
        (1.0, 0),  # 2 of 2 passed: the measured rate (100%) meets any bar
    ],
)
def test_min_pass_rate_gates_on_the_measured_pass_rate(monkeypatch, tmp_path, minimum, code):
    _client(monkeypatch)
    # Exactly the 2 graded tasks are required, so only the pass rate decides.
    args = [] if minimum is None else ["--min-pass-rate", repr(minimum), "--min-requests", "2"]

    result = _simulate("-m", SONNET, "--no-judge", *args)

    assert result.exit_code == code, result.output
    assert _reports_exist(tmp_path)


def test_gate_fails_if_any_target_is_below_and_still_writes_reports(monkeypatch, tmp_path):
    def respond(custom_id, params):
        if params["model"] == HAIKU:
            return errored()
        return fixture_perfect_responder(custom_id, params)

    _client(monkeypatch, respond)

    result = _simulate("-m", SONNET, "-m", HAIKU, "--no-judge", "--min-pass-rate", "0.1")

    assert result.exit_code == 1, result.output
    assert HAIKU in result.output
    assert _reports_exist(tmp_path)


def test_judged_run_gates_on_all_graded_tasks(monkeypatch):
    _client(monkeypatch)
    minimum = (_LOW_2_OF_2 + wilson_interval(4, 4).low) / 2  # needs all four graded

    result = _simulate("-m", SONNET, "--min-pass-rate", str(minimum), "--min-requests", "4")

    assert result.exit_code == 0, result.output


def test_too_few_graded_requests_fail_the_gate_and_say_how_many(monkeypatch, tmp_path):
    _client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge", "--min-pass-rate", "0.5")

    # 2 of 2 passed, but 2 graded requests are under the default minimum of 20.
    assert result.exit_code == 1, result.output
    assert f"too few tested: {SONNET} (2 of 20): grade at least 20 requests" in result.output
    assert "below --min-pass-rate" not in result.output
    assert _reports_exist(tmp_path)


def test_min_requests_without_a_bar_changes_the_report_not_the_exit_code(monkeypatch, tmp_path):
    _client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge", "--min-requests", "30")

    assert result.exit_code == 0, result.output
    md = (tmp_path / REPORTS[0]).read_text(encoding="utf-8")
    # One graded request per feature: each switch is too few tested, none passes.
    assert "Too few (1/30)" in md
    assert "**Not yet:**" in md
    assert "Switch " not in md


def test_min_requests_must_be_at_least_one(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--no-judge", "--min-requests", "0")

    assert result.exit_code == 2, result.output


def test_usage_turns_headline_savings_into_real_dollars(monkeypatch, tmp_path):
    _client(monkeypatch)
    usage = tmp_path / "usage.jsonl"
    usage.write_text(
        "".join(
            f'{{"timestamp": "2026-11-{day}T09:00:00Z", "model": "claude-opus-5-5", '
            f'"feature": "summarise", "input_tokens": 2000000, "output_tokens": 0}}\n'
            for day in (18, 24)
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"

    result = _simulate("-m", HAIKU, "--usage", str(usage), "-o", str(out))

    assert result.exit_code == 0, result.output
    html = (out / REPORTS[1]).read_text(encoding="utf-8")
    assert "saved over 18–24 Nov 2026 · about" in html  # with the monthly estimate


def test_unreadable_usage_fails_before_any_client(monkeypatch, tmp_path):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--usage", str(tmp_path / "missing.jsonl"))

    assert result.exit_code == 1
    assert "missing.jsonl" in result.output
    assert attempts == []


def test_a_grader_that_is_also_tested_is_refused(monkeypatch):
    attempts = forbid_client(monkeypatch)

    result = _simulate("-m", SONNET, "--judge-model", SONNET, "--dry-run")

    assert result.exit_code == 1
    assert "would grade its own answers" in " ".join(result.output.split())  # Rich wraps
    assert attempts == []


def test_an_explicit_separate_grader_is_kept(monkeypatch):
    forbid_client(monkeypatch)

    result = _simulate("-m", HAIKU, "--judge-model", OPUS_ID, "--dry-run")

    assert result.exit_code == 0, result.output
    assert OPUS_ID in result.output
