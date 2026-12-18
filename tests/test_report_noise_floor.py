"""The noise floor in the simulate report: wording, the self-grading flag, and separation.

The noise floor is context: it must never be offered as a switch, counted as a saving or move
the bar. Offline: results are built from fake outcomes, no client at all.
"""

from decimal import Decimal

import pytest

from tests.simulate_fakes import make_outcome, make_task, make_usage
from triage.pricing import PricingTable
from triage.report import simulate as sim_report
from triage.report.simulate_noise import floor_note, floor_text
from triage.report.simulate_rows import make_tested
from triage.simulate.models import MIXED_MODELS, CandidateSummary
from triage.simulate.result import summarise_run
from triage.simulate.stats import wilson_interval

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
N = 50


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv("TRIAGE_PRICING", raising=False)


def _run(haiku_passes: int, opus_passes: int, *, judge: str = SONNET, floor: bool = True):
    """50 summarise requests logged on Opus 5.5: Haiku replayed, plus Opus's noise floor."""
    tasks = [make_task(f"t{i}", baseline_usage=make_usage()) for i in range(N)]
    outcomes = [
        make_outcome(f"t{i}", HAIKU, judge=i < haiku_passes, projected="0.0001", text="haiku")
        for i in range(N)
    ]
    if floor:
        outcomes += [
            make_outcome(f"t{i}", OPUS, judge=i < opus_passes, projected="0.03", noise_floor=True)
            for i in range(N)
        ]
    result = summarise_run(
        tasks, outcomes, targets=[HAIKU], judge=judge, pricing=PricingTable.load()
    )
    return sim_report.SimulateReportInput(result=result, outcomes=outcomes, tasks=tasks)


def _summary(model: str, passes: int, n: int = N) -> CandidateSummary:
    return CandidateSummary(
        feature="summarise",
        prompt_version="v1",
        model=model,
        n=n,
        passes=passes,
        pass_rate=wilson_interval(passes, n),
        sim_cost=Decimal(0),
        projected_cost_per_task=Decimal(0),
        cost_per_success=None,
    )


# --------------------------------------------------------------------------- wording


def test_the_plain_english_line_matches_the_agreed_wording():
    view = _run(haiku_passes=35, opus_passes=44).view()

    (nf,) = view.noise_floor
    assert nf.feature == "summarise" and nf.prompt_version == "v1"
    assert nf.text == (
        "Opus 5.5 agrees with itself 88% of the time [likely 76–94%]. "
        "Haiku 5.5's 70% is about 80% of what's achievable."
    )
    assert nf.flag is None and not nf.self_graded


def test_a_candidate_at_or_above_the_floor_matches_it():
    floor = _summary(OPUS, 40)
    tested = [make_tested(_summary(HAIKU, 45), OPUS, 0.9)]

    assert floor_text(floor, tested).endswith("Haiku 5.5's 90% matches or beats it.")


def test_mixed_and_ungraded_floors_are_worded_plainly():
    mixed = _summary(MIXED_MODELS, 40)
    assert floor_text(mixed, []).startswith("Your original models agree with themselves 80%")
    assert "could not be graded" in floor_text(_summary(OPUS, 0, n=0), [])


def test_the_judge_grading_its_own_model_is_flagged():
    view = _run(haiku_passes=35, opus_passes=44, judge=OPUS).view()

    (nf,) = view.noise_floor
    assert nf.self_graded
    assert nf.flag == (
        "The judge is Opus 5.5 too, so here it graded its own model's answers: "
        "this figure may be lenient."
    )


# --------------------------------------------------------------------------- next steps


def test_next_steps_explain_a_gap_that_is_mostly_the_originals_inconsistency():
    view = _run(haiku_passes=42, opus_passes=44).view()  # 84% inside Opus's 76–94%

    (step,) = [s for s in view.next if s.kind == "keep"]
    assert (
        "Haiku 5.5's 84% sits inside the range Opus 5.5 reaches against itself (76–94%), so "
        "most of the gap to the original is Opus 5.5's own inconsistency." in step.body
    )


def test_no_extra_sentence_when_the_candidate_is_outside_the_floors_range():
    view = _run(haiku_passes=35, opus_passes=44).view()  # 70% is under 76%

    assert all("inconsistency" not in s.body for s in view.next)


def test_floor_note_needs_a_gap_and_a_graded_floor():
    candidate = make_tested(_summary(HAIKU, 50), OPUS, 0.9)
    assert floor_note(candidate, _summary(OPUS, 50)) == ""  # 100%: no gap to explain
    candidate = make_tested(_summary(HAIKU, 40), OPUS, 0.9)
    assert floor_note(candidate, None) == ""
    assert floor_note(candidate, _summary(OPUS, 0, n=0)) == ""
    assert "sits inside" in floor_note(candidate, _summary(OPUS, 42))


def test_a_safe_switch_close_to_the_floor_gets_the_sentence_before_the_how_to():
    report = _run(haiku_passes=46, opus_passes=47)  # 92% clears an 80% bar, inside 84–98%
    view = report.model_copy(update={"min_pass_rate": 0.8}).view()

    (step,) = [s for s in view.next if s.kind == "switch"]
    assert step.body.index("inconsistency") < step.body.index("To switch")


# --------------------------------------------------------------------------- never a switch


def test_a_perfect_noise_floor_is_never_a_switch_or_a_saving():
    report = _run(haiku_passes=10, opus_passes=N)  # the original holds, Haiku fails
    plain = _run(haiku_passes=10, opus_passes=N, floor=False)
    view, plain_view = report.view(), plain.view()

    assert [r.tested.summary.model for r in view.rows] == [HAIKU]
    top, plain_top = view.headline, plain_view.headline
    assert top.safe_features == plain_top.safe_features == 0
    assert top.biggest_safe is None and top.biggest_borderline is None
    assert top.biggest_any is not None and plain_top.biggest_any is not None
    assert top.biggest_any.tested == plain_top.biggest_any.tested  # Haiku, not the original
    assert top.typical_any_share == plain_top.typical_any_share
    assert [s.kind for s in view.next] == [s.kind for s in plain_view.next]
    assert all("Opus 5.5" not in s.title for s in view.next if s.kind != "keep")
    assert [t.summary.model for t in view.overall] == [HAIKU]
    assert {g.model for g in view.failures} == {HAIKU}
    assert report.result.summaries == plain.result.summaries
    assert view.bar == plain_view.bar


def test_noise_floor_failures_never_become_failure_examples():
    view = _run(haiku_passes=N, opus_passes=0).view()

    assert view.failures == []
    assert view.failure_count == 0


# --------------------------------------------------------------------------- rendering


def test_reports_show_the_noise_floor_section_and_the_flag():
    report = _run(haiku_passes=35, opus_passes=44, judge=OPUS)
    view = report.view()

    markdown = sim_report.render_markdown(report, view=view)
    html = sim_report.render_html(report, view=view)

    line = "Opus 5.5 agrees with itself 88% of the time [likely 76–94%]."
    for text in (markdown, html):
        assert line in text
        assert "may be lenient" in text
    assert "## Noise floor: your current model against itself" in markdown
    assert markdown.index("## Summary") < markdown.index("## Noise floor")
    assert markdown.index("## Noise floor") < markdown.index("## Savings by feature")
    assert "- **Noise floor:**" in markdown
    assert 'id="noise-floor"' in html and 'href="#noise-floor"' in html


def test_reports_without_a_noise_floor_have_no_section():
    report = _run(haiku_passes=35, opus_passes=44, floor=False)

    assert "Noise floor" not in sim_report.render_markdown(report)
    assert "noise-floor" not in sim_report.render_html(report)
