"""Load replay tasks (the `simulate` log format) from a file, folder or glob of JSONL.

A replay row is a usage row plus the request and the answer production gave, so the usage
fields are read with `triage.ingest.jsonl.map_line`; everything replay-specific lives here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from triage.ingest.base import (
    LINE_SUFFIXES,
    IngestError,
    IngestIssue,
    skip_reason,
    skipped_file,
    summarise_errors,
)
from triage.ingest.claude_code import ClaudeCodeAdapter
from triage.ingest.jsonl import TOKEN_FIELDS, iter_objects, map_line
from triage.ingest.paths import InputSet, resolve_inputs
from triage.models import UsageRecord
from triage.simulate.eval_det import validate_schema
from triage.simulate.models import ReplayTask, ResponseContent


class ReplayIngestResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str  # the file, folder or pattern name that was loaded; never a full path
    tasks: list[ReplayTask] = Field(default_factory=list)
    issues: list[IngestIssue] = Field(default_factory=list)


def _output_format(obj: dict[str, Any]) -> tuple[dict[str, Any] | None, set[str]]:
    """The logged output_config's `format`, plus the keys that can't be replayed.

    Only `format` carries across models; `effort` and the like are model-specific, so they
    are dropped and reported as ignored fields instead of silently changing the request.
    """
    config = obj.get("output_config")
    if config is None:
        return None, set()
    if not isinstance(config, dict):
        raise ValueError("output_config must be a JSON object")
    fmt = config.get("format")
    if fmt is not None and not isinstance(fmt, dict):
        raise ValueError("output_config.format must be a JSON object")
    return fmt, {f"output_config.{key}" for key in config if key != "format"}


def parse_replay_row(
    obj: dict[str, Any], loc: str, id_prefix: str = ""
) -> tuple[ReplayTask, set[str]]:
    baseline_model = obj.get("baseline_model") or obj.get("model")
    if not isinstance(baseline_model, str) or not baseline_model:
        raise ValueError("missing baseline_model (or model)")
    raw = obj["baseline_response"] if "baseline_response" in obj else obj.get("response")
    if raw is None:
        raise ValueError("missing baseline_response (or response)")
    schema = obj.get("expected_schema")
    if schema is not None:
        if not isinstance(schema, dict):
            raise ValueError("expected_schema must be a JSON object")
        validate_schema(schema)

    output_format, dropped = _output_format(obj)
    row, unknown = map_line({k: v for k, v in obj.items() if k not in ("model", "baseline_model")})
    unknown |= dropped
    usage = None
    if any(k in row for k in TOKEN_FIELDS):
        usage = UsageRecord.model_validate({**row, "model": baseline_model})

    explicit = obj.get("task_id") or obj.get("request_id") or obj.get("id")
    task_id = explicit or id_prefix + loc.replace(" ", "-")
    task = ReplayTask.model_validate(
        {
            "task_id": str(task_id),
            "feature": obj.get("feature"),
            "prompt_version": obj.get("prompt_version"),
            "system": obj.get("system"),
            "messages": obj.get("messages"),
            "tools": obj.get("tools"),
            "tool_choice": obj.get("tool_choice"),
            "expected_schema": schema,
            "output_format": output_format,
            "baseline_model": baseline_model,
            "baseline_response": ResponseContent.from_api(raw),
            "baseline_usage": usage,
            "max_tokens": obj.get("max_tokens"),
            "temperature": obj.get("temperature"),
        }
    )
    return task, unknown


def read_replays(
    path: Path | str, *, strict: bool = False, id_prefix: str = ""
) -> ReplayIngestResult:
    """Load replayable single-turn tasks; bad lines become issues (or raise when strict).

    `id_prefix` goes before generated line-number task ids, to keep them unique across files.
    """
    tasks: list[ReplayTask] = []
    issues: list[IngestIssue] = []
    ignored: set[str] = set()

    def issue(loc: str | None, message: str) -> None:
        if strict:
            raise IngestError(f"{loc}: {message}" if loc else message)
        issues.append(IngestIssue(location=loc, message=message))

    for loc, obj in iter_objects(Path(path), issue):
        try:
            task, unknown = parse_replay_row(obj, loc, id_prefix)
        except ValidationError as exc:
            issue(loc, summarise_errors(exc))
            continue
        except (ValueError, KeyError, TypeError) as exc:
            issue(loc, str(exc))
            continue
        tasks.append(task)
        ignored |= unknown
    if ignored:
        issue(None, f"ignored unrecognised fields: {', '.join(sorted(ignored))}")
    return ReplayIngestResult(source=Path(path).name, tasks=tasks, issues=issues)


_TRANSCRIPTS = ClaudeCodeAdapter()
_TRANSCRIPT_REASON = "Claude Code transcripts can't be replayed: they are multi-turn sessions"


def _read_one(inputs: InputSet, file: Path) -> ReplayIngestResult:
    """Read one of several files, labelling its issues and generated ids with its path."""
    label = inputs.display(file)
    if file.suffix.lower() not in LINE_SUFFIXES:
        skipped = skipped_file(label, "not JSONL", strict=False)
        return ReplayIngestResult(source=label, issues=[skipped])
    result = read_replays(file, id_prefix=f"{label}:")
    return result.model_copy(update={"issues": [i.under(label) for i in result.issues]})


def load_replays(spec: Path | str) -> ReplayIngestResult:
    """Collect replayable tasks. Transcripts and non-JSONL files are skipped with a warning.

    With several files, generated task ids are prefixed with the file's relative path.
    Explicit ids are kept, so duplicates are rejected later by the batch id check.
    """
    inputs = resolve_inputs(spec)
    tasks: list[ReplayTask] = []
    issues: list[IngestIssue] = []
    transcripts = 0
    for file in inputs.files:
        try:
            if _TRANSCRIPTS.detect(file, ""):
                transcripts += 1
                continue
            result = read_replays(file) if inputs.single else _read_one(inputs, file)
        except (OSError, UnicodeError) as exc:
            if inputs.single:
                raise IngestError(f"can't read {file.name}: {skip_reason(exc)}") from exc
            issues.append(skipped_file(inputs.display(file), skip_reason(exc), strict=False))
            continue
        tasks.extend(result.tasks)
        issues.extend(result.issues)
    if transcripts:
        noun = "file" if transcripts == 1 else "files"
        message = f"skipped {transcripts:,} {noun}. {_TRANSCRIPT_REASON}"
        issues.insert(0, IngestIssue(message=message))
    return ReplayIngestResult(source=inputs.label, tasks=tasks, issues=issues)
