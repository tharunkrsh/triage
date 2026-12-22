"""The shipped example files stay valid: clean to ingest, so README demos show no warnings."""

from collections import Counter
from pathlib import Path

from triage.ingest import load
from triage.simulate.replay_load import load_replays

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_sample_replay_is_clean():
    result = load_replays(str(EXAMPLES / "sample-replay.jsonl"))
    assert result.issues == []
    assert Counter(t.feature for t in result.tasks) == {
        "support-triage": 10,
        "ticket-tagging": 10,
        "code-review": 10,
    }
    assert len({t.task_id for t in result.tasks}) == 30
    # Structured tasks carry a schema so the deterministic checks apply.
    assert all(t.expected_schema for t in result.tasks if t.feature != "code-review")


def test_sample_usage_is_clean():
    assert load(str(EXAMPLES / "sample-usage.jsonl")).issues == []


def test_demo_replay_is_clean_and_realistically_sized():
    result = load_replays(str(EXAMPLES / "demo-replay.jsonl"))
    assert result.issues == []
    assert Counter(t.feature for t in result.tasks) == {
        "support-triage": 60,
        "code-review": 60,
        "doc-summarise": 60,
        "sql-agent": 60,
    }
    # Every task logs what production spent on it, so the report can show savings.
    assert all(t.baseline_usage is not None for t in result.tasks)
    mean = sum(t.baseline_usage.input_tokens for t in result.tasks) / len(result.tasks)
    assert mean > 500


def test_demo_replay_is_reproducible(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "make_demo_replay", EXAMPLES.parent / "scripts" / "make_demo_replay.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUT", tmp_path / "demo.jsonl")
    module.main()
    shipped = (EXAMPLES / "demo-replay.jsonl").read_text(encoding="utf-8")
    assert (tmp_path / "demo.jsonl").read_text(encoding="utf-8") == shipped
