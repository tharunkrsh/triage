"""The shipped example files stay valid: clean to ingest, so README demos show no warnings."""

from collections import Counter
from pathlib import Path

from triage.ingest import load
from triage.ingest.replay import load_replays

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
