"""Feature x model groups whose tokens would cost less on their family's downgrade target.

The cheaper model and its cost per row are priced up front (`alt_model`, `alt_cost` in the
`usage` table, from `audit.downgrade_targets`). Priority Tier rows cost $0 at the margin, so
moving them saves nothing and they are left out. Savings assume quality holds.
"""

from __future__ import annotations

from triage.audit.models import SwitchCandidate
from triage.db import SEEN_COLUMNS, UNKNOWN_KEY, UsageDb

_SWITCH_CANDIDATES = f"""
SELECT
    coalesce(feature, $unknown)                    AS feature,
    model,
    alt_model                                      AS target,
    sum(coalesce(requests, 1))                     AS requests,
    CAST(round(sum(output_tokens) / sum(coalesce(requests, 1))) AS BIGINT) AS avg_output_tokens,
    sum(cost)                                      AS current_cost,
    sum(alt_cost)                                  AS target_cost,
    sum(cost) - sum(alt_cost)                      AS savings,
    count(*) FILTER (WHERE alt_drops_fast)         AS fast_dropped,
    {SEEN_COLUMNS}
FROM usage
WHERE alt_model IS NOT NULL AND NOT priority
GROUP BY 1, 2, 3
HAVING sum(cost) - sum(alt_cost) > 0
ORDER BY savings DESC, feature, model
"""


def find(db: UsageDb) -> list[SwitchCandidate]:
    """Switch candidates, most savings first."""
    return [
        SwitchCandidate(
            feature=r["feature"],
            model=r["model"],
            target=r["target"],
            requests=r["requests"],
            avg_output_tokens=r["avg_output_tokens"] or 0,
            current_cost=db.usd(r["current_cost"]),
            target_cost=db.usd(r["target_cost"]),
            estimated_savings=db.usd(r["savings"]),
            fast_dropped=r["fast_dropped"],
            seen=db.seen(r),
        )
        for r in db.rows(_SWITCH_CANDIDATES, unknown=UNKNOWN_KEY)
    ]
