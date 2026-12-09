"""Connection profiles: what the screen edits, and the password it never holds."""

from __future__ import annotations

import pytest

from omni.connectors.base import ConnectorError
from omni.connectors.profiles import (
    DEFAULT_PORTS,
    ENGINE_LABELS_AR,
    PROFILE_FIELDS,
    ConnectionProfile,
    Engine,
    FieldKind,
    format_options,
    parse_options,
    profile_from_url,
)

SLOT = "db:postgres:reader@db.example/shop"


class TestProfile:
    """One saved connection."""

    def test_a_profile_has_no_password_field(self) -> None:
        """The password is not a field, so it cannot be serialised by accident."""
        profile = ConnectionProfile(
            engine="postgres",
            host="db.example",
            database="shop",
            user="reader",
            secret_ref=SLOT,
        )
        serialised = profile.to_dict()
        assert "password" not in serialised
        assert "pwd" not in serialised
        assert serialised["secret_ref"] == SLOT
        assert "s3cret" not in str(serialised)

    def test_describe_has_no_credential(self) -> None:
        """The one-line description used in logs and reports names no secret."""
        profile = ConnectionProfile(
            engine="mysql", host="db.example", port=3307, database="shop", user="reader"
        )
        assert profile.describe() == "mysql://reader@db.example:3307/shop"

    def test_describe_a_sqlite_file(self) -> None:
        """A file profile describes the path, which is all it has."""
        profile = ConnectionProfile(engine="sqlite", database="/data/shop.sqlite")
        assert profile.describe() == "sqlite:/data/shop.sqlite"

    def test_the_default_port_is_the_engine_s(self) -> None:
        """An empty port field means the engine's usual port."""
        profile = ConnectionProfile(engine="oracle", host="h", database="ORCL", user="u")
        assert profile.effective_port == DEFAULT_PORTS[Engine.ORACLE] == 1521

    def test_an_unknown_engine_is_refused(self) -> None:
        """A profile cannot name an engine this build does not read."""
        with pytest.raises(ConnectorError) as caught:
            ConnectionProfile(engine="db2", host="h", database="d")
        assert caught.value.code == "OMNI-CON-040"

    def test_a_port_outside_the_socket_range_is_refused(self) -> None:
        """Port 70000 is not a port."""
        with pytest.raises(ConnectorError) as caught:
            ConnectionProfile(engine="postgres", host="h", database="d", port=70_000)
        assert caught.value.code == "OMNI-CON-041"

    def test_a_sqlite_profile_needs_a_path(self) -> None:
        """A file connector with no file cannot open anything."""
        with pytest.raises(ConnectorError) as caught:
            ConnectionProfile(engine="sqlite", database="  ")
        assert caught.value.code == "OMNI-CON-042"

    def test_round_trip_through_dict(self) -> None:
        """What is saved comes back the same."""
        profile = ConnectionProfile(
            engine="sqlserver",
            host="db.example",
            port=1433,
            database="shop",
            user="reader",
            secret_ref=SLOT,
            schema="dbo",
            options={"Encrypt": "yes"},
        )
        assert ConnectionProfile.from_dict(profile.to_dict()) == profile

    def test_from_dict_accepts_an_empty_port(self) -> None:
        """The screen sends an empty string when the field was left blank."""
        data = {"engine": "postgres", "host": "h", "database": "d", "port": ""}
        assert ConnectionProfile.from_dict(data).port is None

    def test_with_secret_keeps_the_rest(self) -> None:
        """Storing a password does not change the connection."""
        profile = ConnectionProfile(engine="postgres", host="h", database="d", user="u")
        slot = ":".join(["db", "postgres", "u@h/d"])
        pointed = profile.with_secret(slot)
        assert pointed.secret_ref == slot
        assert pointed.host == profile.host

    def test_the_default_slot_names_the_connection(self) -> None:
        """The suggested slot is stable, so the same connection finds its secret."""
        profile = ConnectionProfile(
            engine="postgres", host="db.example", database="shop", user="reader"
        )
        assert profile.secret_slot() == "db:postgres:reader@db.example/shop"

    def test_the_log_form_drops_the_reference_too(self) -> None:
        """An audit record does not need to know where the secret is kept."""
        profile = ConnectionProfile(
            engine="postgres",
            host="h",
            database="d",
            user="u",
            secret_ref="db:x",  # noqa: S106 - a slot name
        )
        assert "secret_ref" not in profile.to_dict_for_log()


