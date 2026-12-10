"""The document-level decision about digit order, and what the extractor does with it."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_pdf import build_invoice_arabic
from omni.extract import extract_document
from omni.extract.documents import document_orientation


def _fields(path: Path) -> dict[str, str | None]:
    report = extract_document(path).report
    return {item.field: item.value for item in report.fields}


class TestTheDecision:
    """One decision per document, taken on the amounts and recorded."""

    def test_a_file_of_impossible_amounts_is_visual(self) -> None:
        """Two amounts that cannot be money as written say the file is visual."""
        found = document_orientation(
            ["المجموع: ٠٠.٠٦٣", "الضريبة: ٠٤.٠٥", "الإجمالي: ٠٤.٠١٤"]
        )
        assert found.verdict == "visual"
        assert found.visual_evidence == 2
        assert found.note_ar

    def test_a_file_of_money_shapes_is_logical(self) -> None:
        """Amounts that are money already, whose mirrors are not, say logical."""
        found = document_orientation(["الإجمالي: ٤١٠.٤٠", "الضريبة: ١٢٠.٠٠"])
        assert found.verdict == "logical"
        assert found.logical_evidence == 2

    def test_latin_amounts_are_not_evidence(self) -> None:
        """A Latin amount was not laid out by an Arabic shaping pass."""
        found = document_orientation(["total: 360.00", "tax: 50.40"])
        assert found.amounts == 0
        assert found.verdict == "unknown"

    def test_a_single_two_place_amount_is_not_a_decision(self) -> None:
        """Both readings a money shape and nothing else: no verdict."""
        found = document_orientation(["الضريبة: ٠٤.٠٥"])
        assert found.verdict == "unknown"


class TestTheWiring:
    """What the extractor does with an amount once the document is decided."""

    def _coerce_under(
        self, verdict: str, raw: str, *, buckets: dict[str, list] | None = None
    ) -> str | None:
        from omni.extract import documents

        orientation = documents.DocumentOrientation(verdict, 1, 0, 1)
        unsettled_bucket: list[tuple[str, str, str]] = []
        contradiction_bucket: list[tuple[str, str, str]] = []
        token = documents._ORIENTATION.set(orientation)
        unsettled = documents._UNSETTLED.set(unsettled_bucket)
        contradictions = documents._CONTRADICTIONS.set(contradiction_bucket)
        try:
            return documents._coerce("total", raw)
        finally:
            documents._ORIENTATION.reset(token)
            documents._UNSETTLED.reset(unsettled)
            documents._CONTRADICTIONS.reset(contradictions)
            if buckets is not None:
                buckets["unsettled"] = unsettled_bucket
                buckets["contradictions"] = contradiction_bucket

    def test_a_visual_document_mirrors_its_amounts(self) -> None:
        """٠٤.٠١٤ in a visual file is 410.40."""
        assert self._coerce_under("visual", "٠٤.٠١٤") == "410.40"

    def test_a_logical_document_keeps_its_amounts(self) -> None:
        """٤١٠.٤٠ in a logical file stays 410.40, and ٠٤.٠١٤ stays 4014."""
        assert self._coerce_under("logical", "٤١٠.٤٠") == "410.40"
        assert self._coerce_under("logical", "٠٤.٠١٤") == "4014.00"

    def test_an_undecided_document_returns_no_value_and_keeps_both(self) -> None:
        """No decision and two money shapes: the amount goes to the reviewer."""
        from omni.extract import documents

        orientation = documents.DocumentOrientation("unknown", 0, 0, 1)
        token = documents._ORIENTATION.set(orientation)
        bucket: list[tuple[str, str, str]] = []
        unsettled = documents._UNSETTLED.set(bucket)
        try:
            assert documents._coerce("tax", "٠٤.٠٥") is None
        finally:
            documents._ORIENTATION.reset(token)
            documents._UNSETTLED.reset(unsettled)
        assert bucket == [("tax", "4.05", "50.40")]


class TestTheCorpusInvoice:
    """The invoice that already worked keeps its numbers under the new rule."""

    def test_the_corpus_invoice_still_reads_its_amounts(self, tmp_path: Path) -> None:
        """subtotal, tax and total come out as the corpus wrote them."""
        path = tmp_path / "invoice_ar.pdf"
        build_invoice_arabic(path)
        values = _fields(path)
        assert values["subtotal"] == "360.00"
        assert values["tax"] == "50.40"
        assert values["total"] == "410.40"

    def test_the_decision_is_written_into_the_result(self, tmp_path: Path) -> None:
        """No silent reversal: the decision and its counts are in the result."""
        path = tmp_path / "invoice_ar.pdf"
        build_invoice_arabic(path)
        report = extract_document(path).report
        entry = next(item for item in report.fields if item.field == "orientation")
        assert entry.value in {"visual", "logical", "unknown"}
        assert "evidence" in entry.note


class TestTheMixedDocument:
    """A file that holds both orders at once: what the rule does, measured."""

    def test_a_mixed_digit_file_never_mirrors_a_latin_amount(self) -> None:
        """Latin amounts are not evidence, and they are never reversed."""
        found = document_orientation(
            ["الضريبة: ٠٠.٠٦٣", "الإجمالي: ٠٤.٠١٤", "discount: 25.00", "shipping: 10.00"]
        )
        assert found.verdict == "visual"
        assert found.amounts == 2
        assert self_coerce("visual", "25.00") == "25.00"

    def test_two_tables_in_one_page_tie_and_ask(self) -> None:
        """One visual table and one logical table split the evidence, so it asks."""
        found = document_orientation(
            ["الضريبة: ٠٠.٠٦٣", "الإجمالي: ٠٤.٠١٤", "tax: ٤١٠.٤٠", "total: ١٢٠.٠٠"]
        )
        assert found.verdict == "unknown"
        assert found.visual_evidence == found.logical_evidence == 2
        buckets: dict[str, list] = {}
        assert self_coerce("unknown", "٠٤.٠٥", buckets=buckets) is None
        assert buckets["unsettled"] == [("total", "4.05", "50.40")]

    def test_a_contradicting_block_stops_the_whole_file(self) -> None:
        """Three visual amounts against one logical one: the file is not decided.

        One whole block saying the opposite is enough. Nothing is reversed
        automatically, and the amount that splits the two readings is handed to
        the reviewer with both.
        """
        found = document_orientation(
            ["الضريبة: ٠٠.٠٦٣", "الإجمالي: ٠٤.٠١٤", "الخصم: ٠٠.٠٢١", "total: ٤١٠.٤٠"]
        )
        assert found.verdict == "unknown"
        assert found.visual_evidence == 3
        assert found.logical_evidence == 1
        buckets: dict[str, list] = {}
        assert self_coerce("unknown", "٤١٠.٤٠", buckets=buckets) is None
        assert buckets["unsettled"] == [("total", "410.40", "4014.00")]

    def test_a_latin_only_file_is_never_decided(self) -> None:
        """No Arabic-Indic amount means no evidence, and no reversal."""
        found = document_orientation(["total: 410.40", "tax: 50.40"])
        assert found.verdict == "unknown"
        assert found.amounts == 0


def self_coerce(verdict: str, raw: str, *, buckets: dict[str, list] | None = None) -> str | None:
    """Run ``_coerce`` under a decision, from module level, for the tests above."""
    return TestTheWiring()._coerce_under(verdict, raw, buckets=buckets)


def _mixed_document(path: Path) -> None:
    """A page holding both digit orders at once.

    The upper block goes through the Arabic shaping pass and lands in visual
    order. The lower block is drawn with reportlab, which lays a string out
    right to left, so the reversed strings below land on the page in reading
    order: 5000.00 and 410.40 in Arabic-Indic digits.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    from corpus_pdf import _html_lines, _register_fonts, arabic_number

    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    sheet.setFont("NotoArabic", 13)
    sheet.drawString(100, 700, "\u0660\u0660.\u0660\u0660\u0660\u0665")
    sheet.drawString(100, 680, "\u0660\u0664.\u0660\u0661\u0664")
    sheet.showPage()
    sheet.save()
    _html_lines(
        path,
        (40, 40, 555, 300),
        f"""<div style="font-family: ar; font-size:13px; direction:rtl; text-align:right">
المجموع الفرعي: <span style="white-space:nowrap">{arabic_number("360.00")}</span><br/>
الإجمالي: <span style="white-space:nowrap">{arabic_number("410.40")}</span>
</div>""",
    )


class TestTheContradictingFile:
    """A whole block that says the opposite stops the decision for the file."""

    def test_a_mixed_file_is_marked_for_review_and_picks_no_reading(
        self, tmp_path: Path
    ) -> None:
        """Both orders on one page: no value, both readings, file flagged."""
        path = tmp_path / "mixed.pdf"
        _mixed_document(path)
        report = extract_document(path).report
        orientation = next(item for item in report.fields if item.field == "orientation")
        assert orientation.value == "unknown"
        assert "visual evidence 2" in orientation.note
        assert "logical evidence 2" in orientation.note
        for item in report.fields:
            if item.field == "orientation":
                continue
            assert item.value is None, f"{item.field} picked a reading in a contradicting file"
        unsettled = [
            item
            for item in report.fields
            if item.method == "orientation" and "needs confirmation" in item.note
        ]
        notes = [item.note for item in unsettled]
        assert notes, "a contradicting file must hand every amount over with both readings"
        assert len(notes) == len(set(notes)), "one entry per amount, not one per label attempt"
        assert all("written" in note and "mirrored" in note for note in notes)
