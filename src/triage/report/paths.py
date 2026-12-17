"""The files one report run writes."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple


class ReportPaths(NamedTuple):
    md: Path
    html: Path
    json: Path | None  # None when JSON output was turned off
