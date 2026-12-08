"""Build data/payments.db: a SQLite database of 10,000 fake PayEasy payments.

Run from the project folder:  python scripts/generate_payments.py

Everything is made up. The random seed is fixed, so every run builds the exact same data.
The 4 hand-written examples (TXN1001-TXN1004) are always included so the README examples work.
"""

import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "payments.db"
TOTAL_PAYMENTS = 10_000
NUM_CUSTOMERS = 500
NOW = datetime(2026, 11, 25, 12, 0)  # the "today" of the fake world, so results never change
DAYS_OF_HISTORY = 90

FIRST_NAMES = ["Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Sneha", "Arjun", "Kavya", "Rahul", "Meera",
               "Aditya", "Isha", "Karan", "Neha", "Siddharth", "Pooja", "Nikhil", "Divya", "Manish", "Ritu"]
LAST_NAMES = ["Sharma", "Iyer", "Patel", "Reddy", "Gupta", "Nair", "Singh", "Mehta", "Das", "Kulkarni"]
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune", "Kolkata", "Jaipur", "Ahmedabad", "Kochi"]

# (merchant, category, min amount, max amount, how common)
MERCHANTS = [
    ("QuickBite Foods", "food", 120, 1200, 14),
    ("Tandoor Express", "food", 150, 900, 8),
    ("FreshCart Groceries", "groceries", 200, 3500, 12),
    ("DailyMart", "groceries", 50, 1500, 8),
    ("CityFuel Petrol Pump", "fuel", 300, 4000, 7),
    ("MedPlus Pharmacy", "pharmacy", 80, 2500, 5),
    ("Metro Electronics", "electronics", 999, 45000, 3),
    ("UrbanStyle Fashion", "shopping", 499, 6000, 6),
    ("SkyHigh Travels", "travel", 2500, 35000, 2),
    ("RailYatra Tickets", "travel", 300, 4500, 4),
    ("PowerGrid Electricity", "utilities", 400, 5000, 4),
    ("AirWave Mobile Recharge", "utilities", 149, 999, 8),
    ("CineMax Movies", "entertainment", 200, 1500, 4),
]
# AutoPay subscriptions have fixed monthly amounts
SUBSCRIPTIONS = [("StreamMax Subscription", 799), ("TuneBox Music", 119), ("FitLife Gym", 1500), ("CloudSafe Storage", 130)]

FAILURE_REASONS = ["Bank server timeout", "Incorrect UPI PIN", "Daily limit exceeded", "Insufficient balance",
                   "Receiver bank unavailable"]

# The 4 hand-written examples from the original transactions.json
EXAMPLES = [
    # id, customer, amount, merchant, category, method, status, created_at, failure_reason, refund
    ("TXN1001", "C001", 1499.0, "Metro Electronics", "electronics", "UPI", "SUCCESS", "2026-11-20T10:15:00", None, None),
    ("TXN1002", "C001", 250.0, "QuickBite Foods", "food", "UPI", "FAILED_DEBITED", "2026-11-23T19:42:00",
     "Bank server timeout", ("INITIATED", "2026-11-23T19:50:00", None)),
    ("TXN1003", "C002", 12000.0, "SkyHigh Travels", "travel", "CARD", "PENDING", "2026-11-24T08:05:00", None, None),
    ("TXN1004", "C002", 799.0, "StreamMax Subscription", "subscription", "UPI_AUTOPAY", "SUCCESS",
     "2026-11-01T00:00:00", None, ("COMPLETED", "2026-11-02T11:00:00", "2026-11-05T14:30:00")),
]

