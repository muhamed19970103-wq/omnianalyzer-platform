"""Read DOCX and PPTX from their OOXML parts.

A Word file is a zip of XML parts, and the parts that matter here are the ones a
convenience library hides: `w:ins` and `w:del` carry tracked insertions and
deletions, `word/comments.xml` carries the comments, and a comment reference in
the body says which run it sits on. Reading the parts directly keeps every one of
those visible and keeps the reader dependency-free.

PowerPoint has no tracked changes in the format itself: a PPTX carries slides,
tables, text and comments, and nothing equivalent to `w:ins`/`w:del`. This module
reports that plainly instead of inventing a change log.
"""

from __future__ import annotations

import hashlib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from defusedxml import ElementTree

from omni.core.exceptions import OmniError
from omni.readers import isolate
from omni.readers.bounds import expansion_problem

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


class ReaderError(OmniError):
    """Raised when a document cannot be opened or is not the format it claims."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RDR-010", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class Run:
    """One run of text, and whether a change marker surrounds it."""

    text: str
    change: str = "none"


@dataclass(frozen=True, slots=True)
class Paragraph:
    """A paragraph, its runs, and the change markers it carries."""

    index: int
    text: str
    runs: tuple[Run, ...] = ()
    style: str = ""

    @property
    def inserted(self) -> int:
        """How many runs were tracked as insertions."""
        return sum(1 for run in self.runs if run.change == "inserted")

    @property
    def deleted(self) -> int:
        """How many runs were tracked as deletions."""
        return sum(1 for run in self.runs if run.change == "deleted")


@dataclass(frozen=True, slots=True)
class TableBlock:
    """A table, its cells, and the shape it was drawn with."""

    index: int
    cells: tuple[tuple[str, ...], ...] = ()

    @property
    def rows(self) -> int:
        """Number of rows."""
        return len(self.cells)

    @property
    def columns(self) -> int:
        """Number of columns in the widest row."""
        return max((len(row) for row in self.cells), default=0)


@dataclass(frozen=True, slots=True)
class Comment:
    """A comment, who wrote it, when, and the text it is anchored to."""

    comment_id: str
    author: str
    date: str
    text: str
    anchored_text: str = ""


@dataclass(frozen=True, slots=True)
class DocumentOutline:
    """Everything this reader takes out of a Word or PowerPoint file."""

    source_path: str
    source_sha256: str
    source_bytes: int
    kind: str
    paragraphs: tuple[Paragraph, ...] = ()
    tables: tuple[TableBlock, ...] = ()
    comments: tuple[Comment, ...] = ()
    tracked_changes: int = 0
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "source_bytes": self.source_bytes,
            "kind": self.kind,
            "paragraphs": [
                {
                    "index": item.index,
                    "text": item.text,
                    "style": item.style,
                    "runs": [{"text": run.text, "change": run.change} for run in item.runs],
                }
                for item in self.paragraphs
            ],
            "tables": [
                {
                    "index": item.index,
                    "rows": item.rows,
                    "columns": item.columns,
                    "cells": [list(row) for row in item.cells],
                }
                for item in self.tables
            ],
            "comments": [
                {
                    "id": item.comment_id,
                    "author": item.author,
                    "date": item.date,
                    "text": item.text,
                    "anchored_text": item.anchored_text,
                }
                for item in self.comments
            ],
            "tracked_changes": self.tracked_changes,
            "notes": list(self.notes),
        }


def _sha256(path: Path) -> str:
    """Sha256."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _open_parts(path: Path, required: tuple[str, ...]) -> zipfile.ZipFile:
    """Open the container and check the parts this reader needs are present."""
    if not path.exists():
        raise ReaderError(
            "the file does not exist", code="OMNI-RDR-011", context={"path": str(path)}
        )
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ReaderError(
            "the file is not a zip container, so it is not a Word or PowerPoint file",
            code="OMNI-RDR-012",
            context={"path": str(path)},
        ) from exc
    names = set(archive.namelist())
    missing = [part for part in required if part not in names]
    if missing:
        archive.close()
        raise ReaderError(
            "the container is missing parts this reader needs",
            code="OMNI-RDR-013",
            context={"path": str(path), "missing": missing},
        )
    return archive


