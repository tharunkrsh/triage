"""`triage simulate`: flags, spend confirmation, terminal output and exit codes.

The workflow itself is `triage.simulate.run`; this module only adapts it to the terminal.
"""

import sys
from datetime import UTC, datetime
from typing import Annotated

import typer
from rich.markup import escape

from triage.cli._app import app
from triage.cli._common import (
    NoJsonOption,
    OutputDirOption,
    console,
    echo_written,
    fail,
    out_dir,
    print_issues,
)
from triage.cli.tables import estimate_table, simulation_table
from triage.ingest import load
from triage.pricing import PricingTable, UnknownModelError
from triage.report.format import usd
from triage.report.outcomes_out import write_outcomes
from triage.report.simulate import SimulateReportInput, write_simulation_reports
from triage.report.simulate_view import SimulationView

# A module, so tests can swap `batch.create_client` for the offline fake.
from triage.simulate import batch
from triage.simulate import run as simulation
from triage.simulate.timing import describe_eta
from triage.simulate.volume import usage_volume


def announce(kind: str, batch_id: str) -> None:
    """Print a batch id at once: paid results stay retrievable if polling is interrupted."""
    if batch_id == "realtime":
        typer.echo(f"Sending {kind} requests over the Messages API (realtime)...")
        return
    typer.echo(f"Submitted {kind} batch {batch_id}; waiting for results.")


def print_next_steps(view: SimulationView) -> None:
    """The report's 'what to do next' titles, so the terminal says what to do too."""
    steps = [s for s in view.next if s.kind != "howto"]
    if not steps:
        return
    console.print("[bold]What to do next[/bold] (details in the report):")
    for step in steps:
        console.print(f"  - {escape(step.title)}")


def parse_volumes(values: list[str] | None) -> dict[str, int]:
    """`--volume FEATURE=N` pairs: monthly requests per feature, for the monthly figures."""
    volumes: dict[str, int] = {}
    for value in values or []:
        feature, sep, count = value.rpartition("=")
        number = count.replace(",", "").replace("_", "")
        if not sep or not feature or not number.isdigit() or int(number) <= 0:
            raise typer.BadParameter(
                f"expected FEATURE=N with N a positive whole number, got {value!r}",
                param_hint="--volume",
            )
        volumes[feature] = int(number)
    return volumes


def realtime_warning(sim_plan: simulation.SimulationPlan) -> str:
    """The price of speed, in one line: realtime vs the same run on the Batch API."""
    batch_usd = sim_plan.batch_cost.expected_usd if sim_plan.batch_cost else None
    vs = f" (the Batch API would be about {usd(batch_usd)})" if batch_usd is not None else ""
    return (
        f"[yellow]Realtime runs at standard price, about 2x the Batch API:[/yellow] "
        f"expected {usd(sim_plan.cost.expected_usd)}{vs}."
    )


