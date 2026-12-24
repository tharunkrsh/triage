"""The README stays true to the CLI.

- Coverage: every option of every command has a row in the README's "Features and options"
  tables, and every flag in those tables exists on the commands the row names.
- Examples: every `triage ...` command in a README code block parses against the CLI (parse
  only: nothing runs, no files or network needed).
- Gateway guide: its log line ingests cleanly, its snippet runs and its TOML is what is printed.
- Links: every `#anchor` in the README, and every README anchor in `--help`, names a heading.
- Help: `--help` names values (`MODEL`, `N`) instead of Python types (`<bool>`, `<str>`).
"""

import json
import re
import shlex
import unicodedata
from pathlib import Path, PurePosixPath

import pytest
import yaml
from typer.main import get_command
from typer.testing import CliRunner

from triage.cli import app
from triage.ingest import load
from triage.route.gateway import gateway_config

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CLI = get_command(app)
GROUP = "triage"  # the top-level command, for --version
COMMANDS = {GROUP: CLI, **CLI.commands}

# Options Typer adds to every app; they need no Reference row.
UNDOCUMENTED = {"--help", "--install-completion", "--show-completion"}

# Reference headings whose tables document one command (tables with a "Commands" column say
# which commands each row is for instead).
SECTION_COMMAND = {
    "Report options": "report",
    "Audit options": "audit",
    "Simulate flags": "simulate",
    "Route options": "route",
}

FENCE = re.compile(
    r"^(?P<indent>[ \t]*)```(?P<lang>[\w-]*)\n(?P<body>.*?)^(?P=indent)```", re.M | re.S
)
FLAG = re.compile(r"`(-{1,2}[a-z][a-z0-9-]*)")


def _option_strings(command) -> set[str]:
    found = set()
    for param in command.params:
        if param.param_type_name == "option":
            found.update(param.opts, param.secondary_opts)
    return found - UNDOCUMENTED


def _section(text: str, start: str, end: str) -> str:
    begin = text.index(f"\n{start}\n")
    return text[begin : text.index(f"\n{end}\n", begin)]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def reference_rows() -> list[tuple[str, set[str], set[str]]]:
    """(heading, flags in the first cell, commands) for every option row in the Reference."""
    rows = []
    heading, header = "", []
    for line in _section(README, "## Features and options", "## Guides").splitlines():
        if line.startswith("#"):
            heading, header = line.lstrip("#").strip(), []
        elif line.startswith("|") and not header:
            header = _cells(line)
        elif not line.startswith("|"):
            header = []
        elif not set(line) <= set("|- "):
            cells = _cells(line)
            flags = set(FLAG.findall(cells[0]))
            if not flags:
                continue
            if "Commands" in header:
                commands = {c.strip() for c in cells[header.index("Commands")].split(",")}
            else:
                commands = {SECTION_COMMAND[heading]}
            rows.append((heading, flags, commands))
    return rows


ROWS = reference_rows()


@pytest.mark.parametrize("name", sorted(COMMANDS))
def test_every_option_has_a_reference_row(name):
    documented = {flag for _, flags, commands in ROWS if name in commands for flag in flags}
    missing = _option_strings(COMMANDS[name]) - documented
    assert not missing, f"`{name}` options with no row in README 'Features and options': {missing}"


def test_every_reference_flag_exists_on_its_commands():
    assert len(ROWS) > 30  # the parser found the tables
    for heading, flags, commands in ROWS:
        for name in commands:
            assert name in COMMANDS, f"{heading}: no command {name!r}"
            unknown = flags - _option_strings(COMMANDS[name])
            assert not unknown, f"{heading}: {unknown} are not options of `{name}`"


# ------------------------------------------------------------------------------- examples


def readme_commands() -> list[str]:
    """Every triage command line in a README code block, without its `uv run` prefix."""
    found = []
    for block in FENCE.finditer(README):
        lines = [line.strip() for line in block["body"].splitlines()]
        for line in lines:
            if block["lang"] == "text":  # output, except the commands shown after a `$`
                line = line[2:] if line.startswith("$ ") else ""
            elif block["lang"] == "yaml":
                line = line.removeprefix("run: ")
            line = line.removeprefix("uv run ")
            if line.startswith("triage ") or line == "triage":
                found.append(line)
    return found


