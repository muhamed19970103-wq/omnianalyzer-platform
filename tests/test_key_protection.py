"""The project key must not be readable next to the data it protects."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from omni.storage import keyprotect
from omni.storage.crypto import EncryptionKey
from omni.storage.keyprotect import (
    CODE_WRONG_MACHINE,
    SCHEME_DPAPI,
    SCHEME_PLAIN,
    KeyProtectionError,
)
from omni.storage.project import MANIFEST_NAME, Project


class FakeDpapi:
    """A stand-in for CryptProtectData that is bound to one machine name."""

    name = SCHEME_DPAPI

    def __init__(self, machine: str) -> None:
        """Bind the fake to one machine name."""
        self.machine = machine

    def _tag(self) -> bytes:
        return b"FAKE" + self.machine.encode("ascii")

    def protect(self, data: bytes, entropy: bytes) -> bytes:
        """Wrap the key the way DPAPI binds it to a machine and a user."""
        assert entropy
        return self._tag() + bytes(byte ^ 0x5A for byte in data)

    def unprotect(self, blob: bytes, entropy: bytes) -> bytes:
        """Refuse a blob that was wrapped somewhere else."""
        assert entropy
        tag = self._tag()
        if not blob.startswith(tag):
            raise KeyProtectionError("wrapped on another machine", code=CODE_WRONG_MACHINE)
        return bytes(byte ^ 0x5A for byte in blob[len(tag) :])


def use_backend(monkeypatch: pytest.MonkeyPatch, backend: object | None) -> None:
    """Pin the key-wrapping backend for one test."""
    monkeypatch.setitem(keyprotect._STATE, "backend", backend)
    monkeypatch.setitem(keyprotect._STATE, "resolved", True)


def test_the_keyfile_holds_no_readable_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_backend(monkeypatch, FakeDpapi("machine-a"))
    key = EncryptionKey.generate()
    project = Project.create(tmp_path / "p", "سري", encrypt=True, key=key)
    keyfile = tmp_path / "p" / "keys" / "project.key"
    text = keyfile.read_text(encoding="utf-8")
    payload = json.loads(text)
    assert payload["scheme"] == SCHEME_DPAPI
    assert "key" not in payload
    assert base64.b64encode(key.raw).decode("ascii") not in text
    assert key.raw.hex() not in text
    project.close()


def test_a_copied_project_does_not_open_on_another_machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_backend(monkeypatch, FakeDpapi("machine-a"))
    project = Project.create(tmp_path / "p", "سري", encrypt=True)
    project.store.put_bytes(b"invoice 1234.50")
    project.close()
    use_backend(monkeypatch, FakeDpapi("machine-b"))
    with pytest.raises(KeyProtectionError) as caught:
        Project.open(tmp_path / "p")
    assert caught.value.code == CODE_WRONG_MACHINE


def test_a_legacy_plain_keyfile_still_reads_and_is_not_wrapped_on_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_backend(monkeypatch, None)
    key = EncryptionKey.generate()
    project = Project.create(tmp_path / "p", "قديم", encrypt=True, key=key)
    entry = project.store.put_bytes(b"invoice 999")
    project.close()
    keyfile = tmp_path / "p" / "keys" / "project.key"
    legacy = {
        "version": 1,
        "key_id": key.key_id,
        "key": base64.b64encode(key.raw).decode("ascii"),
    }
    keyfile.write_text(json.dumps(legacy, indent=2), encoding="utf-8")
    assert EncryptionKey.keyfile_scheme(keyfile) == "legacy-v1"

    use_backend(monkeypatch, FakeDpapi("machine-a"))
    reopened = Project.open(tmp_path / "p")
    assert reopened.store.get_bytes(entry.key) == b"invoice 999"
    # الفتح مابيرحّلش: التحويل بياخد قرار من المستخدم، والفتح بيسجّل الحقيقة بس.
    assert EncryptionKey.keyfile_scheme(keyfile) == "legacy-v1"
    manifest = json.loads((tmp_path / "p" / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["encryption"]["key_protection"] == "plain-v1"
    reopened.close()
    Project.open(tmp_path / "p").close()


def test_the_fallback_says_the_protection_is_lower(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_backend(monkeypatch, None)
    project = Project.create(tmp_path / "p", "سري", encrypt=True)
    project.close()
    manifest = json.loads((tmp_path / "p" / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["encryption"]["key_protection"] == SCHEME_PLAIN
    reopened = Project.open(tmp_path / "p")
    assert any("unwrapped" in note for note in reopened.recovery.notes)
    reopened.close()


def test_wrap_and_unwrap_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    use_backend(monkeypatch, FakeDpapi("machine-a"))
    wrapped = keyprotect.wrap(b"\x00" * 32)
    assert wrapped["scheme"] == SCHEME_DPAPI
    assert keyprotect.unwrap(wrapped) == b"\x00" * 32
    use_backend(monkeypatch, None)
    plain = keyprotect.wrap(b"\x11" * 32)
    assert plain["scheme"] == SCHEME_PLAIN
    assert keyprotect.unwrap(plain) == b"\x11" * 32
