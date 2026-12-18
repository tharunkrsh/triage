# invoices-v4: the invoice extractor, second prompt fix

**Why this exists.** Prompt v3 ([`invoices-v3`](../invoices-v3/DATA.md)) fixed the numbers
(totals 100%, line items 99%) but one new rule, "Do not add commas or any other punctuation to
addresses", made Haiku 5.5 strip commas the invoices print, and it fell to 142 of 300. v3's notes
said it would be the only attempt; after seeing that result we decided on one more. Prompt v4
(`INVOICE_SYSTEM_V4` in `scripts/build_workloads.py`) is v3 with that one sentence removed;
nothing else changes. So the prompt went v2 → v3 → v4 on the same 300 invoices, and all three
results are published.

**Decided before the run (and committed before it):** the same 300 invoices are sent to
Sonnet 5.5 with prompt v4, then replayed on Haiku 5.5 with the Batch API and graded by
Sonnet 5.5, exactly as for v2 and v3, with `--noise-floor`. Success means triage's standard
verdict: Haiku's 95% lower bound reaches the default 90% bar. Whatever comes out is published
here.

**What the files are:** `replay.jsonl` holds the 300 real v4 requests to Sonnet 5.5 and its
answers; `report/` the `triage simulate` run on them. The inputs are the same as
[`invoices/inputs.jsonl`](../invoices/inputs.jsonl) (same sources and licence, see
[`DATA_LICENSES.md`](../DATA_LICENSES.md)).
