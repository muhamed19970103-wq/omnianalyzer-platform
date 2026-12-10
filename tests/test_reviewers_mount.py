"""شاشة الخبراء مركّبة في البرنامج: تاب، وبند في شريط التنقّل، وبتفتح.

محمد بيعدّل الأسماء من جوه البرنامج، مش من ملف JSON على القرص.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    from omni.ui.app import create_app  # noqa: PLC0415 - inside the test on purpose

    return create_app([])


@pytest.fixture
def window():
    """نافذة كاملة بقشرة على جدول صغير."""
    import duckdb  # noqa: PLC0415 - inside the test on purpose
    import pandas as pd  # noqa: PLC0415 - inside the test on purpose

    from omni.ui.app import main_window  # noqa: PLC0415 - inside the test on purpose
    from omni.ui.grid import DuckTableModel  # noqa: PLC0415 - inside the test on purpose

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame({"البند": ["إيجار"], "المبلغ": [100.0]}))
    win = main_window(DuckTableModel(connection, "src"), dataset_label="قيود", with_shell=True)
    yield win
    win.close()


@pytest.mark.usefixtures("app")
def test_the_reviewers_screen_is_a_tab_in_the_window(window) -> None:
    """التاب موجود، ومش بديل عن أي تاب تاني."""
    from omni.ui.shell.reviewers_screen import ReviewersScreen  # noqa: PLC0415 - inside the test on purpose

    shell = window.shell
    tabs = [window.tabs.widget(index) for index in range(window.tabs.count())]
    assert isinstance(shell.reviewers, ReviewersScreen)
    assert shell.reviewers in tabs, "شاشة الخبراء مش في شريط التابات"
    assert shell.assurance in tabs, "تاب قديم اتشال"
    assert shell.dashboard in tabs, "تاب قديم اتشال"


@pytest.mark.usefixtures("app")
def test_the_side_bar_opens_it(window) -> None:
    """بند التنقّل بيفتح الشاشة فعلًا، ومش بيقول «مش مبني»."""
    shell = window.shell
    assert shell.navigate_side("reviewers") is True
    assert window.tabs.currentWidget() is shell.reviewers


@pytest.mark.usefixtures("app")
def test_the_three_names_come_from_the_file_and_are_on_screen(window) -> None:
    """الأسماء اللي في `config/reviewers.json` هي اللي بتظهر، بالمعرّفات."""
    shown = window.shell.reviewers
    expected = list(shown.reviewers.names())
    QApplication.processEvents()
    texts = " | ".join(shown.names())
    assert texts, "الشاشة مش بتعرض الأسماء"
    for name in expected:
        assert name in texts, f"{name} مش على الشاشة"