SCHEMA = """
CREATE TABLE customers (
    id    TEXT PRIMARY KEY,   -- C001
    name  TEXT NOT NULL,
    city  TEXT NOT NULL
);
CREATE TABLE payments (
    id             TEXT PRIMARY KEY,   -- TXN1001
    customer_id    TEXT NOT NULL REFERENCES customers(id),
    amount         REAL NOT NULL,      -- rupees
    merchant       TEXT NOT NULL,
    category       TEXT NOT NULL,
    method         TEXT NOT NULL,      -- UPI, CARD, UPI_AUTOPAY
    status         TEXT NOT NULL,      -- SUCCESS, FAILED, FAILED_DEBITED, PENDING
    created_at     TEXT NOT NULL,      -- ISO time
    failure_reason TEXT                -- only for failed payments
);
CREATE TABLE refunds (
    transaction_id TEXT PRIMARY KEY REFERENCES payments(id),
    status         TEXT NOT NULL,      -- INITIATED, COMPLETED
    initiated_at   TEXT NOT NULL,
    completed_at   TEXT                -- empty until the refund completes
);
CREATE INDEX payments_by_customer ON payments(customer_id, created_at);
"""


def iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def make_customers(rng: random.Random) -> list[tuple]:
    customers = [("C001", "Aarav Sharma", "Bengaluru"), ("C002", "Priya Iyer", "Mumbai")]
    for i in range(3, NUM_CUSTOMERS + 1):
        customers.append((f"C{i:03d}", f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}", rng.choice(CITIES)))
    return customers


def make_payment(rng: random.Random, txn_id: str, customer_ids: list[str]):
    customer = rng.choice(customer_ids)
    created = NOW - timedelta(days=rng.uniform(0, DAYS_OF_HISTORY))
    created = created.replace(microsecond=0)

    method = rng.choices(["UPI", "CARD", "UPI_AUTOPAY"], weights=[75, 15, 10])[0]
    if method == "UPI_AUTOPAY":
        merchant, amount = rng.choice(SUBSCRIPTIONS)
        category = "subscription"
    else:
        merchant, category, low, high, _ = rng.choices(MERCHANTS, weights=[m[4] for m in MERCHANTS])[0]
        amount = round(rng.uniform(low, high))

    # Recent payments can still be pending; older ones have settled.
    age = NOW - created
    status = rng.choices(["SUCCESS", "FAILED", "FAILED_DEBITED", "PENDING"], weights=[88, 6, 4, 2])[0]
    if status == "PENDING" and age > timedelta(days=2):
        status = "SUCCESS"
    failure_reason = rng.choice(FAILURE_REASONS) if status.startswith("FAILED") else None
    if status == "FAILED_DEBITED":
        failure_reason = rng.choice(["Bank server timeout", "Receiver bank unavailable"])

    # Refunds: every failed-but-debited payment gets one; about 2% of successful payments get a merchant refund.
    refund = None
    if status == "FAILED_DEBITED" or (status == "SUCCESS" and rng.random() < 0.02):
        initiated = created + timedelta(minutes=rng.randint(5, 60 * 48))
        if initiated < NOW:
            finish_days = 4 if method == "CARD" else 3
            completed = initiated + timedelta(days=rng.uniform(1, finish_days + 2))
            if completed < NOW:
                refund = ("COMPLETED", iso(initiated), iso(completed))
            else:
                refund = ("INITIATED", iso(initiated), None)

    return (txn_id, customer, float(amount), merchant, category, method, status, iso(created), failure_reason, refund)


def main():
    rng = random.Random(42)
    customers = make_customers(rng)
    customer_ids = [c[0] for c in customers]

    payments = list(EXAMPLES)
    next_id = 1005
    while len(payments) < TOTAL_PAYMENTS:
        payments.append(make_payment(rng, f"TXN{next_id}", customer_ids))
        next_id += 1

    DB_PATH.unlink(missing_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO customers VALUES (?, ?, ?)", customers)
    db.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [p[:9] for p in payments])
    db.executemany(
        "INSERT INTO refunds VALUES (?, ?, ?, ?)",
        [(p[0], *p[9]) for p in payments if p[9] is not None],
    )
    db.commit()

    print(f"Built {DB_PATH.relative_to(DB_PATH.parent.parent)}")
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        print(f"  {table}: {db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]} rows")
    print("  payments by status:")
    for status, count in db.execute("SELECT status, COUNT(*) FROM payments GROUP BY status ORDER BY 2 DESC"):
        print(f"    {status}: {count}")
    db.close()


if __name__ == "__main__":
    main()
