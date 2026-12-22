"""The two Jinja environments (Markdown, autoescaped HTML) every report template renders in."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape

from triage.aliases import short_id
from triage.audit.models import SwitchEvidence
from triage.models import CurrencyRates
from triage.pricing import PricingTable, model_family
from triage.report import audit_charts
from triage.report.format import (
    ci,
    md_cell,
    md_text,
    model_name,
    pct,
    quality,
    ratio,
    short_list,
    span,
    tokens,
    usd,
    usd_fine,
    when,
    window_text,
)
from triage.simulate.stats import too_few_label

TEMPLATES = Path(__file__).parent / "templates"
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


def verdict_label(evidence: SwitchEvidence) -> str:
    """The evidence's verdict in words; too few graded requests says how many of how many."""
    if evidence.verdict == "too_few":
        text = too_few_label(evidence.n, evidence.min_requests)
        return text[0].lower() + text[1:]
    return VERDICT_LABELS[evidence.verdict]


def _money(tag: str):
    """A dollar amount the page's $/£ switch can convert: the USD value rides along."""

    def render(value: Decimal | float | int) -> Markup:
        return Markup(f'<{tag} class="money" data-usd="{Decimal(str(value))}">{usd(value)}</{tag}>')

    return render


_FIGURE = re.compile(r"\$(\d[\d,]*(?:\.\d+)?)|(\d+(?:\.\d+)?%)")


def figures(text: str) -> Markup:
    """Plain step text with its dollar amounts and percentages picked out.

    Dollars become `<strong class="fig money" data-usd=...>`, so the page's $/£ switch converts
    them like every other amount; percentages become `<strong class="fig">`.
    """
    out, last = [], 0
    for m in _FIGURE.finditer(text):
        out.append(escape(text[last : m.start()]))
        if m.group(1) is not None:
            value = Decimal(m.group(1).replace(",", ""))
            out.append(
                Markup('<strong class="fig money" data-usd="{}">{}</strong>').format(
                    value, m.group(0)
                )
            )
        else:
            out.append(Markup('<strong class="fig">{}</strong>').format(m.group(0)))
        last = m.end()
    out.append(escape(text[last:]))
    return Markup("").join(out)


class _Bundled:
    """Marker: use the rate in the bundled pricing.yaml (or $TRIAGE_PRICING)."""

    def __repr__(self) -> str:
        return "BUNDLED"


BUNDLED = _Bundled()

# What the HTML writers accept for the $/£ switch: a rate, None to hide it, or BUNDLED.
Currency = CurrencyRates | None | _Bundled


def resolve_currency(currency: Currency) -> CurrencyRates | None:
    """The rate to show: the one given, or the bundled table's (None hides the switch)."""
    if not isinstance(currency, _Bundled):
        return currency
    try:
        return PricingTable.load().config.currency
    except (OSError, ValueError):
        return None


def environment(*, html: bool) -> Environment:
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
    env.filters.update(window=window_text, model_name=model_name)
    env.filters.update(family=audit_charts.family_name, model_family=model_family)
    env.globals["detector_label"] = DETECTOR_LABELS.get
    env.globals["verdict_label"] = verdict_label
    env.globals["max_detail_rows"] = MAX_DETAIL_ROWS
    if html:  # HTML amounts carry their USD value; <tspan> inside SVG, where <span> breaks out
        env.filters.update(usd=_money("span"), usd_svg=_money("tspan"), figures=figures)
    else:
        env.filters["usd_svg"] = usd
    return env


MD = environment(html=False)
HTML = environment(html=True)
