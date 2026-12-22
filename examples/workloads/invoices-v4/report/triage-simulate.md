# Can a cheaper model do the job?

**Yes:** Haiku 5.5 can take over invoice-extraction.

The cheaper model (**Haiku 5.5**) answered the same 300 real invoice-extraction requests your app sent to **Sonnet 5.5**, from your log file `replay.jsonl`. Each answer was then checked against your original model's answer by an AI judge (Sonnet 5.5) that didn't know which model wrote it. **Passed** means it was as good as the original.

## Summary

| | |
|---|---:|
| Biggest saving that passed | $9.24 per 1,000 requests: invoice-extraction: Sonnet 5.5 → Haiku 5.5 |
| Features that can switch | 1 of 1 |
| Typical saving, quality passed | 92% cheaper |
| Requests tested | 300 |

## What to do next

**Switch invoice-extraction to Haiku 5.5.** Haiku 5.5 passed 275 of 300 (92%, your bar 90%). Saves $9.24 a month at 1,000 requests a month (assumed: set --volume).


**Batch invoice-extraction if it can wait.** If answers can take up to 24 hours (usually under 1), the Batch API halves the price: saves $5.01 a month at 1,000 requests a month (assumed: set --volume).


**How to switch.**

1. Find the line in your code that calls Claude for invoice-extraction.
2. Change model="claude-sonnet-5-5" to model="claude-haiku-5-5". That is the whole change.
3. After any prompt change, run triage simulate again: it catches a regression before your users do.
4. Many features to switch? A gateway (LiteLLM, OpenRouter, Portkey) sets each feature's model in config instead of code.


## Noise floor

Your current model answered the same requests again and the same judge graded it. No cheaper model can be expected to beat this. It is context only: the 90.0% bar does not move.

- **invoice-extraction (v4):** Sonnet 5.5 agrees with itself 100% of the time [likely 99–100%]. Haiku 5.5's 92% is about 92% of what's achievable.

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| invoice-extraction (v4) | Sonnet 5.5 | Haiku 5.5 | 275/300 | 92% | 88.0% to 94.3% | $10.03 → $0.79 | $9.24 | 92% | Pass |


## Insights

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| invoice-extraction | `invoice-84422507` Invoice no: 84422507 Date of issue: 12/08/2019 Seller: Client: Shelton Inc Watson, White and Lawrence 6718 Esparza Bridge 5575 Santiago Extension Lake Waltermou… | 2,170 | 2,111 | $0.03 |
| invoice-extraction | `invoice-93035437` Invoice no: 93035437 Date of issue: 07/23/2017 Seller: Client: Barber LLC Matthews-Bautista 46149 Allen Field 826 Mark Ford Apt. 796 Lake Christopherfort, NV 45… | 2,104 | 1,546 | $0.02 |
| invoice-extraction | `invoice-65524700` Invoice no: 65524700 Date of issue: 02/23/2020 Seller: Client: Kirk-Green Hall-Cole 7858 Christopher Pass 18526 Smith Loop Wellsside, KY 32616 Lake Jeremiah, VT… | 2,079 | 1,550 | $0.02 |
| invoice-extraction | `invoice-80918693` Invoice no: 80918693 Date of issue: 06/19/2020 Seller: Client: Charles-Parsons Jacobs, Patterson and Church 52021 Austin Pike 95607 Sharon Walk Chrisfurt, MN 19… | 2,002 | 1,543 | $0.02 |
| invoice-extraction | `invoice-28294642` Invoice no: 28294642 Date of issue: 04/26/2018 Seller: Client: Shah-Hancock Meyer-Ramirez 5293 Rodgers Ports 525 Torres Ford Apt. 425 South Anne, ND 43365 New S… | 2,105 | 1,505 | $0.02 |

## Failures

