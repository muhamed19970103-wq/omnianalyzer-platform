"""شاشة كشف البنك: الأرقام فوق، والحالة بتقول الحقيقة لما الرصيد ميتطابقش.

المراجع بيدور على أربع أرقام: بنود الكشف، كام بند في الكشف ملهوش مقابل، كام بند
في الدفاتر ملهوش مقابل، والفرق. والحالة لازم تقول «مش مطابق» بالفرق، أو «مفيش
رصيد للمقارنة» لو الملف مفيهوش رصيد ختامي — مش تسكت ويبقى شكلها تمام.
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_bank import CAMT
from omni.branding import catalog as strings
from omni.imports.statement import STATEMENT_COLUMNS
from omni.ui.app import create_app
from omni.ui.shell import bank_screen
from omni.ui.shell.bank_screen import BankScreen

MODULE = Path(__file__).resolve().parents[1] / "src" / "omni" / "ui" / "shell" / "bank_screen.py"

BOOK_BOTH = [
    {
        "date": "2026-01-02",
        "reference": "CAMT1",
        "debit": None,
        "credit": "1500.00",
        "description": "ACME SUPPLIES INVOICE 42",
    },
    {
        "date": "2026-01-10",
        "reference": "CAMT2",
        "debit": "2500.00",
        "credit": None,
        "description": "SALARY JAN",
    },
]
BOOK_ONE = BOOK_BOTH[:1]


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def _statement(tmp_path: Path, text: str = CAMT, name: str = "s.camt") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _screen(tmp_path: Path, book: list[dict[str, object]], balance: str = "6000.00") -> BankScreen:
    screen = BankScreen("light")
    assert screen.open_statement(_statement(tmp_path))
    screen.set_book_rows(book, balance=balance)
    return screen


def test_the_four_numbers_are_on_the_screen_before_any_reconciliation(tmp_path: Path) -> None:
    """أول ما الكشف يتفتح: عدد بنوده ظاهر، والباقي «—» لحد المطابقة."""
    screen = BankScreen("light")
    assert screen.open_statement(_statement(tmp_path))
    assert screen.stat_texts()[0] == "4"
    assert screen.stat_texts()[1:] == ["—", "—", "—"]


def test_a_matching_statement_says_zero_difference(tmp_path: Path) -> None:
    """الدفاتر فيها الحركتين: الفرق صفر، ومفيش بند بلا مقابل."""
    screen = _screen(tmp_path, BOOK_BOTH)
    screen.run_reconcile()
    assert screen.summary_text() == "مطابق: الفرق صفر."
    assert screen.stat_texts() == ["4", "0", "0", "0.00"]


def test_a_missing_book_line_shows_the_difference(tmp_path: Path) -> None:
    """الدفاتر ناقصةها حركة: الشاشة بتقول مش مطابق، وبكام، وبند بلا مقابل واحد."""
    screen = _screen(tmp_path, BOOK_ONE)
    screen.run_reconcile()
    assert screen.summary_text() == "مش مطابق: الفرق 2,500.00."
    assert screen.stat_texts()[1] == "1"


def test_a_statement_without_a_closing_balance_says_so(tmp_path: Path) -> None:
    """مفيش رصيد ختامي: الشاشة بتقول مفيش رصيد للمقارنة، والفرق «—» مش 0.00.

    البطاقة اللي جنب السطر هي اللي المراجع بيبص عليها. «0.00» معناها مفيش فرق،
    والحقيقة إن الفرق مش معروف — فالرقم اللي مش محسوب بيتعرض «—».
    """
    stripped = "\n".join(line for line in CAMT.splitlines() if "<Cd>CLBD</Cd>" not in line)
    screen = BankScreen("light")
    assert screen.open_statement(_statement(tmp_path, stripped, "no-close.camt"))
    screen.set_book_rows(BOOK_BOTH, balance="6000.00")
    screen.run_reconcile()
    assert "مفيش رصيد للمقارنة" in screen.summary_text()
    assert screen.stat_texts()[3] == "—"


def test_a_comma_decimal_statement_is_refused_on_the_screen(tmp_path: Path) -> None:
    """الكشف المخالف بيتقال إنه مرفوض، والجدول بيفضل فاضي."""
    screen = BankScreen("light")
    refused = screen.open_statement(_statement(tmp_path, CAMT.replace(">1500.00<", ">1500,00<")))
    assert refused is False
    assert "مرفوض" in screen.info_text()
    assert screen.stat_texts() == ["—", "—", "—", "—"]


def test_the_footer_page_size_is_the_one_the_screen_asked_for() -> None:
    """الفوتر بيقول نفس اللي الجدول بيقسّم عليه، ومش صفر صف."""
    screen = BankScreen("light")
    footer = screen._table.footer.page_size
    assert footer.currentData() == screen._table._page_size
    assert int(footer.currentData()) > 0


def test_the_table_shows_debit_and_credit_apart(tmp_path: Path) -> None:
    """الجدول بعمودين منفصلين، والصف اللي فيه مدين ملهوش دائن."""
    screen = BankScreen("light")
    screen.open_statement(_statement(tmp_path))
    headers = [column.title for column in screen._table.model.columns]
    assert "مدين" in headers
    assert "دائن" in headers
    assert "المبلغ" not in headers


def _arabic_literals() -> list[str]:
    """النصوص العربية المكتوبة في الملف نفسه، مع استثناء الdocstrings."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"), filename=str(MODULE))
    docstrings = set()
    for node in ast.walk(tree):
        is_scope = isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        )
        if is_scope and node.body and isinstance(node.body[0], ast.Expr):
            docstrings.add(id(node.body[0].value))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        if any("\u0600" <= character <= "\u06ff" for character in node.value):
            found.append(f"{node.lineno}: {node.value}")
    return found


