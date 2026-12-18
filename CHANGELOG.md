# Changelog

## Unreleased

- **A switch now passes on its measured pass rate** (`--min-pass-rate`, default 90%), not on the
  low end of its 95% likely range, and there is no "borderline" verdict any more. The range is
  still shown beside every pass rate. Changed on 18 Dec 2026, after the invoice example
  (Haiku 5.5, 274 of 300, 91%) had missed the old range-based bar: the old rule failed switches
  whose measured quality was above the bar, which read as wrong to users. The gate in
  `triage simulate`, `triage audit --with-simulation` and the GitHub Action all use the new rule.
- Reports: shorter "What to do next" with a numbered "How to switch"; a "?" beside each section
  heading opens its help; each failure leads with the fields that differ from the original.
