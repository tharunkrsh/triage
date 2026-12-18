"""Audit report charts, readable tables and aliases (geometry + rendered output)."""

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from tests.conftest import AUDIT_FIXTURES
from triage.audit import run_audit
from triage.audit.models import Seen, SpendShare, TimeBucket
from triage.ingest import load
from triage.report.audit import render_html, render_markdown
from triage.report.audit_charts import (
    bucket_label,
    build_pie,
    build_timeline,
    family_slots,
    nice_ceiling,
)
from triage.report.format import span

T0 = datetime(2026, 11, 18, 9, 0, tzinfo=UTC)


def share(key: str, spend: float, total: float) -> SpendShare:
    return SpendShare(key=key, spend=Decimal(str(spend)), share=spend / total)


# ================================================================ pie


def test_family_colours_are_fixed_not_ranked():
    assert family_slots(["haiku", "opus"]) == {"haiku": 3, "opus": 1}
    assert family_slots(["zeta", "opus", "beta"]) == {"zeta": 6, "opus": 1, "beta": 7}


def test_family_slots_overflow_to_neutral():
    extra = [f"x{i}" for i in range(5)]
    slots = family_slots(extra)
    assert list(slots.values()) == [6, 7, 8, 0, 0]


def test_donut_slices_cover_the_ring_largest_first_from_twelve_oclock():
    pie = build_pie([share("sonnet", 20, 100), share("opus", 75, 100), share("haiku", 5, 100)])
    assert pie is not None
    assert [s.name for s in pie.slices] == ["Opus", "Sonnet", "Haiku"]  # sorted by spend
    assert sum(s.share for s in pie.slices) == pytest.approx(1.0)
    assert all(s.show_label for s in pie.slices)  # each labelled beside its slice
    assert pie.legend == []  # so no legend box
    assert all(s.path.startswith("M ") and s.path.endswith(" Z") for s in pie.slices)
    # The large-arc flag is set only for the slice over half the ring (outer then inner arc).
    assert " 0 1 1 " in pie.slices[0].path and " 0 1 0 " in pie.slices[0].path
    assert " 0 0 1 " in pie.slices[1].path
    # Opus starts at 12 o'clock: its outer arc begins straight above the centre.
    x0, y0 = (float(v) for v in pie.slices[0].path.split()[1:3])
    assert x0 == pytest.approx(pie.cx) and y0 == pytest.approx(pie.cy - pie.radius, abs=1)
    assert 0.55 <= pie.inner / pie.radius <= 0.65
    assert pie.total == Decimal(100)


def test_callouts_sit_outside_the_ring_and_do_not_overlap():
    pie = build_pie([share("opus", 50, 100), share("sonnet", 46, 100), share("haiku", 4, 100)])
    assert pie is not None
    for s in pie.slices:
        assert abs(s.label_x - pie.cx) > pie.radius  # beside the ring, not on it
    left = sorted(s.label_y for s in pie.slices if s.anchor == "end")
    right = sorted(s.label_y for s in pie.slices if s.anchor == "start")
    for ys in (left, right):
        assert all(b - a >= 40 for a, b in zip(ys, ys[1:], strict=False))


def test_tiny_slices_go_to_the_legend_instead():
    pie = build_pie([share("opus", 99, 100), share("haiku", 1, 100)])
    assert pie is not None
    assert [s.show_label for s in pie.slices] == [True, False]
    assert [item.name for item in pie.legend] == ["Haiku"]


def test_single_family_is_a_full_ring():
    pie = build_pie([share("opus", 10, 10)])
    assert pie is not None and pie.slices[0].path == "" and pie.slices[0].leader == ""


def test_pie_skips_zero_spend():
    assert build_pie([]) is None
    assert build_pie([SpendShare(key="opus", spend=Decimal(0), share=0.0)]) is None


# ================================================================ timeline


def bucket(start: datetime, family: str, spend: float) -> TimeBucket:
    return TimeBucket(start=start, family=family, spend=Decimal(str(spend)))


def test_timeline_fills_empty_buckets_and_stacks_by_family():
    t = build_timeline(
        [
            bucket(T0, "sonnet", 2),
            bucket(T0, "opus", 3),
            bucket(T0 + timedelta(days=2), "opus", 1),
        ],
        "day",
    )
    assert t is not None
    assert [b.label for b in t.bars] == ["18 Nov", "19 Nov", "20 Nov"]
    first = t.bars[0]
    assert [s.name for s in first.segments] == ["Opus", "Sonnet"]  # fixed stack order
    assert first.total == Decimal(5)
    assert first.segments[0].y > first.segments[1].y  # Opus sits at the bottom
    assert t.bars[1].segments == []
    assert t.y_ticks[-1].label == "$5"


