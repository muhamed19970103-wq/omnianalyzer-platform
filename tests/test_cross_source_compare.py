"""مقارنة مصدرين: الفرق كرقم، والصفوف اللي في ناحية واحدة، واللي مش مقروء.

المحرك بيزوّج؛ إحنا بنقرا نتيجته وبنحسب الفرق بـ`parse_amount`. الاختبارات دي
بتتأكد إن التلات حالات اللي بتفرق في المراجعة كلها بتطلع، وإن أي صف مش مفهوم
بيظهر بتحذيره بدل ما يتشال.
"""

from __future__ import annotations

from decimal import Decimal

import duckdb

from omni.analysis.cross_source.compare import (
    STATUS_DIFFERS,
    STATUS_ONLY_LEFT,
    STATUS_ONLY_RIGHT,
    STATUS_SAME,
    STATUS_TOTAL,
    STATUS_UNREADABLE,
    SourceSpec,
    _read_warnings,
    compare_sources,
    declared_totals,
    gap_lines,
    normalise_key,
)


def _connection(left: list[tuple], right: list[tuple]) -> duckdb.DuckDBPyConnection:
    """مصدرين بنفس الشكل: مفتاح واسم ومبلغ."""
    connection = duckdb.connect()
    for name, rows in (("اكسل", left), ("بي دي اف", right)):
        connection.execute(
            f'CREATE TABLE "{name}" ("رقم الفاتورة" VARCHAR, "العميل" VARCHAR, "المبلغ" VARCHAR)'
        )
        for row in rows:
            connection.execute(
                f'INSERT INTO "{name}" VALUES (?, ?, ?)',  # noqa: S608 - اسم من القايمة
                row,
            )
    return connection


def _spec(view: str, key: str = "رقم الفاتورة") -> SourceSpec:
    return SourceSpec(label=view, view=view, amount_column="المبلغ", key_column=key)


