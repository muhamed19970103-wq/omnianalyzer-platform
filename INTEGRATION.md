# INTEGRATION — P15-10 (التوثيق) و P15-15 (fuzz) و P15-12 (المجموعة الأمنية)

**الكوميت الأساس:** `30643c8` · **المالك:** وكيل التوثيق والتشويش · **تاريخ:** ٩ ديسمبر ٢٠٢٦

## إيه اللي اتضاف (ملفات جديدة بس)

```
docs/user/guide-ar.md            دليل المستخدم العربي الكامل
docs/dev/guide.md                دليل المطوّر
docs/dev/architecture.md         دليل المعمارية
docs/dev/fuzz-report.md          تقرير التشويش (منفصل، لكل صيغة وعدد حالاتها)
docs/images/*.png                لقطات من البرنامج الحقيقي (offscreen، 1440×900)
tests/fuzz/hostile.py            مصفوفة المدخلات العدائية لكل قارئ
tests/fuzz/readers.py            خريطة القارئ → الدالة الحقيقية
tests/fuzz/test_fuzz_parsers.py  العقد: قراءة أو رفض برمز + رسالة عربية
tests/fuzz/test_fuzz_workbook_reports.py  تقارير السلامة السبعة على مصنفات عدائية (DF-05)
tests/fuzz/test_fuzz_defects.py  العيوب المفتوحة DF-01..DF-07 (xfail strict)
tests/fuzz/test_fuzz_isolation.py الحالات التقيلة في عملية ابن (ذاكرة/مهلة)
tests/fuzz/test_fuzz_hypothesis.py بايتات عشوائية على 8 قراء
tests/fuzz/_child.py             عامل التشغيل المعزول
tests/fuzz/test_security_suite.py المجموعة الأمنية الموحدة (P15-12)
tests/fuzz/fixtures/seed.xls     بذرة سليمة مولّدة بـxlwt 1.3.0 (5,632 بايت)
tests/fuzz/fixtures/seed.ods     بذرة سليمة مولّدة بـodfpy 1.4.1 (1,561 بايت)
```

**ملفات مشتركة اتلمست: صفر.** `tests/fuzz/corpus.py` و`__init__.py` زي ما هما.

## مش محتاج تعديل في `packaging/omnianalyzer.spec`

مفيش باكدج جديد تحت `src/omni/` — كله `tests/` و`docs/`، فقاعدة التسمية في الـspec
مش بتتطلق. `tests/test_packaging_covers_every_package.py` بيعدّي.

## شغل مطلوب من مالك الملفات المشتركة (مش عملته بنفسي)

| # | الملف | التعديل المطلوب | ليه |
| --- | --- | --- | --- |
| DF-01 | `src/omni/readers/structured.py` (~سطر 183) | انقل `path.read_text(encoding="utf-8-sig")` جوه الـ`try`، وارفض بـ`OMNI-RDR-044` (أو كود جديد) مع سبب فك الترميز في `context` | `UnicodeDecodeError` خام على أي ملف مش UTF-8، وكمان UTF-16/32 المسموح في RFC 8259 |
| DF-02 | نفس الدالة | امسك `RecursionError` مع `JSONDecodeError` | تعشيش عميق = استثناء خام |
| DF-03 | نفس الدالة | امسك `ValueError` (حد 4300 رقم في بايثون 3.12) | رقم صحيح كبير = استثناء خام |
| DF-04 | `src/omni/readers/tabular.py` | لفّ `pq.ParquetFile(...)` و`iter_batches` زي ما `parquet_schema` بيعمل (OMNI-RDR-061/062) | `ArrowInvalid` خام من `read_parquet`/`iter_parquet`/`parquet_row_count` |
| DF-05 | `src/omni/ingest/reports.py` — `_parse_part` + ٥ دوال (`sheet_visibility`, `hidden_sheets`, `hidden_rows_and_columns`, `defined_names`, `formula_cells`) | امسك `defusedxml.DefusedXmlException` جانب `ElementTree.ParseError` | **٢٢ تركيبة مقاسة** بتطلع `EntitiesForbidden` خام: xlsx وxlsm في الخمس دوال، وods في `sheet_visibility` — يعني `read_workbook` مش المكان الوحيد |
| DF-06 | `src/omni/imports/service.py::_openpyxl_head` | افتح الملف بـ`with path.open("rb") as handle:` وابعت المقبض لـ`load_workbook` | مقبض ملف بيفضل مفتوح بعد معاينة xlsx تالف (قفل ملف على ويندوز) |
| DF-07 | `src/omni/connectors/sql.py::SqliteConnector.tables` | لفّ الاستعلامات في `except sqlite3.Error` → `ConnectorError` (زي `__post_init__`)، كود مثل `OMNI-CON-016` | ملف `.db` تالف بيطلع `sqlite3.DatabaseError` خام |

كل عيب ليه اختبار `xfail(strict=True)` في `tests/fuzz/test_fuzz_defects.py`.
بعد الإصلاح: الاختبار بيعدّي → `strict` بيحوّله لفشل → شيل الـ`xfail` (وشيل السطر
من `KNOWN_DEFECTS` في `test_fuzz_parsers.py`، وشيل التركيبة من `DEFECTS` في
`test_fuzz_workbook_reports.py`) وحدّث `docs/dev/fuzz-report.md`.

