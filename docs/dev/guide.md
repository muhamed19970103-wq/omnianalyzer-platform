# دليل المطوّر: من صفر إلى نسخة شغالة

الملف ده مكتوب لشخص **مش مبرمج**. كل خطوة فيها: تعمل إيه، فين تدوس، والملف
اسمه إيه، وإزاي تعرف إنها نجحت. الأرقام كلها مقاسة على الشجرة الحالية، وأي حاجة
مش مقاسة مكتوب جنبها **«لم يُختبر»**.

> **قاعدة الأرقام:** مفيش رقم في الملف ده من غير قياس أو مصدر مذكور جنبه.
> لو رقم اتغيّر بعد تعديل في الكود، الرقم القديم بيبقى غلط — أعِد القياس.

---

## ١. قبل ما تبدأ: الجهاز

| الحاجة | المطلوب | ليه |
| --- | --- | --- |
| نظام التشغيل | ويندوز 10 أو 11 (64-بت) | هو الهدف الأول للمنتج |
| بايثون | **3.12** بالظبط أو أحدث | `pyproject.toml` فيه `requires-python = ">=3.12"` |
| مساحة فاضية | 5 جيجا تقريبًا | المكتبات + مجلد البناء |
| صلاحية إنترنت | أول مرة بس | لتنزيل المكتبات |

**مهم:** بايثون 3.10 مش هينفع. لو الجهاز فيه 3.10 بس، نصّب 3.12 من
`python.org` وخليه جنب القديم.

---

## ٢. تنزيل الكود

**الطريقة أ (الأسهل، من غير git):** خُد ملف الـzip من صاحب المشروع، ودوس عليه
بالزر اليمين → **Extract All** → فك الضغط في مسار **من غير مسافات ومن غير حروف
عربية**، مثلًا `C:\omni`.

**الطريقة ب (لو معاك صلاحية على المستودع):**

```powershell
git clone https://github.com/muhamed19970103-wq/omnianalyzer-platform
```

المستودع خاص (private)؛ الأمر ده بيفشل لو حسابك مش مضاف عليه.

**التحقق:** افتح المجلد، لازم تلاقي ملف اسمه `pyproject.toml` وملف `Makefile`
ومجلد اسمه `src`.

---

## ٣. تجهيز البيئة (مرة واحدة)

1. افتح المجلد في الـFile Explorer.
2. دوس في الشريط العلوي على مسار المجلد، اكتب `powershell`، وادوس Enter.
   (أو Shift + كليك يمين → **Open PowerShell window here**.)
