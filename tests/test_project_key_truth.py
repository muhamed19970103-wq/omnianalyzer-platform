"""What the interface says about the key, and the way back in if it is lost.

Three things this file holds: the manifest never keeps a stale protection level
after a run died between wrapping the key and recording it; ``info()`` tells the
user in Arabic and in English what their key is worth; and a project is not
created at all until the user has proven they wrote the recovery key down.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.storage import keyprotect
from omni.storage.keyprotect import SCHEME_DPAPI, SCHEME_PLAIN
from omni.storage.project import MANIFEST_NAME, Project
from omni.storage.recovery import RECOVERY_FILE, KeyRecoveryError, RecoveryEntry, open_entry


class FakeDpapi:
    """A stand-in for CryptProtectData: wraps, and refuses a blob from elsewhere."""

    name = SCHEME_DPAPI

    def protect(self, data: bytes, entropy: bytes) -> bytes:  # noqa: ARG002 - a protocol
        """Wrap with a marker no other fake writes."""
        return b"FAKE" + bytes(byte ^ 0x5A for byte in data)

    def unprotect(self, blob: bytes, entropy: bytes) -> bytes:  # noqa: ARG002
        """Unwrap what this fake wrote."""
        if not blob.startswith(b"FAKE"):
            raise AssertionError("not ours")
        return bytes(byte ^ 0x5A for byte in blob[4:])


def use_backend(monkeypatch: pytest.MonkeyPatch, backend: object | None) -> None:
    """Pin the key-wrapping backend for one test."""
    monkeypatch.setitem(keyprotect._STATE, "backend", backend)
    monkeypatch.setitem(keyprotect._STATE, "resolved", True)


class TestTheManifestNeverGoesStale:
    """The manifest is a note about the keyfile; the keyfile is the truth."""

    def test_a_manifest_left_behind_is_corrected_on_the_next_open(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run that wrapped the key and died before recording it is repaired, not kept wrong."""
        use_backend(monkeypatch, FakeDpapi())
        project = Project.create(tmp_path / "p", "سري", encrypt=True)
        project.close()
        manifest_path = tmp_path / "p" / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["encryption"]["key_protection"] == SCHEME_DPAPI
        # The state a crash between the two writes leaves behind.
        manifest["encryption"]["key_protection"] = "legacy-v1"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        reopened = Project.open(tmp_path / "p")
        fixed = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert fixed["encryption"]["key_protection"] == SCHEME_DPAPI
        assert reopened.info()["key_protection"] == SCHEME_DPAPI
        reopened.close()


class TestTheTruthInBothLanguages:
    """What a user reads about their own key."""

    def test_a_wrapped_key_says_what_it_protects_against(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """DPAPI: a copied folder does not open elsewhere, and the page says so."""
        use_backend(monkeypatch, FakeDpapi())
        project = Project.create(tmp_path / "p", "سري", encrypt=True)
        info = project.info()
        assert info["key_protection"] == SCHEME_DPAPI
        assert "ويندوز" in info["protection_note_ar"]
        assert "DPAPI" in info["protection_note_en"]
        project.close()

    def test_an_unwrapped_key_says_it_is_readable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No DPAPI: the key is stored readable, and the page does not soften it."""
        use_backend(monkeypatch, None)
        project = Project.create(tmp_path / "p", "سري", encrypt=True)
        info = project.info()
        assert info["key_protection"] == SCHEME_PLAIN
        assert "صريح" in info["protection_note_ar"]
        assert "unwrapped" in info["protection_note_en"]
        project.close()

    def test_an_unencrypted_project_says_storage_is_not_encrypted(self, tmp_path: Path) -> None:
        """Silence is not an option: plain storage says plain storage."""
        project = Project.create(tmp_path / "p", "عادي")
        info = project.info()
        assert info["key_protection"] == ""
        assert (
            info["protection_note_ar"] == "التخزين غير مشفّر: أي حد يفتح مجلد المشروع يقرا كل حاجة."
        )
        project.close()


class TestTheRecoveryKeyIsProven:
    """A project is not created until the user has written the key down."""

    def test_a_failed_proof_creates_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A user who did not write the key down gets no project, and loses no data."""
        use_backend(monkeypatch, None)
        root = tmp_path / "p"
        with pytest.raises(KeyRecoveryError) as raised:
            Project.create(root, "سري", encrypt=True, recovery_proof=lambda _text: False)
        assert raised.value.code == "OMNI-STORE-121"
        assert not root.exists()
        assert not list(tmp_path.glob(".p.creating-*"))

    def test_a_passing_proof_creates_the_project_and_shows_the_key_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The key is shown on the create result, and never again after a reopen."""
        use_backend(monkeypatch, None)
        shown: list[str] = []

        def prove(text: str) -> bool:
            shown.append(text)
            return True

        project = Project.create(tmp_path / "p", "سري", encrypt=True, recovery_proof=prove)
        assert len(shown) == 1
        assert project.info()["recovery_key"] == shown[0]
        assert "ورق" in project.info()["recovery_note_ar"]
        project.close()
        reopened = Project.open(tmp_path / "p")
        assert "recovery_key" not in reopened.info()
        assert reopened.info()["recovery_entry"] is True
        reopened.close()

    def test_the_shown_key_opens_the_project_key(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The way back in is real: the printed key returns the key the manifest names."""
        use_backend(monkeypatch, None)
        project = Project.create(tmp_path / "p", "سري", encrypt=True)
        text = project.info()["recovery_key"]
        key_id = project.info()["key_id"]
        project.close()
        entry = RecoveryEntry.load(tmp_path / "p" / "keys" / RECOVERY_FILE)
        assert open_entry(entry, text).key_id == key_id

    def test_a_project_without_encryption_needs_no_recovery_key(self, tmp_path: Path) -> None:
        """Nothing to recover means nothing to prove."""
        project = Project.create(tmp_path / "p", "عادي", recovery_proof=lambda _text: False)
        assert "recovery_key" not in project.info()
        project.close()
