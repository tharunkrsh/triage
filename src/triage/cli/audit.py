"""`triage audit`: detect spend bleed offline, write reports, optionally gate CI."""

from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape

from triage.aliases import load_aliases
from triage.audit import run_audit
from triage.audit.evidence import attach_evidence
from triage.audit.gate import GateLimits, audit_gate, parse_limit
from triage.cli._app import HelpCommand, app
from triage.cli._common import (
    FormatOption,
    NoJsonOption,
    OutputDirOption,
    SinceOption,
    StrictOption,
    UntilOption,
    UsagePath,
    console,
    echo_written,
    fail,
    out_dir,
    print_issues,
    warn_untimed,
    window,
)
from triage.cli.tables import audit_table
from triage.ingest import IngestError, load
from triage.pricing import PricingTable, UnknownModelError
from triage.report.audit import write_audit_reports
from triage.report.json_out import load_simulation
from triage.simulate.stats import DEFAULT_MIN_REQUESTS


def _limit_callback(value: str | None) -> Decimal | None:
    # Parsed here as Decimal, never float, so a limit of 0.000000000001 means exactly that.
    if value is None:
        return None
    try:
        return parse_limit(value)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


GATE_PANEL = "CI gate"
NAMES_PANEL = "Names in the report"
QUALITY_PANEL = "Measured quality (from triage simulate)"


# Typed str for Typer; the callback hands the command a Decimal (or None).
_MaxSavingsOption = Annotated[
    str | None,
    typer.Option(
        "--max-savings",
        metavar="USD",
        callback=_limit_callback,
        rich_help_panel=GATE_PANEL,
        help="Exit 1, after writing the reports, if the waste you can cut now exceeds USD.",
    ),
]
_MaxSpendOption = Annotated[
    str | None,
    typer.Option(
        "--max-spend",
        metavar="USD",
        callback=_limit_callback,
        rich_help_panel=GATE_PANEL,
        help="Exit 1, after writing the reports, if total spend exceeds USD.",
    ),
]
_MaxSwitchOption = Annotated[
    str | None,
    typer.Option(
        "--max-switch-savings",
        metavar="USD",
        callback=_limit_callback,
        rich_help_panel=GATE_PANEL,
        help="Exit 1, after writing the reports, if model-switch savings (untested) exceed USD.",
    ),
]

AUDIT_EPILOG = """\
[bold]Examples[/bold]
  # Spend and waste in every JSONL file under logs/
  triage audit logs/ -o reports/
  # Your own Claude Code sessions
  triage audit "~/.claude/projects" -o reports/
  # Only the last 7 days
  triage audit logs/ --since 7d -o reports/
  # Nightly CI job: exit 1 if avoidable spend tops $50
  triage audit logs/ --since 24h --max-savings 50 -o reports/
  # Add measured pass rates from a simulate run
  triage audit logs/ --with-simulation sim/ --min-pass-rate 0.9 -o reports/
Docs: https://github.com/tharunkrsh/triage#audit-options"""


@app.command(cls=HelpCommand, epilog=AUDIT_EPILOG)
def audit(
    path: UsagePath,
    fmt: FormatOption = None,
    strict: StrictOption = False,
    since: SinceOption = None,
    until: UntilOption = None,
    aliases_file: Annotated[
        Path | None,
        typer.Option(
            "--aliases",
            metavar="FILE",
            rich_help_panel=NAMES_PANEL,
            help="YAML file of readable names for API keys, workspaces and system prompts.",
        ),
    ] = None,
    alias: Annotated[
        list[str] | None,
        typer.Option(
            "--alias",
            metavar="ID=NAME",
            rich_help_panel=NAMES_PANEL,
            help="Name one ID. Repeatable; wins over --aliases.",
        ),
    ] = None,
    with_simulation: Annotated[
        list[Path] | None,
        typer.Option(
            "--with-simulation",
            metavar="FILE",
            rich_help_panel=QUALITY_PANEL,
            help="A simulate run's triage-simulate.json, or its folder: adds measured pass "
            "rates to the switch candidates. Repeat for runs that tested different features.",
        ),
    ] = None,
    min_pass_rate: Annotated[
        float | None,
        typer.Option(
            "--min-pass-rate",
            metavar="RATE",
            min=0.0,
            max=1.0,
            rich_help_panel=QUALITY_PANEL,
            help="Needs --with-simulation. A switch holds when its measured pass rate reaches "
            "RATE (0 to 1). Default: no bar, so switches are unrated.",
        ),
    ] = None,
    min_requests: Annotated[
        int | None,
        typer.Option(
            "--min-requests",
            metavar="N",
            min=1,
            rich_help_panel=QUALITY_PANEL,
            help="Needs --with-simulation. Graded requests a switch needs before it can hold; "
            f"fewer is 'too few tested'. Default: {DEFAULT_MIN_REQUESTS}.",
        ),
    ] = None,
    max_savings: _MaxSavingsOption = None,
    max_spend: _MaxSpendOption = None,
    max_switch_savings: _MaxSwitchOption = None,
    output_dir: OutputDirOption = None,
    no_json: NoJsonOption = False,
) -> None:
    """Where does the money go? Find waste in usage logs and rank the fixes. Offline, free.

    Reads usage logs, Anthropic Console exports or Claude Code session logs, and writes
    triage-audit.md, .html and .json. Makes no API calls and never needs prompt text.
    """
    if min_pass_rate is not None and with_simulation is None:
        raise fail("--min-pass-rate needs --with-simulation")
    if min_requests is not None and with_simulation is None:
        raise fail("--min-requests needs --with-simulation")
    time_window = window(since, until)
    try:
        names = load_aliases(aliases_file, alias or ())
        sims = [(str(p), load_simulation(p)) for p in with_simulation or []]
        table = PricingTable.load()
        ingested = load(path, fmt=fmt, strict=strict, pricing=table)
        source = ingested.source
        result = run_audit(ingested.records, table, names, window=time_window)
    except (IngestError, UnknownModelError, ValueError) as exc:
        raise fail(str(exc)) from exc
    if sims:  # runs that tested different features pool into one set of evidence
        combined = sims[0][1].model_copy(
            update={
                "targets": list(dict.fromkeys(t for _, sim in sims for t in sim.targets)),
                "summaries": [row for _, sim in sims for row in sim.summaries],
            }
        )
        sim_source = ", ".join(source for source, _ in sims)
        result = attach_evidence(
            result,
            combined,
            source=sim_source,
            min_pass_rate=min_pass_rate,
            min_requests=DEFAULT_MIN_REQUESTS if min_requests is None else min_requests,
        )

    print_issues(ingested.issues)
    warn_untimed(result.excluded_untimed)
    out = out_dir(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = write_audit_reports(
        result, source, out, json_output=not no_json, currency=table.config.currency
    )

    console.print(audit_table(source, result))
    echo_written(*written)

    # After the reports, so a failing CI job still has them as artifacts.
    limits = GateLimits(
        max_savings=max_savings, max_spend=max_spend, max_switch_savings=max_switch_savings
    )
    breaches = audit_gate(result, limits)
    for breach in breaches:
        console.print(f"[red]gate:[/red] {escape(breach)}")
    if breaches:
        raise typer.Exit(1)