def test_timeline_x_labels_are_thinned():
    buckets = [bucket(T0 + timedelta(hours=h), "opus", 1) for h in range(48)]
    t = build_timeline(buckets, "hour")
    assert t is not None and len(t.bars) == 48 and len(t.x_ticks) <= 8


def test_timeline_empty():
    assert build_timeline([], "day") is None


@pytest.mark.parametrize(
    ("value", "expected"), [(0, 1), (57, 60), (101, 150), (0.4, 0.4), (1000, 1000)]
)
def test_nice_ceiling(value, expected):
    assert nice_ceiling(value) == pytest.approx(expected)
    assert math.isfinite(nice_ceiling(value))


def test_bucket_labels():
    assert bucket_label(T0, "hour") == "18 Nov 09:00"
    assert bucket_label(T0, "day") == "18 Nov"
    assert bucket_label(T0, "week") == "w/c 18 Nov"


# ================================================================ time spans


def test_span_formats():
    assert span(Seen()) == "–"
    assert span(Seen(first=T0, last=T0, peak_hour=9)) == "18 Nov 2026 09:00 UTC"
    assert span(Seen(first=T0, last=T0 + timedelta(days=6), peak_hour=14)) == (
        "18–24 Nov 2026 · peak 14:00 UTC"
    )
    assert span(Seen(first=T0, last=T0 + timedelta(days=20))) == "18 Nov – 8 Dec 2026"


# ================================================================ rendered reports


@pytest.fixture
def bleed_result(m3_table):
    return run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, m3_table)


def test_html_has_charts_actions_and_collapsed_details(bleed_result):
    html = render_html(bleed_result)
    assert "<h2>Top actions</h2>" in html
    assert 'aria-label="Spend by model family"' in html
    assert 'aria-label="Spend per hour, stacked by model family"' in html
    assert "<details>" in html and "Show 1 request</summary>" in html
    assert "<h3>By API key</h3>" in html


def test_markdown_has_mermaid_pie(bleed_result):
    md = render_markdown(bleed_result)
    assert "```mermaid\npie showData" in md
    assert '"Test-flat" :' in md


def test_alias_tip_only_for_opaque_ids(m3_table):
    records = load(AUDIT_FIXTURES / "bleed.jsonl").records
    assert "--aliases" not in render_html(run_audit(records, m3_table))  # key_a is readable
    opaque = [
        r.model_copy(update={"api_key_id": "apikey_01sKmKEzqRafckBT8bFiN9DY"}) for r in records
    ]
    html = render_html(run_audit(opaque, m3_table))
    assert "--aliases" in html and "apikey_…N9DY" in html


def test_aliases_shown_in_report(m3_table):
    records = load(AUDIT_FIXTURES / "bleed.jsonl").records
    md = render_markdown(run_audit(records, m3_table, {"key_a": "Prod backend"}))
    assert "| Prod backend |" in md


def test_html_header_has_inline_logo_and_section_nav(bleed_result):
    html = render_html(bleed_result)
    assert '<svg class="logo"' in html and ">triage</text>" in html
    assert "<img" not in html  # the logo is inline: the report stays one self-contained file
    for anchor in ("#summary", "#actions", "#findings", "#spend"):
        assert f'href="{anchor}"' in html
        assert f'id="{anchor[1:]}"' in html


def test_header_shows_title_and_date_and_source_sits_at_the_bottom(m3_table):
    records = load(AUDIT_FIXTURES / "bleed.jsonl").records
    result = run_audit(records, m3_table)
    for text in (
        render_html(result, source="usage.jsonl"),
        render_markdown(result, source="usage.jsonl"),
    ):
        assert "Where does your Claude API spend go?" in text
        assert "Generated" not in text and "times in UTC" not in text
        assert text.rindex("usage.jsonl") > text.index("Spend concentration")


def test_priority_tier_is_a_footnote(m3_table):
    records = [rec_priority() for _ in range(2)]
    for text in (
        render_html(run_audit(records, m3_table)),
        render_markdown(run_audit(records, m3_table)),
    ):
        note = text.index("tokens ran on Priority Tier")
        assert note > text.index("Spend concentration")
        assert "Priority Tier</h2>" not in text and "## Priority Tier" not in text


def test_no_priority_note_without_priority_usage(m3_table):
    result = run_audit(load(AUDIT_FIXTURES / "clean.jsonl").records, m3_table)
    assert result.priority.rows == 0
    assert "ran on Priority Tier" not in render_html(result)


def test_priority_note_singular(m3_table):
    assert "(1 row)" in render_html(run_audit([rec_priority()], m3_table))


def rec_priority():
    from triage.models import UsageRecord

    return UsageRecord(model="test-flat", input_tokens=1_000, service_tier="priority")
