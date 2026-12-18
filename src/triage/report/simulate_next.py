"""'What to do next': plain-English steps at the top of the simulate report.

Each tested feature gets one step: switch (quality held), borderline (the answers mostly held
but the likely range dips under the bar), or keep (it didn't hold, with the likely fix for
the main failure). Then at most one caching tip, one Batch API tip and a short how-to.

Monthly figures are savings per 1,000 requests scaled to a monthly request count: the
`--volume FEATURE=N` the user gave, or `DEFAULT_MONTHLY_REQUESTS`, said so in the text.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal

from triage.models import UsageRecord
from triage.pricing import PricingTable, UnknownModelError, model_family
from triage.report.format import model_name, usd
from triage.report.simulate_noise import floor_note
from triage.report.simulate_rows import PER, FeatureView, Tested, _View
from triage.simulate.models import CandidateOutcome, ReplayTask

DEFAULT_MONTHLY_REQUESTS = 1000
CHARS_PER_TOKEN = 4
MIDDLE = {"opus": "Sonnet 5.5"}  # the in-between model worth testing when the cheapest fails

CACHE_SNIPPET = (
    'system=[{"type": "text", "text": INSTRUCTIONS, "cache_control": {"type": "ephemeral"}}]'
)

StepKind = Literal["switch", "borderline", "keep", "cache", "batch", "howto"]


class NextStep(_View):
    kind: StepKind
    tag: str | None = None  # the raw feature tag this step is about, if any
    title: str
    body: str
    monthly: Decimal | None = None  # the step's saving a month, at the stated volume
    volume_note: str | None = None  # "8,000 requests a month (your --volume)" etc.
    commands: list[str] = []


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _volume_note(feature: str, volumes: Mapping[str, int]) -> tuple[int, str]:
    if feature in volumes:
        n = volumes[feature]
        return n, f"{n:,} requests a month (your --volume)"
    n = DEFAULT_MONTHLY_REQUESTS
    return n, f'{n:,} requests a month (assumed; set yours with --volume "{feature}=N")'


def _monthly(per_thousand: Decimal | None, requests: int) -> Decimal:
    return (per_thousand or Decimal(0)) * requests / PER


def _passed(t: Tested) -> str:
    return f"{t.summary.pass_rate.successes} of {t.summary.pass_rate.n}"


def _failure_fix(outcomes: Sequence[CandidateOutcome]) -> str:
    """The likely fix for the most common way the cheaper model failed."""
    kinds: Counter[str] = Counter()
    for o in outcomes:
        if o.status != "succeeded":
            kinds["errored"] += 1
        elif o.det is not None and o.det.passed is False:
            kinds["format"] += 1
        elif o.judge is not None and not o.judge.passed:
            kinds["quality"] += 1
    if not kinds:
        return ""
    top = kinds.most_common(1)[0][0]
    if top == "format":
        return (
            " Most failures were formatting: answers that weren't valid JSON or had the wrong "
            "fields. Structured outputs (your JSON schema in output_config.format) stop that, "
            "so turn them on and test again."
        )
    if top == "quality":
        return (
            " Most failures were about quality: the grader found answers that missed things "
            "the original caught. Adding two or three worked examples to the prompt often "
            "closes that gap; test again after."
        )
    return " Many requests errored rather than failed; run the test again before deciding."


def _middle_hint(feature: FeatureView) -> str:
    middle = MIDDLE.get(model_family(feature.current or ""))
    tested = {model_name(t.summary.model) for t in feature.tested}
    if middle is None or middle in tested:
        return ""
    return f" {middle} sits in between on price and quality and is worth testing next."


def _feature_step(
    feature: FeatureView,
    bar: float,
    volumes: Mapping[str, int],
    outcomes: Sequence[CandidateOutcome],
) -> NextStep | None:
    current = model_name(feature.current)
    options = [t for t in feature.tested if t.verdict in ("holds", "below") and t.summary.n]
    if not options:
        return None
    requests, note = _volume_note(feature.feature, volumes)
    safe = [t for t in options if t.verdict == "holds" and (t.saving or 0) > 0]
    if safe:
        best = max(safe, key=lambda t: t.saving or Decimal(0))
        new = model_name(best.summary.model)
        cheaper = [
            t for t in options if t.verdict == "below" and (t.saving or 0) > (best.saving or 0)
        ]
        aside = (
            f" {model_name(cheaper[0].summary.model)} would save more but didn't hold up "
            f"({_passed(cheaper[0])} passed)."
            if cheaper
            else ""
        )
        return NextStep(
            kind="switch",
            tag=feature.tag,
            monthly=_monthly(best.saving, requests),
            volume_note=note,
            title=f"Switch {feature.feature}: {current} → {new}",
            body=(
                f"{new} passed {_passed(best)} tests, and even the low end of its likely range "
                f"({_pct(best.summary.pass_rate.low)}) clears your {_pct(bar)} bar. It costs "
                f"{_pct(best.saving_share or 0)} less: about "
                f"{usd(_monthly(best.saving, requests))} a month at {note}.{aside}"
                f"{floor_note(best, feature.noise_floor)} To switch, "
                f"change the model name where {feature.feature} calls the API, then keep a "
                "check in CI so a later prompt change can't quietly break it:"
            ),
            commands=[
                f'model="{best.summary.model}"',
                f"triage simulate <your-log> -t {best.summary.model} --min-pass-rate {bar:g}",
            ],
        )
    close = [t for t in options if (t.summary.pass_rate.p_hat or 0) >= bar and (t.saving or 0) > 0]
    if close:
        best = max(close, key=lambda t: t.saving or Decimal(0))
        new = model_name(best.summary.model)
        return NextStep(
            kind="borderline",
            tag=feature.tag,
            monthly=_monthly(best.saving, requests),
            volume_note=note,
            title=f"Borderline: {feature.feature} on {new}",
            body=(
                f"{new} passed {_passed(best)} tests ({_pct(best.summary.pass_rate.p_hat or 0)}),"
                f" but its likely range dips to {_pct(best.summary.pass_rate.low)}, under your "
                f"{_pct(bar)} bar, so it can't be called safe yet. Switch if top quality isn't "
                f"critical for {feature.feature}: it saves about "
                f"{usd(_monthly(best.saving, requests))} a month at {note}. Otherwise stay on "
                f"{current}, with no savings. Testing more requests narrows the range."
                + floor_note(best, feature.noise_floor)
                + _middle_hint(feature)
            ),
        )
    worst = min(options, key=lambda t: t.summary.pass_rate.p_hat or 0)
    closest = max(options, key=lambda t: t.summary.pass_rate.p_hat or 0)
    failed = [o for o in outcomes if o.model == worst.summary.model and o.passed is not True]
    tried = ", ".join(f"{model_name(t.summary.model)} passed {_passed(t)}" for t in options)
    return NextStep(
        kind="keep",
        tag=feature.tag,
        title=f"Keep {feature.feature} on {current}",
        body=(
            f"The cheaper models didn't hold up: {tried}. Switching would save money but "
            f"hurt the answers."
            + floor_note(closest, feature.noise_floor)
            + _failure_fix(failed)
            + _middle_hint(feature)
        ),
    )


def _system_tokens(task: ReplayTask) -> int:
    text = task.system if isinstance(task.system, str) else json.dumps(task.system or "")
    return len(text) // CHARS_PER_TOKEN


def _uncached(usage: UsageRecord | None) -> bool:
    if usage is None:
        return True
    cached = usage.cache_read_input_tokens + usage.cache_creation_5m_input_tokens
    return not cached + usage.cache_creation_1h_input_tokens


def _cache_step(
    tasks: Sequence[ReplayTask], pricing: PricingTable, volumes: Mapping[str, int]
) -> NextStep | None:
    """The feature that resends the longest identical, uncached system prompt."""
    audit = pricing.config.audit
    best: tuple[Decimal, NextStep] | None = None
    groups: dict[tuple[str, str], list[ReplayTask]] = {}
    for task in tasks:
        if task.system and task.feature:
            digest = hashlib.sha256(repr(task.system).encode()).hexdigest()
            groups.setdefault((task.feature, digest), []).append(task)
    for (feature, _), same in groups.items():
        tokens = _system_tokens(same[0])
        repeated = len(same) >= audit.uncached_min_repeats
        if not repeated or tokens < audit.uncached_min_input_tokens:
            continue
        if not all(_uncached(t.baseline_usage) for t in same):
            continue
        try:
            rates = pricing.unit_rates(
                UsageRecord(model=same[0].baseline_model, input_tokens=tokens)
            )
        except UnknownModelError:
            continue
        requests, note = _volume_note(feature, volumes)
        saving = tokens * rates.input * (1 - rates.cache_read_multiplier) * requests
        step = NextStep(
            kind="cache",
            tag=feature,
            monthly=saving,
            volume_note=note,
            title=f"Cache the repeated instructions in {feature}",
            body=(
                f"Every {feature} request resends the same instructions (about {tokens:,} "
                "tokens) without prompt caching. Mark them cacheable and repeat reads cost a "
                f"fraction of the normal input price: roughly {usd(saving)} a month at {note}, "
                "on top of any model switch. Add cache_control to the end of the system prompt:"
            ),
            commands=[CACHE_SNIPPET],
        )
        if best is None or saving > best[0]:
            best = (saving, step)
    return best[1] if best else None


def _batch_step(
    features: Sequence[FeatureView],
    tasks: Sequence[ReplayTask],
    pricing: PricingTable,
    volumes: Mapping[str, int],
) -> NextStep | None:
    """One conditional line for the priciest feature that isn't on the Batch API already."""
    # Only features whose logs say how they ran: without usage we can't tell batch from not.
    logged = {t.feature for t in tasks if t.baseline_usage is not None}
    batched = {t.feature for t in tasks if t.baseline_usage and t.baseline_usage.is_batch}
    candidates = []
    for f in features:
        if f.feature not in logged or f.feature in batched or not f.current_cost:
            continue
        requests, note = _volume_note(f.feature, volumes)
        candidates.append((_monthly(f.current_cost, requests), f, note))
    if not candidates:
        return None
    monthly, feature, note = max(candidates, key=lambda c: c[0])
    saving = monthly * (1 - Decimal(str(pricing.config.batch_discount)))
    return NextStep(
        kind="batch",
        tag=feature.tag,
        monthly=saving,
        volume_note=note,
        title=f"If {feature.feature} can wait, use the Batch API",
        body=(
            f"If nobody waits on {feature.feature}'s answers within seconds (back-office or "
            "overnight work, say), the Batch API answers within 24 hours, usually within an "
            f"hour, at half price: about {usd(saving)} a month at {note}."
        ),
    )


HOWTO = NextStep(
    kind="howto",
    title="How to make a switch",
    body=(
        "Changing the model name in your code is usually a one-line change per feature. To "
        "route each feature to a different model from config instead, an LLM gateway such as "
        "LiteLLM, OpenRouter or Portkey can do it without code changes."
    ),
)


def next_steps(
    features: Sequence[FeatureView],
    bar: float,
    outcomes: Sequence[CandidateOutcome],
    tasks: Sequence[ReplayTask],
    volumes: Mapping[str, int] | None,
    pricing: PricingTable,
) -> list[NextStep]:
    """One step per feature, then the caching and Batch API tips `pricing` puts a price on."""
    vols = volumes or {}
    table = pricing
    steps = [
        step
        for f in features
        if (
            step := _feature_step(
                f, bar, vols, [o for o in outcomes if (o.feature or None) == f.tag]
            )
        )
        is not None
    ]
    order = {"switch": 0, "borderline": 1, "keep": 2}
    steps.sort(key=lambda s: order[s.kind])
    extras = [_cache_step(tasks, table, vols), _batch_step(features, tasks, table, vols)]
    steps += [s for s in extras if s is not None]
    if any(s.kind in ("switch", "borderline") for s in steps):
        steps.append(HOWTO)
    return steps