## الأرقام الحقيقية

- `pytest tests/fuzz -q` → **664 passed, 54 xfailed** في ~34 ثانية.
- `ruff check tests/fuzz` → نضيف. `ruff format` مطبّق.
- المصفوفة: 510 حالة — 237 على 21 قارئ (csv, tsv, xlsx, xlsm, xls, ods, xlsb, json, xml, xbrl, ubl, saft, pdf, docx, pptx, eml, msg, sqlite, parquet ×3، ومسار المعاينة) + 273 على 7 دوال تقارير السلامة × 3 بذور (xlsx، xlsm، ods). تقرير مفصل: `docs/dev/fuzz-report.md`.

## قرارات اتخدتها وانت محتاج تعرفها

1. **البذور السليمة بتتولّد وقت التشغيل** من نفس المكتبات اللي القارئ بيستخدمها،
   ما عدا `.xls` و`.ods`: مفيش مكتبة في قائمة الاعتماديات بتكتبهم، فحطيت عيّنتين
   **مولّدتين مرة واحدة وقت التطوير** (مش تنزيل من النت) في `tests/fuzz/fixtures/`:
   - `seed.xls` — **5,632 بايت** — اتولّدت بـ`xlwt 1.3.0` (ورقة واحدة، 3 صفوف × 3 أعمدة، أرقام ونص عربي)
   - `seed.ods` — **1,561 بايت** — اتولّدت بـ`odfpy 1.4.1` (نفس الشكل)

   **القرار (محمد، ٩ ديسمبر ٦:٤٥ م): الملفين يفضلوا زي ما هما (7,193 بايت إجمالًا).**
   مفيش اعتماديات جديدة (`xlwt`/`odfpy`) لأن كل مكتبة بتتحوّل لحجم في الملف التنفيذي
   اللي بيتسلّم. الاختبارات بتقرأ الملفين من القرص، مش بتعيد توليدهم، فمش محتاجة
   المكتبتين وقت التشغيل.
2. **`.msg` اتغطّى بملف سليم مولّد في الكود** (`hostile._compound_message`): compound file
   حقيقي 30KB بسبعة property streams، والقارئ بيقرأه بالكامل (موضوع، جسم، مُرسِل،
   مستلمين، وقت، نوع). **مش** رسالة صادرة من Outlook — عيّنة حقيقية لسه مطلوبة.
   **`.xlsb` لسه بدون ملف سليم** (مفيش كاتب للصيغة: python-calamine بيقرأ بس،
   وLibreOffice بيقول "no export filter") — تغطيته على المدخلات الغلط بس.
3. **DF-05 مش تنفيذ كود:** `defusedxml` بيمنع التوسّع فعلاً؛ العيب إن الرفض نفسه
   بيطلع كاستثناء خام.
4. **اللقطات offscreen** من بناء الكود الحالي، مش من نسخة ويندوز مبنية. لقطات
   ويندوز موجودة أصلاً في `packaging/screenshots/` للترخيص وشريط الحالة.
5. **تقرير fuzz اتكتب عربي** زي باقي دوكيومنتيشن المنتج، والأسماء التقنية
   والأكواد بالإنجليزي.

## مراجعة الصدق بين `docs/` والكود (٩ ديسمبر ٢٠٢٦)

اتفحص كل أمر وفلاج وصورة وكود خطأ ورقم في الدوكيومنتيشن. **19 تعارض** اتصلحوا كلهم
(الدليل بيوصف اللي موجود بس؛ اللي مش مبني اتشال وحطيطه في قسم «اللي الدليل ده مش
بيغطيه» في آخر كل ملف):

