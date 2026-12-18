"""Synthetic router data with a learnable signal: requests about handwritten scans fail.

Everything here is made up and offline: no API, no real logs.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from triage.models import UsageRecord
from triage.report.json_out import write_simulation_json
from triage.report.outcomes_out import ReportSettings, write_outcomes
from triage.route.data import LabelCounts, LabelledRequest, RouteData
from triage.simulate.models import (
    CandidateOutcome,
    CandidateSummary,
    JudgeVerdict,
    ResponseContent,
    SimulationResult,
)
from triage.simulate.stats import wilson_interval

OPUS = "claude-opus-5-5"
HAIKU = "claude-haiku-5-5"

_VENDORS = ["Acme Ltd", "Globex", "Initech", "Umbrella Corp", "Stark Supplies", "Wayne Freight"]
_ITEMS = ["office chairs", "printer toner", "cloud hosting", "consulting hours", "pallets"]
_HARD = ["handwritten scan", "faded handwritten scan", "handwritten photo, rotated"]


def invoice_text(rng: random.Random, hard: bool) -> str:
    vendor, item = rng.choice(_VENDORS), rng.choice(_ITEMS)
    amount = rng.randint(10, 9999)
    lines = [f"Extract the total and vendor from this invoice from {vendor}."]
    if hard:
        lines.append(f"Source: {rng.choice(_HARD)}.")
    lines.append(f"{rng.randint(1, 40)} x {item}, total ${amount}.{rng.randint(0, 99):02d}")
    if rng.random() < 0.5:
        lines.append(f"Due in {rng.choice([14, 30, 60])} days.")
    return "\n".join(lines)


def synthetic_requests(
    n: int = 200, *, seed: int = 0, hard_share: float = 0.3, noise: float = 0.05
) -> list[LabelledRequest]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        hard = rng.random() < hard_share
        fail = rng.random() < (1 - noise if hard else noise)
        out.append(
            LabelledRequest(
                task_id=f"t{i:04d}",
                text=invoice_text(rng, hard),
                passed=not fail,
                candidate_cost=Decimal("0.002"),
                original_cost=Decimal("0.010"),
            )
        )
    return out


def route_data(requests: list[LabelledRequest]) -> RouteData:
    passes = sum(r.passed for r in requests)
    counts = LabelCounts(
        labelled=len(requests),
        passed=passes,
        failed=len(requests) - passes,
        unlabelled=0,
        missing_text=0,
    )
    return RouteData(
        feature="invoice-extraction",
        original_model=OPUS,
        candidate_model=HAIKU,
        requests=requests,
        counts=counts,
    )


def write_run_folder(
    folder: Path,
    requests: list[LabelledRequest],
    *,
    feature: str = "invoice-extraction",
    extra: list[CandidateOutcome] | None = None,
    prompt_versions: tuple[str | None, ...] = (None,),
) -> Path:
    """A folder like a paid `triage simulate` run leaves behind, plus its replay file.

    Each request becomes a replay line on Opus (with logged usage) and a graded Haiku
    outcome; `extra` adds more outcome lines (errored, ungraded, noise floor ...).
    Request i runs prompt version `prompt_versions[i % len(prompt_versions)]`.
    Returns the replay file's path.
    """
    folder.mkdir(parents=True, exist_ok=True)
    replay = folder / "replay.jsonl"
    lines = []
    outcomes = []
    for i, r in enumerate(requests):
        version = prompt_versions[i % len(prompt_versions)]
        lines.append(
            json.dumps(
                {
                    "task_id": r.task_id,
                    "feature": feature,
                    "prompt_version": version,
                    "model": OPUS,
                    "messages": [{"role": "user", "content": r.text}],
                    "baseline_response": "Total: $1.00",
                    "usage": {"input_tokens": 1000, "output_tokens": 200},
                }
            )
        )
        outcomes.append(
            CandidateOutcome(
                task_id=r.task_id,
                feature=feature,
                prompt_version=version,
                model=HAIKU,
                status="succeeded",
                response=ResponseContent(text="Total: $1.00"),
                usage=UsageRecord(model=HAIKU, input_tokens=1000, output_tokens=200),
                sim_cost=Decimal("0.0005"),
                projected_cost=Decimal("0.001"),
                judge=JudgeVerdict(passed=r.passed, score=4 if r.passed else 2, rationale="ok"),
            )
        )
    outcomes.extend(extra or [])
    replay.write_text("\n".join(lines) + "\n", encoding="utf-8")
    when = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    floor = [
        CandidateSummary(
            feature=feature,
            prompt_version=None,
            model=OPUS,
            n=1,
            passes=1,
            pass_rate=wilson_interval(1, 1),
            sim_cost=Decimal(0),
            projected_cost_per_task=Decimal(0),
            cost_per_success=None,
        )
    ]
    result = SimulationResult(
        source=str(replay),
        targets=[HAIKU],
        judge_model=OPUS,
        noise_floor=floor if any(o.noise_floor for o in outcomes) else [],
    )
    write_simulation_json(result, str(replay), folder, generated_at=when)
    settings = ReportSettings(replay=str(replay.resolve()))
    write_outcomes(
        outcomes,
        folder,
        judge_model=OPUS,
        source=str(replay),
        generated_at=when,
        settings=settings,
    )
    return replay
