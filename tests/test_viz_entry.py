"""viz reached the way a host reaches it: through its entry module only.

Each test names one capability and calls it from outside the package, so a
capability that exists but cannot be reached fails here rather than in a screen.
The last class is the closure: every public function the package defines is
either an entry or a documented absence, no entry names something the package
does not have, and the entries of every package share one namespace without a
collision.
"""

# The fixtures build their parquet with a COPY statement whose only interpolation is a
# tmp_path this file created, never caller input.
# ruff: noqa: S608

from __future__ import annotations

import ast
import importlib
import pathlib
import pkgutil
from decimal import Decimal

import duckdb
import pandas as pd
import pytest
from pptx import Presentation
from tests.factories import chart_spec

import omni
from omni.viz import entry
from omni.viz.dashboard import Selection, WidgetKind
from omni.viz.models import Axis, Channel, Integrity, Scale, ScaleType

TABLE = entry.register()

TOKENS: dict[str, object] = {
    "color": {
        "light": {
            "accent_primary": "#0B6E4F",
            "accent_alt": "#117A65",
            "success": "#1E8449",
            "warning": "#B9770E",
            "danger": "#A93226",
            "text_secondary": "#424949",
            "bg_surface": "#FFFFFF",
        },
        "dark": {
            "accent_primary": "#52BE80",
            "accent_hover": "#58D68D",
            "success": "#58D68D",
            "warning": "#F5B041",
            "danger": "#EC7063",
            "text_secondary": "#EAECEE",
        },
    }
}

COLUMNS = (
    "finding_type",
    "severity",
    "amount",
    "period",
    "declared",
    "assessed",
    "difference",
    "line_item",
    "current",
    "prior",
    "revenue",
    "target",
    "sample",
    "measurement",
    "feature",
    "value",
)


def _run(name: str, *args: object, **kwargs: object) -> object:
    """Call one capability by name, refusing a name the package does not expose."""
    return TABLE[name](*args, **kwargs)


