"""The Typer app and its global `--version` option; commands register themselves on `app`."""

import typer

from triage import __version__

app = typer.Typer(
    help="Audit Claude API spend and simulate model downgrades offline.",
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"triage {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version."
    ),
) -> None:
    """triage: Claude API spend auditor."""
