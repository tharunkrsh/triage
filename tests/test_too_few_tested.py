"""The minimum sample size: with fewer graded requests than `--min-requests` (default 20) a
switch is "too few tested", never a pass and never a fail, and nothing counts it as switchable.
"""

import json
from decimal import Decimal

import pytest

from tests.simulate_fakes import make_outcome
from triage.audit.actions import switch_detail
from triage.audit.evidence import attach_evidence
from triage.audit.models import AuditResult, SwitchCandidate
from triage.report import simulate as sim_report
from triage.report.audit import render_html as audit_html
from triage.report.audit import render_markdown as audit_markdown
from triage.report.json_out import AuditEnvelope
from triage.report.simulate_rows import make_tested, verdict_of
from triage.route.data import MIN_LABELLED, MIN_PER_CLASS
from triage.simulate.stats import (
    DEFAULT_MIN_REQUESTS,
    too_few_label,
    too_few_short,
    wilson_interval,
)
from triage.simulate.summarize import summarize_simulation

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
OPUS = "claude-opus-5-5"


def _outcomes(model, passes, total, *, feature="summarise", projected="0.001"):
    return [
        make_outcome(f"{feature}-{i}", model, det=i < passes, projected=projected, feature=feature)
        for i in range(total)
    ]


def _report(outcomes, *, min_pass_rate=0.9, min_requests=None, features=("summarise",)):
    result = summarize_simulation(
        outcomes,
        targets=sorted({o.model for o in outcomes}),
        logged_models={(f, "v1"): OPUS for f in features},
        baseline_costs={(f, "v1"): Decimal("0.010") for f in features},
    )
    report = sim_report.SimulateReportInput(
        result=result, outcomes=outcomes, min_pass_rate=min_pass_rate, min_requests=min_requests
    )
    view = report.view()
    md = sim_report.render_markdown(report, view=view)
    html = sim_report.render_html(report, view=view)
    return view, md, html


# --------------------------------------------------------------------------- the verdict


def test_the_default_minimum_is_20():
    assert DEFAULT_MIN_REQUESTS == 20
    assert too_few_label(2, 20) == "Too few tested (2 of 20)"
    assert too_few_short(2, 20) == "Too few (2/20)"


def test_below_the_minimum_is_too_few_even_at_100_percent():
    view, md, html = _report(_outcomes(HAIKU, 2, 2))

    (tested,) = view.rows
    assert tested.tested.verdict == "too_few"
    assert tested.tested.label == "Too few tested (2 of 20)"
    assert tested.tested.short_label == "Too few (2/20)"
    assert "| Too few (2/20) |" in md  # the compact table cell
    assert "Too few tested (2 of 20)</span>" in html  # the feature card badge
    assert "Too few (2/20)</span>" in html  # the results table badge


def test_below_the_minimum_is_too_few_even_at_0_percent():
    view, _, _ = _report(_outcomes(HAIKU, 0, 19))

    assert view.rows[0].tested.verdict == "too_few"
    assert view.rows[0].tested.label == "Too few tested (19 of 20)"


@pytest.mark.parametrize(("passes", "verdict"), [(18, "holds"), (17, "below")])
def test_exactly_at_the_minimum_the_pass_rate_decides(passes, verdict):
    view, _, _ = _report(_outcomes(HAIKU, passes, 20))  # 18/20 = 90% meets the bar

    assert view.rows[0].tested.verdict == verdict


def test_the_minimum_is_configurable():
    view, md, _ = _report(_outcomes(HAIKU, 2, 2), min_requests=2)

    assert view.min_requests == 2
    assert view.rows[0].tested.verdict == "holds"
    assert "| Pass |" in md


def test_verdict_of_checks_the_current_model_and_ungraded_rows_first():
    (row,) = summarize_simulation(_outcomes(HAIKU, 1, 1), targets=[HAIKU]).summaries

    assert verdict_of(row, HAIKU, 0.9) == "current"
    assert verdict_of(row, None, 0.9) == "too_few"
    assert verdict_of(row, None, 0.9, min_requests=1) == "holds"
    empty = row.model_copy(update={"n": 0, "passes": 0, "pass_rate": wilson_interval(0, 0)})
    assert verdict_of(empty, None, 0.9) == "unrated"  # nothing graded: 'Not graded' as before
    assert make_tested(row, None, 0.9, 5).label == "Too few tested (1 of 5)"


# --------------------------------------------------------------------------- never switchable


def test_too_few_is_never_counted_as_a_passing_switch():
    view, md, html = _report(_outcomes(HAIKU, 5, 5))
    h = view.headline

    assert h.safe_features == 0
    assert h.biggest_safe is None
    assert h.biggest_any is None  # not "quality fell short" either
    assert h.typical_safe_share is None and h.typical_any_share is None
    assert h.answer is not None and not h.answer.passed
    assert h.answer.word == "Not yet:"
    assert h.answer.text == "too few tested (5 of 20) to judge Haiku 5.5 on summarise"
    assert "| Features that can switch | 0 of 1 |" in md
    assert "Biggest saving that passed" not in md and "Biggest saving that passed" not in html
    assert "quality fell short" not in md
    assert "**Not yet:** too few tested (5 of 20) to judge Haiku 5.5 on summarise." in md
    assert "Switch summarise" not in md and "How to switch" not in md
    assert 'class="v-row-too_few"' in html  # hidden by "Only passing switches"


