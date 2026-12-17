"""What `triage simulate` and `triage report` print besides tables: batch ids, warnings, steps."""

from pathlib import Path

import typer
from rich.markup import escape

from triage.cli._common import console
from triage.report.format import usd
from triage.report.json_out import SIMULATE_JSON
from triage.report.outcomes_out import OUTCOMES_JSONL
from triage.report.simulate_view import SimulationView
from triage.simulate.run import SimulationPlan


def announce(kind: str, batch_id: str) -> None:
    """Print a batch id at once: paid results stay retrievable if polling is interrupted."""
    if batch_id == "realtime":
        typer.echo(f"Sending {kind} requests over the Messages API (realtime)...")
        return
    typer.echo(f"Submitted {kind} batch {batch_id}; waiting for results.")


def warn_stale_sibling(out: Path, *, no_json: bool, no_outcomes: bool) -> None:
    """A skipped file left over from an earlier run no longer matches this run's other file."""
    skipped = [
        name
        for name, skip in ((SIMULATE_JSON, no_json), (OUTCOMES_JSONL, no_outcomes))
        if skip and (out / name).exists()
    ]
    for name in skipped:
        console.print(
            f"[yellow]warning:[/yellow] {escape(str(out / name))} is from an earlier run and "
            "was not replaced; `triage report` will refuse this folder until it is."
        )


def print_next_steps(view: SimulationView) -> None:
    """The report's 'what to do next' titles, so the terminal says what to do too."""
    steps = [s for s in view.next if s.kind != "howto"]
    if not steps:
        return
    console.print("[bold]What to do next[/bold] (details in the report):")
    for step in steps:
        console.print(f"  - {escape(step.title)}")


def print_noise_floor(view: SimulationView) -> None:
    """Each feature's original model against itself (`--noise-floor`): context, not a switch."""
    if not view.noise_floor:
        return
    console.print("[bold]Noise floor[/bold] (your current model against itself; the bar stays):")
    for nf in view.noise_floor:
        flag = f" [yellow]{escape(nf.flag)}[/yellow]" if nf.flag else ""
        console.print(f"  - {escape(nf.feature)}: {escape(nf.text)}{flag}")


def noise_floor_line(sim_plan: SimulationPlan) -> str | None:
    """What `--noise-floor` adds to the run, said before it is paid for."""
    if not sim_plan.noise_floor:
        return None
    requests = sum(
        line.requests for line in sim_plan.cost.lines if line.role.startswith("noise floor")
    )
    return (
        f"Noise floor: {requests:,} extra request{'s' if requests != 1 else ''} replay each "
        f"feature's original model and grade it, about {usd(sim_plan.cost.noise_floor_usd)} "
        "of the estimate."
    )


def realtime_warning(sim_plan: SimulationPlan) -> str:
    """The price of speed, in one line: realtime vs the same run on the Batch API."""
    batch_usd = sim_plan.batch_cost.expected_usd if sim_plan.batch_cost else None
    vs = f" (the Batch API would be about {usd(batch_usd)})" if batch_usd is not None else ""
    floor = (
        f", including {usd(sim_plan.cost.noise_floor_usd)} for the noise floor"
        if sim_plan.noise_floor
        else ""
    )
    return (
        f"[yellow]Realtime runs at standard price, about 2x the Batch API:[/yellow] "
        f"expected {usd(sim_plan.cost.expected_usd)}{floor}{vs}."
    )
