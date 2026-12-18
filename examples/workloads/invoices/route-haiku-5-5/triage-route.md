# Which requests can go to Haiku 5.5?

**Send all invoice-extraction requests to Haiku 5.5: held-out quality 91% [88–94%], cost per 1,000 $10.01 → $0.66, saves 93%; the router found nothing better than sending everything.**

> **Caution:** The likely range reaches down to 88%, below your 90% bar: more labelled requests would narrow it.

A learned router reads each invoice-extraction request and predicts whether Haiku 5.5 would answer it as well as Sonnet 5.5. Every figure below is measured on requests the router never trained on (5-fold cross-validation, with each fold's threshold chosen on its training folds only).

## Routing compared

| Routing | Sent to Haiku 5.5 | Quality [95% range] | Cost per 1,000 | Saving |
| --- | ---: | --- | ---: | ---: |
| Always the original | 0% | 100% (the reference) | $10.01 | – |
| This router | 100% (300/300) | 91.3% [87.6%–94.0%], n=300 | $0.66 | 93% |
| Random, same share | 100% | 91% (expected) | $0.66 | 93% |
| Perfect router | 91% (274/300) | 100.0% [98.7%–100.0%], n=300 | $1.65 | 84% |
| Route everything | 100% (300/300) | 91.3% [87.6%–94.0%], n=300 | $0.66 | 93% |

"Quality" counts a request as passing when it stayed on Sonnet 5.5 (its answer is the reference) or went to Haiku 5.5 and passed. The perfect router knows the answers in advance; no real router gets there. "Random, same share" sends the router's share at random: a router is only worth shipping when it beats that.

## Share routed vs quality (held out)

| Threshold | Sent to Haiku 5.5 | Quality |
| ---: | ---: | ---: |
| 0.00 | 100% | 91.3% |
| 0.05 | 100% | 91.3% |
| 0.10 | 100% | 91.3% |
| 0.15 | 100% | 91.3% |
| 0.20 | 100% | 91.3% |
| 0.25 | 100% | 91.3% |
| 0.30 | 100% | 91.3% |
| 0.35 | 100% | 91.3% |
| 0.40 | 99% | 91.3% |
| 0.45 | 99% | 91.3% |
| 0.50 | 96% | 91.7% |
| 0.55 | 89% | 93.0% |
| 0.60 | 75% | 93.7% |
| 0.65 | 53% | 95.7% |
| 0.70 | 35% | 96.3% |
| 0.75 | 20% | 98.7% |
| 0.80 | 9% | 99.7% |
| 0.85 | 3% | 100.0% |
| 0.90 | 0% | 100.0% |
| 0.95 | 0% | 100.0% |
| 1.00 | 0% | 100.0% |

## The data

- Prompt version: v2 (a router learns from one prompt version only).
- Labelled requests: 300 (274 passed, 26 failed on Haiku 5.5).
- Left out: 0 errored or ungraded, 0 not found in the replay file.
- Signal check: Held-out AUC 0.51 (0.50 is guessing). Held out the router sent every request, so there was no choice to test.
- Shipped: route.json sends 100% of the 300 labelled requests to Haiku 5.5 at threshold 0.0000 (held out: 100%). Per-fold thresholds: 0.000, 0.000, 0.000, 0.000, 0.000.
- Quality bar 90%, seed 0. Costs use the 300 requests with logged usage, at standard rates.

## How to use it

`route.json` holds the whole router. Load it once and call `choose` per request; it needs no scikit-learn (copy `triage/route/runtime.py` into your app if you'd rather not install triage):

```python
from triage.route import choose, load_route, request_text

route = load_route("route.json")  # once, at startup
model = choose(request_text(messages), route)  # "claude-haiku-5-5" or "claude-sonnet-5-5"
response = client.messages.create(model=model, max_tokens=1024, messages=messages)
```

## Limits

This router is only valid for traffic like the logs it learned from. Retrain it when your prompts, your request mix or either model changes, and re-check it with a fresh `triage simulate` run. It reads only the text of the last user message (plus its length and shape), not the system prompt, tools or earlier turns. A 95% range is still a range: roughly one time in twenty the true quality sits outside it.

---
Generated 2026-12-18 00:25 UTC by triage 1.2.0 from `invoices\report`.
