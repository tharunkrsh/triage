"""`triage report`: rebuild the simulate reports from a saved run, free and offline.

Reads `triage-simulate.json` and `triage-simulate-outcomes.jsonl` from a folder that a paid
`triage simulate` run wrote, and draws the Markdown and HTML reports again, for example with a
different quality bar or monthly volumes. Any flag left out falls back to what the run used
(saved in the outcomes header), so a plain `triage report FOLDER` redraws the same report. It
never builds an API client.
"""

from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape

from triage.cli._app import app
from triage.cli._common import console, echo_written, fail, print_issues
from triage.cli.simulate import parse_volumes, print_next_steps, print_noise_floor
from triage.ingest import load
from triage.pricing import PricingTable, UnknownModelError
from triage.report.format import pct
from triage.report.json_out import SIMULATE_JSON
from triage.report.outcomes_out import OUTCOMES_JSONL, ReportSettings
from triage.report.saved_run import RunTasks, open_run, run_tasks
from triage.report.simulate import SimulateReportInput, write_simulation_reports
from triage.simulate.models import ReplayTask
from triage.simulate.stats import DEFAULT_MIN_REQUESTS
from triage.simulate.volume import UsageVolume, usage_volume


def _say(found: RunTasks) -> list[ReplayTask]:
    print_issues(found.issues)
    for warning in found.warnings:
        console.print(f"[yellow]warning:[/yellow] {escape(warning)}")
    return found.tasks


def _print_settings(
    min_pass_rate: float | None,
    min_requests: int | None,
    volumes: dict[str, int],
    usage: UsageVolume | None,
    tasks: int,
) -> None:
    """Say which bar, volumes and inputs this report used: they decide what it recommends."""
    bar = "90% (default)" if min_pass_rate is None else pct(min_pass_rate)
    least = f"{DEFAULT_MIN_REQUESTS:,} (default)" if min_requests is None else f"{min_requests:,}"
    shown = ", ".join(f"{escape(f)}={n:,}" for f, n in volumes.items()) or "1,000 a month each"
    console.print(
        f"Quality bar {bar}; at least {least} graded requests to pass; volumes {shown}; "
        f"{'usage log' if usage is not None else 'no usage log'}; "
        f"{f'{tasks:,} replayed requests' if tasks else 'no replay file'}."
    )


@app.command()
def report(
    folder: Annotated[
        Path,
        typer.Argument(
            metavar="FOLDER",
            help=f"Folder a simulate run wrote: {SIMULATE_JSON} and {OUTCOMES_JSONL}.",
        ),
    ],
    replay: Annotated[
        str | None,
        typer.Option(
            "--replay",
            metavar="FILE_OR_GLOB",
            help="The replay file the run used: adds request text to failure examples "
            "and the caching / Batch API tips. Default: the path the run read it from.",
        ),
    ] = None,
    volume: Annotated[
        list[str] | None,
        typer.Option(
            "--volume",
            metavar="FEATURE=N",
            help="Requests a month for a feature, for the monthly savings; repeat per "
            "feature. Default: the run's --volume, else 1,000 a month.",
        ),
    ] = None,
    usage: Annotated[
        str | None,
        typer.Option(
            "--usage",
            metavar="PATH",
            help="Usage log or Console export: report savings in real dollars over its period. "
            "Default: the run's --usage.",
        ),
    ] = None,
    min_pass_rate: Annotated[
        float | None,
        typer.Option(
            "--min-pass-rate",
            min=0.0,
            max=1.0,
            help="Quality bar a switch must clear, as a proportion. Default: the run's "
            "--min-pass-rate, else 0.9.",
        ),
    ] = None,
    min_requests: Annotated[
        int | None,
        typer.Option(
            "--min-requests",
            min=1,
            help="Graded requests a switch needs before it can pass; fewer is 'too few "
            f"tested'. Default: the run's --min-requests, else {DEFAULT_MIN_REQUESTS}.",
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Where to write the reports (default: FOLDER)."),
    ] = None,
) -> None:
    """Rebuild the simulate reports from a saved run: no API key, no network, no cost."""
    given_volumes = None if volume is None else parse_volumes(volume)
    try:
        run = open_run(folder)
        folder, envelope, saved = run.folder, run.envelope, run.saved
        pricing = PricingTable.load()
        saved_settings: ReportSettings = saved.header.settings
        tasks = _say(run_tasks(run, replay))
        usage_spend = saved_settings.usage
        if usage is not None:
            ingested = load(usage, pricing=pricing)
            print_issues(ingested.issues)
            usage_spend = usage_volume(ingested.records, pricing)
    except (OSError, UnknownModelError, ValueError) as exc:  # IngestError included
        raise fail(str(exc)) from exc

    out = output_dir.expanduser() if output_dir else folder
    if min_pass_rate is None:
        min_pass_rate = saved_settings.min_pass_rate
    if min_requests is None:
        min_requests = saved_settings.min_requests
    volumes = saved_settings.volumes if given_volumes is None else given_volumes
    data = SimulateReportInput(
        result=envelope.result,
        outcomes=saved.outcomes,
        tasks=tasks,
        usage=usage_spend,
        volumes=volumes,
        min_pass_rate=min_pass_rate,
        min_requests=min_requests,
    )
    view = data.view(pricing)
    try:
        out.mkdir(parents=True, exist_ok=True)
        written = write_simulation_reports(
            data,
            out,
            view=view,
            json_output=False,
            generated_at=envelope.generated_at,
            currency=pricing.config.currency,
        )
    except OSError as exc:
        raise fail(f"cannot write the reports: {exc}") from exc
    _print_settings(min_pass_rate, min_requests, volumes, usage_spend, len(tasks))
    print_noise_floor(view)
    print_next_steps(view)
    echo_written(written.md, written.html)
