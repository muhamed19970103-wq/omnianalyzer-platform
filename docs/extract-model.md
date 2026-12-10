# Extraction model

How a PDF becomes values a person can check: what is read, what is measured, and
what the extractor refuses to guess.

## 1. Where extraction sits

`omni.extract` is layer 4, the same level as `ingest`: it reads raw bytes and
produces values, and it never writes to the catalog or to a dataset. Everything
it emits is either read from the document with a location and a confidence, or
explicitly marked as missing.

```
bytes ──▶ hash ──▶ open ──▶ per page ──▶ layout ──▶ tables ──▶ stitch ──▶ furniture
                                │            │                              │
                                │            └── find_tables / word grid   │
                                └── text layer, else OCR in a worker ──────┘
                                                                           │
        classify ──▶ fields ──▶ form overrides ──▶ arithmetic ──▶ review ──▶ hash again
```

## 2. Module map

| module | responsibility |
| --- | --- |
| `pdf.py` | open, hash, word and block views, render, typed PDF errors |
| `layout.py` | group words into lines, column bands, reading order, running headers |
| `tables.py` | detect grids, mark nesting, stitch across pages, build a grid from OCR words |
| `forms.py` | read AcroForm widget values |
| `ocr.py` | Tesseract and PaddleOCR, preprocessing, worker entry points |
| `workers.py` | process isolation, timeouts, process-group kill |
| `documents.py` | field vocabulary, row-first matching, classification, validators, decimal recovery |
| `review.py` | the human-review queue |
| `engine.py` | the pipeline, options, the document report |
| `models.py` | the value types the whole package shares |

## 3. Reading one page

A page with a text layer is read through the block view
(`page.get_text("dict")`). This matters for Arabic: word-level grouping splits
shaped Arabic into fragments and loses the label, while the block view keeps the
line whole. A page without a text layer is rendered and recognised in a separate
process, and the words it returns are grouped into lines.

OCR words keep the confidence their engine reported. Nothing is invented for a
word the engine did not return, and a page the recogniser cannot finish is
reported as an issue (`OMNI-EXT-046`) and left for review instead of stopping the
document.

## 4. Tables

`find_tables` gives the grid when the page has one; the ruling is counted to say
whether the grid was ruled or inferred. A table whose box sits inside another
table's box is recorded as nested rather than dropped. Two tables on consecutive
pages with the same header and the same column count are stitched into one, and
the merged grid keeps every page number it came from.

For a page that only exists as pixels there are no rules, so the grid is inferred
from word positions: columns are the vertical bands where words start, rows are
the line baselines. That grid is marked as inferred and its confidence is capped.

## 5. Fields

Each document kind has a field vocabulary in Arabic and English. Matching runs in
three passes and the best score wins across the whole field:

1. **Rows first.** Lines are grouped into rows by their `y`, and a label is
   matched against the other cells of its own row. Pairing a label to the nearest
   line by distance alone binds a caption to the wrong line: `subtotal` must not
   be able to satisfy `total`.
2. **Squashed text.** OCR glues a caption to its value (`التاريخ2026/01/02`), so a
   space-insensitive pass is tried too, guarded so a match inside a longer word
   does not count.
3. **Word order.** A shaped Arabic line can come back with its words reversed, so
   the reversed reading is tried as well.

A filled form field is stored data, not a guess: it outranks anything read from
the text layer for the same field, at confidence 0.99.

## 6. Arithmetic and the review queue

Invoices check that the line items sum to the subtotal and that
`subtotal + tax = total`. Statements check that the opening balance plus the
transactions reaches the closing balance. A receipt checks that its items sum to
its total.

Money read from a scan can lose its decimal separator. `recover_decimals` shifts
an amount by two places and accepts the shift **only** when the equation closes
exactly; the value's confidence is capped at 0.5 and the note says where it came
from. When no shift closes the equation, nothing is changed: the report carries an
`arithmetic_implied_values` hint (what the unread amount would have to be) for the
person reviewing, and the field keeps its own unread value.

Anything under the confidence threshold, anything that failed its arithmetic, and
any value that is missing go to the review queue with the reason written out.
OCR-derived numeric fields also require review even when confidence is high
(`ocr_number_unverified`). A page-level `OMNI-EXT-104` warning covers numeric
content that OCR could omit entirely, including digits outside expected fields.
Arithmetic agreement is not verification against the source.

## 7. Determinism

The source hash is taken before the read and again after it; if it moved, the
document fails with `OMNI-EXT-103` instead of reporting values that may belong to
a different file. Money is `Decimal` all the way through, with no float in the
path, and the report serialises to plain JSON in a stable key order.

## 8. Error taxonomy

| code | meaning |
| --- | --- |
| `OMNI-EXT-010` .. `014` | the file is missing, unreadable, encrypted, or not a PDF |
| `OMNI-EXT-021` | table detection failed on this page |
| `OMNI-EXT-030` .. `037` | the OCR engine is absent, lacks language data, timed out, or failed |
| `OMNI-EXT-040` .. `045` | worker isolation: start, crash, timeout, no message |
| `OMNI-EXT-046` | one page could not be read; it is flagged for review |
| `OMNI-EXT-101` .. `103` | scanned page, OCR skipped, source hash moved |
| `OMNI-EXT-104` | OCR may have misread or omitted numbers; compare with the original page |

## 9. What this box measured, and what it could not

The build box has one core, 1993 MB of memory and no swap, and that decides what
is usable:

- **Tesseract 4.1.1** is installed with `ara` and `eng`. It reads Arabic labels
  with the words in reversed order and garbles Arabic-Indic amounts, so its Arabic
  numbers are poor by nature. On a badly degraded scan it did not finish a page in
  90 seconds.
- **PaddleOCR** reads Arabic labels in the right order. Its server detector was
  killed for memory at 300 dpi; the mobile detector plus the Arabic recogniser
  fits at 150 dpi (1175 MB peak) and at 200 dpi (1826 MB peak) but is killed at
  300 dpi. It is an optional path, chosen with `ocr_engine="paddle"`, and it falls
  back to 150 dpi when a page exhausts memory.
- Numbers for both engines, per field, are in `docs/phase4-measurements.md` and in
  the phase 4 report. Nothing in this document is an estimate.

**Not tested:** the PaddleOCR path on a page larger than A4 at 200 dpi, a
multi-page scanned statement end to end, and any UI.
