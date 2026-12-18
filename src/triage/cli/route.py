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

from triage.cli._app import app
from triage.cli._common import console, echo_written, fail, print_issues
from triage.cli.report import check_same_run
from triage.pricing import PricingTable, UnknownModelError
from triage.report.format import model_name
from triage.report.json_out import SIMULATE_JSON, load_simulation_envelope
from triage.report.outcomes_out import OUTCOMES_JSONL, load_outcomes_file, saved_replay_path
from triage.report.route import caution, headline, shipped_line, write_route_reports
from triage.route.data import RouteData, build_route_data, too_few_labels
from triage.route.models import write_route_json
from triage.simulate.replay_load import load_replays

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
) -> RouteData:
    envelope = load_simulation_envelope(folder)
    saved = load_outcomes_file(folder)
    check_same_run(envelope, saved)
    spec = replay if replay is not None else saved.header.settings.replay
    if spec is None:
        raise ValueError("the run did not record its replay file: pass --replay")
    if replay is None:
        spec = saved_replay_path(folder, spec)
    replays = load_replays(spec)
    print_issues(replays.issues)
    return build_route_data(
        saved.outcomes,
        replays.tasks,
        pricing=PricingTable.load(),
        candidate=candidate,
        feature=feature,
        prompt_version=prompt_version,
    )


@app.command()
def route(
    folder: Annotated[
        Path,
        typer.Argument(
            metavar="RUN_FOLDER",
            help=f"Folder a simulate run wrote: {SIMULATE_JSON} and {OUTCOMES_JSONL}.",
        ),
    ],
    replay: Annotated[
        str | None,
        typer.Option(
            "--replay",
            metavar="FILE_OR_GLOB",
            help="The replay file the run used, for the request text and logged costs. "
            "Default: the path the run read it from.",
        ),
    ] = None,
    candidate: Annotated[
        str | None,
        typer.Option(
            "--candidate", metavar="MODEL", help="The cheaper model to route to (if several)."
        ),
    ] = None,
    feature: Annotated[
        str | None,
        typer.Option("--feature", metavar="NAME", help="The feature to learn (if several)."),
    ] = None,
    prompt_version: Annotated[
        str | None,
        typer.Option(
            "--prompt-version",
            metavar="VERSION",
            help="The prompt version to learn (if the feature ran several; never pooled).",
        ),
    ] = None,
    min_quality: Annotated[
        float,
        typer.Option(
            "--min-quality",
            min=0.0,
            max=1.0,
            help="Quality the routed traffic must keep, as a proportion.",
        ),
    ] = 0.9,
    folds: Annotated[
        int, typer.Option("--folds", min=2, max=20, help="Cross-validation folds.")
    ] = 5,
    seed: Annotated[int, typer.Option("--seed", help="Seed for the folds and the model.")] = 0,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Where to write the files (default: RUN_FOLDER)."),
    ] = None,
) -> None:
    """Learn which requests the cheaper model handles: free, offline, honest about the data."""
    trainer = _trainer()
    folder = folder.expanduser()
    if folder.is_file():
        folder = folder.parent
    if not folder.is_dir():
        raise fail(f"no such folder: {folder}")
    try:
        data = _load(folder, replay, candidate, feature, prompt_version)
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
        written = write_route_reports(envelope, out)
    except OSError as exc:
        raise fail(f"cannot write the route files: {exc}") from exc
    console.print(f"[bold]{escape(headline(envelope, plain=True))}.[/bold]")
    warning = caution(envelope)
    if warning:
        console.print(f"[yellow]caution:[/yellow] {escape(warning)}")
    console.print(f"{escape(shipped_line(envelope))}.")
    echo_written(json_path, written.md, written.html)
