"""`--noise-floor` in the simulate workflow: pricing, requests, judging and summaries.

Offline: the fake Batch API client is an argument; no key, no network.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tests.simulate_fakes import (
    FakeAnthropic,
    default_responder,
    fixture_perfect_responder,
    is_judge_request,
    make_task,
    succeeded,
    text_block,
    verdict_json,
)
from triage.pricing import PricingTable
from triage.simulate import run
from triage.simulate.batch import build_noise_floor_requests, run_replay
from triage.simulate.estimate import estimate_cost
from triage.simulate.eval_judge import build_judge_request
from triage.simulate.result import summarise_run
from triage.simulate.timing import realtime_seconds

REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"
# replay.jsonl's valid tasks: summarise + weather on Opus 5.5, extract on Sonnet 4.6,
# longdoc on Haiku 5.5.
BASELINES = {"t-text": OPUS, "t-json": "claude-sonnet-4-6", "msg_tool": OPUS, "t-long": HAIKU}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def pricing():
    return PricingTable.load()


def _plan(pricing, *targets, judge_model=run.AUTO_JUDGE, noise_floor=True, realtime=False):
    return run.plan(
        str(REPLAY),
        list(targets or [HAIKU]),
        judge_model=judge_model,
        sample=None,
        seed=0,
        pricing=pricing,
        realtime=realtime,
        noise_floor=noise_floor,
    )


# --------------------------------------------------------------------------- estimate


def test_estimate_adds_a_labelled_line_per_original_model(pricing):
    with_floor = _plan(pricing, SONNET)
    without = _plan(pricing, SONNET, noise_floor=False)

    lines = {(line.role, line.model): line for line in with_floor.cost.lines}
    floors = {m: line.requests for (role, m), line in lines.items() if role == "noise floor"}
    assert floors == {OPUS: 2, "claude-sonnet-4-6": 1, HAIKU: 1}
    judge = with_floor.judge
    assert lines[("noise floor judge", judge)].requests == len(BASELINES)
    assert lines[("judge", judge)].requests == len(BASELINES)  # candidates' grading unchanged
    extra = with_floor.cost.expected_usd - without.cost.expected_usd
    assert extra == with_floor.cost.noise_floor_usd > 0
    assert without.cost.noise_floor_usd == 0


def test_noise_floor_replays_are_priced_like_the_same_model_as_a_candidate(pricing):
    tasks = [make_task("a"), make_task("b")]  # both logged on Opus 5.5

    floor = estimate_cost(tasks, [HAIKU], pricing, noise_floor=True)
    as_target = estimate_cost(tasks, [OPUS], pricing)

    (line,) = [line for line in floor.lines if line.role == "noise floor"]
    assert line.model == OPUS
    assert line.expected_usd == as_target.lines[0].expected_usd
    assert line.upper_bound_usd == as_target.lines[0].upper_bound_usd


def test_realtime_plan_prices_the_noise_floor_both_ways(pricing):
    planned = _plan(pricing, realtime=True)

    assert planned.cost.realtime and planned.cost.noise_floor_usd > 0
    assert planned.batch_cost is not None
    assert planned.batch_cost.noise_floor_usd < planned.cost.noise_floor_usd


def test_timing_counts_the_noise_floor(pricing):
    with_floor = _plan(pricing, realtime=True)
    without = _plan(pricing, realtime=True, noise_floor=False)

    assert realtime_seconds(with_floor.cost)[1] > realtime_seconds(without.cost)[1]


def test_unpriced_original_model_is_refused_before_any_client(pricing, tmp_path):
    path = tmp_path / "replay.jsonl"
    row = {
        "task_id": "x",
        "baseline_model": "my-custom-model",
        "messages": [{"role": "user", "content": "hi"}],
        "baseline_response": "ok",
    }
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")

    with pytest.raises(run.PlanError, match="noise-floor.*my-custom-model"):
        run.plan(
            str(path),
            [HAIKU],
            judge_model=None,
            sample=None,
            seed=0,
            pricing=pricing,
            noise_floor=True,
        )


# --------------------------------------------------------------------------- judge choice


@pytest.mark.parametrize("noise_floor", [False, True])
def test_the_noise_floor_never_changes_the_judge(pricing, noise_floor):
    # Sonnet 5.5 is tested, so the grader is Opus 5.5: the original model of two features.
    assert _plan(pricing, SONNET, noise_floor=noise_floor).judge == OPUS
    assert _plan(pricing, HAIKU, noise_floor=noise_floor).judge == SONNET


def test_a_tested_grader_is_still_refused_with_the_noise_floor(pricing):
    with pytest.raises(run.PlanError, match="grade its own answers"):
        _plan(pricing, HAIKU, judge_model=HAIKU)


# --------------------------------------------------------------------------- requests


def test_each_task_is_replayed_on_its_own_original_model(pricing):
    tasks = _plan(pricing).tasks

    requests = build_noise_floor_requests(tasks, pricing)

    assert {r.task_id: r.model for r in requests} == BASELINES
    assert all(r.noise_floor and r.params["model"] == r.model for r in requests)
    assert len({r.custom_id for r in requests}) == len(requests)


def test_replay_marks_noise_floor_outcomes_and_keeps_candidates_first(pricing):
    tasks = _plan(pricing).tasks
    client = FakeAnthropic(fixture_perfect_responder)

    outcomes = run_replay(client, tasks, [HAIKU], pricing, sleep=lambda _: None, noise_floor=True)

    assert len(client.batches.create_calls) == 1  # one job for candidates and noise floor
    candidates, floor = outcomes[: len(tasks)], outcomes[len(tasks) :]
    assert all(not o.noise_floor and o.model == HAIKU for o in candidates)
    assert all(o.noise_floor for o in floor)
    assert {o.task_id: o.model for o in floor} == BASELINES
    ids = [r["custom_id"] for r in client.batches.requests]
    assert len(set(ids)) == len(ids)  # t-long's Haiku candidate and its noise floor differ


def test_judge_ids_differ_when_the_original_is_also_a_target(pricing):
    task = make_task("t", baseline_model=HAIKU)
    client = FakeAnthropic()
    outcomes = run_replay(client, [task], [HAIKU], pricing, noise_floor=True)

    ids = {build_judge_request(task, o, SONNET, pricing).custom_id for o in outcomes}

    assert len(ids) == 2


# --------------------------------------------------------------------------- execute


def _opus_inconsistent(custom_id, params):
    """The judge fails exactly one answer: Opus's own replay of t-text (the noise floor)."""
    if is_judge_request(params):
        if "opus again" in json.dumps(params["messages"]):
            return succeeded(params["model"], text_block(verdict_json(False, 2, "drifted")))
        return default_responder(custom_id, params)
    if params["model"] == OPUS and not params.get("tools"):
        return succeeded(OPUS, text_block("opus again: a different summary"))
    return fixture_perfect_responder(custom_id, params)


