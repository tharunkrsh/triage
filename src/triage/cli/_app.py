"""The Typer app and its global `--version` option; commands register themselves on `app`.

`HelpCommand` and `HelpGroup` change only how `--help` looks. Typer labels every value with
its Python type (`<bool>`, `<str>`); here flags show no label, arguments rely on their own
name, and every option that takes a value names it with a metavar (`MODEL`, `N`, `RATE`)
where it is declared. Parsing is untouched.
"""

from typing import Any

import typer
from typer.core import TyperArgument, TyperCommand, TyperGroup

from triage import __version__

# The last panel in a command's --help: the options Typer adds itself (--help).
OTHER_PANEL = "Other"


def _plain_labels(command: Any, ctx: typer.Context, *, last_panel: str | None) -> None:
    for param in command.get_params(ctx):
        if isinstance(param, TyperArgument):
            param.display_type_rich = lambda ctx: None  # type: ignore[method-assign]
        elif getattr(param, "is_flag", False) and param.metavar is None:
            param.metavar = ""
            if last_panel and getattr(param, "rich_help_panel", None) is None:
                param.rich_help_panel = last_panel


class HelpCommand(TyperCommand):
    """A command whose `--help` names values instead of showing Python types."""

    def format_help(self, ctx: Any, formatter: Any) -> None:
        _plain_labels(self, ctx, last_panel=OTHER_PANEL)
        super().format_help(ctx, formatter)


class HelpGroup(TyperGroup):
    """The top-level group, with the same `--help` labels as its commands."""

    def format_help(self, ctx: Any, formatter: Any) -> None:
        _plain_labels(self, ctx, last_panel=None)
        super().format_help(ctx, formatter)


APP_EPILOG = """\
[bold]Examples[/bold]
  # Where does the money go? Offline, free.
  triage audit logs/ -o reports/
  # What would testing Haiku 5.5 cost? Free, no API key.
  triage simulate replay.jsonl -t haiku-5-5 --dry-run
  # Run the test (paid) and write the reports.
  triage simulate replay.jsonl -t haiku-5-5 -o reports/
  # Redraw those reports with a stricter bar. Free.
  triage report reports/ --min-pass-rate 0.95
Every option: triage COMMAND --help. Docs: https://github.com/tharunkrsh/triage"""

app = typer.Typer(
    cls=HelpGroup,
    help="Audit Claude API spend for waste, and test cheaper models on your real requests "
    "before you switch.",
    epilog=APP_EPILOG,
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"triage {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show the version."
    ),
) -> None:
    """Audit Claude API spend and test cheaper models on your real requests."""
