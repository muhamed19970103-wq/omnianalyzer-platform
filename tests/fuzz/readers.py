"""Every reader the import screen can reach, behind one name.

The fuzz tests talk to the readers the engine actually uses, never to a copy:
``omni.imports.service`` dispatches to exactly these functions, so a fix here is a
fix on the screen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from omni.api import load_table
from omni.bank.read import read_statement as bank_read_statement
from omni.connectors.erp import ErpProfile, read_export
from omni.connectors.sql import SqliteConnector
from omni.dataset.frame import load_csv
from omni.extract.ocr import ocr_image
from omni.extract.pdf import open_document
from omni.imports.service import detect_kind as imports_detect_kind
from omni.imports.service import sniff_delimiter
from omni.imports.statement import read_statement_table
from omni.ingest.encoding import detect_encoding
from omni.ingest.readers import read_text_sheet, read_workbook
from omni.ingest.sniff import sniff
from omni.plugins.manifest import parse_manifest
from omni.readers.bank import (
    detect_statement_format,
    read_camt,
    read_mt940,
    read_ofx,
    read_statement_file,
)
from omni.readers.bank import read_statement_file as readers_read_statement
from omni.readers.dxf import read_dxf
from omni.readers.mail import read_eml
from omni.readers.measurement import read_measurement_csv
from omni.readers.msg import read_msg
from omni.readers.ooxml import read_document, read_docx, read_pptx
from omni.readers.structured import (
    detect_kind as structured_detect_kind,
)
from omni.readers.structured import (
    read_generic_xml,
    read_json,
    read_saft,
    read_structured,
    read_ubl,
    read_xbrl,
)
from omni.readers.tabular import parquet_schema, read_avro, read_parquet

#: The vendor profile the ERP export target reads with. A profile is data, not code, so the
#: fuzz target supplies the same shape a shipped vendor profile has.
ERP_PROFILE = ErpProfile(
    name="fuzz",
    vendor="generic",
    delimiter=",",
    encoding="utf-8",
    date_format="%d/%m/%Y",
    decimal_separator=".",
    thousands_separator=",",
    columns={"date": "Date", "account": "Account", "debit": "Debit", "credit": "Credit"},
)


def _sqlite_tables(path: Path) -> object:
    """List the tables of a SQLite file through the read-only connector."""
    with SqliteConnector(path) as connector:
        return connector.tables()


READERS: dict[str, Callable[[Path], object]] = {
    "read_workbook": read_workbook,
    "read_docx": read_docx,
    "read_pptx": read_pptx,
    "open_document": open_document,
    "open_document_encrypted": open_document,
    "parquet_schema": parquet_schema,
    "read_parquet": read_parquet,
    "read_eml": read_eml,
    "read_msg": read_msg,
    "read_json": read_json,
    "read_generic_xml": read_generic_xml,
    "read_xbrl": read_xbrl,
    "read_ubl": read_ubl,
    "read_saft": read_saft,
    "load_table": load_table,
    "sqlite_tables": _sqlite_tables,
    "read_avro": read_avro,
    "read_ofx": read_ofx,
    "read_mt940": read_mt940,
    "read_camt": read_camt,
    "read_dxf": read_dxf,
    "read_measurement_csv": read_measurement_csv,
    "read_statement": readers_read_statement,
    "read_statement_table": read_statement_table,
    "read_statement_file": read_statement_file,
    "bank_read_statement": bank_read_statement,
    "read_export": lambda path: read_export(path, ERP_PROFILE),
    "read_text_sheet": read_text_sheet,
    "read_document": read_document,
    "read_structured": read_structured,
    "ocr_image": lambda path: ocr_image(path.read_bytes()),
    "load_csv": load_csv,
    "parse_manifest": parse_manifest,
    "detect_encoding": lambda path: detect_encoding(path.read_bytes()),
    "sniff": lambda path: sniff(path.read_bytes(), filename=path.name),
    "detect_kind": imports_detect_kind,
    "structured_detect_kind": structured_detect_kind,
    "sniff_delimiter": sniff_delimiter,
    "detect_statement_format": detect_statement_format,
}

#: Parsers whose bare name is shared by two modules, keyed by where they live. The coverage test
#: matches a parser to its target through this, so two ``detect_kind`` functions are two targets.
ALIASES: dict[str, str] = {
    "imports/service.py:detect_kind": "detect_kind",
    "readers/structured.py:detect_kind": "structured_detect_kind",
}
