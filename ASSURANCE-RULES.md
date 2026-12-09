# محرك الفحص والضمان — دليل سريع

نقطة الدخول واحدة:

```python
from omni.assurance import View, run_assurance, summarise

findings = run_assurance(connection, View(
    name="src",                 # الجدول المفتوح مسجَّل في DuckDB تحت الاسم ده
    row_column="row_id",
    entry_column="entry",
    debit_column="debit",
    credit_column="credit",
    amount_column="amount",
    account_column="account",
    document_column="document",
    document_date_column="document_date",
    posting_date_column="posting_date",
    sequence_column="serial",
    group_column="group_name",
    total_column="stated_total",
    detail_column="detail",
))
```

- القاعدة بتشتغل بس لو الأعمدة اللي بتحتاجها متسمّاة في `View`. العمود الغائب = القاعدة بتتخطّى، مش بتتخمّن.
- `run_assurance(connection, view, rules=["UNBALANCED_ENTRY"])` بيشغّل عائلة واحدة بس.
- النتيجة مرتبة: **خطأ** الأول، بعده **تحذير**، بعده **ملاحظة**.
- كل نتيجة فيها `rule_id`, `severity`, `title_ar`, `detail_ar`, `reference{row, column, amount, key}`.
- `summarise(findings)` بترجّع عدّاد لكل شدة، لشارة على الشاشة.
- كل النص اللي بيوصل للمستخدم عربي. رسالة السائق (driver) الإنجليزية بتتحفظ كـ`__cause__` للمطوّر ومش بتظهر في النص.

## القواعد

| # | `rule_id` | الشدة | بتكشف إيه | الأعمدة المطلوبة | اسم الاختبار |
|---|---|---|---|---|---|
| ١ | `UNBALANCED_ENTRY` | خطأ | قيد مجموع مدينه ≠ مجموع دائنه، مع الفرق بالمبلغ | entry, debit, credit | `test_an_unbalanced_entry_is_an_error_naming_the_difference` |
| ٢ | `TOTAL_MISMATCH` | خطأ | مجموع معلن لمجموعة ≠ مجموع تفصيلها | group, total, detail | `test_a_stated_total_that_is_not_the_sum_of_its_details_is_an_error` |
| ٣ | `MISSING_DOCUMENT` | خطأ | حركة بمبلغ من غير رقم مستند (فاضي أو NULL) | document, amount (أو debit) | `test_a_movement_without_a_document_is_an_error` |
| ٤ | `REVERSED_DATE` | تحذير | تاريخ تسجيل قبل تاريخ المستند | document_date, posting_date | `test_a_posting_dated_before_its_document_is_a_warning` |
| ٥ | `NEGATIVE_AMOUNT` | تحذير | مبلغ سالب في عمود المفروض موجب (amount / debit / credit) | amount أو debit/credit | `test_a_negative_amount_is_a_warning` |
| ٦ | `DUPLICATE_POSTING` | تحذير | نفس الحركة (مستند + حساب + مبلغ + تاريخ) مسجَّلة أكتر من مرة | document, account, amount, document_date | `test_the_same_posting_twice_is_a_warning` |
| ٧ | `SEQUENCE_GAP` | تحذير | أرقام ناقصة في تسلسل، والأرقام الغايبة بالاسم | sequence | `test_a_gap_in_the_numbering_names_the_missing_number` |

## الاختبارات اللي بتثبت إن القاعدة مابتزعّقش على بيانات نضيفة

كل قاعدة ليها اختبار مقابل على جدول سليم:

- `test_a_clean_ledger_produces_no_findings` — دفتر كامل سليم → `[]`.
- `test_a_balanced_ledger_is_not_flagged_for_balance`
- `test_a_total_that_matches_its_details_is_not_flagged`
- `test_a_movement_with_a_document_is_not_flagged`
- `test_a_posting_after_its_document_is_not_flagged`
- `test_positive_amounts_are_not_flagged_as_negative`
- `test_two_different_postings_are_not_duplicates`
- `test_an_unbroken_run_of_numbers_is_not_a_gap`