| # | الملف | كان مكتوب | الصح |
| --- | --- | --- | --- |
| 1 | `docs/user/guide-ar.md` §٤ | تبويبات: …الإعدادات | المراجعة بدل الإعدادات |
| 2 | نفس الملف §٤ | 6 وجهات في الشريط الجانبي بأسماء غلط | 7 + الترخيص والدعم |
| 3 | نفس الملف §٤ | شريط الحالة: ترخيص وذاكرة | صفوف • أعمدة • زمن آخر جلب |
| 4 | نفس الملف §٤ | مسار: مشروع ← نسخة ← جدول | المشروع / اسم البيانات / التبويب المفتوح |
| 5 | نفس الملف §٦ | حد 10 مليون صف وتحذير | مفيش حد ولا تحذير في الكود |
| 6 | نفس الملف §٧ | فرز بالنقر على العنوان | مفيش فرز في `ui/grid.py` |
| 7 | نفس الملف §٨/§١٤ | شارات محسوبة/مستخرجة/مقدّرة | `SourceKind`: ملف، قاعدة بيانات، API، بريد، ويب، يدوي، محسوب |
| 8 | نفس الملف §٩ | شاشة الإقرار الضريبي | مفيش شاشة؛ الحساب في `fiscal/` |
| 9 | نفس الملف §١٠ | شاشة تقرير جديد/معاينة/تصدير PDF | مفيش؛ `omni report build` بمخرج JSON |
| 10 | نفس الملف §١٢ | الشاشات بتتغير حسب الدور | `ui/` مش بيستشير `rbac` |
| 11 | نفس الملف §١٣ | «الرئيسية ← فتح مشروع» | الزر اسمه «افتح ملفاً» |
| 12 | نفس الملف §١٤ | اقتباسات رسائل الخطأ ناقصة | النصوص الحرفية من `imports/service.py:617-655` |
| 13 | `docs/dev/guide.md` | `omni --version` | `omni version` |
| 14 | نفس الملف | `commit-csv demo data.csv --table sales` | `commit-csv demo --csv data.csv --dataset sales` |
| 15 | نفس الملف | `omni licence check` | `omni licence check --file licence.json` |
| 16 | نفس الملف | `report build --version <id> --out report.pdf` | `--project` و`--dataset` مطلوبين، `--version` رقم، والمخرج JSON |
| 17 | نفس الملف | `packaging/wix/build-msi.ps1` | `packaging/build-msi.ps1` |
| 18 | نفس الملف | `make schemas` = كشف انحراف | بيصدّر؛ الانحراف بـ`--check` |
| 19 | نفس الملف (اتلقى وقت التصحيح) | §٨ في دليل المستخدم: تحليلات من «تبويب التحليل» | مفيش شاشات تحليل؛ `omni analyze profile` بس |

**اللي اتأكد إنه سليم:** 6/6 صور موجودة · 4/4 أكواد `OMNI-*` موجودة في `src/` ·
`ingest`/`analyze profile`/`chart render --x --y --out`/`store put`/`project init`/
`schema check` بتشتغل · `make lint/types/test/verify` و`dev` extra و`requires-python
>=3.12` مطابقين · أرقام المصفوفة (510 = 237 + 273، 21 قارئ، 7 دوال، 8 عائلات) ·
البذور 5,632 + 1,561 = 7,193 بايت · 664 passed + 54 xfailed في 33 ثانية ·
3686 اختبار مُجمَّع في 186 ملف.

## عيب بره نطاقي لقته المراجعة (متصلحش)

**NF-01 — `omni report build` بيفشل على مشروع عملته الأداة نفسها.** الخطوات:
`omni project init demo2` ← `omni project commit-csv demo2 --csv data.csv --dataset sales`
← `omni report build --project demo2 --dataset sales --out report.json` →
`ReportError: بايتات النسخة 1 بتهش لـc24c33adcc050021… مش للهاش المسجل 9d5cdfcb2db8db0f…`.
يعني التقرير مش بيتعمل من مشروع جديد خالص. مفيش اختبار بيغطي المسار ده من الطرفين.

## دفعة ٣٢ — حدود الشغل في `analysis/cross_source` (١٠ ديسمبر ٢٠٢٦)

مش ملفات جديدة بس: تلات تصليحات أداء حقيقية، وكل واحدة بتحوّل شغل كان يقدر يعلّق
القارئ لشغل محدود بسقف مكتوب في الكود.

| # | المكان | العيب | السقف |
|---|--------|-------|-------|
| ١ | `adapters._split_label` | سطر فيه آلاف الكلمات كان بيتقسّم شغل تربيعي: كل عدد كلمات بيتجرّب من الأول كل مرة | `_MAX_ALIAS_WORDS` = عدد كلمات أطول اسم مطبوع، فالبحث بقى خطّي في طول السطر |
| ٢ | `keys.sequence_score` | سطر تالف فيه ١٠٠ ألف حرف كان بيكلّف مقارنة حرف بحرف تربيعية | `_MAX_SCORE_CHARS = 512` |
| ٣ | `amounts.parse_amount` | قيمة مش نص كانت بتفشل بانهيار بدل خطأ مصنّف | بترفض بـ`OmniValueError` كود `OMNI-XSRC-010` ومعه نوع القيمة |

**٥ ملفات جديدة:** `tests/perf_support.py` (إزاي رقم أداء يدخل بوابة من غير ميزانية
ملي ثانية مطلقة) · `tests/perf/measurements.json` (الرقم المقاس بتاريخه ومرجعه) ·
`tests/perf/bench_aggregate_millions.py` (سكربت قياس، مش بوابة) ·
`tests/test_analysis_cross_source_fuzz.py` (٢٦٩ سطر، ١٢ اختبار fuzz) ·
`tests/test_analysis_scale_millions.py` (١٥٤ سطر، ٤ اختبارات على `OMNI_SCALE_ROWS`،
الافتراضي ٢ مليون صف).

**القرار:** البوابة بتقارن **نسبة** (الشغل ≤ `PERF_FACTOR` = ١٠ × تمريرة واحدة على
نفس الصفوف، مقاسة في نفس الرن على نفس الجهاز) مش ميزانية ملي ثانية، لأن نفس الكود
اتقاس ٤٧٦ و٥٣١ ملي ثانية على نفس الجهاز في رنّين ورا بعض.
