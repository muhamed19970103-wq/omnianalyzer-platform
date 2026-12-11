"""كل جدول في شاشتي الضمان والمراجعة ليه اسم مقروء لقارئ الشاشة.

العيب اللي الاختبار ده بيحرسه: `DataTable` مكانش بيحطّ `accessibleName` خالص،
فقارئ الشاشة كان بيقف على «جدول» ومايقولش بيانات إيه اللي قدامه. الأزرار
والحقول كانت بتاخد اسمها من نصّها، الجداول لأ.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.ui.app import create_app
from omni.ui.components.data_table import Column, DataTable
from omni.ui.shell.assurance_screen import AssuranceScreen
from omni.ui.shell.review_screen import ReviewScreen


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return create_app([])


def _connection() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "قيود" ("الحساب" VARCHAR, "المبلغ" DOUBLE)')
    connection.execute('INSERT INTO "قيود" VALUES (?, ?)', ("الصندوق", 5000.0))
    return connection


def test_a_table_takes_the_name_it_is_given() -> None:
    table = DataTable([Column("a", "عمود", kind="text")], label="جدول الاختبار")
    assert table.accessibleName() == "جدول الاختبار"
    assert table.view.accessibleName() == "جدول الاختبار"


def test_the_findings_table_has_a_readable_name() -> None:
    screen = AssuranceScreen()
    assert screen._table.accessibleName() == t("shell.assurance.title")


def test_the_sample_table_has_a_readable_name() -> None:
    screen = AssuranceScreen()
    assert screen._sample_table.accessibleName() == t("shell.assurance.sample.title")


def test_the_vat_table_has_a_readable_name() -> None:
    screen = AssuranceScreen()
    assert screen._vat_table.accessibleName() == t("shell.assurance.vat.title")


def test_the_review_queue_has_a_readable_name() -> None:
    screen = ReviewScreen()
    assert screen._table.accessibleName() == t("shell.review.title")


def test_the_review_buttons_and_reason_field_are_named_too() -> None:
    screen = ReviewScreen()
    assert screen._accept.accessibleName() == t("shell.review.accept")
    assert screen._reject.accessibleName() == t("shell.review.reject")
    assert screen._reason.edit.accessibleName() == t("shell.review.reason")


def test_no_table_on_either_screen_is_left_without_a_name() -> None:
    """أي جدول جديد في الشاشتين لازم يتسمّى، وإلا الاختبار ده هيقع."""
    screens = (AssuranceScreen(), ReviewScreen())
    for screen in screens:
        tables = list(screen.findChildren(DataTable))
        assert tables, "الشاشة فيها جداول ومافيش واحد اتفحص"
        for table in tables:
            assert table.accessibleName().strip(), table.objectName()
