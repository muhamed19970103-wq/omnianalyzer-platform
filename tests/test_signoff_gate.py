"""The sign-off gate: every pack has a record, and the record is complete.

A9 asks for a file per pack listing the formula or procedure, its reference and
its status, and for tests that state plainly what they do and do not prove. This
file is the gate rather than the proof: it fails when a pack in the tree has no
record, when a record is missing a field, when a "reviewed" record has no name or
date, and when a record stops carrying the sentence that says a passing test is
not a professional opinion.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from omni.assurance.reviewers import REVIEWER_ID as REVIEWER_ID_PATTERN
from omni.assurance.reviewers import load_reviewers, save_reviewers

ROOT = Path(__file__).resolve().parents[1]
SIGNOFF = ROOT / "docs" / "signoff"
INDEX = json.loads((SIGNOFF / "index.json").read_text(encoding="utf-8"))
PACKS: list[dict[str, str]] = INDEX["packs"]

#: The sentence every record must carry, word for word.
DISCLAIMER = "الاختبار يثبت أن الكود يطابق الصيغة المختارة، ولا يثبت أن الصيغة نفسها صحيحة."
#: The A9 line, verbatim from ADDENDUM A, so a record cannot drift from the rule.
A9_QUOTE = (
    "for every audit, tax, and sampling pack, a file listing the formula or "
    "procedure used, its reference, and its status (unreviewed / reviewed by "
    "<name> on <date>)"
)
#: The reviewer list comes from the same reader the application uses, so the gate
#: and the screen a person edits can never disagree about who may sign. It is read
#: at check time, not at import, so an edit in the screen is felt immediately.
REVIEWER_ID = REVIEWER_ID_PATTERN
#: The statuses A9 allows.
STATUSES = frozenset({"unreviewed", "reviewed"})
#: The fields every record carries, by the label a reader sees.
FIELDS = (
    "معرّف الحزمة",
    "النوع",
    "الملف",
    "الحالة",
    "راجعها",
    "معرّف المراجع",
    "تاريخ المراجعة",
    "بند A9",
)
#: The sections every record carries.
SECTIONS = ("الصيغة أو الإجراء", "المرجع المستقل", "ما يثبته الاختبار وما لا يثبته")


def version_key(path: Path) -> tuple[int, ...]:
    """A rule pack's version as numbers, so ``2026.2.9`` sorts above ``2026.2.8``."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    return tuple(int(part) for part in str(payload["version"]).split("."))


def record(path: Path) -> dict[str, str]:
    """The ``- **label:** value`` fields of one record, by label."""
    fields: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        found = re.match(r"^- \*\*(.+?):\*\*\s*(.*)$", line)
        if found:
            fields[found.group(1)] = found.group(2).strip()
    return fields


def headings(path: Path) -> tuple[str, ...]:
    """The ``##`` headings of one record."""
    return tuple(
        line[3:].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("## ")
    )


def check_record(path: Path, pack_id: str, kind: str) -> None:
    """Fail unless ``path`` is a complete record for the pack it claims to be."""
    text = path.read_text(encoding="utf-8")
    fields = record(path)
    missing = [label for label in FIELDS if label not in fields]
    assert not missing, f"{path.name} is missing {missing}"
    assert fields["معرّف الحزمة"] == pack_id
    assert fields["النوع"] == kind
    assert fields["الحالة"] in STATUSES, fields["الحالة"]
    # A record may name an id from the previous release; `get` maps it to the
    # reviewer it always meant, so a signature written then still resolves.
    registry = load_reviewers()
    reference = fields["معرّف المراجع"]
    if fields["الحالة"] == "reviewed":
        assert fields["راجعها"] not in {"", "—"}, "a reviewed record names its reviewer"
        reviewed_on = date.fromisoformat(fields["تاريخ المراجعة"])
        assert reviewed_on <= date(2026, 12, 31)
        assert REVIEWER_ID.match(reference), (
            f"{path.name} names its reviewer as free text: {reference!r}; "
            "use an id from config/reviewers.json"
        )
        entry = registry.get(reference)
        assert entry is not None, f"{path.name} points at an unknown reviewer: {reference}"
        assert entry.active is True, (
            f"{reference} is deactivated; a record signed by them must be re-signed"
        )
        assert fields["راجعها"] == entry.name_ar, (
            "the printed name must be the one the id stands for"
        )
    else:
        assert reference in {"", "—"}, (
            f"{path.name} is unreviewed and still points at a reviewer: {reference!r}"
        )
    assert A9_QUOTE in text, f"{path.name} does not quote A9 verbatim"
    assert DISCLAIMER in text, f"{path.name} does not say what a passing test proves"
    for section in SECTIONS:
        assert section in headings(path), f"{path.name} has no '{section}' section"
    for cited in re.findall(r"`((?:src|config|docs|tests)/[^`]+)`", text):
        assert (ROOT / cited).exists(), f"{path.name} cites a missing path: {cited}"


