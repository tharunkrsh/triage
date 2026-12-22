"""'What to do next': plain-English steps at the top of the simulate report.

Each tested feature gets one step: switch (a cheaper model's pass rate reached the bar), test
(none did, but a cheaper one had too few graded requests to pass or fail) or keep (none did,
with the likely fix for the main failure). Then at most one caching tip, one Batch API tip
and a short how-to.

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

StepKind = Literal["switch", "test", "keep", "cache", "batch", "howto"]


class NextStep(_View):
    kind: StepKind
    tag: str | None = None  # the raw feature tag this step is about, if any
    title: str
    body: str
    monthly: Decimal | None = None  # the step's saving a month, at the stated volume
    volume_note: str | None = None  # "8,000 requests a month" etc.
    commands: list[str] = []
    points: list[str] = []  # numbered instructions (the how-to)
    model: str | None = None  # the model this step recommends, for the how-to
    current_model: str | None = None  # the model it replaces


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _volume_note(feature: str, volumes: Mapping[str, int]) -> tuple[int, str]:
    if feature in volumes:
        n = volumes[feature]
        return n, f"{n:,} requests a month"
    n = DEFAULT_MONTHLY_REQUESTS
    return n, f"{n:,} requests a month (assumed: set --volume)"


def _monthly(per_thousand: Decimal | None, requests: int) -> Decimal:
    return (per_thousand or Decimal(0)) * requests / PER


def _passed(t: Tested) -> str:
    return f"{t.summary.pass_rate.successes} of {t.summary.pass_rate.n}"


def _were(n: int) -> str:
    return "was" if n == 1 else "were"


def _few_aside(t: Tested) -> str:
    return (
        f" ({model_name(t.summary.model)} is cheaper but was too few tested: only "
        f"{t.summary.n:,} of the {t.min_requests:,} needed {_were(t.summary.n)} graded.)"
    )


def _test_step(feature: FeatureView, few: Sequence[Tested], tried: str, bar: float) -> NextStep:
    """No cheaper model passed, but some had too few graded requests to pass or fail."""
    minimum = few[0].min_requests
    if len(few) == 1:
        t = few[0]
        n = t.summary.n
        lead = (
            f"{t.label} for {model_name(t.summary.model)}: only {n:,} of the {minimum:,} "
            f"needed {_were(n)} graded ({t.summary.passes:,} passed), so it is not a pass or a "
            "fail yet."
        )
    else:
        names = ", ".join(
            f"{model_name(t.summary.model)} ({t.summary.n:,} of {minimum:,})" for t in few
        )
        lead = (
            f"Too few tested: {names}. Each needs {minimum:,} graded requests before it can "
            "pass or fail."
        )
    failed = f" Already below your {_pct(bar)} bar: {tried}." if tried else ""
    return NextStep(
        kind="test",
        tag=feature.tag,
        title=f"Test more requests for {feature.feature}",
        body=(
            f"{lead} Run triage simulate on at least {minimum:,} {feature.feature} requests "
            f"(a bigger --sample, or the whole log), then check again.{failed}"
        ),
    )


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
        return " Most failures were broken JSON: turn on structured outputs and test again."
    if top == "quality":
        return " Most failures missed details: add 2–3 examples to the prompt and test again."
    return " Many requests errored: run the test again before deciding."


def _middle_hint(feature: FeatureView) -> str:
    middle = MIDDLE.get(model_family(feature.current or ""))
    tested = {model_name(t.summary.model) for t in feature.tested}
    if middle is None or middle in tested:
        return ""
    return f" Try {middle} next: it sits in between."


def _feature_step(
    feature: FeatureView,
    bar: float,
    volumes: Mapping[str, int],
    outcomes: Sequence[CandidateOutcome],
) -> NextStep | None:
    current = model_name(feature.current)
    options = [t for t in feature.tested if t.verdict in ("holds", "below") and t.summary.n]
    # Too few graded to pass or fail; only worth testing further if it would save money.
    few = sorted(
        (t for t in feature.tested if t.verdict == "too_few" and (t.saving or 0) > 0),
        key=lambda t: t.saving or Decimal(0),
        reverse=True,
    )
    if not options and not few:
        return None
    requests, note = _volume_note(feature.feature, volumes)
    safe = [t for t in options if t.verdict == "holds" and (t.saving or 0) > 0]
    if safe:
        best = max(safe, key=lambda t: t.saving or Decimal(0))
        new = model_name(best.summary.model)
        cheaper = [
            t for t in options if t.verdict == "below" and (t.saving or 0) > (best.saving or 0)
        ]
        cheaper_few = [t for t in few if (t.saving or 0) > (best.saving or 0)]
        aside = (
            f" ({model_name(cheaper[0].summary.model)} is cheaper but failed: "
            f"{_passed(cheaper[0])} passed.)"
            if cheaper
            else _few_aside(cheaper_few[0])
            if cheaper_few
            else ""
        )
        return NextStep(
            kind="switch",
            tag=feature.tag,
            monthly=_monthly(best.saving, requests),
            volume_note=note,
            model=best.summary.model,
            current_model=feature.current,
            title=f"Switch {feature.feature} to {new}",
            body=(
                f"{new} passed {_passed(best)} ({_pct(best.summary.pass_rate.p_hat or 0)}, "
                f"your bar {_pct(bar)}). Saves "
                f"{usd(_monthly(best.saving, requests))} a month at {note}.{aside}"
                f"{floor_note(best, feature.noise_floor)}"
            ),
        )
    if few:
        below = [t for t in options if t.verdict == "below"]
        tried = ", ".join(f"{model_name(t.summary.model)} passed {_passed(t)}" for t in below)
        return _test_step(feature, few, tried, bar)
    worst = min(options, key=lambda t: t.summary.pass_rate.p_hat or 0)
    closest = max(options, key=lambda t: t.summary.pass_rate.p_hat or 0)
    failed = [o for o in outcomes if o.model == worst.summary.model and o.passed is not True]
    tried = ", ".join(f"{model_name(t.summary.model)} passed {_passed(t)}" for t in options)
    return NextStep(
        kind="keep",
        tag=feature.tag,
        title=f"Keep {feature.feature} on {current}",
        body=(
            f"No cheaper model reached your {_pct(bar)} bar: {tried}."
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
            title=f"Cache {feature}'s instructions",
            body=(
                f"Every request resends the same {tokens:,}-token instructions. Caching them "
                f"saves {usd(saving)} a month at {note}, with no change to the answers. Add "
                "this to your system prompt:"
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
        title=f"Batch {feature.feature} if it can wait",
        body=(
            "If answers can take up to 24 hours (usually under 1), the Batch API halves the "
            f"price: saves {usd(saving)} a month at {note}."
        ),
    )


def howto(step: NextStep) -> NextStep:
    """Numbered instructions for the first recommended switch."""
    feature = step.tag or "this feature"
    return NextStep(
        kind="howto",
        title="How to switch",
        body="",
        points=[
            f"Find the line in your code that calls Claude for {feature}.",
            f'Change model="{step.current_model}" to model="{step.model}". That is the whole '
            "change.",
            "After any prompt change, run triage simulate again: it catches a regression "
            "before your users do.",
            "Many features to switch? A gateway (LiteLLM, OpenRouter, Portkey) sets each "
            "feature's model in config instead of code.",
        ],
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
    order = {"switch": 0, "test": 1, "keep": 2}
    steps.sort(key=lambda s: order[s.kind])
    extras = [_cache_step(tasks, table, vols), _batch_step(features, tasks, table, vols)]
    steps += [s for s in extras if s is not None]
    first = next((s for s in steps if s.kind == "switch"), None)
    if first is not None:
        steps.append(howto(first))
    return steps
