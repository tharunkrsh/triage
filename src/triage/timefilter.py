"""`--since` / `--until` time windows for `triage audit` and `triage ingest`.

Everything is UTC. A bound is an ISO date (`2026-11-20`, midnight UTC), an ISO datetime
(naive means UTC, an offset is converted to UTC) or a relative value such as `7d`, `24h`,
`30m` or `2w`, meaning that long before now.

Semantics, shared by the DuckDB filter (`filter_usage`) and the ingest preview
(`TimeWindow.contains`):

- The window is half-open: `since <= ts < until`.
- An aggregated row (a Console bucket with `timestamp` and a later `period_end`) is kept
  whole when `[timestamp, period_end)` overlaps the window. Buckets are never prorated, so
  a bucket straddling a bound counts in full.
- Rows with no timestamp cannot be placed in time; they are excluded whenever any bound is
  set, and the number excluded is reported.

The audit filters the `usage` table before any detector runs, so findings that depend on
the gaps between requests (uncached repeats) only see requests inside the window.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from triage.db import UsageDb
from triage.models import UsageRecord

_RELATIVE = re.compile(r"(\d+)([mhdw])")
_UNITS = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks"}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FORMATS_HELP = "an ISO date (2026-11-20), an ISO datetime (2026-11-20T09:30Z) or 7d/24h/30m/2w"


def _utc(value: datetime) -> datetime:
    """Naive datetimes are taken as UTC; aware ones are converted to UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def parse_when(value: str, *, now: datetime) -> datetime:
    """One `--since`/`--until` value as an aware UTC datetime. Raises ValueError."""
    text = value.strip()
    if match := _RELATIVE.fullmatch(text):
        amount, unit = match.groups()
        try:
            return _utc(now) - timedelta(**{_UNITS[unit]: int(amount)})
        except OverflowError:
            raise ValueError(f"time {value!r} is too far in the past") from None
    if _DATE.fullmatch(text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError as exc:
            raise ValueError(f"invalid date {value!r}: {exc}") from exc
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"cannot read time {value!r}: expected {FORMATS_HELP}") from None
    try:
        return _utc(parsed)
    except OverflowError:
        raise ValueError(f"time {value!r} is out of range once converted to UTC") from None


class WindowCounts(NamedTuple):
    untimed: int  # rows without a timestamp
    outside: int  # timed rows outside the window


class TimeWindow(BaseModel):
    """A half-open UTC window `[since, until)`; either bound may be open (None)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    since: datetime | None = None
    until: datetime | None = None

    @field_validator("since", "until")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _utc(value)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.since is not None and self.until is not None and self.since >= self.until:
            raise ValueError(
                f"--since ({self.since.isoformat()}) must be before --until "
                f"({self.until.isoformat()})"
            )
        return self

    @classmethod
    def from_options(cls, since: str | None, until: str | None, now: datetime) -> Self | None:
        """The window for CLI options, or None when neither is given. Raises ValueError."""
        if since is None and until is None:
            return None
        start = None if since is None else parse_when(since, now=now)
        end = None if until is None else parse_when(until, now=now)
        if start is not None and end is not None and start >= end:
            raise ValueError(
                f"--since ({start.isoformat()}) must be before --until ({end.isoformat()})"
            )
        return cls(since=start, until=end)

    def epoch_bounds(self) -> dict[str, float]:
        """Set bounds as epoch seconds, keyed `since`/`until` (the SQL parameter names)."""
        params = {}
        if self.since is not None:
            params["since"] = self.since.timestamp()
        if self.until is not None:
            params["until"] = self.until.timestamp()
        return params

    def sql_predicate(self) -> str:
        """Boolean SQL over epoch-second columns `ts` and `ts_end`, binding `$since`/`$until`.

        Only meaningful for rows with a timestamp; callers handle `ts IS NULL` separately.
        """
        parts = []
        if self.until is not None:
            parts.append("ts < $until")
        if self.since is not None:
            parts.append("(CASE WHEN ts_end > ts THEN ts_end > $since ELSE ts >= $since END)")
        return " AND ".join(parts) or "TRUE"

    def contains(self, record: UsageRecord) -> bool:
        """Whether `record` is kept; the same rule as `sql_predicate` (ingest preview)."""
        if record.timestamp is None:
            return False
        ts = record.timestamp.timestamp()
        end = None if record.period_end is None else record.period_end.timestamp()
        params = self.epoch_bounds()
        if "until" in params and not ts < params["until"]:
            return False
        if "since" in params:
            if end is not None and end > ts:
                return end > params["since"]
            return ts >= params["since"]
        return True


_COUNT = """
SELECT
    count(*) FILTER (WHERE ts IS NULL)                     AS untimed,
    count(*) FILTER (WHERE ts IS NOT NULL AND NOT ({pred})) AS outside
FROM {table}
"""


def filter_usage(db: UsageDb, window: TimeWindow, table: str = "usage") -> WindowCounts:
    """Delete rows of `table` outside `window` (and every untimed row); return the counts."""
    pred, params = window.sql_predicate(), window.epoch_bounds()
    (counts,) = db.rows(_COUNT.format(pred=pred, table=table), **params)
    db.execute(f"DELETE FROM {table} WHERE ts IS NULL OR NOT ({pred})", **params)
    return WindowCounts(untimed=counts["untimed"], outside=counts["outside"])
