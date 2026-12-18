"""Did the router learn a real signal? The no-skill baseline and the decision, in plain Python.

Routed quality counts every request left on the original as a pass, so a router with no skill
still clears a bar by routing a small enough random slice: sending a random share `s` keeps
expected quality at 1 - s * (1 - p), where p is the candidate's overall pass rate. The router
earns a recommendation only when its held-out routed requests fail less often than a random
draw of the same size would (a one-sided hypergeometric test, Fisher's exact test).
"""

from __future__ import annotations

from collections.abc import Sequence
from math import comb

from triage.route.models import Decision, SignalCheck

SIGNAL_ALPHA = 0.05  # below this p-value the router counts as having learned something


def no_skill_quality(share_routed: float, candidate_pass_rate: float) -> float:
    """Expected routed quality when `share_routed` of requests are picked at random."""
    return 1.0 - share_routed * (1.0 - candidate_pass_rate)


def auc(scores: Sequence[float], passed: Sequence[bool]) -> float | None:
    """The chance a random pass scores above a random failure (ties count half).

    None when either outcome is missing. 0.5 is guessing; 1.0 ranks perfectly.
    """
    if len(scores) != len(passed):
        raise ValueError("scores and passed differ in length")
    order = sorted(range(len(scores)), key=scores.__getitem__)
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):  # average ranks over ties (1-based)
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    n_pass = sum(passed)
    n_fail = len(passed) - n_pass
    if not n_pass or not n_fail:
        return None
    rank_sum = sum(r for r, p in zip(ranks, passed, strict=True) if p)
    return (rank_sum - n_pass * (n_pass + 1) / 2) / (n_pass * n_fail)


def fewer_failures_p(n: int, failures: int, routed: int, routed_failures: int) -> float:
    """P(at most `routed_failures` failures among `routed` requests drawn at random from `n`
    with `failures` failing): the hypergeometric lower tail, computed exactly."""
    if not 0 <= routed <= n or not 0 <= failures <= n:
        raise ValueError("counts out of range")
    total = comb(n, routed)
    low = max(0, routed - (n - failures))
    tail = sum(
        comb(failures, f) * comb(n - failures, routed - f)
        for f in range(low, min(routed_failures, failures, routed) + 1)
    )
    return tail / total


def signal_check(
    scores: Sequence[float], routed: Sequence[bool], passed: Sequence[bool]
) -> SignalCheck:
    """The held-out router against random routing at the same share."""
    n = len(passed)
    failures = n - sum(passed)
    count = sum(routed)
    routed_failures = sum(1 for r, p in zip(routed, passed, strict=True) if r and not p)
    pass_rate = 1.0 - failures / n if n else 1.0
    share = count / n if n else 0.0
    p_value = fewer_failures_p(n, failures, count, routed_failures) if count else None
    return SignalCheck(
        auc=auc(scores, passed),
        random_quality=no_skill_quality(share, pass_rate),
        p_value=p_value,
        learned=p_value is not None and p_value < SIGNAL_ALPHA,
    )


def decide(
    *,
    cv_routed: int,
    learned: bool,
    route_all_quality: float,
    min_quality: float,
    threshold: float | None,
    shipped_routed: int,
) -> tuple[Decision, float | None]:
    """What `route.json` recommends, and the threshold it ships for that.

    Held-out evidence comes first: no routing held out, or routing no better than random,
    means keep everything on the original (or send everything, when that alone clears the
    bar). A router fitted on all the data that routes none of its own requests ships nothing.
    """
    if cv_routed == 0:
        return "keep_no_threshold", None
    if not learned:
        if route_all_quality >= min_quality:
            return "route_all", 0.0
        return "keep_no_signal", None
    if threshold is None or shipped_routed == 0:
        return "keep_shipped_none", None
    return "route", threshold
