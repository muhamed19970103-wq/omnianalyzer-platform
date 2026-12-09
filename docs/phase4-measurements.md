# Phase 4 measurements (working notes, every number from a command that ran)

Box: 1 vCPU, 1993 MB RAM, no swap. Python 3.12.16. Tesseract 4.1.1 (ara from
tessdata_fast/best), PaddleOCR with `paddlepaddle 3.3.1`.

## Digital PDFs (ocr=False), measured 5:17 AM EET

| doc | fields read | arithmetic |
| --- | --- | --- |
| invoice_ar | invoice_number 20260042, date 2026-01-02, vendor نور للتوريدات, customer مؤسسه النيل, subtotal 360.00, tax 50.40, total 410.40 | 3/3 pass |
| invoice_en | all 7 | 3/3 pass |
| receipt_ar | merchant بقاله الامانه, date 2026-02-11, total 245.50 | items_sum_to_total pass |
| statement_en | account 100200300400, opening 5000.00, closing 8029.50 (table stitched over 2 pages) | 2/2 pass; `date` field is None |
| form_en | AcroForm values at 0.99 | - |

Row-based totals matching (`_tails` with squashed, space-insensitive label pass,
guarded so `subtotal` cannot satisfy `total`) fixed the Arabic digital totals.

## OCR engines

Tesseract 4.1.1 + ara: labels come back in reversed word order and Arabic-Indic
amounts garble (`'0.2١'`, `':6.٠ء'`).

PaddleOCR:
- server det (`PP-OCRv5_server_det`), 300 dpi, mkldnn off: **OOM-killed** (exit
  137, dmesg anon-rss 1 875 352 kB).
- mobile det (`PP-OCRv5_mobile_det`) + `arabic_PP-OCRv5_mobile_rec`, 150 dpi:
  works, init 6.9 s, 3.9-4.7 s/page, peak RSS 1175 MB.
- same at **200 dpi**: works, 5.9 s/page, peak RSS 1826.9 MB (fits, barely).
- same at **300 dpi**: **OOM-killed** (exit 137).
- default recogniser (`PP-OCRv6_medium_rec`) returns empty Arabic labels; the
  arabic recogniser is required.

### invoice_ar_scan_clean, paddle, 150 dpi
24 words, mean conf 0.937. Labels in correct logical order. Totals block read as
`'المجموع الفرعي؛٣٦٠'`, `'ضريبة القيمة المضافقة٤'`, `'الإجمالي ٤٤٠'`.
Fields: number 20260102 (wrong), date ok, vendor ok, customer ok, subtotal 360.00
ok, tax 4.00 (wrong), total 440.00 (wrong) -> 4/7.

### invoice_ar_scan_clean, paddle, 200 dpi
`'المجموع الفرعي؛٣٦٠'`, `'ضريبة القيمة المضافة٠٤'`, `'الإجمالي ٤١٠٤٠'`.
Digits are now right; the decimal separators are lost.

### invoice_ar_scan_clean, tesseract 300 dpi
number ok, vendor ok, customer ok, subtotal 0.21, tax 0.21, total 6.00 -> 3/7.

### invoice_en_scan_degraded / _bad
paddle reads all 7 fields correctly on both. tesseract reads the numbers but
mangles vendor/customer.

## Open items
- Decimal-separator recovery for Arabic-Indic money read from a scan, gated by
  the arithmetic check, with confidence lowered and a review note.
- Precision/recall harness per field over the labelled corpus.
- 1000-page benchmark, SIGKILL isolation test, PDF fuzzing.
- Docs, build_deliverables phase 4, zip + filelist + Drive, delivery message.

## Precision / recall on the labelled corpus (digital, 5 documents)

`python scripts/benchmark_fields.py --engines digital` — every field, precision
1.00 and recall 1.00: account, closing_balance, customer, date,
invoice_number, merchant, opening_balance, subtotal, tax, total, vendor.
Labels are hand-written in the script from the generator's constants; the
corpus is generated, not customer data.

## A measured performance defect