@app.command()
def simulate(
    path: Annotated[
        str,
        typer.Argument(
            metavar="PATH",
            help="Canonical JSONL with prompts and responses: a file, folder or glob.",
        ),
    ],
    target: Annotated[
        list[str],
        typer.Option("--target", "-t", "-m", help="Candidate model; repeat to compare several."),
    ],
    judge_model: Annotated[
        str | None,
        typer.Option(
            "--judge-model",
            help="Grading model (default: Sonnet 5.5; Opus 5.5 when Sonnet is tested).",
        ),
    ] = None,
    no_judge: Annotated[
        bool, typer.Option("--no-judge", help="Deterministic checks only.")
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Estimate spend and time, then stop. Needs no API key."),
    ] = False,
    realtime: Annotated[
        bool,
        typer.Option(
            "--realtime",
            help="Send requests now over the Messages API: results in minutes instead of up "
            "to hours, at standard price (about 2x the Batch API). Asks to confirm.",
        ),
    ] = False,
    sample: Annotated[
        int | None, typer.Option("--sample", min=1, help="Replay a random subset of N tasks.")
    ] = None,
    seed: Annotated[int, typer.Option("--seed", help="Random seed for --sample.")] = 0,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Skip the interactive spend confirmation.")
    ] = False,
    min_pass_rate: Annotated[
        float | None,
        typer.Option(
            "--min-pass-rate",
            min=0.0,
            max=1.0,
            help="Exit 1 if any target's 95% lower bound is below this proportion.",
        ),
    ] = None,
    output_dir: OutputDirOption = None,
    no_json: NoJsonOption = False,
    no_outcomes: Annotated[
        bool,
        typer.Option(
            "--no-outcomes",
            help="Skip triage-simulate-outcomes.jsonl, the per-request results (with the "
            "models' answers) that `triage report` rebuilds reports from.",
        ),
    ] = False,
    volume: Annotated[
        list[str] | None,
        typer.Option(
            "--volume",
            metavar="FEATURE=N",
            help="Requests a month for a feature, for 'what to do next' monthly savings; "
            "repeat per feature. Default: 1,000 a month.",
        ),
    ] = None,
    usage: Annotated[
        str | None,
        typer.Option(
            "--usage",
            metavar="PATH",
            help="Usage log or Console export: report savings in real dollars over its period.",
        ),
    ] = None,
) -> None:
    """Replay logged requests against other models; compare cost and quality.

    Runs on the Batch API (half price, usually under an hour) unless --realtime is given.
    """
    volumes = parse_volumes(volume)
    try:
        pricing = PricingTable.load()
        sim_plan = simulation.plan(
            path,
            target,
            judge_model=None if no_judge else judge_model or simulation.AUTO_JUDGE,
            sample=sample,
            seed=seed,
            pricing=pricing,
            realtime=realtime,
        )
        usage_spend = None
        if usage is not None:
            ingested = load(usage)
            print_issues(ingested.issues)
            usage_spend = usage_volume(ingested.records, pricing)
    except simulation.PlanError as exc:
        print_issues(exc.issues)
        raise fail(str(exc)) from exc
    except (OSError, UnknownModelError, ValueError) as exc:  # IngestError included
        raise fail(str(exc)) from exc

    print_issues(sim_plan.issues)
    if len(sim_plan.tasks) < sim_plan.total_tasks:
        console.print(
            f"Sampled {len(sim_plan.tasks):,} of {sim_plan.total_tasks:,} tasks (seed {seed})."
        )
    console.print(estimate_table(sim_plan.cost, console))
    if realtime:
        console.print(realtime_warning(sim_plan))
    console.print(describe_eta(sim_plan.cost, realtime=realtime))
    if dry_run:
        console.print("Dry run: nothing was submitted.")
        return
    # Only a terminal can answer the prompt; scripted runs proceed after the printed estimate.
    if not yes and sys.stdin.isatty():
        api = "Messages API (realtime)" if realtime else "Batch API"
        typer.confirm(f"Submit these requests to the paid {api}?", abort=True)
        if realtime:
            typer.confirm(
                "Realtime costs about twice the Batch API. Run in realtime anyway?", abort=True
            )

    out = out_dir(output_dir)
    try:
        out.mkdir(parents=True, exist_ok=True)  # fail on a bad path before spending
        client = batch.create_client()
    except Exception as exc:  # SDK, auth and network errors all end the run the same way
        raise fail(f"replay failed: {exc}") from exc
    try:
        sim_run = simulation.execute(sim_plan, client, pricing, on_submit=announce)
    except simulation.ReplayError as exc:
        raise fail(f"replay failed: {exc}") from exc

    result = sim_run.result
    report = SimulateReportInput(
        result=result,
        outcomes=sim_run.outcomes,
        tasks=sim_plan.tasks,
        usage=usage_spend,
        volumes=volumes,
        min_pass_rate=min_pass_rate,
    )
    view = report.view(pricing)
    now = datetime.now(UTC)
    # The raw results first: they are what was paid for, and rebuild every report later.
    outcomes_path = None
    if not no_outcomes:
        outcomes_path = write_outcomes(
            sim_run.outcomes,
            out,
            judge_model=result.judge_model,
            source=sim_plan.source,
            generated_at=now,
        )
    written = write_simulation_reports(
        report,
        out,
        view=view,
        source=sim_plan.source,
        json_output=not no_json,
        generated_at=now,
    )

    console.print(simulation_table(result, console))
    api = "Realtime (standard price)" if realtime else "Batch API"
    console.print(f"{api} spend (from reported usage): {usd(result.total_sim_cost)}")
    print_next_steps(view)
    echo_written(*written, outcomes_path)

    if sim_run.judge_error is not None:
        raise fail(sim_run.judge_error)
    if min_pass_rate is None:
        return
    below = simulation.below_pass_rate(result, min_pass_rate)
    for row in below:
        console.print(
            f"[red]below --min-pass-rate:[/red] {escape(row.model)} lower bound "
            f"{row.pass_rate.low:.3f} < {min_pass_rate:g}"
        )
    if below:
        raise typer.Exit(1)
