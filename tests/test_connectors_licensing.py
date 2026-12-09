"""The licence guard on a database import: which engines need one, and what a refusal says.

The guard is a thin object over the product's own licence check, so these tests
cover three things and stop: that a server engine is refused without a licence
and allowed with one, that the refusal carries the licence's own Arabic reason
instead of a generic message, and that the connector asks before it touches a
driver. Minting happens here with a throwaway key; nothing is stored.
"""

from __future__ import annotations

import datetime as dt
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeColumn, FakeDriver, FakeServer, FakeTable
from omni.connectors.base import ConnectorError
from omni.connectors.engines import SERVER_ENGINES, check_connection, create_connector
from omni.connectors.licensing import (
    FREE_ENGINES,
    GRANTING_EDITIONS,
    LICENCE_CODE,
    LICENCE_FEATURE,
    LICENCE_FILE_ENV,
    LICENCE_KEYS_ENV,
    ConnectorNotLicensedError,
    DatabaseImportGuard,
    current_guard,
    guard_from_environment,
    install_guard,
    reset_guard,
    using_guard,
)
from omni.connectors.profiles import ConnectionProfile
from omni.licensing import (
    Edition,
    LicenceClaims,
    LicenceState,
    TrustedKeys,
    generate_keypair,
    mint,
    read_public_key,
)

TODAY = dt.date(2026, 12, 9)
KEY_ID = "OMNI-CONNECTOR-TEST-1"


