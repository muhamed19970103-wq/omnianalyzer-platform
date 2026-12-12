# Open defects

Defects the product ships with today. Each entry names where it lives, what it
does, and what "fixed" means. A defect leaves this file when the fix lands, and
its test arrives with the fix: red before, green after.

This is not the fuzz registries. `OPEN_DEFECTS` in
`tests/fuzz/test_fuzz_hypothesis.py` and `KNOWN_DEFECTS` in
`tests/fuzz/test_fuzz_parsers.py` are keyed by reader and cover hostile-input
readers only.

---

## DEC-01 — نص المستخدم بيترسم زي ما كتبه: اللي بنحوّله لاتيني هو اللي البرنامج بيولّده

The charts and the tables show latin digits (`2026`, `1,250.00`). That change is
to what **the program generates**: axis labels, value labels, legends, the source
line, counters, the table footer, table cells.

Text the user writes is his, and it is drawn exactly as he wrote it. A chart title
he typed with `٢٠٢٦` keeps `٢٠٢٦`. Folding his characters would be the same mistake
as rewriting his words inside a message.

**Consequence:** `tests/test_no_arabic_indic_digits_in_charts.py` reads the text the
renderer puts on the canvas for marks built from the app's own fixtures. It does not
police a title the user typed, and it must not be extended to: a red there has to
mean the program's own formatting, not the user's words.

**Decided:** 11 December 2026: «ماتغيّرش نص
المستخدم... اللي بيتحوّل للاتيني هو اللي البرنامج بيولّده».

---

## Gate numbers: the number, the command, the tool version, the date

Every number quoted in a comment or a record in this repository appears here with
the command that produced it. A number without those three is a claim someone has
to reproduce from memory. The rule came from DF-20, where 117 and 44 were the same
debt under two versions of the same tool.

One row per step of `.github/workflows/pr-checks.yml`, in the order the runner runs
them, with the last real number each step produced. "Last green" means the most
recent run in which that step actually executed; a step skipped because an earlier
one failed has no number from that run, and saying it does would be the false green
this table exists to prevent.

| Step | Last real result | Command | Tool | Date and run |
| --- | --- | --- | --- | --- |
| 1. Set up job | success | runner | ubuntu-latest | 2026-12-11, 48671687573 |
| 2. actions/checkout@v4 | success | `checkout` with `fetch-depth: 0` | action v4 | 2026-12-11, 48671687573 |
| 3. actions/setup-python@v5 | success | Python 3.12 | action v5 | 2026-12-11, 48671687573 |
| 4. Install | success, 42 s | `pip install -e .[dev]` plus the pinned tool set | pip | 2026-12-11, 48671687573 |
| 5. System libraries Qt loads when it imports | success, 14 s | `apt-get install` the Qt runtime libraries | apt | 2026-12-11, 48671687573 |
| 6. Lint (ruff) | All checks passed | `python -m ruff check src tests scripts` | ruff 0.17.6 (pinned in `pyproject.toml`) | 2026-12-11, 48671687573 |
| 7. Format check (ruff, changed files only) | **failed** on `dcea7fb` and `a272cbb`; fixed in `bcd16fc`, run 48672439011 | `python -m ruff format --check <changed files>` | ruff 0.17.6 | 2026-12-11 |
| 8. Types (mypy strict, changed source files only) | `Success: no issues found in 63 source files` | `python -m mypy --follow-imports=silent <changed src files>` | mypy 2.4.1 (pinned) | 2026-12-11, 48668131657 |
| 9. Architecture and design tokens | 415 tests passed (that run's tree) | `python -m pytest -q tests/test_architecture.py tests/test_theme_contract.py` | pytest, PySide6 6.12.1 | 2026-12-11, 48671054795 |
| 10. Tests (bounded) | `1 failed, 5245 passed, 50 skipped, 9 deselected, 1 xfailed in 1338.19s (0:22:18)`, one worker, before xdist | `python -m pytest -q -n auto tests` | pytest with pytest-xdist on ubuntu-latest | 2026-12-10, 48663022501 (`0809c63`) |
| 10. Tests, with `-n auto` | not measured yet: the runs that reached this step were cancelled at 153 s or stopped at step 7 before it ran | `python -m pytest -q -n auto tests` | pytest + pytest-xdist | 2026-12-11 |
| 19. Post actions/setup-python@v5 | skipped | post step | action v5 | 2026-12-11, 48671687573 |
| 20. Post actions/checkout@v4 | success | post step | action v4 | 2026-12-11, 48671687573 |

Numbers that are not a workflow step, kept here because the same rule applies:

| What | Number | Command | Tool | Date |
| --- | --- | --- | --- | --- |
| Type errors, whole tree (DF-20) | 44 errors in 15 files, 414 files checked | `python -m mypy` (project config: `strict = true`, six modules excluded there) | mypy 2.4.1 | 2026-12-11 |
| Arabic OCR read-back (DF-08) | 2 of 12 numbers (0.167) at 300 dpi | `tesseract ara+eng` on page 4 of `docs/sources/eg-income-tax-law-151-2026-ar.pdf` | tesseract with ara+eng data | 2026-12-10 |
| Dashboards screen memory (DF-18) | +0.0 MB with the deferred-delete flush, 0 of 200 screens alive | the probe recorded in the DF-18 entry | PySide6 6.12.1, `QT_QPA_PLATFORM=offscreen` | 2026-12-11, this 2 GB box |

---

## ACC-01 — Part-period depreciation is not defined, so the engine refuses it

**Where:** `config/packs/accounting-eg-2026.json` (`open_questions_ar`) and
`src/omni/fiscal/depreciation.py` (`depreciate` takes one full tax period).

**What it does:** article 25 of Income Tax Law 91 of 2005 says each rate applies
"for each tax period". The stored text (the Ministry of Finance English
translation) has no rule for an asset held part of a period, so the pack has no
time-apportioned figure and the engine offers no part-period call. A user with a
mid-year purchase or disposal gets no computed number, not a guessed one.

**What "fixed" means:** an official text (the Arabic law or the executive
regulations, neither stored) states the part-period rule; it is stored with its
hash, added to the pack as a dated field with its source, and a test computes a
mid-year asset against that text. Until then the item stays «لم يُختبر».

**Also not tested (same entry):** the article 25-27 figures are tested against
arithmetic on the pack's own rates. The stored law gives no worked examples
(checked 2026-12-10: no example in articles 23-27), so there is no reference
asset from the text to test against; every result on a real client's assets is
«لم يُختبر».

**Recorded:** 2026-12-10. Target: v0.1.6.

## DF-07 — Storage is not encrypted at rest, and the key sits beside the data

One defect in two parts. Fixing (a) alone makes the screen say "encrypted"
while the data is still unprotected, which is worse than silence. Both parts
close together.

### (a) `omni store put` writes the object in plaintext

**Where:** `src/omni/cli/main.py:284-294` builds `ContentAddressedStore(root)`
with no key.

**What it does:** a value written through `omni store put` lands in
`.omni-store/objects/…` as plaintext, and the command's own result reports
`"encrypted": false, "key_id": null`. Measured 2026-12-10: a marker string
written this way was found verbatim in the stored object's raw bytes.

### (b) The project key is stored next to the data it protects

**Where:** `src/omni/storage/project.py:219-222` saves the key to
`<project>/keys/project.key`, inside the project directory.

**What it does:** anyone who copies the project folder copies the key and the
ciphertext together, so even an encrypting `put` would protect nothing.

### What "fixed" means

1. Stored bytes never contain the value as text, and the result reports
   `encrypted: true` with a key id.
2. The key is not beside the data: it is held by DPAPI under the user's Windows
   account, or by a passphrase, and a printed recovery key exists for the case
   where the account or machine is lost.
3. The interface states the truth in both cases: encrypted, or
   **«التخزين غير مشفّر»** in plain words. It never says "encrypted" while (b)
   is still open.

**Visible to the user:** yes. Until this is fixed the interface says
«التخزين غير مشفّر». Silence is not an option.

**Recorded:** 2026-12-10.

---

## DF-08 — Arabic OCR does not read Eastern-Arabic numerals back

**Where:** `src/omni/extract/ocr.py`, the OCR path a scanned Arabic page goes
through.

**Diagnosed 2026-12-11 — the engine has no digits to read.** The tesseract model's
`unicharset` carries 85 characters, and of the Eastern-Arabic digits it holds only `٠` and `١`;
`٢٣٤٥٦٧٨٩` are not in the model at all, so no dpi, page-segmentation mode or `ara_best` variant can
return them. This is a property of the shipped model, not of our call into it.

**The earlier measurement was wrong as well:** its ground truth came from `get_text()`, whose lines
are in reversed display order for this page, so some of the "2 of 12" were matching the wrong run.
The recall figures below are the ones to quote; the engine gap above is the fact to record.

**What it does:** on page 4 of `docs/sources/eg-income-tax-law-151-2026-ar.pdf`
the words come back mostly intact and the numbers do not.

| engine | dpi | words read | numbers read |
| --- | --- | --- | --- |
| tesseract `ara+eng` | 300 | 133 / 168 (0.792) | 2 / 12 (0.167) |
| tesseract `ara_best` | 300 | same | 2 / 12 (0.167) |
| PaddleOCR | 150 | — | 3 / 12 (0.25) |
| PaddleOCR | 200 | — | 2 / 12 (0.167) |
| PaddleOCR | 300 | killed, out of memory on a 2 GB box | — |

**v0.1.6 recheck:** same public PDF, page 4, same 12 distinct numeric runs
from the PDF text layer. Recall measures exact matches after digit folding,
not whether OCR attempted to read a number.

| variant | dpi | number recall |
| --- | --- | --- |
| Tesseract `ara+eng`, default preprocessing | 300 | 1 / 12 (0.083) |
| Tesseract `ara` only, default preprocessing | 300 | 1 / 12 (0.083) |
| Either language, plus number-box retry, `psm 7` or `8` and Eastern-Arabic digit whitelist | 300 | 1 / 12 (0.083) in each trial |
| Either language, only deskew disabled (default applied 0°) | 300 | 1 / 12 (0.083) |
| Either language, only denoise disabled, or both disabled | 300 | 2 / 12 (0.167) |
| PaddleOCR | 300 | No result; process killed (exit 137) on a ~2 GiB Linux host |
| PaddleOCR | 200 | 2 / 12 (0.167); mean recognition confidence 0.9266; inference 12.94 s |
| PaddleOCR | 150 | 3 / 12 (0.250); mean recognition confidence 0.9286; inference 10.56 s |

Tesseract first pass: `psm 6`, `tessdata_fast` Arabic, OpenCV headless 5.1.0;
Tesseract retry: 2× crops with white margin, keeping the original when a crop
returned no digits. Turning off denoise also increased spurious distinct
numbers (7 to 9 with `ara+eng`), so defaults were not changed. Three engines and three resolutions land on the same wall, so this is not a
model setting that is one flag away.

The cause of the
difference from the earlier baseline was not verified.

PaddleOCR 3.8.0, PaddlePaddle 3.3.1, PaddleX 3.8.0: CPU, `PP-OCRv5_mobile_det`
and `arabic_PP-OCRv5_mobile_rec`, orientation/unwarping/MKLDNN disabled. This is
a local benchmark, not a packaging change. The packaged 2.x extra and Windows
were not tested in this recheck.

**v0.1.6 safeguard:** the extraction report warns on every OCR page that
numbers may be wrong or missing, even if confidence is high. Numeric fields
from OCR go to review; expected but missing fields stay missing, with no
replacement guessed. The image import screen warns even when no lines are
recognized. This protects the reader; it does not improve OCR accuracy.

**The test:** `tests/test_extract_pipeline.py::test_arabic_page_numbers_read_back`
carries `xfail(strict=True)` with these numbers in its reason and names this
entry. The measurement stays visible and a regression still turns the run red.

**What "fixed" means:** the numbers on that page read back at a rate a person
would accept, the `xfail` marker is removed, and this entry goes with it.

**Recorded:** 2026-12-10.

**2026-12-11 — where the failure actually is.** Measured on
`docs/sources/eg-income-tax-law-151-2026-ar.pdf`, pages 4-7, with the numeric runs
taken from each page's own text layer (distinct runs, folded to ASCII, exact match
after folding). Reproduce with
`python scripts/measure_arabic_numerals.py docs/sources/eg-income-tax-law-151-2026-ar.pdf 4 7`.

| page | runs | tesseract 300 dpi | PaddleOCR 200 dpi | line crops 400 dpi | line crops + reversal | order decided / invariant / undetermined |
| --- | --- | --- | --- | --- | --- | --- |
| 4 | 11 | 1 | 2 | 2 | 7 | 1 / 2 / 8 |
| 5 | 7 | 1 | 0 | 1 | 3 | 1 / 1 / 5 |
| 6 | 14 | 4 | 6 | 4 | 8 | 1 / 4 / 9 |
| 7 | 15 | 3 | 4 | 3 | 6 | 1 / 3 / 11 |
| **total** | **47** | **9** | **12** | **10** | **24** | **4 / 10 / 33** |

The last column is an **upper bound, not a result**: it counts a run as read when
either order matches. Of the 47 runs, the page decides the order for 4 (a year
whose mirror is the only plausible year, or a mark placement only one order can
parse), 10 are single characters where the order cannot matter, and **33 are
undetermined** — a bare one- or two-digit run whose mirror is an equally
plausible number. Reversing those is a guess wearing a measurement, so this
repository does not reverse them: they stay exactly as written and are flagged
for review, and their recall stays where it is.

**What the engine can do is not the problem.** On a clean synthetic render
(Noto Naskh, 90 px) `arabic_PP-OCRv5_mobile_rec` reads `١٢٣٤٥٦` exactly at
confidence 0.985; tesseract's Arabic model returns `١١1١01`, `١01` or `Yk TV`
depending on the image, with and without a digit whitelist, at psm 6, 7, 8 and
13, at 2x and 3x scale, and through the English model. On the real page the
digits are lost in detection rather than recognition, and what does come back is
mostly the run reversed (`82` -> `28`, `6202` -> `2026`).

**The order also reached the dates.** The same visual order made `١٣/١٠/٦٢٠٢`
read as the year 6202 and handed over as a date at confidence 0.05. A year
outside 1900-2100 is now evidence about the order rather than a year: only the
four digits of the year are mirrored, the value is kept at confidence 0 with a
note naming both readings, and a year impossible both ways returns no date at
all (`tests/test_extract_visual_dates.py`).

**2026-12-11 — the number pass was tried, and it does not help.** One bounded
attempt, same script and same four pages: take the words the full-page pass
produced, widen every word that carries a digit to its line, re-read that window
alone at 3x, and decide each number's order from the number itself (single
character: order cannot matter; a mark placement only one order can parse; a year
whose mirror is the only plausible year; everything else left as read and
flagged).

| page | runs | PaddleOCR full page | number pass |
| --- | --- | --- | --- |
| 4 | 11 | 2 | 2 |
| 5 | 7 | 0 | 0 |
| 6 | 14 | 6 | 4 |
| 7 | 15 | 4 | 4 |
| **total** | **47** | **12** | **10** |

It is not worse because of the reading — it is worse because it starts from the
same detection. A number the page pass never detected has no window to re-read,
and re-reading some windows loses numbers the full page had read. **Detection is
the bottleneck, not recognition**, so any fix has to come from a detector that
finds numeric regions on its own; that is a different piece of work and it is not
done. The code was not kept: a pass that measures below the path it would replace
has no business in the tree.

