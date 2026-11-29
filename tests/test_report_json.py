"""Versioned JSON envelopes for audit and simulate results (`triage.report.json_out`)."""

import json
from datetime import datetime

import pytest

from tests.conftest import AUDIT_FIXTURES
from tests.simulate_fakes import make_outcome
from triage import __version__
from triage.audit import AuditResult, run_audit
from triage.ingest import load
from triage.report.json_out import (
    AUDIT_JSON,
    SCHEMA_VERSION,
    SIMULATE_JSON,
    AuditEnvelope,
    SimulateEnvelope,
    load_audit,
    load_simulation,
    write_audit_json,
    write_simulation_json,
)
from triage.simulate.models import SimulationResult
from triage.simulate.summarize import summarize_simulation

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"


@pytest.fixture
def audit_result(m3_table) -> AuditResult:
    return run_audit(load(str(AUDIT_FIXTURES / "bleed.jsonl")).records, m3_table)


@pytest.fixture
def sim_result() -> SimulationResult:
    outcomes = [
        make_outcome("t1", SONNET, det=True, judge=True, projected="0.000123", sim="0.0000615"),
        make_outcome("t2", SONNET, det=False, projected="0.0004"),
        make_outcome("t1", HAIKU, judge=True, projected="0.00002"),
        make_outcome("t2", HAIKU, status="errored"),
    ]
    return summarize_simulation(
        outcomes, targets=[SONNET, HAIKU], judge_model=SONNET, source="replay.jsonl"
    )


def _raw(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- audit


def test_audit_round_trip(audit_result, tmp_path):
    path = write_audit_json(audit_result, "bleed.jsonl", tmp_path)

    assert path == tmp_path / AUDIT_JSON
    assert audit_result.haiku_cliff  # the fixture exercises nested models and datetimes
    assert load_audit(path) == audit_result


def test_audit_envelope_fields_and_money_as_strings(audit_result, tmp_path):
    raw = _raw(write_audit_json(audit_result, "bleed.jsonl", tmp_path))

    assert raw["schema_version"] == SCHEMA_VERSION == 1
    assert raw["kind"] == "audit"
    assert raw["triage_version"] == __version__
    assert raw["source"] == "bleed.jsonl"
    assert datetime.fromisoformat(raw["generated_at"]).tzinfo is not None
    assert isinstance(raw["result"]["total_spend"], str)
    assert isinstance(raw["result"]["uncached_repeats"][0]["estimated_savings"], str)
    assert set(raw) == set(AuditEnvelope.model_fields)


def test_load_audit_accepts_a_directory(audit_result, tmp_path):
    write_audit_json(audit_result, "bleed.jsonl", tmp_path)

    assert load_audit(tmp_path) == audit_result


# --------------------------------------------------------------------------- simulate


def test_simulation_round_trip(sim_result, tmp_path):
    path = write_simulation_json(sim_result, "replay.jsonl", tmp_path)

    assert path == tmp_path / SIMULATE_JSON
    assert load_simulation(path) == sim_result


def test_simulation_envelope_fields_and_money_as_strings(sim_result, tmp_path):
    raw = _raw(write_simulation_json(sim_result, "replay.jsonl", tmp_path))

    assert raw["schema_version"] == 1
    assert raw["kind"] == "simulate"
    assert datetime.fromisoformat(raw["generated_at"]).tzinfo is not None
    assert isinstance(raw["result"]["total_sim_cost"], str)
    assert isinstance(raw["result"]["overall"][0]["projected_cost_per_task"], str)
    assert set(raw) == set(SimulateEnvelope.model_fields)


def test_load_simulation_accepts_a_directory(sim_result, tmp_path):
    write_simulation_json(sim_result, "replay.jsonl", tmp_path)

    assert load_simulation(tmp_path) == sim_result


def test_load_simulation_rejects_an_audit_file(audit_result, tmp_path):
    path = write_audit_json(audit_result, "bleed.jsonl", tmp_path)

    with pytest.raises(ValueError, match="expected kind 'simulate'"):
        load_simulation(path)


def test_load_simulation_rejects_a_newer_schema_version(sim_result, tmp_path):
    path = write_simulation_json(sim_result, "replay.jsonl", tmp_path)
    raw = _raw(path)
    raw["schema_version"] = 2
    path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="schema_version"):
        load_simulation(path)


def test_load_simulation_rejects_a_missing_file(tmp_path):
    with pytest.raises(ValueError, match="no triage simulate JSON"):
        load_simulation(tmp_path)


def test_load_audit_rejects_invalid_json(tmp_path):
    path = tmp_path / AUDIT_JSON
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError, match="not a valid triage envelope"):
        load_audit(path)


def test_envelopes_are_frozen_and_forbid_extra_fields(sim_result):
    envelope = SimulateEnvelope(source="x", result=sim_result)

    with pytest.raises(ValueError):
        SimulateEnvelope(source="x", result=sim_result, extra_field=1)
    with pytest.raises(ValueError):
        envelope.source = "y"
    with pytest.raises(ValueError):
        SimulateEnvelope(source="x", result=sim_result, generated_at=datetime(2026, 1, 1))