def test_execute_summarises_the_noise_floor_apart_from_the_candidates(pricing):
    with_floor = _plan(pricing, HAIKU)
    without = _plan(pricing, HAIKU, noise_floor=False)

    floor_run = run.execute(with_floor, FakeAnthropic(_opus_inconsistent), pricing)
    plain_run = run.execute(without, FakeAnthropic(_opus_inconsistent), pricing)

    result, plain = floor_run.result, plain_run.result
    assert result.summaries == plain.summaries  # candidate rows are untouched
    assert result.overall == plain.overall
    assert result.insights == plain.insights
    assert result.targets == [HAIKU]
    floors = {(r.feature, r.prompt_version): r for r in result.noise_floor}
    assert set(floors) == {
        ("summarise", "v1"),
        ("extract", "v2"),
        ("weather", None),
        ("longdoc", "v1"),
    }
    summarise = floors[("summarise", "v1")]
    assert summarise.model == summarise.logged_model == OPUS
    assert (summarise.passes, summarise.n) == (0, 1)
    assert all(not r.on_frontier for r in result.noise_floor)
    assert result.total_sim_cost > plain.total_sim_cost
    assert plain.noise_floor == []


def test_a_slice_on_several_models_pools_its_noise_floor(pricing):
    tasks = [make_task("a"), make_task("b", baseline_model=SONNET)]  # one slice, two models
    client = FakeAnthropic()
    outcomes = run_replay(client, tasks, [HAIKU], pricing, noise_floor=True)

    result = summarise_run(tasks, outcomes, targets=[HAIKU], judge=None, pricing=pricing)

    (floor,) = result.noise_floor
    assert floor.model == "mixed"
    assert floor.sim_cost == sum((o.sim_cost for o in outcomes if o.noise_floor), Decimal(0))
