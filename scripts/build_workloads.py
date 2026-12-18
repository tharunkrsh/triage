# ruff: noqa: E501  (long lines are prompt prose and printed layouts)
"""Build the demo workloads in examples/workloads/: inputs, then real production-style logs.

    uv run python scripts/build_workloads.py inputs              # free: fetch + prepare inputs
    uv run python scripts/build_workloads.py baseline --env-file PATH   # paid: run the
                                                                 # "production" model, write logs

Three workloads, each the kind of thing companies send to Claude every day:

- support-tickets: route a support ticket (queue, priority, type, sentiment, tags) with a long
  fixed instruction block that is deliberately NOT cached, a common and costly mistake.
  Production model: Opus 5.5. Tickets are synthetic (written by Sonnet 5.5) and modelled on
  the queues, priorities, types and lengths of Tobi-Bueck/customer-support-tickets.
- invoices: extract fields from invoice text into JSON. Production model: Sonnet 5.5. Text is
  rebuilt from the ground-truth fields of "Samples of electronic invoices" (Mendeley Data,
  CC BY 4.0; the invoices themselves are synthetic) in the invoices' printed layout.
- contracts: review a commercial contract for risky clauses. Production model: Opus 5.5.
  Contracts are real SEC-filed agreements from CUAD v1 (CC BY 4.0), under ~8k tokens.

Every request uses structured outputs (output_config.format), as a production app would.
The API key is read from --env-file or the environment and never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples" / "workloads"
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
CONCURRENCY = 8
HF = "https://huggingface.co"
CUAD_DIR = "CUAD_v1/full_contract_txt"
CONTRACTS, INVOICES, TICKETS = 50, 50, 60
MIN_BYTES, MAX_BYTES = 12_000, 30_000  # ~3k-7.5k tokens of contract text


# --------------------------------------------------------------------------- helpers


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "triage-workload-builder"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _client(env_file: str | None) -> Any:
    import anthropic

    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if env_file:
        for line in Path(env_file).read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "ANTHROPIC_API_KEY" and value.strip():
                key = value.strip().strip('"').strip("'")
    if not key:
        sys.exit("no ANTHROPIC_API_KEY (set it, or pass --env-file)")
    return anthropic.Anthropic(api_key=key, max_retries=6, timeout=900.0)


# --------------------------------------------------------------------------- prompts

TICKET_SCHEMA = {
    "type": "object",
    "properties": {
        "queue": {
            "type": "string",
            "enum": [
                "Technical Support",
                "Product Support",
                "Customer Service",
                "IT Support",
                "Billing and Payments",
                "Returns and Exchanges",
                "Service Outages and Maintenance",
                "Sales and Pre-Sales",
                "Human Resources",
                "General Inquiry",
            ],
        },
        "priority": {"type": "string", "enum": ["critical", "high", "medium", "low", "very_low"]},
        "type": {"type": "string", "enum": ["Incident", "Request", "Problem", "Change"]},
        "sentiment": {"type": "string", "enum": ["angry", "frustrated", "neutral", "positive"]},
        "tags": {"type": "array", "items": {"type": "string"}},
        "needs_human": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": ["queue", "priority", "type", "sentiment", "tags", "needs_human", "summary"],
    "additionalProperties": False,
}

TICKET_SYSTEM = """You are the ticket router for Acme Cloud, a cloud file storage and team collaboration product sold to small and mid-sized businesses. Every new support email or web-form ticket comes to you first. You decide where it goes and how urgent it is, so that the right team picks it up within its service-level target. You never reply to the customer yourself.

## Queues

Route each ticket to exactly one queue.

