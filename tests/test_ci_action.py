"""`action.yml` and the example workflow, checked statically (GitHub Actions can't run here).

The run step's environment is fed through `triage.ci.args` exactly as the runner would fill
it in, so these tests also pin the argv each example job produces.
"""

import re
from pathlib import Path

import pytest
import yaml

from triage.ci.args import (
    DEFAULT_MIN_PASS_RATE,
    DEFAULT_MIN_REQUESTS,
    DEFAULT_OUTPUT_DIR,
    ActionInputs,
    build_argv,
)

ROOT = Path(__file__).resolve().parents[1]
ACTION = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
WORKFLOW = yaml.safe_load((ROOT / "examples/github-workflow.yml").read_text(encoding="utf-8"))
INPUTS = ACTION["inputs"]
STEPS = ACTION["runs"]["steps"]

EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")
INPUT_REF = re.compile(r"^inputs\.([\w-]+)$")
MAJOR_TAG = re.compile(r"^[\w.-]+/[\w.-]+@v\d+$")
RELEASE_OR_SHA = re.compile(r"^[\w.-]+/[\w.-]+@(v\d+(\.\d+){0,2}|[0-9a-f]{40})$")


def step(step_id: str) -> dict:
    return next(s for s in STEPS if s.get("id") == step_id)


def step_named(name: str) -> dict:
    return next(s for s in STEPS if s.get("name") == name)


def expressions(value) -> list[str]:
    """Every `${{ ... }}` expression inside a YAML value, recursively."""
    if isinstance(value, dict):
        return [e for v in value.values() for e in expressions(v)]
    if isinstance(value, list):
        return [e for v in value for e in expressions(v)]
    return EXPRESSION.findall(value) if isinstance(value, str) else []


