"""The simulation report: Markdown, self-contained HTML and the JSON envelope."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from triage.pricing import PricingTable
from triage.report import simulate_charts
from triage.report._jinja import HTML, MD
from triage.report.json_out import write_simulation_json
from triage.report.paths import ReportPaths
from triage.report.simulate_view import SimulationView, build_view
from triage.simulate.models import CandidateOutcome, ReplayTask, SimulationResult
from triage.simulate.volume import UsageVolume

REPORT_STEM = "triage-simulate"


class SimulateReportInput(BaseModel):
    """Everything the simulate report is drawn from, in one value.

    `min_pass_rate` is the quality bar a downgrade must clear (the reports default it to
    90%); `tasks` lets the failure examples show each request and its original answer;
    `usage` (from `--usage`) turns the headline savings into real dollars; `volumes` (from
    `--volume`) are monthly requests per feature for the next steps' monthly figures.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    result: SimulationResult
    outcomes: list[CandidateOutcome] = []
    tasks: list[ReplayTask] = []
    usage: UsageVolume | None = None
    volumes: dict[str, int] | None = None
    min_pass_rate: float | None = None

    def view(self, pricing: PricingTable | None = None) -> SimulationView:
        """What the report shows: build it once and share it between writers and terminal.

        `pricing` prices the caching and Batch API steps (default: the bundled table).
        """
        return build_view(
            self.result,
            self.outcomes,
            self.min_pass_rate,
            self.tasks,
            self.usage,
            self.volumes,
            pricing,
        )


def _input(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    min_pass_rate: float | None,
    tasks: Sequence[ReplayTask],
    usage: UsageVolume | None,
    volumes: Mapping[str, int] | None,
) -> SimulateReportInput:
    """Accept a bundled input, or a bare result plus the loose keyword arguments."""
    if isinstance(report, SimulateReportInput):
        return report
    return SimulateReportInput(
        result=report,
        outcomes=list(outcomes),
        tasks=list(tasks),
        usage=usage,
        volumes=None if volumes is None else dict(volumes),
        min_pass_rate=min_pass_rate,
    )


def _context(report: SimulateReportInput, view: SimulationView | None) -> dict[str, object]:
    return {
        "r": report.result,
        "v": view if view is not None else report.view(),
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "marks": {"radius": simulate_charts.RADIUS, "cap": simulate_charts.CAP},
    }


def render_markdown(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome] = (),
    *,
    view: SimulationView | None = None,
    min_pass_rate: float | None = None,
    tasks: Sequence[ReplayTask] = (),
    usage: UsageVolume | None = None,
    volumes: Mapping[str, int] | None = None,
) -> str:
    """`view`, when given, must be `report.view()`; it saves building it again."""
    data = _input(report, outcomes, min_pass_rate, tasks, usage, volumes)
    return MD.get_template("simulate.md.j2").render(_context(data, view))


def render_html(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome] = (),
    *,
    view: SimulationView | None = None,
    min_pass_rate: float | None = None,
    tasks: Sequence[ReplayTask] = (),
    usage: UsageVolume | None = None,
    volumes: Mapping[str, int] | None = None,
) -> str:
    """`view`, when given, must be `report.view()`; it saves building it again."""
    data = _input(report, outcomes, min_pass_rate, tasks, usage, volumes)
    return HTML.get_template("simulate.html.j2").render(_context(data, view))


def write_simulation_reports(
    report: SimulateReportInput,
    out_dir: Path,
    *,
    view: SimulationView | None = None,
    pricing: PricingTable | None = None,
    source: str | None = None,
    json_output: bool = True,
) -> ReportPaths:
    """Write `triage-simulate.{md,html,json}` into the existing directory `out_dir`.

    `view`, when given, must be `report.view(pricing)`. The JSON envelope's source is `source`,
    falling back to `report.result.source`.
    """
    shown = view if view is not None else report.view(pricing)
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(report, view=shown), encoding="utf-8")
    html_path.write_text(render_html(report, view=shown), encoding="utf-8")
    json_path = None
    if json_output:
        json_source = source if source is not None else report.result.source or ""
        json_path = write_simulation_json(report.result, json_source, out_dir)
    return ReportPaths(md_path, html_path, json_path)
