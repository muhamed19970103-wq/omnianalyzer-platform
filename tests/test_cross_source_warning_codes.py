"""كل تحذير من طبقة القراءة لازم يبقى كود تقدر الشاشة تترجمه.

الشاشة عربية: التحذير اللي بيوصلها كجملة إنجليزي بتعرضه زي ما هو، فالمحاسب
بيقرا إنجليزي على رقم هو معتمد عليه. التحذير هنا لازم يبدأ بكود، والجملة
الإنجليزي تفضل بعده كـfallback لقارئ تاني مش الشاشة.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from omni.analysis.cross_source.adapters import from_mapping, from_pdf_text
from omni.analysis.cross_source.records import SourceKind, SourceStamp

STAMP = SourceStamp(kind=SourceKind.CSV, uri="x.csv", location="row 2")
CODED = re.compile(r"^[a-z_]+:")


def codes_of(row: dict[str, object]) -> list[str]:
    """أكواد التحذيرات لصف واحد، بالترتيب."""
    _, report = from_mapping(row, source=STAMP)
    return [warning.split(":", 1)[0] for warning in report.warnings]


def test_no_warning_is_a_bare_english_sentence() -> None:
    """الأربع حالات كلها تطلع أكواد، مفيش جملة إنجليزي بلا كود."""
    rows: list[dict[str, object]] = [
        {"amount": 1234.5, "currency": "XYZ", "name": "شركة"},
        {"amount": "n/a", "currency": "EGP", "name": "شركة"},
        {"name": "شركة", "Name": "شركة تانية"},
        {"amount": 99.25, "name": "شركة"},
    ]
    for row in rows:
        _, report = from_mapping(row, source=STAMP)
        assert report.warnings, row
        for warning in report.warnings:
            assert CODED.match(warning), warning
            assert " | " in warning, warning


def test_a_dirty_amount_cell_warns_instead_of_raising() -> None:
    """خلية فيها نص مش رقم تبقى تحذير، مش استثناء."""
    record, report = from_mapping(
        {"amount": "n/a", "currency": "EGP", "name": "شركة"}, source=STAMP
    )
    assert record.amount is None
    assert "amount" in codes_of({"amount": "n/a", "name": "شركة"})
    assert any(warning.startswith("amount:amount=n/a") for warning in report.warnings)


def test_an_unknown_currency_carries_its_code_and_value() -> None:
    """العملة الغريبة بتوصل بكودها وبقيمتها، مش بجملة."""
    _, report = from_mapping({"amount": "10", "currency": "XYZ"}, source=STAMP)
    assert "unknown_currency:XYZ" in [warning.split(" | ")[0] for warning in report.warnings]


def test_a_float_amount_names_the_column_it_came_from() -> None:
    """خانة الـfloat بتسمّي العمود اللي جت منه عشان الشاشة تقوله للمستخدم."""
    record, report = from_mapping({"amount": 1234.5, "name": "شركة"}, source=STAMP)
    assert str(record.amount) == "1234.5"
    assert report.amount_from_float is True
    assert any(warning.startswith("float:amount") for warning in report.warnings)


def test_a_repeated_label_is_coded() -> None:
    """الليبل المكرر في مستند بيتحول لكود، مش جملة."""
    _, report = from_pdf_text(
        "الاسم: شركة أ\nالاسم: شركة ب\nالإجمالي: 100.00",
        uri="invoice.pdf",
        page="1",
    )
    assert "label_twice" in [warning.split(":", 1)[0] for warning in report.warnings]


@pytest.mark.parametrize(
    "row",
    [
        {"amount": 1234.5, "currency": "XYZ", "name": "شركة"},
        {"amount": "n/a", "name": "شركة"},
    ],
)
def test_every_code_the_reader_sends_has_a_translation_key(row: dict[str, object]) -> None:
    """كل كود بيطلع من المحوّل له مفتاح في كتالوج الواجهة."""
    catalog = json.loads(Path("src/omni/branding/strings/ar.json").read_text(encoding="utf-8"))
    prefix = "shell.cross_source.warn."
    known = {key.rsplit(".", 1)[-1] for key in catalog if key.startswith(prefix)}
    _, report = from_mapping(row, source=STAMP)
    for warning in report.warnings:
        code = warning.split(":", 1)[0]
        assert code in known, f"{code} has no shell.cross_source.warn.{code} key"
