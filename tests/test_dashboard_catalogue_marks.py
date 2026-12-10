"""كتالوج الداشبورد بيختار «مارك» من المحرك، مش أعمدة بس.

الفجوة اللي الاختبار ده بيثبتها: القوالب الستة في `ui/shell/dashboard.py`
كلها بتضرب `apply_template(aggregation)` وترسم بـ`BarChart` بتاع الشاشة،
فمفيش طريقة تختار مارك من ماركات `viz` الـ28 من الكتالوج.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    from omni.ui.app import create_app  # noqa: PLC0415

    return create_app([])


@pytest.mark.usefixtures("app")
def test_the_catalogue_can_name_a_mark_for_each_template() -> None:
    """كل قالب في الكتالوج بيعرف المارك اللي بيرسمه، والمحرك بيعرف يرسمه."""
    from omni.ui.shell.dashboard import template_marks  # noqa: PLC0415
    from omni.viz.render import SUPPORTED_MARKS  # noqa: PLC0415

    marks = template_marks()
    assert marks, "الكتالوج مالوش ماركات خالص"
    for key, mark in marks.items():
        assert mark in SUPPORTED_MARKS, f"{key}: المارك {mark!r} مش من ماركات المحرك"


@pytest.mark.usefixtures("app")
def test_a_template_can_draw_something_other_than_bars() -> None:
    """الكتالوج مش أعمدة بس: فيه قالب واحد على الأقل ماركه مش عمود."""
    from omni.ui.shell.dashboard import template_marks  # noqa: PLC0415

    assert any(str(mark) != "bar" for mark in template_marks().values()), (
        "كل قوالب الكتالوج لسه أعمدة"
    )


@pytest.mark.usefixtures("app")
def test_a_template_draws_with_the_engine_and_bars_stay_the_interactive_path() -> None:
    """القالب اللي ماركه مش عمود بيرسم بالمحرك، والرجوع لأعمدة بيرجّع التفاعل."""
    import duckdb  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    from omni.ui.grid import DuckTableModel  # noqa: PLC0415
    from omni.ui.shell.dashboard import DashboardScreen  # noqa: PLC0415

    connection = duckdb.connect()
    connection.register(
        "src",
        pd.DataFrame({"البند": ["إيجار", "رواتب", "كهرباء"], "المبلغ": [100.0, 250.0, 40.0]}),
    )
    screen = DashboardScreen(DuckTableModel(connection, "src"), "light")
    screen.resize(900, 600)
    try:
        assert screen.mark() == "bar", "الكارت مش بيبدأ على الأعمدة"
        assert screen.show_mark("line") is True, "المحرك مرسمش الخط"
        assert screen.mark() == "line"
        assert not screen.chart.isVisible(), "الأعمدة لسه ظاهرة فوق رسم المحرك"
        pixmap = screen.picture.pixmap()
        assert pixmap is not None
        assert not pixmap.isNull(), "الصورة اللي المحرك رسمها فاضية"
        # الرجوع لأعمدة بيرجّع المسار التفاعلي زي ما كان.
        screen.show_mark("bar")
        assert screen.mark() == "bar"
        assert screen.chart.isVisibleTo(screen), "الأعمدة مرجعتش"
        assert not screen.picture.isVisible()
    finally:
        screen.close()


@pytest.mark.usefixtures("app")
def test_the_engine_picture_is_scaled_to_the_card_and_not_cropped() -> None:
    """صورة المحرك بتتحجّم على قد الكارت، فمحاورها وأرقامها بتفضل في الصورة.

    العيب اللي الاختبار ده بيحرسه: `setPixmap` بحجمه الأصلي كان بيقصّ أطراف
    الصورة، وأطراف الرسم هي المحور الرأسي وأرقامه وأسماء البنود على الأفقي.
    """
    import duckdb  # noqa: PLC0415 - inside the test on purpose
    import pandas as pd  # noqa: PLC0415 - inside the test on purpose

    from omni.ui.grid import DuckTableModel  # noqa: PLC0415 - inside the test on purpose
    from omni.ui.shell.dashboard import DashboardScreen  # noqa: PLC0415 - inside the test on purpose

    connection = duckdb.connect()
    connection.register(
        "src",
        pd.DataFrame({"البند": ["إيجار", "رواتب", "كهرباء"], "المبلغ": [100.0, 250.0, 40.0]}),
    )
    screen = DashboardScreen(DuckTableModel(connection, "src"), "light")
    screen.resize(700, 420)
    screen.show()
    try:
        assert screen.show_mark("line") is True
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415 - inside the test on purpose

        QApplication.processEvents()
        shown = screen.picture.pixmap()
        assert shown is not None
        assert not shown.isNull()
        assert shown.width() <= screen.picture.width() + 1, "الصورة أعرض من الكارت فبتتقصّ"
        assert shown.height() <= screen.picture.height() + 1, "الصورة أطول من الكارت فبتتقصّ"
    finally:
        screen.close()


def _screen(dataset_label: str = "") -> object:
    """شاشة داشبورد على بيانات صغيرة، بنفس اللي القالب بيرسمه."""
    import duckdb  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    from omni.ui.grid import DuckTableModel  # noqa: PLC0415
    from omni.ui.shell.dashboard import DashboardScreen  # noqa: PLC0415

    connection = duckdb.connect()
    connection.register(
        "src",
        pd.DataFrame({"البند": ["إيجار", "رواتب", "كهرباء"], "المبلغ": [1200.0, 3400.0, 410.0]}),
    )
    screen = DashboardScreen(DuckTableModel(connection, "src"), "light")
    if dataset_label:
        # الشاشة مش جوه نافذة في الاختبار، فـ`window()` بيرجّعها هي؛ اسم الملف
        # في البرنامج الحقيقي بيتحط على النافذة بنفس الاسم ده.
        screen._dataset_label = dataset_label
    return screen


def _spy_on_the_engine(monkeypatch) -> dict[str, object]:
    """نسجّل الspec والستايل اللي الشاشة بتبعتهم للمحرك."""
    import omni.viz.render as engine  # noqa: PLC0415

    captured: dict[str, object] = {}
    real = engine.render

    def spy(spec: object, rows: object, path: object, **kwargs: object) -> object:
        captured["spec"] = spec
        captured["style"] = kwargs.get("style")
        return real(spec, rows, path, **kwargs)

    monkeypatch.setattr(engine, "render", spy)
    return captured


@pytest.mark.usefixtures("app")
def test_the_card_picture_does_not_repeat_the_title_the_card_already_shows(monkeypatch) -> None:
    """العنوان على هيدر الكارت، فالصورة مش بتعيده جواها."""
    captured = _spy_on_the_engine(monkeypatch)
    screen = _screen("مصروفات")
    assert screen.show_mark("line") is True
    style = captured["style"]
    assert style is not None, "الصورة اترسمت من غير ستايل، فالعنوان هيتكرر"
    assert style.show_title is False


@pytest.mark.usefixtures("app")
def test_the_card_names_the_source_file_instead_of_the_hash(monkeypatch) -> None:
    """سطر المصدر على الشاشة اسم ملف؛ البصمة مكانها التقرير."""
    captured = _spy_on_the_engine(monkeypatch)
    screen = _screen("مصروفات")
    assert screen.show_mark("line") is True
    assert captured["spec"].provenance_node_id == "مصروفات"
    assert captured["style"].show_source is True


@pytest.mark.usefixtures("app")
def test_a_screen_without_a_source_name_shows_no_source_line_at_all(monkeypatch) -> None:
    """مفيش اسم مصدر؟ السطر بيتشال، ومفيش بصمة بتاخد مكانه."""
    captured = _spy_on_the_engine(monkeypatch)
    screen = _screen()
    assert screen.show_mark("line") is True
    assert captured["style"].show_source is False
    assert len(str(captured["spec"].provenance_node_id)) == 64
