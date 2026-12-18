"""Labels from a run's outcomes: which rows count, and the minimum-labels guard."""

from decimal import Decimal

import pytest

from tests.route_fakes import HAIKU, OPUS
from triage.models import UsageRecord
from triage.route.data import LabelCounts, build_route_data, too_few_labels
from triage.simulate.models import CandidateOutcome, JudgeVerdict, ReplayTask, ResponseContent

SONNET = "claude-sonnet-4-6"


def _task(i: int, feature: str = "extract", model: str = OPUS) -> ReplayTask:
    return ReplayTask(
        task_id=f"t{i}",
        feature=feature,
        messages=[{"role": "user", "content": f"invoice {i}"}],
        baseline_model=model,
        baseline_response=ResponseContent(text="ok"),
        baseline_usage=UsageRecord(model=model, input_tokens=1000, output_tokens=100),
    )


def _outcome(i: int, passed: bool | None, *, model=HAIKU, feature="extract", **extra):
    judge = None if passed is None else JudgeVerdict(passed=passed, score=3, rationale="r")
    return CandidateOutcome(
        task_id=f"t{i}",
        feature=feature,
        model=model,
        status=extra.pop("status", "succeeded"),
        usage=UsageRecord(model=model, input_tokens=1000, output_tokens=100),
        projected_cost=Decimal("0.001"),
        judge=judge,
        **extra,
    )


def test_labels_skip_errored_ungraded_noise_floor_and_missing_text(real_table):
    tasks = [_task(i) for i in range(5)]
    outcomes = [
        _outcome(0, True),
        _outcome(1, False),
        _outcome(2, None),  # ungraded
        _outcome(3, True, status="errored"),
        _outcome(4, True, model=OPUS, noise_floor=True),
        _outcome(9, True),  # not in the replay file
    ]
    data = build_route_data(outcomes, tasks, pricing=real_table)
    assert data.candidate_model == HAIKU and data.original_model == OPUS
    assert [r.task_id for r in data.requests] == ["t0", "t1"]
    assert data.counts == LabelCounts(labelled=2, passed=1, failed=1, unlabelled=2, missing_text=1)
    first = data.requests[0]
    assert first.text == "invoice 0"
    assert first.candidate_cost == Decimal("0.001")
    assert first.original_cost is not None and first.original_cost > first.candidate_cost


def test_candidate_and_feature_must_be_named_when_ambiguous(real_table):
    tasks = [_task(0), _task(1, feature="summarise")]
    outcomes = [
        _outcome(0, True),
        _outcome(0, True, model=SONNET),
        _outcome(1, True, feature="summarise"),
    ]
    with pytest.raises(ValueError, match="--candidate"):
        build_route_data(outcomes, tasks, pricing=real_table)
    with pytest.raises(ValueError, match="--feature"):
        build_route_data(outcomes, tasks, pricing=real_table, candidate=HAIKU)
    data = build_route_data(outcomes, tasks, pricing=real_table, candidate=HAIKU, feature="extract")
    assert data.feature == "extract" and data.counts.labelled == 1
    with pytest.raises(ValueError, match="no feature 'nope'"):
        build_route_data(outcomes, tasks, pricing=real_table, candidate=HAIKU, feature="nope")


def test_a_feature_on_several_production_models_is_refused(real_table):
    tasks = [_task(0), _task(1, model=SONNET)]
    outcomes = [_outcome(0, True), _outcome(1, False)]
    with pytest.raises(ValueError, match="several production models"):
        build_route_data(outcomes, tasks, pricing=real_table)


@pytest.mark.parametrize(
    ("labelled", "passed", "needs"),
    [
        (60, 50, ["40 more labelled requests", "20 of each", "60 (50 passed, 10 failed)"]),
        (150, 140, ["10 more that fail"]),
        (150, 10, ["10 more that pass"]),
    ],
)
def test_too_few_labels_says_how_many_more(labelled, passed, needs):
    counts = LabelCounts(
        labelled=labelled, passed=passed, failed=labelled - passed, unlabelled=0, missing_text=0
    )
    message = too_few_labels(counts)
    assert message is not None
    for need in needs:
        assert need in message


def test_enough_labels_passes_the_guard():
    counts = LabelCounts(labelled=100, passed=80, failed=20, unlabelled=0, missing_text=0)
    assert too_few_labels(counts) is None


def test_several_prompt_versions_are_never_pooled(real_table):
    tasks = [_task(i) for i in range(4)]
    outcomes = [
        _outcome(0, True, prompt_version="v1"),
        _outcome(1, False, prompt_version="v1"),
        _outcome(2, True, prompt_version="v2"),
        _outcome(3, True),  # no version recorded
    ]
    with pytest.raises(ValueError, match="several prompt versions .*--prompt-version"):
        build_route_data(outcomes, tasks, pricing=real_table)
    data = build_route_data(outcomes, tasks, pricing=real_table, prompt_version="v1")
    assert data.prompt_version == "v1"
    assert [r.task_id for r in data.requests] == ["t0", "t1"]
    unversioned = build_route_data(
        outcomes, tasks, pricing=real_table, prompt_version="(no prompt version)"
    )
    assert unversioned.prompt_version is None and unversioned.counts.labelled == 1
    with pytest.raises(ValueError, match="no prompt version 'v3'"):
        build_route_data(outcomes, tasks, pricing=real_table, prompt_version="v3")


def test_one_prompt_version_is_picked_and_recorded(real_table):
    tasks = [_task(0), _task(1)]
    outcomes = [_outcome(0, True, prompt_version="v2"), _outcome(1, False, prompt_version="v2")]
    data = build_route_data(outcomes, tasks, pricing=real_table)
    assert data.prompt_version == "v2" and data.counts.labelled == 2
