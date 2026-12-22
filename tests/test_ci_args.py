"""The GitHub Action's command builder: inputs to `triage simulate` argv, and the run itself."""

import os
import sys

import pytest

from triage.ci import args
from triage.ci.args import ActionInputs, InputError, build_argv

BASE = ["simulate", "replay.jsonl", "--target", "claude-haiku-5-5"]
GATE = ["--yes", "--min-pass-rate", "0.9", "--min-requests", "20", "--output-dir", "triage-reports"]


def env(**values: str) -> dict[str, str]:
    """Action inputs as the action passes them; replay and targets filled in."""
    values.setdefault("REPLAY", "replay.jsonl")
    values.setdefault("TARGETS", "claude-haiku-5-5")
    return {f"TRIAGE_ACTION_{name}": value for name, value in values.items()}


def argv(**values: str) -> list[str]:
    return build_argv(ActionInputs.from_env(env(**values)))


@pytest.mark.parametrize(
    ("values", "extra"),
    [
        ({}, []),
        ({"REALTIME": "true"}, ["--realtime"]),
        ({"NO_JUDGE": "true"}, ["--no-judge"]),
        ({"REALTIME": "true", "NO_JUDGE": "true"}, ["--no-judge", "--realtime"]),
        ({"JUDGE_MODEL": "claude-opus-5-5"}, ["--judge-model", "claude-opus-5-5"]),
        ({"SAMPLE": "50"}, ["--sample", "50"]),
        (
            {"VOLUME": "ticket-routing=40000\n\n  summarise=1,000  \n"},
            ["--volume", "ticket-routing=40000", "--volume", "summarise=1,000"],
        ),
        (
            {"REALTIME": "True", "NO_JUDGE": "TRUE", "SAMPLE": "20", "VOLUME": "a=1"},
            ["--no-judge", "--realtime", "--sample", "20", "--volume", "a=1"],
        ),
        ({"REALTIME": "false", "NO_JUDGE": "false", "SAMPLE": "", "VOLUME": ""}, []),
    ],
)
def test_each_input_combination(values, extra):
    assert argv(**values) == BASE + GATE + extra


def test_yes_and_min_pass_rate_are_always_passed():
    for values in ({}, {"NO_JUDGE": "true"}, {"REALTIME": "true", "SAMPLE": "5"}):
        built = argv(**values)
        assert "--yes" in built
        assert built[built.index("--min-pass-rate") + 1] == "0.9"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0.95", "0.95"), ("1", "1"), ("0", "0"), (" 0.8 ", "0.8")],
)
def test_min_pass_rate_is_passed_through(raw, expected):
    built = argv(MIN_PASS_RATE=raw)
    assert built[built.index("--min-pass-rate") + 1] == expected


@pytest.mark.parametrize(("raw", "expected"), [("", "20"), ("50", "50"), (" 1 ", "1")])
def test_min_requests_is_passed_through_with_a_default_of_20(raw, expected):
    built = argv(MIN_REQUESTS=raw)
    assert built[built.index("--min-requests") + 1] == expected


def test_the_action_default_matches_the_cli_default():
    from triage.simulate.stats import DEFAULT_MIN_REQUESTS

    assert args.DEFAULT_MIN_REQUESTS == DEFAULT_MIN_REQUESTS


@pytest.mark.parametrize(
    "targets",
    [
        "claude-haiku-5-5 claude-sonnet-5-5",
        "claude-haiku-5-5\nclaude-sonnet-5-5\n",
        "  claude-haiku-5-5,claude-sonnet-5-5  ",
    ],
)
def test_targets_split_on_spaces_newlines_and_commas(targets):
    built = argv(TARGETS=targets)
    assert built[2:6] == ["--target", "claude-haiku-5-5", "--target", "claude-sonnet-5-5"]