def test_the_screen_spells_no_arabic_word_itself() -> None:
    """ولا كلمة عربية في الملف: العناوين بتيجي من الكتالوج بمفتاح.

    قبل الإصلاح كان فيه ٩ نصوص: ستة عناوين في `_SHOWN` وتلاتة في `_MONEY`،
    والعناوين كانت بتتعرض من النص المكتوب مش من الكتالوج.
    """
    assert _arabic_literals() == []


def test_the_column_titles_follow_the_language() -> None:
    """العنوان بيتغيّر مع اللغة: نفس الشاشة إنجليزي بتوري Date/Reference."""
    arabic_titles = [column.title for column in BankScreen("light")._table.model.columns]
    strings.set_locale("en")
    try:
        english_titles = [column.title for column in BankScreen("light")._table.model.columns]
    finally:
        strings.set_locale(strings.DEFAULT_LOCALE)
    assert arabic_titles == ["التاريخ", "المرجع", "مدين", "دائن", "البيان", "الرصيد"]
    assert english_titles == ["Date", "Reference", "Debit", "Credit", "Description", "Balance"]


def test_the_money_columns_are_numbers_and_the_rest_are_text() -> None:
    """مدين/دائن/الرصيد أعمدة أرقام مصفوفة لليمين — مش نص.

    قبل الإصلاح `_MONEY` كان فيه أسماء عربية والعمود بيتنادى بمفتاح الكتالوج،
    فما كانش بيطابق ولا مرة: التلاتة كانوا `text` ومصفوفين للشمال.
    """
    screen = BankScreen("light")
    columns = {column.title: column for column in screen._table.model.columns}
    for title in ("مدين", "دائن", "الرصيد"):
        assert columns[title].kind == "number", title
        assert columns[title].align == "end", title
    for title in ("التاريخ", "المرجع", "البيان"):
        assert columns[title].kind == "text", title
        assert columns[title].align == "start", title


def test_every_shown_column_key_is_in_the_catalog() -> None:
    """كل مفتاح في `_SHOWN` موجود في الكتالوج، ومفيش مفتاح متكرر."""
    words = strings.load_catalog("ar")
    for key in bank_screen._SHOWN:
        assert key in words, key
    assert len(set(bank_screen._SHOWN)) == len(bank_screen._SHOWN)
    assert set(bank_screen._SHOWN) >= bank_screen._MONEY


def test_every_shown_field_resolves_to_a_statement_column() -> None:
    """كل مفتاح معروض بيلاقي عموده في الكشف، فالجدول مبيقعش على صف فاضي."""
    for key in bank_screen._SHOWN:
        field = bank_screen._field(key)
        assert bank_screen.STATEMENT_FIELDS[field] in STATEMENT_COLUMNS, key


def test_the_loaded_line_counts_the_rows_in_the_right_plural(tmp_path: Path) -> None:
    """«كشف camt: 4 صفوف» — الرقم بكلمته الصح، مش «4 صف» على طول."""
    screen = BankScreen("light")
    screen.open_statement(_statement(tmp_path))
    assert screen.info_text() == "كشف camt: 4 صفوف."
