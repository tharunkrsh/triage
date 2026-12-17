"""Failed requests for the simulate report: grouped, with plain reasons and real examples.

A request fails when the cheaper model's answer misses any automatic check (valid JSON,
expected fields, expected tool call) or the grader model scores it below a pass. Requests
that errored never produced an answer, so they are listed with that reason instead.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from triage.simulate.models import CandidateOutcome, ReplayTask, ResponseContent

EXAMPLES_PER_GROUP = 3
_MAX_TEXT = 600

_CHECKS = {
    "json_parse": "Answer was not valid JSON",
    "json_schema": "JSON did not match the expected fields",
    "tool_call": "Did not call the expected tool",
}


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FailureExample(_View):
    task_id: str
    request: str  # what the user sent (last user message), clipped
    original: str  # what production answered
    answer: str  # what the cheaper model answered


class FailureGroup(_View):
    model: str
    feature: str
    reason: str
    task_ids: list[str]
    examples: list[FailureExample]


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= _MAX_TEXT else text[:_MAX_TEXT] + "…"


def _answer_text(response: ResponseContent | None) -> str:
    if response is None:
        return ""
    calls = " ".join(f"{c.name}({c.input})" for c in response.tool_calls)
    return _clip(f"{response.text} {calls}")


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return ""


def _request_text(task: ReplayTask | None) -> str:
    if task is None:
        return ""
    users = [m for m in task.messages if m.get("role") == "user"]
    return _clip(_content_text(users[-1].get("content")) if users else "")


def _check_text(name: str, detail: str | None) -> str:
    if name == "json_schema" and detail and detail.startswith("skipped"):
        return _CHECKS["json_parse"]
    return _CHECKS.get(name, f"{name}: {detail or 'failed'}")


def reason(outcome: CandidateOutcome) -> str:
    """Why this answer failed, in plain words; identical reasons group together."""
    if outcome.status != "succeeded":
        return f"The request {outcome.status} (no answer to grade)"
    reasons = []
    if outcome.det is not None:
        reasons += [_check_text(c.name, c.detail) for c in outcome.det.checks if not c.passed]
    if outcome.judge is not None and not outcome.judge.passed:
        reasons.append(f"Grader scored it {outcome.judge.score}/5: {outcome.judge.rationale}")
    return _clip("; ".join(dict.fromkeys(reasons)))


def group_failures(
    outcomes: Sequence[CandidateOutcome],
    tasks: Mapping[str, ReplayTask],
    untagged: str = "All requests",
) -> tuple[list[FailureGroup], int]:
    """Identical failures (same model, feature and reason) collapse into one row."""
    groups: dict[tuple[str, str, str], list[CandidateOutcome]] = {}
    for o in outcomes:
        if o.status == "succeeded" and o.passed is not False:
            continue
        groups.setdefault((o.model, o.feature or untagged, reason(o)), []).append(o)
    rows = []
    for (model, feature, why), failed in groups.items():
        examples = []
        for o in failed[:EXAMPLES_PER_GROUP]:
            task = tasks.get(o.task_id)
            examples.append(
                FailureExample(
                    task_id=o.task_id,
                    request=_request_text(task),
                    original=_answer_text(task.baseline_response if task else None),
                    answer=_answer_text(o.response),
                )
            )
        rows.append(
            FailureGroup(
                model=model,
                feature=feature,
                reason=why,
                task_ids=[o.task_id for o in failed],
                examples=examples,
            )
        )
    rows.sort(key=lambda g: (-len(g.task_ids), g.feature, g.model))
    return rows, sum(len(g.task_ids) for g in rows)