def test_replay_glob_and_output_dir_are_single_arguments():
    built = argv(REPLAY="logs/replay *.jsonl", OUTPUT_DIR="out dir/reports")
    assert built[1] == "logs/replay *.jsonl"
    assert built[built.index("--output-dir") + 1] == "out dir/reports"


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"REPLAY": ""}, "replay is required"),
        ({"TARGETS": "  \n "}, "targets is required"),
        ({"REALTIME": "yes"}, "realtime must be true or false"),
        ({"NO_JUDGE": "1"}, "no-judge must be true or false"),
        ({"SAMPLE": "abc"}, "sample must be a whole number"),
        ({"SAMPLE": "0"}, "sample:"),
        ({"MIN_PASS_RATE": "high"}, "min-pass-rate must be a number"),
        ({"MIN_PASS_RATE": "1.5"}, "min-pass-rate:"),
        ({"MIN_REQUESTS": "many"}, "min-requests must be a whole number"),
        ({"MIN_REQUESTS": "0"}, "min-requests:"),
        ({"MIN_REQUESTS": "2.5"}, "min-requests must be a whole number"),
        ({"VOLUME": "ticket-routing"}, "volume lines must be FEATURE=N"),
        ({"VOLUME": "=40"}, "volume lines must be FEATURE=N"),
        ({"NO_JUDGE": "true", "JUDGE_MODEL": "claude-opus-5-5"}, "not both"),
    ],
)
def test_bad_inputs_are_rejected_with_the_input_name(values, message):
    with pytest.raises(InputError, match=message):
        ActionInputs.from_env(env(**values))


def test_main_rejects_bad_inputs_before_running(monkeypatch, capsys):
    monkeypatch.setattr(args, "run", lambda *a: pytest.fail("must not run"))
    code = args.main({**env(SAMPLE="0"), "ANTHROPIC_API_KEY": "sk-test"}, triage="triage")
    assert code == 2
    assert "::error" in capsys.readouterr().out


def test_main_refuses_an_empty_key(monkeypatch, capsys):
    monkeypatch.setattr(args, "run", lambda *a: pytest.fail("must not run"))
    assert args.main({**env(), "ANTHROPIC_API_KEY": " "}, triage="triage") == 2
    assert "anthropic-api-key is empty" in capsys.readouterr().out


def test_main_runs_triage_with_the_key_in_env_only(monkeypatch, capsys, tmp_path):
    calls = []

    def fake_run(command, log_path, child_env):
        calls.append((command, log_path, child_env))
        return 1  # the gate failed

    monkeypatch.setattr(args, "run", fake_run)
    key = "sk-ant-test-not-a-real-key"
    out = tmp_path / "reports"
    code = args.main(
        {**env(OUTPUT_DIR=str(out), REALTIME="true"), "ANTHROPIC_API_KEY": key},
        triage="/venv/bin/triage",
    )
    assert code == 1  # triage's own exit code fails the step
    ((command, log_path, child_env),) = calls
    assert command[0] == "/venv/bin/triage"
    assert command[1:] == argv(OUTPUT_DIR=str(out), REALTIME="true")
    assert key not in command
    assert child_env["ANTHROPIC_API_KEY"] == key
    assert log_path == out / args.LOG_NAME
    printed = capsys.readouterr().out
    assert "--realtime" in printed
    assert key not in printed


def test_run_streams_output_to_the_log_and_returns_the_exit_code(tmp_path, capsys):
    script = (
        "import os, sys\n"
        "print('Simulation results')\n"
        "print('below --min-pass-rate: claude-haiku-5-5 lower bound 0.438 < 0.9')\n"
        "print('encoding', os.environ['PYTHONIOENCODING'])\n"
        "sys.exit(1)\n"
    )
    log = tmp_path / "reports" / args.LOG_NAME
    code = args.run([sys.executable, "-c", script], log, dict(os.environ))
    assert code == 1
    text = log.read_text(encoding="utf-8")
    assert "below --min-pass-rate: claude-haiku-5-5" in text
    assert "encoding utf-8" in text
    assert "Simulation results" in capsys.readouterr().out


def test_main_reports_a_missing_triage_command(tmp_path, capsys):
    code = args.main(
        {**env(OUTPUT_DIR=str(tmp_path)), "ANTHROPIC_API_KEY": "sk-test"},
        triage=str(tmp_path / "no-such-triage"),
    )
    assert code == 1
    assert "could not run triage" in capsys.readouterr().out
