# تقرير التشويش على البارسرات — P15-15

**الكوميت:** `30643c8` · **التاريخ:** ٩ ديسمبر ٢٠٢٦ · **المُشغِّل:** `tests/fuzz/`

السؤال اللي التقرير ده بيجاوب عليه: **لو الملف اللي دخل للمحرك عدائي أو تالف،
إيه اللي بيوصل للمستخدم؟** المطلوب أربع حاجات، وكل واحدة ليها اختبار باسمها:

1. مفيش انهيار: أي رفض = `OmniError` برمز، مش استثناء بايثون خام.
2. مفيش تعليق: لكل حالة سقف زمني في الاختبار، والحالات التقيلة بتتشغّل في عملية
   ابن بمهلة.
3. مفيش استهلاك ذاكرة غير محدود: الحالات التقيلة بتتشغّل تحت سقف ذاكرة، والذروة
   المقاسة بتتحقق.
4. رسالة عربية مفهومة لكل ملف تالف: مسار شاشة الاستيراد بيتحقق منه لكل حالة.

## الحجم

| البند | العدد |
| --- | --- |
| حالات في المصفوفة | **177** |
| قراء مُغطّون | **15** |
| عائلات تلف | 8 |
| اختبارات في `tests/fuzz/` | 350 (324 بيعدّوا + 26 `xfail(strict=True)`) |
| زمن التشغيل | ~25 ثانية (كل الحالات، بما فيها hypothesis) |

### الحالات لكل قارئ

| القارئ | حالات |
| --- | --- |
| `read_workbook.xlsx` | 13 |
| `read_workbook.ods` | 13 |
| `read_workbook.xls` | 7 |
| `read_workbook.xlsb` | 13 |
| `read_docx.docx` | 13 |
| `read_pptx.pptx` | 13 |
| `open_document.pdf` | 11 |
| `open_document_encrypted.pdf` | 11 |
| `parquet_schema.parquet` | 9 |
| `read_parquet.parquet` | 9 |
| `read_eml.eml` | 12 |
| `read_msg.msg` | 7 |
| `read_json.json` | 20 |
| `read_generic_xml.xml` | 13 |
| `read_xbrl.xml` | 13 |

### عائلات التلف

| العائلة | حالات مختلفة |
| --- | --- |
| binary | 7 |
| eml | 12 |
| json | 20 |
| parquet | 9 |
| pdf | 11 |
| xml | 13 |
| zip | 13 |

## النتيجة لكل صيغة

| الصيغة | القارئ | حالات | النتيجة | عيوب مفتوحة |
| --- | --- | --- | --- | --- |
| CSV / TSV | `omni.api.load_table` (فيه تقرير مستقل: `docs/phase15-fuzz.md`) | 20 مكتوبة + 2000 مولّدة | 0 استثناء خام | — |
| XLSX | `ingest.readers.read_workbook` | 13 | كلها إما قراءة أو رفض بـ`OMNI-ING-041/044` | — |
| XLS | `read_workbook` | 7 | رفض مسجّل | — |
| ODS | `read_workbook` | 13 | رفض مسجّل، **ما عدا كيان XML** | DF-05 |
| XLSB | `read_workbook` | 13 (بايتات xlsx بامتداد xlsb) | رفض مسجّل | تغطية ناقصة: مفيش ملف سليم |
| JSON | `readers.structured.read_json` | 20 | **6 حالات بتطلع استثناء خام** | DF-01, DF-02, DF-03 |
| XML | `read_generic_xml`, `read_xbrl` | 13 × 2 | رفض مسجّل (billion laughs وXXE مرفوضين) | — |
| PDF | `extract.pdf.open_document` | 11 + مشفّر | رفض مسجّل | — |
| DOCX | `readers.ooxml.read_docx` | 13 | رفض مسجّل | — |
| PPTX | `read_pptx` | 13 | رفض مسجّل | — |
| EML | `readers.mail.read_eml` | 13 | رفض مسجّل (حد الأجزاء والعمق شغال) | — |
| MSG | `readers.msg.read_msg` | 7 | رفض مسجّل | تغطية ناقصة: مفيش `.msg` سليم |
| PARQUET | `readers.tabular.parquet_schema` | 9 | رفض مسجّل | — |
| PARQUET | `read_parquet` / `iter_parquet` | 9 | **7 حالات `ArrowInvalid` خام** | DF-04 |
| شاشة الاستيراد | `imports.service.preview` | 88 | **كلها** إما قراءة أو جملة عربية | — |

## العيوب المفتوحة