3. نفّذ الأوامر دي بالترتيب:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -e ".[dev]"
```

- لو ظهر خطأ أحمر عن `running scripts is disabled`، نفّذ مرة واحدة:
  `Set-ExecutionPolicy -Scope Process Bypass` وبعدها أعِد سطر التنشيط.
- العلامة إن البيئة شغالة: بداية السطر في الـPowerShell بتبقى `(.venv)`.

**ليه `.[dev]` مش بس `pip install -e .`؟** لأن مجموعة الاختبارات بتقارن أرقام
المحرك بأرقام `scipy` و`statsmodels` و`scikit-learn`، وبترسم عيّنات PDF بنفسها
بـ`reportlab` و`pillow`. كلهم في الـextra اللي اسمه `dev`. من غيرهم الاختبارات
بتفشل وهي بتتجمع أصلًا (11 ملف في البيئة اللي اتقاس عليها) مش لأن الكود غلط.

**التحقق:**

```powershell
python -c "import omni, sys; print(sys.version.split()[0]); print(omni.__file__)"
```

لازم يطبع `3.12.x` ومسار فيه `\src\omni\`.

---

## ٤. تشغيل البرنامج

```powershell
omni version          # المتوقع: omni 0.1.8 (engine 0.1.0)
omni demo             # مشروع تجريبي كامل بأمر واحد
omni schema check     # المتوقع: schemas up to date (5 files)
```

`omni demo` بيبني مشروع فيه بيانات وبيطبع ملخّص: سجل العمليات وسلامة السلسلة
وسجل التدقيق. **النجاح:** السطر بيقول `السلسلة سليمة: True` و`سليم: True`.

الواجهة الرسومية:

```powershell
omni-desktop
```

**النجاح:** نافذة عربية من اليمين للشمال، شريط علوي بـ**13 تبويبًا** (الرئيسية،
القوالب، استيراد، البيانات، التصميم، لوحات، التحليل، المراجعة، الفحص والضمان،
كشف البنك والمطابقة، مقارنة المصادر، الخبراء المعتمدون، قفل الشهر)، وشريط جانبي
بالوجهات. على ويندوز: **لم يُختبر** في البيئة اللي اتكتب عليها الملف ده
(اتجرّب على لينكس بوضع `QT_QPA_PLATFORM=offscreen`).

**شرح النقر جوّه البرنامج** (استيراد ملف، الجداول، التحليل، التقارير) موجود في
`docs/user/guide-ar.md` — ده الدليل الموجّه للمستخدم النهائي، وكل خطوة فيه
بتقول على أي زر تدوس.

---

## ٥. الاختبارات

```powershell
pytest tests/fuzz -q      # مجموعة العيوب والملفات العدائية — الأسرع
pytest -q                 # المجموعة الكاملة — أطول بكتير
```

**المقاس على الشجرة الحالية** (`pytest tests/fuzz`):

| القياس | الرقم |
| --- | --- |
| اختبارات اتجمعت | 656 |
| نجحت | 654 |
| فشلت | 2 |
| سبب الفشل | بيانات لغة عربية لمحرك OCR (`ara`) مش مسطّبة على الجهاز، مش عيب في الكود |

المجموعة الكاملة على نفس الجهاز: **4820 اختبار اتجمعوا و11 خطأ تجميع**، كلهم
بسبب مكتبات ناقصة (`scipy`/`statsmodels`/`sklearn`) — مش عيب في الكود.

رقم ويندوز موثّق في `BUILD-RECORD.md` (بناء من كوميت أقدم، `f09fe50`):
`4311 passed, 1 failed, 46 skipped, 0 errors` في 717 ثانية، و4408 اختبار
اتجمعوا. الرقم ده **مش** رقم الشجرة الحالية.

---

## ٦. بوابات الجودة — وبوابة الأنواع اللي الاختبارات مش بتشوفها

```powershell
make lint      # ruff check + ruff format --check على src tests scripts
make types     # mypy بإعدادات strict في pyproject.toml
make schemas   # تصدير JSON Schemas
make test      # pytest
make verify    # الأربعة مع بعض
```

**اقرأ ده قبل ما تعتمد على الاختبارات لوحدها:** النجاح الأخضر في `pytest` **مش
دليل كفاية**. اتسربت 3 حالات `F821` (اسم مستخدم في تعليق نوع ومش معرّف) عدّت
المجموعة وهي خضراء، لأن الكود اللي فيه تعليق النوع ما بيتنفّذش وقت التشغيل.
بوابة الأنواع هي `ruff check` + `mypy`، مش `pytest`.

**المقاس على الشجرة الحالية:**

| الأمر | النتيجة |
| --- | --- |
| `ruff check src tests scripts` | `All checks passed!` (ruff 0.17.6) |
| `ruff format --check src tests scripts` | `739 files already formatted` |
| `make schemas` / `omni schema check` | `schemas up to date (5 files)` |
| `make types` (`mypy`) | **لم يُختبر** — `mypy` مش مسطّب في البيئة اللي اتقاس عليها |

لو `ruff format --check` طلع ملفات محتاجة تنسيق، نفّذ
`python -m ruff format src tests scripts` وبعدها أعِد الفحص. متعدّلش تنسيق
ملفات حد تاني في نفس الدفعة من غير ما تقول.

---

## ٧. بناء نسخة ويندوز

الملفات المسؤولة، كلها في `packaging/`:

| الملف | بيعمل إيه |
| --- | --- |
| `WINDOWS-BUILD-STEPS.md` | الخطوات المكتوبة بخط اليد من صاحب المشروع — ابدأ منها |
| `build-win.ps1` | يبني مجلد التشغيل بـPyInstaller |
| `omnianalyzer.spec` | وصف البناء (إيه اللي بيدخل، وإيه اللي بيتشال) |
| `requirements-win-build.txt` | مكتبات البناء على ويندوز |
| `build-msi.ps1` + `wix/` | مثبّت MSI بـWiX |
| `installer.nsi` | مثبّت Inno Setup |
| `ocr_bundle.py` + `BUNDLED-OCR.md` | تجهيز بيانات OCR العربية مع النسخة |

```powershell
.\packaging\build-win.ps1
```

**النجاح:** مجلد `dist\OmniAnalyzer\` فيه `OmniAnalyzer.exe` بيفتح.
آخر بناء ويندوز موثّق في `BUILD-RECORD.md` أنتج `OmniAnalyzer-Setup-0.1.8.exe` في
رن `48972178579` على `691c94d`. (الرن `48486316272` اللي في `f09fe50` أنتج
`OmniAnalyzer-Setup-0.1.0.exe`، مش 0.1.8.) **بناء الشجرة الحالية على ويندوز: لم يُختبر.**

خطوات الـCI: `.github/workflows/windows.yml` و`ci.yml` و`build-windows.yml`
و`connectors-db.yml` و`connectors-db-extra.yml`.

---

## ٨. لو حصلت مشكلة

| الأعراض | السبب الغالب | الحل |
| --- | --- | --- |
| `No module named omni` | البيئة مش منشّطة | `.\.venv\Scripts\Activate.ps1` |
| `ModuleNotFoundError: scipy` وقت التجميع | اتعمل `pip install -e .` من غير `[dev]` | `python -m pip install -e ".[dev]"` |
| اختبارين OCR فاشلين | بيانات لغة `ara` مش موجودة | نصّب حزمة OCR العربية أو اقبل الفشل ده كبيئي |
| النافذة مش بتفتح على سيرفر لينكس | مفيش شاشة | `QT_QPA_PLATFORM=offscreen` |
| `running scripts is disabled` | سياسة PowerShell | `Set-ExecutionPolicy -Scope Process Bypass` |
| `make` مش موجود على ويندوز | Makefile محتاج `make` | نفّذ أوامره يدوي: `python -m ruff check ...`, `python -m pytest -q` |

عيوب الكود المعروفة والبنود الناقصة: `docs/dev/fuzz-report.md` وقسم ٧ في
`docs/START-HERE.md`.
