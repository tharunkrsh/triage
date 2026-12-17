"""A small in-memory DuckDB wrapper shared by the audit and the simulation summary.

`UsageDb` owns one connection and turns query results into plain row dicts, which the
calling module maps into pydantic models straight away. It also holds the row-level
conversions (USD, timestamps, "seen" spans) that every finding needs.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Self

import duckdb

from triage.models import Seen

UNKNOWN_KEY = "(unknown)"
_USD_QUANTUM = Decimal("1e-12")

Row = dict[str, Any]


def usd(value: float | Decimal | None) -> Decimal:
    """Pin money to 1e-12 USD so results are stable Decimals.

    DuckDB returns DOUBLE for float sums and DECIMAL for DECIMAL columns; both round half
    to even at the twelfth place.
    """
    if isinstance(value, Decimal):
        return value.quantize(_USD_QUANTUM)
    return Decimal(f"{value or 0:.12f}")


def to_datetime(ts: float | None) -> datetime | None:
    """Epoch seconds (UTC) to an aware datetime."""
    return None if ts is None else datetime.fromtimestamp(ts, UTC)


def peak_hour(hours: dict[int, int] | None) -> int | None:
    """Busiest hour of day from a DuckDB histogram; ties go to the earliest hour."""
    if not hours:
        return None
    return int(min(hours, key=lambda h: (-hours[h], h)))


# Select-list fragment producing the columns `seen` reads. Timestamps are epoch seconds
# (UTC), so the hour of day is `floor(ts / 3600) % 24` with no session time zone involved.
SEEN_COLUMNS = """
    min(ts)                                     AS first_ts,
    max(ts)                                     AS last_ts,
    histogram(CAST(floor(ts / 3600) AS BIGINT) % 24) AS hours"""


def seen(row: Row) -> Seen:
    """`first_ts`, `last_ts` and `hours` columns of a grouped row as a `Seen` span."""
    return Seen(
        first=to_datetime(row.get("first_ts")),
        last=to_datetime(row.get("last_ts")),
        peak_hour=peak_hour(row.get("hours")),
    )


def load_sql(table: str, columns: dict[str, str]) -> str:
    """CREATE TABLE from one list parameter per column, zipped by parallel UNNESTs."""
    select = ", ".join(f"UNNEST(?::{typ}[]) AS {name}" for name, typ in columns.items())
    return f"CREATE TABLE {table} AS SELECT {select}"


class UsageDb:
    """One in-memory DuckDB connection; use as a context manager to close it."""

    usd = staticmethod(usd)
    to_datetime = staticmethod(to_datetime)
    seen = staticmethod(seen)

    def __init__(self) -> None:
        self._con = duckdb.connect(":memory:")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._con.close()

    def create_table(
        self, table: str, columns: dict[str, str], values: Sequence[Sequence[Any]]
    ) -> None:
        """Create `table` from one value list per `columns` entry, in order."""
        self._con.execute(load_sql(table, columns), list(values))

    def execute(self, sql: str, **params: Any) -> None:
        """Run a statement whose result is unused, such as CREATE TABLE or DELETE."""
        if params:
            self._con.execute(sql, params)
        else:
            self._con.execute(sql)

    def executemany(self, sql: str, params: Sequence[Sequence[Any]]) -> None:
        """Run one positional-parameter statement per entry of `params`."""
        self._con.executemany(sql, params)

    def rows(self, sql: str, **params: Any) -> list[Row]:
        """Every result row as a column-name dict; `params` bind `$name` placeholders."""
        cur = self._con.execute(sql, params) if params else self._con.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]

    def one(self, sql: str, **params: Any) -> Row | None:
        """The first result row, or None when there is none."""
        found = self.rows(sql, **params)
        return found[0] if found else None
