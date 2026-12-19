"""DuckDB aggregation (`simulate/summarize.py`) and the simulate reports (`report/simulate.py`)."""

import math
import re
from datetime import UTC, datetime
from decimal import Decimal
from xml.etree import ElementTree

import duckdb
import pytest

from tests.simulate_fakes import make_outcome
from triage.report import simulate as sim_report
from triage.report._jinja import environment
from triage.report.format import ci, pct, usd
from triage.report.json_out import load_simulation
from triage.simulate.stats import wilson_interval
from triage.simulate.summarize import summarize_simulation

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OPUS = "claude-opus-5-5"


def _one(rows, model, feature=None):
    (row,) = [r for r in rows if r.model == model and r.feature == feature]
    return row


def _graded(model, passes, total, *, projected="0.01", feature="summarise"):
    return [
        make_outcome(f"t{i}", model, det=i < passes, projected=projected, feature=feature)
        for i in range(total)
    ]


# --------------------------------------------------------------------------- summarise


def test_counts_pass_rate_and_costs_per_group():
    outcomes = [
        make_outcome("t1", det=True, sim="0.001", projected="0.002"),
        make_outcome("t2", det=False, sim="0.003", projected="0.006"),
        make_outcome("t3", det=True, sim="0.002", projected="0.004"),
        make_outcome("t4", status="errored"),
        make_outcome("t5", status="expired"),
    ]

    result = summarize_simulation(outcomes, targets=[SONNET])

    row = _one(result.summaries, SONNET, "summarise")
    assert row.prompt_version == "v1"
    assert (row.n, row.passes, row.errored) == (3, 2, 2)
    assert row.pass_rate == wilson_interval(2, 3)
    assert row.sim_cost == Decimal("0.006")
    assert row.projected_cost_per_task == Decimal("0.004")  # failed replays don't dilute it
    assert row.cost_per_success == Decimal("0.006")  # 0.012 / 2


def test_ungraded_successes_count_toward_cost_but_not_pass_rate():
    outcomes = [
        make_outcome("t1", det=True, projected="0.002"),
        make_outcome("t2", projected="0.004"),
    ]

    row = summarize_simulation(outcomes, targets=[SONNET]).summaries[0]

    assert (row.n, row.passes, row.errored) == (1, 1, 0)
    assert row.projected_cost_per_task == Decimal("0.003")
    assert row.cost_per_success == Decimal("0.002")  # graded spend / passes


def test_groups_split_by_feature_and_prompt_version_including_none():
    outcomes = [
        make_outcome("t1", det=True),
        make_outcome("t2", det=True, prompt_version="v2"),
        make_outcome("t3", det=False, feature=None, prompt_version=None),
    ]

    result = summarize_simulation(outcomes, targets=[SONNET])

    assert {(r.feature, r.prompt_version, r.n) for r in result.summaries} == {
        ("summarise", "v1", 1),
        ("summarise", "v2", 1),
        (None, None, 1),
    }


@pytest.mark.parametrize(
    ("costs", "expected"),
    [
        (["0.1", "0.2"], "0.15"),
        (["0.00000005", "0.00000005"], "0.00000005"),
        (["0.000001", "0.000001", "0.000002"], "0.0000013333"),
    ],
)
def test_average_cost_converts_cleanly_to_decimal(costs, expected):
    outcomes = [make_outcome(f"t{i}", det=True, projected=c) for i, c in enumerate(costs)]

    result = summarize_simulation(outcomes, targets=[SONNET])

    for row in (result.summaries[0], result.overall[0]):
        value = row.projected_cost_per_task
        assert isinstance(value, Decimal)
        assert value.quantize(Decimal("1e-10")) == Decimal(expected)
        assert value.as_tuple().exponent >= -12  # no binary-float digit tail


def test_aggregation_runs_in_an_in_memory_duckdb(monkeypatch):
    databases: list[str] = []
    original = duckdb.connect

    def spy(database=":memory:", *args, **kwargs):
        databases.append(str(database))
        return original(database, *args, **kwargs)

    monkeypatch.setattr(duckdb, "connect", spy)

    summarize_simulation([make_outcome(det=True)], targets=[SONNET])

    assert databases
    assert set(databases) == {":memory:"}