def test_next_steps_say_to_test_more_requests():
    view, md, _ = _report(_outcomes(HAIKU, 2, 2))

    (step,) = [s for s in view.next if s.tag == "summarise"]
    assert step.kind == "test"
    assert step.title == "Test more requests for summarise"
    assert step.body.startswith(
        "Too few tested (2 of 20) for Haiku 5.5: only 2 of the 20 needed were graded "
        "(2 passed), so it is not a pass or a fail yet."
    )
    assert "at least 20 summarise requests" in step.body
    assert view.step("switch") is None
    assert "**Test more requests for summarise.**" in md


def test_a_failed_model_beside_a_too_few_one_is_named_in_the_test_step():
    outcomes = _outcomes(HAIKU, 1, 3) + _outcomes(SONNET, 5, 30, projected="0.002")
    view, _, _ = _report(outcomes)

    (step,) = [s for s in view.next if s.tag == "summarise"]
    assert step.kind == "test"
    assert "Already below your 90% bar: Sonnet 5.5 passed 5 of 30." in step.body


def test_a_passing_switch_mentions_a_cheaper_model_that_was_too_few_tested():
    outcomes = _outcomes(HAIKU, 3, 3) + _outcomes(SONNET, 30, 30, projected="0.002")
    view, md, _ = _report(outcomes)

    (step,) = [s for s in view.next if s.tag == "summarise"]
    assert step.kind == "switch"
    assert step.title == "Switch summarise to Sonnet 5.5"
    assert "(Haiku 5.5 is cheaper but was too few tested: only 3 of the 20 needed" in step.body
    assert view.headline.answer.text == "Sonnet 5.5 can take over summarise"


def test_a_too_few_model_that_costs_more_gets_the_keep_step():
    outcomes = _outcomes(HAIKU, 2, 2, projected="0.050") + _outcomes(SONNET, 5, 30)
    view, _, _ = _report(outcomes)

    (step,) = [s for s in view.next if s.tag == "summarise"]
    assert step.kind == "keep"


def test_several_too_few_switches_share_one_answer():
    outcomes = _outcomes(HAIKU, 2, 2, feature="a") + _outcomes(HAIKU, 3, 3, feature="b")
    view, _, _ = _report(outcomes, features=("a", "b"))

    assert view.headline.answer.word == "Not yet:"
    assert view.headline.answer.text == (
        "too few tested to judge 2 switches; each needs 20 graded requests"
    )
    assert [s.kind for s in view.next] == ["test", "test"]


def test_reports_explain_too_few_tested():
    _, md, html = _report(_outcomes(HAIKU, 30, 30))

    assert "**Too few tested:** fewer than 20 requests were graded" in md
    assert "With fewer than <strong>20</strong> graded requests" in html


# --------------------------------------------------------------------------- audit evidence


def _audit(n, passes, *, min_pass_rate=0.9, min_requests=DEFAULT_MIN_REQUESTS):
    from triage.simulate.models import CandidateSummary, SimulationResult

    cand = SwitchCandidate(
        feature="chat",
        model=OPUS,
        target=HAIKU,
        requests=5,
        avg_output_tokens=100,
        current_cost=Decimal(20),
        target_cost=Decimal(10),
        estimated_savings=Decimal(10),
    )
    row = CandidateSummary(
        feature="chat",
        prompt_version=None,
        model=HAIKU,
        n=n,
        passes=passes,
        pass_rate=wilson_interval(passes, n),
        sim_cost=Decimal(0),
        projected_cost_per_task=Decimal("0.001"),
        cost_per_success=None,
        logged_model=OPUS,
    )
    return attach_evidence(
        AuditResult(top_n=10, switch_candidates=[cand]),
        SimulationResult(targets=[HAIKU], summaries=[row]),
        source="sim.json",
        min_pass_rate=min_pass_rate,
        min_requests=min_requests,
    )


def test_audit_evidence_with_too_few_requests_never_holds():
    result = _audit(2, 2)
    (cand,) = result.switch_candidates

    assert cand.evidence.verdict == "too_few"
    assert cand.evidence.min_requests == 20
    assert switch_detail(cand) == (
        "Test Haiku 5.5 on more requests: only 2 of the 20 needed were graded, so it is not a "
        "pass or a fail yet. It costs 50% less"
    )
    assert "too few tested (2 of 20)" in audit_markdown(result, source="usage.jsonl")
    assert "too few tested (2 of 20)" in audit_html(result, source="usage.jsonl", currency=None)


def test_audit_evidence_at_the_minimum_holds():
    assert _audit(20, 18).switch_candidates[0].evidence.verdict == "holds"
    assert _audit(2, 2, min_requests=2).switch_candidates[0].evidence.verdict == "holds"


def test_audit_without_a_bar_stays_unrated():
    assert _audit(2, 2, min_pass_rate=None).switch_candidates[0].evidence.verdict == "unrated"


def test_audit_json_carries_the_verdict_and_the_minimum():
    envelope = AuditEnvelope(source="usage.jsonl", result=_audit(2, 2, min_requests=25))

    data = json.loads(envelope.model_dump_json())
    evidence = data["result"]["switch_candidates"][0]["evidence"]
    assert evidence["verdict"] == "too_few"
    assert evidence["min_requests"] == 25
    assert evidence["n"] == 2
    assert AuditEnvelope.model_validate_json(envelope.model_dump_json()) == envelope


# --------------------------------------------------------------------------- route


def test_route_never_learns_from_fewer_requests_than_a_switch_needs():
    # `triage route` refuses under MIN_LABELLED labelled requests (and MIN_PER_CLASS of each
    # outcome), so it can never route to a model whose evidence is too few tested.
    assert MIN_LABELLED >= DEFAULT_MIN_REQUESTS
    assert MIN_PER_CLASS >= 1
