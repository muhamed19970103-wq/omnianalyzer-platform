"""Measure the SQLite connector: read-only proof, pushdown, and streaming memory.

Everything printed here comes from a real run against a generated database.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from corpus_sql import build_database
from omni.connectors import SqliteConnector


def main() -> int:
    """Build the database if needed, then measure the connector."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("/tmp/omni-phase5.sqlite"))
    parser.add_argument("--rows", type=int, default=2_000_000)
    parser.add_argument("--batch-size", type=int, default=50_000)
    parser.add_argument("--json", type=Path, default=Path("/tmp/phase5-sql.json"))
    args = parser.parse_args()

    if not args.path.exists():
        counts = build_database(args.path, rows=args.rows)
        print(f"built {args.path} ({args.path.stat().st_size} bytes) {counts}")
    report: dict[str, object] = {"path": str(args.path), "rows": args.rows}

    with SqliteConnector(args.path) as connector:
        print("query_only guard:", connector.query_only)
        tables = connector.tables()
        for table in tables:
            print(f"table {table.name}: {len(table.columns)} columns, {table.row_count} rows")

        proof = connector.read_only_proof()
        print("read-only enforced:", proof.enforced)
        for attempt in proof.attempts:
            print(f"  {attempt.kind:7s} refused={attempt.refused} :: {attempt.error}")
        report["read_only"] = proof.to_dict()

        pushdown = connector.pushdown(
            "transactions", "booked_on = '2026-01-02'", column="booked_on"
        )
        print(
            f"pushdown: rows_in_source={pushdown.rows_in_source} "
            f"rows_delivered={pushdown.rows_delivered} filtered_in_source={pushdown.filtered_in_source}"
        )
        print("  plan:", " | ".join(pushdown.plan))
        report["pushdown"] = pushdown.to_dict()

        totals = connector.stream_totals("SELECT * FROM transactions", batch_size=args.batch_size)
        print(
            f"stream: {totals['rows']} rows in {totals['batches']} batches, "
            f"largest batch {totals['largest_batch_bytes']} bytes, {totals['seconds']} s"
        )
        report["stream"] = totals

    peak = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    print(f"peak RSS: {peak} MB")
    report["peak_rss_mb"] = peak
    args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
