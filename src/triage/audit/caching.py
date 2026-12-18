"""Identical system prompts sent without prompt caching, and what 5-minute caching saves.

Replays each (prompt hash, model) group in time order: the first request, and any request
arriving more than the TTL after the previous one (hits refresh the TTL), pays a 5m cache
write; the rest pay the cache-read rate. Rows without timestamps are assumed to fall inside
the TTL.
"""

from __future__ import annotations

from decimal import Decimal

from triage.audit.models import UncachedRepeat
from triage.db import UNKNOWN_KEY, UsageDb
from triage.models import AuditThresholds

_UNCACHED_REPEATS = """
WITH eligible AS (
    SELECT
        *,
        count(*)          OVER (PARTITION BY prompt_hash, model) AS n,
        min(input_tokens) OVER (PARTITION BY prompt_hash, model) AS cacheable,
        row_number() OVER (PARTITION BY prompt_hash, model ORDER BY ts NULLS LAST, idx) AS rn,
        lag(ts)      OVER (PARTITION BY prompt_hash, model ORDER BY ts NULLS LAST, idx) AS prev_ts
    FROM usage
    WHERE NOT aggregated
      AND prompt_hash IS NOT NULL
      AND input_tokens >= $min_tokens
      AND cache_read = 0
      AND cache_write = 0
), priced AS (
    SELECT
        prompt_hash, model, n, cacheable,
        cost AS request_cost,
        cacheable * input_rate AS current_cost,
        cacheable * input_rate
            * CASE WHEN rn = 1 OR ts - prev_ts > $ttl THEN $write_mult ELSE read_mult END
            AS cached_cost,
        prompt_label, ts,
        coalesce(feature, $unknown) AS feature,
        coalesce(api_key, $unknown) AS api_key
    FROM eligible
    WHERE n >= $min_repeats
)
SELECT
    prompt_hash,
    model,
    any_value(prompt_label)             AS label,
    list_sort(list_distinct(list(feature))) AS features,
    list_sort(list_distinct(list(api_key))) AS api_keys,
    min(ts)                             AS first_ts,
    max(ts)                             AS last_ts,
    histogram(CAST(floor(ts / 3600) AS BIGINT) % 24) AS hours,
    any_value(n)                        AS requests,
    any_value(cacheable)                AS cacheable_tokens,
    sum(request_cost)                   AS request_cost,
    sum(current_cost)                   AS current_cost,
    sum(cached_cost)                    AS cached_cost,
    sum(current_cost) - sum(cached_cost) AS savings
FROM priced
GROUP BY prompt_hash, model
HAVING sum(current_cost) - sum(cached_cost) > 0
ORDER BY savings DESC, prompt_hash, model
"""


def find(db: UsageDb, thresholds: AuditThresholds, write_mult: Decimal) -> list[UncachedRepeat]:
    """Repeated uncached prompts, most savings first. `write_mult` is the 5m write rate."""
    rows = db.rows(
        _UNCACHED_REPEATS,
        min_tokens=thresholds.uncached_min_input_tokens,
        min_repeats=thresholds.uncached_min_repeats,
        ttl=thresholds.cache_5m_ttl_seconds,
        write_mult=float(write_mult),
        unknown=UNKNOWN_KEY,
    )
    return [
        UncachedRepeat(
            system_prompt_hash=r["prompt_hash"],
            # Without an alias, name the prompt after what sends it, not its hash.
            label=r["label"]
            if r["label"] != r["prompt_hash"]
            else f"{', '.join(r['features'])} instructions",
            features=r["features"],
            api_keys=r["api_keys"],
            seen=db.seen(r),
            model=r["model"],
            requests=r["requests"],
            cacheable_tokens=r["cacheable_tokens"],
            request_cost=db.usd(r["request_cost"] or 0),
            current_cost=db.usd(r["current_cost"]),
            cached_cost=db.usd(r["cached_cost"]),
            estimated_savings=db.usd(r["savings"]),
        )
        for r in rows
    ]
