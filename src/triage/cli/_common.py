"""Options and terminal helpers shared by the commands."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape

from triage.ingest import ADAPTERS
from triage.ingest.base import IngestIssue
from triage.timefilter import FORMATS_HELP, TimeWindow

console = Console()
_MAX_ISSUES_SHOWN = 10

INPUT_PANEL = "Input"
OUTPUT_PANEL = "Output"

FormatOption = Annotated[
    str | None,
    typer.Option(
        "--format",
        metavar="FORMAT",
        rich_help_panel=INPUT_PANEL,
        help=f"Read the input as this format instead of detecting it: {', '.join(ADAPTERS)}.",
    ),
]
StrictOption = Annotated[
    bool,
    typer.Option(
        "--strict",
        rich_help_panel=INPUT_PANEL,
        help="Stop at the first invalid row or unreadable file. Default: skip it with a warning.",
    ),
]
SinceOption = Annotated[
    str | None,
    typer.Option(
        "--since",
        metavar="WHEN",
        rich_help_panel=INPUT_PANEL,
        help=f"Only rows at or after this time (UTC): {FORMATS_HELP} before now. "
        "Default: no limit.",
    ),
]
UntilOption = Annotated[
    str | None,
    typer.Option(
        "--until",
        metavar="WHEN",
        rich_help_panel=INPUT_PANEL,
        help="Only rows before this time (UTC), in the same formats as --since. Default: no limit.",
    ),
]
NoJsonOption = Annotated[
    bool,
    typer.Option("--no-json", rich_help_panel=OUTPUT_PANEL, help="Don't write the JSON report."),
]
OutputDirOption = Annotated[
    Path | None,
    typer.Option(
        "--output-dir",
        "-o",
        metavar="DIR",
        rich_help_panel=OUTPUT_PANEL,
        help="Folder for the reports; created if missing. Default: the current folder.",
    ),
]
# A str, so that glob patterns reach the ingest path resolver untouched.
UsagePath = Annotated[
    str,
    typer.Argument(
        metavar="PATH",
        help="Usage log or Console export: a file, a folder (searched for JSONL) or a glob.",
    ),
]


def fail(message: str) -> typer.Exit:
    console.print(f"[red]error:[/red] {escape(message)}")
    return typer.Exit(1)


def print_issues(issues: list[IngestIssue]) -> None:
    for issue in issues[:_MAX_ISSUES_SHOWN]:
        where = f"{issue.location}: " if issue.location else ""
        console.print(f"[yellow]warning:[/yellow] {escape(where + issue.message)}")
    if len(issues) > _MAX_ISSUES_SHOWN:
        console.print(f"... and {len(issues) - _MAX_ISSUES_SHOWN} more issues")


def out_dir(output_dir: Path | None) -> Path:
    return output_dir.expanduser() if output_dir else Path.cwd()


def window(since: str | None, until: str | None) -> TimeWindow | None:
    try:
        return TimeWindow.from_options(since, until, datetime.now(UTC))
    except ValueError as exc:
        raise fail(str(exc)) from exc


def warn_untimed(count: int) -> None:
    if count:
        rows = f"{count:,} row{'s' if count != 1 else ''}"
        console.print(
            f"[yellow]warning:[/yellow] {rows} without a timestamp excluded by the window"
        )


def echo_written(*paths: Path | None) -> None:
    # Plain echo so long paths are never wrapped mid-name.
    for written in paths:
        if written is not None:
            typer.echo(f"Wrote {written}")
