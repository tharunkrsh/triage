"""`triage route`: learn which requests the cheaper model handles, from a saved simulate run.

Reads `triage-simulate.json` and `triage-simulate-outcomes.jsonl` from a run folder plus the
replay file for the request text, trains a router (TF-IDF + logistic regression, the optional
`triage[route]` extra), scores it with cross-validation on held-out requests and writes
`route.json`, `triage-route.md` and `triage-route.html`. No API key, no network, no cost.
Exit codes: 0 done, 1 error, 2 too few labelled requests to recommend anything.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType
from typing import Annotated

import typer
from rich.markup import escape

from triage.cli._app import HelpCommand, app
from triage.cli._common import OUTPUT_PANEL, console, echo_written, fail, print_issues
from triage.pricing import PricingTable, UnknownModelError
from triage.report.format import model_name
from triage.report.json_out import SIMULATE_JSON
from triage.report.outcomes_out import OUTCOMES_JSONL
from triage.report.route import caution, headline, shipped_line, write_route_reports
from triage.report.saved_run import open_run, run_tasks
from triage.route.data import RouteData, build_route_data, too_few_labels
from triage.route.gateway import gateway_config
from triage.route.models import write_route_json

EXIT_TOO_FEW = 2
INSTALL_HINT = (
    "`triage route` needs scikit-learn, which core triage does not install. Install the "
    'route extra: pip install "triage[route] @ git+https://github.com/tharunkrsh/triage.git" '
    "(or uv sync --extra route in a clone). The triage package on PyPI is an unrelated project."
)


def _trainer() -> ModuleType:
    """`triage.route.evaluate`, or a clean exit when the `route` extra is missing."""
    try:
        return importlib.import_module("triage.route.evaluate")
    except ImportError as exc:
        raise fail(INSTALL_HINT) from exc


def _print_counts(data: RouteData) -> None:
    c = data.counts
    version = f" (prompt {data.prompt_version})" if data.prompt_version else ""
    console.print(
        f"{escape(data.feature_label + version)} on {escape(model_name(data.candidate_model))}: "
        f"{c.labelled:,} labelled requests ({c.passed:,} passed, {c.failed:,} failed); "
        f"left out {c.unlabelled:,} errored or ungraded and {c.missing_text:,} not in the "
        "replay file."
    )


def _load(
    folder: Path,
    replay: str | None,
    candidate: str | None,
    feature: str | None,
    prompt_version: str | None,
    pricing: PricingTable,
) -> RouteData:
    run = open_run(folder)
    found = run_tasks(run, replay, required=True)
    print_issues(found.issues)
    return build_route_data(
        run.outcomes,
        found.tasks,
        pricing=pricing,
        candidate=candidate,
        feature=feature,
        prompt_version=prompt_version,
    )


LEARN_PANEL = "What to learn"
CHECK_PANEL = "Quality and validation"

ROUTE_EPILOG = """\
[bold]Examples[/bold]
  # One-time setup in a clone: the optional scikit-learn extra
  uv sync --extra route
  # Learn which invoice requests Haiku 5.5 can take
  triage route reports/ --candidate haiku-5-5 --feature invoice-extraction
  # A stricter quality bar, written somewhere else
  triage route reports/ --min-quality 0.95 -o router/
Docs: https://github.com/tharunkrsh/triage#route-options"""


