# Entry points for `datasci` and `viz`

Commit this applies to: `3c6d7dc` (the tree in `omnianalyzer-p7-analysis-gate-2026-12-09-a35245f5.zip`).
Five files, all new. No existing file is touched, so the merge is a copy.

```
src/omni/datasci/entry.py       14 capabilities
src/omni/viz/entry.py           40 capabilities
tests/test_datasci_entry.py     21 tests
tests/test_viz_entry.py         49 tests
tests/test_viz_aggregate_10m.py  3 tests
```

## The contract

Each package has one door: `entry.py`, with `capabilities()` and `register()`.

* `capabilities()` returns the capabilities as data: `name`, `summary`, `module`, `call`.
* `register(registry=None)` returns the execution table `name -> callable`. Given a
  mapping it fills that mapping and returns the same entries, so a host keeps one
  registry and collects from every package without a shared file.
* `resolve(name)` returns one callable and refuses an unknown name by name.

A host collects the entries by importing `omni.<package>.entry` for each package and
calling `register(its_registry)`. Nothing in `entry.py` imports another package, and no
package's `__init__.py` imports `entry`, so loading the door never pulls a screen toolkit
into a headless run. `omni.viz.entry` does import the package's engines (DuckDB,
matplotlib) because it reaches the drawing functions themselves.

Capability names are `<package>.<module>.<function>`, unique across packages. A class that
carries an operation (`CrossFilterEngine`, `AggregateCache`, `CachedDashboard`,
`Dashboard`) is an entry; value types, enums and exceptions are listed in
`NOT_CAPABILITIES` with the reason, so a new class cannot slip in unaccounted.

## Inventory

| package | public functions | exposed | stateful classes exposed | not a capability (documented) |
| --- | --- | --- | --- | --- |
| `datasci` | 14 | 14 | 0 | 11 value types and errors |
| `viz` | 36 | 36 | 4 | 40 value types, enums and errors |

Who calls these today, at `3c6d7dc`: only six of the fifty functions are imported outside
their package - `viz.render.render` (api, cli, reporting/figures, ui/designer,
ui/views/dashboards), `viz.aggregate.identifier` (ui/grid, ui/inspector),
`viz.design_style.for_mode` and `register` (ui/views/dashboards),
`viz.palettes.categorical` (ui/tokens), `viz.palettes.contrast_ratio` (ui/theme). The
other forty-four had no caller: they were reachable only by importing a module path that
nothing imported.

## The closure test

`tests/test_viz_entry.py::TestTheEntryIsTheWholePackage` and its `datasci` twin fail when:

* a public function exists in the package and is not an entry (walked from the source with
  `ast`, so a new function added anywhere in the package is caught);
* an entry names something the package does not have (the module attribute must be the
  same object);
* a public class is neither an entry nor a documented absence;
* two packages claim the same capability name (collected by importing every
  `omni.<package>.entry`).

Both directions were checked by mutation: deleting the `lttb` entry fails two tests, and
adding an invented entry fails two tests.

## Ten million points

Measured through `omni.viz.entry` on this build machine: one core, 2 GB RAM, Python 3.12.16,
DuckDB 1.5.6. Ten million rows, four columns, written by DuckDB to a 203.4 MiB Parquet file.

| step | time | notes |
| --- | --- | --- |
| `bin2d` count, 160 x 120 grid | **0.49 s** (0.485 - 0.499, three runs) | 10,000,000 rows in, 19,200 cells drawn |
| `bin2d` mean over a value column | 0.60 - 0.62 s | same grid, `agg="mean"` |
| `bin2d` hex grid, 120 x 90 | 0.48 s | 11,056 cells, method `hexbin` |
| `count_rows` with a bound WHERE | 0.04 s | 998,801 rows kept |
| `downsample_series`, 10M to 2,000 | **0.06 s** | LTTB, both endpoints kept |
| four-widget cross-filter refresh | 464 - 466 ms | the existing `test_ten_million_row_refresh_is_under_half_a_second` |

Peak resident memory for the whole aggregation run: **242 MiB** (the process, with the
203 MiB file read by DuckDB). It does not move when DuckDB's own `memory_limit` drops to
256 MB, because the scan streams. The 466.8 MiB figure belongs to the series path, where
the ten million points are Python `float64` arrays (152.6 MiB of them) before LTTB.

`tests/test_viz_aggregate_10m.py` holds these to thresholds with about four times the
measured headroom: binning under 2.0 s, growth under 400 MiB, series under 1.0 s. It builds
its own fixture with DuckDB, so it runs on every commit; on this machine it takes 4.2 s.

## Running it

```
python -m pytest tests/test_datasci_entry.py tests/test_viz_entry.py tests/test_viz_aggregate_10m.py -q
```

73 passed. The wider set the chart layer feeds - every `test_viz_*`, `test_datasci_*`,
`test_api_contract`, `test_report*`, `test_reporting_*`, `test_schema_export`,
`test_dashboards_states`, `test_chart_direction` - is 300 passed, 1 skipped.

`ruff check` and `ruff format --check` pass on all five files.

## One finding outside this scope

`tests/test_architecture.py` fails 23 tests at `3c6d7dc`, before and after these files:
`test_every_package_is_assigned_to_a_layer` and every `test_imports_point_downwards_only`
case for `normalization/` and `validation/` fail with `KeyError: 'normalization'` - the
`LAYERS` map in that test has no entry for the two packages added since it was written.
Verified on the pristine archive, not caused by these files. The two new `entry.py` files
add two passing cases to the same parametrised test.
