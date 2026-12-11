"""Pack integrity: source hashes match bytes, released packs are not edited, no network."""

from __future__ import annotations

import ast
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from omni.fiscal import integrity
from omni.fiscal.packlock import LedgerEntry, LedgerError, append, check, entry_for, read_ledger
from omni.fiscal.packs import load_pack
from omni.fiscal.sourcecheck import check_sources, failures

ROOT = Path(__file__).resolve().parents[1]
# Every file the ledger can be verified against: the live packs plus every archive.
PACKS = [
    integrity.pack_path(ROOT, relative)
    for relative in (*integrity.PACK_FILES, *integrity.ARCHIVE_FILES)
]
_PACKS_LEGACY = [
    ROOT / "config/packs/eg-vat-2026.2.0.json",
    ROOT / "config/packs/eg-vat-2026.json",
    ROOT / "config/packs/eg-wht-2026.json",
    ROOT / "src/omni/fiscal/data/eg-income-2026.json",
    ROOT / "src/omni/fiscal/data/eg-income-2026.1.0.json",
    ROOT / "src/omni/fiscal/data/eg-income-2026.1.1.json",
    ROOT / "src/omni/fiscal/data/eg-income-91-2005-2026.1.0.json",
    ROOT / "src/omni/fiscal/data/eg-income-91-2005-2026.1.1.json",
    ROOT / "src/omni/fiscal/data/eg-income-91-2005.json",
]
LEDGER = integrity.pack_path(ROOT, integrity.LEDGER)
VAT_PACK = ROOT / "config/packs/eg-vat-2026.json"
WHT_PACK = ROOT / "config/packs/eg-wht-2026.json"
INCOME_PACK = integrity.pack_path(ROOT, "omni/fiscal/data/eg-income-2026.json")


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.name)
def test_every_stored_source_matches_its_recorded_hash(path: Path) -> None:
    checks = check_sources(load_pack(path), ROOT)
    assert failures(checks) == []
    assert any(c.status == "match" for c in checks)


def test_a_tampered_source_is_caught(tmp_path: Path) -> None:
    pack = load_pack(INCOME_PACK)
    (tmp_path / "docs/sources").mkdir(parents=True)
    (tmp_path / "docs/sources/eg-income-tax-law-151-2026-ar.pdf").write_bytes(b"not the law")
    assert {c.status for c in failures(check_sources(pack, tmp_path))} == {
        "mismatch",
        "missing_file",
    }


def test_a_missing_source_file_is_reported(tmp_path: Path) -> None:
    statuses = {c.status for c in failures(check_sources(load_pack(INCOME_PACK), tmp_path))}
    assert statuses == {"missing_file"}


def test_the_shipped_ledger_matches_the_shipped_packs() -> None:
    assert check(read_ledger(LEDGER), PACKS) == []


def test_the_superseded_income_packs_are_kept_so_the_ledger_can_be_verified() -> None:
    versions = {e.version for e in read_ledger(LEDGER) if e.pack_id == "eg-income"}
    assert versions == {
        "2026.1.0",
        "2026.1.1",
        "2026.1.2",
        "2026.1.3",
        "2026.1.4",
        "2026.1.5",
        "2026.1.6",
        "2026.1.7",
    }
    superseded_versions = (
        "2026.1.0",
        "2026.1.1",
        "2026.1.2",
        "2026.1.3",
        "2026.1.4",
        "2026.1.5",
        "2026.1.6",
    )
    for version in superseded_versions:
        superseded = ROOT / f"src/omni/fiscal/data/eg-income-{version}.json"
        assert superseded.is_file(), "the replaced version must stay on disk to be checkable"


def test_the_superseded_income_91_packs_are_kept_so_the_ledger_can_be_verified() -> None:
    versions = {e.version for e in read_ledger(LEDGER) if e.pack_id == "eg-income-91"}
    assert versions == {"2026.1.0", "2026.1.1", "2026.1.2", "2026.1.3", "2026.1.4"}
    for version in ("2026.1.0", "2026.1.1", "2026.1.2", "2026.1.3"):
        superseded = ROOT / f"src/omni/fiscal/data/eg-income-91-2005-{version}.json"
        assert superseded.is_file(), "the replaced version must stay on disk to be checkable"
    assert check(read_ledger(LEDGER), PACKS) == []


def test_editing_a_released_pack_is_detected(tmp_path: Path) -> None:
    raw = json.loads(INCOME_PACK.read_text(encoding="utf-8"))
    raw["rates"][0]["rate"] = "0.20"
    edited = tmp_path / "eg-income-2026.json"
    edited.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    problems = check(read_ledger(LEDGER), [VAT_PACK, WHT_PACK, edited])
    assert any("edited after release" in p for p in problems)


