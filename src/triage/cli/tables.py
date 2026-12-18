"""Rich tables for the terminal: ingest preview, audit summary, spend estimate, results.

The simulate tables shrink to fit the console: full layout, then without outer padding,
then a compact layout.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from rich.console import Console
from rich.markup import escape
from rich.measure import Measurement
from rich.table import Table

from triage.audit import AuditResult
from triage.ingest import IngestResult
from triage.report.format import ci, tokens, usd, usd_fine, window_text
from triage.simulate.models import CostEstimate, SimulationResult, WilsonInterval
from triage.timefilter import TimeWindow


def ingest_table(result: IngestResult, window: TimeWindow | None = None) -> Table:
    records = result.records
    table = Table(title=f"Ingest preview: {escape(result.source)}", show_header=False)
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Format", result.source_format)
    if result.file_count > 1:
        table.add_row("Files", f"{result.file_count:,}")
    if window is not None:
        table.add_row("Window", window_text(window))
    table.add_row("Rows", f"{len(records):,}")
    table.add_row("Kind", "aggregated report rows" if result.aggregated else "per-request")
    if (span := result.time_range) is not None:
        table.add_row("Time range", f"{span[0].isoformat()} -> {span[1].isoformat()}")
    table.add_row("Models", ", ".join(sorted({r.model for r in records})) or "-")
    table.add_row("Issues", str(len(result.issues)))
    return table


def audit_table(source: str, audit_result: AuditResult) -> Table:
    table = Table(title=f"Audit: {escape(source)}", show_header=False)
    table.add_column(style="bold")
    table.add_column(justify="right")
    if audit_result.window is not None:
        table.add_row("Window", window_text(audit_result.window))
    table.add_row("Total spend", usd(audit_result.total_spend))
    table.add_row("Waste you can cut now", usd(audit_result.total_estimated_savings))
    if audit_result.switch_candidates:
        table.add_row("Switch to cheaper models", f"up to {usd(audit_result.total_switch_savings)}")
    table.add_row("Priority Tier tokens ($0)", tokens(audit_result.priority.total_tokens))
    table.add_row("Uncached repeated prompts", str(len(audit_result.uncached_repeats)))
    table.add_row("100k-token cliff requests", str(len(audit_result.haiku_cliff)))
    table.add_row("Bloated max_tokens requests", str(len(audit_result.bloated_max_tokens)))
    if audit_result.simulation_source is not None:
        switches = audit_result.switch_candidates
        rated = sum(s.evidence is not None for s in switches)
        table.add_row("Switches with simulated quality", f"{rated} of {len(switches)}")
    return table


def _table(title: str, headers: Sequence[str], *, compact: bool) -> Table:
    """Two left-aligned label columns, then numbers. Only the first (model) column may wrap."""
    table = Table(title=title, pad_edge=not compact)
    for index, header in enumerate(headers):
        table.add_column(
            header,
            justify="left" if index < 2 else "right",
            no_wrap=index > 0,
            overflow="fold",  # the default, "ellipsis", would cut a squeezed value short
        )
    return table


def _fit(build: Callable[[bool], Table], console: Console | None) -> Table:
    """Fit the console: full layout, then without outer padding, then the compact layout."""
    table = build(False)
    if console is None:
        return table
    unbounded = console.options.update_width(10_000)
    for pad_edge in (True, False):
        table.pad_edge = pad_edge
        if Measurement.get(console, unbounded, table).maximum <= console.width:
            return table
    return build(True)


def estimate_table(cost: CostEstimate, console: Console | None = None) -> Table:
    def build(compact: bool) -> Table:
        numbers = ("Reqs", "Est.", "Max") if compact else ("Requests", "Expected", "Upper bound")
        headers = ("Model", "Role", *numbers)
        title = (
            "Estimated realtime spend (standard price)"
            if cost.realtime
            else "Estimated Batch API spend"
        )
        table = _table(title, headers, compact=compact)
        for line in cost.lines:
            table.add_row(
                line.model + (" *" if line.estimated_tokens else ""),
                line.role,
                f"{line.requests:,}",
                usd(line.expected_usd),
                usd(line.upper_bound_usd),
            )
        requests = sum(line.requests for line in cost.lines)
        totals = (usd(cost.expected_usd), usd(cost.upper_bound_usd))
        table.add_row("Total", "", f"{requests:,}", *totals, style="bold")
        if any(line.estimated_tokens for line in cost.lines):
            table.caption = "* token counts partly approximated"
        return table

    return _fit(build, console)


def _interval(interval: WilsonInterval, *, compact: bool) -> str:
    text = ci(interval)
    if compact and " [" in text:  # put the rate and sample size above the bounds
        rate, rest = text.split(" [")
        bounds, size = rest.split("], ")
        text = f"{rate}, {size}\n[{bounds}]"
    return escape(text)


def simulation_table(result: SimulationResult, console: Console | None = None) -> Table:
    def build(compact: bool) -> Table:
        rate = "Pass [95% CI]" if compact else "Pass rate [95% CI]"
        headers = ("Model", rate, "Errored", "Cost per task")
        table = _table("Simulation results", headers, compact=compact)
        for row in result.overall:
            table.add_row(
                row.model,
                _interval(row.pass_rate, compact=compact),
                f"{row.errored:,}",
                usd_fine(row.projected_cost_per_task),
            )
        return table

    return _fit(build, console)
