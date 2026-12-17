"""SVG geometry for the per-feature quality-vs-cost charts (`report/simulate_charts.py`)."""

import itertools
from decimal import Decimal

import pytest

from tests.simulate_fakes import make_outcome
from triage.report import simulate_charts as charts
from triage.report.simulate import render_html
from triage.simulate.summarize import summarize_simulation

FRAME = charts.FRAME


def point(model="m", *, cost="1", rate=0.9, low=0.8, high=0.95, n=50, verdict="holds"):
    return charts.Point(
        model=model,
        text=model,
        verdict=verdict,
        cost=Decimal(cost),
        rate=rate,
        low=low,
        high=high,
        n=n,
    )


def chart(*points, current="2", bar=0.9):
    return charts.build_chart(
        points,
        current_cost=None if current is None else Decimal(current),
        current_text="Now: Opus 5",
        bar=bar,
    )


CASES = {
    "top-and-bottom": [
        point("a", rate=1.0, low=0.9, high=1.0),
        point("b", rate=0.0, low=0.0, high=0.1),
    ],
    "free": [point("a", cost="0"), point("b", cost="0")],
    "identical": [point("a"), point("b")],
    "dearer-than-current": [point("a", cost="5")],
    "crowded-long-names": [
        point(f"a-very-long-model-name-{i}", cost="1", rate=0.9) for i in range(4)
    ],
}


@pytest.mark.parametrize("points", CASES.values(), ids=CASES.keys())
def test_marks_stay_inside_the_plot(points):
    c = chart(*points)

    for m in c.marks:
        assert FRAME.left < m.x < FRAME.right
        for y in (m.y, m.y_low, m.y_high):
            assert FRAME.top <= y <= FRAME.bottom
        assert m.y_high <= m.y <= m.y_low  # the range bar spans the dot


@pytest.mark.parametrize("points", CASES.values(), ids=CASES.keys())
def test_labels_stay_inside_the_plot(points):
    c = chart(*points)

    for m in c.marks:
        box = charts.label_box(m.label, m.text)
        assert box.x0 >= FRAME.left and box.x1 <= FRAME.right
        assert box.y0 >= FRAME.top and box.y1 <= FRAME.bottom


def test_short_labels_avoid_dots_and_each_other():
    c = chart(
        point("a", cost="1", rate=0.5), point("b", cost="1.1", rate=0.55), point("c", cost="3")
    )

    boxes = [charts.label_box(m.label, m.text) for m in c.marks]
    dots = [
        charts._Box(
            m.x - charts.RADIUS, m.y - charts.RADIUS, m.x + charts.RADIUS, m.y + charts.RADIUS
        )
        for m in c.marks
    ]
    for a, b in itertools.combinations(boxes, 2):
        assert not a.overlaps(b)
    assert not any(box.overlaps(dot) for box in boxes for dot in dots)


def test_cost_runs_right_and_quality_runs_up():
    c = chart(point("cheap", cost="1", rate=0.5), point("dear", cost="3", rate=0.95))
    cheap, dear = c.marks

    assert cheap.x < dear.x
    assert cheap.y > dear.y  # SVG y grows downward


def test_current_model_line_sits_at_its_cost():
    c = chart(point("a", cost="1"), current="4")

    assert c.current_x is not None
    assert c.marks[0].x < c.current_x < FRAME.right
    assert c.current_text == "Now: Opus 5"
    assert chart(point("a"), current=None).current_x is None


@pytest.mark.parametrize("bar", [0.8, 0.9, 0.95])
def test_safe_zone_starts_at_the_bar(bar):
    c = chart(point(), bar=bar)

    assert c.safe_y == FRAME.y(bar)
    assert f"{bar:.0%}" in c.safe_text


def test_x_axis_starts_at_zero_and_covers_every_cost():
    c = chart(point(cost="0.4"), current="2.6")

    assert c.x_ticks[0].text == "$0"
    assert float(c.x_ticks[-1].text.lstrip("$")) >= 2.6


@pytest.mark.parametrize(("n", "dashed"), [(4, True), (5, False)])
def test_ranges_from_few_requests_are_marked_for_dashing(n, dashed):
    assert chart(point(n=n)).marks[0].low_n is dashed


def test_logged_model_text_from_the_input_file_is_escaped():
    outcomes = [make_outcome("t1", det=True, feature="<b>f</b>")]
    result = summarize_simulation(
        outcomes,
        targets=["claude-sonnet-5-5"],
        logged_models={("<b>f</b>", "v1"): "<script>x</script>"},
    )

    html = render_html(result, outcomes)

    assert "<script>x" not in html and "&lt;script&gt;x" in html