def test_re_releasing_the_same_version_with_other_bytes_is_refused(tmp_path: Path) -> None:
    ledger = read_ledger(LEDGER)
    raw = json.loads(WHT_PACK.read_text(encoding="utf-8"))
    raw["review_note_ar"] += " x"
    other = tmp_path / "w.json"
    other.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(LedgerError):
        append(ledger, entry_for(other))


def test_re_releasing_identical_bytes_is_a_no_op() -> None:
    ledger = read_ledger(LEDGER)
    assert append(ledger, entry_for(VAT_PACK)) == ledger


def test_a_new_version_must_close_the_old_one_the_day_before() -> None:
    old = LedgerEntry("p", "1.0.0", "a" * 64, "2026-01-01", None)
    new = LedgerEntry("p", "1.1.0", "b" * 64, "2026-06-01", None)
    assert any("open-ended" in p for p in check([old, new], []) if "ledger but" not in p)
    closed = LedgerEntry("p", "1.0.0", "a" * 64, "2026-01-01", "2026-05-31")
    assert [p for p in check([closed, new], []) if "ledger but" not in p] == []
    gap = LedgerEntry("p", "1.0.0", "a" * 64, "2026-01-01", "2026-05-15")
    assert any("not the day before" in p for p in check([gap, new], []) if "ledger but" not in p)


def test_a_release_that_only_fixes_the_evidence_keeps_the_same_window() -> None:
    old = LedgerEntry("p", "1.0.0", "a" * 64, "2024-03-01", None, "1.1.0")
    new = LedgerEntry("p", "1.1.0", "b" * 64, "2024-03-01", None)
    assert [p for p in check([old, new], []) if "ledger but" not in p] == []


def test_a_release_that_moves_the_window_must_close_the_old_one() -> None:
    old = LedgerEntry("p", "1.0.0", "a" * 64, "2024-03-01", None, "1.1.0")
    new = LedgerEntry("p", "1.1.0", "b" * 64, "2026-01-01", None)
    assert any("open-ended" in p for p in check([old, new], []) if "ledger but" not in p)
    closed = LedgerEntry("p", "1.0.0", "a" * 64, "2024-03-01", "2025-12-31", "1.1.0")
    assert [p for p in check([closed, new], []) if "ledger but" not in p] == []


def test_a_pack_missing_from_the_ledger_is_reported() -> None:
    assert any("not in the ledger" in p for p in check(read_ledger(LEDGER)[:2], PACKS))


def test_hash_ignores_windows_line_endings(tmp_path: Path) -> None:
    unix = tmp_path / "u.json"
    win = tmp_path / "w.json"
    body = VAT_PACK.read_bytes().replace(b"\r\n", b"\n")
    unix.write_bytes(body)
    win.write_bytes(body.replace(b"\n", b"\r\n"))
    assert entry_for(unix).sha256 == entry_for(win).sha256


NETWORK = {
    "socket",
    "urllib",
    "requests",
    "http",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
    "websockets",
    "ssl",
}


@pytest.mark.parametrize("package", ["fiscal", "domain", "business", "datasci", "engineering"])
def test_no_calculation_module_imports_a_network_library(package: str) -> None:
    offenders: list[str] = []
    for path in (ROOT / "src/omni" / package).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else (
                    [node.module or ""]
                    if isinstance(node, ast.ImportFrom) and not node.level
                    else []
                )
            )
            offenders += [f"{path.name}: {n}" for n in names if n.split(".")[0] in NETWORK]
    assert offenders == []


def test_a_cited_document_whose_copy_is_recorded_elsewhere_is_verified() -> None:
    """The VAT pack cites two 2026 documents by url and hash; their copies are in the manifest."""
    manifest = integrity.read_manifest(ROOT)
    for key in ("eg-vat:eg-vat-law-149-2026", "eg-vat:eg-vat-149-2026-corrigendum"):
        assert key in manifest
        stored = ROOT / manifest[key]["local_file"]
        assert stored.is_file(), manifest[key]["local_file"]
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == manifest[key]["sha256"]
    assert integrity.manifest_problems(ROOT) == []
    counts = integrity.summary(ROOT)
    assert counts["sources_stored"] == counts["sources"]
    assert counts["sources_unstored"] == []


def test_a_manifest_entry_that_disagrees_with_the_pack_is_reported(tmp_path: Path) -> None:
    manifest = integrity.read_manifest(ROOT)
    tampered = json.loads(json.dumps(manifest))
    tampered["eg-vat:eg-vat-law-149-2026"]["sha256"] = "0" * 64
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "docs/sources", tmp_path / "docs/sources")
    (tmp_path / integrity.MANIFEST).write_text(
        json.dumps({"schema_version": 1, "documents": list(tampered.values())}),
        encoding="utf-8",
    )
    assert any("disagrees" in p for p in integrity.manifest_problems(tmp_path))
    packs = {c.pack_id: c for c in integrity.check(tmp_path)}
    assert "eg-vat-law-149-2026" in packs["eg-vat"].unstored, "a disagreeing copy is not evidence"
