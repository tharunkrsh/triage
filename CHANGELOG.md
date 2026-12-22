# Changelog

## Unreleased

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
