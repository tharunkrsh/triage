"""Pydantic result models for `triage audit`."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Result(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PriorityUsage(_Result):
    """Priority Tier tokens: $0 marginal cost, reported separately."""

    rows: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_tokens


class Seen(_Result):
    """When a pattern occurred (UTC); all None when the rows carry no timestamps."""

    first: datetime | None = None
    last: datetime | None = None
    peak_hour: int | None = None  # most common hour of day, 0-23


class UncachedRepeat(_Result):
    """Identical system prompts sent uncached; savings assume 5-minute prompt caching."""

    system_prompt_hash: str
    label: str = ""  # alias, or the hash when none is given
    features: list[str] = Field(default_factory=list)
    api_keys: list[str] = Field(default_factory=list)
    seen: Seen = Field(default_factory=Seen)
    model: str
    requests: int
    cacheable_tokens: int  # shortest prompt in the group: a safe lower bound on the prefix
    current_cost: Decimal
    cached_cost: Decimal
    estimated_savings: Decimal


class CliffFinding(_Result):
    """A single request priced at a long-context tier (e.g. Haiku over 100k prompt tokens)."""

    request_id: str | None
    model: str
    feature: str | None = None
    timestamp: datetime | None = None
    prompt_tokens: int
    threshold: int
    excess_tokens: int
    rate_multiplier: Decimal
    actual_cost: Decimal
    base_cost: Decimal  # same tokens at base (under-cliff) rates
    estimated_savings: Decimal


class BloatedMaxTokens(_Result):
    """A request whose max_tokens far exceeds its output (rate-limit reservation, not cost)."""

    request_id: str | None
    model: str
    feature: str | None = None
    timestamp: datetime | None = None
    max_tokens: int
    output_tokens: int
    unused_tokens: int
    ratio: float | None  # None when output_tokens == 0
    estimated_savings: Decimal = Decimal(0)


class CliffGroup(_Result):
    """Cliff crossings grouped by feature and model."""

    feature: str
    model: str
    threshold: int
    requests: int
    avg_prompt_tokens: int
    api_keys: list[str] = Field(default_factory=list)
    seen: Seen = Field(default_factory=Seen)
    actual_cost: Decimal
    estimated_savings: Decimal


class MaxTokensGroup(_Result):
    """Requests sharing one feature, model and max_tokens setting, some of them bloated."""

    feature: str
    model: str
    max_tokens: int
    requests: int  # bloated requests
    total_requests: int  # all requests with this setting
    max_output_tokens: int  # largest output across all of them
    unused_tokens: int  # across the bloated requests
    suggested_max_tokens: int | None = None  # None: no headroom configured or no gain
    seen: Seen = Field(default_factory=Seen)


class SpendShare(_Result):
    key: str
    spend: Decimal
    share: float  # 0..1; 0 when total spend is 0


class Concentration(_Result):
    by_family: list[SpendShare] = Field(default_factory=list)
    by_model: list[SpendShare] = Field(default_factory=list)
    by_feature: list[SpendShare] = Field(default_factory=list)
    by_api_key: list[SpendShare] = Field(default_factory=list)
    by_workspace: list[SpendShare] = Field(default_factory=list)


Detector = Literal["uncached_repeat", "haiku_cliff", "bloated_max_tokens"]


class Action(_Result):
    """One recommended fix, ranked by estimated savings."""

    detector: Detector
    subject: str  # prompt alias/short hash, or feature
    model: str
    requests: int
    detail: str
    estimated_savings: Decimal


TimeUnit = Literal["hour", "day", "week"]


class TimeBucket(_Result):
    start: datetime
    family: str
    spend: Decimal


class AuditResult(_Result):
    rows: int = 0
    total_spend: Decimal = Decimal(0)
    total_estimated_savings: Decimal = Decimal(0)
    top_n: int
    priority: PriorityUsage = Field(default_factory=PriorityUsage)
    uncached_repeats: list[UncachedRepeat] = Field(default_factory=list)
    haiku_cliff: list[CliffFinding] = Field(default_factory=list)
    bloated_max_tokens: list[BloatedMaxTokens] = Field(default_factory=list)
    cliff_groups: list[CliffGroup] = Field(default_factory=list)
    max_tokens_groups: list[MaxTokensGroup] = Field(default_factory=list)
    concentration: Concentration = Field(default_factory=Concentration)
    top_actions: list[Action] = Field(default_factory=list)
    time_unit: TimeUnit = "day"
    spend_over_time: list[TimeBucket] = Field(default_factory=list)
    untimed_spend: Decimal = Decimal(0)  # spend on rows without a timestamp

    @property
    def finding_count(self) -> int:
        return len(self.uncached_repeats) + len(self.haiku_cliff) + len(self.bloated_max_tokens)
