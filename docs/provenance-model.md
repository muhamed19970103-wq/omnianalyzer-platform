# نموذج المصدر والتتبّع — Provenance & Lineage Model

## 1. الفكرة في سطر واحد

كل قيمة في النظام تحمل معها: **الملف** (بهاش)، **الموقع** داخله، **الطريقة** التي استُخرجت بها،
**درجة الثقة** ومصدرها، و**سلسلة التحويلات** التي أوصلتها إلى ما تراه الآن.

## 2. الهياكل (Data structures)

```mermaid
classDiagram
  class Provenance {
    +str schema_version
    +str value_id
    +SourceRef[] sources
    +Location location
    +MethodRecord method
    +Confidence confidence
    +str lineage_node_id
    +str[] transformation_ids
    +Actor actor
    +datetime created_at
    +str content_hash()
    +dict one_click_trace()
  }
  class SourceRef {
    +str source_id
    +SourceKind kind
    +str uri
    +str sha256
    +int size_bytes
    +IntegrityStatus integrity
    +datetime captured_at
  }
  class Location {
    <<union>>
    CellLocation
    RangeLocation
    PageLocation
    TextSpanLocation
    ByteRangeLocation
    RowLocation
    DatabaseRowLocation
    JsonPointerLocation
    LineLocation
    WholeSourceLocation
  }
  class MethodRecord {
    +Method name
    +str tool
    +str tool_version
    +dict parameters
    +bool deterministic
  }
  class Confidence {
    +float score
    +ConfidenceBasis basis
    +dict signals
    +bool review_required
  }
  Provenance --> SourceRef
  Provenance --> Location
  Provenance --> MethodRecord
  Provenance --> Confidence
```

`Location` نوع مُتمايز (discriminated union) بمفتاح `kind`، فالعنوان الدقيق لخلية إكسل ليس
نصًا يُفسَّر لاحقًا، بل بنية: `{"kind":"cell","sheet":"Sheet1","row":12,"column":3,"a1":"C12","sheet_index":0}`.

## 3. القيود المفروضة في الكود (Invariants)

| # | القيد | يُفرض في | الاختبار |
|---|---|---|---|
| P1 | قيمة بلا مصدر مرفوضة | `sources: min_length=1` | `test_provenance_requires_a_source` |
| P2 | كل مصدر له SHA-256 صالح وطول بالبايت | `Sha256Hex` + `size_bytes>=0` | `test_provenance_rejects_bad_hash` |
| P3 | `integrity=verified` بلا وقت تحقق مرفوض | `_integrity_needs_proof` | `test_integrity_verified_requires_timestamp` |
| P4 | الثقة تحت 0.90 تُجبر `review_required` | `_low_score_needs_review` | `test_confidence_below_threshold_forces_review` |
| P5 | `basis=exact` تتطلب ثقة ≥ 0.99 | `_exact_is_certain` | `test_confidence_exact_must_be_certain` |
| P6 | قيمة محسوبة بلا تحويلات مرفوضة | `_derived_needs_transformations` | `test_computed_value_needs_transformations` |
| P7 | `join` بمصدر واحد مرفوض | `_join_needs_two_sources` | `test_join_needs_two_sources` |
| P8 | مخرجات OCR/نموذج لا تدّعي `exact` | `_model_methods_carry_scores` | `test_ocr_cannot_claim_exact_basis` |
| P9 | OCR يجب أن يشير لصفحة أو مقطع نص | `_location_matches_method` | `test_ocr_must_point_at_page_or_text_span` |
| P10 | معرّفات المصادر فريدة داخل السجل | `_unique_sources` | `test_provenance_rejects_duplicate_source_ids` |

## 4. حساب الثقة (Confidence algorithm)

```
score = clamp(min(signals.values()), floor=0.0, 1.0)   ثم تقريب إلى 4 منازل عشرية
review_required = score < 0.90
```

لماذا **أقل إشارة** وليس المتوسط: المتوسط يخفي إشارة واحدة سيئة، والإشارة السيئة هي بالضبط ما
يجب أن يصل إلى المستخدم كتحذير. مثال: `{"ocr_score": 0.97, "checksum": 0.61}` → النتيجة 0.61
مع إجبار المراجعة، رغم أن المتوسط 0.79.

## 5. الهاش (Content addressing)

- التمثيل القياسي: JSON بمفاتيح مرتبة، UTF-8، بلا مسافات (`omni.core.canonical_json`).
- `Decimal` يُرمَّز كـ `{"$decimal":"1.10"}` — لا يلتبس بالنص `"1.10"`، و`1.10 ≠ 1.1` (فرق حقيقي في المقياس).
- `float` يُرمَّز كـ `{"$float":"0x1.999999999999ap-4"}` بـ `float.hex()` (دقيق وعكوس).
- `datetime` بلا منطقة زمنية **مرفوض** — وقت بلا منطقة ليس قابلًا لإعادة الإنتاج.
- `set` تُرتَّب قبل الترميز لأن ترتيب تكرارها غير ثابت بين العمليات.
- `content_hash = sha256(canonical_json(record))` — سجل المصدر غير قابل للتعديل بصمت.

## 6. التتبّع بنقرة واحدة (One-click trace)

```mermaid
sequenceDiagram
  autonumber
  actor U as User (auditor)
  participant R as Report cell
  participant P as Provenance store
  participant L as Lineage graph
  participant D as Dataset version
  participant S as Source file
  U->>R: click "1,240.00"
  R->>P: provenance(value_id)
  P-->>R: source sha256, cell C12, method, confidence
  R->>L: ancestors(lineage_node_id)
  L-->>R: 5 operations (filter, join, group, round, rule)
  R->>D: dataset hash at each step
  D-->>R: row counts, schema, column lineage
  R->>S: re-hash file
  S-->>R: sha256 unchanged
  R-->>U: full chain + confidence + review flag
```

`Provenance.one_click_trace()` يُرجع الحمولة التي تعرضها الواجهة، وهي ثلاثة أسئلة بالترتيب:
من أين جاء؟ كيف صُنع؟ كم أثق فيه؟

## 7. الـLineage

```mermaid
flowchart LR
  SRC["node: source<br/>sha256"] --> OP1["node: operation<br/>load"]
  OP1 --> DS1["node: dataset<br/>hash"]
  DS1 --> OP2["node: operation<br/>filter"]
  OP2 --> DS2["node: dataset<br/>hash"]
  DS2 --> VAL["node: value<br/>cell"]
  VAL --> CH["node: chart"]
  CH --> REP["node: report"]
```

- العُقد أنواعها محددة: `source, dataset, operation, value, rule, chart, report, export`.
- الحواف أنواعها: `input, output, derived_from, governed_by`.
- `LineageRecord` مغلق ومتّسق: كل حافة تشير إلى عقدة موجودة، لا حلقة ذاتية، لا حافة مكرّرة.
- عقدة `source` بلا `content_hash` مرفوضة — مصدر بلا هاش ليس مصدرًا.

## 8. ما لم يُنفَّذ بعد (صريح)

| العنصر | الحالة | المرحلة |
|---|---|---|
| تخزين السجلات والاستعلام عنها (ancestors/descendants) | نُفِّذ في المرحلة 1 | 1 |
| ضغط/تجميع السجلات القديمة (compaction) | لم يُنفَّذ | 2 |
| التحقق الدوري من عدم تغيّر المصادر (re-verify job) | لم يُنفَّذ | 2 |
| عرض الرسم البياني في الواجهة | لم يُنفَّذ | 13 |
