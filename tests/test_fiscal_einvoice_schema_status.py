"""The e-invoice output says the official schema was never obtained (A5-05, A5-06).

«E-invoice schemas come from the official authority only. If they are
unavailable, say so and do not build the validator on guesses.» The schema is
not available: the ETA serves it from an authenticated endpoint, not as a file.
So the validator proves fields and arithmetic, and every report it produces has
to carry that limit in words, next to the verdict, instead of letting a clean
invoice read as schema-conformant.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from omni.fiscal.einvoice import (
    SCHEMA_NOTE_AR,
    SCHEMA_VERIFIED,
    validate_invoice,
    validate_many,
)

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "src" / "omni" / "fiscal" / "einvoice.py"
OFFICIAL = "sdk.invoicing.eta.gov.eg"


def _invoice(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "invoice_number": "INV-2026-0001",
        "issue_date": "2026-01-15",
        "seller_trn": "123456789",
        "buyer_trn": "987654321",
        "lines": [{"net": "1000.00"}, {"net": "500.00"}],
        "total": "1710.00",
    }
    body.update(overrides)
    return body


def test_a_clean_invoice_is_valid_and_still_not_schema_checked() -> None:
    """No issue found is a statement about the arithmetic, not about the schema."""
    report = validate_invoice(_invoice(), vat_rate="0.14")
    assert report.is_valid
    assert report.schema_verified is False
    assert "لم يُتحقق" in report.schema_note_ar


def test_the_report_dict_carries_the_flag_and_the_note() -> None:
    """A consumer reading JSON sees the limit without reading this code."""
    body = validate_invoice(_invoice(), vat_rate="0.14").to_dict()
    assert body["schema_verified"] is False
    assert body["schema_note_ar"] == SCHEMA_NOTE_AR
    assert body["is_valid"] is True  # both true at once: the two claims are different


def test_the_note_names_the_authority_the_schema_must_come_from() -> None:
    """The only place a schema may come from is named in the note itself."""
    assert OFFICIAL in SCHEMA_NOTE_AR
    assert SCHEMA_VERIFIED is False


def test_the_batch_output_says_it_once_for_the_whole_batch() -> None:
    """A batch is one output a person reads; the limit belongs at its top level."""
    out = validate_many([_invoice(), _invoice(invoice_number="INV-2")], vat_rate="0.14")
    assert out["schema_verified"] is False
    assert out["schema_note_ar"] == SCHEMA_NOTE_AR
    assert out["count"] == 2
    assert all(item["schema_verified"] is False for item in out["invoices"])


def test_the_validator_does_not_reach_the_network() -> None:
    """«Do not build the validator on guesses» starts with not fetching at run time."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    banned = {"requests", "httpx", "urllib", "urllib3", "socket", "aiohttp"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported & banned == set(), f"الوحدات دي بتفتح شبكة: {sorted(imported & banned)}"
