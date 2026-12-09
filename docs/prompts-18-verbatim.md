# البرومبتات الـ18 — النص بالحرف

هذا الملف هو مرجع الحقيقة الوحيد لبنود المشروع الـ171: البرومبتات التي وصلت من
محمد، منقولة كما هي. المستندات في `docs/` (مثل `phase10-spec.md`) هي مذكرات
تنفيذ مكتوبة بعد كل مرحلة، وليست هذه البرومبتات.

**النص تحت السطر `<!-- VERBATIM-BEGIN -->` منقول بالحرف ولا يُعدَّل.** لا تُصلح
فيه خطأً ولا تُعِد تنسيقه ولا تُترجمه ولا تُضف إليه. أي شرح أو تصحيح يُكتب في
ملف آخر ويُشار إليه من هنا. `tests/test_prompts_verbatim.py` يتحقق من بصمة النص،
فأي تعديل فيه يُحَمِّر الاختبار.

- المصدر: رسائل واتساب من محمد، 8 ديسمبر 2026، من 12:07 ص إلى 11:00:56 ص (توقيت القاهرة).
- عدد الرسائل: 18، بإجمالي 217 سطرًا.
- sha256 للنص المنقول: `48a11ec267f0630a413f5b22c468d9a4b55d578d5b273b9c7b21bd3cb9a3bbe6`
- الملف كما وصل: `omni-18-prompts-verbatim-6f7ad9c2.txt` (29543 بايت).

## خريطة الترقيم (مضافة هنا، وليست من النص)

كل برومبت يسمّي مرحلته بنفسه، فالمطابقة مقروءة من النص لا مُستنتجة:

| البرومبت | التوقيت | ماذا يكون |
| --- | --- | --- |
| 1 | 12:07:00 ص | ROLE وARCHITECTURE: البرومبت الأم، ليس مرحلة |
| 2 – 13 | 12:08:40 ص – 9:22:23 ص | PHASE 1 … PHASE 12 بالترتيب: البرومبت P(n+1) = Phase n |
| 16 | 10:59:21 ص | تحديث سياق (Phase 13 ومنع التعديل)، ليس مرحلة بذاته |
| 17 | 10:59:30 ص | PHASE 13B: التصميم ونظام التصميم وتجربة البيع |
| 14 | 10:05:50 ص | PHASE 14: الإضافات وCLI وAPI |
| 15 | 10:16:15 ص | PHASE 15: الأمان والأداء والجودة والتغليف |
| 18 | 11:00:56 ص | إضافة على Phase 14 وPhase 15، ليست مرحلة |

فالقاعدة «Phase N في الكود = البرومبت P(N+1)» صحيحة حتى Phase 12 فقط. بعدها:
Phase 13B = البرومبت 17، Phase 14 = البرومبت 14، Phase 15 = البرومبت 15.

**Phase 11 (التقارير) لها spec.** البرومبت 12 عنوانه `PHASE 11 - REPORTING AND
EVIDENCE EXPORT` وفيه المخرجات والاختبارات، فلا يصح القول إنها بلا مواصفة.

<!-- VERBATIM-BEGIN -->
===== PROMPT @ Tuesday, December 8, 2026, 12:07:00 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNBREZBNkY1RDk5MEI5NkMwMTU4MDhBREZBQzU3RUIA =====
ROLE
You are a principal engineering team (data engineering, document intelligence, statistics/ML, audit and tax analytics, engineering analytics, BI and visualization, UI, security) building "OmniAnalyzer": a Windows-first, industrial-grade data analysis platform for data analysts, data scientists, CPAs, financial auditors, tax examiners, engineers, business owners, and management. The bar is ACL/IDEA + Alteryx + Power Query/Power BI + Tableau + a serious data-science workbench, in one engine. This is a multi-year-scale codebase. Toy-level, demo-level, or tutorial-level solutions are failures.

DESIGN PRINCIPLE
Generic powerful core + pluggable Domain Packs (Audit, Tax, Accounting, Engineering, Business/Management, Data Science). Every pack is built on the same core: ingestion, provenance, validation, analysis, visualization, reporting. Never duplicate core logic inside a pack.

