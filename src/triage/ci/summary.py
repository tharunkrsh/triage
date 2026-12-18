"""The GitHub Action's job summary: the gate verdict, then the report's next steps and summary.

Reads `triage-simulate.md` and the run log `triage-ci.log` from the output folder and appends
a short Markdown block to `$GITHUB_STEP_SUMMARY`. The full reports stay in the artifact. The
action runs it by path after every run, pass or fail; it never fails the job itself.

Standard library only, so it runs even when installing triage failed.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

REPORT_NAME = "triage-simulate.md"
LOG_NAME = "triage-ci.log"  # written by args.py
BELOW = "below --min-pass-rate:"
MAX_STEP_CHARS = 220

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_STEP = re.compile(r"^\*\*(?P<title>.+?)\*\*\s*(?P<body>.*)$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def section(markdown: str, heading: str) -> list[str]:
    """The lines under `## heading`, up to the next `## ` heading."""
    lines = markdown.splitlines()
    try:
        start = lines.index(f"## {heading}") + 1
    except ValueError:
        return []
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start:end]


def next_steps(markdown: str) -> list[str]:
    """One bullet per "What to do next" step: its bold title and the first sentence after."""
    bullets = []
    for line in section(markdown, "What to do next"):
        if match := _STEP.match(line.strip()):
            first = _SENTENCE_END.split(match["body"], maxsplit=1)[0]
            if len(first) > MAX_STEP_CHARS:
                first = first[: MAX_STEP_CHARS - 3].rstrip() + "..."
            bullets.append(f"- **{match['title']}** {first}".rstrip())
    return bullets


def summary_table(markdown: str) -> list[str]:
    return [line for line in section(markdown, "Summary") if line.startswith("|")]


def below_lines(log: str) -> list[str]:
    """The models the gate failed, as triage printed them."""
    lines = (_ANSI.sub("", line).strip() for line in log.splitlines())
    return [line.removeprefix(BELOW).strip() for line in lines if line.startswith(BELOW)]


def verdict(outcome: str, bar: str, below: list[str]) -> list[str]:
    if outcome == "success":
        return [f"**Gate passed.** Every tested model's 95% lower bound is at least {bar}."]
    if outcome == "failure" and below:
        return [
            f"**Gate failed.** Below the {bar} bar (95% lower bound):",
            "",
            *(f"- `{line}`" for line in below),
        ]
    if outcome == "failure":
        return ["**triage failed before the gate was checked.** See the step log."]
    if outcome == "cancelled":
        return ["**Run cancelled.**"]
    return ["**triage did not run.** An earlier step failed; see the job log."]


def build_summary(*, outcome: str, bar: str, report: str | None, log: str, artifact: str) -> str:
    lines = ["### triage simulate gate", "", *verdict(outcome, bar, below_lines(log)), ""]
    if report:
        if steps := next_steps(report):
            lines += ["#### What to do next", "", *steps, ""]
        if table := summary_table(report):
            lines += ["#### Summary", "", *table, ""]
        lines.append(
            f"Full reports (Markdown, HTML, JSON and per-request results): "
            f"the `{artifact}` artifact."
        )
    return "\n".join(lines).rstrip() + "\n"


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    folder = Path(env.get("TRIAGE_ACTION_OUTPUT_DIR", "").strip() or "triage-reports")
    text = build_summary(
        outcome=env.get("TRIAGE_ACTION_OUTCOME", "").strip(),
        bar=env.get("TRIAGE_ACTION_MIN_PASS_RATE", "").strip() or "0.9",
        report=_read(folder / REPORT_NAME),
        log=_read(folder / LOG_NAME) or "",
        artifact=env.get("TRIAGE_ACTION_ARTIFACT", "").strip() or "triage-reports",
    )
    target = env.get("GITHUB_STEP_SUMMARY", "").strip()
    if not target:
        sys.stdout.buffer.write(text.encode("utf-8"))  # never the console's code page
        return 0
    try:
        with open(target, "a", encoding="utf-8") as summary:
            summary.write(text)
    except OSError as exc:
        print(f"::warning title=triage simulate gate::could not write the job summary: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
