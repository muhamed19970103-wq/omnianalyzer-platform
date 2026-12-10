# The OCR engine that travels with the program

The user installs one program. Asking them to also install Tesseract, and then to
find the Arabic language file, is not a plan: OCR would be the feature that works
only for people who know what a PATH is.

So the build carries its own copy:

- The folder lives at the **repository root**, next to `src/` and `packaging/`
  (`<repo>/vendor/tesseract/`), not inside `packaging/`. The spec resolves it as
  `ROOT / VENDOR_FOLDER`, and `ROOT = Path(SPECPATH).parent` (spec line 18) is the
  folder the spec itself sits in, so `vendor/tesseract` means
  `packaging/../vendor/tesseract`. Putting the folder in `packaging/vendor/`
  makes the build stop with `vendor/tesseract is missing`.
- `packaging/omnianalyzer.spec` copies that root-level folder into the bundle as
  `_internal/tesseract/` when it exists.
- `src/omni/desktop.py` (`prepare_bundled_ocr`) puts that folder at the front of
  `PATH` and points `OMNI_TESSDATA` at its `tessdata/`, which is where
  `omni.extract.ocr` looks. Nothing else in the reader changes.
- A build without the folder still opens. OCR is the one feature that reports it
  is unavailable, and it says so when it is asked for, not at startup.

## Filling vendor/tesseract on the build machine

The official Windows build is the UB Mannheim installer (64-bit). Run it silently
into the vendor folder; `/D=` must be last and unquoted:

    tesseract-ocr-w64-setup-5.5.3.20260724.exe /S /D=C:\omni\vendor\tesseract

The result should hold `tesseract.exe`, its DLLs beside it, and `tessdata/`. Then
make sure the two languages the program asks for are present:

    vendor\tesseract\tessdata\ara.traineddata
    vendor\tesseract\tessdata\eng.traineddata
    vendor\tesseract\tessdata\osd.traineddata

A silent install may ship only `eng` and `osd`. If `ara` is missing, take it from
the tessdata_fast repository (Apache 2.0) and drop it in the same folder. Keep
`tessdata/` to those three files: the installer's full language set carries
models under other licences, and shipping them would mean shipping those terms.

Tesseract itself is Apache 2.0, which permits redistribution inside the
installer. The licence text must travel with it: keep `LICENSE` from the
installation folder beside `tesseract.exe`.

## Why this is not a nice-to-have

Measured on the machine this was written on, with Tesseract installed the ordinary
way: `omni.extract.ocr.available_languages()` answered `('eng', 'osd')`. No Arabic.
A user who installs Tesseract themselves gets the same, and an Arabic invoice
scans as noise.

## The build stops without it

`packaging/omnianalyzer.spec` asks `packaging/ocr_bundle.py` what is missing
before it analyses anything, and raises:

    this build would ship without OCR: vendor/tesseract is missing. Fill
    vendor/tesseract as packaging/BUNDLED-OCR.md says, or set OMNI_ALLOW_NO_OCR=1
    for a build that is not an installer.

It also stops when the folder is there but incomplete: no `tesseract.exe`, or any
of `ara.traineddata`, `eng.traineddata`, `osd.traineddata` absent. A build that is
not an installer can set `OMNI_ALLOW_NO_OCR=1`; it then prints what it is missing
and carries on without the engine.

## Checking a build from a shell

    dist\OmniAnalyzer\OmniAnalyzer.exe --ocr-check

    ocr engine: C:\...\_internal\tesseract\tesseract.exe
    tessdata: C:\...\_internal\tesseract\tessdata
    languages: ara, eng, osd
    arabic: yes

Exit code 0 means the engine is there and can read Arabic. Any other code is a
build that should not be shipped: the same command on a machine without the
bundle prints `(not found on PATH)` and `languages: (none)`. This is also the
first thing to ask a user to run when a scan comes back empty.

## What is proved, and what is not

Proved here, on Linux: the folder is found where the bundle puts it, `PATH` and
`OMNI_TESSDATA` are set from it, a language folder the user chose is not
overwritten, and a build without the engine moves nothing in the environment
(`tests/test_bundled_ocr.py`, 5 tests), and the stop itself: running
`pyinstaller packaging/omnianalyzer.spec` on a tree with no `vendor/tesseract`
exits 1 with the message above (`tests/test_ocr_bundle.py`, 6 tests, holds the
predicate behind it).

Not proved here: that the Windows installer's output runs from inside the
bundle. That needs the Windows box: build with `vendor/tesseract/` filled, then
run OCR on a scanned Arabic page and read the words back.
