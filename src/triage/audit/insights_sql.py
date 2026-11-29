"""DuckDB SQL for the readable side of the audit: grouped findings and spend over time.

Runs over the same `usage` table as `sql.py`. Timestamps are epoch seconds (UTC), so the
hour of day is `floor(ts / 3600) % 24` with no session time-zone involved.
"""

# Model family ("opus", "sonnet", ...) from the canonical id: claude-opus-5-5, claude-3-5-sonnet.
# Ids that don't follow the pattern are their own family.
FAMILY = "coalesce(nullif(regexp_extract(model, 'claude-(?:[0-9]+-)*([a-z]+)', 1), ''), model)"

_SEEN = """
    min(ts)                                     AS first_ts,
    max(ts)                                     AS last_ts,
    histogram(CAST(floor(ts / 3600) AS BIGINT) % 24) AS hours"""

CLIFF_GROUPS = f"""
SELECT
    coalesce(u.feature, $unknown)                         AS feature,
    u.model,
    c.threshold,
    count(*)                                              AS requests,
    CAST(round(avg(u.prompt_tokens)) AS BIGINT)           AS avg_prompt_tokens,
    list_sort(list_distinct(list(coalesce(u.api_key, $unknown)))) AS api_keys,
    sum(u.cost)                                           AS actual_cost,
    sum(u.cost - u.base_cost)                             AS savings,
    {_SEEN}
FROM usage u
JOIN cliffs c USING (model)
WHERE NOT u.aggregated
  AND u.prompt_tokens > c.threshold
GROUP BY 1, 2, 3
ORDER BY savings DESC, feature, u.model
"""

# One row per (feature, model, max_tokens) setting that has at least one bloated request.
# The largest output is taken over every request with that setting, so a suggestion based
# on it would not have truncated any logged response.
MAX_TOKENS_GROUPS = """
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

# Feature x model groups that would cost less on their family's downgrade target. Priority
# Tier rows cost $0 at the margin, so moving them saves nothing and they are left out.
SWITCH_CANDIDATES = f"""
SELECT
    coalesce(feature, $unknown)                    AS feature,
    model,
    alt_model                                      AS target,
    sum(coalesce(requests, 1))                     AS requests,
    CAST(round(sum(output_tokens) / sum(coalesce(requests, 1))) AS BIGINT) AS avg_output_tokens,
    sum(cost)                                      AS current_cost,
    sum(alt_cost)                                  AS target_cost,
    sum(cost) - sum(alt_cost)                      AS savings,
    count(*) FILTER (WHERE alt_drops_fast)         AS fast_dropped,
    {_SEEN}
FROM usage
WHERE alt_model IS NOT NULL AND NOT priority
GROUP BY 1, 2, 3
HAVING sum(cost) - sum(alt_cost) > 0
ORDER BY savings DESC, feature, model
"""

TIME_SPAN = "SELECT min(ts) AS first_ts, max(ts) AS last_ts FROM usage WHERE ts IS NOT NULL"

UNTIMED_SPEND = "SELECT coalesce(sum(cost), 0) AS spend FROM usage WHERE ts IS NULL"

# Spend per time bucket and model family. `$unit` is 'hour', 'day' or 'week'.
SPEND_OVER_TIME = f"""
SELECT
    date_trunc($unit, make_timestamp(CAST(ts * 1000000 AS BIGINT))) AS bucket,
    {FAMILY}                                                         AS family,
    sum(cost)                                                        AS spend
FROM usage
WHERE ts IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, 2
"""
