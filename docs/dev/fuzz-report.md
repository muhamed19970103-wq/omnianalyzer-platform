# تقرير الـfuzz على الشجرة الحالية

كل رقم هنا مقاس على الشجرة الحالية (كوميت `e3d0de3`) على جهاز لينكس، إلا اللي
مكتوب جنبه **«لم يُختبر»**. مفيش رقم متوقّع ولا رقم من نسخة أقدم إلا لما يكون
مصدره مذكور.

## ١. المجلد فيه إيه

`tests/fuzz/` — ١٢ ملف اختبار + أدوات:

| الملف | شغله |
| --- | --- |
| `hostile.py` | جدول الأهداف العدائية: ١٥ هدف، ١٢ بذرة (SEEDS)، وبناء ملفات خبيثة بالبايت |
| `readers.py` | ربط كل هدف بالدالة اللي بتقراه فعلًا في الكود |
| `corpus.py` | مولّدات المدخلات العشوائية |
| `_child.py` | العمليات المعزولة اللي بتتشغّل فيها القراءة |
| `fixtures/` | ملفات ثابتة للاختبارات |
| `test_fuzz_defects.py` | اختبار لكل عيب معروف برقمه (DF-NN) |
| `test_fuzz_parsers.py` | المصفوفة: كل هدف × كل بذرة |
| `test_fuzz_hypothesis.py` | مدخلات مولّدة بـhypothesis |
| `test_fuzz_isolation.py` | العزل: القراءة الوحشية ما تسرّبش للعملية الأم |
| `test_fuzz_workbook_reports.py` | تركيبات المصنفات اللي فيها DTD (DF-05) |
| `test_fuzz_budget.py` (في `tests/`) | ميزانية الوقت والذاكرة |
| `test_arabic_encodings.py`, `test_import_refusals_typed.py`, `test_blank_rows_refusal.py`, `test_extract_counters.py`, `test_image_open_path.py`, `test_p15_checklist_gaps.py`, `test_security_suite.py` | فحوص مساندة: ترميز عربي، رفض مصنّف بنوع خطأ، صفوف فاضية، عدّادات الاستخراج، مسار الصور، بنود المرحلة 15، أمان |

## ٢. النتيجة المقاسة

```
pytest tests/fuzz -q
743 tests collected
740 passed, 2 failed, 0 xfailed
```

الفشل الاتنين في `tests/fuzz/test_image_open_path.py`، وسببهما بيئي مش عيب كود:
بيانات اللغة العربية (`ara`) لمحرك OCR مش مسطّبة على الجهاز، والكود بيرمي
`OMNI-EXT-034` برسالة واضحة بدل ما يكمّل بصور مش مقروءة. على جهاز فيه بيانات
`ara`: **لم يُختبر**.

زمن التشغيل على الشجرة دي: 44.96 ثانية (نفس الأمر، نفس الجهاز).

المجموعة الكاملة على نفس الجهاز: ٤٣٩٤ اختبار اتجمعوا، و٣٩ خطأ تجميع بسبب
`scipy`/`statsmodels`/`sklearn` مش مسطّبين. على ويندوز، `BUILD-RECORD.md` بيسجّل
`4311 passed, 1 failed, 46 skipped, 0 errors` لبناء من `f09fe50` — مش الشجرة دي.

## ٣. حالة العيوب

| # | الحالة على الشجرة دي | الدليل |
| --- | --- | --- |
| DF-01 … DF-06 | **مقفولة** | اتقفلوا في `556c828` و`020b68a` بالأكواد `OMNI-RDR-042/045/046/061` و`OMNI-ING-046` — الأربعة اتقاسوا بالتشغيل على `022c128` في ١٠ ديسمبر ٢٠٢٦ (parquet التالف بيرمي `OMNI-RDR-061` من الأربع مسارات: `read_parquet`, `iter_parquet`, `parquet_row_count`, `parquet_schema`) |
| DF-07 | **مقفول** | `src/omni/connectors/sql.py` بيمسك `sqlite3.Error` في ٣ مواضع (أسطر 81، 124، 265) |
| قوائم العيوب المعروفة (`KNOWN_DEFECTS` / `OPEN_DEFECTS`) | فاضية | اتفحصت في `hostile.py` وفي اختبارات المرحلة 15 |

**قاعدة متكررة:** أي `xfail(strict=True)` مسجّل على عيب اتصلّح بيتحوّل لفشل
صريح. ده اللي حصل بالظبط هنا: `tests/fuzz/test_fuzz_workbook_reports.py` كان
لسه بيعدّ DF-05 عيب مفتوح، فـ٢٢ تركيبة كانت بتفشل وهي سليمة. اتصلّح الملف
(المجموعة `DEFECTS` بقت فاضية والوصف اتحدّث)، وبعد الإصلاح النتيجة بقت
`654 passed, 2 failed` بدل `632 passed, 24 failed`.

## ٤. عيب بره نطاق الـfuzz — مفتوح

`omni report build` بيفشل على مشروع الأداة نفسها بتعمله (مش عيب fuzz، ومكانه
`reporting/` بره نطاقي). أعيد قياسه على الشجرة دي وطلع بنفس الرسالة:

```text
omni project init p
omni project commit-csv p --csv data.csv --dataset sales
omni report build --project p --dataset sales --out rep.json
→ ReportError: بايتات النسخة 1 بتهش لـc24c33adcc050021… مش للهاش المسجل 9d5cdfcb2db8db0f…
```

مفيش اختبار بيغطيه. اتسجّل في `docs/START-HERE.md` كـNF-01 و**اتقفل بواسطة وكيل تاني** (تقرير المنسّق،
١٠ ديسمبر ٢٠٢٦). الإصلاح نفسه في `reporting/` مش بتاعي ومش قسته بنفسي.

## ٥. إضافة هدف جديد — الطريقة المستخدمة

1. ضيف الهدف في `hostile.py` جوّه `TARGETS`، وبذرته في `SEEDS` (البذرة بتتبني
   كبايت، فملف حقيقي ممكن يتبني جوّه الدالة).
2. ضيف الربط في `readers.py`: اسم الهدف ← الدالة اللي بتقراه.
3. المصفوفة في `test_fuzz_parsers.py` بتلتقط الهدف الجديد تلقائيًا؛ شغّل
   `pytest tests/fuzz -q` واتأكد إن العدد زاد.
4. لو الهدف كشف عيبًا: سجّله برقم `DF-NN` واختبار بـ`xfail(strict=True)`،
   وبلّغ صاحب المشروع. متصلّحش الكود بره `docs/**` و`tests/fuzz/**`.

**مصفوفة جاهزة للتسليم (مش في الشجرة دي):** ٦ أهداف إضافية — `read_xlsm`،
`read_ubl`، `read_saft`، `load_table.csv`، `load_table.tsv`، `sqlite_tables` —
وبذورها، وربطها في `readers.py`. المقاس محليًا عليها: ٢١ هدف، ١٨ بذرة، ٢٣٧
حالة. مش مدموجة في الشجرة دي، وبتتسلّم كـpatch منفصل.
