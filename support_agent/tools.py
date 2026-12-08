"""Tools the agent can call.

Each tool is two things:
  1. A plain Python function that does the work.
  2. A JSON schema (in TOOLS) that tells the model the tool exists and what inputs it takes.

The model never runs code itself. It asks for a tool by name, and agent.py calls the function.
"""

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# SQLite database of 10,000 fake payments. Build it with:  python scripts/generate_payments.py
DB_PATH = DATA_DIR / "payments.db"
HELP_ARTICLES = (DATA_DIR / "help_articles.md").read_text()

TICKETS: list[dict] = []  # in-memory ticket store for now

REFUND_DAYS = {"UPI": "3-5 working days", "UPI_AUTOPAY": "3-5 working days", "CARD": "5-7 working days"}


def get_transaction(transaction_id: str) -> dict | None:
    """Look up one payment (and its refund, if any) in the database. Returns None if not found."""
    txn_id = transaction_id.strip().upper()
    # mode=ro opens the database read-only, so a chat can never change the payment data.
    with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            """SELECT p.*, r.status AS refund_status, r.initiated_at, r.completed_at
               FROM payments p LEFT JOIN refunds r ON r.transaction_id = p.id
               WHERE p.id = ?""",
            (txn_id,),
        ).fetchone()
    if row is None:
        return None
    txn = {
        "transaction_id": row["id"],
        "customer_id": row["customer_id"],
        "amount": row["amount"],
        "merchant": row["merchant"],
        "category": row["category"],
        "method": row["method"],
        "status": row["status"],
        "created_at": row["created_at"],
        "refund": None,
    }
    if row["failure_reason"]:
        txn["failure_reason"] = row["failure_reason"]
    if row["refund_status"]:
        txn["refund"] = {"status": row["refund_status"], "initiated_at": row["initiated_at"]}
        if row["completed_at"]:
            txn["refund"]["completed_at"] = row["completed_at"]
    return txn


def check_transaction_status(transaction_id: str) -> dict:
    txn = get_transaction(transaction_id)
    if txn is None:
        return {"error": f"No transaction found with ID {transaction_id}."}
    return txn


def get_refund_eta(transaction_id: str) -> dict:
    txn = get_transaction(transaction_id)
    if txn is None:
        return {"error": f"No transaction found with ID {transaction_id}."}
    refund = txn.get("refund")
    if refund is None:
        return {"transaction_id": transaction_id.upper(), "refund": "No refund exists for this transaction."}
    return {
        "transaction_id": transaction_id.upper(),
        "refund_status": refund["status"],
        "expected_timeline": REFUND_DAYS.get(txn["method"], "5-7 working days"),
        **refund,
    }


def search_help_articles(query: str) -> dict:
    """Very simple keyword search over the help center.

    Week 2 upgrade: replace this with embeddings + a vector database (real RAG).
    """
    sections = re.split(r"\n(?=## )", HELP_ARTICLES)
    words = {w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2}
    scored = []
    for section in sections:
        text = section.lower()
        score = sum(text.count(w) for w in words)
        if score:
            scored.append((score, section.strip()))
    scored.sort(reverse=True)
    if not scored:
        return {"results": [], "note": "No matching help articles."}
    return {"results": [s for _, s in scored[:2]]}


def raise_dispute(transaction_id: str, reason: str) -> dict:
    txn = get_transaction(transaction_id)
    if txn is None:
        return {"error": f"No transaction found with ID {transaction_id}."}
    ticket = {
        "ticket_id": f"TKT{len(TICKETS) + 501}",
        "type": "DISPUTE",
        "transaction_id": transaction_id.upper(),
        "reason": reason,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "resolution_sla": "7 working days",
    }
    TICKETS.append(ticket)
    return ticket


def handoff_to_human(reason: str, summary: str) -> dict:
    ticket = {
        "ticket_id": f"TKT{len(TICKETS) + 501}",
        "type": "HUMAN_HANDOFF",
        "reason": reason,
        "summary": summary,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    TICKETS.append(ticket)
    return {**ticket, "message": "A human agent will join this chat shortly."}


# What the model sees. Descriptions matter: they are how the model decides which tool to use.
TOOLS = [
    {
        "name": "check_transaction_status",
        "description": "Look up a payment by its transaction ID (like TXN1002). Returns amount, merchant, method, status and any refund.",
        "input_schema": {
            "type": "object",
            "properties": {"transaction_id": {"type": "string", "description": "Transaction ID, e.g. TXN1002"}},
            "required": ["transaction_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "get_refund_eta",
        "description": "Get the refund status and expected timeline for a transaction.",
        "input_schema": {
            "type": "object",
            "properties": {"transaction_id": {"type": "string"}},
            "required": ["transaction_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "search_help_articles",
        "description": "Search PayEasy's help center for policies (refund timelines, failed payments, disputes, fraud, AutoPay). Use this before answering any policy question.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "raise_dispute",
        "description": "Raise a dispute ticket for a transaction. Only use when the help articles say a dispute is allowed for the customer's situation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "transaction_id": {"type": "string"},
                "reason": {"type": "string", "description": "Short description of the problem"},
            },
            "required": ["transaction_id", "reason"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "handoff_to_human",
        "description": "Transfer the chat to a human agent. Use for suspected fraud, an angry or distressed customer, a customer asking for a human, or anything you cannot resolve with the other tools.",
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "enum": ["fraud", "angry_customer", "customer_request", "unresolved"]},
                "summary": {"type": "string", "description": "One or two sentences so the human agent has context"},
            },
            "required": ["reason", "summary"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]

FUNCTIONS = {
    "check_transaction_status": check_transaction_status,
    "get_refund_eta": get_refund_eta,
    "search_help_articles": search_help_articles,
    "raise_dispute": raise_dispute,
    "handoff_to_human": handoff_to_human,
}


def run_tool(name: str, tool_input: dict) -> tuple[str, bool]:
    """Run a tool by name. Returns (result_as_text, is_error)."""
    fn = FUNCTIONS.get(name)
    if fn is None:
        return f"Unknown tool: {name}", True
    try:
        result = fn(**tool_input)
    except Exception as e:  # report tool failures back to the model instead of crashing
        return f"Tool {name} failed: {e}", True
    return json.dumps(result), "error" in result
