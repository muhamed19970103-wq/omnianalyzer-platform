"""تصدير اللوحة: نفس أرقام الشاشة في ملف واحد يفتح لوحده.

الاختبارات بتفتح النافذة الحقيقية، وبتقرا الملف اللي اتكتب — مش بتراجع نص في
الذاكرة — لأن العيب اللي بيتلقط هنا هو اللي محمد هيشوفه في الملف.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from omni import __version__
from omni.branding.catalog import t
from omni.commercial import guards
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell import controller as controller_module
from omni.ui.shell.dashboard_export import build_document, export_html


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """مشروع فيه ستة صفوف وأرقام معروفة، فالناتج يتقاس."""
    frame = pd.DataFrame(
        {
            "المنطقة": ["الجيزة", "القاهرة", "الإسكندرية", "أسيوط", "طنطا", "المنصورة"],
            "العميل": ["شركة النور", "مصنع الدلتا", "مكتب الجيزة", "قناة السويس", "أسيوط", "طنطا"],
            "المبلغ": [12500.0, 8400.0, 3150.0, 46000.0, 7800.0, 2200.0],
        }
    )
    connection = duckdb.connect()
    connection.register("مبيعات", frame)
    win = main_window(
        DuckTableModel(connection, "مبيعات"), dataset_label="مراجعة 2026", with_shell=True
    )
    win.shell.dashboard.set_model(win.grid.model())
    yield win
    win.close()


def _export(window, tmp_path: Path) -> Path:
    """صدّر اللوحة زي ما الزرار بيعمل، وارجّع الملف."""
    target = tmp_path / "لوحة.html"
    return export_html(window.shell.dashboard, target)


def test_the_export_carries_the_same_numbers_as_the_screen(window, tmp_path: Path) -> None:
    """مجموع الكروت على الشاشة هو نفسه المكتوب في الملف، مش حساب تاني."""
    screen = window.shell.dashboard
    totals = screen.totals()
    written = _export(window, tmp_path)

    page = written.read_text(encoding="utf-8")
    assert f"{totals['total']:,.2f}" in page
    assert f"{int(totals['rows']):,}" in page
    assert f"{totals['average']:,.2f}" in page


def test_the_file_is_one_page_that_needs_nothing_beside_it(window, tmp_path: Path) -> None:
    """صفحة واحدة RTL: الشارت SVG جوّاها، ومفيش أي ملف برّاني بتنده عليه."""
    page = _export(window, tmp_path).read_text(encoding="utf-8")

    assert 'dir="rtl"' in page
    assert "<svg" in page
    assert "<table>" in page
    for outside in ('<link', 'src="http', "src='http", "<script"):
        assert outside not in page


def test_the_stamp_names_the_project_the_date_and_the_version(window, tmp_path: Path) -> None:
    """الملف بيقول من إيه وامتى وبأي نسخة، قبل ما حد يسأل."""
    page = _export(window, tmp_path).read_text(encoding="utf-8")

    assert "مراجعة 2026" in page
    assert __version__ in page
    assert t("shell.dashboard_export.stamp_title") in page


def test_a_dashboard_without_numbers_writes_no_file() -> None:
    """لوحة مالهاش أرقام: مفيش ملف، ورسالة بتقول السبب — مش صفحة أصفار."""
    connection = duckdb.connect()
    connection.register("فاضي", pd.DataFrame({"الاسم": ["أ", "ب"]}))
    empty = main_window(DuckTableModel(connection, "فاضي"), dataset_label="فاضي", with_shell=True)
    empty.shell.dashboard.set_model(empty.grid.model())

    with pytest.raises(ValueError, match="تتصدّر"):
        build_document(empty.shell.dashboard)
    empty.close()


def test_the_ribbon_button_exports_through_the_picker(window, tmp_path: Path, monkeypatch) -> None:
    """الزرار موجود، وبيفتح المنتقي، وبيكتب الملف في المكان اللي اتختار."""
    assert "dashboard_export" in window.shell.ribbon.buttons()
    target = tmp_path / "من-الزرار.html"
    monkeypatch.setattr(
        controller_module, "ask_dashboard_format", lambda _parent: t("shell.dashboard_export.html")
    )
    monkeypatch.setattr(
        controller_module.QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(target), "")
    )

    written = window.shell.export_dashboard()

    assert written is not None
    assert written.exists()
    assert written.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_choosing_powerpoint_writes_nothing_yet(window, monkeypatch) -> None:
    """PowerPoint معروض في القايمة بس لسه: الاختيار بيسيب الشاشة زي ما هي."""
    called: list[str] = []
    monkeypatch.setattr(
        controller_module, "ask_dashboard_format", lambda _parent: None
    )
    monkeypatch.setattr(
        controller_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: called.append("asked") or ("", ""),
    )

    assert window.shell.export_dashboard() is None
    assert called == []


def test_the_export_is_not_gated_in_the_office_build() -> None:
    """البناء اللي بيتسلّم للمكتب مش تجاري، فالبوابة مش بتسأل — زي PNG/SVG.

    لو البناء ده اتغيّر لبناء تجاري، الاختبار ده هيفشل، وده المقصود: يفضّح
    الاختلاف بين تصدير اللوحة وتصدير الشاشة قبل أي نسخة بيعية.
    """
    assert guards.commercial_build() is False
    assert guards.refusal("chart") is None


def test_no_english_aggregation_word_in_the_page(window, tmp_path: Path) -> None:
    """صفحة عربية بالكامل: مفيش `sum(value)` ولا «مجمّع: sum» في الشارت."""
    page = _export(window, tmp_path).read_text(encoding="utf-8")

    assert "sum(" not in page
    assert "مجمّع: sum" not in page
