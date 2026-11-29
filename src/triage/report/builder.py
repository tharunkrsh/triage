"""Render audit and simulation results as Markdown or self-contained HTML (Jinja2)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import NamedTuple

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from triage.aliases import short_id
from triage.audit.models import AuditResult, Seen, SwitchEvidence
from triage.pricing import model_family
from triage.report import audit_charts
from triage.simulate import charts
from triage.simulate.charts import build_charts, group_label
from triage.simulate.models import (
    CandidateOutcome,
    SimulationResult,
    WilsonInterval,
)
from triage.timefilter import TimeWindow

TEMPLATES = Path(__file__).parent / "templates"
_CENT = Decimal("0.01")
_MAX_FAILURES = 20
_MAX_EXCERPT = 500
MAX_DETAIL_ROWS = 100  # per-request rows listed under each grouped finding

DETECTOR_LABELS = {
    "uncached_repeat": "Prompt caching",
    "haiku_cliff": "Price cliff",
    "bloated_max_tokens": "max_tokens",
    "model_switch": "Cheaper model · untested",
}

# Switch evidence from `audit --with-simulation`; replaces the "untested" wording.
VERDICT_LABELS = {
    "holds": "quality holds",
    "below": "below threshold",
    "unrated": "simulated, unrated",
}


def when(value: datetime | None) -> str:
    return "" if value is None else f"{value.day} {value:%b %Y %H:%M} UTC"


def window_text(window: TimeWindow) -> str:
    """'2026-11-20 00:00 to 2026-11-27 00:00 (UTC)'; an open bound reads earliest/latest."""
    since = "earliest" if window.since is None else f"{window.since:%Y-%m-%d %H:%M}"
    until = "latest" if window.until is None else f"{window.until:%Y-%m-%d %H:%M}"
    return f"{since} to {until} (UTC)"


def span(seen: Seen) -> str:
    """'18–24 Nov 2026 · peak 14:00 UTC', or one timestamp for a single request."""
    first, last = seen.first, seen.last
    if first is None or last is None:
        return "–"
    if first == last:
        return when(first)
    if first.date() == last.date():
        dates = f"{first.day} {first:%b %Y}"
    elif (first.year, first.month) == (last.year, last.month):
        dates = f"{first.day}–{last.day} {last:%b %Y}"
    elif first.year == last.year:
        dates = f"{first.day} {first:%b} – {last.day} {last:%b %Y}"
    else:
        dates = f"{first.day} {first:%b %Y} – {last.day} {last:%b %Y}"
    peak = "" if seen.peak_hour is None else f" · peak {seen.peak_hour:02d}:00 UTC"
    return dates + peak


def short_list(values: Sequence[str]) -> str:
    return ", ".join(short_id(v) for v in values)


def usd(value: Decimal | float | int) -> str:
    amount = Decimal(str(value))
    if 0 < amount < _CENT / 2:
        return "<$0.01"
    return f"${amount.quantize(_CENT, rounding=ROUND_HALF_UP):,}"


def tokens(value: int) -> str:
    return f"{value:,}"


def pct(share: float) -> str:
    return f"{share:.1%}"


def ratio(value: float | None) -> str:
    return "n/a (no output)" if value is None else f"{value:,.1f}x"


def md_cell(value: object) -> str:
    """Make a value safe inside a Markdown table cell."""
    text = "" if value is None else str(value)
    return text.replace("|", "&#124;").replace("\r", " ").replace("\n", " ")


def ci(interval: WilsonInterval | None) -> str:
    """A proportion with its Wilson bounds and sample size; "n/a" without evidence."""
    if interval is None or interval.p_hat is None:
        return "n/a (n=0)"
    return f"{pct(interval.p_hat)} [{pct(interval.low)}–{pct(interval.high)}], n={interval.n}"


def quality(evidence: SwitchEvidence | None) -> str:
    """'92.0% (CI 85.1%–96.2%, n=40)', always with the interval and sample size."""
    if evidence is None:
        return "untested"
    rate = evidence.pass_rate
    if rate.p_hat is None:
        return "n/a (n=0)"
    text = f"{pct(rate.p_hat)} (CI {pct(rate.low)}–{pct(rate.high)}, n={rate.n})"
    return text + (", feature-only match" if evidence.match == "feature" else "")


def usd_fine(value: Decimal | None) -> str:
    """Per-task amounts are often far below a cent."""
    return "n/a" if value is None else f"${value:,.6f}"


def md_text(value: object) -> str:
    """`md_cell` for model-written text: also neutralises HTML, links and images."""
    text = "" if value is None else str(value)
    for char, entity in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ("[", "&#91;")):
        text = text.replace(char, entity)
    return md_cell(text)


def _environment(*, html: bool) -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=html,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(usd=usd, tokens=tokens, pct=pct, ratio=ratio, md=md_cell)
    env.filters.update(ci=ci, usd_fine=usd_fine, md_text=md_text, quality=quality)
    env.filters.update(short=short_id, short_list=short_list, span=span, when=when)
    env.filters.update(window=window_text)
    env.filters.update(family=audit_charts.family_name, model_family=model_family)
    env.globals["detector_label"] = DETECTOR_LABELS.get
    env.globals["verdict_label"] = VERDICT_LABELS.get
    env.globals["max_detail_rows"] = MAX_DETAIL_ROWS
    return env


_MD = _environment(html=False)
_HTML = _environment(html=True)


def _report_date(now: datetime) -> str:
    return f"{now.day} {now:%b %Y, %H:%M}"


def _context(result: AuditResult, source: str | None) -> dict[str, object]:
    c = result.concentration
    named = [*c.by_api_key, *c.by_workspace]
    return {
        "r": result,
        "source": source,
        "generated": _report_date(datetime.now(UTC)),
        "pie": audit_charts.build_pie(c.by_family),
        "timeline": audit_charts.build_timeline(result.spend_over_time, result.time_unit),
        # (column title, section heading, rows)
        "concentration": [
            ("Feature", "By feature", c.by_feature),
            ("API key", "By API key", c.by_api_key),
            ("Workspace", "By workspace", c.by_workspace),
        ],
        # Suggest --aliases only when the report actually shows opaque IDs.
        "alias_tip": any(short_id(s.key) != s.key for s in named),
    }


def render_markdown(result: AuditResult, *, source: str | None = None) -> str:
    return _MD.get_template("report.md.j2").render(_context(result, source))


def render_html(result: AuditResult, *, source: str | None = None) -> str:
    return _HTML.get_template("report.html.j2").render(_context(result, source))


# --------------------------------------------------------------------------- simulation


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


def _simulation_context(
    result: SimulationResult, outcomes: Sequence[CandidateOutcome]
) -> dict[str, object]:
    failed = [o for o in outcomes if o.status != "succeeded" or o.passed is False]
    return {
        "r": result,
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "group_label": group_label,
        "marks": {"radius": charts.RADIUS, "cap": charts.CAP, "low_n": charts.LOW_N},
        "charts": build_charts(result),
        "failures": [_failure(o) for o in failed[:_MAX_FAILURES]],
        "failure_count": len(failed),
    }


def render_simulation_markdown(
    result: SimulationResult, outcomes: Sequence[CandidateOutcome] = ()
) -> str:
    return _MD.get_template("simulate.md.j2").render(_simulation_context(result, outcomes))


def render_simulation_html(
    result: SimulationResult, outcomes: Sequence[CandidateOutcome] = ()
) -> str:
    return _HTML.get_template("simulate.html.j2").render(_simulation_context(result, outcomes))