- **Technical Support**: the product misbehaves for this customer: sync errors, files not uploading or downloading, desktop or mobile app crashes, error codes, slow performance on one account, integrations (Slack, Microsoft 365, Google Workspace, Zapier) failing for them.
- **Product Support**: how-to questions and usage guidance: how to share a folder, set permissions, restore a version, use a feature, configure an integration. Nothing is broken; they need help using it.
- **Customer Service**: account administration and general account matters that need a person: changing the account owner, merging accounts, updating company details, complaints about service quality that aren't about a specific bug or bill.
- **IT Support**: the customer's IT administrator is asking about enterprise setup: SSO/SAML, SCIM provisioning, device management, audit logs, data residency, security questionnaires, firewall and proxy settings.
- **Billing and Payments**: invoices, charges, refunds, failed payments, plan changes, VAT and tax details, payment methods, receipts.
- **Returns and Exchanges**: hardware returns for the Acme Cloud Box (our on-site backup appliance) and exchanges of faulty units.
- **Service Outages and Maintenance**: reports that suggest the service is down or degraded for many users at once, or questions about scheduled maintenance windows and status-page incidents.
- **Sales and Pre-Sales**: prospects and customers asking about buying more: quotes, upgrades to Business or Enterprise, volume pricing, trials, demos, procurement paperwork for a new purchase.
- **Human Resources**: job applications, recruiter outreach, employment verification requests and anything about working at Acme Cloud.
- **General Inquiry**: everything else, including partnership requests, press, and messages too vague to route.

If a ticket covers two areas, route it by what blocks the customer most right now. A refund request caused by an outage goes to Billing and Payments only if the outage is over; if they are still down, it goes to Service Outages and Maintenance.

## Priority

- **critical**: the customer's whole team cannot work (no access at all, data appears lost, security breach suspected) or a many-customer outage.
- **high**: a core workflow is broken for several people, a deadline within 48 hours is at risk, or the account is about to be suspended.
- **medium**: one person is blocked, or a feature is broken but there is a workaround.
- **low**: questions, how-to requests and minor annoyances.
- **very_low**: feedback, feature ideas, newsletters and messages that need no action.

Raise priority one level when the customer says they are on the Enterprise plan or mentions a legal, regulatory or security deadline. Never lower priority because the customer is rude.

## Type

- **Incident**: something stopped working that worked before.
- **Problem**: a recurring or underlying issue (it keeps happening, several incidents, a pattern).
- **Request**: they want something done or answered: information, a change to their account, a refund.
- **Change**: they ask us to change configuration, plan, users or settings on their behalf at a planned time.

## Sentiment

Classify the customer's tone: **angry** (hostile, threatening to leave, all caps, insults), **frustrated** (annoyed, repeated contact, disappointed but civil), **neutral**, or **positive** (thankful, complimentary).

## Tags

Add two to five short tags from this list, most specific first: Sync, Upload, Download, Desktop App, Mobile App, Web App, Integration, Permissions, Sharing, Versioning, Performance, Crash, Error Code, Login, SSO, Security, Data Loss, Outage, Maintenance, Invoice, Refund, Payment, Plan Change, Tax, Hardware, Return, Feature Request, Feedback, Documentation, Onboarding, Account, Compliance, Pricing, Trial, Recruiting. Use only tags from this list.

## Needs a human

Set needs_human to true when the ticket mentions legal action, a data-protection request (access, deletion, GDPR, CCPA), a suspected security breach, a request to cancel the whole account, or when the customer has written about the same problem before and is still unhappy. Otherwise false.

## Summary

Write one plain sentence (under 25 words) that tells the receiving team what the customer needs. Do not include personal data such as email addresses or phone numbers in the summary.

## Examples

Ticket: "Hi, since this morning none of our 40 staff can log in through Okta, we get error SAML-403. We're on Enterprise. Please help ASAP, payroll runs today."
Answer: {"queue": "IT Support", "priority": "critical", "type": "Incident", "sentiment": "frustrated", "tags": ["SSO", "Login", "Error Code"], "needs_human": false, "summary": "Enterprise customer's whole team cannot log in via Okta SSO (SAML-403) since this morning."}

