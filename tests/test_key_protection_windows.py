"""Real DPAPI on Windows: the keyfile has to be useless anywhere else.

These tests need Windows itself. DPAPI lives in crypt32 and there is no honest
stand-in for it, so the tests are skipped on the Linux jobs and run on the
windows-2022 runner, which is the only Windows the project has.
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

from omni.storage import keyprotect
from omni.storage.crypto import EncryptionKey
from omni.storage.keyprotect import CODE_WRONG_MACHINE, SCHEME_DPAPI, KeyProtectionError
from omni.storage.project import Project

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI exists only on Windows")


def test_the_keyfile_holds_no_readable_key_on_windows(tmp_path: Path) -> None:
    """The saved keyfile carries a DPAPI blob, not the AES key."""
    key = EncryptionKey.generate()
    project = Project.create(tmp_path / "p", "سري", encrypt=True, key=key)
    entry = project.store.put_bytes(b"invoice 1234.50")
    keyfile = tmp_path / "p" / "keys" / "project.key"
    raw_bytes = keyfile.read_bytes()
    payload = json.loads(keyfile.read_text(encoding="utf-8"))
    assert payload["scheme"] == SCHEME_DPAPI
    assert "key" not in payload
    assert base64.b64encode(key.raw) not in raw_bytes
    assert key.raw not in raw_bytes
    assert EncryptionKey.keyfile_scheme(keyfile) == SCHEME_DPAPI
    assert project.store.get_bytes(entry.key) == b"invoice 1234.50"
    project.close()


def test_the_same_account_still_reads_its_own_data(tmp_path: Path) -> None:
    """DPAPI unwraps for the user who wrapped it, so the project keeps working."""
    key = EncryptionKey.generate()
    project = Project.create(tmp_path / "p", "سري", encrypt=True, key=key)
    entry = project.store.put_bytes(b"invoice 1234.50")
    project.close()
    reopened = Project.open(tmp_path / "p")
    assert reopened.store.get_bytes(entry.key) == b"invoice 1234.50"
    assert not any("unwrapped" in note for note in reopened.recovery.notes)
    reopened.close()


def test_the_blob_is_bound_to_its_entropy(tmp_path: Path) -> None:
    """Another application on the same account cannot unwrap the key."""
    key = EncryptionKey.generate()
    project = Project.create(tmp_path / "p", "سري", encrypt=True, key=key)
    project.close()
    keyfile = tmp_path / "p" / "keys" / "project.key"
    payload = json.loads(keyfile.read_text(encoding="utf-8"))
    backend = keyprotect.backend()
    assert backend is not None
    blob = base64.b64decode(payload["blob"])
    with pytest.raises(KeyProtectionError) as caught:
        backend.unprotect(blob, b"some-other-application")
    assert caught.value.code == CODE_WRONG_MACHINE
    assert backend.unprotect(blob, keyprotect.ENTROPY) == key.raw


def test_a_tampered_blob_is_refused(tmp_path: Path) -> None:
    """One flipped byte in the blob must not decrypt to a key."""
    project = Project.create(tmp_path / "p", "سري", encrypt=True)
    project.close()
    keyfile = tmp_path / "p" / "keys" / "project.key"
    payload = json.loads(keyfile.read_text(encoding="utf-8"))
    blob = bytearray(base64.b64decode(payload["blob"]))
    blob[len(blob) // 2] ^= 0xFF
    backend = keyprotect.backend()
    assert backend is not None
    with pytest.raises(KeyProtectionError):
        backend.unprotect(bytes(blob), keyprotect.ENTROPY)
