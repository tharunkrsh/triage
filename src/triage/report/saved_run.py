"""Open a saved `triage simulate` run folder: the summary, every per-request result, the tasks.

A paid run writes `triage-simulate.json` and `triage-simulate-outcomes.jsonl` side by side.
`open_run` loads both and refuses a pair from different runs; `run_tasks` finds the requests
the run replayed (the `--replay` file given now, or the one the run saved, resolved against
the folder). `triage report` and `triage route` are built on these two functions, and a
library user can rebuild reports or train a router from a folder the same way.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from triage.ingest.base import IngestIssue
from triage.report.json_out import SIMULATE_JSON, SimulateEnvelope, load_simulation_envelope
from triage.report.outcomes_out import (
    OUTCOMES_JSONL,
    OutcomesFile,
    load_outcomes_file,
    saved_replay_path,
)
from triage.simulate.models import CandidateOutcome, ReplayTask, SimulationResult
from triage.simulate.replay_load import load_replays


class SavedRun(BaseModel):
    """Both files of one run, checked to belong together."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    folder: Path
    envelope: SimulateEnvelope
    saved: OutcomesFile

    @property
    def result(self) -> SimulationResult:
        return self.envelope.result

    @property
    def outcomes(self) -> list[CandidateOutcome]:
        return self.saved.outcomes


class RunTasks(BaseModel):
    """The replayed requests found for a run, plus what the caller should tell the user."""

    model_config = ConfigDict(frozen=True)

    tasks: list[ReplayTask] = Field(default_factory=list)  # in file order, only this run's
    issues: list[IngestIssue] = Field(default_factory=list)  # replay-file rows that were skipped
    warnings: list[str] = Field(default_factory=list)  # e.g. the saved replay file has moved


def check_same_run(envelope: SimulateEnvelope, saved: OutcomesFile) -> None:
    """Refuse an outcomes file that belongs to a different run than the summary JSON."""
    result, header = envelope.result, saved.header
    if header.generated_at != envelope.generated_at or (
        header.source is not None and header.source != envelope.source
    ):
        raise ValueError(
            f"{OUTCOMES_JSONL} was written at {header.generated_at:%Y-%m-%d %H:%M:%S} but "
            f"{SIMULATE_JSON} at {envelope.generated_at:%Y-%m-%d %H:%M:%S} UTC: files from "
            "different runs (did a later run in this folder use --no-json or --no-outcomes?)"
        )
    if saved.header.judge_model != result.judge_model:
        raise ValueError(
            f"{OUTCOMES_JSONL} was graded by {saved.header.judge_model or 'no judge'} but "
            f"{SIMULATE_JSON} by {result.judge_model or 'no judge'}: files from different runs"
        )
    extra = sorted({o.model for o in saved.outcomes if not o.noise_floor} - set(result.targets))
    if extra:
        raise ValueError(
            f"{OUTCOMES_JSONL} has models {', '.join(extra)} that {SIMULATE_JSON} did not "
            "test: files from different runs"
        )
    if any(o.noise_floor for o in saved.outcomes) != bool(result.noise_floor):
        raise ValueError(
            f"only one of {OUTCOMES_JSONL} and {SIMULATE_JSON} has a noise floor: "
            "files from different runs"
        )


def open_run(folder: Path | str) -> SavedRun:
    """Load a run folder (or a file inside it). Raises ValueError/OSError when it can't."""
    path = Path(folder).expanduser()
    if path.is_file():
        path = path.parent
    if not path.is_dir():
        raise ValueError(f"no such folder: {path}")
    envelope = load_simulation_envelope(path)
    saved = load_outcomes_file(path)
    check_same_run(envelope, saved)
    return SavedRun(folder=path, envelope=envelope, saved=saved)


def run_tasks(run: SavedRun, replay: str | None = None, *, required: bool = False) -> RunTasks:
    """The requests this run replayed, from `replay` or else the replay file the run saved.

    An explicit `replay` that can't be read raises. The saved one may have moved: then the
    result is empty with a warning, unless `required` (the router can't work without it).
    """
    if replay is not None:
        return _matching(run, replay)
    spec = run.saved.header.settings.replay
    if spec is None:
        if required:
            raise ValueError("the run did not record its replay file: pass --replay")
        return RunTasks()
    try:
        return _matching(run, saved_replay_path(run.folder, spec))
    except (OSError, ValueError) as exc:  # IngestError included
        if required:
            raise
        return RunTasks(
            warnings=[
                f"cannot read the run's replay file ({exc}); failure examples show no request "
                "text. Pass --replay to point at it."
            ]
        )


def _matching(run: SavedRun, spec: str) -> RunTasks:
    replays = load_replays(spec)
    wanted = {o.task_id for o in run.outcomes}
    tasks = [t for t in replays.tasks if t.task_id in wanted]
    missing = len(wanted - {t.task_id for t in tasks})
    warnings = (
        [
            f"{missing:,} replayed task(s) are not in {replays.source}; their failure "
            "examples show no request text"
        ]
        if missing
        else []
    )
    return RunTasks(tasks=tasks, issues=list(replays.issues), warnings=warnings)