| Tested | Feature | Requests | Score | What was different (original → cheaper model) |
|---|---|---:|---:|---|
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "217 Veronica Glen Floydton, AZ 76011" → "217 Veronica Glen, Floydton, AZ 76011"; line_items #1 › description: "…ds 30cm/12inch Round Pad…" → "…ds 30cm/12in ch Round Pad…"; seller › address: "…phanie Inlet East James,…" → "…phanie Inlet, East James,…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…go Extension Port Rebecc…" → "…go Extension, Port Rebecc…"; line_items #2 › description: "…er Intel i5v 8GV 1Tbv WIN…" → "…er Intel i5v8GV 1Tbv WIN…"; line_items #6 › description: "…Core 2216 2. .6GHz /8GB/25…" → "…Core 2216 2.6GHz /8GB/25…" (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…stine Branch Suite 192 L…" → "…stine Branch, Suite 192 L…"; seller › address: "…kins Springs Dudleyport,…" → "…kins Springs, Dudleyport,…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…avala Forges Sullivanbur…" → "…avala Forges, Sullivanbur…"; seller › address: "40533 Joseph Summit Davistown, ME 15851" → "40533 Joseph Summit, Davistown, ME 15851" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #3 › description: "12,95" → ""; line_items #3 › unit_net_price: 0 → 12.95; line_items #4 › description: "200,00" → "" (+3 more) |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "2308 Sarah Island South Larry, NH 84344" → "2308 Sarah Island, South Larry, NH 84344"; seller › address: "9294 Tina Plains East Emily, IL 26489" → "9294 Tina Plains, East Emily, IL 26489" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #2 › description: "…t Medallion Porch Hand K…" → "…t Medallion on Porch Hand K…"; line_items #3 › description: "…de Carpet Kid Friendly Ha…" → "…de Carpet Kindly Friendly Ha…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #1 › description: "…ss sleeveless, size UK 12" → "…ss sleeveles, size UK 12" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "USS Kaufman FPO AP 23378" → "FPO AP 23378"; client › name: "Rogers-Brown" → "Rogers-Brown USS Kaufman" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Marcia Lodge Port Markvi…" → "…Marcia Lodge, Port Markvi…"; line_items #2 › description: "…Area Rug Soft Mat Palm Le…" → "…Area Rug Sofa Mat Palm Le…"; seller › address: "…08 Corey Key East Bobbym…" → "…08 Corey Key, East Bobbym…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #4 › description: "…e Top Lapis Floral Inlay…" → "…e Top Lapis Lazuli Floral Inlay…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #3 › description: "… Black Japan X" → "… Black JapanX"; seller › address: "237 Steven Views Lake Robert, MI 28151" → "237 Steven Views, Lake Robert, MI 28151" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "…ing PC 4.2GHZ Computer 8G…" → "…ing PC 4.2GHz Computer 8G…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #5 › description: "…ss sleeveless, size UK 12" → "…ss sleeveles, size UK 12" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #3 › description: "…B 120GB SSD+ 1TB Win10 WI…" → "…B 120GB SSD+1TB Win10 WI…"; line_items #4 › description: "…GX-212JC 1.2 GHZ 4GB RAM …" → "…GX-212JC 1.2GHZ 4GB RAM …" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › description: "…tors Hardwar" → "…tors Hardware" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…nders Meadow Suite 899 E…" → "…nders Meadow, Suite 899 E…"; seller › address: "…andall Lakes Lake Emilyb…" → "…andall Lakes, Lake Emilyb…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "… Kerr Bypass Apt. 003 Co…" → "… Kerr Bypass, Apt. 003 Co…"; seller › address: "…shall Island Shawnboroug…" → "…shall Island, Shawnboroug…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #1 › description: "…on "PREORDER"" → "…on "PREORDER "" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "832 Shane Gateway West Justin, CA 49833" → "832 Shane Gateway, West Justin, CA 49833"; line_items #7 › vat_rate_percent: 10 → 0; seller › address: "…iams Squares Deborahmout…" → "…iams Squares, Deborahmout…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…atrina Falls Suite 150 C…" → "…atrina Falls, Suite 150 C…"; seller › address: "…r Trafficway South Dusti…" → "…r Trafficway, South Dusti…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | seller › address: "6606 Dunn Alley Lake Sarah, ID 19002" → "6606 Dunn Alley, Lake Sarah, ID 19002" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #4 › description: "…0 Super Game Gamer Master Gam…" → "…0 Super Gamer Master Gam…" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "…ardo Mission South Jonat…" → "…ardo Mission, South Jonat…"; seller › address: "…Angela Plaza New Cindyfo…" → "…Angela Plaza, New Cindyfo…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…dia Mountain Apt. 279 Ch…" → "…dia Mountain, Apt. 279 Ch…"; line_items #1 › description: "… Skennerton- Signed Editi…" → "… Skennerton-Signed Editi…"; seller › address: "…zalez Greens West Patric…" → "…zalez Greens, West Patric…" |

## How to read this report

- **Pass:** the cheaper model's pass rate is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Too few tested:** fewer than 20 requests were graded, so it is not a pass or a fail yet. Set the minimum with `--min-requests`.
- **Likely range:** how much the pass rate could move on other requests (95% confidence). Testing more requests narrows it.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran on the Batch API (half price) and cost $3.73.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 91.7% [88.0%–94.3%], n=300.
- **Noise floor:** how often your current model agrees with its own earlier answers when asked again, graded the same way. It shows how much of a cheaper model's gap is the original's own inconsistency; it is never a switch and never lowers the bar.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-18 16:24 UTC
