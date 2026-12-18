"""The route report: plain-English headline, caution, chart and both formats."""

import pytest
from pydantic import ValidationError

from tests.route_fakes import route_data, synthetic_requests
from triage.report import route as report
from triage.report.route_charts import build_route_chart
from triage.route.evaluate import train_route
from triage.route.models import RouteEnvelope
from triage.simulate.stats import wilson_interval


@pytest.fixture(scope="module")
def envelope():
    data = route_data(synthetic_requests(150, seed=8))
    return train_route(data, min_quality=0.9, folds=3, seed=0, source="runs/b")


def _with_point(envelope, **update):
    point = envelope.cv.point.model_copy(update=update)
    return envelope.model_copy(update={"cv": envelope.cv.model_copy(update={"point": point})})


def test_headline_reads_like_the_recommendation(envelope):
    text = report.headline(envelope)
    p = envelope.cv.point
    assert text.startswith(
        f"Send {p.share_routed:.0%} of invoice-extraction requests to Haiku 5.5:"
    )
    assert f"held-out quality {p.quality.p_hat:.0%} [" in text
    assert "cost per 1,000 $" in text and " → $" in text and "saves" in text
    plain = report.headline(envelope, plain=True)
    assert "→" not in plain and "–" not in plain and " -> $" in plain


def _decided(envelope, decision, threshold, routed):
    """The envelope re-validated with another decision (model_copy would skip the check)."""
    raw = envelope.model_dump()
    raw.update(decision=decision, threshold=threshold)
    raw["shipped"] = {"routed": routed, "n": envelope.shipped.n}
    return RouteEnvelope.model_validate(raw)


def test_headline_follows_the_decision_not_the_threshold(envelope):
    """Held out the folds routed some requests; every keep headline must say so, not claim
    that no threshold routed anything (the review's reverse mismatch)."""
    held = f"sent {envelope.cv.point.share_routed:.0%} to Haiku 5.5"
    shipped_none = _decided(envelope, "keep_shipped_none", None, 0)
    text = report.headline(shipped_none)
    assert text.startswith("Keep all invoice-extraction requests on Opus 5.5 for now")
    assert held in text and "fitted on all 150 requests it routes none of them" in text
    no_signal = _decided(envelope, "keep_no_signal", None, 0)
    assert "not clearly better than sending a random" in report.headline(no_signal)
    for keep in (shipped_none, no_signal):
        assert report.caution(keep) is None and not report.routes_anything(keep)
        assert report.shipped_line(keep).startswith("route.json never routes")
    no_threshold = _decided(envelope, "keep_no_threshold", None, 0)
    assert "no threshold kept held-out quality at 90%" in report.headline(no_threshold)


def test_decision_and_shipped_threshold_cannot_disagree(envelope):
    with pytest.raises(ValidationError, match="disagrees"):
        _decided(envelope, "route", None, 0)  # recommends routing, file never routes
    with pytest.raises(ValidationError, match="disagrees"):
        _decided(envelope, "route", 0.9, 0)  # threshold above every labelled request
    with pytest.raises(ValidationError, match="disagrees"):
        _decided(envelope, "keep_no_signal", envelope.threshold, envelope.shipped.routed)
    with pytest.raises(ValidationError, match="disagrees"):
        _decided(envelope, "route_all", 0.3, envelope.shipped.routed)


def test_shipped_line_sits_next_to_the_held_out_share(envelope):
    line = report.shipped_line(envelope)
    s = envelope.shipped
    assert f"route.json sends {s.share_routed:.0%} of the 150 labelled requests" in line
    assert f"held out: {envelope.cv.point.share_routed:.0%}" in line


def test_caution_when_held_out_quality_misses_the_bar(envelope):
    low = _with_point(envelope, quality=wilson_interval(170, 200))  # 85% < 90%
    assert "below your 90% bar" in report.caution(low)
    wide = _with_point(envelope, quality=wilson_interval(92, 100))  # 92%, low end < 90%
    assert "reaches down to" in report.caution(wide)
    solid = _with_point(envelope, quality=wilson_interval(990, 1000))
    assert report.caution(solid) is None


def test_chart_stays_inside_its_frame(envelope):
    chart = build_route_chart(envelope.cv)
    fr = chart.frame
    assert {m.role for m in chart.marks} == {"router", "oracle", "all", "none"}
    for m in chart.marks:
        assert fr.left <= m.x <= fr.right and fr.top <= m.y <= fr.bottom
    x1, y1, x2, y2 = chart.no_skill  # random routing: from route nothing to route everything
    role = {m.role: m for m in chart.marks}
    assert (x1, y1) == (role["none"].x, role["none"].y)
    assert (x2, y2) == (role["all"].x, role["all"].y)
    router = next(m for m in chart.marks if m.role == "router")
    assert router.y_high <= router.y <= router.y_low
    for pair in chart.path.split():
        x, y = (float(v) for v in pair.split(","))
        assert fr.left <= x <= fr.right and fr.top <= y <= fr.bottom


def test_reports_render_and_write(tmp_path, envelope):
    paths = report.write_route_reports(envelope, tmp_path)
    md = paths.md.read_text(encoding="utf-8")
    html = paths.html.read_text(encoding="utf-8")
    headline = report.headline(envelope)
    assert f"**{headline}.**" in md
    assert headline in html.replace("&#34;", '"')
    for needle in (
        "Routing compared",
        "The data",
        "How to use it",
        "Limits",
        "Random, same share",
        "Signal check",
        "better than random",
        "Prompt version: none recorded",
        report.shipped_line(envelope),
    ):
        assert needle in md and needle in html, needle
    assert 'class="noskill"' in html
    assert "from triage.route import choose, load_route, request_text" in md
    assert "150 (" in md  # the label counts
