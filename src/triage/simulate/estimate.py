"""Pre-flight spend estimate (Batch API, or realtime). Offline: no client, no key, no network.

Every request is priced on its own (so tier cliffs apply per request) from cached Batch API
rates, summed exactly as `PricingTable.cost(is_batch=True)` does. Prompt tokens come from the
logged baseline usage and are all priced as uncached input; without usage they are
approximated from character counts. The upper bound assumes each response runs to max_tokens;
its input counts are still estimates.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, NamedTuple

from triage.pricing import PricingTable
from triage.simulate.batch import DEFAULT_MAX_TOKENS, baseline_model, resolve_targets
from triage.simulate.eval_judge import JUDGE_MAX_TOKENS, build_judge_request
from triage.simulate.models import (
    CandidateOutcome,
    CostEstimate,
    CostLine,
    CostRole,
    ReplayTask,
)

CHARS_PER_TOKEN = 4
JUDGE_EXPECTED_OUTPUT_TOKENS = 500  # verdict plus some thinking


class _Size(NamedTuple):
    input_tokens: int
    output_tokens: int
    upper_input_tokens: int
    upper_output_tokens: int
    estimated: bool


def _approx_tokens(value: Any) -> int:
    return max(1, math.ceil(len(json.dumps(value, ensure_ascii=False)) / CHARS_PER_TOKEN))


def _candidate_size(task: ReplayTask) -> _Size:
    usage = task.baseline_usage
    logged_in = usage.prompt_tokens if usage else 0
    logged_out = usage.output_tokens if usage else 0
    tokens_in = logged_in or _approx_tokens([task.system, task.messages, task.tools])
    tokens_out = logged_out or _approx_tokens(task.baseline_response.model_dump())
    upper_out = max(task.max_tokens or DEFAULT_MAX_TOKENS, tokens_out)
    return _Size(tokens_in, tokens_out, tokens_in, upper_out, not (logged_in and logged_out))


def _judge_size(task: ReplayTask, model: str, pricing: PricingTable) -> _Size:
    # Candidate responses don't exist yet: stand the baseline response in for them.
    stand_in = CandidateOutcome(
        task_id=task.task_id, model=model, status="succeeded", response=task.baseline_response
    )
    params = build_judge_request(task, stand_in, model, pricing).params
    candidate = _candidate_size(task)
    # The judge rereads the request plus both responses. Logged prompt tokens can far exceed
    # what the visible text suggests, so take whichever approximation is larger.
    tokens_in = max(
        _approx_tokens([params["system"], params["messages"]]),
        candidate.input_tokens + 2 * candidate.output_tokens + _approx_tokens(params["system"]),
    )
    return _Size(
        input_tokens=tokens_in,
        output_tokens=JUDGE_EXPECTED_OUTPUT_TOKENS,
        upper_input_tokens=tokens_in + candidate.upper_output_tokens,
        upper_output_tokens=JUDGE_MAX_TOKENS,
        estimated=True,
    )


def _line(
    model: str,
    role: CostRole,
    sizes: list[_Size],
    pricing: PricingTable,
    *,
    realtime: bool = False,
) -> CostLine:
    def price(tokens_in: int, tokens_out: int) -> Decimal:
        # Cached per-key rates; equals pricing.cost(UsageRecord(..., is_batch=not realtime)).
        return pricing.rate_cache.request_cost(model, tokens_in, tokens_out, is_batch=not realtime)

    return CostLine(
        model=model,
        role=role,
        requests=len(sizes),
        input_tokens=sum(s.input_tokens for s in sizes),
        output_tokens=sum(s.output_tokens for s in sizes),
        expected_usd=sum((price(s.input_tokens, s.output_tokens) for s in sizes), Decimal(0)),
        upper_bound_usd=sum(
            (price(s.upper_input_tokens, s.upper_output_tokens) for s in sizes), Decimal(0)
        ),
        estimated_tokens=any(s.estimated for s in sizes),
    )


def estimate_cost(
    tasks: Sequence[ReplayTask],
    targets: Sequence[str],
    pricing: PricingTable,
    *,
    judge_model: str | None = None,
    realtime: bool = False,
    noise_floor: bool = False,
) -> CostEstimate:
    """One line per target model, plus one for the judge when `judge_model` is given.

    `realtime` prices every request at standard rates, as the Messages API charges.
    `noise_floor` adds a "noise floor" line per original model (each task replayed on the
    model that answered it in production) and a "noise floor judge" line for grading them.
    """
    models = resolve_targets(targets, pricing)
    candidate_sizes = [_candidate_size(task) for task in tasks]
    lines = [
        _line(model, "candidate", candidate_sizes, pricing, realtime=realtime) for model in models
    ]
    if noise_floor:
        by_model: dict[str, list[_Size]] = {}
        for task, size in zip(tasks, candidate_sizes, strict=True):
            by_model.setdefault(baseline_model(task, pricing), []).append(size)
        lines += [
            _line(model, "noise floor", sizes, pricing, realtime=realtime)
            for model, sizes in by_model.items()
        ]
    if judge_model is not None:
        judge = pricing.resolve(judge_model)
        per_task = [_judge_size(task, judge, pricing) for task in tasks]
        lines.append(_line(judge, "judge", per_task * len(models), pricing, realtime=realtime))
        if noise_floor:
            lines.append(_line(judge, "noise floor judge", per_task, pricing, realtime=realtime))
    return CostEstimate(lines=lines, realtime=realtime)
