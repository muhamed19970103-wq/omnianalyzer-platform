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
