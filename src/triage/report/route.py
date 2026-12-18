"""The route report: `triage-route.md` and `triage-route.html`, plus the plain-English headline.

Everything shown comes from the `route.json` envelope (its held-out cross-validation metrics),
so the report can never claim more than the file an app will load.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from triage.report import route_charts
from triage.report._jinja import HTML, MD
from triage.report.format import model_name, usd
from triage.route.models import OperatingPoint, RouteEnvelope

REPORT_STEM = "triage-route"

SNIPPET = """\
from triage.route import choose, load_route, request_text

route = load_route("route.json")  # once, at startup
model = choose(request_text(messages), route)  # "{candidate}" or "{original}"
response = client.messages.create(model=model, max_tokens=1024, messages=messages)"""


class RoutePaths(NamedTuple):
    md: Path
    html: Path


def _range(point: OperatingPoint, dash: str) -> str:
    q = point.quality
    return f"[{q.low * 100:.0f}{dash}{q.high * 100:.0f}%]"


def _cost(point: OperatingPoint, arrow: str) -> str:
    cost = point.cost
    if cost is None:
        return ""
    text = f", cost per 1,000 {usd(cost.original_per_1k)} {arrow} {usd(cost.routed_per_1k)}"
    if cost.saving_share is not None:
        text += f", saves {cost.saving_share:.0%}"
    return text


def routes_anything(e: RouteEnvelope) -> bool:
    return e.threshold is not None and e.cv.point.routed > 0


def headline(e: RouteEnvelope, *, plain: bool = False) -> str:
    """One sentence: what to route, how good it stays on held-out requests, what it saves.

    `plain` uses ASCII "-" and "->" for terminals whose code page lacks "–" and "→".
    """
    dash, arrow = ("-", "->") if plain else ("–", "→")
    what = f"{e.feature} requests" if e.feature else "requests"
    point = e.cv.point
    if not routes_anything(e):
        return (
            f"Keep all {what} on {model_name(e.original_model)}: no threshold kept held-out "
            f"quality at {e.cv.min_quality:.0%} while sending any to "
            f"{model_name(e.candidate_model)}"
        )
    quality = point.quality.p_hat or 0.0
    return (
        f"Send {point.share_routed:.0%} of {what} to {model_name(e.candidate_model)}: "
        f"held-out quality {quality:.0%} {_range(point, dash)}{_cost(point, arrow)}"
    )


def caution(e: RouteEnvelope) -> str | None:
    """A warning when the held-out result does not clearly clear the bar."""
    if not routes_anything(e):
        return None
    q, bar = e.cv.point.quality, e.cv.min_quality
    if (q.p_hat or 0.0) < bar:
        return (
            f"On held-out requests the router's quality ({q.p_hat:.0%}) is below your "
            f"{bar:.0%} bar: the threshold that worked on training data did not carry over. "
            "Treat this router as unproven and gather more labelled requests."
        )
    if q.low < bar:
        return (
            f"The likely range reaches down to {q.low:.0%}, below your {bar:.0%} bar: "
            "more labelled requests would narrow it."
        )
    return None


def _context(e: RouteEnvelope, generated_at: datetime | None) -> dict[str, object]:
    when = generated_at if generated_at is not None else e.generated_at
    return {
        "e": e,
        "headline": headline(e),
        "caution": caution(e),
        "routes": routes_anything(e),
        "chart": route_charts.build_route_chart(e.cv),
        "marks": {"radius": route_charts.RADIUS, "cap": route_charts.CAP},
        "snippet": SNIPPET.format(candidate=e.candidate_model, original=e.original_model),
        "rows": [
            ("Always the original", None),
            ("This router", e.cv.point),
            ("Perfect router", e.cv.oracle),
            ("Route everything", e.cv.route_all),
        ],
        "generated": when.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC"),
    }


def render_markdown(e: RouteEnvelope, *, generated_at: datetime | None = None) -> str:
    return MD.get_template("route.md.j2").render(_context(e, generated_at))


def render_html(e: RouteEnvelope, *, generated_at: datetime | None = None) -> str:
    return HTML.get_template("route.html.j2").render(_context(e, generated_at))


def write_route_reports(e: RouteEnvelope, out_dir: Path) -> RoutePaths:
    """Write `triage-route.md` and `triage-route.html` into the existing `out_dir`."""
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(e), encoding="utf-8")
    html_path.write_text(render_html(e), encoding="utf-8")
    return RoutePaths(md_path, html_path)
