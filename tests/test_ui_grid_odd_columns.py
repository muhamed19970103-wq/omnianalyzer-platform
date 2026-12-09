"""أسماء أعمدة من ملف حقيقي: عربي، مسافات، أقواس، نقاط.

الاسم «طبقة نص» كان بيقتل النافذة: `identifier` كان بيرفض أي اسم مش identifier
بايثون، والاستثناء بيطلع من `_fetch` لـ`raw_value` فبيموت البرنامج قبل ما يفتح.
الاختبار بيثبت الحالتين: الاسم الغريب بيتقرأ، والخلية اللي بتفشل بتقول كلمة مش
بتوقع النافذة.
"""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

from omni.viz.aggregate import identifier

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt

from omni.branding.catalog import t
from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel

#: أسماء أعمدة زي اللي قارئ PDF بيطلعها من فاتورة عربية حقيقية.
ODD_NAMES = ["طبقة نص", "المبلغ (ج.م)", "رقم.قومي", "البند / البيان"]


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def model() -> DuckTableModel:
    """جدول بأعمدة أسماؤها مش identifiers، وفيه صف واحد."""
    frame = pd.DataFrame(
        {
            ODD_NAMES[0]: ["سطر أول"],
            ODD_NAMES[1]: [410.40],
            ODD_NAMES[2]: ["29001011234567"],
            ODD_NAMES[3]: ["إيرادات"],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


def test_a_column_named_in_arabic_with_a_space_is_read() -> None:
    table = model()

    assert table.columnCount() == len(ODD_NAMES) + 1, "عمود الترقيم + أعمدة الملف"
    labels = [table.column_label(column) for column in range(table.columnCount())]
    for name in ODD_NAMES:
        assert name in labels, f"العمود {name!r} مش في العناوين: {labels}"


def test_the_cells_of_an_oddly_named_column_hold_their_values() -> None:
    table = model()
    index = table.index(0, table.columnCount() - 1)

    shown = table.data(index, int(Qt.ItemDataRole.DisplayRole))

    assert shown, "الخلية رجعت فاضية لعمود اسمه فيه مسافة وقوس"
    assert table.raw_value(0, table.columnCount() - 1) is not None


def test_a_cell_that_cannot_be_read_is_a_message_not_a_crash() -> None:
    table = model()
    connection = table.connection
    connection.execute("DROP VIEW src")
    index = table.index(0, table.columnCount() - 1)

    shown = table.data(index, int(Qt.ItemDataRole.DisplayRole))

    assert shown == t("shell.grid.cell_error"), shown
    assert table.last_error, "الخطأ مش مسجّل، فمش ممكن يتحكي للمستخدم"


def test_identifier_quotes_a_name_instead_of_refusing_it() -> None:
    assert identifier("plain") == "plain"
    assert identifier("طبقة نص") == '"طبقة نص"'
    assert identifier('say "hi"') == '"say ""hi"""'


def test_a_name_that_is_not_a_string_is_still_refused() -> None:
    with pytest.raises(ValueError, match="not a column name"):
        identifier("")
