"""The simulation report: Markdown, self-contained HTML and the JSON envelope."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from triage.pricing import PricingTable
from triage.report import simulate_charts
from triage.report._jinja import BUNDLED, HTML, MD, Currency, resolve_currency
from triage.report.json_out import write_simulation_json
from triage.report.paths import ReportPaths
from triage.report.simulate_view import SimulationView, build_view
from triage.simulate.models import CandidateOutcome, ReplayTask, SimulationResult
from triage.simulate.volume import UsageVolume

REPORT_STEM = "triage-simulate"


class SimulateReportInput(BaseModel):
    """Everything the simulate report is drawn from, in one value.

    `min_pass_rate` is the quality bar a downgrade must clear (the reports default it to
    90%); `min_requests` is the graded requests it needs before it can pass (default 20);
    `tasks` lets the failure examples show each request and its original answer;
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
    min_requests: int | None = Field(default=None, ge=1)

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
            self.min_requests,
        )


def _input(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    min_pass_rate: float | None,
    tasks: Sequence[ReplayTask],
    usage: UsageVolume | None,
    volumes: Mapping[str, int] | None,
) -> SimulateReportInput:
    """Accept a bundled input, or a bare result plus the loose keyword arguments.

    A bundle already carries those arguments, so passing both is a mistake, not an override.
    """
    if isinstance(report, SimulateReportInput):
        loose = (outcomes, min_pass_rate, tasks, usage, volumes)
        if any(value is not None and value != () for value in loose):
            raise TypeError(
                "pass a SimulateReportInput or a SimulationResult with loose arguments, not both"
            )
        return report
    return SimulateReportInput(
        result=report,
        outcomes=list(outcomes),
        tasks=list(tasks),
        usage=usage,
        volumes=None if volumes is None else dict(volumes),
        min_pass_rate=min_pass_rate,
    )


def _context(
    report: SimulateReportInput,
    view: SimulationView | None,
    generated_at: datetime | None,
    currency: Currency = None,
) -> dict[str, object]:
    when = generated_at if generated_at is not None else datetime.now(UTC)
    return {
        "r": report.result,
        "fx": resolve_currency(currency),
        "v": view if view is not None else report.view(),
        "generated": when.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC"),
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
    generated_at: datetime | None = None,
) -> str:
    """`view`, when given, must be `report.view()`; it saves building it again.

    `generated_at` is the time the report says it was made (default: now).
    """
    data = _input(report, outcomes, min_pass_rate, tasks, usage, volumes)
    return MD.get_template("simulate.md.j2").render(_context(data, view, generated_at))


def render_html(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome] = (),
    *,
    view: SimulationView | None = None,
    min_pass_rate: float | None = None,
    tasks: Sequence[ReplayTask] = (),
    usage: UsageVolume | None = None,
    volumes: Mapping[str, int] | None = None,
    generated_at: datetime | None = None,
    currency: Currency = BUNDLED,
) -> str:
    """`view`, when given, must be `report.view()`; it saves building it again.

    `generated_at` is the time the report says it was made (default: now). `currency` is the
    $/£ switch's rate (None hides it; default: the bundled table's).
    """
    data = _input(report, outcomes, min_pass_rate, tasks, usage, volumes)
    html = HTML.get_template("simulate.html.j2")
    return html.render(_context(data, view, generated_at, currency))


def write_simulation_reports(
    report: SimulateReportInput | SimulationResult,
    outcomes: Sequence[CandidateOutcome] | str | os.PathLike[str] = (),
    out_dir: str | os.PathLike[str] | None = None,
    *,
    view: SimulationView | None = None,
    pricing: PricingTable | None = None,
    source: str | None = None,
    json_output: bool = True,
    generated_at: datetime | None = None,
    min_pass_rate: float | None = None,
    tasks: Sequence[ReplayTask] = (),
    usage: UsageVolume | None = None,
    volumes: Mapping[str, int] | None = None,
    currency: Currency = BUNDLED,
) -> ReportPaths:
    """Write `triage-simulate.{md,html,json}` into the existing directory `out_dir`.

    Call it as `(report_input, out_dir, ...)`, or the v1 way: `(result, outcomes, out_dir,
    min_pass_rate=..., tasks=..., usage=..., volumes=...)`. `view`, when given, must be the
    input's `.view(pricing)`. The JSON envelope's source is `source`, falling back to
    `result.source`. Every file carries the one `generated_at` time (default: now), so a
    rebuilt report can show the time of the run it came from.
    """
    if isinstance(outcomes, str | os.PathLike):  # (report, out_dir): no outcomes argument
        if out_dir is not None:
            raise TypeError("write_simulation_reports() got two output directories")
        outcomes, out_dir = (), outcomes
    if out_dir is None:
        raise TypeError("write_simulation_reports() missing required argument: 'out_dir'")
    data = _input(report, outcomes, min_pass_rate, tasks, usage, volumes)
    out = Path(out_dir)
    when = generated_at if generated_at is not None else datetime.now(UTC)
    shown = view if view is not None else data.view(pricing)
    md_path, html_path = out / f"{REPORT_STEM}.md", out / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(data, view=shown, generated_at=when), encoding="utf-8")
    html = render_html(data, view=shown, generated_at=when, currency=currency)
    html_path.write_text(html, encoding="utf-8")
    json_path = None
    if json_output:
        json_source = source if source is not None else data.result.source or ""
        json_path = write_simulation_json(data.result, json_source, out, generated_at=when)
    return ReportPaths(md_path, html_path, json_path)
