# خريطة الوصول — كل موديول، وهل له طريق من شاشة أو أمر

- الموديولات: **393** · موصولة: **310** · غير موصولة: **83**
- مفيش شاشة أو أمر بيستوردها مباشرة: **262** (الموديول ممكن يكون موصول بس حد تاني اللي بينده عليه)

## بالباك

| الباك | الكلي | موصول | غير موصول |
| --- | --- | --- | --- |
| `omni.audit` | 3 | 3 | 0 |
| `omni.assurance` | 16 | 13 | 3 |
| `omni.fiscal` | 26 | 22 | 4 |
| `omni.reporting` | 17 | 13 | 4 |
| `omni.business` | 6 | 0 | 6 |
| `omni.engineering` | 8 | 0 | 8 |
| `omni.datasci` | 7 | 0 | 7 |
| `omni.rules` | 13 | 12 | 1 |
| `omni.validation` | 11 | 11 | 0 |
| `omni.normalization` | 15 | 15 | 0 |
| `omni.imports` | 3 | 3 | 0 |
| `omni.extract` | 12 | 12 | 0 |
| `omni.storage` | 15 | 13 | 2 |
| `omni.analysis` | 27 | 17 | 10 |
| `omni.provenance` | 2 | 2 | 0 |
| `omni.security` | 5 | 0 | 5 |
| `omni.notebook` | 2 | 0 | 2 |
| `omni.batch` | 3 | 0 | 3 |
| `omni.api` | 1 | 0 | 1 |
| `omni.service` | 3 | 0 | 3 |
| `omni.plugins` | 9 | 8 | 1 |
| `omni.domain` | 3 | 3 | 0 |
| `omni.connectors` | 15 | 15 | 0 |
| `omni.lineage` | 3 | 3 | 0 |
| `omni.viz` | 19 | 14 | 5 |
| `omni.ui` | 64 | 58 | 6 |
| `omni.commercial` | 13 | 13 | 0 |
| `omni.licensing` | 8 | 8 | 0 |
| `omni.templates` | 2 | 2 | 0 |
| `omni.samples` | 3 | 3 | 0 |
| `omni.oplog` | 2 | 2 | 0 |
| `omni.dataset` | 2 | 2 | 0 |
| `omni` | 1 | 1 | 0 |
| `omni.assistant` | 3 | 0 | 3 |
| `omni.bank` | 6 | 0 | 6 |
| `omni.branding` | 5 | 5 | 0 |
| `omni.cli` | 2 | 2 | 0 |
| `omni.core` | 6 | 6 | 0 |
| `omni.desktop` | 1 | 1 | 0 |
| `omni.ingest` | 13 | 13 | 0 |
| `omni.launcher` | 1 | 0 | 1 |
| `omni.readers` | 10 | 8 | 2 |
| `omni.schema_export` | 1 | 1 | 0 |
| `omni.trust` | 1 | 1 | 0 |
| `omni.values` | 5 | 5 | 0 |

## غير موصولة، بالترتيب اللي بيتسلّم بيه

