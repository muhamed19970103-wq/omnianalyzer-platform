# benchmarks

المولّد والمشغّل اللي كل رقم في `PERF-REPORT.md` و`docs/phase15-profile.md` طلع منهم.

```
python -m benchmarks.dataset --out /tmp/omni-perf        # 10M صف ميزان مراجعة + 2M حركة مخزون
python -m benchmarks.run --dataset /tmp/omni-perf --op list
python -m benchmarks.run --dataset /tmp/omni-perf --op all --source store --json-out benchmarks/results/x.json
```

- `dataset.py` — توليد حتمي (كل صف دالة في رقمه)، CSV بأنواع حقيقية ثم Parquet بأنواع معلنة.
- `ops.py` — العمليات، كلها بتنادي وحدات التطبيق نفسها (`imports.service`، `ui.grid`،
  `viz.aggregate`، `reporting.xlsx`، `storage.columnar`).
- `run.py` — كل عملية في عملية منفصلة، عدّاد RSS كل 50ms، سقف 1,600 MB، سجل JSON
  فيه الجهاز والتاريخ والتكرارات. عملية ما اكتملتش بتتسجل `killed` أو `unavailable`
  بالسبب، مش بتتخطى.
- `results/` — المخرجات الخام لكل تشغيل (قبل/بعد، 3M و10M).
