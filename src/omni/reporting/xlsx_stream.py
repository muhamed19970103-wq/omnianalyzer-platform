"""Backwards-compatible home for the streaming workbook writer.

The writer itself lives in :mod:`omni.storage.xlsx_stream`: it writes a query's
rows straight to a file in constant memory, which is storage work, and the
interface layer is allowed to reach storage but not the reporting layer. This
module stays so existing imports keep working.
"""

from __future__ import annotations

from omni.storage.xlsx_stream import (
    EXCEL_MAX_ROWS,
    ExportError,
    ExportResult,
    export_query,
    export_rows,
)

__all__ = ["EXCEL_MAX_ROWS", "ExportError", "ExportResult", "export_query", "export_rows"]
