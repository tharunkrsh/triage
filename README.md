<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img alt="triage" src="docs/logo-light.svg" width="260">
  </picture>
</h1>

**I wanted to cut my API spend, so I built a tool to test if a cheaper model could do the same work.**

[![Watch the 3-minute triage demo](docs/demo/demo-thumbnail.jpg)](https://tharunkrsh.github.io/media/triage-demo.mp4)

*Click to watch the 2-minute demo*

## The problem

Most apps on the Claude API send every request to one model, picked early and never
revisited. They also pay for waste nobody sees:

- the same long instructions resent with every request, without prompt caching
- `max_tokens` set far above what answers actually use
- requests that cross a long-context price tier

A smaller model is far cheaper (Haiku 5.5 costs a fortieth of Opus 5.5 per token), but
switching is a gamble. If answers get worse, you usually find out from your users.

## What triage does

It works from the logs your app already has. There is no proxy, SDK wrapper or hosted
service, and no change to your code.

- **`triage audit`: where does the money go?** It reads your usage logs, Anthropic Console
  exports or Claude Code session logs, and shows spend by model, feature and prompt, plus the
  fixes worth making first: repeated prompts sent uncached, oversized `max_tokens`, requests
  over a long-context price cliff, spend concentrated in one place. It runs offline, makes no
  API calls and never needs your prompt text.

- **`triage simulate`: can a cheaper model do this job?** It replays requests your app really
  sent on cheaper Claude models, and an AI judge that doesn't know which model wrote what
  compares each answer with your original model's. You get a pass or fail against a bar you
  set (90% by default), what the switch saves a month, and the one-line change to make it.
  It runs on the Message Batches API at half price, or in minutes with `--realtime`, and can
  gate a CI job.

- **`triage route`: switch some requests, not all.** From a simulate run, it learns which
  individual requests the cheaper model handles, checks that on requests it hasn't seen, and
  writes a `route.json` your app loads in plain Python to send only those requests to it.

  Works by using logistic regression on TF-IDF text features, built with scikit-learn.

## What it found on two example apps

Both apps run on synthetic data with real Claude answers
([`examples/workloads/`](examples/workloads/)):

- **Invoice extraction on Sonnet 5.5: switch.** Haiku 5.5 matched Sonnet on 274 of 300
  invoices (91%, bar 90%) at 93% lower cost: $9.35 saved per 1,000 requests.
- **Ticket routing on Opus 5.5: don't switch, cache.** Haiku 5.5 matched Opus on only 182 of
  300 tickets (61%), so triage says keep Opus. But the audit found the same 1,574-token
  instructions resent with every request. With them cached, the same 300 requests cost
  $1.85 instead of $4.90, and the answers don't change.

## In plain terms

AI models come in sizes. The biggest are the most capable and cost the most per word. Plenty
of everyday jobs, like sorting a support ticket or reading the numbers off an invoice, may not
need the biggest one, but it's hard to know without trying, and trying it on real customers is
risky.

triage tries it on yesterday's work instead. It takes requests your app has already handled,
gives them to a cheaper model, and has a judge check whether the answers match. You get a yes
or no and a price before anything changes for your users. Separately, it reads the bill line
by line and points out money spent for nothing.

**Who it's for:** developers and teams running apps on the Claude API whose bill matters,
anyone deciding whether Haiku or Sonnet is good enough for a job, and CI pipelines that
should catch a quality drop before it ships.

![triage audit running on real Claude Code logs, then the HTML report](docs/demo/audit-demo.gif)

*`triage audit` on the author's own Claude Code logs (5,392 requests over three weeks; project
names anonymised, costs are what the same tokens would cost on the API).
[Full-quality video](docs/demo/audit-demo.mp4).*

![triage audit HTML report](docs/audit-report.png)

*The full HTML report for synthetic data, with readable names from
[`examples/sample-names.yaml`](examples/sample-names.yaml). The examples also include a third
app, contract review on Opus 5.5, built from public datasets.*

Try it from a clone (offline, no API key):

```bash
uv run triage audit examples/sample-usage.jsonl -o reports/
```

## Installation

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

Install the `triage` command from GitHub:

```bash
uv tool install git+https://github.com/tharunkrsh/triage.git
triage --help
```

Use the Git URL: the `triage` package on PyPI is an unrelated project.

Or run it from a clone, which is also how to try the examples below:

```bash
git clone https://github.com/tharunkrsh/triage.git
cd triage
uv run triage --help
```

## Contents