| الموديول | الباك |
| --- | --- |
| `omni.assurance.config` | `omni.assurance` |
| `omni.assurance.corpus` | `omni.assurance` |
| `omni.assurance.reproduce` | `omni.assurance` |
| `omni.fiscal.auditfile` | `omni.fiscal` |
| `omni.fiscal.brackets` | `omni.fiscal` |
| `omni.fiscal.incometax` | `omni.fiscal` |
| `omni.fiscal.transferpricing` | `omni.fiscal` |
| `omni.reporting.background` | `omni.reporting` |
| `omni.reporting.figures` | `omni.reporting` |
| `omni.reporting.statements` | `omni.reporting` |
| `omni.reporting.xlsx` | `omni.reporting` |
| `omni.business` | `omni.business` |
| `omni.business.budget` | `omni.business` |
| `omni.business.cashflow` | `omni.business` |
| `omni.business.cohorts` | `omni.business` |
| `omni.business.kpi` | `omni.business` |
| `omni.business.scenarios` | `omni.business` |
| `omni.engineering` | `omni.engineering` |
| `omni.engineering.bom` | `omni.engineering` |
| `omni.engineering.calc` | `omni.engineering` |
| `omni.engineering.reliability` | `omni.engineering` |
| `omni.engineering.series` | `omni.engineering` |
| `omni.engineering.spc` | `omni.engineering` |
| `omni.engineering.tolerance` | `omni.engineering` |
| `omni.engineering.units` | `omni.engineering` |
| `omni.datasci` | `omni.datasci` |
| `omni.datasci.automl` | `omni.datasci` |
| `omni.datasci.baseline` | `omni.datasci` |
| `omni.datasci.entry` | `omni.datasci` |
| `omni.datasci.explain` | `omni.datasci` |
| `omni.datasci.leakage` | `omni.datasci` |
| `omni.datasci.tracking` | `omni.datasci` |
| `omni.rules.plugin_packs` | `omni.rules` |
| `omni.storage.cancel` | `omni.storage` |
| `omni.storage.chunking` | `omni.storage` |
| `omni.analysis.cluster` | `omni.analysis` |
| `omni.analysis.cross_source.benchmark` | `omni.analysis` |
| `omni.analysis.diff` | `omni.analysis` |
| `omni.analysis.linkage` | `omni.analysis` |
| `omni.analysis.plugin_analyzers` | `omni.analysis` |
| `omni.analysis.regression` | `omni.analysis` |
| `omni.analysis.relational` | `omni.analysis` |
| `omni.analysis.scale` | `omni.analysis` |
| `omni.analysis.text` | `omni.analysis` |
| `omni.analysis.timeseries` | `omni.analysis` |
| `omni.security` | `omni.security` |
| `omni.security.pii` | `omni.security` |
| `omni.security.purge` | `omni.security` |
| `omni.security.rbac` | `omni.security` |
| `omni.security.retention` | `omni.security` |
| `omni.notebook` | `omni.notebook` |
| `omni.notebook.views` | `omni.notebook` |
| `omni.batch` | `omni.batch` |
| `omni.batch.runner` | `omni.batch` |
| `omni.batch.schedule` | `omni.batch` |
| `omni.api` | `omni.api` |
| `omni.service` | `omni.service` |
| `omni.service.auth` | `omni.service` |
| `omni.service.server` | `omni.service` |
| `omni.plugins.worker` | `omni.plugins` |
| `omni.viz.cache` | `omni.viz` |
| `omni.viz.crossfilter` | `omni.viz` |
| `omni.viz.engine_bridge` | `omni.viz` |
| `omni.viz.entry` | `omni.viz` |
| `omni.viz.plugin_charts` | `omni.viz` |
| `omni.ui.shell.onboarding` | `omni.ui` |
| `omni.ui.token_lint` | `omni.ui` |
| `omni.ui.views` | `omni.ui` |
| `omni.ui.views.dashboards` | `omni.ui` |
| `omni.ui.viz_theme` | `omni.ui` |
| `omni.ui.widgets.chrome` | `omni.ui` |
| `omni.assistant` | `omni.assistant` |
| `omni.assistant.commands` | `omni.assistant` |
| `omni.assistant.settings` | `omni.assistant` |
| `omni.bank` | `omni.bank` |
| `omni.bank.camt053` | `omni.bank` |
| `omni.bank.model` | `omni.bank` |
| `omni.bank.mt940` | `omni.bank` |
| `omni.bank.ofx` | `omni.bank` |
| `omni.bank.read` | `omni.bank` |
| `omni.launcher` | `omni.launcher` |
| `omni.readers.bank` | `omni.readers` |
| `omni.readers.worker` | `omni.readers` |

## كل موديول وطريقه

