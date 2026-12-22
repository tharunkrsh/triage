"""Typer entrypoint.

`audit` writes a bleed report, `simulate` replays logged requests against other models
through the Batch API, `report` rebuilds its reports from the saved results for free, `route`
learns from them which requests the cheaper model can take, and `ingest` previews a usage
file. One module per command.
"""

from triage.cli._app import app

# Imported for their side effect: each registers its command on `app`. This order is the
# order `triage --help` lists them in (the order a user needs them), so keep it out of the
# import sorter's reach.
# isort: off
from triage.cli import audit  # noqa: F401
from triage.cli import simulate  # noqa: F401
from triage.cli import report  # noqa: F401
from triage.cli import route  # noqa: F401
from triage.cli import ingest  # noqa: F401
# isort: on

__all__ = ["app", "run"]


def run() -> None:
    """Console-script entry point."""
    # Click would otherwise expand globs and `~` itself on Windows, turning one quoted
    # pattern into many arguments before the ingest path resolver could see it.
    app(windows_expand_args=False)
