# MERGE-MANIFEST

How this tree was built, so anyone can rebuild it and check the result.
Written 9 December 2026 by the merge engineer.

## Base

| item | value |
| --- | --- |
| archive | `omnianalyzer-src-4ab6e47-freeze.zip` |
| archive sha256 | `6d2eb4cb16336009958002c6c8fcb5f811cd64a29473a05d61a8b36e3d6fe554` |
| HEAD inside the archive | `4ab6e47e128c6b9b71fa274280c0585b0b119acf` (`4ab6e47`) |
| entries | 1014 files, 19,119,250 bytes uncompressed |
| `COMMIT` file | says the same sha and `tree: 207805526c75f4dc8af362b598aaf3726939a51b`, cut 2026-12-09T17:57:39Z |

Removed from the tree before the first commit, moved aside rather than deleted:

- `.coverage` (a coverage database is output, not source)
- `rust/omni_dedup/target/` (7 files: `libomni_dedup.so`, `libomni_dedup.d`, three cargo locks, `CACHEDIR.TAG`, `.rustc_info.json`)

Two lines were added to `.gitignore` for those paths (`rust/omni_dedup/target/`, `.coverage`); the shipped `.gitignore` only covered `rust/target/`.

The `COMMIT` file in the root still describes the base archive (`4ab6e47`); this tree is that base plus the eight patches and the two merge commits listed below.

## Patches, in the order they were applied

Every patch passed `git apply --check` on the clean base and then `git apply`, and each landed as its own commit, so any one of them can be reverted alone.

| # | patch | sha256 | result |
| --- | --- | --- | --- |
| 1 | `measure-baseline-3b026d2.patch` | `b95c065bd14373025fa7e8c050e1feddb93d8ab0ccafd09aab2f4f6cae3f6b5a` | clean |
| 2 | `image-open-path-3b026d2.patch` | `345a2b81093917cd519ede02f2f5005e1101b232839ffca7fdebbd276c8d7705` | clean |
| 3 | `encoding-warning-3b026d2.patch` | `75c0cc4692e20dd0ae71e80f83d7fdb50394a81a2696c4cb6b398513b69a6230` | clean |
| 4 | `fuzz-child-fixture-order-3b026d2.patch` | `3cf753c037d136b2fdd5bdf57652a1c110048cd1b45366c31bcbcca800d0f122` | clean |
| 5 | `df11-blank-rows-3b026d2.patch` | `dbc8f384b505b2c0dc74a3071fcce880984625bcbea1463d9fb2b081e8183e43` | clean (see the contract change below) |
| 6 | `df10-typed-refusals-3b026d2.patch` | `aa91002d7d5026edd85264f92492c559bcdbf121f1e36bf5c8a02b21d7ccb2c0` | clean |
| 7 | `df09-lying-archive-3b026d2.patch` | `912faaac0c9a85e0096b5e20f07fedf8ba473b28288e8e8d7da071ef251b8cfc` | clean |
| 8 | `df07-pdf-counters-sql-3b026d2.patch` | `1832058846f81af31436ca7ce71d401805c4619f34a70509c0afc285a4a3f3a3` | clean |

Two merge commits sit on top of the eight:

- `5c6a2e8` - contract change of 9 December: `preview` is a gate, so a coded `OmniValueError` refusal is part of the contract. `tests/test_fuzz_budget.py::test_preview_never_raises_on_hostile_input` now accepts a coded refusal (code `OMNI-*`, non-empty Arabic message, `blank_lines_only` must be `OMNI-IO-011`) and still fails on any other exception. The same commit fixes `F821 Undefined name 'Final'` introduced by patch 2.
- `e477e17` - the 34 `ruff check src tests` findings cleared. Long `raise OmniValueError(...)` calls were split at argument boundaries; the set of 94 Arabic message strings in `src/omni/imports/service.py` is byte-identical before and after (checked by comparing the extracted literals). The remaining findings carry `# noqa: CODE  # reason`.

