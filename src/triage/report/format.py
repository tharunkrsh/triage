"""Pure text formatters shared by the reports (as Jinja filters) and the terminal output."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from triage.aliases import short_id
from triage.audit.models import Seen, SwitchEvidence
from triage.db import UNKNOWN_KEY
from triage.simulate.models import MIXED_MODELS, WilsonInterval
from triage.timefilter import TimeWindow

_CENT = Decimal("0.01")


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
    """IDs as short labels; unknown ones are left out rather than shown as "(unknown)"."""
    return ", ".join(short_id(v) for v in values if v != UNKNOWN_KEY)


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


def model_name(model: str | None) -> str:
    """'claude-haiku-5-5' -> 'Haiku 5.5', 'claude-3-7-sonnet-20250219' -> 'Sonnet 3.7'.

    Anything that isn't a Claude model id comes back unchanged.
    """
    if model is None:
        return "Unknown"
    if model == MIXED_MODELS:
        return "Mixed models"
    parts = model.split("-")
    if parts[0] != "claude" or len(parts) < 2:
        return model
    if len(parts[-1]) == 8 and parts[-1].isdigit():  # a snapshot date
        parts = parts[:-1]
    words = [p for p in parts[1:] if p.isalpha()]
    numbers = [p for p in parts[1:] if p.isdigit()]
    if len(words) != 1 or len(words) + len(numbers) != len(parts) - 1:
        return model
    return f"{words[0].title()} {'.'.join(numbers)}".strip()
