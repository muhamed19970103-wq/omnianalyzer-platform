# Phase 13B — progress

Status of the design-system / commercial-UX phase, part by part.

| Part | What | State | Tests |
| --- | --- | --- | --- |
| 13B-1 | Design tokens, three themes, token lint, chart-theme adapter, bundled IBM Plex fonts | done | 1592 passed, ruff clean |
| 13B-2 | Component library (`omni/ui/components`), component QSS, style gallery | done | 1621 passed, ruff clean |
| 13B-3 | Shell: home, Ctrl+K palette, global search, breadcrumbs, job centre, notification centre | done | 1650 collected, all green (split runs), ruff clean |
| 13B-4 | Personas + template gallery from `omni.templates` | done | 1676 collected, all green (split runs), ruff clean |
| 13B-5 | `omni.imports` + import screen | done | 1699 collected, all green (split runs), ruff clean |
| 13B-6 | Onboarding wizard, sample projects, tour, teaching empty states | done | green in the four local slices |
| 13B-7 | Trust UX: provenance popover, confidence badges, fact/computed/suggestion language | done (`omni/ui/shell/trust.py`, `omni.trust`) | green in the four local slices |
| 13B-8 | Branding + i18n (`ar.json`/`en.json`), RTL icon mirroring | done (`omni/branding`, `omni/ui/brand.py`) | green in the four local slices |
| 13B-9 | Commercial UX + demo assets (licence/trial on a local fake, update notice, support bundle, demo mode, screenshots, feature sheet) | in progress: licence, support bundle, update notice, demo mode and screenshots done; feature sheet left | 12 + 1 new tests for demo and screenshots, green |

## 13B-1 notes

- Tokens live in `src/omni/ui/tokens/`; `theme.stylesheet()` stays byte-identical
  (light `595ca8d9…b54e6`, dark `c5aaa194…e1c5`).
- `token_lint.ALLOWED` holds the stylesheet templates only (`theme.py`,
  `components/qss.py`) plus the token modules.
- Fonts: six IBM Plex files + two OFL texts in `src/omni/ui/fonts/`,
  documented in `docs/sources/fonts-ibm-plex.md`; registered by
  `omni/ui/fonts.py` from `app.create_app`.

## 13B-2 notes

- `components/` is additive; `omni.viz`, `omni.lineage`, `ChartSpec`,
  `RenderResult.boxes`, `DESIGN_VERSION` and `MainWindow`'s signature are untouched.
- `component_stylesheet(theme)` is applied after `stylesheet(theme)` in
  `apply_theme`, which now refuses an unknown theme name.
- `NumericDelegate` turns on `QFont.Tag("tnum")` for numeric cells.
- Gallery screenshots: `/downloads/13b2-gallery-{light,dark,high_contrast}.png`.

## Next

13B-3: build the shell on top of these components, injecting the non-Qt
services through `app.py` with optional keyword parameters.

## 13B-3 notes

- `omni/ui/shell/` holds home, palette, search, breadcrumbs, job centre,
  notification centre and the `Shell` controller that installs them on a
  window it is given.
- `MainWindow(..., with_shell=False, templates=None)`; `app.main_window`
  defaults `with_shell=True`. A window without a shell is unchanged.
- The full suite now runs longer than the 120 s call limit, so it is measured
  in three parts: `test_[a-h]*`, `test_ui_*`, and the rest of `test_[i-z]*`.

## 13B-4 notes

- `omni/templates/` is a new non-Qt package (design JSON at `DESIGN_VERSION`
  1, five templates, five personas). It is declared at layer 4 in
  `tests/test_architecture.py`, beside `viz`, and imports no Qt and no `omni.ui`.
- `omni/ui/shell/templates_gallery.py` draws whatever payloads it is handed,
  so `omni.ui` still imports only `omni.viz` and `omni.lineage`.
- `app.main_window(..., templates=[...])` injects the library from outside the
  UI layer: whoever launches the app calls `omni.templates.as_payload()` and
  passes it in. `scripts/ui_screens.py` keeps `with_shell=False` so the phase 13
  screenshots stay reproducible; 13B-9 adds the shell screenshots.

## 13B-5 notes

- `omni/imports/` reads a file's shape (csv, tsv, xlsx, parquet), sniffs the
  delimiter, counts rows without loading, and loads it onto a duckdb
  connection. Declared at layer 4 beside the readers; no Qt, no `omni.ui`.
- `omni/ui/shell/import_screen.py` draws a preview it is handed and emits
  `import_requested(path, table_name)`; the reader is injected as a callable
  through `app.main_window(..., previewer=...)`.
- The import tab is part of the shell, so it exists whenever the shell does.

## 13B-6 notes (in progress)

- `omni/samples/` (layer 4): three deterministic projects (ledger 36 rows,
  sales 24, stock 20), `materialise()` writes them as UTF-8 CSV that
  `omni.imports.preview` reads back cleanly. 10 tests.
- `omni/ui/shell/onboarding.py`: `OnboardingWizard` with four steps
  (welcome, persona, sample project, ready), refusing to pass the persona step
  unanswered and announcing `(persona, project_id)`. 6 tests.
- Left: the guided tour, and wiring the sample projects + wizard into the home
  screen and the shell.

## 13B-5 (corrected) — every file kind opens from the import service

