"""The two Jinja environments (Markdown, autoescaped HTML) every report template renders in."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from triage.aliases import short_id
from triage.pricing import model_family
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
    env.globals["verdict_label"] = VERDICT_LABELS.get
    env.globals["max_detail_rows"] = MAX_DETAIL_ROWS
    return env


MD = environment(html=False)
HTML = environment(html=True)
