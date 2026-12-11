"""بوابة الاستيراد: الملف اللي المستخدم شافه هو الملف اللي دخل، والرقم زي ما هو.

كل تست هنا بيشغّل مسار الاستيراد الحقيقي (``preview`` ثم ``execute``) على ملف
بيتكتب جوه التست، مفيش ملفات خارجية ومفيش Qt ومفيش ويندوز. الأربعة الأولى
بيفشلوا على f3f07ab ومتوقع إنهم يعدّوا في دفعة الإصلاح، والباقي معلّم
``xfail(strict=True)`` برقم العيب: لما يتصلّح، الـstrict بيرجع أحمر ويقول لنا
نقلبه لتست عادي.

الأرقام المرجعية: docs/OPEN-DEFECTS.md مش مصدر الحقيقة هنا، الكود هو.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import duckdb
import openpyxl
import pytest

from omni.core.exceptions import OmniValueError
from omni.imports import ImportRequest, execute, preview

#: السقف اللي readers/bounds.py بيحرسه لأي جزء داخل حاوية: 128 ميجا.
PART_LIMIT_BYTES = 128 * 1024 * 1024


def _load(path: Path, *, sheet: str | None = None, storage: Path | None = None) -> tuple[Any, Any]:
    """اقرأ الملف كمعاينة، وبعدين حمّله في اتصال جديد، ورجّع الاتنين."""
    shown = preview(ImportRequest(path, "t", sheet=sheet))
    connection = duckdb.connect()
    execute(ImportRequest(path, "t", sheet=sheet), connection, storage=storage)
    return shown, connection


def _amounts(connection: Any) -> tuple[list[str], list[Any]]:
    """أنواع الأعمدة وقيم عمود المبلغ، بالترتيب."""
    kinds = [str(row[1]) for row in connection.execute('describe "t"').fetchall()]
    values = [row[1] for row in connection.execute('select * from "t"').fetchall()]
    return kinds, values


# --------------------------------------------------------------------------- A1


def test_the_chosen_sheet_is_the_sheet_that_loads(tmp_path: Path) -> None:
    """الورقة اللي المستخدم اختارها في المعاينة هي اللي لازم تتحمّل، مش الأولى.

    مصنف فيه ورقتين، كل واحدة جدول سليم. المستخدم اختار التانية، المعاينة
    عرضت أعمدتها، والتحميل لازم يدخل نفس الأعمدية. لو دخلت الأولى، فالمستخدم
    بيحلّل ورقة تانية وهو فاكر إنه على اللي شافها.
    """
    path = tmp_path / "two_sheets.xlsx"
    workbook = openpyxl.Workbook()
    first = workbook.active
    first.title = "Sales"
    first.append(["month", "total"])
    first.append(["Jan", 100])
    second = workbook.create_sheet("Purchases")
    second.append(["vendor", "amount"])
    second.append(["Acme", 700])
    workbook.save(path)

    shown = preview(ImportRequest(path, "t", sheet="Purchases"))
    connection = duckdb.connect()
    execute(ImportRequest(path, "t", sheet="Purchases"), connection)

    loaded = tuple(str(row[0]) for row in connection.execute('describe "t"').fetchall())
    assert shown.columns == ("vendor", "amount")
    assert loaded == shown.columns, f"preview showed {shown.columns} but the table holds {loaded}"


# --------------------------------------------------------------------------- A2


def test_an_integer_amount_with_a_thousands_separator_keeps_its_value(tmp_path: Path) -> None:
    """«1,234» لازم تتحمّل 1234. النهارده بترجع فراغ.

    العمود اللي بعد تنضيف الفواصل مبقى فيه كسر عشري بيروح فرع BIGINT في
    ``retype_parquet``، والفرع ده بيحوّل النص الخام (فيه فاصلة) بدل النص المنضّف،
    فالقيمة تبقى NULL. والمعاينة بتقول 1234، يعني اللي على الشاشة مش اللي في الجدول.
    """
    path = tmp_path / "thousands_int.csv"
    path.write_text('name,amount\nAli,"1,234"\nSara,"12,500"\n', encoding="utf-8")

    shown, connection = _load(path, storage=tmp_path / "store")
    kinds, values = _amounts(connection)

    assert [row[1] for row in shown.rows] == [1234, 12500]
    assert kinds[1] != "VARCHAR"
    assert values == [1234, 12500], f"types={kinds} values={values}"


# A2b كان xfail(strict) لحد ما اتصلح: العمود المختلط (قيم مزخرفة وقيم عادية) كان
# بيفقد المزخرفة في مسار Parquet. القيمتين بقوا 1234 و500.25، فالعلامة اتشالت في
# نفس كوميت الإصلاح زي ما الباتش قال.
def test_a_mixed_amount_column_keeps_every_decorated_value(tmp_path: Path) -> None:
    """عمود فيه 900 و«1,234» و«2,000»: التلاتة أرقام، والاتنين المفوصلين بيضيعوا.

    القيمة اللي من غير فاصلة بتعدّي، فالعمود كله بيبقى رقمي، والضائع جوّاه مش
    باين لأي حد: العمود شكله سليم والإجمالي أقل من الحقيقة.
    """
    path = tmp_path / "mixed.csv"
    path.write_text('name,amount\nAli,"1,234"\nSara,900\nOmar,"2,000"\n', encoding="utf-8")

    _shown, connection = _load(path, storage=tmp_path / "store")
    kinds, values = _amounts(connection)

    assert kinds[1] != "VARCHAR"
    assert values == [1234, 900, 2000], f"types={kinds} values={values}"


# --------------------------------------------------------------------------- A3


def test_a_decimal_comma_amount_is_not_multiplied(tmp_path: Path) -> None:
    """«900,00» بمعنى تسعمية، مش تسعين ألف.

    الفاصلة العشرية الأوروبية (والفاصلة المصرية) بتتشال زي فاصلة الآلاف، فالمبلغ
    بيتضاعف ١٠٠ مرة أو بيتقسم ١٠٠٠ مرة. المعاينة بتقراه صح بـread_number، والجدول
    بيحمل حاجة تانية.
    """
    path = tmp_path / "decimal_comma.csv"
    path.write_text("الاسم;المبلغ\nأحمد;900,00\nسارة;1234,50\n", encoding="utf-8")

    shown, connection = _load(path, storage=tmp_path / "store")
    kinds, values = _amounts(connection)

    assert [str(row[1]) for row in shown.rows] == ["900.00", "1234.50"]
    assert kinds[1] != "VARCHAR"
    assert values == [900.0, 1234.5], f"types={kinds} values={values}"


# --------------------------------------------------------------------------- A4


def test_arabic_indic_digits_load_as_numbers(tmp_path: Path) -> None:
    """«١٢٣٤٫٥٠» رقم، مش نص. العمود اللي بيتحمل نص مالوش جمع ولا ترتيب.

    المعاينة بتحوّله رقم عن طريق read_number، والتحميل بيسيبه نص لأنه بيدوّر على
    النقطة اللاتينية بس.
    """
    path = tmp_path / "arabic_indic.csv"
    path.write_text("name,amount\nAli,١٢٣٤٫٥٠\nSara,٩٠٠\n", encoding="utf-8")

    shown, connection = _load(path, storage=tmp_path / "store")
    kinds, values = _amounts(connection)

    assert [str(row[1]) for row in shown.rows] == ["1234.50", "900"]
    assert kinds[1] != "VARCHAR", f"the amount column stayed {kinds[1]}"
    assert values == [1234.5, 900], f"types={kinds} values={values}"


# --------------------------------------------------------------------------- E1


@pytest.mark.xfail(
    strict=True,
    reason="E1: عدّاد الصفوف في المعاينة بيعدّ سطور مش صفوف (imports/service.py:386-390)",
)
def test_the_preview_row_count_counts_records_not_lines(tmp_path: Path) -> None:
    """خلية فيها تلات سطور هي صف واحد. العدّاد بيقول 4 والجدول فيه 2.

    الرقم ده بيتعرض للمستخدم كأنه حقيقة، وبيتغير معاه حكمه على الملف.
    """
    path = tmp_path / "multiline.csv"
    path.write_text('id,note\n1,"one\ntwo\nthree"\n2,short\n', encoding="utf-8")

    shown, connection = _load(path, storage=tmp_path / "store")
    rows = connection.execute('select count(*) from "t"').fetchone()[0]

    assert shown.row_count == rows, f"preview says {shown.row_count}, the table holds {rows}"


# --------------------------------------------------------------------------- E2


@pytest.mark.xfail(
    strict=True,
    reason="E2: سطور فاضية قبل الهيدر بتخلي المعاينة تقول 0 أعمدة (imports/service.py:404-445)",
)
def test_leading_blank_lines_do_not_hide_the_header(tmp_path: Path) -> None:
    """ملف بيبدأ بسطور فاضية: الهيدر هو أول سطر فيه بيانات، مش أول سطر في الملف.

    المعاينة النهارده بتعرض صفر أعمدة وملاحظات بتقول للمستخدم إن فيه فاصلة آلاف
    مش مقتبسة، والملف سليم والتحميل نفسه بينجح.
    """
    path = tmp_path / "leading.csv"
    path.write_text("\n\n\nname,amount\nAli,100\nSara,200\n", encoding="utf-8")

    shown = preview(ImportRequest(path, "t"))

    assert shown.columns == ("name", "amount"), f"columns={shown.columns} notes={list(shown.notes)}"


# --------------------------------------------------------------------------- C2


@pytest.mark.xfail(
    strict=True,
    reason="C2: تصدير إكسل UTF-16 بيتعاين صح وبيترفض عند التحميل (ingest/encoding.py:21-22)",
)
def test_a_utf16_export_from_excel_can_be_imported(tmp_path: Path) -> None:
    """«Unicode Text» من إكسل ملف UTF-16LE بعلامة BOM، ولازم يتقرا ويتحمّل.

    المعاينة بتقراه صح، والتحميل بيرفضه لأن اسم الترميز اللي اتختار
    (utf-16-le) مش من الأسماء اللي محرك الاستيراد بيقبلها، وعلامة BOM بتفضل
    جوه اسم أول عمود.
    """
    path = tmp_path / "excel_unicode.csv"
    body = "الاسم\tالمبلغ\nأحمد\t900.00\n".encode("utf-16-le")
    path.write_bytes(b"\xff\xfe" + body)

    shown, connection = _load(path, storage=tmp_path / "store")
    rows = connection.execute('select count(*) from "t"').fetchone()[0]

    assert rows == 1
    assert not shown.columns[0].startswith("\ufeff"), f"header={shown.columns[0]!r}"


# --------------------------------------------------------------------------- C4


@pytest.mark.xfail(
    strict=True,
    reason="C4: CSV بامتداد xlsx. بيترفض كتالف بدل ما يتقرا كـCSV (imports/service.py:243-282)",
)
def test_a_csv_named_xlsx_is_read_as_csv(tmp_path: Path) -> None:
    """الامتداد ادّعاء، والمحتوى دليل. بنك أو نظام قديم بيصدّر CSV باسم xlsx.

    البرنامج عنده قارئ CSV شغال، وعنده sniffer بالبايتات في omni/ingest/sniff.py،
    بس مسار الاستيراد بيثق في الامتداد الأول فبيرفض الملف كإنه مصنف تالف.
    """
    path = tmp_path / "actually_csv.xlsx"
    path.write_text("a,b\n1,2\n", encoding="utf-8")

    shown = preview(ImportRequest(path, "t"))

    assert shown.kind == "csv", f"read as {shown.kind}"


# --------------------------------------------------------------------------- D1


@pytest.mark.xfail(
    strict=True,
    reason="D1: حارس expansion_problem مش مطبق على مسار المصنفات (ingest/readers.py:131-179)",
)
def test_a_workbook_that_expands_past_the_part_limit_is_refused(tmp_path: Path) -> None:
    """ملف 150 كيلوبايت بيفك لـ150 ميجا لازم يترفض قبل أي فك.

    readers/bounds.py بيحرس docx وeml، ومسار المصنفات مابيستدعيهوش. المقاس على
    f3f07ab: المعاينة قبلته وزادت الذاكرة 324 ميجا، والتحميل وصل 1.25 جيجا
    وفشل بـMemoryError. الرفض هنا قبل الفك، مش بعده.
    """
    path = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"><Default Extension="rels" ContentType="application/'
            'vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
            'ContentType="application/xml"/><Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'
            'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'
            'worksheet+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.'
            'openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" '
            'r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.'
            'openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        with archive.open("xl/worksheets/sheet1.xml", "w") as part:
            part.write(
                b'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/'
                b'spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr">'
                b"<is><t>"
            )
            written = 0
            while written < PART_LIMIT_BYTES + (16 * 1024 * 1024):
                part.write(b"A" * (1 << 20))
                written += 1 << 20
            part.write(b"</t></is></c></row></sheetData></worksheet>")

    with pytest.raises(OmniValueError) as refused:
        preview(ImportRequest(path, "t"))

    assert refused.value.code.startswith("OMNI-"), f"refused without a code: {refused.value!r}"
