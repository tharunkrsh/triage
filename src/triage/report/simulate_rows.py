"""One tested switch, as the simulate report shows it: cost, saving and verdict.

Costs are per 1,000 requests at standard API rates, so they read as money rather than
fractions of a cent. A switch passes when its measured pass rate reaches the quality bar;
the 95% likely range is shown beside it.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from triage.report.simulate_charts import SliceChart
from triage.simulate.models import CandidateSummary

PER = 1000  # requests per quoted cost

Verdict = Literal["holds", "below", "unrated", "current"]


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tested(_View):
    """One model replayed on one feature (or on everything, for the overall rows)."""

    summary: CandidateSummary
    cost: Decimal  # per 1,000 requests on this model
    current_cost: Decimal | None  # per 1,000 requests on the production model
    saving_share: float | None  # fraction cheaper than the production model
    saving: Decimal | None  # dollars saved per 1,000 requests
    verdict: Verdict
    # Dollars this switch would have saved on the feature's real spend (`--usage`).
    traffic_saving: Decimal | None = None


class FeatureView(_View):
    feature: str  # display label: the tag, or "All requests" / "Untagged requests"
    tag: str | None  # the outcomes' raw feature tag; None for untagged requests
    prompt_version: str | None
    current: str | None  # production model id, MIXED_MODELS or None
    current_cost: Decimal | None
    tested: list[Tested]  # biggest saving first
    chart: SliceChart | None
    # `--noise-floor`: the original model replayed on these requests. Context, not a switch.
    noise_floor: CandidateSummary | None = None

    @property
    def best_saving(self) -> Decimal:
        return max((t.saving for t in self.tested if t.saving is not None), default=Decimal(0))


class ResultRow(_View):
    feature: FeatureView
    tested: Tested


def verdict_of(row: CandidateSummary, current: str | None, bar: float) -> Verdict:
    if current is not None and row.model == current:
        return "current"
    if not row.n:
        return "unrated"
    # PASS when the measured pass rate reaches the bar; the likely range is shown beside it.
    return "holds" if (row.pass_rate.p_hat or 0.0) >= bar else "below"


def make_tested(row: CandidateSummary, current: str | None, bar: float) -> Tested:
    cost = row.projected_cost_per_task * PER
    base = None if row.baseline_cost_per_task is None else row.baseline_cost_per_task * PER
    verdict = verdict_of(row, current, bar)
    compare = base is not None and base > 0 and verdict != "current"
    return Tested(
        summary=row,
        cost=cost,
        current_cost=base,
        saving_share=float(1 - cost / base) if compare and base else None,
        saving=base - cost if compare and base is not None else None,
        verdict=verdict,
    )


def by_saving(t: Tested, raw: bool = False) -> tuple[bool, Decimal]:
    """Sort key: rows with a saving first, largest first (real dollars when `raw`)."""
    amount = t.traffic_saving if raw else t.saving
    return (amount is not None, amount if amount is not None else Decimal(0))


def with_traffic(t: Tested, spend: Decimal | None) -> Tested:
    if spend is None or t.saving_share is None:
        return t
    return t.model_copy(update={"traffic_saving": spend * Decimal(str(t.saving_share))})
