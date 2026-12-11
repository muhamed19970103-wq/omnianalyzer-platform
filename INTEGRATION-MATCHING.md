# INTEGRATION — P1-20 مطابقة نفس الكيان بين مصادر مختلفة (محرك `analysis/cross_source`)

**الكوميت الأساس:** `022c128` · **تاريخ:** ١٠ ديسمبر ٢٠٢٦ · **النطاق:** `src/omni/analysis/cross_source/` + اختبارين جديدين.

الموديول كان موجودًا في الشجرة أصلًا، فالشغل ده **تصحيح داخل المحرك**، مش طبقة فوقه: أي مسار بينادي `MatchEngine` بياخد الإجابة الصح من غير أي تعديل.

## إيه اللي اتغيّر

| الملف | التغيير |
| --- | --- |
| `keys.py` | مطبّعة أقوى: همزات/تاء مربوطة/تشكيل/أرقام عربية-هندية (زي ما هي، من `omni.values.text`) + **ضم الاختصار المنقوط** (`S.A.E.` = `SAE`)، **إسقاط اللاتيني المُلحَّق** (`Café` = `Cafe`)، **ضم حرف الاسم العربي** (`عبد الله` = `عبدالله`، `بن` = `ابن`)، وقائمة أشكال قانونية أوسع (`ش.م.م`، `ذ.م.م`، `S.A.E.`، `al`/`el`) |
| `rules.py` | مقارنة الرقم **كمجموعة قيم** مش أول قيمة: أي قيمة مشتركة = تطابق، والاختلاف بس لما مفيش أي تقاطع |
| `engine.py` | تناقض بين رقمين صلبين (سجل تجاري متطابق ورقم ضريبي مختلف) = `conflict` مش دمج · التجميع بقى عبر `entities.build_entities` · `Reconciliation.refusals` جديد |
| `entities.py` (جديد) | بناء الكيانات مع **قيد صلب**: كيان واحد = قيمة واحدة لكل نوع رقم صلب. أي دمج يكسر القيد بيترفض ويتسجل بسبب مقروء (عربي وإنجليزي) |
| `log.py` | `DecisionLog` بقى فيه `refused_merges` — الدمج المرفوض جزء من السجل، مش سطر في لوج ملفات |
| `__init__.py` | تصدير `RefusedMerge` و`build_entities` |
| `tests/test_cross_source_entity_conflicts.py` (جديد) | ١٥ اختبار على مستوى المجموعة (فيها اختبار الارتداد للعيوب ١ و٢) |
| `tests/test_cross_source_entity_keys.py` (جديد) | ١٤ اختبار على المفاتيح (فيها اختبار الارتداد للعيوب ٣ و٤) |

**ملفات مشتركة بره `analysis/`:** صفر. مفيش لمس للواجهة (`ui/`)، ولا `packaging/omnianalyzer.spec`، ولا `pyproject.toml`.

## إزاي البناء بيوصّل الموديول

نقطة الدخول زي ما هي، مفيش استيراد جديد مطلوب من أي مسار:

```python
from omni.analysis.cross_source import MatchEngine, EntityRecord, from_excel_row
from omni.analysis.cross_source import from_pdf_text, from_database_row

engine = MatchEngine()                       # أو MatchPolicy(...) بمقاييسك
sheet, _ = from_excel_row(row, sheet="العملاء", row_number=14, uri="clients.xlsx")
printed, _ = from_pdf_text(text, uri="invoices.pdf", page="3")
stored, _ = from_database_row(row, uri="db://erp", table="customers", key="88")

reconciliation = engine.reconcile([sheet, printed, stored])
reconciliation.clusters      # ((record_id, ...), ...) — كل كيان
reconciliation.refusals      # (RefusedMerge, ...) — الدمج المرفوض وسببه
reconciliation.entities      # عدد الكيانات
reconciliation.results       # كل قرار زوج: القرار + القاعدة + الثقة + الأدلة
```

الشكل اللي بيرجعه كل جزء:

