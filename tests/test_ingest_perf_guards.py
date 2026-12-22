"""Guards for replay-ingest performance: memoised schema checks, lazy jsonschema, no copies."""

import subprocess
import sys

import pytest

from triage.ingest.jsonl import map_line
from triage.models import UsageRecord
from triage.simulate.eval_det import (
    InvalidSchemaError,
    check_schema,
    clear_schema_caches,
    schema_cache_stats,
    validate_schema,
)


@pytest.fixture(autouse=True)
def _fresh_caches():
    clear_schema_caches()
    yield


def test_equal_schemas_in_any_key_order_are_meta_checked_once():
    a = {"type": "object", "required": ["x"], "properties": {"x": {"type": "string"}}}
    b = {"properties": {"x": {"type": "string"}}, "required": ["x"], "type": "object"}
    validate_schema(a)
    validate_schema(b)
    stats = schema_cache_stats()
    assert (stats["misses"], stats["hits"]) == (1, 1)


def test_invalid_schema_raises_the_same_error_every_time():
    messages = []
    for _ in range(3):
        with pytest.raises(InvalidSchemaError) as exc:
            validate_schema({"type": 12})
        messages.append(str(exc.value))
    assert len(set(messages)) == 1
    assert messages[0].startswith("invalid expected_schema: ")
    assert schema_cache_stats()["size"] == 0


def test_compiled_validator_is_reused_and_results_unchanged():
    schema = {"type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}
    assert check_schema({"n": 1}, schema).passed
    bad = check_schema({"n": "x"}, schema)
    assert not bad.passed and bad.detail and bad.detail.startswith("n: ")
    assert schema_cache_stats()["validator_hits"] == 1


def test_usage_ingest_does_not_import_jsonschema():
    code = "import sys, triage.ingest.jsonl; print('jsonschema' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


@pytest.mark.parametrize(
    "data",
    [
        {"model": "m", "input_tokens": 1, "speed": "fast"},  # nothing to rewrite
        {"model": "m", "input_tokens": 1, "speed": " FAST ", "inference_geo": None},
        {"model": "m", "input_tokens": 1, "cache_creation_input_tokens": 5},
    ],
)
def test_normalise_inputs_never_mutates_the_callers_dict(data):
    before = dict(data)
    UsageRecord.model_validate(data)
    assert data == before


def test_normalise_inputs_rewrites_and_passes_through():
    clean = {"model": "m", "input_tokens": 1}
    assert UsageRecord._normalise_inputs(clean) is clean
    rec = UsageRecord.model_validate(
        {"model": "m", "speed": " Fast ", "inference_geo": "", "cache_creation_input_tokens": 7}
    )
    assert (rec.speed, rec.inference_geo, rec.cache_creation_5m_input_tokens) == (
        "fast",
        "global",
        7,
    )


def test_map_line_does_not_mutate_its_input():
    obj = {"id": "r1", "system": "sys", "usage": {"input_tokens": 3}, "model": "m", "x": 1}
    before = {**obj, "usage": dict(obj["usage"])}
    row, unknown = map_line(obj)
    assert obj == before
    assert row["request_id"] == "r1" and row["input_tokens"] == 3
    assert "system_prompt_hash" in row and unknown == {"x"}