## اختبارات العقد نفسه

- `test_errors_come_before_warnings` — الترتيب.
- `test_every_finding_is_written_in_arabic` — مفيش جملة إنجليزية في العنوان أو التفصيل (أسماء الأعمدة بين «» مستثناة لأنها عناوين المستخدم).
- `test_a_screen_can_ask_for_one_family_of_checks` — `rules=[...]`.
- `test_a_rule_without_its_columns_is_skipped_rather_than_guessed`.
- `test_a_column_name_that_is_not_a_plain_identifier_is_refused` — اسم عمود مش معرّف بسيط بيترفض قبل أي SQL.
- `test_a_finding_serialises_to_the_fields_the_screen_reads`.
- `test_the_summary_counts_each_severity`.
- `test_every_declared_rule_runs_through_the_entry_point`.

## اللي الشاشة لازم تعمله (مش شغلي)

- تسجّل الجدول المفتوح في اتصال DuckDB تحت اسم (`CREATE VIEW src AS ...`).
- تبني `View` من أعمدة الجدول اللي المستخدم حدّدها.
- تنادي `run_assurance` وترسم النتائج، وتودّي المستخدم على `reference.row` / `reference.column`.

## حدود معروفة

- `MAX_FINDINGS_PER_RULE = 200` — القاعدة الواحدة مابتغرّقش الشاشة بأكتر من كده.
- مقارنة المبالغ بالفِرق ٠.٠١؛ فروق أقل من قرش بتتعتبر تقريب.
- مفيش كشف آلي لأسماء الأعمدة: لو المستخدم ماسمّاش عمود، القاعدة بتتخطّى بهدوء (وده مقصود).

## القواعد الإضافية (دفعة ٧)

| # | `rule_id` | الشدة | بتكشف إيه | الأعمدة / الإعداد | اسم الاختبار |
|---|---|---|---|---|---|
| ٨ | `SINGLE_SIDED_ENTRY` | خطأ | قيد بطرف واحد (مدين بس أو دائن بس) | entry, debit, credit | `test_an_entry_with_one_side_only_is_an_error` |
| ٩ | `LATE_POSTING` | تحذير | تسجيل بعد المستند بأكتر من ٣٠ يوم (`LATE_POSTING_DAYS`) | document_date, posting_date | `test_a_posting_more_than_a_month_after_its_document_is_late` |
| ١٠ | `FUTURE_DATE` | تحذير | تاريخ بعد النهارده (بيتقارن بـ`today` اللي بتبعتها الشاشة) | posting_date, document_date | `test_a_date_after_today_is_flagged_against_the_pinned_day` |
| ١١ | `WEEKEND_POSTING` | ملاحظة | تسجيل يوم جمعة أو سبت (`EGYPT_WEEKEND`) | posting_date | `test_a_posting_on_a_friday_is_a_note` |
| ١٢ | `ROUND_AMOUNT` | تحذير | مبالغ من مضاعفات ١٠٠٠ بالظبط (`ROUND_AMOUNT_STEP`) | amount أو debit | `test_an_amount_that_is_an_exact_thousand_is_a_warning` |
| ١٣ | `THRESHOLD_CLUSTERING` | تحذير | مبالغ متكدّسة في آخر ٥٪ تحت حد الاعتماد (`APPROVAL_BAND` + `View.approval_limit`) | amount + `approval_limit` | `test_an_amount_just_under_the_approval_limit_is_clustered` |
| ١٤ | `EMPTY_ACCOUNT` | تحذير | حركة من غير حساب (NULL أو فاضي) | account | `test_a_movement_with_no_account_is_a_warning` |

