"""`triage.simulate.run`: plan offline, then execute against the fake Batch API client.

No CliRunner and no monkeypatching: the client is an argument.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tests.simulate_fakes import (
    FakeAnthropic,
    errored,
    fixture_perfect_responder,
    is_judge_request,
    make_outcome,
    make_task,
)
from triage.pricing import PricingTable
from triage.simulate import result as sim_result
from triage.simulate import run
from triage.simulate.summarize import summarize_simulation

REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"
VALID_TASKS = 4  # replay.jsonl also holds invalid rows


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)


@pytest.fixture
def pricing():
    return PricingTable.load()


def _plan(pricing, *targets, judge_model=OPUS, sample=None, seed=0, path=REPLAY):
    return run.plan(
        str(path),
        list(targets or [SONNET]),
        judge_model=judge_model,
        sample=sample,
        seed=seed,
        pricing=pricing,
    )


def _replay_file(tmp_path, *task_ids):
    lines = [
        json.dumps(
            {
                "task_id": task_id,
                "baseline_model": SONNET,
                "messages": [{"role": "user", "content": f"Say {task_id}"}],
                "baseline_response": "ok",
            }
        )
        for task_id in task_ids
    ]
    path = tmp_path / "replay.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------- plan


def test_plan_resolves_models_and_prices_every_request(pricing):
    plan = _plan(pricing, "sonnet-5-5", HAIKU, judge_model="opus-5-5")

    assert plan.targets == [SONNET, HAIKU]
    assert plan.judge == OPUS
    assert plan.source == REPLAY.name
    assert len(plan.tasks) == plan.total_tasks == VALID_TASKS
    assert plan.issues  # the fixture's invalid rows
    lines = [(line.model, line.role, line.requests) for line in plan.cost.lines]
    assert lines == [
        (SONNET, "candidate", VALID_TASKS),
        (HAIKU, "candidate", VALID_TASKS),
        (OPUS, "judge", VALID_TASKS * 2),
    ]


def test_plan_without_a_judge_prices_candidates_only(pricing):
    plan = _plan(pricing, judge_model=None)

    assert plan.judge is None
    assert {line.role for line in plan.cost.lines} == {"candidate"}


def test_plan_sample_is_seeded_and_keeps_file_order(pricing):
    first = _plan(pricing, sample=2, seed=7)
    again = _plan(pricing, sample=2, seed=7)
    every = _plan(pricing)

    assert first.tasks == again.tasks
    assert len(first.tasks) == 2 and first.total_tasks == VALID_TASKS
    positions = [every.tasks.index(task) for task in first.tasks]
    assert positions == sorted(set(positions))
    assert first.cost.lines[0].requests == 2


def test_plan_seed_changes_the_subset(tmp_path, pricing):
    path = _replay_file(tmp_path, *(f"t{i}" for i in range(20)))

    subsets = {
        tuple(t.task_id for t in _plan(pricing, sample=6, seed=seed, path=path).tasks)
        for seed in range(5)
    }

    assert len(subsets) > 1


@pytest.mark.parametrize("sample", [VALID_TASKS, 50])
def test_plan_keeps_everything_unless_sample_is_smaller(pricing, sample):
    assert _plan(pricing, sample=sample).tasks == _plan(pricing).tasks


@pytest.mark.parametrize(("targets", "judge"), [(["claude-nope"], OPUS), ([SONNET], "claude-nope")])
def test_plan_rejects_unknown_models_before_reading_the_file(tmp_path, pricing, targets, judge):
    missing = tmp_path / "missing.jsonl"

    with pytest.raises(run.PlanError, match="claude-nope") as caught:
        _plan(pricing, *targets, judge_model=judge, path=missing)

    assert caught.value.issues == []


def test_plan_error_carries_the_warnings_that_explain_it(tmp_path, pricing):
    path = tmp_path / "replay.jsonl"
    path.write_text('{"not": "a task"}\n', encoding="utf-8")

    with pytest.raises(run.PlanError, match="no replayable tasks in replay.jsonl") as caught:
        _plan(pricing, path=path)

    assert caught.value.issues


def test_plan_rejects_duplicate_task_ids(tmp_path, pricing):
    path = _replay_file(tmp_path, "same", "same")

    with pytest.raises(run.PlanError, match="duplicate task_id"):
        _plan(pricing, path=path)


def test_plan_error_for_a_missing_file(tmp_path, pricing):
    with pytest.raises(run.PlanError):
        _plan(pricing, path=tmp_path / "missing.jsonl")


# --------------------------------------------------------------------------- execute


def test_execute_replays_judges_and_summarises(pricing):
    plan = _plan(pricing, SONNET, HAIKU)
    client = FakeAnthropic(fixture_perfect_responder)
    submitted = []

    sim = run.execute(plan, client, pricing, on_submit=lambda *a: submitted.append(a))

    assert [kind for kind, _ in submitted] == ["replay", "judge"]
    assert [batch_id for _, batch_id in submitted] == ["msgbatch_1", "msgbatch_2"]
    assert sim.judge_error is None
    assert len(sim.outcomes) == VALID_TASKS * 2
    assert all(o.judge is not None for o in sim.outcomes)
    result = sim.result
    assert [row.model for row in result.overall] == [SONNET, HAIKU]
    assert result.judge_model == OPUS
    assert result.source == REPLAY.name
    # Total spend includes the judge batch, not only the candidates.
    assert result.total_sim_cost > sum((s.sim_cost for s in result.overall), Decimal(0))


def test_execute_without_a_judge_submits_one_batch(pricing):
    client = FakeAnthropic(fixture_perfect_responder)

    sim = run.execute(_plan(pricing, judge_model=None), client, pricing)

    assert len(client.batches.create_calls) == 1
    assert not any(is_judge_request(r["params"]) for r in client.batches.requests)
    assert sim.result.judge_model is None


def test_execute_keeps_paid_replay_results_when_the_judge_fails(pricing):
    def judge_breaks(custom_id, params):
        if is_judge_request(params):
            raise RuntimeError("judge exploded")
        return fixture_perfect_responder(custom_id, params)

    sim = run.execute(_plan(pricing), FakeAnthropic(judge_breaks), pricing)

    assert sim.judge_error == "judge failed, reports have no verdicts: judge exploded"
    assert len(sim.outcomes) == VALID_TASKS
    assert all(o.status == "succeeded" and o.judge is None for o in sim.outcomes)
    assert sim.result.total_sim_cost == sum((s.sim_cost for s in sim.result.overall), Decimal(0))


def test_execute_raises_replay_error_when_the_replay_fails(pricing):
    client = FakeAnthropic()

    def refuse(**kwargs):
        raise RuntimeError("stop at submission")

    client.batches.create = refuse

    with pytest.raises(run.ReplayError, match="stop at submission"):
        run.execute(_plan(pricing), client, pricing)


def test_execute_records_errored_replays(pricing):
    sim = run.execute(_plan(pricing), FakeAnthropic(lambda *_: errored()), pricing)

    assert {o.status for o in sim.outcomes} == {"errored"}
    assert sim.judge_error is None


# --------------------------------------------------------------------------- baseline + gate


def test_logged_models_names_one_model_per_slice_and_resolves_aliases(pricing):
    tasks = [
        make_task("a", baseline_model="opus-5-5"),
        make_task("b", baseline_model="claude-opus-5-5"),
        make_task("c", baseline_model="claude-haiku-5-5", prompt_version="v2"),
        make_task("d", baseline_model="some-unpriced-model", feature=None),
    ]

    assert sim_result.logged_models(tasks, pricing) == {
        ("summarise", "v1"): "claude-opus-5-5",
        ("summarise", "v2"): "claude-haiku-5-5",
        (None, "v1"): "some-unpriced-model",
    }


@pytest.mark.parametrize("other", ["claude-haiku-5-5", "some-unpriced-model"])
def test_logged_models_reports_a_slice_with_several_models_as_mixed(pricing, other):
    tasks = [make_task("a"), make_task("b", baseline_model=other)]

    assert sim_result.logged_models(tasks, pricing) == {("summarise", "v1"): "mixed"}


def test_below_pass_rate_compares_the_measured_rate_strictly():
    result = summarize_simulation(
        [
            make_outcome("t1", SONNET, det=True),
            make_outcome("t1", HAIKU, det=False),
        ],
        targets=[SONNET, HAIKU],
    )
    sonnet, haiku = result.overall

    assert run.below_pass_rate(result, 0.0, min_requests=1) == []
    assert run.below_pass_rate(result, 0.5, min_requests=1) == [haiku]
    assert run.below_pass_rate(result, 1.0, min_requests=1) == [haiku]  # Sonnet's 100% meets it


def test_too_few_graded_requests_are_neither_below_nor_passing():
    outcomes = [make_outcome(f"t{i}", SONNET, det=True) for i in range(19)]
    outcomes += [make_outcome(f"t{i}", HAIKU, det=i < 10) for i in range(20)]
    result = summarize_simulation(outcomes, targets=[SONNET, HAIKU])
    sonnet, haiku = result.overall

    # Sonnet: 19 of 19 passed, one short of the default minimum of 20.
    assert run.too_few_tested(result) == [sonnet]
    assert run.below_pass_rate(result, 0.9) == [haiku]  # 10 of 20: enough to fail
    # Exactly at the minimum counts: 19 graded with a minimum of 19 can pass.
    assert run.too_few_tested(result, 19) == []
    assert run.below_pass_rate(result, 0.9, 19) == [haiku]


def test_baseline_cost_is_the_mean_logged_cost_per_slice(pricing):
    plan = _plan(pricing, judge_model=None)

    sim = run.execute(plan, FakeAnthropic(fixture_perfect_responder), pricing)

    with_usage = [t for t in plan.tasks if t.baseline_usage is not None]
    assert with_usage, "the fixture logs usage for its tasks"
    for row in sim.result.summaries:
        slice_tasks = [
            t
            for t in with_usage
            if (t.feature, t.prompt_version) == (row.feature, row.prompt_version)
        ]
        if not slice_tasks:
            assert row.baseline_cost_per_task is None
            continue
        costs = [pricing.cost(t.baseline_usage).total for t in slice_tasks]
        assert row.baseline_cost_per_task == pytest.approx(sum(costs) / len(costs))
    assert sim.result.overall[0].baseline_cost_per_task is not None


@pytest.mark.parametrize(
    ("targets", "expected"),
    [([HAIKU], SONNET), ([SONNET], OPUS), ([SONNET, HAIKU], OPUS)],
)
def test_auto_grader_skips_tested_models(pricing, targets, expected):
    assert _plan(pricing, *targets, judge_model=run.AUTO_JUDGE).judge == expected


def test_explicit_grader_that_is_tested_is_refused(pricing):
    with pytest.raises(run.PlanError, match="would grade its own answers"):
        _plan(pricing, SONNET, judge_model="sonnet-5-5")


def test_summarise_run_rebuilds_the_executed_result_without_a_client(pricing):
    plan = _plan(pricing, SONNET, HAIKU)
    sim = run.execute(plan, FakeAnthropic(fixture_perfect_responder), pricing)
    judge_cost = sim.result.total_sim_cost - sum(
        (s.sim_cost for s in sim.result.overall), Decimal(0)
    )

    rebuilt = sim_result.summarise_run(
        plan.tasks,
        sim.outcomes,
        targets=plan.targets,
        judge=plan.judge,
        pricing=pricing,
        judge_cost=judge_cost,
        realtime=plan.realtime,
        source=plan.source,
    )

    assert rebuilt == sim.result
    assert rebuilt.insights
