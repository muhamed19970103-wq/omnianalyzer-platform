# تقرير التراخيص — مولَّد من البيئة

هذا الملف **مولَّد آليًا** من بيانات الحزم المثبّتة (`*.dist-info/METADATA`).
كل صف يقرأ: الاسم، النسخة، تعبير الترخيص كما تعلنه الحزمة، وهل تحمل ملف ترخيص.

- البيئة: Python 3.12.16 (مُدارة بـ`uv`)، تثبيت `-e .[dev]` على كوميت `c3b1954`.
- تاريخ التوليد: 2026-12-10.
- عدد الحزم: **98**.

## ما ليس في جدول الحزم: مرجعه الرسمي (لم يُتحقق داخل هذه البيئة)

| المكوّن | الترخيص المعلن | المصدر الرسمي | لماذا لم يُتحقق هنا | الأمر الذي يثبته |
| --- | --- | --- | --- | --- |
| PySide6 / Qt | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only (أو ترخيص تجاري من Qt) | https://pypi.org/project/PySide6/ + https://doc.qt.io/qtforpython-6/licenses.html | إضافة `ui` غير مثبّتة في بيئة الاختبار؛ الترخيص أعلاه مقروء من المصدر الرسمي لا من `METADATA` | `.venv/bin/pip install -e ".[ui]"` ثم قراءة `License` من `PySide6-*.dist-info/METADATA` |
| Tesseract + `tessdata` | Apache License 2.0 | https://raw.githubusercontent.com/tesseract-ocr/tesseract/main/LICENSE | برنامج نظام لا حزمة بايثون؛ غير مثبّت هنا | `tesseract --version` وقراءة `LICENSE` المرفق بحزمة النظام |
| PaddleOCR | Apache License 2.0 | https://pypi.org/project/paddleocr/ | إضافة `ocr` غير مثبّتة | `.venv/bin/pip install -e ".[ocr]"` ثم قراءة `License` من `METADATA` |
| PaddlePaddle + الموديلات | Apache Software License | https://pypi.org/project/paddlepaddle/ | إضافة `ocr` غير مثبّتة؛ ترخيص الموديلات المسحوبة يُقرأ من صفحة كل موديل | `.venv/bin/pip install -e ".[ocr]"` ثم قراءة `License` من `METADATA` |
| Datashader | BSD-3-Clause | https://pypi.org/project/datashader/ | غير معلن في `pyproject.toml` وغير مثبّت، فهو ليس مكوّنًا في هذا الإصدار؛ يُسجَّل هنا للسجل فقط | لا شيء يثبته اليوم: الحزمة غير موجودة في الشجرة |
| الخطوط المشحونة | SIL Open Font License 1.1 | `docs/sources/fonts-ibm-plex.md` وملفات `OFL-*.txt` بجوار الخطوط | مسجّلة بالبايت وبصمة SHA-256 في ملفها، لا في جدول الحزم | — |

## الجدول الكامل

