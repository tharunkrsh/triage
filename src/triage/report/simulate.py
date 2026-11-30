"""The simulation report: Markdown, self-contained HTML and the JSON envelope."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from triage.report import simulate_charts
from triage.report._jinja import HTML, MD
from triage.report.json_out import write_simulation_json
from triage.report.paths import ReportPaths
from triage.simulate.models import CandidateOutcome, CandidateSummary, SimulationResult

REPORT_STEM = "triage-simulate"
_MAX_FAILURES = 20
_MAX_EXCERPT = 500


class _Failure(NamedTuple):
    outcome: CandidateOutcome
    reason: str
    excerpt: str


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_EXCERPT else text[:_MAX_EXCERPT] + "…"


def _failure(outcome: CandidateOutcome) -> _Failure:
    if outcome.status != "succeeded":
        return _Failure(outcome, f"replay {outcome.status}", "")
    reasons = []
    if outcome.det is not None:
        reasons += [f"{c.name}: {c.detail or 'failed'}" for c in outcome.det.checks if not c.passed]
    if outcome.judge is not None and not outcome.judge.passed:
        reasons.append(f"judge ({outcome.judge.score}/5): {outcome.judge.rationale}")
    excerpt = ""
    if (response := outcome.response) is not None:
        calls = " ".join(f"{c.name}({c.input})" for c in response.tool_calls)
        excerpt = f"{response.text} {calls}".strip()
    return _Failure(outcome, _clip("; ".join(reasons)), _clip(excerpt))


def _best_value(result: SimulationResult) -> CandidateSummary | None:
    """The cheapest model on the Pareto frontier: nothing cheaper is reliably as good."""
    frontier = [s for s in result.overall if s.on_frontier]
    return min(frontier, key=lambda s: s.projected_cost_per_task, default=None)


def _context(result: SimulationResult, outcomes: Sequence[CandidateOutcome]) -> dict[str, object]:
    failed = [o for o in outcomes if o.status != "succeeded" or o.passed is False]
    return {
        "r": result,
        "best": _best_value(result),
        "graded": max((s.n for s in result.overall), default=0),
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "group_label": simulate_charts.group_label,
        "marks": {
            "radius": simulate_charts.RADIUS,
            "cap": simulate_charts.CAP,
            "low_n": simulate_charts.LOW_N,
        },
        "charts": simulate_charts.build_charts(result),
        "failures": [_failure(o) for o in failed[:_MAX_FAILURES]],
        "failure_count": len(failed),
    }


def render_markdown(result: SimulationResult, outcomes: Sequence[CandidateOutcome] = ()) -> str:
    return MD.get_template("simulate.md.j2").render(_context(result, outcomes))


def render_html(result: SimulationResult, outcomes: Sequence[CandidateOutcome] = ()) -> str:
    return HTML.get_template("simulate.html.j2").render(_context(result, outcomes))


def write_simulation_reports(
    result: SimulationResult,
    outcomes: Sequence[CandidateOutcome],
    out_dir: Path,
    *,
    source: str | None = None,
    json_output: bool = True,
) -> ReportPaths:
    """Write `triage-simulate.{md,html,json}` into the existing directory `out_dir`.

    The JSON envelope's source is `source`, falling back to `result.source`.
    """
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(result, outcomes), encoding="utf-8")
    html_path.write_text(render_html(result, outcomes), encoding="utf-8")
    json_path = None
    if json_output:
        json_source = source if source is not None else result.source or ""
        json_path = write_simulation_json(result, json_source, out_dir)
    return ReportPaths(md_path, html_path, json_path)
