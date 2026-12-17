"""`triage-simulate-outcomes.jsonl`: every per-request result of a paid simulate run.

The summary JSON keeps only aggregates. This file keeps the raw data behind them, one line per
(task, model): status, the deterministic checks, the judge verdict, usage, costs and the
model's answer. Noise-floor replays (`--noise-floor`) are marked `"noise_floor": true`.
`triage report` rebuilds the reports from it with no API key, and later
features (noise floor, router) learn from it without paying for the run again.

Line 1 is a header carrying the schema version, the triage version and the judge model; every
following line is one outcome. The answers are model output for real requests, so the file is
as sensitive as the logs it came from: keep it local.
"""

from __future__ import annotations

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

OUTCOMES_SCHEMA_VERSION = 1
OUTCOMES_JSONL = "triage-simulate-outcomes.jsonl"


def _now() -> datetime:
    return datetime.now(UTC)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OutcomesHeader(_Strict):
    """Line 1: what produced the outcomes below it."""

    schema_version: Literal[1] = OUTCOMES_SCHEMA_VERSION
    kind: Literal["simulate-outcomes"] = "simulate-outcomes"
    triage_version: str = __version__
    judge_model: str | None  # None for a --no-judge run
    source: str | None = None
    generated_at: AwareDatetime = Field(default_factory=_now)
    outcomes: int = Field(ge=0)  # lines that follow; a shorter file was cut off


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
) -> Path:
    """Write `out_dir/triage-simulate-outcomes.jsonl` and return its path."""
    header = OutcomesHeader(judge_model=judge_model, source=source, outcomes=len(outcomes))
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
        lines = path.read_text(encoding="utf-8").splitlines()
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
