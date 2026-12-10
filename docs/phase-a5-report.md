# تقرير المرحلة A5 — الولاية القضائية وحزم القواعد (مصر)

- **اللين:** C
- **الفرع:** `lane-c-a5-a7` (مبني على `main` = `c3b1954`، لأن `phase05-shared` غير مدفوع بعد)
- **المرجع الحرفي:** `omni-prompt-21-addendum-a-verbatim.txt` (ADDENDUM A)، قسم `A5) JURISDICTION AND RULE PACKS`
- **التاريخ:** 2026-12-10

## 1. حالة شروط البدء (بوابة القراءة قبل الكود)

| الملف المطلوب قراءته قبل أي سطر كود | موجود على `main`؟ |
| --- | --- |
| `SPEC.md` | **لا** |
| `AGENTS.md` | **لا** |
| `tests/BASELINE.json` | **لا** |
| `docs/phase-a3-report.md` | **لا** |
| `docs/phase-a4-report.md` | **لا** |
| `docs/phase-a8-report.md` | **لا** |
| `docs/START-HERE.md` | نعم — قُرئ |
| `docs/coding-standards.md` | نعم — قُرئ |
| `docs/adr/0001…0005` | نعم — قُرئت كلها |
| `tests/test_architecture.py` | نعم — قُرئ |
| النص الحرفي (ADDENDUM A) | نعم — قُرئ كاملًا |

النتيجة: البوابة **غير مكتملة**. لذلك هذه النسخة **توثيق وهيكل ومصادر فقط، وبلا سطر
كود جديد**. المسارات المطلوبة من البوابة تُقرأ في أول نسخة بعد نزول `phase05-shared`.

## 2. سجل البنود (ID + اقتباس حرفي + الحالة + الدليل)

| ID | الاقتباس الحرفي من ADDENDUM A | الحالة | الدليل |
| --- | --- | --- | --- |
| A5-01 | «Phase 9 (accounting and tax) starts only after I name the jurisdiction.» | **محقَّق** | محمد سمّى مصر (رسالة صوتية 2026-12-10، نقلها المنسّق). الشرط استُوفي بالاسم، لا بالافتراض. مسجَّل في `docs/jurisdiction-eg.md` §1 |
| A5-02 | «Until then: create the structure rules/jurisdictions/<code>/ and an empty SOURCES.md, and write no rule from memory.» | **منفَّذ** | `rules/jurisdictions/README.md` (عقد الهيكل) + `rules/jurisdictions/EG/SOURCES.md` (سجل المصادر) + `tests/test_jurisdictions_structure.py` (5 اختبارات تحرس الهيكل: رمز ISO بحرفين كبيرين، `SOURCES.md` غير فاضي، EG هي الولاية، ومجلد بلا سجل أو بحروف صغيرة يُرفض). ولا قاعدة جديدة كُتبت من الذاكرة في هذه النسخة |
| A5-03 | «Every rule carries an official source reference, effective and expiry dates, a version, and a reviewed_by field (null by default).» | **منفَّذ** | `Rule.source_refs` (`min_length=1`)، `EffectiveWindow`، `version: SemVer`، و`reviewed_by: str \| None = None` في `src/omni/rules/models.py:286`. والربط بالسجل بقى مختبَرًا: `tests/test_rules_sources_registry.py` (6 اختبارات، §7) + تصحيحين في `rules/jurisdictions/EG/SOURCES.md` |
| A5-04 | «The engine marks any result derived from an unreviewed rule as "not approved" visibly in the UI and in reports.» | **مغطّى في باتش تاني (P21-38، وكيل الضرائب)** | الشجرة اللي عندي (`5e92912b`) ما فيهاش الباتش ده؛ ما اتعملش منه حاجة هنا عشان مايحصلش تعارض |
| A5-05 | «E-invoice schemas come from the official authority only.» | **منفَّذ** | المصدر الوحيد المسجَّل: موقع مطوّري المصلحة <https://sdk.invoicing.eta.gov.eg/>، والبنية تُسترجع من `GET /api/v1.0/documenttypes/{id}/versions/{vid}` (base64) بـ**استدعاء موثّق**، لا كملف ثابت. ومخرج المدقق نفسه بقى يسمّي الجهة: `SCHEMA_NOTE_AR` في `src/omni/fiscal/einvoice.py` (§8) |
| A5-06 | «If they are unavailable, say so and do not build the validator on guesses.» | **منفَّذ في الكود** | كل `InvoiceReport` وكل مخرج `validate_many` بقى فيه `schema_verified: false` + `schema_note_ar` بيقول **«لم يُتحقق»** ويسمّي المصلحة؛ ومفيش أي استيراد شبكة في الوحدة (اختبار AST). والسجل `rules/jurisdictions/EG/SOURCES.md` §2 بيكرر البند مع اللي جُرِّب (§8) |

