"""Rank the fixes that carry a dollar figure into the report's top actions."""

from __future__ import annotations

from collections.abc import Sequence

from triage.audit.models import Action, CliffGroup, SwitchCandidate, UncachedRepeat
from triage.model_names import display_name


def switch_detail(s: SwitchCandidate) -> str:
    """What to do about a cheaper model, worded by how much simulation has shown."""
    share = f"{s.saving_share:.0%}"
    fast = " (and without fast mode, which it lacks)" if s.fast_dropped else ""
    verdict = None if s.evidence is None else s.evidence.verdict
    model, target = display_name(s.model), display_name(s.target)
    if verdict == "holds":
        return (
            f"Switch to {target}: tested on your requests, quality holds "
            f"and it costs {share} less{fast}"
        )
    if verdict == "below":
        return (
            f"Keep {model} for now: {target} costs {share} less{fast} "
            "but fell below your quality bar when tested"
        )
    if verdict == "too_few" and s.evidence is not None:
        ev = s.evidence
        return (
            f"Test {target} on more requests: only {ev.n:,} of the {ev.min_requests:,} needed "
            f"{'was' if ev.n == 1 else 'were'} graded, so it is not a pass or a fail yet. "
            f"It costs {share} less{fast}"
        )
    if verdict == "unrated":
        return (
            f"{target} was tested on your requests and costs {share} less{fast}; "
            "add --min-pass-rate to judge whether its quality holds"
        )
    return (
        f"Test {target} with triage simulate: the same tokens would cost {share} less "
        f"if quality holds{fast}"
    )


def rank(
    uncached: Sequence[UncachedRepeat],
    cliffs: Sequence[CliffGroup],
    switches: Sequence[SwitchCandidate],
    top_n: int,
) -> list[Action]:
    """Rank fixes with a dollar figure; bloated max_tokens has none, so it is reported apart.

    Model switches are included but flagged untested: their savings hold only if the cheaper
    model's answers are good enough, which `triage simulate` checks.
    """
    candidates = (
        [
            Action(
                detector="uncached_repeat",
                subject=f.label or f.system_prompt_hash,
                model=f.model,
                requests=f.requests,
                detail=(
                    "Turn on prompt caching for this system prompt "
                    f"(used by {', '.join(f.features)})"
                ),
                estimated_savings=f.estimated_savings,
                current_cost=f.request_cost,
            )
            for f in uncached
        ]
        + [
            Action(
                detector="haiku_cliff",
                subject=g.feature,
                model=g.model,
                requests=g.requests,
                detail=(
                    f"Keep prompts under {g.threshold:,} tokens "
                    f"(these averaged {g.avg_prompt_tokens:,}), or route them to another model"
                ),
                estimated_savings=g.estimated_savings,
                current_cost=g.actual_cost,
            )
            for g in cliffs
        ]
        + [
            Action(
                detector="model_switch",
                subject=s.feature,
                model=s.model,
                requests=s.requests,
                detail=switch_detail(s),
                estimated_savings=s.estimated_savings,
                current_cost=s.current_cost,
                untested=True,
            )
            for s in switches
        ]
    )
    ranked = sorted(
        (a for a in candidates if a.estimated_savings > 0),
        key=lambda a: a.estimated_savings,
        reverse=True,
    )
    return ranked[:top_n]