Ticket: "How do I stop people outside my company from opening links I share?"
Answer: {"queue": "Product Support", "priority": "low", "type": "Request", "sentiment": "neutral", "tags": ["Sharing", "Permissions"], "needs_human": false, "summary": "Customer wants to restrict shared links to people inside their organisation."}

Ticket: "You charged us twice for November. Third time I'm writing about this. Fix it or we cancel."
Answer: {"queue": "Billing and Payments", "priority": "high", "type": "Problem", "sentiment": "angry", "tags": ["Invoice", "Refund", "Payment"], "needs_human": true, "summary": "Customer was double-charged for November, has written three times and threatens to cancel."}

Ticket: "Love the new version history view, saved me yesterday. Any chance of a dark mode?"
Answer: {"queue": "General Inquiry", "priority": "very_low", "type": "Request", "sentiment": "positive", "tags": ["Feature Request", "Feedback"], "needs_human": false, "summary": "Customer praises version history and asks for a dark mode."}

Return only the routing decision."""

INVOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "invoice_number": {"type": "string"},
        "issue_date": {"type": "string", "description": "ISO 8601, YYYY-MM-DD"},
        "seller": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "address": {"type": "string"},
                "tax_id": {"type": "string"},
            },
            "required": ["name", "address", "tax_id"],
            "additionalProperties": False,
        },
        "client": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "address": {"type": "string"},
                "tax_id": {"type": "string"},
            },
            "required": ["name", "address", "tax_id"],
            "additionalProperties": False,
        },
        "iban": {"type": "string"},
        "currency": {"type": "string"},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit_net_price": {"type": "number"},
                    "net_worth": {"type": "number"},
                    "vat_rate_percent": {"type": "number"},
                    "gross_worth": {"type": "number"},
                },
                "required": [
                    "description",
                    "quantity",
                    "unit_net_price",
                    "net_worth",
                    "vat_rate_percent",
                    "gross_worth",
                ],
                "additionalProperties": False,
            },
        },
        "totals": {
            "type": "object",
            "properties": {
                "net": {"type": "number"},
                "vat": {"type": "number"},
                "gross": {"type": "number"},
            },
            "required": ["net", "vat", "gross"],
            "additionalProperties": False,
        },
    },
    "required": [
        "invoice_number",
        "issue_date",
        "seller",
        "client",
        "iban",
        "currency",
        "line_items",
        "totals",
    ],
    "additionalProperties": False,
}

INVOICE_SYSTEM = """You extract structured data from supplier invoices for an accounts-payable team. The text comes from a PDF text layer, so columns may be run together and numbers use a comma as the decimal separator (7,50 means 7.50).

Rules:
- Copy names, addresses, tax IDs and the IBAN exactly as printed, without the field labels.
- Convert every amount to a plain number with a dot as the decimal separator. Quantities too.
- issue_date must be ISO 8601 (YYYY-MM-DD). Dates on these invoices are written MM/DD/YYYY.
- vat_rate_percent is a number: 10% becomes 10.
- currency is the ISO code for the symbol in the totals ($ is USD).
- Keep line items in the order printed. Do not invent items or totals; if a value is missing, use an empty string or 0."""

# v3: one revision made after `triage simulate` on v2 (Haiku 5.5 borderline, 274/300). It only
# addresses the causes the report's failure list showed; see examples/workloads/invoices-v3/DATA.md.
INVOICE_SYSTEM_V3 = """You extract structured data from supplier invoices for an accounts-payable team. The text comes from a PDF text layer, so columns may be run together and numbers use a comma as the decimal separator (7,50 means 7.50).

