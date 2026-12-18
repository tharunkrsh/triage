"""`triage ingest`: parse usage logs and preview what triage sees in them."""

from triage.cli._app import app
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


@app.command()
def ingest(
    path: UsagePath,
    fmt: FormatOption = None,
    strict: StrictOption = False,
    since: SinceOption = None,
    until: UntilOption = None,
) -> None:
    """Parse usage logs and preview what triage sees in them."""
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