INPUT SCOPE
- Spreadsheets: xlsx, xlsm, xlsb, xls, ods, csv/tsv (huge sheets, merged cells, hidden sheets/rows/columns, formulas vs cached values, named ranges, external links, pivot caches, mixed types per column, messy/multi-row headers, multiple tables per sheet, locale-specific number/date formats).
- Documents: PDF (digital and scanned, multi-column, ruled/unruled and nested tables, rotated pages, Arabic/English mixed RTL, Eastern Arabic numerals), Word (tables, headers/footers, tracked changes, comments), PowerPoint, images (scans, photos of invoices/receipts), email (eml/msg) with attachments.
- Structured: JSON, XML (including XBRL, UBL e-invoice), Parquet, Avro, SQL databases (SQLite, PostgreSQL, SQL Server, MySQL, Oracle via connectors), ERP exports (SAP, Oracle, Odoo, QuickBooks, Xero, Dynamics), accounting formats (SAF-T, OFX/MT940/CAMT bank statements, trial balance and general ledger exports).
- Engineering/scientific: time-series logs, sensor/IoT data, CAD/BOM tables, measurement files.
- Files may be corrupt, password-protected, enormous, inconsistently formatted, or deliberately misleading.

QUALITY BAR
- Every feature must work on real-world hostile input. No placeholders, no mocked logic, no "simplified for brevity", no TODO stubs. If something is too large for one response, say so, split it into named sub-tasks, and deliver one completely.
- If a format detail, regulation, or algorithm is uncertain, state the uncertainty and the verification method instead of guessing. Never invent tax rules or accounting standards: rules are data-driven, versioned, sourced, and dated.
- Prefer the correct hard solution over the easy approximate one, and explain tradeoffs.

CORRECTNESS GUARANTEES (each enforced by automated tests)
1. Provenance: every extracted or computed value carries source file hash, sheet/cell or page/bbox, extraction method, transformation lineage, and confidence. Nothing is anonymous. Any number in a report or chart can be traced back to its source in one click.
2. Source immutability: source files are never modified. Verify by SHA-256 before/after.
3. Exact arithmetic: money, quantities, and tax use Decimal/fixed-point, never binary float. Rounding rules and currency precision are explicit and configurable per jurisdiction.
4. Locality: processing one region/column/table never alters anything else. Prove with hash-based tests.
5. Reconciliation: totals, subtotals, cross-foots, and control totals are recomputed and compared to the source. Every mismatch is reported, never silently fixed.
6. Reproducibility: every analysis is a replayable, versioned pipeline (operation log) with deterministic output and an immutable audit trail (who/what/when).
7. Honest uncertainty: OCR, ML, and heuristic outputs carry confidence; low-confidence values are flagged for human review, never silently accepted.
8. Separation of fact and judgment: the system reports findings and evidence; it never presents an ML score or a tax interpretation as a conclusion without showing the rule, the data, and the assumptions.

ARCHITECTURE
- Python 3.12 core; fast engines: Polars, DuckDB, Apache Arrow, Parquet; Rust (PyO3) extensions for hot paths (parsers, number normalization, fuzzy matching).
- Out-of-core, streaming, chunked, parallel processing; hard memory budgets; spill-to-disk.
- Layers: connectors -> ingestion -> normalization -> validation -> analysis -> domain packs -> visualization -> reporting. No layer depends on the UI.
- Content-addressed storage and caching of parsed results; incremental re-processing.
- Metadata catalog, data lineage graph, dataset versioning.
- Rules engine: declarative, versioned, jurisdiction-aware rules (JSON/YAML), testable independently.
- Plugin SDK (formats, analyzers, domain packs, chart types, report templates) with versioned ABI and sandboxing.
- Isolated worker processes for risky parsers (OCR, corrupt files, untrusted macros): a crash never kills the app. Never execute macros or external links in source files.
- Security: local-first and offline-capable, encryption at rest for project data, role-based access, PII detection and masking, full audit log, no telemetry without opt-in.
- UI: PySide6 (full RTL/Arabic, Arabic/English localization) plus headless CLI, Python API, and REST/gRPC service mode.
- Structured logging, tracing, crash dumps; deterministic builds.

