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
from triage.cli.simulate_text import (
    announce,
    noise_floor_line,
    print_next_steps,
    print_noise_floor,
    realtime_warning,
    warn_stale_sibling,
)
from triage.cli.tables import estimate_table, simulation_table
from triage.ingest import load
from triage.pricing import PricingTable, UnknownModelError
from triage.report.format import usd
from triage.report.outcomes_out import ReportSettings, replay_relative_to, write_outcomes
from triage.report.simulate import SimulateReportInput, write_simulation_reports

# A module, so tests can swap `batch.create_client` for the offline fake.
from triage.simulate import batch
from triage.simulate import run as simulation
from triage.simulate.stats import DEFAULT_MIN_REQUESTS
from triage.simulate.timing import describe_eta
from triage.simulate.volume import usage_volume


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
    noise_floor: Annotated[
        bool,
        typer.Option(
            "--noise-floor",
            help="Also replay each feature's original model, graded by the same judge, to show "
            "how often it agrees with itself. Context only: the bar does not move. Costs one "
            "more run of the original model.",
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
            help="Exit 1 if any target's pass rate is below this proportion, or if it has "
            "too few graded requests (see --min-requests).",
        ),
    ] = None,
    min_requests: Annotated[
        int | None,
        typer.Option(
            "--min-requests",
            min=1,
            help="Graded requests a target needs before it can pass. Fewer is 'too few "
            f"tested': not a pass or a fail, and it fails --min-pass-rate. Default: "
            f"{DEFAULT_MIN_REQUESTS}.",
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
            noise_floor=noise_floor,
        )
        usage_spend = None
        if usage is not None:
            ingested = load(usage, pricing=pricing)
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
    if (floor_line := noise_floor_line(sim_plan)) is not None:
        console.print(floor_line)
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
        min_requests=min_requests,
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
            settings=ReportSettings(
                min_pass_rate=min_pass_rate,
                min_requests=min_requests,
                volumes=volumes,
                usage=usage_spend,
                replay=replay_relative_to(out, path),
            ),
        )
    written = write_simulation_reports(
        report,
        out,
        view=view,
        source=sim_plan.source,
        json_output=not no_json,
        generated_at=now,
        currency=pricing.config.currency,
    )

    warn_stale_sibling(out, no_json=no_json, no_outcomes=no_outcomes)
    console.print(simulation_table(result, console))
    api = "Realtime (standard price)" if realtime else "Batch API"
    console.print(f"{api} spend (from reported usage): {usd(result.total_sim_cost)}")
    print_noise_floor(view)
    print_next_steps(view)
    echo_written(*written, outcomes_path)

    if sim_run.judge_error is not None:
        raise fail(sim_run.judge_error)
    if min_pass_rate is None:
        return
    minimum = DEFAULT_MIN_REQUESTS if min_requests is None else min_requests
    below = simulation.below_pass_rate(result, min_pass_rate, minimum)
    for row in below:
        console.print(
            f"[red]below --min-pass-rate:[/red] {escape(row.model)} pass rate "
            f"{row.pass_rate.p_hat or 0:.3f} < {min_pass_rate:g}"
        )
    # A quality gate can't be met on a handful of requests: too few tested fails it too.
    few = simulation.too_few_tested(result, minimum)
    for row in few:
        console.print(
            f"[red]too few tested:[/red] {escape(row.model)} ({row.n:,} of {minimum:,}): "
            f"grade at least {minimum:,} requests"
        )
    if below or few:
        raise typer.Exit(1)
