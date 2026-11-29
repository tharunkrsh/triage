"""Run the Mode 1 bleed audit: price records, load them into DuckDB, run the detectors.

Per-record pricing stays in pricing.py; grouping, windowing and aggregation happen in the
SQL in `sql.py`. Thresholds come from the `audit:` section of pricing.yaml.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from functools import partial
from typing import Any

import duckdb

from triage.audit import insights, sql
from triage.audit.insights_sql import UNTIMED_SPEND
from triage.audit.models import (
    AuditResult,
    BloatedMaxTokens,
    CliffFinding,
    Concentration,
    PriorityUsage,
    SpendShare,
    UncachedRepeat,
)
from triage.models import AuditThresholds, UsageRecord
from triage.pricing import PricingTable, model_family
from triage.pricing_cache import RowCost

PRIORITY_TIER = "priority"
UNKNOWN_KEY = "(unknown)"
# Concentration field -> `usage` column (fixed whitelist interpolated into SQL).
_DIMENSIONS = {
    "by_family": "family",
    "by_model": "model",
    "by_feature": "feature",
    "by_api_key": "api_key",
    "by_workspace": "workspace",
}


def _usd(value: float | None) -> Decimal:
    # DuckDB returns DOUBLE; pin to 1e-12 USD so results are stable Decimals.
    return Decimal(f"{value or 0:.12f}")


def _columns(
    records: Sequence[UsageRecord], table: PricingTable, aliases: Mapping[str, str]
) -> list[list[Any]]:
    """One list per `sql.USAGE_COLUMNS` entry, in order. Built column-wise for speed."""

    def alias(values: list[str | None]) -> list[str | None]:
        return [None if v is None else aliases.get(v, v) for v in values]

    # Cached per-key rates and float sums; no per-row pydantic models (see pricing_cache).
    priced = table.rate_cache.price_rows(records)
    by_field = [list(col) for col in zip(*priced, strict=True)] or [[] for _ in RowCost._fields]
    model, cost, base, alt_model, alt_cost, drops_fast, input_rate, read_mult = by_field
    api_key_ids = [r.api_key_id for r in records]
    workspace_ids = [r.workspace_id for r in records]
    prompt_hashes = [r.system_prompt_hash for r in records]
    families = {m: model_family(m) for m in set(model)}  # one regex per distinct model
    cols: dict[str, list[Any]] = {
        "idx": list(range(len(records))),
        "request_id": [r.request_id for r in records],
        "model": model,
        "family": [families[m] for m in model],
        "feature": [r.feature for r in records],
        "api_key_id": api_key_ids,
        "workspace_id": workspace_ids,
        "api_key": alias(api_key_ids),
        "workspace": alias(workspace_ids),
        "prompt_hash": prompt_hashes,
        "prompt_label": alias(prompt_hashes),
        "ts": [r.timestamp.timestamp() if r.timestamp else None for r in records],
        "aggregated": [r.request_count != 1 for r in records],  # UsageRecord.is_aggregated
        "priority": [r.service_tier == PRIORITY_TIER for r in records],
        "input_tokens": [r.input_tokens for r in records],
        "output_tokens": [r.output_tokens for r in records],
        "cache_read": [r.cache_read_input_tokens for r in records],
        "cache_write": [
            r.cache_creation_5m_input_tokens + r.cache_creation_1h_input_tokens for r in records
        ],
        "prompt_tokens": [r.prompt_tokens for r in records],
        "max_tokens": [r.max_tokens for r in records],
        "requests": [r.request_count for r in records],
        "alt_model": alt_model,
        "alt_cost": alt_cost,
        "alt_drops_fast": drops_fast,
        "cost": cost,
        "base_cost": base,
        "input_rate": input_rate,
        "read_mult": read_mult,
    }
    return [cols[name] for name in sql.USAGE_COLUMNS]


def _connect(
    records: Sequence[UsageRecord], table: PricingTable, aliases: Mapping[str, str]
) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(sql.load_sql("usage", sql.USAGE_COLUMNS), _columns(records, table, aliases))
    cliffs = table.cliff_thresholds()
    con.execute(sql.load_sql("cliffs", sql.CLIFF_COLUMNS), [list(cliffs), list(cliffs.values())])
    return con


def _query(con: duckdb.DuckDBPyConnection, query: str, **params: Any) -> list[dict[str, Any]]:
    cur = con.execute(query, params) if params else con.execute(query)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def _uncached(con, thresholds: AuditThresholds, table: PricingTable) -> list[UncachedRepeat]:
    rows = _query(
        con,
        sql.UNCACHED_REPEATS,
        min_tokens=thresholds.uncached_min_input_tokens,
        min_repeats=thresholds.uncached_min_repeats,
        ttl=thresholds.cache_5m_ttl_seconds,
        write_mult=float(table.config.cache_multipliers.write_5m),
        unknown=UNKNOWN_KEY,
    )
    return [
        UncachedRepeat(
            system_prompt_hash=r["prompt_hash"],
            label=r["label"],
            features=r["features"],
            api_keys=r["api_keys"],
            seen=insights.seen(r),
            model=r["model"],
            requests=r["requests"],
            cacheable_tokens=r["cacheable_tokens"],
            current_cost=_usd(r["current_cost"]),
            cached_cost=_usd(r["cached_cost"]),
            estimated_savings=_usd(r["savings"]),
        )
        for r in rows
    ]


def _cliff(con, table: PricingTable) -> list[CliffFinding]:
    multipliers = table.cliff_rate_multipliers()
    return [
        CliffFinding(
            request_id=r["request_id"],
            model=r["model"],
            feature=r["feature"],
            timestamp=insights.to_datetime(r["ts"]),
            prompt_tokens=r["prompt_tokens"],
            threshold=r["threshold"],
            excess_tokens=r["excess_tokens"],
            rate_multiplier=multipliers.get(r["model"], Decimal(1)),
            actual_cost=_usd(r["actual_cost"]),
            base_cost=_usd(r["base_cost"]),
            estimated_savings=_usd(r["savings"]),
        )
        for r in _query(con, sql.CLIFF)
    ]


def _bloated(con, thresholds: AuditThresholds) -> list[BloatedMaxTokens]:
    rows = _query(con, sql.BLOATED_MAX_TOKENS, ratio=float(thresholds.bloated_max_tokens_ratio))
    return [
        BloatedMaxTokens(
            **{k: v for k, v in r.items() if k != "ts"}, timestamp=insights.to_datetime(r["ts"])
        )
        for r in rows
    ]


def _concentration(con) -> Concentration:
    shares = {
        field: [
            SpendShare(key=r["key"], spend=_usd(r["spend"]), share=float(r["share"]))
            for r in _query(con, sql.CONCENTRATION.format(dim=column), unknown=UNKNOWN_KEY)
        ]
        for field, column in _DIMENSIONS.items()
    }
    return Concentration(**shares)


def run_audit(
    records: Sequence[UsageRecord],
    table: PricingTable,
    aliases: Mapping[str, str] | None = None,
) -> AuditResult:
    """Price `records` and run every bleed detector. Raises ValueError without thresholds.

    `aliases` maps API key, workspace and system-prompt IDs to readable names; IDs sharing
    a name are grouped together.
    """
    thresholds = table.config.audit
    if thresholds is None:
        raise ValueError("pricing.yaml has no `audit:` section with bleed-detector thresholds")

    con = _connect(records, table, aliases or {})
    query = partial(_query, con)
    try:
        (totals,) = query(sql.TOTALS)
        uncached = _uncached(con, thresholds, table)
        cliff = _cliff(con, table)
        bloated = _bloated(con, thresholds)
        concentration = _concentration(con)
        cliff_groups = insights.cliff_groups(query, _usd, UNKNOWN_KEY)
        max_tokens_groups = insights.max_tokens_groups(query, thresholds, UNKNOWN_KEY)
        switches = insights.switch_candidates(query, _usd, UNKNOWN_KEY)
        unit = insights.time_unit(con)
        over_time = insights.spend_over_time(query, _usd, unit)
        (untimed,) = query(UNTIMED_SPEND)
    finally:
        con.close()

    savings = sum((f.estimated_savings for f in [*uncached, *cliff]), Decimal(0))
    return AuditResult(
        rows=totals["rows"],
        total_spend=_usd(totals["spend"]),
        total_estimated_savings=max(savings, Decimal(0)),
        top_n=thresholds.top_n,
        priority=PriorityUsage(
            rows=totals["priority_rows"],
            input_tokens=totals["priority_input"],
            output_tokens=totals["priority_output"],
            cache_tokens=totals["priority_cache"],
        ),
        uncached_repeats=uncached,
        haiku_cliff=cliff,
        bloated_max_tokens=bloated,
        cliff_groups=cliff_groups,
        max_tokens_groups=max_tokens_groups,
        switch_candidates=switches,
        total_switch_savings=sum((s.estimated_savings for s in switches), Decimal(0)),
        concentration=concentration,
        top_actions=insights.actions(uncached, cliff_groups, switches, thresholds.top_n),
        time_unit=unit,
        spend_over_time=over_time,
        untimed_spend=_usd(untimed["spend"]),
    )
