"""Realtime replay (`--realtime`): Messages API transport, standard pricing, ETA and CLI prompts."""

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from tests.simulate_fakes import (
    FakeAnthropic,
    default_responder,
    errored,
    fixture_perfect_responder,
    forbid_client,
    install_client,
    is_judge_request,
    make_task,
    make_usage,
)
from triage.cli import app
from triage.pricing import PricingTable
from triage.simulate import run
from triage.simulate.batch import run_replay
from triage.simulate.estimate import estimate_cost
from triage.simulate.eval_judge import run_judge
from triage.simulate.realtime import CONCURRENCY, RealtimeError, send_realtime
from triage.simulate.timing import describe_eta, realtime_seconds

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
REPLAY = Path(__file__).parent / "fixtures" / "simulate" / "replay.jsonl"
runner = CliRunner()


@pytest.fixture
def pricing() -> PricingTable:
    return PricingTable.load()


def _tasks(n: int = 3):
    return [make_task(f"t{i}", baseline_usage=make_usage()) for i in range(n)]


# --------------------------------------------------------------------------- transport


def test_realtime_replay_uses_messages_create_and_never_a_batch(pricing):
    client = FakeAnthropic(realtime=True)

    outcomes = run_replay(client, _tasks(), [HAIKU], pricing, realtime=True)

    assert len(client.messages.create_calls) == 3
    assert client.batches.create_calls == []
    assert [o.status for o in outcomes] == ["succeeded"] * 3


def test_realtime_outcomes_are_priced_at_standard_rates(pricing):
    client = FakeAnthropic(realtime=True)

    (outcome,) = run_replay(client, _tasks(1), [HAIKU], pricing, realtime=True)

    assert outcome.usage is not None and outcome.usage.is_batch is False
    assert outcome.sim_cost == outcome.projected_cost > 0


def test_a_request_that_still_fails_after_retries_is_errored_not_fatal(pricing):
    def flaky(custom_id, params):
        return errored() if custom_id == "rt2" else default_responder(custom_id, params)

    client = FakeAnthropic(flaky, realtime=True)
    outcomes = run_replay(client, _tasks(), [HAIKU], pricing, realtime=True)

    assert sorted(o.status for o in outcomes) == ["errored", "succeeded", "succeeded"]


def test_every_request_failing_ends_the_run(pricing):
    client = FakeAnthropic(lambda custom_id, params: errored(), realtime=True)

    with pytest.raises(RealtimeError, match="every request failed"):
        run_replay(client, _tasks(), [HAIKU], pricing, realtime=True)


def test_at_most_concurrency_requests_are_in_flight():
    in_flight, peak, lock = 0, 0, threading.Lock()

    class Slow:
        class messages:  # noqa: N801 - mimics the SDK attribute
            @staticmethod
            def create(**params):
                nonlocal in_flight, peak
                with lock:
                    in_flight += 1
                    peak = max(peak, in_flight)
                time.sleep(0.01)
                with lock:
                    in_flight -= 1
                return object()

    class Request:
        def __init__(self, i):
            self.custom_id, self.params = f"r{i}", {}

    results = send_realtime(Slow(), [Request(i) for i in range(40)])

    assert len(results) == 40 and peak <= CONCURRENCY


def test_the_judge_runs_in_realtime_too(pricing):
    client = FakeAnthropic(realtime=True)
    tasks = _tasks(2)
    outcomes = run_replay(client, tasks, [HAIKU], pricing, realtime=True)

    judged = run_judge(client, tasks, outcomes, SONNET, pricing, realtime=True)

    assert client.batches.create_calls == []
    assert sum(is_judge_request(c) for c in client.messages.create_calls) == 2
    assert all(o.judge is not None for o in judged.outcomes)


# --------------------------------------------------------------------------- price and time


def test_realtime_estimate_costs_about_twice_the_batch_estimate(pricing):
    tasks = _tasks()
    batch = estimate_cost(tasks, [HAIKU], pricing, judge_model=SONNET)
    realtime = estimate_cost(tasks, [HAIKU], pricing, judge_model=SONNET, realtime=True)

    assert realtime.realtime and not batch.realtime
    assert realtime.expected_usd == batch.expected_usd * 2


def test_realtime_eta_is_a_range_that_grows_with_the_work(pricing):
    small = estimate_cost(_tasks(2), [HAIKU], pricing, realtime=True)
    big = estimate_cost(_tasks(80), [HAIKU], pricing, realtime=True)

    low, high = realtime_seconds(small)
    assert 0 < low < high
    assert realtime_seconds(big)[1] > high
    assert "realtime" in describe_eta(small, realtime=True)


def test_batch_eta_mentions_both_jobs_and_the_24_hour_limit(pricing):
    judged = estimate_cost(_tasks(), [HAIKU], pricing, judge_model=SONNET)
    unjudged = estimate_cost(_tasks(), [HAIKU], pricing)

    assert "two Batch API jobs" in describe_eta(judged, realtime=False)
    assert "24 hours" in describe_eta(unjudged, realtime=False)
    assert "--realtime" in describe_eta(unjudged, realtime=False)


def test_plan_keeps_the_batch_price_for_comparison(pricing):
    sim_plan = run.plan(
        str(REPLAY), [HAIKU], judge_model=None, sample=None, seed=0, pricing=pricing,
        realtime=True,
    )  # fmt: skip

    assert sim_plan.realtime and sim_plan.batch_cost is not None
    assert sim_plan.cost.expected_usd == sim_plan.batch_cost.expected_usd * 2


# --------------------------------------------------------------------------- CLI


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)


def test_realtime_dry_run_shows_price_warning_and_time_without_a_client(monkeypatch):
    attempts = forbid_client(monkeypatch)

    result = runner.invoke(app, ["simulate", str(REPLAY), "-t", HAIKU, "--realtime", "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "Estimated realtime spend" in result.output
    assert "about 2x the Batch API" in result.output
    assert "Expected time" in result.output and "Dry run" in result.output
    assert attempts == []


def test_realtime_asks_twice_and_a_no_on_the_second_spends_nothing(monkeypatch):
    attempts = forbid_client(monkeypatch)
    # CliRunner swaps sys.stdin for its own stream, so fake a terminal where the CLI looks.
    terminal = SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("triage.cli.simulate.sys", terminal)

    result = runner.invoke(
        app, ["simulate", str(REPLAY), "-t", HAIKU, "--realtime"], input="y\nn\n"
    )

    assert result.exit_code != 0
    assert "Run in realtime anyway?" in result.output
    assert attempts == []


def test_realtime_run_end_to_end_writes_reports_with_realtime_wording(monkeypatch, tmp_path):
    client = FakeAnthropic(fixture_perfect_responder, realtime=True)
    install_client(monkeypatch, client)

    result = runner.invoke(
        app, ["simulate", str(REPLAY), "-t", HAIKU, "--realtime", "-y", "-o", str(tmp_path)]
    )

    assert result.exit_code == 0, result.output
    assert "Sending replay requests over the Messages API" in result.output
    assert "Realtime (standard price) spend" in result.output
    assert client.batches.create_calls == []
    report = (tmp_path / "triage-simulate.md").read_text(encoding="utf-8")
    assert "in realtime on the Messages API (standard price)" in report