### اختبارات «مابتزعّقش على بيانات نضيفة» للقواعد الجديدة
- `test_a_clean_ledger_still_produces_nothing_after_the_new_rules`
- `test_an_entry_with_both_sides_is_not_single_sided`
- `test_a_posting_inside_the_window_is_not_late`
- `test_a_date_before_today_is_not_flagged_as_future`
- `test_a_posting_on_a_working_day_is_not_a_note`
- `test_an_amount_with_fils_is_not_a_round_amount`
- `test_an_amount_well_under_the_approval_limit_is_not_clustered`
- `test_a_movement_with_an_account_is_not_flagged`

### اختبارات العقد الجديدة
- `test_the_engine_carries_every_rule_in_the_registry` — ١٤ قاعدة مسجَّلة.
- `test_the_same_table_and_day_give_the_same_findings_twice` — `today` مثبَّت، فالنتيجة متكررة.
- `test_every_new_rule_is_written_in_arabic`.

### إعدادات جديدة على `View`
- `approval_limit: Decimal | None` — حد الاعتماد اللي قاعدة التكدّس بتقيس عليه. من غيره القاعدة بتتخطّى.

### معامل جديد على الدالة
- `run_assurance(connection, view, *, rules=None, today=None)` — `today` بتثبّت اليوم اللي فحص التاريخ المستقبلي بيقارن بيه؛ من غيرها بياخد تاريخ UTC الحالي.

## القواعد الإضافية (دفعة ٨)

| # | `rule_id` | الشدة | بتكشف إيه | اسم الاختبار |
|---|---|---|---|---|
| ١٥ | `DUPLICATE_DOCUMENT` | خطأ | رقم مستند واحد بأكتر من مبلغ | `test_one_document_number_with_two_amounts_is_an_error` |
| ١٦ | `ZERO_AMOUNT` | ملاحظة | حركة بمبلغ صفر | `test_a_zero_amount_movement_is_a_note` |
| ١٧ | `BENFORD_DEVIATION` | ملاحظة | توزيع الأرقام الأولى برّه مدى بنفورد (بـ`benford_test` الموجود) | `test_amounts_that_all_start_with_nine_are_flagged_as_a_note` |

اختبارات النضافة: `test_one_document_number_with_one_amount_is_not_flagged`, `test_a_movement_that_moves_money_is_not_a_zero_note`, `test_amounts_whose_first_digits_follow_benford_are_not_flagged`.

`BENFORD_DEVIATION` مابتطلعش نتيجة لو `benford.applies` رفضت البيانات (أقل من ١٠٠ قيمة أو أقل من عقدين في الحجم) — الشرط متأكد بالاختبار.

## تعديل على `SEQUENCE_GAP` (دفعة ١٠)

القاعدة بقت بتقيس من `View.sequence_start` (افتراضي ١) مش من أقل رقم موجود، فسلسلة بتبدأ من ٥ بقت تبلّغ عن ١–٤ الناقصة.

| اسم الاختبار | بيثبت إيه |
|---|---|
| `test_numbers_missing_before_the_lowest_document_are_a_gap` | سلسلة من ٥ لـ٧ بتبلّغ عن ١, ٢, ٣, ٤ |
| `test_a_series_that_declares_its_start_is_not_missing_the_numbers_before_it` | `sequence_start=5` مابتطلّعش حاجة |
| `test_a_series_that_declares_its_start_still_reports_a_gap_inside_it` | `sequence_start=5` مع ٥ و٧ بتبلّغ عن ٦ |
| `test_a_series_that_starts_at_one_has_nothing_missing_before_it` | ١, ٢, ٣ نضافة |
| `test_a_negative_start_is_refused` | بداية سالبة بترفض |

## سياسة اختبارات الأداء (دفعة ١١)

**القرار:** مفيش اختبار أداء في الشجرة دي بيأكّد ميزانية ملي ثانية مطلقة. الرقم بيتسجّل، والبوابة بتقيس **نسبة** مقابل مسحة مرجعية بتتقاس في نفس التشغيل على نفس الجهاز.

