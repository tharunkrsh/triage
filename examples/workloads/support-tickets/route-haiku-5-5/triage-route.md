# Which requests can go to Haiku 5.5?

**Send 32% of ticket-routing requests to Haiku 5.5: held-out quality 91% [87–93%], cost per 1,000 $16.33 → $11.50, saves 30%.**

> **Caution:** The likely range reaches down to 87%, below your 90% bar: more labelled requests would narrow it.

A learned router reads each ticket-routing request and predicts whether Haiku 5.5 would answer it as well as Opus 5.5. Every figure below is measured on requests the router never trained on (5-fold cross-validation, with each fold's threshold chosen on its training folds only).

## Routing compared

| Routing | Sent to Haiku 5.5 | Quality [95% range] | Cost per 1,000 | Saving |
| --- | ---: | --- | ---: | ---: |
| Always the original | 0% | 100% (the reference) | $16.33 | – |
| This router | 32% (97/300) | 90.7% [86.8%–93.5%], n=300 | $11.50 | 30% |
| Random, same share | 32% | 87% (expected) | $11.20 | 31% |
| Perfect router | 61% (182/300) | 100.0% [98.7%–100.0%], n=300 | $6.95 | 57% |
| Route everything | 100% (300/300) | 60.7% [55.0%–66.0%], n=300 | $0.45 | 97% |

"Quality" counts a request as passing when it stayed on Opus 5.5 (its answer is the reference) or went to Haiku 5.5 and passed. The perfect router knows the answers in advance; no real router gets there. "Random, same share" sends the router's share at random: a router is only worth shipping when it beats that.

## Share routed vs quality (held out)

| Threshold | Sent to Haiku 5.5 | Quality |
| ---: | ---: | ---: |
| 0.00 | 100% | 60.7% |
| 0.05 | 100% | 60.7% |
| 0.10 | 100% | 60.7% |
| 0.15 | 100% | 60.7% |
| 0.20 | 100% | 60.7% |
| 0.25 | 100% | 60.7% |
| 0.30 | 98% | 61.7% |
| 0.35 | 95% | 63.3% |
| 0.40 | 86% | 67.0% |
| 0.45 | 71% | 76.0% |
| 0.50 | 59% | 81.7% |
| 0.55 | 40% | 88.0% |
| 0.60 | 24% | 94.0% |
| 0.65 | 13% | 96.7% |
| 0.70 | 7% | 98.3% |
| 0.75 | 3% | 99.0% |
| 0.80 | 0% | 100.0% |
| 0.85 | 0% | 100.0% |
| 0.90 | 0% | 100.0% |
| 0.95 | 0% | 100.0% |
| 1.00 | 0% | 100.0% |

## The data

- Prompt version: v3 (a router learns from one prompt version only).
- Labelled requests: 300 (182 passed, 118 failed on Haiku 5.5).
- Left out: 0 errored or ungraded, 0 not found in the replay file.
- Signal check: Held-out AUC 0.62 (0.50 is guessing). Sending a random 32% would keep quality at 87% on average. The chance that a random pick of that size fails as rarely as the router's did is p = 0.007 (one-sided hypergeometric test; below 0.05 counts as a learned signal): better than random.
- Shipped: route.json sends 45% of the 300 labelled requests to Haiku 5.5 at threshold 0.5596 (held out: 32%). Per-fold thresholds: 0.551, 0.587, 0.574, 0.578, 0.587.
- Quality bar 90%, seed 0. Costs use the 300 requests with logged usage, at standard rates.

## How to use it

`route.json` holds the whole router. Load it once and call `choose` per request; it needs no scikit-learn (copy `triage/route/runtime.py` into your app if you'd rather not install triage):

```python
from triage.route import choose, load_route, request_text

route = load_route("route.json")  # once, at startup
model = choose(request_text(messages), route)  # "claude-haiku-5-5" or "claude-opus-5-5"
response = client.messages.create(model=model, max_tokens=1024, messages=messages)
```

## Limits

This router is only valid for traffic like the logs it learned from. Retrain it when your prompts, your request mix or either model changes, and re-check it with a fresh `triage simulate` run. It reads only the text of the last user message (plus its length and shape), not the system prompt, tools or earlier turns. A 95% range is still a range: roughly one time in twenty the true quality sits outside it.

---
Generated 2026-12-18 00:25 UTC by triage 1.2.0 from `support-tickets\report`.
