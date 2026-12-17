"""Memoized per-key rates and a fast float pricing path for bulk callers (audit, estimate).

Effective rates depend only on a few fields of a record (model, applied tier, speed, geo,
batch, service tier), and real logs hold a handful of such combinations across many rows.
`RateCache` computes each combination once through `PricingTable.effective_rates` (the
Decimal reference implementation) and prices rows with plain arithmetic, so no per-row
`CostBreakdown` or `model_copy` is built. Every rate still comes from pricing.yaml.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import TYPE_CHECKING, NamedTuple

from triage.models import ModelPricing, UsageRecord
from triage.pricing import EffectiveRates, model_family

if TYPE_CHECKING:
    from triage.pricing import PricingTable


class RateKey(NamedTuple):
    """Everything that decides a record's effective rates."""

    model: str  # canonical id
    tier: int | None  # applied tier threshold
    speed: str
    inference_geo: str
    is_batch: bool
    service_tier: str | None


class RowCost(NamedTuple):
    """Float costs for one audit row (internal to the audit; not a data boundary)."""

    model: str
    cost: float
    base_cost: float  # the same tokens at untiered (pre-cliff) rates
    alt_model: str | None
    alt_cost: float | None
    alt_drops_fast: bool
    input_rate: float
    read_mult: float


class _Entry(NamedTuple):
    rates: EffectiveRates
    # Float per-token rates: input, 5m write, 1h write, cache read, output.
    per_token: tuple[float, float, float, float, float]
    # The zero cache-write/read terms of an uncached request, kept as Decimals so sums
    # carry the same exponent as PricingTable.cost's.
    zero_cache: tuple[Decimal, Decimal, Decimal]
    read_mult: float


def _applied_tier(pricing: ModelPricing, basis: int) -> int | None:
    """Highest tier threshold `basis` exceeds, as `PricingTable.rates_for` picks it."""
    applied = None
    for tier in pricing.tiers:
        if basis > tier.above_prompt_tokens:
            applied = tier.above_prompt_tokens
    return applied


class _Lane:
    """Cached entries for one RateKey minus its tier, looked up by applied tier."""

    __slots__ = ("_cache", "_key", "_pricing", "_tier_basis", "_by_tier", "fixed")

    def __init__(self, cache: RateCache, key: RateKey) -> None:
        self._cache, self._key = cache, key
        self._pricing = cache.table.config.models[key.model]
        self._tier_basis = cache.table._tier_basis
        self._by_tier: dict[int | None, _Entry] = {}
        # Set on first use when the model has no tiers: every record gets this one entry.
        self.fixed: _Entry | None = None

    def entry(self, record: UsageRecord | None) -> _Entry:
        """Entry for `record`'s applied tier; `None` gives the untiered entry."""
        pricing = self._pricing
        tier = None
        if record is not None and pricing.tiers:
            tier = _applied_tier(pricing, self._tier_basis(record, pricing))
        entry = self._by_tier.get(tier)
        if entry is None:
            entry = self._by_tier[tier] = self._cache.entry(self._key._replace(tier=tier))
            if not pricing.tiers:
                self.fixed = entry
        return entry


class _Route(NamedTuple):
    """Per raw (model, speed, geo, batch, service tier): own lane and downgrade lane."""

    model: str
    own: _Lane
    alt_model: str | None
    alt: _Lane | None
    drops_fast: bool


