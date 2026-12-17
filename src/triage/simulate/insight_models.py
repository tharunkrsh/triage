"""What the replay reveals beyond pass rates: prompt size, answer length, refusals, headroom."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelOutput(_Strict):
    """How one tested model answered a feature's requests."""

    model: str
    answers: int  # successful replays
    avg_output_tokens: int | None
    refusals: int


class CostlyRequest(_Strict):
    """One of a feature's most expensive logged requests."""

    task_id: str
    cost: Decimal  # what production paid for it, standard rates
    input_tokens: int
    output_tokens: int
    request: str  # the start of the last user message


class FeatureInsights(_Strict):
    feature: str | None
    prompt_version: str | None
    requests: int
    avg_input_tokens: int | None  # logged prompt size, system prompt included
    system_prompt_tokens: int | None  # average, estimated at 4 characters per token
    avg_output_tokens: int | None  # logged answers
    max_tokens: int | None  # the largest max_tokens the requests set
    largest_output_tokens: int | None  # longest answer from any model, logged or replayed
    suggested_max_tokens: int | None  # largest answer x audit.max_tokens_headroom
    baseline_refusals: int
    models: list[ModelOutput] = Field(default_factory=list)
    priciest: list[CostlyRequest] = Field(default_factory=list)