Rules:
- Copy names, addresses, tax IDs and the IBAN exactly as printed, without the field labels. Do not add commas or any other punctuation to addresses.
- The text layer can split a word across a line break or put a stray space inside a word (for example "Socce r Cleats", or a description that continues on the next line). In descriptions, rejoin these pieces into the words that were printed; never add, drop or change words.
- The item columns are, in order: No., Description, Qty, UM, Net price (per unit), Net worth, VAT [%], Gross worth. Read each number into its own column.
- Convert every amount to a plain number with a dot as the decimal separator. Quantities too.
- If an amount or quantity is blank on the invoice, use 0. Never calculate a missing value from the other numbers, even when you could.
- issue_date must be ISO 8601 (YYYY-MM-DD). Dates on these invoices are written MM/DD/YYYY.
- vat_rate_percent is a number: 10% becomes 10.
- currency is the ISO code for the symbol in the totals ($ is USD).
- Keep line items in the order printed. Do not invent items or totals; if a text value is missing, use an empty string."""

# v4: v3 with its address rule removed (that rule made Haiku strip printed commas; see
# examples/workloads/invoices-v4/DATA.md). Nothing else changes.
INVOICE_SYSTEM_V4 = INVOICE_SYSTEM_V3.replace(
    " Do not add commas or any other punctuation to addresses.", ""
)
assert INVOICE_SYSTEM_V4 != INVOICE_SYSTEM_V3

CONTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "contract_type": {"type": "string"},
        "parties": {"type": "array", "items": {"type": "string"}},
        "risks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "clause_type": {"type": "string"},
                    "quote": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "suggested_change": {"type": "string"},
                },
                "required": [
                    "clause_type",
                    "quote",
                    "why_it_matters",
                    "severity",
                    "suggested_change",
                ],
                "additionalProperties": False,
            },
        },
        "overall_risk": {"type": "string", "enum": ["high", "medium", "low"]},
        "summary": {"type": "string"},
    },
    "required": ["contract_type", "parties", "risks", "overall_risk", "summary"],
    "additionalProperties": False,
}

CONTRACT_SYSTEM = """You are a senior commercial lawyer reviewing contracts for an in-house legal team before signature. Your reader is a busy general counsel who will only read your findings, not the contract.

Review the contract for the clauses that create real business or legal risk. Look in particular for: uncapped or one-sided liability and indemnities, auto-renewal and long notice periods, termination for convenience (who has it), exclusivity and non-compete restrictions, minimum purchase or volume commitments, most-favoured-customer pricing, IP ownership and licence grants, change-of-control and anti-assignment terms, audit rights, liquidated damages, governing law and dispute venue, confidentiality gaps, and anything unusual for this type of agreement.

For each risk:
- quote the shortest exact passage that creates it (under 40 words, verbatim from the contract);
- explain in one or two plain sentences why it matters to a business;
- rate severity: high (could cost serious money, end the relationship or create legal exposure), medium (worth negotiating), low (note it);
- suggest a concrete change a negotiator could propose.

