"""Per-feature insights from a replay, aggregated in DuckDB.

Prompt size, how long each model's answers are, refusals, how much max_tokens headroom goes
unused, and the most expensive logged requests. Token counts come from the logged usage
(production) and the replay's reported usage (tested models); the system prompt's share is
estimated at 4 characters per token.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from triage.db import UsageDb, usd
from triage.pricing import PricingTable, UnknownModelError
from triage.simulate.insight_models import CostlyRequest, FeatureInsights, ModelOutput
from triage.simulate.models import CandidateOutcome, ReplayTask

CHARS_PER_TOKEN = 4
PRICIEST = 5
_EXCERPT = 160

_TASKS = {
    "feature": "VARCHAR",
    "prompt_version": "VARCHAR",
    "task_id": "VARCHAR",
    "system_tokens": "BIGINT",
    "input": "BIGINT",
    "output": "BIGINT",
    "max_tokens": "BIGINT",
    "cost": "DOUBLE",
    "refusal": "BOOLEAN",
    "request": "VARCHAR",
}
_OUTCOMES = {
    "feature": "VARCHAR",
    "prompt_version": "VARCHAR",
    "model": "VARCHAR",
    "ok": "BOOLEAN",
    "output": "BIGINT",
    "refusal": "BOOLEAN",
}

_BY_FEATURE = """
SELECT feature, prompt_version, COUNT(*) AS requests,
       ROUND(AVG(input)) AS avg_input, ROUND(AVG(system_tokens)) AS system_tokens,
       ROUND(AVG(output)) AS avg_output, MAX(max_tokens) AS max_tokens,
       MAX(output) AS largest_output, COUNT(*) FILTER (WHERE refusal) AS refusals
FROM tasks GROUP BY ALL
"""
_BY_MODEL = """
SELECT feature, prompt_version, model,
       COUNT(*) FILTER (WHERE ok) AS answers,
       ROUND(AVG(output) FILTER (WHERE ok)) AS avg_output,
       MAX(output) AS largest_output,
       COUNT(*) FILTER (WHERE refusal) AS refusals
FROM outcomes GROUP BY ALL ORDER BY model
"""
_PRICIEST = f"""
SELECT * FROM (
    SELECT feature, prompt_version, task_id, cost, input, output, request,
           ROW_NUMBER() OVER (
               PARTITION BY feature, prompt_version ORDER BY cost DESC, task_id
           ) AS rank
    FROM tasks WHERE cost IS NOT NULL
) WHERE rank <= {PRICIEST} ORDER BY rank
"""


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def _request(task: ReplayTask) -> str:
    users = [m for m in task.messages if m.get("role") == "user"]
    text = " ".join(_text(users[-1].get("content")).split()) if users else ""
    return text if len(text) <= _EXCERPT else text[:_EXCERPT] + "…"


def _cost(task: ReplayTask, pricing: PricingTable) -> float | None:
    if task.baseline_usage is None:
        return None
    try:
        usage = task.baseline_usage.model_copy(update={"is_batch": False})
        return float(pricing.cost(usage).total)
    except UnknownModelError:
        return None


def _task_columns(tasks: Sequence[ReplayTask], pricing: PricingTable) -> list[list[Any]]:
    usage = [t.baseline_usage for t in tasks]
    return [
        [t.feature for t in tasks],
        [t.prompt_version for t in tasks],
        [t.task_id for t in tasks],
        [len(_text(t.system)) // CHARS_PER_TOKEN if t.system else 0 for t in tasks],
        [None if u is None else u.input_tokens for u in usage],
        [None if u is None else u.output_tokens for u in usage],
        [t.max_tokens for t in tasks],
        [_cost(t, pricing) for t in tasks],
        [t.baseline_response.stop_reason == "refusal" for t in tasks],
        [_request(t) for t in tasks],
    ]


def _outcome_columns(outcomes: Sequence[CandidateOutcome]) -> list[list[Any]]:
    return [
        [o.feature for o in outcomes],
        [o.prompt_version for o in outcomes],
        [o.model for o in outcomes],
        [o.status == "succeeded" for o in outcomes],
        [None if o.usage is None else o.usage.output_tokens for o in outcomes],
        [o.response is not None and o.response.stop_reason == "refusal" for o in outcomes],
    ]


def _int(value: Any) -> int | None:
    return None if value is None else int(value)


def feature_insights(
    tasks: Sequence[ReplayTask],
    outcomes: Sequence[CandidateOutcome],
    pricing: PricingTable,
) -> list[FeatureInsights]:
    """One entry per (feature, prompt_version) the replay covered, in feature order."""
    if not tasks:
        return []
    with UsageDb() as db:
        db.create_table("tasks", _TASKS, _task_columns(tasks, pricing))
        db.create_table("outcomes", _OUTCOMES, _outcome_columns(outcomes))
        features = db.rows(_BY_FEATURE)
        models = db.rows(_BY_MODEL)
        priciest = db.rows(_PRICIEST)

    audit = pricing.config.audit
    headroom = None if audit is None else audit.max_tokens_headroom
    result = []
    for row in sorted(features, key=lambda r: (r["feature"] or "", r["prompt_version"] or "")):
        key = (row["feature"], row["prompt_version"])
        mine = [m for m in models if (m["feature"], m["prompt_version"]) == key]
        largest = max(
            (v for v in [row["largest_output"], *(m["largest_output"] for m in mine)] if v),
            default=None,
        )
        suggested = None
        if headroom is not None and largest and row["max_tokens"]:
            candidate = int(Decimal(largest) * headroom)
            suggested = candidate if candidate < row["max_tokens"] else None
        result.append(
            FeatureInsights(
                feature=row["feature"],
                prompt_version=row["prompt_version"],
                requests=row["requests"],
                avg_input_tokens=_int(row["avg_input"]),
                system_prompt_tokens=_int(row["system_tokens"]),
                avg_output_tokens=_int(row["avg_output"]),
                max_tokens=_int(row["max_tokens"]),
                largest_output_tokens=_int(largest),
                suggested_max_tokens=suggested,
                baseline_refusals=row["refusals"],
                models=[
                    ModelOutput(
                        model=m["model"],
                        answers=m["answers"],
                        avg_output_tokens=_int(m["avg_output"]),
                        refusals=m["refusals"],
                    )
                    for m in mine
                ],
                priciest=[
                    CostlyRequest(
                        task_id=p["task_id"],
                        cost=usd(p["cost"]),
                        input_tokens=p["input"] or 0,
                        output_tokens=p["output"] or 0,
                        request=p["request"],
                    )
                    for p in priciest
                    if (p["feature"], p["prompt_version"]) == key
                ],
            )
        )
    return result
