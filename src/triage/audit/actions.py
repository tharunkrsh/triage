"""Rank the fixes that carry a dollar figure into the report's top actions."""

from __future__ import annotations

from collections.abc import Sequence

from triage.audit.models import Action, CliffGroup, SwitchCandidate, UncachedRepeat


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
            )
            for g in cliffs
        ]
        + [
            Action(
                detector="model_switch",
                subject=s.feature,
                model=s.model,
                requests=s.requests,
                detail=(
                    f"Test {s.target} with triage simulate: the same tokens would cost "
                    f"{s.saving_share:.0%} less if quality holds"
                    + (" (and without fast mode, which it lacks)" if s.fast_dropped else "")
                ),
                estimated_savings=s.estimated_savings,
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