def as_input(value) -> str:
    """What the runner hands the action: YAML true/false become the strings "true"/"false"."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def argv_for(with_values: dict) -> list[str]:
    """The `triage` argv the run step builds for a `with:` block."""
    env = {}
    for name, value in step("simulate")["env"].items():
        (expr,) = EXPRESSION.findall(value)
        if match := INPUT_REF.match(expr):
            key = match[1]
            env[name] = as_input(with_values.get(key, INPUTS[key].get("default", "")))
    return build_argv(ActionInputs.from_env(env))


def jobs() -> dict:
    return WORKFLOW["jobs"]


def action_step(job: dict) -> dict:
    (found,) = [s for s in job["steps"] if s.get("uses", "").startswith("tharunkrsh/triage@")]
    return found


def test_metadata_and_branding():
    assert ACTION["name"] == "triage simulate gate"
    assert ACTION["branding"]["icon"] and ACTION["branding"]["color"]
    assert ACTION["runs"]["using"] == "composite"


@pytest.mark.parametrize("name", ["replay", "targets", "anthropic-api-key"])
def test_required_inputs(name):
    assert INPUTS[name]["required"] is True
    assert "default" not in INPUTS[name]


def test_optional_inputs_and_defaults_match_the_command_builder():
    for name in (
        "min-pass-rate",
        "min-requests",
        "judge-model",
        "no-judge",
        "realtime",
        "sample",
        "volume",
    ):
        assert INPUTS[name]["required"] is False
    for name in ("output-dir", "python-version", "triage-version", "artifact-name"):
        assert INPUTS[name]["required"] is False
    assert float(INPUTS["min-pass-rate"]["default"]) == DEFAULT_MIN_PASS_RATE
    assert int(INPUTS["min-requests"]["default"]) == DEFAULT_MIN_REQUESTS
    assert INPUTS["output-dir"]["default"] == DEFAULT_OUTPUT_DIR
    assert INPUTS["no-judge"]["default"] == "false"
    assert INPUTS["realtime"]["default"] == "false"
    assert INPUTS["python-version"]["default"] == "3.12"
    assert INPUTS["triage-version"]["default"] == ""  # the action's own source


def test_every_input_reference_exists_and_every_input_is_used():
    used = {INPUT_REF.match(e)[1] for e in expressions(STEPS) if INPUT_REF.match(e)}
    assert used == set(INPUTS)


def test_run_scripts_never_interpolate_expressions():
    """Inputs reach the shell only through env, so no input can inject shell code."""
    for s in STEPS:
        if "run" in s:
            assert "${{" not in s["run"], s["name"]
            assert s["shell"] == "bash"


def test_run_step_passes_yes_and_min_pass_rate():
    run = step("simulate")
    assert "$GITHUB_ACTION_PATH/src/triage/ci/args.py" in run["run"]
    assert (ROOT / "src/triage/ci/args.py").is_file()
    built = argv_for({"replay": "replay.jsonl", "targets": "claude-haiku-5-5"})
    assert built[:4] == ["simulate", "replay.jsonl", "--target", "claude-haiku-5-5"]
    assert "--yes" in built
    assert built[built.index("--min-pass-rate") + 1] == "0.9"
    assert built[built.index("--min-requests") + 1] == "20"
    assert "continue-on-error" not in run  # a failed gate must fail the job


def test_api_key_is_only_passed_through_env():
    refs = []
    for s in STEPS:
        for where, value in s.items():
            for expr in expressions(value):
                if expr == "inputs.anthropic-api-key":
                    refs.append((s.get("id"), where))
    assert refs == [("simulate", "env")]
    assert step("simulate")["env"]["ANTHROPIC_API_KEY"] == "${{ inputs.anthropic-api-key }}"
    for s in STEPS:
        assert "ANTHROPIC_API_KEY" not in s.get("run", "")


def test_summary_and_artifact_steps_always_run():
    upload = next(s for s in STEPS if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "${{ inputs.output-dir }}"
    assert upload["with"]["name"] == "${{ inputs.artifact-name }}"
    summary = step_named("Write job summary")
    assert summary["if"] == "always()"
    assert "src/triage/ci/summary.py" in summary["run"]
    assert summary["env"]["TRIAGE_ACTION_OUTCOME"] == "${{ steps.simulate.outcome }}"
    assert STEPS.index(step("simulate")) < STEPS.index(summary) < STEPS.index(upload)


def test_action_uses_are_pinned_to_a_major_version():
    uses = [s["uses"] for s in STEPS if "uses" in s]
    assert {u.split("@")[0] for u in uses} == {
        "actions/setup-python",
        "astral-sh/setup-uv",
        "actions/upload-artifact",
    }
    for ref in uses:
        assert MAJOR_TAG.match(ref), ref


def test_install_uses_the_action_source_by_default():
    install = step("install")
    assert install["env"]["TRIAGE_ACTION_VERSION"] == "${{ inputs.triage-version }}"
    assert 'uv sync --project "$GITHUB_ACTION_PATH"' in install["run"]
    assert "--frozen" in install["run"] and "--no-dev" in install["run"]
    assert 'echo "bin=' in install["run"]


# The example workflow -------------------------------------------------------------------


def test_example_triggers_on_prompt_changes_and_a_schedule():
    on = WORKFLOW.get("on", WORKFLOW.get(True))  # PyYAML reads a bare `on` key as True
    assert "prompts/**" in on["pull_request"]["paths"]
    assert on["schedule"]


def test_example_uses_are_pinned():
    for job in jobs().values():
        for s in job["steps"]:
            if "uses" in s:
                assert RELEASE_OR_SHA.match(s["uses"]), s["uses"]


def test_example_passes_every_required_input_and_the_key_from_secrets():
    required = {name for name, spec in INPUTS.items() if spec.get("required")}
    for job in jobs().values():
        given = action_step(job)["with"]
        assert required <= set(given)
        assert set(given) <= set(INPUTS)
        assert given["anthropic-api-key"] == "${{ secrets.ANTHROPIC_API_KEY }}"


def test_example_pull_request_job_is_the_cheap_fast_check():
    job = jobs()["pr-check"]
    assert "pull_request" in job["if"]
    assert argv_for(action_step(job)["with"]) == [
        "simulate",
        "replay/support-tickets.jsonl",
        "--target",
        "claude-haiku-5-5",
        "--yes",
        "--min-pass-rate",
        "0.9",
        "--min-requests",
        "20",
        "--output-dir",
        "triage-reports",
        "--no-judge",
        "--realtime",
        "--sample",
        "50",
    ]


def test_example_scheduled_job_is_the_full_judged_batch_run():
    job = jobs()["full-run"]
    built = argv_for(action_step(job)["with"])
    assert built.count("--target") == 2
    assert "--realtime" not in built and "--no-judge" not in built and "--sample" not in built
    assert built[built.index("--volume") + 1] == "ticket-routing=40000"
    names = {action_step(j)["with"]["artifact-name"] for j in jobs().values()}
    assert len(names) == len(jobs())  # unique artifact names per job


# The README's action section ---------------------------------------------------------------

HOSTED_JOB_LIMIT_MINUTES = 360  # GitHub-hosted runners stop every job here


def readme_action_section() -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    start = readme.index("### Gate pull requests in CI")
    return readme[start : readme.index("\n### ", start + 1)]


def readme_workflow() -> dict:
    (block,) = re.findall(r"```yaml\n(.*?)```", readme_action_section(), flags=re.S)
    return yaml.safe_load(block)


def test_readme_warns_that_prompt_only_changes_are_not_tested():
    on = readme_workflow().get("on", readme_workflow().get(True))
    paths = on["pull_request"]["paths"]
    assert any(not p.startswith("replay") for p in paths)  # it triggers on prompts too...
    section = " ".join(readme_action_section().split())
    # ...so it must say the replay file, not the prompt files, is what gets tested.
    assert "not your prompt files" in section
    assert "regenerate the replay file in the same pull request" in section
    assert "only on the replay file's path" in section


def test_timeouts_fit_github_hosted_runners():
    for workflow in (WORKFLOW, readme_workflow()):
        for job in workflow["jobs"].values():
            assert job["runs-on"].startswith("ubuntu-")
            assert job["timeout-minutes"] <= HOSTED_JOB_LIMIT_MINUTES


def test_readme_does_not_promise_a_longer_timeout_and_says_what_a_timeout_costs():
    section = " ".join(readme_action_section().split())
    assert "raise `timeout-minutes`" not in section
    assert f"{HOSTED_JOB_LIMIT_MINUTES} minutes" in section
    assert "billed but writes no reports" in section
    assert "cancel it in the Anthropic Console" in section
    assert "self-hosted runner" in section