`invoice_en_scan_bad` (120 dpi source, rotation 5°, noise 35, blur 5, jpeg 45)
rendered at 300 dpi: Tesseract alone did not finish in 90 s (`ocr_pdf_page`
direct call, timed). The same page through PaddleOCR at 200 dpi finishes in
about 5 s and reads all 7 fields correctly. So on a badly degraded scan
Tesseract is not merely worse, it is unusably slow; the pipeline needs a
per-page OCR budget that fails into the review queue instead of stalling.

## Decimal separator recovery

`recover_decimals` shifts money amounts by two places and accepts the shift only
when `subtotal + tax = total` closes exactly; it caps confidence at 0.5 and
notes the recovery. On the Arabic clean scan it did **not** fire, because the
scan lost the digits `٥٠` of the tax, not only the separator (read `٤` = 4.00
against a true 50.40). In that case `validate_invoice` now adds an
`arithmetic_implied_values` check (implied_tax = total - subtotal) as a hint for
the human review queue; it never becomes a field value.

## Per-page OCR budget (fixed, measured)

A page the recogniser cannot finish now fails alone: `extract_document` catches
the page error, adds an `OMNI-EXT-046` issue (severity error, with the inner
code and reason) and keeps the rest of the document. Measured:
`invoice_en_scan_bad` with `timeout_seconds=30` returned in 31.6 s with issues
`OMNI-EXT-101` (scanned page) and `OMNI-EXT-046` (`inner_code OMNI-EXT-043`,
"the worker did not finish in time"), instead of stalling past 95 s.
`pytest tests -q` -> 296 passed after the change.

## Precision / recall, scanned documents, Tesseract (4 scans, per-page budget 60 s)

| field | tp | fp | fn | precision | recall |
| --- | --- | --- | --- | --- | --- |
| customer | 1 | 1 | 2 | 0.50 | 0.33 |
| date | 2 | 0 | 2 | 1.00 | 0.50 |
| invoice_number | 2 | 0 | 1 | 1.00 | 0.67 |
| merchant | 0 | 0 | 1 | 0.00 | 0.00 |
| subtotal | 1 | 1 | 2 | 0.50 | 0.33 |
| tax | 1 | 1 | 2 | 0.50 | 0.33 |
| total | 2 | 1 | 2 | 0.67 | 0.50 |
| vendor | 2 | 0 | 1 | 1.00 | 0.67 |

Per document: invoice_ar_scan_clean 4.41s, invoice_en_scan_degraded 4.51s, invoice_en_scan_bad 60.51s, receipt_ar_scan 5.14s

`invoice_en_scan_bad` spent the whole 60 s budget and produced no fields, which is
scored honestly as a miss on every field it should have read.

## Still open at the end of this run
- Paddle precision/recall over the four scans: the run did not finish inside the
  run budget (each page costs about 20 s at 200 dpi), so there is no table yet.
  The single-document measurements recorded above stand on their own runs.
- 1000-page benchmark, SIGKILL worker-isolation test, PDF fuzzing, unit tests for
  normalize/layout/tables/workers/review, docs/extract-model.md,
  docs/00-phase4-report.md, build_deliverables phase 4, zip + filelist + Drive,
  delivery message.

## Orphaned workers: a real isolation defect, found and fixed

After the killed benchmark runs, `ps` showed two `tesseract` processes still
running (201 MB each, 5-7 minutes old) and one python worker (406 MB): killing
the worker did not kill the recogniser it had started. `run_isolated` now puts
the worker in its own process group (`os.setpgid`) and kills the group
(`os.killpg`) on timeout. Re-measured: `invoice_en_scan_bad` with
`timeout_seconds=20` returned in 21.4 s with `OMNI-EXT-046` and no running
tesseract was left behind; free memory went from 689 MB to 1232 MB once the
orphans were killed. This also explains the PaddleOCR failures seen just before
the fix: with 1.2 GB needed and 689 MB free, every Paddle page died in the
worker.

## Precision / recall, scanned documents, PaddleOCR (4 scans, 200 dpi, budget 40 s)

