"""Safety reports: hidden content, macros, external links, formulas, defined names.

Everything here reads the container's XML parts and never evaluates anything.
Macro payloads are hashed and reported; they are never loaded as code, and the
test suite proves that by checking the payload never runs (see
``tests/test_ingest_corpus.py``).
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from defusedxml import ElementTree  # hardened parser: containers are untrusted
from defusedxml.common import DefusedXmlException

from omni.core.exceptions import OmniError
from omni.ingest.models import MacroReport


def _hostile_part(exc: Exception) -> OmniError:
    """Refuse a container whose part carries a DTD, an entity or an external reference.

    ``defusedxml`` blocks the expansion, which is why nothing dangerous happens,
    but the block itself is the answer: a workbook asking for an entity is not a
    workbook this reader will read. Tolerating it silently would mean a hostile
    file loads while its metadata is quietly dropped.
    """
    return OmniError(
        "the workbook is refused: one of its parts declares a document type or an entity",
        code="OMNI-ING-046",
        context={"reason": type(exc).__name__},
    )


NS_MAIN: Final[str] = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_REL: Final[str] = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_PKG_REL: Final[str] = "{http://schemas.openxmlformats.org/package/2006/relationships}"
NS_ODS_TABLE: Final[str] = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"


class ReportError(OmniError):
    """Raised when a safety report cannot be produced from a damaged container."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-060", context: dict[str, object] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class FormulaCell:
    """A formula cell as stored in the container, with its cached value."""

    sheet: str
    row: int
    column: int
    formula: str
    cached: Any


def _read_part(archive: zipfile.ZipFile, name: str) -> bytes:
    """Read one part, refusing to certify a file whose parts cannot be read.

    The zip index can be intact while a member's deflate stream is damaged, and
    the failure only shows up at read time. Returning an empty report there
    would tell the user "no hidden sheets, no macros" about a file nobody could
    actually inspect, so the ingest stops with a typed error instead.
    """
    try:
        return archive.read(name)
    except Exception as exc:
        raise ReportError(
            f"the container part {name!r} is damaged; the safety report cannot be produced",
            code="OMNI-ING-060",
            context={"part": name, "reason": type(exc).__name__},
        ) from exc


def _zip(path: Path) -> zipfile.ZipFile | None:
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, ValueError):
        return None


def sheet_visibility(path: Path) -> dict[str, bool]:
    """Visibility of every sheet, read from the container metadata."""
    archive = _zip(path)
    if archive is None:
        return {}
    with archive:
        names = set(archive.namelist())
        if "xl/workbook.xml" in names:
            try:
                root = ElementTree.fromstring(_read_part(archive, "xl/workbook.xml"))
            except ElementTree.ParseError:
                return {}
            except DefusedXmlException as exc:
                raise _hostile_part(exc) from exc
            result: dict[str, bool] = {}
            for sheet in root.iter(f"{NS_MAIN}sheet"):
                state = (sheet.get("state") or "visible").lower()
                result[sheet.get("name", "")] = state == "visible"
            return result
        if "content.xml" in names:
            try:
                root = ElementTree.fromstring(_read_part(archive, "content.xml"))
            except ElementTree.ParseError:
                return {}
            except DefusedXmlException as exc:
                raise _hostile_part(exc) from exc
            result = {}
            for table in root.iter(f"{NS_ODS_TABLE}table"):
                visibility = table.get(f"{NS_ODS_TABLE}visibility", "visible")
                result[table.get(f"{NS_ODS_TABLE}name", "")] = visibility == "visible"
            return result
    return {}


def hidden_content_known(path: Path) -> bool:
    """هل الصيغة دي ممكن تتفحص للمحتوى المخفي.

    الأوراق والصفوف والأعمدة المخفية والروابط الخارجية بتتقرا من أجزاء XML جوه
    ملف ZIP (xlsx/xlsm). الصيغة القديمة `.xls` حاوية OLE مش ZIP، فالدوال دي
    بترجّع صفر — والتقرير كان بيقول «أوراق 0، صفوف 0، أعمدة 0» على ملف اتقرا
    11 صف، يعني كدبة. الصفر هنا «مش معروف»، مش «مفيش».
    """
    return _zip(path) is not None


