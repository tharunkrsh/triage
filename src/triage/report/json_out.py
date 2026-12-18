"""Machine-readable JSON output: `triage-audit.json` and `triage-simulate.json`.

Each file holds a versioned envelope around the result model, so CI jobs, dashboards and
later triage features read typed data instead of scraping Markdown. Money fields are
`Decimal` and serialise as JSON strings, which keeps them exact.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from triage import __version__
from triage.audit.models import AuditResult
from triage.simulate.models import SimulationResult

SCHEMA_VERSION = 1
AUDIT_JSON = "triage-audit.json"
SIMULATE_JSON = "triage-simulate.json"


def _now() -> datetime:
    return datetime.now(UTC)


class _Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = SCHEMA_VERSION
    kind: Literal["audit", "simulate"]  # narrowed by each subclass; declared here for order
    triage_version: str = __version__
    source: str
    generated_at: AwareDatetime = Field(default_factory=_now)


class AuditEnvelope(_Envelope):
    kind: Literal["audit"] = "audit"
    result: AuditResult


class SimulateEnvelope(_Envelope):
    kind: Literal["simulate"] = "simulate"
    result: SimulationResult


def _write(envelope: BaseModel, path: Path) -> Path:
    path.write_text(envelope.model_dump_json(indent=2), encoding="utf-8")
    return path


def write_audit_json(result: AuditResult, source: str, out_dir: Path) -> Path:
    """Write `out_dir/triage-audit.json` and return its path."""
    return _write(AuditEnvelope(source=source, result=result), out_dir / AUDIT_JSON)


def write_simulation_json(
    result: SimulationResult, source: str, out_dir: Path, *, generated_at: datetime | None = None
) -> Path:
    """Write `out_dir/triage-simulate.json` and return its path."""
    envelope = SimulateEnvelope(source=source, result=result)
    if generated_at is not None:
        envelope = envelope.model_copy(update={"generated_at": generated_at})
    return _write(envelope, out_dir / SIMULATE_JSON)


def _load[E: (AuditEnvelope, SimulateEnvelope)](
    path: Path, envelope: type[E], filename: str, kind: str
) -> E:
    """Read and validate an envelope file, or a directory holding `filename`."""
    path = Path(path).expanduser()
    if path.is_dir():
        path = path / filename
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError(f"no triage {kind} JSON at {path}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    try:
        return envelope.model_validate_json(text)
    except ValidationError as exc:
        problems = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
        if "kind" in problems:
            hint = f"expected kind '{kind}'"
        elif "schema_version" in problems:
            hint = f"unsupported schema_version (this triage reads {SCHEMA_VERSION})"
        else:
            hint = "not a valid triage envelope"
        raise ValueError(f"{path}: {hint}: {exc}") from exc


def load_audit(path: Path) -> AuditResult:
    """The `AuditResult` in a `triage-audit.json` file, or a directory containing one."""
    return _load(path, AuditEnvelope, AUDIT_JSON, "audit").result


def load_simulation_envelope(path: Path) -> SimulateEnvelope:
    """The whole `triage-simulate.json` envelope: the result plus its source and timestamp."""
    return _load(path, SimulateEnvelope, SIMULATE_JSON, "simulate")


def load_simulation(path: Path) -> SimulationResult:
    """The `SimulationResult` in a `triage-simulate.json` file, or a directory containing one."""
    return load_simulation_envelope(path).result
