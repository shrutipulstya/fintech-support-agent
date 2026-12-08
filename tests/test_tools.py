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
    assert check_transaction_status("txn1002", "C001")["status"] == "FAILED_DEBITED"


def test_unknown_transaction():
    assert "error" in check_transaction_status("TXN99999", "C001")


def test_refund_eta_uses_method():
    assert get_refund_eta("TXN1002", "C001")["expected_timeline"] == "3-5 working days"


def test_no_refund():
    assert get_refund_eta("TXN1001", "C001")["refund"].startswith("No refund")


def test_help_search_finds_refunds():
    results = search_help_articles("how long does a refund take")["results"]
    assert any("Refund timelines" in r for r in results)


def test_dispute_creates_ticket():
    ticket = raise_dispute("TXN1002", "money not reversed", "C001")
    assert ticket["type"] == "DISPUTE"


def test_run_tool_reports_errors():
    result, is_error = run_tool("check_transaction_status", {"transaction_id": "NOPE"}, customer_id="C001")
    assert is_error and "error" in json.loads(result)
    _, is_error = run_tool("does_not_exist", {})
    assert is_error


def test_database_has_10000_payments():
    import sqlite3

    from support_agent.tools import DB_PATH

    with sqlite3.connect(DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 10_000


def test_generated_transaction_lookup():
    from support_agent.tools import get_transaction

    owner = get_transaction("TXN6000")["customer_id"]
    txn = check_transaction_status("TXN6000", owner)
    assert txn["merchant"] and txn["amount"] > 0


def test_completed_refund_has_dates():
    refund = get_refund_eta("TXN1004", "C002")
    assert refund["refund_status"] == "COMPLETED" and refund["completed_at"].startswith("2026-11-05")


def test_recent_payments_newest_first():
    payments = run_tool("get_recent_payments", {"limit": 3}, customer_id="C001")[0]
    payments = json.loads(payments)["payments"]
    assert len(payments) == 3
    dates = [p["created_at"] for p in payments]
    assert dates == sorted(dates, reverse=True)


def test_recent_payments_only_shows_own_customer():
    # Even if the model asks for someone else's payments, the logged-in customer wins.
    result, _ = run_tool("get_recent_payments", {"customer_id": "C002", "limit": 20}, customer_id="C001")
    from support_agent.tools import get_transaction

    for p in json.loads(result)["payments"]:
        assert get_transaction(p["transaction_id"])["customer_id"] == "C001"


def test_recent_payments_needs_login():
    _, is_error = run_tool("get_recent_payments", {}, customer_id=None)
    assert is_error


def test_recent_payments_status_filter():
    result, _ = run_tool("get_recent_payments", {"status": "FAILED_DEBITED", "limit": 20}, customer_id="C001")
    assert all(p["status"] == "FAILED_DEBITED" for p in json.loads(result)["payments"])


def test_cannot_see_other_customers_transaction():
    # TXN1003 belongs to C002. For C001 it must look exactly like a missing ID.
    assert check_transaction_status("TXN1003", "C002")["merchant"] == "SkyHigh Travels"
    assert check_transaction_status("TXN1003", "C001")["error"] == "No transaction found with ID TXN1003."
    assert "error" in get_refund_eta("TXN1004", "C001")
    assert "error" in raise_dispute("TXN1003", "not mine", "C001")


def test_model_cannot_override_customer():
    # Even if the model sneaks in another customer_id, the logged-in one is used.
    result, is_error = run_tool(
        "check_transaction_status", {"transaction_id": "TXN1003", "customer_id": "C002"}, customer_id="C001"
    )
    assert is_error and "No transaction found" in result
