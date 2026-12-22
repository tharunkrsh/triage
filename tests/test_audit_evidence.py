"""`attach_evidence`: simulate pass rates merged into the audit's switch candidates."""

from decimal import Decimal

import pytest

from triage.audit.evidence import attach_evidence
from triage.audit.models import Action, AuditResult, SwitchCandidate
from triage.report.audit import render_html, render_markdown
from triage.simulate.models import MIXED_MODELS, CandidateSummary, SimulationResult
from triage.simulate.stats import wilson_interval

BIG, SMALL, OTHER = "big-model", "small-model", "other-model"


def candidate(feature: str, model: str = BIG, target: str = SMALL, saving: str = "10"):
    return SwitchCandidate(
        feature=feature,
        model=model,
        target=target,
        requests=5,
        avg_output_tokens=100,
        current_cost=Decimal(saving) * 2,
        target_cost=Decimal(saving),
        estimated_savings=Decimal(saving),
    )


def action(detector: str, subject: str, saving: str, *, model: str = BIG) -> Action:
    return Action(
        detector=detector,
        subject=subject,
        model=model,
        requests=5,
        detail="d",
        estimated_savings=Decimal(saving),
        untested=detector == "model_switch",
    )


def summary(feature, model=SMALL, *, n, passes, pv=None, logged=BIG, cost="0.001"):
    return CandidateSummary(
        feature=feature,
        prompt_version=pv,
        model=model,
        n=n,
        passes=passes,
        pass_rate=wilson_interval(passes, n),
        sim_cost=Decimal(0),
        projected_cost_per_task=Decimal(cost),
        cost_per_success=None,
        logged_model=logged,
    )


def sim(*summaries: CandidateSummary) -> SimulationResult:
    return SimulationResult(targets=[SMALL], summaries=list(summaries))


def audit(*candidates: SwitchCandidate, actions: list[Action] | None = None) -> AuditResult:
    return AuditResult(top_n=10, switch_candidates=list(candidates), top_actions=actions or [])


def attach(result: AuditResult, simulation: SimulationResult, min_pass_rate=None):
    return attach_evidence(result, simulation, source="sim.json", min_pass_rate=min_pass_rate)


def only_evidence(result: AuditResult):
    return result.switch_candidates[0].evidence


def test_exact_match_pools_prompt_versions():
    simulation = sim(
        summary("chat", n=10, passes=9, pv="v1", cost="0.001"),
        summary("chat", n=30, passes=21, pv="v2", cost="0.003"),
        summary("chat", n=50, passes=0, pv="v3", logged=OTHER),  # other production model
        summary("chat", OTHER, n=50, passes=50),  # a different target: ignored
    )
    ev = only_evidence(attach(audit(candidate("chat")), simulation))

    assert ev is not None
    assert (ev.n, ev.passes, ev.prompt_versions, ev.match) == (40, 30, 2, "feature_model")
    assert ev.pass_rate == wilson_interval(30, 40)
    assert ev.cost_per_task == Decimal("0.0025")  # (10 * 0.001 + 30 * 0.003) / 40
    assert ev.verdict == "unrated"


def test_mixed_logged_model_counts_as_exact():
    simulation = sim(
        summary("chat", n=20, passes=18, logged=MIXED_MODELS),
        summary("chat", n=5, passes=0, pv="v2", logged=OTHER),
    )
    ev = only_evidence(attach(audit(candidate("chat")), simulation))
    assert ev is not None and ev.match == "feature_model"
    assert (ev.n, ev.passes) == (20, 18)


def test_feature_only_fallback():
    simulation = sim(
        summary("chat", n=8, passes=6, pv="v1", logged=OTHER),
        summary("chat", n=2, passes=2, pv="v2", logged=None),
    )
    ev = only_evidence(attach(audit(candidate("chat")), simulation))
    assert ev is not None and ev.match == "feature"
    assert (ev.n, ev.passes, ev.prompt_versions) == (10, 8, 2)


def test_no_match_leaves_evidence_unset():
    simulation = sim(
        summary("other-feature", n=10, passes=10), summary("chat", OTHER, n=3, passes=3)
    )
    result = attach(audit(candidate("chat")), simulation)
    assert only_evidence(result) is None
    assert result.simulation_source == "sim.json"


def test_empty_simulation():
    result = attach(audit(candidate("chat")), sim())
    assert only_evidence(result) is None and result.simulation_source == "sim.json"


