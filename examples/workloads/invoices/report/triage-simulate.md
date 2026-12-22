# Can a cheaper model do the job?

**Yes:** Haiku 5.5 can take over invoice-extraction.

The cheaper model (**Haiku 5.5**) answered the same 300 real invoice-extraction requests your app sent to **Sonnet 5.5**, from your log file `replay.jsonl`. Each answer was then checked against your original model's answer by an AI judge (Sonnet 5.5) that didn't know which model wrote it. **Passed** means it was as good as the original.

## Summary

| | |
|---|---:|
| Biggest saving that passed | $9.35 per 1,000 requests: invoice-extraction: Sonnet 5.5 → Haiku 5.5 |
| Features that can switch | 1 of 1 |
| Typical saving, quality passed | 93% cheaper |
| Requests tested | 300 |

## What to do next

**Switch invoice-extraction to Haiku 5.5.** Haiku 5.5 passed 274 of 300 (91%, your bar 90%). Saves $74.80 a month at 8,000 requests a month.


**Batch invoice-extraction if it can wait.** If answers can take up to 24 hours (usually under 1), the Batch API halves the price: saves $40.06 a month at 8,000 requests a month.


**How to switch.**

1. Find the line in your code that calls Claude for invoice-extraction.
2. Change model="claude-sonnet-5-5" to model="claude-haiku-5-5". That is the whole change.
3. After any prompt change, run triage simulate again: it catches a regression before your users do.
4. Many features to switch? A gateway (LiteLLM, OpenRouter, Portkey) sets each feature's model in config instead of code.


## Noise floor

Your current model answered the same requests again and the same judge graded it. No cheaper model can be expected to beat this. It is context only: the 90.0% bar does not move.

- **invoice-extraction (v2):** Sonnet 5.5 agrees with itself 99% of the time [likely 97–99%]. Haiku 5.5's 91% is about 93% of what's achievable.

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| invoice-extraction (v2) | Sonnet 5.5 | Haiku 5.5 | 274/300 | 91% | 87.6% to 94.0% | $10.01 → $0.66 | $9.35 | 93% | Pass |


## Insights

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| invoice-extraction | `invoice-12456262` Invoice no: 12456262 Date of issue: 02/22/2012 Seller: Client: Williams and Sons Medina-Kennedy 655 Stephanie Inlet 217 Veronica Glen East James, DC 00603 Floyd… | 1,923 | 2,143 | $0.03 |
| invoice-extraction | `invoice-92627663` Invoice no: 92627663 Date of issue: 05/12/2018 Seller: Client: Solis Group Nguyen, Ray and Allen 161 Michael Squares 415 Kenneth Locks Fernandezmouth, OK 58557 … | 1,979 | 1,906 | $0.02 |
| invoice-extraction | `invoice-15686725` Invoice no: 15686725 Date of issue: 03/11/2021 Seller: Client: Whitaker, Gray and Green Davidson, Smith and Gill 39588 Thomas Brook 3577 Michael Fields Suite 14… | 1,978 | 1,748 | $0.02 |
| invoice-extraction | `invoice-58303988` Invoice no: 58303988 Date of issue: 08/20/2016 Seller: Client: Deleon and Sons Howard-Mueller 59702 Williams Squares 832 Shane Gateway Deborahmouth, MN 59310 We… | 1,923 | 1,732 | $0.02 |
| invoice-extraction | `invoice-43846862` Invoice no: 43846862 Date of issue: 01/10/2017 Seller: Client: Phillips PLC USCGC Harrington FPO AE 01096 Elliott, Moreno and Garcia 085 Schmitt Loaf Apt. 207 K… | 2,006 | 1,600 | $0.02 |

## Failures