`ruff check src tests` on this tree: **All checks passed** (ruff 0.17.6).

## Environment the numbers were measured in

- Python 3.12.16 (installed with `uv`; the project requires >= 3.12 and the host had 3.10)
- `uv pip install -e ".[dev]"`, plus **PySide6 installed by hand** - 16 UI test modules fail collection without it
- `QT_QPA_PLATFORM=offscreen` (no display on the machine), `MPLBACKEND=Agg`
- **No `TESSDATA_PREFIX`** - the host Tesseract has English data only
- one CPU (`nproc` = 1), so the suite was run in file batches of ~110 tests

## The four tests that differ from the patch owner's environment

All four are OCR-dependent and are the whole difference between this machine's counts and the owner's:

1. `tests/test_extract_pipeline.py::test_scanned_english_invoice_reads_through_ocr` - skipped here ("Arabic tesseract data is absent").
2. `tests/fuzz/test_image_open_path.py::test_a_png_opens_and_returns_lines` - fails here.
3. `tests/fuzz/test_image_open_path.py::test_a_png_imports_as_a_table` - fails here.
4. `tests/test_extract_pipeline.py::test_unruled_table_is_detected_without_rules` - fails here at every commit, base included.

With `ara.traineddata` + `eng.traineddata` (tessdata_fast) placed in `/tmp/tessdata`, the skip turns into a different failure (`test_scanned_english_invoice_reads_through_ocr`), so this host's Tesseract data is not equivalent to the owner's. Not fixed here on purpose.

## Named-subset table (the patch owner's table, re-measured)

Subset: `tests/fuzz`, `tests/test_imports.py`, `tests/test_imports_generality.py`, `tests/test_extract_pipeline.py`, `tests/test_plugins_extensions.py`, `tests/test_hostile_files_all_parsers.py`, plus `tests/test_hostile_reader_refusals.py` from patch 8 on. Measured on `3b026d2` + the eight patches, in this environment.

| commit | patch | here | owner |
| --- | --- | --- | --- |
| `596952d` | base `3b026d2` | 423 passed / 3 failed / 1 skipped | 424 / 3 |
| `fa92b84` | 1 measure-baseline | 425 / 1 / 1 | 426 / 1 |
| `bc167fa` | 2 image-open-path | 428 / 3 / 1 | 431 / 1 |
| `b46231d` | 3 encoding-warning | 436 / 3 / 1 | 439 / 1 |
| `59dfc0c` | 4 fixture-order | 436 / 3 / 1 | 440 / 0 |
| `37e5b5f` | 5 df11 | 440 / 3 / 1 | 444 |
| `fafd2d9` | 6 df10 | 447 / 3 / 1 | 451 |
| `bcdffdd` | 7 df09 | 451 / 3 / 1 | 455 |
| `47a0b56` | 8 df07 | 474 / 3 / 1 (478 collected) | 478 / 0 / 0 |

The gap is the four OCR tests above and nothing else. Two measurements worth recording:

- Patch 1 removes the two `test_hostile_files_all_parsers` failures (3 failed -> 1 failed). It is a correctness fix, not a speed fix: `tests/test_extract_isolation.py` takes 87.07 s on the base and 87.04 s after, so the 87 seconds are still unexplained and are an open performance item.
- Patch 4 changes nothing measurable here: `tests/fuzz/test_fuzz_isolation.py` is 6 tests and all 6 pass on the base in 9 s, so the fixture-ordering bug it fixes does not reproduce on this machine.

## Full suite on the merged tree

`pytest -q` over the whole repo: **4310 of 4311 tests measured, 4267 passed / 10 failed / 33 skipped**.

`tests/test_ui_benchmark.py` is the one file not measured (a benchmark that does not finish inside the batch window on one CPU).

The 10 failures split into two groups, and the merge adds none:

Pre-existing on the base `4ab6e47` with no patches applied (7):

