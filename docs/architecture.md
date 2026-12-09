# المعمارية — Architecture

> المرحلة 0. هذا المستند هو العقد المعماري الذي تُقاس عليه المراحل من 1 إلى 15.

## 1. القيود التي شكّلت التصميم

| القيد | الأثر المعماري |
|---|---|
| Windows-first، يعمل offline بالكامل | لا اعتماد على خدمة سحابية في أي مسار أساسي؛ كل شيء محلي، والملفات على القرص المحلي |
| ملفات معادية (تالفة، ضخمة، مموّهة) | كل parser يعمل داخل عملية معزولة؛ ملف واحد لا يوقف التطبيق |
| تتبّع كل رقم إلى مصدره | provenance و lineage ليسا ميزة تُضاف لاحقًا، بل طبقة (Layer 2) يبني عليها كل شيء |
| حساب مالي دقيق | `Decimal` وليس `float`، وقواعد تقريب صريحة لكل ولاية قضائية |
| قواعد ضريبية/محاسبية بلا اختراع | القواعد بيانات مؤرخة بمصدر موثّق، والسكيما تمنع قاعدة بلا مصدر |
| قوائم بيانات ضخمة | Arrow/Polars/DuckDB، معالجة out-of-core، ميزانيات ذاكرة صريحة |
| واجهة عربية RTL | الاتجاه والخطوط جزء من مواصفة الرسم لا من طبقة العرض |

## 2. نموذج الطبقات

الاعتماد مسموح في اتجاه واحد فقط: من الأعلى إلى الأدنى. أي import يعكس الاتجاه يفشل في
`tests/test_architecture.py`، لا في مراجعة بشرية.

```mermaid
flowchart LR
  L0["core"] --> L1["values"]
  L1 --> L2["provenance / lineage / oplog / audit"]
  L2 --> L3["dataset"]
  L3 --> L4["rules / viz"]
  L4 --> L5["cli / ui / api"]
  UI["ui (PySide6)"] -.->|forbidden| L3
  PACKS["domain packs"] --> L4
  PACKS --> L3
```

| الطبقة | الوحدات | المسؤولية | ما يُمنع عليها |
|---|---|---|---|
| 0 | `omni.core` | معرّفات، canonical JSON، استثناءات | لا تعرف شيئًا عن البيانات أو القواعد |
| 1 | `omni.values` | نموذج القيم المكتوبة (money, quantity, temporal, text) | لا تقرأ ملفات، ولا تعرف الواجهة |
| 2 | `omni.provenance`, `omni.lineage`, `omni.oplog`, `omni.audit` | الثقة: من أين جاء الرقم، وكيف أُعيد إنتاجه | لا تحسب تحليلات |
| 3 | `omni.dataset`, `omni.oplog` | جدول Arrow غير قابل للتعديل + عمليات، ومحرك تشغيلها وإعادة تشغيلها | لا تعرف القواعد الضريبية |
| 4 | `omni.rules`, `omni.viz` | عقود: قواعد بيانات، مواصفة رسم | لا تنفّذ I/O |
| 5 | `omni.cli`, (13) `ui`, (14) `api` | السطح | لا منطق حسابي |

**قاعدة الحدود:** أي منطق يُحتاج في أكثر من domain pack يهبط إلى الطبقة 3 أو أقل، ولا يُنسخ
داخل الحزم. هذا هو مبدأ «core generic + pluggable packs» في صورة قابلة للفحص.

## 3. خريطة الوحدات

```mermaid
flowchart TB
  subgraph L0["Layer 0 - primitives"]
    CORE["omni.core<br/>ids / canonical json / exceptions"]
  end
  subgraph L1["Layer 1 - typed values"]
    VALUES["omni.values<br/>money / quantity / temporal / text"]
  end
  subgraph L2["Layer 2 - trust"]
    PROV["omni.provenance"]
    LIN["omni.lineage"]
    OPL["omni.oplog"]
    AUD["omni.audit"]
  end
  subgraph L3["Layer 3 - data"]
    DS["omni.dataset<br/>immutable Arrow dataset"]
  end
  subgraph L4["Layer 4 - contracts"]
    RULES["omni.rules"]
    VIZ["omni.viz"]
  end
  subgraph L5["Layer 5 - surface"]
    CLI["omni.cli"]
  end
  CORE --> VALUES
  CORE --> PROV
  CORE --> LIN
  VALUES --> DS
  PROV --> DS
  LIN --> DS
  OPL --> DS
  DS --> RULES
  DS --> VIZ
  PROV --> AUD
  OPL --> AUD
  RULES --> CLI
  VIZ --> CLI
  DS --> CLI
  OPL --> CLI
```

## 4. مسار البيانات

```mermaid
flowchart LR
  SRC[("source file<br/>sha256")] --> CON["connectors<br/>format detection"]
  CON --> ING["ingestion<br/>parse, bounded memory"]
  ING --> PROV1["provenance record<br/>per cell / page / field"]
  ING --> NORM["normalization<br/>typed values"]
  NORM --> VAL["validation<br/>rules engine"]
  VAL --> ANA["analysis<br/>polars / duckdb"]
  ANA --> PACK["domain pack<br/>audit / tax / accounting"]
  PACK --> VIZ["chart spec"]
  PACK --> REP["report / working paper"]
  PROV1 --> LIN[("lineage graph")]
  NORM --> LIN
  VAL --> LIN
  ANA --> LIN
  VIZ --> LIN
  REP --> LIN
  LIN --> TRACE["one-click trace<br/>value -> source"]
```

كل سهم في هذا المخطط يُنتج أثرًا (artefact) قابلًا للهاش: ملف → جدول → جدول جديد → قيمة.
الـlineage هو سجل هذه الآثار، والـprovenance هو تفصيل قيمة واحدة داخلها.

