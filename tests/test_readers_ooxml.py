"""The OOXML reader: text, tables, tracked changes and comments."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_ooxml import build_docx, build_pptx
from omni.readers import ReaderError, read_document, read_docx, read_pptx


@pytest.fixture(scope="module")
def docx_path(tmp_path_factory) -> Path:
    """A generated Word document with a tracked change, a table and a comment."""
    path = tmp_path_factory.mktemp("phase5-ooxml") / "report.docx"
    build_docx(path)
    return path


@pytest.fixture(scope="module")
def pptx_path(tmp_path_factory) -> Path:
    """A generated deck with a table and a comment."""
    path = tmp_path_factory.mktemp("phase5-ooxml") / "deck.pptx"
    build_pptx(path)
    return path


class TestDocx:
    """What the Word reader takes out of the parts."""

    def test_paragraphs_and_styles(self, docx_path) -> None:
        """Every paragraph is kept, in order, with its style."""
        outline = read_docx(docx_path)
        assert outline.kind == "docx"
        assert len(outline.paragraphs) == 4
        assert outline.paragraphs[0].text == "Invoice summary"
        assert outline.paragraphs[0].style == "Heading1"
        assert outline.paragraphs[1].text == "Vendor: Nile Supplies Co"

    def test_tracked_changes_are_kept_apart(self, docx_path) -> None:
        """The inserted value and the deleted value both survive, marked."""
        outline = read_docx(docx_path)
        changed = outline.paragraphs[2]
        assert changed.inserted == 1
        assert changed.deleted == 1
        assert "410.40" in changed.text
        assert "400.00" in changed.text
        assert outline.tracked_changes == 2
        assert any("tracked change" in note for note in outline.notes)

    def test_table_shape_and_cells(self, docx_path) -> None:
        """The table keeps its rows and cells."""
        outline = read_docx(docx_path)
        assert len(outline.tables) == 1
        table = outline.tables[0]
        assert table.rows == 3
        assert table.columns == 2
        assert table.cells[0] == ("Item", "Amount")
        assert table.cells[2] == ("Toner", "210.40")

    def test_comment_is_anchored_to_its_paragraph(self, docx_path) -> None:
        """The comment carries its author, date, text and the text it sits on."""
        outline = read_docx(docx_path)
        assert len(outline.comments) == 1
        comment = outline.comments[0]
        assert comment.comment_id == "0"
        assert comment.author == "Reviewer"
        assert comment.date.startswith("2026-12-08")
        assert comment.text == "Check the total against the items"
        assert comment.anchored_text == "The total needs a second look"

    def test_hash_matches_the_file(self, docx_path) -> None:
        """The recorded hash is the hash of the file on disk."""
        import hashlib

        outline = read_docx(docx_path)
        assert outline.source_sha256 == hashlib.sha256(docx_path.read_bytes()).hexdigest()
        assert outline.source_bytes == docx_path.stat().st_size

    def test_serialises(self, docx_path) -> None:
        """The outline serialises to plain data."""
        payload = read_docx(docx_path).to_dict()
        assert payload["kind"] == "docx"
        assert payload["tables"][0]["rows"] == 3
        assert payload["comments"][0]["author"] == "Reviewer"


class TestPptx:
    """What the PowerPoint reader takes out of the parts."""

    def test_text_and_tables(self, pptx_path) -> None:
        """Slide text and the table both come through."""
        outline = read_pptx(pptx_path)
        texts = [paragraph.text for paragraph in outline.paragraphs]
        assert "Quarterly review" in texts
        assert any("410.40" in text for text in texts)
        assert outline.tables and outline.tables[0].rows == 2
        assert outline.tables[0].cells[1] == ("Paper", "200.00")

    def test_comments(self, pptx_path) -> None:
        """The deck's comment comes through with its text."""
        outline = read_pptx(pptx_path)
        assert len(outline.comments) == 1
        assert outline.comments[0].text == "Spend figure needs a source"

    def test_no_tracked_changes_and_says_so(self, pptx_path) -> None:
        """PowerPoint has no tracked changes, and the reader states it."""
        outline = read_pptx(pptx_path)
        assert outline.tracked_changes == 0
        assert any("no tracked changes" in note for note in outline.notes)


class TestDispatch:
    """One entry point, and typed errors for everything else."""

    def test_read_document_dispatches(self, docx_path, pptx_path) -> None:
        """The suffix chooses the reader."""
        assert read_document(docx_path).kind == "docx"
        assert read_document(pptx_path).kind == "pptx"

    def test_unknown_suffix(self, tmp_path) -> None:
        """A file this reader does not handle is refused with a code."""
        target = tmp_path / "notes.txt"
        target.write_text("hello")
        with pytest.raises(ReaderError) as caught:
            read_document(target)
        assert caught.value.code == "OMNI-RDR-016"

    def test_missing_file(self, tmp_path) -> None:
        """A path that does not exist is reported."""
        with pytest.raises(ReaderError) as caught:
            read_docx(tmp_path / "absent.docx")
        assert caught.value.code == "OMNI-RDR-011"

    def test_not_a_zip(self, tmp_path) -> None:
        """A file that is not a zip container is reported, not decoded."""
        target = tmp_path / "fake.docx"
        target.write_bytes(b"PK not really")
        with pytest.raises(ReaderError) as caught:
            read_docx(target)
        assert caught.value.code == "OMNI-RDR-012"

    def test_missing_part(self, tmp_path) -> None:
        """A container without the document part is reported with the part name."""
        target = tmp_path / "empty.docx"
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("_rels/.rels", "<Relationships/>")
        with pytest.raises(ReaderError) as caught:
            read_docx(target)
        assert caught.value.code == "OMNI-RDR-013"
        assert "word/document.xml" in caught.value.context["missing"]

    def test_broken_xml(self, tmp_path) -> None:
        """A part that is not valid XML is reported with its name."""
        target = tmp_path / "broken.docx"
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("word/document.xml", "<w:document")
        with pytest.raises(ReaderError) as caught:
            read_docx(target)
        assert caught.value.code == "OMNI-RDR-014"
