"""Tests for rule-pack signing: a valid signature is accepted, a changed one is not."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.loader import validate_rule_pack
from omni.rules.signing import (
    ALGORITHM,
    Signature,
    SigningError,
    generate_key,
    load_key,
    read_signature,
    sign_pack,
    verify_pack,
    write_signature,
)


@pytest.fixture
def pack():
    """A validated sample pack."""
    return validate_rule_pack(corpus_rules.main_pack())


@pytest.fixture
def key(tmp_path: Path) -> bytes:
    """A freshly generated local key."""
    path = tmp_path / "rules.key"
    generate_key(path)
    return load_key(path)


class TestKeys:
    def test_a_generated_key_is_long_enough(self, tmp_path: Path) -> None:
        """The generator writes 32 bytes and marks the file private."""
        path = tmp_path / "k" / "rules.key"
        key_id = generate_key(path, key_id="local-test")
        assert key_id == "local-test"
        assert len(load_key(path)) == 32
        assert (path.with_suffix(path.suffix + ".id")).read_text(encoding="utf-8") == "local-test"

    def test_a_missing_key_is_reported(self, tmp_path: Path) -> None:
        """A key that is not there is a typed error."""
        with pytest.raises(SigningError) as error:
            load_key(tmp_path / "absent.key")
        assert error.value.code == "OMNI-RULES-031"

    def test_a_short_key_is_refused(self, tmp_path: Path) -> None:
        """A key shorter than the minimum is refused."""
        path = tmp_path / "short.key"
        path.write_bytes(b"1234")
        with pytest.raises(SigningError) as error:
            load_key(path)
        assert error.value.code == "OMNI-RULES-032"


class TestSigning:
    def test_a_signed_pack_verifies(self, pack, key: bytes) -> None:
        """The pack as signed is accepted."""
        signature = sign_pack(pack, key)
        assert signature.algorithm == ALGORITHM
        assert signature.content_hash == pack.content_hash
        result = verify_pack(pack, signature, key)
        assert result.ok
        assert result.status == "verified"

    def test_a_changed_rule_is_refused(self, pack, key: bytes) -> None:
        """Editing any rule after signing fails verification."""
        signature = sign_pack(pack, key)
        data = pack.model_dump(mode="json")
        data["rules"][0]["message_ar"] = "رسالة مختلفة"
        tampered = validate_rule_pack(data)
        result = verify_pack(tampered, signature, key)
        assert not result.ok
        assert result.status == "hash_mismatch"

    def test_a_changed_window_is_refused(self, pack, key: bytes) -> None:
        """Changing the effective window is a change like any other."""
        signature = sign_pack(pack, key)
        data = pack.model_dump(mode="json")
        data["window"]["effective_to"] = "2027-12-31"
        for rule in data["rules"]:
            rule["window"]["effective_to"] = "2027-12-31"
        result = verify_pack(validate_rule_pack(data), signature, key)
        assert not result.ok
        assert result.status == "hash_mismatch"

    def test_a_changed_signature_is_refused(self, pack, key: bytes) -> None:
        """A forged signature value fails even when the hash matches."""
        signature = sign_pack(pack, key)
        forged = Signature(
            algorithm=signature.algorithm,
            key_id=signature.key_id,
            content_hash=signature.content_hash,
            value="0" * 64,
            signed_at=signature.signed_at,
        )
        result = verify_pack(pack, forged, key)
        assert not result.ok
        assert result.status == "signature_mismatch"

    def test_another_key_is_refused(self, pack, key: bytes, tmp_path: Path) -> None:
        """A signature from a different key does not verify."""
        signature = sign_pack(pack, key)
        other = tmp_path / "other.key"
        generate_key(other)
        result = verify_pack(pack, signature, load_key(other))
        assert not result.ok
        assert result.status == "signature_mismatch"

    def test_an_unknown_algorithm_is_refused(self, pack, key: bytes) -> None:
        """A signature naming an algorithm this build does not use is refused."""
        signature = sign_pack(pack, key)
        result = verify_pack(
            pack,
            Signature(
                "ed25519",
                signature.key_id,
                signature.content_hash,
                signature.value,
                signature.signed_at,
            ),
            key,
        )
        assert not result.ok
        assert result.status == "unknown_algorithm"


class TestSignatureFiles:
    def test_round_trip(self, pack, key: bytes, tmp_path: Path) -> None:
        """A signature written next to its pack reads back and verifies."""
        signature = sign_pack(pack, key, key_id="local-7")
        path = write_signature(signature, tmp_path / "pack.sig.json")
        loaded = read_signature(path)
        assert loaded == signature
        assert verify_pack(pack, loaded, key).ok

    def test_a_missing_signature_file_is_reported(self, tmp_path: Path) -> None:
        """A signature file that is not there is a typed error."""
        with pytest.raises(SigningError) as error:
            read_signature(tmp_path / "absent.json")
        assert error.value.code == "OMNI-RULES-033"

    def test_a_signature_missing_a_field_is_reported(self, tmp_path: Path) -> None:
        """A malformed signature file names the missing field."""
        path = tmp_path / "bad.json"
        path.write_text(json.dumps({"algorithm": "hmac-sha256"}), encoding="utf-8")
        with pytest.raises(SigningError) as error:
            read_signature(path)
        assert error.value.code == "OMNI-RULES-034"
