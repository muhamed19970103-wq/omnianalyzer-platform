"""The ten-million-row dataset the performance work is measured on.

Two tables, the two shapes the office actually opens:

* ``trial_balance`` - 10,000,000 journal lines (ميزان مراجعة): text account
  codes and Arabic account names, two dates, three decimal money columns,
  currency and a free-text description;
* ``stock_moves`` - 2,000,000 inventory movements (حركة مخزون): item codes,
  warehouses, a date, quantities in and out, unit cost and value.

The generator is arithmetic, not random: row *i* is a pure function of *i*, so
two runs on two machines produce byte-identical files and a number measured on
one is comparable with a number measured on the other. Nothing here is
estimated: the file is written once and every later measurement reads it.

    python -m benchmarks.dataset --rows 10000000 --out /tmp/omni-perf
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final

#: Journal lines in the trial balance. This is the table every hot-path number
#: in PERF-REPORT.md is measured on.
TRIAL_BALANCE_ROWS: Final[int] = 10_000_000

#: Inventory movements. Smaller on purpose: the two files together are the
#: dataset, and 10M + 2M rows is already 1.6 GB of text on disk.
STOCK_MOVE_ROWS: Final[int] = 2_000_000

#: Rows written per ``write`` call. Big enough to keep the loop cheap, small
#: enough that the generator itself never holds more than a few MB.
CHUNK_ROWS: Final[int] = 50_000

ACCOUNTS: Final[tuple[str, ...]] = (
    "حساب العملاء",
    "حساب الموردين",
    "المخزون - مواد خام",
    "المخزون - إنتاج تام",
    "النقدية بالصندوق",
    "البنك الأهلي - جاري",
    "مصروف الإيجار",
    "مصروف الكهرباء",
    "مصروف الرواتب",
    "إهلاك الأصول الثابتة",
    "ضريبة القيمة المضافة - مخرجات",
    "ضريبة القيمة المضافة - مدخلات",
    "رأس المال المدفوع",
    "الأرباح المحتجزة",
    "إيرادات المبيعات",
    "إيرادات الخدمات",
    "تكلفة المبيعات",
    "مصروف الدعاية والإعلان",
    "أوراق قبض",
    "أوراق دفع",
)

DESCRIPTIONS: Final[tuple[str, ...]] = (
    "قيد تسوية نهاية الفترة",
    "فاتورة مشتريات محلية",
    "فاتورة مبيعات محلية",
    "تحصيل من عميل",
    "سداد لمورد",
    "قيد استحقاق مصروف",
    "تحويل بين المخازن",
    "إثبات إهلاك شهري",
    "تسوية فروق عملة",
    "قيد افتتاحي للفترة",
)

WAREHOUSES: Final[tuple[str, ...]] = (
    "المخزن الرئيسي",
    "مخزن الجيزة",
    "مخزن الإسكندرية",
    "مخزن العاشر",
    "مخزن التصدير",
)

UNITS: Final[tuple[str, ...]] = ("كرتونة", "كيلو", "لتر", "قطعة", "شيكارة")

CURRENCIES: Final[tuple[str, ...]] = ("EGP", "USD", "EUR", "SAR")

#: One date string per day for ten years, so a row's dates are two list lookups.
DATE_SPAN: Final[int] = 3653
DATES: Final[tuple[str, ...]] = tuple(
    (date(2016, 1, 1) + timedelta(days=index)).isoformat() for index in range(DATE_SPAN)
)

TRIAL_BALANCE_COLUMNS: Final[tuple[str, ...]] = (
    "entry_no",
    "line_no",
    "account_code",
    "account_name",
    "cost_center",
    "posting_date",
    "document_date",
    "debit",
    "credit",
    "balance",
    "currency",
    "description",
    "reference",
)

STOCK_MOVE_COLUMNS: Final[tuple[str, ...]] = (
    "move_no",
    "item_code",
    "item_name",
    "warehouse",
    "move_date",
    "qty_in",
    "qty_out",
    "unit_cost",
    "value",
    "uom",
    "batch",
    "note",
)


def _trial_balance_chunk(start: int, stop: int) -> str:
    """Rows ``start``..``stop`` of the trial balance as delimited text."""
    lines: list[str] = []
    for index in range(start, stop):
        account = ACCOUNTS[(index * 11) % len(ACCOUNTS)]
        amount = f"{((index * 37) % 9_999_937) / 100:.2f}"
        debit = amount if index % 3 == 0 else "0.00"
        credit = "0.00" if index % 3 == 0 else amount
        lines.append(
            f"JV{2016 + index % 11}-{index % 1_000_000:06d},{index % 12 + 1},"
            f"{1000 + (index * 7) % 900}-{(index * 13) % 90:02d},{account},"
            f"CC-{(index % 40) + 1:02d},{DATES[index % DATE_SPAN]},"
            f"{DATES[(index // 3) % DATE_SPAN]},{debit},{credit},"
            f"{((index * 53) % 100_000_000) / 100:.2f},"
            f"{CURRENCIES[index % 4]},"
            f"{DESCRIPTIONS[(index * 17) % len(DESCRIPTIONS)]} - {index % 5000},"
            f"REF-{(index * 31) % 500_000:06d}\n"
        )
    return "".join(lines)


def _stock_move_chunk(start: int, stop: int) -> str:
    """Rows ``start``..``stop`` of the inventory movements as delimited text."""
    lines: list[str] = []
    for index in range(start, stop):
        item = 1000 + (index * 3) % 4000
        quantity = f"{(index % 500) + 1}.{index % 100:02d}"
        cost = f"{((index * 19) % 50_000) / 100:.2f}"
        value = f"{((index % 500) + 1) * (((index * 19) % 50_000) / 100):.2f}"
        inbound = index % 2 == 0
        lines.append(
            f"SM-{index:09d},ITM-{item:05d},صنف رقم {item % 250},"
            f"{WAREHOUSES[index % len(WAREHOUSES)]},{DATES[(index * 3) % DATE_SPAN]},"
            f"{quantity if inbound else '0.00'},{'0.00' if inbound else quantity},"
            f"{cost},{value},{UNITS[index % len(UNITS)]},"
            f"B-{(index * 7) % 10000:04d},{DESCRIPTIONS[index % len(DESCRIPTIONS)]}\n"
        )
    return "".join(lines)


def _write(path: Path, header: tuple[str, ...], rows: int, build: Any) -> dict[str, Any]:
    """Write one delimited file in chunks and return its size and digest."""
    started = time.perf_counter()
    digest = hashlib.sha256()
    with path.open("w", encoding="utf-8", newline="") as handle:
        head = ",".join(header) + "\n"
        handle.write(head)
        digest.update(head.encode("utf-8"))
        for start in range(0, rows, CHUNK_ROWS):
            block = build(start, min(start + CHUNK_ROWS, rows))
            handle.write(block)
            digest.update(block.encode("utf-8"))
    elapsed = time.perf_counter() - started
    return {
        "path": str(path),
        "rows": rows,
        "columns": len(header),
        "bytes": path.stat().st_size,
        "sha256": digest.hexdigest(),
        "generate_seconds": round(elapsed, 3),
        "rows_per_second": int(rows / elapsed) if elapsed else 0,
    }


#: The declared Parquet types. Declared, not sniffed: the point of this file is
#: to be the fast, typed path, and a benchmark that re-sniffs types on every run
#: measures the sniffer as well as the reader.
TRIAL_BALANCE_TYPES: Final[dict[str, str]] = {
    "entry_no": "VARCHAR",
    "line_no": "INTEGER",
    "account_code": "VARCHAR",
    "account_name": "VARCHAR",
    "cost_center": "VARCHAR",
    "posting_date": "DATE",
    "document_date": "DATE",
    "debit": "DECIMAL(18,2)",
    "credit": "DECIMAL(18,2)",
    "balance": "DECIMAL(18,2)",
    "currency": "VARCHAR",
    "description": "VARCHAR",
    "reference": "VARCHAR",
}

STOCK_MOVE_TYPES: Final[dict[str, str]] = {
    "move_no": "VARCHAR",
    "item_code": "VARCHAR",
    "item_name": "VARCHAR",
    "warehouse": "VARCHAR",
    "move_date": "DATE",
    "qty_in": "DECIMAL(18,2)",
    "qty_out": "DECIMAL(18,2)",
    "unit_cost": "DECIMAL(18,2)",
    "value": "DECIMAL(18,2)",
    "uom": "VARCHAR",
    "batch": "VARCHAR",
    "note": "VARCHAR",
}


def to_parquet(
    source: Path,
    target: Path,
    *,
    types: dict[str, str] | None = None,
    compression: str = "zstd",
) -> dict[str, Any]:
    """Convert a delimited file to typed Parquet, one streaming pass."""
    import duckdb

    declared = types or TRIAL_BALANCE_TYPES
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in declared.items())
    started = time.perf_counter()
    connection = duckdb.connect()
    try:
        connection.execute("SET memory_limit='512MB'")
        connection.execute("SET threads=1")
        connection.execute(
            f"COPY (SELECT * FROM read_csv(?, header=true, delim=',', "
            f"columns={{{columns}}}, sample_size=-1)) TO '{target}' "
            f"(FORMAT PARQUET, COMPRESSION {compression}, ROW_GROUP_SIZE 122880)",
            [str(source)],
        )
    finally:
        connection.close()
    elapsed = time.perf_counter() - started
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "seconds": round(elapsed, 3),
    }


def generate(
    out: Path,
    *,
    trial_balance_rows: int = TRIAL_BALANCE_ROWS,
    stock_move_rows: int = STOCK_MOVE_ROWS,
    parquet: bool = True,
) -> dict[str, Any]:
    """Write the dataset under ``out`` and return a manifest of what was written."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"root": str(out), "tables": {}}
    balance = out / "trial_balance.csv"
    manifest["tables"]["trial_balance"] = _write(
        balance, TRIAL_BALANCE_COLUMNS, trial_balance_rows, _trial_balance_chunk
    )
    moves = out / "stock_moves.csv"
    manifest["tables"]["stock_moves"] = _write(
        moves, STOCK_MOVE_COLUMNS, stock_move_rows, _stock_move_chunk
    )
    if parquet:
        manifest["tables"]["trial_balance"]["parquet"] = to_parquet(
            balance, out / "trial_balance.parquet"
        )
        manifest["tables"]["stock_moves"]["parquet"] = to_parquet(
            moves, out / "stock_moves.parquet", types=STOCK_MOVE_TYPES
        )
    manifest["total_rows"] = trial_balance_rows + stock_move_rows
    manifest["total_csv_bytes"] = sum(int(table["bytes"]) for table in manifest["tables"].values())
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def ensure(out: Path, *, rows: int | None = None) -> dict[str, Any]:
    """Generate the dataset once and reuse it afterwards, keyed by row count."""
    out = Path(out)
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        wanted = TRIAL_BALANCE_ROWS if rows is None else rows
        if int(manifest.get("tables", {}).get("trial_balance", {}).get("rows", -1)) == wanted:
            return manifest
    return generate(
        out,
        trial_balance_rows=TRIAL_BALANCE_ROWS if rows is None else rows,
        stock_move_rows=STOCK_MOVE_ROWS if rows is None else max(1, rows // 5),
    )


def main() -> int:
    """Write the dataset from the command line."""
    parser = argparse.ArgumentParser(description="generate the 10M-row benchmark dataset")
    parser.add_argument("--out", default="/tmp/omni-perf")
    parser.add_argument("--rows", type=int, default=TRIAL_BALANCE_ROWS)
    parser.add_argument("--stock-rows", type=int, default=STOCK_MOVE_ROWS)
    parser.add_argument("--no-parquet", action="store_true")
    args = parser.parse_args()
    manifest = generate(
        Path(args.out),
        trial_balance_rows=args.rows,
        stock_move_rows=args.stock_rows,
        parquet=not args.no_parquet,
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
