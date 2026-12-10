# Ingestion model

How a spreadsheet becomes rows the engine can trust, and what the engine refuses
to do on the way.

## 1. Where ingestion sits

`omni.ingest` is layer 4: above `dataset` (3) and below `rules` (4). It reads
bytes and produces `IngestedTable` values that `dataset` can hold; it never
writes to the catalog itself, and it never evaluates a formula into the output.

```
file bytes ──▶ sniff ──▶ decrypt ──▶ safety reports ──▶ read ──▶ merge ──▶ tables ──▶ formula audit
                 │           │             │              │          │          │
                 └── extension is a hint, never a decision ┘          └── header + table detection
```

## 2. Stages

**Sniffing (`sniff.py`).** The container is identified from bytes: the OLE
signature, the zip signature plus the parts inside (`xl/workbook.xml`,
`xl/workbook.bin`, `mimetype`), and only for text the delimiter. A file called
`.xlsx` that is really a CSV is read as a CSV. Binary content that is neither a
container nor text is refused (`OMNI-ING-024`) instead of being decoded as
garbage: a zeroed first sector is a damaged workbook, not a text file.

**Encryption (`protected.py`).** An OLE container holding `EncryptedPackage` is
password protected. With no password the ingest stops with `OMNI-ING-034` and
reports the sheet count as unknown, rather than showing an empty table. With a
password, `msoffcrypto` decrypts into a temporary file inside the run's work
directory, that file is read, and it is deleted in a `finally` block. A wrong
password is `OMNI-ING-033`; a password supplied for a file that is not encrypted
is `OMNI-ING-032`. The decrypted copy is never cached and never leaves the
process.

**Safety reports (`reports.py`).** Read from the container's XML parts with
`defusedxml`, never from a live spreadsheet application: sheet visibility
(including `veryHidden`), hidden rows and columns, defined names, external links,
and macro parts with the SHA-256 of each payload. A macro is bytes here and
nothing else; the test suite plants a marker inside `xl/vbaProject.bin` and
asserts the marker never runs. If a part of the container cannot be read, the
report is refused (`OMNI-ING-060`) rather than returned empty, because "no hidden
sheets" about a file nobody could inspect is a false statement.

**Reading (`readers.py`).** Workbooks go through `python-calamine` (calamine is
a Rust library; Python reaches it through that binding). Text goes through
`csv` with `newline=""` so embedded newlines stay inside their field. Calamine
and zlib failures are translated into typed `ReaderError`s: a damaged deflate
stream (`OMNI-ING-044`) or a zip that declares an extraction version this
interpreter does not implement are reported, never raised as a traceback.

**Shaping (`headers.py`, `infer.py`, `locale.py`).** Merged ranges are expanded
so every cell knows its anchor, the header row is scored rather than assumed, and
blank rows split a sheet into separate tables (side-by-side tables in one sheet
are found this way). Each column gets a kind, a confidence, and the samples that
support it; confidence is the agreement ratio smoothed by `n / (n + 2)` so three
rows never read as certain.

**Numbers and dates (`locale.py`).** Three profiles: `en_US`, `AR_EG`, `EURO`.
Locale detection votes on separators first, because `1.234,56` and `7,25` are
unambiguous while a type-inference pass over the same strings is not: the
statistical vote was added after `euro.csv` was read as `1.234560` under `en_US`.
Digits are folded (Arabic-Indic to ASCII) before parsing, and money stays
`Decimal` end to end.

**Account codes (`core/codes.py`).** A zero-padded integer is an identifier, not a
quantity: `0010` and `10` are two different accounts, and reading both as the
integer 10 merges them, which then merges every total, trial balance and
reconciliation built on them. So one rule, shared by the loader
(`dataset/frame.py`) and the streaming inference (`ingest/infer.py`) so the two
cannot drift apart: **a column is text when at least one of its values is a
zero-padded integer** — two or more decimal digits, starting with `0`, `٠` or `۰`.
Consequences, on purpose:

* `0010` / `0011` / `0100` stay text with their zeros intact;
* `0010` next to `250` stays text as a whole column, because a number cannot hold
  the zero and typing row by row would split one code column across two types;
* `10` / `250` stay integers, and `0` alone is the number zero, not a code;
* `0.50` is money, not a code: a decimal point means it was never an identifier;
* an amount written `0010` with no decimal point is read as text. Write `0010.00`
  to keep it numeric.

**Formulas (`formulas.py`).** Every formula cell is compared with its cached
value. The evaluator supports numbers, references, ranges, `+ - * / ^`, unary
signs and `SUM/AVERAGE/MIN/MAX`; anything else is counted as skipped, and a
division by zero is refused rather than invented. A formula cell with no cached
value produces `OMNI-ING-107` and no value at all. Hardcoded numbers sitting in a
column that is otherwise formulas are reported as suspects.

**Immutability (`engine.py`).** The source is hashed before and after the run and
the run fails if the hash moved (`OMNI-ING-107` family, see the taxonomy below).
The corpus test asserts the same for every generated file.

## 3. Streaming large files

`stream_text_to_arrow` reads a 256 kB sample to settle encoding, delimiter and
column types, then converts batch by batch into an Arrow IPC stream on disk. Each
batch is accounted for against a `MemoryBudget`; a batch that does not fit is
spilled to disk and appended from there. Memory held is one batch plus the
sample, which is why 10 million rows (253 MB of CSV, 540 MB of Arrow) ran with a
102 MB peak RSS.

The first version of this loop used `[*sample, *reader]`, which materialised the
whole reader; the kernel killed the process at 60 s with an RSS of 1.9 GB. It is
now `itertools.chain(sample, reader)`, and that incident is why the benchmark
measures RSS rather than trusting the design.

## 4. Error taxonomy

| Code | Meaning |
|------|---------|
| `OMNI-ING-002/003` | source missing / empty |
| `OMNI-ING-004` | too many tables in one file |
| `OMNI-ING-010..013` | encoding cannot be detected or decoded |
| `OMNI-ING-020..024` | container unidentified, damaged, or binary-but-not-a-workbook |
| `OMNI-ING-030..034` | protection: unreadable, not encrypted, wrong password, password required |
| `OMNI-ING-040..044` | workbook or text cannot be read |
| `OMNI-ING-050..052` | streaming: empty file, header without rows |
| `OMNI-ING-060` | safety report cannot be produced from a damaged part |
| `OMNI-ING-101..107` | report findings: hidden content, macros, links, tables, missing cached values |

## 5. What is deliberately absent

- No macro execution, no external-link fetching, no `eval` of cell content.
- No formula evaluation into exported values: the audit compares, it does not
  replace what Excel stored.
- No Rust hot paths in this phase. The toolchain is not installed on the build
  box; calamine itself is Rust, but the streaming and batching layer above it is
  Python and is measured as Python.
