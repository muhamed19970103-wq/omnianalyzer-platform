"""The CLI is where the recovery key actually reaches the user.

`Project.create` refuses a project whose recovery key was not typed back, but a
refusal nobody sees changes nothing. These tests drive the command the user runs:
the key is printed once, the proof is asked for, a wrong answer leaves no project
behind, and a user who would not write it down at creation can come back later
for a new one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from omni.cli.main import app
from omni.storage import keyprotect
from omni.storage.crypto import EncryptionKey, OmniCryptoError
from omni.storage.keyprotect import SCHEME_PLAIN
from omni.storage.project import MANIFEST_NAME, Project

runner = CliRunner()


def plain_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as this machine does: no DPAPI, so the key is stored unwrapped."""
    monkeypatch.setitem(keyprotect._STATE, "backend", None)
    monkeypatch.setitem(keyprotect._STATE, "resolved", True)


class TestTheKeyfileIsDurable:
    """A torn keyfile is a named error, not a crash out of ``Project.open``."""

    def test_a_truncated_keyfile_names_itself(self, tmp_path: Path) -> None:
        """Half a keyfile says it was truncated, instead of raising JSONDecodeError."""
        path = tmp_path / "project.key"
        path.write_text('{"version": 1, "key_id": "abc"', encoding="utf-8")
        with pytest.raises(OmniCryptoError) as raised:
            EncryptionKey.keyfile_scheme(path)
        assert raised.value.code == "OMNI-STORE-021"

    def test_a_missing_keyfile_names_itself(self, tmp_path: Path) -> None:
        """A missing keyfile says which file, not a bare OSError."""
        with pytest.raises(OmniCryptoError) as raised:
            EncryptionKey.load(tmp_path / "nope.key")
        assert raised.value.code == "OMNI-STORE-020"

    def test_a_written_keyfile_survives_being_read_back(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The bytes are flushed before the rename, so what is read back is the whole file.

        `plain_backend` is called the way its siblings call it: without it the test
        asserts the plain scheme on a machine that wraps the key with DPAPI, and
        Windows run 48855195281 failed with «'dpapi-v1' == 'plain-v1'». Which scheme
        the machine really uses is the product's business, not this test's.
        """
        plain_backend(monkeypatch)
        key = EncryptionKey.generate()
        path = tmp_path / "project.key"
        key.save(path)
        assert EncryptionKey.load(path).key_id == key.key_id
        assert EncryptionKey.keyfile_scheme(path) == SCHEME_PLAIN
        assert not path.with_suffix(".key.tmp").exists()


class TestTheInitCommand:
    """What the user sees when they create an encrypted project."""

    def test_a_wrong_proof_creates_no_project(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The key is printed, the answer is wrong, and nothing is left on disk."""
        plain_backend(monkeypatch)
        monkeypatch.setattr(
            "omni.cli.main.typer.prompt",
            lambda *args, **kwargs: "AAAA",  # noqa: ARG005 - the signature is fixed
        )
        result = runner.invoke(app, ["project", "init", str(tmp_path / "p"), "--encrypt"])
        assert result.exit_code != 0
        assert not (tmp_path / "p").exists()
        assert not list(tmp_path.glob(".p.creating-*"))

    def test_the_key_is_printed_and_the_right_answers_create_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Typing the printed groups back is what turns the create into a project."""
        plain_backend(monkeypatch)
        printed: list[str] = []
        monkeypatch.setattr("omni.cli.main._show_recovery_key", printed.append)

        def answer(_prompt: str) -> str:
            groups = printed[0].split("-")
            return groups[answer.asked.pop(0)]

        answer.asked = [0, 5, 12]  # type: ignore[attr-defined]
        monkeypatch.setattr("omni.cli.main.typer.prompt", answer)
        monkeypatch.setattr(
            "omni.storage.recovery.challenge_groups",
            lambda count=3, **_: (0, 5, 12),  # noqa: ARG005 - the signature is fixed
        )
        result = runner.invoke(app, ["project", "init", str(tmp_path / "p"), "--encrypt"])
        assert result.exit_code == 0, result.output
        assert len(printed) == 1
        manifest = json.loads((tmp_path / "p" / MANIFEST_NAME).read_text(encoding="utf-8"))
        assert manifest["encryption"]["recovery"] is True
        assert (tmp_path / "p" / "keys" / "recovery.key").exists()

    def test_a_plain_project_asks_for_nothing(self, tmp_path: Path) -> None:
        """No encryption means no key and no questions."""
        result = runner.invoke(app, ["project", "init", str(tmp_path / "p")])
        assert result.exit_code == 0, result.output
        assert "recovery_key" not in json.loads(result.output)


class TestTheWayBackLater:
    """A user who would not write the key down can come back for a new one."""

    def test_a_new_key_is_issued_for_an_existing_project(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The second door can be re-hung while the account still opens the project."""
        plain_backend(monkeypatch)
        project = Project.create(tmp_path / "p", "سري", encrypt=True)
        first = project.info()["recovery_key"]
        project.close()
        printed: list[str] = []
        monkeypatch.setattr("omni.cli.main._show_recovery_key", printed.append)
        result = runner.invoke(app, ["project", "recovery-key", str(tmp_path / "p")])
        assert result.exit_code == 0, result.output
        assert printed
        assert printed[0] != first

    def test_a_plain_project_refuses_to_issue_one(self, tmp_path: Path) -> None:
        """Nothing encrypted means nothing to recover, and the command says so."""
        Project.create(tmp_path / "p", "عادي").close()
        result = runner.invoke(app, ["project", "recovery-key", str(tmp_path / "p")])
        assert result.exit_code == 1
