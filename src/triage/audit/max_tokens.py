"""Requests whose max_tokens far exceeds their output, singly and per max_tokens setting.

An oversized max_tokens costs nothing directly, but it reserves output-token rate limit,
so these findings carry no dollar figure.
"""

from __future__ import annotations

from decimal import Decimal
from math import ceil
from typing import NamedTuple

from triage.audit.models import BloatedMaxTokens, MaxTokensGroup
from triage.db import UNKNOWN_KEY, UsageDb
from triage.models import AuditThresholds

# A request whose max_tokens is more than `$ratio` times its output (`usage`, no alias).
BLOATED_WHERE = "NOT aggregated AND max_tokens IS NOT NULL AND max_tokens > $ratio * output_tokens"

_BLOATED_MAX_TOKENS = f"""
SELECT
    request_id,
    model,
    feature,
    ts,
    max_tokens,
    output_tokens,
    greatest(max_tokens - output_tokens, 0)                     AS unused_tokens,
    CASE WHEN output_tokens > 0 THEN max_tokens / output_tokens END AS ratio
FROM usage
WHERE {BLOATED_WHERE}
ORDER BY unused_tokens DESC, idx
"""

# One row per (feature, model, max_tokens) setting that has at least one bloated request.
# The largest output is taken over every request with that setting, so a suggestion based
# on it would not have truncated any logged response.
_MAX_TOKENS_GROUPS = """
WITH flagged AS (
    SELECT *, max_tokens > $ratio * output_tokens AS bloated
    FROM usage
    WHERE NOT aggregated AND max_tokens IS NOT NULL
)
SELECT
    coalesce(feature, $unknown)                                   AS feature,
    model,
    max_tokens,
    count(*) FILTER (WHERE bloated)                               AS requests,
    count(*)                                                      AS total_requests,
    max(output_tokens)                                            AS max_output_tokens,
    sum(max_tokens - output_tokens) FILTER (WHERE bloated)        AS unused_tokens,
    min(ts) FILTER (WHERE bloated)                                AS first_ts,
    max(ts) FILTER (WHERE bloated)                                AS last_ts,
    histogram(CAST(floor(ts / 3600) AS BIGINT) % 24) FILTER (WHERE bloated) AS hours
FROM flagged
GROUP BY 1, 2, 3
HAVING count(*) FILTER (WHERE bloated) > 0
ORDER BY unused_tokens DESC, feature, model, max_tokens
"""


class MaxTokens(NamedTuple):
    findings: list[BloatedMaxTokens]
    groups: list[MaxTokensGroup]


def _suggestion(max_tokens: int, max_output: int, headroom: Decimal | None) -> int | None:
    if headroom is None or max_output <= 0:
        return None
    suggested = ceil(max_output * headroom)
    return suggested if suggested < max_tokens else None


def find(db: UsageDb, thresholds: AuditThresholds) -> MaxTokens:
    """Bloated requests (most unused tokens first) and the settings they share."""
    ratio = float(thresholds.bloated_max_tokens_ratio)
    findings = [
        BloatedMaxTokens(
            **{k: v for k, v in r.items() if k != "ts"}, timestamp=db.to_datetime(r["ts"])
        )
        for r in db.rows(_BLOATED_MAX_TOKENS, ratio=ratio)
    ]
    groups = [
        MaxTokensGroup(
            feature=r["feature"],
            model=r["model"],
            max_tokens=r["max_tokens"],
            requests=r["requests"],
            total_requests=r["total_requests"],
            max_output_tokens=r["max_output_tokens"],
            unused_tokens=r["unused_tokens"],
            suggested_max_tokens=_suggestion(
                r["max_tokens"], r["max_output_tokens"], thresholds.max_tokens_headroom
            ),
            seen=db.seen(r),
        )
        for r in db.rows(_MAX_TOKENS_GROUPS, ratio=ratio, unknown=UNKNOWN_KEY)
    ]
    return MaxTokens(findings, groups)
