"""CI gate for `triage audit`: fail when avoidable or total spend crosses a dollar limit.

Limits are Decimal end to end, so `0.000000000001` over a limit is a breach and exactly at it
is not. Savings here is `AuditResult.total_estimated_savings` (uncached repeats and the price
cliff), which excludes model switches: those hold only if the cheaper model's quality does,
so they are gated separately and only on request.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field

from triage.audit import actions
from triage.audit.models import Action, AuditResult

_CENT = Decimal("0.01")
_HALF_CENT = Decimal("0.005")


class GateLimits(BaseModel):
    """Dollar limits; None leaves that metric ungated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_savings: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_spend: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_switch_savings: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)


def parse_limit(text: str) -> Decimal:
    """Parse a USD limit such as `50` or `$0.25` without going through float."""
    cleaned = text.strip().removeprefix("$").replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not a dollar amount: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"not a dollar amount: {text!r}")
    if value < 0:
        raise ValueError(f"must be 0 or more: {text!r}")
    return value


def _top(result: AuditResult, *, fixes: bool, switches: bool) -> Action | None:
    ranked = actions.rank(
        result.uncached_repeats if fixes else (),
        result.cliff_groups if fixes else (),
        result.switch_candidates if switches else (),
        top_n=1,
    )
    return ranked[0] if ranked else None


def money(value: Decimal) -> str:
    """Dollars to 2 dp for the message: 106.7102725 -> $106.71, 50 -> $50.00.

    Only the message rounds; the comparison itself stays exact.
    """
    if 0 < value < _HALF_CENT:
        return "<$0.01"
    return f"${value.quantize(_CENT, rounding=ROUND_HALF_UP):,}"


def _message(metric: str, flag: str, actual: Decimal, limit: Decimal, top: Action | None) -> str:
    text = f"{metric} {money(actual)} exceeds {flag} {money(limit)}"
    if top is not None:
        text += (
            f"; top contributor: {top.subject} on {top.model} "
            f"({top.detector}, {money(top.estimated_savings)})"
        )
    return text


def audit_gate(result: AuditResult, limits: GateLimits) -> list[str]:
    """One message per limit the result exceeds (strictly greater than); [] when none."""
    checks = [
        (
            "avoidable spend",
            "--max-savings",
            result.total_estimated_savings,
            limits.max_savings,
            dict(fixes=True, switches=False),
        ),
        (
            "total spend",
            "--max-spend",
            result.total_spend,
            limits.max_spend,
            dict(fixes=True, switches=True),
        ),
        (
            "model-switch savings",
            "--max-switch-savings",
            result.total_switch_savings,
            limits.max_switch_savings,
            dict(fixes=False, switches=True),
        ),
    ]
    return [
        _message(metric, flag, actual, limit, _top(result, **kinds))
        for metric, flag, actual, limit, kinds in checks
        if limit is not None and actual > limit
    ]