def hidden_sheets(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split hidden sheets into plain hidden and very-hidden."""
    archive = _zip(path)
    if archive is None:
        return (), ()
    with archive:
        if "xl/workbook.xml" not in archive.namelist():
            return (), ()
        try:
            root = ElementTree.fromstring(_read_part(archive, "xl/workbook.xml"))
        except ElementTree.ParseError:
            return (), ()
        except DefusedXmlException as exc:
            raise _hostile_part(exc) from exc
    hidden: list[str] = []
    very_hidden: list[str] = []
    for sheet in root.iter(f"{NS_MAIN}sheet"):
        state = (sheet.get("state") or "visible").lower()
        name = sheet.get("name", "")
        if state == "hidden":
            hidden.append(name)
        elif state == "veryhidden":
            very_hidden.append(name)
    return tuple(hidden), tuple(very_hidden)


def hidden_rows_and_columns(path: Path) -> tuple[int, int]:
    """Count hidden rows and hidden column definitions across all worksheets."""
    archive = _zip(path)
    if archive is None:
        return 0, 0
    rows = 0
    columns = 0
    with archive:
        for name in archive.namelist():
            if not (name.startswith("xl/worksheets/") and name.endswith(".xml")):
                continue
            try:
                root = ElementTree.fromstring(_read_part(archive, name))
            except ElementTree.ParseError:
                continue
            except DefusedXmlException as exc:
                raise _hostile_part(exc) from exc
            for row in root.iter(f"{NS_MAIN}row"):
                if str(row.get("hidden", "0")) in {"1", "true"}:
                    rows += 1
            for col in root.iter(f"{NS_MAIN}col"):
                if str(col.get("hidden", "0")) in {"1", "true"}:
                    columns += 1
    return rows, columns


def defined_names(path: Path) -> tuple[str, ...]:
    """Defined names in the workbook."""
    archive = _zip(path)
    if archive is None:
        return ()
    with archive:
        if "xl/workbook.xml" not in archive.namelist():
            return ()
        try:
            root = ElementTree.fromstring(_read_part(archive, "xl/workbook.xml"))
        except ElementTree.ParseError:
            return ()
        except DefusedXmlException as exc:
            raise _hostile_part(exc) from exc
    return tuple(
        entry.get("name", "") for entry in root.iter(f"{NS_MAIN}definedName") if entry.get("name")
    )


def external_links(path: Path) -> tuple[str, ...]:
    """External workbook links, as recorded in the relationship parts.

    Empty means "none recorded in the parts I can read", **not** "none exist":
    an OLE `.xls` has no relationship parts at all. A caller that prints a count
    asks :func:`hidden_content_known` first and says «مش معروف» when it is false.
    """
    archive = _zip(path)
    if archive is None:
        return ()
    targets: list[str] = []
    with archive:
        for name in archive.namelist():
            if not (name.startswith("xl/externalLinks/_rels/") and name.endswith(".rels")):
                continue
            try:
                root = ElementTree.fromstring(_read_part(archive, name))
            except ElementTree.ParseError:
                continue
            except DefusedXmlException as exc:
                raise _hostile_part(exc) from exc
            for relationship in root.iter(f"{NS_PKG_REL}Relationship"):
                target = relationship.get("Target")
                if target:
                    targets.append(target)
    return tuple(sorted(set(targets)))


def macro_report(path: Path, data: bytes | None = None) -> MacroReport:
    """Report macro payloads by name and hash. Nothing is executed.

    ``present=False`` is «مفيش في الأجزاء اللي قريتها», مش «مفيش خالص»: ملف OLE
    ممكن يكون فيه `vbaProject` ومش مقروء، و``olefile`` ممكن يكون مش متاح. اللي
    بيطبع «لا» لازم يسأل :func:`hidden_content_known` الأول.
    """
    archive = _zip(path)
    parts: list[str] = []
    digests: list[str] = []
    if archive is not None:
        with archive:
            for name in archive.namelist():
                if "vbaProject" in name:
                    payload = _read_part(archive, name)
                    parts.append(name)
                    digests.append(hashlib.sha256(payload).hexdigest())
    elif data is not None and data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        try:
            import olefile

            with olefile.OleFileIO(io.BytesIO(data)) as ole:
                for entry in ole.listdir():
                    joined = "/".join(entry)
                    if "VBA" in joined or "Macros" in joined:
                        parts.append(joined)
                        payload = ole.openstream(entry).read()
                        digests.append(hashlib.sha256(payload).hexdigest())
        except Exception:
            pass
    return MacroReport(
        present=bool(parts), parts=tuple(parts), payload_sha256=tuple(digests), executed=False
    )


def _sheet_targets(archive: zipfile.ZipFile) -> dict[str, str]:
    """Map sheet name to worksheet part path."""
    targets: dict[str, str] = {}
    if "xl/workbook.xml" not in archive.namelist():
        return targets
    try:
        workbook = ElementTree.fromstring(_read_part(archive, "xl/workbook.xml"))
    except ElementTree.ParseError:
        return targets
    except DefusedXmlException as exc:
        raise _hostile_part(exc) from exc
    relationships: dict[str, str] = {}
    rels_name = "xl/_rels/workbook.xml.rels"
    if rels_name in archive.namelist():
        try:
            rels = ElementTree.fromstring(_read_part(archive, rels_name))
        except ElementTree.ParseError:
            rels = None
        except DefusedXmlException as exc:
            raise _hostile_part(exc) from exc
        if rels is not None:
            for relationship in rels.iter(f"{NS_PKG_REL}Relationship"):
                target = relationship.get("Target", "")
                if target:
                    # OOXML allows both "worksheets/sheet1.xml" and
                    # "/xl/worksheets/sheet1.xml"; normalise both to a zip path.
                    if target.startswith("/"):
                        resolved = target.lstrip("/")
                    else:
                        resolved = posixpath.join("xl", target)
                    relationships[relationship.get("Id", "")] = posixpath.normpath(resolved)
    for sheet in workbook.iter(f"{NS_MAIN}sheet"):
        rel_id = sheet.get(f"{NS_REL}id", "")
        if rel_id in relationships:
            targets[sheet.get("name", "")] = relationships[rel_id]
    return targets


def formula_cells(path: Path) -> tuple[FormulaCell, ...]:
    """Every formula cell with its cached value, for xlsx/xlsm containers."""
    archive = _zip(path)
    if archive is None:
        return ()
    cells: list[FormulaCell] = []
    with archive:
        for sheet_name, part in _sheet_targets(archive).items():
            if part not in archive.namelist():
                continue
            try:
                root = ElementTree.fromstring(_read_part(archive, part))
            except ElementTree.ParseError:
                continue
            except DefusedXmlException as exc:
                raise _hostile_part(exc) from exc
            for cell in root.iter(f"{NS_MAIN}c"):
                formula = cell.find(f"{NS_MAIN}f")
                if formula is None or not (formula.text or "").strip():
                    continue
                row, column = _ref_to_row_col(cell.get("r", ""))
                value = cell.find(f"{NS_MAIN}v")
                cached: Any = value.text if value is not None else None
                cells.append(
                    FormulaCell(
                        sheet=sheet_name,
                        row=row,
                        column=column,
                        formula=str(formula.text),
                        cached=cached,
                    )
                )
    return tuple(cells)


def _ref_to_row_col(reference: str) -> tuple[int, int]:
    letters = "".join(char for char in reference if char.isalpha())
    digits = "".join(char for char in reference if char.isdigit())
    column = 0
    for char in letters:
        column = column * 26 + (ord(char.upper()) - ord("A") + 1)
    return (int(digits) - 1 if digits else 0, column - 1)
