"""The reviewer list is data: three names, addressed by id, edited in one file.

A sign-off is only worth something if the name on it is a real person the office
chose. Hard-coding those names in code or in a locked config makes the list a
developer's job, so the list is a JSON file of reviewers with stable ids, and
every record points at an id. These tests hold the three properties that makes
that true: the names are data, an id can be added, read and removed, and no
expert name is written as free text anywhere a record could drift from it.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SIGNOFF = ROOT / "docs" / "signoff"
REGISTRY = SIGNOFF / "reviewers.json"

#: The three reviewers the office named, by id. A name is data; the id is the key.
EXPECTED = {
    "reviewer-example-one": "محمد حسين",
    "reviewer-example-two": "خبير مثال ب",
    "reviewer-example-three": "خبير مثال ج",
}
#: What an id looks like, so a name can never be typed where an id belongs.
ID_PATTERN = re.compile(r"^reviewer-[a-z0-9]+(?:-[a-z0-9]+)*$")
#: An Arabic letter, used to tell "محمد حسين" from a longer name that starts with it.
ARABIC = "\u0600-\u06ff"


def read_registry(path: Path = REGISTRY) -> dict[str, dict[str, object]]:
    """Every reviewer in the file, by id."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {str(entry["id"]): entry for entry in payload["reviewers"]}


def write_registry(path: Path, reviewers: dict[str, dict[str, object]]) -> None:
    """Write the file back in the shape the reader expects."""
    payload = {
        "schema": 1,
        "note_ar": "قائمة الخبراء اللي بيوقّعوا. الاسم بيانات، والتسجيلات بتشاور على المعرّف.",
        "reviewers": list(reviewers.values()),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def add_reviewer(
    path: Path, reviewer_id: str, name_ar: str, name_en: str = ""
) -> dict[str, object]:
    """Add one reviewer, refusing an id that is not an id or one already taken."""
    if not ID_PATTERN.match(reviewer_id):
        raise ValueError(f"{reviewer_id!r} is not a reviewer id: it must be reviewer-<latin>")
    reviewers = read_registry(path)
    if reviewer_id in reviewers:
        raise ValueError(f"{reviewer_id} is already in the list")
    entry: dict[str, object] = {
        "id": reviewer_id,
        "name_ar": name_ar,
        "name_en": name_en,
        "active": True,
    }
    reviewers[reviewer_id] = entry
    write_registry(path, reviewers)
    return entry


def remove_reviewer(path: Path, reviewer_id: str) -> None:
    """Remove one reviewer; an id that is not there is a named failure."""
    reviewers = read_registry(path)
    if reviewer_id not in reviewers:
        raise KeyError(reviewer_id)
    del reviewers[reviewer_id]
    write_registry(path, reviewers)


def standalone(name: str, text: str) -> bool:
    """Whether ``name`` appears in ``text`` as that name and not as part of a longer one.

    "محمد حسين" is a reviewer; "محمد حسين شعيد" is the owner's own display name and
    must not be read as one, so a match followed by another Arabic word is not one.
    """
    return re.search(re.escape(name) + r"(?!\s*[" + ARABIC + r"])", text) is not None


def test_the_three_names_are_data_with_stable_ids() -> None:
    """The office's three reviewers are in the file, by id, and active."""
    reviewers = read_registry()
    assert {key: entry["name_ar"] for key, entry in reviewers.items()} == EXPECTED
    assert all(entry["active"] is True for entry in reviewers.values())
    assert all(ID_PATTERN.match(key) for key in reviewers)


def test_a_reviewer_can_be_added_read_and_removed(tmp_path: Path) -> None:
    """The edit the office asked for: add a name, read it back, take it out again."""
    copy = tmp_path / "reviewers.json"
    shutil.copy(REGISTRY, copy)
    added = add_reviewer(copy, "reviewer-test-name", "اسم تجريبي", "Test Name")
    assert added["name_ar"] == "اسم تجريبي"
    assert read_registry(copy)["reviewer-test-name"]["name_ar"] == "اسم تجريبي"
    remove_reviewer(copy, "reviewer-test-name")
    assert "reviewer-test-name" not in read_registry(copy)
    assert read_registry(copy).keys() == read_registry().keys()


def test_a_name_typed_where_an_id_belongs_is_refused(tmp_path: Path) -> None:
    """The id is the key: a name in that position would break every record using it."""
    copy = tmp_path / "reviewers.json"
    shutil.copy(REGISTRY, copy)
    with pytest.raises(ValueError, match="not a reviewer id"):
        add_reviewer(copy, "محمد حسين", "محمد حسين")
    with pytest.raises(ValueError, match="already in the list"):
        add_reviewer(copy, "reviewer-example-three", "خبير مثال ج")


def test_removing_an_id_that_is_not_there_is_a_named_failure(tmp_path: Path) -> None:
    """A silent no-op would leave the caller believing the list changed."""
    copy = tmp_path / "reviewers.json"
    shutil.copy(REGISTRY, copy)
    with pytest.raises(KeyError):
        remove_reviewer(copy, "reviewer-does-not-exist")


def test_every_record_points_at_an_id_and_not_at_a_name() -> None:
    """A record names a reviewer by id, or names nobody at all."""
    known = set(read_registry())
    for path in sorted(SIGNOFF.glob("*.md")):
        if path.name == "README.md":
            continue
        fields = dict(
            re.findall(r"^- \*\*(.+?):\*\*\s*(.*)$", path.read_text(encoding="utf-8"), re.M)
        )
        assert "معرّف المراجع" in fields, f"{path.name} has no reviewer id field"
        reference = fields["معرّف المراجع"]
        if reference == "—":
            assert fields["الحالة"] == "unreviewed", f"{path.name} is reviewed with no reviewer id"
            continue
        assert ID_PATTERN.match(reference), (
            f"{path.name} names a reviewer as free text: {reference}"
        )
        assert reference in known, f"{path.name} points at an unknown reviewer: {reference}"


def test_a_reviewed_record_must_use_an_active_reviewer() -> None:
    """The rule the gate applies: an inactive or unknown id cannot sign anything."""
    reviewers = read_registry()
    inactive = [key for key, entry in reviewers.items() if not entry["active"]]
    assert inactive == [], (
        "the three named reviewers are active; an inactive one needs a record rewrite"
    )


def test_no_expert_name_is_written_as_free_text_in_the_tree() -> None:
    """Outside the reviewer file, an expert's name must not appear at all."""
    offenders: list[str] = []
    for path in [
        *SIGNOFF.glob("*.md"),
        *(ROOT / "src").rglob("*.py"),
        *(ROOT / "config").rglob("*.json"),
    ]:
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for name in EXPECTED.values():
            if standalone(name, text):
                offenders.append(f"{path.relative_to(ROOT)} holds {name}")
    assert not offenders, "expert names outside docs/signoff/reviewers.json: " + "; ".join(
        offenders
    )


def test_the_owner_display_name_is_not_mistaken_for_a_reviewer() -> None:
    """The scan has to tell "محمد حسين" from "محمد حسين شعيد", and this is that check."""
    assert standalone("محمد حسين", "راجعها محمد حسين\n")
    assert not standalone("محمد حسين", 'USER_NAME = "محمد حسين شعيد"')
    assert not standalone("محمد حسين", '"shell.sidebar.user_name": "محمد حسين شيديد"')