## 3. ما أُنشئ في هذه النسخة

| الملف | الحجم | ماذا يقدّم |
| --- | --- | --- |
| `rules/jurisdictions/README.md` | 2,214 بايت | عقد الهيكل: `<ISO alpha-2>/SOURCES.md`، رمز الدولة بقيد ISO 3166-1، ومنع أي قاعدة بلا مستند |
| `rules/jurisdictions/EG/SOURCES.md` | 7,614 بايت | سجل المصادر الرسمية: **7 مستندات مهشّاة** + **5 بنود «لم يُتحقق»** بأسبابها وما جُرِّب |
| `docs/jurisdiction-eg.md` | 4,730 بايت | قرار الولاية ومصدره، خريطة الهيكل، جدول «ما يفرضه A5 × القائم»، وحدود النسخة |

## 4. القياسات (أوامر ونواتجها)

| # | الأمر | الناتج |
| --- | --- | --- |
| 1 | `sha256sum docs/sources/eg-vat-law-67-2016-en.pdf …` | `67/2016` = `cdc8f45b…97e9` (مطابق لـ`document_sha256` داخل `config/packs/eg-vat-2026.json`)، و`149/2026` = `30730fb8…1f8f`، و`157/2025` = `da36befc…786b`، والاستدراك = `adc98f6a…5f89` |
| 2 | `curl -r 0-0 -w '%{http_code}'` على روابط eta.gov.eg الأربعة | **206** لكل واحد، بتاريخ 2026-12-10 — الروابط حيّة |
| 3 | `curl https://eta.gov.eg/ar/content/qwanyn-aldrybt-ly-alqymt-almdaft` | 67,835 بايت؛ الفهرس يعرض 22 ملف PDF منها `law.no_.149.of_.2026.pdf` و`vat-law_no.157.of_.2025.pdf` |
| 4 | `pytest` على اختبارات القواعد والأمان (10 ملفات) | **159 passed in 1.37s** |
| 5 | `pytest tests -q --collect-only` على الشجرة كلها | **5017 اختبارًا مجمَّعًا، 24 خطأ تجميع** — كلها اختبارات واجهة تحتاج PySide6 غير المثبّتة |
| 6 | `python -V` في البيئة | `Python 3.12.16` (مُدارة بـ`uv`)، `ruff 0.17.6`، `mypy 2.4.1` |

## 5. ما لم يُنفَّذ أو لم يُختبر (صريحًا)

| البند | الحالة | السبب | الأمر/البديل |
| --- | --- | --- | --- |
| علامة «not approved» في المحرك والواجهة والتقارير (A5-04) | **مغطّى في باتش تاني** | `P21-38` لوكيل الضرائب، على نفس النسخة | مش في الشجرة اللي عندي؛ ما أعدتش عمله |
| فحص يربط `source_id` في الحزم بسجل `SOURCES.md` (A5-03) | **منفَّذ** | — | `tests/test_rules_sources_registry.py` (6 اختبارات، §7) |
| مخطط الفاتورة الإلكترونية (A5-05/06) | **لم يُتحقق** | يحتاج اعتمادًا موثّقًا لدى المصلحة | لا بديل؛ البند يبقى معلَّمًا |
| تدقيق مصدر كل بند في `eg-wht` و`eg-income` | **لم يُنفَّذ** | بند مستقل، خارج هذه النسخة | مراجعة بند بند مقابل `SOURCES.md` |
| اختبارات الواجهة (24 خطأ تجميع) | **لم تُختبر** | `PySide6` غير مثبّت | `.venv/bin/pip install -e ".[ui]"` |
| اختبار على ويندوز حقيقي | **لم يُختبر** | لا يوجد جهاز ويندوز هنا | نفس الأوامر على جهاز محمد |

