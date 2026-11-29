"""`triage.timefilter`: parsing --since/--until and the half-open window rule."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from triage.db import UsageDb
from triage.models import UsageRecord
from triage.timefilter import TimeWindow, filter_usage, parse_when

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
T0 = datetime(2026, 11, 20, tzinfo=UTC)


# ================================================================ parse_when


def test_date_is_midnight_utc():
    assert parse_when("2026-11-20", now=NOW) == T0


def test_naive_datetime_is_utc():
    assert parse_when("2026-11-20T09:30:00", now=NOW) == T0 + timedelta(hours=9, minutes=30)


def test_aware_datetime_is_converted_to_utc():
    got = parse_when("2026-11-20T09:30:00+02:00", now=NOW)
    assert got == T0 + timedelta(hours=7, minutes=30)
    assert got.tzinfo == UTC


def test_zulu_suffix():
    assert parse_when("2026-11-20T00:00Z", now=NOW) == T0


@pytest.mark.parametrize(
    ("value", "delta"),
    [
        ("7d", timedelta(days=7)),
        ("24h", timedelta(hours=24)),
        ("30m", timedelta(minutes=30)),
        ("2w", timedelta(weeks=2)),
        (" 0d ", timedelta(0)),
    ],
)
def test_relative(value, delta):
    assert parse_when(value, now=NOW) == NOW - delta


def test_relative_from_naive_now_is_utc():
    assert parse_when("1h", now=NOW.replace(tzinfo=None)) == NOW - timedelta(hours=1)


@pytest.mark.parametrize("value", ["", "bogus", "7", "7y", "-7d", "1.5d", "2026-13-01", "d7"])
def test_invalid_values(value):
    with pytest.raises(ValueError, match="2026-11-20|invalid date|cannot read"):
        parse_when(value, now=NOW)


@pytest.mark.parametrize("value", ["99999999999d", "99999999w", "0001-01-01T00:00+05:00"])
def test_out_of_range_values_raise_value_error(value):
    with pytest.raises(ValueError, match="too far|out of range"):
        parse_when(value, now=NOW)


# ================================================================ TimeWindow


def test_window_rejects_since_not_before_until():
    with pytest.raises(ValidationError, match="must be before"):
        TimeWindow(since=T0, until=T0)
    with pytest.raises(ValidationError, match="must be before"):
        TimeWindow(since=T0 + timedelta(days=1), until=T0)


def test_window_normalises_to_utc_and_is_frozen():
    w = TimeWindow(since=datetime(2026, 11, 20, 2, tzinfo=timezone(timedelta(hours=2))))
    assert w.since == T0 and w.since.tzinfo == UTC
    assert TimeWindow(until=datetime(2026, 11, 20)).until == T0
    with pytest.raises(ValidationError):
        w.since = None  # type: ignore[misc]


def test_from_options():
    assert TimeWindow.from_options(None, None, NOW) is None
    w = TimeWindow.from_options("7d", None, NOW)
    assert w == TimeWindow(since=NOW - timedelta(days=7))
    assert TimeWindow.from_options(None, "2026-11-20", NOW) == TimeWindow(until=T0)
    with pytest.raises(ValueError, match="must be before"):
        TimeWindow.from_options("1d", "2d", NOW)
    with pytest.raises(ValueError, match="cannot read"):
        TimeWindow.from_options("soon", None, NOW)


# ================================================================ SQL / Python parity


def _rec(ts: datetime | None, end: datetime | None = None) -> UsageRecord:
    count = 1 if end is None else 5
    return UsageRecord(model="m", timestamp=ts, period_end=end, request_count=count)


H = timedelta(hours=1)
CASES = [
    _rec(T0 - H),  # before
    _rec(T0),  # exactly since: in
    _rec(T0 + H),  # inside
    _rec(T0 + 24 * H),  # exactly until: out
    _rec(None),  # untimed: out
    _rec(T0 - 2 * H, T0 - H),  # bucket entirely before
    _rec(T0 - H, T0),  # bucket ending exactly at since: out (half-open)
    _rec(T0 - H, T0 + H),  # bucket straddling since: in
    _rec(T0 + 23 * H, T0 + 25 * H),  # bucket straddling until: in
    _rec(T0 + 24 * H, T0 + 25 * H),  # bucket starting at until: out
    _rec(T0 - H, T0 + 30 * H),  # bucket covering the whole window: in
]
WINDOWS = [
    TimeWindow(since=T0, until=T0 + 24 * H),
    TimeWindow(since=T0),
    TimeWindow(until=T0 + 24 * H),
]


def _sql_kept(records: list[UsageRecord], window: TimeWindow) -> tuple[list[int], tuple]:
    with UsageDb() as db:
        db.create_table(
            "usage",
            {"idx": "BIGINT", "ts": "DOUBLE", "ts_end": "DOUBLE"},
            [
                list(range(len(records))),
                [r.timestamp.timestamp() if r.timestamp else None for r in records],
                [r.period_end.timestamp() if r.period_end else None for r in records],
            ],
        )
        counts = filter_usage(db, window)
        kept = [r["idx"] for r in db.rows("SELECT idx FROM usage ORDER BY idx")]
    return kept, counts


def test_bounded_window_cases():
    kept, counts = _sql_kept(CASES, WINDOWS[0])
    assert kept == [1, 2, 7, 8, 10]
    assert (counts.untimed, counts.outside) == (1, 5)


@pytest.mark.parametrize("window", WINDOWS)
def test_contains_matches_sql(window):
    kept, counts = _sql_kept(CASES, window)
    assert kept == [i for i, r in enumerate(CASES) if window.contains(r)]
    assert counts.untimed + counts.outside + len(kept) == len(CASES)


def test_filter_empty_table():
    kept, counts = _sql_kept([], WINDOWS[0])
    assert kept == [] and tuple(counts) == (0, 0)
