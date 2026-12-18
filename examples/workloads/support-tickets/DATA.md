# support-tickets: route an inbound support ticket

**What the app does:** a support desk for "Acme Cloud" (a made-up file-storage company) sends
every new ticket to Claude with a long, fixed set of routing instructions and gets back JSON:
queue, priority, type, sentiment, tags, whether a human must look, and a one-line summary.

**What the files are:**

| File | Contents |
|---|---|
| `inputs.jsonl` | 300 support tickets (subject + body). **Synthetic**: written by Claude Sonnet 5.5 on 17 Dec 2026, the first 60 in one call (`generation.json` has its token usage), the other 240 in five more calls told to avoid the earlier subjects (12,304 input and 44,505 output tokens). |
| `replay.jsonl` | The production log: each ticket's real request to **Claude Opus 5.5** (system prompt, message, structured-output schema) and Opus's real answer and token usage, recorded 17 Dec 2026. |
| `report/` | `triage simulate` output for this log. |

**How the tickets were made:** only the *structure* follows the public
[Tobi-Bueck/customer-support-tickets](https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets)
dataset: its queue names, and roughly its mix of queues, priorities and ticket types. No text
was copied (that dataset is non-commercial). The generated tickets run shorter than the
source (median 253 characters vs 415). No real people, companies or contact details.

**A mistake left in on purpose:** the ~2,000-token routing instructions are sent with every
request **without prompt caching**. Many real ticket routers do this; it's what `triage audit`
and the report's caching tip are meant to catch.

None of the 300 requests errored or was dropped. Two subject lines repeat; every ticket body is different.