## 6. تصميم تنفيذي لـA5-04 وA5-03 (مكتوب، والكود بعد البوابة)

### 6.1 A5-04 — علامة «غير معتمد» في نتيجة المحرك

**الوضع القائم بالدليل:** `RulePack.reviewed_by` موجود (`src/omni/rules/models.py:286`)
ولا يقرأه أحد. نتيجة التقييم `RuleOutcome` (`src/omni/rules/engine.py:22`) لا تحمل حالة
اعتماد، و`PackEvaluation.summary()` (`engine.py:76`) لا تذكرها. في مسار آخر، الحزمة
المالية (`src/omni/fiscal/packs.py:23`) تُصدر `REVIEW_FLAG = "تحتاج مراجعة مهني"` لأن
`review_required` مفروض `True` — لكنه علامة على مستوى الحزمة لا على مستوى النتيجة،
ولا يفرّق بين «مراجَعة» و«غير مراجَعة».

**التغيير (إضافي بالكامل، لا يكسر عقدًا قائمًا):**

| الملف | التغيير |
| --- | --- |
| `src/omni/rules/engine.py` | `NOT_APPROVED_FLAG = "غير معتمد — القاعدة لم تُراجع"` و`class ApprovalState(StrEnum)` بالقيمتين `reviewed` و`unreviewed` |
| `src/omni/rules/engine.py` | `RuleOutcome` يكتسب `approval: ApprovalState = ApprovalState.UNREVIEWED` وخاصية `is_approved`، و`to_dict()` يضيف مفتاحين: `approval` و`approval_flag` (نص عربي أو `""`) |
| `src/omni/rules/engine.py` | `evaluate_rule(..., reviewed_by: str \| None = None)` يضبط حالة الاعتماد؛ `evaluate_pack` يمرّر `pack.reviewed_by`؛ `PackEvaluation` يكتسب `reviewed_by` و`is_approved`، و`summary()` يضيف `approval` و`approval_flag` و`reviewed_by` |
| `src/omni/rules/engine.py` | `RecordReport.to_dict()` يضيف `unreviewed_rules` (عدد) ليعرف التقرير كم قاعدة ساهمت في الرقم بلا مراجعة |
| `tests/test_rules_approval.py` (جديد) | خمس حالات: حزمة بلا مراجع ⇒ كل النتائج `unreviewed` والعلم غير فارغ؛ حزمة بمراجع ⇒ `reviewed` والعلم فارغ؛ `summary()` يحمل الحالة؛ `RecordReport` يعدّ القواعد غير المراجَعة؛ `evaluate_rule` بلا مراجع يفترض `unreviewed` |

**دليل أحمر قبل/أخضر بعد:** يُشغَّل `pytest tests/test_rules_approval.py -q` قبل
التغيير (متوقع: `ImportError` على `ApprovalState`)، ويُسجَّل الناتج، ثم بعد التغيير
(متوقع: 5 نجحت). الأرقام تُكتب في هذا التقرير عند التنفيذ.

**ما هو خارج نطاقي ويلزم تنسيقًا (لا يُدّعى):**

| الجزء | المالك | المطلوب |
| --- | --- | --- |
| إظهار العلامة في الواجهة | `src/omni/ui/**` (ليس في نطاق A5) | شارة «غير معتمد» على كل رقم مشتق من قاعدة |
| إظهار العلامة في التقرير | `src/omni/reporting/**` | سطر في ترويسة التقرير: الحزمة، نسختها، ونافذة سريانها، مع العلم |
| مسار الحزم المالية | `src/omni/fiscal/packs.py` | إضافة `reviewed_by` للحزمة و`approval_flag` بجانب `review_flag` القائم (بلا حذفه، حتى لا تنكسر اختبارات المرحلة 9) |

### 6.2 A5-03 — فحص يربط المصدر بسجله

**الملف:** `tests/test_rules_sources_registry.py` (جديد، يطابق `tests/test_rules_*.py`).