def test_overall_pools_groups_and_lists_every_target_in_order():
    outcomes = [
        *_graded(SONNET, 2, 2, projected="0.01", feature="a"),
        *_graded(SONNET, 0, 2, projected="0.03", feature="b"),
    ]

    result = summarize_simulation(outcomes, targets=[HAIKU, SONNET])

    assert result.targets == [HAIKU, SONNET]
    assert [r.model for r in result.overall] == [HAIKU, SONNET]
    assert all(r.feature is None and r.prompt_version is None for r in result.overall)
    pooled = _one(result.overall, SONNET)
    assert (pooled.n, pooled.passes) == (4, 2)
    assert pooled.pass_rate == wilson_interval(2, 4)
    assert pooled.projected_cost_per_task == Decimal("0.02")
    empty = _one(result.overall, HAIKU)
    assert (empty.n, empty.passes, empty.errored) == (0, 0, 0)
    assert empty.pass_rate == wilson_interval(0, 0)
    assert empty.projected_cost_per_task == Decimal(0)
    assert empty.cost_per_success is None
    assert empty.on_frontier is False


def test_cost_per_success_is_none_without_passes():
    result = summarize_simulation(_graded(SONNET, 0, 3), targets=[SONNET])

    assert result.summaries[0].cost_per_success is None


def test_all_errored_group_is_empty_evidence():
    result = summarize_simulation([make_outcome(status="errored")], targets=[SONNET])

    row = result.summaries[0]
    assert (row.n, row.errored, row.pass_rate.p_hat) == (0, 1, None)
    assert row.projected_cost_per_task == Decimal(0)
    assert row.on_frontier is False


def test_frontier_flags_and_logged_model_per_slice():
    outcomes = [
        *_graded(HAIKU, 5, 5, projected="0.01"),
        *_graded(SONNET, 3, 5, projected="0.05"),  # dearer and worse
    ]

    result = summarize_simulation(
        outcomes, targets=[HAIKU, SONNET], logged_models={("summarise", "v1"): OPUS}
    )

    assert _one(result.summaries, HAIKU, "summarise").on_frontier is True
    assert _one(result.summaries, SONNET, "summarise").on_frontier is False
    assert _one(result.overall, HAIKU).on_frontier is True
    assert [row.logged_model for row in result.summaries] == [OPUS, OPUS]
    assert [row.logged_model for row in result.overall] == [None, None]


def test_agreement_compares_judge_with_deterministic_grades():
    outcomes = [
        make_outcome("t1", det=True, judge=True),
        make_outcome("t2", det=False, judge=False),
        make_outcome("t3", det=True, judge=False),
        make_outcome("t4", det=True),  # no judge: excluded
        make_outcome("t5", judge=True),  # no deterministic check: excluded
    ]

    result = summarize_simulation(outcomes, targets=[SONNET], judge_model=OPUS)

    assert result.judge_model == OPUS
    assert result.agreement == wilson_interval(2, 3)
    assert result.summaries[0].agreement == wilson_interval(2, 3)


def test_agreement_is_none_when_nothing_is_doubly_graded():
    result = summarize_simulation([make_outcome(det=True)], targets=[SONNET])

    assert result.agreement is None
    assert result.summaries[0].agreement is None


def test_total_spend_includes_the_judge():
    outcomes = [make_outcome("t1", sim="0.001"), make_outcome("t2", sim="0.002")]

    result = summarize_simulation(
        outcomes, targets=[SONNET], judge_cost=Decimal("0.0005"), source="replay.jsonl"
    )

    assert result.total_sim_cost == Decimal("0.0035")
    assert result.source == "replay.jsonl"


def test_no_outcomes_still_summarises_targets():
    result = summarize_simulation([], targets=[SONNET])

    assert result.summaries == []
    assert [r.n for r in result.overall] == [0]
    assert result.total_sim_cost == Decimal(0)


# --------------------------------------------------------------------------- ci filter


def test_ci_shows_the_point_estimate_and_bounds():
    interval = wilson_interval(3, 4)

    text = ci(interval)

    for value in (interval.p_hat, interval.low, interval.high):
        assert pct(value) in text


