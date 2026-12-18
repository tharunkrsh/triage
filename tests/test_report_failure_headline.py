"""Each failure's one-line headline: the fields that changed, else what broke."""

import json

from tests.simulate_fakes import make_outcome, make_task
from triage.report.simulate_failures import group_failures, headline
from triage.simulate.models import JudgeVerdict, ResponseContent

ORIGINAL = {
    "invoice": "61356291",
    "totals": {"net": 79.13, "gross": 0},
    "items": [{"name": "Soccer Cleats", "qty": 2.0}, {"name": "Turtles", "qty": 1}],
}


def _graded(answer: object, rationale: str = "Close, but one value differs. More detail.") -> tuple:
    task = make_task("t1", baseline_response=ResponseContent(text=json.dumps(ORIGINAL)))
    text = answer if isinstance(answer, str) else json.dumps(answer)
    outcome = make_outcome("t1", text=text, judge=False).model_copy(
        update={"judge": JudgeVerdict(passed=False, score=2, rationale=rationale)}
    )
    return outcome, task


def test_names_each_changed_field_with_both_values():
    answer = json.loads(json.dumps(ORIGINAL))
    answer["totals"]["gross"] = 79.13
    answer["items"][0]["name"] = "Socce r Cleats"
    outcome, task = _graded(answer)

    assert headline(outcome, task) == (
        'items #1 › name: "Soccer Cleats" → "Socce r Cleats"; totals › gross: 0 → 79.13'
    )


def test_equal_numbers_are_not_a_difference():
    answer = json.loads(json.dumps(ORIGINAL))
    answer["items"][0]["qty"] = 2  # 2.0 and 2 are the same value
    outcome, task = _graded(answer)

    assert headline(outcome, task).startswith("Same data as the original")


def test_lists_of_different_length_and_long_values_are_shortened():
    answer = json.loads(json.dumps(ORIGINAL))
    answer["items"] = answer["items"][:1]
    answer["invoice"] = "x" * 100
    outcome, task = _graded(answer)

    text = headline(outcome, task)
    assert "items: 2 items → 1" in text
    assert "…" in text and len(text) < 160


def test_more_than_three_differences_are_counted_not_listed():
    answer = {"invoice": "1", "totals": {"net": 1, "gross": 1}, "items": []}
    outcome, task = _graded(answer)

    assert headline(outcome, task).endswith("(+1 more)")


def test_text_answers_fall_back_to_the_graders_first_sentence():
    outcome, task = _graded("not json at all")

    assert headline(outcome, task) == "Close, but one value differs."


def test_broken_format_and_errors_say_so():
    assert headline(make_outcome("t1", det=False), None) == "Answer was not valid JSON"
    assert headline(make_outcome("t1", status="errored"), None) == (
        "No answer: the request errored"
    )


def test_groups_carry_the_headline_and_the_score():
    outcome, task = _graded({**ORIGINAL, "invoice": "61356292"})

    (group,), count = group_failures([outcome], {"t1": task})

    assert count == 1
    assert group.headline == 'invoice: "61356291" → "61356292"'
    assert group.score == 2
    assert group.reason.startswith("Grader scored it 2/5")


def test_long_text_shows_where_it_changed_not_its_opening():
    answer = json.loads(json.dumps(ORIGINAL))
    opening = "A long product description that ends with "
    answer["invoice"] = opening + "Seat Pads 30 cm Square"
    task_original = {**ORIGINAL, "invoice": opening + "Seat Pads 30cm Square"}
    task = make_task("t1", baseline_response=ResponseContent(text=json.dumps(task_original)))
    outcome = make_outcome("t1", text=json.dumps(answer), judge=False).model_copy(
        update={"judge": JudgeVerdict(passed=False, score=3, rationale="Spacing.")}
    )

    assert headline(outcome, task) == (
        'invoice: "…Seat Pads 30cm Square" → "…Seat Pads 30 cm Square"'
    )