@pytest.fixture(autouse=True)
def clean_guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every test starts with no installed guard and no licence named in the environment."""
    monkeypatch.delenv(LICENCE_FILE_ENV, raising=False)
    monkeypatch.delenv(LICENCE_KEYS_ENV, raising=False)
    reset_guard()
    yield
    reset_guard()


@pytest.fixture(scope="module")
def signing() -> tuple[bytes, bytes, TrustedKeys]:
    """A throwaway signing key, its public half, and the trusted set that holds it."""
    private_pem, public_pem = generate_keypair()
    trusted = TrustedKeys.of({KEY_ID: read_public_key(public_pem.decode())})
    return private_pem, public_pem, trusted


def _claims(**overrides: object) -> LicenceClaims:
    base: dict[str, object] = {
        "licence_id": "LIC-CON-0001",
        "holder": "شركة النيل للمقاولات",
        "edition": Edition.PROFESSIONAL,
        "issued": TODAY - dt.timedelta(days=1),
        "expires": TODAY + dt.timedelta(days=30),
    }
    base.update(overrides)
    return LicenceClaims(**base)  # type: ignore[arg-type]


def _licence_file(
    folder: Path, signing: tuple[bytes, bytes, TrustedKeys], **overrides: object
) -> tuple[Path, TrustedKeys]:
    private_pem, _public_pem, trusted = signing
    target = folder / "licence.json"
    target.write_bytes(mint(_claims(**overrides), private_pem, key_id=KEY_ID))
    return target, trusted


class TestTheDefaultGuard:
    """With no licence, a server engine is refused and SQLite is not."""

    def test_the_default_guard_grants_nothing(self) -> None:
        """An installation with no licence file is the open edition."""
        guard = current_guard()
        assert guard.check.state is LicenceState.MISSING
        assert not guard.allows("postgres")

    def test_every_server_engine_is_refused(self) -> None:
        """All four server engines need the feature, not just one of them."""
        guard = current_guard()
        for engine in SERVER_ENGINES:
            assert not guard.allows(str(engine))

    def test_sqlite_is_free(self) -> None:
        """SQLite is a file the user already owns, so the guard leaves it open."""
        assert frozenset({"sqlite"}) == FREE_ENGINES
        assert DatabaseImportGuard.open_edition().allows("sqlite")

    def test_the_refusal_is_the_licence_s_own_reason(self) -> None:
        """The message is the licence's Arabic sentence, wrapped in the connector's."""
        guard = current_guard()
        with pytest.raises(ConnectorNotLicensedError) as caught:
            guard.require("mysql")
        assert caught.value.code == LICENCE_CODE
        assert guard.check.message_ar in str(caught.value)
        assert "mysql" in str(caught.value)

    def test_the_refusal_carries_the_feature_and_the_editions_that_grant_it(self) -> None:
        """A support call can read the code and the context without the licence file."""
        guard = current_guard()
        with pytest.raises(ConnectorNotLicensedError) as caught:
            guard.require("oracle")
        context = caught.value.context
        assert context["feature"] == LICENCE_FEATURE.value
        assert context["engine"] == "oracle"
        assert set(context["granting_editions"]) == set(GRANTING_EDITIONS)

    def test_the_granting_editions_are_read_from_the_edition_table(self) -> None:
        """Professional and Enterprise pay for connectors; Trial and Standard do not."""
        assert set(GRANTING_EDITIONS) == {"professional", "enterprise"}

    def test_an_unrestricted_guard_allows_every_engine(self) -> None:
        """The documented test path grants the feature without a file."""
        guard = DatabaseImportGuard.unrestricted()
        assert guard.allows("postgres")
        assert guard.status()["state"] == LicenceState.VALID.value


class TestALicenceFile:
    """What a real, minted licence does to the guard."""

    def test_a_professional_licence_grants_the_feature(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """Professional is the first edition that pays for server connectors."""
        path, trusted = _licence_file(tmp_path, signing)
        guard = DatabaseImportGuard.from_file(path, trusted, now=TODAY)
        assert guard.allows("postgres")
        assert guard.check.claims is not None
        assert guard.check.claims.edition is Edition.PROFESSIONAL

    def test_an_enterprise_licence_grants_the_feature(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """Enterprise grants every feature."""
        path, trusted = _licence_file(tmp_path, signing, edition=Edition.ENTERPRISE)
        assert DatabaseImportGuard.from_file(path, trusted, now=TODAY).allows("sqlserver")

    def test_a_trial_licence_is_refused_though_it_is_valid(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """A valid trial is still a refusal, and the state says the file is fine."""
        path, trusted = _licence_file(tmp_path, signing, edition=Edition.TRIAL)
        guard = DatabaseImportGuard.from_file(path, trusted, now=TODAY)
        assert guard.check.state is LicenceState.VALID
        assert not guard.allows("postgres")

    def test_a_standard_licence_is_refused(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """Standard grants the service and the API, not connectors."""
        path, trusted = _licence_file(tmp_path, signing, edition=Edition.STANDARD)
        assert not DatabaseImportGuard.from_file(path, trusted, now=TODAY).allows("postgres")

    def test_a_standard_licence_with_the_extra_feature_is_allowed(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """An extra feature on the licence is the documented way to buy it alone."""
        path, trusted = _licence_file(
            tmp_path, signing, edition=Edition.STANDARD, extra_features=("connectors",)
        )
        assert DatabaseImportGuard.from_file(path, trusted, now=TODAY).allows("postgres")

    def test_an_expired_licence_is_refused_with_its_own_date(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """Expiry is the licence's reason, not the guard's."""
        path, trusted = _licence_file(
            tmp_path,
            signing,
            expires=TODAY - dt.timedelta(days=2),
            issued=TODAY - dt.timedelta(days=90),
        )
        guard = DatabaseImportGuard.from_file(path, trusted, now=TODAY)
        assert guard.check.state is LicenceState.EXPIRED
        assert "انتهى الترخيص" in guard.check.message_ar
        with pytest.raises(ConnectorNotLicensedError):
            guard.require("postgres")

    def test_an_edited_file_is_refused_by_its_signature(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """Changing the edition in the file does not survive the signature."""
        path, trusted = _licence_file(tmp_path, signing, edition=Edition.TRIAL)
        text = path.read_text(encoding="utf-8").replace("trial", "enterprise")
        path.write_text(text, encoding="utf-8")
        guard = DatabaseImportGuard.from_file(path, trusted, now=TODAY)
        assert guard.check.state is LicenceState.BAD_SIGNATURE
        assert not guard.allows("postgres")

    def test_a_missing_file_is_a_named_state(
        self, tmp_path: Path, signing: tuple[bytes, bytes, TrustedKeys]
    ) -> None:
        """A path that holds nothing is MISSING, and the message names the path."""
        _private_pem, _public_pem, trusted = signing
        absent = tmp_path / "absent.json"
        guard = DatabaseImportGuard.from_file(absent, trusted, now=TODAY)
        assert guard.check.state is LicenceState.MISSING
        assert str(absent) in guard.check.message_ar


class TestTheEnvironment:
    """The guard a run installs without any other wiring."""

    def test_no_variable_means_no_guard_from_the_environment(self) -> None:
        """Without the variable the caller falls back to the open edition."""
        assert guard_from_environment() is None

    def test_the_named_file_is_read_and_its_keys_are_trusted(
        self,
        tmp_path: Path,
        signing: tuple[bytes, bytes, TrustedKeys],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The key folder is the environment's, and the licence it names is honoured."""
        path, _trusted = _licence_file(tmp_path, signing)
        keys = tmp_path / "keys"
        keys.mkdir()
        _private_pem, public_pem, _trusted = signing
        (keys / f"{KEY_ID}.pub").write_bytes(public_pem)
        monkeypatch.setenv(LICENCE_FILE_ENV, str(path))
        monkeypatch.setenv(LICENCE_KEYS_ENV, str(keys))
        guard = guard_from_environment()
        assert guard is not None
        assert guard.allows("postgres")
        assert guard.check.key_id == KEY_ID
        assert guard.check.state is LicenceState.VALID

    def test_a_named_file_without_its_key_is_untrusted(
        self,
        tmp_path: Path,
        signing: tuple[bytes, bytes, TrustedKeys],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A key folder holding no matching key refuses the file by name."""
        path, _trusted = _licence_file(tmp_path, signing)
        empty = tmp_path / "no-keys"
        empty.mkdir()
        monkeypatch.setenv(LICENCE_FILE_ENV, str(path))
        monkeypatch.setenv(LICENCE_KEYS_ENV, str(empty))
        guard = guard_from_environment()
        assert guard is not None
        assert guard.check.state is LicenceState.UNTRUSTED_KEY
        assert not guard.allows("postgres")


class TestInstallingTheGuard:
    """One process, one guard, and a block that borrows another."""

    def test_install_and_reset(self) -> None:
        """Installing changes what the connector asks; resetting puts the default back."""
        assert not current_guard().allows("postgres")
        install_guard(DatabaseImportGuard.unrestricted())
        assert current_guard().allows("postgres")
        reset_guard()
        assert not current_guard().allows("postgres")

    def test_using_guard_puts_the_previous_one_back(self) -> None:
        """A nested block leaves the outer guard exactly as it found it."""
        outer = DatabaseImportGuard.unrestricted()
        install_guard(outer)
        with using_guard(DatabaseImportGuard.open_edition()) as inner:
            assert inner.check.state is LicenceState.MISSING
            assert not current_guard().allows("postgres")
        assert current_guard() is outer

    def test_an_installed_guard_wins_over_the_environment(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A file named in the environment is not read once a guard was installed."""
        bogus = tmp_path / "not-a-licence.json"
        bogus.write_text("{}", encoding="utf-8")
        monkeypatch.setenv(LICENCE_FILE_ENV, str(bogus))
        install_guard(DatabaseImportGuard.unrestricted())
        assert current_guard().allows("postgres")

    def test_the_status_is_plain_data(self) -> None:
        """A settings screen can show the state, the free engines and the editions."""
        status = DatabaseImportGuard.open_edition().status()
        assert status["feature"] == LICENCE_FEATURE.value
        assert status["free_engines"] == ["sqlite"]
        assert status["state"] == LicenceState.MISSING.value
        assert status["granting_editions"] == list(GRANTING_EDITIONS)


class TestTheConnectorAsks:
    """The gate sits on the connector, before a driver is imported or a socket opened."""

    def _profile(self, engine: str = "postgres") -> ConnectionProfile:
        return ConnectionProfile(engine=engine, host="db.example", database="shop", user="reader")

    def test_create_connector_refuses_before_it_looks_for_a_driver(self) -> None:
        """A licence refusal is the answer even on a machine with no driver installed."""
        with pytest.raises(ConnectorNotLicensedError):
            create_connector(self._profile())

    def test_the_connection_test_reports_the_refusal_instead_of_raising(self) -> None:
        """The settings screen gets ok=False and the licence's sentence, not a traceback."""
        result = check_connection(self._profile("mysql"))
        assert not result.ok
        assert LICENCE_CODE in str(result.to_dict())
        assert "ترخيصك" in result.error

    def test_a_guard_passed_to_the_call_wins_over_the_installed_one(self) -> None:
        """The explicit guard is the one used, so a caller can scope a licensed run."""
        with pytest.raises(ConnectorError) as caught:
            create_connector(self._profile(), licence_guard=DatabaseImportGuard.unrestricted())
        assert getattr(caught.value, "code", "") != LICENCE_CODE

    def test_a_granting_guard_lets_the_connector_reach_the_driver(self) -> None:
        """With the feature granted, whatever fails next is not the licence."""
        with (
            using_guard(DatabaseImportGuard.unrestricted()),
            pytest.raises(ConnectorError) as caught,
        ):
            create_connector(self._profile())
        assert getattr(caught.value, "code", "") != LICENCE_CODE

    def test_a_fake_driver_opens_once_the_licence_grants_it(self) -> None:
        """The guard is the only thing between the caller and a working connector."""
        server = FakeServer(
            engine="postgres",
            tables=[
                FakeTable(
                    name="transactions",
                    columns=[FakeColumn("amount", "numeric", precision=18, scale=2)],
                )
            ],
        )
        profile = self._profile()
        with using_guard(DatabaseImportGuard.unrestricted()):
            connector = create_connector(profile, driver=FakeDriver("postgres", server=server))
        try:
            assert connector.tables()
        finally:
            connector.close()