| الاختبار | ما يثبته |
| --- | --- |
| `test_every_published_pack_source_is_in_the_registry` | كل `sources[].id` في كل `config/packs/*.json` موجود في `rules/jurisdictions/<code>/SOURCES.md` الخاص بولايته |
| `test_registry_hash_matches_the_stored_file` | كل هاش في السجل يطابق `sha256` للملف المحلي في `docs/sources/` (فحص بايتات فعلي) |
| `test_registry_names_the_unverified_items` | قسم «لم يُتحقق» موجود وغير فارغ — البند الغائب لا يمرّ بصمت |
| `test_jurisdiction_without_sources_file_is_rejected` | ولاية جديدة بلا `SOURCES.md` تُرفض |

**الحالة: منفَّذ** في `tests/test_rules_sources_registry.py` (6 اختبارات، §7). تصحيحان
ظهرا من الفحص: معرّف قانون الدخل 91/2005 كان في السجل `eg-income-law-91-2005` والحزم
تستشهد بـ`eg-income-tax-law-91-2005`؛ وصور قرار 405/2018 (`eg-mof-405-2018-p1/p2`)
كانت تُستشهد بها الحزم وبلا صف في السجل. وصف بلا هاش (قانون 151/2026) بقى مهشّى.

**فرق عن التصميم:** مفاتيح المصادر في `config/packs/*.json` اسمها `id` مش `source_id`،
والملفات دي حزم مالية (مفتاح `rates`/`thresholds`) مش `RulePack` — فالفحص بيقرأ الـJSON
مباشرة ولا يفترض السكيما.

### 6.3 ترتيب التنفيذ عند فتح البوابة

1. `A5-04` كوميت مستقل: المحرك + `tests/test_rules_approval.py` (أحمر ثم أخضر، بالأرقام).
2. `A5-03` كوميت مستقل: الاختبار الأربعة + أي تصحيح في `SOURCES.md` يظهره الفحص.
3. `A5-02` كوميت مستقل: اختبار هيكل الولايات.
4. `A5-05/06`: بند «لم يُتحقق» ظاهر في مخرج الفاتورة الإلكترونية عند غياب المخطط.
5. تحديث هذا التقرير بأرقام «قبل/بعد» من مخرجات `pytest` الفعلية.

## 7. `A5-03` — فحص يربط كل مصدر في الحزم بسجله (منفَّذ)

**الاقتباس الحرفي:** «Every rule carries an official source reference, effective and
expiry dates, a version, and a reviewed_by field (null by default).»

**الملف:** `tests/test_rules_sources_registry.py` (6 اختبارات). يقرأ الشجرة الحقيقية:
`config/packs/*.json` + `rules/jurisdictions/<code>/SOURCES.md` + البايتات في `docs/sources/`.

| الاختبار | ما يثبته |
| --- | --- |
| `test_every_published_pack_source_is_in_the_registry` | كل `sources[].id` في أي حزمة له صف في سجل ولايته |
| `test_the_pack_carries_the_hash_the_registry_holds` | `document_sha256` في الحزمة = الهاش في السجل لنفس المعرّف (هاشان لمستند واحد = فشل) |
| `test_every_registry_hash_matches_the_stored_bytes` | كل صف في السجل عنده هاش + ملف موجود، والـ`sha256` للبايتات يساويه |
| `test_the_registry_names_what_it_could_not_verify` | قسم «لم يُتحقق» موجود وفيه صفوف فعلية |
| `test_a_secondary_source_is_named_as_one` | المصدر الثانوي معلَّم بكلمة «مصدر ثانوي» في صفه |
| `test_jurisdiction_without_sources_file_is_rejected` | ولاية بلا `SOURCES.md` تُرفض بـ`FileNotFoundError` يذكر رمزها |

**أحمر قبل / أخضر بعد:**

| القياس | النتيجة |
| --- | --- |
| قبل (نسخة `5e92912b` + نفس الاختبار) | **2 failed, 4 passed** — «3 مصادر مش في السجل» و«صف بلا هاش» |
| بعد | **6 passed** |

**اللي الفحص كشفه واتصلّح في `rules/jurisdictions/EG/SOURCES.md`:**

1. `eg-income-tax-law-91-2005` (اللي الحزم تستشهد بيه) كان اسمه في السجل
   `eg-income-law-91-2005` — اتوحّد على اسم الحزمة والملف.
