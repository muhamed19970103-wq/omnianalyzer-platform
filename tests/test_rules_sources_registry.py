"""P21-36 and P21-37: the registry of official sources, and the check that a pack lands in it.

``rules/jurisdictions/EG/SOURCES.md`` says which documents Egypt may rest a rule
on. Until now nothing read it, so a pack could cite a source the registry had
never heard of and load without a word. These tests read the registry, hash the
files it names, and hold every published pack against it: a citation that is not
registered is named here, so it cannot become a number nobody can trace.

The four citations that do not resolve today are the point of the check, not an
exception to it: two pages of Ministerial Decree 405/2018 that exist only as
images from a secondary publisher, and two secondary sources the income pack
already marks as secondary. The list shrinking is the goal; anything new joining
it fails this file.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from omni.fiscal.integrity import PACK_FILES, pack_path
from omni.rules.jurisdictions import (
    JurisdictionRegistry,
    RegistryError,
    check_citations,
    citation_problems,
    load_registry,
    registry_codes,
)

ROOT = Path()
EG = "EG"

#: The citations the registry does not carry, by pack. Every one is named in
#: ``SOURCES.md`` §2 as a secondary source or as not obtainable officially.
UNREGISTERED_TODAY: dict[str, set[str]] = {
    "config/packs/accounting-eg-2026.json": set(),
    "config/packs/eg-vat-2026.json": set(),
    # Empty since section 1.b registers the two 405/2018 images: the pack cites
    # them and the registry now carries their bytes.
    "config/packs/eg-wht-2026.json": set(),
    "omni/fiscal/data/eg-income-2026.json": set(),
    "omni/fiscal/data/eg-income-91-2005.json": {
        "npi-eg-income-rates-2026",
        "fahmqanon-art8",
    },
}


def registry() -> JurisdictionRegistry:
    """Egypt's registry, read from the tree the test runs in."""
    return load_registry(ROOT, EG)


def citations_of(pack_file: str) -> list[tuple[str, str]]:
    """The ``(source id, document hash)`` pairs a published pack cites."""
    raw = json.loads(pack_path(ROOT, pack_file).read_text(encoding="utf-8"))
    return [(str(source["id"]), str(source["document_sha256"])) for source in raw["sources"]]


class TestTheRegistryFile:
    """What the file itself promises, checked against its bytes."""

    def test_the_tree_has_exactly_the_jurisdictions_it_names(self) -> None:
        """One registry, Egypt, because the owner named Egypt and nothing else."""
        assert registry_codes(ROOT) == ("EG",)

    def test_every_row_carries_the_digest_of_a_file_in_the_tree(self) -> None:
        """A row without a hash is not a source; a row whose hash differs is a swapped file."""
        loaded = registry()
        # 11 primary documents plus the two 405/2018 secondary-source images
        # that section 1.b registers so their digests are checked.
        assert len(loaded.sources) == 14
        assert all(source.has_hash for source in loaded.sources), [
            source.source_id for source in loaded.sources if not source.has_hash
        ]
        for source in loaded.sources:
            stored = ROOT / source.local_file
            assert stored.is_file(), (
                f"{source.source_id} names {source.local_file}, which is missing"
            )
            assert hashlib.sha256(stored.read_bytes()).hexdigest() == source.sha256, (
                f"{source.source_id}: the bytes in the tree are not the bytes the registry records"
            )

    def test_the_unverified_section_names_what_has_no_official_document(self) -> None:
        """A gap is written down, not left as an empty cell a reader skips."""
        loaded = registry()
        assert len(loaded.unverified) == 7
        joined = " ".join(loaded.unverified)
        assert "405" in joined, (
            "the decree the withholding pack rests on is not named as unverified"
        )
        assert "NPI" in joined
        assert "fahmqanon" in joined

    def test_a_jurisdiction_without_a_sources_file_is_refused(self) -> None:
        """A country with no registry may not carry a rule, so it does not load."""
        with pytest.raises(RegistryError, match=r"has no SOURCES\.md"):
            load_registry(ROOT, "SA")

    def test_a_code_that_is_not_iso_alpha_2_is_refused(self) -> None:
        """The directory name is the code the schema accepts, in upper case."""
        with pytest.raises(RegistryError, match="ISO 3166-1 alpha-2"):
            load_registry(ROOT, "eg")


class TestEveryPublishedPack:
    """The link P21-37 asks for: a pack's citation, resolved against the registry."""

    @pytest.mark.parametrize("pack_file", PACK_FILES)
    def test_every_citation_is_either_registered_or_named_as_unverified(
        self, pack_file: str
    ) -> None:
        """No pack cites a document that the registry neither carries nor names as a gap."""
        checks = check_citations(citations_of(pack_file), registry())
        unregistered = {check.source_id for check in citation_problems(checks)}
        assert unregistered == UNREGISTERED_TODAY[pack_file]

    @pytest.mark.parametrize("pack_file", PACK_FILES)
    def test_a_registered_citation_matches_the_recorded_digest(self, pack_file: str) -> None:
        """A pack that cites a registered document cites the same bytes the registry holds."""
        checks = check_citations(citations_of(pack_file), registry())
        for check in checks:
            assert check.status in {"match", "not_registered"}, (
                f"{pack_file}: {check.source_id} is {check.status}; "
                "the pack and the registry disagree on the document"
            )

    def test_the_withholding_pack_rests_on_the_income_law_the_registry_carries(self) -> None:
        """The 91/2005 law is registered under the id the pack uses, with the same digest."""
        checks = check_citations(citations_of("config/packs/eg-wht-2026.json"), registry())
        income_law = [check for check in checks if check.source_id == "eg-income-tax-law-91-2005"]
        assert len(income_law) == 1
        assert income_law[0].status == "match"

    def test_the_income_pack_rests_on_the_2024_law_the_registry_carries(self) -> None:
        """The brackets the income pack charges come from a registered primary law."""
        checks = check_citations(
            citations_of("omni/fiscal/data/eg-income-91-2005.json"), registry()
        )
        primary = [check for check in checks if check.source_id == "eg-income-tax-law-7-2024"]
        assert len(primary) == 1
        assert primary[0].status == "match"


class TestTheCheckItself:
    """The three ways a citation can fail, on made-up input."""

    def test_an_unknown_id_is_not_registered(self) -> None:
        """A source the registry never heard of is named, not ignored."""
        checks = check_citations([("not-a-real-source", "0" * 64)], registry())
        assert [check.status for check in checks] == ["not_registered"]
        assert checks[0].ok is False

    def test_a_different_digest_is_a_mismatch(self) -> None:
        """The same id with other bytes is a swapped document."""
        checks = check_citations([("eg-vat-law-67-2016", "1" * 64)], registry())
        assert [check.status for check in checks] == ["hash_mismatch"]
        assert checks[0].registered_sha256 is not None
        assert checks[0].cited_sha256 == "1" * 64

    def test_the_same_id_and_digest_is_a_match(self) -> None:
        """The one case that passes: the registry's own pair, cited back."""
        source = registry().sources[0]
        checks = check_citations([(source.source_id, source.sha256)], registry())
        assert [check.status for check in checks] == ["match"]
        assert checks[0].ok is True
