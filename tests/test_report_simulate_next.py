"""'What to do next' (`report/simulate_next.py`) and `--volume`."""

import io
from decimal import Decimal

import pytest
import typer
from rich.console import Console

from tests.simulate_fakes import make_outcome, make_task, make_usage
from triage.cli import simulate_text as cli_simulate
from triage.cli.simulate import parse_volumes
from triage.pricing import PricingTable
from triage.report import simulate as sim_report
from triage.report.simulate_next import DEFAULT_MONTHLY_REQUESTS
from triage.report.simulate_view import build_view
from triage.simulate.summarize import summarize_simulation
from triage.simulate.volume import UsageVolume

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
KEY = ("summarise", "v1")


def _run(per_model: dict[str, int], total: int = 60, *, judge_fail: bool = False):
    """Outcomes where `per_model[m]` of `total` requests pass; costs $1 vs $10 per 1,000."""
    outcomes = []
    for model, passes in per_model.items():
        projected = "0.001" if model == HAIKU else "0.003"
        for i in range(total):
            ok = i < passes
            outcomes.append(
                make_outcome(
                    f"t{i}",
                    model,
                    det=True if judge_fail else ok,
                    judge=ok if judge_fail else None,
                    projected=projected,
                )
            )
    result = summarize_simulation(
        outcomes,
        targets=list(per_model),
        logged_models={KEY: OPUS},
        baseline_costs={KEY: Decimal("0.010")},
    )
    return result, outcomes


def _steps(per_model, volumes=None, tasks=(), **kw):
    result, outcomes = _run(per_model, **kw)
    return build_view(result, outcomes, None, tasks, None, volumes).next


def test_a_passing_switch_is_short_and_the_howto_names_both_model_ids():
    (switch, howto) = _steps({HAIKU: 60})

    assert switch.kind == "switch"
    assert switch.title == "Switch summarise to Haiku 5.5"
    assert "passed 60 of 60 (100%, your bar 90%)" in switch.body
    # $9.00 saved per 1,000 requests at the assumed 1,000 a month
    assert "$9.00 a month" in switch.body and "assumed" in switch.body
    assert howto.kind == "howto" and howto.title == "How to switch"
    assert f'Change model="{OPUS}" to model="{HAIKU}"' in howto.points[1]
    assert any("LiteLLM, OpenRouter, Portkey" in p for p in howto.points)


def test_volume_scales_the_monthly_figure_and_says_it_is_yours():
    (switch, _) = _steps({HAIKU: 60}, volumes={"summarise": 40_000})

    assert "$360.00 a month at 40,000 requests a month." in switch.body


def test_the_cheapest_passing_option_wins_and_a_cheaper_failing_one_is_mentioned():
    (switch, _) = _steps({SONNET: 60, HAIKU: 20})

    assert switch.title == "Switch summarise to Sonnet 5.5"
    assert "(Haiku 5.5 is cheaper but failed: 20 of 60 passed.)" in switch.body


def test_a_measured_rate_at_the_bar_passes_even_when_the_range_dips_under():
    # 56/60 = 93%: the 95% range dips below 90%, but the measured rate reaches the bar
    (step, howto) = _steps({HAIKU: 56})

    assert step.kind == "switch"
    assert "passed 56 of 60 (93%, your bar 90%)" in step.body
    assert howto.kind == "howto"


def test_a_measured_rate_under_the_bar_fails():
    (step,) = _steps({HAIKU: 53})  # 88%

    assert step.kind == "keep"
    assert "No cheaper model reached your 90% bar: Haiku 5.5 passed 53 of 60" in step.body
    assert "Try Sonnet 5.5 next" in step.body


def test_not_safe_keeps_the_model_and_names_the_format_fix():
    steps = _steps({HAIKU: 10})

    assert [s.kind for s in steps] == ["keep"]
    assert steps[0].title == "Keep summarise on Opus 5.5"
    assert "broken JSON: turn on structured outputs" in steps[0].body


def test_quality_failures_suggest_examples_not_structured_outputs():
    (keep,) = _steps({HAIKU: 10}, judge_fail=True)

    assert "add 2–3 examples to the prompt" in keep.body and "structured outputs" not in keep.body


def _tasks(n=3, *, system="Route tickets. " * 400, cached=False, batch=False):
    usage = make_usage(
        OPUS,
        input_tokens=2000,
        cache_read_input_tokens=1500 if cached else 0,
        is_batch=batch,
    )
    return [make_task(f"t{i}", system=system, baseline_usage=usage) for i in range(n)]


