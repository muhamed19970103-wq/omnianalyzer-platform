# محرك القواعد — Rules Engine Schema

## 1. المبدأ

القواعد **بيانات**، لا كود. تُكتب في JSON/YAML، تُوقَّع بالتاريخ والمصدر، تُختبر قبل النشر،
وتُشغَّل بمحرك واحد. لا يوجد `eval` في أي مسار.

هذا القرار مقصود: المطلوب ألّا يستطيع أحد — ولا نحن — إدخال «قاعدة ضريبية» بلا مستند ومصدر
وتاريخ سريان.

## 2. البنية

```mermaid
classDiagram
  class RulePack {
    +str pack_id
    +str version  "semver"
    +Jurisdiction jurisdiction
    +EffectiveWindow window
    +RuleSource[] sources
    +Rule[] rules
    +str content_hash()
  }
  class Rule {
    +str rule_id
    +RuleSeverity severity
    +Jurisdiction jurisdiction
    +EffectiveWindow window
    +str[] source_refs
    +FieldSpec[] inputs
    +Expression expression
    +RuleTestCase[] tests
  }
  class RuleSource {
    +str source_id
    +str title
    +str publisher
    +str document_sha256
    +datetime retrieved_at
    +str citation
  }
  class Expression {
    +str op
    +Expression[] args
    +str ref
    +any const
  }
  RulePack --> Rule
  RulePack --> RuleSource
  Rule --> Expression
```

## 3. الضمانات المفروضة (والاختبارات التي تثبتها)

| # | الضمان | كيف يُفرض | الاختبار |
|---|---|---|---|
| R1 | قاعدة بلا مصدر مرفوضة | `source_refs: min_length=1` | `test_rule_without_source_is_rejected` |
| R2 | المصدر يجب أن يحمل هاش المستند وتاريخ الاسترجاع | حقول إلزامية | `test_source_requires_document_hash` |
| R3 | القاعدة لا تستشهد بمصدر غير موجود في الحزمة | `_rules_cite_pack_sources` | `test_rule_citing_unknown_source_is_rejected` |
| R4 | لا مشغّل خارج القائمة المغلقة | `_exactly_one_form` + `OPERATORS` | `test_unknown_operator_is_rejected` |
| R5 | القاعدة لا تقرأ حقلًا غير معلن، ولا تعلن حقلًا لا تقرأه | `_references_declared_inputs` | `test_expression_rejects_undeclared_input` |
| R6 | كل قاعدة تحمل اختبارًا واحدًا على الأقل يغطي كل مدخلاتها | `tests: min_length=1` + `_test_cases_cover_declared_inputs` | `test_rule_without_tests_is_rejected` |
| R7 | نافذة سريان القاعدة داخل نافذة الحزمة | `_rules_inside_pack_window` | `test_rule_outside_pack_window_is_rejected` |
| R8 | ولاية القاعدة = ولاية الحزمة | `_rules_share_pack_jurisdiction` | `test_rule_jurisdiction_must_match_pack` |
| R9 | معرّفات فريدة داخل الحزمة | `_unique_ids` | `test_duplicate_rule_ids_are_rejected` |
| R10 | عمق التعبير محدود (24) وعدد عقده محدود (512) | `_expression_bounded` | ضمن اختبارات السكيما |

## 4. لغة التعبير (Expression language)

```json
{
  "op": "and",
  "args": [
    {"op": "gt", "args": [{"ref": "invoice.total"}, {"const": "0"}]},
    {"op": "date_between",
     "args": [{"ref": "invoice.date"},
              {"const": "2026-01-01"},
              {"const": "2026-12-31"}]}
  ]
}
```

المشغّلات المسموحة (قائمة مغلقة، 27 مشغّلًا): `and, or, not, eq, ne, lt, le, gt, ge, add, sub,
mul, div, abs, neg, round, coalesce, in, between, is_null, len, lower, upper, startswith,
endswith, contains, date_between`.

قواعد إضافية:
- `const` لا يكون `null` أبدًا؛ التعبير عن «لا قيمة» يتم بـ `is_null`. هذا يجعل `dump → validate`
  مطابقًا تمامًا (round-trip) بلا حالة مخفية.
- التقييم يستخدم `Decimal` في الحساب المالي، ويرفض خلط العملات بلا جدول تحويل معلن.
- نتيجة التعبير دائمًا `bool` (القاعدة تنطبق أو لا تنطبق) — لا تُرجع قيمة.

## 5. دورة حياة الحزمة

```mermaid
flowchart LR
  DRAFT["draft<br/>author"] --> VALID["validated<br/>schema + tests"]
  VALID --> REVIEW["review<br/>qualified professional"]
  REVIEW --> SIGNED["signed<br/>reviewed_by + content_hash"]
  SIGNED --> ACTIVE["active<br/>effective_from"]
  ACTIVE --> SUPERSEDED["superseded<br/>by newer pack"]
  ACTIVE --> EXPIRED["expired<br/>effective_to"]
```

- `version` بترتيب semver؛ `supersedes` يشير إلى الحزمة السابقة.
- `reviewed_by` إلزامي قبل التفعيل في الإنتاج (لا يُفرض في السكيما لأن الاختبارات تحتاج حزمًا
  بلا مراجع، لكنه شرط في خط النشر — موثّق هنا بصراحة).
- التقرير النهائي يذكر دائمًا: معرّف الحزمة، نسختها، ونافذة سريانها.

## 6. سياسة «لا اختراع»

| الموقف | السلوك |
|---|---|
| تفصيل تنظيمي غير مؤكد | يُكتب صراحة «غير مؤكد» + طريقة التحقق + من يجب أن يراجع |
| قاعدة بلا مستند منشور | تُرفض في السكيما |
| تغيّر تشريعي | حزمة جديدة بنسخة جديدة ونافذة سريان جديدة؛ لا تعديل للحزمة القديمة |
| خلاف تفسيري | الحزمة تحمل التفسير، والتقرير يعرض المصدر والتاريخ والافتراض |

## 7. حالة التنفيذ بعد المرحلة 6

| العنصر | الحالة | الدليل |
|---|---|---|
| تقييم التعبيرات (evaluator) | **منفَّذ** | `src/omni/rules/evaluator.py`: 27 مشغّلًا مغلقًا، `Decimal` في الحساب، أخطاء `OMNI-RULES-010…019`، 21 اختبارًا في `tests/test_rules_engine.py` |
| محرك تشغيل الحزم | **منفَّذ** | `src/omni/rules/engine.py`: `passed` و`violated` و`skipped` و`error` لكل قاعدة، وترتيب `rule_id` ثابت |
| تنفيذ اختبارات الحزم آليًا (`run_pack_tests`) | **منفَّذ** | `src/omni/rules/testing.py`: 8 حالات في الحزمة المرجعية، 8 ناجحة |
| حلّ التعارض بين حزمتين ساريتين | **منفَّذ** | `src/omni/rules/conflicts.py`: `duplicate_rule_id` و`contradictory_constraints`، و3 حالات تعارض حقيقية في التشغيل المرجعي |
| توقيع حزمة محلي | **منفَّذ** | `src/omni/rules/signing.py`: HMAC-SHA256 على JSON قانوني، توقيع صحيح يُقبل ومعدَّل يُرفض |
| مستودع حزم مركزي + توقيع بمفتاح غير متماثل | **لم يُنفَّذ** | يحتاج خدمة تخزين ومفتاحًا غير متماثل؛ المرحلة 6 تسلّم التوقيع المحلي فقط |
