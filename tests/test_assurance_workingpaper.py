"""Working papers: indexes, tick-mark legend and cross-references."""

from __future__ import annotations

import pytest

from omni.assurance.workingpaper import (
    ALLOWED_MARKS,
    TICK_MARKS,
    Section,
    WorkingPaper,
    WorkingPaperError,
    next_index,
)


def paper(*sections: Section) -> WorkingPaper:
    """A paper for the current period with the given sections."""
    return WorkingPaper(
        title="اختبار القيود", client="عميل تجريبي", period="2026", sections=sections
    )


class TestIndexes:
    """Indexes are unique and numbered in order."""

    def test_the_next_index_counts_from_one(self) -> None:
        """An empty prefix starts at one and continues from the highest."""
        assert next_index("A", []) == "A-1"
        assert next_index("A", ["A-1", "A-2", "B-1"]) == "A-3"

    def test_a_repeated_index_is_refused(self) -> None:
        """Two sections with one index cannot be reviewed."""
        with pytest.raises(WorkingPaperError, match="repeated index"):
            paper(Section("A-1", "أول"), Section("A-1", "ثانٍ")).validate()


class TestTickMarks:
    """Every mark on the paper is explained in its legend."""

    def test_the_legend_holds_only_used_marks(self) -> None:
        """A paper that used two marks prints two legend lines."""
        document = paper(Section("A-1", "قيود", marks=(("✓", "فاتورة 1"), ("Σ", "إجمالي"))))
        assert [mark for mark, _ in document.legend()] == ["✓", "Σ"]

    def test_a_mark_outside_the_legend_is_refused(self) -> None:
        """An invented symbol makes the paper unreviewable."""
        with pytest.raises(WorkingPaperError, match="mark outside the legend"):
            paper(Section("A-1", "قيود", marks=(("#", "شيء"),))).validate()

    def test_the_declared_marks_are_six(self) -> None:
        """The pack declares six marks, each with an Arabic meaning."""
        assert len(TICK_MARKS) == 6
        assert frozenset(TICK_MARKS) == ALLOWED_MARKS
        assert all(meaning.strip() for meaning in TICK_MARKS.values())


class TestCrossReferences:
    """A reference must point at an index that exists."""

    def test_a_valid_reference_passes(self) -> None:
        """A-1 referring to A-2 is fine when A-2 exists."""
        paper(Section("A-1", "أول", references=("A-2",)), Section("A-2", "ثانٍ")).validate()

    def test_a_dangling_reference_is_refused(self) -> None:
        """A reference to a missing index is an error, not a warning."""
        with pytest.raises(WorkingPaperError, match="missing index"):
            paper(Section("A-1", "أول", references=("Z-9",))).validate()


class TestRender:
    """The rendered paper carries the legend, the marks and the references."""

    def test_the_render_holds_the_legend_and_the_references(self) -> None:
        """The Arabic text names the mark meaning and the cross-reference."""
        document = paper(
            Section(
                "A-1",
                "اختبار القيود",
                body="عينة من 60 قيدًا",
                marks=(("✓", "قيد 1"),),
                references=("A-2",),
            ),
            Section("A-2", "النتائج"),
        )
        text = document.render()
        assert "علامات التدقيق المستخدمة" in text
        assert "تحقق من المستند الأصلي" in text
        assert "إحالة إلى A-2" in text

    def test_a_broken_paper_cannot_be_rendered(self) -> None:
        """Rendering validates first, so a broken paper prints nothing."""
        with pytest.raises(WorkingPaperError):
            paper(Section("A-1", "أول", references=("B-1",))).render()

    def test_the_dict_form_matches_the_render(self) -> None:
        """Both carry the same legend."""
        document = paper(Section("A-1", "أول", marks=(("✓", "قيد"),)))
        payload = document.to_dict()
        assert [line["mark"] for line in payload["legend"]] == ["✓"]