def test_repeated_uncached_instructions_get_a_caching_tip():
    steps = _steps({HAIKU: 10}, tasks=_tasks())

    (cache,) = [s for s in steps if s.kind == "cache"]
    assert cache.title == "Cache summarise's instructions"
    assert "same" in cache.body and "cache_control" in cache.commands[0]


@pytest.mark.parametrize(
    "tasks", [_tasks(cached=True), _tasks(n=1), _tasks(system="short")], ids=str
)
def test_no_caching_tip_when_already_cached_not_repeated_or_too_short(tasks):
    assert all(s.kind != "cache" for s in _steps({HAIKU: 10}, tasks=tasks))


def test_the_batch_tip_is_conditional_and_skipped_when_already_batched():
    (batch,) = [s for s in _steps({HAIKU: 10}, tasks=_tasks()) if s.kind == "batch"]
    assert batch.title == "Batch summarise if it can wait"
    assert "$5.00 a month" in batch.body  # half of $10 per 1,000 at 1,000 a month

    assert all(s.kind != "batch" for s in _steps({HAIKU: 10}, tasks=_tasks(batch=True)))


def test_reports_put_the_next_steps_right_after_the_summary():
    result, outcomes = _run({HAIKU: 60})

    html = sim_report.render_html(result, outcomes, volumes={"summarise": 2000})
    markdown = sim_report.render_markdown(result, outcomes)

    assert html.index('id="summary"') < html.index('id="next"') < html.index('id="savings"')
    assert "Switch summarise to Haiku 5.5" in html
    assert (
        markdown.index("## Summary")
        < markdown.index("## What to do next")
        < markdown.index("## Savings by feature")
    )


def test_parse_volumes_accepts_commas_and_rejects_junk():
    assert parse_volumes(["tickets=40,000", "a=b=5"]) == {"tickets": 40_000, "a=b": 5}
    assert parse_volumes(None) == {}
    for bad in ("tickets", "=5", "tickets=0", "tickets=lots"):
        with pytest.raises(typer.BadParameter):
            parse_volumes([bad])
    assert DEFAULT_MONTHLY_REQUESTS == 1000


def test_reports_never_say_borderline():
    result, outcomes = _run({HAIKU: 56})  # 93%: passes, though the range dips under 90%

    html = sim_report.render_html(result, outcomes, volumes={"summarise": 8000})
    markdown = sim_report.render_markdown(result, outcomes, volumes={"summarise": 8000})

    for text in (html, markdown):
        assert "borderline" not in text.lower()
        assert "Biggest saving that passed" in text


def test_summary_shows_the_caching_saving_as_quality_unchanged():
    result, outcomes = _run({HAIKU: 10})

    html = sim_report.render_html(result, outcomes, tasks=_tasks())

    assert "Prompt caching, quality unchanged" in html


def test_terminal_steps_follow_the_report_order_with_usage(monkeypatch):
    """--usage re-sorts features by real dollars; the terminal must print that same order."""
    outcomes = [
        make_outcome(f"{feature}{i}", HAIKU, det=True, projected=projected, feature=feature)
        for feature, projected in (("alpha", "0.001"), ("beta", "0.005"))
        for i in range(60)
    ]
    result = summarize_simulation(
        outcomes,
        targets=[HAIKU],
        logged_models={("alpha", "v1"): OPUS, ("beta", "v1"): OPUS},
        baseline_costs={("alpha", "v1"): Decimal("0.010"), ("beta", "v1"): Decimal("0.010")},
    )
    usage = UsageVolume(spend={"alpha": {OPUS: Decimal(1)}, "beta": {OPUS: Decimal(1000)}})
    report = sim_report.SimulateReportInput(result=result, outcomes=outcomes, usage=usage)
    view = report.view()
    out = io.StringIO()
    monkeypatch.setattr(cli_simulate, "console", Console(file=out, width=200))

    cli_simulate.print_next_steps(view)

    switches = [s.title for s in view.next if s.kind == "switch"]
    assert switches == ["Switch beta to Haiku 5.5", "Switch alpha to Haiku 5.5"]
    printed = [line.removeprefix("  - ") for line in out.getvalue().splitlines()[1:]]
    assert printed == [s.title for s in view.next if s.kind != "howto"]
    markdown = sim_report.render_markdown(report, view=view)
    assert markdown.index("Switch beta") < markdown.index("Switch alpha")


