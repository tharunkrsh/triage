"""The labelled requests a router learns from: one per replayed task, did the candidate pass?

Built from a simulate run's outcomes and its replay file, with no scikit-learn: the request
text comes from the replay file (the last user message, as the runtime sees it), the label
from the candidate's graded outcome. Errored or ungraded replays and noise-floor rows carry no
label and are counted, not used.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from triage.pricing import PricingTable, UnknownModelError
from triage.route.runtime import request_text
from triage.simulate.models import USD, CandidateOutcome, ReplayTask

MIN_LABELLED = 100  # labelled requests below which `triage route` refuses to recommend
MIN_PER_CLASS = 20  # ... and passes or failures below which it refuses
NO_FEATURE = "(no feature)"
NO_VERSION = "(no prompt version)"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LabelledRequest(_Strict):
    task_id: str
    text: str
    passed: bool
    candidate_cost: USD | None = None  # the candidate's answer at standard rates
    original_cost: USD | None = None  # the logged production call at standard rates


class LabelCounts(_Strict):
    labelled: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    unlabelled: int = Field(ge=0)  # errored, expired, canceled or not graded
    missing_text: int = Field(ge=0)  # graded, but not in the replay file


class RouteData(_Strict):
    feature: str | None
    prompt_version: str | None = None
    original_model: str
    candidate_model: str
    requests: list[LabelledRequest]
    counts: LabelCounts

    @property
    def feature_label(self) -> str:
        return self.feature if self.feature is not None else NO_FEATURE


def too_few_labels(counts: LabelCounts) -> str | None:
    """Why there is too little data to learn a router from, or None when there is enough."""
    more_total = max(0, MIN_LABELLED - counts.labelled)
    more_pass = max(0, MIN_PER_CLASS - counts.passed)
    more_fail = max(0, MIN_PER_CLASS - counts.failed)
    if not (more_total or more_pass or more_fail):
        return None
    needs = []
    if more_total:
        needs.append(f"{more_total:,} more labelled request{'s' if more_total != 1 else ''}")
    if more_pass:
        needs.append(f"{more_pass:,} more that pass")
    if more_fail:
        needs.append(f"{more_fail:,} more that fail")
    return (
        f"too few labelled requests to learn a router: {counts.labelled:,} "
        f"({counts.passed:,} passed, {counts.failed:,} failed). It needs at least "
        f"{MIN_LABELLED:,} with {MIN_PER_CLASS:,} of each outcome: about "
        f"{' and '.join(needs)}. Replay more logged requests with `triage simulate`."
    )


def _pick(given: str | None, available: Sequence[str], what: str, flag: str) -> str:
    if given is not None:
        if given not in available:
            raise ValueError(f"no {what} {given!r} in this run; it has: {', '.join(available)}")
        return given
    if len(available) == 1:
        return available[0]
    raise ValueError(f"this run has several {what}s ({', '.join(available)}): pick one with {flag}")


def _resolve(model: str, pricing: PricingTable) -> str:
    try:
        return pricing.resolve(model)
    except UnknownModelError:
        return model


def _original_cost(task: ReplayTask, pricing: PricingTable) -> Decimal | None:
    if task.baseline_usage is None:
        return None
    try:
        return pricing.cost(task.baseline_usage.model_copy(update={"is_batch": False})).total
    except UnknownModelError:
        return None


def build_route_data(
    outcomes: Sequence[CandidateOutcome],
    tasks: Sequence[ReplayTask],
    *,
    pricing: PricingTable,
    candidate: str | None = None,
    feature: str | None = None,
    prompt_version: str | None = None,
) -> RouteData:
    """The labelled requests for one (feature, prompt version, candidate model) of a run.

    `candidate`, `feature` and `prompt_version` may be left out when the run has only one of
    each. Outcomes from several prompt versions are never pooled: the app runs one system
    prompt, and the router only sees the user message. A feature whose requests ran on more
    than one production model is refused: the router could not say which model "original"
    means.
    """
    rows = [o for o in outcomes if not o.noise_floor]
    models = sorted({o.model for o in rows})
    if not models:
        raise ValueError("the run has no candidate outcomes")
    by_resolved = {_resolve(m, pricing): m for m in models}
    given = None if candidate is None else by_resolved.get(_resolve(candidate, pricing), candidate)
    model = _pick(given, models, "candidate model", "--candidate")
    rows = [o for o in rows if o.model == model]
    features = sorted({o.feature or NO_FEATURE for o in rows})
    chosen = _pick(feature, features, "feature", "--feature")
    wanted = None if chosen == NO_FEATURE else chosen
    rows = [o for o in rows if o.feature == wanted]
    versions = sorted({o.prompt_version or NO_VERSION for o in rows})
    if prompt_version is None and len(versions) > 1:
        raise ValueError(
            f"{chosen} ran several prompt versions ({', '.join(versions)}): a router learns "
            "from one prompt's outcomes, pick one with --prompt-version"
        )
    picked = _pick(prompt_version, versions, "prompt version", "--prompt-version")
    version = None if picked == NO_VERSION else picked
    rows = [o for o in rows if o.prompt_version == version]
    by_id = {t.task_id: t for t in tasks if t.feature == wanted}
    sent = [by_id[o.task_id] for o in rows if o.task_id in by_id]
    originals = sorted({_resolve(t.baseline_model, pricing) for t in sent})
    if len(originals) > 1:
        raise ValueError(
            f"{chosen} ran on several production models ({', '.join(originals)}): a router "
            "needs one original model to fall back to"
        )
    if not originals:
        raise ValueError(f"none of the {chosen} requests are in the replay file")
    requests: list[LabelledRequest] = []
    unlabelled = missing = 0
    for outcome in rows:
        passed = outcome.passed
        if passed is None:
            unlabelled += 1
            continue
        task = by_id.get(outcome.task_id)
        if task is None:
            missing += 1
            continue
        requests.append(
            LabelledRequest(
                task_id=outcome.task_id,
                text=request_text(task.messages),
                passed=passed,
                candidate_cost=outcome.projected_cost if outcome.usage is not None else None,
                original_cost=_original_cost(task, pricing),
            )
        )
    passes = sum(r.passed for r in requests)
    counts = LabelCounts(
        labelled=len(requests),
        passed=passes,
        failed=len(requests) - passes,
        unlabelled=unlabelled,
        missing_text=missing,
    )
    return RouteData(
        feature=wanted,
        prompt_version=version,
        original_model=originals[0],
        candidate_model=model,
        requests=requests,
        counts=counts,
    )
