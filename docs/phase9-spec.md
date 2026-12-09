# مواصفة المرحلة 9: حزم المحاسبة والضرائب

## 1. نص المواصفة كما وصلت

PHASE 9 - ACCOUNTING AND TAX PACKS

Deliver: TB/GL analysis, bank reconciliation, account mapping, multi-currency, ratios, variance, consolidation helpers; VAT/GST reconciliation (ledgers vs returns vs invoices), withholding checks, tax recomputation, rule-driven expense classification, e-invoice validation, transfer-pricing data prep, risk scoring with transparent rules, audit-file readiness. All rules are versioned, dated, sourced data packs for specific jurisdictions (start with the jurisdiction I name), flagged as requiring professional review.

Tests: reconciliation tests with known answers, rule-pack tests, rounding-law tests, seeded-discrepancy detection.

## 2. الولاية وملاحظات محمد

الولاية: **مصر**. ضريبة القيمة المضافة، والخصم والإضافة، والفاتورة الإلكترونية.

1. كل قاعدة مؤرّخة ومصدرها محفوظ ومعلن، وكل حزمة معلّمة «تحتاج مراجعة مهني».
2. إعادة حساب الضريبة تفصل التقريب عن الفرق الحقيقي.
3. المطابقة الثلاثية (دفاتر × إقرارات × فواتير) برقم لكل عدم تطابق.
4. كشف حساب بنكي بشكل مصري، معلن أنه مولّد.
5. فحص الأدوات الموجودة قبل إعادة البناء.
6. كل بند برقم أو «لم يُختبر» بسببه وبديله.

## 3. قرار إعادة الاستخدام (فحص الأدوات قبل البناء)

فحصت `src/omni/rules` من المرحلة 6، وفيه ما يكفي ولا يُعاد بناؤه:

| الموجود | ما يقدمه للمرحلة 9 |
| --- | --- |
| `rules/models.py` → `RulePack` | حزمة مؤرّخة: `pack_id`، `version` (SemVer)، `jurisdiction`، `window` سريان، `rules`، `sources` |
| `rules/models.py` → `RuleSource` | مصدر بمُصدر واستشهاد (مادة/بند) و`document_sha256` وتاريخ استرجاع، والهاش إلزامي |
| `rules/engine.py` → `evaluate_rule` و`evaluate_pack` | تقييم يعيد `passed` أو `violated` أو `skipped` أو `error` مع السبب |
| `rules/conflicts.py` → `find_conflicts` و`active_on` | كشف تعارض حزمتين ساريتين، واختيار الحزم السارية في يوم |
| `rules/signing.py` | توقيع HMAC على الحزمة لكشف التعديل بعد المراجعة |
| `rules/checksums.py` → `egypt_trn_check` | فحص شكل الرقم الضريبي المصري للفاتورة الإلكترونية |

**القرار:** حزم المرحلة 9 تُبنى كـ`RulePack` من المرحلة 6 لا كنظام موازٍ، ومحرك التقييم هو نفسه، والفرق أن القواعد هنا قواعد ضريبية ومحاسبية مكتوبة في JSON بمصادرها.

## 4. خطة الوحدات

| # | الوحدة | الملف | الاختبار |
| --- | --- | --- | --- |
| 1 | حزمة قواعد مصر (ض.ق.م 14%، خصم وإضافة، حدود التسجيل) | `config/packs/eg-vat-2026.json` | تحميل الحزمة، سريانها، ومصادرها |
| 2 | تحليل ميزان المراجعة ودفتر الأستاذ | `src/omni/fiscal/ledger.py` | أرصدة مدينة ودائنة، مدين = دائن، وتجميع بالحساب |
| 3 | خريطة الحسابات | `src/omni/fiscal/mapping.py` | مطابقة أسماء بأوزان، وما لا يطابق يبقى «غير محدد» |
| 4 | كشف حساب بنكي مصري مولّد | `src/omni/fiscal/bank.py` | مطابقة بمعرّف وتاريخ ومبلغ، وفروق بتسوية |
| 5 | تعدد العملات | `src/omni/fiscal/fx.py` | تحويل بـ`Decimal` وجدول أسعار مؤرّخ |
| 6 | النسب والتحليل الرأسي والأفقي | `src/omni/fiscal/ratios.py` | نسب معروفة الإجابة، وفرق بسيط ومئوي |
| 7 | مطابقة ض.ق.م ثلاثية | `src/omni/fiscal/vat.py` | دفاتر × إقرار × فواتير برقم لكل عدم تطابق |
| 8 | إعادة حساب الضريبة | `src/omni/fiscal/recompute.py` | فصل التقريب عن الفرق الحقيقي بحد معلن |
| 9 | الخصم والإضافة | `src/omni/fiscal/withholding.py` | فحص نسبة الخصم وحدوده من الحزمة |
| 10 | تصنيف المصروفات بالقواعد | `src/omni/fiscal/classify.py` | قواعد مصنّفة، وما لا يطابق «غير محدد» |
| 11 | فحص الفاتورة الإلكترونية | `src/omni/fiscal/einvoice.py` | حقول إلزامية، رقم ضريبي بـ`egypt_trn_check`، ومجاميع |
| 12 | تسعير التحويل وتقييم المخاطر وجاهزية ملف التدقيق | `src/omni/fiscal/risk.py` | قواعد شفافة بوزن معلن، ودرجة لكل بند مع سببها |

## 5. ما يحتاج مصدرًا منزّلًا قبل الأرقام

1. **نسبة ض.ق.م المصرية الحالية وتاريخ سريانها.** لا أكتب نسبة من ذاكرتي؛ تُجلب من مصدر رسمي (مصلحة الضرائب المصرية أو نص القانون) وتُحفظ في `docs/sources/`.
2. **جدول نسب الخصم والإضافة** وأنواع المدفوعات الخاضعة.
3. **مواصفة الفاتورة الإلكترونية** (الحقول الإلزامية وصيغة التوقيع).
4. **حدود التسجيل في ض.ق.م.**

إن لم يوجد مصدر منزّل لِما فوق، تُكتب القاعدة بالقيمة المعلنة مع علامة «لم يُختبر مقابل المصدر الرسمي» وسببها وبديلها، ولا تُقدَّم كرقم نهائي.
