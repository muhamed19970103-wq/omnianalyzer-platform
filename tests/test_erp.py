"""Tests for the ERP export adapters."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_erp
from omni.connectors.base import ConnectorError
from omni.connectors.erp import (
    ERP_ADAPTERS,
    ErpProfile,
    get_adapter,
    parse_amount,
    parse_date,
    read_export,
    register_adapter,
)


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Corpus."""
    return corpus_erp.build(tmp_path_factory.mktemp("erp"))


class TestProfiles:
    """TestProfiles."""

    def test_every_erp_vendor_in_the_prompt_is_registered(self) -> None:
        """Every vendor the prompt names has an adapter, plus NetSuite."""
        expected = {
            "sap-alv",
            "oracle-ebs",
            "odoo-csv",
            "quickbooks-csv",
            "xero-csv",
            "dynamics365-csv",
        }
        assert expected <= set(ERP_ADAPTERS)
        vendors = {profile.vendor.split()[0].lower() for profile in ERP_ADAPTERS.values()}
        assert {"sap", "oracle", "odoo", "quickbooks", "xero", "microsoft"} <= vendors

    def test_unknown_adapter_is_reported(self) -> None:
        """Unknown adapter is reported."""
        with pytest.raises(ConnectorError) as error:
            get_adapter("sap-nowhere")
        assert error.value.code == "OMNI-CON-014"
        assert "sap-alv" in error.value.context["known"]

    def test_duplicate_registration_is_refused(self) -> None:
        """Duplicate registration is refused."""
        with pytest.raises(ConnectorError) as error:
            register_adapter(
                ErpProfile(
                    name="sap-alv",
                    vendor="x",
                    delimiter=";",
                    encoding="utf-8",
                    date_format="%Y-%m-%d",
                    decimal_separator=".",
                    thousands_separator="",
                    columns={},
                )
            )
        assert error.value.code == "OMNI-CON-013"


class TestAmounts:
    """TestAmounts."""

    def test_comma_decimal_with_dots_as_thousands(self) -> None:
        """Comma decimal with dots as thousands."""
        profile = get_adapter("sap-alv")
        assert parse_amount("1.234,56", profile) == Decimal("1234.56")
        assert parse_amount("500,00", profile) == Decimal("500.00")

    def test_comma_thousands_with_dot_decimal(self) -> None:
        """Comma thousands with dot decimal."""
        profile = get_adapter("netsuite-csv")
        assert parse_amount("1,234.56", profile) == Decimal("1234.56")

    def test_parentheses_and_trailing_minus_are_negative(self) -> None:
        """Parentheses and trailing minus are negative."""
        profile = get_adapter("odoo-csv")
        assert parse_amount("(1234.56)", profile) == Decimal("-1234.56")
        assert parse_amount("1234.56-", profile) == Decimal("-1234.56")

    def test_a_bad_amount_is_refused(self) -> None:
        """A bad amount is refused."""
        with pytest.raises(ConnectorError) as error:
            parse_amount("abc", get_adapter("sap-alv"))
        assert error.value.code == "OMNI-CON-015"


class TestDates:
    """TestDates."""

    def test_each_profile_format(self) -> None:
        """Each profile format."""
        assert parse_date("02.01.2026", get_adapter("sap-alv")) == "2026-01-02"
        assert parse_date("01/02/2026", get_adapter("netsuite-csv")) == "2026-01-02"
        assert parse_date("2026-01-02", get_adapter("odoo-csv")) == "2026-01-02"

    def test_a_bad_date_is_refused(self) -> None:
        """A bad date is refused."""
        with pytest.raises(ConnectorError) as error:
            parse_date("2026-01-02", get_adapter("sap-alv"))
        assert error.value.code == "OMNI-CON-016"


class TestSapExport:
    """TestSapExport."""

    def test_rows_are_mapped_and_typed(self, corpus: dict[str, Path]) -> None:
        """Rows are mapped and typed."""
        result = read_export(corpus["sap"], get_adapter("sap-alv"))
        assert len(result.rows) == 2
        row = result.rows[0]
        assert row["document_no"] == "5100001"
        assert row["posting_date"] == "2026-01-02"
        assert row["debit"] == Decimal("1234.56")
        assert row["credit"] == Decimal("0")
        assert row["currency"] == "EGP"

    def test_the_broken_row_is_rejected_not_coerced(self, corpus: dict[str, Path]) -> None:
        """The broken row is rejected not coerced."""
        result = read_export(corpus["sap"], get_adapter("sap-alv"))
        assert len(result.rejected) == 1
        assert result.rejected[0].line == 4
        assert result.rejected[0].field == "debit"
        assert "not a number" in result.rejected[0].reason

    def test_a_dash_is_a_zero_on_that_side(self, corpus: dict[str, Path]) -> None:
        """A dash is a zero on that side."""
        result = read_export(corpus["sap"], get_adapter("sap-alv"))
        assert result.rows[1]["debit"] == Decimal("0")
        assert result.rows[1]["credit"] == Decimal("500.00")

    def test_totals(self, corpus: dict[str, Path]) -> None:
        """Totals."""
        result = read_export(corpus["sap"], get_adapter("sap-alv"))
        assert result.totals()["debit"] == Decimal("1234.56")
        assert result.totals()["credit"] == Decimal("500.00")

    def test_nothing_is_unmapped(self, corpus: dict[str, Path]) -> None:
        """Nothing is unmapped."""
        result = read_export(corpus["sap"], get_adapter("sap-alv"))
        assert result.missing_fields == []
        assert result.extra_headers == []


class TestHeaderDrift:
    """TestHeaderDrift."""

    def test_missing_and_extra_headers_are_named(self, corpus: dict[str, Path]) -> None:
        """Missing and extra headers are named."""
        result = read_export(corpus["sap_drift"], get_adapter("sap-alv"))
        assert "credit" in result.missing_fields
        assert "Unbekannt" in result.extra_headers
        assert result.rows[0]["debit"] == Decimal("1234.56")


class TestOtherVendors:
    """TestOtherVendors."""

    def test_netsuite(self, corpus: dict[str, Path]) -> None:
        """Netsuite."""
        result = read_export(corpus["netsuite"], get_adapter("netsuite-csv"))
        assert len(result.rows) == 2
        assert result.rows[0]["debit"] == Decimal("1234.56")
        assert result.rows[1]["credit"] == Decimal("500.00")

    def test_odoo(self, corpus: dict[str, Path]) -> None:
        """Odoo."""
        result = read_export(corpus["odoo"], get_adapter("odoo-csv"))
        assert result.rows[0]["amount"] == Decimal("1234.56")
        assert result.rows[0]["line_no"] == 1


class TestReadOnly:
    """TestReadOnly."""

    def test_the_export_is_opened_once_and_only_for_reading(
        self, corpus: dict[str, Path], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The export is opened once, for reading, and never for writing."""
        modes: list[str] = []
        original = Path.open

        def recording_open(self: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
            """Recording open."""
            modes.append(mode)
            return original(self, mode, *args, **kwargs)

        monkeypatch.setattr(Path, "open", recording_open)
        read_export(corpus["sap"], get_adapter("sap-alv"))
        assert modes == ["r"]
        assert not any(flag in modes[0] for flag in ("w", "a", "x", "+"))
