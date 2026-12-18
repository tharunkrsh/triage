"""RateCache / row_costs must agree with the Decimal reference path in PricingTable."""

import math
from decimal import Decimal
from pathlib import Path

import pytest

from tests.conftest import AUDIT_FIXTURES, FIXTURES, M3_PRICING
from triage.ingest import load
from triage.models import UsageRecord
from triage.pricing import PricingTable, UnsupportedSpeedError
from triage.pricing_cache import RateCache, RateKey
from triage.simulate.estimate import estimate_cost
from triage.simulate.replay_load import load_replays

TOL = 1e-9


def _hand_built() -> list[UsageRecord]:
    r = UsageRecord
    return [
        # Haiku 5.5 tier cliff: at, just over, and crossed through cache tokens.
        r(model="claude-haiku-5-5", input_tokens=100_000, output_tokens=500),
        r(model="claude-haiku-5-5", input_tokens=100_001, output_tokens=500),
        r(model="claude-haiku-5-5", input_tokens=10, cache_read_input_tokens=150_000),
        # Sonnet -> Haiku downgrade where only the target has a cliff.
        r(model="claude-sonnet-5-5", input_tokens=120_000, output_tokens=2_000),
        # Console context-window labels override token counts for tier choice.
        r(model="claude-haiku-5-5", input_tokens=10, long_context=True, request_count=None),
        r(model="claude-haiku-5-5", input_tokens=900_000, long_context=False, request_count=7),
        r(model="claude-sonnet-5-5", input_tokens=900_000, output_tokens=10, request_count=3),
        # Fast mode: target without fast pricing (opus -> sonnet), with it (fable -> opus).
        r(model="claude-opus-5-5", input_tokens=5_000, output_tokens=800, speed="fast"),
        r(model="claude-fable-5-2", input_tokens=5_000, output_tokens=800, speed="fast"),
        r(model="claude-opus-5-5", input_tokens=5_000, speed="fast", is_batch=True),
        # Batch, priority tier, non-default geo, cache writes and reads, alias id, dated id.
        r(model="claude-opus-5-5", input_tokens=3_000, output_tokens=100, is_batch=True),
        r(model="claude-opus-5-5", input_tokens=3_000, service_tier="priority"),
        r(model="claude-sonnet-5-5", input_tokens=3_000, inference_geo="us"),
        r(
            model="claude-sonnet-5-5",
            input_tokens=200,
            cache_creation_5m_input_tokens=4_000,
            cache_creation_1h_input_tokens=6_000,
            cache_read_input_tokens=50_000,
            output_tokens=300,
        ),
        r(model="fable-5-2", input_tokens=2_000, output_tokens=50, inference_geo="us"),
        r(model="claude-opus-5-5-20261101", input_tokens=2_000, output_tokens=50),
    ]


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=TOL, abs_tol=1e-15)


def _assert_matches(table: PricingTable, record: UsageRecord) -> None:
    row = table.row_costs(record)
    assert row.model == table.cost(record).model
    assert _close(row.cost, float(table.cost(record).total))
    assert _close(row.base_cost, float(table.cost(record, tiered=False).total))
    rates = table.effective_rates(record)
    assert _close(row.input_rate, float(rates.input))
    assert _close(row.read_mult, float(rates.cache_read_multiplier))
    assert table.unit_rates(record) == rates
    assert table.unit_rates(record, tiered=False) == table.effective_rates(record, tiered=False)
    alt = table.downgrade_cost(record)
    assert row.alt_model == (alt.target if alt else None)
    assert row.alt_drops_fast == bool(alt and alt.fast_dropped)
    assert _close(row.alt_cost, float(alt.cost) if alt else None)


@pytest.mark.parametrize("record", _hand_built(), ids=lambda r: r.model)
def test_row_costs_match_reference_on_hand_built_records(real_table, record):
    _assert_matches(real_table, record)


def test_hand_built_covers_both_fast_downgrades(real_table):
    drops = {r.model: real_table.row_costs(r).alt_drops_fast for r in _hand_built()[7:9]}
    assert drops == {"claude-opus-5-5": True, "claude-fable-5-2": False}


@pytest.mark.parametrize(
    ("path", "pricing"),
    [
        (AUDIT_FIXTURES / "bleed.jsonl", M3_PRICING),
        (AUDIT_FIXTURES / "clean.jsonl", M3_PRICING),
        (AUDIT_FIXTURES / "console_aggregated.csv", M3_PRICING),
        (FIXTURES / "ingest" / "sample.jsonl", None),
        (Path(__file__).parents[1] / "examples" / "sample-usage.jsonl", None),
    ],
)
def test_row_costs_match_reference_on_fixtures(path, pricing):
    table = PricingTable.load(pricing)
    records = load(path).records
    assert records
    for record in records:  # every fixture row is priced by its table
        _assert_matches(table, record)


def test_unsupported_fast_mode_still_raises(table):
    record = UsageRecord(model="test-cliff", input_tokens=1, speed="fast")
    with pytest.raises(UnsupportedSpeedError):
        table.row_costs(record)


def test_rates_computed_once_per_key(real_table, monkeypatch):
    calls = []
    original = real_table.effective_rates

    def spy(record, **kwargs):
        calls.append(record)
        return original(record, **kwargs)

    monkeypatch.setattr(real_table, "effective_rates", spy)
    records = [
        UsageRecord(model="claude-haiku-5-5", input_tokens=1_000 + i, output_tokens=i)
        for i in range(1_000)
    ]
    for record in records:
        real_table.row_costs(record)
        real_table.unit_rates(record)
    assert len(calls) == 1  # Haiku has no downgrade target and never crosses its cliff
    assert real_table.rate_cache.key(records[0]) == RateKey(
        "claude-haiku-5-5", None, "standard", "global", False, None
    )


def test_cache_is_per_table():
    a, b = PricingTable.load(), PricingTable.load(M3_PRICING)
    assert a.rate_cache is a.rate_cache
    assert a.rate_cache is not b.rate_cache


def _old_estimate_price(table: PricingTable, model: str, tokens_in: int, tokens_out: int):
    record = UsageRecord(
        model=model, input_tokens=tokens_in, output_tokens=tokens_out, is_batch=True
    )
    return table.cost(record).total


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"])
@pytest.mark.parametrize("tokens", [(0, 0), (1, 1), (100_000, 7), (100_001, 4_096), (3, 999_999)])
def test_batch_cost_is_decimal_identical(real_table, model, tokens):
    new = real_table.rate_cache.batch_cost(model, *tokens)
    old = _old_estimate_price(real_table, model, *tokens)
    assert isinstance(new, Decimal)
    assert (new, str(new)) == (old, str(old))


def test_estimate_identical_to_per_task_cost_path(real_table, monkeypatch):
    tasks = load_replays(FIXTURES / "simulate" / "replay.jsonl").tasks
    assert tasks
    targets = ["claude-sonnet-5-5", "claude-haiku-5-5"]
    new = estimate_cost(tasks, targets, real_table, judge_model="claude-opus-5-5")

    def old_cost(self, model, tokens_in, tokens_out):
        return _old_estimate_price(self.table, model, tokens_in, tokens_out)

    monkeypatch.setattr(RateCache, "batch_cost", old_cost)
    old = estimate_cost(tasks, targets, PricingTable.load(), judge_model="claude-opus-5-5")
    assert new == old
    usd = [(str(x.expected_usd), str(x.upper_bound_usd)) for x in new.lines]
    assert usd == [(str(x.expected_usd), str(x.upper_bound_usd)) for x in old.lines]
