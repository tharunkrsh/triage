# ruff: noqa: E501  (long literal sentences in generated demo content)
"""Generate examples/demo-replay.jsonl: synthetic, realistically sized replay tasks.

Four features, 60 requests each, on the same models as examples/sample-usage.jsonl, so
`triage audit --with-simulation` can merge the results. Prompts are long enough (support
threads, code diffs, documents, SQL schemas) that the costs look like production traffic.
All content is made up. Seeded, so the file is reproducible:

    uv run python scripts/make_demo_replay.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "examples" / "demo-replay.jsonl"
PER_FEATURE = 60
CHARS_PER_TOKEN = 4

PRODUCTS = ["invoices", "payouts", "the API", "SSO", "exports", "the mobile app", "webhooks"]
NAMES = ["Priya", "Tom", "Aisha", "Marco", "Chen", "Sofia", "Daniel", "Fatima", "Lukas", "Mei"]
COMPANIES = ["Northwind", "Acme Logistics", "Brightline Health", "Kestrel Labs", "Oakridge"]
VERBS = ["fails", "times out", "shows the wrong total", "is missing rows", "returns a 500"]
CATEGORIES = {
    "billing": ["charged twice", "refund", "invoice total", "VAT", "card declined"],
    "bug": ["error 500", "crash", "blank page", "wrong timezone", "export broken"],
    "account": ["reset password", "add a seat", "change owner", "2FA", "locked out"],
    "how_to": ["set up webhooks", "bulk import", "custom fields", "API keys", "reports"],
}
PRIORITY = ["low", "medium", "high", "urgent"]

SUPPORT_SYSTEM = (
    "You triage customer support tickets for Ledgerly, a B2B invoicing and payouts product.\n"
    "Read the whole thread, including quoted earlier replies, and classify the latest state "
    "of the issue.\n\nCategories:\n"
    "- billing: charges, refunds, invoices we sent the customer, VAT, failed card payments\n"
    "- bug: something in the product behaves incorrectly or errors\n"
    "- account: users, seats, permissions, login, 2FA, ownership changes\n"
    "- how_to: the product works but the customer needs guidance\n\n"
    "Priority:\n- urgent: the customer cannot get paid or cannot pay right now\n"
    "- high: a workflow is blocked for many users, or money is wrong\n"
    "- medium: a workaround exists\n- low: questions and cosmetic issues\n\n"
    'Reply with JSON only: {"category": ..., "priority": ...}. No prose.'
)
CODE_SYSTEM = (
    "You are a senior engineer reviewing a pull request in a Python payments service. "
    "Lead with bugs, security problems and risky behaviour changes, then smaller issues. "
    "Quote the line you mean. Be specific and concise; skip praise. If the change is safe, "
    "say so in one sentence."
)
DOC_SYSTEM = (
    "Summarise the internal document for a busy executive. Five bullet points at most: "
    "decisions, owners, deadlines, risks and money. Use the document's own numbers."
)
SQL_SYSTEM = (
    "You answer analytics questions for the finance team by writing one read-only SQL query "
    "against the warehouse schema below and calling the run_sql tool with it. Use only the "
    "tables and columns that exist. Always filter on the date range the question implies."
)
SQL_TOOL = {
    "name": "run_sql",
    "description": "Run one read-only SQL query against the finance warehouse.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
}


def tokens(*texts: str) -> int:
    return sum(len(t) for t in texts) // CHARS_PER_TOKEN


def support_task(rng: random.Random, i: int) -> dict:
    category = rng.choice(list(CATEGORIES))
    topic = rng.choice(CATEGORIES[category])
    priority = rng.choices(PRIORITY, weights=[3, 4, 3, 1])[0]
    who, company = rng.choice(NAMES), rng.choice(COMPANIES)
    turns = []
    for t in range(rng.randint(4, 8)):
        speaker = who if t % 2 == 0 else "Ledgerly Support"
        product, verb = rng.choice(PRODUCTS), rng.choice(VERBS)
        turns.append(
            f"From: {speaker}\n"
            + " ".join(
                rng.choice(
                    [
                        f"Following up on the {topic} issue at {company}.",
                        f"Since Monday {product} {verb} for about {rng.randint(3, 40)} of our users.",
                        f"We have {rng.randint(2, 90)} invoices waiting on this, total "
                        f"${rng.randint(1, 95)},{rng.randint(100, 999)}.",
                        "I attached the screenshot and the request IDs from the dashboard.",
                        "Can you confirm whether this is on your side or ours?",
                        "Our finance team closes the month on Friday, so timing matters.",
                        "Thanks for the quick reply earlier, but the problem is still there.",
                        f"Steps: open {product}, filter by last month, click export.",
                    ]
                )
                for _ in range(rng.randint(5, 9))
            )
        )
    thread = "\n\n---\n\n".join(turns)
    answer = json.dumps({"category": category, "priority": priority})
    return {
        "task_id": f"support-triage-{i:03d}",
        "feature": "support-triage",
        "prompt_version": "v3",
        "baseline_model": "claude-opus-5",
        "system": SUPPORT_SYSTEM,
        "messages": [{"role": "user", "content": thread}],
        "baseline_response": answer,
        "expected_schema": {
            "type": "object",
            "required": ["category", "priority"],
            "properties": {
                "category": {"enum": list(CATEGORIES)},
                "priority": {"enum": PRIORITY},
            },
        },
        "max_tokens": 256,
        "usage": {"input_tokens": tokens(SUPPORT_SYSTEM, thread), "output_tokens": 16},
    }


def _function(rng: random.Random) -> list[str]:
    name = rng.choice(["settle", "reconcile", "apply_fee", "refund", "split_payout", "post_ledger"])
    arg = rng.choice(["invoice", "payout", "batch", "account"])
    body = [f"def {name}_{rng.randint(1, 99)}({arg}, *, dry_run=False):"]
    for _ in range(rng.randint(8, 16)):
        body.append(
            "    "
            + rng.choice(
                [
                    f"total = sum(line.amount for line in {arg}.lines)",
                    f"if {arg}.currency != settings.BASE_CURRENCY:",
                    f"    total = fx.convert(total, {arg}.currency, settings.BASE_CURRENCY)",
                    f"fee = (total * Decimal('{rng.randint(1, 4)}.{rng.randint(0, 9)}') / 100).quantize(CENT)",
                    f"logger.info('processing %s', {arg}.id)",
                    f"ledger.post({arg}.id, total - fee, idempotency_key={arg}.id)",
                    "if dry_run:\n        return total",
                    f"retries = {rng.randint(1, 5)}",
                    f"db.execute('UPDATE payouts SET status = %s WHERE id = %s', (status, {arg}.id))",
                ]
            )
        )
    return body


def code_task(rng: random.Random, i: int) -> dict:
    hunks = []
    for _ in range(rng.randint(3, 6)):
        before, after = _function(rng), _function(rng)
        hunks.append(
            f"@@ -{rng.randint(10, 400)},{len(before)} +{rng.randint(10, 400)},{len(after)} @@\n"
            + "\n".join("-" + line for line in before)
            + "\n"
            + "\n".join("+" + line for line in after)
        )
    path = rng.choice(["payments/settle.py", "ledger/post.py", "payouts/split.py", "fees.py"])
    diff = (
        f"Review this change.\n```diff\n--- a/{path}\n+++ b/{path}\n" + "\n".join(hunks) + "\n```"
    )
    answer = (
        f"Bug: `{path}` now posts `total - fee` before the currency conversion, so non-"
        "base-currency payouts are booked at the wrong amount. Move the `fx.convert` call above "
        "the fee calculation.\nRisk: the UPDATE runs before `ledger.post`, so a failed post "
        "leaves the payout marked settled; wrap both in one transaction.\nMinor: the log line "
        "should include the amount for reconciliation."
    )
    return {
        "task_id": f"code-review-{i:03d}",
        "feature": "code-review",
        "prompt_version": "v5",
        "baseline_model": "claude-opus-5",
        "system": CODE_SYSTEM,
        "messages": [{"role": "user", "content": diff}],
        "baseline_response": answer,
        "max_tokens": 2048,
        "usage": {
            "input_tokens": tokens(CODE_SYSTEM, diff),
            "output_tokens": rng.randint(260, 520),
        },
    }


def doc_task(rng: random.Random, i: int) -> dict:
    team = rng.choice(["Finance", "Payments", "Risk", "Platform", "Sales Ops"])
    paragraphs = []
    for p in range(rng.randint(14, 24)):
        paragraphs.append(
            f"{p + 1}. "
            + " ".join(
                rng.choice(
                    [
                        f"{team} proposes moving {rng.choice(PRODUCTS)} to the new vendor by Q{rng.randint(1, 4)}.",
                        f"The estimated cost is ${rng.randint(20, 900)}k per year, against ${rng.randint(20, 900)}k today.",
                        f"{rng.choice(NAMES)} owns the migration plan; review is due on the {rng.randint(1, 28)}th.",
                        "Legal flagged the data-processing addendum as a blocker until it is signed.",
                        f"Churn among accounts using {rng.choice(PRODUCTS)} rose {rng.randint(1, 9)}.{rng.randint(0, 9)}% last quarter.",
                        "The pilot with three customers finished without incidents.",
                        "Open question: whether support headcount changes if volume drops.",
                        f"Risk: a {rng.randint(2, 14)}-day freeze during cutover affects month-end close.",
                    ]
                )
                for _ in range(rng.randint(5, 9))
            )
        )
    doc = f"{team} planning memo\n\n" + "\n\n".join(paragraphs)
    answer = (
        f"- Decision: {team} moves to the new vendor next quarter, pending legal sign-off.\n"
        "- Money: annual cost changes as stated in section 2; pilot showed no incidents.\n"
        "- Owner and deadline: migration plan review this month.\n"
        "- Risk: cutover freeze overlaps month-end close.\n"
        "- Open: support headcount impact."
    )
    return {
        "task_id": f"doc-summarise-{i:03d}",
        "feature": "doc-summarise",
        "prompt_version": "v2",
        "baseline_model": "claude-sonnet-4-6",
        "system": DOC_SYSTEM,
        "messages": [{"role": "user", "content": doc}],
        "baseline_response": answer,
        "max_tokens": 1024,
        "usage": {"input_tokens": tokens(DOC_SYSTEM, doc), "output_tokens": rng.randint(110, 190)},
    }


def _schema(rng: random.Random) -> str:
    tables = []
    for name in ["invoices", "invoice_lines", "payouts", "customers", "fx_rates", "refunds"]:
        cols = ["id BIGINT PRIMARY KEY", "created_at TIMESTAMP", "updated_at TIMESTAMP"]
        cols += [
            f"{rng.choice(['amount', 'currency', 'status', 'customer_id', 'region', 'plan'])}_"
            f"{k} {rng.choice(['NUMERIC(18,2)', 'TEXT', 'BIGINT', 'DATE'])}"
            for k in range(rng.randint(10, 18))
        ]
        tables.append(f"CREATE TABLE {name} (\n  " + ",\n  ".join(cols) + "\n);")
    return "\n\n".join(tables)


def sql_task(rng: random.Random, i: int) -> dict:
    schema = _schema(rng)
    month = rng.choice(["September", "October", "November"])
    question = rng.choice(
        [
            f"What was total refunded revenue by region in {month}?",
            f"How many invoices were overdue at the end of {month}, by plan?",
            f"Which 10 customers had the largest payouts in {month}?",
        ]
    )
    system = SQL_SYSTEM + "\n\nSchema:\n" + schema
    query = (
        "SELECT region_1, SUM(amount_2) AS refunded FROM refunds "
        f"WHERE created_at >= DATE '2026-{['09', '10', '11'][rng.randint(0, 2)]}-01' "
        "GROUP BY region_1 ORDER BY refunded DESC"
    )
    return {
        "task_id": f"sql-agent-{i:03d}",
        "feature": "sql-agent",
        "prompt_version": "v4",
        "baseline_model": "claude-opus-5-5",
        "system": system,
        "messages": [{"role": "user", "content": question}],
        "tools": [SQL_TOOL],
        "baseline_response": [
            {
                "type": "tool_use",
                "id": f"toolu_{i:03d}",
                "name": "run_sql",
                "input": {"query": query},
            }
        ],
        "max_tokens": 1024,
        "usage": {
            "input_tokens": tokens(system, question) + 120,
            "output_tokens": rng.randint(70, 140),
        },
    }


def main() -> None:
    rng = random.Random(20261130)
    rows = [
        build(rng, i + 1)
        for build in (support_task, code_task, doc_task, sql_task)
        for i in range(PER_FEATURE)
    ]
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} tasks to {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