- `MatchResult` (لكل زوج): `left_id`, `right_id`, `decision` (`confirmed` / `probable` / `conflict` / `none`), `confidence`, `field_score`, `rule`, `rule_label_ar`, `ambiguous`, `evidence[]`, `notes[]`.
- `RefusedMerge` (جديد): `left_id`, `right_id`, `kind`, `left_values`, `right_values`, `reason` (إنجليزي)، `reason_ar` (للمراجعة)، و`to_dict()`.
- `DecisionLog.from_reconciliation(reconciliation).to_json()`: JSON قانوني فيه كل قرار + `refused_merges` + بصمة السياسة (`policy_fingerprint`).

**للشاشة (`ui/shell/cross_source_screen.py`):** مفيش تغيير مطلوب — بقت بتاخد كيانات صحيحة و`reconciliation.refusals` متاحة لو حبيت تعرض «دمج مرفوض» كسطر مراجعة. `reconciliation.clusters` و`entities` و`review_queue()` بنفس التوقيع.

**للـCLI/التقارير:** لو عايز تظهر المرفوض في تقرير، `Reconciliation.to_dict()` بقى فيه `refused_merges` و`refused_merge_count`، و`DecisionLog.to_dict()` زيهم.

## الأرقام قبل/بعد (مقاسة على نفس الجهاز، نفس البيانات)

| العيب | قبل | بعد |
| --- | --- | --- |
| A(ضريبي 111) + B(بدون) + C(ضريبي 222) | **كيان واحد** فيه 111 و222 | **كيانين** `('A','B')` و`('C',)` + دمج مرفوض متسجل |
| سجل فيه [111, 222] وسجل فيه [222] | `conflict` | `confirmed` على `identifier.tax_id.equal` |
| `Al Noor S.A.E.` ضد `AL NOOR SAE` | 0.667 | 1.0 |
| `شركة النور شمم` ضد `شركة النور` | 0.5 | 1.0 |
| `Café Central` ضد `Cafe Central` | 0.333 | 1.0 |
| `عبد الله للتجارة` ضد `عبدالله للتجارة` | 0.25 | 1.0 |
| اختبارات المفاتيح الجديدة | 8 فشل / 6 نجاح | 14 نجاح |
| اختبارات المجموعة الجديدة | الموديول مش موجود (collection error) | 15 نجاح |

## اللي لسه مش متغطي

1. **التعريف على مستوى الكيان مش متاح للشاشة كـAPI عالي المستوى**: `clusters` أسماء سجلات بس؛ اللي عايز اسم/مصدر كل عضو يبنيها من `reconciliation.results` أو يضيف `Entity` dataclass.
2. **القيود على الأرقام الناعمة** (رقم حساب، كود عميل) بتأثر على الدرجة بس، مش على القيد الصلب — ده مقصود.
3. **مفيش مطابقة تزايدية** (سجل جديد ضد كيانات موجودة)؛ `reconcile` بياخد المجموعة كلها.
4. **`probable` مش بيدمج** إلا لو `MatchPolicy(merge_probable=True)`، وحتى ساعتها القيد الصلب بيمنع الدمج المتناقض.
5. **الأداء**: التجميع O(الأزواج المرشّحة) + تحقق خطي على كل كيان؛ مقاس على 20 ألف سجل في 0.23 ثانية قبل التغيير، ومفيش انحدار متوقع (التحقق بيشتغل على أعضاء الكيان بس).

## دفعة ٢ — `Entity` عالي المستوى وخيار الدمج المرجّح

`Reconciliation` بقى فيه `entity_details: tuple[Entity, ...]` و`entity_detail(record_id) -> Entity | None`. الشكل اللي التقرير بياخده:

```python
for entity in reconciliation.entity_details:
    entity.entity_id        # "ent-<12 hex>" مشتق من بصمة أعضاء الكيان — ثابت مهما كان ترتيب القراءة
    entity.names            # كل تهجئة استخدمها أي مصدر، زي ما هي
    entity.members          # (EntityMember: record_id, name, source_kind, uri, location, sha256)
    entity.hard_identifiers # (kind, (القيم زي ما اتطبعت, ...)) — "111-111-111" و"111111111" مع بعض
    entity.bindings         # (EntityBinding: left_id, right_id, decision, rule, confidence)
    entity.confidence       # أضعف حلقة في الكيان (1.0 لو مفيش دمج)
    entity.needs_review     # True لو فيه دمج مرجّح أو دمج مرفوض لامس الكيان
    entity.to_dict()        # JSON جاهز للتقرير
```

