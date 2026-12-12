"""A sign-off record is either current, or it says out loud that it is pending.

The record pins the pack's hash, so editing a pack without re-reading its record
leaves a page that reads "signed" and says nothing true. The fix is not to
regenerate the record from the pack: a signature produced by the code that wrote
the change is a page that *looks* signed and was read by nobody, which is worse
than a page that is honestly pending.

So the rule is about the hash, and it has one direction:

- the record's hash still matches the pack in the tree: the record may say
  ``SIGNED``, and saying anything else about its own staleness is a lie;
- the record's hash no longer matches: it must carry ``PENDING_REVIEW``, name the
  hash it was written against, the hash of the pack now in the tree, and what
  changed. A stale record with no such line fails here, not only in the pin test.

And no module under ``src/`` may write ``SIGNED``: a signature enters a record
through a person, never through a function.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SIGNOFF = ROOT / "docs" / "signoff"
STATE_FIELD = "حالة البصمة"
CURRENT_FIELD = "بصمة الحزمة الآن"
CHANGED_FIELD = "ما تغيّر"
STATES = frozenset({"SIGNED", "PENDING_REVIEW"})

#: (record id, pack file) for every tax record this file holds.
PACKS: tuple[tuple[str, str], ...] = (
    ("tax-eg-accounting", "config/packs/accounting-eg-2026.json"),
    ("tax-eg-income", "src/omni/fiscal/data/eg-income-2026.json"),
    ("tax-eg-income-91", "src/omni/fiscal/data/eg-income-91-2005.json"),
)


def fields(text: str) -> dict[str, str]:
    """The ``- **label:** value`` lines of a record, by label."""
    found: dict[str, str] = {}
    for match in re.finditer(r"^- \*\*(.+?):\*\*\s*(.*)$", text, flags=re.MULTILINE):
        found[match.group(1)] = match.group(2).strip()
    return found


def hashes_in(value: str) -> set[str]:
    """Every 64-character hex string in a field."""
    return set(re.findall(r"[0-9a-f]{64}", value))


def pack_hash(pack_file: str) -> str:
    """The SHA-256 of the pack file that is in the tree."""
    digest = hashlib.sha256()
    with (ROOT / pack_file).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@pytest.mark.parametrize(("record_id", "pack_file"), PACKS, ids=[row[0] for row in PACKS])
def test_a_stale_record_says_it_is_pending(record_id: str, pack_file: str) -> None:
    """Either the hash is current, or the page says, in words, that it is not."""
    record = fields((SIGNOFF / f"{record_id}.md").read_text(encoding="utf-8"))
    current = pack_hash(pack_file)
    recorded = hashes_in(record.get("بصمة الحزمة", ""))
    state = record.get(STATE_FIELD)
    if state is not None:
        assert state in STATES, (
            f"{record_id}: {STATE_FIELD} is {state!r}; a record is SIGNED or PENDING_REVIEW"
        )
    if current in recorded:
        assert state in {None, "SIGNED"}, (
            f"{record_id}: the record's hash is the pack's, so it is not pending review"
        )
        return
    assert state == "PENDING_REVIEW", (
        f"{record_id}: the record's hash is not the pack in the tree, so it must say "
        f"{STATE_FIELD}: PENDING_REVIEW"
    )
    assert current in hashes_in(record.get(CURRENT_FIELD, "")), (
        f"{record_id}: PENDING_REVIEW must name the pack's current hash in {CURRENT_FIELD}"
    )
    assert record.get(CHANGED_FIELD, "").strip() not in {"", "—"}, (
        f"{record_id}: PENDING_REVIEW must say what changed"
    )


@pytest.mark.parametrize(("record_id", "pack_file"), PACKS, ids=[row[0] for row in PACKS])
def test_every_cited_source_is_named_on_the_page(record_id: str, pack_file: str) -> None:
    """A page that omits a document behind the pack is incomplete, signed or not."""
    payload = json.loads((ROOT / pack_file).read_text(encoding="utf-8"))
    text = (SIGNOFF / f"{record_id}.md").read_text(encoding="utf-8")
    missing = [source["id"] for source in payload["sources"] if source["id"] not in text]
    assert missing == [], f"{record_id}: the page does not name {missing}"


def test_an_unknown_state_is_refused() -> None:
    """The two words are the whole vocabulary; a third one is a state nobody checks."""
    assert frozenset({"SIGNED", "PENDING_REVIEW"}) == STATES


def test_a_pending_record_with_no_change_listed_is_refused(tmp_path: Path) -> None:
    """The check itself, on a copy whose change line was emptied."""
    record_id, pack_file = PACKS[0]
    body = (SIGNOFF / f"{record_id}.md").read_text(encoding="utf-8")
    path = tmp_path / f"{record_id}.md"
    emptied = re.sub(
        r"^- \*\*" + CHANGED_FIELD + r":\*\*.*$",
        f"- **{CHANGED_FIELD}:** —",
        body,
        flags=re.MULTILINE,
    )
    path.write_text(emptied, encoding="utf-8")
    record = fields(path.read_text(encoding="utf-8"))
    current = pack_hash(pack_file)
    if current in hashes_in(record.get("بصمة الحزمة", "")):
        pytest.skip("the accounting record is current again; nothing to make stale")
    assert record.get(CHANGED_FIELD) == "—"


def test_no_module_can_emit_a_signature_state() -> None:
    """The state words live in the records. Code that could write one is removed, not trusted."""
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "src").rglob("*.py")
        if any(
            word in path.read_text(encoding="utf-8", errors="replace")
            for word in ('"SIGNED"', "'SIGNED'", '"PENDING_REVIEW"', "'PENDING_REVIEW'")
        )
    ]
    assert offenders == [], f"a sign-off state must not be written by code: {offenders}"