**السبب:** نفس الكود بالحرف قاس 476 ms و531 ms في تشغيلين ورا بعض على نفس الجهاز (تذبذب ~١١%). ميزانية 500 ms على قياس زي ده بتعدّي وتقع من غير ما يتغيّر سطر — يعني بوابة بلا معنى. النسبة مابتهازش مع حمل الجهاز لأن الحمل بيبطّأ الطرفين مع بعض، بينما انحدار في الخوارزمية بيضرب طرف واحد.

**التنفيذ:** `tests/perf_support.py`
- `PERF_FACTOR = 10.0` — العمل تحت الاختبار ما يزيدش عن ١٠ أضعاف مسحة مرجعية واحدة (`kpi("sum(v)")` على نفس الصفوف ونفس الفلاتر).
- `record_measurement(name, ms, **details)` بيكتب الرقم والتاريخ وعدد الصفوف والميزانية المرجعية في `tests/perf/measurements.json`. التقرير بيقتبس من الملف ده.

**الأرقام المسجّلة (١٠ مليون صف):**

| القياس | الرقم | المرجع | النسبة | الميزانية المنشورة |
|---|---|---|---|---|
| `cross_filter_ten_million_rows` | 472.4 ms | 125.1 ms | 3.8× | 500 ms |
| `cell_click_through_ten_million_rows` | 317.0 ms | 125.9 ms | 2.5× | 500 ms |

**التطبيق:** أي اختبار أداء جديد بيمشي على نفس القاعدة. الاختبارات اللي لسه بتأكّد ميزانية مطلقة وبرّه نطاقي: `tests/test_ui_benchmark.py` (`FIRST_PAGE_BUDGET_MS`, `CACHED_PAGE_BUDGET_MS`) — مسجّلة كعيب مبلَّغ عنه، مش متصلّحة مني.

## القواعد ١٨–٢١ (دفعة ١٢) — من `docs/audit-model.md`

| # | `rule_id` | الشدة | بتكشف إيه | الاختبار | اختبار النضافة |
|---|---|---|---|---|---|
| ١٨ | `SEQUENCE_DUPLICATE` | تحذير | رقم مستند واحد مستخدم أكتر من مرة، وكم مرة | `test_a_repeated_document_number_is_reported_with_how_often_it_appears` | `test_distinct_document_numbers_are_not_duplicates` |
| ١٩ | `OUT_OF_ORDER` | ملاحظة | رقم بيقل عن اللي قبله في ترتيب الإدخال (§3 «كسر الترتيب») | `test_a_number_that_arrives_after_a_higher_one_is_out_of_order` | `test_numbers_that_climb_are_in_order` |
| ٢٠ | `OFF_HOURS_POSTING` | ملاحظة | ترحيل برّه ساعات العمل المعلنة (٨–١٨ افتراضي) | `test_a_posting_after_hours_is_a_note` | `test_a_posting_inside_work_hours_is_not_flagged` + `test_the_workday_window_is_a_declared_parameter` |
| ٢١ | `RARE_ACCOUNT` | ملاحظة | حساب مستخدم أقل من ٣ مرات | `test_an_account_used_once_is_rare` | `test_an_account_used_often_is_not_rare` |

**معاملات معلنة جديدة في `View`:** `posting_time_column`, `workday_start=8`, `workday_end=18`, `rare_account_uses=3`.

**حدود معلنة:**
- `OFF_HOURS_POSTING` محتاجة عمود وقت (`posting_time_column`)؛ لو العرض مش مسمّيه القاعدة مابتشتغلش، مش بتخمّن.
- `RARE_ACCOUNT` مابتطلعش حاجة لو الجدول نفسه أقل من الحد (كل حساب فيه نادر بالفطرة، فمفيش دليل).
- `OUT_OF_ORDER` محتاجة `row_column` + `sequence_column` مع بعض.

## الأعياد الرسمية (دفعة ١٣) — `HOLIDAY_POSTING` + `HOLIDAY_COVERAGE`

