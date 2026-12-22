"""The GitHub Action's `triage simulate` command: action inputs in, argv out, then run it.

`action.yml` hands every input over as a `TRIAGE_ACTION_*` environment variable, never
interpolated into the shell script, and the API key as `ANTHROPIC_API_KEY`, which this module
checks is set but never prints. The action runs it by path with the Python that has triage
installed:

    python -I src/triage/ci/args.py

The run's output is shown in the job log and copied to `triage-ci.log` in the output folder,
which the job summary step reads and the artifact keeps. The exit code is triage's own: 1 when
any target's pass rate is under `min-pass-rate` or it has fewer than `min-requests` graded
requests (after the reports are written), 2 for bad inputs.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

PREFIX = "TRIAGE_ACTION_"
LOG_NAME = "triage-ci.log"
KEY_VAR = "ANTHROPIC_API_KEY"
DEFAULT_MIN_PASS_RATE = 0.9
DEFAULT_MIN_REQUESTS = 20  # triage.simulate.stats.DEFAULT_MIN_REQUESTS; ci imports no triage
DEFAULT_OUTPUT_DIR = "triage-reports"


class InputError(ValueError):
    """An action input that can't become a valid `triage simulate` flag."""


class ActionInputs(BaseModel):
    """The action's inputs, parsed and checked."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    replay: str = Field(min_length=1)
    targets: tuple[str, ...] = Field(min_length=1)
    min_pass_rate: float = Field(DEFAULT_MIN_PASS_RATE, ge=0.0, le=1.0)
    min_requests: int = Field(DEFAULT_MIN_REQUESTS, ge=1)
    judge_model: str | None = None
    no_judge: bool = False
    realtime: bool = False
    sample: int | None = Field(None, ge=1)
    volumes: tuple[str, ...] = ()
    output_dir: str = Field(DEFAULT_OUTPUT_DIR, min_length=1)

    @model_validator(mode="after")
    def _one_grading_choice(self) -> ActionInputs:
        if self.no_judge and self.judge_model:
            raise ValueError("set judge-model or no-judge, not both")
        return self

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> ActionInputs:
        """Read the `TRIAGE_ACTION_*` variables; empty means the input's default."""

        def raw(name: str) -> str:
            return env.get(PREFIX + name, "").strip()

        for name in ("REPLAY", "TARGETS"):
            if not raw(name):
                raise InputError(f"{name.lower()} is required")
        fields: dict[str, object] = {
            "replay": raw("REPLAY"),
            "targets": tuple(raw("TARGETS").replace(",", " ").split()),
            "no_judge": _flag(raw("NO_JUDGE"), "no-judge"),
            "realtime": _flag(raw("REALTIME"), "realtime"),
            "volumes": _volumes(raw("VOLUME")),
        }
        if rate := raw("MIN_PASS_RATE"):
            fields["min_pass_rate"] = _number(rate, float, "min-pass-rate")
        if least := raw("MIN_REQUESTS"):
            fields["min_requests"] = _number(least, int, "min-requests")
        if judge := raw("JUDGE_MODEL"):
            fields["judge_model"] = judge
        if sample := raw("SAMPLE"):
            fields["sample"] = _number(sample, int, "sample")
        if output_dir := raw("OUTPUT_DIR"):
            fields["output_dir"] = output_dir
        try:
            return cls.model_validate(fields)
        except ValidationError as exc:
            raise InputError(_describe(exc)) from exc


def _flag(value: str, name: str) -> bool:
    if value.lower() in ("", "false"):
        return False
    if value.lower() == "true":
        return True
    raise InputError(f"{name} must be true or false, got {value!r}")


def _number[N: (int, float)](value: str, kind: type[N], name: str) -> N:
    try:
        return kind(value)
    except ValueError:
        noun = "a whole number" if kind is int else "a number"
        raise InputError(f"{name} must be {noun}, got {value!r}") from None


def _volumes(value: str) -> tuple[str, ...]:
    lines = tuple(line.strip() for line in value.splitlines() if line.strip())
    for line in lines:
        feature, sep, count = line.rpartition("=")
        if not (feature and sep and count.replace(",", "").replace("_", "").isdigit()):
            raise InputError(f"volume lines must be FEATURE=N, got {line!r}")
    return lines


def _describe(exc: ValidationError) -> str:
    names = {"targets": "targets", "volumes": "volume"}
    problems = []
    for error in exc.errors():
        field = str(error["loc"][0]) if error["loc"] else ""
        name = names.get(field, field.replace("_", "-"))
        message = str(error["msg"]).removeprefix("Value error, ")
        problems.append(f"{name}: {message}" if name else message)
    return "; ".join(problems)


def build_argv(inputs: ActionInputs) -> list[str]:
    """The `triage` arguments for one gate run. `--yes`, `--min-pass-rate`, `--min-requests`."""
    argv = ["simulate", inputs.replay]
    for target in inputs.targets:
        argv += ["--target", target]
    argv += ["--yes", "--min-pass-rate", f"{inputs.min_pass_rate:g}"]
    argv += ["--min-requests", str(inputs.min_requests)]
    argv += ["--output-dir", inputs.output_dir]
    if inputs.no_judge:
        argv.append("--no-judge")
    elif inputs.judge_model:
        argv += ["--judge-model", inputs.judge_model]
    if inputs.realtime:
        argv.append("--realtime")
    if inputs.sample is not None:
        argv += ["--sample", str(inputs.sample)]
    for volume in inputs.volumes:
        argv += ["--volume", volume]
    return argv


def run(command: Sequence[str], log_path: Path, env: Mapping[str, str]) -> int:
    """Run `command`, streaming its output to stdout and `log_path`; return its exit code."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    child_env = {**env, "PYTHONIOENCODING": "utf-8"}
    child_env.setdefault("COLUMNS", "160")  # keep rich's table and gate lines unwrapped
    out = sys.stdout.buffer
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            list(command), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            out.write(line)
            out.flush()
            log.write(line)
        return proc.wait()


def main(env: Mapping[str, str] | None = None, triage: str | None = None) -> int:
    env = dict(os.environ if env is None else env)
    try:
        inputs = ActionInputs.from_env(env)
    except InputError as exc:
        print(f"::error title=triage simulate gate::{exc}", flush=True)
        return 2
    if not env.get(KEY_VAR, "").strip():
        print(
            "::error title=triage simulate gate::anthropic-api-key is empty. Pass "
            "${{ secrets.ANTHROPIC_API_KEY }}; pull requests from forks get no secrets.",
            flush=True,
        )
        return 2
    # The console script sits next to this interpreter in the venv the action installed.
    triage = triage or str(Path(sys.executable).with_name("triage"))
    argv = build_argv(inputs)
    print(f"$ triage {shlex.join(argv)}", flush=True)
    try:
        return run([triage, *argv], Path(inputs.output_dir) / LOG_NAME, env)
    except OSError as exc:
        print(f"::error title=triage simulate gate::could not run triage: {exc}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
