"""The pure-Python runtime scores exactly like scikit-learn, and never imports it."""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.route_fakes import HAIKU, OPUS, route_data, synthetic_requests
from triage.route import runtime
from triage.route.evaluate import train_route
from triage.route.fit import fit_router


@pytest.fixture(scope="module")
def trained():
    data = route_data(synthetic_requests(160, seed=3))
    envelope = train_route(data, min_quality=0.9, folds=3, seed=0, source="run")
    return data, envelope


def _route(envelope) -> runtime.Route:
    return runtime.route_from_dict(json.loads(envelope.model_dump_json()))


def test_runtime_scores_equal_sklearn_predict_proba(trained):
    data, envelope = trained
    texts = [r.text for r in data.requests]
    fitted = fit_router(texts, [r.passed for r in data.requests], seed=0)
    expected = fitted.scores(texts)
    route = _route(envelope)
    for text, want in zip(texts, expected, strict=True):
        assert runtime.score(text, route) == pytest.approx(float(want), abs=1e-9)


def test_runtime_handles_text_the_vocabulary_never_saw(trained):
    data, envelope = trained
    route = _route(envelope)
    fitted = fit_router([r.text for r in data.requests], [r.passed for r in data.requests], seed=0)
    odd = ["", "zzz qqq", "Ünïcödé façade — 12345\n\n", "Source: handwritten scan."]
    for text, want in zip(odd, fitted.scores(odd), strict=True):
        assert runtime.score(text, route) == pytest.approx(float(want), abs=1e-9)


def test_choose_routes_by_threshold(trained):
    _, envelope = trained
    route = _route(envelope)
    easy = (
        "Extract the total and vendor from this invoice from Acme Ltd.\n3 x pallets, total $40.00"
    )
    hard = (
        "Extract the total and vendor from this invoice from Acme Ltd.\n"
        "Source: faded handwritten scan.\n3 x pallets, total $40.00"
    )
    assert runtime.score(easy, route) > runtime.score(hard, route)
    assert runtime.choose(easy, route) == HAIKU
    assert runtime.choose(hard, route) == OPUS


def test_no_threshold_never_routes(trained):
    _, envelope = trained
    route = runtime.route_from_dict(
        json.loads(envelope.model_copy(update={"threshold": None}).model_dump_json())
    )
    assert runtime.choose("anything at all", route) == OPUS


def test_load_route_reads_the_file(tmp_path, trained):
    _, envelope = trained
    path = tmp_path / "route.json"
    path.write_text(envelope.model_dump_json(), encoding="utf-8")
    route = runtime.load_route(path)
    assert route.candidate_model == HAIKU and route.original_model == OPUS
    assert route.threshold == envelope.threshold


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"kind": "simulate"}, "kind 'route'"),
        ({"schema_version": 9}, "schema_version"),
    ],
)
def test_route_from_dict_refuses_other_files(trained, change, message):
    _, envelope = trained
    data = {**json.loads(envelope.model_dump_json()), **change}
    with pytest.raises(ValueError, match=message):
        runtime.route_from_dict(data)


def test_route_from_dict_refuses_unknown_numeric_features(trained):
    _, envelope = trained
    data = json.loads(envelope.model_dump_json())
    data["numeric"]["names"][0] = "sentiment"
    with pytest.raises(ValueError, match="unknown numeric features"):
        runtime.route_from_dict(data)


def test_request_text_takes_the_last_user_message():
    messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "ok"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "line one"},
                {"type": "image", "source": {}},
                {"type": "text", "text": "line two"},
            ],
        },
    ]
    assert runtime.request_text(messages) == "line one\nline two"
    assert runtime.request_text([{"role": "user", "content": "plain"}]) == "plain"
    assert runtime.request_text([]) == ""


def test_runtime_imports_only_the_standard_library():
    code = (
        "import sys, runpy; runpy.run_path(sys.argv[1]);"
        "banned = ('sklearn', 'numpy', 'scipy', 'pydantic', 'triage');"
        "bad = [m for m in banned if m in sys.modules];"
        "print(','.join(bad))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, runtime.__file__], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == ""


def test_runtime_file_can_be_copied_on_its_own():
    """Apps copy runtime.py as it is, so no import in it, lazy ones included, may need more."""
    needs = set()
    for node in ast.walk(ast.parse(Path(runtime.__file__).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, "a relative import breaks the copied file"
            needs.add(node.module)
        elif isinstance(node, ast.Import):
            needs.update(alias.name for alias in node.names)
    assert needs, "no imports found"
    assert {name.split(".")[0] for name in needs} <= sys.stdlib_module_names
