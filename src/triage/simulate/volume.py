"""Real spend per feature from a usage log, so simulate can quote savings in raw dollars.

`triage simulate --usage usage.jsonl` prices the usage log the same way the audit does and
sums spend per (feature, model) in DuckDB. The report then applies each switch's % saving
to what that feature really spent on its current model over the log's time span.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from triage.audit.bleed import load_usage
from triage.db import to_datetime, usd
from triage.models import UsageRecord
from triage.pricing import PricingTable
from triage.simulate.models import MIXED_MODELS

_SPEND = """
SELECT feature, model, SUM(cost) AS spend
FROM usage
WHERE feature IS NOT NULL AND NOT priority
GROUP BY feature, model
"""
_SPAN = "SELECT MIN(ts) AS first_ts, MAX(COALESCE(ts_end, ts)) AS last_ts FROM usage"


class UsageVolume(BaseModel):
    """What each feature spent per model, and the period the usage log covers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    spend: dict[str, dict[str, Decimal]]  # feature -> model -> USD
    first: datetime | None = None
    last: datetime | None = None

    def feature_spend(self, feature: str | None, model: str | None) -> Decimal | None:
        """Spend on `model` for `feature`; all of the feature's spend when the model is
        mixed or unknown. None when the log never mentions the feature."""
        by_model = self.spend.get(feature or "")
        if not by_model:
            return None
        if model is None or model == MIXED_MODELS:
            return sum(by_model.values(), Decimal(0))
        return by_model.get(model)


def usage_volume(records: Sequence[UsageRecord], pricing: PricingTable) -> UsageVolume:
    """Price `records` (Priority Tier excluded, as in the audit) and total them per feature."""
    with load_usage(records, pricing, {}) as db:
        rows = db.rows(_SPEND)
        span = db.one(_SPAN) or {}
    spend: dict[str, dict[str, Decimal]] = {}
    for row in rows:
        spend.setdefault(row["feature"], {})[row["model"]] = usd(row["spend"])
    return UsageVolume(
        spend=spend,
        first=to_datetime(span.get("first_ts")),
        last=to_datetime(span.get("last_ts")),
    )
