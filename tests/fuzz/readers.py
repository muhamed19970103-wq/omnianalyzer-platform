"""Every reader the import screen can reach, behind one name.

The fuzz tests talk to the readers the engine actually uses, never to a copy:
``omni.imports.service`` dispatches to exactly these functions, so a fix here is a
fix on the screen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from omni.api import load_table
from omni.connectors.sql import SqliteConnector
from omni.extract.pdf import open_document
from omni.ingest.readers import read_workbook
from omni.readers.mail import read_eml
from omni.readers.msg import read_msg
from omni.readers.ooxml import read_docx, read_pptx
from omni.readers.structured import (
    read_generic_xml,
    read_json,
    read_saft,
    read_ubl,
    read_xbrl,
)
from omni.readers.tabular import parquet_schema, read_parquet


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
}
