# CI في المستودع ده / CI in this repository

الوركفلو الوحيد الشغّال هنا: `.github/workflows/windows.yml` — على `windows-latest`،
بيتشغّل بـ`workflow_dispatch` بس (دقايق ويندوز بتتحاسب الضعف، والشجرة عندها اختبار
`tests/test_workflows_are_manual_only.py` بيمنع أي زناد تلقائي في أي وركفلو).

The only workflow wired up here is `.github/workflows/windows.yml`, on
`windows-latest`, started by `workflow_dispatch` only: private repos bill Windows
minutes at 2x, and `tests/test_workflows_are_manual_only.py` forbids an automatic
trigger in any workflow of this repository.

## خطواته / What it runs

1. Python 3.12 + `pip install -e ".[dev,ui]"` + PyInstaller 6.11.1.
2. السويت: `python -m pytest -q`.
3. العاملان على بروتوكولهم الحقيقي: `omni.readers.worker` (pickle داخل/خارج) و
   `omni.plugins.worker` (JSON داخل/خارج) — كل واحد لازم يرد رد صالح.
4. تجهيز OCR: تثبيت Tesseract، إضافة `ara.traineddata`، التأكد إن `ara/eng/osd`
   موجودين، نسخهم في `packaging/vendor/tesseract`، وبعدين سؤال الحارس نفسه
   (`packaging/ocr_bundle.py:problems`) — لو رجّع أي نقص، الوركفلو يفشل هنا.
5. بناء `packaging/omnianalyzer.spec`.
6. بوابات على الـexe المبنية: `--version` · `--ocr-check` (لازم `arabic: yes`) ·
   `--check` · `--check --file <csv>` · `--check --file <pdf>` — كل واحدة لازم
   ترجّع عدّ صفوف، وكل تشغيل له مهلة محدودة.
7. ملخص في صفحة التشغيل.

أي خطوة تفشل → الوركفلو يفشل.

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