@pytest.mark.parametrize("interval", [wilson_interval(0, 0), None])
def test_ci_renders_missing_evidence_as_na(interval):
    assert "n/a" in ci(interval)


@pytest.mark.parametrize("html", [True, False])
def test_ci_is_registered_as_a_template_filter(html):
    assert environment(html=html).filters["ci"] is ci


# --------------------------------------------------------------------------- reports


def _visible(html: str) -> str:
    """Text as the reader sees it: tags dropped (amounts sit in <span class="money">)."""
    return re.sub(r"<[^>]+>", "", html)


def test_write_reports_still_takes_the_v1_arguments(tmp_path):
    """`(result, outcomes, out_dir, tasks=..., volumes=...)` worked in v1.2.0 and still does."""
    outcomes = _graded(HAIKU, 3, 4)
    result = summarize_simulation(outcomes, targets=[HAIKU])
    v1, v2 = tmp_path / "v1", tmp_path / "v2"
    v1.mkdir()
    v2.mkdir()
    when = datetime(2026, 12, 17, tzinfo=UTC)
    bundle = sim_report.SimulateReportInput(
        result=result, outcomes=outcomes, volumes={"summarise": 40_000}, min_pass_rate=0.5
    )

    old = sim_report.write_simulation_reports(
        result,
        outcomes,
        v1,
        source="replay.jsonl",
        json_output=False,
        tasks=[],
        volumes={"summarise": 40_000},
        min_pass_rate=0.5,
        generated_at=when,
    )
    new = sim_report.write_simulation_reports(bundle, v2, json_output=False, generated_at=when)

    assert old.json is None
    assert old.md.read_text(encoding="utf-8") == new.md.read_text(encoding="utf-8")
    assert old.html.read_text(encoding="utf-8") == new.html.read_text(encoding="utf-8")


def test_write_reports_refuses_a_bundle_plus_loose_arguments(tmp_path):
    result = summarize_simulation(_graded(HAIKU, 3, 4), targets=[HAIKU])
    bundle = sim_report.SimulateReportInput(result=result)

    with pytest.raises(TypeError, match="not both"):
        sim_report.write_simulation_reports(bundle, tmp_path, min_pass_rate=0.5)
    with pytest.raises(TypeError, match="out_dir"):
        sim_report.write_simulation_reports(result, [])


def _render_both(result, outcomes=()):
    return (
        sim_report.render_html(result, outcomes),
        sim_report.render_markdown(result, outcomes),
    )


def test_reports_name_models_pass_counts_and_spend():
    outcomes = _graded(HAIKU, 3, 4)
    result = summarize_simulation(outcomes, targets=[HAIKU], judge_cost=Decimal("1.25"))

    for report in _render_both(result, outcomes):
        assert "Haiku 5.5" in report  # readable names, not raw ids
        assert "3/4" in report and "75%" in report
        assert usd(result.total_sim_cost) in report


@pytest.mark.parametrize(
    "outcomes",
    [[], [make_outcome(status="errored")], [make_outcome()]],
    ids=["no-outcomes", "all-errored", "ungraded"],
)
def test_reports_render_rows_with_no_graded_tasks(outcomes):
    result = summarize_simulation(outcomes, targets=[SONNET])

    for report in _render_both(result, outcomes):
        assert not re.search(r"\bNone\b(?! yet)", report)  # no Python None leaks


def test_html_autoescapes_model_text():
    graded = make_outcome(
        "<i>task</i>",
        feature="<b>feat</b>",
        text="<script>alert('x')</script>",
        judge=False,
    )
    verdict = graded.judge.model_copy(update={"rationale": "<img src=x onerror=alert(1)>"})
    outcomes = [graded.model_copy(update={"judge": verdict})]
    result = summarize_simulation(outcomes, targets=[SONNET], source="<u>file</u>.jsonl")

    html = sim_report.render_html(result, outcomes)

    for raw in ("<script>alert", "<img src=x", "<b>feat", "<i>task", "<u>file"):
        assert raw not in html
    # Escaped, not dropped: failing answers and grader reasons are shown.
    for escaped in ("&lt;script&gt;", "&lt;img src=x", "&lt;b&gt;feat", "&lt;i&gt;task"):
        assert escaped in html


