# OmniAnalyzer

منصة تحليل بيانات صناعية، Windows-first. المحرّك مكتوب بـ Python 3.12 فوق
Arrow/Polars/DuckDB، مع طبقات صارمة ومنفصلة عن الواجهة.

Industrial-grade data analysis platform: ingestion, provenance, validation,
analysis, domain packs, visualisation and reporting on one engine.

> **الحالة / Status:** Phase 0 (architecture & tooling) و Phase 1 (core data
> model) مكتملتان. المشروع في بدايته: الطبقات المعلنة في `docs/architecture.md`
> هي العقد، والمراحل من 2 إلى 15 تبني فوقها.

## لماذا هذا المستودع موجود

كل رقم يُعرض على المستخدم يجب أن يكون قابلًا للتتبّع إلى مصدره، وكل عملية يجب أن
تكون قابلة لإعادة التشغيل بنفس الناتج. لذلك تبدأ المنصة بالمعرّفات والمصدر
والتتبّع (provenance/lineage)، لا بالواجهة.

Every number must be traceable to its source, and every operation must replay to
an identical hash. That is why the repository starts with identifiers,
provenance and lineage rather than with a UI.

## التركيب / Install

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows
# source .venv/bin/activate     # Linux / macOS
pip install -e ".[dev]"
```

## الاستخدام / Usage

```bash
omni --version
omni schema export --out schemas      # regenerate JSON Schemas
omni schema check --out schemas       # fail if they drifted
omni demo                             # Phase 1 CLI demo (trace + replay)
omni demo --json
```

## الجودة / Quality gates

```bash
make lint      # ruff check + ruff format --check
make types     # mypy --strict
make schemas   # regenerate JSON Schemas
make test      # pytest
make verify    # all of the above
```

## البنية / Layout

```
src/omni/core/         identifiers, canonical JSON, exceptions, error taxonomy
src/omni/values/       typed values: money, quantity, temporal, text
src/omni/provenance/   provenance records
src/omni/lineage/      lineage records and graph
src/omni/oplog/        operation log and replay engine
src/omni/audit/        hash-chained audit trail
src/omni/dataset/      immutable Arrow-backed dataset
src/omni/rules/        declarative rule packs (schema + loader)
src/omni/viz/          chart specification
src/omni/cli/          command line surface
schemas/               generated JSON Schema (draft 2020-12)
docs/                  architecture, standards, models, risk register
```

## الترخيص / Licence

Proprietary. All rights reserved.

## بناء المشروع من السورس

انظر `README-BUILD.md`: البرامج المطلوبة، الأوامر بالحرف، وبناء `exe`.

## قاعدة: كل زر على الشاشة الرئيسية متوصّل وله اختبار

الدرس اللي دفعنا له تمن غالي: أول نسخة ويندوز فتحت عند المستخدم وكل زر على
الشاشة الرئيسية كان بيطلّع إشعار وخلاص — «افتح ملفاً»، والمشاريع النموذجية،
وزرار «استيراد» في تبويب الاستيراد. الاختبارات كانت كلها خضرا لأنها كانت بتتأكد
إن الإشعار ظهر، مش إن البيانات فتحت.

من هنا ورايح، أي زر أو تاب أو عنصر قائمة:

1. **لازم يعمل الفعل اللي اسمه بيقوله** — منتقي ملفات (`QFileDialog`)، تحميل
   جدول، تنفيذ تحليل، أو تصدير. الإشعار لوحده = الزر ناقص.
2. **لازم يكون له اختبار بيدوس عليه فعلاً** (`button.click()`) ويتأكد من النتيجة
   (صفوف ظهرت، تاب اتغيّر، ملف اتكتب) — مش من الإشعار.
3. **أي فشل يوصل للمستخدم** برسالة (`QMessageBox`) وسطر في اللوج، ممنوع `except: pass`.

الاختبارات دي في `tests/test_ui_home_wiring.py`، وأي زر جديد يتضاف لازم يتضاف معاه
اختبار في نفس الملف.
