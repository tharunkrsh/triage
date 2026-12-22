"""Failed requests for the simulate report: grouped, with plain reasons and real examples.

A request fails when the cheaper model's answer misses any automatic check (valid JSON,
expected fields, expected tool call) or the grader model scores it below a pass. Requests
that errored never produced an answer, so they are listed with that reason instead.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from triage.simulate.models import CandidateOutcome, ReplayTask, ResponseContent

EXAMPLES_PER_GROUP = 3
_MAX_TEXT = 600
_MAX_DIFFS = 3  # fields named in a failure's headline
_MAX_VALUE = 40  # characters of a value shown in a headline
_CONTEXT = 12  # unchanged characters kept either side of a change in long text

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
    reason: str  # the full reason: failed checks and the grader's explanation
    headline: str  # one short line: what was different, or what broke
    score: int | None = None  # the grader's score out of 5, when it graded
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


def _json(response: ResponseContent | None) -> Any:
    """The answer as data: its JSON text, else its first tool call's input; None if neither."""
    if response is None:
        return None
    try:
        return json.loads(response.text)
    except (TypeError, ValueError):
        return response.tool_calls[0].input if response.tool_calls else None


def _show(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else f'"{value}"'
    return text if len(text) <= _MAX_VALUE else text[: _MAX_VALUE - 1] + "…"


def _changed_part(a: str, b: str) -> tuple[str, str]:
    """Both strings cut down to where they differ, with a little context either side.

    '…Seat Pads 30cm Square' and '…Seat Pads 30 cm Square' rather than two identical
    40-character openings that hide the change.
    """
    if len(a) <= _MAX_VALUE and len(b) <= _MAX_VALUE:
        return f'"{a}"', f'"{b}"'
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end = 0  # length of the common ending, not overlapping the common start
    while end < min(len(a), len(b)) - start and a[-1 - end] == b[-1 - end]:
        end += 1
    left = max(0, start - _CONTEXT)

    def cut(s: str) -> str:
        right = min(len(s), len(s) - end + _CONTEXT)
        piece = s[left:right]
        if len(piece) > _MAX_VALUE:
            piece = piece[: _MAX_VALUE - 1] + "…"
        return ("…" if left else "") + piece + ("…" if right < len(s) else "")

    return f'"{cut(a)}"', f'"{cut(b)}"'


def _same(a: Any, b: Any) -> bool:
    numbers = (int, float)
    if isinstance(a, numbers) and isinstance(b, numbers) and not isinstance(a, bool):
        return float(a) == float(b)
    return a == b


def _diffs(original: Any, answer: Any, path: str = "") -> Iterator[str]:
    """'line_items #7 › net_worth: 0 → 299.98' for each value the answer changed."""
    if isinstance(original, dict) and isinstance(answer, dict):
        for key in original.keys() | answer.keys():
            here = f"{path} › {key}" if path else str(key)
            if key not in answer:
                yield f"{here}: missing"
            elif key not in original:
                yield f"{here}: added"
            else:
                yield from _diffs(original[key], answer[key], here)
    elif isinstance(original, list) and isinstance(answer, list):
        if len(original) != len(answer):
            yield f"{path or 'answer'}: {len(original)} items → {len(answer)}"
        else:
            for i, (a, b) in enumerate(zip(original, answer, strict=True), start=1):
                yield from _diffs(a, b, f"{path} #{i}")
    elif isinstance(original, str) and isinstance(answer, str) and original != answer:
        before, after = _changed_part(original, answer)
        yield f"{path or 'answer'}: {before} → {after}"
    elif not _same(original, answer):
        yield f"{path or 'answer'}: {_show(original)} → {_show(answer)}"


def _first_sentence(text: str) -> str:
    sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return sentence if len(sentence) <= 160 else sentence[:159] + "…"


def headline(outcome: CandidateOutcome, task: ReplayTask | None) -> str:
    """What a failure was, in one line: the fields that differ, else what broke."""
    if outcome.status != "succeeded":
        return f"No answer: the request {outcome.status}"
    broken = [] if outcome.det is None else [c for c in outcome.det.checks if not c.passed]
    if broken:
        return "; ".join(dict.fromkeys(_check_text(c.name, c.detail) for c in broken))
    original = _json(task.baseline_response if task else None)
    answer = _json(outcome.response)
    if original is not None and answer is not None:
        found = sorted(_diffs(original, answer))
        if found:
            more = len(found) - _MAX_DIFFS
            shown = "; ".join(found[:_MAX_DIFFS])
            return shown + (f" (+{more} more)" if more > 0 else "")
        return "Same data as the original; the grader marked it down on wording"
    if outcome.judge is not None:
        return _first_sentence(outcome.judge.rationale)
    return "Failed"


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
        first = failed[0]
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
                headline=headline(first, tasks.get(first.task_id)),
                score=first.judge.score if first.judge is not None else None,
                task_ids=[o.task_id for o in failed],
                examples=examples,
            )
        )
    rows.sort(key=lambda g: (-len(g.task_ids), g.feature, g.model))
    return rows, sum(len(g.task_ids) for g in rows)