1. `tests/test_packaging_datas.py:52` - `AssertionError: data directories the build never copies: ['omni/assurance/data']`
2. `tests/test_startup_imports.py:72` - `assert {'omni.assura...loader'", ...} == {}`
3. `tests/test_startup_imports.py:78` - same set, without the optional libraries
4. `tests/test_ui_access.py:61` - `AssertionError: assert ['SearchBox'] == []`
5. `tests/test_ui_b_theme.py:230` - `AssertionError: ['الصفوف المحمّلة', 'ملاحظات الفحص']`
6. `tests/test_ui_screenshots.py::test_every_theme_yields_three_readable_screens`
7. `tests/test_viz_render.py:314` - `Failed: DID NOT RAISE <class 'ValueError'>`

**1, 2 and 3 break the build**: the packaging test names a data directory the build never copies, and the startup tests name modules that do not import. No Windows exe can be produced from this tree until those three are fixed.

OCR environment (3): the two `test_image_open_path` cases and `test_unruled_table_is_detected_without_rules`, as described above.

The 33 skips are environment skips (missing optional OCR/desktop pieces), not passes.

---

# الشجرة `win-fixes-2` (9 ديسمبر 2026، بعد `ade8155`)

كل اللي فوق ده يخص دمج `4ab6e47`. القسم ده يخص الشجرة اللي اتبنت على **`ade8155`**
(أساس `aee0933`) والفرع `win-fixes-2`.

## الكوميتات

| # | commit | إيه اللي عمله |
| --- | --- | --- |
| 1 | `c8122d9` | مفيش رقم مزيف على أي شاشة: اللوحات والبطاقات والشرائط |
| 2 | `842ad74` | الشاشة الرئيسية بتاخد بياناتها من الجدول المفتوح |
| 3 | `ed423db` | نصوص الضمان (المرسوم والجريدة والأعياد) بتتدخل البناء |
| 4 | `3609298` | أدوات الفحص: `audit_screens.py` + خط أساس |
| 5 | `5316cb4` | الثيم الثالث (`high_contrast`) خرج من السطح المعروض |
| 6 | `7b02716` | عقد `identifier`: اقتباس بدل رفض (انظر «تغيير عقد» تحت) |
| 7 | `8b43576` | ارتفاع الصفوف: `setMinimumSectionSize` قبل `setDefaultSectionSize` |
| 8 | `580ea5b` | `--file`/`--demo` بيمرّوا على مسار التحميل الحقيقي |
| 9 | `28e3c30` | الأرقام المحاسبية: مسح واحد، وقرار «الكل أو لا شيء» لكل عمود |
| 10 | `52e1d83` | `retype_parquet()` + `_quote()` لأسماء الأعمدة العربية |
| 11 | `946d9a9` | CLI: `physical_rows`، و`ingest` بلا جداول = خروج 1 |
| 12 | `ab24b26` | اختبارات الأرقام المحاسبية + الشاشات |
| 13 | `517d1b4` | إصلاحات CLI والورقة |
| 14 | `1f83669` | **ملف المشروع**: حفظ/فتح + فحص الهاش + سؤالين عند التغيير |
| 15 | `ce7c2bf` | أرقام السايدبار المزيفة اتشالت + كروت القوالب |
| 16 | `1ed561a` | اختبار التقرير على `examples/sales.csv` |
| 17 | `7dd8469` | جولة الأرقام: `audit_numbers.py` + أصفار شاشة الفحص |
| 18 | `794ab78` | `omni.ui.views` في `packaging/omnianalyzer.spec` |
| 19 | `f5d1ea5` | شاشتا الاتصالات والترخيص خرجوا لـ`design/reference/` |
| 20 | `bafde74` | `scripts/run_suite.py` + `suite-status.json` + إصلاح `test_startup_imports` |

## تغيير عقد مكتوب