The import service now delegates to the engine each phase already delivered:
`omni.ingest.streaming` for text (opt-in, `stream=True`), DuckDB's own reader
for the default text path, `omni.ingest` for workbooks, `omni.extract.pdf` for
PDF, `omni.readers` for Word/PowerPoint/mail, `omni.readers.structured` for
JSON, and the read-only SQLite connector for databases. Excel row counts come
from a single read-only `openpyxl` pass, not from loading the workbook.

Measured on the build box (Linux, 2 GB, offscreen):

| Case | Before | After |
| --- | --- | --- |
| CSV 5,000,000 rows (307 MB) | 4.76 s / 1,689 MB peak | 4.93 s / 721 MB peak |
| xlsx 50,000 row preview | 3.25 s / 184 MB peak | 2.73 s / 122 MB peak |
| `stream=True` path (Phase 3 engine) | — | 62.10 s / 883 MB peak |

Not tested: a real `.xls`, `.xlsb`, `.ods` or `.msg` file (no writer for those
formats in the build box). The suffix mapping and the plan are tested; the
readers themselves are covered by `tests/test_ingest_corpus.py` and
`tests/test_msg.py`.

## 13B-7 — trust UX

`src/omni/trust/` (no Qt) names what a number is — fact, computed, suggestion,
or unknown — and carries a `Confidence` that is either a real engine score or
explicitly absent. `src/omni/ui/shell/trust.py` paints it: `KindPill`,
`ConfidenceBadge`, `ProvenancePopover`, `TrustLegend`, plus the «مصدر الرقم»
dock and `Ctrl+Shift+P`. The review queue gained a confidence slot
(`set_review_confidence`) that stays at «بدون درجة ثقة» until a real engine
supplies a score; nothing invents one.

## 13B-8 notes

- One catalog: `src/omni/branding/strings/{ar,en}.json`, 99 keys each, kept at
  the same size by `catalog.missing_keys` in the tests. `t()` raises on an
  unknown key and on a template asked for one value too few, so a missing word
  fails the suite instead of showing a blank label.
- Every label in `omni/ui/shell/` comes from the catalog now (116 sites in 11
  modules). `tests/test_i18n.py` scans the package with `ast` and fails if any
  Arabic literal survives in the code.
- `omni/branding/rtl.py` holds the mirroring rules as data: which icon names
  mean a direction, the category order of a chart, and where a categorical axis
  starts. `omni/ui/brand.py` paints them: application name, layout direction,
  the accent rules appended to the stylesheet, and flipped pixmaps.
- `main_window(..., brand=None)` is an optional keyword, so the frozen
  signature is unchanged.

### Open items recorded for later phases

- **Chart mirroring turned out to be in the drawing path already.** Verified
  on real charts in 13B-9: `omni/viz/render.py` inverts the category axis for
  `column`, `bar`, `line`, `area`, `point`, `waterfall` and `pareto` when
  `theme.direction` is `rtl`, and the designer's preview builds `Theme()`,
  whose default direction is `rtl`. So nothing had to be wired; what was
  missing was proof. `tests/test_chart_direction.py` pins the four marks a
  reader scans, the English order on the same rows, the horizontal bar's
  value-axis flip (its category rows stay put), and the default direction the
  preview relies on, all read back from `RenderResult.boxes` on rendered
  charts. Evidence: `docs/evidence/chart-mirroring-before-ltr.png` and
  `-after-rtl.png`, the same four branches and figures drawn both ways.
- **Screens from before 13B keep their inline Arabic.** Converting six
  delivered modules is a change to working code with no gain for an Arabic
  user. Decision (parent, 2:19 PM): recorded as technical debt for a future
  English interface, closed, not reopened on our own.
- There is no icon library in the project, so `mirrored_icon` is exercised on
  pixmaps built in the tests rather than on shipped icons.

### Debt: mypy strict in delivered modules

Recorded 8 Dec, when the CI type gate ran for the first time. Six modules
delivered before 13B carry 25 errors that strict mode had never reported,
because the format gate failed ahead of the type gate on every run since the
project started:

| Module | Errors |
| --- | --- |
| `omni/ui/designer.py` | 10 |
| `omni/ui/window.py` | 8 |
| `omni/ui/grid.py` | 4 |
| `omni/viz/render.py` | 1 |
| `omni/ui/inspector.py` | 1 |
| `omni/ui/components/table.py` | 1 |

They are listed in `pyproject.toml` under `[[tool.mypy.overrides]]` with
`ignore_errors`, so the gate runs for everything else from today. The list may
only shrink; it is a work item after 13B-9, not part of it.

## 13B-9 notes

- `omni/commercial/licence.py`: a trial and a licence are one signed local file.
  The signature is a local checksum and the module says so; it protects nothing
  and pretends to protect nothing.
- `omni/commercial/support.py`: a bundle of version, platform, licence state and
  the tail of the logs the caller names. No workbook, no ledger, no file opened.
- `omni/commercial/updates.py`: the update notice is read from a manifest a
  person brings to the machine. A version that is not dotted numbers is refused
  rather than guessed.
- `omni/commercial/demo.py` + `omni/samples/demo.py`: a demonstration writes
  `demo-session.json` beside its sample data, and the shell shows a banner from
  it on every tab, so a screen shown to someone cannot pass for their own work.
  `omni-desktop --demo` opens one.
- `scripts/capture_shell.py`: real grabs of the home screen, the command palette
  and the notification centre in the three themes; `tests/test_ui_screenshots.py`
  opens each file and checks it is a PNG with bytes in it.
