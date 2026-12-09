# Connector model

How the analyzer reads a database or an ERP export without ever writing to it,
and how that claim is measured instead of asserted.

## The plugin surface

`omni.connectors.base` defines the shape every source must answer:

- `tables()` returns `TableInfo(name, columns, row_count, schema)`.
- `batches(query, batch_size)` yields `pyarrow.RecordBatch`, never a whole table.
- `read_only_proof()` returns a `ReadOnlyProof` with one `WriteAttempt` per write
  statement the connector actually tried.

`Registry` maps a name to a factory: `CONNECTORS.create("sqlite", path=...)`.
Registering the same name twice is an error (`OMNI-CON-011`) rather than a silent
override, and asking for an unknown name lists the known ones (`OMNI-CON-012`).

## The SQL connector

`SqliteConnector` opens the file as `file:<path>?mode=ro` and then sets
`PRAGMA query_only = ON`, reading the pragma back to confirm it is `1`. Two
independent guards, because either one alone can be bypassed by a mistake in the
other.

`_assert_select` refuses anything that is not a single read statement: a write
keyword, a second statement after a semicolon, or a `PRAGMA` that changes state.

### Read-only proof

The proof is not a claim. `read_only_proof()` runs six real statements against a
real table (`omni_probe`) on the real database and records the engine's own
refusal:

```
insert  refused=True :: attempt to write a readonly database
update  refused=True :: attempt to write a readonly database
delete  refused=True :: attempt to write a readonly database
create  refused=True :: attempt to write a readonly database
alter   refused=True :: attempt to write a readonly database
drop    refused=True :: attempt to write a readonly database
```

`ReadOnlyProof.enforced` is `True` only when every attempt was refused, so a
connector that manages to write cannot report itself safe.

### Pushdown

`pushdown(table, where, column)` asks the engine for the plan and reports three
numbers: rows in the source, rows delivered, rows filtered inside the engine.
On the 2,000,000-row `transactions` table with `booked_on = '2026-01-02'`:

- rows in source: **2,000,000**
- rows delivered: **71,429**
- filtered in the source: **1,928,571**
- plan: `SEARCH transactions USING INDEX transactions_booked_on (booked_on=?)`

The plan line is part of the result, so "the filter ran in the database" is a
statement the report can point at.

### Streaming

`stream_totals` reads a query batch by batch and reports rows, batches, the
largest batch in bytes, elapsed seconds and the process peak RSS. On the same
database: 2,000,000 rows in 40 batches of 50,000, largest batch 2,850,000 bytes,
2.124 s, peak RSS 156.6 MB.

## ERP export adapters

An adapter is a profile, not code: `ErpProfile` names the delimiter, encoding,
date format, decimal and thousands separators and the column map. `read_export`
opens the file read-only, maps the headers, and parses every value:

- amounts through `parse_amount` (thousands stripped, comma decimal accepted,
  `(1.234,56)` and `1.234,56-` read as negative, a dash read as zero on that side
  because SAP ALV writes one where a posting has no value);
- dates through `parse_date` with the profile's own format;
- a value that does not parse rejects the row with its line number and field.

Nothing is coerced, and the result always says what did not map: `missing_fields`
for a canonical field with no header, `extra_headers` for a header with no
mapping.

`ERP_ADAPTERS` is a registry of profiles; `register_adapter` adds one and
refuses a duplicate name (`OMNI-CON-013`).

## Provenance of a connector read

A database row and an export line are sources, so `omni.connectors.provenance_ref`
builds the same `Provenance` record the file readers build:

- `file_source(path)` hashes the file and leaves the record `unverified`;
  `verify_source(ref, path)` re-hashes it after the read and returns a `verified`
  copy, or refuses with `OMNI-CON-064` and both digests. Immutability is measured.
- `database_source(identity, tables=...)` digests engine, host, database, server
  version and the schema that was read, so a table that gained a column has a
  different source identity. A live server reports `integrity=not_applicable`
  because there are no bytes to re-hash.
- `batch_provenance(...)` builds one record per batch: the batch index, the first
  row, the row count and the query digest. A file batch points at its first line;
  a server batch points at the whole source and carries the row range in the
  method parameters.
- `ProvenanceTap(connector, source).batches(query)` yields `(batch, provenance)`
  pairs, so rows cannot be taken without the record that says where they came
  from. Tests: `tests/test_connectors_provenance_ref.py` (16).

## Schema drift

`omni.connectors.drift` freezes a table's shape as a reviewed contract and
reports every difference by name and kind (`added`, `removed`, `type_changed`,
`nullability_changed`):

```python
contract = TableContract.from_table(connector.tables()[0])
save_contract(contract, "transactions.contract.json")
report = compare_contract(load_contract("transactions.contract.json"), live_table)
report.ok        # False when the source changed shape
report.summary() # "transactions: 1 added, 1 removed"
```

`header_drift(profile, header)` does the same for an ERP export header: a renamed
vendor column costs a canonical field, and the new name is reported as extra.
Tests: `tests/test_connectors_drift.py` (15), including a real `ALTER TABLE` on a
SQLite database.

## ERP exports read in batches

`iter_export(path, profile, batch_size=5000)` streams the file line by line and
yields `ExportBatch` objects (rows, rejected rows with line and field, header
mapping). `read_export` is the collecting convenience wrapper over it.

Measured on this build: a 50,000-posting SAP export of 2,950,107 bytes streams at
a peak of 1,733,493 bytes with `batch_size=1000`; reading the same file whole
peaks at 5,905,561 bytes, 3.41 times as much. Test:
`test_streaming_a_large_export_stays_under_the_batch_budget`.

## Profiles are data

Seven vendor profiles ship: `sap-alv`, `netsuite-csv`, `odoo-csv`, `oracle-ebs`,
`quickbooks-csv`, `xero-csv`, `dynamics365-csv`. Another one is a JSON record:

```python
profile = profile_from_json("tally.json")   # or load_profile({...})
register_adapter(profile)
```

A record that names a canonical field this build does not have is refused with
`OMNI-CON-022` and the field's name, a missing key with `OMNI-CON-021`, and a
multi-character delimiter or unknown encoding with `OMNI-CON-023`. Tests:
`tests/test_erp_streaming.py` (23).

## What is not covered

- Four server engines are implemented: PostgreSQL, MySQL/MariaDB, SQL Server and
  Oracle (thin mode). Each one's read-only proof has run only against the fake
  driver in `tests/fake_drivers.py`; no real server has been measured yet, so the
  integration tests in `tests/test_connectors_integration.py` skip until a DSN is
  exported. SQL Server has no engine-level read-only session: the proof reports
  what the login was allowed to do, and a `db_datareader` login is the deployment
  requirement.
- The ERP adapters have three profiles and were tested on generated exports, not
  on a file produced by a real SAP, NetSuite or Odoo installation.
