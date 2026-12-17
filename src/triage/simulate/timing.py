"""How long a run will take, said before it starts. Offline and approximate.

Realtime: each request takes a time-to-first-token plus its expected output at the model
family's typical streaming speed; requests run `CONCURRENCY` at a time, candidates first,
then the judge. The figures are rough public medians, so the answer is a range.
Batch: Anthropic answers most batches within an hour and guarantees 24 hours.
"""

from __future__ import annotations

import math

from triage.pricing import model_family
from triage.simulate.models import CostEstimate
from triage.simulate.realtime import CONCURRENCY

# Noise-floor replays travel with the candidates, and their grading with the judge's.
REPLAY_ROLES = ("candidate", "noise floor")
JUDGE_ROLES = ("judge", "noise floor judge")

# Typical output tokens per second for one stream, by model family (rough medians).
OUTPUT_TOKENS_PER_SECOND = {"opus": 40.0, "sonnet": 65.0, "haiku": 130.0}
DEFAULT_TOKENS_PER_SECOND = 50.0
FIRST_TOKEN_SECONDS = 1.5
LOW, HIGH = 0.6, 2.0  # the range printed around the point estimate


def _phase_seconds(estimate: CostEstimate, roles: tuple[str, ...], concurrency: int) -> float:
    lines = [line for line in estimate.lines if line.role in roles]
    requests = sum(line.requests for line in lines)
    if not requests:
        return 0.0
    work = 0.0  # seconds of single-stream generation across every request in the phase
    for line in lines:
        speed = OUTPUT_TOKENS_PER_SECOND.get(model_family(line.model), DEFAULT_TOKENS_PER_SECOND)
        work += line.requests * FIRST_TOKEN_SECONDS + line.output_tokens / speed
    longest = work / requests  # the average request; a phase never ends before one finishes
    return max(work / min(concurrency, requests), longest)


def realtime_seconds(estimate: CostEstimate, concurrency: int = CONCURRENCY) -> tuple[float, float]:
    """(low, high) wall-clock seconds for a realtime run of `estimate`."""
    total = _phase_seconds(estimate, REPLAY_ROLES, concurrency)
    total += _phase_seconds(estimate, JUDGE_ROLES, concurrency)
    return total * LOW, total * HIGH


def _minutes(seconds: float) -> str:
    if seconds < 90:
        return f"{max(5, round(seconds / 5) * 5)} s"
    return f"{math.ceil(seconds / 60)} min"


def describe_eta(estimate: CostEstimate, *, realtime: bool) -> str:
    """One plain sentence: roughly how long the run takes."""
    if realtime:
        low, high = realtime_seconds(estimate)
        return (
            f"Expected time: about {_minutes(low)} to {_minutes(high)} "
            f"(realtime, {CONCURRENCY} requests at a time)."
        )
    judged = any(line.role in JUDGE_ROLES for line in estimate.lines)
    if judged:
        return (
            "Expected time: usually under 2 hours (two Batch API jobs, one after the other); "
            "each can take up to 24 hours. Add --realtime for minutes at about 2x the price."
        )
    return (
        "Expected time: usually under an hour (one Batch API job); it can take up to 24 hours. "
        "Add --realtime for minutes at about 2x the price."
    )
