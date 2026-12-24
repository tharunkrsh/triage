# Changelog

## Unreleased

- **triage works with an LLM gateway, through files.** `triage route --gateway-config` also
  prints the TOML lines that list the new `route.json` in a gateway's config, named after the
  route's feature; without the flag the output is unchanged. A new README guide, "Use triage
  with a gateway", covers both directions: which fields a gateway should log for `audit` and
  `simulate`, and what it must do to apply a route. New tests hold what a gateway relies on: a
  real gateway usage log ingests with no issues and groups by customer, and
  `src/triage/route/runtime.py` imports only the standard library, so it can be copied as one
  file. triage still has no proxy, SDK wrapper or hosted service.
- **Docs and `--help` only (no behaviour change).** `triage --help` describes what triage does
  (it said "simulate model downgrades offline", but simulate calls the API), lists the commands
  in the order you need them and ends with examples. Each command's `--help` groups its options
  into panels ("What to test", "Cost and speed", "Quality bar", "Monthly savings", "Output"
  for simulate), names values (`MODEL`, `N`, `RATE`) instead of Python types, states every
  default and ends with examples; simulate's help no longer says a judged batch run usually
  takes under an hour (it is two batches, usually under 2 hours). The README gains a quick
  start per mode, a "Features and options" reference with every command and flag (common,
  audit, then simulate, route and the GitHub Action), and task-titled guides that link to it.
  New tests keep the two in step: every CLI option has a reference row and every row names a
  real option, every `triage` command in the README parses, and every anchor resolves.
- **A switch needs at least 20 graded requests before it can pass** (`--min-requests N` on
  `triage simulate`, `triage report` and `triage audit --with-simulation`; `min-requests` in the
  GitHub Action). With fewer, its verdict is "Too few tested (2 of 20)": not a pass and not a
  fail. The reports never count it as a switch (headline, "Features that can switch", "Biggest
  saving that passed", next steps); its next step says to test more requests and how many are
  needed, and the headline answers "Not yet" when that is all there is. It fails the
  `--min-pass-rate` gate and the Action's gate, with a line naming the model and the count,
  because a quality bar can't be met on a handful of requests. In `triage-audit.json` the
  evidence verdict is `"too_few"` with `min_requests` beside it; the outcomes header saves the
  run's `min_requests` for `triage report`. `triage route` already refuses under 100 labelled
  requests, so it never routes on too few. Added on 22 Dec 2026, after the measured-rate rule
  let 2 of 2 count as a pass. The example reports' verdicts are unchanged (each tested at least
  50 requests); only the help text and styles changed.
- **A switch now passes on its measured pass rate** (`--min-pass-rate`, default 90%), not on the
  low end of its 95% likely range, and there is no "borderline" verdict any more. The range is
  still shown beside every pass rate. Changed on 18 Dec 2026, after the invoice example
  (Haiku 5.5, 274 of 300, 91%) had missed the old range-based bar: the old rule failed switches
  whose measured quality was above the bar, which read as wrong to users. The gate in
  `triage simulate`, `triage audit --with-simulation` and the GitHub Action all use the new rule.
- Reports: shorter "What to do next" with a numbered "How to switch"; a "?" beside each section
  heading opens its help; each failure leads with the fields that differ from the original.