### المصدر
- **الناشر:** رئاسة الجمهورية — جمهورية مصر العربية، صفحة «العطلات الرسمية لعام ٢٠٢٦».
- **الرابط:** https://www.presidency.eg/ar/مصر/العطلات-الرسمية/ (الرابط الكامل بـpercent-encoding محفوظ في `src/omni/assurance/holidays.py` في `SOURCES[2026]["url"]`).
- **تاريخ الجلب:** 2026-12-09.
- **الملف المخزّن:** `src/omni/assurance/data/egypt-holidays-2026-presidency.txt` (الصفحة كما وصلت، 60 سطر).
- **sha256:** `616168d447c273ac7a8dc2ee55dedcf10228179b8af612d9a999700c85d3ee01`
- **اختبار يتحقق منه:** `test_the_stored_holiday_page_still_hashes_to_its_recorded_digest` بيعيد حساب الهاش من الملف المخزّن ويقارنه بالمكتوب.

### البيانات
٢١ يوم عطلة رسمية لسنة ٢٠٢٦ (اللي في المصدر كمدى أيام — عيد الفطر ١٩–٢٣ مارس، عيد الأضحى ٢٧–٣١ مايو — متخزّن يوم بيوم عشان النقرة تتحسب على تاريخ واحد).

**السنين اللي ملهاش مصدر مخزّن:** مفيش أي تخمين. `coverage(year)` بترجع «غير مغطاة»، والقاعدة `HOLIDAY_COVERAGE` بتطلّع ملاحظة واحدة لكل سنة ظاهرة في البيانات وملهاش مصدر. ٢٠٢٧ مثال حقيقي متأكد بالاختبار.

### القاعدتين
| `rule_id` | الشدة | بتكشف إيه | الاختبار | اختبار النضافة |
|---|---|---|---|---|
| `HOLIDAY_POSTING` | ملاحظة | تسجيل في يوم عطلة رسمية، باسم العيد زي ما الدولة سمّته | `test_a_posting_on_an_official_holiday_is_named_as_such` | `test_a_plain_working_day_is_neither_weekend_nor_holiday` |
| `HOLIDAY_COVERAGE` | ملاحظة | سنة في البيانات ملهاش قائمة أعياد مخزّنة | `test_a_year_without_a_stored_holiday_list_says_so` | `test_a_covered_year_is_not_reported_as_uncovered` |

### الفصل بين العطلة الأسبوعية والرسمية
`WEEKEND_POSTING` بقت بتستثني أي يوم عطلة رسمية من الحساب، فالعيد اللي بيقع في الجمعة أو السبت بيتقال مرة واحدة كعطلة رسمية:
- `test_a_friday_posting_is_a_weekend_and_not_a_holiday`
- `test_a_holiday_that_falls_on_the_weekend_is_reported_once_as_a_holiday` (٢٥ أبريل ٢٠٢٦ = السبت + عيد تحرير سيناء)

## درجات المصدر (دفعة ١٤) — الجريدة الرسمية فوق صفحة الرئاسة

المصدر الأساسي بقى **قرار رئيس مجلس الوزراء في الجريدة الرسمية**. صفحة رئاسة الجمهورية فضلت مصدر تاني بدرجة أدنى، والمحاسب بيشوف الفرق في نص الملاحظة نفسها.

| الدرجة | الثابت في الكود | معناها |
|---|---|---|
| `GRADE_GAZETTE` | «قرار في الجريدة الرسمية» | يوم ليه قرار منشور، متخزّن، ورقمه مذكور |
| `GRADE_PRESIDENCY` | «صفحة رئاسة الجمهورية (مصدر أدنى درجة)» | يوم مالوش قرار مخزّن، مصدره صفحة الرئاسة بس |

### اللي اتخزّن (٢٠٢٦)
- ملف: `src/omni/assurance/data/egypt-gazette-2026-two-issues.txt` — نص العددين كما وصل.
- sha256: `12cb7e3036741d5c8e80966f9eac19ca0cde83a1a944497c6e6b31be04e93be2`
- الناشر: المطابع الأميرية — الجريدة الرسمية، جلب 2026-12-09.
- **قرار 33 لسنة 2026** (العدد الأول مكرر (أ)، 4 يناير 2026): 7 يناير 2026 — عيد الميلاد المجيد.
  https://dspace.id.com.eg/items/16136e79-df23-4797-a0d1-75cc5843168b