- **`omni.viz.aggregate.identifier`**: الاسم الغريب (مسافة، `;`، `"`، يبدأ برقم)
  **بيتقتبس** بدل ما يترفض؛ المرفوض هو النص الفاضي بس. السلوك ده كان موجود في
  الكود على `ade8155` (`src/omni/viz/aggregate.py` ما اتغيّرش من `aee0933`)،
  والتست القديم `test_identifier_accepts_arabic_and_refuses_syntax` كان بيتوقع
  الرفض، فاتحدّث في `7b02716` والسبب مكتوب في docstring التست. السبب: ملف مش
  بيفتح أسوأ من خلية غريبة، والاقتباس بيتضاعف جوّه العلامات فمستحيل يتحوّل لـSQL.
- **`tests/test_startup_imports.py`**: بقى بيحط `src` على `PYTHONPATH`. قبل كده
  كان بيستورد `omni` المنصّبة في بيئة المفسّر، فأي موديول جديد في الشجرة كان
  بيتقال عليه «مش موجود» من اختبار ما بصّش على الشجرة. اتصلح في `bafde74`.
- **`tests/test_architecture.py`**: عدد الحالات نقص 2 لأن `omni.ui.views` بقى فيه
  ملف واحد بعد نقل الشاشتين، والاختبار parametrized على الباكدجات.

## مصالحة عدد الاختبارات (بالاسم)

| البند | العدد |
| --- | --- |
| القديم (ade8155) مجمَّع | **4311** |
| اتشال: `tests/test_ui_connections.py` | −12 |
| اتشال: `tests/test_ui_license.py` | −19 |
| اتضاف: `test_project_file` | +12 |
| اتضاف: `test_ui_nav_entries` | +6 |
| اتضاف: `test_imports_accounting_numbers` | +4 |
| اتضاف: `test_no_invented_figures` | +4 |
| اتضاف: `test_audit_numbers` | +3 |
| اتضاف: `test_screen_audit` | +3 |
| اتضاف: `test_template_cards` | +3 |
| اتضاف: `test_ui_failure_messages` | +3 |
| اتضاف: `test_designer_axis` | +2 |
| اتضاف: `test_assurance_screen_words` | +1 |
| تغيّر عددًا: `test_architecture` −2، `test_desktop` +3، `test_report_build` +1 | +2 |
| **الجديد المجمَّع** | **4323** |

الاختبارات الـ31 المتشالة اتنقلت مع الشاشتين لـ`design/reference/views/tests/`
وبتشتغل يدوي (31 passed)، ومش في `testpaths`.

## السويت على الشجرة دي

`suite-status.json` (منتج `scripts/run_suite.py`، على `bafde74`):

```
collected 4323 · passed 4295 · failed 0 · error 0 · skipped 28 · xfailed 0 · xpassed 0
reconciles: true   (مجموع الخانات = collected بالظبط)
```

- الـ28 المتخطّين كلهم `tests/test_connectors_integration.py` (postgres/mysql/
  sqlserver/oracle): **محتاجين قاعدة بيانات حقيقية مش موجودة في بيئة التشغيل**.
- الشرائح 18–20 (أثقل ملفات الواجهة) اشتغلت ملف-ملف: 39 ملف، كلهم 0 فشل.

## الاختبارات اللي كانت حمر واتصلحت

| الاختبار | الحالة على ade8155 | إيه اللي كان |
| --- | --- | --- |
| `test_ui_b_theme::test_the_shell_fills_the_kpis_from_the_open_dataset` | FAILED | بطاقات الشاشة الرئيسية مش بتتغذى |
| `test_packaging_datas::test_every_data_directory_is_copied_into_the_build` | FAILED | `omni/assurance/data` مش في البناء |
| `test_packaging_covers_every_package::test_every_package_reaches_the_build` | FAILED | `omni.ui.views` خرج من الاستيراد |
| `test_viz_render::test_identifier_accepts_arabic_and_refuses_syntax` | FAILED | تست قديم بيتوقع عقد قديم |
| `test_i18n::test_shell_strings_all_come_from_the_catalog` | FAILED | نصوص عربية حرفية في الشيل |
| `test_ui_screenshots` | FAILED | فجوة 38 توكن |
| `test_startup_imports` (×2) | FAILED | بيستورد النسخة المنصّبة مش الشجرة |

