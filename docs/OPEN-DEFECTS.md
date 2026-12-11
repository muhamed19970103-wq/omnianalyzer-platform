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
`src/omni/imports/service.py:914` for an image the OCR stack refuses.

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