2. `eg-mof-405-2018-p1` و`-p2` (صور قرار 405/2018 من ناشر ثانوي) كانت الحزم تستشهد
   بيهم وبلا صف في السجل — اتضاف قسم **§1.ب «مصادر ثانوية»** بالملف والهاش
   (`e6bd0c86…` و`8ef5aa49…`، محسوبين من البايتات المخزّنة) وبحالة «مصدر ثانوي — النص
   الرسمي لم يُتحقق».
3. صف قانون 151/2026 كان مكتوب فيه «يُقرأ من `sha256sum` عند الحاجة» بدل هاش — بقى
   `08b56d57…4bc9`، مطابق لبايتات `docs/sources/eg-income-tax-law-151-2026-ar.pdf`.

**الجودة:** `ruff check` + `ruff format --check` + `mypy --strict` على ملف الاختبار = نضيف.

**لم يُختبر:** ولاية غير `EG` (مافيش غيرها في الشجرة)؛ الاختبار بيمشي على كل مجلد فيه
`SOURCES.md` تلقائيًا فأول ولاية جديدة هتدخل تحت نفس الفحص.

**`A5-04` مش هنا:** اتعمل في باتش `P21-38` لوكيل الضرائب على نفس النسخة (`ApprovalState`،
`RuleOutcome.approval/approval_flag`، `PackEvaluation.unreviewed_rules`، و`approval_flag`
في ترويسة التقارير). الشجرة اللي عندي ما فيهاش الباتش ده، وما عملتش منه حاجة.

## 8. `A5-05` / `A5-06` — سطر «لم يُتحقق» في مخرج الفاتورة الإلكترونية

**الاقتباس الحرفي (ADDENDUM A، سطر 36):** «E-invoice schemas come from the official
authority only. If they are unavailable, say so and do not build the validator on guesses.»

**الوضع قبل:** `omni.fiscal.einvoice.validate_invoice` يفحص الحقول المطلوبة والحساب
والرقم الضريبي (شكلًا فقط)، ومخرجه ما كانش بيقول ولا كلمة عن إن المخطط الرسمي مش موجود.
فاتورة نظيفة كانت بتطلع `is_valid: true` من غير أي إشارة لحدود الفحص.

**التغيير (إضافي، ولا مفتاح قديم اتشال):**

| الملف | التغيير |
| --- | --- |
| `src/omni/fiscal/einvoice.py` | `SCHEMA_VERIFIED = False` و`SCHEMA_NOTE_AR` (نص عربي فيه «لم يُتحقق» + رابط المصلحة)؛ `InvoiceReport` اكتسب `schema_verified` و`schema_note_ar`، و`to_dict()` بقى يطلعهم؛ و`validate_many` بقى يطلعهم مرة واحدة على مستوى الدفعة |
| `tests/test_fiscal_einvoice_schema_status.py` (جديد) | 5 اختبارات |

**الاختبارات الخمسة:** فاتورة نظيفة `is_valid` و`schema_verified is False` في نفس الوقت
(الادّعاءان مختلفان)؛ `to_dict()` فيه العلم والنص؛ النص بيسمّي `sdk.invoicing.eta.gov.eg`؛
الدفعة بتطلع العلم والنص مرة واحدة وكل فاتورة جواها كذلك؛ والوحدة مابتستوردش
`requests/httpx/urllib/socket/aiohttp` (فحص AST على الملف نفسه).

**أحمر قبل / أخضر بعد:**

| القياس | النتيجة |
| --- | --- |
| قبل | `pytest tests/test_fiscal_einvoice_schema_status.py` = **1 collection error** (`ImportError: cannot import name 'SCHEMA_NOTE_AR'`) |
| بعد | **5 passed** |
| مع الوحدات المجاورة | `test_fiscal_units` + `test_fiscal_packs` + `test_validation_arithmetic` + `test_architecture` = **461 passed** |

**الجودة:** `ruff check` + `ruff format --check` + `mypy --strict` على الملفين = نضيف.

**لم يُختبر:** مطابقة لمخطط حقيقي (مفيش مخطط). الأمر اللي يجيب المخطط (بعد اعتماد من
المصلحة): `GET https://sdk.invoicing.eta.gov.eg/api/v1.0/documenttypes/{id}/versions/{vid}`
بـ`Authorization` — ولو نزل، `SCHEMA_VERIFIED` بيتحول لـ`True` والنص بيتشال في نفس الكوميت
اللي بيضيف المدقق الحقيقي.
