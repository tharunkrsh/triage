"""Readable audit output: grouped findings, spend over time and ranked actions.

The detectors in `bleed.py` find individual problems; this module turns them into patterns
a reader can act on. Grouping and bucketing run in DuckDB (`insights_sql.py`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from math import ceil
from typing import Any

import duckdb

from triage.audit import insights_sql as sql
from triage.audit.models import (
    Action,
    CliffGroup,
    MaxTokensGroup,
    Seen,
    TimeBucket,
    TimeUnit,
    UncachedRepeat,
)
from triage.models import AuditThresholds

Query = Callable[..., list[dict[str, Any]]]
ToUsd = Callable[[float | None], Decimal]

# Chart granularity: hourly for spans up to this many seconds, daily up to the next, else weekly.
_HOURLY_SPAN = 3 * 86_400
_DAILY_SPAN = 180 * 86_400


def to_datetime(ts: float | None) -> datetime | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC)


def peak_hour(hours: dict[int, int] | None) -> int | None:
    """Busiest hour of day from a DuckDB histogram; ties go to the earliest hour."""
    if not hours:
        return None
    return int(min(hours, key=lambda h: (-hours[h], h)))


def seen(row: dict[str, Any]) -> Seen:
    return Seen(
        first=to_datetime(row.get("first_ts")),
        last=to_datetime(row.get("last_ts")),
        peak_hour=peak_hour(row.get("hours")),
    )


def cliff_groups(query: Query, usd: ToUsd, unknown: str) -> list[CliffGroup]:
    return [
        CliffGroup(
            feature=r["feature"],
            model=r["model"],
            threshold=r["threshold"],
            requests=r["requests"],
            avg_prompt_tokens=r["avg_prompt_tokens"],
            api_keys=r["api_keys"],
            seen=seen(r),
            actual_cost=usd(r["actual_cost"]),
            estimated_savings=usd(r["savings"]),
        )
        for r in query(sql.CLIFF_GROUPS, unknown=unknown)
    ]


def _suggestion(max_tokens: int, max_output: int, headroom: Decimal | None) -> int | None:
    if headroom is None or max_output <= 0:
        return None
    suggested = ceil(max_output * headroom)
    return suggested if suggested < max_tokens else None


def max_tokens_groups(
    query: Query, thresholds: AuditThresholds, unknown: str
) -> list[MaxTokensGroup]:
    rows = query(
        sql.MAX_TOKENS_GROUPS, ratio=float(thresholds.bloated_max_tokens_ratio), unknown=unknown
    )
    return [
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
            seen=seen(r),
        )
        for r in rows
    ]


def time_unit(con: duckdb.DuckDBPyConnection) -> TimeUnit:
    first, last = con.execute(sql.TIME_SPAN).fetchone() or (None, None)
    span = 0 if first is None else last - first
    if span <= _HOURLY_SPAN:
        return "hour"
    return "day" if span <= _DAILY_SPAN else "week"


def spend_over_time(query: Query, usd: ToUsd, unit: TimeUnit) -> list[TimeBucket]:
    return [
        TimeBucket(start=r["bucket"].replace(tzinfo=UTC), family=r["family"], spend=usd(r["spend"]))
        for r in query(sql.SPEND_OVER_TIME, unit=unit)
    ]


def actions(
    uncached: Sequence[UncachedRepeat], cliffs: Sequence[CliffGroup], top_n: int
) -> list[Action]:
    """Rank fixes with a dollar figure; bloated max_tokens has none, so it is reported apart."""
    candidates = [
        Action(
            detector="uncached_repeat",
            subject=f.label or f.system_prompt_hash,
            model=f.model,
            requests=f.requests,
            detail=(
                f"Turn on prompt caching for this system prompt (used by {', '.join(f.features)})"
            ),
            estimated_savings=f.estimated_savings,
        )
        for f in uncached
    ] + [
        Action(
            detector="haiku_cliff",
            subject=g.feature,
            model=g.model,
            requests=g.requests,
            detail=(
                f"Keep prompts under {g.threshold:,} tokens "
                f"(these averaged {g.avg_prompt_tokens:,}), or route them to another model"
            ),
            estimated_savings=g.estimated_savings,
        )
        for g in cliffs
    ]
    ranked = sorted(
        (a for a in candidates if a.estimated_savings > 0),
        key=lambda a: a.estimated_savings,
        reverse=True,
    )
    return ranked[:top_n]