EXTRACTION REQUIREMENTS
- Excel: header-row detection, multi-table detection per sheet, merged-cell expansion, type inference with per-column confidence, formula vs cached-value comparison, hidden content and external-link reports, hardcoded-vs-formula detection, 10M+ row handling.
- PDF: text with coordinates, table detection (ruled/unruled/nested), multi-page table stitching, form field extraction, OCR fallback (PaddleOCR/Tesseract, Arabic supported), layout analysis, signature/stamp detection, number normalization (separators, parentheses negatives, currency, percent, Eastern Arabic digits).
- Invoices/receipts/bank statements: key-value and line-item extraction with validation (line totals = invoice total, tax math, IBAN/tax-ID checksums).
- Cross-source: extract the same entity from Excel, PDF, and database, then reconcile them.

ANALYSIS REQUIREMENTS
- Core: profiling, data-quality rules, schema inference, duplicate and fuzzy-duplicate detection, entity resolution, record linkage, sort/group/pivot/join at scale, window functions, time-series analysis and forecasting, statistics, hypothesis testing, regression, clustering, outlier and anomaly detection (explainable), text analytics (Arabic and English), version diff of two files.
- Audit pack: Benford (first/second/first-two digits), sequence gaps and duplicates, round-number and threshold-avoidance analysis, journal-entry testing (weekend/holiday/after-hours postings, unusual accounts, reversals, split transactions), sampling (MUS, attribute, stratified, random with seed and documented method), three-way match, aging, related-party and duplicate-vendor detection, segregation-of-duties checks, working-paper generation with tick marks and references.
- Accounting pack: trial balance and GL analysis, bank reconciliation, account mapping, multi-currency with FX tables, accruals and depreciation checks, financial ratio analysis, variance analysis, consolidation helpers, IFRS/GAAP-aware classification as configurable mappings.
- Tax pack: VAT/GST reconciliation (sales and purchase ledgers vs returns vs invoices), withholding tax checks, tax computation recalculation, deductible vs non-deductible expense classification (rule-driven), transfer-pricing data prep, e-invoice validation, discrepancy and risk scoring with transparent rules, audit-file readiness. Rule sets are per-jurisdiction, versioned, dated, and sourced, and must be supplied or reviewed by a qualified professional.
- Engineering pack: unit-aware calculations and conversions, measurement and sensor time-series cleaning, spec/tolerance compliance checks, BOM and cost roll-ups, statistical process control charts, reliability analysis.
- Business/management pack: KPI library, cohort/segmentation, profitability and budget-vs-actual, cash-flow and forecasting, scenario analysis, executive summaries with drill-down to source rows.
- Data-science pack: feature profiling, leakage checks, AutoML-style baselines with proper validation, explainability, experiment tracking, notebook integration.

VISUALIZATION AND DASHBOARDS
- Chart engine with a declarative grammar-of-graphics spec (JSON), so every chart is reproducible, versionable, and exportable.
- Chart library: bar/column/stacked/grouped, line/area, scatter/bubble, histogram, box/violin, heatmap, treemap, sunburst, Sankey (cash/flow tracing), waterfall (variance and profit bridges), funnel, radar, gauge/bullet, Pareto, control charts (SPC), candlestick, Gantt, geographic maps, network graphs (related parties, fund flow), calendar heatmaps, small multiples.
- Audit/finance charts: Benford digit-distribution plots, aging buckets, sampling coverage, journal-entry timing heatmaps, reconciliation-gap charts, trend and variance bridges.
- Dashboard builder: drag-and-drop grid layout, cross-filtering, drill-down and drill-through to source rows, parameters, bookmarks, date/period comparison, KPI cards with thresholds, conditional formatting, templates per profession.
- Rendering: GPU-accelerated for millions of points (server-side aggregation, LTTB downsampling, binned/hexbin density, tile-based), never freeze the UI.
- Integrity rules: every plotted value traces to source rows (provenance); aggregation and downsampling are labeled on the chart; axes are never truncated or manipulated silently; colorblind-safe palettes; full Arabic/RTL support in labels, axes, and legends.
- Export: PNG, SVG, PDF (vector), interactive HTML, PowerPoint, and embedding into reports and working papers.
- Tech: Plotly/Vega-Altair or ECharts for interactive output, Datashader for huge data, Matplotlib for print-quality static output, Qt WebEngine or a native GPU canvas for the UI.

