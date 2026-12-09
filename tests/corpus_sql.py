"""Generate a SQLite database for the connector tests and the streaming benchmark.

The database is generated, never a customer extract: a fact table of transactions
plus a small dimension table. Rows are written in batches so a multi-million-row
build stays inside this box's memory.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE accounts (
    account_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    currency TEXT NOT NULL
);
CREATE TABLE transactions (
    id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    booked_on TEXT NOT NULL,
    memo TEXT
);
CREATE INDEX transactions_booked_on ON transactions (booked_on);
CREATE INDEX transactions_account ON transactions (account_id);
CREATE TABLE omni_probe (value TEXT);
"""

ACCOUNTS = (
    ("ACC-001", "Nile Supplies", "EGP"),
    ("ACC-002", "Cairo Traders", "EGP"),
    ("ACC-003", "Delta Logistics", "USD"),
)
DATES = tuple(f"2026-01-{day:02d}" for day in range(1, 29))


def build_database(path: Path, *, rows: int = 2_000_000, batch: int = 100_000) -> dict[str, int]:
    """Write the database and return the row counts."""
    path = Path(path)
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(str(path))
    try:
        connection.executescript(SCHEMA)
        connection.executemany("INSERT INTO accounts VALUES (?, ?, ?)", ACCOUNTS)
        connection.execute("INSERT INTO omni_probe (value) VALUES ('probe')")
        written = 0
        while written < rows:
            chunk = min(batch, rows - written)
            payload = [
                (
                    written + index + 1,
                    ACCOUNTS[(written + index) % len(ACCOUNTS)][0],
                    ((written + index) % 900 + 1) * 100,
                    DATES[(written + index) % len(DATES)],
                    f"memo {written + index}",
                )
                for index in range(chunk)
            ]
            connection.executemany("INSERT INTO transactions VALUES (?, ?, ?, ?, ?)", payload)
            written += chunk
        connection.commit()
        counts = {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "transactions": int(
                connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
            ),
            "omni_probe": int(connection.execute("SELECT COUNT(*) FROM omni_probe").fetchone()[0]),
        }
    finally:
        connection.close()
    return counts


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/omni-phase5.sqlite")
    size = int(sys.argv[2]) if len(sys.argv) > 2 else 2_000_000
    result = build_database(target, rows=size)
    print(f"{target} {target.stat().st_size} bytes {result}")
