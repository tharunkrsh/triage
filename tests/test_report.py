"""Milestone 3 Jinja2 audit report: Markdown + self-contained HTML."""

import re
import tomllib
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tests.conftest import AUDIT_FIXTURES
from triage.audit import run_audit
from triage.ingest import load
from triage.models import UsageRecord
from triage.report.audit import render_html, render_markdown, write_audit_reports
from triage.report.json_out import load_audit

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "triage" / "report" / "templates"
_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "wbr",
}


class _TagBalance(HTMLParser):
    """Minimal well-formedness check: every non-void element is closed in order."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.seen: set[str] = set()

    def handle_starttag(self, tag, attrs):
        self.seen.add(tag)
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self.stack[-3:]})")
        else:
            self.stack.pop()


def assert_valid_html(html: str) -> _TagBalance:
    assert html.lstrip().lower().startswith("<!doctype html>")
    parser = _TagBalance()
    parser.feed(html)
    parser.close()
    assert parser.errors == []
    assert parser.stack == []
    assert {"html", "head", "body", "title", "style"} <= parser.seen
    return parser


def assert_self_contained(html: str) -> None:
    assert not re.search(r"<link\b", html, re.I)
    assert not re.search(r"<script[^>]*\bsrc=", html, re.I)
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html, re.I)
    assert "@import" not in html


def assert_valid_markdown_tables(md: str) -> int:
    """Each table: header row, `|---|` separator, rows with a matching column count."""
    tables = 0
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if not re.fullmatch(r"\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*", line):
            continue
        tables += 1
        width = lines[i - 1].strip().strip("|").count("|")
        j = i + 1
        while j < len(lines) and lines[j].strip().startswith("|"):
            assert lines[j].strip().strip("|").count("|") == width, lines[j]
            j += 1
    return tables


@pytest.fixture
def bleed_result(m3_table):
    return run_audit(load(AUDIT_FIXTURES / "bleed.jsonl").records, m3_table)


@pytest.fixture
def empty_result(m3_table):
    return run_audit([], m3_table)


# ---------------------------------------------------------------- packaging


def test_templates_exist():
    assert (TEMPLATES / "report.html.j2").is_file()
    assert (TEMPLATES / "report.md.j2").is_file()


def test_dependencies_declared():
    pyproject = tomllib.loads((TEMPLATES.parents[3] / "pyproject.toml").read_text("utf-8"))
    deps = " ".join(pyproject["project"]["dependencies"]).lower()
    assert "duckdb" in deps
    assert "jinja2" in deps


# ---------------------------------------------------------------- markdown


def test_markdown_contents(bleed_result):
    md = render_markdown(bleed_result)
    assert md.lstrip().startswith("# ")
    assert "Total spend" in md
    assert "$1.75" in md
    # Priority Tier callout with token count.
    assert "Priority Tier" in md
    assert "550,000" in md
    # Each finding with USD savings.
    assert "sha256:repeat-a" in md and "$0.52" in md
    assert "req_cliff_over" in md and "$0.44" in md
    assert "req_bloated" in md
    assert "$0.96" in md  # total estimated savings
    # Concentration + offenders.
    assert "## Top actions" in md
    assert "key_a" in md and "ws_2" in md and "summarise" in md
    assert assert_valid_markdown_tables(md) >= 2


def test_markdown_empty_is_clean(empty_result):
    md = render_markdown(empty_result)
    assert "$0.00" in md
    assert "Nothing flagged" in md
    assert not re.search(r"(nan|inf|infinity)", md, re.I)  # no 0/0 artefacts
    assert_valid_markdown_tables(md)


def test_markdown_escapes_pipes_in_keys(m3_table):
    result = run_audit([UsageRecord(model="test-flat", input_tokens=1, feature="a|b")], m3_table)
    assert_valid_markdown_tables(render_markdown(result))


# ---------------------------------------------------------------- html


def test_html_contents(bleed_result):
    html = render_html(bleed_result)
    assert_valid_html(html)
    assert_self_contained(html)
    for needle in (
        "Total spend",
        "$1.75",
        "Priority Tier",
        "550,000",
        "sha256:repeat-a",
        "$0.52",
        "req_cliff_over",
        "$0.44",
        "req_bloated",
        "$0.96",
        "key_a",
        "ws_2",
    ):
        assert needle in html, needle
    assert "<table" in html


def test_html_empty_is_clean(empty_result):
    html = render_html(empty_result)
    assert_valid_html(html)
    assert_self_contained(html)
    assert "Nothing flagged" in html
    assert "$0.00" in html


def test_html_autoescapes_user_values(m3_table):
    r = UsageRecord(model="test-flat", input_tokens=1_000, feature="<script>alert(1)</script>")
    html = render_html(run_audit([r], m3_table))
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert_valid_html(html)


def test_write_audit_reports_writes_markdown_html_and_json(bleed_result, tmp_path):
    written = write_audit_reports(bleed_result, "bleed.jsonl", tmp_path)

    assert written == (
        tmp_path / "triage-audit.md",
        tmp_path / "triage-audit.html",
        tmp_path / "triage-audit.json",
    )
    markdown = written.md.read_text(encoding="utf-8")
    assert markdown.splitlines()[0] == render_markdown(bleed_result).splitlines()[0]
    assert_self_contained(written.html.read_text(encoding="utf-8"))
    assert load_audit(written.json) == bleed_result


def test_write_audit_reports_can_skip_json(bleed_result, tmp_path):
    written = write_audit_reports(bleed_result, "bleed.jsonl", tmp_path, json_output=False)

    assert written.json is None
    assert not (tmp_path / "triage-audit.json").exists()


def test_html_sections_collapse_and_script_stays_inline(bleed_result):
    html = render_html(bleed_result)
    parts = html.count('<details class="part"')
    assert parts >= 4  # the cheaper-model section only appears with candidates
    assert html.count("<summary><h2>") == parts
    assert "<script>" in html and not re.search(r"<script[^>]*\bsrc\s*=", html)


def test_audit_tables_drop_columns_that_repeat_on_every_row(bleed_result):
    html, md = render_html(bleed_result), render_markdown(bleed_result)

    for header in ("<th>When</th>", "<th>Used by</th>", "<th>Family</th>"):
        assert header not in html
    for header in ("| When |", "| Used by |", "| Family |"):
        assert header not in md
    assert_valid_markdown_tables(md)


def test_suggested_max_tokens_shows_only_when_a_row_can_be_lowered(bleed_result):
    html = render_html(bleed_result)
    any_lower = any(g.suggested_max_tokens for g in bleed_result.max_tokens_groups)

    assert ('<th class="num">Suggested</th>' in html) == any_lower
    assert "can't lower" not in html or any_lower


def test_top_action_figures_take_their_badge_colour(bleed_result):
    html = render_html(bleed_result)

    switch = [a for a in bleed_result.top_actions if a.detector == "model_switch"]
    if switch:
        assert '<td class="act d-model_switch">' in html
        assert '<strong class="fig">' in html  # e.g. "95% less"
    assert ".b-model_switch { color: var(--accent); }" in html  # like its summary tile
    assert ".b-uncached_repeat { color: var(--good); }" in html


def test_top_actions_show_the_current_price_of_the_affected_requests(bleed_result):
    html, md = render_html(bleed_result), render_markdown(bleed_result)

    assert '<th class="num">Current price</th>' in html and "| Current price |" in md
    assert '<th class="num">Requests</th><th class="num">Est. savings</th>' not in html
    for action in bleed_result.top_actions:
        assert action.current_cost is not None and action.current_cost >= action.estimated_savings


def test_both_reports_say_which_command_made_them(bleed_result):
    html = render_html(bleed_result)
    assert '<span class="kind kind-audit">triage audit</span>' in html.split("</header>")[0]