**الدمج المرجّح (`MatchPolicy(merge_probable=True)`)**: افتراضيًا مقفول. لما يتفتح، الزوج المرجّح بيتدمج **وبيفضل مكتوب إنه مرجّح**: `binding.decision == "probable"` و`binding.confidence` أقل من `confirm_threshold`، و`entity.needs_review` بيطلع `True`، و`DecisionLog` بيسجل القرار بدرجته زي أي قرار تاني. مفيش دمج بيتخبى ورا كلمة «تم».

## Reading a real client file without a mapping typed by hand

The reader used to know one spelling per column. A workbook that wrote `Company`
instead of `company`, a header with an extra word (`الرقم الضريبي للعميل`), or a
scanned page that lost its labels all came back with the column unread, and the user
had to pass `field_map` by hand or rename a column before the screen would match
anything. Three changes remove that step.

**Headers are folded before they are compared.** `_folded` now casefolds, so `Company`,
`COMPANY` and `company` are one header.

**A header nobody spelled as expected is read by resemblance.** When no alias matches
exactly, `_field_by_resemblance` compares the words of the header with the words of
every known label for that field and takes the field whose coverage of the header is
highest. It needs at least `_MIN_ALIAS_COVERAGE` (0.6) of the header's words to be
accounted for, and it refuses a winner that leads the runner-up by less than
`_RESEMBLANCE_MARGIN` (0.05): a header that fits two fields is left unread rather than
guessed. Every column read this way is named in `ExtractionReport.inferred` and in
`warnings`, so the screen can show it and the decision log records it.

**An identifier with no label is read by its shape.** `from_pdf_text` runs
`_infer_from_text` after the labelled pass. It only looks for a field no label filled,
it only accepts a value when exactly one candidate of that shape exists on the page,
and it skips lines that print money (a nine-digit amount and a nine-digit tax number
are the same shape). Lines longer than 500 characters are skipped, and the patterns
are bounded so a hostile page cannot make them backtrack. Each value is reported with
the line number it came from.

What this does not do: it does not invent a field from nothing. A page with two
different nine-digit numbers has no tax number as far as this layer is concerned, and
the record stays without one. The rest of the pipeline is unchanged: the entity
invariant, the refusal log and the decision rules all work on the record this layer
produces, and the tests in `tests/test_cross_source_entity_recognition.py` cover the
reading and its refusals.

### Telling the user, in Arabic, that a field was inferred

A warning the screen cannot read is a warning the user never gets. The warnings this
layer raises start with a code, and keep their English sentence behind a ` | `
separator so a reader that does not know the code still has something to show:

- `inferred_column:<العمود>=<الحقل> | column '…' was read as … by its resemblance …`
- `inferred_shape:<الحقل>=<القيمة>@<السطر> | … was read by its shape on line N …`
- `lines_unread:<عدد> | N line(s) named no known field and were not read`
- `duplicate_field:<الحقل>=<الأول>,<التابع> | two columns claim …; the first was used`

`adapters.py` owns the codes; the screen owns the Arabic. A screen that knows the
code splits on ` | ` and translates the payload; one that does not falls through to
the sentence. Nothing in `ui/` was changed here, and the extraction report's
`inferred` tuple names the same columns for anything that reads it directly.

### A dash between two halves of a name

A register that writes `Al-Noor Trading` and a spreadsheet that writes `Al Noor
Trading` are one customer, and the two scored 0.333 against each other: the hyphen
glued the article to the word, so `alnoor` never met `noor` after the article was
dropped from the spaced spelling. `_fold_words` now reads a dash (and the underscore)
as the space a person reads it as, before the article is stripped. Measured on the
engine: `El-Nasr Automotive` against `Automotive El Nasr` went from `none` (0.696,
`name.sequence`) to `probable` (1.000, `name.token_set`), and `شركة-النور للتجارة`
against `شركة النور للتجارة` from `none` (0.719) to `probable` (1.000). Identifiers are
untouched: a dash inside a tax number is still a separator and the digits are what is
compared.