class RateCache:
    """Per-`PricingTable` memo of effective rates keyed by `RateKey`."""

    def __init__(self, table: PricingTable) -> None:
        self.table = table
        self._entries: dict[RateKey, _Entry] = {}
        self._routes: dict[tuple, _Route] = {}
        audit = table.config.audit
        self._targets = audit.downgrade_targets if audit else {}

    def key(self, record: UsageRecord, *, tiered: bool = True) -> RateKey:
        """Rate key for `record` (the applied tier is None when `tiered` is False)."""
        model_id = self.table.resolve(record.model)
        pricing = self.table.config.models[model_id]
        basis = self.table._tier_basis(record, pricing) if tiered else 0
        return RateKey(
            model=model_id,
            tier=_applied_tier(pricing, basis),
            speed=record.speed,
            inference_geo=record.inference_geo,
            is_batch=record.is_batch,
            service_tier=record.service_tier,
        )

    def entry(self, key: RateKey) -> _Entry:
        entry = self._entries.get(key)
        if entry is None:
            # A stand-in record that lands on exactly this key's tier; one rate computation.
            stand_in = UsageRecord(
                model=key.model,
                input_tokens=0 if key.tier is None else key.tier + 1,
                speed=key.speed,  # type: ignore[arg-type]
                inference_geo=key.inference_geo,
                is_batch=key.is_batch,
                service_tier=key.service_tier,
            )
            rates = self.table.effective_rates(stand_in)
            cache = self.table.config.cache_multipliers
            per_token = (
                float(rates.input),
                float(rates.input * cache.write_5m),
                float(rates.input * cache.write_1h),
                float(rates.input * rates.cache_read_multiplier),
                float(rates.output),
            )
            zero = 0 * rates.input
            zero_cache = (
                zero * cache.write_5m,
                zero * cache.write_1h,
                zero * rates.cache_read_multiplier,
            )
            entry = self._entries[key] = _Entry(
                rates, per_token, zero_cache, float(rates.cache_read_multiplier)
            )
        return entry

    def unit_rates(self, record: UsageRecord, *, tiered: bool = True) -> EffectiveRates:
        """Cached equivalent of `PricingTable.effective_rates(record, tiered=...)`."""
        return self.entry(self.key(record, tiered=tiered)).rates

    def batch_cost(self, model: str, input_tokens: int, output_tokens: int) -> Decimal:
        """Decimal cost of an uncached, standard-speed, global Batch API request.

        Identical (value and exponent) to `PricingTable.cost` on the equivalent record.
        """
        return self.request_cost(model, input_tokens, output_tokens, is_batch=True)

    def request_cost(
        self, model: str, input_tokens: int, output_tokens: int, *, is_batch: bool
    ) -> Decimal:
        """`batch_cost`, or the same request at standard (Messages API) rates."""
        model_id = self.table.resolve(model)
        tier = _applied_tier(self.table.config.models[model_id], input_tokens)
        entry = self.entry(RateKey(model_id, tier, "standard", "global", is_batch, None))
        rates = entry.rates
        parts = (input_tokens * rates.input, *entry.zero_cache, output_tokens * rates.output)
        return sum(parts, Decimal(0))

    def _route(self, raw: tuple) -> _Route:
        model, speed, geo, batch, service_tier = raw
        model_id = self.table.resolve(model)
        own = _Lane(self, RateKey(model_id, None, speed, geo, batch, service_tier))
        # Same target choice as PricingTable.downgrade_cost.
        target = self._targets.get(model_family(model_id))
        if target is None or target == model_id:
            route = _Route(model_id, own, None, None, False)
        else:
            drops = speed == "fast" and self.table.get(target).fast_multiplier is None
            key = RateKey(
                self.table.resolve(target),
                None,
                "standard" if drops else speed,
                geo,
                batch,
                service_tier,
            )
            route = _Route(model_id, own, target, _Lane(self, key), drops)
        self._routes[raw] = route
        return route

    def row_costs(self, record: UsageRecord) -> RowCost:
        """Float cost, untiered base cost and downgrade cost for one record."""
        return RowCost._make(self.price_rows((record,))[0])

    def price_rows(self, records: Iterable[UsageRecord]) -> list[tuple]:
        """`row_costs` for many records as plain tuples in `RowCost` field order.

        The audit's hot loop: locals are bound and no per-row object but a tuple is built.
        """
        routes, new_route, out = self._routes, self._route, []
        append = out.append
        for r in records:
            raw = (r.model, r.speed, r.inference_geo, r.is_batch, r.service_tier)
            route = routes.get(raw) or new_route(raw)
            t_in, t_5m, t_1h = (
                r.input_tokens,
                r.cache_creation_5m_input_tokens,
                r.cache_creation_1h_input_tokens,
            )
            t_read, t_out = r.cache_read_input_tokens, r.output_tokens
            own = route.own
            entry = own.fixed or own.entry(r)
            i, w5, w1, rd, o = entry.per_token
            cost = t_in * i + t_5m * w5 + t_1h * w1 + t_read * rd + t_out * o
            if own.fixed is None and (base := own.entry(None)) is not entry:
                i, w5, w1, rd, o = base.per_token
                base_cost = t_in * i + t_5m * w5 + t_1h * w1 + t_read * rd + t_out * o
            else:
                base_cost = cost
            alt_lane, alt_cost = route.alt, None
            if alt_lane is not None:
                i, w5, w1, rd, o = (alt_lane.fixed or alt_lane.entry(r)).per_token
                alt_cost = t_in * i + t_5m * w5 + t_1h * w1 + t_read * rd + t_out * o
            append(
                (
                    route.model,
                    cost,
                    base_cost,
                    route.alt_model,
                    alt_cost,
                    route.drops_fast,
                    entry.per_token[0],
                    entry.read_mult,
                )
            )
        return out