def _parse(archive: zipfile.ZipFile, part: str) -> Any:
    """Parse one XML part with the hardened parser, after checking its size.

    A zip records the size each member will take once expanded, so a part that
    claims more than a document part can hold is refused before a byte of it is
    decompressed: a 120 KB file holding a 40 MB part used to peak at 697 MB.
    """
    info = archive.getinfo(part)
    problem = expansion_problem(info)
    if problem is not None:
        raise ReaderError(
            f"this document is refused: {problem}",
            code="OMNI-RDR-015",
            context={
                "part": part,
                "declared_bytes": info.file_size,
                "stored_bytes": info.compress_size,
            },
        )
    try:
        return ElementTree.fromstring(archive.read(part))
    except Exception as exc:
        raise ReaderError(
            "a part of the document is not readable XML",
            code="OMNI-RDR-014",
            context={"part": part, "reason": f"{type(exc).__name__}: {exc}"[:160]},
        ) from exc


def _word_runs(node: Any, change: str = "none") -> list[Run]:
    """Text runs under a node, keeping insertions and deletions apart."""
    runs: list[Run] = []
    for child in node:
        tag = child.tag
        if tag == f"{W}r":
            text = "".join(part.text or "" for part in child.iter(f"{W}t"))
            if text:
                runs.append(Run(text=text, change=change))
        elif tag == f"{W}ins":
            runs.extend(_word_runs(child, "inserted"))
        elif tag == f"{W}del":
            text = "".join(part.text or "" for part in child.iter(f"{W}delText"))
            if text:
                runs.append(Run(text=text, change="deleted"))
    return runs


def _word_paragraph(node: Any, index: int) -> Paragraph:
    """One Word paragraph with its runs and style."""
    style = ""
    style_node = node.find(f"{W}pPr/{W}pStyle")
    if style_node is not None:
        style = style_node.get(f"{W}val", "")
    runs = tuple(_word_runs(node))
    return Paragraph(index=index, text="".join(run.text for run in runs), runs=runs, style=style)


def _word_table(node: Any, index: int) -> TableBlock:
    """One Word table as rows of cell text."""
    rows: list[tuple[str, ...]] = []
    for row in node.findall(f"{W}tr"):
        cells: list[str] = []
        for cell in row.findall(f"{W}tc"):
            cells.append("".join(part.text or "" for part in cell.iter(f"{W}t")).strip())
        rows.append(tuple(cells))
    return TableBlock(index=index, cells=tuple(rows))


def _word_comments(archive: zipfile.ZipFile, anchored: dict[str, str]) -> tuple[Comment, ...]:
    """The comment part, with the text each comment is anchored to."""
    if "word/comments.xml" not in archive.namelist():
        return ()
    root = _parse(archive, "word/comments.xml")
    comments: list[Comment] = []
    for node in root.findall(f"{W}comment"):
        identifier = node.get(f"{W}id", "")
        text = "".join(part.text or "" for part in node.iter(f"{W}t"))
        comments.append(
            Comment(
                comment_id=identifier,
                author=node.get(f"{W}author", ""),
                date=node.get(f"{W}date", ""),
                text=text,
                anchored_text=anchored.get(identifier, ""),
            )
        )
    return tuple(comments)


def read_docx(path: Path) -> DocumentOutline:
    """Read a Word document in a child process, so a bomb stops there."""
    try:
        return cast("DocumentOutline", isolate.run("read_docx", (Path(path),)))
    except isolate.IsolationError as error:
        raise ReaderError(
            f"the document reader stopped without a result: {error}",
            code="OMNI-RDR-017",
            context={"path": str(path)},
        ) from error