def parse(argv: list[str]) -> None:
    """Parse one command line against the CLI the way `triage` would, without running it."""
    try:
        if argv and not argv[0].startswith("-"):
            name, *rest = argv
            assert name in CLI.commands, f"unknown command {name!r}"
            CLI.commands[name].make_context(name, rest)
        else:
            CLI.make_context(GROUP, argv)
    except Exception as exc:  # --help and --version end parsing with a clean exit
        if getattr(exc, "exit_code", None) != 0:
            raise


EXAMPLES = readme_commands()


def test_readme_has_examples():
    assert len(EXAMPLES) > 20


@pytest.mark.parametrize("line", EXAMPLES)
def test_readme_example_parses(line):
    parse(shlex.split(line, comments=True)[1:])


def test_parse_rejects_a_bad_example():
    with pytest.raises(Exception, match="--no-such-flag"):
        parse(["audit", "logs/", "--no-such-flag"])


# ------------------------------------------------------------------------- the gateway guide


def _gateway_block(lang: str) -> str:
    guide = _section(README, "### Use triage with a gateway", "## Input format")
    return next(block["body"] for block in FENCE.finditer(guide) if block["lang"] == lang)


def test_gateway_guide_log_line_is_clean_to_ingest(tmp_path):
    log = tmp_path / "log.jsonl"
    log.write_text(_gateway_block("json"), encoding="utf-8")
    result = load(log, strict=True)
    assert result.issues == []
    record = result.records[0]
    assert record.workspace_id == "acme" and record.feature == "ticket-routing"


def test_gateway_guide_shows_what_the_flag_prints():
    printed = gateway_config("ticket-routing", PurePosixPath("reports/route.json"))
    assert _gateway_block("toml") == printed + "\n"


def test_gateway_guide_snippet_routes_only_matching_requests(tmp_path, monkeypatch):
    shipped = ROOT / "examples/workloads/support-tickets/route-haiku-5-5/route.json"
    route = {**json.loads(shipped.read_text(encoding="utf-8")), "threshold": 0.0}  # routes all
    (tmp_path / "route.json").write_text(json.dumps(route), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code: dict = {}
    exec(_gateway_block("python"), code)
    messages = [{"role": "user", "content": "Where is my order?"}]
    pick = code["pick_model"]
    assert pick("claude-opus-5-5", "ticket-routing", messages) == "claude-haiku-5-5"
    assert pick("claude-opus-5-5", "another-feature", messages) == "claude-opus-5-5"
    assert pick("claude-sonnet-5-5", "ticket-routing", messages) == "claude-sonnet-5-5"


# ---------------------------------------------------------------------------------- links


def _slug(heading: str) -> str:
    """GitHub's heading anchor: lower case, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).strip().lower()
    kept = "".join(ch for ch in text if ch in " -_" or unicodedata.category(ch)[0] in "LN")
    return kept.replace(" ", "-")


def anchors() -> set[str]:
    prose = FENCE.sub("", README)
    seen: dict[str, int] = {}
    found = set()
    for match in re.finditer(r"^#{1,6} (.+)$", prose, flags=re.M):
        slug = _slug(match[1])
        found.add(slug if slug not in seen else f"{slug}-{seen[slug]}")
        seen[slug] = seen.get(slug, 0) + 1
    return found


def test_every_readme_anchor_link_resolves():
    links = set(re.findall(r"\]\(#([^)]+)\)", README))
    assert links, "no anchor links found"
    assert not links - anchors(), f"broken README links: {links - anchors()}"


def test_help_links_into_the_readme_resolve():
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src/triage/cli").glob("*.py"))
    links = set(re.findall(r"github\.com/tharunkrsh/triage#([\w-]+)", source))
    assert len(links) >= 5
    assert not links - anchors(), f"--help links to missing README headings: {links - anchors()}"


# ----------------------------------------------------------------------------- the action


def test_readme_lists_every_action_input():
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    table = _section(README, "#### GitHub Action inputs", "## Guides")
    listed = set(re.findall(r"^\| `([\w-]+)` \|", table, flags=re.M))
    assert listed == set(action["inputs"])


# ----------------------------------------------------------------------------------- help

TYPE_LABELS = re.compile(r"<(bool|str|int|float|path|list)[^>]*>")


@pytest.mark.parametrize("name", sorted(COMMANDS))
def test_help_names_values_instead_of_types(name):
    args = ["--help"] if name == GROUP else [name, "--help"]
    result = CliRunner().invoke(app, args, env={"COLUMNS": "100"})
    assert result.exit_code == 0
    assert not TYPE_LABELS.search(result.output), result.output
    assert "Examples" in result.output
