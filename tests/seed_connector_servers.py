"""Create the table the integration tests read, on whichever servers are named.

The integration tests assert that a decimal keeps its digits over the wire and
that a result streams, and neither can be assumed on a fresh server. This script
creates one small table per engine and fills it with three exact amounts. An
engine whose DSN is not exported is skipped, so CI seeds both servers and a
laptop can seed the one it has:

    OMNI_DB_POSTGRES_DSN=postgresql://reader:secret@127.0.0.1:5432/shop
    OMNI_DB_MYSQL_DSN=mysql://reader:secret@127.0.0.1:3306/shop
    python tests/seed_connector_servers.py
"""

from __future__ import annotations

import os
import sys
from datetime import date
from decimal import Decimal
from typing import Any, Final
from urllib.parse import unquote, urlsplit

#: The rows the decimal test expects to find exactly as written.
ROWS: Final[tuple[tuple[int, Decimal, date], ...]] = (
    (1, Decimal("1234567890.12"), date(2026, 1, 2)),
    (2, Decimal("0.01"), date(2026, 2, 3)),
    (3, Decimal("9999999999.99"), date(2026, 3, 4)),
)
#: The variable each engine reads its connection string from.
ENV: Final[dict[str, str]] = {
    "postgres": "OMNI_DB_POSTGRES_DSN",
    "mysql": "OMNI_DB_MYSQL_DSN",
}


def _parts(url: str) -> dict[str, Any]:
    """Split a connection string into the keywords both drivers accept."""
    split = urlsplit(url)
    return {
        "host": split.hostname or "127.0.0.1",
        "port": split.port or 0,
        "user": unquote(split.username or ""),
        "password": unquote(split.password or ""),
        "database": split.path.lstrip("/"),
    }


def seed_postgres(url: str) -> int:
    """Create and fill ``transactions`` on PostgreSQL; return the row count."""
    import psycopg  # noqa: PLC0415 - only needed when this engine is the one being seeded

    parts = _parts(url)
    with (
        psycopg.connect(
            host=parts["host"],
            port=parts["port"] or 5432,
            user=parts["user"],
            password=parts["password"],
            dbname=parts["database"],
        ) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("DROP TABLE IF EXISTS transactions")
        cursor.execute(
            "CREATE TABLE transactions ("
            "id integer PRIMARY KEY, "
            "amount numeric(18,2) NOT NULL, "
            "booked_on date NOT NULL)"
        )
        cursor.executemany(
            "INSERT INTO transactions (id, amount, booked_on) VALUES (%s, %s, %s)", ROWS
        )
    return len(ROWS)


def seed_mysql(url: str) -> int:
    """Create and fill ``transactions`` on MySQL; return the row count."""
    import pymysql  # noqa: PLC0415 - only needed when this engine is the one being seeded

    parts = _parts(url)
    connection = pymysql.connect(
        host=parts["host"],
        port=parts["port"] or 3306,
        user=parts["user"],
        password=parts["password"],
        database=parts["database"],
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS transactions")
            cursor.execute(
                "CREATE TABLE transactions ("
                "id integer PRIMARY KEY, "
                "amount decimal(18,2) NOT NULL, "
                "booked_on date NOT NULL) ENGINE=InnoDB"
            )
            cursor.executemany(
                "INSERT INTO transactions (id, amount, booked_on) VALUES (%s, %s, %s)", ROWS
            )
    finally:
        connection.close()
    return len(ROWS)


def main() -> int:
    """Seed every engine the environment names, and say what happened."""
    lines: list[str] = []
    seeded = 0
    for engine, variable in ENV.items():
        url = os.environ.get(variable, "").strip()
        if not url:
            lines.append(f"{engine}: {variable} is not exported, so nothing was seeded")
            continue
        seeder = seed_postgres if engine == "postgres" else seed_mysql
        rows = seeder(url)
        lines.append(f"{engine}: transactions created and filled with {rows} rows")
        seeded += 1
    sys.stdout.write("\n".join(lines) + "\n")
    return 0 if seeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
