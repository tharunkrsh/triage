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

## Result (18 Dec 2026)

Haiku 5.5 passed **275 of 300 (91.7%)**, likely range 88.0–94.3%. Sonnet 5.5 agreed with
itself 300 of 300. Cost: $3.01 for Sonnet's v4 answers, $3.73 for the test.

- **Against the success test written above** (the 95% lower bound reaching 90%): **not met**.
  The lower bound is 88.0%.
- **Against triage's verdict since 18 Dec** (the measured pass rate reaching the bar; see
  [`CHANGELOG.md`](../../../CHANGELOG.md)): **passes**. That rule changed the same day, while
  this run was in progress and after v2's result; it is not the test this run was registered
  under.
- Removing the address rule undid v3's regression (142 → 275), but the net effect of the v3
  fixes is nil: v2 passed 274 of 300 on the same invoices. The remaining failures are mostly
  PDF line-wrap text ("Soft Mat" read as "Sofa Mat") and commas in addresses.

The run crashed while writing its reports (the report templates changed on disk during the
run). Its saved outcomes were complete; `report/` was written from them afterwards with
triage's own functions, and the judge's cost was totalled from the finished judge batch's
results. No request was sent again.