| field | tp | fp | fn | precision | recall |
| --- | --- | --- | --- | --- | --- |
| customer | 3 | 0 | 0 | 1.00 | 1.00 |
| vendor | 3 | 0 | 0 | 1.00 | 1.00 |
| subtotal | 3 | 0 | 0 | 1.00 | 1.00 |
| merchant | 1 | 0 | 0 | 1.00 | 1.00 |
| date | 3 | 0 | 1 | 1.00 | 0.75 |
| invoice_number | 2 | 1 | 1 | 0.67 | 0.67 |
| tax | 2 | 1 | 1 | 0.67 | 0.67 |
| total | 2 | 1 | 2 | 0.67 | 0.50 |

Per document: invoice_en_scan_bad 7.5 s (all 7 fields correct), receipt_ar_scan
6.8 s, invoice_ar_scan_clean and invoice_en_scan_degraded 6-9 s. The misses are
the Arabic-Indic totals block on the Arabic scans (`invoice_number` 20260102 for
20260042, tax 4.00 for 50.40, total 440.00 / 41040.00 for 410.40) and the Arabic
receipt's date and total, which did not come out at all.

## Unit tests added (321 pass)

`tests/test_extract_units.py` covers: amount parsing (Arabic-Indic digits, both
separator conventions, parentheses as negative), reversed Arabic amounts, dates
with `/`, `-` and `.` separators (the dotted form needed a real fix in
`parse_date_iso`), Arabic letter folding and similarity, decimal recovery
(recovers only when the equation closes, leaves a wrong digit alone), the review
queue (low confidence queued, confident validated value not queued), worker
isolation (echo round trip, SIGKILL reported as a failed outcome, timeout kills
the worker) and line grouping. `pytest tests -q` -> 321 passed.

## 1000-page performance (partly measured)

`/tmp/omni-1000pages.pdf` was generated by this run: 1000 pages, 3 438 693 bytes,
built in 5.3 s. Extraction with `ocr=False, tables=True`:
- full 1000 pages did **not** finish inside a 100 s command budget, so there is
  no 1000-page number yet;
- 200 pages: 37.0 s = 185 ms/page, peak RSS 386.3 MB, all 7 fields read from the
  first page. Memory is flat in the page count, which is the point of streaming
  pages instead of holding them.
At 185 ms/page the 1000-page run needs about 185 s, so it must be run as its own
step next time (the PDF is on disk and does not need rebuilding).

## Gates still red at the end of this run

- `ruff check src tests scripts`: 115 findings (19 auto-fixable).
- `mypy src/omni/extract`: 29 errors in 7 files, including `engine.py` lines
  around 246-262 where a `pymupdf.Page` and a `PageLayout` shared the name `page`.
  Checked by reading the code: it was variable reuse confusing the type checker,
  not a mix-up in behaviour, and the loop variable is now `layout`.
- Coverage and the schema gate have not been re-run since Phase 3.

## 1000-page performance, measured (as two 500-page halves)

A single command may run at most 120 s here, so the 1000-page document was cut
into two 500-page halves and each half timed on its own:

| run | pages | seconds | ms/page | peak RSS |
| --- | --- | --- | --- | --- |
| half A (pages 1-500) | 500 | 71.6 | 143 | 402.3 MB |
| half B (pages 501-1000) | 500 | 70.9 | 142 | 414.7 MB |
| total | 1000 | 142.5 | 142.5 | 414.7 MB |

Fields were read correctly from the first page of each half (invoice_number
20000000 and 20000500), and memory stayed flat at about 400 MB, so the page
stream is bounded rather than growing with the page count.

## Arabic totals block: re-reading it at 500 dpi does not fix it

The totals block of `invoice_ar_scan_clean` was cropped and re-read at 500 dpi
(1946x556 px) by both engines:
- PaddleOCR: `'الإجمالي ٤١٠٤٠'`, `'الرعي؛٣٦٠٠'`, `'ضريبة القيمة المضافقة'` with
  no digits at all, peak RSS 936 MB.
- Tesseract: `'٠٠1٠٠٠١'`, `'.٠ه'`, `'٠٠.6٠'` - unusable.
So the digits survive at 500 dpi but the decimal separator still does not, and
the tax amount's leading digits are lost in the scan itself. `recover_decimals`
correctly refuses to fire (no shift closes the equation), and the report carries
the arithmetic hint instead of a guessed value.
