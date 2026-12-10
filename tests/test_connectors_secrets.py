"""The encrypted secret store: a password that is never written in the clear."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from private_files import owner_only
from omni.connectors.secrets import SecretStore, SecretStoreError, resolve_secret
from omni.storage.crypto import EncryptionKey

PLAINTEXT = "Correct-Horse-Battery-9"


@pytest.fixture
def store(tmp_path: Path) -> SecretStore:
    """A store in a temporary directory, with its own key file."""
    return SecretStore.open(tmp_path / "secrets.json", tmp_path / "secrets.key")


class TestRoundTrip:
    """Storing and reading one secret."""

    def test_put_and_get(self, store: SecretStore) -> None:
        """What went in comes out."""
        store.put("db:postgres:reader@host/shop", PLAINTEXT)
        assert store.get("db:postgres:reader@host/shop") == PLAINTEXT

    def test_the_file_holds_no_plaintext(self, tmp_path: Path) -> None:
        """The file on disk cannot be read without the key."""
        path = tmp_path / "secrets.json"
        store = SecretStore.open(path, tmp_path / "secrets.key")
        store.put("db:postgres:reader@host/shop", PLAINTEXT)
        raw = path.read_bytes()
        assert PLAINTEXT.encode("utf-8") not in raw
        assert b"Correct" not in raw

    def test_the_key_file_is_owner_only(self, tmp_path: Path) -> None:
        """The key file is readable by its owner alone."""
        SecretStore.open(tmp_path / "secrets.json", tmp_path / "secrets.key")
        private, measured = owner_only(tmp_path / "secrets.key")
        assert private, f"the key file is readable by more than its owner: {measured}"

    def test_the_store_file_is_owner_only(self, tmp_path: Path) -> None:
        """So is the ciphertext file."""
        path = tmp_path / "secrets.json"
        store = SecretStore.open(path, tmp_path / "secrets.key")
        store.put("ref", PLAINTEXT)
        private, measured = owner_only(path)
        assert private, f"the store file is readable by more than its owner: {measured}"

    def test_replacing_a_secret(self, store: SecretStore) -> None:
        """A new password overwrites the old one."""
        store.put("ref", "old-password")
        store.put("ref", "new-password")
        assert store.get("ref") == "new-password"

    def test_the_reference_list_names_no_value(self, store: SecretStore) -> None:
        """Listing the store gives slots, never secrets."""
        store.put("a", PLAINTEXT)
        store.put("b", "another-secret")
        assert store.refs() == ("a", "b")
        assert "a" in store

    def test_the_repr_names_no_secret(self, store: SecretStore) -> None:
        """An accidental print in a log line is harmless."""
        store.put("a", PLAINTEXT)
        assert PLAINTEXT not in repr(store)
        assert "entries=1" in repr(store)

    def test_discard(self, store: SecretStore) -> None:
        """A forgotten reference is gone, and discarding twice says so."""
        store.put("a", PLAINTEXT)
        assert store.discard("a") is True
        assert store.discard("a") is False
        assert store.refs() == ()

    def test_a_missing_file_is_an_empty_store(self, tmp_path: Path) -> None:
        """A store that was never written is empty, not broken."""
        store = SecretStore.open(tmp_path / "absent.json", tmp_path / "absent.key")
        assert store.refs() == ()


class TestFailures:
    """Every way this can go wrong is a typed error."""

    def test_an_unknown_reference_is_reported_with_the_known_ones(self, store: SecretStore) -> None:
        """A missing secret lists what is stored, so the mistake is visible."""
        store.put("a", PLAINTEXT)
        with pytest.raises(SecretStoreError) as caught:
            store.get("b")
        assert caught.value.code == "OMNI-CON-053"
        assert caught.value.context["known"] == ["a"]

    def test_another_key_cannot_read_the_store(self, tmp_path: Path) -> None:
        """The ciphertext is bound to the key, and a wrong key is refused."""
        path = tmp_path / "secrets.json"
        first = SecretStore.open(path, tmp_path / "one.key")
        first.put("ref", PLAINTEXT)
        other = SecretStore(path=path, key=EncryptionKey.generate())
        with pytest.raises(SecretStoreError) as caught:
            other.get("ref")
        assert caught.value.code == "OMNI-CON-054"

    def test_an_entry_cannot_be_moved_to_another_slot(self, tmp_path: Path) -> None:
        """The reference is authenticated with the ciphertext, so it cannot be swapped."""
        path = tmp_path / "secrets.json"
        store = SecretStore.open(path, tmp_path / "secrets.key")
        store.put("a", PLAINTEXT)
        store.put("b", "other")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["entries"]["b"] = data["entries"]["a"]
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(SecretStoreError):
            store.get("b")

    def test_an_empty_secret_is_refused(self, store: SecretStore) -> None:
        """Storing nothing would look like a password that fails."""
        with pytest.raises(SecretStoreError) as caught:
            store.put("ref", "")
        assert caught.value.code == "OMNI-CON-052"

    def test_an_empty_reference_is_refused(self, store: SecretStore) -> None:
        """An empty reference would collide with every other empty one."""
        with pytest.raises(SecretStoreError) as caught:
            store.put("  ", PLAINTEXT)
        assert caught.value.code == "OMNI-CON-055"

    def test_a_corrupted_file_is_reported(self, tmp_path: Path) -> None:
        """Half a file is an error, not an empty store."""
        path = tmp_path / "secrets.json"
        path.write_text("{not json", encoding="utf-8")
        store = SecretStore(path=path, key=EncryptionKey.generate())
        with pytest.raises(SecretStoreError) as caught:
            store.refs()
        assert caught.value.code == "OMNI-CON-056"

    def test_a_file_from_a_newer_version_is_refused(self, tmp_path: Path) -> None:
        """A format this build does not know is refused rather than half-read."""
        path = tmp_path / "secrets.json"
        path.write_text(json.dumps({"version": 99, "entries": {}}), encoding="utf-8")
        store = SecretStore(path=path, key=EncryptionKey.generate())
        with pytest.raises(SecretStoreError) as caught:
            store.refs()
        assert caught.value.code == "OMNI-CON-057"


class TestResolve:
    """How a profile finds its password."""

    def test_a_reference_and_a_store_resolve(self, store: SecretStore) -> None:
        """The two pieces the connector holds produce the secret."""
        store.put("ref", PLAINTEXT)
        assert resolve_secret(store, "ref") == PLAINTEXT

    def test_no_reference_is_an_error(self, store: SecretStore) -> None:
        """A profile that expects a password but names none is reported."""
        with pytest.raises(SecretStoreError) as caught:
            resolve_secret(store, "")
        assert caught.value.code == "OMNI-CON-059"

    def test_no_store_is_an_error(self) -> None:
        """A reference without a store cannot be resolved."""
        with pytest.raises(SecretStoreError) as caught:
            resolve_secret(None, "ref")
        assert caught.value.code == "OMNI-CON-059"
