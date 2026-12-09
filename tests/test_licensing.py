"""A licence is trusted because of a signature, and it grants named features.

The keys here are generated per test run and never stored: the point of the
scheme is that the private half exists only where a licence is minted, and the
product ships only the public half. Every refusal is checked by its state, so
"wrong key" and "edited file" cannot be confused for each other.
"""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from omni.cli.main import app
from omni.licensing import (
    Edition,
    Enforcer,
    Feature,
    FeatureNotLicensedError,
    LicenceClaims,
    LicenceState,
    TrustedKeys,
    generate_keypair,
    mint,
    read_licence_file,
    read_public_key,
    unknown_extras,
    verify_document,
    write_licence,
)

runner = CliRunner()
TODAY = date(2026, 12, 8)
KEY_ID = "OMNI-TEST-1"


@pytest.fixture(scope="module")
def keys() -> tuple[bytes, TrustedKeys]:
    """A throwaway signing key, and the trusted set that holds its public half."""
    private_pem, public_pem = generate_keypair()
    return private_pem, TrustedKeys.of({KEY_ID: read_public_key(public_pem.decode())})


def _claims(**overrides: object) -> LicenceClaims:
    base: dict[str, object] = {
        "licence_id": "LIC-0001",
        "holder": "شركة النيل للمقاولات",
        "edition": Edition.PROFESSIONAL,
        "issued": TODAY - timedelta(days=1),
        "expires": TODAY + timedelta(days=30),
    }
    base.update(overrides)
    return LicenceClaims(**base)  # type: ignore[arg-type]


def _document(private_pem: bytes, key_id: str = KEY_ID, **overrides: object) -> bytes:
    return mint(_claims(**overrides), private_pem, key_id=key_id)


def test_a_signed_licence_verifies_and_grants_its_edition(keys: tuple[bytes, TrustedKeys]) -> None:
    """The signature verifies, the claims are the ones signed, and the edition is the floor."""
    private_pem, trusted = keys
    check = verify_document(_document(private_pem), trusted, now=TODAY)
    assert check.state is LicenceState.VALID
    assert check.usable
    assert check.key_id == KEY_ID
    assert check.claims is not None
    assert check.claims.holder == "شركة النيل للمقاولات"
    assert check.claims.edition is Edition.PROFESSIONAL
    assert Feature.PLUGINS in check.features
    assert Feature.SERVICE in check.features
    assert Feature.AUDIT_EXPORT not in check.features
    assert "شركة النيل" in check.message_ar


def test_an_expired_licence_is_refused_and_names_its_date(
    keys: tuple[bytes, TrustedKeys],
) -> None:
    """Past the expiry the answer is expired, and the gate refuses by feature name."""
    private_pem, trusted = keys
    expired = _document(
        private_pem, issued=TODAY - timedelta(days=60), expires=TODAY - timedelta(days=2)
    )
    check = verify_document(expired, trusted, now=TODAY)
    assert check.state is LicenceState.EXPIRED
    assert not check.usable
    assert (TODAY - timedelta(days=2)).isoformat() in check.message_ar
    enforcer = Enforcer(check)
    assert not enforcer.allows(Feature.PROFILE)
    with pytest.raises(FeatureNotLicensedError) as refusal:
        enforcer.require(Feature.PROFILE)
    assert refusal.value.code == "OMNI-LICENCE-001"
    assert "profile" in str(refusal.value)


def test_editing_the_payload_after_signing_is_caught(keys: tuple[bytes, TrustedKeys]) -> None:
    """A longer expiry typed into the file does not survive the signature."""
    private_pem, trusted = keys
    document = json.loads(_document(private_pem))
    document["payload"]["expires"] = "2099-12-31"
    document["payload"]["holder"] = "حد تاني"
    check = verify_document(json.dumps(document).encode("utf-8"), trusted, now=TODAY)
    assert check.state is LicenceState.BAD_SIGNATURE
    assert check.claims is None
    assert "اتعدّل" in check.message_ar