| # | القارئ | الملف | اللي بيطلع | الأثر | الاختبار |
| --- | --- | --- | --- | --- | --- |
| **DF-01** | `read_json` | `readers/structured.py:183` | `UnicodeDecodeError` | أي JSON مش UTF-8 (بما فيه UTF-16/32 المسموح في RFC 8259) بيقع بترايس باك | `test_df01_*` |
| **DF-02** | `read_json` | نفس المكان | `RecursionError` | ملف سطر واحد بأقواس متداخلة بيوقع المستدعي | `test_df02_*` |
| **DF-03** | `read_json` | نفس المكان | `ValueError` (حد 4300 رقم) | رقم صحيح كبير بيوقع القارئ | `test_df03_*` |
| **DF-04** | `read_parquet`, `iter_parquet`, `parquet_row_count` | `readers/tabular.py` | `pyarrow.lib.ArrowInvalid` | أي parquet تالف/مقطوع بيوقع المستدعي (نفس الملف بيلفّها صح في `parquet_schema`) | `test_df04_*` |
| **DF-05** | `read_workbook` (.ods) | `ingest/reports.py:86,96` (+ `hidden_sheets` وغيره) | `defusedxml.EntitiesForbidden` | ODS فيه DTD بيطلع استثناء خام؛ التنفيذ ممنوع فعلاً بس الرسالة ترايس باك | `test_df05_*` |
| **DF-06** | `imports.service._openpyxl_head` | `imports/service.py` | مقبض ملف مفتوح (`ResourceWarning`) | على ويندوز الملف بيفضل مقفول بعد معاينة فاشلة لحد ما الـGC يشتغل | `test_df06_*` |

كل عيب ليه `xfail(strict=True)`: يوم الإصلاح الاختبار بيعدّي، والماركر الصارم
بيحوّله لفشل يجبر إنه يتشال من القائمة.

## اللي ما اتغطاش (بصراحة)

| البند | السبب | إيه اللي محتاجينه |
| --- | --- | --- |
| `.msg` سليم | مفيش Outlook ولا مكتبة بتكتب الصيغة | عيّنة `.msg` حقيقية من محمد |
| `.xlsb` سليم | python-calamine بيقرأ بس، ومفيش كاتب | عيّنة `.xlsb` حقيقية |
| تشويش لساعات (AFL/libFuzzer) | مش متاح لبايثون هنا | بذرة ثابتة + سقف زمني في CI (البديل المتفق عليه) |
| OCR على صور مشوّهة | يحتاج PaddleOCR (اختياري) | تشغيل مع `[ocr]` |
| موصلات SQL حقيقية | محتاجة سيرفرات | `tests/fake_drivers.py` بيغطي المنطق |

## إزاي تعيد التشغيل

```bash
pytest tests/fuzz -q                 # المصفوفة الكاملة (~25 ثانية)
pytest tests/fuzz -q -m slow         # الحالات التقيلة في عملية ابن
pytest tests/fuzz/test_fuzz_defects.py -q   # العيوب المفتوحة (كلها xfail)
OMNI_FUZZ_CASES=2000 pytest tests/test_fuzz_budget.py -q   # CSV
```

## ملاحظات مقاسة

- أطول حالة في المصفوفة: **0.3 ثانية** (رسالة بـ3000 جزء).
- أعلى ذاكرة في عملية قارئ: **~90MB** (pyarrow/pymupdf محمّلين)؛ مسار المعاينة
  **~200MB** لأن `imports.service` بيستورد duckdb.
- قنبلة zip بحجم 200MB جوه مصنف: القارئ مش بيفكّها (بيقرأ الورقة المطلوبة بس)،
  فالذاكرة ثابتة.
- pymupdf بيكتب رسالة على stderr لبعض ملفات PDF التالفة ("format error: object
  is not a stream"). مش انهيار، بس ضوضاء في سجل التشغيل.

## بعد الإغلاق (٢٠٢٦-١٢-٠٩، كوميت `556c828` و`020b68a`)

الستة كلهم اتصلحوا، والماركرات اتشالت من `test_fuzz_defects.py` و`test_fuzz_parsers.py`
(`KNOWN_DEFECTS` بقت فاضية) و`test_fuzz_hypothesis.py` (`OPEN_DEFECTS` فاضية)
و`test_fuzz_isolation.py`.

- `pytest tests/fuzz -q` → **350 passed، 0 failed، 0 xfailed**.
- DF-01 `read_json`: يفك BOM (UTF-8/16/32) ويرفض غير UTF-8 بـ`OMNI-RDR-042`.
- DF-02 تعشيش → `OMNI-RDR-045`. DF-03 رقم ضخم → `OMNI-RDR-046`.
- DF-04 Parquet → `OMNI-RDR-063/064/065` عبر `_open_parquet`.
- DF-05 ODS: ٩ مواضع في `ingest/reports.py`؛ ودفع الـDTD مش بيتساب يعدّي: الحزمة
  بترفض الملف بـ`OMNI-ING-046` بدل ما تتجاهل الجزء وتكمّل.
- DF-06 `_openpyxl_head` بيفتح الملف بـ`with`، واختبار بيعدّ واصفات `/proc/self/fd`.
