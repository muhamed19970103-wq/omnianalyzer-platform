"""The second door: a recovery key the user writes down, proven written down.

`keyprotect` wraps the project key for one Windows user on one machine. These
tests hold the way back in when that account or machine is gone: the same data
key wrapped under a printed key, a mistyped key refused by name, and a proof that
the paper exists before the project is closed for the first time.
"""

from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path

import pytest

from omni.storage.crypto import EncryptionKey
from omni.storage.recovery import (
    RECOVERY_FILE,
    KeyRecoveryError,
    RecoveryEntry,
    challenge_groups,
    check_confirmation,
    key_from_text,
    new_recovery_key,
    open_entry,
    require_confirmation,
    seal_entry,
)


def sealed(tmp_path: Path, name: str = "p") -> tuple[EncryptionKey, str, Path]:
    """A data key sealed under a fresh recovery key, and where the entry landed."""
    key = EncryptionKey.generate()
    path = tmp_path / name / "keys" / RECOVERY_FILE
    text = seal_entry(key, path)
    return key, text, path


class TestTheKeyTheUserWrites:
    """What the written key looks like and what it refuses."""

    def test_it_is_thirteen_groups_and_a_check_group(self) -> None:
        """A key a person types: fourteen groups of four, and no letter that reads as another."""
        text = new_recovery_key()
        groups = text.split("-")
        assert len(groups) == 14
        assert all(len(group) == 4 for group in groups)
        assert not set(text) & set("ILOU")
        assert len(key_from_text(text)) == 32

    def test_two_keys_are_never_the_same(self) -> None:
        """A recovery key that repeats would open more than one project."""
        assert new_recovery_key() != new_recovery_key()

    def test_a_short_key_is_refused_by_name(self) -> None:
        """A truncated paste says how long a key is, instead of failing to open."""
        with pytest.raises(KeyRecoveryError) as raised:
            key_from_text("ABCD-EFGH")
        assert raised.value.code == "OMNI-STORE-111"

    def test_an_ambiguous_letter_is_refused_by_name(self) -> None:
        """I, L, O and U are not in the alphabet; typing one is named, not guessed."""
        text = new_recovery_key()
        broken = text.replace(text[0], "O", 1)
        with pytest.raises(KeyRecoveryError) as raised:
            key_from_text(broken)
        assert raised.value.code == "OMNI-STORE-112"

    def test_one_wrong_character_fails_the_check_group(self) -> None:
        """The whole point of the check group: a single typo is caught here."""
        text = new_recovery_key()
        body = text.split("-")
        first = "A" if body[0][0] != "A" else "B"
        body[0] = first + body[0][1:]
        with pytest.raises(KeyRecoveryError) as raised:
            key_from_text("-".join(body))
        assert raised.value.code == "OMNI-STORE-113"

    def test_a_wrong_check_group_is_caught_too(self) -> None:
        """A key with the check group mistyped is not silently accepted."""
        text = new_recovery_key()
        broken = text[:-1] + ("A" if text[-1] != "A" else "B")
        with pytest.raises(KeyRecoveryError) as raised:
            key_from_text(broken)
        assert raised.value.code == "OMNI-STORE-113"

    def test_lower_case_and_missing_dashes_still_work(self) -> None:
        """The user copies what they wrote, not what a parser wants."""
        text = new_recovery_key()
        assert key_from_text(text.lower().replace("-", " ")) == key_from_text(text)


class TestTheSecondDoor:
    """Sealing the data key under it, and opening it again."""

    def test_the_written_key_opens_the_entry(self, tmp_path: Path) -> None:
        """The data key comes back with the same identifier, so the store still reads."""
        key, text, path = sealed(tmp_path)
        recovered = open_entry(RecoveryEntry.load(path), text)
        assert recovered.key_id == key.key_id
        assert recovered.raw == key.raw

    def test_a_key_from_another_project_is_refused_by_name(self, tmp_path: Path) -> None:
        """A valid key that belongs to a different project is named as such."""
        _, _, path = sealed(tmp_path, "a")
        _, other_text, _ = sealed(tmp_path, "b")
        with pytest.raises(KeyRecoveryError) as raised:
            open_entry(RecoveryEntry.load(path), other_text)
        assert raised.value.code == "OMNI-STORE-116"

    def test_a_tampered_entry_is_refused_not_returned(self, tmp_path: Path) -> None:
        """A flipped byte in the stored blob fails authentication instead of yielding a key."""
        _, text, path = sealed(tmp_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        blob = bytearray(base64.b64decode(payload["blob"]))
        blob[-1] ^= 0x01
        payload["blob"] = base64.b64encode(bytes(blob)).decode("ascii")
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(KeyRecoveryError) as raised:
            open_entry(RecoveryEntry.load(path), text)
        assert raised.value.code == "OMNI-STORE-116"

    def test_the_recovery_key_is_never_written_down(self, tmp_path: Path) -> None:
        """What is stored is the data key wrapped: the paper is the only copy of the key."""
        key, text, path = sealed(tmp_path)
        on_disk = path.read_text(encoding="utf-8")
        assert text.replace("-", "") not in on_disk
        assert key.key_id in on_disk
        assert base64.b64encode(key.raw).decode("ascii") not in on_disk

    @pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX notion")
    def test_the_entry_is_readable_only_by_its_owner(self, tmp_path: Path) -> None:
        """The wrapped key is not world-readable, even though it is wrapped."""
        _, _, path = sealed(tmp_path)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert not path.with_suffix(".key.tmp").exists()

    def test_a_missing_entry_says_so_by_name(self, tmp_path: Path) -> None:
        """No entry means no second door, and the message says which file is missing."""
        with pytest.raises(KeyRecoveryError) as raised:
            RecoveryEntry.load(tmp_path / "nope" / RECOVERY_FILE)
        assert raised.value.code == "OMNI-STORE-114"


class TestTheProofItWasWrittenDown:
    """A button that says "I saved it" proves nothing; retyping does."""

    def test_the_proof_asks_for_distinct_groups_in_range(self) -> None:
        """Three different groups, always inside the thirteen."""
        picked = challenge_groups()
        assert len(picked) == 3
        assert len(set(picked)) == 3
        assert all(0 <= index < 13 for index in picked)

    def test_a_correct_retype_passes(self, tmp_path: Path) -> None:
        """The user reading their own paper back is the whole test."""
        _, text, _ = sealed(tmp_path)
        groups = text.split("-")
        asked = (0, 5, 12)
        answers = [groups[index] for index in asked]
        require_confirmation(text, lambda index: groups[index], indices=asked)
        assert check_confirmation(text, asked, answers) is True

    def test_one_wrong_group_stops_the_close(self, tmp_path: Path) -> None:
        """A key that was not written down is caught before the project is closed."""
        _, text, _ = sealed(tmp_path)
        groups = text.split("-")
        asked = (0, 5, 12)

        def wrong(index: int) -> str:
            group = groups[index]
            return ("A" if group[0] != "A" else "B") + group[1:]

        with pytest.raises(KeyRecoveryError) as raised:
            require_confirmation(text, wrong, indices=asked)
        assert raised.value.code == "OMNI-STORE-120"

    def test_a_group_typed_in_lower_case_with_spaces_passes(self, tmp_path: Path) -> None:
        """Retyping is not a formatting exam."""
        _, text, _ = sealed(tmp_path)
        groups = text.split("-")
        assert check_confirmation(text, (1,), [f" {groups[1].lower()} "]) is True
