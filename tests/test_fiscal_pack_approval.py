"""P21-38 in the tax path: a pack nobody signed answers, and every answer says so.

The fiscal packs carried ``review_flag`` (a fixed "needs a professional's review")
since Phase 9, but nothing distinguished a pack a professional had signed from one
nobody had, and no answer carried the difference. ``reviewed_by`` is null in every
published pack today, so every number they produce is marked not approved, and
that mark now travels in the pack's own serialised form.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from omni.fiscal.integrity import PACK_FILES, pack_path
from omni.fiscal.packs import PackError, load_pack
from omni.rules.approval import NOT_APPROVED_AR

VAT = Path("config/packs/eg-vat-2026.json")
SIGNED_BY = "م. أحمد الشاذلي — محاسب قانوني"


def written(tmp_path: Path, **changes: Any) -> Path:
    """A copy of the VAT pack with the given keys replaced, for the cases no pack holds yet."""
    raw = json.loads(VAT.read_text(encoding="utf-8"))
    raw.update(changes)
    target = tmp_path / "pack.json"
    target.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return target


class TestThePublishedPacks:
    """The packs in the tree, as they stand today."""

    def test_no_published_pack_has_a_reviewer(self) -> None:
        """Measured, not assumed: nobody has signed any of them yet."""
        for pack_file in PACK_FILES:
            assert load_pack(pack_path(Path(), pack_file)).reviewed_by is None, pack_file

    def test_an_unsigned_pack_carries_the_not_approved_mark(self) -> None:
        """The pack still answers; its serialised form says who did not approve it."""
        pack = load_pack(VAT)
        assert pack.is_approved is False
        assert pack.approval_flag == NOT_APPROVED_AR
        payload = pack.to_dict()
        assert payload["reviewed_by"] is None
        assert payload["approval_flag"] == NOT_APPROVED_AR
        assert payload["review_flag"] != "", "the Phase 9 flag must stay: tests depend on it"


class TestASignedPack:
    """What changes when a professional signs, and what does not."""

    def test_a_signed_pack_carries_no_approval_mark(self, tmp_path: Path) -> None:
        """The mark exists to say nobody signed; once someone does, it says nothing."""
        pack = load_pack(written(tmp_path, reviewed_by=SIGNED_BY))
        assert pack.is_approved is True
        assert pack.approval_flag == ""
        assert pack.to_dict()["reviewed_by"] == SIGNED_BY
        assert pack.to_dict()["approval_flag"] == ""

    def test_a_blank_reviewer_is_refused(self, tmp_path: Path) -> None:
        """A key present with spaces is a signature nobody gave."""
        with pytest.raises(PackError, match="reviewed_by is blank"):
            load_pack(written(tmp_path, reviewed_by="   "))


class TestTheCitations:
    """The pairs the registry check reads, without the check knowing the pack's layout."""

    def test_the_citations_are_id_and_hash_pairs(self) -> None:
        """Every source, in id order, with its 64-hex digest and nothing else."""
        citations = load_pack(VAT).citations()
        assert len(citations) == 4
        assert [source_id for source_id, _ in citations] == sorted(
            source_id for source_id, _ in citations
        )
        for _, digest in citations:
            assert len(digest) == 64
            assert set(digest) <= set("0123456789abcdef")
