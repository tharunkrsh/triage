# support-tickets-cached: the ticket router after the fix `triage audit` recommends

**Why this exists.** `triage audit` on [`support-tickets`](../support-tickets/DATA.md) found
the router resending the same ~1,600-token instructions with every request, uncached: its top
action is to turn on prompt caching. This workload is that fix, applied and run for real.

**What changed, and nothing else:** the same 300 tickets, the same prompt (v3), the same model
(Opus 5.5) and the same settings, with the instructions marked for prompt caching
(`cache_control: {"type": "ephemeral"}` on the system prompt). Built by
`scripts/build_workloads.py baseline --only support-tickets-cached` on 18 Dec 2026.

**Result:** `triage audit` puts the 300 requests at **$1.85**, against **$4.90** uncached: 62%
less, with no waste left to cut (808k input tokens were read from the cache).

**What the files are:** `replay.jsonl` holds the 300 real requests and Opus 5.5's answers.
The inputs are [`support-tickets/inputs.jsonl`](../support-tickets/inputs.jsonl) (same source,
see [`DATA_LICENSES.md`](../DATA_LICENSES.md)).
