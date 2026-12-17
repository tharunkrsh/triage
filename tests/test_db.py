"""UsageDb: the shared in-memory DuckDB helper used by the audit and simulate summaries."""

import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from triage.db import SEEN_COLUMNS, UsageDb, peak_hour, seen, to_datetime, usd
from triage.models import Seen


@pytest.fixture
def db():
    with UsageDb() as db:
        db.create_table(
            "t",
            {"k": "VARCHAR", "v": "DOUBLE", "ts": "DOUBLE"},
            [["a", "b"], [1.5, 2.5], [0, 3600]],
        )
        yield db


def test_rows_with_named_params(db):
    rows = db.rows("SELECT k, v FROM t WHERE v > $low ORDER BY k", low=2.0)
    assert rows == [{"k": "b", "v": 2.5}]


def test_rows_without_params_returns_every_row(db):
    assert [r["k"] for r in db.rows("SELECT k FROM t ORDER BY k")] == ["a", "b"]


def test_one_returns_first_row_or_none(db):
    assert db.one("SELECT sum(v) AS total FROM t WHERE k = $k", k="a") == {"total": 1.5}
    assert db.one("SELECT k FROM t WHERE k = $k", k="missing") is None


def test_empty_table_has_typed_columns():
    with UsageDb() as db:
        db.create_table("t", {"k": "VARCHAR"}, [[]])
        assert db.rows("SELECT * FROM t") == []


def test_execute_and_executemany():
    with UsageDb() as db:
        db.execute("CREATE TABLE x (n INTEGER)")
        db.executemany("INSERT INTO x VALUES (?)", [(1,), (2,)])
        assert db.one("SELECT sum(n) AS s FROM x") == {"s": 3}


def test_usd_float_is_pinned_to_twelve_places():
    assert usd(0.1) == Decimal("0.100000000000")
    assert usd(1 / 3) == Decimal("0.333333333333")
    assert usd(6e-13) == Decimal("0.000000000001")
    assert usd(0) == Decimal(0) and usd(-0.5) == Decimal("-0.5")


def test_usd_none_is_zero():
    assert usd(None) == Decimal(0)
    assert usd(None).as_tuple().exponent == -12


def test_usd_decimal_quantizes_half_even():
    assert usd(Decimal("1.0000000000005")) == Decimal("1.000000000000")
    assert usd(Decimal("1.0000000000015")) == Decimal("1.000000000002")
    assert usd(Decimal(1) / 3) == Decimal("0.333333333333")


@pytest.mark.parametrize("value", ["0.1234567890125", "7", "-3.0000000000005", "1e-13"])
def test_usd_decimal_matches_float_style_formatting(value):
    # The audit's old helper formatted with :.12f; the summary's quantized. Both agree.
    d = Decimal(value)
    assert usd(d) == Decimal(f"{d:.12f}")


def test_to_datetime():
    assert to_datetime(None) is None
    assert to_datetime(0) == datetime(1970, 1, 1, tzinfo=UTC)


def test_peak_hour_ties_go_to_earliest():
    assert peak_hour({14: 2, 9: 2, 3: 1}) == 9
    assert peak_hour({}) is None
    assert peak_hour(None) is None


def test_seen_reads_seen_columns(db):
    row = db.one(f"SELECT {SEEN_COLUMNS} FROM t")
    assert seen(row) == Seen(
        first=datetime(1970, 1, 1, tzinfo=UTC),
        last=datetime(1970, 1, 1, 1, tzinfo=UTC),
        peak_hour=0,
    )
    assert seen({}) == Seen()
    assert UsageDb.seen is seen and UsageDb.usd is usd


def test_db_imports_without_the_audit_package():
    code = "import sys, triage.db; assert 'triage.audit' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
