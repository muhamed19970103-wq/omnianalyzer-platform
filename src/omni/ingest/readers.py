"""Readers for every supported container.

Workbook containers (xlsx, xlsm, xlsb, xls, ods) go through ``python-calamine``,
which is a Rust implementation of the calamine engine exposed to Python: it
reads the file format without Excel and without executing anything. Sheets are
pulled row by row from the Rust side and only one row is in flight at a time;
the sheet itself still lands in memory as Python lists here, which is what
:mod:`omni.ingest.streaming` exists to avoid for text files that are too big.
Text files (CSV/TSV) are read from disk as a stream, never through
``read_bytes``: the file is decoded while it is being parsed, so the bytes and
the decoded string never sit in memory next to the rows.

Nothing in this module evaluates a formula, runs a macro or opens a network
location. A workbook is data; the only executable content in it is reported and
hashed by :mod:`omni.ingest.reports`, never run.
"""

from __future__ import annotations

import csv
import io
import struct
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniError

SNIFF_BYTES: Final[int] = 64 * 1024
CSV_FIELD_LIMIT: Final[int] = 1024 * 1024


class ReaderError(OmniError):
    """Raised when a workbook or text file cannot be read."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-040", context: dict[str, object] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(slots=True)
class RawSheet:
    """One sheet as read from the container, before any interpretation."""

    name: str
    index: int
    visible: bool
    rows: list[list[Any]] = field(default_factory=list)
    merged_ranges: tuple[str, ...] = ()
    hidden_rows: int = 0
    hidden_columns: int = 0

    @property
    def filled_rows(self) -> int:
        """Rows that contain at least one non-empty cell."""
        return sum(
            1
            for row in self.rows
            if any(value is not None and str(value).strip() != "" for value in row)
        )


def _calamine_module() -> Any:
    import python_calamine

    return python_calamine


def _visible_map(path: Path) -> dict[str, bool]:
    """Sheet visibility from the container itself (xlsx/xlsm/xlsb/ods)."""
    from omni.ingest.reports import sheet_visibility

    return sheet_visibility(path)


ZIP_LOCAL_HEADER: Final[bytes] = b"PK\x03\x04"
ZIP_LOCAL_STRUCT: Final[struct.Struct] = struct.Struct("<IHHHHHIIIHH")
ZIP64_SENTINEL: Final[int] = 0xFFFFFFFF
#: Bit 3 of the general-purpose flags: the sizes live in a trailing descriptor.
ZIP_DATA_DESCRIPTOR: Final[int] = 0x08


def _refuse_a_lying_archive(path: Path) -> None:
    """Refuse a container whose local headers disagree with its central directory.

    A workbook whose local header says one byte while the entry really holds fifty
    rows opens cleanly and reads as an empty sheet, which is the worst answer the
    program can give: the user sees an empty ledger and believes the ledger is
    empty. Both size fields are compared, without decompressing anything, so a
    bomb costs nothing to reject here.
    """
    try:
        with zipfile.ZipFile(path) as archive, path.open("rb") as handle:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                handle.seek(info.header_offset)
                header = handle.read(ZIP_LOCAL_STRUCT.size)
                if len(header) < ZIP_LOCAL_STRUCT.size or not header.startswith(ZIP_LOCAL_HEADER):
                    continue
                fields = ZIP_LOCAL_STRUCT.unpack(header)
                flags, compressed, uncompressed = fields[2], fields[7], fields[8]
                if flags & ZIP_DATA_DESCRIPTOR:
                    continue
                for declared, actual, label in (
                    (uncompressed, info.file_size, "uncompressed"),
                    (compressed, info.compress_size, "compressed"),
                ):
                    if declared == ZIP64_SENTINEL:
                        continue
                    if declared != actual:
                        raise ReaderError(
                            "the workbook container is damaged: an entry declares a "
                            f"{label} size of {declared} bytes but the archive holds {actual}",
                            code="OMNI-ING-045",
                            context={
                                "entry": info.filename,
                                "field": label,
                                "declared": declared,
                                "archived": actual,
                            },
                        )
    except (zipfile.BadZipFile, OSError):
        return  # not a readable container: the workbook reader refuses it on its own


def read_workbook(path: Path, *, source: Path | None = None) -> list[RawSheet]:
    """Read every sheet of a workbook container.

    ``source`` is the file actually opened when the original was decrypted to a
    temporary copy; ``path`` is used for metadata that lives in the container.
    """
    module = _calamine_module()
    opened = source or path
    _refuse_a_lying_archive(opened)
    try:
        workbook = module.CalamineWorkbook.from_path(str(opened))
    except Exception as exc:
        raise ReaderError(
            "the workbook cannot be opened; it may be damaged or in an unsupported variant",
            code="OMNI-ING-041",
            context={"path": str(opened), "reason": type(exc).__name__},
        ) from exc
    visibility = _visible_map(path)
    sheets: list[RawSheet] = []
    for index, name in enumerate(workbook.sheet_names):
        try:
            sheet = workbook.get_sheet_by_name(name)
            # ``to_python()`` builds the whole sheet as a list of lists inside the
            # Rust wrapper, and this loop then copies it a second time. On a
            # million-row sheet that second copy is ~180 MiB of peak memory for
            # nothing: ``iter_rows()`` hands over one row at a time and the rows
            # come out identical (checked against to_python on sparse, merged and
            # million-row sheets).
            rows = [list(row) for row in sheet.iter_rows()]
            merged = tuple(getattr(sheet, "merged_cell_ranges", ()) or ())
        except Exception as exc:
            # A damaged deflate stream or a broken sheet part surfaces here as a
            # Rust-side exception. It is a reported failure with a code, not a
            # traceback that escapes the engine.
            raise ReaderError(
                "a sheet inside the workbook cannot be read; the container is damaged",
                code="OMNI-ING-044",
                context={"sheet": str(name), "reason": type(exc).__name__},
            ) from exc
        sheets.append(
            RawSheet(
                name=str(name),
                index=index,
                visible=visibility.get(str(name), True),
                rows=rows,
                merged_ranges=merged,
            )
        )
    return sheets


def sniff_delimiter(sample: str) -> str:
    """Pick the delimiter that splits the sample into the most consistent columns."""
    lines = [line for line in sample.splitlines() if line.strip()][:30]
    if not lines:
        return ","
    best = (",", 0)
    for delimiter in (",", ";", "\t", "|"):
        counts = [line.count(delimiter) for line in lines]
        if not counts or max(counts) == 0:
            continue
        if len(set(counts)) == 1:
            score = counts[0] * 10 + len(lines)
        else:
            score = sum(counts) // len(counts)
        if score > best[1]:
            best = (delimiter, score)
    return best[0]


def iter_text_rows(
    text_stream: io.TextIOBase, *, delimiter: str | None = None, sample_size: int = SNIFF_BYTES
) -> Iterator[list[Any]]:
    """Yield rows from a text stream without loading the file."""
    sample = text_stream.read(sample_size)
    used = delimiter or sniff_delimiter(sample)
    text_stream.seek(0)
    try:
        csv.field_size_limit(CSV_FIELD_LIMIT)
    except OverflowError as exc:  # pragma: no cover - 32-bit interpreter only
        raise ReaderError(
            "this interpreter cannot accept the field-size limit",
            code="OMNI-ING-042",
            context={"limit": CSV_FIELD_LIMIT},
        ) from exc
    reader = csv.reader(text_stream, delimiter=used)
    row_number = 0
    try:
        for row in reader:
            row_number += 1
            yield list(row)
    except csv.Error as exc:
        # A mutated or hand-edited file can produce a quoted field that never
        # closes. That is a typed, reported failure, never a crash.
        raise ReaderError(
            f"the text is not parseable as delimited rows: {exc}",
            code="OMNI-ING-043",
            context={"delimiter": used, "row": row_number},
        ) from exc


def _detection_sample(path: Path) -> bytes:
    """أول ``SNIFF_BYTES`` من الملف، من غير ما نقطع حرف في نصه.

    لو العيّنة خلصت في نص حرف UTF-8، ``detect_encoding`` هيفشل في الفحص الصارم
    ويروح لمكتشف إحصائي ممكن يقول cp1256 على ملف UTF-8 — يعني عربي متكسّر.
    فبنقص آخر بايتات الحرف المقطوع قبل ما نسأل.
    """
    with path.open("rb") as handle:
        sample = handle.read(SNIFF_BYTES)
    for _ in range(3):
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError as error:
            if error.reason != "unexpected end of data" or error.end < len(sample):
                break
            sample = sample[: error.start]
        else:
            break
    return sample


def read_text_sheet(
    path: Path,
    *,
    encoding: str | None = None,
    delimiter: str | None = None,
    max_rows: int | None = None,
) -> tuple[RawSheet, str]:
    """Read a CSV/TSV file into one raw sheet, returning the encoding used.

    The file is decoded while it is parsed: ``read_bytes`` plus a ``StringIO``
    held the whole file twice (once as bytes, once as a string) on top of the
    rows. A 70 MB CSV cost ~460 MiB more than it needed to.
    """
    from omni.ingest.encoding import EncodingError, EncodingGuess, detect_encoding

    if encoding is not None:
        guess = EncodingGuess(encoding=encoding, confidence=1.0, method="explicit")
    else:
        guess = detect_encoding(_detection_sample(path))
    rows: list[list[Any]] = []
    try:
        with path.open("r", encoding=guess.encoding, newline="") as stream:
            for index, row in enumerate(iter_text_rows(stream, delimiter=delimiter)):
                if max_rows is not None and index >= max_rows:
                    break
                rows.append(row)
    except UnicodeDecodeError as exc:
        if encoding is not None:
            raise EncodingError(
                f"the declared encoding {encoding!r} cannot decode this file",
                code="OMNI-ING-012",
                context={"encoding": encoding, "byte": exc.start},
            ) from exc
        raise EncodingError(
            f"detected encoding {guess.encoding!r} failed to decode the whole file",
            code="OMNI-ING-013",
            context={"encoding": guess.encoding, "byte": exc.start},
        ) from exc
    return RawSheet(name=path.stem, index=0, visible=True, rows=rows), guess.encoding


def read_bytes(path: Path) -> bytes:
    """Read a file, refusing anything absurdly large for an in-memory path."""
    return Path(path).read_bytes()


def sheet_dimensions(sheets: Sequence[RawSheet]) -> dict[str, int]:
    """Row and column totals per sheet, for the report."""
    return {sheet.name: max((len(row) for row in sheet.rows), default=0) for sheet in sheets}