List the most severe risks first. Report at most eight risks; skip boilerplate that is standard and balanced. Then give an overall risk rating and a two-sentence summary of whether to sign as is, negotiate, or escalate."""


# --------------------------------------------------------------------------- inputs (free)


def _cuad_files() -> list[str]:
    api = f"{HF}/api/datasets/theatticusproject/cuad/tree/main/{urllib.parse.quote(CUAD_DIR)}"
    listing = json.loads(_get(api + "?recursive=true"))
    files = [
        (x["path"], x.get("size", 0))
        for x in listing
        if x["type"] == "file" and x["path"].endswith(".txt")
    ]
    chosen = sorted(p for p, size in files if MIN_BYTES <= size <= MAX_BYTES)
    return chosen[:CONTRACTS]


def build_contract_inputs() -> list[dict[str, Any]]:
    rows = []
    for path in _cuad_files():
        url = f"{HF}/datasets/theatticusproject/cuad/resolve/main/{urllib.parse.quote(path)}"
        text = _get(url).decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        rows.append({"id": Path(path).stem[:60], "source_file": path, "text": text})
    return rows


def _money(value: str) -> str:
    return value.replace("$", "").strip()


def _split_party(party: str) -> tuple[str, str, str]:
    """'Name Inc 356 Kyle Vista New James, MA 46228' -> name, street line, rest of the address."""
    m = re.search(r"\s((?:Unit|PSC|USNS|USNV|USS|USCGC)\s+\d+.*|\d+\s.*)$", party)
    if not m:
        return party, "", ""
    name, words = party[: m.start()].strip(), m.group(1).split()
    cut = 3 if len(words) > 5 else max(1, len(words) // 2)
    return name, " ".join(words[:cut]), " ".join(words[cut:])


def render_invoice(gt: dict[str, Any]) -> str:
    """The invoice's printed layout as a PDF text layer would give it (two columns run together)."""
    h, items, s = gt["header"], gt["items"], gt["summary"]
    seller, client = _split_party(h.get("seller", "")), _split_party(h.get("client", ""))
    width = 44
    lines = [
        f"Invoice no: {h.get('invoice_no', '')}",
        "",
        f"Date of issue:          {h.get('invoice_date', '')}",
        "",
        f"{'Seller:':<{width}}Client:",
    ]
    lines += [f"{a:<{width}}{b}" for a, b in zip(seller, client, strict=True) if a or b]
    lines += [
        "",
        f"{'Tax Id: ' + h.get('seller_tax_id', ''):<{width}}Tax Id: {h.get('client_tax_id', '')}",
        f"IBAN: {h.get('iban', '')}",
        "",
        "ITEMS",
        "No.   Description                                   Qty    UM     Net price   Net worth   VAT [%]   Gross",
        "                                                                                                    worth",
    ]
    for i, item in enumerate(items, 1):
        desc = item.get("item_desc", "")
        first, rest = desc[:44], desc[44:]
        lines.append(
            f"{i:<5} {first:<45} {item.get('item_qty', ''):>6} each "
            f"{item.get('item_net_price', ''):>10} {item.get('item_net_worth', ''):>11} "
            f"{item.get('item_vat', ''):>8} {item.get('item_gross_worth', ''):>9}"
        )
        while rest:
            lines.append(f"      {rest[:44]}")
            rest = rest[44:]
    vat = items[0].get("item_vat", "") if items else ""
    lines += [
        "",
        "SUMMARY",
        "        VAT [%]      Net worth        VAT      Gross worth",
        f"        {vat:<12} {_money(s.get('total_net_worth', '')):>9} {_money(s.get('total_vat', '')):>10} "
        f"{_money(s.get('total_gross_worth', '')):>14}",
        "",
        f"        Total    $ {_money(s.get('total_net_worth', ''))}   $ {_money(s.get('total_vat', ''))}"
        f"   $ {_money(s.get('total_gross_worth', ''))}",
    ]
    return "\n".join(lines)


def build_invoice_inputs() -> list[dict[str, Any]]:
    """The first INVOICES train rows whose answer key has the standard header/items/summary."""
    rows: list[dict[str, Any]] = []
    offset = 0
    while len(rows) < INVOICES:
        url = (
            "https://datasets-server.huggingface.co/rows?dataset=katanaml-org/"
            f"invoices-donut-data-v1&config=default&split=train&offset={offset}&length=100"
        )
        batch = json.loads(_get(url))["rows"]
        if not batch:
            break
        for entry in batch:
            gt = json.loads(entry["row"]["ground_truth"]).get("gt_parse", {})
            if not {"header", "items", "summary"} <= set(gt) or not gt["items"]:
                continue  # a different answer-key layout: skipped, as DATA.md says
            rows.append(
                {
                    "id": f"invoice-{gt['header'].get('invoice_no') or entry['row_idx']}",
                    "dataset_row": entry["row_idx"],
                    "text": render_invoice(gt),
                }
            )
            if len(rows) == INVOICES:
                break
        offset += 100
    return rows


