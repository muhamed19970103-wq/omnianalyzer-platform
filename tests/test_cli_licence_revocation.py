"""The revocation list reaches the command line, not only the library.

A revocation list that no command reads is a mechanism with no wire: a customer
whose licence was revoked would keep working. These tests call the CLI the way a
script does and judge it by the exit code and the state a person sees, and they
pin the other half too - passing no list changes nothing.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from omni.cli.main import app
from omni.licensing import generate_keypair, mint, mint_revocation
from omni.licensing.models import Edition, LicenceClaims

runner = CliRunner()

KEY_ID = "OMNI-TEST-2026"
LICENCE_ID = "LIC-REVOKE-0001"
TODAY = date(2026, 12, 10)
CSV = Path("examples/sales.csv")


@pytest.fixture
def licence_world(tmp_path: Path) -> tuple[bytes, Path, Path]:
    """A signing key on disk, a signed licence, and the folder that trusts the key."""
    private_pem, public_pem = generate_keypair()
    keys = tmp_path / "keys"
    keys.mkdir()
    (keys / f"{KEY_ID}.pub").write_bytes(public_pem)
    claims = LicenceClaims(
        licence_id=LICENCE_ID,
        holder="شركة النيل للمقاولات",
        edition=Edition.PROFESSIONAL,
        issued=TODAY - timedelta(days=1),
        expires=TODAY + timedelta(days=30),
    )
    licence = tmp_path / "licence.json"
    licence.write_bytes(mint(claims, private_pem, key_id=KEY_ID))
    return private_pem, keys, licence


def _revocation_file(private_pem: bytes, folder: Path, **names: object) -> Path:
    """Sign a revocation list naming what the caller passes, and write it out."""
    document = mint_revocation(
        revoked_keys=names.get("revoked_keys", ()),
        revoked_licences=names.get("revoked_licences", ()),
        issued=TODAY,
        next_update=TODAY + timedelta(days=30),
        private_pem=private_pem,
        key_id=KEY_ID,
    )
    path = folder / "revocation.json"
    path.write_bytes(document)
    return path


def test_a_revoked_licence_stops_licence_check(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """The command a customer runs refuses a licence the list names."""
    private_pem, keys, licence = licence_world
    revoked = _revocation_file(private_pem, tmp_path, revoked_licences=[LICENCE_ID])

    result = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(keys),
            "--revocation",
            str(revoked),
            "--today",
            TODAY.isoformat(),
        ],
    )

    assert result.exit_code == 2, result.output
    assert json.loads(result.stdout)["state"] == "revoked"


def test_a_revoked_signing_key_stops_licence_check(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """Rotating a key out works by revoking it, without touching the licence file."""
    private_pem, keys, licence = licence_world
    revoked = _revocation_file(private_pem, tmp_path, revoked_keys=[KEY_ID])

    result = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(keys),
            "--revocation",
            str(revoked),
            "--today",
            TODAY.isoformat(),
        ],
    )

    assert result.exit_code == 2, result.output
    assert json.loads(result.stdout)["state"] == "revoked"


def test_a_list_naming_something_else_changes_nothing(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """A list that does not name this licence leaves it valid."""
    private_pem, keys, licence = licence_world
    other = _revocation_file(private_pem, tmp_path, revoked_licences=["LIC-SOMEONE-ELSE"])

    result = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(keys),
            "--revocation",
            str(other),
            "--today",
            TODAY.isoformat(),
        ],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["state"] == "valid"


def test_without_the_flag_behaviour_is_unchanged(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """No list passed, no revocation: the old behaviour, on the same files."""
    private_pem, keys, licence = licence_world
    _revocation_file(private_pem, tmp_path, revoked_licences=[LICENCE_ID])

    result = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(keys),
            "--today",
            TODAY.isoformat(),
        ],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["state"] == "valid"


def test_a_list_signed_by_an_untrusted_key_revokes_nothing(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """Honouring an unverifiable list would let anyone with write access revoke a customer."""
    _, keys, licence = licence_world
    stranger_pem, _ = generate_keypair()
    forged = _revocation_file(stranger_pem, tmp_path, revoked_licences=[LICENCE_ID])

    result = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(keys),
            "--revocation",
            str(forged),
            "--today",
            TODAY.isoformat(),
        ],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["state"] == "valid"
    assert "revocation" in result.stderr.lower()


def test_the_profile_gate_refuses_a_revoked_licence(
    licence_world: tuple[bytes, Path, Path], tmp_path: Path
) -> None:
    """The gate every data command goes through reads the same list."""
    private_pem, keys, licence = licence_world
    revoked = _revocation_file(private_pem, tmp_path, revoked_licences=[LICENCE_ID])

    result = runner.invoke(
        app,
        [
            "analyze",
            "profile",
            str(CSV),
            "--licence",
            str(licence),
            "--keys-dir",
            str(keys),
            "--revocation",
            str(revoked),
        ],
    )

    assert result.exit_code == 2, result.output
    assert "ملغى" in result.stderr
