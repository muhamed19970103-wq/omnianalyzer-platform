"""The report core: sourced numbers, verified links, RTL-correct HTML."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from omni.reporting import engine, html, templates
from omni.reporting.model import Report, ReportError, Table
from omni.reporting.provenance import (
    ProvenanceError,
    ProvenanceIndex,
    ProvenanceRef,
    file_sha256,
)

ROOT = Path()
SOURCE = "docs/sources/nist-sp811-2008.pdf"
SHA = file_sha256(ROOT / SOURCE)


def _ref(page: int | None = 62, source_id: str = "nist") -> ProvenanceRef:
    return ProvenanceRef(source_id, SOURCE, SHA, page=page, quote="gallon (U.S.)")


def _report() -> Report:
    cell = engine.number(
        "الجالون الأمريكي", "U.S. gallon", lambda: Decimal("0.003785412"), unit="m3", ref=_ref()
    )
    table = engine.table(
        "التحويلات", "Conversions", ["البند", "القيمة"], ["Item", "Value"], [["جالون", cell]]
    )
    section = engine.section("الأرقام ومصادرها", "Figures", [engine.paragraph("نص", "text"), table])
    return engine.build(
        "تقرير هندسي",
        "Engineering report",
        profession="engineer",
        sections=[section],
        sources={"nist": {"path": SOURCE, "sha256": SHA, "page": 62}},
        root=ROOT,
    )


class TestProvenance:
    """A reference is usable only when its file is on disk with its hash."""

    def test_href_carries_the_page(self) -> None:
        """A reader lands on the page the figure was read from."""
        assert _ref().href() == f"{SOURCE}#page=62"

    def test_href_without_page_uses_the_anchor(self) -> None:
        """A text source points at a named anchor instead."""
        ref = ProvenanceRef("x", "docs/notes.md", SHA, anchor="section-2")
        assert ref.href().endswith("#section-2")

    def test_bad_hash_is_refused(self) -> None:
        """A short or non-hex hash cannot be checked."""
        with pytest.raises(ProvenanceError, match="64 hexadecimal"):
            ProvenanceRef("x", "docs/notes.md", "abc")

    def test_page_below_one_is_refused(self) -> None:
        """Pages are counted from one."""
        with pytest.raises(ProvenanceError, match="page must be 1"):
            _ref(page=0)

    def test_verify_accepts_the_saved_source(self) -> None:
        """The NIST file on disk matches its recorded hash."""
        _ref().verify(ROOT)

    def test_verify_refuses_a_missing_file(self) -> None:
        """A link to nothing is refused before it is rendered."""
        ref = ProvenanceRef("x", "docs/sources/none.pdf", SHA)
        with pytest.raises(ProvenanceError, match="not on disk"):
            ref.verify(ROOT)

    def test_index_refuses_two_hashes_for_one_id(self) -> None:
        """One source id cannot mean two different documents."""
        index = ProvenanceIndex(ROOT)
        index.add(_ref())
        with pytest.raises(ProvenanceError, match="different hashes"):
            index.add(ProvenanceRef("nist", SOURCE, "0" * 64))


class TestNumbers:
    """A figure is computed once and stored with its source."""

    def test_value_equals_the_engine_result(self) -> None:
        """The stored number is the number the engine returned."""
        engine_value = Decimal("0.003785412")
        cell = engine.number("ب", "u", lambda: engine_value, unit="m3", ref=_ref())
        assert cell.value == engine_value

    def test_places_round_half_up(self) -> None:
        """Rounding is declared per figure."""
        cell = engine.number("ب", "u", lambda: Decimal("0.00045"), unit="", ref=_ref(), places=4)
        assert cell.value == Decimal("0.0005")

    def test_float_from_the_engine_is_refused(self) -> None:
        """A float is not exact, so it never enters a report."""
        with pytest.raises(ReportError, match="float"):
            engine.number("ب", "u", lambda: 0.1, unit="", ref=_ref())

    def test_ragged_table_is_refused(self) -> None:
        """A row of the wrong width would misalign the columns."""
        with pytest.raises(ReportError, match="row 0 has 1 cells"):
            Table("ع", "t", ("a", "b"), ("a", "b"), (("x",),))

    def test_report_lists_its_sources(self) -> None:
        """The appendix comes from the numbers, not from a separate list."""
        assert [ref.source_id for ref in _report().sources()] == ["nist"]

    def test_undeclared_source_is_refused(self) -> None:
        """A number citing a source the report does not declare stops the build."""
        cell = engine.number("ب", "u", lambda: Decimal("1"), unit="", ref=_ref(source_id="other"))
        table = engine.table("ع", "t", ("a",), ("a",), [[cell]])
        section = engine.section("ق", "s", [table])
        with pytest.raises(ReportError, match="is not declared"):
            engine.build(
                "ت",
                "t",
                profession="engineer",
                sections=[section],
                sources={"nist": {"path": SOURCE, "sha256": SHA}},
                root=ROOT,
            )

    def test_report_without_sections_is_refused(self) -> None:
        """An empty report is not a report."""
        with pytest.raises(ReportError, match="at least one section"):
            Report("ت", "t", "engineer", ()).check()


class TestTemplates:
    """A template declares headings, never numbers."""

    def test_each_profession_has_headings_in_both_languages(self) -> None:
        """Arabic and English headings line up."""
        for template in templates.PROFESSIONS:
            assert len(template.sections_ar) == len(template.sections_en)
            assert template.sections_ar

    def test_unknown_profession_is_refused(self) -> None:
        """An unknown profession has no plan to follow."""
        with pytest.raises(KeyError, match="unknown profession"):
            templates.get("lawyer")

    def test_bad_language_is_refused(self) -> None:
        """Only Arabic and English are declared."""
        with pytest.raises(KeyError, match="lang must be"):
            templates.sections_for("engineer", "fr")


class TestHtml:
    """The rendering is RTL for Arabic, LTR for English, and linked."""

    def test_arabic_document_is_rtl(self) -> None:
        """The document declares its direction, not just its font."""
        out = html.to_html(_report())
        assert 'dir="rtl"' in out
        assert 'lang="ar"' in out

    def test_english_document_is_ltr(self) -> None:
        """The same report renders the other way round."""
        out = html.to_html(_report(), lang="en")
        assert 'dir="ltr"' in out
        assert "U.S. gallon" in out

    def test_every_number_is_isolated_and_linked(self) -> None:
        """A Latin figure sits in an LTR island and carries its source link."""
        out = html.to_html(_report())
        # الرقم بيتقصّر لست خانات عشرية مع حذف الأصفار الزايدة (قرار محمد)،
        # والجزيرة الـLTR بتفضل زي ما هي.
        assert '<span class="num" dir="ltr">0.003785</span>' in out
        assert f'href="{SOURCE}#page=62"' in out

    def test_appendix_lists_the_hash(self) -> None:
        """A reader can compare the hash with the file they hold."""
        assert SHA in html.to_html(_report())

    def test_figure_hook_carries_the_chart_id(self) -> None:
        """The visualization engine gets an id to fill, not a drawing."""
        chart = engine.figure("chart-7", "docs/chart-spec.md", "رسم", "chart")
        section = engine.section("رسوم", "Charts", [chart])
        report = engine.build(
            "ت", "t", profession="analyst", sections=[section], sources={}, root=ROOT
        )
        assert 'data-chart-id="chart-7"' in html.to_html(report)

    def test_bad_language_is_refused(self) -> None:
        """Rendering refuses a language it has no direction for."""
        with pytest.raises(ReportError, match="lang must be"):
            html.to_html(_report(), lang="fr")
