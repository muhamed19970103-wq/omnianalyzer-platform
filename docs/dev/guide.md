# دليل المطوّر — OmniAnalyzer

> **لمين الدليل ده:** أي حد هيكتب كود في المشروع. بيوصف البيئة، وبوابات الجودة،
> وقواعد التنقل في الشجرة، وإزاي تضيف قارئ صيغة أو موصل أو تعبّئ البناء.

**فهرس:** [البيئة](#١-البيئة) · [التشغيل](#٢-التشغيل) · [بوابات الجودة](#٣-بوابات-الجودة) ·
[خريطة الشجرة](#٤-خريطة-الشجرة) · [قواعد الكود](#٥-قواعد-الكود) ·
[إضافة قارئ](#٦-إضافة-قارئ-صيغة-جديدة) · [إضافة موصل](#٧-إضافة-موصل) ·
[الأخطاء](#٨-الأخطاء-وأكوادها) · [التغليف](#٩-التغليف-والبناء) · [الاختبارات](#١٠-الاختبارات)

---

## ١. البيئة

- Python **3.12** (المشروع مش بيشتغل على 3.10: بيستخدم `StrEnum` و`match`).
- ويندوز هو الهدف الأول، ولينكس هو بيئة CI.

```bash
git clone <repo> omnianalyzer && cd omnianalyzer
python -m venv .venv
.venv/Scripts/activate           # Windows
# source .venv/bin/activate      # Linux / macOS
pip install -e ".[dev]"
```

الاعتماديات الأساسية: `polars`, `pyarrow`, `duckdb`, `pandas`, `openpyxl`,
`python-calamine`, `pymupdf`, `python-docx`, `python-pptx`, `olefile`,
`defusedxml`, `fastavro`, `pydantic`, `typer`. الواجهة: `PySide6` (اختياري في
`[ui]`). المحرّك كله بيستورد من غير Qt — أي `import PySide6` برّه `src/omni/ui`
عيب معماري.

## ٢. التشغيل

```bash
omni --version
omni-desktop                       # الواجهة
omni ingest path/to/file.xlsx      # قراءة مصنف وتقرير محتواه
omni analyze profile data.csv      # بروفايل أعمدة كـ JSON
omni chart render data.csv --x a --y b --out chart.png
omni project init demo             # مشروع: manifest + catalog + مخزن
omni project commit-csv demo data.csv --table sales
omni report build --version <id> --out report.pdf
omni store put file.bin            # مخزن معنون بالمحتوى
omni licence check                 # تحقق من الترخيص بدون إنترنت
```

## ٣. بوابات الجودة

```bash
make lint      # ruff check + ruff format --check  (src tests scripts)
make types     # mypy --strict
make schemas   # omni schema check  (كشف انحراف الـ JSON Schemas)
make test      # pytest
make verify    # الأربعة مع بعض — ده اللي CI بيشغّله
```

القاعدة: **مفيش دمج قبل `make verify` أخضر**. الاختبارات الحالية أكثر من 3000
اختبار موزّعة على 186 ملف.

## ٤. خريطة الشجرة

```
src/omni/
  core/          معرّفات، JSON قانوني، OmniError، تصنيف الأخطاء (ErrorSpec)
  values/        أنواع القيم: money (Decimal)، quantity، temporal، text
  provenance/    سجل المصدر لكل قيمة
  lineage/       الرسم البياني للتتبّع
  oplog/         سجل العمليات وإعادة التشغيل
  audit/         سلسلة تدقيق مربوطة بـ HMAC
  storage/       مخزن معنون بالمحتوى، عمودي، ميزانية الذاكرة، الإلغاء
  ingest/        محرّك القراءة: calamine، الترميز، التدفق، تقارير السلامة
  readers/       قراء الصيغ: ooxml، structured (JSON/XML/XBRL/UBL)، mail، msg، tabular
  imports/       خدمة الاستيراد اللي الشاشة بتنادي عليها (preview / execute)
  connectors/    SQLite + سيرفرات SQL (بسائقين اختياريين)
  dataset/       الإطار (frame) والتحميل
  analysis/      بروفايل، تكرار، شذوذ، علاقات، سلاسل زمنية، مطابقة مصادر
  assurance/     بنفورد، عينات، ثلاثي الأطراف، أوراق عمل
  fiscal/        ض.ق.م، الدخل، التسويات
  rules/         قواعد قابلة للنسخ والتأريخ
  reporting/     بناء التقارير وتصديرها
  viz/           الرسوم والتجميع
  api/           السطح العام للاستخدام من خارج الواجهة
  cli/           أوامر typer
  ui/            shell/ (شاشات)، views/، widgets/، tokens/ (التصميم)
  commercial/    الترخيص، التحديث الموقّع، التفعيل
  security/      RBAC و PII
  plugins/       صيغ إضافية
tests/           اختبارات + مجاميع (corpus) + fuzz/
packaging/       PyInstaller spec + WiX + سكربتات البناء
docs/            مستندات هندسية + دليل المستخدم + دليل المطوّر
```

## ٥. قواعد الكود

1. **الطبقات اتجاه واحد:** `ui → api/service → (analysis, ingest, reporting) →
   core`. ممنوع طبقة تحتانية تستورد من فوق.
2. **الفلوس `Decimal` دايمًا** (ADR-0005). ممنوع `float` في أي حساب مالي؛
   التحويل لـ float للعرض بس.
3. **مفيش رقم من غير مصدر:** أي قيمة محسوبة لازم تسجّل provenance (مدخلات،
   عملية، إصدار الكود).
4. **البارسرات على مدخلات غير موثوقة:** كل قارئ لازم يرمي `OmniError` برمز،
   ممنوع استثناء بايثون خام يطلع للمستخدم.
5. **حدود الذاكرة:** التحميل بيتدفق (streaming)؛ أي مسار بيقرأ ملف كامل في الذاكرة
   لازم يعلن السبب.
6. **عزل العمليات** للبارسرات الخطرة (ADR-0003).
7. **مفيش شبكة** في التشغيل العادي إلا في مسار التحديث الموقّع.

## ٦. إضافة قارئ صيغة جديدة

1. **القارئ** في `src/omni/readers/<name>.py`:
   - دالة `read_<name>(path: Path) -> <Document>`؛
   - أي فشل = `raise ReaderError("...", code="OMNI-RDR-0NN", context={...})`؛
   - **كل** ما بيتقرأ جوه `try/except`، بما فيه فك الترميز وفتح الأرشيف — لا
     تفتح ملف برّه الحماية.
2. **التسجيل** في `src/omni/imports/service.py`:
   - أضف الامتداد في `SUPPORTED_KINDS`،
   - أضف دالة `_preview_<kind>` وربطها في قاموس `preview`،
   - أضف جملة عربية في `FAILURE_HINTS` (المستخدم بيشوفها).
3. **الاختبارات:**
   - اختبار وحدة بحالة سليمة وحالة تالفة؛
   - أضف الصيغة في `tests/fuzz/hostile.py` (بذرة + عائلة تلف) — تظهر تلقائيًا في
     مصفوفة `tests/fuzz/test_fuzz_parsers.py`؛
   - لو الصيغة حاوية (zip/OLE) ضيفها في `test_fuzz_isolation.py`.
4. **التغليف:** لو أضفت باكدج جديد تحت `src/omni/`، **لازم** يتسمى في
   `packaging/omnianalyzer.spec`، وإلا يغيب من الـ exe من غير أي خطأ.
   `tests/test_packaging_covers_every_package.py` بيفشل ويقول الاسم.
5. **الدوكيومنتيشن:** أضف الصيغة في جدول الصيغ في `docs/user/guide-ar.md`.

## ٧. إضافة موصل

- الواجهة في `src/omni/connectors/`؛ السائق الاختياري بيتستورد جوّه الدالة.
- الموصل لازم يعلن قدراته (قراءة فقط/كتابة) وحدوده (صفوف، مهلة).
- سيرفر SQL محتاج ترخيص (بوابة `connectors/licensing.py`).
- الاختبارات بتستخدم `tests/fake_drivers.py`، مش سيرفر حقيقي.

## ٨. الأخطاء وأكوادها

كل خطأ للمستخدم هو `OmniIssue` بـ:

```python
OmniError("رسالة قصيرة", code="OMNI-RDR-061", context={"path": ..., "reason": ...})
```

- الشكل: `OMNI-<AREA>-<NNN>`، والمناطق: `CORE, VAL, IO, PARSE, DATA, RULE, JOB,
  SEC, REP, AI`.
- الأكواد مسجّلة في `src/omni/core/exceptions.py` مع `message_ar`، `message_en`،
  و`remediation_ar/en`.
- **ممنوع** كود جديد من غير تسجيل؛ اختبارات التصنيف بتفشل.
- رسالة المستخدم عربية دايمًا؛ التفصيل التقني بيتحط في `context` مش في نص الرسالة
  العربي.

## ٩. التغليف والبناء

```powershell
pyinstaller packaging/omnianalyzer.spec        # exe
powershell packaging/wix/build-msi.ps1         # MSI (WiX v3)
```

- الـ spec بيجمع الأصول: 18 ملف QSS في `ui/assets/theme/screens`، 2 في `theme`،
  و`tokens.final.json` + `tokens.json`. لو ضفت أصل جديد، ضيفه للـ spec.
- MSI فيه نسختين: per-machine (`OmniAnalyzer.wxs`) و per-user
  (`OmniAnalyzer-peruser.wxs`)؛ نسخة per-user **ممنوع** تمسح
  `%LOCALAPPDATA%\OmniAnalyzer` عند إلغاء التثبيت.
- البناء في CI: GitHub Actions على `windows-latest`.

## ١٠. الاختبارات

| النوع | المكان | بيثبت إيه |
| --- | --- | --- |
| وحدة | `tests/test_*.py` | كل دالة بسلوكها |
| ذهبية | `tests/golden/` | مخرجات مطابقة لمرجع |
| مجاميع | `tests/corpus_*.py` | ملفات حقيقية معقدة |
| fuzz | `tests/fuzz/` | أي بايتات: قراءة أو رفض برمز، مفيش تعليق ولا انفجار ذاكرة |
| أداء | `tests/test_perf_10m.py` | 10 مليون صف بذاكرة محدودة |

```bash
pytest tests/fuzz -q                      # مصفوفة fuzz كاملة (~25 ثانية)
pytest tests/fuzz -q -m slow              # حالات العزل التقيلة
OMNI_FUZZ_CASES=2000 pytest tests/test_fuzz_budget.py -q
```

**قاعدة العيوب:** أي عيب مكتشف بيتسجّل كـ `xfail(strict=True)` مع رقم
(`DF-01`..`DF-06` في `tests/fuzz/test_fuzz_defects.py`) وبيتكتب في
`docs/dev/fuzz-report.md`. `xfail` مش أخضر: يوم الإصلاح الاختبار بيعدّي، والماركر
الصارم بيحوّل ده لفشل يجبرك تشيله.