| Tested | Feature | Requests | Score | What was different (original → cheaper model) |
|---|---|---:|---:|---|
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #7 › net_worth: 0 → 299.98 |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…neth Prairie Andreside, …" → "…neth Prairie, Andreside, …"; line_items #1 › description: "…ble Voyage by Alfred Lan…" → "…ble Voyage b y Alfred Lan…"; seller › address: "…stie Freeway New Kimberl…" → "…stie Freeway, New Kimberl…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "…t Medallion Porch Hand K…" → "…t Medallion on Porch Hand K…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #3 › description: "…henie Meyer I Hardback UK …" → "…henie Meyer Hardback UK …" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "…Slippers Zip Fastening 3…" → "…Slippers Zipper Fastening 3…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "9310 Luis Club, West Andrea, IA 85378" → "9310 Luis Club West Andrea, IA 85378"; line_items #4 › net_worth: 0 → 10.95; seller › address: "…Wright Lakes, Lake Bradle…" → "…Wright Lakes Lake Bradle…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #5 › description: "…ic Sneakers 2 Black Blue C…" → "…ic Sneakers Black Blue C…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "8616 Flores Vista Markstad, PA 32021" → "8616 Flores Vista, Markstad, PA 32021"; line_items #5 › net_worth: 0 → 5469.38; seller › address: "…hele Springs Mendozabury,…" → "…hele Springs, Mendozabury,…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…ennifer Pass Apt. 228 Er…" → "…ennifer Pass, Apt. 228 Er…"; seller › address: "… Tyler Track Suite 591 L…" → "… Tyler Track, Suite 591 L…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #5 › net_worth: 0 → 331.5 |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "USS Kaufman FPO AP 23378" → ""; client › name: "Rogers-Brown" → "Rogers-Brown USS Kaufman FPO AP 23378" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | totals › gross: 0 → 79.13 |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Watson Knoll Northjoshuab…" → "…Watson Knoll, Northjoshuab…"; line_items #1 › net_worth: 284.45 → 0; line_items #1 › unit_net_price: 56.89 → 284.45 (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "…Area Rug Soft Mat Palm Le…" → "…Area Rug Sofa Mat Palm Le…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…rtin Heights Apt. 974 No…" → "…rtin Heights, Apt. 974 No…"; seller › address: "77336 Steven Plains East Ann, DC 60349" → "77336 Steven Plains, East Ann, DC 60349" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #5 › net_worth: 0 → 1574.95; seller › address: "…gina Harbors Dylanboroug…" → "…gina Harbors, Dylanboroug…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › description: "…a Carpet Tribal Hand Knotte…" → "…a Carpet Triangle Hand Knotte…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › description: "…titaco Soccer Cleats 3.5…" → "…titaco Socce r Cleats 3.5…"; line_items #2 › description: "…Ninja Turtles D L M R 6i…" → "…Ninja Turtle s D L M R 6i…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | totals › gross: 0 → 584.48 |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…on Underpass Stephaniebo…" → "…on Underpass, Stephaniebo…"; line_items #1 › net_worth: 399.95 → 0; line_items #1 › unit_net_price: 79.99 → 399.95 (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #1 › description: "… Scene Hand Knotted Silk…" → "… Scene Hand and Knotted Silk…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "903 Rowe Parks Carrieburgh, AR 83973" → "903 Rowe Parks, Carrieburgh, AR 83973"; seller › address: "…l Extensions Debraboroug…" → "…l Extensions, Debraboroug…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › quantity: 5 → 0 |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › description: "…Sleeveless Dress WOMENS …" → "…Sleeveless D ress WOMENS …"; line_items #2 › description: "…ther Black Knit Dress Si…" → "…ther Black K nit Dress Si…"; line_items #3 › description: "…ockets &amp; Floral Sleeves …" → "…ockets &amp; Flo ral Sleeves …" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "… Jr Soccer Cleats Size 2…" → "… Jr Soccer C leats Size 2…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "6481 Brenda Mills Medinaville, AR 71900" → "6481 Brenda Mills, Medinaville, AR 71900"; line_items #2 › description: "…ess L Mandarin Collar" → "…ess L Mandar in Collar"; seller › address: "…nzalez Parks Lake Peterm…" → "…nzalez Parks, Lake Peterm…" |

## How to read this report

- **Pass:** the cheaper model's pass rate is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Too few tested:** fewer than 20 requests were graded, so it is not a pass or a fail yet. Set the minimum with `--min-requests`.
- **Likely range:** how much the pass rate could move on other requests (95% confidence). Testing more requests narrows it.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran on the Batch API (half price) and cost $3.59.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 91.3% [87.6%–94.0%], n=300.
- **Noise floor:** how often your current model agrees with its own earlier answers when asked again, graded the same way. It shows how much of a cheaper model's gap is the original's own inconsistency; it is never a switch and never lowers the bar.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-18 00:00 UTC