@pytest.mark.parametrize("pack", PACKS, ids=[pack["id"] for pack in PACKS])
def test_every_pack_has_a_complete_record(pack: dict[str, str]) -> None:
    """Each indexed pack: fields, quote, disclaimer, sections, and readable paths."""
    check_record(SIGNOFF / f"{pack['id']}.md", pack["id"], pack["kind"])


def test_every_audit_pack_module_is_either_signed_off_or_named_as_not_a_pack() -> None:
    """A new module under ``omni.assurance`` cannot arrive without a decision."""
    modules = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src" / "omni" / "assurance").rglob("*.py")
        if "__pycache__" not in path.parts
    }
    signed = {pack["module"] for pack in PACKS}
    excluded = {entry["module"] for entry in INDEX["not_packs"]}
    uncovered = modules - signed - excluded
    assert not uncovered, f"assurance modules with no sign-off decision: {sorted(uncovered)}"
    for module in excluded:
        assert (ROOT / module).exists(), module
        reason = next(entry["why"] for entry in INDEX["not_packs"] if entry["module"] == module)
        assert len(reason) > 20, f"{module} is excluded without a reason"


def test_every_tax_pack_file_is_covered_by_a_record() -> None:
    """Every rule pack in ``config/packs`` belongs to a tax record, latest version included."""
    packs_on_disk: dict[str, list[Path]] = {}
    for path in sorted((ROOT / "config" / "packs").glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        packs_on_disk.setdefault(str(payload["pack_id"]), []).append(path)
    covered = {Path(pack["pack_file"]).name: pack for pack in PACKS if "pack_file" in pack}
    for pack_id, files in packs_on_disk.items():
        latest = max(files, key=version_key).name
        assert latest in covered, f"the newest {pack_id} pack ({latest}) has no record"
    for name in covered:
        assert name in {path.name for path in (ROOT / "config" / "packs").glob("*.json")}


def test_no_record_exists_outside_the_index() -> None:
    """An orphan record is a pack somebody signed off and the index never heard of."""
    indexed = {Path(pack["signoff"]).name for pack in PACKS}
    present = {path.name for path in SIGNOFF.glob("*.md")} - {"README.md"}
    assert present == indexed, sorted(present ^ indexed)


def test_a_reviewed_record_without_a_name_is_refused(tmp_path: Path) -> None:
    """The gate itself, exercised on a record written to fail."""
    body = (SIGNOFF / "audit-benford.md").read_text(encoding="utf-8")
    broken = body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
    path = tmp_path / "audit-benford.md"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(AssertionError, match="names its reviewer"):
        check_record(path, "audit-benford", "audit")


def test_a_reviewed_record_that_names_its_reviewer_as_text_is_refused(tmp_path: Path) -> None:
    """A name typed into the id field would not survive a rename, so it is refused."""
    body = (SIGNOFF / "audit-benford.md").read_text(encoding="utf-8")
    broken = (
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
        .replace("- **راجعها:** —", "- **راجعها:** أحمد فتحي")
        .replace("- **معرّف المراجع:** —", "- **معرّف المراجع:** أحمد فتحي")
        .replace("- **تاريخ المراجعة:** —", "- **تاريخ المراجعة:** 2026-12-11")
    )
    path = tmp_path / "audit-benford.md"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(AssertionError, match="free text"):
        check_record(path, "audit-benford", "audit")


def test_a_reviewed_record_that_uses_a_real_id_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same record, signed by an active id from the list, passes the gate.

    The shipped list is placeholders that are switched off, so a person has to
    switch one on before anything can be signed: this test does that first.
    """
    monkeypatch.setenv("OMNI_STATE_DIR", str(tmp_path / "state"))
    save_reviewers(load_reviewers().with_active("reviewer-example-one", True))
    reviewer = load_reviewers().require("reviewer-example-one")
    body = (SIGNOFF / "audit-benford.md").read_text(encoding="utf-8")
    signed = (
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
        .replace("- **راجعها:** —", f"- **راجعها:** {reviewer.name_ar}")
        .replace("- **معرّف المراجع:** —", f"- **معرّف المراجع:** {reviewer.id}")
        .replace("- **تاريخ المراجعة:** —", "- **تاريخ المراجعة:** 2026-12-11")
    )
    path = tmp_path / "audit-benford.md"
    path.write_text(signed, encoding="utf-8")
    check_record(path, "audit-benford", "audit")


def test_a_record_that_drops_the_disclaimer_is_refused(tmp_path: Path) -> None:
    """The sentence A9 asks for is load-bearing, so its absence is a failure."""
    body = (SIGNOFF / "audit-benford.md").read_text(encoding="utf-8")
    path = tmp_path / "audit-benford.md"
    path.write_text(body.replace(DISCLAIMER, ""), encoding="utf-8")
    with pytest.raises(AssertionError, match="does not say what a passing test proves"):
        check_record(path, "audit-benford", "audit")


def test_every_record_is_marked_unreviewed_until_a_professional_signs_it() -> None:
    """Nothing in this tree has been signed by an expert yet, and the tree says so."""
    for pack in PACKS:
        fields = record(SIGNOFF / f"{pack['id']}.md")
        assert fields["الحالة"] == "unreviewed", pack["id"]
        assert fields["راجعها"] == "—"


def _mutated(tmp_path: Path, changes: dict[str, str]) -> Path:
    """A copy of the accounting record with some of its fields replaced."""
    source = (SIGNOFF / "tax-eg-accounting.md").read_text(encoding="utf-8")
    for label, value in changes.items():
        pattern = re.compile(rf"^- \*\*{re.escape(label)}:\*\*.*$", re.M)
        assert pattern.search(source), label
        source = pattern.sub(f"- **{label}:** {value}".rstrip(), source)
    path = tmp_path / "record.md"
    path.write_text(source, encoding="utf-8")
    return path


def test_the_gate_accepts_an_unreviewed_record_with_no_reviewer_id(tmp_path: Path) -> None:
    """Nobody signed it, so there is no id, and that is not a failure."""
    path = _mutated(tmp_path, {"الحالة": "unreviewed", "راجعها": "—", "معرّف المراجع": ""})
    check_record(path, "tax-eg-accounting", "tax")


def test_the_gate_refuses_a_reviewed_record_with_no_reviewer_id(tmp_path: Path) -> None:
    """A record that says reviewed has to name an id from the registry."""
    path = _mutated(
        tmp_path,
        {
            "الحالة": "reviewed",
            "راجعها": "أحمد فتحي",
            "معرّف المراجع": "",
            "تاريخ المراجعة": "2026-12-10",
        },
    )
    with pytest.raises(AssertionError, match="free text"):
        check_record(path, "tax-eg-accounting", "tax")


def test_the_gate_refuses_a_reviewed_record_pointing_at_an_unknown_reviewer(
    tmp_path: Path,
) -> None:
    """An id that matches the shape but is not in the list is still refused."""
    path = _mutated(
        tmp_path,
        {
            "الحالة": "reviewed",
            "راجعها": "أحمد فتحي",
            "معرّف المراجع": "reviewer-nobody",
            "تاريخ المراجعة": "2026-12-10",
        },
    )
    with pytest.raises(AssertionError, match="unknown reviewer"):
        check_record(path, "tax-eg-accounting", "tax")
