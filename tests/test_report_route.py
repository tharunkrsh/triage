"""The route report: plain-English headline, caution, chart and both formats."""

import pytest

from tests.route_fakes import route_data, synthetic_requests
from triage.report import route as report
from triage.report.route_charts import build_route_chart
from triage.route.evaluate import train_route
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


def test_headline_when_nothing_is_routed(envelope):
    none = envelope.model_copy(update={"threshold": None})
    text = report.headline(none)
    assert text.startswith("Keep all invoice-extraction requests on Opus 5.5")
    assert report.caution(none) is None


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
    for needle in ("Routing compared", "The data", "How to use it", "Limits"):
        assert needle in md and needle in html
    assert "from triage.route import choose, load_route, request_text" in md
    assert "150 (" in md  # the label counts