- [Quick start](#quick-start): [audit your spend](#audit-your-spend-offline-free) and
  [test a cheaper model](#test-a-cheaper-model-paid)
- [Features and options](#features-and-options): every command and flag, grouped as
  [common](#common-options), [audit](#audit-options) and [simulate](#simulate-options)
- [Guides](#guides): one task each, from reading a report to gating CI and
  [using triage with a gateway](#use-triage-with-a-gateway)
- [Input format](#input-format), [how grading works](#how-grading-works),
  [architecture](#architecture)

In the terminal, `triage COMMAND --help` lists the same options, grouped, with examples.

## Quick start

From a clone, the commands below run on small synthetic files in `tests/fixtures/` and
`examples/`. From an installed tool, drop the `uv run` prefix and point at your own files.

### Audit your spend (offline, free)

You need a usage log, an Anthropic Console usage export or a folder of Claude Code logs
([formats](#input-format)). No API key.

1. Run the audit:

   ```bash
   uv run triage audit tests/fixtures/ingest/sample.jsonl -o reports/
   ```

   ```text
             Audit: sample.jsonl
   ┌─────────────────────────────┬───────┐
   │ Total spend                 │ $0.08 │
   │ Waste you can cut now       │ $0.05 │
   │ Priority Tier tokens ($0)   │     0 │
   │ Uncached repeated prompts   │     0 │
   │ 100k-token cliff requests   │     1 │
   │ Bloated max_tokens requests │     2 │
   └─────────────────────────────┴───────┘
   Wrote reports/triage-audit.md
   Wrote reports/triage-audit.html
   Wrote reports/triage-audit.json
   ```

2. Open `reports/triage-audit.html`. It starts with the fixes worth making first. See
   [Read an audit report](#read-an-audit-report).

Next: [audit a time window](#audit-a-time-window),
[name your keys and prompts](#name-keys-workspaces-and-prompts),
[audit Claude Code usage](#audit-claude-code-usage) or
[fail a CI job on spend](#fail-a-ci-job-when-spend-crosses-a-limit). Every audit flag is in
[Audit options](#audit-options).

### Test a cheaper model (paid)

You need a replay file: logged requests with the answers your app got
([format](#input-format)).

1. Estimate the price and the time. This is free and needs no API key:

   ```bash
   uv run triage simulate examples/sample-replay.jsonl -t claude-haiku-5-5 -t claude-sonnet-5-5 --dry-run
   ```

   ```text
                          Estimated Batch API spend
   ┌─────────────────────┬───────────┬──────────┬──────────┬─────────────┐
   │ Model               │ Role      │ Requests │ Expected │ Upper bound │
   ├─────────────────────┼───────────┼──────────┼──────────┼─────────────┤
   │ claude-haiku-5-5    │ candidate │       30 │   <$0.01 │      <$0.01 │
   │ claude-sonnet-5-5   │ candidate │       30 │    $0.01 │       $0.08 │
   │ claude-sonnet-5-5 * │ judge     │       60 │    $0.17 │       $1.28 │
   │ Total               │           │      120 │    $0.18 │       $1.36 │
   └─────────────────────┴───────────┴──────────┴──────────┴─────────────┘
                     * token counts partly approximated
   Dry run: nothing was submitted.
   ```

   `examples/sample-replay.jsonl` holds 30 synthetic tasks (support triage, ticket tagging
   and code review) matching the features in the sample usage log. The upper bound assumes
   every response runs to `max_tokens`; input token counts are still estimates.

2. Run it. This spends money on the Anthropic API:

   ```bash
   export ANTHROPIC_API_KEY=...        # PowerShell: $env:ANTHROPIC_API_KEY = "..."
   uv run triage simulate replay.jsonl -t haiku-5-5 -t sonnet-5-5 -o reports/
   ```

   `triage` prints the estimate and the expected time and, in an interactive terminal, asks
   before submitting. **Without a terminal (CI, pipes) it proceeds without asking**, so run
   `--dry-run` first.

3. Open `reports/triage-simulate.html`. Its "What to do next" gives each feature a
   [verdict](#verdicts) and one step: switch, test more requests, or keep. See
   [Read "What to do next"](#read-what-to-do-next).

   <details>
   <summary>Sample simulation report</summary>

   ![triage simulation HTML report](docs/simulate-report.png)

   *Top of the HTML report for the [support-tickets workload](examples/workloads/support-tickets/):
   60 logged Opus 5.5 requests replayed on Haiku 5.5 and Sonnet 5.5 and graded by Opus, all
   real model answers (17 Dec 2026). Neither cheaper model held up, so the report says keep
   Opus, and points to the savings that don't touch quality: prompt caching and the Batch
   API.*

   </details>

Next: [choose speed or cost](#choose-speed-or-cost---realtime-and---no-judge),
[gate CI on quality](#gate-ci-on-quality---min-pass-rate) or
[redraw the reports for free](#rebuild-reports-for-free-triage-report). Every simulate flag
is in [Simulate options](#simulate-options).

## Features and options

Every command and flag, with its default. The [guides](#guides) show them in use.

### Common options

#### Inputs

`audit`, `simulate` and `ingest` take a single file, a folder (searched recursively for
`.jsonl` and `.ndjson` files) or a glob pattern, including `**`. Quote globs so the shell
leaves them alone. More in [Read many files at once](#read-many-files-at-once-folders-and-globs);
file formats are in [Input format](#input-format).

| Option | Commands | What it does | Default |
| --- | --- | --- | --- |
| `--format FORMAT` | audit, ingest | Read the input as `console-csv`, `console-json`, `jsonl` or `claude-code` instead of detecting it | Detected |
| `--strict` | audit, ingest | Stop at the first invalid row or unreadable file | Skip it with a warning |
| `--since WHEN`, `--until WHEN` | audit, ingest | Keep only rows in this UTC window. `WHEN` is an ISO date, an ISO datetime or `7d`, `24h`, `30m`, `2w` before now. See [Audit a time window](#audit-a-time-window) | No limit |

#### Output and reports

| Option | Commands | What it does | Default |
| --- | --- | --- | --- |
| `--output-dir DIR`, `-o DIR` | audit, simulate, report, route | Folder for the reports; created if missing | The current folder (`report`, `route`: the run folder) |
| `--no-json` | audit, simulate | Don't write the JSON report. See [Use the JSON output](#use-the-json-output) | Written |
| `--version` | triage | Print the version and exit | |

What each command writes into that folder:

| Command | Files |
| --- | --- |
| `audit` | `triage-audit.md`, `triage-audit.html`, `triage-audit.json` |
| `simulate` (paid run) | `triage-simulate.md`, `.html`, `.json` and `triage-simulate-outcomes.jsonl`. A dry run writes nothing |
| `report` | `triage-simulate.md` and `.html`, again |
| `route` | `route.json`, `triage-route.md`, `triage-route.html` |

The HTML reports are self-contained single files. The JSON files and the outcomes file are
described in [Use the JSON output](#use-the-json-output).

#### Report options

`triage report FOLDER` redraws a simulate run's reports from the files the run saved: no API
key, no network, no cost. Every flag left out falls back to what the run used. See
[Rebuild reports for free](#rebuild-reports-for-free-triage-report).

| Option | What it does | Default |
| --- | --- | --- |
| `--replay FILE_OR_GLOB` | The replay file the run used. Adds request text to the failure examples and the caching and Batch API tips | The path the run read it from |
| `--min-pass-rate RATE` | The [bar](#verdicts) (0 to 1) a switch must reach | The run's, else 0.9 |
| `--min-requests N` | Graded requests a switch needs before it can pass | The run's, else 20 |
| `--volume FEATURE=N` | Requests a month for one feature, for the monthly savings; repeat per feature | The run's, else 1,000 a month |
| `--usage PATH` | Usage log or Console export: headline savings in real dollars over its period | The run's |

#### Ingest

`triage ingest PATH` previews how a file, folder or glob will be parsed: format, rows, time
range, models and issues. It writes nothing. It takes `--format`, `--strict`, `--since` and
`--until` from [Inputs](#inputs).

### Audit options

`triage audit PATH` reads usage logs offline and writes the reports. It makes no API calls and
never needs prompt text.

What it finds (thresholds are in the `audit:` section of [`pricing.yaml`](pricing.yaml)):

| Finding | What it means | Dollar figure |
| --- | --- | --- |
| Uncached repeated prompts | The same system prompt of 1,024+ tokens sent 2+ times without prompt caching | What 5-minute caching saves |
| Long-context price cliff | Requests whose prompt crosses a model's long-context price tier, such as Haiku 5.5 above 100,000 prompt tokens | The extra paid over the base rate |
| Oversized `max_tokens` | `max_tokens` over 4× the output, with a suggested value per setting | None: it reserves rate limit, not money |
| Cheaper model candidates | Each feature's tokens priced on the next model down. Untested until you [add measured quality](#add-measured-quality-to-the-audit) | An upper bound, shown apart from the savings total |
| Priority Tier tokens | Tokens served on Priority Tier, which cost $0 at the margin | None |
| Spend breakdown | Spend by model family, model, feature, API key and workspace, how concentrated it is, and spend over time | Totals |

"Waste you can cut now" is uncached repeats plus cliff crossings. How to read each finding:
[Read an audit report](#read-an-audit-report).

| Option | What it does | Default |
| --- | --- | --- |
| `--aliases FILE` | YAML file of readable names for API keys, workspaces and system prompts. See [Name keys, workspaces and prompts](#name-keys-workspaces-and-prompts) | IDs are shortened |
| `--alias ID=NAME` | Name one ID; repeatable, wins over `--aliases` | |
| `--with-simulation FILE` | A simulate run's `triage-simulate.json`, or its folder: adds measured pass rates to the switch candidates. Repeat for runs that tested different features. See [Add measured quality to the audit](#add-measured-quality-to-the-audit) | |
| `--min-pass-rate RATE` | Needs `--with-simulation`. A switch holds when its measured pass rate reaches `RATE` (0 to 1) | No bar: switches are unrated |
| `--min-requests N` | Needs `--with-simulation`. Graded requests a switch needs before it can hold | 20 |
| `--max-savings USD` | Exit 1, after writing the reports, when the waste you can cut now exceeds `USD`. See [Fail a CI job when spend crosses a limit](#fail-a-ci-job-when-spend-crosses-a-limit) | No gate |
| `--max-spend USD` | Exit 1, after writing the reports, when total spend exceeds `USD` | No gate |
| `--max-switch-savings USD` | Exit 1, after writing the reports, when model-switch savings (untested) exceed `USD` | No gate |

`audit` also takes the [input](#inputs) and [output](#output-and-reports) options.

### Simulate options

`triage simulate PATH -t MODEL` replays the requests in a replay file ([format](#input-format))
on each cheaper model, then grades the answers ([how](#how-grading-works)). It runs on the
Batch API at half price unless you add `--realtime`.

#### Verdicts

Each cheaper model gets a verdict on each feature:

- **Pass**: its measured pass rate reaches the bar (`--min-pass-rate`, 90% by default).
- **Fail**: its measured pass rate is below the bar.
- **Too few tested (N of 20)**: it has fewer graded requests than `--min-requests` (20 by
  default). That is not a pass and not a fail: the report never counts it as a switch, and its
  next step says how many more requests to test.
- **Not graded**: nothing graded it, for example `--no-judge` on a feature with no format
  checks.

The 95% likely range is shown beside every pass rate. It says how much the rate could move on
other requests, and testing more requests narrows it. It never changes the verdict.

#### Simulate flags

**What to test**

| Option | What it does | Default |
| --- | --- | --- |
| `--target MODEL`, `-t MODEL` (or `-m`) | Cheaper model to test, such as `claude-haiku-5-5` or `haiku-5-5`. Repeat to compare several | Required |
| `--judge-model MODEL` | Model that grades the answers; never one of the tested models | `claude-sonnet-5-5`, or `claude-opus-5-5` when Sonnet 5.5 is tested |
| `--no-judge` | Run only the format checks (valid JSON, schema, tool calls): cheaper and faster, but no quality verdict | Judge on |
| `--sample N` | Replay a random subset of `N` requests | All of them |
| `--seed SEED` | Random seed for `--sample`: the same seed picks the same subset | 0 |

**Cost and speed**

| Option | What it does | Default |
| --- | --- | --- |
| `--dry-run` | Print the estimated price and time, then stop. Free; needs no API key | |
| `--realtime` | Send requests now over the Messages API: minutes instead of up to hours, at standard price (about 2× the Batch API). See [Choose speed or cost](#choose-speed-or-cost---realtime-and---no-judge) | Batch API |
| `--yes`, `-y` | Skip the spend confirmation. Without a terminal it never asks | Asks in a terminal |

**Quality bar**

| Option | What it does | Default |
| --- | --- | --- |
| `--min-pass-rate RATE` | The bar (0 to 1) a switch must reach. Also a gate: exit 1 if any target's measured pass rate is below it, or it was too few tested. See [Gate CI on quality](#gate-ci-on-quality---min-pass-rate) | The report uses 0.9; no gate |
| `--min-requests N` | Graded requests a target needs before it can pass. Fewer is **Too few tested (N of 20)** | 20 |
| `--noise-floor` | Also replay your original model and grade it the same way, to show how often it agrees with itself. Context only: the bar doesn't move. See [Check how consistent your current model is](#check-how-consistent-your-current-model-is---noise-floor) | Off |

**Monthly savings**

| Option | What it does | Default |
| --- | --- | --- |
| `--volume FEATURE=N` | Requests a month for one feature, for the monthly savings in "What to do next". Repeat per feature, for example `--volume ticket-routing=40000` | 1,000 a month |
| `--usage PATH` | Usage log or Console export: the report's headline savings become real dollars over its period | |

**Output**

| Option | What it does | Default |
| --- | --- | --- |
| `--no-outcomes` | Don't write `triage-simulate-outcomes.jsonl`, the per-request results that `triage report` and `triage route` read. See [Use the JSON output](#use-the-json-output) | Written |

`simulate` also takes `-o` and `--no-json` from [Output and reports](#output-and-reports).

**Exit codes.** 0 when the run finishes and passes any gate. 1 when a target fails
`--min-pass-rate` or was too few tested, or when the run fails (unreadable input, an API or
judge error). 2 for an invalid flag value. Reports are written before a gate failure, and a
dry run never applies the gate.

#### Route options

`triage route RUN_FOLDER` learns, from a saved simulate run, which individual requests the
cheaper model handles, and writes a `route.json` your app loads. It needs the optional
`route` extra (scikit-learn) and is free and offline. See
[Send only some requests to the cheaper model](#send-only-some-requests-to-the-cheaper-model-triage-route).

| Option | What it does | Default |
| --- | --- | --- |
| `--candidate MODEL` | The cheaper model to route to | Needed only if the run tested several |
| `--feature NAME` | The feature to learn | Needed only if the run has several |
| `--prompt-version VERSION` | The prompt version to learn; versions are never pooled | Needed only if the feature ran several |
| `--replay FILE_OR_GLOB` | The replay file the run used, for the request text and logged costs | The path the run read it from |
| `--min-quality RATE` | Quality (0 to 1) the routed traffic must keep | 0.9 |
| `--folds K` | Cross-validation folds; every figure is measured on held-out requests | 5 |
| `--seed SEED` | Seed for the folds and the model | 0 |
| `--gateway-config` | Also print the TOML lines that list this route in an LLM gateway's config. See [Use triage with a gateway](#use-triage-with-a-gateway) | Not printed |

**Exit codes.** 0 done, 1 error, 2 too few labelled requests (fewer than 100, or fewer than
20 that pass or 20 that fail) or an invalid flag value.

#### GitHub Action inputs

The repository is also a GitHub Action that runs `triage simulate` as a quality gate. See
[Gate pull requests in CI](#gate-pull-requests-in-ci-github-action) for a workflow and what it
costs.

| Input | Default | Meaning |
| --- | --- | --- |
| `replay` | required | Replay JSONL: a file, folder or glob |
| `targets` | required | Models to test, separated by spaces or newlines |
| `anthropic-api-key` | required | Pass `${{ secrets.ANTHROPIC_API_KEY }}`, never a literal key |
| `min-pass-rate` | `0.9` | Fail when a target's pass rate is below this |
| `min-requests` | `20` | Graded requests a target needs; fewer is "too few tested", which fails the gate |
| `judge-model` | triage's default | Grading model |
| `no-judge` | `false` | Format checks only |
| `realtime` | `false` | Messages API (minutes, standard price) instead of the Batch API |
| `sample` | all requests | Replay a random subset of N (seed 0: the same subset every run) |
| `volume` | 1,000 a month | Monthly requests per feature, one `FEATURE=N` per line |
| `output-dir` | `triage-reports` | Where the reports go |
| `artifact-name` | `triage-reports` | Artifact name; make it unique per job |
| `python-version` | `3.12` | Python for triage |
| `triage-version` | the action's own source | A triage git tag, branch or SHA to install instead |

By default the action installs triage from its own checked-out source with the dependency
versions in its `uv.lock`, so the action and the CLI are always the same version.

**Exit behaviour.** The step exits 1 when any target's pass rate is under `min-pass-rate` or it
has fewer than `min-requests` graded requests (after the reports are written), 1 when the run
itself fails (for example a bad API key), and 2 for an invalid input. An empty key fails at
once with a note that pull requests from forks get no secrets. The key reaches triage only as
an environment variable and is never printed.

## Guides

Each guide is one task. Flags link to their entry in [Features and options](#features-and-options).

- Audit: [read an audit report](#read-an-audit-report),
  [add measured quality](#add-measured-quality-to-the-audit),
  [name keys, workspaces and prompts](#name-keys-workspaces-and-prompts),
  [audit a time window](#audit-a-time-window),
  [fail a CI job on spend](#fail-a-ci-job-when-spend-crosses-a-limit),
  [audit Claude Code usage](#audit-claude-code-usage),
  [read many files at once](#read-many-files-at-once-folders-and-globs)
- Simulate: [choose speed or cost](#choose-speed-or-cost---realtime-and---no-judge),
  [read "What to do next"](#read-what-to-do-next),
  [check how consistent your current model is](#check-how-consistent-your-current-model-is---noise-floor),
  [gate CI on quality](#gate-ci-on-quality---min-pass-rate),
  [gate pull requests in CI](#gate-pull-requests-in-ci-github-action),
  [use the JSON output](#use-the-json-output),
  [rebuild reports for free](#rebuild-reports-for-free-triage-report),
  [send only some requests to the cheaper model](#send-only-some-requests-to-the-cheaper-model-triage-route)
- Both: [use triage with a gateway](#use-triage-with-a-gateway)

### Read an audit report

The reports open with the top actions ranked by estimated savings. Each finding is grouped
into a pattern (a prompt, or a feature and model) with when it happened, and the individual
requests sit in a collapsed list below it. Spend is broken down by model family (pie chart),
model, feature, API key and workspace, plus a chart of spend over time. "Waste you can cut
now" covers uncached repeats and cliff crossings. `max_tokens` findings have no dollar figure;
each setting comes with a suggested value: the largest output seen with it ×
`max_tokens_headroom` from `pricing.yaml`.

**Cheaper model candidates.** The audit also prices each feature's tokens on the next model
down (`audit.downgrade_targets` in `pricing.yaml`: Opus → Sonnet 5.5, Sonnet → Haiku 5.5,
Fable → Opus 5.5), with the target's own tiers and cliffs applied. These are upper bounds
marked untested: the audit never sees prompts or responses, so it can't tell whether the
cheaper model is good enough. `triage simulate` answers that on real requests. Because a
switch and a caching fix can act on the same tokens, switch savings are shown separately and
never added to the estimated savings total.

### Add measured quality to the audit

Run `simulate` on the features you want to switch, then point the audit at its JSON output
with [`--with-simulation`](#audit-options):

```bash
uv run triage simulate replay.jsonl -t claude-sonnet-5-5 -o sim/
uv run triage audit logs/ --with-simulation sim/ --min-pass-rate 0.9 -o reports/
```

Each candidate then gets a **Quality** column with the simulated pass rate on its own target
model, its Wilson 95% interval and the number of graded tasks
(`95.0% (CI 83.5%–98.6%, n=40)`), or `untested` when the simulation has no rows for that
feature on that target.

- **Matching.** Simulation rows for the same feature and target model are used, preferring
  slices whose logged production model is the candidate's model (or a mix of models). If
  none is, every slice for the feature on the target is used and the cell says
  `feature-only match`. Prompt versions are pooled: tasks and passes are summed and the
  interval is recomputed. Rows for other target models are ignored.
- **Verdict.** With [`--min-pass-rate`](#audit-options), a candidate **holds** when its
  measured pass rate reaches the threshold and is **below threshold** otherwise; the 95%
  interval is shown beside it. With fewer graded requests than
  [`--min-requests`](#audit-options) it is **too few tested (N of 20)**, never holds, and its
  action says to test more requests. Without `--min-pass-rate`, the verdict is `unrated` and
  only the interval is shown.
- **Top actions.** A switch that holds loses its untested flag. A switch below threshold
  stays flagged and moves after every non-switch action.
- **Feature labels must match exactly.** The audit compares the `feature` values in the
  simulate JSON with its own. `--aliases` renames only audit-side IDs (keys, workspaces,
  prompts), never simulate features, so label both logs the same way.

The evidence is also written to `triage-audit.json` (`evidence` on each switch candidate and
action, `simulation_source` on the result). Without `--with-simulation` the reports are
unchanged.

### Name keys, workspaces and prompts

Reports shorten opaque IDs (`apikey_…N9DY`, `prompt cf1c8807`). To show readable names, pass
a YAML file ([`--aliases`](#audit-options)), individual [`--alias`](#audit-options) flags, or
both (flags win):

```yaml
# names.yaml
api_keys:
  apikey_01sKmKEzqRafckBT8bFiN9DY: Prod backend
workspaces:
  wrkspc_01c6rsgA7KZm69wLcTSzrNa4: Legal team
system_prompts:
  "sha256:cf1c8807198c7d0945fce87f9d170efcaa245d0716aded744085ac7f88a5f43b": code-review prompt v3
```

```bash
uv run triage audit logs/ --aliases names.yaml --alias apikey_01t7PXEC2BQaWhxdwLPv9AQk="Ops jobs"
```

IDs given the same name are combined into one row.

### Audit a time window

Audit last week, or only the traffic after a deploy, without editing the logs. Run the same
window before and after a fix to check that it actually stopped the bleed. The flags are
[`--since` and `--until`](#inputs):

```bash
uv run triage audit logs/ --since 7d -o reports/                          # the last 7 days
uv run triage audit logs/ --since 2026-11-20 --until 2026-11-27 -o reports/
uv run triage audit logs/ --since 2026-11-24T14:30Z -o reports/after-deploy/
uv run triage ingest logs/ --since 24h                                     # preview the window
```

- Each bound is an ISO date (`2026-11-20`, which means midnight UTC), an ISO datetime
  (no offset means UTC, and an offset is converted to UTC) or a relative value
  `<n>m`, `<n>h`, `<n>d` or `<n>w`, meaning that long before now. Everything is UTC.
- The window is **half-open**: a row at exactly `--since` is in and a row at exactly
  `--until` is out, so back-to-back windows never count a request twice.
- Console usage exports are time buckets. A bucket is kept **whole** when any part of it
  overlaps the window; it is never prorated, so a daily bucket that straddles a bound counts
  in full.
- Rows without a timestamp are excluded whenever a bound is set. The count is printed as a
  warning and noted in the report.
- Rows are dropped before the detectors run, so findings such as uncached repeats only see
  requests inside the window.

The reports show `Window: … (UTC)` in their header, and `triage-audit.json` records
`window`, `excluded_untimed` and `excluded_outside`. Without the flags, nothing changes.

### Fail a CI job when spend crosses a limit

Fail a nightly job when avoidable spend crosses a dollar limit. For example, a prompt change
that broke caching shows up as uncached repeats the next morning. The flags are
[`--max-savings`, `--max-spend` and `--max-switch-savings`](#audit-options):

```yaml
# .github/workflows/spend.yml (excerpt)
- name: Spend guardrail
  run: uv run triage audit logs/ --since 24h --max-savings 50 -o reports/
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: triage-audit
    path: reports/
```

- A breach means **strictly greater than**: savings of exactly `$50` pass `--max-savings 50`.
  Limits are parsed as exact decimals (`50`, `0.25`, `$1,000`), never floats, and must be
  0 or more. An invalid value is rejected before anything runs.
- Model-switch savings are **excluded** from `--max-savings`, because they hold only if the
  cheaper model's quality does. Gate them separately with `--max-switch-savings`.
- The `.md`, `.html` and `.json` reports are **written before the gate fails**, so the job
  still has them as artifacts. Each breach is printed in red with the actual value, the
  limit and the top contributing action:

```text
gate: avoidable spend $0.96 exceeds --max-savings $0.00; top contributor: sha256:repeat-a on test-flat (uncached_repeat, $0.52)
```

Without these flags, the exit code is unchanged.

### Audit Claude Code usage

Claude Code keeps a JSONL log of every session under `~/.claude/projects/`. Point `audit` at
that folder to see what your own Claude Code sessions cost.

```bash
uv run triage audit "~/.claude/projects" -o reports/
```

- Each session is tagged with a project taken from the folder it ran in (Claude Code
  worktrees count as their repository). Sessions started in your home directory are tagged
  `(home)`, so your user name never shows up in a report.
- Subagent sessions are included, and a response logged on several lines is counted once.
- Totals are a **lower bound**: Claude Code deletes old session logs, so only sessions still on
  disk are counted, and responses from models missing from `pricing.yaml` are skipped with a
  warning.
- Only token usage is read; prompt and response text never goes into a record.

Useful for tracking API/Bedrock spend by project, catching subagent or Opus quota burn, and
checking whether a Pro/Max subscription beats pay-as-you-go.

### Read many files at once (folders and globs)

`ingest`, `audit` and `simulate` all take a single file, a folder or a glob
([Inputs](#inputs)):

```bash
uv run triage audit logs/                         # every JSONL file under logs/
uv run triage audit "logs/2026-11-*.jsonl"        # quote globs so the shell leaves them alone
uv run triage simulate "replays/**/*.jsonl" -t haiku-5-5 --dry-run
```

- Unreadable files are skipped with a warning, or stop the run with
  [`--strict`](#inputs).
- One run can't combine Console usage exports with per-request logs, because the same spend
  would be counted twice. Narrow the path, for example with a glob.
- `simulate` skips Claude Code session logs with a warning: they are multi-turn sessions and
  can't be replayed.

### Choose speed or cost (`--realtime` and `--no-judge`)

A full run is two jobs: the cheaper models answer every logged request, then a grading model
(the judge) compares each answer with your original. Two flags trade price for speed,
[`--realtime`](#simulate-flags) and [`--no-judge`](#simulate-flags):

| Command | Typical wait | Price | What you give up |
| --- | --- | --- | --- |
| `simulate ... -t haiku-5-5` (default) | Usually under 2 hours (two Batch API jobs, one after the other); each can take up to 24 h | Lowest: Batch API, half the standard price | Time |
| `simulate ... -t haiku-5-5 --no-judge` | Usually under 1 hour (one batch) | Lowest, and no judge to pay for | The quality verdict: only the format checks run (valid JSON, schema, tool calls) |
| `simulate ... -t haiku-5-5 --realtime` | Minutes | About 2× the default | Nothing but money |
| `simulate ... -t haiku-5-5 --realtime --no-judge` | Fastest, often under a minute | About 2× the default, minus the judge | The quality verdict |

Every run prints the estimated price **and** the expected time before it spends anything, and
`--dry-run` shows both for free:

```text
$ triage simulate replay.jsonl -t haiku-5-5 --realtime --dry-run
...
Realtime runs at standard price, about 2x the Batch API: expected $0.78 (the Batch API would be about $0.39).
Expected time: about 50 s to 3 min (realtime, 8 requests at a time).
Dry run: nothing was submitted.
```

With `--realtime`, an interactive run asks twice: once to spend, and once more to confirm the
doubled price. `--yes` skips both (CI can't answer prompts), but the price line is still
printed. Realtime requests go out 8 at a time; rate-limit and overload errors are retried with
backoff, and a request that still fails is counted as errored, never as a failed answer.

When to use which:

- **A big decision** (moving a whole feature to a cheaper model): the default, batch + judge.
  It's the cheapest way to get the full verdict and there's no hurry.
- **Trying things out, a demo, or iterating on a prompt:** `--realtime`. The extra cost is
  usually cents.
- **A CI check on every pull request:** `--realtime --no-judge` if the feature returns JSON or
  tool calls, so a broken format fails the build in a minute; add the judge (still
  `--realtime`) on release branches.
- **A quick format sanity check** on a big log: `--no-judge --sample 50`.

The time estimate uses each model family's typical output speed and the expected output
tokens, so treat it as a range, not a promise.

### Read "What to do next"

The simulate report opens with one plain-English step per feature, from its
[verdict](#verdicts):

- **Switch**: the cheaper model passed. The step says what it saves a month, and a numbered
  **How to switch** follows: the exact one-line change (`model="claude-sonnet-5-5"` to
  `model="claude-haiku-5-5"`) and re-testing after prompt changes.
- **Test more requests**: no cheaper model passed, but one that would save money was too few
  tested. The step says how many were graded and how many are needed.
- **Keep**: no cheaper model reached the bar. The step names the main way they failed and the
  usual fix: structured outputs for formatting failures, worked examples in the prompt for
  quality failures.

Then, only when the data supports them: a **caching** tip when a feature resends the same long
instructions uncached, a **Batch API** tip when your logs show a feature isn't batched (worded
as a condition, since only you know whether anyone waits on the answer), and a short how-to
(change the model name, or route per feature from config with a gateway such as LiteLLM,
OpenRouter or Portkey).

Monthly figures are the saving per 1,000 requests times your monthly volume. Tell triage the
volume per feature with [`--volume`](#simulate-flags), for example
`--volume "ticket-routing=40000"`; without it the report assumes 1,000 requests a month and
says so next to every figure. The terminal prints the step titles too.

### Check how consistent your current model is (`--noise-floor`)

Models rarely give the same answer twice. [`--noise-floor`](#simulate-flags) asks your current
(original) model the same logged requests again and grades the new answers exactly like the
cheaper models', with the same judge. That pass rate is the **noise floor**: if the original
only agrees with itself 85% of the time, no cheaper model can be expected to hit 100%.

It costs one extra run of the original model, plus grading it; the estimate shows it on its own
"noise floor" lines. It adds context without lowering the bar: it is never offered as a switch
and the quality bar stays where it was.

```text
$ triage simulate replay.jsonl -t haiku-5-5 --noise-floor
...
summarise: Opus 5.5 agrees with itself 88% of the time [likely 76–94%]. Haiku 5.5's 70% is about 80% of what's achievable.
```

### Gate CI on quality (`--min-pass-rate`)

[`--min-pass-rate`](#simulate-flags) makes `simulate` exit 1 when a cheaper model misses the
bar, so a CI job fails:

```bash
uv run triage simulate replay.jsonl -t haiku-5-5 --min-pass-rate 0.8 --yes -o reports/
```

Illustrative output for two targets, generated from the replay fixture with a stubbed API
client (not real model results):

```text
                             Simulation results
┌───────────────────┬────────────────────────────┬─────────┬───────────────┐
│ Model             │ Pass rate [95% CI]         │ Errored │ Cost per task │
├───────────────────┼────────────────────────────┼─────────┼───────────────┤
│ claude-haiku-5-5  │ 100.0% [43.8%–100.0%], n=3 │       1 │     $0.000020 │
│ claude-sonnet-5-5 │ 100.0% [51.0%–100.0%], n=4 │       0 │     $0.000400 │
└───────────────────┴────────────────────────────┴─────────┴───────────────┘
too few tested: claude-haiku-5-5 (3 of 20): grade at least 20 requests
too few tested: claude-sonnet-5-5 (4 of 20): grade at least 20 requests
```

The gate compares each target's **measured pass rate** with the bar. On a small sample that
rate can move a lot, so a target also needs a minimum number of graded requests
([`--min-requests`](#simulate-flags), 20 by default). With fewer, its verdict is
**Too few tested (N of 20)** ([verdicts](#verdicts)), and it fails the gate, because a quality
bar can't be met on a handful of requests; the line names the model and how many were graded.
`triage audit --with-simulation` and `triage report` take the same flag. Above the minimum,
still check the likely range in the report before trusting a pass.

Reports are written before the command exits non-zero. A dry run never applies the gate.
Errored requests are counted separately and excluded from the pass rate, so check that column
too.

### Gate pull requests in CI (GitHub Action)

The repository is also a GitHub Action. It installs triage, runs `triage simulate` with
`--yes`, `--min-pass-rate` and `--min-requests`, fails the job when any target falls below the
bar or was too few tested, and uploads the reports either way. It ships from `v1.3`; pin a
release tag or a full commit SHA, never a branch, so the gate can't change under you. Every
input is listed in [GitHub Action inputs](#github-action-inputs).

**Every run spends Anthropic API money**, on every pull request that triggers it. The job log
prints the estimate first, but nothing stops the run there: check the price locally with
`triage simulate ... --dry-run` (free) before you add the workflow, and keep the per-PR check
small.

**The gate tests the requests stored in the replay file, not your prompt files.** It replays
the logged requests exactly as they were recorded, so a pull request that edits only `prompts/`
re-runs the old prompts, spends money, and returns a verdict that says nothing about the
change. Either regenerate the replay file in the same pull request, so it carries the new
prompt, or trigger the workflow only on the replay file's path.

Add an `ANTHROPIC_API_KEY` repository secret, then a workflow such as:

```yaml
# .github/workflows/triage.yml
name: triage model gate

on:
  pull_request:
    paths:
      - "prompts/**"
      - "replay/**"

permissions:
  contents: read

jobs:
  pr-check:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
      - uses: tharunkrsh/triage@v1.3 # a release tag or a full commit SHA
        with:
          replay: replay/support-tickets.jsonl
          targets: claude-haiku-5-5
          min-pass-rate: "0.9"
          realtime: true   # minutes instead of hours, at standard price
          no-judge: true   # format checks only: cheap and fast, no quality verdict
          sample: 50
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

[`examples/github-workflow.yml`](examples/github-workflow.yml) adds a second job for the full
judged run on the Batch API every Monday and on manual dispatch.

**Costs.** A sensible split:

- **Every pull request:** `realtime: true` and `no-judge: true` on a `sample`. It catches a
  broken format (invalid JSON, schema, tool calls) in a minute or two, for about twice the
  Batch API price per request but no judge. It is not a quality verdict, and a feature with no
  format checks has nothing graded, so its pass rate is 0 and the gate fails: run the judge
  for those.
- **On a schedule or before a release:** the full judged run on the Batch API (the default:
  half price). It usually finishes in under 2 hours, but it sends two batches one after the
  other (the answers, then the judge) and each can take up to 24 h.

**Timeouts.** GitHub-hosted runners stop every job at 360 minutes, and the example's full run
already uses `timeout-minutes: 360`, so it can't go higher there. A run still waiting at the
timeout (or cancelled by hand) is billed but writes no reports: triage does not cancel its
batches, so the batch keeps running on Anthropic's side. The job log prints each batch ID as
it is submitted (`Submitted replay batch msgbatch_...`); cancel it in the Anthropic Console to
stop the rest of the spend (requests already processed are still billed). For runs that need
longer, use a self-hosted runner (jobs can run for up to 5 days) with a higher
`timeout-minutes`, or `realtime: true` with a `sample`, which finishes in minutes at standard
price.

The gate needs enough requests: a target with fewer graded requests than `min-requests` (20 by
default) is too few tested and fails however good its answers were, so keep `sample` at or
above it. Errored requests don't count as graded.

**Artifact and summary.** The output folder is uploaded even when the gate fails: the Markdown,
HTML and JSON reports, `triage-simulate-outcomes.jsonl` and `triage-ci.log` (the run's
terminal output). The job summary shows the verdict, the models below the bar or too few
tested, the report's "What to do next" steps and its summary table. The outcomes file holds the
models' answers to your logged requests, and anyone who can read the repository can download its
artifacts (in a public repository, anyone signed in to GitHub), so only replay requests you
could publish there.

### Use the JSON output

Alongside the Markdown and HTML reports, `triage audit` writes `triage-audit.json` and a paid
`triage simulate` run writes `triage-simulate.json` (a dry run writes no files).
[`--no-json`](#output-and-reports) skips it. Each file is a versioned envelope:

| Field | Meaning |
| --- | --- |
| `schema_version` | Envelope format version, currently `1`; bumped on breaking changes |
| `kind` | `"audit"` or `"simulate"` |
| `triage_version` | Version of triage that wrote the file |
| `source` | The input file, folder or glob the result came from |
| `generated_at` | UTC timestamp (ISO 8601, timezone-aware) |
| `result` | The full audit or simulation result, field for field |

USD amounts are serialised as JSON **strings** (for example `"326.8269245"`) so they stay
exact; parse them with a decimal type, not a float. Token counts and rates are plain numbers.
From Python, `triage.report.json_out.load_audit(path)` and `load_simulation(path)` accept the
file or the folder holding it, validate the envelope and return the typed result.

A paid simulate run also writes **`triage-simulate-outcomes.jsonl`**: the raw data behind the
summary, one line per (request, model). Line 1 is a header (`schema_version`, `kind`,
`triage_version`, `judge_model`, `source`, `generated_at`, the number of lines that follow, and
`settings`: the run's `--min-pass-rate`, `--min-requests`, `--volume`, `--usage` totals and the
absolute path of the replay file). Each other line holds `task_id`, `feature`,
`prompt_version`, `model`, `status`, `passed` (`true`, `false`, or `null` when nothing graded
it), the format checks (`det`), the judge's verdict (`judge`: passed, score 1–5, rationale),
`usage`, `sim_cost`, `projected_cost` and the model's answer (`response`). Noise-floor replays
carry `"noise_floor": true`. `--no-json` does not skip it (it is the raw data);
[`--no-outcomes`](#simulate-flags) does. `triage.report.outcomes_out.load_outcomes(path)`
returns the lines as typed `CandidateOutcome` objects.

> **The outcomes file contains the models' answers to your real requests**, so treat it like
> the logs it came from: keep it local and don't commit or share it.

### Rebuild reports for free (`triage report`)

The paid part of a simulation is the API calls. Once a run has saved its results, you can
redraw its reports as often as you like, with no API key, no network and no cost:

```bash
uv run triage report reports/ --replay replay.jsonl --min-pass-rate 0.95 --volume "ticket-routing=40000"
```

It reads `triage-simulate.json` and `triage-simulate-outcomes.jsonl` from the folder and writes
`triage-simulate.md` and `.html` there again (or into `-o OUT`). Use it to try a different
quality bar, minimum graded requests, monthly volumes or real usage
([Report options](#report-options)), or to get the newest report layout for an old run.
Every flag you leave out falls back to what the run used, so `triage report reports/` on its
own redraws the original report, and the command prints the bar, minimum and volumes it used.
`--replay` is only needed if the replay file has moved: the run's own path is tried first, and
without the file the failure examples show no request text (a warning says so). It refuses an
outcomes file that came from a different run than the JSON next to it, for example when a
later run into the same folder used `--no-json` or `--no-outcomes`.

### Send only some requests to the cheaper model (`triage route`)

A feature rarely fails evenly. Haiku might handle 90% of your invoice requests perfectly and
get the handwritten scans wrong. `triage route` learns, from a saved simulate run, **which
individual requests** the cheaper model handles, so your app can send only those to it
([Route options](#route-options)):

```bash
uv sync --extra route   # scikit-learn: an optional extra, core triage doesn't need it
uv run triage route reports/ --candidate haiku-5-5 --feature invoice-extraction
```

```text
Send 58% of invoice-extraction requests to Haiku 5.5: held-out quality 96% [93-98%], cost per 1,000 $9.87 -> $4.30, saves 56%.
```

(Illustrative numbers.) It reads the run's saved outcomes (did the candidate pass each request?)
and the replay file (the request text), then fits a small text classifier: TF-IDF on the last
user message plus its length and shape, and a logistic regression. The default quality bar is
`--min-quality 0.9`. From an installed tool, add the extra with
`uv tool install "triage[route] @ git+https://github.com/tharunkrsh/triage.git"`.

**Every figure is honest about the data.** It is measured with K-fold cross-validation
(`--folds 5`) on requests the router never trained on, and each fold picks its routing
threshold on its own training folds only. Quality comes with a Wilson 95% range. The report
compares the router with a perfect router, with sending everything, and with **random routing
at the same share**, and draws the share routed against quality as a curve. Costs are the real
per-request costs from the run and your logged usage.

**It must beat random routing.** Quality counts every request kept on the original as a pass,
so even a router with no skill clears a 90% bar by sending a small enough random slice: send a
random 30% to a model that passes 70% and quality stays at 1 - 0.3 x 0.3 = 91%. So the report
shows that no-skill baseline next to the router, plus a signal check: how likely it is that a
random pick of the same size fails as rarely as the router's held-out picks did (a one-sided
hypergeometric test; below 0.05 counts as a learned signal), and the held-out AUC. Without a
signal it recommends keeping everything on the original (or sending everything, when that
alone clears the bar), and `route.json` ships no threshold.

**The report and `route.json` always agree.** The headline is the file's `decision`: `route`,
`route_all`, or a `keep_*` reason. The report also says what the shipped threshold does to the
labelled requests next to the held-out share; if the router fitted on all the data would route
none of them, it says so and recommends keeping everything.

**It refuses to guess.** With fewer than 100 labelled requests, or fewer than 20 that pass or
20 that fail, it exits with code 2, prints the counts and says how many more it needs.
Errored and ungraded requests and `--noise-floor` replays are never labels. Outcomes from
different prompt versions are never pooled: if the feature ran several, pick one with
`--prompt-version` (it is recorded in `route.json`).

**Use it at runtime without scikit-learn.** `route.json` holds the whole router (vocabulary,
weights, threshold, both model ids). The loader is plain Python, so you can install triage or
copy the one file `src/triage/route/runtime.py` into your app:

```python
from triage.route import choose, load_route, request_text

route = load_route("route.json")  # once, at startup
model = choose(request_text(messages), route)  # "claude-haiku-5-5" or "claude-opus-5-5"
response = client.messages.create(model=model, max_tokens=1024, messages=messages)
```

**When it's worth it:** when a cheaper model fails a feature's quality bar overall, but its
failures look different from its successes (longer inputs, a certain kind of document). If
the failures look random, the router does no better than random routing at the same share,
and the report says there is no learned signal and keeps everything on the original.

**Limits:** it is only valid for traffic like the logs it learned from. Retrain it when your
prompts, request mix or models change. It sees only the last user message, not the system
prompt, tools or earlier turns. It also writes `triage-route.md` and `.html` next to
`route.json`.

### Use triage with a gateway

If your requests already pass through an LLM gateway or proxy, it is a good place to collect
the logs triage reads, and to apply the route triage writes, with no change to each app. triage
itself stays offline: it has no proxy of its own, and the two sides only exchange files.

The author's own LLM gateway does both. It isn't public yet and will be linked here when it is.
Nothing below depends on it.

**Collect logs at a gateway.** Anything that sees every request and its response can write
triage's two JSONL formats ([Input format](#input-format)). For `audit`, write one line per
request:

```json
{"request_id": "req_001", "timestamp": "2026-12-01T09:00:00Z", "workspace_id": "acme", "feature": "ticket-routing", "model": "claude-opus-5-5", "max_tokens": 400, "system_prompt_hash": "sha256:aaa", "usage": {"input_tokens": 133, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 371}, "metadata": {"instance": "gateway-1"}}
```

| Field | What to put in it |
| --- | --- |
| `workspace_id` | The customer. The audit breaks spend down by it |
| `feature` | The job the request does. `audit`, `simulate` and `route` all work per feature, so use the same names in both logs |
| `system_prompt_hash` | A hash of the system prompt, the same for the same prompt. Without it the audit can't find repeated prompts sent uncached |
| `usage` | The `usage` object from the API response, as it came |
| `model`, `max_tokens`, `timestamp` | The model that answered, the request's limit and when it was sent |
| `metadata` | Anything else you want to keep. triage ignores it |

The audit never needs request or answer text. Only `simulate` does: its replay format adds
`messages` and `baseline_response`. That text is your customers' data, so log it separately,
only for the customers and the share of requests you need.

**Apply a route at a gateway.** [`triage route`](#send-only-some-requests-to-the-cheaper-model-triage-route)
writes a `route.json` for one feature on one original model. The gateway loads it once, then
asks it about each request that matches both:

```python
import json
from pathlib import Path

from triage.route import choose, load_route, request_text

# once, at startup
route = load_route("route.json")
feature = json.loads(Path("route.json").read_text(encoding="utf-8"))["feature"]


def pick_model(model, request_feature, messages):  # per request
    if model != route.original_model or request_feature != feature:
        return model  # the route learned nothing about this request: leave it alone
    return choose(request_text(messages), route)
```

- `route.original_model` is the full model id. If your apps send an alias, resolve it before
  you compare.
- Use a route only for the customers whose logs it learned from, or whose traffic looks the
  same. Its [limits](#send-only-some-requests-to-the-cheaper-model-triage-route) apply here too.
- The gateway doesn't need triage installed: copy the one file `src/triage/route/runtime.py`,
  which uses only the standard library.

To list the route in a gateway's config, add [`--gateway-config`](#route-options). It prints the
lines after the usual output:

```bash
uv run triage route reports/ --candidate haiku-5-5 --feature ticket-routing --gateway-config
```

```toml
# Copy reports/route.json to routes/ticket-routing.json, next to the gateway's config file.
# CUSTOMER is the customer whose logs this route learned from. If its table is already
# there, add only the routes line; if it already has one, add this file to the list.
[tenants.CUSTOMER]
routes = ["routes/ticket-routing.json"]
```

This is the config format of the author's gateway. For another gateway, use it as a guide to
what to configure. When the route recommends keeping every request on the original model, there
is nothing to apply, and it says so instead.

## Input format

`audit` accepts Anthropic Console usage exports (CSV or JSON), Claude Code session logs as
they are on disk, or JSONL with one request per line. In JSONL, token counts can be top-level
fields or an API-style `usage` object:

```json
{"request_id": "req_001", "timestamp": "2026-10-01T09:00:00Z", "model": "claude-sonnet-5-5", "input_tokens": 2400, "output_tokens": 180, "max_tokens": 4096, "feature": "summarise", "system_prompt_hash": "sha256:aaa"}
```

`simulate` needs JSONL that also carries the request and the response you got in production:

```json
{"task_id": "t-1", "feature": "extract", "prompt_version": "v2", "baseline_model": "claude-sonnet-4-6", "messages": [{"role": "user", "content": "Extract name and age as JSON: Ada Lovelace, 36."}], "baseline_response": "{\"name\": \"Ada Lovelace\", \"age\": 36}", "expected_schema": {"type": "object", "required": ["name", "age"]}, "usage": {"input_tokens": 900, "output_tokens": 20}}
```

`system`, `tools`, `tool_choice`, `output_config` and `max_tokens` are optional. Multi-turn
conversations are skipped with a warning.

If your app uses **structured outputs**, log the request's `output_config` too: its `format`
(the JSON schema) is sent to every candidate model, so they answer under the same contract your
production model had. Model-specific settings such as `effort` are not carried over and are
listed as ignored fields.

## How grading works

1. **Deterministic checks**, where they apply: tool calls must match the baseline's names and
   arguments; otherwise output must satisfy `expected_schema`, or at least parse as JSON when
   the baseline did. Tools are never executed.
2. **LLM judge** (unless `--no-judge`): grades each successful response against the baseline for
   semantic parity.

A task passes only if every grader that ran passed it. Tasks that nothing graded are excluded
from the pass rate. Reports also show how often the deterministic checks and the judge agree.

## Architecture

```text
 usage logs / Console export                replay JSONL
             │                                   │
             ▼                                   ▼
      ingest/ adapters ─────────────► pydantic v2 records ◄──── pricing.yaml
             │                                   │                (pricing.py)
             ▼                                   ▼
   audit/  DuckDB SQL            simulate/  estimate ─► confirm ─► Batch API
   bleed detectors                          deterministic checks + LLM judge
             │                              DuckDB aggregates, Wilson CIs,
             │                              Pareto frontier
             └──────────────► report/ (Jinja2) ◄───────┘
                          Markdown + self-contained HTML
```

| Module | Responsibility |
| --- | --- |
| `cli/` | Typer commands: `ingest`, `audit`, `simulate`, `report`, `route`, one module each |
| `ingest/` | Console CSV/JSON, JSONL and Claude Code adapters; file, folder and glob inputs |
| `pricing.py` | Loads `pricing.yaml` and computes per-request cost |
| `audit/` | Bleed detection in DuckDB SQL |
| `timefilter.py` | `--since`/`--until` parsing and the time-window filter (applied in DuckDB) |
| `simulate/` | Cost estimate, batch submission, graders, statistics, summaries |
| `route/` | The learned router: labels, cross-validation (scikit-learn, optional) and a pure-Python runtime |
| `report/` | Report rendering and templates |
| `ci/` | The GitHub Action's command builder and job summary (`action.yml` runs them by path) |

Design choices:

- **Pricing is data.** Rates, price cliffs, cache multipliers, batch discounts and audit
  thresholds live in [`pricing.yaml`](pricing.yaml), which records its source and retrieval
  date. Check it against current pricing before relying on the figures. Set `TRIAGE_PRICING`
  to use your own file.
- **Exact per-request pricing.** `pricing.py` computes costs as `Decimal`.
- **Spend is visible first.** Every simulation prints an estimate before submitting anything.
- **Data stays local for audits.** `simulate` sends the replayed requests, and the judge's
  comparison of both responses, to the Anthropic API.

Out of scope for v1: live proxying, multi-turn or agentic replay, third-party observability
adapters and a hosted UI. See [`SPEC.md`](SPEC.md) and [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Help reading the results

If you'd like a second opinion on an audit report or help putting together a replay set,
[open an issue](https://github.com/tharunkrsh/triage/issues). Share the Markdown report rather
than your logs. It contains token counts, costs and system-prompt hashes, never prompt text,
but it can list request IDs and API key, workspace and feature names, so redact any you'd
rather keep private.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Tests run offline with a fake Anthropic client and need no API key.
