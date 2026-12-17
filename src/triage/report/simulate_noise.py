"""The noise floor in plain English: how often the original model agrees with itself.

`--noise-floor` replays each feature's original model on its own requests, graded by the same
judge as the candidates. That rate is context, never a candidate: it is not a switch, has no
saving and does not move the quality bar. It answers "how much of the gap to the original is
the original's own inconsistency?"
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from triage.report.format import model_name
from triage.report.simulate_rows import FeatureView, Tested, _View
from triage.simulate.models import MIXED_MODELS, CandidateOutcome, CandidateSummary

Slice = tuple[str | None, str | None]  # (feature tag, prompt_version)


class NoiseFloorView(_View):
    """One feature's noise floor, worded for the report and the terminal."""

    feature: str  # display label
    tag: str | None
    prompt_version: str | None
    summary: CandidateSummary  # the original model's replays, as graded
    self_graded: bool  # the judge is the original model: it graded its own model's answers
    text: str  # "Opus 5.5 agrees with itself 88% of the time [likely 76–94%]. ..."
    flag: str | None = None  # the self-grading warning, when it applies


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _range(summary: CandidateSummary) -> str:
    """'76–94%': the likely (95% Wilson) range."""
    return f"{summary.pass_rate.low * 100:.0f}–{_pct(summary.pass_rate.high)}"


def _who(summary: CandidateSummary) -> tuple[str, str]:
    """(subject, reflexive) for the sentence: 'Opus 5.5', 'itself'."""
    if summary.model == MIXED_MODELS:
        return "Your original models", "themselves"
    return model_name(summary.model), "itself"


def floor_text(summary: CandidateSummary, tested: Sequence[Tested]) -> str:
    """The original's self-agreement, then each graded candidate as a share of it."""
    who, self_ = _who(summary)
    rate = summary.pass_rate
    if rate.p_hat is None:
        return f"{who} could not be graded against {self_}: no replay of it was graded."
    agrees = "agree" if summary.model == MIXED_MODELS else "agrees"
    lines = [
        f"{who} {agrees} with {self_} {_pct(rate.p_hat)} of the time [likely {_range(summary)}]."
    ]
    for t in tested:
        p = t.summary.pass_rate.p_hat
        if t.verdict not in ("holds", "below") or p is None or not rate.p_hat:
            continue
        name = model_name(t.summary.model)
        share = p / rate.p_hat
        if share >= 1:
            lines.append(f"{name}'s {_pct(p)} matches or beats it.")
        else:
            lines.append(f"{name}'s {_pct(p)} is about {_pct(share)} of what's achievable.")
    return " ".join(lines)


def self_grading_flag(summary: CandidateSummary) -> str:
    who, _ = _who(summary)
    if summary.model == MIXED_MODELS:
        who = "one of your original models"
    return (
        f"The judge is {who} too, so here it graded its own model's answers: "
        "this figure may be lenient."
    )


def floor_note(t: Tested, floor: CandidateSummary | None) -> str:
    """One sentence for 'what to do next' when a candidate sits inside the noise floor's range.

    Empty unless the candidate's rate is within the original's own likely range (and below
    100%, so there is a gap to explain).
    """
    p = t.summary.pass_rate.p_hat
    if floor is None or not floor.n or p is None or p >= 1:
        return ""
    if not floor.pass_rate.low <= p <= floor.pass_rate.high:
        return ""
    if floor.model == MIXED_MODELS:
        who, reaches, original = "your original models", "reach against themselves", "their"
    else:
        name = model_name(floor.model)
        who, reaches, original = name, "reaches against itself", f"{name}'s"
    return (
        f" {model_name(t.summary.model)}'s {_pct(p)} sits inside the range {who} {reaches} "
        f"({_range(floor)}), so most of the gap to the original is {original} own "
        "inconsistency."
    )


def is_self_graded(
    summary: CandidateSummary, judge: str | None, originals: Collection[str] = ()
) -> bool:
    """True when the judge is the model whose replays it graded (any of them, if mixed)."""
    if judge is None:
        return False
    if summary.model == MIXED_MODELS:
        return judge in originals
    return summary.model == judge


def noise_floor_views(
    features: Sequence[FeatureView],
    judge: str | None,
    outcomes: Sequence[CandidateOutcome] = (),
) -> list[NoiseFloorView]:
    """A view per feature that has a noise floor, in the features' order.

    `outcomes` are the noise-floor outcomes: they name the original models of a mixed slice.
    """
    originals: dict[Slice, set[str]] = {}
    for o in outcomes:
        originals.setdefault((o.feature, o.prompt_version), set()).add(o.model)
    views = []
    for f in features:
        if f.noise_floor is None:
            continue
        floor = f.noise_floor
        graded_self = is_self_graded(floor, judge, originals.get((f.tag, f.prompt_version), ()))
        views.append(
            NoiseFloorView(
                feature=f.feature,
                tag=f.tag,
                prompt_version=f.prompt_version,
                summary=floor,
                self_graded=graded_self,
                text=floor_text(floor, f.tested),
                flag=self_grading_flag(floor) if graded_self else None,
            )
        )
    return views