## 5. العقود (Contracts)

كل عقد بين الطبقات مكتوب كـ **JSON Schema (draft 2020-12)** ومولَّد من نموذج Pydantic واحد:

| العقد | الملف | من يستهلكه |
|---|---|---|
| Provenance | `schemas/provenance.schema.json` | الواجهة، التقارير، التصدير |
| Source ref | `schemas/source-ref.schema.json` | كل مستورد |
| Lineage record | `schemas/lineage-record.schema.json` | مخزن الـlineage، التصدير |
| Rule pack | `schemas/rule-pack.schema.json` | محرك القواعد، مراجعة القواعد |
| Chart spec | `schemas/chart-spec.schema.json` | محرك الرسم، التصدير |

قاعدة: **لا يوجد عقد مكتوب مرتين**. النموذج Python هو المصدر، والسكيما تُولَّد وتُفحص في CI
(`python -m omni.schema_export --check`)، فأي تغيير في النموذج بلا تحديث السكيما يفشل البناء.

## 6. الأداء (Performance architecture)

| الحاجة | الأداة | السبب |
|---|---|---|
| تمثيل في الذاكرة | Apache Arrow | layout عمودي صفري النسخ، مشترك بين Polars/DuckDB/pyarrow |
| تحويل وتجميع | Polars (lazy) | تنفيذ متوازٍ، استعلام واحد لسلسلة العمليات |
| SQL وجداول أكبر من الذاكرة | DuckDB | out-of-core، spill إلى القرص، قراءة Parquet مباشرة |
| امتدادات المسارات الساخنة | Rust + PyO3 | parsers و fuzzy matching، بلا GIL عند الحاجة |
| رسم ملايين النقاط | server-side aggregation + LTTB + hexbin | لا تُرسل 10M نقطة إلى الواجهة أبدًا |

ميزانيات الأداء (تُقاس في المراحل اللاحقة، لا تُدّعى هنا):

- 10M صف CSV: تحميل + profiling في دقائق وبذاكرة محدودة.
- group/join/sort على 100M صف داخل ميزانية الذاكرة.
- 1000 صفحة PDF: أول صفحة < 2 ثانية.
- cross-filter على 10M صف: < 500 مللي ثانية.
- عمليات الواجهة على جدول مليون صف: بلا تجميد (virtualized grid + background jobs).

## 7. العزل (Isolation)

```mermaid
flowchart TB
  subgraph UI["UI process - PySide6"]
    QML["Qt widgets / RTL Arabic"]
    JOBS["job client<br/>cancel + progress"]
  end
  subgraph ENGINE["engine process - Python 3.12"]
    SCHED["scheduler<br/>thread pool: cpu-bound"]
    IOPOOL["io pool<br/>async readers"]
    MM["memory manager<br/>budget + spill"]
    CACHE[("content-addressed cache")]
  end
  subgraph WORKERS["isolated worker processes"]
    W1["spreadsheet parser"]
    W2["pdf / ocr parser"]
    W3["rust extension (PyO3)"]
  end
  QML --> JOBS
  JOBS <-->|"grpc / local socket<br/>cancellable"| SCHED
  SCHED --> MM
  IOPOOL --> MM
  MM --> CACHE
  SCHED -->|"spawn + timeout"| W1
  SCHED -->|"spawn + timeout"| W2
  SCHED --> W3
  W1 -.->|"crash: exit code, no UI impact"| SCHED
```

قاعدة صارمة: **لا يُشغَّل ماكرو ولا رابط خارجي من ملف مصدر، أبدًا**. الملف يُقرأ كبيانات، لا
ككود. هذا مذكور في `docs/security.md` كتهديد T-03.

## 8. شجرة الفولدرات

```
omnianalyzer/
├── pyproject.toml
├── README.md
├── Makefile
├── .pre-commit-config.yaml
├── .github/workflows/ci.yml
├── docs/
│   ├── 00-phase0-report.md
│   ├── architecture.md
│   ├── provenance-model.md
│   ├── rules-engine.md
│   ├── chart-spec.md
│   ├── threading-memory.md
│   ├── security.md
│   ├── coding-standards.md
│   ├── dependencies.md
│   ├── risk-register.md
│   ├── adr/
│   └── diagrams/
├── schemas/                 # JSON Schema مولّدة (draft 2020-12)
├── src/omni/
│   ├── core/                # ids, canonical json, exceptions
│   ├── values/              # money, quantity, temporal, text
│   ├── provenance/
│   ├── lineage/
│   ├── oplog/
│   ├── audit/
│   ├── dataset/
│   ├── rules/
│   ├── viz/
│   ├── cli/
│   └── schema_export.py
├── tests/
└── examples/
```

## 9. القرارات والتوازنات (Tradeoffs)

| القرار | البديل المرفوض | الثمن | لماذا دفعناه |
|---|---|---|---|
| طبقات صارمة بفحص آلي | حرية imports | بطء بسيط في التطوير | يمنع تسرّب منطق القواعد إلى الواجهة |
| Pydantic + JSON Schema مولّدة | dataclasses + سكيما يدوية | اعتمادية إضافية | عقد واحد، لا يختلف بين اللغات |
| canonical JSON مع رفض `float` | JSON عادي | يحتاج تحويلات صريحة | الهاش يجب أن يكون ثابتًا عبر الأجهزة |
| عملية معزولة لكل parser خطير | try/except | زمن بدء عملية | ملف واحد لا يُسقط التطبيق |
| Decimal في كل مكان مالي | float | أبطأ 5-10× | فرق قرش واحد = عيب |
| محرك قواعد بيانات لا كود | Python plugins للقواعد | أقل مرونة | التهرب من «قاعدة مخترعة» واجب |
