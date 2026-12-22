"""`report.saved_run`: open a saved simulate run folder as a library, no CLI and no network."""

import json
import shutil
from pathlib import Path

import pytest

from triage.report.outcomes_out import OUTCOMES_JSONL
from triage.report.saved_run import open_run, run_tasks

RUN = Path(__file__).resolve().parents[1] / "examples" / "workloads" / "invoices" / "report"


def test_open_run_loads_both_files_of_a_real_run():
    run = open_run(RUN)

    assert run.folder == RUN
    assert run.result.targets == ["claude-haiku-5-5"]
    assert len(run.outcomes) == 600  # 300 Haiku + 300 noise-floor replays
    assert open_run(RUN / OUTCOMES_JSONL).folder == RUN  # a file inside the folder works too


def test_run_tasks_finds_the_saved_replay_relative_to_the_folder():
    found = run_tasks(open_run(RUN))

    assert len(found.tasks) == 300 and not found.warnings


def test_a_moved_replay_is_a_warning_unless_it_is_required(tmp_path):
    copy = tmp_path / "report"
    shutil.copytree(RUN, copy)  # the saved "../replay.jsonl" doesn't exist next to the copy
    run = open_run(copy)

    found = run_tasks(run)
    assert found.tasks == [] and "cannot read the run's replay file" in found.warnings[0]
    with pytest.raises(ValueError):
        run_tasks(run, required=True)
    assert len(run_tasks(run, str(RUN.parent / "replay.jsonl")).tasks) == 300


def test_files_from_different_runs_are_refused(tmp_path):
    copy = tmp_path / "report"
    shutil.copytree(RUN, copy)
    path = copy / OUTCOMES_JSONL
    lines = path.read_text(encoding="utf-8").split("\n")
    header = json.loads(lines[0])
    header["generated_at"] = "2020-01-01T00:00:00Z"
    lines[0] = json.dumps(header)
    path.write_text("\n".join(lines), encoding="utf-8")

    with pytest.raises(ValueError, match="different runs"):
        open_run(copy)


def test_a_missing_folder_is_a_clean_error(tmp_path):
    with pytest.raises(ValueError, match="no such folder"):
        open_run(tmp_path / "nope")
