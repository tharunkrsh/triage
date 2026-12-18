# invoices-v3: the invoice extractor after one prompt fix

**Why this exists.** `triage simulate` on [`invoices`](../invoices/DATA.md) (prompt v2) found
Haiku 5.5 **borderline**: it passed 274 of 300, with a likely range of 88–94%, below the 90%
bar. Its failure list showed four causes, which this one revision (prompt v3, in
`INVOICE_SYSTEM_V3` in `scripts/build_workloads.py`) addresses and nothing else:

1. Words split by the PDF text layer kept as printed ("Socce r Cleats"): rejoin them.
2. Blank amounts calculated from other numbers: a blank stays 0.
3. Commas added to addresses: copy them exactly.
4. Numbers read into the wrong column: the column order is spelled out.

**Decided before the run (and committed before it):** the same 300 invoices are sent to
Sonnet 5.5 with prompt v3 (the new production answers), then replayed on Haiku 5.5 with the
Batch API and graded by Sonnet 5.5, exactly as for v2, with `--noise-floor`. Success means
triage's standard verdict: Haiku's 95% lower bound reaches the default 90% bar. One attempt;
whatever comes out is published here, and the prompt is not revised again.

**What the files are:** `replay.jsonl` holds the 300 real v3 requests to Sonnet 5.5 and its
answers; `report/` the `triage simulate` run on them. The inputs are the same as
[`invoices/inputs.jsonl`](../invoices/inputs.jsonl) (same sources and licence, see
[`DATA_LICENSES.md`](../DATA_LICENSES.md)).

## Result (18 Dec 2026): worse, not better

Haiku 5.5 passed **142 of 300 (47%)**, down from 274 of 300 on v2. Sonnet 5.5 agreed with
itself 94% of the time (99% on v2). The numbers improved (totals now match 100%, every
line-item number 99%), but **one new rule backfired**: "Do not add commas or any other
punctuation to addresses". These invoices print commas ("New James, MA 46228"); Sonnet kept
them, Haiku took the rule as "remove commas", and 152 of its failures are about addresses
(addresses match only 47%). The prompt change looked like an improvement and quietly broke the
cheaper model on one field; re-testing caught it before it shipped, which is what `triage
simulate` is for. As decided before the run, this is published as is.