def test_markdown_cells_survive_pipes_and_newlines():
    outcomes = [make_outcome(det=True, feature="a|b\nc")]
    result = summarize_simulation(outcomes, targets=[SONNET])

    markdown = sim_report.render_markdown(result, outcomes)

    assert "a&#124;b c" in markdown
    assert "a|b" not in markdown


def test_html_is_self_contained():
    result = summarize_simulation(_graded(SONNET, 1, 2), targets=[SONNET])

    html = sim_report.render_html(result)

    # Inline script only (collapsing, sorting, help): nothing is ever loaded.
    assert not re.search(r"<script[^>]*\bsrc\s*=", html)
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", html)


# --------------------------------------------------------------------------- savings + verdicts


def _feature(passes, total, *, model=HAIKU, projected="0.001", baseline="0.010"):
    outcomes = _graded(model, passes, total, projected=projected)
    result = summarize_simulation(
        outcomes,
        targets=[model],
        logged_models={("summarise", "v1"): OPUS},
        baseline_costs={("summarise", "v1"): Decimal(baseline)},
    )
    return result, outcomes


def test_savings_compare_with_the_logged_model_per_1000_requests():
    result, outcomes = _feature(60, 60)

    html, markdown = _render_both(result, outcomes)

    for report in (_visible(html), markdown):
        assert "Opus 5.5" in report and "Haiku 5.5" in report
        assert "$10.00 → $1.00" in report  # per 1,000 requests
        assert "90%" in report  # cheaper
    assert "Switch · summarise" in html
    assert "Opus 5.5 → Haiku 5.5" in html
    assert "Biggest saving that passed" in html
    assert "$9.00 per 1,000 requests" in _visible(html)


@pytest.mark.parametrize(
    ("passes", "bar", "verdict"),
    # 55/60 = 92% passes a 90% bar even though its likely range dips under it
    [(60, None, "Pass"), (55, None, "Pass"), (53, None, "Fail"), (53, 0.85, "Pass")],
)
def test_pass_means_the_measured_rate_reaches_the_bar(passes, bar, verdict):
    result, outcomes = _feature(passes, 60)

    html = sim_report.render_html(result, outcomes, min_pass_rate=bar)
    markdown = sim_report.render_markdown(result, outcomes, min_pass_rate=bar)

    assert f">{verdict}</span>" in html  # short badge text so it never wraps
    assert f"| {verdict} |" in markdown


def test_no_passing_switch_says_so():
    result, outcomes = _feature(3, 10)

    html = sim_report.render_html(result, outcomes)

    assert "Keep the current model" in html
    assert "Biggest saving that passed" not in html
    assert "Typical saving if you switch anyway" in html  # a number, labelled as failing


def test_likely_range_and_agreement_are_hidden_until_asked_for():
    outcomes = [
        make_outcome(f"t{i}", HAIKU, det=True, judge=True, projected="0.001") for i in range(4)
    ]
    result = summarize_simulation(outcomes, targets=[HAIKU], judge_model=SONNET)

    html = sim_report.render_html(result, outcomes)

    assert 'id="show-stats"' in html
    assert '<th class="stat">Likely range</th>' in html
    assert '<th class="stat">Grader agreement</th>' in html
    assert "<math>" in html  # agreement typeset with MathML, nothing loaded


def test_errored_column_only_when_something_errored():
    clean = summarize_simulation(_graded(HAIKU, 1, 2), targets=[HAIKU])
    assert ">Errored<" not in sim_report.render_html(clean)
    outcomes = [*_graded(HAIKU, 1, 2), make_outcome("e", HAIKU, status="errored")]
    broken = summarize_simulation(outcomes, targets=[HAIKU])
    assert ">Errored<" in sim_report.render_html(broken, outcomes)


def test_identical_failures_collapse_into_one_row():
    outcomes = [make_outcome(f"t{i}", HAIKU, judge=False, text="meh") for i in range(5)]
    result = summarize_simulation(outcomes, targets=[HAIKU])

    html, markdown = _render_both(result, outcomes)

    assert html.count("Grader scored it 1/5: because") == 1
    assert "t0, t1, t2, t3, t4" in html
    assert "| Haiku 5.5 | summarise | 5 |" in markdown


