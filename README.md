# omnianalyzer-platform

مستودع جديد لشجرة OmniAnalyzer الحالية (ديسمبر 2026). خاص: مفيش حاجة هنا منشورة.

New repository for the current OmniAnalyzer tree, plus its Windows build and
verification workflow. Private.

## ما يفعله الوركفلو / What the workflow does

`.github/workflows/windows.yml` على `windows-latest`:

1. Python 3.12 + `pip install -e ".[dev,ui]"` + PyInstaller.
2. السويت: `python -m pytest -q`.
3. العاملان `omni.readers.worker` و`omni.plugins.worker` بيردّوا على stdio.
4. بناء `packaging/omnianalyzer.spec`.
5. بوابة الملفات: الـexe المبنية تفتح CSV وPDF فعليًا وتطبع صفوف/أعمدة/تابات.
6. الوركفلو يفشل لو أي خطوة فشلت.

بيشتغل يدوي (`workflow_dispatch`) أو على push لـ`main` بس، عشان دقايق Actions على
الحساب المجاني (ويندوز بيتحاسب الضعف).

## حدوده / Limits

سيرفرات GitHub ملهاش شاشة. الوركفلو بيبني النافذة بـ`QT_QPA_PLATFORM=offscreen`
وبيعدّ التابات، **وده مش بديل عن الفحص البصري** (عنوان النافذة، الخطوط، RTL) اللي
بيفضل على جهاز ويندوز حقيقي.
