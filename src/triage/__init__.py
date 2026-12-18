"""triage: local-first Claude API spend auditor and downgrade simulator."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("triage")  # one source of truth: pyproject.toml
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0+unknown"