@app.command(cls=HelpCommand, epilog=ROUTE_EPILOG)
def route(
    folder: Annotated[
        Path,
        typer.Argument(
            metavar="RUN_FOLDER",
            help=f"Folder a simulate run wrote: {SIMULATE_JSON} and {OUTCOMES_JSONL}.",
        ),
    ],
    candidate: Annotated[
        str | None,
        typer.Option(
            "--candidate",
            metavar="MODEL",
            rich_help_panel=LEARN_PANEL,
            help="The cheaper model to route to. Needed only if the run tested several.",
        ),
    ] = None,
    feature: Annotated[
        str | None,
        typer.Option(
            "--feature",
            metavar="NAME",
            rich_help_panel=LEARN_PANEL,
            help="The feature to learn. Needed only if the run has several.",
        ),
    ] = None,
    prompt_version: Annotated[
        str | None,
        typer.Option(
            "--prompt-version",
            metavar="VERSION",
            rich_help_panel=LEARN_PANEL,
            help="The prompt version to learn. Needed only if the feature ran several; they are "
            "never pooled.",
        ),
    ] = None,
    replay: Annotated[
        str | None,
        typer.Option(
            "--replay",
            metavar="FILE_OR_GLOB",
            rich_help_panel=LEARN_PANEL,
            help="The replay file the run used, for the request text and logged costs. "
            "Default: the path the run read it from.",
        ),
    ] = None,
    min_quality: Annotated[
        float,
        typer.Option(
            "--min-quality",
            metavar="RATE",
            min=0.0,
            max=1.0,
            show_default=False,
            rich_help_panel=CHECK_PANEL,
            help="Quality (0 to 1) the routed traffic must keep. Default: 0.9.",
        ),
    ] = 0.9,
    folds: Annotated[
        int,
        typer.Option(
            "--folds",
            metavar="K",
            min=2,
            max=20,
            show_default=False,
            rich_help_panel=CHECK_PANEL,
            help="Cross-validation folds: every figure is measured on held-out requests. "
            "Default: 5.",
        ),
    ] = 5,
    seed: Annotated[
        int,
        typer.Option(
            "--seed",
            metavar="SEED",
            show_default=False,
            rich_help_panel=CHECK_PANEL,
            help="Seed for the folds and the model. Default: 0.",
        ),
    ] = 0,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            "-o",
            metavar="DIR",
            rich_help_panel=OUTPUT_PANEL,
            help="Folder for route.json and the reports; created if missing. Default: RUN_FOLDER.",
        ),
    ] = None,
    show_gateway_config: Annotated[
        bool,
        typer.Option(
            "--gateway-config",
            rich_help_panel=OUTPUT_PANEL,
            help="Also print the TOML lines that list this route in an LLM gateway's config.",
        ),
    ] = False,
) -> None:
    """Which requests can the cheaper model take? Learn it from a saved run. Offline, free.

    Writes route.json (load it in your app to send only those requests to the cheaper model)
    and triage-route.md and .html. Needs the route extra (scikit-learn). Exits 2 with fewer
    than 100 labelled requests, or fewer than 20 that pass or 20 that fail.
    """
    trainer = _trainer()
    try:
        pricing = PricingTable.load()
        data = _load(folder, replay, candidate, feature, prompt_version, pricing)
    except (OSError, UnknownModelError, ValueError) as exc:  # IngestError included
        raise fail(str(exc)) from exc
    _print_counts(data)
    refusal = too_few_labels(data.counts)
    if refusal is not None:
        console.print(f"[red]refused:[/red] {escape(refusal)}")
        raise typer.Exit(EXIT_TOO_FEW)
    try:
        envelope = trainer.train_route(
            data, min_quality=min_quality, folds=folds, seed=seed, source=str(folder)
        )
    except ValueError as exc:  # RouteError included
        raise fail(str(exc)) from exc
    out = output_dir.expanduser() if output_dir else folder
    try:
        out.mkdir(parents=True, exist_ok=True)
        json_path = write_route_json(envelope, out)
        written = write_route_reports(envelope, out, currency=pricing.config.currency)
    except OSError as exc:
        raise fail(f"cannot write the route files: {exc}") from exc
    console.print(f"[bold]{escape(headline(envelope, plain=True))}.[/bold]")
    warning = caution(envelope)
    if warning:
        console.print(f"[yellow]caution:[/yellow] {escape(warning)}")
    console.print(f"{escape(shipped_line(envelope))}.")
    echo_written(json_path, written.md, written.html)
    if show_gateway_config:
        if envelope.threshold is None:
            typer.echo("No gateway config: this route sends nothing to the cheaper model.")
        else:
            typer.echo(gateway_config(envelope.feature, json_path))
