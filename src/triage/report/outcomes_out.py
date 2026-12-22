"""`triage-simulate-outcomes.jsonl`: every per-request result of a paid simulate run.

The summary JSON keeps only aggregates. This file keeps the raw data behind them, one line per
(task, model): status, the deterministic checks, the judge verdict, usage, costs and the
model's answer. Noise-floor replays (`--noise-floor`) are marked `"noise_floor": true`.
`triage report` rebuilds the reports from it with no API key, and later
features (noise floor, router) learn from it without paying for the run again.

Line 1 is a header carrying the schema version, the triage version, the judge model and the
report settings the run used (bar, minimum requests, volumes, usage, replay file), so
`triage report` redraws the same report by default; every following line is one outcome.
Lines end in `\n` only: answers may hold U+2028 and friends raw, which are not line breaks
here. The answers are model output for real requests, so the file is as sensitive as the logs
it came from: keep it local.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from triage import __version__
from triage.models import UsageRecord
from triage.simulate.models import (
    USD,
    CandidateOutcome,
    DeterministicResult,
    JudgeVerdict,
    OutcomeStatus,
    ResponseContent,
)
from triage.simulate.volume import UsageVolume

OUTCOMES_SCHEMA_VERSION = 1
OUTCOMES_JSONL = "triage-simulate-outcomes.jsonl"


def _now() -> datetime:
    return datetime.now(UTC)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReportSettings(_Strict):
    """The report flags a run used. `triage report` falls back to them when a flag is omitted.

    `replay` is the replay file, folder or glob relative to the folder this file is in (an
    absolute path only when no relative one exists, e.g. another drive), so the rebuilt failure
    examples can show the requests again without the file recording where on disk the user
    keeps it. Resolve it with `saved_replay_path`.
    """

    min_pass_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    min_requests: int | None = Field(default=None, ge=1)  # None: the default, 20
    volumes: dict[str, int] = Field(default_factory=dict)
    usage: UsageVolume | None = None
    replay: str | None = None


def replay_relative_to(folder: Path | str, replay: str) -> str:
    """`replay` (as the user typed it) relative to `folder`, with forward slashes."""
    absolute = os.path.abspath(os.path.expanduser(replay))
    try:
        rel = os.path.relpath(absolute, os.path.abspath(folder))
    except ValueError:  # Windows: a different drive has no relative path
        return absolute.replace(os.sep, "/")
    return rel.replace(os.sep, "/")


def saved_replay_path(folder: Path | str, spec: str) -> str:
    """A saved `replay` resolved against the run folder (absolute specs pass through)."""
    if os.path.isabs(os.path.expanduser(spec)):
        return spec
    return os.path.normpath(os.path.join(os.path.abspath(folder), spec))


class OutcomesHeader(_Strict):
    """Line 1: what produced the outcomes below it."""

    schema_version: Literal[1] = OUTCOMES_SCHEMA_VERSION
    kind: Literal["simulate-outcomes"] = "simulate-outcomes"
    triage_version: str = __version__
    judge_model: str | None  # None for a --no-judge run
    source: str | None = None
    generated_at: AwareDatetime = Field(default_factory=_now)
    outcomes: int = Field(ge=0)  # lines that follow; a shorter file was cut off
    settings: ReportSettings = Field(default_factory=ReportSettings)


class OutcomeLine(_Strict):
    """One (task, model) replay. `passed` is derived, written out for `jq` and spreadsheets."""

    schema_version: Literal[1] = OUTCOMES_SCHEMA_VERSION
    task_id: str
    feature: str | None = None
    prompt_version: str | None = None
    model: str
    status: OutcomeStatus
    passed: bool | None
    det: DeterministicResult | None = None
    judge: JudgeVerdict | None = None
    usage: UsageRecord | None = None
    sim_cost: USD
    projected_cost: USD
    response: ResponseContent | None = None  # the answer: text, tool calls, stop reason
    # A `--noise-floor` replay of the task's own original model, not a candidate.
    noise_floor: bool = False

    @classmethod
    def of(cls, outcome: CandidateOutcome) -> OutcomeLine:
        return cls(**outcome.model_dump(), passed=outcome.passed)

    def outcome(self) -> CandidateOutcome:
        return CandidateOutcome(**self.model_dump(exclude={"schema_version", "passed"}))


class OutcomesFile(_Strict):
    header: OutcomesHeader
    outcomes: list[CandidateOutcome]


def write_outcomes(
    outcomes: Sequence[CandidateOutcome],
    out_dir: Path,
    *,
    judge_model: str | None,
    source: str | None = None,
    generated_at: datetime | None = None,
    settings: ReportSettings | None = None,
) -> Path:
    """Write `out_dir/triage-simulate-outcomes.jsonl` and return its path.

    Pass the `generated_at` the run's `triage-simulate.json` carries: `triage report` refuses
    a pair of files whose times differ, since they came from different runs.
    """
    header = OutcomesHeader(
        judge_model=judge_model,
        source=source,
        outcomes=len(outcomes),
        settings=settings or ReportSettings(),
    )
    if generated_at is not None:
        header = header.model_copy(update={"generated_at": generated_at})
    lines = [header.model_dump_json()]
    lines.extend(OutcomeLine.of(outcome).model_dump_json() for outcome in outcomes)
    path = out_dir / OUTCOMES_JSONL
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _hint(exc: ValidationError, what: str) -> str:
    fields = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
    if "schema_version" in fields:
        return f"unsupported schema_version (this triage reads {OUTCOMES_SCHEMA_VERSION})"
    if "kind" in fields:
        return "not a triage outcomes file (expected kind 'simulate-outcomes')"
    return f"invalid {what}"


def _parse[M: (OutcomesHeader, OutcomeLine)](model: type[M], text: str, where: str, what: str) -> M:
    try:
        return model.model_validate_json(text)
    except ValidationError as exc:
        first = exc.errors()[0]
        loc = ".".join(str(part) for part in first["loc"])
        detail = f"{loc}: {first['msg']}" if loc else first["msg"]
        raise ValueError(f"{where}: {_hint(exc, what)}: {detail}") from exc


def load_outcomes_file(path: Path) -> OutcomesFile:
    """Read and validate an outcomes file, or a directory holding one."""
    path = Path(path).expanduser()
    if path.is_dir():
        path = path / OUTCOMES_JSONL
    try:
        # Split on "\n" only: str.splitlines() would also break inside answers that hold a raw
        # U+2028, U+2029 or U+0085, which JSON allows unescaped in strings.
        lines = path.read_text(encoding="utf-8").split("\n")
    except FileNotFoundError as exc:
        raise ValueError(f"no triage outcomes file at {path}") from exc
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    rows = [(number, line) for number, line in enumerate(lines, 1) if line.strip()]
    if not rows:
        raise ValueError(f"{path}: empty outcomes file")
    number, first = rows[0]
    header = _parse(OutcomesHeader, first, f"{path}:{number}", "header line")
    outcomes: list[CandidateOutcome] = []
    for number, line in rows[1:]:
        where = f"{path}:{number}"
        row = _parse(OutcomeLine, line, where, "outcome line")
        outcome = row.outcome()
        if row.passed != outcome.passed:
            raise ValueError(f"{where}: 'passed' disagrees with the checks and verdict")
        outcomes.append(outcome)
    if len(outcomes) != header.outcomes:
        raise ValueError(
            f"{path}: header promises {header.outcomes:,} outcomes, found {len(outcomes):,} "
            "(was the file cut off?)"
        )
    keys = [(o.task_id, o.model, o.noise_floor) for o in outcomes]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{path}: a (task_id, model) pair appears twice")
    return OutcomesFile(header=header, outcomes=outcomes)


def load_outcomes(path: Path) -> list[CandidateOutcome]:
    """The typed outcomes in a `triage-simulate-outcomes.jsonl` file or its directory."""
    return load_outcomes_file(path).outcomes
