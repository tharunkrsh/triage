"""The simulation report: Markdown, self-contained HTML and the JSON envelope."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from triage.report import simulate_charts
from triage.report._jinja import HTML, MD
from triage.report.json_out import write_simulation_json
from triage.report.paths import ReportPaths
from triage.report.simulate_view import build_view
from triage.simulate.models import CandidateOutcome, SimulationResult

REPORT_STEM = "triage-simulate"


def _context(
    result: SimulationResult, outcomes: Sequence[CandidateOutcome], bar: float | None
) -> dict[str, object]:
    return {
        "r": result,
        "v": build_view(result, outcomes, bar),
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "marks": {"radius": simulate_charts.RADIUS, "cap": simulate_charts.CAP},
    }


def render_markdown(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome] = (),
    *,
    min_pass_rate: float | None = None,
) -> str:
    return MD.get_template("simulate.md.j2").render(_context(result, outcomes, min_pass_rate))


def render_html(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome] = (),
    *,
    min_pass_rate: float | None = None,
) -> str:
    return HTML.get_template("simulate.html.j2").render(_context(result, outcomes, min_pass_rate))


def write_simulation_reports(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    out_dir: Path,
    *,
    source: str | None = None,
    json_output: bool = True,
    min_pass_rate: float | None = None,
) -> ReportPaths:
    """Write `triage-simulate.{md,html,json}` into the existing directory `out_dir`.

    The JSON envelope's source is `source`, falling back to `result.source`. `min_pass_rate`
    is the quality bar a downgrade must clear; the reports default it to 90%.
    """
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(
        render_markdown(result, outcomes, min_pass_rate=min_pass_rate), encoding="utf-8"
    )
    html_path.write_text(
        render_html(result, outcomes, min_pass_rate=min_pass_rate), encoding="utf-8"
    )
    json_path = None
    if json_output:
        json_source = source if source is not None else result.source or ""
        json_path = write_simulation_json(result, json_source, out_dir)
    return ReportPaths(md_path, html_path, json_path)
