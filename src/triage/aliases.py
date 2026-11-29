"""Readable names for API keys, workspaces and system prompts in audit reports.

Names come from a YAML file (`--aliases`) and/or repeated `--alias ID=NAME` flags, which
override the file. Several IDs may share one name: the audit then groups them together.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_Names = dict[str, str]

# IDs that are long and opaque enough to shorten when no alias is given.
_HASH = re.compile(r"^sha256:([0-9a-f]{8})[0-9a-f]{8,}$")
_PREFIXED = re.compile(r"^([a-z]+_)[A-Za-z0-9]{8,}([A-Za-z0-9]{4})$")


class AliasFile(BaseModel):
    """Schema of the `--aliases` YAML file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    api_keys: _Names = Field(default_factory=dict)
    workspaces: _Names = Field(default_factory=dict)
    system_prompts: _Names = Field(default_factory=dict)


def _clean(names: _Names, where: str) -> _Names:
    out: _Names = {}
    for key, name in names.items():
        key, name = str(key).strip(), str(name).strip()
        if not key or not name:
            raise ValueError(f"{where}: IDs and names must be non-empty")
        out[key] = name
    return out


def read_alias_file(path: Path) -> _Names:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read aliases file {path}: {exc.strerror or exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"aliases file {path} is not valid YAML: {exc}") from exc
    try:
        parsed = AliasFile.model_validate(raw or {})
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(p) for p in first["loc"]) or "file"
        raise ValueError(f"aliases file {path}: {field}: {first['msg']}") from exc
    merged = {**parsed.api_keys, **parsed.workspaces, **parsed.system_prompts}
    return _clean(merged, str(path))


def parse_alias_flags(flags: Sequence[str]) -> _Names:
    names: _Names = {}
    for flag in flags:
        key, sep, name = flag.partition("=")
        if not sep:
            raise ValueError(f"--alias {flag!r}: expected ID=NAME")
        names.update(_clean({key: name}, f"--alias {flag!r}"))
    return names


def load_aliases(path: Path | None = None, flags: Sequence[str] = ()) -> _Names:
    """ID -> readable name; flags override the file."""
    file_names = read_alias_file(path) if path is not None else {}
    return {**file_names, **parse_alias_flags(flags)}


def short_id(value: str | None) -> str:
    """Shorten opaque IDs (`sha256:cf1c8807…`, `apikey_…N9DY`); other text is unchanged."""
    if value is None:
        return ""
    if m := _HASH.match(value):
        return f"prompt {m.group(1)}"
    if m := _PREFIXED.match(value):
        return f"{m.group(1)}…{m.group(2)}"
    return value