## `design/reference/`

الشاشتين ووِدجتسهم واختباراتهم بره `src/omni`، بره `testpaths`، بره الـspec.
اقرأ `design/reference/README.md` قبل أي استخدام.

## COMMIT (for the archive that ships)

| what | value |
| --- | --- |
| measured commit (the suite number in `suite-status.json`) | `bafde74dfecdf3a780f0cce643182d99dcf6e664` |
| the archive's own HEAD | written into the `COMMIT` file at the root of the archive when it was cut, in full |

The `COMMIT` file cannot contain the hash of the commit it is committed in, so it
is written at packaging time: the archive is cut from the commit, the commit's full
hash and tree are then written into `COMMIT`, and the file is added to the archive
without changing the commit. Everything in the archive except `COMMIT` is exactly
that commit. The commit after `bafde74` changes only documentation and the status
file, so the measured number belongs to the code that ships.

## P0 — the built application closed on every file (frozen parser child)

**What broke.** In a frozen build `sys.executable` is the application itself, and
`readers/isolate.py` started the parser child with `[sys.executable, "-m", WORKER_MODULE]`.
A windowed exe has no `-m`, so the child died in argument parsing:
`omni-desktop: error: unrecognized arguments: -m omni.readers.worker`, and every file
open raised `OMNI-IO-010` before the window appeared.

**Why 4,323 green tests missed it.** `isolate.run()` forks when `os.fork` exists and only
spawns otherwise. The suite runs on Linux, so it always forked: the one path a Windows
build takes, `_spawned`, was executed by no test at all, and the built artifact was never
run by the suite.

**What changed.**

| File | Change |
| --- | --- |
| `src/omni/readers/isolate.py` | `PARSER_WORKER_FLAG = "--omni-parser-worker"` and `command()`: frozen builds ask the exe itself, source runs keep `python -m omni.readers.worker`. `_spawned` uses `command()`. |
| `src/omni/launcher.py` (new) | The frozen entry point. Answers the flag before `omni.desktop` (and Qt) is imported, and gives a windowed child real stdin/stdout when Python left them unset. |
| `packaging/omnianalyzer.spec` | The build entry is `launcher.py`; `omni.launcher` and `omni.readers.worker` are named in `hiddenimports`. |
| `src/omni/desktop.py` | `main(argv)` answers the flag too; `--check` prints `commercial=` and `licence=` (both were computed and never printed); a deliberate `OmniError` prints one Arabic line `خطأ: <message> (<code>)` and the traceback goes to the startup log instead of the console. |
| `scripts/gate_built_exe.py` (new) | The build gate: runs the artifact on a real file with `--check` and requires exit 0, the summary line, `commercial=`/`licence=`, `window-title=` in the log, no failure line, the file's name in the summary, and a parser child that reads the file through the flag. |

**Contract changes.** (1) The packaged entry point moved from `omni/desktop.py` to
`omni/launcher.py`; `python -m omni.desktop` still opens the window, so the source
contract is unchanged. (2) `--check` prints one extra line, `commercial=... licence=...`;
the first line is byte-identical, so anything parsing it is unaffected. (3) A deliberate
`OmniError` at startup no longer prints a Python traceback to the console: one Arabic
line, traceback to `startup.log`. Nothing was deleted.

**Proof.** `tests/test_reader_isolation_frozen.py`, 8 tests. All 8 fail on the tree
before this commit (`git worktree` at `a2708ae`, `8 failed in 2.29s`) and pass after.
They include a real process started with the flag, and a shim that reproduces the built
app's refusal of `-m` end to end through `_spawned`.

