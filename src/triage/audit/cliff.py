"""Requests priced at a long-context tier (the price cliff), singly and grouped by feature.

Runs over the `usage` table joined to `cliffs` (model -> prompt-token threshold). Aggregated
rows are skipped: their per-request prompt lengths are unknown.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import NamedTuple

from triage.audit.models import CliffFinding, CliffGroup
from triage.db import SEEN_COLUMNS, UNKNOWN_KEY, UsageDb

# A request past its model's long-context price cliff (`usage u JOIN cliffs c USING (model)`).
CLIFF_WHERE = "NOT u.aggregated AND u.prompt_tokens > c.threshold"

_CLIFF = f"""
SELECT
    u.request_id,
    u.model,
    u.feature,
    u.ts,
    u.prompt_tokens,
    c.threshold,
    u.prompt_tokens - c.threshold AS excess_tokens,
    u.cost                        AS actual_cost,
    u.base_cost,
    u.cost - u.base_cost          AS savings
FROM usage u
JOIN cliffs c USING (model)
WHERE {CLIFF_WHERE}
ORDER BY savings DESC, u.idx
"""

_CLIFF_GROUPS = f"""
SELECT
    coalesce(u.feature, $unknown)                         AS feature,
    u.model,
    c.threshold,
    count(*)                                              AS requests,
    CAST(round(avg(u.prompt_tokens)) AS BIGINT)           AS avg_prompt_tokens,
    list_sort(list_distinct(list(coalesce(u.api_key, $unknown)))) AS api_keys,
    sum(u.cost)                                           AS actual_cost,
    sum(u.cost - u.base_cost)                             AS savings,
    {SEEN_COLUMNS}
FROM usage u
JOIN cliffs c USING (model)
WHERE NOT u.aggregated
  AND u.prompt_tokens > c.threshold
GROUP BY 1, 2, 3
ORDER BY savings DESC, feature, u.model
"""


class Cliffs(NamedTuple):
    findings: list[CliffFinding]
    groups: list[CliffGroup]


def find(db: UsageDb, rate_multipliers: Mapping[str, Decimal]) -> Cliffs:
    """Every cliff crossing, most savings first, and the same crossings per feature x model.

    `rate_multipliers` maps a model to its long-context rate multiplier (from pricing.yaml).
    """
    findings = [
        CliffFinding(
            request_id=r["request_id"],
            model=r["model"],
            feature=r["feature"],
            timestamp=db.to_datetime(r["ts"]),
            prompt_tokens=r["prompt_tokens"],
            threshold=r["threshold"],
            excess_tokens=r["excess_tokens"],
            rate_multiplier=rate_multipliers.get(r["model"], Decimal(1)),
            actual_cost=db.usd(r["actual_cost"]),
            base_cost=db.usd(r["base_cost"]),
            estimated_savings=db.usd(r["savings"]),
        )
        for r in db.rows(_CLIFF)
    ]
    groups = [
        CliffGroup(
            feature=r["feature"],
            model=r["model"],
            threshold=r["threshold"],
            requests=r["requests"],
            avg_prompt_tokens=r["avg_prompt_tokens"],
            api_keys=r["api_keys"],
            seen=db.seen(r),
            actual_cost=db.usd(r["actual_cost"]),
            estimated_savings=db.usd(r["savings"]),
        )
        for r in db.rows(_CLIFF_GROUPS, unknown=UNKNOWN_KEY)
    ]
    return Cliffs(findings, groups)