def test_zero_n_has_no_cost():
    ev = only_evidence(attach(audit(candidate("chat")), sim(summary("chat", n=0, passes=0))))
    assert ev is not None and ev.n == 0 and ev.cost_per_task is None


@pytest.mark.parametrize(("nudge", "verdict"), [(0.0, "holds"), (1e-9, "below")])
def test_verdict_uses_the_measured_pass_rate(nudge, verdict):
    rate = 18 / 20  # its likely range dips to ~70%, but the measured rate is what's judged
    simulation = sim(summary("chat", n=20, passes=18))
    ev = only_evidence(attach(audit(candidate("chat")), simulation, min_pass_rate=rate + nudge))
    assert ev is not None and ev.verdict == verdict


def test_actions_rerank_and_untested_flags():
    actions = [
        action("model_switch", "bad", "100"),
        action("model_switch", "good", "90"),
        action("uncached_repeat", "prompt", "50"),
        action("model_switch", "plain", "40"),
        action("haiku_cliff", "cliff", "10"),
    ]
    result = audit(
        candidate("bad", saving="100"),
        candidate("good", saving="90"),
        candidate("plain", saving="40"),
        actions=actions,
    )
    simulation = sim(summary("bad", n=20, passes=5), summary("good", n=200, passes=198))
    ranked = attach(result, simulation, min_pass_rate=0.9).top_actions

    assert [a.subject for a in ranked] == ["good", "prompt", "plain", "cliff", "bad"]
    by = {a.subject: a for a in ranked}
    assert by["good"].untested is False and by["good"].evidence.verdict == "holds"
    assert by["bad"].untested is True and by["bad"].evidence.verdict == "below"
    assert by["plain"].untested is True and by["plain"].evidence is None
    assert by["prompt"].evidence is None and by["prompt"].untested is False


def test_unrated_keeps_order_and_untested():
    actions = [action("model_switch", "chat", "100"), action("haiku_cliff", "c", "10")]
    result = attach(audit(candidate("chat"), actions=actions), sim(summary("chat", n=4, passes=1)))
    assert [a.subject for a in result.top_actions] == ["chat", "c"]
    assert result.top_actions[0].untested is True
    assert result.top_actions[0].evidence is not None


def test_action_wording_follows_the_verdict():
    actions = [
        action("model_switch", "good", "90"),
        action("model_switch", "bad", "100"),
        action("model_switch", "plain", "40"),
    ]
    result = audit(
        candidate("good", saving="90"),
        candidate("bad", saving="100"),
        candidate("plain", saving="40"),
        actions=actions,
    )
    simulation = sim(summary("bad", n=20, passes=5), summary("good", n=200, passes=198))
    by = {a.subject: a.detail for a in attach(result, simulation, min_pass_rate=0.9).top_actions}

    assert (
        by["good"]
        == f"Switch to {SMALL}: tested on your requests, quality holds and it costs 50% less"
    )
    assert by["bad"] == (
        f"Keep {BIG} for now: {SMALL} costs 50% less but fell below your quality bar when tested"
    )
    assert by["plain"] == "d"  # no evidence: the untested wording from the audit stays
    unrated = attach(result, simulation).top_actions
    assert "add --min-pass-rate" in {a.subject: a.detail for a in unrated}["good"]


def test_input_is_not_mutated():
    original = audit(candidate("chat"), actions=[action("model_switch", "chat", "10")])
    snapshot = original.model_dump()
    attach(original, sim(summary("chat", n=10, passes=10)), min_pass_rate=0.1)
    assert original.model_dump() == snapshot
    assert original.simulation_source is None


def test_reports_show_quality_with_ci_and_n():
    result = audit(
        candidate("chat"),
        candidate("plain", saving="5"),
        actions=[action("model_switch", "chat", "10")],
    )
    merged = attach(result, sim(summary("chat", n=40, passes=38)), min_pass_rate=0.8)
    md, html = render_markdown(merged), render_html(merged)
    for text in (md, html):
        assert "Quality evidence:" in text and "sim.json" in text
        assert "95.0% (CI 83.5%–98.6%, n=40)" in text
        assert "quality holds" in text
        assert "untested" in text  # the unmatched candidate
    assert "| Quality |" in md
    assert "<th>Quality</th>" in html


def test_reports_without_simulation_have_no_quality_column():
    result = audit(candidate("chat"), actions=[action("model_switch", "chat", "10")])
    md, html = render_markdown(result), render_html(result)
    assert "Quality" not in md and "Quality" not in html
    assert "_(untested)_" in md
