"""Run the Mode 1 bleed audit: price records, load them into DuckDB, run each finding.

Per-record pricing stays in pricing.py. Each finding (caching, cliff, max_tokens, switch,
spend) is one module owning its SQL and its row-to-model mapping; this module only builds
the `usage` table they share and assembles their results. Thresholds come from the
`audit:` section of pricing.yaml.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from triage.audit import actions, caching, cliff, max_tokens, spend, switch
from triage.audit.flagged import count_flagged
from triage.audit.models import AuditResult
from triage.models import UsageRecord
from triage.pricing import PricingTable
from triage.timefilter import TimeWindow, WindowCounts, filter_usage
from triage.usage_table import load_usage


def run_audit(
    records: Sequence[UsageRecord],
    table: PricingTable,
    aliases: Mapping[str, str] | None = None,
    *,
    window: TimeWindow | None = None,
) -> AuditResult:
    """Price `records` and run every bleed detector. Raises ValueError without thresholds.

    `aliases` maps API key, workspace and system-prompt IDs to readable names; IDs sharing
    a name are grouped together. `window` drops rows outside it (see `triage.timefilter`)
    before any detector runs.
    """
    thresholds = table.config.audit
    if thresholds is None:
        raise ValueError("pricing.yaml has no `audit:` section with bleed-detector thresholds")

    with load_usage(records, table, aliases or {}) as db:
        dropped = WindowCounts(0, 0) if window is None else filter_usage(db, window)
        totals = spend.summarize(db)
        uncached = caching.find(db, thresholds, table.config.cache_multipliers.write_5m)
        cliffs = cliff.find(db, table.cliff_rate_multipliers())
        bloated = max_tokens.find(db, thresholds)
        switches = switch.find(db)
        flagged = count_flagged(db, uncached, float(thresholds.bloated_max_tokens_ratio))

    savings = sum((f.estimated_savings for f in [*uncached, *cliffs.findings]), Decimal(0))
    return AuditResult(
        rows=totals.rows,
        total_spend=totals.total_spend,
        total_estimated_savings=max(savings, Decimal(0)),
        top_n=thresholds.top_n,
        priority=totals.priority,
        uncached_repeats=uncached,
        flagged_requests=flagged,
        haiku_cliff=cliffs.findings,
        bloated_max_tokens=bloated.findings,
        cliff_groups=cliffs.groups,
        max_tokens_groups=bloated.groups,
        switch_candidates=switches,
        total_switch_savings=sum((s.estimated_savings for s in switches), Decimal(0)),
        concentration=totals.concentration,
        top_actions=actions.rank(uncached, cliffs.groups, switches, thresholds.top_n),
        time_unit=totals.time_unit,
        spend_over_time=totals.spend_over_time,
        untimed_spend=totals.untimed_spend,
        window=window,
        excluded_untimed=dropped.untimed,
        excluded_outside=dropped.outside,
    )
