# CI في المستودع ده / CI in this repository

الوركفلو الوحيد الشغّال هنا: `.github/workflows/windows.yml` — على `windows-latest`،
بيتشغّل بـ`workflow_dispatch` بس (دقايق ويندوز بتتحاسب الضعف، والشجرة عندها اختبار
`tests/test_workflows_are_manual_only.py` بيمنع أي زناد تلقائي في أي وركفلو).

The only workflow wired up here is `.github/workflows/windows.yml`, on
`windows-latest`, started by `workflow_dispatch` only: private repos bill Windows
minutes at 2x, and `tests/test_workflows_are_manual_only.py` forbids an automatic
trigger in any workflow of this repository.

## جوبين، ومش مربوطين ببعض / Two jobs, no `needs`

**١. `build-and-gate` — ده اللي بيطلّع النتيجة:**

1. Python 3.12 + `pip install -r packaging/requirements-win-build.txt` (النسخ المقفولة: pyinstaller 6.22.3، PySide6-Essentials) + `pip install -e .`.
2. تجهيز OCR: تثبيت Tesseract، إضافة `ara` و`osd`، التأكد إن `ara/eng/osd`
   موجودين، نسخهم في `vendor/tesseract` في **جذر المستودع** (مش جوه `packaging/`)،
   وبعدين سؤال الحارس نفسه
   (`packaging/ocr_bundle.py:problems`) — لو رجّع أي نقص، الجوب يفشل هنا.
3. بناء `packaging/omnianalyzer.spec`.
4. بوابات على الـexe المبنية: `--version` · `--ocr-check` (لازم `arabic: yes`) ·
   `--check` · `--check --file <csv>` · `--check --file <pdf>` — كل واحدة لازم
   ترجّع عدّ صفوف، وكل تشغيل له مهلة محدودة. البوابات بتشتغل كلها الأول وبتفشل
   في الآخر، فالبوابة اللي بتفشل مش بتخفي أرقام اللي بعدها.
5. العاملان على بروتوكولهم الحقيقي: `omni.readers.worker` (pickle داخل/خارج) و
   `omni.plugins.worker` (JSON داخل/خارج) — بيشتغل حتى لو بوابة فشلت.
6. رفع الـartifact: `OmniAnalyzer.exe` + لستة كل ملفات `dist/` بأحجامها +
   لوج كل بوابة.
7. ملخص في صفحة التشغيل.

**٢. `suite-windows`:** السويت لوحدها (`python -m pytest -q`). فشلها بيحمّر
الوركفلو، بس **مش بيمنع** الجوب الأول من إنه يبني ويقيس ويطلّع أرقام.

**١. `build-and-gate`** answers one question with numbers: does the built exe open
a CSV and a PDF and show rows on Windows. **٢. `suite-windows`** runs the suite
on its own, so a Windows-only collection error is visible without hiding the exe.

## حدوده / Limits

- **مفيش شاشة على سيرفرات GitHub.** `QT_QPA_PLATFORM=offscreen` بيبني النافذة
  ويعدّ التابات، وده **مش بديل عن الفحص البصري** (عنوان النافذة، الخطوط، RTL) —
  ده بيفضل على جهاز ويندوز حقيقي.
- **الـOCR نفسه مش بيتقاس هنا:** البوابات بتتأكد إن المحرّك موجود وإنه بيشوف
  `ara`، مش إن صفحة عربية ممسوحة رجعت كلام صح. ده محتاج صفحة حقيقية على ويندوز.

## ملفات الوركفلو التانية في الشجرة

الشجرة فيها `.github/workflows/build-windows.yml` و`ci.yml` و`connectors-db*.yml`،
وكلها `workflow_dispatch` بس. `build-windows.yml` مالوش خطوة vendor للـOCR، فلو
اتشغّل بإيده هيفشل عند PyInstaller — الـvendor بيتجهّز في `windows.yml` وقت التشغيل.