| # | الحزمة | النسخة | الترخيص كما تعلنه الحزمة | ملف ترخيص |
| --- | --- | --- | --- | --- |
| 1 | `annotated-doc` | 0.0.7 | MIT | نعم |
| 2 | `annotated-types` | 0.8.0 | MIT | نعم |
| 3 | `arabic-reshaper` | 3.1.0 | MIT | نعم |
| 4 | `ast_serialize` | 0.13.1 | MIT | نعم |
| 5 | `attrs` | 26.1.0 | MIT | نعم |
| 6 | `build` | 1.6.1 | MIT | نعم |
| 7 | `cffi` | 2.1.1 | MIT-0 | نعم |
| 8 | `cfgv` | 3.5.0 | MIT | نعم |
| 9 | `charset-normalizer` | 3.5.3 | MIT | نعم |
| 10 | `cloudpickle` | 3.1.3 | BSD-3-Clause | نعم |
| 11 | `contourpy` | 1.4.0 | BSD-3-Clause | نعم |
| 12 | `coverage` | 7.18.0 | Apache-2.0 | نعم |
| 13 | `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause | نعم |
| 14 | `cycler` | 0.12.1 | Copyright (c) 2015, matplotlib project | نعم |
| 15 | `defusedxml` | 0.7.1 | PSFL | لا |
| 16 | `distlib` | 0.4.5 | Python-2.0.1 | نعم |
| 17 | `duckdb` | 1.5.6 | MIT License | لا |
| 18 | `et_xmlfile` | 2.0.0 | MIT | نعم |
| 19 | `fastavro` | 1.14.0 | MIT | نعم |
| 20 | `filelock` | 4.4.2 | MIT | نعم |
| 21 | `fonttools` | 4.69.1 | MIT | نعم |
| 22 | `formulaic` | 1.2.2 | MIT | نعم |
| 23 | `hijridate` | 2.6.0 | MIT | نعم |
| 24 | `hypothesis` | 6.170.40 | MPL-2.0 | نعم |
| 25 | `identify` | 2.6.20 | MIT | نعم |
| 26 | `iniconfig` | 2.3.1 | MIT | نعم |
| 27 | `interface_meta` | 2.0.1 | MIT | نعم |
| 28 | `joblib` | 1.6.0 | BSD-3-Clause | نعم |
| 29 | `jsonschema` | 4.26.0 | MIT | نعم |
| 30 | `jsonschema-specifications` | 2025.9.1 | MIT | نعم |
| 31 | `kiwisolver` | 1.5.1 | ========================= | نعم |
| 32 | `librt` | 0.17.0 | MIT | نعم |
| 33 | `lxml` | 6.2.1 | BSD-3-Clause | نعم |
| 34 | `Markdown` | 3.11.4 | BSD-3-Clause | نعم |
| 35 | `markdown-it-py` | 4.3.0 | MIT License | نعم |
| 36 | `matplotlib` | 3.11.2 | License agreement for matplotlib versions 1.3.0 and later | لا |
| 37 | `mdurl` | 0.1.2 | MIT License | لا |
| 38 | `msoffcrypto-tool` | 5.4.2 | MIT | لا |
| 39 | `mypy` | 2.4.1 | MIT | نعم |
| 40 | `mypy_extensions` | 1.2.0 | MIT | نعم |
| 41 | `narwhals` | 2.31.0 | MIT | نعم |
| 42 | `nodeenv` | 1.12.0 | BSD | نعم |
| 43 | `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | نعم |
| 44 | `olefile` | 0.47 | BSD | لا |
| 45 | `omnianalyzer` | 0.1.5 | Proprietary | لا |
| 46 | `opencv-python-headless` | 4.14.0.94 | Apache 2.0 | نعم |
| 47 | `openpyxl` | 3.1.5 | MIT | نعم |
| 48 | `orjson` | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) | نعم |
| 49 | `packaging` | 26.4 | Apache-2.0 OR BSD-2-Clause | نعم |
| 50 | `pandas` | 3.1.2 | BSD-3-Clause | نعم |
| 51 | `pandas-stubs` | 3.1.2.261202 | BSD-3-Clause | نعم |
| 52 | `pathspec` | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) | نعم |
| 53 | `patsy` | 1.0.3 | 2-clause BSD | نعم |
| 54 | `pillow` | 11.3.0 | MIT-CMU | نعم |
| 55 | `platformdirs` | 4.14.10 | MIT | نعم |
| 56 | `pluggy` | 1.7.0 | MIT | نعم |
| 57 | `polars` | 1.44.2 | Copyright (c) 2025 Ritchie Vink | نعم |
| 58 | `polars-runtime-32` | 1.44.2 | MIT | نعم |
| 59 | `pre-commit` | 3.8.0 | MIT | نعم |
| 60 | `pyarrow` | 19.0.1 | Apache Software License | نعم |
| 61 | `pycparser` | 3.12 | BSD-3-Clause | نعم |
| 62 | `pydantic` | 2.14.4 | MIT | نعم |
| 63 | `pydantic_core` | 2.50.5 | MIT | نعم |
| 64 | `Pygments` | 2.21.0 | BSD-2-Clause | نعم |
| 65 | `pymupdf` | 1.28.2 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | لا |
| 66 | `pyparsing` | 3.3.3 | MIT | نعم |
| 67 | `pyproject_hooks` | 1.3.3 | MIT | نعم |
| 68 | `pyright` | 1.1.414 | MIT | نعم |
| 69 | `pytest` | 8.4.2 | MIT | نعم |
| 70 | `pytest-cov` | 5.0.0 | MIT | نعم |
| 71 | `python-bidi` | 0.6.12 | GNU Library or Lesser General Public License (LGPL) | نعم |
| 72 | `python-calamine` | 0.10.0 | MIT | نعم |
| 73 | `python-dateutil` | 2.9.0.post0 | Dual License | نعم |
| 74 | `python-discovery` | 1.9.11 | MIT | نعم |
| 75 | `python-docx` | 1.2.0 | MIT | نعم |
| 76 | `python-pptx` | 1.0.2 | MIT | نعم |
| 77 | `PyYAML` | 6.0.4 | MIT | نعم |
| 78 | `referencing` | 0.37.0 | MIT | نعم |
| 79 | `reportlab` | 4.5.1 | BSD license (see license.txt for details), Copyright (c) 2000-2025, ReportLab Inc. | نعم |
| 80 | `rich` | 13.9.4 | MIT | لا |
| 81 | `rpds-py` | 2026.9.1 | MIT | نعم |
| 82 | `ruff` | 0.17.6 | MIT | نعم |
| 83 | `scikit-learn` | 1.10.0 | BSD-3-Clause | نعم |
| 84 | `scipy` | 1.18.1 | Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers. | لا |
| 85 | `shellingham` | 1.5.4 | ISC License | نعم |
| 86 | `six` | 1.17.0 | MIT | نعم |
| 87 | `sortedcontainers` | 2.4.0 | Apache 2.0 | لا |
| 88 | `statsmodels` | 0.15.0 | BSD-3-Clause | نعم |
| 89 | `threadpoolctl` | 3.8.0 | BSD-3-Clause | نعم |
| 90 | `typer` | 0.29.3 | MIT | نعم |
| 91 | `types-PyYAML` | 6.0.12.20261206 | Apache-2.0 | نعم |
| 92 | `typing-inspection` | 0.4.5 | MIT | نعم |
| 93 | `typing_extensions` | 4.16.0 | PSF-2.0 | نعم |
| 94 | `tzdata` | 2026.6 | Apache-2.0 | نعم |
| 95 | `virtualenv` | 21.17.2 | MIT | نعم |
| 96 | `wrapt` | 2.5.2 | BSD-2-Clause | نعم |
| 97 | `xlsxwriter` | 3.3.5 | BSD-2-Clause | نعم |
| 98 | `zstandard` | 0.26.0 | BSD-3-Clause | نعم |

## مكوّنات تحتاج قرارًا

- **`pymupdf`**: `Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`.
  AGPL في منتج `Proprietary` مسألة توزيع، لا تفصيل. الخيارات الثلاثة في
  `docs/adr/0010-license-report.md`، والقرار لمحمد.
- **`python-bidi`**: LGPL — يلزم ربط ديناميكي وإتاحة النص وإمكانية الاستبدال.
- **`orjson`**: MPL-2.0 — تعديل ملفات المكتبة نفسها يجب إتاحته.

## كيف يُعاد التوليد

```bash
.venv/bin/python docs/sources/gen_licenses.py
```

