# contracts: review a commercial contract for risk

**What the app does:** an in-house legal team sends each contract to Claude before signature
and gets back JSON: contract type, parties, up to eight risky clauses (exact quote, why it
matters, severity, suggested change), an overall risk rating and a short recommendation.

**What the files are:**

| File | Contents |
|---|---|
| `inputs.jsonl` | 50 real commercial contracts as plain text. |
| `replay.jsonl` | The production log: each contract's real request to **Claude Opus 5.5** and Opus's real answer and token usage, recorded 17 Dec 2026. |
| `report/` | `triage simulate` output for this log. |

**Where the contracts come from:** [CUAD v1](https://www.atticusprojectai.org/cuad), the
Contract Understanding Atticus Dataset (CC BY 4.0): agreements filed publicly with the US SEC.
We took the first 50 contract text files (by file name) between 12 and 30 KB, roughly 3,000
to 7,500 tokens each, unchanged apart from line endings. They name the real companies that
filed them, as the public filings do.

None of the 50 requests errored or was dropped.
