"""`triage report`: rebuild the simulate reports from a saved run, free and offline.

Reads `triage-simulate.json` and `triage-simulate-outcomes.jsonl` from a folder that a paid
`triage simulate` run wrote, and draws the Markdown and HTML reports again, for example with a
different quality bar or monthly volumes. It never builds an API client.
"""

from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape

from triage.cli._app import app
from triage.cli._common import console, echo_written, fail, print_issues
from triage.cli.simulate import parse_volumes, print_next_steps, print_noise_floor
from triage.ingest import load
from triage.ingest.replay import load_replays
from triage.pricing import PricingTable, UnknownModelError
from triage.report.json_out import SIMULATE_JSON, SimulateEnvelope, load_simulation_envelope
from triage.report.outcomes_out import OUTCOMES_JSONL, OutcomesFile, load_outcomes_file
from triage.report.simulate import SimulateReportInput, write_simulation_reports
from triage.simulate.models import ReplayTask
from triage.simulate.volume import usage_volume


def _check_same_run(envelope: SimulateEnvelope, saved: OutcomesFile) -> None:
    """Refuse an outcomes file that belongs to a different run than the summary JSON."""
    result = envelope.result
    if saved.header.judge_model != result.judge_model:
        raise ValueError(
            f"{OUTCOMES_JSONL} was graded by {saved.header.judge_model or 'no judge'} but "
            f"{SIMULATE_JSON} by {result.judge_model or 'no judge'}: files from different runs"
        )
    extra = sorted({o.model for o in saved.outcomes if not o.noise_floor} - set(result.targets))
    if extra:
        raise ValueError(
            f"{OUTCOMES_JSONL} has models {', '.join(extra)} that {SIMULATE_JSON} did not "
            "test: files from different runs"
        )
    if any(o.noise_floor for o in saved.outcomes) != bool(result.noise_floor):
        raise ValueError(
            f"only one of {OUTCOMES_JSONL} and {SIMULATE_JSON} has a noise floor: "
            "files from different runs"
        )


def _replay_tasks(spec: str, saved: OutcomesFile) -> list[ReplayTask]:
    """The replayed tasks, in file order, limited to the ones this run actually sent."""
    replays = load_replays(spec)
    print_issues(replays.issues)
    wanted = {o.task_id for o in saved.outcomes}
    tasks = [t for t in replays.tasks if t.task_id in wanted]
    missing = len(wanted - {t.task_id for t in tasks})
    if missing:
        console.print(
            f"[yellow]warning:[/yellow] {missing:,} replayed task(s) are not in "
            f"{escape(replays.source)}; their failure examples show no request text"
        )
    return tasks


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
            "and the caching / Batch API tips. Optional.",
        ),
    ] = None,
    volume: Annotated[
        list[str] | None,
        typer.Option(
            "--volume",
            metavar="FEATURE=N",
            help="Requests a month for a feature, for the monthly savings; repeat per "
            "feature. Default: 1,000 a month.",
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
    min_pass_rate: Annotated[
        float | None,
        typer.Option(
            "--min-pass-rate",
            min=0.0,
            max=1.0,
            help="Quality bar a switch must clear, as a proportion (default 0.9).",
        ),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Where to write the reports (default: FOLDER)."),
    ] = None,
) -> None:
    """Rebuild the simulate reports from a saved run: no API key, no network, no cost."""
    volumes = parse_volumes(volume)
    folder = folder.expanduser()
    if folder.is_file():
        folder = folder.parent
    if not folder.is_dir():
        raise fail(f"no such folder: {folder}")
    try:
        envelope = load_simulation_envelope(folder)
        saved = load_outcomes_file(folder)
        _check_same_run(envelope, saved)
        pricing = PricingTable.load()
        tasks = [] if replay is None else _replay_tasks(replay, saved)
        usage_spend = None
        if usage is not None:
            ingested = load(usage)
            print_issues(ingested.issues)
            usage_spend = usage_volume(ingested.records, pricing)
    except (OSError, UnknownModelError, ValueError) as exc:  # IngestError included
        raise fail(str(exc)) from exc

    out = output_dir.expanduser() if output_dir else folder
    data = SimulateReportInput(
        result=envelope.result,
        outcomes=saved.outcomes,
        tasks=tasks,
        usage=usage_spend,
        volumes=volumes,
        min_pass_rate=min_pass_rate,
    )
    view = data.view(pricing)
    try:
        out.mkdir(parents=True, exist_ok=True)
        written = write_simulation_reports(
            data, out, view=view, json_output=False, generated_at=envelope.generated_at
        )
    except OSError as exc:
        raise fail(f"cannot write the reports: {exc}") from exc
    print_noise_floor(view)
    print_next_steps(view)
    echo_written(written.md, written.html)