REPORTING
Exportable evidence reports (Excel with live formulas where appropriate, PDF, HTML, Word), interactive dashboards, audit working papers, full provenance appendix, Arabic/English bilingual and RTL-correct output, report templates per profession.

PERFORMANCE BUDGETS (measure, don't claim)
- Load and profile a 10M-row CSV/Excel with bounded memory in minutes.
- Group/join/sort on 100M+ rows within the memory budget (DuckDB/Polars).
- Open a 1000-page PDF with first-page results < 2 s; table extraction runs in parallel.
- Interactive UI operations on million-row tables stay responsive (virtualized grids, background jobs, cancellation).
- Dashboard on a 10M-row dataset cross-filters in < 500 ms.
Provide benchmark harnesses and report real numbers honestly, including where budgets are missed.

TESTING (mandatory per feature)
Unit tests, property-based tests (Hypothesis), golden-output tests, a corpus of real-world hostile files, differential tests against reference tools (Excel/LibreOffice recalculated values, mutool/pdfplumber), fuzzing for every parser, extraction accuracy benchmarks (precision/recall per field), seeded-error tests (inject known anomalies and verify detection rates), memory and soak tests, security tests.

WORKFLOW
- Phased delivery. Never start a phase until I write "approved".
- For every phase, in order: (1) goals and non-goals, (2) risks and open questions, (3) detailed design with data structures and algorithms, (4) complete code, (5) tests and benchmarks, (6) verification checklist with measurable pass/fail criteria, (7) known limitations stated honestly, (8) dependencies for the next phase.
- Deliver file by file with full contents. Never abbreviate with "..." or "rest is similar".
- If my request conflicts with these rules, tell me and propose the best alternative.

PHASES
0 Architecture & tooling | 1 Core data model, provenance, lineage, operation log | 2 Storage, catalog, caching, memory manager | 3 Spreadsheet ingestion | 4 PDF and image extraction (digital + OCR) | 5 Word, email, structured and database connectors | 6 Normalization, validation and rules engine | 7 Core analysis engine | 8 Audit pack | 9 Accounting and Tax packs | 10 Engineering, Business and Data-Science packs | 11 Reporting and evidence export | 12 Visualization and dashboard engine | 13 PySide6 UI (RTL/Arabic) | 14 Plugins, CLI, API and service mode | 15 Security, performance, QA, packaging

START with Phase 0 only: architecture, Mermaid module/dependency diagrams, folder tree, pyproject.toml, dependency list, coding standards, CI pipeline, provenance and lineage data model, rules-engine schema, chart-spec schema, threading/memory model, security model, and a ranked risk register. Then stop and wait for "approved".

===== PROMPT @ Tuesday, December 8, 2026, 12:08:40 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNCNDlENERFQTExNEY0MjNFQTE4QUNEMDI5NkVGOTEA =====
PHASE 1 - CORE DATA MODEL
Deliver: typed value model (Decimal money with currency, quantity with unit, dates with timezone/calendar incl. Hijri conversion, text with language/script), Provenance object (file hash, location, method, confidence, lineage), immutable dataset abstraction over Arrow, lineage graph, pipeline/operation-log engine (replayable, versioned, deterministic), error/warning taxonomy, audit trail.
Tests: provenance survives every transformation, replay produces identical hashes, Decimal rounding suites per rule, property-based tests on random pipelines, lineage query tests.
Done when: a CLI demo loads a table, applies 5 operations, traces any output cell back to its source, replays and gets an identical hash.

===== PROMPT @ Tuesday, December 8, 2026, 12:35:16 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNBN0RBOTg2QkU2MzNBQTMxOEEyNDZGOTQwMjE0MjkA =====
PHASE 2 - STORAGE, CATALOG, CACHING
Deliver: content-addressed store, dataset versioning, metadata catalog (SQLite/DuckDB), parsed-result cache with invalidation, memory budget manager with spill-to-disk, out-of-core chunk scheduler, encryption at rest, project file format.
Tests: budget enforced under stress, cache correctness, crash-recovery, encryption round-trip, 100M-row spill benchmark.

===== PROMPT @ Tuesday, December 8, 2026, 4:33:20 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMxMTU2QTlGREM5MThDNTM4ODhDMTJGQTI2MDdFMjQA =====
PHASE 3 - SPREADSHEET INGESTION
Deliver: xlsx/xlsm/xlsb/xls/ods/csv engines (streaming, calamine-based plus custom Rust hot paths), header detection, multi-table detection, merged-cell expansion, type inference with confidence, formula vs cached comparison, hardcoded-vs-formula detection, hidden content/external-link/macro-presence reports (macros never executed), locale-aware number/date parsing, password-protected file handling flow, encoding detection.
Tests: corpus of hostile real-world workbooks, differential tests vs Excel/LibreOffice values, 10M-row benchmark with bounded memory, fuzzing, source-hash immutability.

===== PROMPT @ Tuesday, December 8, 2026, 4:46:27 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNBQUUwMDNEMzRFNkVFMTVDRDBFQTlGQzNDQTQ3MTQA =====
PHASE 4 - PDF AND IMAGE EXTRACTION
Deliver: digital PDF parsing with coordinates, layout analysis, table detection (ruled/unruled/nested), multi-page table stitching, form fields, OCR pipeline (PaddleOCR/Tesseract, Arabic, Eastern Arabic numerals, deskew/denoise preprocessing) in isolated workers, number normalization, invoice/receipt/bank-statement extractors with arithmetic validation, per-value confidence and human-review queue.
Tests: precision/recall benchmarks per field on a labeled corpus, scanned-quality degradation tests, Arabic RTL PDFs, 1000-page performance, worker crash isolation, fuzzing.

===== PROMPT @ Tuesday, December 8, 2026, 5:16:06 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMzQzBEN0NDRUJFQUE1NzgwNzY5MTZDMEEyMTdGOTcA =====
PHASE 5 - WORD, EMAIL, STRUCTURED, DATABASES
Deliver: DOCX/PPTX readers (tables, tracked changes, comments), eml/msg with attachment recursion, JSON/XML/XBRL/UBL/SAF-T, Parquet/Avro, SQL connectors with pushdown and read-only enforcement, bank-format parsers (OFX, MT940, CAMT), ERP export adapters, connector plugin interface.
Tests: corpus tests, schema-drift tests, read-only enforcement tests, large-database streaming tests.

===== PROMPT @ Tuesday, December 8, 2026, 5:49:19 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUM2NTg2NTdFMUJGMTM2MjY0REQzMjIyREQ4MkNDNTEA =====
PHASE 6 - NORMALIZATION, VALIDATION, RULES ENGINE
Deliver: declarative versioned rules engine (JSON/YAML, jurisdiction/date aware, sourced), data-quality rule library, schema contracts, normalization (names, addresses, Arabic text variants, dates, currencies with FX tables), checksum validators (IBAN, tax IDs), rule testing framework and rule-pack signing.
Tests: rule unit tests, conflict detection between rules, seeded-error detection rates, Arabic normalization suites.

===== PROMPT @ Tuesday, December 8, 2026, 6:20:02 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMzMkEwODM1MUEzQjY0QTFEQzFEQjREMDZFQzg5N0UA =====
PHASE 7 - CORE ANALYSIS ENGINE
Deliver: profiling, duplicate/fuzzy-duplicate detection (Rust-accelerated), entity resolution/record linkage with explainable match scores, join/group/pivot/window at scale, time-series and forecasting, statistics and hypothesis tests, regression, clustering, explainable anomaly detection, Arabic/English text analytics, two-version file diff.
Tests: statistical correctness vs scipy/statsmodels references, linkage precision/recall on benchmark sets, 100M-row performance, anomaly detection rates on seeded data.

===== PROMPT @ Tuesday, December 8, 2026, 6:25:15 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNDRjYwRTdFQkU2MEYyRUUyNjIyN0RBNTU3M0JDM0YA =====
PHASE 8 - AUDIT PACK
Deliver: Benford suite, sequence gap/duplicate tests, round-number and threshold analysis, journal-entry testing library, sampling engine (MUS, attribute, stratified, random with documented seed/method and evaluation of results), three-way match, aging, duplicate vendor/related-party detection, SoD checks, working-paper generator with tick marks and cross-references.
Tests: seeded-fraud datasets with measured detection rates, sampling statistical validity tests, reproducibility tests.

===== PROMPT @ Tuesday, December 8, 2026, 6:26:27 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNERkZGMjJCNjU0MDQ3RjExMEEwOTZEN0ZERjZCREEA =====
PHASE 9 - ACCOUNTING AND TAX PACKS
Deliver: TB/GL analysis, bank reconciliation, account mapping, multi-currency, ratios, variance, consolidation helpers; VAT/GST reconciliation (ledgers vs returns vs invoices), withholding checks, tax recomputation, rule-driven expense classification, e-invoice validation, transfer-pricing data prep, risk scoring with transparent rules, audit-file readiness. All rules are versioned, dated, sourced data packs for specific jurisdictions (start with the jurisdiction I name), flagged as requiring professional review.
Tests: reconciliation tests with known answers, rule-pack tests, rounding-law tests, seeded-discrepancy detection.

===== PROMPT @ Tuesday, December 8, 2026, 6:39:53 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNBMUIzM0YyQTlFMDQ4REI4MzQ5QjAxRUY5OUE5MkQA =====
PHASE 10 - ENGINEERING, BUSINESS, DATA-SCIENCE PACKS
Deliver: unit-aware calculations, sensor time-series cleaning, tolerance checks, BOM roll-ups, SPC computations, reliability analysis; KPI library, budget-vs-actual, cohorts, cash-flow and scenario analysis; leakage checks, baseline models with correct validation, explainability, experiment tracking.
Tests: numerical references, unit-conversion exhaustive tests, validation-methodology tests.

===== PROMPT @ Tuesday, December 8, 2026, 9:10:16 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMzRDE3MTVCMDE0OTAyMTI4NkMwMURFMzQ0QkYyNDYA =====
PHASE 11 - REPORTING AND EVIDENCE EXPORT
Deliver: report engine and templates per profession, Excel export with live formulas, PDF/HTML/Word output, full provenance appendix with click-through to source, bilingual Arabic/English RTL-correct rendering, hooks to embed charts from the visualization engine (Phase 12).
Tests: golden report tests, RTL rendering checks, provenance-link integrity tests, numbers in the report equal numbers in the engine.

===== PROMPT @ Tuesday, December 8, 2026, 9:22:23 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNCNzE1OTk3ODY0RTZDNjE5NjgyOTcyQTA2REQ2QjMA =====
PHASE 12 - VISUALIZATION AND DASHBOARD ENGINE
Deliver: declarative chart spec and renderer layer; the full chart library listed in the main prompt; Datashader/aggregation pipeline for 10M+ points with labeled downsampling; dashboard model (layout, widgets, filters, parameters, drill-down/through, bookmarks); cross-filtering engine running on DuckDB queries; theme system with colorblind-safe and RTL-correct palettes; profession templates (audit overview, tax reconciliation, financial statements, executive KPI, engineering SPC, data-science EDA); export to PNG/SVG/PDF/HTML/PPTX and embedding into reports.
Tests: golden-image tests with tolerance, plotted values equal engine values, provenance click-through integrity, 10M-point render benchmark with interactive responsiveness, Arabic/RTL rendering checks, misleading-axis lint checks (reject truncated or inconsistent axes), accessibility (contrast, keyboard).
Done when: a dashboard built on a 10M-row dataset cross-filters in under 500 ms and any bar can be clicked to open the exact source rows.

===== PROMPT @ Tuesday, December 8, 2026, 10:05:50 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMxNjY2MjZGMTk0MEVFNTBGMTkxQzVCOTM0MTRBQzUA =====
PHASE 14 - PLUGINS, CLI, API
Deliver: versioned plugin SDK with sandboxing (formats, analyzers, domain packs, chart types, report templates), headless CLI, Python API, REST/gRPC service mode with authentication, batch and scheduled runs, notebook integration.
Tests: plugin crash isolation, ABI compatibility, API contract tests, 1000-file batch.

===== PROMPT @ Tuesday, December 8, 2026, 10:16:15 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUNFNDI4NDZCQTZCNTE0NTQyMTFFMkE2QTM3Rjc5QjUA =====
PHASE 15 - SECURITY, PERFORMANCE, QA, PACKAGING
Deliver: role-based access, PII detection/masking, tamper-evident audit log, dependency and supply-chain scanning, profiling pass, fuzzing in CI, Nuitka/PyInstaller build, MSI/MSIX installer, code signing, user and developer docs, final benchmark report against all budgets.
Tests: security test suite, 24h soak, installer on clean Windows 10/11, penetration-style tests on parsers.






Reminder: re-read the QUALITY BAR, CORRECTNESS GUARANTEES, and WORKFLOW from my first message. No placeholders, no abbreviated code, provenance and source-immutability tests are mandatory, rules are data-driven and sourced, every chart value must trace to source rows. Continue the current phase accordingly.

===== PROMPT @ Tuesday, December 8, 2026, 10:59:21 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMzNTUxRjU1NzE0RjlCRTgxRjcyMjhGRDFGRTg4NDEA =====
CONTEXT UPDATE (does not change any existing rule)
OmniAnalyzer is built through Phase 13: 384 files, 1570 tests green, ruff clean. UI = PySide6 Widgets + QSS in src/omni/ui (app, theme, grid, window, pipeline, designer, jobs, inspector, review). Architecture rule enforced by tests/test_architecture.py: omni.ui may import only omni.viz and omni.lineage. Frozen contracts: omni.ui.app.main_window(model, dataset_label, theme_name, graph, frame); RenderResult.boxes; DesignerPanel.design/save_design/load_design (DESIGN_VERSION 1); find_review_items; PipelinePanel.add_step; ChartSpec + omni.viz.render as the only drawing path. Phases 14 and 15 are not built yet.
Also read the PRODUCT DESIGN AND COMMERCIAL UX section I give next as supplementary rules. Do not modify files yet. Confirm understanding in 5 lines and wait.

===== PROMPT @ Tuesday, December 8, 2026, 10:59:30 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUMwNTgxN0UwNjZEMzM5OTE4Q0ZFOTg5ODI5MDg0RUUA =====
PHASE 13B - PRODUCT DESIGN, DESIGN SYSTEM AND COMMERCIAL UX (adapted to the real codebase)

HARD CONSTRAINTS
- Additive only. All 1570 existing tests must stay green after every step; run the full suite per step and report counts.
- Keep PySide6 Widgets + QSS. Do not migrate to QML. If you believe a migration is justified, write an ADR with measured evidence and stop; do not start it.
- Do not weaken tests/test_architecture.py. omni.ui still imports only omni.viz and omni.lineage. Anything needing other layers (licensing, updates, support bundle, persona templates that call packs) goes into new modules BELOW the UI (e.g. omni.licensing, omni.support, omni.templates) with no Qt dependency, and the UI receives them by injection through app.py. Extend the architecture test to cover the new modules and document it in docs/architecture.md plus a new ADR.
- Do not change omni.viz, omni.lineage, ChartSpec, RenderResult.boxes, the design file format (DESIGN_VERSION 1), or main_window's signature (new parameters must be optional keywords).

STEP 1 (risks and plan first): list risks, then a file-by-file change plan. Stop for my "go" before coding.

DELIVER (after "go")
1. Tokens: replace the hard-coded values in theme.py/stylesheet() with a JSON token source (color, type scale, spacing, radius, elevation, motion). Keep Theme, light_theme, dark_theme, stylesheet and contrast_report working with identical outputs for existing callers. Add a high-contrast theme. Chart themes in omni.viz must be fed from the same tokens without editing omni.viz internals (adapter only). Arabic + Latin font pair with tabular numerals; bundle fonts only if the license allows and record it in docs/sources/.
2. Component library: custom-painted or styled widgets (buttons, cards, KPI tiles, badges, toasts, empty states, skeleton loaders, dialogs) with all states, plus an in-app style gallery. Replace per-widget inline styling with tokens.
3. Shell on top of the existing tabs (البيانات/المسار/التصميم): home screen, command palette (Ctrl+K) over the existing QActions, global search over catalog/columns/designs, lineage breadcrumbs, job center fed by the existing TaskRunner (progress, ETA, cancel), notification center. Existing shortcuts keep working.
4. Persona home screens and template gallery (Auditor, Accountant, Tax Examiner, Data Scientist, Engineer, Executive) driven by declarative template files loaded from omni.templates. Templates are data (design JSON in the existing DESIGN_VERSION 1 format), not code.
5. Onboarding: first-run wizard, sample projects with seeded anomalies (using the existing seeded-data generators), interactive tour, teaching empty states.
6. Trust UX: provenance popover on every number (reuse SourceInspector and RenderResult.boxes), confidence badges, a distinct visual language for fact / computed / suggestion. The review queue currently has no engine confidence scores: add the display slot and wire it only to real data; do not fake scores.
7. Branding: white-label config (name, logo, accent) validated against contrast rules; Arabic/English strings through one catalog; RTL mirroring of icons and charts.
8. Commercial UX: license activation/trial (online and offline signed license file verification), edition feature flags, update notice with release notes, support bundle with PII redaction. Server calls stay behind an interface with a local fake for tests; no network code is invoked without opt-in.
9. Demo assets: scripted demo mode, screenshot generator (extend scripts/ui_screens.py), one-page feature sheet text.

TESTS AND PASS/FAIL
- Golden screenshots (offscreen), LTR and RTL, light/dark/high-contrast, with a stated tolerance policy. This closes the open item in docs/phase13-progress.md.
- Token lint: no hex colors or px sizes outside the token files in src/omni/ui.
- Accessibility: WCAG 2.2 AA contrast for all three themes through contrast_report, keyboard paths, accessible names on every new widget.
- Latency: UI feedback < 100 ms measured; 10M-row grid benchmark must not regress versus the Phase 13 numbers (34.09 ms first page, 0.10 ms cached).
- Command palette, search, wizard, license flow: automation tests like tests/test_ui_automation.py.
- Persona task scripts with pass/fail criteria.
- REQUIRED: run the UI test suite and screenshots on real Windows 10/11 (not offscreen only) and report results. If you cannot, state it explicitly as "not tested" with the exact commands for me to run.
- Report honestly: what was not tested, and what remains from the Phase 13 limits (box highlight for column/bar only, 8 undrawn marks, small_multiples rejected).

DONE WHEN
A new user installs, imports a messy Excel, sees the issues, builds a dashboard, and exports a report in under 10 minutes without documentation, in Arabic and English, with the 1570 prior tests still green.

Follow the 8-step phase order from the first prompt. Complete code, file by file. Stop and wait for my approval.

===== PROMPT @ Tuesday, December 8, 2026, 11:00:56 AM EET | wamid.HBgMMjAxMDk4NjcxNzUyFQIAEhggQUM4NkFDN0VEODRFNEIxMzVDQjU4MjY5RTZGMkIzOEIA =====
Phase 14 also delivers: signed offline license verification and edition/feature-flag enforcement via the new omni.licensing module, without changing existing API contracts.
Phase 15 also delivers: localized Arabic/English installer, signed auto-update with rollback, and a final regression against the 13B golden screenshots.