def test_steps_carry_the_raw_tag_and_step_lookup_matches_it_exactly():
    """A feature named inside another's title must not pick up that feature's step."""
    outcomes = [
        make_outcome(f"{feature}{i}", HAIKU, det=i < passes, projected="0.001", feature=feature)
        for feature, passes in (("summary of calls", 57), ("summary", 57), (None, 57))
        for i in range(60)
    ]
    keys = [("summary of calls", "v1"), ("summary", "v1"), (None, "v1")]
    result = summarize_simulation(
        outcomes,
        targets=[HAIKU],
        logged_models=dict.fromkeys(keys, OPUS),
        baseline_costs=dict.fromkeys(keys, Decimal("0.010")),
    )
    view = build_view(result, outcomes)

    assert {f.tag for f in view.features} == {"summary of calls", "summary", None}
    assert next(f for f in view.features if f.tag is None).feature == "Untagged requests"
    switches = [s for s in view.next if s.kind == "switch"]
    assert {s.tag for s in switches} == {"summary of calls", "summary", None}
    for tag in ("summary", "summary of calls", None):
        step = view.step("switch", tag)
        assert step is not None and step.tag == tag
    assert view.step("switch") is switches[0]
    assert view.step("switch", "missing") is None


def test_build_view_prices_tips_with_the_table_it_is_given():
    result, outcomes = _run({HAIKU: 10})
    tasks = _tasks(batch=False)
    bundled = PricingTable.load()
    free_batch = PricingTable(bundled.config.model_copy(update={"batch_discount": Decimal(1)}))

    default = build_view(result, outcomes, None, tasks).next
    given = build_view(result, outcomes, None, tasks, pricing=free_batch).next

    (batch,) = [s for s in default if s.kind == "batch"]
    assert batch.tag == "summarise" and batch.monthly
    (no_saving,) = [s for s in given if s.kind == "batch"]
    assert no_saving.monthly == 0


def test_step_amounts_are_coloured_and_follow_the_currency_switch():
    from triage.report._jinja import figures

    html = str(figures("Saves $1,074.80 a month (93%) & more"))
    assert '<strong class="fig money" data-usd="1074.80">$1,074.80</strong>' in html
    assert '<strong class="fig">93%</strong>' in html
    assert "&amp; more" in html  # the rest is still escaped

    result, outcomes = _run({HAIKU: 60})
    page = sim_report.render_html(result, outcomes, volumes={"summarise": 8000})
    steps = page[page.index('id="next"') : page.index('id="savings"')]
    assert 'class="fig money" data-usd="72.00"' in steps  # $9 per 1,000 at 8,000 a month


def test_the_title_answers_yes_with_the_passing_switch():
    result, outcomes = _run({HAIKU: 60})

    view = build_view(result, outcomes)
    html = sim_report.render_html(result, outcomes)
    markdown = sim_report.render_markdown(result, outcomes)

    assert view.headline.answer is not None and view.headline.answer.passed
    assert view.headline.answer.text == "Haiku 5.5 can take over summarise"
    assert '<main class="answer-pass">' in html and '<p class="ask">' in html
    assert '<span class="word">Yes:</span> Haiku 5.5 can take over summarise' in html
    assert "**Yes:** Haiku 5.5 can take over summarise." in markdown


def test_the_title_answers_no_and_names_the_model_to_keep():
    result, outcomes = _run({HAIKU: 10})

    html = sim_report.render_html(result, outcomes)

    assert '<main class="answer-fail">' in html
    assert '<span class="word">No:</span> keep summarise on Opus 5.5' in html


def test_several_passing_features_are_counted():
    outcomes = [
        make_outcome(f"{feature}{i}", HAIKU, det=True, projected="0.001", feature=feature)
        for feature in ("alpha", "beta")
        for i in range(60)
    ]
    keys = [("alpha", "v1"), ("beta", "v1")]
    result = summarize_simulation(
        outcomes,
        targets=[HAIKU],
        logged_models=dict.fromkeys(keys, OPUS),
        baseline_costs=dict.fromkeys(keys, Decimal("0.010")),
    )

    answer = build_view(result, outcomes).headline.answer
    assert answer is not None and answer.text == "2 of 2 features can move to a cheaper model"


def test_no_answer_when_nothing_was_graded():
    result = summarize_simulation([], targets=[HAIKU])

    assert build_view(result, []).headline.answer is None
    title = '<span class="kind kind-simulate">triage simulate</span>Can a cheaper model'
    assert f"<h1>{title} do the job?</h1>" in sim_report.render_html(result, [])


def test_simulate_report_names_its_command_above_the_answer():
    result, outcomes = _run({HAIKU: 60})
    header = sim_report.render_html(result, outcomes).split("</header>")[0]
    assert '<p class="ask"><span class="kind kind-simulate">triage simulate</span>' in header