# --------------------------------------------------------------------------- inline SVG


def _points(html: str) -> dict[str, tuple[float, float]]:
    """`data-model` -> (cx, cy) for the plotted dots of every chart."""
    found = {}
    for svg in re.findall(r'<svg viewBox="0 0 560 300".*?</svg>', html, re.DOTALL):
        assert not re.search(r"\b(nan|inf)\b", svg, re.IGNORECASE)
        for element in ElementTree.fromstring(svg).iter():
            if element.tag.rsplit("}", 1)[-1] == "circle" and "data-model" in element.attrib:
                found[element.attrib["data-model"]] = (
                    float(element.get("cx")),
                    float(element.get("cy")),
                )
    return found


@pytest.mark.parametrize(
    ("targets", "costs"),
    [
        ([SONNET], ["0.01"]),
        ([SONNET], ["0"]),
        ([SONNET, HAIKU], ["0.01", "0.01"]),
        ([SONNET, HAIKU], ["0", "0"]),
        ([SONNET, HAIKU, OPUS], ["0.002", "0.0001", "0.05"]),
    ],
    ids=["single", "single-free", "equal-cost", "all-free", "spread"],
)
def test_svg_plots_each_model_without_dividing_by_zero(targets, costs):
    outcomes = [
        o
        for model, cost in zip(targets, costs, strict=True)
        for o in _graded(model, 1, 2, projected=cost)
    ]
    result = summarize_simulation(outcomes, targets=targets)

    points = _points(sim_report.render_html(result, outcomes))

    assert set(points) == set(targets)
    assert all(math.isfinite(v) and v >= 0 for xy in points.values() for v in xy)


def test_svg_places_costlier_models_further_right_and_better_models_higher():
    outcomes = [
        *_graded(HAIKU, 1, 4, projected="0.001"),
        *_graded(OPUS, 4, 4, projected="0.050"),
    ]
    result = summarize_simulation(outcomes, targets=[HAIKU, OPUS])

    points = _points(sim_report.render_html(result, outcomes))

    assert points[HAIKU][0] < points[OPUS][0]
    assert points[HAIKU][1] > points[OPUS][1]  # SVG y grows downward


def test_svg_omits_models_without_evidence():
    outcomes = _graded(SONNET, 1, 1)
    result = summarize_simulation(outcomes, targets=[SONNET, HAIKU])

    assert set(_points(sim_report.render_html(result, outcomes))) == {SONNET}


def test_chart_is_safe_when_no_model_has_evidence():
    result = summarize_simulation([], targets=[SONNET])

    html = sim_report.render_html(result)

    assert "data-model=" not in html  # no chart dots (the explainer's example has none)


def test_charts_label_both_axes_with_arrows():
    result, outcomes = _feature(10, 10)

    html = sim_report.render_html(result, outcomes)

    assert "Higher-quality answers" in html
    assert "More expensive (per 1,000 requests)" in html
    assert html.count('marker-end="url(#arrow)"') == 2
    assert "Now: Opus 5.5" in html  # the current model's cost line


# --------------------------------------------------------------------------- writing


def test_write_simulation_reports_writes_markdown_html_and_json(tmp_path):
    outcomes = [make_outcome("t1", det=True)]
    result = summarize_simulation(outcomes, targets=[SONNET], source="replay.jsonl")

    report = sim_report.SimulateReportInput(result=result, outcomes=outcomes)
    written = sim_report.write_simulation_reports(report, tmp_path)

    assert written.md == tmp_path / "triage-simulate.md"
    assert written.html == tmp_path / "triage-simulate.html"
    assert written.json == tmp_path / "triage-simulate.json"
    markdown, html = (path.read_text(encoding="utf-8") for path in (written.md, written.html))
    assert markdown == sim_report.render_markdown(result, outcomes)
    title = '<span class="kind kind-simulate">triage simulate</span>Can a cheaper model'
    assert f"<h1>{title} do the job?</h1>" in html
    assert load_simulation(written.json) == result


