"""Working papers: indexed sections, tick marks and cross-references.

A working paper is only reviewable if a reviewer can follow it: every section has
an index (A-1, A-2, B-1), every mark on a figure is explained in the legend of that
paper, and every cross-reference points at an index that exists. The renderer
refuses to print a paper with an unexplained mark or a dangling reference, because
a review that cannot be traced is not a review.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The tick marks this pack uses, with the Arabic meaning printed in the legend.
TICK_MARKS: dict[str, str] = {
    "✓": "تحقق من المستند الأصلي",
    "Δ": "مطابقة بين مصدرين",
    "Σ": "تم الجمع آليًا وأُعيد جمعه يدويًا",
    "○": "تمت المراجعة إلى دفتر الأستاذ",
    "؟": "استفسار مفتوح مع العميل",
    "✗": "استثناء مسجّل في قائمة الاستثناءات",
}
#: The marks a paper may use; anything else is a mistake in the paper.
ALLOWED_MARKS = frozenset(TICK_MARKS)


class WorkingPaperError(ValueError):
    """A paper that cannot be reviewed as written."""


@dataclass(frozen=True, slots=True)
class Section:
    """One indexed section of a working paper."""

    index: str
    title: str
    body: str = ""
    marks: tuple[tuple[str, str], ...] = ()
    references: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "index": self.index,
            "title": self.title,
            "body": self.body,
            "marks": [{"mark": mark, "on": item} for mark, item in self.marks],
            "references": list(self.references),
        }


@dataclass(frozen=True, slots=True)
class WorkingPaper:
    """A paper with its sections and the legend it is reviewed against."""

    title: str
    client: str
    period: str
    sections: tuple[Section, ...] = field(default_factory=tuple)

    def indexes(self) -> set[str]:
        """Every index used in the paper."""
        return {section.index for section in self.sections}

    def used_marks(self) -> set[str]:
        """Every tick mark actually used."""
        return {mark for section in self.sections for mark, _ in section.marks}

    def validate(self) -> None:
        """Refuse a paper with a duplicate index, an unknown mark or a dangling reference."""
        indexes = [section.index for section in self.sections]
        duplicates = {index for index in indexes if indexes.count(index) > 1}
        if duplicates:
            raise WorkingPaperError(f"repeated index: {sorted(duplicates)}")
        unknown = self.used_marks() - ALLOWED_MARKS
        if unknown:
            raise WorkingPaperError(f"mark outside the legend: {sorted(unknown)}")
        dangling = {
            reference
            for section in self.sections
            for reference in section.references
            if reference not in set(indexes)
        }
        if dangling:
            raise WorkingPaperError(f"cross-reference to a missing index: {sorted(dangling)}")

    def legend(self) -> list[tuple[str, str]]:
        """The legend lines for the marks this paper uses, in the declared order."""
        used = self.used_marks()
        return [(mark, TICK_MARKS[mark]) for mark in TICK_MARKS if mark in used]

    def render(self) -> str:
        """The paper as Arabic text, with its legend and its cross-references."""
        self.validate()
        lines = [
            f"# ورقة عمل: {self.title}",
            f"العميل: {self.client} — الفترة: {self.period}",
            "",
            "## علامات التدقيق المستخدمة",
        ]
        lines += [f"- {mark} = {meaning}" for mark, meaning in self.legend()]
        lines.append("")
        for section in self.sections:
            lines.append(f"## {section.index} — {section.title}")
            if section.body:
                lines.append(section.body)
            for mark, item in section.marks:
                lines.append(f"- {mark} {item}")
            for reference in section.references:
                lines.append(f"- إحالة إلى {reference}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "title": self.title,
            "client": self.client,
            "period": self.period,
            "sections": [section.to_dict() for section in self.sections],
            "legend": [{"mark": mark, "meaning": meaning} for mark, meaning in self.legend()],
        }


def next_index(prefix: str, existing: list[str]) -> str:
    """The next free index for a prefix, counting from one."""
    numbers = [
        int(index.split("-")[1])
        for index in existing
        if index.startswith(f"{prefix}-") and index.split("-")[1].isdigit()
    ]
    return f"{prefix}-{max(numbers, default=0) + 1}"
