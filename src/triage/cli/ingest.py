"""`triage ingest`: parse usage logs and preview what triage sees in them."""

from triage.cli._app import HelpCommand, app
from triage.cli._common import (
    FormatOption,
    SinceOption,
    StrictOption,
    UntilOption,
    UsagePath,
    console,
    fail,
    print_issues,
    warn_untimed,
    window,
)
from triage.cli.tables import ingest_table
from triage.ingest import load
from triage.pricing import PricingTable

INGEST_EPILOG = """\
[bold]Examples[/bold]
  # What does triage see in this folder?
  triage ingest logs/
  # Only the last 24 hours, read as Console CSV, stopping at the first bad row
  triage ingest usage.csv --format console-csv --strict --since 24h
Docs: https://github.com/tharunkrsh/triage#common-options"""


@app.command(cls=HelpCommand, epilog=INGEST_EPILOG)
def ingest(
    path: UsagePath,
    fmt: FormatOption = None,
    strict: StrictOption = False,
    since: SinceOption = None,
    until: UntilOption = None,
) -> None:
    """Preview how triage reads a log: format, rows, time range, models, issues. Free.

    Check a file, folder or glob before an audit. Offline; writes nothing.
    """
    time_window = window(since, until)
    try:
        result = load(path, fmt=fmt, strict=strict, pricing=PricingTable.load())
    except ValueError as exc:  # IngestError included
        raise fail(str(exc)) from exc

    untimed = 0
    if time_window is not None:  # a preview, so a Python pass is fine; the audit filters in SQL
        untimed = sum(r.timestamp is None for r in result.records)
        kept = [r for r in result.records if time_window.contains(r)]
        result = result.model_copy(update={"records": kept})
    console.print(ingest_table(result, time_window))
    print_issues(result.issues)
    warn_untimed(untimed)
