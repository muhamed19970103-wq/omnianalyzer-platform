"""Every shipped tax pack, and every source behind it, is checked at start-up.

A pack that will not load, a source whose bytes no longer match its recorded
hash, a ledger that disagrees with the files: each of those makes a tax figure
untrustworthy and none of them announces itself. These tests hold the check to
the counts it reports, and follow it out through the entry point that runs it.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from omni.cli.main import app
from omni.fiscal import integrity

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def test_every_shipped_pack_loads_and_its_stored_sources_match() -> None:
    counts = integrity.summary()
    assert counts["packs"] == len(integrity.PACK_FILES) == 5
    assert counts["loaded"] == 5
    assert counts["clean"] == 5
    assert counts["sources_broken"] == []
    assert counts["sources_unstored"] == []
    assert counts["sources_stored"] == counts["sources"] == 17
    assert counts["ledger_problems"] == []
    assert counts["manifest_problems"] == []


def test_a_cited_source_with_no_stored_bytes_is_not_counted_as_verified(tmp_path: Path) -> None:
    """A pack alone, with no stored copy and no manifest, reports its sources as unstored."""
    pack = ROOT / "config/packs/eg-vat-2026.json"
    copy = tmp_path / "config/packs/eg-vat-2026.json"
    copy.parent.mkdir(parents=True)
    shutil.copyfile(pack, copy)
    check = {c.pack_id: c for c in integrity.check(tmp_path)}["eg-vat"]
    assert set(check.unstored) == {"eg-vat-law-149-2026", "eg-vat-149-2026-corrigendum"}
    assert check.stored < check.sources


def test_no_pack_is_declared_provisional() -> None:
    counts = integrity.summary()
    assert counts["provisional_packs"] == 0
    assert [pack["pack_id"] for pack in counts["by_pack"] if pack["provisional"]] == []


def test_a_tampered_source_is_caught(tmp_path: Path) -> None:
    pack = ROOT / "src/omni/fiscal/data/eg-income-2026.json"
    copy = tmp_path / "src/omni/fiscal/data/eg-income-2026.json"
    copy.parent.mkdir(parents=True)
    shutil.copyfile(pack, copy)
    source = tmp_path / "docs/sources/eg-income-tax-law-151-2026-ar.pdf"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"not the law")
    checks = {check.pack_id: check for check in integrity.check(tmp_path)}
    assert "eg-income-tax-law-151-2026" in checks["eg-income"].broken
    assert checks["eg-income"].clean is False


def test_a_missing_pack_file_is_reported_not_raised(tmp_path: Path) -> None:
    packs = integrity.check(tmp_path)
    assert len(packs) == len(integrity.PACK_FILES)
    assert all(not pack.loaded for pack in packs)
    assert all(pack.error for pack in packs)
    assert integrity.summary(tmp_path)["loaded"] == 0


def test_the_packs_command_reports_the_tax_packs() -> None:
    result = runner.invoke(app, ["packs"])
    assert result.exit_code == 0, result.output
    fiscal = json.loads(result.stdout)["fiscal"]
    assert fiscal["packs"] == 5
    assert fiscal["clean"] == 5
    assert fiscal["ledger_problems"] == []
    assert fiscal["provisional_packs"] == 0
