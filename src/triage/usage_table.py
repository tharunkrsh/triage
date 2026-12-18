"""The priced `usage` table every analysis runs on: one row per usage record, in DuckDB.

`load_usage` prices records once (cached per-key rates, see `pricing_cache`), applies display
aliases and adds the `cliffs` thresholds table. The audit's detectors query it, and so does
`simulate --usage` (real spend per feature), so it lives below both packages.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from triage.db import UsageDb
from triage.models import UsageRecord
from triage.pricing import PricingTable, model_family
from triage.pricing_cache import RowCost

PRIORITY_TIER = "priority"

# Column name -> DuckDB type for the `usage` table.
USAGE_COLUMNS: dict[str, str] = {
    "idx": "BIGINT",
    "request_id": "VARCHAR",
    "model": "VARCHAR",  # canonical pricing.yaml id
    "family": "VARCHAR",  # pricing.model_family(model)
    "feature": "VARCHAR",
    "api_key_id": "VARCHAR",
    "workspace_id": "VARCHAR",
    "api_key": "VARCHAR",  # api_key_id after aliasing (display / grouping)
    "workspace": "VARCHAR",  # workspace_id after aliasing
    "prompt_hash": "VARCHAR",
    "prompt_label": "VARCHAR",  # prompt_hash after aliasing
    "ts": "DOUBLE",  # epoch seconds
    "ts_end": "DOUBLE",  # period_end as epoch seconds (aggregated buckets), else NULL
    "aggregated": "BOOLEAN",
    "priority": "BOOLEAN",
    "input_tokens": "BIGINT",
    "output_tokens": "BIGINT",
    "cache_read": "BIGINT",
    "cache_write": "BIGINT",
    "prompt_tokens": "BIGINT",
    "max_tokens": "BIGINT",
    "requests": "BIGINT",  # request_count; NULL when an aggregate does not report one
    "alt_model": "VARCHAR",  # cheaper model from audit.downgrade_targets, if any
    "alt_cost": "DOUBLE",  # USD for the same tokens on alt_model
    "alt_drops_fast": "BOOLEAN",  # fast-mode request; alt_model has no fast mode
    "cost": "DOUBLE",  # USD, as billed
    "base_cost": "DOUBLE",  # USD at base (pre-cliff) rates
    "input_rate": "DOUBLE",  # USD per uncached input token, all multipliers applied
    "read_mult": "DOUBLE",  # model's cache-read multiplier
}

CLIFF_COLUMNS: dict[str, str] = {"model": "VARCHAR", "threshold": "BIGINT"}


def _columns(
    records: Sequence[UsageRecord], table: PricingTable, aliases: Mapping[str, str]
) -> list[list[Any]]:
    """One list per `USAGE_COLUMNS` entry, in order. Built column-wise for speed."""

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
        "ts_end": [r.period_end.timestamp() if r.period_end else None for r in records],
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
    return [cols[name] for name in USAGE_COLUMNS]


def load_usage(
    records: Sequence[UsageRecord], table: PricingTable, aliases: Mapping[str, str]
) -> UsageDb:
    """An in-memory DuckDB with the priced `usage` table and the `cliffs` thresholds."""
    db = UsageDb()
    try:
        db.create_table("usage", USAGE_COLUMNS, _columns(records, table, aliases))
        cliffs = table.cliff_thresholds()
        db.create_table("cliffs", CLIFF_COLUMNS, [list(cliffs), list(cliffs.values())])
    except BaseException:
        db.close()
        raise
    return db