@pytest.fixture(scope="module")
def parquet(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    """A five-thousand-row source, written by DuckDB so nothing sits in Python."""
    target = tmp_path_factory.mktemp("entry") / "src.parquet"
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute(
        f"""
        COPY (
            SELECT
                (i % 10)::BIGINT AS region,
                (i % 1000)::DOUBLE AS x,
                (i % 97)::DOUBLE AS y,
                (i % 13)::DOUBLE AS v
            FROM range(5000) t(i)
        ) TO '{target}' (FORMAT parquet)
        """
    )
    connection.close()
    return target


@pytest.fixture
def connection(parquet: pathlib.Path) -> duckdb.DuckDBPyConnection:
    """A connection with the source registered under the name the layer expects."""
    handle = duckdb.connect()
    handle.execute("SET threads=1")
    _run("viz.aggregate.register_parquet", handle, parquet, "src")
    yield handle
    handle.close()


def _chart_rows() -> list[dict[str, object]]:
    """Rows for the factory chart, which encodes month and total."""
    return [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]


def _table_rows() -> list[dict[str, object]]:
    """Forty rows covering every column the audit template reads."""
    findings = ["نقص مستندات", "خطأ تسجيل", "تأخر سداد", "تجاوز صلاحية"]
    return [
        {
            "finding_type": findings[index % 4],
            "severity": ["عالية", "متوسطة", "منخفضة"][index % 3],
            "amount": 1000.0 + index * 37,
            "period": f"2026-{index % 12 + 1:02d}",
            "declared": 500.0 + index,
            "assessed": 520.0 + index,
            "difference": 20.0,
            "line_item": ["إيراد", "تكلفة", "أصل", "التزام"][index % 4],
            "current": 900.0 + index,
            "prior": 800.0 + index,
            "revenue": 1500.0 + index,
            "target": 1600.0,
            "sample": f"S{index % 10}",
            "measurement": 12.0 + (index % 7) * 0.3,
            "feature": ["f1", "f2", "f3", "f4"][index % 4],
            "value": 3.5 + index * 0.1,
        }
        for index in range(40)
    ]


@pytest.fixture
def dashboard() -> object:
    """The audit dashboard, built through the capability that builds dashboards."""
    contract = importlib.import_module("omni.viz.templates").DatasetContract(
        "dataset:sales", "a" * 64, COLUMNS, 40
    )
    return _run("viz.templates.build", "audit_overview", contract)


def _frames_for(spec_dashboard: object) -> dict[str, object]:
    """Chart rows per widget, plus a KPI string, the way the shell supplies them."""
    data = _table_rows()
    frames: dict[str, object] = {}
    for widget in spec_dashboard.widgets:
        if widget.kind is WidgetKind.CHART and widget.spec is not None:
            fields = {ref.field for ref in widget.spec.encoding.values()}
            frames[widget.widget_id] = pd.DataFrame(
                [{field: record[field] for field in fields} for record in data]
            )
        elif widget.kind is WidgetKind.KPI:
            frames[widget.widget_id] = "1,234.00"
    return frames


class TestAggregationCapabilities:
    """The path from a table too large to draw to a grid, one entry at a time."""

    def test_identifier_accepts_a_plain_column_and_quotes_a_hostile_one(
        self, connection: duckdb.DuckDBPyConnection
    ) -> None:
        """A plain name passes, and a hostile name is quoted rather than refused.

        القاعدة اتغيّرت ٩ ديسمبر: الاقتباس بدل الرفض. السبب: ملف مش بيفتح أسوأ من
        خلية غريبة - عنوان فيه «;» أو «--» في ملف محمد مالوش لازمة يقفل الملف
        كله. الدليل هنا تنفيذ فعلي: الاسم المقتبس بيرجع عمودًا واحدًا، والجدول
        اللي كان الاسم بيحاول يلمسه لسه موجود.
        """
        columns = [row[0] for row in connection.execute("DESCRIBE src").fetchall()]
        assert _run("viz.aggregate.identifier", columns[0]) == "region"
        assert _run("viz.aggregate.identifier", "المبلغ") == "المبلغ"

        hostile = "x; DROP TABLE src"
        quoted = _run("viz.aggregate.identifier", hostile)
        assert quoted == f'"{hostile}"'
        # عمود حقيقي بالاسم ده، عشان الاختبار يقيس تنفيذًا مش شكل نص.
        connection.execute(f'CREATE TABLE hostile (id INTEGER, "{hostile}" INTEGER)')
        connection.execute("INSERT INTO hostile VALUES (1, 7)")
        assert _run("viz.aggregate.scalar", connection, f"SELECT {quoted} FROM hostile") == 7
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        assert {"src", "hostile"} <= tables, "the quoted name must not run as a second statement"

    def test_identifier_doubles_an_inner_quote_and_keeps_arabic_spaces(self) -> None:
        """A quote inside a name is doubled, and a name with spaces stays one column."""
        assert _run("viz.aggregate.identifier", 'say "hi"') == '"say ""hi"""'
        assert _run("viz.aggregate.identifier", "طبقة نص") == '"طبقة نص"'
        assert _run("viz.aggregate.identifier", "طبقة نص") != "طبقة نص"

    def test_scalar_returns_the_first_column_of_a_one_row_query(
        self, connection: duckdb.DuckDBPyConnection
    ) -> None:
        """The first column of the one row, and an empty result is refused."""
        assert _run("viz.aggregate.scalar", connection, "SELECT count(*) FROM src") == 5000
        with pytest.raises(ValueError, match="no row"):
            _run("viz.aggregate.scalar", connection, "SELECT 1 WHERE false")

    def test_register_parquet_exposes_the_file_as_a_view(
        self, connection: duckdb.DuckDBPyConnection, parquet: pathlib.Path
    ) -> None:
        """The file is a view under the name the engine expects."""
        columns = [row[0] for row in connection.execute("DESCRIBE src").fetchall()]
        assert columns == ["region", "x", "y", "v"]
        _run("viz.aggregate.register_parquet", connection, parquet, "second")
        assert _run("viz.aggregate.count_rows", connection, "second") == 5000

    def test_count_rows_counts_the_registered_source(
        self, connection: duckdb.DuckDBPyConnection
    ) -> None:
        """The whole source, and a bound WHERE clause over it."""
        assert _run("viz.aggregate.count_rows", connection, "src") == 5000
        assert (
            _run(
                "viz.aggregate.count_rows",
                connection,
                "src",
                where=" WHERE x < $w0",
                where_params=(10.0,),
            )
            == 50
        )

    def test_bin2d_bins_two_columns_and_declares_the_reduction(
        self, connection: duckdb.DuckDBPyConnection
    ) -> None:
        """Every row is counted and the grid says what it did."""
        result = _run("viz.aggregate.bin2d", connection, "x", "y", bins=(40, 30))
        assert result.source_rows == 5000
        assert 0 < result.plotted_rows < result.source_rows
        assert result.method == "bin"
        assert result.frame.shape[0] == result.plotted_rows
        assert result.downsampling(400).source_points == 5000

    def test_lttb_keeps_the_endpoints_and_the_shape(self) -> None:
        """Fifty points from a thousand, both ends kept."""
        x = [float(index) for index in range(1000)]
        y = [value * 2.0 for value in x]
        kept = _run("viz.aggregate.lttb", x, y, 50)
        assert len(kept) == 50
        assert kept[0] == 0
        assert kept[-1] == 999

    def test_downsample_series_declares_what_it_dropped(self) -> None:
        """The reduction names itself and its source size."""
        x = [float(index) for index in range(1000)]
        y = [value * 2.0 for value in x]
        xs, ys, reduction = _run("viz.aggregate.downsample_series", x, y, 50)
        assert len(xs) == len(ys) == 50
        assert reduction.method == "lttb"
        assert reduction.source_points == 1000
        assert reduction.target_points == 50


class TestEngineCapabilities:
    """The objects a screen holds on to, built through their entries."""

    def test_cross_filter_engine_counts_the_rows_a_selection_keeps(
        self, connection: duckdb.DuckDBPyConnection
    ) -> None:
        """One region of ten, in a fixture of five thousand."""
        engine = _run("viz.crossfilter.CrossFilterEngine", connection)
        kept = engine.count([Selection(field="region", values=("3",))])
        assert kept == 500

    def test_aggregate_cache_round_trips_a_payload(self, tmp_path: pathlib.Path) -> None:
        """A miss, a put, then a hit with the same payload."""
        cache = _run("viz.cache.AggregateCache", tmp_path / "cache")
        key = cache.key(dataset_hash="a" * 64, query="count_by_region")
        assert cache.get(key) is None
        cache.put(key, {"answer": 42})
        assert cache.get(key) == {"answer": 42}
        assert cache.stats.hits == 1

    def test_cached_dashboard_answers_the_second_view_from_the_cache(
        self, connection: duckdb.DuckDBPyConnection, tmp_path: pathlib.Path
    ) -> None:
        """The second refresh is served from the cache."""
        engine = _run("viz.crossfilter.CrossFilterEngine", connection)
        cache = _run("viz.cache.AggregateCache", tmp_path / "cache")
        cached = _run("viz.cache.CachedDashboard", engine, cache, dataset_hash="a" * 64)
        first, _ = cached.refresh([])
        second, timing = cached.refresh([])
        assert first.rows == second.rows == 5000
        assert cache.stats.hits == 1
        assert timing.operation == "dashboard_refresh_cached"

    def test_dashboard_is_the_object_the_template_builds(self, dashboard: object) -> None:
        """The template returns the real dashboard, hashed."""
        assert isinstance(dashboard, TABLE["viz.dashboard.Dashboard"])
        assert len(dashboard.widgets) > 0
        assert len(dashboard.content_hash) == 64


class TestCategoryAndStyleCapabilities:
    """The cap that keeps a chart legible, and the tokens that colour it."""

    def test_other_label_names_the_folded_row_and_its_count(self) -> None:
        """The folded row says how many categories it stands for."""
        assert _run("viz.categories.other_label", 3) == "الباقي (3 فئة)"
        assert "1,234" in _run("viz.categories.other_label", 1234)

    def test_cap_categories_folds_the_tail_into_one_row(self) -> None:
        """Ten categories at a limit of three become four rows."""
        frame = pd.DataFrame(
            {"month": [f"m{index}" for index in range(10)], "total": list(range(10))}
        )
        capped, cap = _run("viz.categories.cap_categories", frame, "month", "total", limit=3)
        assert len(capped) == 4
        assert cap.applied is True
        assert cap.hidden == 7
        assert capped["total"].sum() == cap.total_value

    def test_chart_palette_reads_the_tokens_in_a_fixed_order(self) -> None:
        """The tokens are read in the order a chart consumes them."""
        colours = _run("viz.design_style.chart_palette", TOKENS, "light")
        assert colours[0] == "#0B6E4F"
        assert colours[1] == "#117A65", "the second accent falls back to accent_alt"
        assert len(colours) == 6

    def test_design_style_register_publishes_both_modes(self) -> None:
        """Both modes become palettes the renderer can name."""
        ids = _run("viz.design_style.register", TOKENS)
        assert ids == {"light": "omni_light", "dark": "omni_dark"}
        assert _run("viz.palettes.categorical", "omni_light", 1) == ("#0B6E4F",)

    def test_thousands_groups_a_number_without_an_offset(self) -> None:
        """Grouped digits, two decimals, and nothing for a NaN."""
        assert _run("viz.design_style.thousands", 1234567.0) == "1,234,567"
        assert _run("viz.design_style.thousands", 12.3456) == "12.35"
        assert _run("viz.design_style.thousands", float("nan")) == ""

    def test_for_mode_gives_the_light_surface_and_none_for_dark(self) -> None:
        """The card surface is light-only, by design."""
        light = _run("viz.design_style.for_mode", TOKENS, "light")
        dark = _run("viz.design_style.for_mode", TOKENS, "dark")
        assert light.background == "#FFFFFF"
        assert dark.background is None
        assert light.colours == _run("viz.design_style.chart_palette", TOKENS, "light")

    def test_measured_number_keeps_the_decimal_and_refuses_a_float(self) -> None:
        """The engine's decimal is plotted; a float is refused."""
        assert _run("viz.engine_bridge.measured_number", Decimal("1.50")) == Decimal("1.50")
        assert _run("viz.engine_bridge.measured_number", 7) == Decimal(7)
        with pytest.raises(TypeError, match="float"):
            _run("viz.engine_bridge.measured_number", 1.5)


class TestExportCapabilities:
    """The files a reader receives."""

    def test_export_chart_writes_a_png(self, tmp_path: pathlib.Path) -> None:
        """A real PNG, not an empty file."""
        written = _run("viz.export.export_chart", chart_spec(), _chart_rows(), tmp_path / "c.png")
        assert written.read_bytes().startswith(b"\x89PNG")

    def test_export_dashboard_svg_writes_one_file_per_chart(
        self, dashboard: object, tmp_path: pathlib.Path
    ) -> None:
        """Every chart widget becomes its own SVG."""
        written = _run(
            "viz.export.export_dashboard_svg", dashboard, _frames_for(dashboard), tmp_path / "svg"
        )
        assert written
        for path in written.values():
            assert b"<svg" in path.read_bytes()[:400]

    def test_export_dashboard_html_writes_a_right_to_left_page(
        self, dashboard: object, tmp_path: pathlib.Path
    ) -> None:
        """One self-contained right-to-left page, no script."""
        page = _run(
            "viz.export.export_dashboard_html",
            dashboard,
            _frames_for(dashboard),
            tmp_path / "dash.html",
            source_rows=pd.DataFrame(_table_rows()),
        )
        text = page.read_text(encoding="utf-8")
        assert 'dir="rtl"' in text
        assert "<script" not in text

    def test_export_dashboard_pptx_writes_a_slide_per_chart(
        self, dashboard: object, tmp_path: pathlib.Path
    ) -> None:
        """A title slide plus one slide per chart."""
        frames = _frames_for(dashboard)
        images = {
            widget.widget_id: _run(
                "viz.export.export_chart",
                widget.spec,
                frames[widget.widget_id],
                tmp_path / f"{widget.widget_id}.png",
            )
            for widget in dashboard.widgets
            if widget.kind is WidgetKind.CHART and widget.spec is not None
        }
        deck = _run("viz.export.export_dashboard_pptx", dashboard, images, tmp_path / "deck.pptx")
        assert len(Presentation(str(deck)).slides) == len(images) + 1


class TestLintCapabilities:
    """The rules that stop a true number telling a false story."""

    def test_lint_reports_a_warning_without_refusing_the_chart(self) -> None:
        """A contrast warning is a warning, not a refusal."""
        issues = _run("viz.lint.lint", chart_spec())
        assert any(issue.code == "LINT006" for issue in issues)
        assert all(issue.severity == "warning" for issue in issues)

    def test_lint_refuses_a_baseline_that_does_not_start_at_zero(self) -> None:
        """A column chart from 50 to 100 is an error."""
        truncated = chart_spec(
            scales=[Scale(channel=Channel.Y, type=ScaleType.LINEAR, domain=(50.0, 100.0))],
            axes=[
                Axis(channel=Channel.X, title_ar="الشهر", title_en="Month"),
                Axis(channel=Channel.Y, title_ar="الإجمالي", title_en="Total"),
            ],
        )
        issues = _run("viz.lint.lint", truncated)
        assert any(issue.code == "LINT001" and issue.severity == "error" for issue in issues)

    def test_assert_clean_raises_on_an_error_and_returns_the_warnings(self) -> None:
        """Warnings come back, errors raise."""
        warnings = _run("viz.lint.assert_clean", chart_spec())
        assert all(issue.severity == "warning" for issue in warnings)
        truncated = chart_spec(
            scales=[Scale(channel=Channel.Y, type=ScaleType.LINEAR, domain=(50.0, 100.0))]
        )
        with pytest.raises(ValueError, match="chart lint failed"):
            _run("viz.lint.assert_clean", truncated)

    def test_lint_comparison_is_clean_for_two_identical_charts(self) -> None:
        """Nothing to say about two identical charts."""
        assert _run("viz.lint.lint_comparison", chart_spec(), chart_spec(chart_id="chart-2")) == ()


class TestPaletteCapabilities:
    """Colour, measured rather than claimed."""

    def test_relative_luminance_of_black_is_zero(self) -> None:
        """Black is 0, white is 1."""
        assert _run("viz.palettes.relative_luminance", "#000000") == 0.0
        assert _run("viz.palettes.relative_luminance", "#FFFFFF") == pytest.approx(1.0)

    def test_contrast_ratio_of_black_on_white_is_twenty_one(self) -> None:
        """The WCAG ends: 21:1 and 1:1."""
        assert _run("viz.palettes.contrast_ratio", "#000000", "#FFFFFF") == 21.0
        assert _run("viz.palettes.contrast_ratio", "#777777", "#777777") == 1.0

    def test_categorical_returns_the_requested_count_and_cycles(self) -> None:
        """Three colours as published, nine by cycling."""
        colours = _run("viz.palettes.categorical", "okabe_ito", 3)
        assert colours == ("#0072B2", "#E69F00", "#009E73")
        assert len(_run("viz.palettes.categorical", "ibm_cb", 9)) == 9

    def test_sequential_returns_a_colour_on_the_ramp(self) -> None:
        """The middle and the dark end of the ramp."""
        assert _run("viz.palettes.sequential", "blue", 0.5) == "#6BAED6"
        assert _run("viz.palettes.sequential", "blue", 0.0) == "#08306B"

    def test_check_contrast_names_the_colours_below_the_floor(self) -> None:
        """The pale yellow is named, with its ratio."""
        failing = _run("viz.palettes.check_contrast", "okabe_ito")
        assert any("#F0E442" in entry for entry in failing)


class TestPluginCapabilities:
    """Chart-type plugins: empty on a build with none loaded, and saying so."""

    def test_chart_type_plugins_is_empty_without_a_registry(self) -> None:
        """No registry, no plugins, no exception."""
        assert _run("viz.plugin_charts.chart_type_plugins") == ()

    def test_plugin_chart_types_is_empty_without_a_registry(self) -> None:
        """The published map is empty, not missing."""
        assert _run("viz.plugin_charts.plugin_chart_types") == {}

    def test_resolve_chart_type_refuses_when_no_registry_is_loaded(self) -> None:
        """Asking for one plugin says why it cannot answer."""
        with pytest.raises(Exception, match="no plugin registry is loaded"):
            _run("viz.plugin_charts.resolve_chart_type", "finance:waterfall")


class TestDrawingCapabilities:
    """Drawing, and the text a drawing carries."""

    def test_render_writes_the_chart_and_reports_its_size(self, tmp_path: pathlib.Path) -> None:
        """The file exists and the result carries its figures."""
        result = _run("viz.render.render", chart_spec(), _chart_rows(), tmp_path / "chart.png")
        assert result.path.exists()
        assert result.width_px > 0
        assert result.height_px > 0
        assert result.marks_drawn == 5

    def test_has_arabic_sees_arabic_and_not_latin(self) -> None:
        """Arabic letters are found; Latin ones are not."""
        assert _run("viz.shaping.has_arabic", "المبيعات") is True
        assert _run("viz.shaping.has_arabic", "sales") is False

    def test_shape_hands_the_text_through_and_refuses_preshaped(self) -> None:
        """The text passes unchanged; presentation forms are refused."""
        assert _run("viz.shaping.shape", "المبيعات") == "المبيعات"
        assert _run("viz.shaping.shape", "") == ""
        with pytest.raises(ValueError, match="presentation forms"):
            _run("viz.shaping.shape", "\ufea1\ufe98")

    def test_format_number_uses_latin_digits_and_a_plain_minus(self) -> None:
        """Latin digits, a plain minus, grouped thousands."""
        assert _run("viz.shaping.format_number", Decimal("1234.5")) == "1,234.50"
        assert _run("viz.shaping.format_number", -2.5, places=1) == "-2.5"

    def test_integrity_label_is_empty_when_nothing_was_done(self) -> None:
        """A chart that shows every row confesses nothing."""
        assert _run("viz.shaping.integrity_label", Integrity()) == ""

    def test_integrity_label_says_what_was_aggregated(self) -> None:
        """The label names the aggregation, in Arabic."""
        label = _run(
            "viz.shaping.integrity_label",
            Integrity(
                aggregated=True,
                aggregation_labels=["count by month"],
                plotted_row_count=10,
                source_row_count=100,
            ),
        )
        assert "count by month" in label
        assert "مجمَّع" in label


class TestTemplateCapabilities:
    """Profession templates: what they read, and what they build."""

    def test_required_columns_lists_what_the_template_reads(self) -> None:
        """The audit template reads its findings and severity first."""
        columns = _run("viz.templates.required_columns", "audit_overview")
        assert columns[:2] == ("finding_type", "severity")

    def test_build_returns_a_dashboard_for_the_profession(self) -> None:
        """The profession builds a dashboard with widgets and a hash."""
        contract = importlib.import_module("omni.viz.templates").DatasetContract(
            "dataset:sales", "a" * 64, COLUMNS, 40
        )
        built = _run("viz.templates.build", "audit_overview", contract)
        assert len(built.widgets) > 0
        assert built.content_hash


class TestTheEntryIsTheWholePackage:
    """The closure: an unreachable function, or an invented one, fails the suite."""

    def test_every_public_function_in_the_package_is_an_entry(self) -> None:
        """Walk the package's own source and compare it with the table."""
        package = pathlib.Path(importlib.import_module("omni.viz").__file__).parent
        defined: set[str] = set()
        for path in sorted(package.glob("*.py")):
            if path.name == "entry.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                is_public = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                if is_public and not node.name.startswith("_"):
                    defined.add(f"viz.{path.stem}.{node.name}")
        exposed = {capability.name for capability in entry.capabilities()}
        functions = {name for name in exposed if not isinstance(TABLE[name], type)}
        assert defined == functions, f"not exposed: {sorted(defined - functions)}"

    def test_no_entry_names_something_the_package_does_not_have(self) -> None:
        """Every entry resolves to the real object in its module."""
        for capability in entry.capabilities():
            module = importlib.import_module(capability.module)
            attribute = capability.name.rsplit(".", 1)[-1]
            assert getattr(module, attribute) is capability.call, capability.name

    def test_every_public_class_is_either_an_entry_or_a_documented_absence(self) -> None:
        """No class slips in unaccounted."""
        package = pathlib.Path(importlib.import_module("omni.viz").__file__).parent
        classes: set[str] = set()
        for path in sorted(package.glob("*.py")):
            if path.name == "entry.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    classes.add(f"viz.{path.stem}.{node.name}")
        exposed = {capability.name for capability in entry.capabilities()}
        documented = set(entry.NOT_CAPABILITIES)
        assert classes <= (exposed | documented), (
            f"unaccounted: {sorted(classes - exposed - documented)}"
        )
        assert not (documented & exposed), "a name cannot be both an entry and an absence"

    def test_names_are_unique_and_register_agrees_with_capabilities(self) -> None:
        """One name per capability, and the table matches the list."""
        names = [capability.name for capability in entry.capabilities()]
        assert len(names) == len(set(names))
        assert set(TABLE) == set(names)
        assert all(callable(call) for call in TABLE.values())

    def test_register_fills_a_registry_it_is_given(self) -> None:
        """A host's registry is filled and kept."""
        shared: dict[str, object] = {"someone.else": object()}
        filled = entry.register(shared)
        assert "someone.else" in shared
        assert set(filled) <= set(shared)
        assert "viz.render.render" in shared

    def test_resolve_refuses_a_name_the_package_does_not_have(self) -> None:
        """An unknown name is refused by name."""
        with pytest.raises(KeyError, match="not a viz capability"):
            entry.resolve("viz.render.draw")

    def test_every_package_with_an_entry_shares_one_namespace(self) -> None:
        """Collecting the entries needs no shared file, and no name collides."""
        collected: dict[str, str] = {}
        packages: list[str] = []
        for module in pkgutil.iter_modules(omni.__path__):
            name = f"omni.{module.name}.entry"
            try:
                loaded = importlib.import_module(name)
            except ModuleNotFoundError:
                continue
            packages.append(module.name)
            for capability in loaded.capabilities():
                assert capability.name not in collected, (
                    f"{capability.name} is claimed by {collected.get(capability.name)} and {name}"
                )
                collected[capability.name] = name
        assert "datasci" in packages
        assert "viz" in packages
        assert len(collected) == sum(
            len(importlib.import_module(f"omni.{package}.entry").capabilities())
            for package in packages
        )
