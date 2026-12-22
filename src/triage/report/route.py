"""The route report: `triage-route.md` and `triage-route.html`, plus the plain-English headline.

Everything shown comes from the `route.json` envelope (its held-out cross-validation metrics),
so the report can never claim more than the file an app will load. The headline follows the
envelope's `decision`, which the shipped threshold is validated against.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from triage.report import route_charts
from triage.report._jinja import BUNDLED, HTML, MD, Currency, resolve_currency
from triage.report.format import model_name, usd
from triage.route.models import OperatingPoint, RouteEnvelope
from triage.route.signal import SIGNAL_ALPHA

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
    """Does the shipped `route.json` send any request to the candidate?"""
    return e.decision in ("route", "route_all")


def _held_out(e: RouteEnvelope, dash: str) -> str:
    """'sent 30% to Haiku 5.5 at quality 91% [87-93%]': the router's held-out result."""
    p = e.cv.point
    return (
        f"sent {p.share_routed:.0%} to {model_name(e.candidate_model)} at quality "
        f"{p.quality.p_hat or 0.0:.0%} {_range(p, dash)}"
    )


def headline(e: RouteEnvelope, *, plain: bool = False) -> str:
    """One sentence: what `route.json` does, how good it stays held out, what it saves.

    It follows `e.decision`, the one recommendation the shipped file also follows.
    `plain` uses ASCII "-" and "->" for terminals whose code page lacks "–" and "→".
    """
    dash, arrow = ("-", "->") if plain else ("–", "→")
    what = f"{e.feature} requests" if e.feature else "requests"
    cand, orig = model_name(e.candidate_model), model_name(e.original_model)
    keep = f"Keep all {what} on {orig}"
    point, every = e.cv.point, e.cv.route_all
    if e.decision == "route":
        return (
            f"Send {point.share_routed:.0%} of {what} to {cand}: held-out quality "
            f"{point.quality.p_hat or 0.0:.0%} {_range(point, dash)}{_cost(point, arrow)}"
        )
    if e.decision == "route_all":
        return (
            f"Send all {what} to {cand}: held-out quality {every.quality.p_hat or 0.0:.0%} "
            f"{_range(every, dash)}{_cost(every, arrow)}; the router found nothing better than "
            "sending everything"
        )
    if e.decision == "keep_no_signal":
        return (
            f"{keep}: held out the router {_held_out(e, dash)}, not clearly better than "
            f"sending a random {point.share_routed:.0%} (expected "
            f"{e.cv.signal.random_quality:.0%}), so it shows no learned signal"
        )
    if e.decision == "keep_shipped_none":
        return (
            f"{keep} for now: held out the router {_held_out(e, dash)}, but fitted on all "
            f"{e.shipped.n:,} requests it routes none of them"
        )
    return (
        f"{keep}: no threshold kept held-out quality at {e.cv.min_quality:.0%} while "
        f"sending any to {cand}"
    )


def shipped_line(e: RouteEnvelope) -> str:
    """What the shipped `route.json` does, next to the held-out share."""
    s, cand = e.shipped, model_name(e.candidate_model)
    if e.threshold is None:
        return (
            f"route.json never routes: every request stays on {model_name(e.original_model)} "
            f"(held out, the recipe sent {e.cv.point.share_routed:.0%})"
        )
    return (
        f"route.json sends {s.share_routed:.0%} of the {s.n:,} labelled requests to {cand} "
        f"at threshold {e.threshold:.4f} (held out: {e.cv.point.share_routed:.0%})"
    )


def signal_line(e: RouteEnvelope) -> str:
    """The router against random routing at the same share, in words."""
    sig, p = e.cv.signal, e.cv.point
    auc = f"Held-out AUC {sig.auc:.2f} (0.50 is guessing). " if sig.auc is not None else ""
    if sig.p_value is None:
        return f"{auc}Nothing was routed held out, so there is no routing to test."
    if p.routed == p.n:
        return f"{auc}Held out the router sent every request, so there was no choice to test."
    verdict = "better than random" if sig.learned else "not clearly better than random"
    return (
        f"{auc}Sending a random {p.share_routed:.0%} would keep quality at "
        f"{sig.random_quality:.0%} on average. The chance that a random pick of that size "
        f"fails as rarely as the router's did is p = {sig.p_value:.3f} (one-sided "
        f"hypergeometric test; below {SIGNAL_ALPHA} counts as a learned signal): {verdict}."
    )


def caution(e: RouteEnvelope) -> str | None:
    """A warning when the held-out result does not clearly clear the bar."""
    if not routes_anything(e):
        return None
    point = e.cv.point if e.decision == "route" else e.cv.route_all
    q, bar = point.quality, e.cv.min_quality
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


class RandomRow(NamedTuple):
    """Random routing at the router's held-out share: expected quality and cost."""

    share: float
    quality: float
    cost_per_1k: Decimal | None
    saving: float | None


def _random_row(e: RouteEnvelope) -> RandomRow:
    share, every = e.cv.point.share_routed, e.cv.route_all.cost
    cost = saving = None
    if every is not None:
        cost = every.original_per_1k + (every.routed_per_1k - every.original_per_1k) * Decimal(
            str(share)
        )
        if every.saving_share is not None:
            saving = share * every.saving_share
    return RandomRow(share, e.cv.signal.random_quality, cost, saving)


def _context(
    e: RouteEnvelope, generated_at: datetime | None, currency: Currency = None
) -> dict[str, object]:
    when = generated_at if generated_at is not None else e.generated_at
    return {
        "e": e,
        "fx": resolve_currency(currency),
        "headline": headline(e),
        "caution": caution(e),
        "shipped_line": shipped_line(e),
        "signal_line": signal_line(e),
        "random_row": _random_row(e),
        "chart": route_charts.build_route_chart(e.cv),
        "marks": {"radius": route_charts.RADIUS, "cap": route_charts.CAP},
        "snippet": SNIPPET.format(candidate=e.candidate_model, original=e.original_model),
        "rows": [
            ("Always the original", None),
            ("This router", e.cv.point),
            ("Random, same share", "random"),
            ("Perfect router", e.cv.oracle),
            ("Route everything", e.cv.route_all),
        ],
        "generated": when.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC"),
    }


def render_markdown(e: RouteEnvelope, *, generated_at: datetime | None = None) -> str:
    return MD.get_template("route.md.j2").render(_context(e, generated_at))


def render_html(
    e: RouteEnvelope, *, generated_at: datetime | None = None, currency: Currency = BUNDLED
) -> str:
    """`currency` is the $/£ switch's rate (None hides it; default: the bundled table's)."""
    return HTML.get_template("route.html.j2").render(_context(e, generated_at, currency))


def write_route_reports(
    e: RouteEnvelope, out_dir: Path, *, currency: Currency = BUNDLED
) -> RoutePaths:
    """Write `triage-route.md` and `triage-route.html` into the existing `out_dir`."""
    md_path, html_path = out_dir / f"{REPORT_STEM}.md", out_dir / f"{REPORT_STEM}.html"
    md_path.write_text(render_markdown(e), encoding="utf-8")
    html_path.write_text(render_html(e, currency=currency), encoding="utf-8")
    return RoutePaths(md_path, html_path)
