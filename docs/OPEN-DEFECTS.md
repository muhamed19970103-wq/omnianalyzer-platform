# Open defects

Defects the product ships with today. Each entry names where it lives, what it
does, and what "fixed" means. A defect leaves this file when the fix lands, and
its test arrives with the fix: red before, green after.

This is not the fuzz registries. `OPEN_DEFECTS` in
`tests/fuzz/test_fuzz_hypothesis.py` and `KNOWN_DEFECTS` in
`tests/fuzz/test_fuzz_parsers.py` are keyed by reader and cover hostile-input
readers only.

---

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

**What it does:** on page 4 of `docs/sources/eg-income-tax-law-151-2026-ar.pdf`
the words come back mostly intact and the numbers do not.

| engine | dpi | words read | numbers read |
| --- | --- | --- | --- |
| tesseract `ara+eng` | 300 | 133 / 168 (0.792) | 2 / 12 (0.167) |
| tesseract `ara_best` | 300 | same | 2 / 12 (0.167) |
| PaddleOCR | 150 | — | 3 / 12 (0.25) |
| PaddleOCR | 200 | — | 2 / 12 (0.167) |
| PaddleOCR | 300 | killed, out of memory on a 2 GB box | — |

Three engines and three resolutions land on the same wall, so this is not a
model setting that is one flag away.

**The test:** `tests/test_extract_pipeline.py::test_arabic_page_numbers_read_back`
carries `xfail(strict=True)` with these numbers in its reason and names this
entry. The measurement stays visible and a regression still turns the run red.

**What "fixed" means:** the numbers on that page read back at a rate a person
would accept, the `xfail` marker is removed, and this entry goes with it.

**Recorded:** 2026-12-10.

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
