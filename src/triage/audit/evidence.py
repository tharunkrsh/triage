"""Attach `triage simulate` pass rates to the audit's cheaper-model switch candidates.

A candidate (feature, logged model, target) matches the simulation summaries for the same
feature on its target model. Slices whose logged production model is the candidate's own
model (or a mix of models) are preferred; when none is, every slice of the feature on the
target is used and the match is marked 'feature'. Slices are pooled across prompt_version
in one DuckDB GROUP BY and the Wilson interval is recomputed from the pooled counts.

Feature labels must be equal on both sides: audit aliases do not rename simulate features.
"""

from __future__ import annotations

from decimal import Decimal

from triage.audit.actions import switch_detail
from triage.audit.models import Action, AuditResult, SwitchCandidate, SwitchEvidence, Verdict
from triage.db import Row, UsageDb
from triage.simulate.models import MIXED_MODELS, SimulationResult
from triage.simulate.stats import DEFAULT_MIN_REQUESTS, too_few, wilson_interval

_CANDIDATE_COLUMNS = {
    "idx": "BIGINT",
    "feature": "VARCHAR",
    "model": "VARCHAR",
    "target": "VARCHAR",
}
_SUMMARY_COLUMNS = {
    "feature": "VARCHAR",
    "model": "VARCHAR",
    "logged_model": "VARCHAR",
    "n": "BIGINT",
    "passes": "BIGINT",
    "cost": "DECIMAL(38,18)",
}

_POOLED = """
WITH matched AS (
    SELECT
        c.idx, s.n, s.passes, s.cost,
        coalesce(s.logged_model = c.model OR s.logged_model = $mixed, false) AS exact
    FROM candidates c
    JOIN summaries s ON s.feature = c.feature AND s.model = c.target
),
ranked AS (
    SELECT *, bool_or(exact) OVER (PARTITION BY idx) AS any_exact FROM matched
)
SELECT
    idx,
    any_exact                  AS exact,
    count(*)                   AS slices,
    sum(n)                     AS n,
    sum(passes)                AS passes,
    sum(cost * n)              AS weighted_cost
FROM ranked
WHERE exact OR NOT any_exact
GROUP BY idx, any_exact
ORDER BY idx
"""


def _verdict(rate: float | None, n: int, min_pass_rate: float | None, min_requests: int) -> Verdict:
    # PASS when the measured pass rate reaches the bar, as in `triage simulate`; the 95%
    # likely range travels with it as information. Fewer than `min_requests` graded requests
    # is neither a pass nor a fail.
    if min_pass_rate is None:
        return "unrated"
    if too_few(n, min_requests):
        return "too_few"
    return "holds" if (rate or 0.0) >= min_pass_rate else "below"


def _evidence(row: Row, min_pass_rate: float | None, min_requests: int) -> SwitchEvidence:
    n, passes = int(row["n"]), int(row["passes"])
    interval = wilson_interval(passes, n)
    cost = None if n == 0 else UsageDb.usd(Decimal(row["weighted_cost"]) / n)
    return SwitchEvidence(
        pass_rate=interval,
        n=n,
        passes=passes,
        cost_per_task=cost,
        verdict=_verdict(interval.p_hat, n, min_pass_rate, min_requests),
        prompt_versions=int(row["slices"]),
        match="feature_model" if row["exact"] else "feature",
        min_requests=min_requests,
    )


def _pool(
    candidates: list[SwitchCandidate],
    sim: SimulationResult,
    min_pass_rate: float | None,
    min_requests: int,
) -> dict[int, SwitchEvidence]:
    """Evidence by candidate index, for candidates with at least one matching slice."""
    sums = sim.summaries
    with UsageDb() as db:
        db.create_table(
            "candidates",
            _CANDIDATE_COLUMNS,
            [
                list(range(len(candidates))),
                [c.feature for c in candidates],
                [c.model for c in candidates],
                [c.target for c in candidates],
            ],
        )
        db.create_table(
            "summaries",
            _SUMMARY_COLUMNS,
            [
                [s.feature for s in sums],
                [s.model for s in sums],
                [s.logged_model for s in sums],
                [s.n for s in sums],
                [s.passes for s in sums],
                [s.projected_cost_per_task for s in sums],
            ],
        )
        rows = db.rows(_POOLED, mixed=MIXED_MODELS)
    return {int(r["idx"]): _evidence(r, min_pass_rate, min_requests) for r in rows}


def _rerank(actions: list[Action], by_key: dict[tuple[str, str], SwitchCandidate]) -> list[Action]:
    """Attach evidence to switch actions; those below threshold go after all the others."""
    updated = []
    for a in actions:
        cand = by_key.get((a.subject, a.model)) if a.detector == "model_switch" else None
        if cand is not None and (ev := cand.evidence) is not None:
            a = a.model_copy(
                update={
                    "evidence": ev,
                    "untested": ev.verdict != "holds",
                    "detail": switch_detail(cand),
                }
            )
        updated.append(a)
    # A stable sort keeps the savings order within each group.
    return sorted(updated, key=lambda a: a.evidence is not None and a.evidence.verdict == "below")


def attach_evidence(
    audit: AuditResult,
    sim: SimulationResult,
    *,
    source: str,
    min_pass_rate: float | None,
    min_requests: int = DEFAULT_MIN_REQUESTS,
) -> AuditResult:
    """A copy of `audit` with simulated quality on matching switch candidates and actions.

    A candidate holds only with at least `min_requests` graded requests on its target.
    """
    candidates = list(audit.switch_candidates)
    found = (
        _pool(candidates, sim, min_pass_rate, min_requests) if candidates and sim.summaries else {}
    )
    switches = [
        c.model_copy(update={"evidence": found[i]}) if i in found else c
        for i, c in enumerate(candidates)
    ]
    by_key = {(c.feature, c.model): c for c in switches if c.evidence is not None}
    return audit.model_copy(
        update={
            "switch_candidates": switches,
            "top_actions": _rerank(list(audit.top_actions), by_key),
            "simulation_source": source,
        }
    )