def test_write_simulation_reports_can_skip_json(tmp_path):
    outcomes = [make_outcome("t1", det=True)]
    result = summarize_simulation(outcomes, targets=[SONNET])

    report = sim_report.SimulateReportInput(result=result, outcomes=outcomes)
    *_, json_path = sim_report.write_simulation_reports(report, tmp_path, json_output=False)

    assert json_path is None
    assert not (tmp_path / "triage-simulate.json").exists()


# --------------------------------------------------------------------------- best value


def test_biggest_unproven_saving_gets_its_own_tile():
    outcomes = [
        *_graded(HAIKU, 30, 60, projected="0.001"),  # cheapest, not safe
        *_graded(SONNET, 60, 60, projected="0.004"),  # safe, saves less
    ]
    result = summarize_simulation(
        outcomes,
        targets=[HAIKU, SONNET],
        logged_models={("summarise", "v1"): OPUS},
        baseline_costs={("summarise", "v1"): Decimal("0.010")},
    )

    html, markdown = _render_both(result, outcomes)

    assert "Biggest saving, but quality fell short" in html
    assert "summarise · 30/60 passed" in html
    safe = "$6.00 per 1,000 requests: summarise: Opus 5.5 → Sonnet 5.5"
    assert f"| Biggest saving that passed | {safe} |" in markdown
    assert "| Biggest saving, but quality fell short | $9.00 per 1,000 requests" in markdown


def test_no_unproven_tile_when_the_biggest_saving_is_safe():
    result, outcomes = _feature(60, 60)

    html = sim_report.render_html(result, outcomes)

    assert "Biggest saving, quality not held</div>" not in html


def test_rows_are_sorted_by_dollar_saving_and_carry_sort_keys():
    outcomes = [
        *_graded(HAIKU, 60, 60, projected="0.001"),
        *_graded(SONNET, 60, 60, projected="0.004"),
    ]
    result = summarize_simulation(
        outcomes,
        targets=[SONNET, HAIKU],
        logged_models={("summarise", "v1"): OPUS},
        baseline_costs={("summarise", "v1"): Decimal("0.010")},
    )

    html = sim_report.render_html(result, outcomes)

    table = html[html.index('id="results-table"') :]
    assert table.index("Haiku 5.5") < table.index("Sonnet 5.5")  # $9.00 before $6.00
    assert 'data-saving="9.000' in table and 'data-share="0.9"' in table
    assert 'data-sort="share"' in html


def test_how_to_read_is_hidden_help_under_each_section():
    result, outcomes = _feature(60, 60)

    html = sim_report.render_html(result, outcomes)

    assert 'class="help-toggle"' in html
    # summary, what to do next, savings, results, insights, failures: each with its own "?"
    assert html.count('<div class="help">') == 6
    assert html.count('<details class="part"') == 6
    assert html.count('class="help-q"') == 6
    assert '<p class="intro">' in html


def test_failures_show_the_request_and_both_answers():
    from tests.simulate_fakes import make_task
    from triage.simulate.models import ResponseContent

    task = make_task("t0", baseline_response=ResponseContent(text="the right answer"))
    outcomes = [make_outcome("t0", HAIKU, judge=False, text="a wrong answer")]
    result = summarize_simulation(outcomes, targets=[HAIKU])

    html = sim_report.render_html(result, outcomes, tasks=[task])

    assert "the right answer" in html
    assert "a wrong answer" in html
    assert "Your original answer" in html


def test_all_results_can_show_only_safe_switches():
    result, outcomes = _feature(60, 60)

    html = sim_report.render_html(result, outcomes)

    assert 'id="only-safe"' in html
    assert '<tr class="v-row-holds"' in html
    assert "#only-safe:checked) #results-table tbody tr:not(.v-row-holds)" in html


def test_intro_is_plain_language():
    outcomes = [make_outcome(f"t{i}", HAIKU, det=True, judge=True) for i in range(3)]
    result = summarize_simulation(outcomes, targets=[HAIKU], judge_model=SONNET)

    for report in _render_both(result, outcomes):
        intro = report.split("##")[0].split("<details")[0]
        assert "The cheaper model" in intro and "Haiku 5.5" in intro  # who answered
        assert "your current model" in intro  # no logged model to name here
        assert "by an AI judge (Sonnet 5.5) that didn't know which model wrote it" in intro
        assert "valid JSON" not in intro