- **قرار 1262 لسنة 2026** (العدد 16 مكرر، 19 أبريل 2026): 25 أبريل 2026 — عيد تحرير سيناء.
  https://dspace.id.com.eg/items/1af1ddc6-39bc-4c7d-812a-bcda2a1474d6/full

### التغطية دلوقتي
`coverage(2026)` = «مغطاة جزئيًا — 2 من 21 بقرار في الجريدة، والباقي بمصدر أدنى درجة».

| السنة | الحالة |
|---|---|
| 2026 | ٢ بقرار جريدة (7 يناير، 25 أبريل) + ١٩ بمصدر أدنى درجة |
| 2025 | غير مغطاة — لقيت المرجع (قرارات 1378/1379/1380 لسنة 2025، العدد 15 مكرر (أ)) لكن ماتنزّلش ولا اتخزّن بعد |
| 2024 | غير مغطاة — لقيت قرار 1922 لسنة 2024 (عيد الأضحى) على موقع غير رسمي، ماتخزّنش |

الاختبارات: `test_a_posting_on_an_official_holiday_is_named_as_such` (بيتأكد من رقم القرار)، `test_a_day_with_only_the_presidency_page_says_it_is_a_lower_grade`، `test_the_two_grades_are_counted_separately`، `test_the_stored_holiday_page_still_hashes_to_its_recorded_digest` (بيتحقق من هاش الملفين مع بعض).

## «مفيش» مقابل «مش عارف» (دفعة ١٥) — الحالة التالتة

التغطية بقت تلات حالات، مش اتنين:

| الحالة | النص | معناها |
|---|---|---|
| مغطاة | «مغطاة جزئيًا — ٢ من ٢١ بقرار في الجريدة…» | عندنا تواريخ مخزّنة |
| **معروفة ومش مخزّنة** | «القرار رقم 1922 لسنة 2024 — **لم يُعثر على نسخة مخزّنة** (عيد الأضحى 15 إلى 20 يونيو 2024)» | القرار موجود ومحدد برقمه، والنسخة المطبوعة مش عندنا |
| غير مغطاة | «غير مغطاة — **مفيش أي قرار معروف بالسنة دي**» | مفيش أي دليل إن فيه قرار |

### ٢٠٢٥ (اتخزّن قرار منها)
`src/omni/assurance/data/egypt-decree-294-2025-labour.txt` — **قرار وزارة العمل رقم 294 لسنة 2025** يحدد المناسبات اللي تُعدّ إجازات مدفوعة الأجر (من غير تواريخ الأعياد القمرية).
sha256: `d2bb2380a48e4ffb4ff4fcaec4279f1291bcfb4c452a70c6b43b6db21fae09a1`
https://dspace.id.com.eg/items/f66386dd-dcb6-4ba9-b231-23f3f5a0c68f/full

والقرارات 1378 (شم النسيم 21 أبريل) و1379 (تحرير سيناء 24 أبريل) و1380 (العمال 1 مايو) لسنة 2025 — معروفة برقمها من تغطية صحفية للجريدة العدد 15 مكرر (أ)، ومكتوب عليها «لم يُعثر على نسخة مخزّنة».

### ٢٠٢٤
القرار 1922 لسنة 2024 (عيد الأضحى 15 إلى 20 يونيو) — «لم يُعثر على نسخة مخزّنة». المصدر اللي عرفه موقع غير رسمي، فمش متخزّن ومش معتمد.

الاختبارات: `test_a_known_decision_with_no_stored_copy_is_not_called_uncovered`، `test_a_year_with_a_partly_stored_decision_says_how_much_is_stored`، `test_a_year_with_no_known_decision_at_all_says_that_instead`، `test_an_uncovered_year_in_the_ledger_names_what_is_known`، `test_the_stored_2025_decree_still_hashes_to_its_recorded_digest`.
