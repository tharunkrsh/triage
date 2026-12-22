"""The GitHub Action's job summary, built from a real report and the run log."""

from pathlib import Path

from triage.ci import summary

REPORT = (
    Path(__file__).resolve().parents[1]
    / "examples/workloads/support-tickets/report/triage-simulate.md"
).read_text(encoding="utf-8")
FAILED_LOG = (
    "Simulation results\n"
    "\x1b[31mbelow --min-pass-rate:\x1b[0m claude-haiku-5-5 pass rate 0.607 < 0.9\n"
    "below --min-pass-rate: claude-sonnet-5-5 pass rate 0.647 < 0.9\n"
)


def build(outcome="success", report=REPORT, log=""):
    return summary.build_summary(
        outcome=outcome, bar="0.9", report=report, log=log, artifact="triage-pr-check"
    )


def test_passed_gate_leads_with_the_verdict_then_next_steps_and_summary():
    text = build()
    lines = text.splitlines()
    assert lines[0] == "### triage simulate gate"
    assert lines[2].startswith("**Gate passed.**")
    assert text.index("#### What to do next") < text.index("#### Summary")
    assert "- **Keep ticket-routing on Opus 5.5.** No cheaper model reached your 90% bar:" in text
    assert "| Requests tested | 300 |" in text
    assert "`triage-pr-check` artifact" in text


def test_summary_is_short():
    text = build(outcome="failure", log=FAILED_LOG)
    assert len(text.splitlines()) < 30
    assert "## Insights" not in text and "Most expensive" not in text
    assert "cache_control" not in text  # code blocks stay in the full report


def test_failed_gate_lists_each_model_below_the_bar_without_colour_codes():
    text = build(outcome="failure", log=FAILED_LOG)
    assert "**Gate failed.** Below the 0.9 bar" in text
    assert "- `claude-haiku-5-5 pass rate 0.607 < 0.9`" in text
    assert "- `claude-sonnet-5-5 pass rate 0.647 < 0.9`" in text
    assert "\x1b" not in text


def test_too_few_tested_fails_the_gate_with_how_many_are_needed():
    log = (
        "\x1b[31mtoo few tested:\x1b[0m claude-haiku-5-5 (2 of 20): grade at least 20 requests\n"
        + FAILED_LOG.splitlines()[2]
        + "\n"
    )
    text = summary.build_summary(
        outcome="failure", bar="0.9", report=None, log=log, artifact="a", least="20"
    )
    assert "**Gate failed.**" in text
    assert "Too few tested (it needs at least 20 graded requests):" in text
    assert "- `claude-haiku-5-5 (2 of 20): grade at least 20 requests`" in text
    assert "Below the 0.9 bar:" in text
    assert "- `claude-sonnet-5-5 pass rate 0.647 < 0.9`" in text
    assert "\x1b" not in text


def test_passed_gate_names_the_minimum_requests():
    text = summary.build_summary(
        outcome="success", bar="0.9", report=None, log="", artifact="a", least="50"
    )
    assert "on at least 50 graded requests" in text


def test_main_reads_the_minimum_from_the_action_input(tmp_path, capsysbinary):
    env = {
        "TRIAGE_ACTION_OUTCOME": "success",
        "TRIAGE_ACTION_MIN_REQUESTS": "30",
        "TRIAGE_ACTION_OUTPUT_DIR": str(tmp_path / "missing"),
    }
    assert summary.main(env) == 0
    assert b"on at least 30 graded requests" in capsysbinary.readouterr().out


def test_a_failure_without_gate_lines_is_an_error_not_a_gate_verdict():
    text = build(outcome="failure", report=None, log="replay failed: bad request\n")
    assert "failed before the gate was checked" in text
    assert "What to do next" not in text and "artifact" not in text


def test_skipped_and_cancelled_runs():
    assert "did not run" in build(outcome="skipped", report=None)
    assert "cancelled" in build(outcome="cancelled", report=None)


def test_long_steps_are_cut_to_their_first_sentence_and_a_limit():
    report = "## What to do next\n\n**Do it.** " + "word " * 100 + "\n\n## Summary\n"
    (bullet,) = summary.next_steps(report)
    assert bullet.endswith("...")
    assert len(bullet) <= len("- **Do it.** ") + summary.MAX_STEP_CHARS


def test_main_appends_to_the_step_summary(tmp_path):
    out = tmp_path / "reports"
    out.mkdir()
    (out / summary.REPORT_NAME).write_text(REPORT, encoding="utf-8")
    (out / summary.LOG_NAME).write_text(FAILED_LOG, encoding="utf-8")
    target = tmp_path / "step-summary.md"
    target.write_text("earlier step\n", encoding="utf-8")
    code = summary.main(
        {
            "TRIAGE_ACTION_OUTPUT_DIR": str(out),
            "TRIAGE_ACTION_OUTCOME": "failure",
            "TRIAGE_ACTION_MIN_PASS_RATE": "0.9",
            "GITHUB_STEP_SUMMARY": str(target),
        }
    )
    assert code == 0
    text = target.read_text(encoding="utf-8")
    assert text.startswith("earlier step\n### triage simulate gate")
    assert "claude-haiku-5-5 pass rate 0.607" in text
    assert "`triage-reports` artifact" in text  # the default artifact name


def test_main_without_a_report_folder_still_succeeds(tmp_path, capsysbinary):
    code = summary.main(
        {"TRIAGE_ACTION_OUTPUT_DIR": str(tmp_path / "missing"), "TRIAGE_ACTION_OUTCOME": ""}
    )
    assert code == 0
    assert b"did not run" in capsysbinary.readouterr().out
