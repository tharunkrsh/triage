"""The per-request outcomes file (`triage.report.outcomes_out`): writing, loading, bad input."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from tests.simulate_fakes import make_outcome, make_usage
from triage import __version__
from triage.report.outcomes_out import (
    OUTCOMES_JSONL,
    OUTCOMES_SCHEMA_VERSION,
    ReportSettings,
    load_outcomes,
    load_outcomes_file,
    write_outcomes,
)
from triage.simulate.models import JudgeVerdict, ResponseContent, ToolCall
from triage.simulate.volume import UsageVolume

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"


@pytest.fixture
def outcomes():
    return [
        make_outcome(
            "t1",
            SONNET,
            det=True,
            judge=True,
            projected="0.000123",
            sim="0.0000615",
            usage=make_usage(SONNET, is_batch=True),
            text="Revenue rose 12% — this quarter. ✓",
        ),
        make_outcome("t2", SONNET, det=False, projected="0.0004"),
        make_outcome(
            "t1",
            HAIKU,
            judge=False,
            response=ResponseContent(
                text="",
                tool_calls=[ToolCall(name="get_weather", input={"city": "Paris"})],
                stop_reason="tool_use",
            ),
        ),
        make_outcome("t2", HAIKU, status="errored", det=None),
        make_outcome("t3", HAIKU, feature=None, prompt_version=None),  # ungraded
    ]


def _lines(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_round_trip_gives_identical_outcomes(outcomes, tmp_path):
    path = write_outcomes(outcomes, tmp_path, judge_model=OPUS, source="replay.jsonl")

    assert path == tmp_path / OUTCOMES_JSONL
    assert load_outcomes(path) == outcomes
    assert load_outcomes(tmp_path) == outcomes  # a directory works too


def test_header_carries_versions_judge_and_count(outcomes, tmp_path):
    when = datetime(2026, 12, 17, 9, 30, tzinfo=UTC)
    path = write_outcomes(
        outcomes, tmp_path, judge_model=OPUS, source="replay.jsonl", generated_at=when
    )

    saved = load_outcomes_file(path)
    header = _lines(path)[0]
    assert header["schema_version"] == OUTCOMES_SCHEMA_VERSION == 1
    assert header["kind"] == "simulate-outcomes"
    assert header["triage_version"] == __version__
    assert header["judge_model"] == OPUS
    assert header["outcomes"] == len(outcomes)
    assert saved.header.generated_at == when
    assert saved.header.source == "replay.jsonl"


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085", "\r", "\x0b\x0c\x1c"])
def test_unicode_line_separators_in_answers_round_trip(tmp_path, separator):
    """JSON leaves U+2028, U+2029 and U+0085 raw inside strings; they are not line breaks."""
    outcomes = [
        make_outcome("t1", HAIKU, judge=False, text=f"first{separator}second"),
        make_outcome("t2", HAIKU, det=True, text="plain"),
    ]
    outcomes[0] = outcomes[0].model_copy(
        update={"judge": JudgeVerdict(passed=False, score=2, rationale=f"a{separator}b")}
    )

    path = write_outcomes(outcomes, tmp_path, judge_model=OPUS)

    assert load_outcomes(path) == outcomes


def test_header_keeps_the_report_settings(outcomes, tmp_path):
    usage = UsageVolume(spend={"summarise": {SONNET: Decimal("12.5")}})
    settings = ReportSettings(
        min_pass_rate=0.04, volumes={"summarise": 40_000}, usage=usage, replay="/x/replay.jsonl"
    )

    path = write_outcomes(outcomes, tmp_path, judge_model=OPUS, settings=settings)

    assert load_outcomes_file(path).header.settings == settings
    assert load_outcomes_file(write_outcomes([], tmp_path, judge_model=None)).header.settings == (
        ReportSettings()
    )


def test_each_line_is_flat_readable_json(outcomes, tmp_path):
    rows = _lines(write_outcomes(outcomes, tmp_path, judge_model=None))[1:]

    assert [row["passed"] for row in rows] == [o.passed for o in outcomes]
    assert [row["passed"] for row in rows] == [True, False, False, None, None]
    first = rows[0]
    assert first["schema_version"] == 1
    assert first["response"]["text"] == "Revenue rose 12% — this quarter. ✓"
    assert first["judge"] == {"passed": True, "score": 5, "rationale": "because"}
    assert first["det"]["checks"][0]["name"] == "json_parse"
    assert first["usage"]["model"] == SONNET
    assert first["sim_cost"] == "0.0000615"  # money stays exact, as a string
    assert Decimal(first["projected_cost"]) == Decimal("0.000123")


def test_an_empty_run_round_trips(tmp_path):
    assert load_outcomes(write_outcomes([], tmp_path, judge_model=None)) == []


# --------------------------------------------------------------------------- bad input


def _write(tmp_path, *lines: str):
    path = tmp_path / OUTCOMES_JSONL
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _header(**overrides) -> str:
    fields = {"schema_version": 1, "kind": "simulate-outcomes", "judge_model": None}
    fields.update(overrides)
    fields.setdefault("outcomes", 0)
    return json.dumps(fields)


def test_missing_file_is_a_clean_error(tmp_path):
    with pytest.raises(ValueError, match="no triage outcomes file"):
        load_outcomes(tmp_path)


def test_empty_file_is_a_clean_error(tmp_path):
    with pytest.raises(ValueError, match="empty outcomes file"):
        load_outcomes(_write(tmp_path, ""))


def test_newer_schema_version_is_refused(tmp_path):
    with pytest.raises(ValueError, match="unsupported schema_version"):
        load_outcomes(_write(tmp_path, _header(schema_version=2)))


def test_another_json_file_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not a triage outcomes file"):
        load_outcomes(_write(tmp_path, _header(kind="simulate")))


def test_broken_line_names_the_line(outcomes, tmp_path):
    path = write_outcomes(outcomes, tmp_path, judge_model=None)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[2] = lines[2][:20]
    path.write_text("\n".join(lines), encoding="utf-8")

    with pytest.raises(ValueError, match=r":3: invalid outcome line"):
        load_outcomes(path)


def test_truncated_file_is_detected(outcomes, tmp_path):
    path = write_outcomes(outcomes, tmp_path, judge_model=None)
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:-1]), encoding="utf-8")

    with pytest.raises(ValueError, match="cut off"):
        load_outcomes(path)


def test_passed_that_disagrees_with_the_grades_is_refused(outcomes, tmp_path):
    path = write_outcomes(outcomes[:1], tmp_path, judge_model=None)
    header, row = _lines(path)
    row["passed"] = False
    _write(tmp_path, json.dumps(header), json.dumps(row))

    with pytest.raises(ValueError, match="'passed' disagrees"):
        load_outcomes(path)


def test_duplicate_pairs_are_refused(outcomes, tmp_path):
    path = write_outcomes([outcomes[0], outcomes[0]], tmp_path, judge_model=None)

    with pytest.raises(ValueError, match="appears twice"):
        load_outcomes(path)


def test_float_money_is_refused(outcomes, tmp_path):
    path = write_outcomes(outcomes[:1], tmp_path, judge_model=None)
    header, row = _lines(path)
    row["sim_cost"] = 0.1
    _write(tmp_path, json.dumps(header), json.dumps(row))

    with pytest.raises(ValueError, match="sim_cost"):
        load_outcomes(path)


def test_judge_verdict_bounds_still_apply(outcomes, tmp_path):
    path = write_outcomes(outcomes[:1], tmp_path, judge_model=None)
    header, row = _lines(path)
    row["judge"] = JudgeVerdict(passed=True, score=5, rationale="x").model_dump() | {"score": 9}
    _write(tmp_path, json.dumps(header), json.dumps(row))

    with pytest.raises(ValueError, match="judge.score"):
        load_outcomes(path)
