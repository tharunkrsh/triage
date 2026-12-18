"""How many requests at least one finding flags, each request counted once.

Findings come in different units (an uncached prompt covers many requests; a cliff or an
oversized max_tokens is one request), so the headline counts requests instead: the union of
the requests behind every finding. Each detector's own selection rule is reused, so this count
can never disagree with the findings it summarises.
"""

from __future__ import annotations

from collections.abc import Sequence

from triage.audit.cliff import CLIFF_WHERE
from triage.audit.max_tokens import BLOATED_WHERE
from triage.audit.models import UncachedRepeat
from triage.db import UsageDb

_FLAGGED = f"""
SELECT count(*) AS n FROM usage
WHERE idx IN (SELECT u.idx FROM usage u JOIN cliffs c USING (model) WHERE {CLIFF_WHERE})
   OR idx IN (SELECT idx FROM usage WHERE {BLOATED_WHERE})
   OR (NOT aggregated AND (prompt_hash, model) IN (SELECT prompt_hash, model FROM uncached_groups))
"""


def count_flagged(db: UsageDb, uncached: Sequence[UncachedRepeat], max_tokens_ratio: float) -> int:
    """Distinct non-aggregated requests behind any uncached-prompt, cliff or max_tokens finding."""
    db.create_table(
        "uncached_groups",
        {"prompt_hash": "VARCHAR", "model": "VARCHAR"},
        [[u.system_prompt_hash for u in uncached], [u.model for u in uncached]],
    )
    row = db.one(_FLAGGED, ratio=max_tokens_ratio) or {}
    return int(row.get("n") or 0)
