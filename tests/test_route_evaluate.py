"""Cross-validation: the router learns the signal, and never tunes on the fold it is tested on."""

import json

import pytest

from tests.route_fakes import HAIKU, OPUS, route_data, synthetic_requests
from triage.route import runtime
from triage.route.data import LabelledRequest
from triage.route.evaluate import cross_validate, stratified_splits, train_route
from triage.route.fit import RouteError, fit_router
from triage.route.models import ROUTE_JSON, load_route_file, write_route_json
from triage.route.policy import pick_threshold

MIN_QUALITY = 0.9


@pytest.fixture(scope="module")
def data():
    return route_data(synthetic_requests(200, seed=1))


@pytest.fixture(scope="module")
def envelope(data):
    return train_route(data, min_quality=MIN_QUALITY, folds=4, seed=0, source="runs/a")


def test_router_learns_the_signal_on_held_out_requests(envelope):
    cv = envelope.cv
    every, best, point = cv.route_all, cv.oracle, cv.point
    assert every.quality.p_hat < 0.8  # sending everything breaks the bar
    assert point.share_routed > 0.5  # most easy requests go to the cheaper model
    assert point.quality.p_hat > every.quality.p_hat + 0.1
    assert point.cost is not None and point.cost.saving_share > 0.3
    assert best.quality.p_hat == 1.0
    assert envelope.threshold is not None
    assert len(cv.fold_thresholds) == cv.folds == 4
    assert cv.curve[0].share_routed == 1.0 and cv.curve[-1].share_routed == 0.0


def test_threshold_is_chosen_without_the_held_out_fold(data):
    """Flip every held-out label in fold 0: its threshold must not move, though a threshold
    tuned on that fold (the leak) would come out different."""
    passed = [r.passed for r in data.requests]
    splits = stratified_splits(passed, 4, 0)
    before = cross_validate(data, min_quality=MIN_QUALITY, folds=4, seed=0, splits=splits)
    _, test = splits[0]
    flipped = list(data.requests)
    for i in test:
        flipped[i] = flipped[i].model_copy(update={"passed": not flipped[i].passed})
    changed = data.model_copy(update={"requests": flipped})
    after = cross_validate(changed, min_quality=MIN_QUALITY, folds=4, seed=0, splits=splits)

    assert after.metrics.fold_thresholds[0] == before.metrics.fold_thresholds[0]
    assert [after.scores[i] for i in test] == [before.scores[i] for i in test]
    assert after.metrics.point.quality.successes != before.metrics.point.quality.successes
    leaked = pick_threshold(
        [after.scores[i] for i in test], [flipped[i].passed for i in test], MIN_QUALITY
    )
    assert leaked != before.metrics.fold_thresholds[0]


def test_held_out_routing_uses_each_folds_own_threshold(data):
    passed = [r.passed for r in data.requests]
    splits = stratified_splits(passed, 4, 0)
    cv = cross_validate(data, min_quality=MIN_QUALITY, folds=4, seed=0, splits=splits)
    for (_, test), threshold in zip(splits, cv.metrics.fold_thresholds, strict=True):
        for i in test:
            assert cv.routed[i] == (threshold is not None and cv.scores[i] >= threshold)


def test_json_round_trip(tmp_path, envelope):
    path = write_route_json(envelope, tmp_path)
    assert path.name == ROUTE_JSON
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1 and raw["kind"] == "route"
    assert raw["original_model"] == OPUS and raw["candidate_model"] == HAIKU
    assert load_route_file(tmp_path) == envelope
    route = runtime.load_route(path)
    assert len(route.terms) == len(envelope.text.terms) <= 2000


def test_load_route_file_refuses_another_kind(tmp_path, envelope):
    raw = json.loads(envelope.model_dump_json())
    raw["kind"] = "simulate"
    (tmp_path / ROUTE_JSON).write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="expected kind 'route'"):
        load_route_file(tmp_path)


def test_one_class_cannot_train():
    requests = [
        LabelledRequest(task_id=f"t{i}", text=f"same words {i}", passed=True) for i in range(10)
    ]
    with pytest.raises(RouteError):
        fit_router([r.text for r in requests], [r.passed for r in requests], seed=0)
    with pytest.raises(RouteError):
        stratified_splits([r.passed for r in requests], 5, 0)
