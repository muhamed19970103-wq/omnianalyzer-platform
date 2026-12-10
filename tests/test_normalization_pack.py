"""The catalogue as a signed pack: what was reviewed is what verifies.

Every test writes a real pack and a real signature to a temporary directory, and
the tampering tests change the bytes on disk - not the model in memory - because
the question the signature answers is about bytes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.normalization.pack import (
    PACK_VERSION,
    SCHEMA,
    NormalizationPack,
    PackError,
    build_pack,
    export_pack,
    generate_key,
    load_key,
    load_verified_pack,
    read_pack,
    sign,
    verify,
    verify_pack_file,
)
from omni.normalization.rules import all_rules


@pytest.fixture
def key(tmp_path: Path) -> bytes:
    """A real key file, generated the way the product generates one."""
    path = tmp_path / "normalization.key"
    generate_key(path, key_id="test-1")
    return load_key(path)


@pytest.fixture
def pack_path(tmp_path: Path, key: bytes) -> Path:
    """A signed pack on disk."""
    path, _signature = export_pack(
        tmp_path / "normalization-pack.json", key=key, created_at="2026-12-09T00:00:00+00:00"
    )
    return path


class TestWhatThePackSays:
    """The pack is the catalogue as data, and it says which catalogue it is."""

    def test_the_pack_carries_every_rule_and_its_source(self) -> None:
        """Thirty rules, each with its Arabic sentence, its source and the read date."""
        pack = build_pack(created_at="2026-12-09T00:00:00+00:00")
        assert len(pack.rules) == len(all_rules())
        assert pack.rule_ids == tuple(sorted(rule.id for rule in all_rules()))
        assert pack.sources
        assert len(pack.sources) == len({rule.source for rule in all_rules()})
        assert all(source.strip() for source in pack.sources)

    def test_the_pack_covers_the_shipped_catalogue(self) -> None:
        """Nothing this build ships is missing from the pack, and nothing is extra."""
        pack = build_pack()
        assert pack.coverage_gap() == ()
        assert pack.unknown_rules() == ()

    def test_a_pack_that_misses_a_rule_says_which_one(self) -> None:
        """A signed pack from an older build cannot pass as the current one."""
        partial = tuple(rule for rule in all_rules() if rule.id != "N-NUM-06")
        pack = build_pack(rules=partial)
        assert pack.coverage_gap() == ("N-NUM-06",)

    def test_the_payload_is_stable_whatever_order_the_rules_arrive_in(self) -> None:
        """Two packs of the same rules have one hash.

        So an edit that changes nothing does not invalidate a signature.
        """
        moment = "2026-12-09T00:00:00+00:00"
        forwards = build_pack(rules=all_rules(), created_at=moment)
        backwards = build_pack(rules=tuple(reversed(all_rules())), created_at=moment)
        assert forwards.content_hash() == backwards.content_hash()
        assert forwards.to_json() == backwards.to_json()

    def test_the_version_and_the_schema_are_written(self) -> None:
        """A reader never has to guess the shape or the version."""
        data = json.loads(build_pack().to_json())
        assert data["schema"] == SCHEMA
        assert data["version"] == PACK_VERSION
        assert data["retrieved_on"]


class TestTheSignature:
    """The signature answers one question: are these the bytes that were reviewed."""

    def test_a_signed_pack_verifies(self, pack_path: Path, key: bytes) -> None:
        """Round trip: export, read, verify, and the rules come back."""
        pack = load_verified_pack(pack_path, key=key)
        assert len(pack.rules) == len(all_rules())
        assert pack.version == PACK_VERSION

    def test_a_changed_rule_fails_verification(self, pack_path: Path, key: bytes) -> None:
        """Editing a rule's Arabic sentence in the file breaks the signature."""
        data = json.loads(pack_path.read_text(encoding="utf-8"))
        data["rules"][0]["title_ar"] = "عنوان متغيّر بعد التوقيع"
        pack_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        ok, reason = verify_pack_file(pack_path, key=key)
        assert not ok
        assert "changed after it was signed" in reason
        with pytest.raises(PackError, match="did not verify"):
            load_verified_pack(pack_path, key=key)

    def test_a_removed_rule_fails_verification(self, pack_path: Path, key: bytes) -> None:
        """Dropping a rule is the tampering that would quietly narrow the catalogue."""
        data = json.loads(pack_path.read_text(encoding="utf-8"))
        data["rules"] = data["rules"][:-1]
        pack_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        assert not verify_pack_file(pack_path, key=key)[0]

    def test_another_key_does_not_verify(self, pack_path: Path, tmp_path: Path) -> None:
        """A signature is bound to the key that made it."""
        other = tmp_path / "other.key"
        generate_key(other, key_id="other")
        ok, reason = verify_pack_file(pack_path, key=load_key(other))
        assert not ok
        assert "does not match this key" in reason

    def test_the_signature_file_sits_next_to_the_pack(self, tmp_path: Path, key: bytes) -> None:
        """A detached signature, written where a reader looks for it."""
        path, signature = export_pack(tmp_path / "pack.json", key=key)
        assert path.exists()
        assert signature.exists()
        assert signature.name == "pack.json.sig"

    def test_verifying_a_pack_with_no_signature_is_refused(
        self, tmp_path: Path, key: bytes
    ) -> None:
        """Bytes without a signature are bytes, and the loader says so."""
        path, signature = export_pack(tmp_path / "pack.json", key=key)
        signature.unlink()
        ok, reason = verify_pack_file(path, key=key)
        assert not ok
        assert "signature" in reason

    def test_the_signature_serialises_with_its_key_and_hash(self) -> None:
        """The signature record names the algorithm, the key and the content hash."""
        pack = build_pack(created_at="2026-12-09T00:00:00+00:00")
        signature = sign(pack, b"k" * 32, key_id="test-1")
        assert signature.algorithm == "hmac-sha256"
        assert signature.key_id == "test-1"
        assert signature.content_hash == pack.content_hash()
        assert verify(pack, signature, b"k" * 32)[0]


class TestThePackReader:
    """A pack from elsewhere is checked before it is believed."""

    def test_a_pack_with_another_schema_is_refused(self, tmp_path: Path) -> None:
        """The schema is the first thing a reader checks."""
        path = tmp_path / "pack.json"
        path.write_text(json.dumps({"schema": "something/else", "rules": []}), encoding="utf-8")
        with pytest.raises(PackError, match="schema"):
            read_pack(path)

    def test_a_missing_pack_is_refused_by_name(self, tmp_path: Path) -> None:
        """A missing file is an error, not an empty catalogue."""
        with pytest.raises(PackError, match="does not exist"):
            read_pack(tmp_path / "nope.json")

    def test_a_rule_that_cannot_be_read_is_refused(self, tmp_path: Path) -> None:
        """A half-written rule is refused instead of defaulted."""
        path = tmp_path / "pack.json"
        path.write_text(
            json.dumps({"schema": SCHEMA, "version": "1.0.0", "rules": [{"id": "N-AR-01"}]}),
            encoding="utf-8",
        )
        with pytest.raises(PackError, match="cannot be read"):
            read_pack(path)

    def test_the_pack_round_trips_through_the_file(self, pack_path: Path) -> None:
        """What is read back is what was written, rule for rule."""
        read = read_pack(pack_path)
        assert read.rule_ids == tuple(sorted(rule.id for rule in all_rules()))
        assert isinstance(read, NormalizationPack)
        assert read.content_hash() == build_pack(created_at=read.created_at).content_hash()
