"""The audit report: Markdown, self-contained HTML and the JSON envelope."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from triage.aliases import short_id
from triage.audit.models import AuditResult
from triage.db import UNKNOWN_KEY
from triage.report import audit_charts
from triage.report._jinja import BUNDLED, HTML, MD, Currency, resolve_currency
from triage.report.json_out import write_audit_json
from triage.report.paths import ReportPaths

REPORT_STEM = "triage-audit"


def _report_date(now: datetime) -> str:
    return f"{now.day} {now:%b %Y, %H:%M}"


def _context(
    result: AuditResult, source: str | None, currency: Currency = None
) -> dict[str, object]:
    c = result.concentration
    named = [*c.by_api_key, *c.by_workspace]
    return {
        "r": result,
        "source": source,
        "fx": resolve_currency(currency),
        "generated": _report_date(datetime.now(UTC)),
        "pie": audit_charts.build_pie(c.by_family),
        "timeline": audit_charts.build_timeline(result.spend_over_time, result.time_unit),
        # (column title, section heading, rows); a breakdown the logs can't make (every row
        # unknown, as in logs without API key or workspace) is left out rather than shown empty.
        "concentration": [
            (title, heading, rows)
            for title, heading, rows in (
                ("Feature", "By feature", c.by_feature),
                ("API key", "By API key", c.by_api_key),
                ("Workspace", "By workspace", c.by_workspace),
            )
            if heading == "By feature" or any(row.key != UNKNOWN_KEY for row in rows)
        ],
        # Oversized max_tokens: the Suggested column only when some row has a lower cap.
        "suggest_column": any(g.suggested_max_tokens for g in result.max_tokens_groups),
        # The Markdown tables' API keys column, only when some flagged prompt has a known key.
        "keys_column": any(
            k != UNKNOWN_KEY
            for f in [*result.uncached_repeats, *result.cliff_groups]
            for k in f.api_keys
        ),
        # Suggest --aliases only when the report actually shows opaque IDs.
        "alias_tip": any(short_id(s.key) != s.key for s in named),
    }


def render_markdown(result: AuditResult, *, source: str | None = None) -> str:
    return MD.get_template("report.md.j2").render(_context(result, source))


def render_html(
    result: AuditResult, *, source: str | None = None, currency: Currency = BUNDLED
) -> str:
    """`currency` is the $/£ switch's rate (None hides it; default: the bundled table's)."""
    return HTML.get_template("report.html.j2").render(_context(result, source, currency))


def write_audit_reports(
    result: AuditResult,
    source: str,
    out_dir: Path,
    *,
    json_output: bool = True,
    currency: Currency = BUNDLED,
) -> ReportPaths:
    """Write `triage-audit.{md,html,json}` into the existing directory `out_dir`."""
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(result, source=source), encoding="utf-8")
    html_path.write_text(render_html(result, source=source, currency=currency), encoding="utf-8")
    json_path = write_audit_json(result, source, out_dir) if json_output else None
    return ReportPaths(md_path, html_path, json_path)
