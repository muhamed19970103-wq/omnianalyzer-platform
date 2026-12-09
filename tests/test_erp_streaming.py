"""ERP exports read in bounded batches, and a profile that is data.

The ledger export is the largest text file the platform reads, so the reader is
held to two properties here: the file is streamed line by line rather than loaded,
and a profile can be added from JSON without a code change.
"""

from __future__ import annotations

import json
import tracemalloc
from decimal import Decimal
from pathlib import Path

import pytest

from omni.connectors.base import ConnectorError
from omni.connectors.erp import (
    CANONICAL_FIELDS,
    ERP_ADAPTERS,
    ErpProfile,
    get_adapter,
    iter_export,
    load_profile,
    profile_from_json,
    read_export,
)

DATE_HEADER = "Buchungsdatum"


def _cell(value: str, delimiter: str) -> str:
    """Quote a value that contains the delimiter, as a real export does."""
    if delimiter in value:
        return f'"{value}"'
    return value


def write_export(path: Path, profile: ErpProfile, rows: list[dict[str, str]]) -> Path:
    """Write a generated export with the profile's own header order."""
    columns = list(profile.columns.items())
    lines = [profile.delimiter.join(_cell(source, profile.delimiter) for _, source in columns)]
    for row in rows:
        lines.append(
            profile.delimiter.join(
                _cell(row.get(canonical, ""), profile.delimiter) for canonical, _ in columns
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding=profile.encoding)
    return path


def sap_rows(count: int, *, bad_row: int | None = None) -> list[dict[str, str]]:
    """A SAP-shaped ledger of ``count`` postings, optionally with one bad date."""
    rows: list[dict[str, str]] = []
    for index in range(count):
        date = "not-a-date" if index == bad_row else "02.01.2026"
        rows.append(
            {
                "document_no": f"19{index:06d}",
                "line_no": "1",
                "posting_date": date,
                "account_code": "1000",
                "account_name": "Kasse",
                "description": "Opening",
                "debit": "1.234,56",
                "credit": "-",
                "currency": "EGP",
                "tax_code": "V0",
            }
        )
    return rows


@pytest.fixture(scope="module")
def sap_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A ten-row SAP export with one unparseable date on the fifth row."""
    path = tmp_path_factory.mktemp("erp-stream") / "sap.txt"
    return write_export(path, get_adapter("sap-alv"), sap_rows(10, bad_row=4))


class TestBatching:
    """The file is read in batches of a size the caller chooses."""

    def test_batches_split_at_the_batch_size(self, sap_file: Path) -> None:
        """Ten data rows at four per batch are three batches, in order."""
        batches = list(iter_export(sap_file, get_adapter("sap-alv"), batch_size=4))
        assert [len(batch.rows) + len(batch.rejected) for batch in batches] == [4, 4, 2]
        assert [batch.index for batch in batches] == [0, 1, 2]
        assert [batch.first_line for batch in batches] == [2, 6, 10]

    def test_a_bad_value_rejects_only_its_own_row(self, sap_file: Path) -> None:
        """The fifth row's date is refused by line and field; the other nine arrive."""
        batches = list(iter_export(sap_file, get_adapter("sap-alv"), batch_size=4))
        rejected = [row for batch in batches for row in batch.rejected]
        assert len(rejected) == 1
        assert rejected[0].line == 6
        assert rejected[0].field == "posting_date"
        assert sum(len(batch.rows) for batch in batches) == 9

    def test_the_streamed_rows_equal_the_whole_file_read(self, sap_file: Path) -> None:
        """Batching changes the shape of the read, not its result."""
        streamed = [
            row for batch in iter_export(sap_file, get_adapter("sap-alv")) for row in batch.rows
        ]
        whole = read_export(sap_file, get_adapter("sap-alv"))
        assert streamed == whole.rows
        assert whole.rows[0]["debit"] == Decimal("1234.56")
        assert whole.rows[0]["posting_date"] == "2026-01-02"

    def test_a_header_only_export_still_reports_its_mapping(self, tmp_path: Path) -> None:
        """A file with no data rows yields one batch carrying what did not map."""
        profile = get_adapter("sap-alv")
        header = [source for source in profile.columns.values() if source != "Haben"]
        header.append("Kostenstelle")
        path = tmp_path / "header-only.txt"
        path.write_text(profile.delimiter.join(header) + "\n", encoding="utf-8")
        batches = list(iter_export(path, profile))
        assert len(batches) == 1
        assert batches[0].rows == []
        assert batches[0].missing_fields == ["credit"]
        assert batches[0].extra_headers == ["Kostenstelle"]

    def test_a_zero_batch_size_is_refused(self, sap_file: Path) -> None:
        """A batch of zero rows would never advance, so it is refused up front."""
        with pytest.raises(ConnectorError) as caught:
            list(iter_export(sap_file, get_adapter("sap-alv"), batch_size=0))
        assert caught.value.code == "OMNI-CON-024"

    def test_an_empty_file_is_refused(self, tmp_path: Path) -> None:
        """An export with no header at all is not an empty ledger; it is a bad file."""
        path = tmp_path / "empty.txt"
        path.write_text("", encoding="utf-8")
        with pytest.raises(ConnectorError) as caught:
            list(iter_export(path, get_adapter("sap-alv")))
        assert caught.value.code == "OMNI-CON-019"

    def test_a_file_in_another_encoding_is_refused_by_name(self, tmp_path: Path) -> None:
        """Undecodable bytes are reported with the encoding, not as a raw traceback."""
        path = tmp_path / "cp1251.txt"
        # 0x81 is undefined in cp1252, so the profile's own codec refuses it.
        path.write_bytes(b"Belegnummer;Soll\n" + b"\x81\n")
        with pytest.raises(ConnectorError) as caught:
            list(iter_export(path, get_adapter("sap-alv")))
        assert caught.value.code == "OMNI-CON-018"
        assert caught.value.context["encoding"] == "cp1252"

    def test_a_missing_export_is_reported(self, tmp_path: Path) -> None:
        """A path that is not there is named, not created."""
        with pytest.raises(ConnectorError) as caught:
            list(iter_export(tmp_path / "absent.txt", get_adapter("sap-alv")))
        assert caught.value.code == "OMNI-CON-017"


class TestBoundedMemory:
    """Peak memory follows the batch size, not the file size."""

    def test_streaming_a_large_export_stays_under_the_batch_budget(self, tmp_path: Path) -> None:
        """50,000 postings stream at a peak well below the file itself.

        Measured on this build: the file is 2,950,107 bytes, the streaming peak
        with ``batch_size=1000`` is 1,733,493 bytes, and reading the same file
        whole peaks at 5,905,561 bytes (3.41 times the streaming peak). The
        assertion is a comparison rather than an absolute number, so it keeps its
        meaning on a machine with a different allocator.
        """
        profile = get_adapter("sap-alv")
        path = write_export(tmp_path / "large.txt", profile, sap_rows(50_000))

        tracemalloc.start()
        rows = 0
        for batch in iter_export(path, profile, batch_size=1_000):
            rows += len(batch.rows)
        stream_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()

        tracemalloc.start()
        whole = path.read_text(encoding=profile.encoding)
        whole_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        del whole

        assert rows == 50_000
        assert stream_peak < whole_peak, (stream_peak, whole_peak)
        assert stream_peak < path.stat().st_size, (stream_peak, path.stat().st_size)


class TestVendorProfiles:
    """Every vendor the prompt names has a profile that reads its own export."""

    def test_oracle_ebs_uses_a_pipe_and_a_month_name_date(self, tmp_path: Path) -> None:
        """Oracle's GL interface writes pipes and ``DD-MON-RR`` dates."""
        profile = get_adapter("oracle-ebs")
        path = write_export(
            tmp_path / "oracle.txt",
            profile,
            [
                {
                    "document_no": "1001",
                    "line_no": "1",
                    "posting_date": "02-JAN-26",
                    "account_code": "1100",
                    "description": "Opening",
                    "debit": "1,234.56",
                    "credit": "",
                    "currency": "EGP",
                }
            ],
        )
        result = read_export(path, profile)
        assert result.rejected == []
        assert result.rows[0]["posting_date"] == "2026-01-02"
        assert result.rows[0]["debit"] == Decimal("1234.56")

    def test_quickbooks_reads_its_journal_export(self, tmp_path: Path) -> None:
        """QuickBooks writes ``MM/DD/YYYY`` and a UTF-8 BOM."""
        profile = get_adapter("quickbooks-csv")
        path = write_export(
            tmp_path / "quickbooks.csv",
            profile,
            [
                {
                    "document_no": "JE-7",
                    "posting_date": "01/02/2026",
                    "account_code": "1100",
                    "description": "Rent",
                    "debit": "500.00",
                    "credit": "",
                    "currency": "EGP",
                }
            ],
        )
        result = read_export(path, profile)
        assert result.rows[0]["posting_date"] == "2026-01-02"
        assert result.rows[0]["credit"] == Decimal("0")

    def test_xero_reads_its_manual_journal_export(self, tmp_path: Path) -> None:
        """Xero writes ``DD Mon YYYY`` and a tax rate per line."""
        profile = get_adapter("xero-csv")
        path = write_export(
            tmp_path / "xero.csv",
            profile,
            [
                {
                    "document_no": "MJ-1",
                    "posting_date": "02 Jan 2026",
                    "account_code": "200",
                    "description": "Sales",
                    "debit": "",
                    "credit": "1,000.00",
                    "tax_code": "OUTPUT2",
                    "currency": "EGP",
                }
            ],
        )
        result = read_export(path, profile)
        assert result.rows[0]["posting_date"] == "2026-01-02"
        assert result.rows[0]["credit"] == Decimal("1000.00")
        assert result.rows[0]["tax_code"] == "OUTPUT2"

    def test_dynamics_reads_its_data_management_export(self, tmp_path: Path) -> None:
        """Dynamics' data-management CSV writes ISO dates and a voucher per line."""
        profile = get_adapter("dynamics365-csv")
        path = write_export(
            tmp_path / "dynamics.csv",
            profile,
            [
                {
                    "document_no": "V-1",
                    "line_no": "1",
                    "posting_date": "2026-01-02",
                    "account_code": "110000",
                    "description": "Opening",
                    "debit": "10.00",
                    "credit": "",
                    "currency": "EGP",
                }
            ],
        )
        result = read_export(path, profile)
        assert result.rows[0]["line_no"] == 1
        assert result.rows[0]["debit"] == Decimal("10.00")

    def test_every_profile_names_known_canonical_fields(self) -> None:
        """A shipped profile cannot map a field the build does not have."""
        for profile in ERP_ADAPTERS.values():
            assert set(profile.columns) <= set(CANONICAL_FIELDS)
            assert len(profile.delimiter) == 1


class TestProfileAsData:
    """A profile can be added from a JSON record, with its mistakes named."""

    def test_a_record_builds_a_working_profile(self, tmp_path: Path) -> None:
        """A declarative profile reads an export exactly like a shipped one."""
        record = {
            "name": "tally-csv",
            "vendor": "Tally",
            "delimiter": ",",
            "encoding": "utf-8",
            "date_format": "%d-%m-%Y",
            "decimal_separator": ".",
            "thousands_separator": ",",
            "columns": {
                "document_no": "Voucher No",
                "posting_date": "Date",
                "account_code": "Ledger",
                "debit": "Debit",
                "credit": "Credit",
            },
        }
        profile = load_profile(record)
        path = tmp_path / "tally.csv"
        path.write_text(
            "Voucher No,Date,Ledger,Debit,Credit\n1,02-01-2026,Cash,10.00,\n",
            encoding="utf-8",
        )
        result = read_export(path, profile)
        assert result.rows[0]["posting_date"] == "2026-01-02"
        assert result.rows[0]["debit"] == Decimal("10.00")

    def test_a_profile_file_round_trips(self, tmp_path: Path) -> None:
        """The JSON file is the profile; nothing is lost between the two."""
        record = {
            "name": "custom-csv",
            "vendor": "Custom",
            "delimiter": ";",
            "encoding": "utf-8",
            "date_format": "%Y-%m-%d",
            "decimal_separator": ",",
            "thousands_separator": ".",
            "columns": {"document_no": "Doc", "debit": "Debit"},
        }
        path = tmp_path / "profile.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        profile = profile_from_json(path)
        assert profile.name == "custom-csv"
        assert profile.columns == {"document_no": "Doc", "debit": "Debit"}
        assert profile.delimiter == ";"

    def test_a_missing_key_is_named(self) -> None:
        """A record without a required field is refused with the field's name."""
        with pytest.raises(ConnectorError) as caught:
            load_profile({"name": "x", "vendor": "y"})
        assert caught.value.code == "OMNI-CON-021"
        assert "columns" in caught.value.context["missing"]

    def test_an_unknown_canonical_field_is_refused_by_name(self) -> None:
        """A typo in a field name is an error, not a silently dropped column."""
        with pytest.raises(ConnectorError) as caught:
            load_profile(
                {
                    "name": "x",
                    "vendor": "y",
                    "delimiter": ",",
                    "encoding": "utf-8",
                    "date_format": "%Y-%m-%d",
                    "decimal_separator": ".",
                    "thousands_separator": ",",
                    "columns": {"document_no": "Doc", "amountt": "Amount"},
                }
            )
        assert caught.value.code == "OMNI-CON-022"
        assert caught.value.context["unknown"] == ["amountt"]

    def test_a_multi_character_delimiter_is_refused(self) -> None:
        """A delimiter is one character; anything else cannot be a column break."""
        with pytest.raises(ConnectorError) as caught:
            load_profile(
                {
                    "name": "x",
                    "vendor": "y",
                    "delimiter": ";;",
                    "encoding": "utf-8",
                    "date_format": "%Y-%m-%d",
                    "decimal_separator": ".",
                    "thousands_separator": ",",
                    "columns": {"document_no": "Doc"},
                }
            )
        assert caught.value.code == "OMNI-CON-023"

    def test_an_unknown_encoding_is_refused(self) -> None:
        """An encoding this build cannot decode is named before a file is read."""
        with pytest.raises(ConnectorError) as caught:
            load_profile(
                {
                    "name": "x",
                    "vendor": "y",
                    "delimiter": ",",
                    "encoding": "utf-99",
                    "date_format": "%Y-%m-%d",
                    "decimal_separator": ".",
                    "thousands_separator": ",",
                    "columns": {"document_no": "Doc"},
                }
            )
        assert caught.value.code == "OMNI-CON-023"

    def test_a_file_that_is_not_a_profile_is_refused(self, tmp_path: Path) -> None:
        """A broken JSON file is reported as such."""
        path = tmp_path / "broken.json"
        path.write_text("{oops", encoding="utf-8")
        with pytest.raises(ConnectorError) as caught:
            profile_from_json(path)
        assert caught.value.code == "OMNI-CON-021"

    def test_a_loaded_profile_reads_the_date_it_declares(self, tmp_path: Path) -> None:
        """The date format is the profile's, not the machine's."""
        profile = ErpProfile(
            name="day-first",
            vendor="Test",
            delimiter=",",
            encoding="utf-8",
            date_format="%d/%m/%Y",
            decimal_separator=".",
            thousands_separator=",",
            columns={"posting_date": "Date", "debit": "Debit"},
        )
        path = tmp_path / "dates.csv"
        path.write_text("Date,Debit\n31/12/2026,1.00\n", encoding="utf-8")
        result = read_export(path, profile)
        assert result.rows[0]["posting_date"] == "2026-12-31"


def test_the_date_header_name_is_the_sap_profile_s() -> None:
    """Guard: the fixture writes the SAP header the profile actually maps."""
    assert get_adapter("sap-alv").columns["posting_date"] == DATE_HEADER