def test_a_licence_signed_by_another_key_is_a_bad_signature(
    keys: tuple[bytes, TrustedKeys],
) -> None:
    """Same key id, different private key: the signature is what decides."""
    _, trusted = keys
    other_pem, _ = generate_keypair()
    check = verify_document(_document(other_pem), trusted, now=TODAY)
    assert check.state is LicenceState.BAD_SIGNATURE


def test_an_unknown_key_id_is_untrusted_not_corrupt(keys: tuple[bytes, TrustedKeys]) -> None:
    """A key this installation does not hold is named, and is not called corrupt."""
    private_pem, trusted = keys
    check = verify_document(_document(private_pem, key_id="OMNI-OTHER-9"), trusted, now=TODAY)
    assert check.state is LicenceState.UNTRUSTED_KEY
    assert "OMNI-OTHER-9" in check.message_ar
    assert "موثوق" in check.message_ar


@pytest.mark.parametrize(
    "document",
    [
        b"not json at all",
        b"[1, 2, 3]",
        b'{"format": "something-else", "version": 1}',
        b'{"format": "omni-licence", "version": 99, "payload": {}, "signature": "x"}',
        b'{"format": "omni-licence", "version": 1, "key_id": "OMNI-TEST-1"}',
    ],
)
def test_a_file_that_is_not_a_licence_is_malformed(
    keys: tuple[bytes, TrustedKeys], document: bytes
) -> None:
    """Wrong format, wrong version, missing payload: each is refused as malformed."""
    _, trusted = keys
    check = verify_document(document, trusted, now=TODAY)
    assert check.state is LicenceState.MALFORMED
    assert check.message_ar


def test_claims_with_an_impossible_date_are_malformed(keys: tuple[bytes, TrustedKeys]) -> None:
    """A signed file whose expiry is before its issue date is still refused."""
    private_pem, trusted = keys
    broken = _document(private_pem, issued=TODAY, expires=TODAY - timedelta(days=400))
    check = verify_document(broken, trusted, now=TODAY)
    assert check.state is LicenceState.MALFORMED
    assert "قبل تاريخ الإصدار" in check.message_ar


def test_a_licence_that_starts_in_the_future_is_not_yet_valid(
    keys: tuple[bytes, TrustedKeys],
) -> None:
    """A licence minted for a later start date does not work early."""
    private_pem, trusted = keys
    future = _document(private_pem, not_before=TODAY + timedelta(days=5))
    check = verify_document(future, trusted, now=TODAY)
    assert check.state is LicenceState.NOT_YET_VALID
    assert not check.usable
    assert (TODAY + timedelta(days=5)).isoformat() in check.message_ar


def test_a_missing_file_is_a_named_state_not_an_exception(tmp_path: Path) -> None:
    """A machine with no licence file says so, in words, without raising."""
    check = read_licence_file(tmp_path / "nothing.licence", TrustedKeys.empty(), now=TODAY)
    assert check.state is LicenceState.MISSING
    assert "مفيش ملف ترخيص" in check.message_ar


def test_a_licence_file_on_disk_reads_the_same_as_its_bytes(
    tmp_path: Path, keys: tuple[bytes, TrustedKeys]
) -> None:
    """The file the customer receives verifies from disk."""
    private_pem, trusted = keys
    path = write_licence(tmp_path / "licence.json", _claims(), private_pem, key_id=KEY_ID)
    check = read_licence_file(path, trusted, now=TODAY)
    assert check.state is LicenceState.VALID
    assert check.to_dict()["claims"]["licence_id"] == "LIC-0001"


def test_each_edition_grants_its_own_features(keys: tuple[bytes, TrustedKeys]) -> None:
    """Trial stops at the desktop work; each edition adds a named block."""
    private_pem, trusted = keys
    trial = verify_document(_document(private_pem, edition=Edition.TRIAL), trusted, now=TODAY)
    standard = verify_document(_document(private_pem, edition=Edition.STANDARD), trusted, now=TODAY)
    enterprise = verify_document(
        _document(private_pem, edition=Edition.ENTERPRISE), trusted, now=TODAY
    )
    assert Feature.PROFILE in trial.features
    assert Feature.API not in trial.features
    assert Feature.API in standard.features
    assert Feature.PLUGINS not in standard.features
    assert Feature.PLUGINS in enterprise.features
    assert Feature.AUDIT_EXPORT in enterprise.features
    assert Feature.SCHEDULE in enterprise.features
    assert Enforcer(standard).allows(Feature.SERVICE)
    assert not Enforcer(standard).allows(Feature.OCR)


