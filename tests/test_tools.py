"""Tests for the tools. These don't call the model, so they're free and fast.

Run:  python -m pytest
"""

import json

from support_agent.tools import (
    check_transaction_status,
    get_refund_eta,
    raise_dispute,
    run_tool,
    search_help_articles,
)


def test_known_transaction():
    assert check_transaction_status("txn1002")["status"] == "FAILED_DEBITED"


def test_unknown_transaction():
    assert "error" in check_transaction_status("TXN99999")


def test_refund_eta_uses_method():
    assert get_refund_eta("TXN1002")["expected_timeline"] == "3-5 working days"


def test_no_refund():
    assert get_refund_eta("TXN1001")["refund"].startswith("No refund")


def test_help_search_finds_refunds():
    results = search_help_articles("how long does a refund take")["results"]
    assert any("Refund timelines" in r for r in results)


def test_dispute_creates_ticket():
    ticket = raise_dispute("TXN1002", "money not reversed")
    assert ticket["type"] == "DISPUTE"


def test_run_tool_reports_errors():
    result, is_error = run_tool("check_transaction_status", {"transaction_id": "NOPE"})
    assert is_error and "error" in json.loads(result)
    _, is_error = run_tool("does_not_exist", {})
    assert is_error


def test_database_has_10000_payments():
    import sqlite3

    from support_agent.tools import DB_PATH

    with sqlite3.connect(DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 10_000


def test_generated_transaction_lookup():
    txn = check_transaction_status("TXN6000")
    assert txn["merchant"] and txn["amount"] > 0


def test_completed_refund_has_dates():
    refund = get_refund_eta("TXN1004")
    assert refund["refund_status"] == "COMPLETED" and refund["completed_at"].startswith("2026-11-05")
