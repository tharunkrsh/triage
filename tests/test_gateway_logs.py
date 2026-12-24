"""Files a gateway writes for triage: real output from the author's LLM gateway.

`gateway_usage_log.jsonl` is the first ten lines of a real run on synthetic test traffic, copied
as they were written. If one of these tests fails, a reader changed in a way that breaks logs
people already have: fix the reader, not the fixture.
"""

from tests.conftest import FIXTURES
from triage.audit import run_audit
from triage.ingest import load
from triage.ingest.jsonl import iter_objects

USAGE_LOG = FIXTURES / "ingest" / "gateway_usage_log.jsonl"


def _lines() -> list[dict]:
    return [obj for _, obj in iter_objects(USAGE_LOG, lambda loc, message: None)]


def test_usage_log_ingests_with_no_issues():
    result = load(USAGE_LOG, strict=True)
    assert result.source_format == "jsonl"
    assert len(result.records) == 10 and not result.aggregated
    # Every line carries `metadata`; it must not be reported as an unrecognised field.
    assert all(line["metadata"] for line in _lines())
    assert result.issues == []


def test_usage_log_fields_survive():
    for record, line in zip(load(USAGE_LOG).records, _lines(), strict=True):
        assert record.request_id == line["request_id"]
        assert record.timestamp is not None and record.timestamp.tzinfo is not None
        assert record.model == line["model"]  # the model that answered, not metadata's
        assert record.max_tokens == line["max_tokens"]
        assert record.input_tokens == line["usage"]["input_tokens"]
        assert record.output_tokens == line["usage"]["output_tokens"]


def test_usage_log_groups_spend_by_customer_and_model(real_table):
    result = run_audit(load(USAGE_LOG).records, real_table)
    spend = result.concentration
    assert [row.key for row in spend.by_workspace] == ["support-desk"]
    assert {row.key for row in spend.by_model} == {line["model"] for line in _lines()}