def _read_docx_inline(path: Path) -> DocumentOutline:
    """Read a Word document: paragraphs, tables, tracked changes and comments."""
    path = Path(path)
    archive = _open_parts(path, ("word/document.xml",))
    try:
        root = _parse(archive, "word/document.xml")
        body = root.find(f"{W}body")
        if body is None:
            raise ReaderError(
                "the document has no body",
                code="OMNI-RDR-015",
                context={"path": str(path)},
            )
        paragraphs: list[Paragraph] = []
        tables: list[TableBlock] = []
        anchored: dict[str, str] = {}
        for node in body:
            if node.tag == f"{W}p":
                paragraph = _word_paragraph(node, len(paragraphs))
                paragraphs.append(paragraph)
                for reference in node.iter(f"{W}commentReference"):
                    identifier = reference.get(f"{W}id", "")
                    if identifier:
                        anchored[identifier] = paragraph.text
            elif node.tag == f"{W}tbl":
                tables.append(_word_table(node, len(tables)))
        comments = _word_comments(archive, anchored)
        tracked = sum(paragraph.inserted + paragraph.deleted for paragraph in paragraphs)
    finally:
        archive.close()
    notes: list[str] = []
    if tracked:
        notes.append(f"{tracked} tracked change runs kept in the paragraph text")
    return DocumentOutline(
        source_path=str(path),
        source_sha256=_sha256(path),
        source_bytes=path.stat().st_size,
        kind="docx",
        paragraphs=tuple(paragraphs),
        tables=tuple(tables),
        comments=comments,
        tracked_changes=tracked,
        notes=tuple(notes),
    )


def _pptx_slides(archive: zipfile.ZipFile) -> list[str]:
    """Slide parts in slide order."""
    names = [name for name in archive.namelist() if name.startswith("ppt/slides/slide")]

    def order(name: str) -> int:
        """Order."""
        stem = name.rsplit("/", 1)[-1].removesuffix(".xml").removeprefix("slide")
        return int(stem) if stem.isdigit() else 0

    return sorted(names, key=order)


def read_pptx(path: Path) -> DocumentOutline:
    """Read a PowerPoint deck: paragraph text, tables and comments."""
    path = Path(path)
    archive = _open_parts(path, ("ppt/presentation.xml",))
    try:
        paragraphs: list[Paragraph] = []
        tables: list[TableBlock] = []
        for slide in _pptx_slides(archive):
            root = _parse(archive, slide)
            for shape in root.iter(f"{P}sp"):
                for node in shape.iter(f"{A}p"):
                    text = "".join(part.text or "" for part in node.iter(f"{A}t"))
                    if text:
                        paragraphs.append(Paragraph(index=len(paragraphs), text=text))
            for table in root.iter(f"{A}tbl"):
                rows: list[tuple[str, ...]] = []
                for row in table.findall(f"{A}tr"):
                    cells = tuple(
                        "".join(part.text or "" for part in cell.iter(f"{A}t")).strip()
                        for cell in row.findall(f"{A}tc")
                    )
                    rows.append(cells)
                tables.append(TableBlock(index=len(tables), cells=tuple(rows)))
        comments: list[Comment] = []
        for name in sorted(n for n in archive.namelist() if n.startswith("ppt/comments/comment")):
            root = _parse(archive, name)
            for node in root.iter(f"{P}cm"):
                text = "".join(part.text or "" for part in node.iter(f"{P}text"))
                comments.append(
                    Comment(
                        comment_id=node.get("idx", ""),
                        author=node.get("authorId", ""),
                        date=node.get("dt", ""),
                        text=text,
                    )
                )
    finally:
        archive.close()
    return DocumentOutline(
        source_path=str(path),
        source_sha256=_sha256(path),
        source_bytes=path.stat().st_size,
        kind="pptx",
        paragraphs=tuple(paragraphs),
        tables=tuple(tables),
        comments=tuple(comments),
        tracked_changes=0,
        notes=(
            "PowerPoint has no tracked changes in the file format: the deck carries "
            "slides, tables, text and comments only",
        ),
    )


def read_document(path: Path) -> DocumentOutline:
    """Read a Word or PowerPoint file by its container parts."""
    suffix = Path(path).suffix.lower()
    if suffix == ".docx":
        return read_docx(path)
    if suffix == ".pptx":
        return read_pptx(path)
    raise ReaderError(
        "this reader handles .docx and .pptx only",
        code="OMNI-RDR-016",
        context={"path": str(path), "suffix": suffix},
    )
