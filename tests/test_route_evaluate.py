"""Cross-validation: the router learns the signal, and never tunes on the fold it is tested on."""

import json
import random

import pytest

from tests.route_fakes import HAIKU, OPUS, route_data, synthetic_requests
from triage.report import route as report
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


def _runtime_routed(envelope, data) -> int:
    route = runtime.route_from_dict(json.loads(envelope.model_dump_json()))
    return sum(runtime.choose(r.text, route) == HAIKU for r in data.requests)


def test_a_learned_router_beats_random_routing(data, envelope):
    signal, point = envelope.cv.signal, envelope.cv.point
    assert envelope.decision == "route"
    assert signal.learned and signal.p_value < 1e-6 and signal.auc > 0.8
    assert point.quality.p_hat > signal.random_quality + 0.05
    # The shipped share is what route.json really does to the labelled requests.
    assert envelope.shipped.routed == _runtime_routed(envelope, data) > 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_labels_independent_of_the_text_ship_no_router(seed):
    """With pass/fail unrelated to the text, routing a random ~30% still clears a 90% bar
    (1 - 0.3 x 0.3 = 91%). The router must say it learned nothing and never route."""
    rng = random.Random(100 + seed)
    requests = [
        r.model_copy(update={"passed": rng.random() < 0.7})
        for r in synthetic_requests(300, seed=seed)
    ]
    data = route_data(requests)
    envelope = train_route(data, min_quality=MIN_QUALITY, folds=5, seed=0)
    assert envelope.cv.point.routed > 0  # the per-fold recipe still routes a slice
    assert not envelope.cv.signal.learned
    assert envelope.decision == "keep_no_signal"
    assert envelope.threshold is None and envelope.shipped.routed == 0
    assert _runtime_routed(envelope, data) == 0
    text = report.headline(envelope)
    assert text.startswith("Keep all invoice-extraction requests on Opus 5.5")
    assert "not clearly better than sending a random" in text
    assert report.caution(envelope) is None


def test_label_independent_text_that_clears_the_bar_sends_everything():
    rng = random.Random(7)
    requests = [
        r.model_copy(update={"passed": rng.random() < 0.95})
        for r in synthetic_requests(300, seed=3)
    ]
    data = route_data(requests)
    envelope = train_route(data, min_quality=MIN_QUALITY, folds=5, seed=0)
    assert envelope.decision == "route_all" and envelope.threshold == 0.0
    assert envelope.shipped.routed == _runtime_routed(envelope, data) == 300
    assert report.headline(envelope).startswith("Send all invoice-extraction requests to Haiku")


def test_a_tiny_held_out_slice_is_not_a_recommendation():
    """The review's mismatch: at a 99.7% bar the folds routed 5 requests while the router fitted
    on all data routed none. Report and route.json must both say keep."""
    data = route_data(synthetic_requests(200, seed=1, noise=0.1))
    envelope = train_route(data, min_quality=0.997, folds=5, seed=0)
    assert envelope.cv.point.routed > 0
    assert envelope.decision != "route" and envelope.threshold is None
    assert envelope.shipped.routed == _runtime_routed(envelope, data) == 0
    assert report.headline(envelope).startswith("Keep all")
    assert "route.json never routes" in report.shipped_line(envelope)