| الموديول | الطريق |
| --- | --- |
| `omni` | omni.desktop -> omni |
| `omni.analysis` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.analysis -> omni.analysis.anomaly -> omni.analysis *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.anomaly` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.analysis -> omni.analysis.anomaly |
| `omni.analysis.cluster` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.adapters` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source.adapters *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.amounts` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source.amounts *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.benchmark` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.compare` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare |
| `omni.analysis.cross_source.engine` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source.engine *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.entities` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.linked -> omni.analysis.cross_source.entities *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.keys` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.records -> omni.analysis.cross_source.keys *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.linked` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.linked |
| `omni.analysis.cross_source.log` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source -> omni.analysis.cross_source.log *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.provenance_bridge` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source -> omni.analysis.cross_source.provenance_bridge *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.cross_source.records` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.records |
| `omni.analysis.cross_source.rules` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen -> omni.analysis.cross_source.compare -> omni.analysis.cross_source.engine -> omni.analysis.cross_source.rules *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.dedup` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.vendors -> omni.analysis.dedup *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.diff` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.linkage` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.plugin_analyzers` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.profile` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.analysis -> omni.analysis.profile |
| `omni.analysis.regression` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.relational` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.scale` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.stats` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance.benford -> omni.analysis.stats *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.text` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.analysis.timeseries` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.api` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assistant` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assistant.commands` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assistant.settings` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.aging` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.aging *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.benford` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance.benford *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.config` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.corpus` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.engine` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine |
| `omni.assurance.holidays` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance.holidays *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.journal` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.journal *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.reproduce` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.roundness` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.roundness *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.sampling` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.assurance_screen -> omni.assurance.sampling |
| `omni.assurance.sequence` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.sequence *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.sod` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.sod *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.threeway` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.threeway *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.vendors` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.vendors *(مفيش شاشة بتستورده مباشرة)* |
| `omni.assurance.workingpaper` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.assurance.engine -> omni.assurance -> omni.assurance.workingpaper *(مفيش شاشة بتستورده مباشرة)* |
| `omni.audit` | omni.cli.main -> omni.audit.trail -> omni.audit *(مفيش شاشة بتستورده مباشرة)* |
| `omni.audit.log` | omni.cli.main -> omni.audit.trail -> omni.audit -> omni.audit.log *(مفيش شاشة بتستورده مباشرة)* |
| `omni.audit.trail` | omni.cli.main -> omni.audit.trail |
| `omni.bank` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.bank.camt053` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.bank.model` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.bank.mt940` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.bank.ofx` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.bank.read` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.batch` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.batch.runner` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.batch.schedule` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.branding` | omni.desktop -> omni.ui.app -> omni.branding |
| `omni.branding.catalog` | omni.desktop -> omni.ui.grid -> omni.branding.catalog |
| `omni.branding.counts` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.branding.counts |
| `omni.branding.money` | omni.desktop -> omni.ui.grid -> omni.branding.money |
| `omni.branding.rtl` | omni.desktop -> omni.ui.app -> omni.ui.brand -> omni.branding.rtl |
| `omni.business` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.business.budget` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.business.cashflow` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.business.cohorts` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.business.kpi` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.business.scenarios` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.cli` | omni.cli.main -> omni.cli *(مفيش شاشة بتستورده مباشرة)* |
| `omni.cli.main` | omni.cli.main |
| `omni.commercial` | omni.desktop -> omni.commercial.demo -> omni.commercial *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.activation` | omni.desktop -> omni.commercial.wiring -> omni.commercial.activation *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.active` | omni.desktop -> omni.commercial.wiring -> omni.commercial.active *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.demo` | omni.desktop -> omni.commercial.demo |
| `omni.commercial.guards` | omni.desktop -> omni.extract.ocr -> omni.commercial.guards |
| `omni.commercial.licence` | omni.desktop -> omni.commercial.demo -> omni.commercial -> omni.commercial.licence *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.licence_ui` | omni.desktop -> omni.commercial.wiring -> omni.commercial.licence_ui *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.signing` | omni.desktop -> omni.commercial.updater -> omni.commercial.updates -> omni.commercial.signing *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.state` | omni.desktop -> omni.commercial.state |
| `omni.commercial.support` | omni.desktop -> omni.commercial.demo -> omni.commercial -> omni.commercial.support *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.updater` | omni.desktop -> omni.commercial.updater |
| `omni.commercial.updates` | omni.desktop -> omni.commercial.updater -> omni.commercial.updates *(مفيش شاشة بتستورده مباشرة)* |
| `omni.commercial.wiring` | omni.desktop -> omni.commercial.wiring |
| `omni.connectors` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors |
| `omni.connectors.base` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors.base |
| `omni.connectors.dbapi` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors.dbapi |
| `omni.connectors.drift` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.drift *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.engines` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.engines *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.erp` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.erp *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.licensing` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors.dbapi -> omni.connectors.licensing |
| `omni.connectors.mysql` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.engines -> omni.connectors.mysql *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.oracle` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.engines -> omni.connectors.oracle *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.postgres` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.engines -> omni.connectors.postgres *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.profiles` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors.dbapi -> omni.connectors.profiles |
| `omni.connectors.provenance_ref` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.provenance_ref *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.secrets` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors.dbapi -> omni.connectors.secrets *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.sql` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql *(مفيش شاشة بتستورده مباشرة)* |
| `omni.connectors.sqlserver` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.engines -> omni.connectors.sqlserver *(مفيش شاشة بتستورده مباشرة)* |
| `omni.core` | omni.desktop -> omni.core.exceptions -> omni.core *(مفيش شاشة بتستورده مباشرة)* |
| `omni.core.errors` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.findings -> omni.core.errors *(مفيش شاشة بتستورده مباشرة)* |
| `omni.core.exceptions` | omni.desktop -> omni.core.exceptions |
| `omni.core.frozen` | omni.desktop -> omni.core.frozen |
| `omni.core.ids` | omni.desktop -> omni.core.exceptions -> omni.core -> omni.core.ids |
| `omni.core.licence` | omni.desktop -> omni.core.licence |
| `omni.datasci` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.automl` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.baseline` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.entry` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.explain` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.leakage` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.datasci.tracking` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.dataset` | omni.cli.main -> omni.dataset.frame -> omni.dataset *(مفيش شاشة بتستورده مباشرة)* |
| `omni.dataset.frame` | omni.cli.main -> omni.dataset.frame |
| `omni.desktop` | omni.desktop *(مفيش شاشة بتستورده مباشرة)* |
| `omni.domain` | omni.desktop -> omni.domain |
| `omni.domain.loader` | omni.desktop -> omni.domain.loader |
| `omni.domain.registry` | omni.desktop -> omni.domain -> omni.domain.registry *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.bom` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.calc` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.reliability` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.series` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.spc` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.tolerance` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.engineering.units` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract` | omni.desktop -> omni.extract |
| `omni.extract.documents` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.documents *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.engine` | omni.desktop -> omni.extract -> omni.extract.engine *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.forms` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.forms *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.layout` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.layout *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.models` | omni.desktop -> omni.extract -> omni.extract.models *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.normalize` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.documents -> omni.extract.normalize *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.ocr` | omni.desktop -> omni.extract.ocr |
| `omni.extract.pdf` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.pdf *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.review` | omni.desktop -> omni.extract -> omni.extract.review *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.tables` | omni.desktop -> omni.extract -> omni.extract.engine -> omni.extract.tables *(مفيش شاشة بتستورده مباشرة)* |
| `omni.extract.workers` | omni.desktop -> omni.extract.ocr -> omni.extract.workers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal` | omni.desktop -> omni.fiscal |
| `omni.fiscal.auditfile` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.bank` | omni.desktop -> omni.fiscal -> omni.fiscal.bank *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.brackets` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.classify` | omni.desktop -> omni.fiscal -> omni.fiscal.classify *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.consolidation` | omni.desktop -> omni.fiscal -> omni.fiscal.consolidation *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.einvoice` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.fx` | omni.desktop -> omni.fiscal -> omni.fiscal.fx *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.incometax` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.integrity` | omni.desktop -> omni.fiscal.integrity |
| `omni.fiscal.ledger` | omni.desktop -> omni.fiscal -> omni.fiscal.ledger *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.mapping` | omni.desktop -> omni.fiscal -> omni.fiscal.mapping *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.money` | omni.desktop -> omni.fiscal -> omni.fiscal.money |
| `omni.fiscal.packlock` | omni.desktop -> omni.fiscal.integrity -> omni.fiscal.packlock *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.packs` | omni.desktop -> omni.fiscal -> omni.fiscal.packs *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.ratios` | omni.desktop -> omni.fiscal -> omni.fiscal.ratios *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.recompute` | omni.desktop -> omni.fiscal -> omni.fiscal.recompute *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.risk` | omni.desktop -> omni.fiscal -> omni.fiscal.risk *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.settings` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.fiscal.settings *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.sourcecheck` | omni.desktop -> omni.fiscal.integrity -> omni.fiscal.sourcecheck *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.specific` | omni.desktop -> omni.fiscal -> omni.fiscal.specific *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.transferpricing` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.variance` | omni.desktop -> omni.fiscal -> omni.fiscal.variance *(مفيش شاشة بتستورده مباشرة)* |
| `omni.fiscal.vat` | omni.desktop -> omni.fiscal -> omni.fiscal.vat |
| `omni.fiscal.vat_sources` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.assurance_screen -> omni.fiscal.vat_sources |
| `omni.fiscal.withholding` | omni.desktop -> omni.fiscal -> omni.fiscal.withholding *(مفيش شاشة بتستورده مباشرة)* |
| `omni.imports` | omni.desktop -> omni.imports |
| `omni.imports.quality` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality *(مفيش شاشة بتستورده مباشرة)* |
| `omni.imports.service` | omni.desktop -> omni.imports -> omni.imports.service |
| `omni.ingest` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest |
| `omni.ingest.encoding` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.encoding *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.engine` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.engine *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.formulas` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.engine -> omni.ingest.formulas *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.headers` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.engine -> omni.ingest.headers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.infer` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming -> omni.ingest.infer *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.locale` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming -> omni.ingest.locale *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.models` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.models *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.protected` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.engine -> omni.ingest.protected *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.readers` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.readers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.reports` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.readers -> omni.ingest.reports *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.sniff` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest -> omni.ingest.engine -> omni.ingest.sniff *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ingest.streaming` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming *(مفيش شاشة بتستورده مباشرة)* |
| `omni.launcher` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing` | omni.desktop -> omni.commercial.wiring -> omni.licensing.keys -> omni.licensing |
| `omni.licensing.editions` | omni.desktop -> omni.commercial.wiring -> omni.commercial.activation -> omni.licensing.editions *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.gate` | omni.desktop -> omni.commercial.wiring -> omni.commercial.activation -> omni.licensing.gate *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.keys` | omni.desktop -> omni.commercial.wiring -> omni.licensing.keys *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.mint` | omni.desktop -> omni.commercial.wiring -> omni.licensing.keys -> omni.licensing -> omni.licensing.mint *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.models` | omni.desktop -> omni.commercial.wiring -> omni.commercial.activation -> omni.licensing.models *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.revocation` | omni.desktop -> omni.commercial.wiring -> omni.licensing.keys -> omni.licensing -> omni.licensing.revocation *(مفيش شاشة بتستورده مباشرة)* |
| `omni.licensing.verify` | omni.desktop -> omni.commercial.wiring -> omni.commercial.activation -> omni.licensing.verify *(مفيش شاشة بتستورده مباشرة)* |
| `omni.lineage` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.lineage.graph -> omni.lineage *(مفيش شاشة بتستورده مباشرة)* |
| `omni.lineage.graph` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.lineage.graph |
| `omni.lineage.models` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.lineage.graph -> omni.lineage.models |
| `omni.normalization` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.conflicts` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization -> omni.normalization.conflicts *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.currencies` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization -> omni.normalization.currencies *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.dates` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.dates *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.money` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.money *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.names` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.names *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.numbers` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.orientation` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization -> omni.normalization.conflicts -> omni.normalization.orientation *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.pack` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization -> omni.normalization.pack *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.pipeline` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.reasons` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization.reasons *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.reversal` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization -> omni.normalization.reversal *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.rules` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization.trace -> omni.normalization.rules *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.text` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.text *(مفيش شاشة بتستورده مباشرة)* |
| `omni.normalization.trace` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.normalization.trace *(مفيش شاشة بتستورده مباشرة)* |
| `omni.notebook` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.notebook.views` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.oplog` | omni.cli.main -> omni.oplog.engine -> omni.oplog *(مفيش شاشة بتستورده مباشرة)* |
| `omni.oplog.engine` | omni.cli.main -> omni.oplog.engine |
| `omni.plugins` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.extensions` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins.extensions *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.limits` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins -> omni.plugins.limits *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.loader` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins -> omni.plugins.loader *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.manifest` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins -> omni.plugins.manifest *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.registry` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins.extensions -> omni.plugins.registry *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.sandbox` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins -> omni.plugins.sandbox *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.sdk` | omni.desktop -> omni.imports -> omni.imports.service -> omni.plugins -> omni.plugins.sdk *(مفيش شاشة بتستورده مباشرة)* |
| `omni.plugins.worker` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.provenance` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.provenance_ref -> omni.provenance.models -> omni.provenance *(مفيش شاشة بتستورده مباشرة)* |
| `omni.provenance.models` | omni.desktop -> omni.imports -> omni.imports.service -> omni.connectors.sql -> omni.connectors -> omni.connectors.provenance_ref -> omni.provenance.models |
| `omni.readers` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.bank` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.bounds` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers.mail -> omni.readers.bounds *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.isolate` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers.isolate *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.mail` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers.mail *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.msg` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers.msg *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.ooxml` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers -> omni.readers.ooxml *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.structured` | omni.desktop -> omni.imports -> omni.imports.service -> omni.readers.structured *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.tabular` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.contracts -> omni.readers.tabular *(مفيش شاشة بتستورده مباشرة)* |
| `omni.readers.worker` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.background` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.design` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.html -> omni.reporting.design *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.engine` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.engine *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.figures` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.html` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.html *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.model` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.model *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.numbers` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.html -> omni.reporting.numbers *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.pdf` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.pdf *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.project_report` | omni.cli.main -> omni.reporting.project_report |
| `omni.reporting.provenance` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.provenance *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.statements` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.table_report` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report |
| `omni.reporting.templates` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.templates |
| `omni.reporting.word` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.reporting.table_report -> omni.reporting.word *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.xlsx` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.reporting.xlsx_stream` | omni.cli.main -> omni.reporting.xlsx_stream |
| `omni.rules` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.checksums` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.conflicts` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.conflicts *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.contracts` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.contracts *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.engine` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.engine *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.evaluator` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.evaluator *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.loader` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.loader *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.models` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.models *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.normalize` | omni.desktop -> omni.imports -> omni.imports.service -> omni.normalization.numbers -> omni.rules.normalize *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.plugin_packs` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.quality` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.quality *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.signing` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.signing *(مفيش شاشة بتستورده مباشرة)* |
| `omni.rules.testing` | omni.desktop -> omni.fiscal -> omni.fiscal.einvoice -> omni.rules.checksums -> omni.rules -> omni.rules.testing *(مفيش شاشة بتستورده مباشرة)* |
| `omni.samples` | omni.desktop -> omni.samples |
| `omni.samples.demo` | omni.desktop -> omni.samples -> omni.samples.demo *(مفيش شاشة بتستورده مباشرة)* |
| `omni.samples.projects` | omni.desktop -> omni.samples -> omni.samples.projects |
| `omni.schema_export` | omni.cli.main -> omni.schema_export |
| `omni.security` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.security.pii` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.security.purge` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.security.rbac` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.security.retention` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.service` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.service.auth` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.service.server` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage |
| `omni.storage.bench` | omni.cli.main -> omni.storage.bench |
| `omni.storage.budget` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage.budget |
| `omni.storage.cache` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.cache |
| `omni.storage.cancel` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.catalog` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.catalog *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.chunking` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.columnar` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage.columnar |
| `omni.storage.crypto` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.crypto *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.project` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.project |
| `omni.storage.schema` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.cache -> omni.storage.schema *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.store` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.store |
| `omni.storage.versioning` | omni.desktop -> omni.imports -> omni.imports.service -> omni.storage -> omni.storage.versioning *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.xlsx_direct` | omni.desktop -> omni.ui.grid -> omni.storage.xlsx_stream -> omni.storage.xlsx_direct *(مفيش شاشة بتستورده مباشرة)* |
| `omni.storage.xlsx_stream` | omni.desktop -> omni.ui.grid -> omni.storage.xlsx_stream |
| `omni.templates` | omni.desktop -> omni.templates |
| `omni.templates.library` | omni.desktop -> omni.templates -> omni.templates.library *(مفيش شاشة بتستورده مباشرة)* |
| `omni.trust` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.trust |
| `omni.ui` | omni.desktop -> omni.ui.app -> omni.ui |
| `omni.ui.app` | omni.desktop -> omni.ui.app |
| `omni.ui.b_theme` | omni.desktop -> omni.ui.app -> omni.ui.b_theme |
| `omni.ui.brand` | omni.desktop -> omni.ui.app -> omni.ui.brand |
| `omni.ui.components` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components |
| `omni.ui.components.alerts` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.alerts |
| `omni.ui.components.badges` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.badges |
| `omni.ui.components.base` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.components.cards -> omni.ui.components.base |
| `omni.ui.components.buttons` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.buttons |
| `omni.ui.components.cards` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.components.cards |
| `omni.ui.components.data_table` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.data_table |
| `omni.ui.components.design` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.components.cards -> omni.ui.components.design |
| `omni.ui.components.fields` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.fields |
| `omni.ui.components.filter_bar` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.filter_bar |
| `omni.ui.components.gallery` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.gallery |
| `omni.ui.components.kpi` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.kpi |
| `omni.ui.components.labels` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.components.labels |
| `omni.ui.components.numbers` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.data_table -> omni.ui.components.numbers |
| `omni.ui.components.qss` | omni.desktop -> omni.ui.app -> omni.ui.components.qss |
| `omni.ui.components.states` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.states |
| `omni.ui.components.status` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.status |
| `omni.ui.components.surface` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.data_table -> omni.ui.components.surface |
| `omni.ui.components.table` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.table |
| `omni.ui.designer` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer |
| `omni.ui.fonts` | omni.desktop -> omni.ui.app -> omni.ui.fonts |
| `omni.ui.grid` | omni.desktop -> omni.ui.grid |
| `omni.ui.inspector` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.inspector |
| `omni.ui.jobs` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.ui.jobs |
| `omni.ui.pipeline` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.pipeline |
| `omni.ui.project_file` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.project_file |
| `omni.ui.review` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.review |
| `omni.ui.shell` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell |
| `omni.ui.shell.analysis` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.analysis |
| `omni.ui.shell.assurance_screen` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.assurance_screen |
| `omni.ui.shell.b_shell` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.b_shell |
| `omni.ui.shell.breadcrumbs` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.breadcrumbs |
| `omni.ui.shell.controller` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller |
| `omni.ui.shell.cross_source_screen` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.cross_source_screen |
| `omni.ui.shell.dashboard` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.dashboard |
| `omni.ui.shell.dashboard_export` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.dashboard_export |
| `omni.ui.shell.db_connect` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.import_screen -> omni.ui.shell.db_connect |
| `omni.ui.shell.failures` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.failures |
| `omni.ui.shell.home` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.home |
| `omni.ui.shell.import_screen` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.import_screen |
| `omni.ui.shell.jobs_center` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.jobs_center |
| `omni.ui.shell.notifications` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.notifications |
| `omni.ui.shell.onboarding` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.shell.palette` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.palette |
| `omni.ui.shell.review_screen` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.review_screen |
| `omni.ui.shell.ribbon` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.ribbon |
| `omni.ui.shell.search` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.search |
| `omni.ui.shell.templates_gallery` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.templates_gallery |
| `omni.ui.shell.tour` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.tour |
| `omni.ui.shell.trust` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell.trust |
| `omni.ui.theme` | omni.desktop -> omni.ui.app -> omni.ui.theme |
| `omni.ui.token_lint` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.tokens` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.tokens |
| `omni.ui.views` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.views.dashboards` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.viz_theme` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.widgets` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.states -> omni.ui.widgets.icons -> omni.ui.widgets *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.widgets.chrome` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.ui.widgets.icons` | omni.desktop -> omni.ui.app -> omni.ui.components.qss -> omni.ui.components -> omni.ui.components.states -> omni.ui.widgets.icons |
| `omni.ui.window` | omni.desktop -> omni.ui.app -> omni.ui.window |
| `omni.validation` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.arithmetic` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation.arithmetic *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.checks` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.checksums` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.checksums *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.codes` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.findings -> omni.validation.codes *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.confidence` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.confidence *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.datasets` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.datasets *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.findings` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.findings *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.imports` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.imports *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.ledger` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.ledger *(مفيش شاشة بتستورده مباشرة)* |
| `omni.validation.seeded` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.validation.checks -> omni.validation -> omni.validation.seeded *(مفيش شاشة بتستورده مباشرة)* |
| `omni.values` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming -> omni.ingest.locale -> omni.values.text -> omni.values *(مفيش شاشة بتستورده مباشرة)* |
| `omni.values.money` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.money -> omni.values.money *(مفيش شاشة بتستورده مباشرة)* |
| `omni.values.quantity` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming -> omni.ingest.locale -> omni.values.text -> omni.values -> omni.values.quantity *(مفيش شاشة بتستورده مباشرة)* |
| `omni.values.temporal` | omni.desktop -> omni.imports -> omni.imports.service -> omni.imports.quality -> omni.normalization.pipeline -> omni.normalization.dates -> omni.values.temporal *(مفيش شاشة بتستورده مباشرة)* |
| `omni.values.text` | omni.desktop -> omni.imports -> omni.imports.service -> omni.ingest.streaming -> omni.ingest.locale -> omni.values.text *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz` | omni.desktop -> omni.ui.grid -> omni.viz.aggregate -> omni.viz *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.aggregate` | omni.desktop -> omni.ui.grid -> omni.viz.aggregate |
| `omni.viz.axis` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.dashboard -> omni.viz.axis |
| `omni.viz.cache` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.categories` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render -> omni.viz.categories *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.crossfilter` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.dashboard` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.templates -> omni.viz.dashboard |
| `omni.viz.design_style` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render -> omni.viz.design_style |
| `omni.viz.engine_bridge` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.entry` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.export` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.shell -> omni.ui.shell.controller -> omni.ui.shell.dashboard_export -> omni.viz.export |
| `omni.viz.lint` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render -> omni.viz.lint *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.marks_extra` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render -> omni.viz.marks_extra *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.models` | omni.desktop -> omni.ui.grid -> omni.viz.aggregate -> omni.viz.models |
| `omni.viz.palettes` | omni.desktop -> omni.ui.app -> omni.ui.theme -> omni.viz.palettes |
| `omni.viz.plugin_charts` | **مفيش طريق** *(مفيش شاشة بتستورده مباشرة)* |
| `omni.viz.render` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render |
| `omni.viz.shaping` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.render -> omni.viz.shaping |
| `omni.viz.templates` | omni.desktop -> omni.ui.app -> omni.ui.window -> omni.ui.designer -> omni.viz.templates |