def test_an_extra_feature_is_added_on_top_of_the_edition(keys: tuple[bytes, TrustedKeys]) -> None:
    """A standard licence can be sold with the scheduler switched on."""
    private_pem, trusted = keys
    document = _document(private_pem, edition=Edition.STANDARD, extra_features=("schedule", "ocr"))
    check = verify_document(document, trusted, now=TODAY)
    assert check.state is LicenceState.VALID
    assert check.claims is not None
    assert Feature.SCHEDULE in check.features
    assert Feature.OCR in check.features
    assert unknown_extras(check.claims) == ()


def test_an_unknown_extra_name_is_ignored_but_still_visible(
    keys: tuple[bytes, TrustedKeys],
) -> None:
    """A newer vendor's flag does not break an older build, and is not silently dropped."""
    private_pem, trusted = keys
    document = _document(private_pem, edition=Edition.TRIAL, extra_features=("teleport",))
    check = verify_document(document, trusted, now=TODAY)
    assert check.state is LicenceState.VALID
    assert check.claims is not None
    assert unknown_extras(check.claims) == ("teleport",)
    assert Enforcer(check).allows(Feature.PROFILE)


def test_trusted_keys_read_a_folder_of_public_keys(tmp_path: Path) -> None:
    """A key folder is the deployment: file name is the id, PEM or raw base64 both work."""
    _, public_pem = generate_keypair()
    _, other_pem = generate_keypair()
    raw = read_public_key(other_pem.decode())
    (tmp_path / "OMNI-2026.pub").write_text(public_pem.decode("utf-8"), encoding="utf-8")
    (tmp_path / "OMNI-2027.pub").write_text(base64.b64encode(raw).decode("ascii"), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not a key", encoding="utf-8")
    trusted = TrustedKeys.from_directory(tmp_path)
    assert trusted.key_ids() == ("OMNI-2026", "OMNI-2027")
    assert trusted.key("OMNI-2027") == raw
    assert trusted.key("OMNI-2028") is None


def test_a_key_of_the_wrong_length_is_refused(tmp_path: Path) -> None:
    """A truncated key is a mistake worth naming, not a key that verifies nothing."""
    with pytest.raises(ValueError, match=r"طول"):
        read_public_key("AAAA")
    (tmp_path / "bad.pub").write_text("AAAA", encoding="utf-8")
    with pytest.raises(ValueError, match=r"bad\.pub"):
        TrustedKeys.from_directory(tmp_path)
    with pytest.raises(ValueError, match="مش موجود"):
        TrustedKeys.from_directory(tmp_path / "nowhere")


def test_the_open_edition_grants_nothing() -> None:
    """With no licence read, the honest answer is that nothing is granted."""
    enforcer = Enforcer.open_edition()
    assert not enforcer.valid
    assert not enforcer.allows(Feature.PROFILE)
    with pytest.raises(FeatureNotLicensedError):
        enforcer.require(Feature.PROFILE)


def test_the_cli_checks_a_licence_and_exits_non_zero_when_it_is_not_usable(
    tmp_path: Path, keys: tuple[bytes, TrustedKeys]
) -> None:
    """``omni licence check`` prints the state and says so in the exit code."""
    private_pem, _ = keys
    other_pem, other_public = generate_keypair()
    del other_pem
    key_folder = tmp_path / "keys"
    key_folder.mkdir()
    key_folder.joinpath("OMNI-OTHER.pub").write_text(other_public.decode("utf-8"), encoding="utf-8")
    licence = tmp_path / "licence.json"
    licence.write_bytes(_document(private_pem))
    untrusted = runner.invoke(
        app, ["licence", "check", "--file", str(licence), "--keys-dir", str(key_folder)]
    )
    assert untrusted.exit_code == 2, untrusted.output
    assert json.loads(untrusted.stdout)["state"] == "untrusted_key"


def test_the_cli_keygen_mint_and_check_round_trip(tmp_path: Path) -> None:
    """The operator's own path: generate a key, mint a licence, verify it."""
    keys_dir = tmp_path / "vendor"
    made = runner.invoke(app, ["licence", "keygen", "--out", str(keys_dir)])
    assert made.exit_code == 0, made.output
    assert (keys_dir / "vendor-private.pem").is_file()
    assert (keys_dir / "vendor-public.pem").is_file()
    trusted_dir = tmp_path / "trusted"
    trusted_dir.mkdir()
    trusted_dir.joinpath("OMNI-VENDOR.pub").write_text(
        (keys_dir / "vendor-public.pem").read_text(encoding="utf-8"), encoding="utf-8"
    )
    licence = tmp_path / "acme.licence"
    minted = runner.invoke(
        app,
        [
            "licence",
            "mint",
            "--key",
            str(keys_dir / "vendor-private.pem"),
            "--key-id",
            "OMNI-VENDOR",
            "--holder",
            "مصنع الدلتا",
            "--edition",
            "standard",
            "--expires",
            (TODAY + timedelta(days=90)).isoformat(),
            "--feature",
            "schedule",
            "--out",
            str(licence),
        ],
    )
    assert minted.exit_code == 0, minted.output
    checked = runner.invoke(
        app,
        [
            "licence",
            "check",
            "--file",
            str(licence),
            "--keys-dir",
            str(trusted_dir),
            "--today",
            TODAY.isoformat(),
        ],
    )
    assert checked.exit_code == 0, checked.output
    report = json.loads(checked.stdout)
    assert report["state"] == "valid"
    assert report["claims"]["holder"] == "مصنع الدلتا"
    assert "schedule" in report["features"]


def test_the_cli_refuses_a_command_the_licence_does_not_cover(tmp_path: Path) -> None:
    """``analyze profile`` runs when the licence grants it, and not when it is expired."""
    keys_dir = tmp_path / "vendor"
    runner.invoke(app, ["licence", "keygen", "--out", str(keys_dir)])
    trusted_dir = tmp_path / "trusted"
    trusted_dir.mkdir()
    trusted_dir.joinpath("OMNI-VENDOR.pub").write_text(
        (keys_dir / "vendor-public.pem").read_text(encoding="utf-8"), encoding="utf-8"
    )
    table = tmp_path / "rows.csv"
    table.write_text("الاسم,المبلغ\nأ,10\nب,20\n", encoding="utf-8")

    def mint_for(expires: date, issued: date) -> Path:
        target = tmp_path / f"licence-{expires.isoformat()}.json"
        result = runner.invoke(
            app,
            [
                "licence",
                "mint",
                "--key",
                str(keys_dir / "vendor-private.pem"),
                "--key-id",
                "OMNI-VENDOR",
                "--holder",
                "مصنع الدلتا",
                "--edition",
                "trial",
                "--expires",
                expires.isoformat(),
                "--issued",
                issued.isoformat(),
                "--out",
                str(target),
            ],
        )
        assert result.exit_code == 0, result.output
        return target

    good = runner.invoke(
        app,
        [
            "analyze",
            "profile",
            str(table),
            "--licence",
            str(mint_for(date.today() + timedelta(days=10), date.today() - timedelta(days=5))),
            "--keys-dir",
            str(trusted_dir),
        ],
    )
    assert good.exit_code == 0, good.output
    assert json.loads(good.stdout)["rows"] == 2

    bad = runner.invoke(
        app,
        [
            "analyze",
            "profile",
            str(table),
            "--licence",
            str(mint_for(date.today() - timedelta(days=1), date.today() - timedelta(days=40))),
            "--keys-dir",
            str(trusted_dir),
        ],
    )
    assert bad.exit_code == 2
    assert "انتهى الترخيص" in bad.output
    assert "profiles" not in bad.stdout

    without = runner.invoke(app, ["analyze", "profile", str(table)])
    assert without.exit_code == 0
    assert json.loads(without.stdout)["rows"] == 2
