"""Per-feature insights from a replay (`simulate/insights.py`) and their report section."""

import pytest

from tests.simulate_fakes import make_outcome, make_task
from triage.models import UsageRecord
from triage.pricing import PricingTable
from triage.report import simulate as sim_report
from triage.simulate.insights import feature_insights
from triage.simulate.models import ResponseContent
from triage.simulate.summarize import summarize_simulation

HAIKU, OPUS = "claude-haiku-5-5", "claude-opus-5-5"


def task(task_id, *, inp=1000, out=100, max_tokens=1024, system="x" * 400, refusal=False):
    return make_task(
        task_id,
        system=system,
        max_tokens=max_tokens,
        baseline_model=OPUS,
        baseline_response=ResponseContent(
            text="answer", stop_reason="refusal" if refusal else "end_turn"
        ),
        baseline_usage=UsageRecord(model=OPUS, input_tokens=inp, output_tokens=out),
    )


def outcome(task_id, *, out=150, refusal=False, status="succeeded"):
    o = make_outcome(task_id, HAIKU, det=True, status=status)
    if status != "succeeded":
        return o
    return o.model_copy(
        update={
            "usage": UsageRecord(model=HAIKU, input_tokens=1000, output_tokens=out),
            "response": ResponseContent(text="a", stop_reason="refusal" if refusal else "end_turn"),
        }
    )


@pytest.fixture
def pricing():
    return PricingTable.load()


def test_sizes_refusals_and_headroom_per_feature(pricing):
    tasks = [task("t1", inp=1000, out=100), task("t2", inp=3000, out=300, refusal=True)]
    outcomes = [outcome("t1", out=150), outcome("t2", out=450, refusal=True)]

    (f,) = feature_insights(tasks, outcomes, pricing)

    assert (f.feature, f.prompt_version, f.requests) == ("summarise", "v1", 2)
    assert f.avg_input_tokens == 2000 and f.avg_output_tokens == 200
    assert f.system_prompt_tokens == 100  # 400 characters at 4 per token
    assert f.baseline_refusals == 1
    (m,) = f.models
    assert (m.model, m.answers, m.avg_output_tokens, m.refusals) == (HAIKU, 2, 300, 1)
    # Longest answer from any model is 450; twice that (pricing.yaml headroom) beats 1,024.
    assert f.largest_output_tokens == 450
    assert f.suggested_max_tokens == 900


def test_no_suggestion_when_the_limit_is_already_tight(pricing):
    (f,) = feature_insights([task("t1", out=600, max_tokens=1024)], [], pricing)

    assert f.suggested_max_tokens is None  # 2 x 600 would raise the limit


def test_priciest_requests_are_ranked_and_capped_at_five(pricing):
    tasks = [task(f"t{i}", inp=1000 * (i + 1)) for i in range(7)]

    (f,) = feature_insights(tasks, [], pricing)

    assert [c.task_id for c in f.priciest] == ["t6", "t5", "t4", "t3", "t2"]
    assert f.priciest[0].cost > f.priciest[-1].cost
    assert f.priciest[0].input_tokens == 7000


def test_errored_replays_do_not_count_as_answers(pricing):
    (f,) = feature_insights([task("t1")], [outcome("t1", status="errored")], pricing)

    assert f.models[0].answers == 0 and f.models[0].avg_output_tokens is None


def test_no_tasks_no_insights(pricing):
    assert feature_insights([], [], pricing) == []


def test_report_shows_the_insights_section(pricing):
    tasks = [task("t1"), task("t2", inp=5000)]
    outcomes = [outcome("t1"), outcome("t2")]
    result = summarize_simulation(outcomes, targets=[HAIKU]).model_copy(
        update={"insights": feature_insights(tasks, outcomes, pricing)}
    )

    html = sim_report.render_html(result, outcomes)
    markdown = sim_report.render_markdown(result, outcomes)

    assert 'id="insights"' in html and "Prompt and answer size" not in html
    assert "Most expensive requests" in html and "<code>t2</code>" in html
    assert "## Insights" in markdown and "| summarise | `t2`" in markdown
