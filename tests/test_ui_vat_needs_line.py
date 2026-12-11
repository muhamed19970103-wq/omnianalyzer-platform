"""سطر كارت ض.ق.م لما مصدر ناقص: جملة واحدة تقول المطلوب، مش تشخيص مكرر.

الشاشة كانت بتقول، لكل دور ناقص، «الدفاتر: ناقص، مفيش جدول اسمه يقول إنه الدفاتر»،
وبتكرّر نفس التركيب تلات مرات في سطر واحد. دي جملة مبرمج: طويلة، ومتكررة، وملهاش
معنى للي قاعد قدام الشاشة. المطلوب سطر واحد بالعربي الطبيعي: «المطابقة محتاجة
الدفاتر والإقرار»، والأدوار الناقصة بس، ولو مفيش ناقص السطر يختفي.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import set_locale
from omni.ui.app import create_app
from omni.ui.shell.assurance_screen import AssuranceScreen, VatSource

#: نص التشخيص القديم. وجوده في السطر معناه إن العيب رجع.
OLD_DIAGNOSIS = "مفيش جدول اسمه"

DDL = 'CREATE TABLE "{}" ("period" VARCHAR, "net" DOUBLE, "vat" DOUBLE)'
BARE = 'CREATE TABLE "{}" ("name" VARCHAR, "amount" DOUBLE)'


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def _screen(tables: dict[str, tuple[str, ...]]) -> AssuranceScreen:
    """شاشة على اتصال فيه الجداول دي، والمصدر هو أول جدول."""
    connection = duckdb.connect()
    for name, columns in tables.items():
        shape = DDL if "period" in columns else BARE
        connection.execute(shape.format(name))
        if "period" in columns:
            # صف واحد: الاكتشاف بيطابق الدور بالبيانات، مش باسم الجدول.
            row = f'INSERT INTO "{name}" VALUES (?, ?, ?)'  # noqa: S608 - الاسم من الاختبار
            connection.execute(row, ("2026-01", 100.0, 14.0))
    screen = AssuranceScreen("light")
    screen.set_source(connection, next(iter(tables)))
    return screen


#: الأسماء اللي الاكتشاف بيعرف دوره من اسمه: دفاتر، إقرار، فواتير.
THREE = ("ledger", "vat_return", "sales")

SOURCES = (
    VatSource(view="ledger", period_column="period", vat_column="vat", net_column="net"),
    VatSource(view="vat_return", period_column="period", vat_column="vat"),
    VatSource(view="sales", period_column="period", vat_column="vat"),
)


def test_the_old_repeating_diagnosis_is_gone() -> None:
    """سطر الحالة ما بقاش فيه «مفيش جدول اسمه»، ولا التركيب القديم المتكرر."""
    screen = _screen({"sales": ("period", "net", "vat")})
    text = screen._vat_choice.text()
    assert OLD_DIAGNOSIS not in text, text
    assert text.count("محتاجة") == 1, text


def test_the_line_says_what_is_needed_once() -> None:
    """جملة واحدة: «المطابقة محتاجة الدفاتر والإقرار» — الأدوار الناقصة بس."""
    screen = _screen({"sales": ("period", "net", "vat")})
    needed = screen._vat_choice.text().split(" · ")[0]
    assert needed == "المطابقة محتاجة الدفاتر والإقرار", needed
    assert "الفواتير" not in needed, needed


def test_three_missing_roles_are_joined_the_way_arabic_joins_them() -> None:
    """التلاتة ناقصين: «الدفاتر والإقرار والفواتير» بواو، مش قايمة مفصولة بفواصل."""
    screen = _screen({"notes": ("name", "amount")})
    assert screen._vat_choice.text() == "المطابقة محتاجة الدفاتر والإقرار والفواتير"


def test_the_line_disappears_when_all_three_are_set() -> None:
    """التلاتة متظبطين: مفيش «محتاجة» خالص، والسطر بيرجع يقول المصادر المختارة."""
    connection = duckdb.connect()
    for name in THREE:
        connection.execute(DDL.format(name))
        row = f'INSERT INTO "{name}" VALUES (?, ?, ?)'  # noqa: S608 - الاسم من الاختبار
        connection.execute(row, ("2026-01", 100.0, 14.0))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger")
    screen.set_vat_sources(*SOURCES)
    text = screen._vat_choice.text()
    assert "محتاجة" not in text, text
    assert text.count("عمود") == 3, text


def test_the_summary_says_missing_with_a_noun() -> None:
    """العنوان الفرعي: «ناقصة: …» مش «ناقص، …» — الكلمة لوحدها قبل قايمة مش عربي."""
    screen = _screen({"sales": ("period", "net", "vat")})
    summary = screen._vat_summary.text()
    assert summary == "المطابقة مش جاهزة. ناقصة: الدفاتر، الإقرار.", summary


def test_the_english_line_says_the_same_thing() -> None:
    """نفس الجملة في الإنجليزي، ومفيهاش نص التشخيص القديم."""
    set_locale("ar")
    try:
        set_locale("en")
        screen = _screen({"notes": ("name", "amount")})
        assert screen._vat_choice.text() == "Reconciliation needs Ledger and Return and Invoices"
    finally:
        set_locale("ar")
