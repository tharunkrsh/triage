# triage — System Architecture

## 1. Tech Stack
- **Language & Packaging:** Python 3.12+, `uv`
- **CLI:** `typer` + `rich` (terminal tables/progress)
- **Validation:** `pydantic` v2
- **Analytics Engine:** `duckdb` (in-memory / ephemeral `.duckdb` file)
- **API Client:** `anthropic` official Python SDK (Batch API)
- **Reporting:** `jinja2` (self-contained HTML + Markdown templates)
- **Config:** `pyyaml` (`pricing.yaml`)
- **Quality:** `pytest`, `ruff`
- **Router (optional extra `route`):** `scikit-learn` + `numpy` for training only; the runtime
  that reads `route.json` is plain Python, and core triage never imports scikit-learn

## 2. Directory Layout
```text
triage/
├── pyproject.toml
├── pricing.yaml                 # Single source of truth for Anthropic pricing
├── action.yml                   # GitHub Action: composite `triage simulate` CI gate
├── SPEC.md
├── ARCHITECTURE.md
├── CLAUDE.md
├── src/
│   └── triage/
│       ├── __init__.py
│       ├── cli/                 # Typer entrypoint, one module per command
│       │   ├── __init__.py      # `app` and the `run` console script
│       │   ├── _app.py          # The Typer app and --version
│       │   ├── _common.py       # Shared options, error and warning output
│       │   ├── ingest.py        # `triage ingest`
│       │   ├── audit.py         # `triage audit` (incl. the --max-* CI gate)
│       │   ├── simulate.py      # `triage simulate`: flags, confirm, output, exit codes
│       │   ├── route.py         # `triage route`: learn a router from a saved run (exit 2 = too few labels)
│       │   └── tables.py        # Rich tables for all three commands
│       ├── models.py            # Canonical Pydantic schemas
│       ├── pricing.py           # Loads pricing.yaml + cost calculation logic
│       ├── db.py                # UsageDb: in-memory DuckDB rows, USD and timestamp helpers
│       ├── usage_table.py       # load_usage: the priced `usage` table (audit + simulate --usage)
│       ├── ingest/
│       │   ├── __init__.py      # Format detection and `load` (file, folder or glob)
│       │   ├── base.py          # Adapter interface, result models and shared helpers
│       │   ├── paths.py         # Resolves a path argument into a set of input files
│       │   ├── jsonl.py         # Canonical JSONL usage reader (map_line)
│       │   ├── anthropic_csv.py # Anthropic Console export adapters (CSV and JSON)
│       │   └── claude_code.py   # Claude Code session logs, deduplicated across files
│       ├── audit/
│       │   ├── bleed.py         # run_audit: runs each finding over the usage table, assembles AuditResult
│       │   ├── caching.py       # Uncached repeated system prompts (SQL + mapping)
│       │   ├── cliff.py         # Long-context price cliff, per request and per feature
│       │   ├── max_tokens.py    # Bloated max_tokens, per request and per setting
│       │   ├── switch.py        # Cheaper-model switch candidates
│       │   ├── spend.py         # Totals, Priority Tier, concentration, spend over time
│       │   ├── actions.py       # Ranks the top actions from the findings
│       │   └── models.py        # Audit result schemas
│       ├── simulate/
│       │   ├── estimate.py      # Batch API spend estimate (shown before any paid call)
│       │   ├── batch.py         # Anthropic Batch API submission & polling
│       │   ├── replay_load.py   # Loads replay tasks (the simulate log format)
│       │   ├── eval_det.py      # Deterministic JSON/schema/tool-call checks
│       │   ├── eval_judge.py    # LLM-as-a-judge scorer
│       │   ├── stats.py         # Wilson score 95% confidence intervals
│       │   ├── summarize.py     # DuckDB aggregates per feature, prompt version and model
│       │   ├── run.py           # plan() offline, execute() with the client passed in
│       │   └── models.py        # Replay task and outcome schemas
│       ├── route/               # The learned router (`triage route`)
│       │   ├── __init__.py      # Re-exports the runtime: load_route, choose, request_text, score
│       │   ├── runtime.py       # Pure-Python scorer for route.json (stdlib only, vendorable)
│       │   ├── gateway.py       # Config lines for `triage route --gateway-config`
│       │   ├── data.py          # Labelled requests (one feature + prompt version); min-labels guard
│       │   ├── policy.py        # Threshold choice, routed quality (Wilson), cost, curve; plain Python
│       │   ├── signal.py        # No-skill baseline (random routing), signal test, AUC, decision
│       │   ├── models.py        # Metrics schemas and the versioned route.json envelope
│       │   ├── fit.py           # TF-IDF + numeric features + logistic regression (scikit-learn extra)
│       │   └── evaluate.py      # Stratified K-fold; thresholds chosen on training folds only
│       ├── ci/                  # Run by path from action.yml; never imports triage
│       │   ├── args.py          # Action inputs (env) → `triage simulate` argv, runs it, tees triage-ci.log
│       │   └── summary.py       # Job summary: gate verdict, next steps, summary table (stdlib only)
│       └── report/
│           ├── audit.py         # Audit report: render Markdown/HTML, write_audit_reports
│           ├── simulate.py      # Simulation report: render Markdown/HTML, write_simulation_reports
│           ├── format.py        # Pure formatters (usd, ci, span, ...) for reports and the CLI
│           ├── _jinja.py        # Jinja2 environments, filters and labels
│           ├── audit_charts.py  # Inline SVG pie and timeline for the audit report
│           ├── simulate_charts.py # Inline SVG cost vs pass-rate charts
│           ├── route.py         # Route report: headline, caution, Markdown/HTML writers
│           ├── route_charts.py  # Inline SVG share-routed vs quality curve
│           ├── saved_run.py     # open_run / run_tasks: a saved simulate run folder (report, route)
│           ├── json_out.py      # Versioned JSON envelopes (write and load)
│           ├── paths.py         # ReportPaths: the files one run writes
│           └── templates/
│               ├── report.html.j2
│               ├── report.md.j2
│               ├── simulate.html.j2
│               ├── simulate.md.j2
│               ├── route.html.j2
│               └── route.md.j2
├── examples/
│   └── github-workflow.yml      # Example workflow for the action (PR check + scheduled full run)
└── tests/
    ├── fixtures/                # Sample JSONL + Console CSV files
    └── ...
```

## 3. Layering

Imports only point down a layer, so packages never import each other in a circle:

```text
core (triage/*.py)  <-  ingest  <-  simulate  <-  audit, route  <-  report  <-  cli
ci: imports nothing from triage (the GitHub Action runs it by path)
```

- `ingest` reads usage logs only; the replay format belongs to `simulate` (`simulate/replay_load.py`).
- The priced usage table that `audit` and `simulate --usage` both query is core (`usage_table.py`).
- `tests/test_layering.py` enforces this, counting imports inside functions too.