class TestForm:
    """The form described as data, so the screen has one list."""

    def test_the_form_has_the_fields_the_prompt_asked_for(self) -> None:
        """Host, port, database, user, password, options are all there."""
        keys = {field.key for field in PROFILE_FIELDS}
        assert {"host", "port", "database", "user", "password", "options"} <= keys

    def test_the_password_field_is_a_password_field(self) -> None:
        """It is masked on screen and stored encrypted, not in the profile."""
        password = next(field for field in PROFILE_FIELDS if field.key == "password")
        assert password.kind is FieldKind.PASSWORD

    def test_every_field_has_an_arabic_label(self) -> None:
        """The screen is Arabic, so the labels are Arabic."""
        assert all(field.label_ar.strip() for field in PROFILE_FIELDS)
        assert all(field.to_dict()["label_ar"] == field.label_ar for field in PROFILE_FIELDS)

    def test_every_engine_has_an_arabic_name(self) -> None:
        """The engine list is labelled, not shown as an identifier."""
        assert set(ENGINE_LABELS_AR) == set(Engine)


class TestOptions:
    """The one free-text field, parsed without guessing."""

    def test_parse_pairs(self) -> None:
        """Semicolons separate options; commas stay inside a value."""
        parsed = parse_options("sslmode=require; ApplicationIntent=ReadOnly,MultiSubnet=yes")
        assert parsed == {
            "sslmode": "require",
            "ApplicationIntent": "ReadOnly,MultiSubnet=yes",
        }

    def test_newlines_separate_too(self) -> None:
        """A pasted block with one option per line still parses."""
        assert parse_options("a=1\nb=2") == {"a": "1", "b": "2"}

    def test_an_option_without_a_name_is_refused(self) -> None:
        """'=x' names nothing, so it is an error rather than an empty key."""
        with pytest.raises(ConnectorError) as caught:
            parse_options("=x")
        assert caught.value.code == "OMNI-CON-044"

    def test_round_trip(self) -> None:
        """Formatting what was parsed gives the field back."""
        options = {"sslmode": "require", "Encrypt": "yes"}
        assert parse_options(format_options(options)) == options


class TestConnectionUrl:
    """A pasted connection string."""

    def test_password_comes_back_separately(self) -> None:
        """The password is returned for the store, never put on the profile."""
        profile, recovered = profile_from_url("postgresql://reader:s3cret@db.example:5433/shop")
        assert recovered == "s3cret"
        assert profile.engine == Engine.POSTGRES
        assert profile.host == "db.example"
        assert profile.port == 5433
        assert profile.database == "shop"
        assert profile.user == "reader"
        assert "s3cret" not in str(profile.to_dict())

    def test_query_options_become_options(self) -> None:
        """A URL's query string is the options mapping."""
        profile, _recovered = profile_from_url(
            "mysql://reader@db.example/shop?charset=utf8mb4&ssl=1"
        )
        assert profile.options == {"charset": "utf8mb4", "ssl": "1"}

    def test_a_sqlite_url(self) -> None:
        """A file URL keeps its path and has no password."""
        profile, recovered = profile_from_url("sqlite:///data/shop.sqlite")
        assert recovered is None
        assert profile.engine == Engine.SQLITE
        assert profile.database.endswith("shop.sqlite")

    def test_an_unknown_scheme_is_refused(self) -> None:
        """A scheme this build does not read is named in the error."""
        with pytest.raises(ConnectorError) as caught:
            profile_from_url("db2://reader@host/shop")
        assert caught.value.code == "OMNI-CON-045"
        assert "postgres" in caught.value.context["known"]
