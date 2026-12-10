"""A pack may not cite a source the jurisdiction's registry does not hold (A5-03).

The rule the registry states about itself is the one tested here: a source is a
document that was actually downloaded and hashed, not a URL, and the pack that
cites it carries the same hash. A source the registry cannot vouch for still
appears, marked as secondary or as unverified, so it is never silent.

These tests read the real tree: `config/packs/*.json` and
`rules/jurisdictions/<code>/SOURCES.md`, plus the stored bytes under
`docs/sources/`. Nothing here writes.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "config" / "packs"
JURISDICTIONS = ROOT / "rules" / "jurisdictions"

_CODE_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SECONDARY = "مصدر ثانوي"


def registry_rows(sources_md: Path) -> dict[str, list[str]]:
    """Every table row of a registry whose first cell is a `code` id, by id.

    The id column is the key because that is what a pack's `sources[].id` has to
    resolve to. Cells keep their order, so a caller can name a column by index.
    """
    rows: dict[str, list[str]] = {}
    for line in sources_md.read_text(encoding="utf-8").splitlines():
        match = _CODE_ROW.match(line)
        if match is None:
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        rows[match.group(1)] = cells
    return rows


def sources_file(country_code: str, root: Path = JURISDICTIONS) -> Path:
    """The registry a pack's jurisdiction must have, or a refusal that says which.

    A jurisdiction without a registry is the case this function exists to refuse:
    a pack for a country whose official sources nobody wrote down has nothing to
    cite, and publishing it would be a rule with no document behind it.
    """
    path = root / country_code / "SOURCES.md"
    if not path.is_file():
        raise FileNotFoundError(f"لا يوجد سجل مصادر للولاية {country_code}: {path}")
    return path


def published_packs() -> list[tuple[Path, dict[str, object]]]:
    """Every pack file with its parsed body, in file order."""
    return [
        (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(PACKS.glob("*.json"))
    ]


def pack_sources(body: dict[str, object]) -> list[dict[str, object]]:
    """The pack's sources, narrowed to what the checks read."""
    raw = body.get("sources")
    assert isinstance(raw, list), "الحزمة بلا مصادر"
    sources: list[dict[str, object]] = []
    for item in raw:
        assert isinstance(item, dict), "مصدر ليس كائنًا"
        sources.append(item)
    return sources


def stored_hash(row: list[str]) -> str:
    """The SHA-256 a registry row carries, wherever it sits in the row."""
    for cell in row:
        found = _SHA256.search(cell)
        if found is not None:
            return found.group(0)
    return ""


def local_file(row: list[str]) -> str:
    """The repository path a registry row points at (`docs/sources/...`)."""
    for cell in row:
        if cell.startswith("docs/sources/"):
            return cell
    return ""


def test_every_published_pack_source_is_in_the_registry() -> None:
    """No pack cites a source id its jurisdiction's registry does not list."""
    missing: list[str] = []
    for path, body in published_packs():
        code = body["jurisdiction"]
        assert isinstance(code, str), f"{path.name}: الولاية ليست نصًّا"
        rows = registry_rows(sources_file(code))
        for source in pack_sources(body):
            source_id = source["id"]
            assert isinstance(source_id, str), f"{path.name}: مصدر بلا معرّف"
            if source_id not in rows:
                missing.append(f"{path.name}: {source_id} ليس في {code}/SOURCES.md")
    assert missing == [], "مصادر يستشهد بها الحزم وليست في السجل:\n" + "\n".join(missing)


def test_the_pack_carries_the_hash_the_registry_holds() -> None:
    """The pack's hash for a source is the registry's hash for the same id.

    Two hashes for one document means one of them describes bytes nobody checked,
    which is the failure the registry exists to prevent.
    """
    disagreements: list[str] = []
    for path, body in published_packs():
        code = body["jurisdiction"]
        assert isinstance(code, str)
        rows = registry_rows(sources_file(code))
        for source in pack_sources(body):
            source_id = str(source["id"])
            row = rows.get(source_id)
            if row is None:  # the other test names it
                continue
            in_pack = source.get("document_sha256")
            in_registry = stored_hash(row)
            if in_pack != in_registry:
                disagreements.append(
                    f"{path.name}: {source_id} — الحزمة {in_pack!r} والسجل {in_registry!r}"
                )
    assert disagreements == [], "هاشان لمستند واحد:\n" + "\n".join(disagreements)


def test_every_registry_hash_matches_the_stored_bytes() -> None:
    """Each registry row has a hash, a file, and a file whose bytes hash to it."""
    problems: list[str] = []
    for sources_md in sorted(JURISDICTIONS.glob("*/SOURCES.md")):
        for source_id, row in registry_rows(sources_md).items():
            expected = stored_hash(row)
            if expected == "":
                problems.append(f"{sources_md.parent.name}/{source_id}: صف بلا هاش")
                continue
            relative = local_file(row)
            if relative == "":
                problems.append(f"{sources_md.parent.name}/{source_id}: صف بلا ملف محلي")
                continue
            path = ROOT / relative
            if not path.is_file():
                problems.append(f"{source_id}: الملف {relative} غير موجود")
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                problems.append(f"{source_id}: السجل {expected} والبايتات {actual}")
    assert problems == [], "سجل لا يطابق البايتات:\n" + "\n".join(problems)


def test_the_registry_names_what_it_could_not_verify() -> None:
    """A registry says «لم يُتحقق» in a filled table, not only in prose.

    The unverified list is where a missing document is allowed to live; if it
    were empty, a source nobody could obtain would look like one that exists.
    """
    for sources_md in sorted(JURISDICTIONS.glob("*/SOURCES.md")):
        text = sources_md.read_text(encoding="utf-8")
        assert "لم يُتحقق" in text, f"{sources_md.parent.name}: السجل لا يذكر «لم يُتحقق»"
        unverified_rows = [
            line
            for line in text.splitlines()
            if line.startswith("|") and "لم يُتحقق" in line and "---" not in line
        ]
        assert unverified_rows != [], f"{sources_md.parent.name}: جدول «لم يُتحقق» فاضي"


def test_a_secondary_source_is_named_as_one() -> None:
    """A cited source that is not the official text says so in its own row."""
    unnamed: list[str] = []
    for path, body in published_packs():
        code = body["jurisdiction"]
        assert isinstance(code, str)
        rows = registry_rows(sources_file(code))
        for source in pack_sources(body):
            source_id = str(source["id"])
            row = rows.get(source_id)
            if row is None:
                continue
            # The 405/2018 scans are the only secondary sources today; the check
            # is that the row itself carries the word, not that it exists.
            if "405-2018" in source_id and _SECONDARY not in " ".join(row):
                unnamed.append(f"{path.name}: {source_id} ليس معلَّمًا كمصدر ثانوي")
    assert unnamed == [], "مصادر ثانوية بلا تعليم:\n" + "\n".join(unnamed)


def test_jurisdiction_without_sources_file_is_rejected(tmp_path: Path) -> None:
    """A country folder with no SOURCES.md is refused, and one with it is used."""
    (tmp_path / "SA").mkdir()
    with pytest.raises(FileNotFoundError, match="SA"):
        sources_file("SA", root=tmp_path)
    (tmp_path / "SA" / "SOURCES.md").write_text("# سجل\n", encoding="utf-8")
    assert sources_file("SA", root=tmp_path) == tmp_path / "SA" / "SOURCES.md"
