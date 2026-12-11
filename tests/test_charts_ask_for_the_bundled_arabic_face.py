"""الخط العربي في الرسوم: اللي بيتحمّل هو اللي بيتطلب بالاسم.

البناء على ويندوز طبع مئات السطور `findfont: Font family 'Noto Naskh Arabic'
not found` في كل تشغيل. السبب ما كانش خط ناقص من البناء: الكود كان بيحمّل أول
ملف خط موجود (على ويندوز: Segoe UI) وبعدها بيطلب من matplotlib عائلة باسم
ثابت «Noto Naskh Arabic» ما اتحمّلتش أصلًا، فكل نص بيروح للبديل ومعاه تحذير.

الاختبارات دي بتمسك الغلط من ناحيتين: العائلة المطلوبة لازم تكون عائلة الملف
اللي اتحمّل فعلًا، والملف اللي بيتحمّل أولًا لازم يكون اللي جوه البرنامج — يعني
موجود على أي جهاز، مش خط نظام ممكن ما يكونش موجود.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from matplotlib import rcParams
from matplotlib.font_manager import FontProperties, fontManager

from omni.viz import render as render_module
from omni.viz.models import (
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
)
from omni.viz.render import BUNDLED_ARABIC_FONT, render

ROWS = [
    {"group": "خام", "amount": 1_742_000.0},
    {"group": "مواد", "amount": 1_040_300.0},
    {"group": "إيجار", "amount": 750_000.0},
]


def _spec() -> ChartSpec:
    return ChartSpec(
        chart_id="font-test",
        title_ar="توزيع المصروفات",
        title_en="Expense split",
        mark=MarkType.BAR,
        data=DataRef(
            dataset_id="dataset:test",
            dataset_hash="0" * 64,
            row_count=len(ROWS),
            columns=["group", "amount"],
        ),
        encoding={
            Channel.X: FieldRef(field="group", dtype="text"),
            Channel.Y: FieldRef(field="amount", dtype="money"),
        },
        axes=[],
        integrity=Integrity(plotted_row_count=len(ROWS), source_row_count=len(ROWS)),
        created_at=datetime.now(UTC),
        provenance_node_id="node-test",
    )


def test_the_first_face_is_the_one_inside_the_program() -> None:
    """أول مسار بيتجرب هو خط جوه البناء، ومكانه جوه الباكدج."""
    assert Path(BUNDLED_ARABIC_FONT).is_file(), "the bundled Arabic face is not in the tree"
    package = Path(render_module.__file__).resolve().parent.parent
    assert Path(BUNDLED_ARABIC_FONT).resolve().is_relative_to(package)
    assert render_module.ARABIC_FONT_PATHS[0] == str(BUNDLED_ARABIC_FONT)


def test_the_requested_family_is_the_one_that_was_loaded() -> None:
    """العائلة المطلوبة = عائلة الملف اللي اتحمّل، مش اسم ثابت في الكود."""
    render_module._arabic_font()
    requested = rcParams["font.family"]
    expected = FontProperties(fname=str(BUNDLED_ARABIC_FONT)).get_name()
    assert requested[0] == expected
    assert "Noto Naskh Arabic" not in requested


def test_a_different_file_is_asked_for_by_its_own_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """لو الملف اللي اتحمّل اتغيّر، الاسم المطلوب بيتغيّر معاه.

    ده اللي وقع على ويندوز: الملف كان Segoe UI والاسم المطلوب كان خط تاني خالص.
    """
    cairo = (
        Path(render_module.__file__).resolve().parent.parent
        / "ui"
        / "assets"
        / "theme"
        / "assets"
        / "fonts"
        / "Cairo-Regular.ttf"
    )
    assert cairo.is_file()
    monkeypatch.setattr(render_module, "ARABIC_FONT_PATHS", (str(cairo),))
    render_module._arabic_font()
    assert rcParams["font.family"][0] == FontProperties(fname=str(cairo)).get_name()


def test_matplotlib_can_find_the_face_without_falling_back() -> None:
    """`findfont` بيلاقي الملف المضمّن نفسه، من غير ما يرجع للافتراضي.

    المقارنة بالمسار مش بقايمة أسماء: قايمة مسموحة لازم تتحدّث كل مرة الخط
    يتغيّر، وبتعدّي خط غلط اسمه في القايمة. المسار بيمسك الحاجة الحقيقية — لو
    الرسوم رجعت لخط تاني، أو لو الخط اتشال من الحزمة، التست بيفشل.
    """
    render_module._arabic_font()
    family = rcParams["font.family"][0]
    found = fontManager.findfont(FontProperties(family=family), fallback_to_default=False)
    assert Path(found).resolve() == Path(BUNDLED_ARABIC_FONT).resolve()


def test_drawing_an_arabic_chart_logs_no_findfont_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """الرسم الفعلي: صفر سطر `findfont` في اللوج — ده معيار محمد الحقيقي."""
    with caplog.at_level(logging.WARNING):
        result = render(_spec(), ROWS, tmp_path / "chart.png", size=(3.2, 2.2), dpi=100)

    assert result.path.is_file()
    noisy = [record.getMessage() for record in caplog.records if "findfont" in record.getMessage()]
    assert noisy == []


def test_the_spec_ships_the_folder_that_holds_the_face() -> None:
    """البناء المجمّد لازم ياخد المجلد معاه، وإلا الخط بيغيب جوه الـexe."""
    spec = Path("packaging/omnianalyzer.spec").read_text(encoding="utf-8")
    assert '"omni/ui/fonts"' in spec


def test_qt_registers_the_bundled_arabic_family() -> None:
    """واجهة Qt كمان: العائلة العربية المضمّنة مسجّلة قبل أي شاشة."""
    from PySide6.QtGui import QFontDatabase  # noqa: PLC0415 - needs the app first
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    from omni.ui.fonts import FAMILIES, register_fonts  # noqa: PLC0415

    app = QApplication.instance() or QApplication([])
    assert app is not None
    families = register_fonts()
    assert FAMILIES["arabic"] in families
    assert FAMILIES["arabic"] in QFontDatabase.families()
