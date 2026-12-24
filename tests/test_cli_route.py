"""`triage route` end to end on a fake run folder: offline, no API client, no key."""

import json
import re
import subprocess
import sys
import tomllib

import pytest
from typer.testing import CliRunner

from tests.route_fakes import HAIKU, OPUS, synthetic_requests, write_run_folder
from triage.cli import app
from triage.route import runtime
from triage.route.models import load_route_file
from triage.simulate.models import CandidateOutcome

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)
    monkeypatch.chdir(tmp_path)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_route_end_to_end(tmp_path):
    run = tmp_path / "run"
    feature = "invoice-extraction"
    extra = [
        CandidateOutcome(task_id="t9000", feature=feature, model=HAIKU, status="errored"),
        CandidateOutcome(
            task_id="t0000", feature=feature, model=OPUS, status="succeeded", noise_floor=True
        ),
    ]
    write_run_folder(run, synthetic_requests(200, seed=2), extra=extra)
    out = tmp_path / "out"
    result = runner.invoke(app, ["route", str(run), "--folds", "3", "-o", str(out)])
    assert result.exit_code == 0, result.output
    text = _flat(result.output)
    assert "200 labelled requests" in text and "1 errored or ungraded" in text
    assert "Send " in text and "of invoice-extraction requests to Haiku 5.5" in text
    assert "held-out quality" in text and "->" in text
    assert "route.json sends " in text and "of the 200 labelled requests" in text

    envelope = load_route_file(out)
    assert envelope.feature == "invoice-extraction"
    assert envelope.original_model == OPUS and envelope.candidate_model == HAIKU
    assert envelope.labels.labelled == 200 and envelope.cv.folds == 3
    assert envelope.decision == "route" and envelope.prompt_version is None
    route = runtime.load_route(out / "route.json")
    hard = (
        "Extract the total and vendor from this invoice from Globex.\n"
        "Source: faded handwritten scan.\n2 x pallets, total $310.00"
    )
    assert runtime.choose(hard, route) == OPUS

    md = (out / "triage-route.md").read_text(encoding="utf-8")
    html = (out / "triage-route.html").read_text(encoding="utf-8")
    assert md.startswith("# Which requests can go to Haiku 5.5?")
    assert "Perfect router" in md and "Route everything" in md and "## Limits" in md
    assert "load_route" in md
    assert "<svg" in html and "Perfect router" in html and 'class="curve"' in html


def test_route_with_explicit_replay_and_candidate(tmp_path):
    run = tmp_path / "run"
    replay = write_run_folder(run, synthetic_requests(120, seed=4))
    moved = tmp_path / "elsewhere.jsonl"
    moved.write_text(replay.read_text(encoding="utf-8"), encoding="utf-8")
    replay.unlink()
    args = ["route", str(run), "--replay", str(moved), "--candidate", "haiku-5-5", "--folds", "2"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert (run / "route.json").exists()


def test_too_few_labels_is_refused_with_exit_2(tmp_path):
    run = tmp_path / "run"
    write_run_folder(run, synthetic_requests(60, seed=5))
    result = runner.invoke(app, ["route", str(run)])
    assert result.exit_code == 2, result.output
    text = _flat(result.output)
    assert "60 labelled requests" in text
    assert "refused" in text and "40 more labelled requests" in text
    assert not (run / "route.json").exists()


def test_missing_route_extra_prints_install_hint(tmp_path, monkeypatch):
    run = tmp_path / "run"
    write_run_folder(run, synthetic_requests(120, seed=6))
    # As if scikit-learn were not installed: every `import sklearn...` raises ImportError.
    for name in [m for m in sys.modules if m == "sklearn" or m.startswith("sklearn.")]:
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, "sklearn", None)
    for name in ("triage.route.evaluate", "triage.route.fit"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    result = runner.invoke(app, ["route", str(run)])
    assert result.exit_code == 1, result.output
    text = _flat(result.output)
    assert 'pip install "triage[route] @ git+' in text and "uv sync --extra route" in text
    assert "Traceback" not in text


def test_core_triage_runs_without_scikit_learn():
    code = (
        "import sys\n"
        "for name in ('sklearn', 'scipy'):\n"
        "    sys.modules[name] = None\n"
        "from triage.cli import app\n"
        "import triage.route\n"
        "from typer.testing import CliRunner\n"
        "r = CliRunner().invoke(app, ['--help'])\n"
        "assert r.exit_code == 0 and 'route' in r.output, r.output\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_unknown_folder_fails_cleanly(tmp_path):
    result = runner.invoke(app, ["route", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "no such folder" in result.output


def test_route_json_is_versioned(tmp_path):
    run = tmp_path / "run"
    write_run_folder(run, synthetic_requests(120, seed=7))
    assert runner.invoke(app, ["route", str(run), "--folds", "2"]).exit_code == 0
    raw = json.loads((run / "route.json").read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1 and raw["kind"] == "route" and raw["triage_version"]


def test_several_prompt_versions_need_a_choice(tmp_path):
    run = tmp_path / "run"
    write_run_folder(run, synthetic_requests(240, seed=3), prompt_versions=("v1", "v2"))
    refused = runner.invoke(app, ["route", str(run), "--folds", "2"])
    assert refused.exit_code == 1
    text = _flat(refused.output)
    assert "several prompt versions (v1, v2)" in text and "--prompt-version" in text
    assert not (run / "route.json").exists()

    result = runner.invoke(app, ["route", str(run), "--prompt-version", "v2", "--folds", "2"])
    assert result.exit_code == 0, result.output
    assert "invoice-extraction (prompt v2) on Haiku 5.5: 120 labelled requests" in _flat(
        result.output
    )
    envelope = load_route_file(run)
    assert envelope.prompt_version == "v2" and envelope.labels.labelled == 120
    assert "Prompt version: v2" in (run / "triage-route.md").read_text(encoding="utf-8")


def test_gateway_config_only_adds_lines_after_the_usual_output(tmp_path):
    run = tmp_path / "run"
    write_run_folder(run, synthetic_requests(200, seed=2))
    args = ["route", str(run), "--folds", "3"]
    usual = runner.invoke(app, args)
    result = runner.invoke(app, [*args, "--gateway-config"])
    assert usual.exit_code == result.exit_code == 0, result.output
    assert "routes = [" not in usual.output
    assert result.output.startswith(usual.output)
    added = result.output.removeprefix(usual.output)
    assert tomllib.loads(added) == {
        "tenants": {"CUSTOMER": {"routes": ["routes/invoice-extraction.json"]}}
    }
    assert str(run / "route.json") in added


def test_gateway_config_has_nothing_to_add_when_the_route_sends_nothing(tmp_path):
    run = tmp_path / "run"
    # Failures at random: no signal to learn, so route.json ships no threshold.
    write_run_folder(run, synthetic_requests(200, seed=1, hard_share=1.0, noise=0.5))
    result = runner.invoke(app, ["route", str(run), "--folds", "3", "--gateway-config"])
    assert result.exit_code == 0, result.output
    assert load_route_file(run).threshold is None
    assert "routes = [" not in result.output
    assert "No gateway config" in result.output