**Status: still open.** A dedicated number pass (detect the numeric regions, read
each one alone, decide the order from the page's own evidence, flag the rest) is
the shape of the fix; it is not implemented.

**2026-12-11 — the cause, found in the model's own character set.** The failure
is not resolution, preprocessing or detection first: the Arabic model cannot
write most of these digits at all. `combine_tessdata -u ara.traineddata` on the
`tessdata_fast`, `tessdata_best` and standard files gives an LSTM unicharset of
**85 entries, of which the Arabic-Indic digits are exactly two: ٠ and ١**.
U+0662-U+0669 are absent, so ٢ ٣ ٤ ٥ ٦ ٧ ٨ ٩ have no output to give and come
back as the nearest Arabic letter — ٢٨ as `756`, ٢٠٢٦ as `١٠١٦`, ٣٠ as `٠`.
Measured on the same page: a clean synthetic strip of `٠١٢٣٤٥٦٧٨٩` rendered in
four Arabic fonts at 28 and 40 px reads as `١1غ`, `اء`, `ماسعم9`, `اييكحل`. No
dpi, psm, whitelist or preprocessing reaches a character the model does not own.
`script/Arabic.traineddata` does carry all ten (307 entries) but reads them badly
in context (٣٠→٠١, ٢٠٢٦→٢٠٢٠, ١٣→٣), so it is not a drop-in answer either.

**2026-12-11 — the measurement itself was wrong, and it came first.** The runs in
every table above were taken with `page.get_text()`, which returns the digits in
**visual order**: ٢٠٢٦ arrives as `6202` and ٣٠ as `03`. A numeral run prints
left to right even inside Arabic text, so the reading order is the x order of the
run's characters. That is why 33 of 47 runs were called "order undetermined":
the question was an artefact of reading the text layer instead of the page.
Corrected truth for page 4: 30, 28, 2026, 13, 50, 10, 7, 25, 52, 1, 47 (11 runs).
Reproduce with `python scripts/measure_numeric_reader.py
docs/sources/eg-income-tax-law-151-2026-ar.pdf 4 7`, which takes truth from the
character boxes sorted by x and reports every path against it.

**2026-12-11 — the shape of the fix is built, and it is not done.**
`src/omni/extract/numerals.py` reads the glyphs themselves: connected components,
a digit model trained on real Arabic fonts (`scripts/train_numeric_reader.py`
writes `src/omni/extract/digit-model.json`), each digit kept with its own box,
the run read in x order, and a per-digit probability that makes the whole number
**unsure** rather than confident when any digit is weak. Measured leave one
document out over the four Arabic documents in `docs/sources`:

**This table is historical, and the section below is the reference.** Its rows ask
two different questions with two different denominators: `runs read X/47` counts
printed runs (recall), while `readings that land on a real number X/Y` counts the
readings the reader emitted at that bar (precision), so Y is not 47.

| measure | value |
| --- | --- |
| digit accuracy, held-out document (593 real glyphs) | 0.897 |
| precision when the model is sure (74% of glyphs) | 0.980 |
| runs read, page 4-7 of law 151/2026, model that never saw that document | 28 / 47 (0.596) |
| runs read, page 4-7 of law 151/2026, shipped model | 31 / 47 (0.660) |
| runs read, pages 2-3 of VAT law 149/2026, shipped model | 14 / 19 (0.737) |
| readings that land on a real number, pages 4-7 of law 151/2026 | 61 / 84 (0.73) |
| the same, with the digit bar at 0.80 | 56 / 69 (0.81) |
| the same, with the digit bar at 0.90 | 37 / 38 (0.97) |
| current path, same pages, as read | 14 / 66 (0.212) |
| current path, same pages, reversal allowed | 15 / 66 (0.227) |

The shipped model is trained on glyphs from all four documents, so the 0.660 row
is what it does on pages it has seen the glyphs of; the 0.596 row is the same
reader with a model that never saw that document, and it is the number to trust
about a new page. A quarter of what the reader reports is not on a number at
all, which is one more reason it is not wired in: a tool that prints figures
cannot afford invented ones. The bar a glyph must clear to count as a digit is
`read_numbers(..., minimum=)`: at the permissive 0.60 the reader read 31 of 47
runs and invented 27% of what it reported, at 0.80 it read 24 and invented 19%,
at 0.90 it read 8 and invented 3%. **Those three numbers are superseded**: the
entry below re-measures the same pages after calibration and three segmentation
fixes, and the bar on its own is no longer the decision — the two tiers are.
**A wiring decision needs the 0.90 end**, because
a missing figure is completed by the accountant and an invented one goes into the
ledger unseen. Either way the reader is roughly 3x the path it would replace,
and it is **not** at the rate a person would accept: 60-66% of runs is short of
the 0.90 this defect needs, and one digit in ten is still read wrong. When the
model is sure of every digit in a run (74% of glyphs) it is right 98% of the
time, so the confidence is usable even while the recall is not. It is in the tree as a module with its own
tests, and it is **not wired into the OCR path** — a reader that measures below
the bar does not get to change what the product does. Two of its tests carry
`xfail(strict=True)` with these numbers.

**Status: still open.** Until a real page reads at a rate a
person would accept, this entry stays, and the recall it records is 12 of 47 runs
for the current PaddleOCR path on these four pages.
**2026-12-11 — calibrated, re-segmented, and split into two tiers (v5).** Three
changes, each measured on pages 4-7 of the tax law with the same truth:

1. **The model was under-confident, not over-confident.** Temperature scaling
   (`scripts/calibrate_numeric_reader.py`) divides the logits by 0.7, a value
   fitted on real glyphs and checked leave one document out (0.7, 0.7, 0.6, 0.7
   across the four documents). Calibration error fell from 0.027 to 0.009 on law
   151/2026 and 0.027 to 0.008 on the VAT law; glyphs kept at a 0.90 bar rose
   from 87% to 95% at 99.5% precision. A confident bar was throwing away glyphs
   the reader had read right.
2. **Glued digits are cut at the narrowest waist** (distance transform), not at
   an empty column. Two digits that share ink have no empty column between them,
   which is why they came out as one wide glyph and were reported as a digit that
   is not on the page.
3. **A zero is a dot, and the page is full of dots.** The reader was reporting a
   confident zero for every diacritic, hamza and letter dot on the page - 247 of
   them on one page. A printed zero is taller than it is wide, so a zero now has
   to be at least 1.15 times as tall as it is wide and at least 8 px tall. Run
   gaps are measured against the taller of two neighbours, so `٢٠٢٦` stops
   splitting into `٢` and `٢٦`.

The result is two tiers, and only one of them is handed over as read:

| tier | bar | numbers read exactly | readings | readings on no printed number |
| --- | --- | --- | --- | --- |
| `read` | every digit >= 0.95 | **20 / 47 (0.426)** | 41 | **0 (0.0%)** |
| `candidate` | every digit >= 0.60 | 22 / 47 (0.468) | 32 | 7 (21.9%) |
| both tiers | >= 0.60 | 38 / 47 (0.809) | 73 | 7 (9.6%) |

**The `read` tier is the one that reaches the user**, and it invented no number
at all on these pages: 41 readings, every one of them on a number the page really
printed. A number below the 0.60 bar is not reported at all - a third tier of
near-misses would be a guess wearing a label. Every candidate carries the box it
came from, because a candidate without a place on the page is not a candidate, it
is a guess; `tests/test_extract_numerals.py` fails if any reading in the `read`
tier sits on no printed number, and tolerates a wrong candidate whose place is
right. Recall across both tiers is 0.809 against the 0.90 this defect needs, and
the candidate tier is wrong about one reading in five, which is why it is a
candidate.


**2026-12-11 — the segmentation is done, and the blocker is one letter.** Each
printed number on pages 4-7 was followed from the text layer to the reader's own
glyphs, so the four outcomes are counted apart instead of folded into one recall
figure. Reproduce with `python scripts/measure_tiers.py
docs/sources/eg-income-tax-law-151-2026-ar.pdf 4 7`.

| outcome | numbers | share |
| --- | --- | --- |
| every digit cleared 0.95, all digits right (`read`) | 33 / 58 | 0.569 |
| digits right, one digit below 0.95 (`candidate`) | 25 / 58 | 0.431 |
| digits missing from the page (segmentation lost them) | **0** | 0.000 |
| digits all found, at least one wrong (classification) | **0** | 0.000 |

Every number these pages printed was read correctly; nothing was lost and
nothing was misread. The only thing separating a `read` from a `candidate` is
the confidence of a single digit inside an otherwise correct number.

**The confidence problem is one letter, and it is not a five.** Fifty-five glyphs
on these pages came back as ٥ at exactly 0.55 - more than any digit actually
printed (٢ appears 24 times, ١ 22 times). The page's own text layer says what
they are: **38 are ﺓ/ة**, 15 are real ٥, 2 are a space, 4 are ة. A taa marbuta
and a five are both circles at this size, and the model had one shared
"not a digit" class to put the letter in, which it lost.

**The experiment that followed, and why its model was not kept.** Each circle
letter (ة, ﺓ, ه, ﻩ, م, o) was given its own class so the model had to learn the
shape difference, and the model was retrained and recalibrated. It did what it
was meant to do - the fake fives fell from 55 to 8 and the taa marbuta was
classified as itself - **but the two numbers that matter did not improve**: the
read tier stayed at 33 of 58, and readings on no printed number rose from 7 of
32 candidates (21.9%) to 10 of 37 (27.0%). A model that measures below the one
it would replace does not ship, so the retrained model was dropped and the
shipped one kept.

**What is actually blocking the 0.95 bar**, measured per digit on these pages:
every real **٥ inside a number is below 0.95** (15 of 15, mostly 0.55-0.62), and
8 of 13 **٣** sit between 0.80 and 0.86. Those are real glyphs the model is not
sure of, not letters. Fixing them needs more real examples of those two shapes
than four law PDFs carry - the same wall as the missing invoice images - so the
plan is more real pages first, then retrain, then re-measure with this table.

**Status: still open.** The reader is not wired into the OCR path.

**2026-12-11 — the two digit scripts are measured apart, and the user's order is
Western digits first.** The user said it plainly: the digits he uses in his own
work are the Western ones (0-9), and the Eastern Arabic-Indic forms (٠-٩) are
extra support, never at their cost. Everything below is therefore reported per
script and never as one number.

**Western digits (0-9) on the pages that really carry them**, tesseract at
300 dpi, exact token match, recall and the share of reported numeric tokens that
sit on a real number:

| document | pages | recall | reported | on a real number |
| --- | --- | --- | --- | --- |
| `eg-income-tax-law-91-2005-en.pdf` | 5 | 53 / 57 (0.930) | 56 | 0.946 |
| `eg-vat-exec-regs-en.pdf` | 3 | 97 / 112 (0.866) | 112 | 0.866 |
| `spc-cran-sixsigma-shewhart-constants.pdf` | 1 | 248 / 249 (0.996) | 248 | 1.000 |
| `spc-mit-2-810-control-chart-constants.pdf` | 2 | 116 / 201 (0.577) | 159 | 0.730 |
| `nist-sp811-2008.pdf` | 2 | 51 / 52 (0.981) | 55 | 0.927 |

**A number taken from a broken text layer is not a number.** An earlier pass of
this measurement reported 0.10 recall for Western digits on
`eg-income-tax-law-96-2015-ar.pdf` and the figure was thrown away: that file's
text layer is not Arabic, it decodes to `<=+-u WM fD fDv <= v lU >=Y oe bF`,
so the "numbers" it offered (`U0`, `5OFO`, `5LOI`) are extraction debris, not
printed digits. Measuring against debris is how a wrong number gets built on.
Any truth used by this entry has to come from a page whose text layer reads as
text.

**The dense numeric tables are a layout defect, not a letter defect.** The
0.577 row above reports 159 numeric tokens of which 43 are on no number: that is
column alignment and cell splitting in a two-column constants table. It is
recorded here for its numbers and left to its own entry; it is not part of
P5-06 and nothing in the numeral reader changes it.

**A generated corpus, because the repository has no invoice.** The real Arabic
PDFs here carry Eastern digits only and one of them has an unusable text layer,
so the case that matters - an Arabic page with Western digits - could not be
measured at all. `scripts/make_test_documents.py` writes it: pymupdf, IBM Plex
Sans Arabic, 300 dpi, then noise (sigma 7), a light blur and a small rotation,
with the right value of every field known by construction in `truth.json`. Nine
documents, six in Western digits and three in Eastern, **generated and labelled
as generated** - they are an additional set, never the authority.

| corpus, 300 dpi, tesseract `ara+eng` | fields read | reported tokens on a real value |
| --- | --- | --- |
| Western digits, 6 documents, 42 fields | **40 / 42 (0.95)** | 40 / 42 (0.95) |
| Eastern digits, 3 documents, 21 fields | 0 / 21 (0.00) | 9 tokens, 1 real (0.11) |
| Eastern digits, same documents, this reader | 4 / 21 (0.19) | - |

**Western digits on an Arabic page are not a model problem**: 0.95 of the fields
come back with 0.95 of the reported numbers on a real value. **Eastern digits
are**, and the reader's own 0.19 on the same documents says the second thing
worth knowing: a reader trained on clean printed pages breaks on a scan. The
law PDFs are clean; a scanned invoice is not, so 0.426 on those pages is not the
number a user with a scanner would see.

**Status: still open.** P5-06 splits in two: the Western-digit half measures
0.95 on a generated corpus and needs verification on one real invoice, and the
Eastern-digit half needs training data from scans rather than clean pages.


---

## DF-08a — Desktop PDF import preview reads only the PDF text layer

**Where:** `src/omni/imports/service.py`, `_pdf_rows` and `_preview_pdf`.

**What it does:** PDF import preview reads existing text; it does not invoke
the isolated scanned-PDF OCR extraction path. The preview now calls out each
shown page with insufficient text and warns that numbers may be missing. It
still does not read the text in page images. Loading PDFs through the same
reader also does not add OCR results.

**What "fixed" means:** a separately approved desktop OCR flow for scanned
PDF pages, with clear review warnings and measured resource limits. Do not
assume an empty preview means there are no numbers on the page.

---

## DF-09 — The dashboard axis and the exported report axis disagree

**Where:** `src/omni/ui/shell/dashboard.py` draws the bars in the app;
`src/omni/viz/render.py:1192` draws them for the exported report through
`MaxNLocator(nbins=4)`.

**What it does:** the same series is labelled differently in the app and on the
page the user hands to a client. Measured 2026-12-10:

| tallest value | app axis | report axis |
| --- | --- | --- |
| 300 | 0 / 100 / 200 / 300 | 0 / 80 / 160 / 240 / 320 |
| 885 | 0 / 200 / … / 1000 | 0 / 250 / 500 / 750 / 1000 |
| 1234 | 0 / 250 / … / 1250 | 0 / 400 / 800 / 1200 / 1600 (30% empty above the bar) |
| 97 | 0 / 20 / … / 100 | 0 / 25 / 50 / 75 / 100 |

**What "fixed" means:** both surfaces take their ticks from
`src/omni/viz/axis.py`, and a test compares the two surfaces on the same series.
The shared ladder is already in place; the report side still calls matplotlib's
own locator.

**Recorded:** 2026-12-10. Target: v0.1.6.

---

## DF-10 — PDF export has no coverage on Windows, because the runner has no LibreOffice

**Where:** `.github/workflows/windows.yml` no longer installs LibreOffice (commit
`737307e` removed the step), and `omni.reporting.pdf` converts the Word file
through `soffice`.

**What it does:** on the Windows runner `soffice` is absent, so every test that
prints a real PDF skips: `test_rp09_the_pdf_leaves_nothing_but_the_pdf`,
`test_rp31_the_footer_reads_page_n_of_m_in_arabic_order`,
`test_rp39_the_specimen_builds_with_the_accounting_reports_and_edge_charts` and
`test_rp49_the_index_lands_on_the_page_the_heading_starts_on`. Measured
2026-12-10 in run `48581024989`: before `rp39` and `rp49` carried the guard they
failed with `omni.reporting.model.ReportError: soffice is not installed; PDF
export has no converter`; after the guard they skip, and the run reports 59
skipped instead of 53.

**What "fixed" means:** the runner installs LibreOffice (or a converter is
bundled with the build), the four `skipif` markers come off, and the PDF path is
measured on the platform the product ships on. Until then a green Windows run
says nothing about PDF output.

**Recorded:** 2026-12-10. Target: v0.1.6.

---

## DF-13 — A comparison that fails shows an empty table, and an empty table reads as «no differences»

**Where:** `src/omni/ui/shell/cross_source_screen.py`, `compare()`.

**What it does:** `compare()` caught every exception from `compare_sources`,
wrote the message into the summary label, cleared the table and returned `None`.
The exception never reached the log, so a reader of the screen saw a table with
no rows — which is exactly what a comparison with no differences looks like. In
a tool that prints figures, that is a false result, not a display glitch.

Measured 2026-12-10: `tests/test_ui_cross_source_screen.py::test_the_table_shows_the_states_and_the_difference`
failed on Windows (run `48574553700`) with `assert 'فيه فرق' in []` and nothing
in the log named the cause. The same test passed alone on Linux on both trees.

Three more paths reach the same empty screen silently: `_ensure_connection`
leaves the connection unset when the window has no grid model; the source combos
are not editable, so setting a name that is not in the list leaves the pick
empty; and the test asserted on the rows rather than on the comparison.

**What "fixed" means:** a failed comparison says «المقارنة فشلت» with the reason,
keeps the exception (`last_error()`) and logs it; the test asserts
`comparison() is not None` and that no error was kept, so the next failure names
its cause; a combo asked for a name it does not hold refuses instead of going
empty.

**Recorded:** 2026-12-10. Target: v0.1.6.

---

## DF-14 — A table of millions of rows was drawn point by point, with nothing on the picture

**Where:** `src/omni/viz/render.py`, `render()`; `src/omni/viz/aggregate.py` (`bin2d`, `downsample_series`).

**What it did:** `bin2d` and `downsample_series` existed and had tests, and nothing outside
`crossfilter.py` called them. `omni chart render`, `api.render_chart` and the designer all end in
`render()`, which drew every row it was given and wrote the integrity notice only when a spec
declared a reduction by hand. A ten-million-row scatter went to matplotlib whole.

Measured 2026-12-10 on `c3b1954`, `render()` over a polars frame cut from `/tmp/viz-10m.parquet`
(one core, `/tmp/render10m.py`): point, 10,000,000 rows, 5.34 s, peak 1,675.7 MiB, no notice;
line, 4.60 s, peak 1,677.2 MiB, no notice. The peak includes loading the frame.

**Fixed in v0.1.6:** above `LARGE_ROW_LIMIT` (100,000 rows) a scatter is counted into 160 x 120 cells
and drawn with the count as colour, and a line is reduced to 2,000 points by LTTB. The spec's
integrity block carries the source and plotted counts, so the notice on the image and the caption read
«اختزال BIN: 10,000,000 → 10,177 نقطة». After: point 3.30 s, peak 1,285.1 MiB; line 5.09 s, peak
1,523.0 MiB (the line is slower: a sort and a Python loop). Tests: `tests/test_viz_large_render.py`
(three of them fail on `c3b1954`).

**Not covered:** Windows (لم يُختبر). Datashader, Plotly and GPU rendering are not used. The designer
card and the dashboard view reach `render()` too, but no test drives a large table through them.
A scatter over a categorical or text x is not reduced. Peak memory is dominated by the loaded table.

**Recorded:** 2026-12-10. Target: v0.1.6.

---

## DF-15 — A reader's raw exception text is printed after the Arabic sentence

**Where:** `src/omni/imports/service.py:830`, `explain_failure`; the same shape at
`src/omni/imports/service.py:914` for an image the OCR stack refuses. And the screen
does it again on its own: `src/omni/ui/shell/import_screen.py:178` and `:201` pass
`reason=str(error)` into the Arabic sentence (the UX-8 the 2026-12-12 lens recorded
is this same defect, not a second one).

**What it does:** the Arabic sentence is correct, and then the exception's own
`str()` is appended after «التفصيل:», together with the `key='value'` context the
code passes for logging. Measured 2026-12-10 on files written for the purpose:

| file | message the screen shows |
| --- | --- |
| an `.xlsx` holding bytes that are not a zip | Arabic sentence, then `التفصيل: File is not a zip file (kind='xlsx', reason='BadZipFile')` |
| a `.pdf` path that does not exist | Arabic sentence, then `التفصيل: [OMNI-EXT-011] the file does not exist (path='/tmp/probe/df14-missing.pdf') (kind='pdf', reason='PdfError')` |

The reader is given English parser text, an internal error code, the full path
again, and the Python class name of the failure. The sentence before it already
says what to try, so the tail adds nothing a person can act on.

**Not fixed in v0.1.6:** recorded by request so the change is a decision of its
own, not a side effect of the OCR work.

**What "fixed" means:** one Arabic sentence naming the likely cause and the next
step, with the raw text kept in the error's `context` for a log, and a test that
pins the user-facing message to Arabic only.

## DF-16 — Four UI tests fail locally and pass in CI: cause not established

**Where:** `tests/test_ui_nav_entries.py` (dashboards, data, import) and
`tests/test_ui_window.py::test_loading_a_csv_goes_through_columnar_storage_with_a_memory_ceiling`.

**What happens:** on a clean `c3b1954`, one core, Linux, PySide6 6.12.1, `QT_QPA_PLATFORM=offscreen`,
each file run alone with `python -m pytest <file> -q -p no:cacheprovider`: 3 failed 3 passed and
1 failed 9 passed. Errors seen: `RuntimeError: ... QMenu already deleted` (nav entries) and
`IndexError: list index out of range` in `grid.py` `column_label` called from `refresh` (window).
CI run 48587884002 is green with 5,435 passed.

**Status:** غير مُحقَّق. The cause is not known; the local environment is the likely difference but
that is a guess. Nothing was changed for it.

**Boundary, as of 2026-12-11:** the boundary is the box, not the product. The full suite completes on
the CI runner (`ubuntu-latest`, 2 cores) and the four tests above pass there; they fail only on this
2 GB box, where they run beside a Qt offscreen platform and a smaller memory ceiling. So: no user has
been shown this failure, and it is not a product defect until one of the four fails on a real machine.
What is *not* known is which of the four would fail on a user's own machine, so a user with 2 GB and
no swap may meet it. Closing it needs a run on a real Windows desktop, not another local attempt.

**Recorded:** 2026-12-10. Boundary recorded: 2026-12-11.

## DF-17 — A numeric x on a scatter or a line is treated as a list of categories

**Where:** `src/omni/viz/render.py`, `render()`: the POINT and LINE/AREA branches draw `np.arange` as x, and
`CAPPED_MARKS` caps x to the top 30 categories plus «الباقي».

**What it does:** found while writing the DF-14 test. A scatter of 1,000 rows with a numeric x draws
31 marks and the caption says «top 30 + الباقي». The x axis shows the values as labels, not on a scale:
the 10M line image has overlapping unreadable tick labels.

**What "fixed" means:** a numeric (or date) x on POINT, LINE and AREA is placed by value on a numeric axis
and is not capped. Its test arrives with the fix. Not fixed in this patch because it changes how
existing charts look.

**Recorded:** 2026-12-10. Target: v0.1.6, decision needed.


---

## DF-18 — Every dashboards screen keeps about 2.7 MB after it is closed: not reproduced, the measurement was wrong

**This is not a fix.** Nothing in the product changed: the growth was an artefact of the harness, so
DF-18 is closed as a **false alarm**, and it does not count as a delivered repair anywhere.

**Where:** the record, not the product. `src/omni/ui/views/dashboards.py` (`DashboardsScreen`).

**What was recorded on 2026-12-10:** measured on a 2 GB Linux box with `QT_QPA_PLATFORM=offscreen`,
one process, `QApplication.processEvents()` plus `gc.collect()` after every close:

| 200 cycles of create → show → close → deleteLater | RSS after 50 | RSS after 200 | delta |
| --- | --- | --- | --- |
| `DashboardsScreen(None, "light", None)` | 520.4 MB | 1054.9 MB | **+534.5 MB** |
| `Card("عنوان تجريبي", "light")` | 1057.8 MB | 1066.1 MB | +8.4 MB |

**What that measured:** `QApplication.processEvents()` on its own does not deliver `DeferredDelete`
events. The cycle called `deleteLater()` and then `processEvents()`, so nothing was ever destroyed:
every cycle left one whole widget tree alive with a valid C++ object behind it. The growth was 200
live screens, not one screen leaking.

**Re-measured, same script, same 200 cycles, one line different:**

| 200 cycles | RSS after 50 | RSS after 200 | delta | screens alive | C++ objects valid |
| --- | --- | --- | --- | --- | --- |
| `processEvents()` only, as recorded | 511.2 MB | 1045.7 MB | **+534.6 MB** | 200/200 | 200/200 |
| plus `sendPostedEvents(None, DeferredDelete)` | 338.6 MB | 338.6 MB | **+0.0 MB** | 0/200 | 0/200 |

**Every main screen, 200 cycles each, deferred deletes flushed:**

| screen | @50 | @200 | delta | alive | C++ valid |
| --- | --- | --- | --- | --- | --- |
| `DashboardsScreen` | 338.9 | 338.9 | +0.1 | 0/200 | 0/200 |
| `DashboardScreen` (shell) | 342.5 | 342.5 | +0.0 | 0/200 | 0/200 |
| `ReviewScreen` | 343.5 | 343.5 | +0.0 | 0/200 | 0/200 |
| `ReviewersScreen` | 343.5 | 343.5 | +0.0 | 0/200 | 0/200 |
| `CrossSourceScreen` | 343.8 | 343.8 | +0.0 | 0/200 | 0/200 |
| `AssuranceScreen` | 343.9 | 344.0 | +0.0 | 0/200 | 0/200 |
| `ImportScreen` | 344.0 | 344.0 | +0.0 | 0/200 | 0/200 |
| `HomeScreen` | 344.3 | 344.3 | +0.0 | 0/200 | 0/200 |
| `AnalysisScreen` | 336.6 | 336.6 | +0.1 | 0/200 | 0/200 |

**Charts:** 200 column renders at `dpi=110`, same sampling: 345.6 MB at 50, 346.3 MB at 200,
**+0.8 MB**, 157 ms per render.

**The DF-16 line is withdrawn.** `tests/conftest.py` already runs `sendPostedEvents(None, DeferredDelete)`
and clears hidden top-levels between tests, so the suite does not leave screens behind and this was
not the cause of the local OOM. DF-16 stays open with its cause unknown.

**What "fixed" means (revised):** a test that holds the lifetime, not only a number.
`tests/test_ui_screens_do_not_leak.py`: 40 closed screens leave no valid C++ object, and 200 cycles
grow less than 10 MB past the 50-cycle mark. Both pass.

**Recorded:** 2026-12-10. **Corrected:** 2026-12-11.


## DF-19 — Opening a screen left a folder and its pictures behind in /tmp, every time

**What the reader got:** every time the program opened a screen, it made a new folder in `/tmp` and
drew that screen's charts into it. Nothing ever removed the folder or the pictures, so a session left
one behind per screen, and the folders stayed after the window closed. On this box the leftovers
reached **2,304 folders**: 1,105 from card paints, 863 from screens, 188 from sample projects, 109
from previews, 12 from highlights. The designer had already hit the end of that road once: its
comment records 65,211 entries in `/tmp` and a call failing with "Too many links". A user who works
in this program for a year would have thousands of folders there with nothing saying which are stale.

**Where:** `src/omni/ui/views/dashboards.py`, `src/omni/ui/designer.py` (three places),
`src/omni/ui/shell/dashboard.py`. Each called `tempfile.mkdtemp` at the moment it needed a file, and
none of them removed what it made.

**Fixed:** `src/omni/ui/scratch.py` makes one folder per kind for the whole process and reuses it;
every file name carries a number from `scratch_number`, so two screens open at the same time write
two files and neither overwrites the other's picture; and the folder is removed when the process
exits. The export folder is the exception the reader needs: it keeps a fixed name (`omni-export`), so
there is one of it and not one per run, and the program deletes exported files older than a week at
startup (`prune_exports`, `EXPORT_KEEP_DAYS = 7`). Nothing newer is touched, and no other folder is
read.

**Measured:** 200 create-and-close cycles of `DashboardsScreen` made **1** folder (`omni-dash-…`).
The four kinds together made 4 folders in a whole run, and all 4 were gone after the process exited.
The 2,304 folders left by the old code and by the measurements were deleted.

**Test:** `tests/test_ui_screens_do_not_leak.py` — one folder shared by every screen, two screens'
export paths differ, two screens drawing a chart with the same name write two files that both exist
on disk, the export folder has the same name in every run, and a week-old export is deleted while
today's export and a rendered picture are left alone.

**Recorded and fixed:** 2026-12-11.

---

## DF-20 — 117 type errors across the whole tree, outside the CI gate's reach

**Where:** the whole of `src/omni`, found by `mypy --strict`-level settings run over the tree rather
than over the changed files. The CI gate runs mypy on the files a push touches
(`mypy --follow-imports=silent` over the changed modules), so it is green while these 117 sit
untouched in modules no recent patch has opened.

**Count:** **44 errors in 15 files** (414 source files checked), measured 2026-12-11 on `a272cbb`
with the tool the project pins and the project's own config: `python -m mypy` with `mypy==2.4.1`
and `strict = true` from `pyproject.toml`, the six modules excluded there left excluded. Per file:
`ui/components/data_table.py` 13, `reporting/pdf.py` 7, `extract/tables.py` 6,
`assurance/engine.py` 3, `analysis/cross_source/compare.py` 3, `core/licence.py` 2, `bank/model.py` 2,
`assurance/threeway.py` 2, and one each in `viz/axis.py`, `viz/aggregate.py`,
`validation/confidence.py`, `ui/shell/analysis.py`, `storage/columnar.py`, `reporting/table_report.py`,
`bank/read.py`.

**The earlier number was 117 in 30 files**, and it is the same debt measured with the mypy that was
current when the CI comment was written. `pyproject.toml` now pins the version for exactly this
reason: the comment there records a range letting CI resolve a mypy that reported nine errors on code
this environment calls clean. So 117 and 44 are one defect seen by two tools, not two defects, and
`compare.py`'s three errors are already inside the 44 rather than added to it.

The changed-file gate at the same commit is green over a narrower scope:
`Success: no issues found in 63 source files` (run 48668131657) and
`Success: no issues found in 9 source files` for the batch before it. One measures a push, the other
measures the product.

**Why it is a defect and not a preference:** each of the 117 is a place where a value's type is not
what the code around it assumes. Some are annotation gaps, but the class also hides real ones: an
`Optional` used without a check, a `dict[str, Any]` passed where a dataclass is expected. A type
error that no gate reads is a false green of the same family as DF-13: the gate reports success over
a scope narrower than the claim «the code type-checks».

**What "fixed" means:** the 117 reach zero, and the gate's scope grows to the tree so the number
cannot climb back. No `# type: ignore` is added to reach zero: an ignore that hides an error is the
same false green in a smaller box.

**Decision (2026-12-11):** not now. Recorded with its count, and scheduled last before the sale.

**Recorded:** 2026-12-11.

---

## DF-21 — The rule-evaluation panel is a 117-pixel strip at the bottom of the card

**Where:** the «نتائج تقييم القواعد» panel inside the card in
`src/omni/ui/shell/dashboard.py` (the panel itself is
`src/omni/ui/shell/b_shell.py`'s rule list, mounted into the card).

**What it does:** the panel that a user opens to read *why* a figure is marked not
approved is laid out as a strip about **117 pixels** tall at the bottom of the
card, under a large empty table. The result the accountant came for is in the
narrowest place on the screen. Found while looking at the DF-14 approval-banner
screenshot on 2026-12-11: the banner fixed the label, and the panel underneath it
is the place the reasoning is read.

**Where the number comes from:** the screenshot, not a code measurement. That is
enough to name the defect and not enough to size the fix: the fix measures the
panel's actual height at 100 %, 125 % and 150 % DPI before choosing a layout.

**What "fixed" means:** the panel gets the space its content needs (a real table
with rows the user scrolls, not a strip), the rule text stays readable at all
three DPI settings, and a screenshot at each setting is attached to the fix.

**Recorded:** 2026-12-11. Not fixed before the current CI run: it is a layout
change and the UI lane owns it.

---

## DF-22 — التقرير بيتصدّر وورد أو HTML بس: مفيش PDF من الواجهة

(The patch that added this entry numbered it DF-15, which the raw-exception entry
above already holds. Renumbered on merge, 2026-12-11.)

**Where:** `src/omni/ui/shell/controller.py` — `export_report`.

**What it does:** `write_report` بيكتب `.pdf` كمان، والـPDF هو الملف اللي بيروح
للعميل. الشاشة بتعرض وورد وHTML بس، لأن مسار الـPDF بيحوّل مستند الوورد عن
طريق LibreOffice، والتحويل ده **مش مقيس على ويندوز**. زرار بيفشل عند المستخدم
أسوأ من زرار مش موجود، فالزرار مش موجود — واللي عايز PDF بيصدّر وورد ويفتحه.

**What "fixed" means:** زرار PDF يظهر لما بناء ويندوز يبقى معاه مسار تحويل
مقيس (محوّل مضمّن، أو فحص وجود LibreOffice قبل العرض)، واختبار يغطي الرفض لما
المحوّل مش موجود. لحد ساعتها البند ده مفتوح.

**Recorded:** 2026-12-11. Target: v0.1.6. Owner: the UI builder (`controller.py`).

## DF-23 — No report builder evaluates rule packs, so the printed warning names no pack

**Where:** `src/omni/reporting/engine.py` (`build(..., unreviewed_packs=...)`) and
`src/omni/rules/approval.py` (`approval_flag(state, *, lang, packs)`).

**What is built:** the words have one owner. `approval_flag` with no packs is
`NOT_APPROVED_AR` letter for letter; with packs it appends them to the same
sentence, never a second one. `build()` takes pack ids and builds the flag
itself, so no caller can put the short sentence on a printed report. Five tests
hold it: the report names its pack once, and HTML, Word and XLSX each carry the
sentence exactly once.

**What it does:** every report builder in the tree today (`statements.py`,
`project_report.py`, `table_report.py`) assembles figures from the ledger and
evaluates no rule pack, so none of them passes a pack id. The paper therefore
carries no approval warning at all today: the machine is wired and tested, and
no caller reaches it. A reader of a printed report still cannot see which rules
produced the figures.

**What "fixed" means:** the first report built from rule-pack results passes
`unreviewed_packs` (pack ids whose `is_approved` is false), and a test on that
whole report — not on the engine alone — shows the pack named once in HTML, Word
and XLSX. Until then no claim is made that a printed report names its packs.

**Recorded:** 2026-12-11. Target: the first report that renders rule results.

## ACC-01 — Part-period depreciation is not defined, so the engine refuses it

**Where:** `config/packs/accounting-eg-2026.json` (`open_questions_ar`) and
`src/omni/fiscal/depreciation.py` (`depreciate` takes one full tax period).

**What it does:** article 25 of Income Tax Law 91 of 2005 says each rate applies
"for each tax period". The stored text (the Ministry of Finance English
translation) has no rule for an asset held part of a period, so the pack has no
time-apportioned figure and the engine offers no part-period call. A user with a
mid-year purchase or disposal gets no computed number, not a guessed one.

**What "fixed" means:** an official text (the Arabic law or the executive
regulations, neither stored) states the part-period rule; it is stored with its
hash, added to the pack as a dated field with its source, and a test computes a
mid-year asset against that text. Until then the item stays «لم يُختبر».

**Also not tested (same entry):** the article 25-27 figures are tested against
arithmetic on the pack's own rates. The stored law gives no worked examples
(checked 2026-12-10: no example in articles 23-27), so there is no reference
asset from the text to test against; every result on a real client's assets is
«لم يُختبر».

**Recorded:** 2026-12-10. Target: v0.1.6.

## DF-24 — The Windows UI job stops at its gate-list check: no UI test runs on Windows at all

**Where:** `scripts/check_ui_gate_lists.py`, run by the step "Every UI test file is
in one of the two gate lists" in `.github/workflows/windows.yml` (job `ui-windows`).

**What happens:** on `a685664` the script exits 1 and reports **17 problems**, each
of the shape `tests/test_ui_*.py: on disk but in neither the UI job's list nor
ui_gate_suite_only.txt, so no gate was chosen for it`. That step runs **before**
"UI and theme files, one process each", so the job fails at the check and **no UI
test runs on Windows at all** — not the eight files the job names, not the suite.

The 17 files and the number predate the 2026-12-11 patches; none of those patches
adds a `tests/test_ui_*.py`.

**Why nobody saw it:** the check exists only in `windows.yml`, and that workflow is
`workflow_dispatch`. No pull-request run has ever executed it, so the PR check has
been green while the Windows UI gate could not start.

**Not the same gap as P17-21.** The workflow does open the real window from the
built exe ("Open the real window from the built exe": startup log plus the facts
line, with `--check`), and it does run eight UI files on `windows-2022`. What it
never does is take a screenshot on a real Windows desktop: `tests/test_ui_screenshots.py`
is named in `ui_gate_suite_only.txt` (line 40) and runs in the suite job under
`QT_QPA_PLATFORM=offscreen`.

**Status: open.** The fix is a decision per file — name it in the UI job's list,
name it in `ui_gate_suite_only.txt`, or delete the file no gate wants — and then a
manual Windows run to prove the job reaches the UI step. A bulk add to a list
would be the wrong fix: the lists are what decides which file runs where.

## XSRC-NOTES-1 — The engine reports an unclear pairing, and the screen never says it

`compare_sources` records what it could not settle in `comparison.notes`:
`duplicate:` when two rows on one side share a key, `cluster:` when the engine put
more than one row from the same source in one cluster. `CrossSourceScreen.compare()`
read `rows`, `counts` and `totals` and never `notes`, so two rows with the same key
were paired with the first of them and the reviewer saw «مطابق» with nothing saying
the pairing was a guess. The `duplicate`/`cluster` branches in `_warning_words`
could not fire either: only `row.warnings` reaches it.

The note itself was built from the engine's pairing key, which is lower-cased and
joins the key columns with `0x1F`, so printing it as it stood would have put a
control character in front of the reviewer.

**What "fixed" means:** the note names the key the way the file writes it, and the
screen shows it as a warning chip under the table. Tests:
`test_a_repeated_key_is_reported_in_the_words_the_user_reads`,
`test_the_screen_says_when_the_pairing_is_not_clear` and
`test_a_merged_cluster_names_rows_the_way_the_file_numbers_them`.

**Status: fixed.** The note now names the key the way the file writes it, and the screen
shows it as a warning chip under the table.

## XSRC-PANES-1 — Closing the screen while its timer is running raises after the widgets are gone

`CrossSourceScreen._fit_linked_panes` is called from a timer. When the screen is
closed (or the tab changes) before the timer fires, Qt has already destroyed the
`DataTable` widgets, and `table.isVisibleTo(self)` raises
`RuntimeError: libshiboken: Internal C++ object (DataTable) already deleted`.

It shows up on stderr during test teardown, so it never fails a test and never
reaches a user as a message: it is a crash inside a callback that Qt swallows.

**What "fixed" means:** the callback checks that the widgets are still alive
before touching them, and returns quietly when they are not.

**Status: fixed.** `_fit_linked_panes` and `resizeEvent` ask `shiboken6.isValid`
before touching the table, the detail pane or the splitter, and return in silence
when Qt has already destroyed them. Test:
`test_fitting_the_panes_after_the_widgets_are_gone_returns_quietly` — it deletes the
table and calls the callback; before the guard it raises the `RuntimeError` above,
and now it returns.

## XSRC-TOTAL-2 — The suggested total counts the total row as a row of data

`CrossSourceScreen._totals_suggestions` compares the total a file writes for itself
(`declared_totals`) with `comparison.totals`, which sums every row on that side.
When the file carries its own total row — the case `declared_totals` exists for —
that row is summed too, so the difference the line reports is the declared total
plus the row sum, not the gap between them.

Measured on a five-row sheet (F-1 1,000.00, F-2 2,000.00, F-3 400.00, F-4 900.00,
and a row reading «الإجمالي» 5,000.00): the line says «مجموع صفوفه 9,300.00 · فرق
4,300.00». The rows other than the total add up to 4,300.00 and the gap is 700.00.
The same totals feed the big total line and the declared-vs-ledger line, and the
total row reaches `gap_lines` as well, where it shows up as a row that explains the
difference: «الفرق جاي من ٤ صفوف: الإجمالي (+5,000.00)، F-1 (+100.00)، ...».

**What "fixed" means:** the row sum leaves out the rows that are themselves a
declared total, so the gap is the declared total minus the rows of data. Whether a
total row stays in the table and counts in `counts` is the owner's call.

**Owner's decision:** the total row stays visible in the table and is marked as a
total (its own background and «إجمالي الملف» in the status column), and it leaves
every sum, comparison and gap line. Measured on the five-row sheet above: the line
now says «مجموع الصفوف 4,300.00 · فرق 700.00», and `gap_lines` no longer offers the
total row as a row that explains the difference.

**Status: fixed.** Tests:
`test_the_total_row_stays_visible_and_stays_out_of_every_sum`,
`test_a_total_row_out_of_place_is_reported_and_never_guessed` and
`test_the_file_total_row_is_marked_and_stays_out_of_the_difference`.

## XSRC-SIGN-1 — A contra amount is not normalised before the comparison

The comparison reads a row's amount exactly as the source wrote it, sign included.
`_difference` computes `sales − invoice`, which is the right rule when both sides
carry the same item's amount in the same direction. When one source stores a
contra entry as a negative (`-51,981.00` where the other writes `51,981.00`), the
subtraction adds the two instead of cancelling them: measured on one invoice,
`sales 999,999,999.99` against `purchases -51,981.00` gives a difference of
`1,000,051,980.99`, and the same invoice written positively gives `999,948,018.99`.

**Not a comparison bug.** The owner's decision: the comparison keeps `left −
right`; a source that records contra entries with a sign is a normalisation job in
its reader, so every source arrives with the same direction.

**What "fixed" means:** the reader that reads a signed contra column normalises it
to the direction the rest of the program uses, before the row reaches
`compare_sources`. Measured evidence for that reader: the same file read through it
produces a difference that cancels, not one that doubles.

**Status: open.** Debt, not started. No test pins it yet.

## DF-21 — `format_amount` crashed on a value nobody computed

`format_amount` used to raise `decimal.InvalidOperation` on `NaN`, `sNaN` and
`±Infinity`: `quantize` signals on an infinity and the sign comparison signals on a
NaN. One such cell took the whole screen down instead of showing that the value is
missing. Measured on `signed_amount`: `Decimal("NaN")`, `Decimal("sNaN")` and
`Decimal("-Infinity")` all raised.

**Fixed:** `format_amount` returns the dash (`DASH`, `—`) for any non-finite value
before it rounds or compares, and `signed_amount` returns the same dash instead of
asking a missing value for its sign. Tests:
`test_a_value_nobody_computed_is_a_dash_not_a_crash`,
`test_format_amount_shows_a_dash_for_a_value_nobody_computed`.

**Closed for `format_number` and `format_percent` in 3ج-ب.** Both printed `nan`/`inf`
into a numeric cell (`float(Decimal("sNaN"))` raised before any check), and both now
return `DASH` for any non-finite value. Tests:
`test_format_number_and_percent_show_a_dash_for_a_value_nobody_computed`.

**Still open:** the statement reader must refuse a file that carries `nan` or `inf`
in an amount column at import time, the way it refuses `1500,00`. Today such a value
can reach the screen, and the screen is the only thing that catches it.

**Status: open (the import-time refusal).** Debt, not started. No test pins it yet.
## DF-30 — قالبان بيفلتروا على عمود مش موجود في بيانات العينة

مهام الشخصيات (`omni.personas.tasks`، البند P17-20) بتفتح قالب الشخصية على عينة
بياناتها وتتأكد إن كل مرشح في القالب بيشاور على عمود موجود. النتيجة على
`f3f07ab`:

| القالب | الشخصية | المرشح | أعمدة العينة |
| --- | --- | --- | --- |
| `monthly-close` (مراجعة) | مراجع داخلي | `درجة المخاطرة` | الشهر، الحساب، المنطقة، المبلغ، المستند |
| المبيعات (sales-sample) | مدير مبيعات | `المنتج` | الشهر، المنطقة، الصنف، الكمية، السعر، الإيراد |

**الأثر:** داشبورد الشخصية المفتوح على عينته بيوري مرشح على عمود مش موجود،
فالمرشح مايقدرش يشتغل على البيانات اللي جوه البرنامج نفسه.

**اللي مش محسوم:** `المنتج` مقابل `الصنف` اسمين لنفس المعنى — التصحيح ممكن يكون
في القالب أو في العينة، والقرار لمحمد. `درجة المخاطرة` مالهاش عمود مقابل خالص،
فده ناقص بيانات مش خطأ تسمية.

**الحالة: مفتوح، مسجّل، مش متصلّح.** مهام الشخصيات بتفشل عليه بالاسم والرقم لحد
ما يتقرر، والتست `test_the_filter_mismatches_are_written_down` بيمنع السطر ده من
الاختفاء.

## DF-29 — One global numeral switch is a real constraint on the printed report

`omni.format.numbers` keeps the program's numeral system in one module-level key,
`NUMERALS`, read by `to_numerals` and `number_text` and changed by `set_numerals`.
The default is `latin`, because that is what the reader sees on screen: Arabic-Indic
numerals read as dots and circles at footer size, and a five was read as a zero.

**The constraint:** an Arabic-Indic printed report cannot exist at the same moment as
a Latin screen. Printing it means flipping the key, and the screen flips with it.
`Money.format(digits=...)` does exactly that for the length of one call, which is safe
only because nothing else renders in that instant; a report that renders while a
screen is open needs the opposite.

**What "fixed" means:** a numeral system chosen per call, not one key for the whole
program: every formatter takes the system as an argument and the global key is gone.

**Status: open.** Decision: the default stays `latin` while the screen is the product.
No module may call `set_numerals` while it is being imported —
`test_no_module_turns_the_numeral_switch_when_it_is_imported` — and the first import of
the program is Latin — `test_the_numeral_switch_starts_latin`.

## DF-28 — A rename is finished only when a search finds every consumer

Recorded with 3ج. `omni.readers.bank.read_statement` became `read_statement_file`, and
two consumers were updated: `omni/imports/statement.py` and `tests/test_bank.py`. Four
kept importing the old name — `tests/test_readers_fuzz.py`, `tests/fuzz/readers.py`,
`tests/fuzz/hostile.py` and `scripts/bench_readers.py` — and each one dies at import.
The fuzz harnesses live in files a single green test run never touches, so the patch
looked finished while the tree could not be collected.

**What "fixed" means:** the search comes before the edit, not after the failure:
`rg -n '<old name>' --type py` over `src/`, `tests/` and `scripts/`, and the list of
call sites goes in the commit message. A rename with consumers left behind is not a
smaller rename; it is a tree that does not import.

**Status: open in 3ج, closed by the repository's mechanical switch** (same function,
same signature, name only).


---

## DF-25 — Ten money formats are still glued together by hand in one screen

**Where:** `src/omni/ui/shell/month_end_screen.py`, ten lines building a string
with `f"{value:,.2f}"` (lines around 218 and 253, the `expected`, `booked`,
`actual` and `difference` fields of a finding).

**What it does:** every other surface writes a number through the one formatter
(`omni/format/numbers.py`), so the grouping, the decimal places and the numeral
system are decided in one place. These ten lines decide for themselves: they
group the thousands and fix two decimals whether or not the value needs them, and
they are the only reason `tests/test_format_numbers.py` still carries a pinned
list of files instead of an empty one.

**Found:** 2026-12-11, by that test, on the rebase of the design line onto
`8f858f5`. The file arrived with batch 1 and is not this patch's to change.

**What "fixed" means:** the ten lines call the shared formatter (the same call the
grid's money column and the report use), and `_PINNED_GROUPED_FORMAT` in
`tests/test_format_numbers.py` shrinks to `{}` in the same commit.

**Status: open.** Recorded here so the pin is a decision, not a leftover.
---

## DF-26 — A duration writes its own two-decimal format instead of asking the unit

**Where:** `src/omni/ui/shell/controller.py:1395` — `f"{seconds:.2f}"` /
`f"{seconds:.1f}"` for the timing line in the status bar.

**What it does:** the digits are Latin, so the numeral rule holds, and nothing on
screen is wrong today. What is wrong is the shape: this is the one number on a
screen that decides its own decimal places instead of asking
`omni/format/numbers.py`, which is what every other surface does. The next change
to how the program writes a number will not reach this line.

**Found:** 2026-12-11, in the number audit of the design patch. Left as it is by
decision: it is not a rule break, it is deferred tidying.

**What "fixed" means:** the line calls `number_text(seconds, "number", places=…)`,
and `tests/test_format_numbers.py`'s scan covers `f"{…:.2f}"` as well as the
grouped formats it already refuses.

**Status: open, deferred.** Recorded so the omission is a decision.
## DF-27 — Three number-formatting names exist in two or three modules each

`fold_digits` is defined in both `extract/normalize.py` and `values/text.py`,
`format_amount` in `analysis/cross_source/amounts.py`, `extract/normalize.py` and
`ui/components/numbers.py`, and `format_number` in `ui/components/numbers.py` and
`viz/shaping.py`. This is the same hazard as `arabic_digits`: a file that imports
one of these names gets whichever module the import line happens to name, and the
two do not always agree about digits, separators or sign.

**Why it is not fixed here:** this patch is about which digits the user sees. Each
of the three pairs is a separate change with its own callers and its own tests, and
renaming them under a digits patch would bury the rename in unrelated diff.

**What "fixed" means:** one name per job. The pairs that are the same job collapse
into one function; the pairs that are genuinely different get different names, the
way `arabic_digits` became `to_arabic_digits`. Until then they are listed by name in
`SAME_NAME_ALLOWED` in `tests/test_no_namesake_imports.py`, with this number as the
reason, so the test stays green while the work is open.

**Status: open.** Numbering: DF-25 and DF-26 arrive in the design patch on the same
base; this entry is written as 27 so the two patches do not collide.

## DF-22 — The fuzz harness sits outside CI, so a rename can break it silently

The bounded CI test step runs with `--ignore=tests/fuzz`, so `tests/fuzz/readers.py`
and `tests/fuzz/hostile.py` are never imported there. Renaming
`omni.readers.bank.read_statement` to `read_statement_file` broke the import in
`tests/fuzz/readers.py` and nothing in CI said so; it was found by hand while a
separate test module hit the same import. The manual fuzz run would have failed at
import time, and the CI stayed green.

**Fixed now:** the harness imports the new name (the fuzz target key stays
`"read_statement"`, it names a target, not a function), and the import is checked
with `python -c "import tests.fuzz.readers, tests.fuzz.hostile"`.

**Still open:** nothing imports the harness in CI, so the next rename can rot it
again. The gate that would catch it is one line in the test step (an import of both
modules, or a collected smoke test), and it is not there yet.

**Status: open (the missing gate).** Debt, not started. No test pins it yet.

## DF-30 — Three fuzz targets measured the refusal path only

`tests/fuzz/hostile.py`'s `OFX_TEXT` seed was a document the reader refuses
(`OMNI-RDR-055`: the OFX document has no statement transactions), so the
`read_ofx`, `read_statement` and `read_statement_file` targets never reached a
parsed statement: every case they ran measured the refusal, and a green fuzz run
said nothing about reading. Measured: `read_ofx` and `read_statement` both refused
the seed, while `detect_statement_format` answered `ofx`.

**Fixed:** the seed is a document the reader parses (`Statement(fmt='ofx',
account='1234567890', currency='EGP')`), `read_statement_table` has a target of its
own, and a second seed (`statement_rows`) keeps a two-transaction statement with a
known shape (two rows, nine columns) so the row path has its own case.

**Still open:** nothing checks that a target reaches the success path. A seed that
the reader refuses looks exactly like a passing target, so the next bad seed can
hide the same way.

**Status: open (the missing check).** Debt, not started. No test pins it yet.

## DF-31 — `startswith("-")` on a string that carries a direction mark

Once a negative amount is written with `\u200e` before the sign (LEFT-TO-RIGHT
MARK, so the minus stays on the reading-left in an RTL cell), `text.startswith("-")`
is false for it. `reporting/numbers.py` used exactly that test to turn a negative
into brackets, so the printed report wrote `\u200e-1,250.00` where the accounting
column asked for `(1,250.00)`. Measured in `test_reporting_export_defects.py`.

**Fixed:** the check skips the mark first (`reporting/numbers.py`,
`ui/components/numbers.py`), and the shim keeps the mark outside the brackets:
`(1,250.00)`, not `(\u200e-1,250.00)`.

**Rule for the next reader:** any sign check on formatted text has to strip
`\u200e`/`\u200f` before it looks at the first character. Swept the tree: the
remaining `startswith("-")` sites (`ingest/locale.py`, `connectors/erp.py`,
`connectors/dbapi.py`, `ui/components/data_table.py`) run on raw input or on text
that carries no mark yet, so they are correct today.

**Status: fixed.** Tests: `test_reporting_export_defects.py`,
`test_format_numbers.py`.

## DF-32 — two tests disagree about how a percentage rounds

`format_percent(0.25)` has two answers in this tree, and both are written down
as rules:

- `tests/test_format_numbers.py::test_the_delta_line_drops_the_sign_because_the_arrow_carries_it`
  asserts `"0.3%"`, and `test_a_negative_percentage_stays_negative_in_the_rule`
  asserts `12.25% -> "12.3%"`. `test_ui_render_chain.py::test_a_half_cent_is_rounded_up_to_the_cent_it_prints`
  asserts `0.005 -> "0.01"`.
- `tests/test_ui_render_chain.py::test_format_number_and_percent_show_a_dash_for_a_value_nobody_computed`
  asserts `format_percent(0.25) == "0.2%"`.

The code rounds with `ROUND_HALF_UP` in one place (`format/numbers.py`,
`_rounded`), so the second test fails and has been failing on `main` since
before `d900f65`; it only stayed hidden because the assertion above it failed
first. The rounding is not "the `Decimal` default": it is explicit.

Measured with `ROUND_HALF_EVEN` instead, six values, four kinds:

| value | number | money | percent (1 place) |
| --- | --- | --- | --- |
| `0.25` | same | same | `0.3%` -> `0.2%` |
| `0.35` | same | same | same |
| `1.005` | `1.01` -> `1` | `1.01` -> `1.00` | same |
| `2.675` | same | same | same |
| `-0.25` | same | same | `-0.3%` -> `-0.2%` |
| `125000.5` | same | same | same |

**Status: closed (2026-12-11).** The rule is `ROUND_HALF_UP`, everywhere, and it
stays: half a piastre rounds up, which is what the invoices and the office's Odoo
do, and a second rounding mode would put the same amount one piastre away from
Odoo. One mode in the program beats a theoretically tidier one.

The odd test was the one in `test_ui_render_chain.py`: it asserted `0.2%`
(`HALF_EVEN`) and was written without seeing the money rule. It now asserts
`0.3%`, and `test_format_numbers.py::test_the_display_rule_rounds_half_up_and_nothing_else`
guards the mode in the source itself, so the next reader measures before arguing.

## DF-33 — the changed-file CI gates only cover the last commit

`pr-checks.yml` computes its file list with
`git diff --name-only "$BASE" HEAD`, where `BASE` is the pull request's base sha
or `'HEAD~1'`. On `workflow_dispatch` there is no pull request, so `BASE` is
always `HEAD~1`: the format check and the type check see only the last commit's
files. A push of two commits leaves the first commit's Python files unchecked by
both gates, and the run still comes back green.

**Fixed (2026-12-11):** the base is now a computed step
(`.github/workflows/pr-checks.yml`, "Base commit for the changed-files gates"),
in this order: the dispatch input `base`; the pull request's base sha; the merge
base with `origin/main`; the commit of the last successful run of this workflow
(`gh run list`, which is why the job now asks for `actions: read`); and only then
`HEAD~1`. The step prints the base and the commits under check, so a run that
checks nothing says so instead of looking green.

**Status: fixed.** Pushing one commit per run is still tidier, but it is no longer
what makes the gate cover the change.

## DF-34 — a number column shows ragged decimals (open question, not a defect)

Now that a number is written with its own decimals, a column of them reads
`0.31` / `0.5` / `1.25`: the same column, three widths. That is the rule working
as decided, not a bug — the alternative (pad every cell to the column's widest
value) is a *column* rule, not a number rule, and it would print a zero the
value does not have.

**Status: open question for the owner.** Recorded so it is not "fixed" by
accident: padding belongs to the table renderer, and only if a person asks for
it. Money columns are unaffected; they are always two places.

## DF-35 — two UI tests fail per run, and the worker crashed first

On this machine, the CI's own suite command
(`pytest -q -n auto -m "not slow and not benchmark" --ignore=tests/fuzz`) ends
with two failures, and each run a **different** pair:

- run on `cb31834`: 8 failed, 5852 passed. Failures included
  `test_ui_b_theme.py::test_the_window_still_holds_its_parts_after_two_switches`.
- run on `b243f0b`: 2 failed, 5858 passed. Failures were
  `test_template_cards.py::test_a_card_that_drew_another_shape_says_so_on_hover`
  and `test_ui_b_theme.py::test_the_dark_window_has_no_light_panel`.

Each failure is preceded by `[gw0]/[gw1] node down: Not properly terminated`, and
there are exactly two of those lines per run. The same tests pass when run alone
(`2 passed in 4.36s`), and the whole file set passes serially (`33 passed`).
Two different commits, two different failing tests, same crash signature: the
failure follows the worker, not the code.

**The same command on GitHub Actions (`run 48724969631`, commit `2430d3f`):
`5843 passed, 54 skipped, 1 xfailed` in 7:46, every step green, and not one
`node down` line in the log.** So the crash follows this machine, not the code:
GitHub's runner ran the same suite with the same `-n auto` and no worker died.
The skip difference (54 there, 37 here) is the Arabic tesseract data, which the
runner installs and this machine does not.

**Status: open, local only.** The gate is trustworthy on CI and unreliable on
this machine. The next step is still to find what kills the offscreen worker
here (segfault in one UI test, or memory pressure with `-n auto`), but no code
change is owed for it, and a red local suite with a `node down` line should be
read as this defect, not as a failing build.

## DF-36 — the golden tolerance accepts a chart that changed a third of its pixels

`tests/test_viz_golden_images.py::test_a_mark_matches_its_golden_image` بيقارن
متوسط الفرق المطلق للبكسل، وسقفه `GOLDEN_TOLERANCE = 2.0` من ٢٥٥.

**المقاس:** الصور التسعة اتغيّرت في `e43ad54` (مساحة رسم أكبر + تسميات)، والفرق
المقيس بعد توحيد الحجم بين **4.95** و**34.16**، ونسبة البكسلات المتفاوتة بين
**4.28٪** و**37.15٪**. التست عدّى على الرسم الجديد لأنه بيقارن الصورة بالنسخة
الملتزمة الجديدة، **لكنه كان هيقبل رسم بيختلف في تلت الصورة** لو الحجمين متساويين.

وفي نفس الدفعة اتكسرت تسميات محورين: `calendar_heatmap` بقى بيحط «٠..٦» مكان
أسماء الأيام، و`bullet` بقى بيحط «٠..٣» مكان أسماء البنود — بسبب
`_value_axis_numbers` اللي كانت بتحط formatter أرقام على أي محور مش محور X.
البوابة اللي لقطتها هي `check_baseline.py` (بصمة sha256)، مش تست الرسم.

**البصمة اتحدّثت:** 11 December 2026، على رندر v021 + إصلاح تسميات
المحاور (`_axis_carries_words`) + هامش radar + تسميات sunburst بره القرص.

**الحل المقترح (مسجّل، مش منفّذ):** التست يقارن **بالبصمة** زي `check_baseline.py`
(صارم)، ويسيب التفاوت لحالة واحدة بس — الصور اللي فيها رسم مولّد مش قابل
للتثبيت بايت-ببايت. **القرار مفتوح.**

## DF-37 — the arrow in a chart label points against the Arabic reading direction

The hierarchy column carries ``الإيرادات→الخدمات``, and the label draws it as it
came. In an RTL paragraph the first word lands on the right, so the reader meets
«الإيرادات» first and then an arrow that points **right**, back the way they
came, before «الخدمات». Measured on the rendered image: the arrow glyph is
U+2192 (RIGHTWARDS ARROW), which the bidi algorithm does not mirror, so the
picture says «الخدمات ← الإيرادات» while the data says the opposite.

The same string form feeds the edge marks (`source→target` in `_edges`), so a
sankey or a network label carries the same reversal.

**Status: open.** The fix is to draw U+2190 (or `shape()` the arrow for RTL)
when the paragraph direction is RTL. Not changed before the 0.1.6 delivery, so
the drawing behaviour stays what this release was measured on.

## DF-38 — a figure narrower than the cell still has nowhere to go

`fitted_words` now keeps a figure whole or drops it, never a part of it, and it
carries the figure to the end of the line when the cut would fall before it.
Measured: at 100px the note draws «قيد … 5,000.00» and at 80px «… 5,000.00».

Below the width the figure needs on its own, the figure is dropped: at 60px the
note draws «قيد من …». Nothing wrong is shown, but the amount the reviewer came
to read is not on the screen. The row cannot show it either, because a row has a
fixed height and the delegate draws one line.

**Status: open.** The fix is a second line for the note cell when the figure does
not fit on the first, which needs a per-row height in `DataTable` and a wrap flag
in the delegate. Not done in the delivery of 0.1.7.

## DF-39 — the hexagons are stretched, so a point can miss its nearest cell

`bin2d(grid="hex")` rounds in axial coordinates whose two axes carry different
steps: `stepx = spanx / binsx` and `stepy = spany / binsy`. Unless the two spans
divide by the same ratio, the "hexagon" is stretched and the cube round picks the
cell that is nearest in the stretched metric, not on the screen.

Measured on 4000 uniform points in a 100 × 100 plane, a 40 × 30 grid: 1206 cells,
every point binned, the worst point sits 2.79 from its cell centre where a regular
hexagon of that size covers 1.9, and 44 of the 1206 centres fall outside the
plane (the boundary cells, which is expected).

**Status: open.** The fix is to derive one step from the other — take the smaller
of the two spans as the hexagon's size and let the grid end short on the longer
axis — so a cell is a real hexagon. The centre formula itself is fixed: before
it displaced the centre by `0.5 * q * stepy`, up to 55 units in a 100-unit plane,
which drew the hexagons outside their own data (DF measured, now 2.79).

## DF-40 — the money font has no tabular figures, so digit widths differ

The grid paints numbers with the app font at `font_size("base")` and asks for the
`tnum` feature (`CellDelegate._paint_words`). The app font is Tajawal, which has
no tabular figures: measured at pixel size 11 on Linux, the ten digits advance
6.062, 4.109, 5.266, 5.453, 6.078, 5.656, 5.750, 4.641, 5.891, 5.750 — six
distinct widths, and setting `tnum` does not change any of them.

Alignment in the money column therefore comes from right-alignment plus the
whole-pixel cell rect, not from equal digit widths: `test_ui_grid_pinned_total`
checks that every number in a column ends on the same pixel, which holds for
right-aligned text in an integral rect.

**Status: fixed.** A number cell is drawn one character per cell, every cell the
width of the widest digit in the font rounded up to a whole pixel
(`digit_pitch`), starting at a whole pixel and right-aligned by cells
(`draw_at_pitch`). The fractional tail is the last three cells in every figure,
so the decimal point sits at `right - 3 * pitch` no matter how long the integer
part is. `fitted_words` takes the same measure, so a figure is elided by the
width it is drawn with, and the total row draws its figure the same way.

`test_the_decimal_tail_is_the_same_pixels_in_every_row` renders
`505,000.00 · 5,005.00 · -51,981.00 · 1.00` in one column and requires the ink of
the last three cells to be the same pixels in every row. On Linux the four rows
now end at one pixel; before this the right edge moved by a pixel per row
(853/854 on Windows).

## DF-41 — the Windows suite job spends its whole timeout outside pytest

`windows.yml` gives the "Suite on Windows" job `timeout-minutes: 90`. The pytest
step itself finishes in 17–19 minutes (`6878 passed, 65 skipped, 1 xfailed, 12
failed in 1025.65s` in run `48816937715`, `12 failed, 6781 passed … in 1159.77s`
in run `48774537126`). The job then sits until the timeout fires, and the run is
reported `cancelled` even though the suite finished: in both runs the last log
line before the timeout is `##[error]The operation was canceled.` inside
`Cleaning up orphan processes`.

So roughly seventy minutes of runner time per run go to setup and cleanup, and
every full Windows run ends as "cancelled" instead of green or red. The suite's
own summary is still in the log, so the result is readable — but the check on the
run is not.

**Status: open.** Proposed, not applied: `timeout-minutes: 150` for the suite job
so cleanup can finish inside it, plus an explicit time limit on the cleanup step
so a stuck `Cleaning up orphan processes` cannot eat the job. The parent asked
for this to be scheduled after the 0.1.7 delivery, so it is recorded here and
not changed in `windows.yml`.

## DF-42 — the plugin isolation tests cannot pass on Windows, measured

`tests/test_plugin_isolation.py` asserts that the sandbox enforces five POSIX
limits (`address-space`, `cpu-time`, `file-size`, `open-files`,
`child-processes`). On Windows the sandbox reports two
(`address-space`, `child-processes`) and the quota test fails with
`OSError: [WinError 1816] Not enough quota is available to process this command`,
so four tests fail there:

- `test_the_declared_limits_are_the_ones_the_platform_enforces`
- `test_a_plugin_cannot_write_a_file_past_the_ceiling`
- `test_a_result_says_which_limits_were_in_force`
- `test_a_process_the_plugin_starts_cannot_see_the_hosts_token`

Measured on Linux, the same file alone: `13 passed in 6.00s`. Measured on
Windows (run `48816937715`): the assertion diff is
`('address-space', 'child-processes')` against the five POSIX names, so the
sandbox is not reporting the limits the tests require on that platform.

**Status: open.** This is a platform capability gap in the sandbox, not a test
flake: Windows job objects do not expose `cpu-time`, `file-size` or `open-files`
the way the POSIX path does. Either the sandbox grows a Windows equivalent for
those three, or the tests state which limits the platform can enforce and skip
the rest with the reason. Not decided in this run.

## DF-43 — the product's own archives carry the platform's name in their header

`zipfile.ZipInfo` takes "version made by" from the platform that wrote it: 0 on
Windows, 3 elsewhere. The corpus generator now pins it, so the committed bytes
and their recorded SHA-256 are the same on both systems.

Two writers in the product build their entries the same way and are not pinned:
`src/omni/storage/xlsx_direct.py` (a workbook the user exports) and
`src/omni/commercial/support.py` (the support bundle the user sends). Measured on
one corpus workbook: the same content written with `create_system = 0` instead of
3 differs in 9 bytes out of 4965, all inside the zip's central directory, with
every member byte-identical and the file the same size.

**Status: open, no user-visible effect measured.** No number, cell or row changes;
`ExportResult` records path, rows, sheets, bytes and seconds and no digest, so
nothing the user reads depends on those nine bytes. Recorded because it is the
same class as the Windows test failure, and it becomes a real defect the day an
export digest is shown or compared.

## DF-44 — the PDF button is deferred by a written decision, not missing by accident

زرار PDF متأجل بقرار مكتوب في `src/omni/ui/shell/controller.py:786` لأنه بيحتاج
LibreOffice على جهاز المستخدم. الحل: الزرار يظهر بس لو `shutil.which("soffice")`
موجود، ومعاه سطر بيقول إيه المتاح.

**What the tree does today.** The report export offers Word and HTML and nothing
else: the save dialog's filter is `"وورد (*.docx);;HTML (*.html)"`
(`src/omni/branding/strings/ar.json:193`), and any other suffix is rewritten to
`.docx` (`controller.py:813`). The writer already understands `.pdf`:
`reporting/table_report.py:483` sends it to `to_pdf`, which is covered by three
tests in `tests/test_reporting_export.py` (one of them skips when `soffice` is
absent). So the gap is one screen of wiring, not an engine.

**Why it was left out, in the words of the code that left it out** (`controller.py:786`):
«PDF مش هنا بقصد: بيحتاج LibreOffice متسطّب على الجهاز، وده مش مقيس على ويندوز،
ومحمد مش هيشوف زرار بيفشل عنده.»

**What happens on a machine without a converter, measured.** `to_pdf` asks
`shutil.which("soffice")`; when it is missing it raises
`ReportError(... is not installed; PDF export has no converter)` — pinned by
`test_pdf_refuses_without_a_converter`, which stubs `which`. The screen's
`export_report` catches it and shows a red notice, so a button added without a
capability check is exactly the button that decision was protecting the reader
from.

**Costs, measured 2026-12-11:**

| option | cost |
| --- | --- |
| show the button only when `soffice` exists | **0 MB** |
| ship LibreOffice | **323 MB** installed on this machine (`du -sh /usr/lib/libreoffice`) |
| a pure-Python PDF writer | reportlab 1.9 MB + arabic-reshaper 0.0 MB + python-bidi 0.5 MB = **2.4 MB**, with Arabic shaping and bidi becoming our work |

**Status: open by decision.** The chosen fix is the first row: the button appears
when the converter is there, and a line beside it says what is available when it
is not. It ships with the Plotly drawing work, so the interface changes once.

# العيوب المفتوحة

## دفعة مراجعة 15 عدسة — 12 ديسمبر 2026 (DF-60 … DF-212)

153 بند وصلوا من 14 عدسة مراجعة، كلهم مقاسين على `8f0d0d6`. الترقيم من `DF-60` متسلسل،
ومفتاح العدسة والبند الأصلي في عنوان كل واحد (`DF-nn [المفتاح · العدسة]`)، فالتتبع
ممكن من العنوان من غير جدول.

| العدسة | البنود | المدى |
| --- | --- | --- |
| الأمان | 6 | DF-60 … DF-65 |
| الحسابات | 5 | DF-66 … DF-70 |
| الضرائب والالتزام | 8 | DF-71 … DF-78 |
| الاختبارات | 11 | DF-79 … DF-89 |
| الأداء | 10 | DF-90 … DF-99 |
| التبعيات والتراخيص | 9 | DF-100 … DF-108 |
| البناء والتغليف | 8 | DF-109 … DF-116 |
| السجل | 8 | DF-117 … DF-124 |
| التقارير والتصدير | 14 | DF-125 … DF-138 |
| الاستيراد والمدخلات | 17 | DF-139 … DF-155 |
| الواجهة | 6 | DF-156 … DF-161 |
| التوصيل | 8 | DF-162 … DF-169 |
| التوثيق وإعادة البناء | 16 | DF-170 … DF-185 |
| العربي | 27 | DF-186 … DF-212 |

**المصلوح في نفس الليلة (9 بنود):** DF-60 (S1 حقن SQL في مسار ض.ق.م) · DF-66 (MONEY-10 تاريخ
فراغ) · DF-67 (MONEY-4 خانات العملة) · DF-68 (MONEY-5 مبلغ 13 رقم) · DF-69 (MONEY-6 تقسيم سالب)
· DF-70 (MONEY-7 إجمالي ض.ق.م.) — كلهم في `c7fa945` · DF-188 (AR-25 جمع الحصيلة) · DF-189 (AR-26
«الطبقة») · DF-212 (AR-27 «الأوراق») — في `74fe073`. كلهم بتستاتهم في
`tests/test_release_blockers_2026_12_12.py`.

**مصلوح جزئيًا (2):** DF-139 وDF-140 (A5/A6) — المعاينة بقت تقرا الفاصل على العمود كله في
`357864a`، وفاضل عمود فيه الشكلين مع بعض.

الباقي **142 بند مفتوح**.

## DF-60 [S1 · الأمان] [مانع] — اسم عمود من الملف لسه بيتحط في SQL على مسار ض.ق.م
- الموضع: `src/omni/ui/shell/assurance_screen.py:819-826` (head 8f0d0d6): `period` في الفرعين (819-822) و`SUM("{source.vat_column}")` و`FROM "{source.view}"` (825-826) بين حرفي تنصيص من غير مضاعفة. نفس الصنف في `table_report.py` و`vat_sources.py:160` اتصلح في 8f0d0d6 بـ`quote_name`؛ السطور دي فاتت.
- القياس: DuckDB 1.5.6، جملة مبنية بنفس شكل 819-826 على جدول فيه عمود `ضريبة` رقمي وعمود `فترة` نصي، و`vat_column` = `ضريبة") , (SELECT string_agg(content,'') FROM read_text('/tmp/sqlt/secret.txt')) AS leak, sum("ضريبة` → النتيجة رجّعت `ok\n` (محتوى الملف) كعمود في الصفوف.
- الأثر على محمد: ملف من عميل فيه عمود ضريبة اسمه فيه `"` يخلي البرنامج ينفّذ SQL من الاسم: يقرا أي ملف على جهازه ويطلّعه في التقرير، أو يكتب/يستبدل ملفات — من غير أي رسالة خطأ.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-61 [S3 · الأمان] [مانع] — بناء من الرأس ده ما يقبلش أي ترخيص: مفيش مفتاح ثقة في الشجرة
- الموضع: `src/omni/commercial/activation.py:206` (`BUILTIN_KEYS` = `src/omni/commercial/trusted_keys`) و`:218-224` (الرجوع لمجلد العميل أو متغير البيئة)؛ `packaging/omnianalyzer.spec:61-67` بيضم المجلد لو موجود.
- القياس: مقروء من الكود مش متشغّل — فحصت الشجرة (1489 ملف): مفيش مجلد `trusted_keys` ومفيش أي `*.pub`، فـ`load_trusted_keys` بيروح على `%LOCALAPPDATA%\OmniAnalyzer\keys` (مكتوب في `packaging/COMMERCIAL-INTEGRATION.md:135`) وده مجلد العميل يقدر يستبدله بمفتاحه.
- الأثر على محمد: العميل اللي دفع يتقفل بعد التجربة لأن ترخيصه مرفوض (untrusted_key)؛ ولو المفتاح اتحط في مجلد العميل، العميل يقدر يصدر لنفسه تراخيص مفتوحة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-62 [S4 · الأمان] — قارئ CAMT.053 بيستخدم محلل XML غير محصّن
- الموضع: `src/omni/bank/camt053.py:11` و`:55` (`xml.etree.ElementTree` مع `# noqa: S314`)، بينما `src/omni/readers/bank.py:16` و`src/omni/ingest/reports.py:19-29` بيستخدموا defusedxml. مش موصول بالشباك: الواجهة بتمر على `src/omni/imports/statement.py:17`، والموديول مكشوف كـAPI عام (`bank/__init__.py:14`) ومستخدم في `tests/fuzz/readers.py:14`.
- القياس: شغّلت محلل stdlib على مستند 281 بايت فيه كيانات متداخلة → النص الممدود 100,000 حرف (×356)؛ بزيادة المستويات بيقفل الذاكرة.
- الأثر على محمد: كشف حساب XML ملعوب فيه بيعلّق البرنامج أو يوقّفه بدل ما يقراه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-63 [S5 · الأمان] — كلمة سر الملف المقفول على سطر الأوامر
- الموضع: `src/omni/cli/main.py:819` (`--password`).
- القياس: مقروء من الكود مش متشغّل.
- الأثر على محمد: كلمة السر بتظهر في قائمة العمليات وفي تاريخ PowerShell، وأي حد على الجهاز يشوفها.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-64 [S6 · الأمان] — دالة إخفاء الأسرار مبتوصلّهاش الكلمة نفسها
- الموضع: `src/omni/connectors/dbapi.py:1422` (`scrub(text, *secrets)`) و`:1435` (النداء بدون أي سر)؛ نفس النداء في `src/omni/ui/shell/db_connect.py:142,173` و`src/omni/connectors/engines.py:168,176,189`.
- القياس: مقروء من الكود مش متشغّل.
- الأثر على محمد: كلمة سر قاعدة بيانات فيها `;` أو `&` ممكن يظهر جزء منها في رسالة الخطأ على الشاشة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-65 [S7 · الأمان] — ملف المفتاح بيتكتب قبل ضبط صلاحياته
- الموضع: `src/omni/storage/crypto.py:127` (فتح `.tmp` والكتابة) ثم `:134` (`chmod 0o600`).
- القياس: مقروء من الكود مش متشغّل.
- الأثر على محمد: على لينكس فيه لحظة الملف فيها بصلاحيات افتراضية فيقدر غيره يقراه؛ على ويندوز chmod مش بيفعل حاجة، والمحتوى ملفوف بـDPAPI.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-66 [MONEY-10 · الحسابات] — خلية تاريخ من غير وقت بتتحول فراغ في عمود فيه وقت [مانع]
- الموضع: `src/omni/ingest/infer.py:185` (الفرع `ColumnKind.DATETIME` يبدأ في `:181`)
- القياس: شغّلت `ingest()` على نفس ملف xlsx فيه عمود تاريخ (2026-01-15، 2026-01-16 10:30، 2026-01-17): على f3f07ab طلع `[2026-01-15 00:00, 2026-01-16 10:30, 2026-01-17 00:00]`، وعلى 8f0d0d6 طلع `[None, 2026-01-16 10:30, None]` والنوع لسه `timestamp[us]` ومفيش تحذير. مقاس، مش مقروء من الكود.
- الأثر على محمد: أي شيت فيه عمود تاريخ مختلط بيفقد تواريخه في صمت، فتجميع ض.ق.م. بالشهر والأعمار وفلاتر التاريخ بتتحسب على صفوف ناقصة.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-67 [MONEY-4 · الحسابات] — عملات بثلاث خانات عشرية والين بتتعرض بخانتين
- الموضع: `src/omni/format/numbers.py:254` و`src/omni/branding/money.py:18-34`
- القياس: `money_text(Decimal("1234.567"), unit="KWD")` → «1,234.57»، و`report_number(Decimal("1234.567"), "KWD", "")` → «1,234.57»، والين 1234.567 → «1,234.57»؛ بينما `Money(Decimal("1234.567"), KWD).format()` → «1,234.567 KWD». مقاس بالتشغيل.
- الأثر على محمد: في مصر صفر؛ لو باع نسخة لمكتب خليجي، الخانة الثالثة بتتشال من الشاشة والتقرير والعمود مايجمعش على الإجمالي اللي جنبه.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-68 [MONEY-5 · الحسابات] — مبلغ 13 رقم صحيح أو أكتر بيفشل استيراد الشيت بخطأ إنجليزي
- الموضع: `src/omni/ingest/infer.py:32-34` (decimal128(18, 6)) و`:159-163`
- القياس: شغّلت `ingest()` على xlsx فيه 1,234,567,890,123.45 → `ArrowInvalid: Decimal type with precision 19 does not fit into precision inferred from first array element: 18`. مقاس.
- الأثر على محمد: الملف كله بيرفض، والرسالة إنجليزي مش عربية. نادر بالجنيه، بيحصل في عملات بأسعار كبيرة.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-69 [MONEY-6 · الحسابات] — تقسيم مبلغ سالب بيضيّع قرش
- الموضع: `src/omni/values/money.py:299-306`
- القياس: `Money(Decimal("-100.00"), EGP).allocate([1,1,1])` → -33.33 × 3 = **-99.99**، والوعد في نفس الدالة (`:272-276`) إنها ماتضيّعش قرش. مقاس. مفيش كود في `src` بينادي `allocate` حاليًا (التستات بس).
- الأثر على محمد: صفر لحد ما حد يستخدمها لتقسيم إشعار دائن أو خصم، ساعتها القرش بيروح.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-70 [MONEY-7 · الحسابات] — إجمالي مطابقة ض.ق.م. الكلي ≠ مجموع الفترات المعروضة
- الموضع: `src/omni/fiscal/vat.py:199-202`
- القياس: `reconcile_three_way` بثلاث فترات كل واحدة 140.004 → الفترات 140.00 × 3 = 420.00 والإجمالي 420.01. مقاس. مش معروض على الشاشة حاليًا (`ui/shell/assurance_screen.py` بيعرض الفترات بس).
- الأثر على محمد: صفر دلوقتي؛ بيبان أول ما حد يعرض الإجمالي، وساعتها الرقم مش هيساوي مجموع اللي فوقه.
- الحالة: مفتوح — مسجّل 2026-12-12
- **الحالة: اتصلح في `c7fa945`** (12 ديسمبر 2026) — تست في `tests/test_release_blockers_2026_12_12.py`


## DF-71 [TA-9 · الضرائب والالتزام] — نسبة إهلاك قيمتها «1» بتتحسب 100% في الشهر [مانع]
- الموضع: src/omni/assurance/depreciation.py:54 و:306
- القياس: حساب على مسار الكود: `_rate("1")` بيرجّع 1 لأن الشرط `rate > 1` مش بينطبق، و`monthly_rate` بيقسمه على 12 = 0.0833؛ أصل بـ120,000 بيطلع 10,000.00 في الشهر، والصواب 1% سنوي = 100.00. الكود نفسه ما اتشغّلش (البيئة عندي 3.10 والمشروع مطلوب 3.12). قبل الـdiff نفس الخلية كانت بترفض بـOMNI-ASS-005 (f3f07ab:292)، فالجديد إنه بقى بيطلّع رقم بدل ما يقف.
- الأثر على محمد: أصل مكتوب بنسبة 1% بيطلع إهلاك 100 ضعف، وده رقم هيتاخد في فحص ضريبي كإهلاك مبالغ فيه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-72 [TA-3 · الضرائب والالتزام] — الخصم والإضافة بيتحسب عند الحد بالظبط [مانع]
- الموضع: src/omni/fiscal/withholding.py:238
- القياس: الشرط `value < rule.threshold`. مبلغ 300 بحد 300 بيطلع 300×1% = 3.00، ونص المادة 59 المخزّن (docs/sources/eg-income-tax-law-91-2005-en.pdf، Article 59) بيقول «every amount more than three hundred pounds» يعني عند 300 الناتج 0.00؛ ونفسها عند 100 للمهن (Article 70، «in excess of 100 LE») = 5.00 بدل 0.00. مقروء من الكود + حساب بيدي، مش متشغّل.
- الأثر على محمد: فاتورة خدمات بـ300 جنيه بالظبط بيطلع عليها خصم مش مستحق، وأول فرق 3 جنيهات بيلاقيه مفتش بيشك في باقي التقرير.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-73 [TA-5 · الضرائب والالتزام] — استبعادات المادة 43 و56 مكررًا مش قابلة للتعبير [مانع]
- الموضع: src/omni/fiscal/incometax.py:143-171 و:101-140
- القياس: 6 حالات استبعاد في نص 151/2026 المخزّن (بيع جبري إداري أو قضائي، نزع ملكية للمنفعة العامة أو التحسين، تبرع أو هبة للحكومة أو وحدات الإدارة المحلية أو الأشخاص الاعتبارية العامة أو مشروعات النفع العام، تقديم العقار كحصة عينية في شركة مساهمة بحبس الأسهم 5 سنين، التبرع للأصول والأزواج والفروع، وتوزيعات الأرباح بين الشركات المقيمة في 56 مكررًا) مقابل 0 باراميتر في الدالتين. `real_estate_tax` و`dividend_tax` بيرجعوا رقم ضريبة في كل الحالات دي. مقروء من الكود والنص المخزّن، مش متشغّل.
- الأثر على محمد: في تصرف أو توزيع القانون بيستبعده، البرنامج هيدي رقم ضريبة مكانش المفروض يطلع، والتحذير الوحيد الموجود هو «تحتاج مراجعة مهني» العام.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-74 [TA-1 · الضرائب والالتزام] — مفيش شاشة ولا أمر ولا تصدير بيوصل لأي حساب ضريبي [مانع]
- الموضع: src/omni/ui/shell/b_shell.py:51-53، src/omni/ui/shell/controller.py:224-231، src/omni/domain/registry.py:51-73
- القياس: `grep -rln "omni.fiscal.(incometax|brackets|withholding|einvoice)" src/` بيرجّع ملف واحد بره الحزمة: registry.py؛ و`omni.fiscal.specific` مستورد في fiscal/__init__.py بس؛ و`omni/reporting/statements.py` ليه 0 مستدعي في src. التابات 8 (controller.py:224-231) مفيش فيهم ضريبة، والريبون 0 زرار ضريبي، وتعليق b_shell.py:51 بيقول «الضرائب» هترجع لما شاشتها تيجي.
- الأثر على محمد: ضريبة الدخل والخصم والإضافة وضريبة الفاتورة موجودين في الكود وبيمروا في الاختبارات، ومحمد مش قادر يوصلهم من البرنامج أصلاً.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-75 [TA-6 · الضرائب والالتزام] — أساس الإهلاك مش مكتوب على الشاشة: دفتري ولا ضريبي
- الموضع: src/omni/ui/shell/month_end_screen.py:152-166، src/omni/branding/strings/ar.json:635، src/omni/assurance/depreciation.py:249-260
- القياس: 0 ذكر لكلمة «دفتري» أو «ضريبي» في مفاتيح shell.depreciation.*، والعنوان «الإهلاك»؛ والحساب من عمر الأصل ومعدله في السجل، ونسب المادة 25 (5/10/50/25) مش مستخدمة في المسار ده، والمسار الضريبي في fiscal/depreciation.py ملوش شاشة. مقروء من الكود.
- الأثر على محمد: رقم محسوب على أساس عمر الأصل اللي هو كتبه، وممكن يتاخد في فحص ضريبي كأنه جدول القانون.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-76 [TA-4 · الضرائب والالتزام] — وصف المادة 43 في الحزمة لسه بالنص اللي الاستدراك شاله
- الموضع: src/omni/fiscal/data/eg-income-2026.json:67
- القياس: الحزمة بتقول «العقارات العينية»، وعمود «الصواب» في الاستدراك (docs/sources/eg-laws-149-150-151-2026-corrigendum-ar.pdf ص2، صف مادة 43) بيقول «العقارات المبنية». فرق كلمة واحدة، قريت الصفحة كصورة.
- الأثر على محمد: نسبة 2.5% زي ما هي، لكن وصف الوعاء اللي في الحزمة مش مطابق للنص الساري.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-77 [TA-8 · الضرائب والالتزام] — رابط مصدر حزمة المحاسبة جذر موقع الوزارة
- الموضع: config/packs/accounting-eg-2026.json:19
- القياس: `"url": "https://www.mof.gov.eg/"` = 0 مقطع مسار، وهو مصدر نسب المادة 25 و26 و27؛ الملف المخزّن والهاش مطابقين، والنسب مطابقة للنص الإنجليزي المخزّن. مقروء من الملفات.
- الأثر على محمد: الرقم صح، بس الرابط مش بيدل على المستند، فإعادة التحقق بعد سنة بتعتمد على الذاكرة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-78 [TA-10 · الضرائب والالتزام] — تسجيلات التوقيع مش بتتشحن في النسخة المبنية
- الموضع: packaging/omnianalyzer.spec:56-59، src/omni/assurance/signoff.py:65-70
- القياس: الـspec بيشحن config وdocs/sources وomni/fiscal/data، و0 ذكر لـdocs/signoff؛ ومجلد omni/signoff جوه الحزمة 0 ملف. فـ`signoff.root()` مش هيلاقي مجلد في التطبيق المبني، والحالة تفضل «غير مراجَع» حتى بعد ما حزمة تتوقّع في الريبو. مقروء من الكود والـspec، مش متشغّل على بناء.
- الأثر على محمد: اتجاه آمن (بيحذّر زيادة، مش بيطمّن)، بس التوقيع مش هيقفل التحذير في النسخة اللي بيبيعها.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-79 [TL-9 · الاختبارات] [مانع] — كاتب الإكسل المباشر بيقصّ الخانات على ٤، فنفس التصدير بيطلع برقمين
- الموضع: src/omni/storage/xlsx_direct.py:50-53 (`_STYLE_NUMBERS` فيها 0..4، و`_style_for` بتعمل `min(max(places,0),4)`) مقابل src/omni/format/numbers.py:291 و330 (السقف 6)
- القياس: شغّلته. جدول فيه (0.0000123، 1250000): `export_query(..., writer="xlsxwriter")` كتب `#,##0.000000` (بيعرض 0.000012)، و`writer="direct"` كتب `#,##0.0000` (بيعرض 0.0000)؛ و`column_places([0.0000123, 1250000.0])` رجّع 6. قبل النسخة دي الكاتبين كانوا بيكتبوا `#,##0.00` واحدة (src/omni/storage/xlsx_stream.py عند f3f07ab:148)، فالاتفاق انكسر هنا.
- الأثر على محمد: تصدير إكسل كبير (اللي بيستخدم الكاتب المباشر) بيطبع صفر مكان قيمة صغيرة، ونفس التصدير بالكاتب العادي بيطبع القيمة — نفس الملف، جوابين.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-80 [TL-10 · الاختبارات] — عمود رقمي فيه قيمة محتاجة ٧ خانات بيطبع صفر كدّاب على الورق
- الموضع: src/omni/format/numbers.py:291 و330 (`MAX_COLUMN_PLACES = 6` والقص) عبر src/omni/reporting/word.py:162
- القياس: شغّلته. القيمة 0.0000001: الورق (`_prepare`) طلع "0.000000"، والشاشة `number_text(Decimal("0.0000001"),"number")` طلعت "0.0000001". والمخالف صريح لقاعدة الملف نفسه في src/omni/format/numbers.py:8-12 («الرقم ما يتقرّبش لصفر»).
- الأثر على محمد: تقرير مطبوع فيه خانة تقرا صفر وهي مش صفر — نفس العيب اللي القاعدة دي اكتبت عشانه، بس في نطاق أضيق (أقل من 0.0000005).
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-81 [TL-1 · الاختبارات] — بوابة صور الرسوم بتقبل رسم فيه رقم غلط
- الموضع: tests/test_viz_golden_images.py:32 و248-254 و267
- القياس: شغّلته في نسخة من الشجرة (matplotlib 3.11.2): قيمة عمود واحد في رسم bullet +10% → فرق 0.572 (بيعدّي)، +30% → 3.306 (بيتلقط)؛ وإرجاع عيب تسميات المحاور → 23.055.
- الأثر على محمد: شارت في تقرير عميل فيه رقم سلسلة غلط يقدر يعدّي البوابة الخضراء.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-82 [TL-2 · الاختبارات] — تست «المحركين بيطلعوا نفس النتايج» بيقارن بايثون بنفسه
- الموضع: tests/test_analysis_dedup.py:80-86 مع src/omni/analysis/dedup.py:303-304 وrust/omni_dedup/src/lib.rs:128
- القياس: شغّلته (الملف ضمن دفعة 86 passed). `backend()` بيرجّع "python" في تثبيت نضيف، فالناداءين بيروحوا لنفس المسار. مقروء من الكود: مسار Rust بياخد (values, threshold) بس، فـblock_prefix وsame_length_only وmax_comparisons بيتجاهلوا، وسقف الرفض (dedup.py:230-241) مش بيتنفّذ؛ و.github/workflows/verification.yml:41 بيعمل cargo build من غير ما يثبّت الامتداد أو يشغّل تست بعده.
- الأثر على محمد: لو الامتداد اتثبت يوم، البحث في عمود أسماء كبير مش هيرفض — هيتجمّد، ومفيش تست هيمسك الفرق.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-83 [TL-3 · الاختبارات] — تستات قواعد البيانات الحية بتأكد `>= 0`
- الموضع: tests/test_connectors_integration.py:117 و122
- القياس: شغّلته: 28 skipped (مفيش DSN متصدّر)، والادعاءين `assert ... >= 0` — أي كونكتور بيرجّع صفر صفوف بيعدّي.
- الأثر على محمد: قراءة من SQL Server/Oracle مفيش عليها فحص حقيقي، وأي عطل فيها مش هيبان في البوابة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-84 [TL-5 · الاختبارات] — تست «كل رقم = قيمة المحرك» بيقارن المحرك بنفسه، وعيب دقة مستخبّي وراه
- الموضع: tests/test_reporting_golden.py:81-97 و70-72؛ والعيب في src/omni/reporting/model.py:162-165
- القياس: شغّلته. `value_from` على 99,999,999,999,999.99 رجّع 99,999,999,999,999.98، وعلى 12,345,678,901,234,567.89 رجّع 12,345,678,901,234,568؛ ومفيش ولا تست بينادي `value_from` (فحص الشجرة كلها). الأثر صفر دلوقتي لأن `engine.formula` ملوش نداء في src خارج التستات.
- الأثر على محمد: لا شيء اليوم؛ الخطر إن أول صف مجموع يتحسب في تقرير هيطبع رقم مختلف بأقرب قرش لو المبلغ ١٥ رقم وأكتر، والتست اللي المفروض يحرسه مش هيلقطه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-85 [TL-4 · الاختبارات] — تستات الملفات العدائية والبطيئة خارج بوابة الـPR
- الموضع: .github/workflows/pr-checks.yml:174 مقابل .github/workflows/nightly.yml:49
- القياس: مقروء من الوركفلو مش متشغّل: 57 تست في tests/fuzz/ و7 تستات slow/benchmark بيتشغّلوا بالليل أو يدوي بس.
- الأثر على محمد: تعديل في قارئ ملفات ممكن يعدّي كل بوابة الـPR ويكسر على ملف عدائي لحد اليوم اللي بعده.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-86 [TL-11 · الاختبارات] — تست جديد بيفشل بدل ما يتخطى على جهاز من غير PySide6
- الموضع: tests/test_p1_46_negative_axis.py:96 (بيستورد omni.ui.shell.dashboard جوه التست)، وأخوه في :116 بيعمل importorskip صح
- القياس: شغّلته: `pytest tests/test_p1_46_negative_axis.py` من غير PySide6 → 1 failed, 1 skipped (ModuleNotFoundError من src/omni/ui/shell/breadcrumbs.py:5).
- الأثر على محمد: مفيش على النسخة اللي بتتسلّم (الـCI بينصّب [ui])؛ بيضر أي حد بيشغّل الشجرة بـ.[dev] بس.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-87 [TL-6 · الاختبارات] — تستان بيقارنوا القيمة بنفسها
- الموضع: tests/test_assurance_sampling.py:160 (`sample.fingerprint() == sample.fingerprint()`) وtests/test_errors_quantity_text_lineage.py:262 (`record.content_hash == record.content_hash`)
- القياس: مقروء من الكود مش متشغّل كمّيًا؛ لو الدالة رجّعت ثابت التست بيعدّي. (في test_assurance_sampling.py:126 تست حقيقي لنفس الحاجة.)
- الأثر على محمد: لا شيء مباشر — تستات بتعدّي من غير ما تقيس.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-88 [TL-7 · الاختبارات] — دالة ميتة بدون أي مستخدم وبدون تست
- الموضع: src/omni/branding/money.py:71-80 (مصدّرة في __all__ سطر 14)
- القياس: شغّلته: مفيش ولا نداء في src ولا في tests (فحص نصي)، و`number_text("-0.004","money")` رجّع "0.00" — يعني الحماية الفعلية في omni/format/numbers.py مش هنا.
- الأثر على محمد: لا شيء مباشر؛ دالة بتوهم قارئ الكود إنها هي اللي بتمنع «-0.00».
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-89 [TL-8 · الاختبارات] — توثيق قديم في ملف تستات الأعطال
- الموضع: tests/fuzz/test_fuzz_defects.py:3-15
- القياس: شغّلته: 8 passed، ومفيش ولا xfail في الملف، والـdocstring بيقول إن كل تست فيه معلّم xfail(strict=True)؛ وجدول DF-01..DF-05 قديم (tests/fuzz/test_fuzz_hypothesis.py:35-38 بيقول DF-01..DF-03 مقفولة).
- الأثر على محمد: لا شيء مباشر؛ قارئ الملف هيفتكر إن الأعطال دي لسه مفتوحة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-90 [O1 · الأداء] — [مانع] شاشة التحليل بتسحب الجدول كله في الرام بعد كل فتح ملف
- الموضع: src/omni/ui/shell/controller.py:1611؛ src/omni/ui/shell/analysis.py:182، 200، 268، 336؛ src/omni/analysis/profile.py:167
- القياس: شغّلت نفس الاستدعاءات برة الواجهة على جدول 13 عمود (duckdb 1.5.6، polars 2.0.0، نواة واحدة، ~2 جيجا): 500 ألف صف = 1,151 ميجا؛ 3 مليون = اتقتل عند سقف 1,600 ميجا في profile_frame؛ 10 مليون = اتقتل عند .pl() لوحده 1,607 ميجا.
- الأثر على محمد: يفتح ملف كبير، البرنامج يسحب الجدول كله في الرام تاني ويموت أو يتجمد قبل ما يشوف حاجة، وده بيحصل حتى لو مفتحش شاشة التحليل.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-91 [O2 · الأداء] — [مانع] فتح إكسل بيحمّل الملف كله وكل ورقة كقوائم Python ونسخة تانية وشجرة XML للفورمولا
- الموضع: src/omni/ingest/engine.py:246، 328، 121؛ src/omni/ingest/readers.py:159؛ src/omni/ingest/reports.py:300
- القياس: مقروء من الكود مش متشغّل (مفيش ملف xlsx كبير اتقري عندي).
- الأثر على محمد: ملف إكسل كبير بيدخل بضعف حجمه كذا مرة، وعلى ٢ جيجا بيموت قبل ما الشاشة تفتح.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-92 [O3 · الأداء] — تصدير التقرير بيكتب الجدول كله في Excel الأول، على الـUI thread، بدون إلغاء
- الموضع: src/omni/reporting/table_report.py:406؛ src/omni/ui/shell/controller.py:785
- القياس: الرقم المنشور في PERF-REPORT.md لكاتب التصدير: 10 مليون صف = 531.6 ث وملف 817 ميجا. أنا ماشغلتش التصدير نفسه.
- الأثر على محمد: يضغط تصدير تقرير على ملف مليون صف، النافذة تتجمد دقيقة تقريبًا بدون تقدم وبدون إلغاء، ويطلع ملف xlsx كبير جنب التقرير هو ما طلبهوش.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-93 [O4 · الأداء] — تصدير Excel من الشبكة بيشتغل على الـUI thread بدون إلغاء ولا تقدم
- الموضع: src/omni/ui/shell/controller.py:745؛ src/omni/ui/grid.py:392
- القياس: مقروء من الكود مش متشغّل؛ الكاتب نفسه streaming وبذاكرة ثابتة (xlsx_stream.py:92، BATCH_ROWS=50000)، فالمشكلة في التجميد مش في الذاكرة.
- الأثر على محمد: نفس O3 بس من زر تصدير الجدول.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-94 [O5 · الأداء] — مسار --file والـCLI بيتجاوز المسار العمودي وبيحمّل كل حاجة في الرام
- الموضع: src/omni/desktop.py:286، 241، 253، 295؛ src/omni/imports/service.py:1264، 1558
- القياس: الأرقام المنشورة في PERF-REPORT.md للمسار ده: قُتل عند 1,612 ميجا (parquet) و1,627 ميجا (CSV). ماشغلتوش.
- الأثر على محمد: اختصار فيه مسار ملف كبير بيموت. الدبل كليك العادي مش بيمشي هنا لأن المثبّت مافيهوش ربط امتدادات.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-95 [O6 · الأداء] — فحص المراجعة (24 قاعدة) بيشتغل على الـUI thread بدون إلغاء
- الموضع: src/omni/ui/shell/assurance_screen.py:271، 581؛ src/omni/assurance/engine.py:1241-1267
- القياس: مقروء من الكود مش متشغّل: 24 استعلام على الجدول كله، متزامن، مفيش TaskRunner ولا إلغاء.
- الأثر على محمد: على 10 مليون صف ونواة واحدة الشاشة بتتجمد دقايق، ومش قادر يوقف الفحص.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-96 [O7 · الأداء] — OCR بيفتح عملية Python جديدة لكل صفحة، والمحرك مش موصول بأي شاشة
- الموضع: src/omni/extract/workers.py:164؛ src/omni/extract/engine.py:143-173، 244
- القياس: قست استيراد numpy+pymupdf لوحده = 0.137 ث لكل عملية على الجهاز ده (أرضية؛ على exe مجمّد في ويندوز أعلى ومش متقاس). إن extract_document مش متنادى من أي مكان في src مقروء من الكود.
- الأثر على محمد: مسح 300 صفحة = 300 بداية عملية، والأهم إن مسح PDF مصوّر مش بيوصله OCR أصلاً من الشاشة.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-97 [O8 · الأداء] — معالجة الدفعات بتفتح 4 ملفات كاملة في الرام في نفس الوقت
- الموضع: src/omni/batch/runner.py:108، 74
- القياس: مقروء من الكود مش متشغّل: ThreadPoolExecutor(max_workers=4)، وكل ملف بيمشي على load_table + profile_table (الملف كله، وبعدها unique على كل الصفوف).
- الأثر على محمد: 4 ملفات × 200 ميجا على ٢ جيجا = موت.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-98 [O9 · الأداء] — كل استيراد CSV بيعمل تمريرة أنواع زيادة
- الموضع: src/omni/imports/service.py:1443؛ src/omni/storage/columnar.py:237
- القياس: مقروء من الكود مش متشغّل. قست مسح كامل عادي على 3 مليون صف = 0.15 ث (مسح بسيط، مش نفس الفحص)، فالتمريرة الزيادة صغيرة بس مالهاش لازمة.
- الأثر على محمد: وقت زيادة في كل فتح CSV من غير أي مكسب.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-99 [O10 · الأداء] — فحص تحديد أنواع المبالغ بقى أبطأ 2.5 مرة، وبيتنفّذ تلات مرات في كل استيراد
- الموضع: src/omni/storage/columnar.py:258-283، 302-306، 228، 237؛ src/omni/imports/service.py:1443
- القياس: شغّلت نفس استعلام _money_columns قبل/بعد على 2 مليون صف / 114 ميجا / 4 أعمدة نصية: على الـCSV 4.58 و4.66 ث → 11.38 و11.44 ث، وعلى الـparquet 3.27 و3.35 ث → 7.44 و7.44 ث. الفرق ≈ +15 ث لكل 2 مليون صف، ولم أقِس إجمالي 10 مليون. التعبير بيتكرر 3-6 مرات في العمود، والفحص بيتنفّذ 3 مرات في الاستيراد.
- الأثر على محمد: فتح ملف محاسبي فيه أسماء حسابات ووصف بقى أبطأ بشكل محسوس، مع إن التعبير الجديد نفسه صح ومحتاجينه.
- الحالة: مفتوح — مسجّل ١٢ ديسمبر ٢٠٢٦

## DF-100 [DEP-1 · التبعيات والتراخيص] — PyMuPDF تحت AGPL-3.0 وبتشحن في منتج مغلق [مانع]
- الموضع: `pyproject.toml:50` · `packaging/requirements-win-build.txt:38` · `src/omni/reporting/pdf.py:83` · `packaging/omnianalyzer.spec:220-225`
- القياس: صفحة الحزمة على PyPI (قُرئت 2026-12-11) بتعلن `Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`. والمكتبة مستوردة في 6 ملفات بتشحن (`extract/pdf.py:14`، `extract/tables.py:16`، `extract/engine.py:17`، `extract/forms.py:9`، `extract/ocr.py:31`، `reporting/pdf.py:83`)، وقايمة `excludes` في الـspec مفيهاش `pymupdf`. (مقروء من الكود والـspec، مش متشغّل.)
- الأثر على محمد: أول نسخة يبيعها، المشتري من حقه يطلب كود البرنامج كله، أو يدفع ترخيص Artifex. لازم قراره: شراء ترخيص أو استبدال المكتبة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-101 [DEP-2 · التبعيات والتراخيص] — التزامات Qt/LGPL مش منفّذة في اللي بيتوزّع [مانع]
- الموضع: `packaging/requirements-win-build.txt:48` · `packaging/installer.nsi:25-28` · `packaging/omnianalyzer.spec` (قايمة `datas`)
- القياس: بحث نصي على `src` و`packaging` عن LGPL/GPL/AGPL = **0 نتيجة**. قايمة `datas` في الـspec مفيهاش أي ملف ترخيص، والمثبّت فيه 4 صفحات (`directory`, `instfiles`, `uninstConfirm`, `instfiles`) ومفيش صفحة ترخيص، ومفيش شاشة «حول» في `src`. ترخيص الحزمة على PyPI: `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`. (مقروء، مش متشغّل.)
- التبعية التانية اللي بتشحن: `python-bidi==0.6.12` كمان LGPL، وبتتستورد في مسار الـPDF العربي (`reporting/pdf_arabic.py`). مفيش استبدال ممكن ليها، فالمطلوب الإشعار وإتاحة المصدر زي Qt بالظبط.
- الأثر على محمد: LGPL مسموحة في منتج مغلق بس بالإشعار ونص الترخيص وإمكانية استبدال Qt، وتلاتتهم مش موجودين.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-102 [DEP-3 · التبعيات والتراخيص] — مفيش نصوص تراخيص بتشحن مع أي حزمة [مانع]
- الموضع: `packaging/omnianalyzer.spec:34-60` · `packaging/installer.nsi:25-28`
- القياس: قايمة `datas` بتاعت الـspec اتراجعت سطر بسطر: صفر مدخل LICENSE/COPYING/OFL/NOTICE. والمثبّت بينسخ `dist\OmniAnalyzer\*` زي ما هو. (مقروء، مش متشغّل.)
- الأثر على محمد: pyarrow وTesseract وopencv (Apache) وnumpy وpandas (BSD) وعشرات MIT بيشحنوا بلا الإشعار المطلوب. أرخص بند يتصلّح: ملف واحد في مجلد التثبيت.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-103 [DEP-4 · التبعيات والتراخيص] — `docs/sources` كله بيتحزّم، وجوّاه وثيقة GPL ونص AICPA محمي [مانع]
- الموضع: `packaging/omnianalyzer.spec:59` · `src/omni/fiscal/integrity.py:77`
- القياس: `du -sb docs/sources` = **10,566,587 بايت** (القياس على 5f3e06f؛ كان 9,434,458 على رأس أقدم) بتتحزّم كاملة، والبرنامج بيقرأ `source-manifest.json` بس. جوّاها: `spc-cran-sixsigma-shewhart-constants.pdf` (vignette حزمة CRAN SixSigma، وصفحة CRAN بتعلن `License: GPL (>= 2)`، قُرئت 2026-12-11)، و`aicpa-mus-appendix-c.txt` (نص AICPA Audit Guide من viewpoint.pwc.com)، و`spc-mit-2-810-control-chart-constants.pdf` (جدول كورس MIT 2.810 ومكتوب جوّاه "ref : AIAG manual for SPC").
- الأثر على محمد: بيبيع منتج مغلق وجوّاه وثيقة GPL ونص محمي بحقوق AICPA. الحل: يتحزّم `source-manifest.json` لوحده.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-104 [DEP-5 · التبعيات والتراخيص] — `psutil` مستخدمة وغير معلنة، فحماية الذاكرة مقفولة على ويندوز [مانع]
- الموضع: `src/omni/storage/budget.py:422` و`:504` · `src/omni/storage/budget.py:301-310` · `src/omni/ui/window.py:226`
- القياس: `import psutil` جوّه `try` في موضعين، ومش موجودة في `pyproject.toml` (الوحيد `:367` وهو override لـmypy مش اعتمادية) ولا في `requirements-win-build.txt`. البديل `/proc/self/statm` مش موجود على ويندوز، فـ`rss_probe()` بترجّع 0، و`level()` بتعتبر 0 = `ok`. (مقروء من الكود مش متشغّل على ويندوز.)
- الأثر على محمد: الميزة اللي بيبيعها (ملفات ضخمة على لابتوب عادي) مش شغالة على جهازه، لأن البرنامج مش حاسس بالرام اللي بياخدها.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-105 [DEP-6 · التبعيات والتراخيص] — خطوط Cairo وTajawal من غير نص OFL
- الموضع: `src/omni/ui/assets/theme/assets/fonts/` · `packaging/omnianalyzer.spec:40`
- القياس: المجلد فيه 5 ملفات ttf وصفر ملف نصي؛ `find` على المجلد لـ`*.txt`/`*.md` = 0. والخطين هما اللي الواجهة بتستخدمهم (`src/omni/ui/b_theme.py:89`). IBM Plex عنده نصه (`src/omni/ui/fonts/OFL-plex-sans.txt`). (مقروء، مش متشغّل.)
- الأثر على محمد: OFL بتطلب إن نص الترخيص يسافر مع الخط، والخطين دول بيشوفهم كل مستخدم.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-106 [DEP-7 · التبعيات والتراخيص] — تقرير التراخيص اللي بيشحن بيتولد من بيئة تطوير، مش من بيئة البناء
- الموضع: `docs/sources/gen_licenses.py:15` · `packaging/omnianalyzer.spec:59`
- القياس: `SITE = ".venv/lib/python3.12/site-packages"` والهيدر بيقول التثبيت `-e .[dev]`. عدّيت جدول `docs/sources/licenses.md`: **98 صف**، فيهم pytest وmypy وruff وhypothesis (مش بتشحن)، ومفيهوش سطر لـPySide6 (82 ميجا ويل، أكبر مكوّن بيشحن). (مقروء، مش متشغّل.)
- الأثر على محمد: الورقة اللي المفروض تتعرض على مشتري غلط في الاتجاهين.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-107 [DEP-8 · التبعيات والتراخيص] — مفيش lock ولا hashes، و31 من 64 حزمة مش مثبّتة عند حد
- الموضع: `packaging/requirements-win-build.txt` · `packaging/build-win.ps1:64` · `docs/dependencies.md:34` و`:40`
- القياس: ملف التثبيت فيه 31 اسم؛ الشجرة الفعلية 64 حزمة (حسبتها من PyPI على نسخ ويندوز cp312 في 2026-12-11)، منها **31 مش مثبّتة**، وأكبر واحد مش مثبّت `pillow` اللي بيتحلّ لـ13.0.0 بينما التقرير بيقول 11.3.0. مفيش ملف lock في الشجرة، والتثبيت بـ`--only-binary=:all:` من غير `--require-hashes`.
- الأثر على محمد: نسختين بفارق شهر ممكن يبقوا كود مختلف، ومش هيقدر يعيد بناء نفس النسخة اللي باعها.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-108 [DEP-9 · التبعيات والتراخيص] — مسارين بناء ليهم مخرَجين مختلفين
- الموضع: `.github/workflows/build-windows.yml:24` و`:247` · `.github/workflows/windows.yml` (خطوة تثبيت التبعيات + Inno) · `packaging/build-win.ps1:64`
- القياس: `build-windows.yml` بينزّل `pip install -e ".[ui]"` (نطاقات مفتوحة) ويحزّم بـNSIS؛ `windows.yml` بينزّل `requirements-win-build.txt` ويحزّم بـInno. والـmetapackage `PySide6` بقى بيسحب `PySide6-WebEngine` (132.0 ميجا ويل ويندوز) و`PySide6-Pdf` (3.0) و`PySide6-Addons` (40.5) حسب PyPI في 2026-12-11، و`excludes` بتشيل موديول واحد بس (`packaging/omnianalyzer.spec:225`).
- الأثر على محمد: «النسخة» مش حاجة واحدة؛ على حسب السكربت اللي اتشغّل، المثبّت ممكن يزيد 175 ميجا مكتبات مش مستخدمة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-109 [PKG-1 · البناء والتغليف] — مسارات حزم الدخل والليدجر ببادئة `src/` مش بتتحل في المبنية [مانع]
- الموضع: src/omni/fiscal/integrity.py:43-44 · :63-73 · :75 · packaging/omnianalyzer.spec:55 · src/omni/core/frozen.py:56-77
- القياس: محاكاة لشكل `_internal` بنفس destinations الـspec (مش exe): `config/packs/eg-vat-2026.json` = موجود، `src/omni/fiscal/data/eg-income-2026.json` = مش موجود، `omni/fiscal/data/eg-income-2026.json` = موجود. يعني 2 من 5 حزم + `pack-ledger.json` مش بيتحلّوا في المبنية، واللوج بيقول `packs: tax 3/5` بدل 5/5. مقروء من الكود + محاكاة مسارات، مش متشغّل.
- الأثر على محمد: تقرير سلامة الحزم الضريبية في النسخة اللي هيسلّمها بيقول إن حزمتين ناقصين وهما متحزمين فعلًا، فأي تشخيص ليه بيبدأ من معلومة غلط.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-110 [PKG-2 · البناء والتغليف] — مجلد `docs/signoff` مش بيتحزم، فالحزم بتظهر «غير مراجَع» [مانع]
- الموضع: src/omni/assurance/signoff.py:65 · packaging/omnianalyzer.spec:58-59 · src/omni/ui/shell/month_end_screen.py:162-169 · src/omni/ui/shell/assurance_screen.py:331-342
- القياس: في نفس شجرة المحاكاة `(bundle/'docs/signoff').exists()` = False، والبديل `_internal/omni/signoff` مش موجود كمان. الـspec بيحزم `docs/sources` بس. مقروء من الكود + محاكاة مسارات، مش متشغّل.
- الأثر على محمد: في النسخة المبنية كل حزمة متراجَعة بتطلع للعميل مكتوب عليها «غير مراجَع»، يعني البرنامج بيقول كلام غلط عن حالة مراجعة نفسه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-111 [PKG-3 · البناء والتغليف] — دليل بناء ويندوز بيقف عند PyInstaller: مفيش خطوة Tesseract [مانع]
- الموضع: packaging/omnianalyzer.spec:74-85 · packaging/WINDOWS-BUILD-STEPS.md:7-15 · :26-36 · packaging/build-win.ps1:55-70
- القياس: مقروء من الكود مش متشغّل. الـspec بيرفع SystemExit لو `vendor/tesseract` مش موجود، والمجلد مش في الشجرة، والدليل مبيذكرهوش خالص، والسكربت مش بيفحصه قبل تنزيل ~150 ميجا من PySide6. (الـCI بيعمل الـvendor في وظيفة منفصلة: .github/workflows/windows.yml:150-214.) وفي نفس الدليل: `type COMMIT` (:19-24) بيفشل لأن الملف مش في الحزمة (.gitignore:17)، والنسخة المتوقعة 0.1.0 (:64) والشجرة 0.1.7 (src/omni/__init__.py:22).
- الأثر على محمد: لو بنى بنفسه بالدليل ده هيوصل لآخر خطوة ويقف، وبعدها هيفتكر إن الحزمة نفسها غلط مش إن خطوة ناقصة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-112 [PKG-4 · البناء والتغليف] — ميزانية الذاكرة بتتحسب من ملفات لينكس، فبتنزل لـ1 جيجا على ويندوز
- الموضع: src/omni/storage/budget.py:500-520 · :267 · src/omni/ui/window.py:226-232 · src/omni/ui/grid.py:499-514
- القياس: مقروء من الكود مش متشغّل. `manager_for()` بيجرّب psutil وإلا `/proc/meminfo`، وpsutil مش في pyproject ولا في packaging/requirements-win-build.txt (grep = 0)، فالمجموع 0 والحد بيرجع 1024 MiB، وDuckDB بياخد 512 ميجا (window.py:230)، والشبكة بتقرا 25% من الدفعة وبتطرد نص الكاش عند 92% من الجيجا.
- الأثر على محمد: نفس الملف اللي بيجري سريع على جهاز التطوير هيبقى بطيء ويرشح على ويندوز، من غير أي رسالة تقول ليه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-113 [PKG-5 · البناء والتغليف] — مثبتين بقواعد صلاحيات متعاكسة، والموثّق محتاج أدمن
- الموضع: packaging/installer.nsi:20-22 · .github/workflows/windows.yml:576-584 · src/omni/desktop.py:339
- القياس: مقروء من الكود مش متشغّل. الـNSIS بيركّب في `$PROGRAMFILES64` بـ`RequestExecutionLevel admin`، والـInno بيركّب `{autopf}` بـ`PrivilegesRequired=lowest` (وهو اللي اتقاس في BUILD-RECORD:48-50). والتحديث الذاتي بيكتب جنب الـexe (desktop.py:339)، فمع الـNSIS بيفشل والفشل بيتسجل في اللوج بس (desktop.py:377-385).
- الأثر على محمد: لو سلّم نسخة الـNSIS، مكتب بأكونت مش أدمن مش هيعرف يثبّتها، والتحديث مش هيشتغل عند حد من غير ما حد يعرف.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-114 [PKG-6 · البناء والتغليف] — النسخة المدفوعة مفيهاش مفتاح المزوّد، وبديله مجلد المستخدم [مانع للنسخة المدفوعة]
- الموضع: src/omni/commercial/activation.py:205 · :218-224 · packaging/build-win.ps1:74-80 · packaging/omnianalyzer.spec:60-65
- القياس: `src/omni/commercial/trusted_keys` مش موجود في الشجرة (ls = No such file)، فـ`load_trusted_keys` بيرجع مجموعة فاضية إلا لو المستخدم حط المفتاح في مجلد الحالة أو متغير بيئة. الـspec بقى بيحزم المجلد لو موجود، والسكربت بقى بيحذّر بصوت عالي. مقروء من الكود مش متشغّل.
- الأثر على محمد: أي نسخة تجارية يبعها مش هتقدر تتحقق من ترخيص، والطريق الوحيد إنه يحط المفتاح في مكان المشتري بيقدر يكتب فيه، يعني يقدر يوقّع ترخيص لنفسه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-115 [PKG-7 · البناء والتغليف] — الـexe مفيهوش أيقونة ولا بيانات نسخة
- الموضع: packaging/omnianalyzer.spec:247
- القياس: `icon=None` ومفيش `version=`، و`find . -iname "*.ico"` = صفر ملف. مقروء من الكود مش متشغّل.
- الأثر على محمد: أيقونة PyInstaller الافتراضية في التسك بار والاختصار، وخصائص الملف فاضية، والـSmartScreen/AV بيقسّى على باينري غير موقّع ومن غير ميتاداتا.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-116 [PKG-8 · البناء والتغليف] — كل تشغيل بيسيب مجلد عينة في %TEMP%
- الموضع: src/omni/desktop.py:238
- القياس: `tempfile.mkdtemp(prefix="omni-sample-")` من غير atexit ولا تنضيف، فنفس المسار بيتكرر كل تشغيل. مقروء من الكود مش متشغّل.
- الأثر على محمد: مجلدات صغيرة بتتراكم في Temp مع كل فتح للبرنامج، ومحدش هيلاحظها غير لما يفتح المجلد.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-117 [REG-1 · السجل] — جدول حالات السجل بيعلن أرقام مش موجودة في صفوفه [مانع]
- الموضع: `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:20-25` (الجدول) و`:27` (الملاحظة) مقابل الصفوف `:475` P17-15، `:492` P18-02، `:516` P19-15، `:542` P21-09، `:545` P21-12، `:546` P21-13، `:555` P21-22، `:565` P21-32، `:595` P21-62، `:596` P21-63، `:441` P15-13.
- القياس: عدّاد بايثون على الصفوف في `8f0d0d6` طلّع **خلص 315 · جزئي 18 · ناقص 1 · لم يُختبر 6 · قاعدة 29 · مرفوض 2 = 370**، والجدول بيقول **304 · 22 · 2 · 10 · 30 · 2**. الصف الوحيد اللي اتغيّر في الـdiff هو P1-46 (`:136`). وكمان جدول ملخص البرومبتات لسه قديم (`:65` بيعطي P18 ثلاثة خلص، والصح اتنين).
- الأثر على محمد: السجل هو مرجعيته، والرقم اللي هيقراه في الجدول مش موجود في الملف نفسه، والملاحظة اللي تحت الجدول بتقول إن 11 صف نزلوا وهم لسه زي ما هما.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026, كوميت `69ca189`) — هيدر الجدول بقى من عدّ سكريبت على الصفوف: **304 خلص · 23 جزئي · 1 ناقص · 10 لم يُختبر · 30 قاعدة · 2 مرفوض = 370**، والملاحظة اللي تحته بتقول إن الهيدر بيتبع الصفوف.
## DF-118 [REG-2 · السجل] — مثبت عربي/إنجليزي مكتوب «خلص» والمثبت إنجليزي بالكامل [مانع]
- الموضع: `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:492` (P18-02 = خلص) · `packaging/wix/OmniAnalyzer.wxs:10,32` · `packaging/wix/OmniAnalyzer-peruser.wxs:10,32` · `packaging/COMMERCIAL-INTEGRATION.md:349`
- القياس: مقروء من الكود مش متشغّل. المثبتين `-culture en-US` و`Language="1033"`، و`find` على الشجرة كلها ملقاش أي `ar-SA.wxl`، و`packaging/wix` فيه 3 ملفات بس (`OmniAnalyzer.wxs`، `OmniAnalyzer-peruser.wxs`، `license.rtf`). والمستودع نفسه بيقول في `COMMERCIAL-INTEGRATION.md:349` إن واجهة المثبت إنجليزية والترجمة الكاملة تحتاج `ar-SA.wxl` و«خارج نطاق هذه الجولة».
- الأثر على محمد: هيوزّع مثبت إنجليزي على عملاء عرب، والسجل بيقول البند ده منتهي.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-119 [REG-3 · السجل] — الشغل الليلي والسوك: السجل بيقول فحص + سوك + بنشمارك، والموجود فحص بس
- الموضع: `.github/workflows/nightly.yml:18,49` · `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:555` (P21-22 = خلص) و`:441` (P15-13 = جزئي) · المطلوب في `SPEC.md:45`
- القياس: مقروء من الكود مش متشغّل. `nightly.yml` كله 49 سطر وجوب واحد اسمه `fuzz` (`:18`) وخطوة pytest واحدة (`:49`)؛ مفيش جوب سوك ولا جوب بنشمارك ولا مقارنة بالـbaseline. والسجل نفسه في `:717` بيقول إن السوك 24 ساعة «لم يُختبر، مش خلص».
- الأثر على محمد: لو البرنامج بدأ يبطأ أو ياكل ذاكرة مع الاستخدام الطويل، مفيش حاجة بترن جرس، وهو اللي طالب السوك والبنشمارك الليلي بنفسه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-120 [REG-4 · السجل] — صور ذهبية للواجهة وصور RTL: مش موجودة
- الموضع: `scripts/capture_shell.py:26-28` · `tests/test_ui_screenshots.py:16-22` · `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:475` (P17-15 = خلص) و`:516` (P19-15 = خلص)
- القياس: مقروء من الكود مش متشغّل. `THEMES = ("light", "dark")` بس (الثيم عالي التباين مش بيتصوّر)، ومفيش أي `setLayoutDirection` في مسار التصوير، والاختبار بيتأكد إن فيه PNG اتكتب وحجمه أكبر من 1 كيلو وبس. و`tests/golden` فيه 10 ملفات: 9 صور رسوم بيانية و`report_golden.json`، مفيش ولا صورة واجهة، وكلمة `golden` مش موجودة في أي `tests/test_ui_*.py`.
- الأثر على محمد: أي كسر في شكل الشاشات بيمر من غير ما حد يلاحظ، ومفيش صورة واحدة تثبت إن الواجهة بتترسم صح بالعربي RTL.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-121 [REG-5 · السجل] — حاجز البنشمارك مش شغال: مفيش حد أداء متعرّف، والبازلاين «not measured»
- الموضع: `tests/BASELINE.json:52` (`"gates": []`) و`:37` (`"status": "not measured"`) · `scripts/check_baseline.py:84-93` · `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:545` (P21-12 = خلص) و`:546` (P21-13 = خلص)
- القياس: شغّلت `python scripts/check_baseline.py` على الشجرة فطبع `Reference-machine benchmarks: not measured; no active benchmark threshold` وخرج بكود 0. يعني شق «CI بيفشل على انحدار بنشمارك» مش ممكن يفشل أصلاً.
- الأثر على محمد: أي تباطؤ في الأداء بيعدّي من غير حاجز، وأرقام الأداء اللي هيعرضها على عميل مالهاش حد مرجعي متفق عليه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-122 [REG-6 · السجل] — تلات بنود «خلص» دليلها وكيل ومش متحقق في الريبو
- الموضع: `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:565` (P21-32)، `:595` (P21-62)، `:596` (P21-63) مقابل قاعدة الإسناد `:8-10`
- القياس: مقروء من الكود مش متشغّل. التلات صفوف مكتوب في دليلهم بالحرف «**دليل وكيل التحليل — مش متحقق منه في الريبو**»، والسجل نفسه بيعتبر ده شهادة مش سجل.
- الأثر على محمد: لو قال لعميل إن صيغ الضرائب والتدقيق متحققة من مرجع مستقل، مش هيبقى فيه دليل في الشجرة يسند الكلام ده.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026, كوميت `69ca189`) — التلات صفوف (P21-32 · P21-62 · P21-63) اتحوّلوا من «خلص» لـ«لم يُختبر»، ودليلهم بقى يقول إن الكود موجود ومفيش قياس في الشجرة، فمفيش «خلص» بدليل وكيل.
## DF-123 [REG-7 · السجل] — تقرير المرحلة 15 رابط ميت
- الموضع: `docs/phase-15-report.md:3` · `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:542` (P21-09 = خلص)
- القياس: مقروء من الكود مش متشغّل. `docs/phase-15-report.md:3` بيقول «See the [phase report](00-phase15-report.md)» و`docs/00-phase15-report.md` مش موجود في الشجرة، وتقارير المراحل 0…13B كلها موجودة.
- الأثر على محمد: مرحلة كاملة من غير تقرير مقروء، وأي حد بيتابع من التقارير هيتوه عند آخر مرحلة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-124 [REG-8 · السجل] — صفوف في السجل مش مقروءة أو قديمة
- الموضع: `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:151` (P1-61) و`:480` (P17-20)
- القياس: مقروء من الكود مش متشغّل. صف P1-61 فيه 7 خانات لأن اقتباس البرومبت فيه `\|`، فخانة الحالة فيها نص البند بدل الحالة (الحالة الحقيقية «خلص»، وهي مقروءة من الخانة الخامسة). وصف P17-20 لسه «ناقص» والنسخة دي فيها `scripts/persona_tasks.py` و`src/omni/personas/tasks.py` (16 معيار نجاح/فشل وخروج بكود 1) و`tests/test_persona_tasks.py`، والـ12 تست بتاعته عدّوا في أرتيفاكت الرن.
- الأثر على محمد: صف حالته مش مقروءة، وصف تاني بيقول «ناقص» على حاجة الكود بتاعها موجود ومتست، فالثقة في الجدول كمرجع بتقل.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026, كوميت `69ca189`) — صف P1-61 بقى عنوانًا عاديًا بلا `\|` فخانة حالته مقروءة، وP17-20 بقى **خلص** بدليل `src/omni/personas/__init__.py` + `scripts/persona_tasks.py` + `tests/test_persona_tasks.py`.
## DF-125 [R02-HTML · التقارير والتصدير] — عمود الفلوس في تقرير HTML بيتطبع بصيغتين في نفس العمود ومش زي الشاشة [مانع]
- الموضع: src/omni/reporting/html.py:150 (ومسار الحفظ src/omni/ui/shell/controller.py:813)
- القياس: نفس جدول ض.ق.م عبر `word._prepare` بيطلع `1,250,000.00` و`1,249,875.50` و`0.00`؛ وعبر `html.to_html` بيطلع `1,250,000` و`1,249,875.50` و`0` (مستخرج من خلايا `span.num` في الملف الناتج). الشاشة بتقول `1,250,000.00` (`number_text(v,"money")`).
- الأثر على محمد: نفس التقرير لو اتحفظ HTML للعميل بيرجع يعرض رقمين بصيغتين في عمود واحد، وغير اللي على الشاشة، وده اللي العميل بيقارنه ويسأل عليه.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026) — `money_column_places` للعمود الفلوس بقت خانات العملة نفسها، فـHTML بيطبع `1,250,000.00` و`1,249,875.50` و`0.00` زي الورد والشاشة (`tests/test_money_places_everywhere.py`).
## DF-126 [R16 · التقارير والتصدير] — خانات العمود في إكسل بتتحسب من أول 50,000 صف، فكسر بعدهم بيتعرض صحيح [مانع]
- الموضع: src/omni/storage/xlsx_stream.py:210-211 و src/omni/storage/xlsx_direct.py:357
- القياس: جدول 50,001 صف، أول 50,000 قيمتهم 1.0 والأخير 0.5، صدّرته بالكاتبين وقرأته بـopenpyxl: خانة الصف 50002 قيمتها 0.5 وفورماتها `#,##0` في الاتنين، يعني إكسل بيعرضها 1. على f3f07ab نفس الخانة كانت `#,##0.00` (0.50).
- الأثر على محمد: في تصدير كبير، عمود أرقام صحيحة في أوله وكسور بعدين بيطلع الكسور مدوّرة لصحيح في الملف اللي بيبعته، من غير أي إشارة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-127 [R03 · التقارير والتصدير] — ترويسة التقرير (اسم العميل والعنوان) بتغيب عن صفحات الأقسام الأخيرة [مانع]
- الموضع: src/omni/reporting/word.py:222 مع :453-466
- القياس: تقرير 9 صفحات (فيه جدول عريض + ملحق): الصفحات 2-7 عليها «شركة النور للتجارة تقرير طويل»، والصفحة 8 (بالعرض) والصفحة 9 (ملحق المصادر) مفيهمش ترويسة. في الـdocx ثلاث `sectPr`، اتنين فيهم `titlePg` وبدون `headerReference`.
- الأثر على محمد: آخر ورقة، اللي فيها الملحق والمصادر، بتوصل للعميل من غير ما تقول تبع مين ولا عنوان إيه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-128 [R04 · التقارير والتصدير] — تقرير HTML بلا اسم عميل وبلا تاريخ، والواجهة مبتمرّرش اسم عميل أصلًا [مانع]
- الموضع: src/omni/reporting/html.py:301-334 و src/omni/ui/shell/controller.py:816-823
- القياس: صدّرت HTML لتقرير فيه `client_ar="شركة النور للتجارة"` و`stamp="2026-12-11"`؛ اسم العميل مش موجود في الملف خالص، والتاريخ الوحيد الموجود هو نص عنوان القسم. ومقروء من الكود: `build_from_table` بينادي بدون `client=`.
- الأثر على محمد: تقرير بيتبعت للعميل من غير اسمه ومن غير تاريخ، ولو حب يضيفهم مفيش مكان بيتمرّر فيه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-129 [R11 · التقارير والتصدير] — جدول اللوحة في ملف HTML بيقف عند أول 100 صف ومش بيقول [مانع]
- الموضع: src/omni/ui/shell/dashboard_export.py:224 و:255 (والعنوان في src/omni/branding/strings/ar.json:352)
- القياس: مقروء من الكود مش متشغّل: `export_html(..., limit=100)` و`LIMIT 100` في الاستعلام، والجدول عنوانه «الصفوف اللي الأرقام دي طالعة منها»، والبصمة بتذكر المشروع والتاريخ والنسخة وبصمة الشريحة بس.
- الأثر على محمد: لوحة فيها آلاف الصفوف تتبعت كملف، والعميل يشوف 100 صف وهو فاكرهم كل البيانات.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-130 [R05 · التقارير والتصدير] — الورق بيطلب خط Noto Naskh Arabic مش متحطوط مع البرنامج ومش على ويندوز [مانع]
- الموضع: src/omni/reporting/word.py:50 (والخطوط المتحطوطة: packaging/omnianalyzer.spec:36 و:40، ومفيش تركيب خطوط في packaging/wix/*.wxs)
- القياس: `pdffonts` على PDF مولَّد عندي على لينكس بيسرد `NotoNaskhArabic-Regular` و`DejaVuSansMono` (طلب Consolas اتعوّض). الخطوط اللي البرنامج بيحطها هي Tajawal وIBM Plex Sans Arabic جوه البناء، والـHTML بيستخدم Tajawal من tokens.final.json. لم يُختبر على ويندوز.
- الأثر على محمد: التقرير اللي بيفتحه على جهازه هيطلع بخط تاني غير البرنامج، وتقدير ارتفاع السطور والأعمدة محسوب على Noto فالصفحات ممكن تتقسم غير المتوقع.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-131 [R09 · التقارير والتصدير] — صفوف الميزان المطبوعة مش بتجمع على الإجمالي المطبوع لو القيم فيها أكتر من خانتين [مانع]
- الموضع: src/omni/reporting/statements.py:89 مع الفحص في :100-111
- القياس: صفين قيمتهم 0.005: كل خانة بتتقرّب لخانتين فتطبع `0.01` و`0.01`، والإجمالي 0.010 بيطبع `0.01`، والفحص الداخلي بيمرّ لأنه بيقارن القيم الخام قبل التقريب. (محتاج مدخلات بثلاث خانات، زي فروق عملة أو سعر وحدة.)
- الأثر على محمد: ميزان مطبوع صفوفه مش بتجمع على إجماليه، وهو اللي هيشرح ده للعميل.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-132 [R06 · التقارير والتصدير] — فهرس الـPDF بيدي كل الأقسام نفس رقم الصفحة لما العناوين تختلف في الرقم بس
- الموضع: src/omni/reporting/pdf.py:76-78 و:102-115
- القياس: تقرير 9 صفحات بأقسام «القسم 1..6»: الفهرس بيقول كلهم صفحة 2 وهم في 2 و3 و4 و5 و6 و7؛ «الجدول العريض 8» و«ملحق المصادر 9» صح لأن عناوينهم مختلفة حروفها. (مسار PDF مش موصول بالواجهة بقصد.)
- الأثر على محمد: أي تقرير عناوينه مرقّمة بيطلع بفهرس بيودّي كل الأقسام لصفحة واحدة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-133 [R08 · التقارير والتصدير] — تقرير محفوظ بيرجع بلا علامة «أرقام غير معتمدة» وبلا فواصل صفحات
- الموضع: src/omni/reporting/project_report.py:290-297 و:298-307
- القياس: مقروء من الكود مش متشغّل: `to_dict` بيحفظ `approval_flag` و`break_before`، و`load_report` بيبني `Section` و`Report` بدونهم، فبيرجعوا بقيمهم الافتراضية.
- الأثر على محمد: تقرير مؤرشف يترجع ويتصدّر تاني بيطلع أرقامه بلا تحذير الاعتماد، وكشف كل عميل مش هيبدأ صفحة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-134 [R10 · التقارير والتصدير] — ميزان المراجعة وكشف الحساب مبنيين ومختبَرين ومفيش طريق ليهم من البرنامج
- الموضع: src/omni/reporting/statements.py:119 و:207
- القياس: مقروء من الكود مش متشغّل: بحثت في src/ وscripts/ عن `trial_balance` و`customer_statement`، مفيش مستدعي بره الملف. نفس الحالة لـ`to_xlsx` في src/omni/reporting/xlsx.py.
- الأثر على محمد: التقارير اللي الملف نفسه بيقول إنها بتتقري أكتر من غيرها مفيش زرار ولا أمر بيوصلها؛ المتاح من الشاشة تقرير الجدول المفتوح بس.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-135 [R13 · التقارير والتصدير] — أرقام الفلوس في خلايا الوورد بتطلع محاذية للشمال فالفاصلة العشرية مش على خط واحد
- الموضع: src/omni/reporting/word.py:644
- القياس: من صورة صفحة الـPDF: في عمود «مدين» القيم `15,000.00` و`0.00` بيبدأوا من نفس الحد الشمال للخانة، يعني محاذاة شمال مش يمين، والفاصلة العشرية مش على خط واحد.
- الأثر على محمد: عمود فلوس مش بيتقري بالعين بسرعة زي ما بيقراه في أي كشف بروفشنال.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-136 [R12 · التقارير والتصدير] — جدول اللوحة في HTML بيحوّل كل عمود عشري لفلوس
- الموضع: src/omni/ui/shell/dashboard_export.py:266-271
- القياس: مقروء من الكود مش متشغّل: كل عمود float بيتنسّق بـ`number_text(value,"money")`، والصحيح بـ`"count"`.
- الأثر على محمد: عمود كمية 12.5 يطلع 12.50، وعمود معدّل 15.5 يطلع 15.50، بينما الشاشة بتعرض القيمة زي ما هي.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-137 [R07 · التقارير والتصدير] — كاتب إكسل التقرير بيرمي على عنوان فيه نقطتين أو شرطة، وخلايا المعادلات بلا فورمات رقم
- الموضع: src/omni/reporting/xlsx.py:166 (مقابل :53-58) و:137-144
- القياس: `to_xlsx` على تقرير عنوانه «تقرير: 2026/12» بيرمي `ValueError: Invalid character : found in sheet title`؛ وخانة المعادلة B8 فورماتها `General` مش فورمات قيمتها. (المسار ده مش موصول بواجهة ولا CLI دلوقتي.)
- الأثر على محمد: أي تصدير إكسل لتقرير عنوانه فيه «:» أو «/» بيفشل برسالة إنجليزي، ولو نجح فخانة الإجمالي بتظهر بأرقامها العشرية كاملة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-138 [R14 · التقارير والتصدير] — حاشية المعادلة في HTML بتتفرض LTR على جملة عربية
- الموضع: src/omni/reporting/html.py:215
- القياس: الملف المصدَّر بيحتوي `<p class="formula-note" dir="ltr">المعادلة: ...` على جملة عربية. (بيظهر بس لما التقرير يكون فيه معادلة، ومفيش بانِي حالي بيحط معادلات.)
- الأثر على محمد: سطر عربي في تقرير عربي بيتقرا من الشمال.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-139 [A5 · الاستيراد والمدخلات] — فاصلة عشرية بأكتر من منزلتين بتتحوّل لرقم صحيح أكبر عشرة آلاف مرة [مانع]
- الموضع: `src/omni/storage/columnar.py:281`
- القياس: ملف `name,rate` / `Ali,"48,5678"` / `Sara,"50,1234"`. المعاينة: 48.5678 و50.1234. الجدول: BIGINT 485678 و501234. اتنفّذ على 8f0d0d6، duckdb 1.5.6.
- الأثر على محمد: سعر بوحدة أو معدل صرف بأربع منازل بيتضرب في عشرة آلاف، والإجمالي يطلع غلط من غير أي تحذير.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

- **الحالة: اتصحح جزئيًا في `ed48172`+ (12 ديسمبر 2026)** — المعاينة بقت تقرا العمود كله مرة واحدة
  (`imports/service.py:_decimal_hint`) بنفس قاعدة الجدول: فاصلة لوحدها وبعدها ١–٢ منزلة عشرية،
  وإلا آلاف؛ نقطة لوحدها عشرية. اتقاس على العمودين اللي في البند: «48,5678» بقت 485678 في المعاينة
  زي الجدول، و«1.234» بقت 1.234 في المعاينة زي الجدول (٣ تستات في
  `tests/test_release_blockers_2026_12_12.py`).
  **اللي لسه مفتوح:** عمود فيه الشكلين مع بعض (فاصلة آلاف ونقطة عشرية في قيمة، وفاصلة لوحدها في
  قيمة تانية) — القرار فيه لسه لكل قيمة في الجدول، فممكن يختلف عن المعاينة. الحل الكامل: الجدول
  ياخد القاعدة على مستوى العمود (`_unformatted` بمُعامل قاعدة) + رفض العمود لو الشكلين بيتناقضوا.

- **الحالة: اتصلح** (12 ديسمبر 2026) — بالقياس: «48,5678»→48.5678 و«1,2345»→1.2345 على الفاصلة والمنقوطة، في المعاينة والجدول.
## DF-140 [A6 · الاستيراد والمدخلات] — النقطة كفاصل آلاف بتتقري كسر عشري [مانع]
- الموضع: `src/omni/storage/columnar.py:259-289`
- القياس: ملف `name,amount` / `Ali,1.234` / `Sara,12.500`. المعاينة: 1234 و12500. الجدول: DECIMAL(38,3) بقيم 1.234 و12.500. اتنفّذ على 8f0d0d6، duckdb 1.5.6.
- الأثر على محمد: ملف بيكتب الألف بنقطة (أوروبي أو مصري) بيتقري كسر عشري، فالمبلغ بيبقى أصغر ألف مرة.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

- **الحالة: اتصحح جزئيًا في `ed48172`+ (12 ديسمبر 2026)** — المعاينة بقت تقرا العمود كله مرة واحدة
  (`imports/service.py:_decimal_hint`) بنفس قاعدة الجدول: فاصلة لوحدها وبعدها ١–٢ منزلة عشرية،
  وإلا آلاف؛ نقطة لوحدها عشرية. اتقاس على العمودين اللي في البند: «48,5678» بقت 485678 في المعاينة
  زي الجدول، و«1.234» بقت 1.234 في المعاينة زي الجدول (٣ تستات في
  `tests/test_release_blockers_2026_12_12.py`).
  **اللي لسه مفتوح:** عمود فيه الشكلين مع بعض (فاصلة آلاف ونقطة عشرية في قيمة، وفاصلة لوحدها في
  قيمة تانية) — القرار فيه لسه لكل قيمة في الجدول، فممكن يختلف عن المعاينة. الحل الكامل: الجدول
  ياخد القاعدة على مستوى العمود (`_unformatted` بمُعامل قاعدة) + رفض العمود لو الشكلين بيتناقضوا.

## DF-141 [D1 · الاستيراد والمدخلات] — حارس قنابل الزيب مش مطبّق على ملفات إكسل [مانع]
- الموضع: `src/omni/ingest/readers.py:131-179` (مسار المصنفات مابيستدعيش `readers/bounds.py`، اللي مستخدم في `readers/ooxml.py:193` و`readers/mail.py:196` بس)
- القياس: على f3f07ab: xlsx حجمه 150 كيلوبايت بيفك لـ157 ميجا. المعاينة قبلته (477 ميجا رام)، والتحميل وصل 1.25 جيجا وفشل بـMemoryError بعد 14.6 ثانية. على 8f0d0d6 المعاينة قبلته ورفعت الذاكرة 384 ميجا. نفس الملف كـdocx بيترفض فورًا بـOMNI-RDR-015.
- الأثر على محمد: ملف صغير الحجم ممكن يوقف الجهاز أو يقتل البرنامج، وبعدها الرسالة بتقول له إن الملف تالف.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-142 [B1 · الاستيراد والمدخلات] — كل رسالة رفض بتتحوّل لجملة واحدة "تالف أو محمي بكلمة سر"
- الموضع: `src/omni/ui/shell/failures.py:22-23` و`src/omni/ui/shell/controller.py:1548`
- القياس: `explain()` على أربع رسائل مختلفة (OMNI-IO-011 «مافيهوش صفوف»، OMNI-IO-003 «صيغة غير مدعومة»، OMNI-IO-012 «OCR غير متاح»، OMNI-IO-010 «أكبر من حد القارئ») رجّعت نفس الجملة: «مش قادر أقرأ الملف: ممكن يكون تالف أو محمي بكلمة سر». اتنفّذ على 8f0d0d6.
- الأثر على محمد: أي ملف بيترفض، مهما كان السبب، بيسمع إن ملفه تالف أو محمي، ويضيع وقته في تصدير ملف سليم من جديد.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-143 [C2 · الاستيراد والمدخلات] — ملف CSV بترميز UTF-16 من إكسل بيتعاين صح وبيترفض عند التحميل
- الموضع: `src/omni/ingest/encoding.py:21-22` و`src/omni/storage/columnar.py:225-232`
- القياس: ملف UTF-16LE بعلامة BOM: المعاينة قرأته صح، والتحميل فشل بـ`The CSV Reader does not support the encoding: "utf-16-le"`. واسم أول عمود طلع فيه BOM. اتنفّذ على 8f0d0d6.
- الأثر على محمد: تصدير «Unicode Text» من إكسل بيتشاف في المعاينة وبيترفض عند التحميل.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-144 [C3 · الاستيراد والمدخلات] — ملف cp1256 بيتقال عليه utf-8 بثقة 100%، ومفيش مكان يختار فيه الترميز
- الموضع: `src/omni/ingest/encoding.py:73-83` و`src/omni/ui/shell/import_screen.py:99-126`
- القياس: ملف 4000 صف أولهم ASCII والعربي في آخر صف. المعاينة قالت «الترميز: utf-8 (تلقائي، ثقة 100%)»، والتحميل فشل بـ`Invalid unicode`. اتنفّذ على 8f0d0d6.
- الأثر على محمد: ملف من ويندوز بالعربي بيترفض، والبرنامج بيقول إنه واثق إنه UTF-8، ومفيش في الشاشة اختيار للترميز.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-145 [C1 · الاستيراد والمدخلات] — خلية أكبر من 1 ميجا في CSV بتمنع الملف من الدخول
- الموضع: `src/omni/ingest/readers.py:32` و`:209`، و`src/omni/ui/window.py:213-215`
- القياس: خلية 1.5 ميجا: المعاينة فشلت والتحميل فشل، ومحرك التحميل نفسه (duckdb) قرأ نفس الملف عادي (صفين). اتنفّذ على 8f0d0d6.
- الأثر على محمد: ملف فيه عمود نص طويل (ملاحظات أو JSON) بيترفض، والرسالة بتقول الترميز أو الفاصل.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-146 [C4 · الاستيراد والمدخلات] — ملف CSV بامتداد xlsx. بيترفض كإنه مصنف تالف
- الموضع: `src/omni/imports/service.py:243-282`
- القياس: ملف CSV باسم `actually_csv.xlsx`: رفض بـOMNI-IO-010 «تعذّر قراءة المصنف: قد يكون تالفاً أو محمياً بكلمة مرور». اتنفّذ على 8f0d0d6.
- الأثر على محمد: تصدير بنك أو نظام قديم بامتداد xlsx. بيترفض رغم إن البرنامج عنده قارئ CSV شغال.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-147 [C5 · الاستيراد والمدخلات] — ملف PDF محمي بكلمة سر: مفيش خطوة يعملها المستخدم جوه البرنامج
- الموضع: `src/omni/extract/pdf.py:83-89`، وخيار كلمة السر موجود في `src/omni/cli/main.py:828` بس
- القياس: PDF محمي: رفض بـOMNI-EXT-013 «the PDF is password protected»، ومفيش حقل كلمة سر في شاشة الاستيراد. اتنفّذ على 8f0d0d6.
- الأثر على محمد: ملف محمي بكلمة سر طريق مسدود، والرسالة اللي بتوصله بتقول إن الملف تالف.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-148 [D3 · الاستيراد والمدخلات] — حد duckdb المعلن في pyproject بيمنع أي استيراد CSV
- الموضع: `pyproject.toml:26` (`duckdb>=1.0,<2`) مقابل `src/omni/storage/columnar.py:226-227`
- القياس: duckdb 1.0.0 و1.1.3: كل استيراد CSV بيفشل بـ`Binder Error: Invalid named parameter "encoding" for function read_csv`. على 1.2.2 و1.5.6 شغال.
- الأثر على محمد: لو البيئة ركّبت الحد المعلن، كل ملف CSV بيترفض، والرسالة بتقول ترميز أو فاصل.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-149 [D2 · الاستيراد والمدخلات] — مفيش حد لحجم المدخلات غير JSON وPDF
- الموضع: `src/omni/ingest/engine.py:246` و`:328`، و`src/omni/imports/service.py:1018`، و`src/omni/readers/structured.py:537`
- القياس: مقروء من الكود مش متشغّل. الحجم بيتفحص في JSON (64 ميجا، `structured.py:215`) وPDF (128 ميجا، `extract/pdf.py:59`) بس؛ مفيش حد لـCSV أو XML أو DXF أو الصور، والمصنف بيتقرا كله في الرام مرتين.
- الأثر على محمد: ملف ضخم بيوصل للرام قبل أي رفض، والفشل بيطلع كرسالة "تالف".
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-150 [B2 · الاستيراد والمدخلات] — زر المعاينة بيفشل بصمت على ملف تالف
- الموضع: `src/omni/ui/shell/import_screen.py:145` و`:148-161`
- القياس: مقروء من الكود مش متشغّل. الـpreviewer بيتنادى من غير try، والاستثناء بيروح للـexcepthook اللي بيكتب في اللوج بس (`src/omni/desktop.py:213-229`).
- الأثر على محمد: يدوس «معاينة» على ملف تالف ومفيش أي حاجة بتحصل على الشاشة.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

- **الحالة: اتصلح** (12 ديسمبر 2026) — بالكود: المعاينة بقت بتمسك `OmniError` وتعرض الكود والرسالة (تست في `tests/test_ui_import_measurement.py`).
## DF-151 [B3 · الاستيراد والمدخلات] — الجملة العربية اللي بتقول السبب بتتبدّل في الواجهة قبل ما توصل
- الموضع: `src/omni/ui/shell/controller.py:1548` مقابل `src/omni/imports/service.py:914`
- القياس: مقروء من الكود مش متشغّل. الواجهة بتبعت `explain(message)` بدل نص الخطأ، فالرسالة اللي الخدمة بتبنيها مش بتتعرض.
- الأثر على محمد: نص فيه السبب والخطوة موجود في الكود وبيضيع قبل الشاشة.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-152 [E1 · الاستيراد والمدخلات] — عدّاد الصفوف في المعاينة بيعدّ سطور مش صفوف
- الموضع: `src/omni/imports/service.py:386-390` و`:432`
- القياس: ملف فيه خلية بثلاث سطور: المعاينة قالت 4 صفوف، والجدول فيه 2. اتنفّذ على 8f0d0d6.
- الأثر على محمد: رقم الصفوف اللي بيشوفه قبل التحميل غلط.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-153 [E2 · الاستيراد والمدخلات] — سطور فاضية قبل الهيدر بتخلي المعاينة تقول صفر أعمدة
- الموضع: `src/omni/imports/service.py:404-445`
- القياس: ملف بثلاث سطور فاضية قبل الهيدر: المعاينة عرضت 0 أعمدة و3 ملاحظات بتقول «غالبًا فاصلة آلاف مش مقتبسة»، والتحميل نفسه نجح بصفين وأعمدة صحيحة. اتنفّذ على 8f0d0d6.
- الأثر على محمد: المعاينة بتقول له إن ملفه بايظ وهو سليم.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-154 [E4 · الاستيراد والمدخلات] — فلتر نافذة الفتح بيخفي معظم الصيغ المدعومة
- الموضع: `src/omni/branding/strings/ar.json:179` و`src/omni/branding/strings/en.json:179`
- القياس: الفلتر = «ملفات بيانات (*.csv *.tsv *.txt *.xlsx *.xls *.parquet)»، والـPDF وDXF وJSON وXML والصور والكشوف البنكية (ofx/mt940/camt) وeml/msg/sqlite كلهم في `SUPPORTED_KINDS`. اتنفّذ على 8f0d0d6.
- الأثر على محمد: بيدوّر على ملف PDF في نافذة الفتح ومش لاقيه، ولازم يختار «كل الملفات» كل مرة.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-155 [E3 · الاستيراد والمدخلات] — تعليمات تحويل DWG مش بتوصل للمستخدم
- الموضع: `src/omni/readers/dxf.py:57-62` و`:248-249` مقابل `src/omni/imports/service.py:59-95`
- القياس: ملف `plan.dwg`: رفض بـOMNI-IO-003 بقائمة امتدادات مدعومة، مش خطوات التحويل المكتوبة في `dxf.py`. اتنفّذ على 8f0d0d6.
- الأثر على محمد: التعليمات اللي بتقول له يحوّل الملف من AutoCAD أو Revit مابتوصلهوش.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-156 [UX-1 · الواجهة] — التشغيل العادي بيعرض بيانات وشاشات بتقول «مفيش جدول» [مانع]
- الموضع: src/omni/desktop.py:298 (فرع المشروع النموذجي) مقابل src/omni/desktop.py:318 (توصيل الشاشات بيحصل بس لو الملف جاي من سطر الأوامر أو --demo)
- القياس: شغّلت البرنامج من غير وسائط على 8f0d0d6: شبكة البيانات 36 صفًا، و`shell.assurance._source = None`، و`analysis.source = None`، و`review._model = None`، و`cross_source._source = None`؛ ودوسة `assurance.run_scan()` رجّعت «لا جدول مفتوح بعد.»
- الأثر على محمد: يفتح البرنامج، يشوف بيانات، يروح يفحص فيقاله مفيش جدول — يفتكره بايظ أو يستورد الملف كل مرة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-157 [UX-2 · الواجهة] — صف الإجمالي بيركب فوق سطر التذييل في جداول الشاشات [مانع]
- الموضع: src/omni/ui/components/data_table.py:1310-1338 (`_snap_view_height`) مع 1029-1031 (ترتيب الشبكة وصف الإجمالي والتذييل في التخطيط)
- القياس: شاشة التحليل على ملف العينة (36 صفًا)، نافذة 1440×900 (نفس المقاس اللي desktop._run بيحطّه): صف الإجمالي «2,545,485.54» مترسوم فوق سطر التذييل «عرض 1 إلى 12 من 36 صفًا · لكل صفحة 50 صفًا»، والاتنين مش مقروئين. مفيش تست على الهندسة دي في tests/test_ui_components_table.py.
- الأثر على محمد: مش شايف إجمالي العمود ولا هو واقف فين من الجدول.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-158 [UX-3 · الواجهة] — فشل البدء مش بيوصل للمستخدم في نسخة ويندوز
- الموضع: src/omni/desktop.py:489-500 (الرسالة بتتكتب على stderr) مع packaging/omnianalyzer.spec:232 (`console=False`)
- القياس: شغّلت `python -m omni.desktop --file /tmp/broken.xlsx` (ملف نصي بامتداد xlsx): exit=1، والجملة العربية «تعذّر قراءة المصنف… (OMNI-IO-010)» طلعت على stderr بس. البناء نافذة بدون كونسول، فالمستخدم مشافش لا نافذة ولا رسالة.
- الأثر على محمد: يدوس على ملف بـ«افتح بواسطة» ومفيش أي حاجة تحصل، ومش عارف السبب.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-159 [UX-4 · الواجهة] — أي عطل في الفحص بيتشخّص «عمود أرقام فيه نص»
- الموضع: src/omni/ui/shell/assurance_screen.py:605-610 (`except Exception` → `shell.assurance.scan_failed`)
- القياس: مقروء من الكود مش متشغّل — ماقدرتش أطلّع استثناء غير اللي النص بيوصفه من مسار الفحص. النص نفسه ثابت في branding/strings/ar.json: «الفحص ما اشتغلش: عمود المفروض يكون أرقام فيه قيم مش أرقام. نظّف العمود أو استبعده وجرّب تاني.»
- الأثر على محمد: عطل تاني (اتصال، عمود ناقص، ملف مقفول) بيوديه ينضّف عمود سليم.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-160 [UX-5 · الواجهة] — أقل مقاس للنافذة أكبر من لابتوب 1366×768
- الموضع: مقاس من `window.minimumSizeHint()` = 1395×850 على 8f0d0d6 (النافذة بترفض تصغر: طلبت 1366×768 فرجّعت 1395×890، وطلبت 1280×800 فرجّعت 1395×890)
- القياس: probe5.py على 8f0d0d6، تلات مقاسات مطلوبة، والناتج المقاس مطبوع لكل واحد.
- الأثر على محمد: على شاشة 1366×768 النافذة مش بتدخل، والتذييل وصف الإجمالي بيقعوا برّه الشاشة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-161 [UX-6 · الواجهة] — النسخة الإنجليزية هتطلع نص LTR في تخطيط RTL (سؤال مش عيب مثبت)
- الموضع: ui/app.py:32 و ui/brand.py:62-67 بيحددوا الاتجاه من اللغة، لكن ui/window.py:95، ui/grid.py:782، ui/inspector.py:62، ui/rules_panel.py:68، ui/shell/palette.py:39، ui/shell/onboarding.py:112، ui/designer.py:142/226/325/549/656، ui/pipeline.py:197، ui/shell/b_shell.py:233 بيفرضوا RightToLeft من الكود
- القياس: مقروء من الكود مش متشغّل — ماجرّبتش بناء `locale: "en"` من ملف هوية.
- الأثر على محمد: مالوش أثر دلوقتي؛ بيبقى عيب لحظة ما حد يبيع نسخة إنجليزية.
- الحالة: سؤال مفتوح — مسجّل 2026-12-12

## DF-162 [WIRE-2 · التوصيل] — الفحوص المحاسبية مكتوبة ومش موصولة، والمحرك فيه نسخة تانية منها
- الموضع: src/omni/assurance/sod.py:85، src/omni/assurance/threeway.py:164، src/omni/assurance/vendors.py:61، src/omni/assurance/aging.py:78، src/omni/assurance/workingpaper.py:54، src/omni/assurance/sampling.py:119,167؛ والمكرر: src/omni/assurance/engine.py:435,737,934,960
- القياس: grep على src/omni/ui وsrc/omni/cli = صفر نداء لـ check_sod / threeway.match / duplicate_vendors / age / workingpaper / mus_sample / stratified_sample. الشاشة بتنادي run_assurance بس (ui/shell/assurance_screen.py:21,593). ومقروء من الكود مش متشغّل: المحرك بيستخدم try_cast (engine.py:449)، فعمود ترقيمه نصي زي INV-000123 بيخرج من فحص الفجوات.
- الأثر على محمد: ممكن يقول لعميل عنده فصل مهام ومطابقة ثلاثية وأوراق عمل، ومش هيلاقي زرار يعملها.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026 [مانع]

## DF-163 [WIRE-3 · التوصيل] — ميزان المراجعة وكشف الحساب والنسب والانحرافات: دوال بلا أي نداء
- الموضع: src/omni/reporting/statements.py:119,207؛ src/omni/fiscal/ledger.py:126؛ src/omni/fiscal/ratios.py:74,205؛ src/omni/fiscal/variance.py:135
- القياس: grep على src/omni/ui وsrc/omni/cli لـ trial_balance( / customer_statement( / compute_ratios( / variance_report( = صفر.
- الأثر على محمد: المحرك بيطلع ميزان ونسب، ومفيش شاشة ولا أمر بيطلعهم للمحاسب.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026 [مانع]

## DF-164 [WIRE-1 · التوصيل] — 82 موديول بلا طريق للمستخدم، والسجل بيعدّهم «خلص»
- الموضع: docs/register/OMNI-PROMPTS-REGISTER-370-items.md:20-25
- القياس: python3 scripts/access_map.py على 8f0d0d6 = 420 موديول، 338 موصول، 82 غير موصول (13,289 سطر). وعدّ صفوف السجل = 313 «خلص» مقابل 304 في جدول الحالات، و18 جزئي مقابل 22.
- الأثر على محمد: السجل اللي بيتبعتله بيقول «خلص» على بنود كودها مفيش طريق ليه، وجدول الحالات بيناقض صفوفه.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026 [مانع]

## DF-165 [WIRE-4 · التوصيل] — وضع الخدمة والـAPI والدفعات بلا نقطة تشغيل
- الموضع: src/omni/service/server.py:140؛ src/omni/cli/main.py:94,108,118,824؛ pyproject.toml:129-132
- القياس: make_server مش متنادية في أي مكان في src، ومفيش __main__ في service/، والـCLI فيه 4 أوامر. (السجل بيسجّل P1-28 وP14-03..P14-06 «خلص».)
- الأثر على محمد: وضع الخدمة اللي ممكن يتباع كترخيص مش ممكن يتشغّل من أي حاجة في الشيب.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026 [مانع]

## DF-166 [WIRE-5 · التوصيل] — المساعد العربي/الإنجليزي مكتوب ومش موصول
- الموضع: src/omni/assistant/commands.py:167
- القياس: grep لـ omni.assistant في src بره مجلده = صفر. (السجل P21-54..57 «خلص».)
- الأثر على محمد: «الأوامر بالعربي» مش موجودة في البرنامج.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026 [مانع]

## DF-167 [WIRE-6 · التوصيل] — قارئ البنك متكرر مرتين، وشاشة داشبورد كاملة ميتة
- الموضع: src/omni/bank/read.py:1 مقابل src/omni/readers/bank.py:425؛ src/omni/ui/views/dashboards.py:202
- القياس: omni/bank (619 سطر، 3 صيغ) بلا مستورد في src (orphan في access_map)؛ الشغال readers/bank.py عبر imports/statement.py:17. ui/views/dashboards.py (757 سطر) بلا مستورد، والسبب مكتوب في ui/shell/controller.py:233-236.
- الأثر على محمد: إصلاح في قارئ البنك مش بيوصل للتانى، وتستات بتطمن على كود مش شغال.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-168 [WIRE-7 · التوصيل] — موديول قياس اتشحن جوه الحزمة، وتسمية الأعمدة في SQL ليها تلات إجابات
- الموضع: src/omni/personas/tasks.py:1؛ src/omni/core/sql_ident.py:1-8؛ src/omni/assurance/engine.py:232؛ src/omni/viz/aggregate.py:76
- القياس: personas مستدعاة من scripts/persona_tasks.py:17 والتستات بس، والـorphans زادوا من 80 لـ82 في النسخة دي. sql_ident.py بيقول إنه «المكان الوحيد» للتسمية، وفيه اتنين تانيين شغالين بقواعد مختلفة (engine بيرفض الاسم، viz بيقتبسه بشرط).
- الأثر على محمد: كود قياس بيتشحن في المثبّت، واسم عمود فيه علامة تنصيص بيتعامل معاه تلات طرق.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-169 [WIRE-8 · التوصيل] — خريطة الوصول أرقامها قديمة
- الموضع: docs/access-map.md:3-4
- القياس: الملف بيقول 393 موديول / 310 موصول / 83 غير موصول؛ نفس الأداة على 8f0d0d6 بتطلع 420 / 338 / 82.
- الأثر على محمد: الخريطة اللي بيتعتمد عليها لتقييم «إيه اللي شغال» مش محدّثة.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-170 [DOC-1 · التوثيق وإعادة البناء] [مانع] — بناء الـexe المكتوب بيقف على OCR ناقص، والتوثيق ساكت عنه
- الموضع: `README-BUILD.md:79`، `packaging/omnianalyzer.spec:74-85`، `packaging/ocr_bundle.py:30`، `packaging/build-win.ps1:68`
- القياس: `pyinstaller packaging/omnianalyzer.spec` على 8f0d0d6 → exit 1: `this build would ship without OCR: vendor/tesseract is missing`. و`ocr_bundle.problems(Path('.'))` → `['vendor/tesseract is missing']`. و`README-BUILD.md` و`packaging/WINDOWS-BUILD-STEPS.md` فيهم صفر إشارة لـ`vendor/tesseract` أو `BUNDLED-OCR.md` أو `OMNI_ALLOW_NO_OCR`
- الأثر على محمد: أي حد بيبني من المكتوب بيوقف في الخطوة الخامسة ويرجّعله «الملفات ناقصة»، والحل موجود في ملف جوه نفس الزيب ومحدش بيوصله.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-171 [DOC-2 · التوثيق وإعادة البناء] [مانع] — أمر التسطيب المكتوب بيخلّي الاختبارات تستحيل
- الموضع: `README.md:29`، `Makefile:6`، `docs/START-HERE.md:77`، `docs/dev/guide.md:56` مقابل `.github/workflows/pr-checks.yml:54` و`.github/workflows/ci.yml:55`
- القياس: `pip install -e ".[dev]"` ثم `pytest --collect-only -q` على 8f0d0d6 → **36 خطأ تجميع** و6312 اختبار؛ كل الأخطاء `No module named 'PySide6'`/`shiboken6`. وبعد `-e ".[dev,ui]"` → **7225 اختبار، صفر أخطاء**
- الأثر على محمد: اللي بيتبع README أو الـMakefile مش بيقدر يشغّل ولا اختبار، ويفتكر الكود بايظ.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-172 [DOC-3 · التوثيق وإعادة البناء] [مانع] — خطوات التحقق من الإصدار مكتوبة على 0.1.0 والفعلي 0.1.7
- الموضع: `packaging/WINDOWS-BUILD-STEPS.md:64,73,76,89`، `README-BUILD.md:58`، `docs/START-HERE.md:92,146,152`، `docs/dev/guide.md:81,180` مقابل `src/omni/__init__.py:22`
- القياس: `omni version` → `omni 0.1.7 (engine 0.1.0)`؛ `omni-desktop --version` → `OmniAnalyzer 0.1.7`. والوثيقة بتقول «لو طلع أي حاجة غير 0.1.0 بلاش تكمل للمثبت»
- الأثر على محمد: الباني بيشوف 0.1.7، يقارن بـ0.1.0، يفتكر البناء غلط ويوقف الشغل وهو سليم.
- **اتصلّح** (2026-12-12 على `691c94d`): كل المواضع بقت 0.1.8، والقياس من الشجرة:
  `omni version` → `omni 0.1.8 (engine 0.1.0)` · `omni-desktop --version` → `OmniAnalyzer 0.1.8` ·
  `--check` → `OmniAnalyzer 0.1.8: دفتر أستاذ تجريبي • 36 صفًا • 6 عمودًا • 13 تبويبًا • المظهر light`.
  و`packaging/test-kit/اقرا-قبل-الاختبار.md:13` كان لسه بيقول `OmniAnalyzer 0.1.0` واتصلّح لـ`0.1.8`،
  وسطر «6 تبويبات» فيه بقى 13 بالاسم بعد ما اتعّدت التبويبات على الشجرة
  (`window.tabs.count()` = 13). وادعاء إن رن `48486316272` أنتج `Setup-0.1.8` في
  `docs/START-HERE.md` و`docs/dev/guide.md` كان غلط — الرن ده أنتج `Setup-0.1.0`.
- الحالة: **مقفول** — 2026-12-12 (التحقق: الأوامر اللي فوق على `691c94d`).

## DF-173 [DOC-4 · التوثيق وإعادة البناء] [مانع] — بوابة الأنواع `make types` حمرا
- الموضع: `README.md:44-50`، `docs/START-HERE.md:115-140` مقابل `src/omni/extract/tables.py:242,244,252,254,275,276`، `src/omni/reporting/pdf.py:85,106,107,128,177`، `src/omni/assurance/threeway.py:202,208`، `src/omni/storage/columnar.py:142`، `src/omni/ui/shell/analysis.py:154`، `src/omni/core/licence.py:63`، `src/omni/viz/axis.py:71`، `src/omni/bank/model.py:47`، `src/omni/bank/read.py:42`، `src/omni/validation/confidence.py:91`، `src/omni/reporting/table_report.py:285`
- القياس: `python -m mypy` على 5f3e06f (mypy المثبّت في `[dev]`، 432 ملف) → **48 خطأ في 12 ملف** (أكبر مصدر `reporting/pdf_arabic.py` بـ22 و`extract/signatures.py` بـ3). الرقم القديم («31 لـ23») كان مقاس على **الملفات المتغيّرة** زي `pr-checks`، والبوابة المكتوبة `make types` = `python -m mypy` على الشجرة كلها. القرار: البوابة تفضل على الشجرة كلها، والرقم في الوثيقة هو 48.
- و`ruff check` على `src` و`tests` و`scripts` أخضر
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-174 [DOC-5 · التوثيق وإعادة البناء] — سطر الناتج المتوقع في README-BUILD غلط في النسخة والتبويبات
- الموضع: `README-BUILD.md:56-59` مقابل `src/omni/desktop.py:507-513`
- القياس: `QT_QPA_PLATFORM=offscreen omni-desktop --check` → `OmniAnalyzer 0.1.7: دفتر أستاذ تجريبي • 36 صفًا • 6 عمودًا • 13 تبويبًا • المظهر light` وسطر تاني `commercial=False licence=open`. المكتوب: 0.1.0 و4 تبويبات وسطر واحد
- الأثر على محمد: أي مقارنة بين الناتج والمكتوب بتطلع فرق، فيفتكر فيه عيب.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-175 [DOC-6 · التوثيق وإعادة البناء] — أمر في README مش موجود
- الموضع: `README.md:35` مقابل `src/omni/cli/main.py:94-97`
- القياس: `omni --version` → exit 2، `No such option: --version`. الصح `omni version`
- الأثر على محمد: أول أمر في قسم الاستخدام بيفشل.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-176 [DOC-7 · التوثيق وإعادة البناء] — الزيب المسلَّم مش من السكربت اللي دليل البناء بيشترطه
- الموضع: `packaging/WINDOWS-BUILD-STEPS.md:17-24` مقابل `scripts/make_source_zip.sh:21,28-34` و`.gitignore:17` و`docs/START-HERE.md:6`
- القياس: الزيب المسلَّم مفيهوش ملف `COMMIT`، والوحيد اللي بيكتبه هو `make_source_zip.sh`، والاسم اللي بيطلّعه `omnianalyzer-src-<sha>.zip` مش `omnianalyzer-source.zip` اللي في `README-BUILD.md:27`
- الأثر على محمد: الخطوة صفر في دليل البناء («اتأكد إن الحزمة هي الكوميت الصح») مستحيلة من الزيب اللي في إيده.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-177 [DOC-8 · التوثيق وإعادة البناء] — أرقام مكتوبة كأنها على الشجرة الحالية وهي من شجرة أقدم
- الموضع: `docs/START-HERE.md:104-113`، `docs/dev/guide.md:112-122,150`
- القياس: على 8f0d0d6: `pytest --collect-only` (بـ`[dev,ui]`) = 7225 (المكتوب 4820 و11 خطأ)؛ `ruff format --check` = 952 ملف (المكتوب 739). وعلى f3f07ab: `pytest tests/fuzz -q` = 1062 اتجمعوا / 1060 نجحوا / 2 فشلوا (المكتوب 656/654/2)
- الأثر على محمد: الأرقام اللي بيتباهى بيها أو بيطمن بيها مش أرقام النسخة اللي في إيده.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-178 [DOC-9 · التوثيق وإعادة البناء] — CI.md بيوصف مستودع تاني
- الموضع: `CI.md:3-10,50-51` مقابل `.github/workflows/pr-checks.yml:2-3`، `security.yml:7-9`، `nightly.yml:2-4`، `build-windows.yml:26,54,179,241`، و`tests/test_workflows_are_manual_only.py:39-52`
- القياس: مقروء من الكود مش متشغّل. CI.md بيقول «الوركفلو الوحيد windows.yml ومفيش زناد تلقائي»، والواقع 3 وركفلوهات تلقائية بأسباب مكتوبة في التست نفسه؛ وبيقول إن build-windows.yml مالوش خطوة vendor للـOCR وفيه 4
- الأثر على محمد: حد بيقرا CI.md بيهمل فحص الـPR لأنه فاكر مفيش CI.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-179 [DOC-10 · التوثيق وإعادة البناء] — `installer.nsi` موصوف غلط بأنه Inno Setup
- الموضع: `docs/dev/guide.md:171` مقابل `packaging/installer.nsi:12-20`، `packaging/build-win.ps1:95`، `.github/workflows/windows.yml:538-613`
- القياس: مقروء من الكود مش متشغّل. `installer.nsi` سكربت NSIS (بيتبني بـ`makensis`)، ومثبّت Inno بيتولّد جوه الـworkflow. وفيه طريق تالت MSI في `packaging/build-msi.ps1`
- الأثر على محمد: مش واضح أنهي مثبت هو اللي بيتسلّم للعميل، وده سؤال بيتكرر.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-180 [DOC-11 · التوثيق وإعادة البناء] — إصدار PyInstaller مكتوب مرتين بشكلين
- الموضع: `packaging/WINDOWS-BUILD-STEPS.md:45` (6.11.1) مقابل `README-BUILD.md:78` و`packaging/requirements-win-build.txt:49` (6.22.3) و`packaging/omnianalyzer.spec:193-196`
- القياس: مقروء من الكود مش متشغّل. الاتنين موجودين على PyPI، فمش عطل بناء
- الأثر على محمد: الطريق اليدوي بيركّب نسخة غير اللي الباقي بيتكلم عنها، وأي فرق في البناء بيتحسب على النسخة الغلط.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-181 [DOC-12 · التوثيق وإعادة البناء] — خرائط الشجرة قديمة
- الموضع: `README.md:9-11,54-67`، `docs/START-HERE.md:214-272`
- القياس: عدّيت الملفات على 8f0d0d6: tests 498 (المكتوب 216)، docs 177 (101)، scripts 41 (20)، packaging 23 (21)؛ و`src/omni` فيه 42 باكدج، باكدجتين منهم مش في الجدول أصلًا: `format/` و`assistant/`
- الأثر على محمد: اللي بيفتح المشروع أول مرة بياخد خريطة مش بتوصف اللي في إيده.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-182 [DOC-13 · التوثيق وإعادة البناء] — افتراضي إصدار المثبت في الـworkflow قديم
- الموضع: `.github/workflows/windows.yml:546`
- القياس: مقروء من الكود مش متشغّل. `$version = "0.1.5"` لو ملقتش رقم النسخة من البوابات
- الأثر على محمد: لو الخطوة اللي قبله ما كتبتش الملخص، المثبت بيتسمى 0.1.5 بهدوء.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-183 [DOC-14 · التوثيق وإعادة البناء] — السجل: الهيدر بيقول رقم وصفوفه بتقول رقم تاني
- الموضع: `docs/register/OMNI-PROMPTS-REGISTER-370-items.md:20-25,27` مقابل صفوفه: 151، 441، 475، 492، 516، 542، 545، 546، 555، 565، 595، 596
- القياس: عدّيت العمود الخامس في 370 صف على 8f0d0d6 → 314 خلص · 18 جزئي · 1 ناقص · 6 لم يُختبر · 29 قاعدة · 2 مرفوض. والهيدر بيقول 304 · 22 · 2 · 10 · 30 · 2. والسطر 27 بيسمّي 11 صف نزلوا من «خلص» وكلهم لسه مكتوبين «خلص»
- الأثر على محمد: الرقم اللي بيتبعت في التقرير بيخالف الصفوف اللي تحته في نفس الملف، وأول واحد بيعدّ هيكشفه.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-184 [DOC-15 · التوثيق وإعادة البناء] — `docs/windows-ui-run.md` أوامره مش شغالة زي ما هي
- الموضع: `docs/windows-ui-run.md` (سطر أوامر `ui_screens.py --out` وسطر `check_baseline.py --test-log`) مقابل `scripts/ui_screens.py:22` و`scripts/check_baseline.py:62`
- القياس: `scripts/ui_screens.py` مالوش أي `--out` وبيكتب على `OUT = Path("/downloads")`، وشغّلت السكربت → `duckdb.IOException: No files found that match the pattern "/tmp/viz-10m.parquet"`. و`check_baseline.py --job ui-windows --test-log` من غير ملفات (زي ما اللوب اللي قبله بيسيبها) → `error: argument --test-log: expected at least one argument`
- الأثر على محمد: الشخص اللي هيمشي بالأوامر دي على جهاز ويندوز مش هيطلّع الصور ولا البيسلاين، ويرجع يقول «الكلام مش مظبوط».
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-185 [DOC-16 · التوثيق وإعادة البناء] — سطر زيادة في `omni version` مش في أي وثيقة
- الموضع: `src/omni/cli/main.py` (الأمر `version`) مقابل `docs/START-HERE.md:92` و`docs/dev/guide.md:81`
- القياس: `omni version` على 8f0d0d6 بيطبع سطرين: `omni 0.1.7 (engine 0.1.0)` و`نسخة بلا مفتاح ثقة — الطابعة التجارية مش متفعلة`
- الأثر على محمد: سطر مش متوقع في أول أمر بيتشغّل، ومفيش وثيقة بتفسّره.
- الحالة: مفتوح — مسجّل 12 ديسمبر 2026

## DF-186 [AR-15 · العربي] — اسم محمد ووظيفته مطبوعين في الشريط الجانبي لكل عميل [مانع]
- الموضع: src/omni/branding/strings/ar.json:562-563 و src/omni/ui/shell/b_shell.py:243-252
- القياس: بحث في الشجرة: الكارت بياخد `t("shell.sidebar.user_name")` و`t("shell.sidebar.user_role")` مباشرة، والقيم «محمد حسين شيديد» و«محاسب قانوني»، ومفيش setter ولا ربط بترخيص أو مستخدم.
- الأثر على محمد: أي نسخة بتتبيع هتفتح واسمه مكتوب فيها إنه هو اللي داخل.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-187 [AR-16 · العربي] — المنتج اسمه اتنين: OmniAnalyzer و«المحلل الاحترافي» [مانع]
- الموضع: src/omni/ui/window.py:94 و241 مقابل src/omni/branding/strings/ar.json:393 و457
- القياس: بحث في الشجرة: شريط العنوان `f"OmniAnalyzer — {dataset_label}"`، والشاشة الرئيسية `t("shell.home.product_name")` = «المحلل الاحترافي»، وشاشة الترحيب نفس الاسم.
- الأثر على محمد: العميل بيشوف اسمين لمنتج واحد، والتاني هو نفسه اسم تبويب في محلل المحاسبين، ومحمد اعترض قبل كده على خلط المنتجين.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-188 [AR-25 · العربي] — نص جديد في النسخة دي بيطلع بجمع مكسور [مانع]
- الموضع: src/omni/branding/strings/ar.json:116 و src/omni/ui/shell/assurance_screen.py:649
- القياس: شغّلت الكتالوج: `t("shell.assurance.summary_capped", total=600, rules=3, cap=200, errors=5, warnings=2, notes=1)` طلع «600 نتيجة على الأقل · 3 قاعدة وقفت عند أول 200 نتيجة · 5 خطأ · 2 تحذير · 1 ملاحظة». وبنفس المفتاح بـ1/1 طلع «1 نتيجة على الأقل · 1 قاعدة وقفت ... · 1 خطأ · 0 تحذير · 0 ملاحظة».
- الأثر على محمد: رسالة الحصيلة في شاشة الفحص بتقرا «3 قاعدة» و«5 خطأ» قدام عميل.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-189 [AR-26 · العربي] — «الطابعة التجارية» في مخرجات --version [مانع]
- الموضع: src/omni/cli/main.py:105
- القياس: مقروء من الكود مش متشغّل: `typer.echo("نسخة بلا مفتاح ثقة — الطابعة التجارية مش متفعلة")`. المقصود «الطبقة».
- الأثر على محمد: أول سطر بيشوفه في `--version` فيه كلمة غلط، و«الطابعة» معناها printer.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-190 [AR-01 · العربي] — سطر حصيلة شاشة التحليل بيطلع بجمع مكسور [مانع]
- الموضع: src/omni/branding/strings/ar.json:79 و src/omni/ui/shell/analysis.py:203
- القياس: شغّلت الكتالوج: `t("shell.analysis.summary", rows="3", columns=2, duplicates=0)` طلع «3 صفًا · 2 عمودًا · 0 صفًا مكررًا».
- الأثر على محمد: أول سطر في تبويب التحليل، وهو التبويب اللي بيحكم منه على جودة البرنامج.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-191 [AR-02 · العربي] — حصيلة شاشة الفحص والضمان بجمع مكسور [مانع]
- الموضع: src/omni/branding/strings/ar.json:117 و src/omni/ui/shell/assurance_screen.py:659
- القياس: شغّلت الكتالوج: `t("shell.assurance.summary", total=3, errors=1, warnings=1, notes=1)` طلع «3 نتيجة · 1 خطأ · 1 تحذير · 1 ملاحظة».
- الأثر على محمد: الحصيلة اللي بيقراها قبل ما يعتمد نتيجة فحص.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-192 [AR-03 · العربي] — شرايح شريط المشروع بتكتب «3 صف» و«5 عمود» [مانع]
- الموضع: src/omni/branding/strings/ar.json:617-618 و src/omni/ui/shell/controller.py:1584-1585
- القياس: شغّلت الكتالوج: `t("shell.project.rows", count="3")` طلع «3 صف»، و`t("shell.project.columns", count="5")` طلع «5 عمود».
- الأثر على محمد: الشريط ظاهر على طول فوق أي جدول مفتوح.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-193 [AR-13 · العربي] — زر صناديق الخطأ إنجليزي في واجهة عربية [مانع]
- الموضع: src/omni/ui/shell/controller.py:1670
- القياس: مقروء من الكود مش متشغّل: `QMessageBox.critical(...)` بزرار افتراضي، ومفيش أي QTranslator ولا ملف .qm في الشجرة ولا في packaging/omnianalyzer.spec.
- الأثر على محمد: أي رسالة خطأ بتبان بزر "OK" إنجليزي وسط شاشة عربية، ونفس الكلام على قوائم النقر بالزر الأيمن.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-194 [AR-14 · العربي] — المثبّت اللي بيتبني فعلاً إنجليزي [مانع]
- الموضع: packaging/build-win.ps1:84-95 و packaging/installer.nsi
- القياس: بحث: installer.nsi فيه صفر سطر لغة (لا LangString ولا MUI_LANGUAGE)، وbuild-win.ps1 بينادي `makensis packaging\installer.nsi`. المثبّت العربي الوحيد هو MSI في packaging/wix، ومش هو اللي بيتبنى.
- الأثر على محمد: العميل بيعدي على صفحات إنجليزي (Next/Install/Cancel) قبل ما يفتح برنامج عربي.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-195 [AR-04 · العربي] — حصيلة شاشة المراجعة بجمع مكسور
- الموضع: src/omni/branding/strings/ar.json:496 و src/omni/ui/shell/review_screen.py:340
- القياس: شغّلت الكتالوج: `t("shell.review.summary", queue=3, decisions=2)` طلع «3 بندًا في الطابور · 2 قرارًا مسجّلًا».
- الأثر على محمد: سطر الحصيلة في شاشة المراجعة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-196 [AR-05 · العربي] — عدّاد التنبيهات «3 غير مقروء»
- الموضع: src/omni/branding/strings/ar.json:448 و src/omni/ui/shell/notifications.py:124
- القياس: شغّلت الكتالوج: `t("shell.notifications.unread", count=3)` طلع «3 غير مقروء».
- الأثر على محمد: العدّاد جنب مركز التنبيهات.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-197 [AR-06 · العربي] — حصيلة الإهلاك «3 أصل»
- الموضع: src/omni/branding/strings/ar.json:640-641 و src/omni/ui/shell/month_end_screen.py:260,264
- القياس: شغّلت الكتالوج: `t("shell.depreciation.clean", assets=3)` طلع «السجل مطابق للجدول المحسوب: 3 أصل، مفيش فروق.»
- الأثر على محمد: شاشة قفل الشهر.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-198 [AR-07 · العربي] — حصيلة الاستحقاقات «3 مصروف، 2 استحقاق»
- الموضع: src/omni/branding/strings/ar.json:651 و src/omni/ui/shell/month_end_screen.py:296
- القياس: شغّلت الكتالوج: `t("shell.accruals.clean", expenses=3, accruals=2)` طلع «كل مصروف مغطّى وكل استحقاق اتعكس: 3 مصروف، 2 استحقاق.»
- الأثر على محمد: نفس الشاشة، القسم التاني.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-199 [AR-08 · العربي] — «قرأ 1 أدوار» و«11 أدوار»
- الموضع: src/omni/branding/strings/ar.json:81 و src/omni/ui/shell/assurance_screen.py:666
- القياس: شغّلت الكتالوج: `t("shell.assurance.clean", roles=1)` طلع «الفحص تم، مفيش ملاحظات على الجدول المفتوح (قرأ 1 أدوار).» وبنفس القالب roles=11 بيدّي «11 أدوار».
- الأثر على محمد: رسالة «الفحص تم» وهي الرسالة اللي بيبني عليها قرار إن الملف سليم.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-200 [AR-09 · العربي] — «3 فئة» في إشعار تجميع الرسم
- الموضع: src/omni/branding/strings/ar.json:596 و src/omni/ui/designer.py:518
- القياس: شغّلت الكتالوج: `t("viz.cap.notice", hidden=3, total="1,200", categories=11, limit=8)` طلع «اتجمّعت 3 فئة في عمود «الباقي» ... عبر 11 فئة ... والحد 8 فئة».
- الأثر على محمد: إشعار تحت الرسم في شاشة التصميم، بيشرح له إن عمود «الباقي» مجموع مش فئة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-201 [AR-10 · العربي] — «تم فتح sales.xlsx — 3 صفًا»
- الموضع: src/omni/branding/strings/ar.json:185 و src/omni/ui/shell/controller.py:1593
- القياس: شغّلت الكتالوج: `t("shell.controller.loaded", name="sales.xlsx", rows="3")` طلع «تم فتح sales.xlsx — 3 صفًا».
- الأثر على محمد: إشعار نجاح فتح الملف.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-202 [AR-11 · العربي] — الصفر والمئات بتطلع بصيغة نصب
- الموضع: src/omni/branding/counts.py:30-39
- القياس: شغّلت `count_of` من omni.branding.counts: 0 → «0 صفًا»، 100 → «100 صفًا»، 101 → «101 صفًا»، 103 → «103 صفوف»، 3 → «3 صفوف».
- الأثر على محمد: عدّاد بيقول «0 صفًا» أو «100 صفًا» بدل «صفر صفوف» و«100 صف».
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-203 [AR-12 · العربي] — عمود «النوع» بيعرض أسماء إنجليزية
- الموضع: src/omni/ui/shell/analysis.py:211
- القياس: مقروء من الكود مش متشغّل: الخانة بتاخد `column.kind` زي ما هي، وقيمها في src/omni/analysis/profile.py معرّفة إنجليزي: numeric/money/text/date/boolean، والترويسة عربية من ar.json:69 «النوع».
- الأثر على محمد: جدول عربي فيه خانة إنجليزي في نصه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-204 [AR-17 · العربي] — التقرير الإنجليزي بيطبع خلايا عربية
- الموضع: src/omni/reporting/html.py:211 و word.py:549 و xlsx.py:146 مع statements.py:152,225,245,38
- القياس: مقروء من الكود مش متشغّل: الخلايا النصية بتتطبع بـ`str(cell)` في اللغتين، وصف الإجمالي نصه «الإجمالي»، وكشف الحساب فيه «رصيد افتتاحي» و«الرصيد الختامي»، والوحدة «جنيه».
- الأثر على محمد: النهارده التصدير عربي بس، فمش ظاهر؛ أول نسخة إنجليزية أو white-label تقريره هيطلع مخلوط.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-205 [AR-18 · العربي] — دليل المستخدم بيوصف تبويبات وقائمة جانبية مش موجودة
- الموضع: docs/user/guide-ar.md:77-78 مقابل src/omni/ui/shell/controller.py:380-386 و src/omni/ui/shell/b_shell.py:53-62
- القياس: بحث في الشجرة: الدليل بيقول التبويب الخامس «الإعدادات» والموجود «المراجعة»، والقائمة الجانبية في الدليل فيها «الاتصال» و«التراخيص» والموجود «اللوحات» و«الفحص والضمان» و«الخبراء المعتمدون».
- الأثر على محمد: هو مش مبرمج وهيمشي على الدليل ويدوّر على حاجات مش موجودة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-206 [AR-19 · العربي] — الدليل بيوعد بتفصيل تقني والبرنامج بيرميه
- الموضع: docs/user/guide-ar.md:222 مقابل src/omni/ui/shell/controller.py:1548 و src/omni/ui/shell/failures.py:27-32
- القياس: مقروء من الكود مش متشغّل: الدليل بيقول الرسالة بتيجي «بتفصيل تقني بين قوسين»، والنداء بيمرر `explain(message)` بس، والدالة بترجّع جملة عربية واحدة وتتجاهل النص الأصلي.
- الأثر على محمد: العميل عنده مشكلة ومالوش حاجة يبعتها للدعم.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-207 [AR-20 · العربي] — مفاتيح مكررة في الكتالوج، والنسختين بيتناقضوا
- الموضع: src/omni/branding/strings/ar.json:312,685 و 313,709 و 314,710 و 315,711 (نفس الأرقام في en.json)
- القياس: سكربت على الملفين: 713 مدخل، 709 مفتاح فريد، 4 مكرر في كل ملف. والنسخة الأولى من `warn.unknown_currency` بتقول «العملة اترمت» والأخيرة بتقول «الرقم اتقري من غيرها».
- الأثر على محمد: نص ميت في الملف، وواحد من النصين كذب على المستخدم لو انتبه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-208 [AR-21 · العربي] — نصوص عربية مكتوبة جوه الكود بره الكتالوج
- الموضع: src/omni/ui/window.py:353,356,396,425,547,677؛ src/omni/ui/designer.py:509,553,555؛ src/omni/ui/grid.py:593,594؛ وجدول الاختصارات في src/omni/ui/window.py:568-590
- القياس: بحث في الشجرة على نصوص عربية حرفية في نداءات الواجهة (setText/setToolTip/setPlaceholderText/QDockWidget/setAccessibleName): 15 نداء، منها 4 في src/omni/ui/views/dashboards.py لشاشة مش موصولة بتبويبات البرنامج.
- الأثر على محمد: هتفضل عربي في أي بناء إنجليزي، ولهجتها مختلفة عن الكتالوج.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-209 [AR-22 · العربي] — نفس المعنى بصيغتين على نفس الشاشة
- الموضع: src/omni/branding/strings/ar.json:218 مقابل 221؛ 48,120,142 مقابل 144؛ 632,636؛ 21,30,276,292,665؛ 88 مقابل 90؛ 142
- القياس: بحث وعدّ في الشجرة: «مفيش» 133 مقابل «مافيش» 4؛ «التاني» 16 مقابل «الثاني» 5؛ «التلات» 19 مقابل «التلاتة» 14. والمثنى بأربع صور: «صفّان» (21، 292)، «صفين» (30، 276)، «صفّين» (665)، و«عمودين» (26). و«التلات مصادر متحددين» صفتها المفروض «متحددة».
- الأثر على محمد: العميل بيشوف «المصدر التاني» جمب «المصدر الثاني» في نفس الجدول.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-210 [AR-23 · العربي] — أرقام عربية-هندية في موضع واحد من الواجهة
- الموضع: src/omni/ui/shell/cross_source_screen.py:1717
- القياس: مقروء من الكود مش متشغّل: `count_of(int(count or 0), "shell.cross_source.rows")` من غير `latin=True`، وباقي النداءات في نفس الملف كلها `latin=True`.
- الأثر على محمد: سطر تحذير واحد بيطلع «٣ صفوف» وسط واجهة كلها أرقام لاتينية.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-211 [AR-24 · العربي] — «جنيه» محبوس في تقارير الميزان وكشف الحساب
- الموضع: src/omni/reporting/statements.py:38
- القياس: مقروء من الكود مش متشغّل: `CURRENCY = "جنيه"` ثابت، والوحدة بتتمرر لكل خانة فلوس في التقريرين، ومفيش أي وسيلة تغييرها.
- الأثر على محمد: لمحمد صح النهارده؛ لو المنصة اتباعت لمحاسب بره مصر، تقريره هيقول جنيه على أرقام مش جنيه.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-212 [AR-27 · العربي] — «الورقات» بدل «الأوراق»
- الموضع: src/omni/imports/service.py:1522
- القياس: مقروء من الكود مش متشغّل: `f"الورقة «{wanted}» مش موجودة في الملف. الورقات اللي فيه: "`
- الأثر على محمد: رسالة خطأ بتظهر لما يطلب ورقة مش موجودة في ملف إكسل.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-213 [OMNI-XLS-SAFETY · العين الغريبة] [مانع] — تقرير سلامة .xls بيكدب: صفر أوراق وصفوف وأعمدة
- الموضع: `src/omni/ingest/reports.py:155-158` و`:184-187` و`:200-203` و`:216-248`.
- القياس: `omni ingest tests/fuzz/fixtures/seed.xls` بيطبع «محتوى مخفي: أوراق 0، صفوف 0، أعمدة 0 · ماكرو: لا · روابط خارجية: 0» والملف اتقرأ **11 صف**. الحقول مش مربوطة بالقراءة الفعلية.
- الأثر على محمد: تقرير السلامة بيقول «مفيش محتوى مخفي» على ملف فيه محتوى مخفي — كدبة في تقرير بيثق فيه.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026) — `hidden_content_known()` في `ingest/reports.py`، و`omni ingest` بقى يقول «محتوى مخفي: مش معروف — الصيغة القديمة (.xls) مش بتتفحص» بدل «أوراق 0، صفوف 0، أعمدة 0». تست على `tests/fuzz/fixtures/seed.xls`.
## DF-214 [OMNI-PROFILE-FLOAT · العين الغريبة] [مانع] — `omni analyze profile` بيحسب الفلوس float
- الموضع: `src/omni/cli/main.py:745` و`src/omni/analysis/profile.py:133-145`.
- القياس: عمود فيه 0.1 و0.2 → `"dtype": "Float64"` و`"total": "0.30000000000000004"`.
- الأثر على محمد: إجمالي في ملف تعريفي بيتطبع برقم مش موجود.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026) — `analysis/profile.py` بيحسب total/mean/median بـ`Decimal`؛ 0.1+0.2 = «0.3». الـ`dtype` فاضل زي ما الملف حمله (Float64) لأنه وصف الملف مش حسابنا.
## DF-215 [OMNI-SAFETY-UI · العين الغريبة] — تقرير السلامة مش واصل للواجهة
- الموضع: `src/omni/imports/service.py` (مش بيقرا `report.hidden`/`macros`/`external_links`)، و`grep -rn "macros\|hidden_sheets" src/omni/ui` فاضي.
- القياس: صفر ذكر للحقول في الواجهة.
- الأثر: العميل بيدفع عشان يعرف ملفه فيه إيه، والتقرير بيقف عند الـCLI.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-216 [OMNI-DESKTOP-EMPTY · العين الغريبة] — التشغيل الافتراضي بيسيب التحليل والفحص فاضيين
- الموضع: `src/omni/desktop.py:298` مقابل `:318`.
- القياس: `build_window([])` → 36 صف في الشبكة، و`shell.analysis.summary()` = `''`، و`shell.assurance.summary()` = `''`.
- الأثر: أول شاشة بيشوفها محمد بعد التثبيت بلا كلمة.
- الحالة: مفتوح — مسجّل 2026-12-12 (قريب من DF-156)

## DF-217 [OMNI-README-DOOR · العين الغريبة] — README بيفتح بـ`omni --version` وهو مش موجود
- الموضع: `README.md:35` (وكمان `:9-11` و`:29`).
- القياس: `omni --version` → `No such option: --version` (exit 2). الصح `omni version`، واتأكدت منه: بيطبع `omni 0.1.7 (engine 0.1.0)`.
- الأثر: أول أمر في الوثيقة بيفشل.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-218 [OMNI-START-HERE-STALE · العين الغريبة] — START-HERE بيقول NF-01 مفتوح وهو مقفول
- الموضع: `docs/START-HERE.md:154-171`.
- القياس: `project init` + `commit-csv` + `report build` نجحوا و`"repaired_versions": []`.
- الأثر: الوثيقة بتقول للمستخدم إن حاجة مكسورة وهي شغالة.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-219 [OMNI-REGISTER-P4-08 · العين الغريبة] — P4-08 «خلص» ودليله تقرير السلامة اللي بيكدب على .xls
- الموضع: صف P4-08 في `docs/register/OMNI-PROMPTS-REGISTER-370-items.md` مقابل DF-213.
- القياس: نفس قياس DF-213.
- الأثر: السجل بيشهد لبند بدليله اللي بيسقط.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-220 [AR-28 · العربي] — العدّاد صفر بيطلع مفرد، والمثنى «قاعدتان وقفت»
- الموضع: `src/omni/branding/counts.py:30-39` + `ar.json` مفتاح `shell.assurance.summary_capped.rules`.
- القياس: «3 نتائج · 0 خطأ · 0 تحذير» (الأفصح «بلا أخطاء»)، و«قاعدتان وقفت» (الأفصح «وقفتا»).
- الأثر: جملة عربية مكسورة على الشاشة عند الصفر والمثنى.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-221 [MONEY-11 · الحسابات] — `money_sum` بيرمي `InvalidOperation` على عمود فيه فراغ
- الموضع: `src/omni/analysis/relational.py:198`.
- القياس: `money_sum(pd.DataFrame({'مبلغ':[0.10,0.20,None]}), column='مبلغ')` → `decimal.InvalidOperation`.
- الأثر: صفر دلوقتي (مفيش مستدعي في `src`)، بس أول ما يتوصل بيمسك عمود فيه خلية فاضية.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-222 [TL-12 · الاختبارات] — إصلاح TL-9 من غير تست بيحرسه
- الموضع: تست السقف لسه على 0.0035 = ٤ خانات (السقف القديم)، والسقف بقى 12.
- القياس: القيمة 0.0000001 مش مغطاة بتست في مكان السقف.
- الحالة: مفتوح — مسجّل 2026-12-12

## DF-223 [BLD-9 · البناء] — `cellXfs` معلن ١٧ وفيه ١٨ في الكاتب المباشر
- الموضع: `src/omni/storage/xlsx_direct.py:184` — `count="{MAX_EXACT_PLACES + 5}"` والصواب `+6`.
- القياس: فك `styles.xml` من ملف مولَّد → `declared=17 children=18`، وخانة datetime بتشاور على `s="17"` برّه العدّاد. على `8f0d0d6` كان 10/10 سليم.
- الأثر: ملف إكسل مخالف للسكيما؛ إكسل بيسامح، وبرامج تانية لأ.
- الحالة: مفتوح — مسجّل 2026-12-12

- **الحالة: اتصلح** (12 ديسمبر 2026) — `cellXfs count = MAX_EXACT_PLACES + 6`.

## DF-224 [PERF-11 · الأداء] — تصدير الإكسل بينفّذ الاستعلام مرتين
- الموضع: `src/omni/storage/xlsx_stream.py:205` + `:243-266` (تمريرة لحساب خانات العمود ثم تمريرة للكتابة)، ونفس الشكل في `xlsx_direct.py:365` + `:197-216`.
- القياس (200 ألف صف × 13 عمود): 11.58ث → **14.50ث** (×1.25)، وتمريرة القياس لوحدها **2.83ث**. على 10 مليون صف ≈ +140ث.
- التحليل: التكلفة في لفّة Python على كل خلية (2.6 مليون خلية)، مش في تنفيذ الاستعلام نفسه؛ واستعلام تجميع واحد (`max(length(...))`) بيدّي خانات مختلفة عن `_shown_places` (6 لـ`5.333333` بدل 2)، يعني بيغيّر شكل الأرقام في كل تصدير.
- الحل المقترح: مادة وسيطة (temp table) تُقرأ مرة، وخانات العمود تتحدد منها بنفس `_shown_places`، والكتابة من نفس المادة.
- الحالة: مفتوح — مسجّل 2026-12-12

## جولة عدسات ٢٠٢٦-١٢-١٢ على 5f3e06f — البنود اللي اتصلحت واللي اتسجّلت

## DF-225 [ARCH-12 · معمارية] — `extract/signatures.py` موديول موجود ومش موصول (orphan +1)
- الموضع: `src/omni/extract/signatures.py` · المستدعي الوحيد كان `tests/test_extract_signatures.py`؛ `grep -rn "extract.signatures" src` = صفر، والـorphans 82 → 83.
- القياس/الإصلاح: اتصلح — باتش الوايرنج `omni-p1-31-signature-wiring` طبق على 5f3e06f: `engine.py:43 from omni.extract.signatures import find_marks` و`models.py`/`__init__.py` بيعرّفوا العلامة. `19 passed`.
- الحالة: fixed 840e400 — مسجّل 2026-12-12

## DF-226 [AR-29 · عربي] — «5 قراءة على 3 قناة» في ملاحظات ملف القياس
- الموضع: `src/omni/imports/service.py` `_measurement_notes`.
- القياس/الإصلاح: اتصلح — `count_of` على `imports.measurement.readings/channels`: «5 قراءات على 3 قنوات»، «قراءة واحدة على قناة واحدة»، «قراءتان على قناتين». `9 passed`.
- الحالة: fixed bdf3b15 — مسجّل 2026-12-12

## DF-227 [AR-30 · عربي] — «فاصل القراءات: 5 ثانية»
- الموضع: `src/omni/imports/service.py` `_interval_text`.
- القياس/الإصلاح: اتصلح — «5 ثوانٍ»، «ثانيتان»، «ثانية واحدة»، و0.5 ثانية زي ما هي.
- الحالة: fixed bdf3b15 — مسجّل 2026-12-12

## DF-228 [AR-31 · عربي] — «3 خلية قراءة فاضية اتجاهلت»
- الموضع: `src/omni/readers/measurement.py` `_notes`.
- القياس/الإصلاح: اتصلح — «3 خلايا قراءة فاضية اتجاهلت»، و11 «11 خلية».
- الحالة: fixed bdf3b15 — مسجّل 2026-12-12

## DF-229 [AR-32 · عربي] — «محتوى مخفي: أوراق 1، صفوف 1، أعمدة 1» — ومعاه `TypeError` كامن
- الموضع: `src/omni/cli/main.py` أمر `ingest`.
- القياس/الإصلاح: اتصلح — «ورقة واحدة، صف واحد، عمود واحد» و«ورقتان». وفي الطريق ظهر إن `hidden["hidden_columns"]` **عدد** مش ليستة، فأي `len()` عليه بيوقع الأمر؛ التست مسك ده.
- الحالة: fixed bdf3b15 — مسجّل 2026-12-12

## DF-230 [AR-33 · عربي] — الـPDF العربي مش قابل للبحث ولا النسخ، والحد مش مكتوب لمحمد
- الموضع: `src/omni/reporting/pdf_arabic.py` (docstring) · `src/omni/reporting/pdf.py` · `docs/user/guide-ar.md`
- القياس/الإصلاح: اتصلح جزئيًا — سطر في الدليل يقول إن الـPDF للعرض والطباعة والنص العربي جواه مش قابل للبحث، وتصحيح كومنت `pdf.py`. **والمكتشف الأهم:** مفيش تصدير PDF في الشاشة أصلًا (`report_filters` = docx/HTML)، ومفيش `to_pdf` في `src/omni/ui` ولا CLI — القرار لمحمد.
- الحالة: partly · open for محمد — مسجّل 2026-12-12

## DF-231 [TL-13 / MONEY-12 · الحسابات] — الين بخانتين في الورد/HTML، وتقرير الإكسل بيتجاهل العملة، والجدول على الشاشة محبوس على ٢
- الموضع: `reporting/numbers.py` `money_column_places` · `reporting/xlsx.py` `_number_format` · `ui/components/data_table.py` `Column`
- القياس/الإصلاح: اتصلح — خانات العمود = خانات العملة (JPY ٠، KWD ٣، EGP ٢) مع أوسع قيمة كأرضية؛ `xlsx` بيولّد `#,##0.000;(#,##0.000)` للدينار و`#,##0;(#,##0)` للين؛ `Column.decimals` بقت `int | None` و`Column.unit` جديد. تستات: `test_a_yen_column_in_a_report_table_shows_no_decimals`, `test_a_kwd_amount_in_the_excel_report_keeps_three_places`, `test_a_kwd_cell_on_the_screen_table_shows_three_places`.
- الحالة: fixed 1d9acfc — مسجّل 2026-12-12

## DF-232 [PDF-11 · تقارير] — `pdf_arabic._format_cell` بيطبع اسم الخانة جوه القيمة والرقم خام: «a1 1000.5 جنيه»
- الموضع: `src/omni/reporting/pdf_arabic.py` `_format_cell` (بينادى من `_report_table`).
- القياس/الإصلاح: اتصلح — `report_number` بس: «1,000.50» · «(250.25)» · «1,234.567»، ومفيش label في القيمة.
- الحالة: fixed 1d9acfc — مسجّل 2026-12-12

## DF-233 [PERF-12 · الأداء] — قارئ ملفات القياس بيقرا الملف كله في الرام ومفيش سقف
- الموضع: `src/omni/readers/measurement.py` `_table`
- القياس/الإصلاح: اتصلح — الملف مش بيتقرا كله بايتات مرة واحدة (أول 64KB بس للترميز والفاصل)، **والصفوف لسه بتتجمّع في الرام** لحد سقف صريح — الوصف الصح «سقف على القراءة الكاملة» مش «ستريم». الحدود: `MAX_COLUMNS=64`, `MAX_ROWS=1,000,000`, `MAX_ESTIMATED_BYTES=512MB` بكودي `OMNI-RDR-079`/`080` ورسالة عربية. تست بيمنع `read_bytes` على الملف كله.
- الحالة: fixed ce91eaf — مسجّل 2026-12-12

## DF-234 [PERF-13 · الأداء] — زرار «ملف قياس» لسه متزامن على خيط الواجهة
- الموضع: `src/omni/ui/shell/import_screen.py` ← `controller.py:1048-1051`
- القياس/الإصلاح: القراءة نفسها بقت محدودة (DF-233)، بس الزرار لسه بينفّذها على خيط الواجهة فالشاشة بتجمّد لحد ما تخلص.
- الحالة: open — مسجّل 2026-12-12

## DF-235 [UX-7 · واجهة] — «معاينة» و«ملف قياس» بيرموا استثناء من غير ما يمسكوه
- الموضع: `src/omni/ui/shell/import_screen.py` `request_preview` و`request_measurement_preview`
- القياس/الإصلاح: اتصلح — `OmniError` بالكود والرسالة زي قبل، وأي استثناء تاني بسطر `shell.import.preview_failed` = «المعاينة فشلت: {reason}». تستين جداد (RuntimeError وValueError).
- الحالة: fixed f3cb231 — مسجّل 2026-12-12

## DF-236 [PACK-12 · ضرائب] — الحزمة المسحوبة `accounting-eg-2026.2.0.json` فيها سطرين نصّهم اتحفظ غلط
- الموضع: `config/packs/accounting-eg-2026.2.0.json` `unsourced_items`
- القياس/الإصلاح: مقفول كملاحظة بقرار: النسخة المسحوبة بتفضل ببايتاتها وشهادتها الأصلية (`pack-ledger.json` فيه بصمة sha256 ليها، وتعديل نصها بيكسر 8 تستات)، والنص المتصلّح مكانه الحزمة الحيّة 2026.3.0.
- الحالة: closed as note — مسجّل 2026-12-12

## DF-237 [IMP-1 · الاستيراد والمدخلات] — انحدار: الرقم السالب بين قوسين بفاصلة آلاف — `(1,234)` بقى -1.234 ونوع DECIMAL
- الموضع: `src/omni/storage/columnar.py:281` · `src/omni/imports/service.py` `_decimal_hint`
- القياس/الإصلاح: اتصلح — القوس مش منزلة: `,[0-9]{3}\)?$`، و`_decimal_hint` بيشيل الأقواس وعلامة السالب قبل عدّ المنازل. تست: `(1,234)`/`(900)`/`(1,234,567)` → `[-1234, -900, -1234567]` وBIGINT والمجموع `-1236701`.
- الحالة: fixed 8b2d331 — مسجّل 2026-12-12

## DF-238 [BASE-1 · بناء] — `tests/BASELINE.json` بيسجّل رن وكوميت مش الرأس، فبيسأل «الرن فين في الشجرة»
- الموضع: `tests/BASELINE.json` · `scripts/check_baseline.py`
- القياس/الإصلاح: اتصلح — `source_commit` (اللي الرن جرّبه) + `nodes_from_run` + `head_commit` + `head_run`، و`provenance_errors` بيتحقق إن الكوميتين في الريبو وإن `head_commit` هو الـHEAD أو أبوه على الطريق ليه (الشرط الحرفي مستحيل على الكوميت اللي جواه).
- الحالة: fixed 54c1ba4 — مسجّل 2026-12-12

## DF-239 [LINT-1 · بناء] — `make lint` أحمر: `scripts/make_test_documents.py` بيه 3 أخطاء ruff وملف مش منسّق
- الموضع: `scripts/make_test_documents.py:52,93,109,119`
- القياس/الإصلاح: اتصلح — B007 (`_shift`)، F401 (`io`)، S311 (`# noqa` مع سبب: بيانات اختبار بـseed)، و`ruff format`.
- الحالة: fixed 840e400 — مسجّل 2026-12-12

## DF-240 [PERF-14 · الأداء] — تقدير الذاكرة 96 بايت للقراءة مقابل ~320 مقاسة، وسطر العناوين بياخد صف من الحد
- الموضع: `src/omni/readers/measurement.py` (`BYTES_PER_READING`, حلقة الحدود في `_table`).
- القياس (عدسة ٠٦، رابع جولة): 900 ألف صف / 34 ميجا / 4 أعمدة — تحت كل السقوف — ذروة **946 ميجا** في 6.5 ث، وتقدير الكود لنفس الملف 2.7 مليون قراءة × 96 = 259 ميجا. وفوق السقف الرفض سليم (`OMNI-RDR-079` في 1.4 ث وذروة 379 ميجا). وملف فيه مليون صف بالظبط كان بيترفض لأن سطر العناوين بيتحسب في `MAX_ROWS`، فالحد الفعلي 999,999.
- الإصلاح: `BYTES_PER_READING = 320` (مقاس: 946 ميجا ÷ 2.7 مليون قراءة)، والفحص كل 10,000 صف بدل 50,000، وسطر العناوين مش صف قراءة (`data_rows = len(rows) - 1`). تستان: ملف بـ`MAX_ROWS` صف بالظبط بيعدّي وزيادة صف واحد بيترفض، والتقدير ≥ 320.
- الحالة: اتصلح — 12 ديسمبر 2026

## DF-241 [S8 · الأمان] — خلية نصية بتبدأ بـ`=` بتتكتب صيغة حيّة في تقرير الإكسل
- الموضع: `src/omni/reporting/xlsx.py:152` (`worksheet.cell(..., value=str(cell))`)، والنصوص بتيجي من الملف عبر `table_report.py:194` و`:204` (اسم العمود) و`:280` (`str(item.period)`).
- القياس: `ws.cell(value="=1+1")` → `data_type='f'`، و`"=cmd|'/c calc'!A1"` → `'f'`. يعني عمود في ملف اسمه بيبدأ بـ`=` بيتفتح في إكسل بصيغة حيّة.
- الأثر: مش موصول بالواجهة النهاردة (`to_xlsx` مالوش نداء في `src`، وتصدير الشاشة بيروح لـ`xlsx_stream.write_string`)، فمش مانع تسليم — بس أول ما يتوصل بيبقى حقن صيغ.
- الإصلاح: الخلية النصية بتتكتب `data_type = "s"` صريحة، وتست بيتأكد إن `=1+1` و`=cmd|'/c calc'!A1` بيترجعوا نص بعد الحفظ.
- الحالة: اتصلح — 12 ديسمبر 2026

## DF-242 [R25 · التقارير والتصدير] — رقم سالب في الـPDF بيطلع بمربع فاضي قبل الإشارة
- الموضع: `src/omni/reporting/pdf_arabic.py` (`_format_cell` و`_cell`).
- القياس: الخانة كانت بتتحط قبلها `\u200e` (LRM) عشان `display()` يقلب `-3,250.25` لـ«3,250.25-»، والخط `IBMPlexSansArabic` مالوش شكل للحرف ده، فالصفحة كانت بتطلع «▯-3,250.25» (صورة عدسة ١١ على 3f74e7b).
- الإصلاح: مفيش حرف تحكم خالص. الخانة الرقمية ما بتعديش على `display()` أصلاً (`_cell(rtl=False)`)، و`report_number` بترجّع الأرقام بترتيب LTR صح. تستان: (١) رقم سالب غير مالي في PDF بيطلع `-3,250.25` ومفيش `\u200e` ولا `\x00` في الـrawdict؛ (٢) كل حرف بيرسمه الـPDF موجود في cmap الخط المسجّل (`fontTools`).
- الحالة: اتصلح — 12 ديسمبر 2026
