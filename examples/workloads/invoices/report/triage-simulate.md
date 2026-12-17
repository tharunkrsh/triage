# Can a cheaper model do the job?

1 model answered 50 real requests from your logs (`replay.jsonl`). Each answer was compared with the one your current model gave. An independent AI judge reviews every answer blind, never knowing which model wrote it. "Passed" counts the answers judged as good as your original.

## What to do next

**Borderline: invoice-extraction on Haiku 5.5.** Haiku 5.5 passed 47 of 50 tests (94%), but its likely range dips to 84%, under your 90% bar, so it can't be called safe yet. Switch if top quality isn't critical for invoice-extraction: it saves about $73.83 a month at 8,000 requests a month (your --volume). Otherwise stay on Sonnet 5.5, with no savings. Testing more requests narrows the range.

**If invoice-extraction can wait, use the Batch API.** If nobody waits on invoice-extraction's answers within seconds (back-office or overnight work, say), the Batch API answers within 24 hours, usually within an hour, at half price: about $39.46 a month at 8,000 requests a month (your --volume).

**How to make a switch.** Changing the model name in your code is usually a one-line change per feature. To route each feature to a different model from config instead, an LLM gateway such as LiteLLM, OpenRouter or Portkey can do it without code changes.

## Summary

| | |
|---|---:|
| Biggest borderline saving, your call | $73.83 a month at 8,000 requests a month (your --volume): invoice-extraction: Sonnet 5.5 → Haiku 5.5 (47/50 passed) |
| Features with a safe switch | 0 of 1 |
| Typical saving if you switch (not proven safe) | 94% |
| Requests tested | 50 |

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| invoice-extraction (v2) | Sonnet 5.5 | Haiku 5.5 | 47/50 | 94% | 83.8% to 97.9% | $9.87 → $0.64 | $9.23 | 94% | Not safe |

## All features combined

| Tested | Passed | Pass rate | Likely range | Cost per 1,000 |
|---|---:|---:|---|---:|
| Haiku 5.5 | 47/50 | 94% | 83.8% to 97.9% | $0.64 |

## Insights

| Feature | Avg prompt | Fixed instructions (≈) | Answer now | Answer on tested models | Refusals (now / tested) | max_tokens → suggested |
|---|---:|---:|---:|---|---:|---:|
| invoice-extraction (v2) | 1,719 | 184 | 643 | Haiku 5.5 931 | 0 / 0 | 4,096 |

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| invoice-extraction | `invoice-12456262` Invoice no: 12456262 Date of issue: 02/22/2012 Seller: Client: Williams and Sons Medina-Kennedy 655 Stephanie Inlet 217 Veronica Glen East James, DC 00603 Floyd… | 1,923 | 2,143 | $0.03 |
| invoice-extraction | `invoice-84422507` Invoice no: 84422507 Date of issue: 12/08/2019 Seller: Client: Shelton Inc Watson, White and Lawrence 6718 Esparza Bridge 5575 Santiago Extension Lake Waltermou… | 1,992 | 1,577 | $0.02 |
| invoice-extraction | `invoice-70372519` Invoice no: 70372519 Date of issue: 05/01/2013 Seller: Client: Williamson, Murphy and Winters Brown, Rodriguez and Lopez 6341 Pamela Views 8747 Charles Alley Sm… | 1,911 | 1,537 | $0.02 |
| invoice-extraction | `invoice-76999802` Invoice no: 76999802 Date of issue: 07/14/2020 Seller: Client: Nolan, Williams and Roach Dixon, Hall and Payne 6916 Terry Forest 104 Maxwell Coves Kelseyland, W… | 1,880 | 1,256 | $0.02 |
| invoice-extraction | `invoice-61356291` Invoice no: 61356291 Date of issue: 09/06/2012 Seller: Client: Chapman, Kim and Green Rodriguez-Stevens 64731 James Branch 2280 Angela Plain Smithmouth, NC 2687… | 1,716 | 1,167 | $0.02 |

## Failures

| Tested | Feature | Requests | Why it failed | Example: request | Example: your original answer | Example: cheaper model's answer |
|---|---|---:|---|---|---|---|
| Haiku 5.5 | invoice-extraction | 1 | Grader scored it 2/5: The candidate fills in net_worth for items 2 and 3 (112.32 and 7.5) even though those values are blank on the invoice. The system prompt says to use 0 for missing values, and the baseline does that. The candidate also leaves the PDF line-break artifact "Ir on" in item 2's description, while the baseline correctly rejoins it as "Iron". The header, parties, IBAN, currency and totals all match. | Invoice no: 61356291  Date of issue:          09/06/2012  Seller:                                     Client: Chapman, Kim and Green                     ... | {"invoice_number":"61356291","issue_date":"2012-09-06","seller":{"name":"Chapman, Kim and Green","address":"64731 James Branch Smithmouth, NC... | {"invoice_number":"61356291","issue_date":"2012-09-06","seller":{"name":"Chapman, Kim and Green","address":"64731 James Branch Smithmouth, NC... |
| Haiku 5.5 | invoice-extraction | 1 | Grader scored it 3/5: Nearly identical to the baseline, with the same numbers (34.00 and 34 are equal values) and the same dates, IDs and totals. But line item 2 keeps the PDF line-wrap artifact "My akka" instead of the rejoined "Myakka" that the baseline produced, so the description is corrupted. | Invoice no: 25342867  Date of issue:          01/10/2015  Seller:                                     Client: Scott LLC                                  ... | {"invoice_number":"25342867","issue_date":"2015-01-10","seller":{"name":"Scott LLC","address":"9711 Baker Estates Suite 344 New Cheryl, MN... | {"invoice_number":"25342867","issue_date":"2015-01-10","seller":{"name":"Scott LLC","address":"9711 Baker Estates Suite 344 New Cheryl, MN... |
| Haiku 5.5 | invoice-extraction | 1 | Grader scored it 3/5: All values, dates, currency and totals match the baseline, and the numeric formatting differences (3.00 vs 3) are equivalent. However, the candidate's first description reads "Derek Stro ng" because the line-wrap split was not rejoined, whereas the baseline correctly gives "Derek Strong"; this corrupts the extracted data. | Invoice no: 26675003  Date of issue:          10/24/2012  Seller:                                     Client: Wright-Lucas                               ... | {"invoice_number":"26675003","issue_date":"2012-10-24","seller":{"name":"Wright-Lucas","address":"602 Lisa Mews Suite 300 Livingstonton, VT... | {"invoice_number":"26675003","issue_date":"2012-10-24","seller":{"name":"Wright-Lucas","address":"602 Lisa Mews Suite 300 Livingstonton, VT... |

## How to read this report

- **Likely range:** a handful of answers can pass by luck, so the true pass rate is very likely (95%) inside this range. Testing more requests narrows it.
- **Safe:** even the low end of the likely range is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran in realtime on the Messages API (standard price) and cost $0.36.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 94.0% [83.8%–97.9%], n=50.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-17 19:15 UTC
