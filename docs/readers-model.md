# Readers model

How a Word file, a mail file, a structured document, a table file or a bank
statement becomes values the analyzer can check, and what each reader refuses
to guess.

## One shape for every reader

Every reader opens a file, produces a typed value object, and leaves the file
byte-identical. A reader never writes, never renames, never repairs in place.
The bench script (`scripts/bench_readers.py`) takes the SHA-256 of every sample
before and after the read and prints `unchanged=True` only when the two hashes
match.

Money is `Decimal` everywhere. JSON numbers with a fraction are parsed with
`parse_float=Decimal`, XML amounts go through `Decimal(text)`, Parquet
`decimal128` and Avro `logicalType: decimal` arrive as `Decimal`. A reader that
cannot parse an amount raises a typed error with the offending text instead of
falling back to a float.

## Word and PowerPoint (`omni.readers.ooxml`)

A `.docx` and a `.pptx` are zip containers of XML parts, so the reader opens the
zip and parses the parts with `defusedxml` (no entity expansion, no network).

- Paragraphs keep their runs. A run carries `change` = `inserted`, `deleted` or
  `none`, taken from `w:ins` / `w:del`, so a tracked change is a property of the
  text and not a footnote.
- Tables become `TableBlock` with a grid of cell texts.
- Comments come from `word/comments.xml`, and `anchored_text` is read from the
  paragraph the `w:commentReference` sits in, so a comment is attached to the
  words it is about.
- PowerPoint has slides, tables and comments. **PPTX has no tracked changes in
  the file format**: the reader reports `tracked_changes = 0` for a deck and
  says so in `notes` rather than pretending to look for them.

## Mail (`omni.readers.mail`, `omni.readers.msg`)

`.eml` is read with the standard library `email` package, decoded to bytes, and
walked part by part. An attached message (`message/rfc822` or a `.eml` file) and
an `.eml` inside a `.zip` are recursed into, with `MAX_DEPTH = 4` and a
`MAX_PARTS = 200` budget; going past either is a typed error, not a crash.

`.msg` is an OLE compound file: properties live in `__substg1.0_<propid><type>`
streams, and each attachment lives in its own `__attach_version1.0_#...`
substorage. The reader reads subject, body, sender, recipients, submit time and
attachments straight from those streams with `olefile`, and recurses into a
`.msg` attachment when its bytes start with the compound-file magic.

## Structured documents (`omni.readers.structured`)

`detect_kind` sniffs the root namespace rather than the file name, so a UBL
invoice saved as `.xml` is still read as UBL:

| Kind | What is read |
| --- | --- |
| `json` | the record list (top-level array, or the first array of objects), with money as `Decimal`; a file over 64 MB is refused instead of being loaded whole |
| `xml` | any other XML: root, namespace, element count, depth, and the repeated child rows flattened to `parent.child` keys |
| `xbrl` | facts with `contextRef`/`unitRef`/`decimals`, contexts with their periods and dimensions, units |
| `ubl` | invoice or credit note: id, date, currency, supplier and customer with tax ids, lines with quantity and price, tax total, payable, and whether lines + tax = payable |
| `saft` | header (version, company, tax registration, currency, creation date) and every sales invoice with its document totals |

## Table files (`omni.readers.tabular`)

Parquet is read through `pyarrow`; Avro through `fastavro`. Both produce a
`Schema` of `Column(name, type, nullable, logical)` and a fingerprint: SHA-256
over the canonical JSON of that column list. The same fingerprint function is
used for both formats, so a consumer can compare a Parquet schema with an Avro
schema.

Reading is streamed. `iter_parquet` yields `RecordBatch` objects; the bench run
over a 200,000-row file in 50,000-row batches peaked at **1,824 bytes** of
traced Python memory for a 1,203,019-byte file, because each batch is released
before the next one is built.

`compare(before, after)` returns the drifts a consumer would break on:
`removed`, `added`, `type_changed`, `nullability_changed`.

## Bank statements (`omni.readers.bank`)

All three formats produce the same `Statement` with `StatementLine`s, so the
statement logic downstream does not care which file it came from:

- **OFX** in both dialects: the SGML 1.x header block and the XML 2.x form, read
  with one tag pattern because both write `<TAG>value`.
- **MT940**: tags `:20:`, `:25:`, `:60F:`/`:60M:`, `:61:`, `:86:`, `:62F:`/`:62M:`,
  amounts with a comma decimal separator, and `C`/`D` as the direction mark.
- **CAMT.053**: `Ntry` entries with amount, direction, booking date, service
  reference, counterparty and remittance text, plus `OPBD`/`CLBD` balances.

`Statement.balance_matches()` adds the opening balance and every signed line and
compares the result with the closing balance, so a statement that does not add
up is a number the caller can see (`balance_delta()`), not an exception.

## ERP exports (`omni.connectors.erp`)

An ERP export is a text file whose meaning lives in a profile: delimiter,
encoding, date format, decimal and thousands separators, and the column map from
the vendor's header names to canonical field names. Three profiles ship
(`sap-alv`, `netsuite-csv`, `odoo-csv`) and `register_adapter` adds another.

A value that does not parse rejects its whole row with the line number and the
field name, and the result carries `missing_fields` and `extra_headers`, so a
changed export is visible in the result instead of silently shifting columns.

## Error codes

| Range | Owner |
| --- | --- |
| `OMNI-RDR-010…016` | Word and PowerPoint |
| `OMNI-RDR-030…035` | mail |
| `OMNI-RDR-040…046` | structured documents |
| `OMNI-RDR-050…059` | bank statements |
| `OMNI-RDR-060…064` | Parquet and Avro |
| `OMNI-RDR-070…073` | `.msg` |
| `OMNI-CON-010…020` | connectors and ERP adapters |

Every code carries a `context` mapping with the path, the field or the reason,
so a failure names the file and the value that caused it.

## What these readers do not do

- They do not validate against a schema: no JSON-Schema, no XBRL taxonomy or
  calculation linkbase, no UBL profile rules.
- They do not convert. A `.doc` or `.xls` (binary Office) file is not read.
- They do not repair. A truncated zip, a broken OLE container or an amount that
  is not a number is an error, never a guess.
