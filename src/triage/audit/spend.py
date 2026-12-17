"""Where the money goes: totals, Priority Tier usage, concentration and spend over time."""

from __future__ import annotations

from datetime import UTC
from decimal import Decimal
from typing import NamedTuple

from triage.audit.models import Concentration, PriorityUsage, SpendShare, TimeBucket, TimeUnit
from triage.db import UNKNOWN_KEY, UsageDb

_TOTALS = """
SELECT
    count(*)                                                       AS rows,
    coalesce(sum(cost), 0)                                         AS spend,
    count(*) FILTER (WHERE priority)                               AS priority_rows,
    coalesce(sum(input_tokens) FILTER (WHERE priority), 0)         AS priority_input,
    coalesce(sum(output_tokens) FILTER (WHERE priority), 0)        AS priority_output,
    coalesce(sum(cache_read + cache_write) FILTER (WHERE priority), 0) AS priority_cache
FROM usage
"""

# Concentration field -> `usage` column (fixed whitelist interpolated into SQL).
_DIMENSIONS = {
    "by_family": "family",
    "by_model": "model",
    "by_feature": "feature",
    "by_api_key": "api_key",
    "by_workspace": "workspace",
}

# Spend share per key of one dimension. `{dim}` comes from `_DIMENSIONS`, never input.
_CONCENTRATION = """
WITH total AS (SELECT sum(cost) AS t FROM usage)
SELECT
    coalesce({dim}, $unknown) AS key,
    sum(cost)                 AS spend,
    CASE WHEN (SELECT t FROM total) > 0 THEN sum(cost) / (SELECT t FROM total) ELSE 0 END
                              AS share
FROM usage
GROUP BY 1
ORDER BY spend DESC, key
"""

_TIME_SPAN = "SELECT min(ts) AS first_ts, max(ts) AS last_ts FROM usage WHERE ts IS NOT NULL"

_UNTIMED_SPEND = "SELECT coalesce(sum(cost), 0) AS spend FROM usage WHERE ts IS NULL"

# Spend per time bucket and model family. `$unit` is 'hour', 'day' or 'week'.
_SPEND_OVER_TIME = """
SELECT
    date_trunc($unit, make_timestamp(CAST(ts * 1000000 AS BIGINT))) AS bucket,
    family,
    sum(cost)                                                        AS spend
FROM usage
WHERE ts IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, 2
"""

# Chart granularity: hourly for spans up to this many seconds, daily up to the next, else weekly.
_HOURLY_SPAN = 3 * 86_400
_DAILY_SPAN = 28 * 86_400  # past four weeks, daily bars get too thin to read


class Spend(NamedTuple):
    rows: int
    total_spend: Decimal
    priority: PriorityUsage
    concentration: Concentration
    time_unit: TimeUnit
    spend_over_time: list[TimeBucket]
    untimed_spend: Decimal


def _time_unit(db: UsageDb) -> TimeUnit:
    span_row = db.one(_TIME_SPAN) or {}
    first, last = span_row.get("first_ts"), span_row.get("last_ts")
    span = 0 if first is None else last - first
    if span <= _HOURLY_SPAN:
        return "hour"
    return "day" if span <= _DAILY_SPAN else "week"


def _concentration(db: UsageDb) -> Concentration:
    shares = {
        field: [
            SpendShare(key=r["key"], spend=db.usd(r["spend"]), share=float(r["share"]))
            for r in db.rows(_CONCENTRATION.format(dim=column), unknown=UNKNOWN_KEY)
        ]
        for field, column in _DIMENSIONS.items()
    }
    return Concentration(**shares)


def summarize(db: UsageDb) -> Spend:
    """Spend totals and breakdowns over the whole `usage` table."""
    (totals,) = db.rows(_TOTALS)  # an aggregate without GROUP BY: always one row
    unit = _time_unit(db)
    over_time = [
        TimeBucket(
            start=r["bucket"].replace(tzinfo=UTC), family=r["family"], spend=db.usd(r["spend"])
        )
        for r in db.rows(_SPEND_OVER_TIME, unit=unit)
    ]
    (untimed,) = db.rows(_UNTIMED_SPEND)
    return Spend(
        rows=totals["rows"],
        total_spend=db.usd(totals["spend"]),
        priority=PriorityUsage(
            rows=totals["priority_rows"],
            input_tokens=totals["priority_input"],
            output_tokens=totals["priority_output"],
            cache_tokens=totals["priority_cache"],
        ),
        concentration=_concentration(db),
        time_unit=unit,
        spend_over_time=over_time,
        untimed_spend=db.usd(untimed["spend"]),
    )