TICKET_MIX = """Queue mix for 60 tickets (proportional to the source dataset): Technical Support 15, Product Support 10, Customer Service 8, IT Support 6, Billing and Payments 6, Returns and Exchanges 3, Service Outages and Maintenance 4, Sales and Pre-Sales 3, Human Resources 2, General Inquiry 3.
Priority mix: medium 22, high 20, low 12, critical 3, very_low 3.
Type mix: Incident 24, Request 17, Problem 13, Change 6.
Body length: from one line to about 1,500 characters; most between 250 and 600 characters (the source median is about 415)."""

TICKET_GEN_SCHEMA = {
    "type": "object",
    "properties": {
        "tickets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                    "intended_queue": {"type": "string"},
                },
                "required": ["subject", "body", "intended_queue"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["tickets"],
    "additionalProperties": False,
}


def build_ticket_inputs(client: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    prompt = f"""Write 60 realistic customer support tickets (subject + body, English) received by Acme Cloud, a fictional cloud file storage and team collaboration product for small and mid-sized businesses (it also sells an on-site backup appliance, the Acme Cloud Box).

They are demo data for testing a ticket router, so they must look like real inbound support email: varied writers (admins, end users, finance staff, prospects, recruiters), varied tone (polite, terse, angry, rambling, a few typos), some with two issues at once, some ambiguous between queues, a few mentioning the Enterprise plan, deadlines, legal or GDPR requests, or repeat contact.

{TICKET_MIX}

Rules: invent everything. Use no real company or person names (first names alone are fine), no real email addresses or phone numbers. intended_queue is your own label for the mix; it is not shown to the router."""
    message = client.messages.create(
        model=SONNET,
        max_tokens=20000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": TICKET_GEN_SCHEMA}},
    )
    text = "".join(b.text for b in message.content if b.type == "text")
    tickets = json.loads(text)["tickets"]
    rows = [
        {"id": f"ticket-{i:03d}", "subject": t["subject"], "body": t["body"]}
        for i, t in enumerate(tickets, 1)
    ]
    usage = message.usage.model_dump()
    return rows, {"model": SONNET, "usage": usage, "count": len(rows)}


# --------------------------------------------------------------------------- baseline (paid)

WORKLOADS = {
    "support-tickets": {
        "feature": "ticket-routing",
        "prompt_version": "v3",
        "model": OPUS,
        "system": TICKET_SYSTEM,
        "schema": TICKET_SCHEMA,
        "max_tokens": 1024,
        "user": lambda r: f"Subject: {r['subject']}\n\n{r['body']}",
    },
    "invoices": {
        "feature": "invoice-extraction",
        "prompt_version": "v2",
        "model": SONNET,
        "system": INVOICE_SYSTEM,
        "schema": INVOICE_SCHEMA,
        "max_tokens": 4096,
        "user": lambda r: r["text"],
    },
    # Same 300 invoices, revised prompt (see INVOICE_SYSTEM_V3).
    "invoices-v3": {
        "feature": "invoice-extraction",
        "prompt_version": "v3",
        "model": SONNET,
        "system": INVOICE_SYSTEM_V3,
        "schema": INVOICE_SCHEMA,
        "max_tokens": 4096,
        "user": lambda r: r["text"],
        "inputs": "invoices",
    },
    # Same 300 invoices, v3 minus its address rule (see INVOICE_SYSTEM_V4).
    "invoices-v4": {
        "feature": "invoice-extraction",
        "prompt_version": "v4",
        "model": SONNET,
        "system": INVOICE_SYSTEM_V4,
        "schema": INVOICE_SCHEMA,
        "max_tokens": 4096,
        "user": lambda r: r["text"],
        "inputs": "invoices",
    },
    # Same 300 tickets and prompt, with the instructions marked for prompt caching: the fix
    # `triage audit` recommends for support-tickets.
    "support-tickets-cached": {
        "feature": "ticket-routing",
        "prompt_version": "v3",
        "model": OPUS,
        "system": TICKET_SYSTEM,
        "schema": TICKET_SCHEMA,
        "max_tokens": 1024,
        "user": lambda r: f"Subject: {r['subject']}\n\n{r['body']}",
        "inputs": "support-tickets",
        "cache": True,
    },
    "contracts": {
        "feature": "contract-review",
        "prompt_version": "v1",
        "model": OPUS,
        "system": CONTRACT_SYSTEM,
        "schema": CONTRACT_SCHEMA,
        "max_tokens": 8192,
        "user": lambda r: r["text"],
    },
}


def _log_row(name: str, spec: dict[str, Any], row: dict[str, Any], client: Any) -> dict[str, Any]:
    messages = [{"role": "user", "content": spec["user"](row)}]
    output_config = {"format": {"type": "json_schema", "schema": spec["schema"]}}
    started = datetime.now(UTC)
    # Without cache_control unless the workload opts in: the tickets' mistake, on purpose.
    system: Any = spec["system"]
    if spec.get("cache"):
        system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    message = client.messages.create(
        model=spec["model"],
        max_tokens=spec["max_tokens"],
        system=system,
        messages=messages,
        output_config=output_config,
    )
    return {
        "task_id": row["id"],
        "request_id": message.id,
        "timestamp": started.isoformat().replace("+00:00", "Z"),
        "feature": spec["feature"],
        "prompt_version": spec["prompt_version"],
        "baseline_model": spec["model"],
        "system": system,
        "messages": messages,
        "output_config": output_config,
        "expected_schema": spec["schema"],
        "max_tokens": spec["max_tokens"],
        "baseline_response": message.model_dump(mode="json"),
        "usage": message.usage.model_dump(mode="json"),
    }


def run_baseline(names: list[str], client: Any) -> None:
    for name in names:
        spec = WORKLOADS[name]
        inputs = _read_jsonl(OUT / spec.get("inputs", name) / "inputs.jsonl")
        print(f"{name}: {len(inputs)} requests on {spec['model']}...", flush=True)

        def one(row: dict[str, Any], spec: dict[str, Any] = spec, name: str = name):
            try:
                return _log_row(name, spec, row, client), None
            except Exception as exc:  # recorded and dropped, as DATA.md says
                return None, f"{row['id']}: {type(exc).__name__}: {exc}"

        with ThreadPoolExecutor(CONCURRENCY) as pool:
            results = list(pool.map(one, inputs))
        rows = [r for r, _ in results if r is not None]
        refusals = [
            r["task_id"] for r in rows if r["baseline_response"].get("stop_reason") != "end_turn"
        ]
        rows = [r for r in rows if r["task_id"] not in refusals]
        errors = [e for _, e in results if e] + [f"{t}: stop_reason not end_turn" for t in refusals]
        _jsonl(OUT / name / "replay.jsonl", rows)
        (OUT / name / "dropped.txt").write_text("\n".join(errors) + "\n", encoding="utf-8")
        print(f"  wrote {len(rows)} rows, dropped {len(errors)}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["inputs", "tickets", "baseline"])
    parser.add_argument("--only", nargs="*", default=["support-tickets", "invoices", "contracts"])
    parser.add_argument("--env-file")
    args = parser.parse_args()
    if args.step == "inputs":
        _jsonl(OUT / "contracts" / "inputs.jsonl", build_contract_inputs())
        _jsonl(OUT / "invoices" / "inputs.jsonl", build_invoice_inputs())
        print("contracts + invoices inputs written; run `tickets` (paid, ~$0.20) next")
    elif args.step == "tickets":
        rows, meta = build_ticket_inputs(_client(args.env_file))
        _jsonl(OUT / "support-tickets" / "inputs.jsonl", rows)
        (OUT / "support-tickets" / "generation.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{meta['count']} tickets written")
    else:
        run_baseline(args.only, _client(args.env_file))


if __name__ == "__main__":
    main()