def test_the_three_states_a_reviewer_cares_about() -> None:
    """متزوّج بفرق، متزوّج مطابق، وموجود في مصدر لوحده — كلهم بيطلعوا."""
    connection = _connection(
        [
            ("F-1", "شركة النور", "1,000.00"),
            ("F-2", "مصنع الدلتا", "2500.50"),
            ("F-3", "مكتب", "400"),
        ],
        [
            ("F-1", "شركة النور", "1000"),
            ("F-2", "مصنع الدلتا", "2000.50"),
            ("F-4", "قناة السويس", "900"),
        ],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    assert comparison.counts == {
        STATUS_DIFFERS: 1,
        STATUS_SAME: 1,
        STATUS_ONLY_LEFT: 1,
        STATUS_ONLY_RIGHT: 1,
        STATUS_UNREADABLE: 0,
    }
    by_key = {row.key: row for row in comparison.rows}
    # الفرق 500 بالظبط، و«1,000.00» في الإكسل اتقريت 1000 مش صفر.
    assert by_key["F-2"].difference == Decimal("500.00")
    assert by_key["F-1"].left == Decimal("1000")
    assert by_key["F-3"].status == STATUS_ONLY_LEFT
    assert by_key["F-4"].status == STATUS_ONLY_RIGHT


def test_the_difference_is_a_decimal_not_a_float() -> None:
    """الفرق decimal: 0.1 + 0.2 مش بيطلع 0.30000000000000004."""
    connection = _connection(
        [("F-1", "أ", "0.3")],
        [("F-1", "أ", "0.2")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    difference = comparison.rows[0].difference
    assert isinstance(difference, Decimal)
    assert difference == Decimal("0.1")


def test_a_row_whose_amount_is_not_a_number_shows_with_its_warning() -> None:
    """خانة المبلغ نص؟ الصف بيفضل في الجدول بحالته وتحذيره، مش بيتشال."""
    connection = _connection(
        [("F-1", "أ", "غير محدد"), ("F-2", "ب", "500")],
        [("F-1", "أ", "500"), ("F-2", "ب", "500")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    by_key = {row.key: row for row in comparison.rows}
    assert by_key["F-1"].status == STATUS_UNREADABLE
    assert any("المبلغ" in warning for warning in by_key["F-1"].warnings)
    assert len(comparison.rows) == 2


def test_unmapped_columns_are_reported_on_the_row() -> None:
    """عمود مش مفهوم بيتكتب على الصف، عشان المراجع يدوّر عليه."""
    connection = _connection([("F-1", "أ", "500")], [("F-1", "أ", "500")])
    connection.execute('ALTER TABLE "اكسل" ADD COLUMN "خانة غريبة" VARCHAR')
    connection.execute('UPDATE "اكسل" SET "خانة غريبة" = \'x\'')
    comparison = compare_sources(connection, _spec("اكسل", ""), _spec("بي دي اف", ""))

    row = comparison.rows[0]
    assert any("unmapped" in warning for warning in row.warnings)


def test_unmapped_columns_are_still_named_once_per_source() -> None:
    """بمفتاح، العمود الغريب مش بيختفي: بيتقال مرة واحدة على المصدر كله."""
    connection = _connection([("F-1", "أ", "500")], [("F-1", "أ", "500")])
    connection.execute('ALTER TABLE "اكسل" ADD COLUMN "خانة غريبة" VARCHAR')

    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    assert "خانة غريبة" in comparison.unmapped_left
    assert comparison.rows[0].warnings == ()


def test_a_key_comparison_is_not_buried_in_the_adapters_noise() -> None:
    """بمفتاح، المحوّل مش شغّال، فتحذيراته مش بتتحط على كل صف وتدفن الفرق."""
    connection = _connection([("F-1", "أ", "500")], [("F-1", "أ", "700")])
    connection.execute('ALTER TABLE "اكسل" ADD COLUMN "خانة غريبة" VARCHAR')

    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    assert comparison.rows[0].warnings == ()
    assert comparison.rows[0].difference == Decimal("-200.00")


def test_without_a_key_the_engine_pairs_and_nothing_disappears() -> None:
    """مفيش مفتاح؟ المحرك يزوّج، وكل صف في المصدرين بيفضل ظاهر في الجدول."""
    connection = _connection(
        [("F-1", "شركة النور للتجارة", "500")],
        [("F-1", "شركة النور للتجاره", "500")],
    )
    comparison = compare_sources(connection, _spec("اكسل", key=""), _spec("بي دي اف", key=""))

    assert len(comparison.rows) == 2
    assert comparison.compared >= 0


def test_the_key_matches_whatever_the_spacing_and_case() -> None:
    """المفتاح بيتطابق مع المسافات الزيادة وحالة الحروف."""
    assert normalise_key("  f-1  ") == normalise_key("F-1")
    connection = _connection([(" f-1 ", "أ", "10")], [("F-1", "أ", "10")])
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    assert comparison.counts[STATUS_SAME] == 1
    assert comparison.counts[STATUS_ONLY_LEFT] == 0


def test_the_differing_rows_come_first() -> None:
    """الجدول بيفتح على اللي محتاج شغل، مش على اللي خلص."""
    connection = _connection(
        [("A", "أ", "10"), ("B", "ب", "10")],
        [("A", "أ", "10"), ("B", "ب", "99")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    assert comparison.rows[0].status == STATUS_DIFFERS
    assert comparison.rows[-1].status == STATUS_SAME


def test_a_difference_says_where_it_is_in_both_sources() -> None:
    """الشاشة بتقول الفرق بكام؛ الاختبار ده بيتأكد إنها بتقول فين كمان.

    من غير المكان، اللي بيشوف «فرق 500» لازم يدوّر على الصف بنفسه في الملفين،
    وده بالظبط الشغل اللي الأداة موجودة تشيله.
    """
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00")],
        [("F-1", "شركة النور", "500.00")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    row = next(item for item in comparison.rows if item.status == STATUS_DIFFERS)
    # الشكل القديم كان «اكسل!row 2»: إنجليزي وتقني في وش المحاسب. الشكل
    # الحالي: اسم المصدر زي ما هو، وكلمة عربية، ومن غير `!`.
    assert row.left_location == "اكسل صف 2"
    assert row.right_location == "بي دي اف صف 2"
    assert row.where == "اكسل صف 2، بي دي اف صف 2"


def test_a_row_in_one_source_only_names_the_place_it_has() -> None:
    """الصف اللي في ناحية واحدة بيقول مكانه في الناحية اللي هو فيها بس."""
    connection = _connection(
        [("F-1", "شركة النور", "100"), ("F-9", "مكتب", "400")],
        [("F-1", "شركة النور", "100")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    only_left = next(item for item in comparison.rows if item.status == STATUS_ONLY_LEFT)
    assert only_left.left_location == "اكسل صف 3"
    assert only_left.right_location == ""
    assert only_left.where == "اكسل صف 3"


def test_a_location_column_wins_over_the_view_row() -> None:
    """لما المصدر بيقول مكانه بنفسه (صفحة في PDF)، المكان ده هو اللي بيتكتب."""
    connection = duckdb.connect()
    connection.execute(
        'CREATE TABLE "بي دي اف" ("رقم الفاتورة" VARCHAR, "المبلغ" VARCHAR, "الصفحة" VARCHAR)'
    )
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-1', '500.00', 'صفحة 7')")
    connection.execute('CREATE TABLE "اكسل" ("رقم الفاتورة" VARCHAR, "المبلغ" VARCHAR)')
    connection.execute("INSERT INTO \"اكسل\" VALUES ('F-1', '1000.00')")
    left = _spec("اكسل")
    right = SourceSpec(
        label="بي دي اف",
        view="بي دي اف",
        amount_column="المبلغ",
        key_column="رقم الفاتورة",
        location_column="الصفحة",
    )
    comparison = compare_sources(connection, left, right)
    row = next(item for item in comparison.rows if item.status == STATUS_DIFFERS)
    assert row.right_location == "بي دي اف صفحة 7"
    assert row.left_location == "اكسل صف 2"


def test_two_columns_pair_what_one_column_collides() -> None:
    """مفتاح من عمودين: رقم الفاتورة لوحده بيتكرر، و«الفاتورة + العميل» بيميّز.

    قبل كده الصف التاني كان بيتقرا «مكرر» ويفضل بلا قسيم، والمحاسب يشوف فرق
    مش موجود.
    """
    connection = duckdb.connect()
    for name in ("اكسل", "بي دي اف"):
        connection.execute(
            f'CREATE TABLE "{name}" ("رقم الفاتورة" VARCHAR, "العميل" VARCHAR, "المبلغ" VARCHAR)'
        )
    connection.execute("INSERT INTO \"اكسل\" VALUES ('F-1', 'النور', '1000.00')")
    connection.execute("INSERT INTO \"اكسل\" VALUES ('F-1', 'الدلتا', '500.00')")
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-1', 'النور', '1000.00')")
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-1', 'الدلتا', '450.00')")

    single = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    assert any(note.startswith("duplicate:") for note in single.notes)

    left = SourceSpec(
        label="اكسل", view="اكسل", amount_column="المبلغ", key_columns=("رقم الفاتورة", "العميل")
    )
    right = SourceSpec(
        label="بي دي اف",
        view="بي دي اف",
        amount_column="المبلغ",
        key_columns=("رقم الفاتورة", "العميل"),
    )
    paired = compare_sources(connection, left, right)
    assert not paired.notes, paired.notes
    assert paired.counts[STATUS_SAME] == 1
    assert paired.counts[STATUS_DIFFERS] == 1
    by_key = {row.key: row for row in paired.rows}
    assert by_key["F-1 · الدلتا"].difference == Decimal("50.00")


def test_the_total_difference_comes_before_the_rows_that_make_it() -> None:
    """الفرق الكلي = إجمالي الأول ناقص إجمالي التاني، وبيساوي مجموع فروق الصفوف."""
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00"), ("F-2", "مصنع الدلتا", "2500.50")],
        [("F-1", "شركة النور", "900.00"), ("F-2", "مصنع الدلتا", "2000.50")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    totals = comparison.totals

    assert totals.left == Decimal("3500.50")
    assert totals.right == Decimal("2900.50")
    assert totals.difference == Decimal("600.00")
    assert totals.rows_left == 2
    assert totals.rows_right == 2
    row_sum = sum(row.difference for row in comparison.rows if row.difference is not None)
    assert row_sum == totals.difference


def test_the_total_covers_rows_that_exist_in_one_source() -> None:
    """الصف الموجود في ناحية واحدة بيدخل في إجمالي ناحيته، فالفرق الكلي بيبان."""
    connection = _connection(
        [("F-1", "شركة النور", "100.00"), ("F-2", "مكتب", "400.00")],
        [("F-1", "شركة النور", "100.00")],
    )
    totals = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف")).totals

    assert totals.left == Decimal("500.00")
    assert totals.right == Decimal("100.00")
    assert totals.difference == Decimal("400.00")
    assert (totals.rows_left, totals.rows_right) == (2, 1)


def test_the_gap_lines_add_up_to_the_total_difference() -> None:
    """الصفوف اللي بتكوّن الفرق: مجموع أثرها = الفرق الكلي، والأكبر أثرًا الأول."""
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00"), ("F-2", "مكتب", "400.00")],
        [("F-1", "شركة النور", "900.00"), ("F-3", "الدلتا", "150.00")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    lines = gap_lines(comparison)

    assert sum(line.contribution for line in lines) == comparison.totals.difference
    assert [line.key for line in lines] == ["F-2", "F-3", "F-1"]
    assert [line.contribution for line in lines] == [
        Decimal("400.00"),
        Decimal("-150.00"),
        Decimal("100.00"),
    ]
    # الصف المطابق مش في القايمة: أثره صفر ومش بيفسّر أي فرق.
    assert all(line.key != "F-9" for line in lines)


def test_the_difference_column_adds_up_to_the_total_difference() -> None:
    """مجموع عمود الفرق = الفرق الكلي، حتى مع صفوف في ناحية واحدة.

    الصف الموجود في مصدر واحد بيفرقه بمبلغه بالإشارة: 900 في sales بس = +900،
    120 في invoice بس = −120. قبل كده كان بيتساب فاضي، فاللي بيجمع العمود
    بيطلع 500 بدل 1,280.
    """
    connection = _connection(
        [
            ("F-1", "شركة النيل", "410.40"),
            ("F-2", "شركة الدلتا", "2500.50"),
            ("F-3", "مكتب الجيزة", "400.00"),
            ("F-4", "قناة السويس", "900.00"),
        ],
        [
            ("F-1", "شركة النيل", "410.40"),
            ("F-2", "شركة الدلتا", "2000.50"),
            ("F-3", "مكتب الجيزة", "400.00"),
            ("F-5", "شركة أكتوبر", "120.00"),
        ],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    by_key = {row.key: row for row in comparison.rows}

    assert by_key["F-4"].difference == Decimal("900.00")
    assert by_key["F-5"].difference == Decimal("-120.00")
    column = sum(row.difference for row in comparison.rows if row.difference is not None)
    assert column == Decimal("1280.00")
    assert column == comparison.totals.difference


def test_the_gap_line_names_the_file_and_the_row_not_an_internal_id() -> None:
    """سطر «الفرق جاي من» بيقول اسم الملف ورقم الصف، مش `اكسل#1`.

    التزويج من غير مفتاح بيسمّي الصفوف بأرقام داخلية (`العرض#رقمه`). الرقم ده
    لما بيتسرّح للشاشة، المحاسب بيقرا «اكسل#1 +400.00» وما يعرفش الفرق جاي من
    أنهي ملف ولا أنهي صف. الـid بيفضل للبرنامج، والاسم اللي بيتقال هو المكان.
    """
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00"), ("F-2", "مكتب", "400.00")],
        [("F-1", "شركة النور", "1,000.00")],
    )
    comparison = compare_sources(connection, _spec("اكسل", key=""), _spec("بي دي اف", key=""))
    lines = gap_lines(comparison)

    assert [line.key for line in lines] == ["اكسل#0", "بي دي اف#0", "اكسل#1"]
    assert [line.label for line in lines] == ["اكسل صف 2", "بي دي اف صف 2", "اكسل صف 3"]
    assert all("#" not in line.label for line in lines)

    keyed = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))
    assert [line.label for line in gap_lines(keyed)] == ["F-2"]


def test_a_total_row_inside_the_source_is_read_as_a_suggestion() -> None:
    """الإجمالي المكتوب جوه المصدر بيتقرا، والقيمة اللي مش إجمالي ما تتقراش."""
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00"), ("", "الإجمالي", "1,000.00")],
        [("F-1", "شركة النور", "900.00"), ("", "الإجمالي", "900.00")],
    )
    found = declared_totals(connection, _spec("اكسل"))

    assert found == (("اكسل", Decimal("1000.00")),)


def test_reading_warnings_are_split_by_whether_a_key_was_used() -> None:
    """قراءة الحقول بتيجي مع المفتاح، وباقي تحذيرات المحوّل بتيجي في وضع المحرك.

    التزويج بالمفتاح مش بيستخدم المحوّل، فتحذيراته عن التزويج بتدفن الفرق
    الحقيقي؛ وقراءة الحقول (عمود اتخمّن، رقم مش مقروء) بتخص الرقم نفسه.
    """
    warnings = (
        "inferred_column:الرقم=tax_id",
        "amount:المبلغ=مش رقم",
        "float:المبلغ",
        "cluster:س",
    )
    assert _read_warnings(warnings, everything=False) == (
        "inferred_column:الرقم=tax_id",
        "amount:المبلغ=مش رقم",
        "float:المبلغ",
    )
    assert _read_warnings(warnings, everything=True) == warnings


def test_a_repeated_key_is_reported_in_the_words_the_user_reads() -> None:
    """مفتاح متكرر: التنبيه بيسمّي المفتاح زي ما هو في الملف، مش مفتاح المحرك.

    التزويج بيمشي على مفتاح داخلي مطبَّع، وعمودين بيتوصلوا فيه بحرف فاصل
    (0x1F). التنبيه لو اتبنى من المفتاح ده، الشاشة بتعرض حرف تحكم ورقم
    فاتورة بحروف صغيرة — والمراجع مش عارف عن أنهي صف بيتكلم.
    """
    connection = _connection(
        [("F-1", "شركة النور", "1,000.00")],
        [("F-1", "شركة النور", "1000"), ("F-1", "شركة النور", "1000")],
    )
    two_keys = SourceSpec(
        label="اكسل",
        view="اكسل",
        amount_column="المبلغ",
        key_columns=("رقم الفاتورة", "العميل"),
    )
    other = SourceSpec(
        label="بي دي اف",
        view="بي دي اف",
        amount_column="المبلغ",
        key_columns=("رقم الفاتورة", "العميل"),
    )
    comparison = compare_sources(connection, two_keys, other)
    notes = [note for note in comparison.notes if note.startswith("duplicate:")]
    assert notes, comparison.notes
    assert notes[0] == "duplicate:F-1 · شركة النور"
    assert "\x1f" not in notes[0]


def test_a_merged_cluster_names_rows_the_way_the_file_numbers_them() -> None:
    """المجموعة اللي فيها صفين من نفس المصدر بتتسمّى بأماكنها، مش `sales#0`.

    المحرك بيدّي كل صف رقم داخلي (`sales#0`)، والتنبيه ده بيوصل سطر التحذير على
    الشاشة. المحاسب مش بيدوّر على `sales#0`؛ بيدوّر على «sales صف 3». المكان
    هو نفس اللي سطر الفرق بيقوله.
    """
    # عمود الاسم مكتوب بالاسم اللي القارئ يعرفه، عشان المحرك يزوّج بالاسم
    # والمبلغ زي ما بيعمل مع ملف حقيقي.
    connection = duckdb.connect()
    for name, rows in (
        ("اكسل", [("F-1", "شركة النور", "1,000.00"), ("F-2", "شركة النور", "1,000.00")]),
        ("بي دي اف", [("F-1", "شركة النور", "1,000.00")]),
    ):
        connection.execute(
            f'CREATE TABLE "{name}" ('
            '"رقم الفاتورة" VARCHAR, "اسم العميل" VARCHAR, "المبلغ" VARCHAR)'
        )
        for row in rows:
            # اسم الجدول من القايمة فوق، مش نص حر.
            connection.execute(f'INSERT INTO "{name}" VALUES (?, ?, ?)', row)  # noqa: S608
    comparison = compare_sources(connection, _spec("اكسل", key=""), _spec("بي دي اف", key=""))

    clusters = [note for note in comparison.notes if note.startswith("cluster:")]
    assert clusters == ["cluster:اكسل صف 2، اكسل صف 3، بي دي اف صف 2"], comparison.notes
    assert "#" not in clusters[0]


def test_an_unknown_currency_reaches_the_row_even_when_a_key_is_used() -> None:
    """عملة مش معروفة: الرقم اتقري، والتحذير بيوصل للمراجع مع المفتاح كمان.

    التحذير كان جملة إنجليزي من غير كود، و`_read_warnings` بيحتفظ بأكواد
    القراءة بس لما فيه مفتاح — فالتحذير كان بيتحسب وبيتشال قبل الجدول.
    """
    connection = duckdb.connect()
    for name in ("اكسل", "بي دي اف"):
        connection.execute(
            f'CREATE TABLE "{name}" ("رقم الفاتورة" VARCHAR, "العملة" VARCHAR, "المبلغ" VARCHAR)'
        )
    connection.execute("INSERT INTO \"اكسل\" VALUES ('F-1', 'XYZ', '1,000.00')")
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-1', 'EGP', '1,000.00')")

    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    row = next(row for row in comparison.rows if row.key == "F-1")
    assert any(item.startswith("unknown_currency:XYZ") for item in row.left_warnings), (
        row.left_warnings
    )


def test_the_total_row_stays_visible_and_stays_out_of_every_sum() -> None:
    """صف الإجمالي زي ما الملف كتبه: ظاهر، ومش داخل في مجموع ولا عدّاد.

    الشيت بيقول إجماليه في آخر صف. الصف ده رقم الملف نفسه، مش صف بيانات: لو
    اتحسب مع الصفوف، الفرق بيطلع الإجمالي زائد المجموع (5,000 قصاد 9,300 =
    4,300) بدل الفرق الحقيقي 700.00.
    """
    connection = _connection(
        [
            ("F-1", "شركة النور", "1,000.00"),
            ("F-2", "مصنع الدلتا", "2,000.00"),
            ("F-3", "مكتب", "400.00"),
            ("F-4", "قناة السويس", "900.00"),
            ("", "الإجمالي", "5,000.00"),
        ],
        [
            ("F-1", "شركة النور", "900.00"),
            ("F-2", "مصنع الدلتا", "2,000.00"),
            ("F-3", "مكتب", "400.00"),
            ("F-5", "مكتب", "100.00"),
        ],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    total = [row for row in comparison.rows if row.status == STATUS_TOTAL]
    assert len(total) == 1
    assert total[0].key == "الإجمالي"
    assert total[0].left == Decimal("5000.00")
    assert total[0].right is None
    assert total[0].difference is None

    # المجموع من الصفوف بس، والعدّاد مش بيعدّ صف الإجمالي.
    assert comparison.totals.left == Decimal("4300.00")
    assert comparison.totals.right == Decimal("3400.00")
    assert comparison.totals.rows_left == 4
    assert sum(comparison.counts.values()) == 5
    assert STATUS_TOTAL not in comparison.counts

    # وسطر «الفرق جاي من» مش بيعدّد الإجمالي كأنه بيفسّر الفرق.
    assert [line.key for line in gap_lines(comparison)] == ["F-4", "F-1", "F-5"]

    # والإجمالي المقروء من الملف هو اللي بيتقارن بالمجموع.
    assert declared_totals(connection, _spec("اكسل")) == (("اكسل", Decimal("5000.00")),)


def test_a_total_row_out_of_place_is_reported_and_never_guessed() -> None:
    """إجمالي في نص الملف أو أكتر من واحد: بيتقال، ومش بيتشال من الحساب.

    إجمالي في النص معناه إجماليات فرعية، وأكتر من صف إجمالي معناه إن فيه قراءة
    تانية للشيت. الحالتين مش واضحين: منخمّنش أنهي صف هو الإجمالي، وبنقول إن
    فيه حاجة مش مفهومة بدل ما نعدّل رقم في صمت.
    """
    out_of_place = _connection(
        [
            ("F-1", "شركة النور", "1,000.00"),
            ("", "الإجمالي", "5,000.00"),
            ("F-2", "مكتب", "400.00"),
        ],
        [("F-1", "شركة النور", "1,000.00")],
    )
    comparison = compare_sources(out_of_place, _spec("اكسل"), _spec("بي دي اف"))
    assert "total_place:اكسل=3" in comparison.notes
    assert not [row for row in comparison.rows if row.status == STATUS_TOTAL]
    # الصف بيفضل في مكانه بحالته زي ما هو، وبيتشال من الحساب: 1000 + 400، لأن
    # الرسالة اللي بتوصل للمستخدم بتقول «مش محسوب في الفرق». قبل كده كان
    # بيتحسب (6400) والرسالة تقول العكس.
    assert comparison.totals.left == Decimal("1400.00")
    assert [row.left for row in comparison.rows if row.is_total] == [Decimal("5000.00")]
    assert declared_totals(out_of_place, _spec("اكسل")) == ()

    two_totals = _connection(
        [
            ("", "الإجمالي", "1,000.00"),
            ("F-1", "شركة النور", "1,000.00"),
            ("", "الإجمالي", "1,000.00"),
        ],
        [("F-1", "شركة النور", "1,000.00")],
    )
    ambiguous = compare_sources(two_totals, _spec("اكسل"), _spec("بي دي اف"))
    assert "total:اكسل=2" in ambiguous.notes
    assert not [row for row in ambiguous.rows if row.status == STATUS_TOTAL]
    # إجماليين اتحسبوا صفوف بيانات كانوا هيزوّدوا 2000 على الإجمالي؛ الاتنين
    # بره الحساب، والصفوف الحقيقية بس هي اللي بتتجمع.
    assert ambiguous.totals.left == Decimal("1000.00")
    assert len([row for row in ambiguous.rows if row.is_total]) == 2


def test_a_total_row_that_is_not_last_is_out_of_the_difference_too() -> None:
    """الإجمالي في نص الملف: بيتعرف، وبيتشال من الفرق زي اللي في الآخر.

    الرسالة اللي بتوصل للمستخدم بتقول «مش محسوب في الفرق»، والصف كان بيتحسب:
    sales (1000 + 2000 + إجمالي 3000) قصاد invoice (1000 + 2000) طلّع «الفرق
    3,000.00» والفرق الحقيقي صفر.
    """
    connection = _connection(
        [
            ("S-1", "شركة النور", "1,000.00"),
            ("S-2", "مصنع الدلتا", "2,000.00"),
            ("", "الإجمالي", "3,000.00"),
            ("S-3", "مكتب", "500.00"),
        ],
        [
            ("S-1", "شركة النور", "1,000.00"),
            ("S-2", "مصنع الدلتا", "2,000.00"),
            ("S-3", "مكتب", "500.00"),
        ],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    assert comparison.totals.difference == Decimal("0.00")
    assert comparison.totals.left == Decimal("3500.00")
    assert comparison.totals.rows_left == 3
    # الصف ظاهر في الجدول بحالته، ومش داخل في سطور الفروق.
    totals = [row for row in comparison.rows if row.is_total]
    assert [row.left for row in totals] == [Decimal("3000.00")]
    assert all("الإجمالي" not in line.label for line in gap_lines(comparison))
    # والرسالة اللي بتقول إنه مش محسوب بقت صحيحة.
    assert any(note.startswith("total_place:") for note in comparison.notes)


def test_two_total_rows_in_one_source_are_both_out_of_the_difference() -> None:
    """إجماليين في نفس المصدر: الاتنين بيتشالوا، والفرق بيفضل فرق الصفوف."""
    connection = _connection(
        [
            ("F-1", "شركة النور", "1,000.00"),
            ("", "الإجمالي", "1,000.00"),
            ("", "الإجمالي", "1,000.00"),
        ],
        [("F-1", "شركة النور", "1,000.00")],
    )
    comparison = compare_sources(connection, _spec("اكسل"), _spec("بي دي اف"))

    assert comparison.totals.difference == Decimal("0.00")
    assert comparison.totals.rows_left == 1
    totals = [row for row in comparison.rows if row.is_total]
    assert len(totals) == 2
