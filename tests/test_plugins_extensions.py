"""The five extension points, each one wired to the engine that owns it.

Every test here writes a real plugin folder, loads it with the real loader and
calls it through the real sandbox: the point is that the host's own import,
analysis, rules, chart and reporting engines accept what a plugin produces, and
that a plugin which fails leaves the host standing.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

import factories
from omni.analysis.plugin_analyzers import run_plugin_analyzer
from omni.imports.service import ImportRequest, detect_kind, execute, preview
from omni.plugins import extensions
from omni.plugins.extensions import FormatAnswer, PluginFailure
from omni.plugins.manifest import PluginKind, PluginManifest
from omni.plugins.registry import PluginRegistry
from omni.plugins.sdk import SDK_MIN_VERSION, SDK_VERSION, compatible, refusal
from omni.reporting import templates as report_templates
from omni.rules.loader import RulePackError
from omni.rules.plugin_packs import load_plugin_rule_pack
from omni.viz.models import MarkType
from omni.viz.plugin_charts import plugin_chart_types, resolve_chart_type


def _write_plugin(
    root: Path,
    plugin_id: str,
    kind: str,
    code: str,
    *,
    provides: dict[str, list[str]] | None = None,
    sdk_version: int = SDK_VERSION,
) -> Path:
    """Write one plugin folder: a manifest and the module it names."""
    folder = root / plugin_id
    folder.mkdir(parents=True)
    manifest: dict[str, object] = {
        "id": plugin_id,
        "name": plugin_id.title(),
        "version": "1.0.0",
        "sdk_version": sdk_version,
        "kind": kind,
        "entry": "entry.py",
    }
    if provides is not None:
        manifest["provides"] = provides
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "entry.py").write_text(code, encoding="utf-8")
    return folder


@pytest.fixture
def plugins(tmp_path: Path) -> Iterator[Path]:
    """A plugin folder that is loaded for the test and cleared afterwards."""
    root = tmp_path / "plugins"
    root.mkdir()
    yield root
    extensions.set_active_registry(None)


def _load(root: Path) -> PluginRegistry:
    """Load every plugin under ``root`` and make it the active set."""
    registry, refused = PluginRegistry.from_directory(root)
    assert refused == (), f"the loader refused plugins the test wrote: {refused}"
    extensions.set_active_registry(registry)
    return registry


FORMAT_CODE = """
import json


def run(payload):
    path = payload["path"]
    limit = payload["limit"]
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle.read().splitlines()[1:]:
            day, amount = line.split(",")
            rows.append([day, float(amount)])
    if limit is not None:
        rows = rows[:limit]
    answer = {"columns": ["day", "amount"], "rows": rows, "row_count": len(rows)}
    answer["notes"] = ["read by the plugin"]
    return answer
"""


#: A statement the build's own reader knows, for the suffix-precedence test below.
OFX_SAMPLE = """OFXHEADER:100
DATA:OFXSGML
VERSION:102

<OFX>
<BANKMSGSRSV1>
<STMTTRNRS>
<STMTRS>
<CURDEF>EGP
<BANKACCTFROM>
<ACCTID>1234567890
</BANKACCTFROM>
<BANKTRANLIST>
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261201120000
<TRNAMT>-1250.75
<FITID>TRN-001
<NAME>ايجار المكتب
</STMTTRN>
</BANKTRANLIST>
</STMTRS>
</STMTTRNRS>
</BANKMSGSRSV1>
</OFX>
"""


def test_a_format_plugin_reads_a_file_the_build_does_not_know(
    plugins: Path, tmp_path: Path
) -> None:
    """A suffix no reader claims becomes a table through the import engine.

    ``.xyz`` and not ``.ofx``: the statement reader claims ``.ofx`` since bank
    statements landed, and a built-in kind outranks a plugin (see
    ``test_a_plugin_on_a_builtin_suffix_loads_but_never_reads_it``). This test is
    about the suffix the build does *not* know, so it uses one.
    """
    _write_plugin(plugins, "xyz", "format", FORMAT_CODE, provides={"suffixes": [".xyz"]})
    _load(plugins)
    book = tmp_path / "book.xyz"
    book.write_text("day,amount\n2026-01-01,10\n2026-01-02,20\n", encoding="utf-8")

    assert detect_kind(book) == "plugin:xyz"
    request = ImportRequest(path=book, table_name="book")
    found = preview(request)
    assert found.columns == ("day", "amount")
    assert found.row_count == 2
    assert found.rows == (("2026-01-01", 10.0), ("2026-01-02", 20.0))
    assert any("xyz" in note for note in found.notes)

    connection = duckdb.connect()
    try:
        assert execute(request, connection) == 2
        counted = connection.execute('SELECT count(*) FROM "book"').fetchone()
        assert counted is not None
        assert int(counted[0]) == 2
    finally:
        connection.close()


def test_a_builtin_kind_is_never_taken_over_by_a_plugin(plugins: Path) -> None:
    """A plugin claiming a suffix this build already reads does not win."""
    _write_plugin(plugins, "greedy", "format", FORMAT_CODE, provides={"suffixes": [".csv"]})
    _load(plugins)
    assert detect_kind("anything.csv") == "csv"


def test_a_plugin_on_a_builtin_suffix_loads_but_never_reads_it(
    plugins: Path, tmp_path: Path
) -> None:
    """A plugin may claim ``.ofx``; the build's statement reader still reads it.

    The order is a decision, written down so nobody flips it by accident: a
    built-in kind wins its own suffix and a plugin answers for the suffixes the
    build does not know. The bank matching screen reads the shape the built-in
    statement reader writes, so a plugin that took ``.ofx`` over would hand that
    screen a different shape and the user would open an empty screen. No plugin
    ships with this build, so nothing loses a suffix here. Change this test only
    together with the screen that depends on the order.
    """
    _write_plugin(plugins, "ofx", "format", FORMAT_CODE, provides={"suffixes": [".ofx"]})
    registry = _load(plugins)
    # It loaded, and it does claim the suffix: the refusal is about who reads it.
    assert registry.get("ofx").plugin_id == "ofx"
    assert [manifest.plugin_id for manifest in registry.of_kind(PluginKind.FORMAT)] == ["ofx"]

    book = tmp_path / "book.ofx"
    book.write_text(OFX_SAMPLE, encoding="utf-8")

    assert detect_kind(book) == "statement"
    found = preview(ImportRequest(path=book, table_name="book"))
    assert found.kind == "statement"
    assert "read by the plugin" not in found.notes


def test_a_format_plugin_is_read_when_there_is_no_fork(
    plugins: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The route Windows takes: the preview child is a fresh interpreter.

    That child has no plugin registry, so the file came back as "صيغة غير مدعومة"
    on Windows while the same code worked on Linux, where the child inherits the
    registry through ``fork``. Removing ``os.fork`` here runs the Windows route on
    whatever machine the suite is on.
    """
    monkeypatch.delattr(os, "fork", raising=False)
    assert not hasattr(os, "fork")
    _write_plugin(plugins, "xyz", "format", FORMAT_CODE, provides={"suffixes": [".xyz"]})
    _load(plugins)
    book = tmp_path / "book.xyz"
    book.write_text("day,amount\n2026-01-01,10\n2026-01-02,20\n", encoding="utf-8")

    assert detect_kind(book) == "plugin:xyz"
    found = preview(ImportRequest(path=book, table_name="book"))
    # The kind and the note, not only the columns: the content of this file also
    # sniffs as CSV, so a child that lost the registry would still answer with the
    # same two columns - read by the wrong reader. These two say which reader ran.
    assert found.kind == "plugin:xyz"
    assert any("xyz" in note for note in found.notes), found.notes
    assert found.columns == ("day", "amount")
    assert found.row_count == 2


def test_a_crashing_format_plugin_does_not_take_the_import_down(
    plugins: Path, tmp_path: Path
) -> None:
    """A plugin that raises is a named failure; the built-in readers still work."""
    _write_plugin(
        plugins,
        "broken",
        "format",
        "def run(payload):\n    raise ZeroDivisionError('the plugin gave up')\n",
        provides={"suffixes": [".brk"]},
    )
    _load(plugins)
    book = tmp_path / "book.brk"
    book.write_text("x\n1\n", encoding="utf-8")
    with pytest.raises(PluginFailure) as refused:
        preview(ImportRequest(path=book, table_name="book"))
    assert "broken" in str(refused.value)

    plain = tmp_path / "plain.csv"
    plain.write_text("a,b\n1,2\n", encoding="utf-8")
    assert preview(ImportRequest(path=plain, table_name="plain")).row_count == 1


def test_a_plugin_that_returns_the_wrong_shape_is_refused(plugins: Path, tmp_path: Path) -> None:
    """A plugin answer is checked before it becomes a table, not after."""
    _write_plugin(
        plugins,
        "wrong",
        "format",
        "def run(payload):\n    return {'columns': 'day,amount', 'rows': []}\n",
        provides={"suffixes": [".wrong"]},
    )
    _load(plugins)
    book = tmp_path / "book.wrong"
    book.write_text("x\n1\n", encoding="utf-8")
    with pytest.raises(PluginFailure) as refused:
        preview(ImportRequest(path=book, table_name="book"))
    assert "columns" in str(refused.value)


def test_no_loaded_registry_leaves_unknown_suffixes_refused(tmp_path: Path) -> None:
    """With no plugins loaded nothing changes: an unknown format is still an error."""
    extensions.set_active_registry(None)
    with pytest.raises(ValueError, match="صيغة غير مدعومة"):
        detect_kind(tmp_path / "book.xyz")
    with pytest.raises(PluginFailure, match="no plugin registry"):
        extensions.call_format("xyz", tmp_path / "book.xyz")


def test_a_format_answer_is_plain_data() -> None:
    """The answer the import screen draws carries rows and a count, nothing live."""
    answer = FormatAnswer(columns=("a",), rows=((1,),), row_count=1, notes=("ok",))
    assert answer.columns == ("a",)
    assert answer.row_count == 1


def test_an_analyzer_plugin_returns_named_metrics(plugins: Path) -> None:
    """An analyzer plugin's numbers come back with the names it gave them."""
    _write_plugin(
        plugins,
        "spread",
        "analyzer",
        """
def run(payload):
    rows = payload["rows"]
    values = [row[1] for row in rows]
    return {"metrics": {"rows": len(values), "span": max(values) - min(values)}, "notes": ["ok"]}
""",
    )
    _load(plugins)
    answer = run_plugin_analyzer("spread", ("day", "amount"), (("a", 1), ("b", 4)))
    assert answer.metrics == {"rows": 2.0, "span": 3.0}
    assert answer.notes == ("ok",)


def test_an_analyzer_that_returns_a_string_number_is_refused(plugins: Path) -> None:
    """A metric must be a number; a string that looks like one is not accepted."""
    _write_plugin(
        plugins,
        "sloppy",
        "analyzer",
        "def run(payload):\n    return {'metrics': {'rows': '2'}}\n",
    )
    _load(plugins)
    with pytest.raises(PluginFailure, match="must be a number"):
        run_plugin_analyzer("sloppy", ("a",), ((1,),))


def test_a_domain_pack_plugin_goes_through_the_rules_loader(plugins: Path, tmp_path: Path) -> None:
    """A pack from a plugin is validated by the same loader as a shipped pack."""
    document = factories.rule_pack().model_dump(mode="json")
    written = tmp_path / "pack.json"
    written.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    _write_plugin(
        plugins,
        "vat",
        "domain_pack",
        f"""
import json


def run(payload):
    with open({str(written)!r}, encoding="utf-8") as handle:
        return json.load(handle)
""",
    )
    _load(plugins)
    pack = load_plugin_rule_pack("vat")
    assert pack.pack_id == document["pack_id"]


def test_a_domain_pack_that_is_not_a_rule_pack_is_refused(plugins: Path) -> None:
    """An incomplete pack is refused with the loader's own reasons."""
    _write_plugin(
        plugins,
        "half",
        "domain_pack",
        "def run(payload):\n    return {'pack_id': 'half'}\n",
    )
    _load(plugins)
    with pytest.raises(RulePackError):
        load_plugin_rule_pack("half")


def test_a_chart_type_plugin_maps_to_a_mark_this_build_draws(plugins: Path) -> None:
    """A plugin chart type is a name for an existing mark, plus its defaults."""
    _write_plugin(
        plugins,
        "donut",
        "chart_type",
        "def run(payload):\n"
        "    return {'name': 'donut', 'mark': 'bar', 'defaults': {'inner': 0.5}}\n",
    )
    _load(plugins)
    name, mark, defaults = resolve_chart_type("donut")
    assert (name, mark) == ("donut", MarkType.BAR)
    assert defaults == {"inner": 0.5}
    assert plugin_chart_types() == {"donut": (MarkType.BAR, {"inner": 0.5})}


def test_every_mark_type_has_a_drawer() -> None:
    """مفيش مارك في MarkType من غير رسّام.

    الاختبار ده كان بيسأل على مارك «البرنامج مايعرفوش يرسمه» وبيستخدم
    small_multiples كمثال. من v0.1.6 كل أنواع المارك ليها رسّام، فالحالة دي
    مابقتش موجودة، والحراسة بقت على الطرف التاني: أي MarkType جديد يوصل من
    غير رسّام يفشل هنا. الرفض لاسم مارك البرنامج مايعرفهوش متغطّي في
    test_a_chart_type_with_an_unknown_mark_is_refused.
    """
    from omni.viz.render import SUPPORTED_MARKS  # noqa: PLC0415 - the list is the point

    assert set(MarkType) == SUPPORTED_MARKS


def test_a_chart_type_with_an_unknown_mark_is_refused(plugins: Path) -> None:
    """A mark outside the grammar is refused and the allowed ones are listed."""
    _write_plugin(
        plugins,
        "spiral",
        "chart_type",
        "def run(payload):\n    return {'name': 'spiral', 'mark': 'spiral'}\n",
    )
    _load(plugins)
    with pytest.raises(PluginFailure) as refused:
        resolve_chart_type("spiral")
    assert "not one of" in str(refused.value)


def test_a_report_template_plugin_reaches_the_reporting_layer(plugins: Path) -> None:
    """A profession this build does not ship can come from a plugin template."""
    _write_plugin(
        plugins,
        "auditor",
        "report_template",
        """
def run(payload):
    return {
        "profession": "auditor",
        "title_ar": "تقرير مراجعة",
        "title_en": "Audit report",
        "sections_ar": ["نطاق المراجعة", "الملاحظات"],
        "sections_en": ["Scope", "Findings"],
    }
""",
    )
    _load(plugins)
    template = report_templates.get("auditor")
    assert template.title_ar == "تقرير مراجعة"
    assert report_templates.sections_for("auditor", "en") == ("Scope", "Findings")
    assert report_templates.get("accountant").title_ar == "تقرير محاسبي"
    with pytest.raises(KeyError):
        report_templates.get("nowhere")


def test_a_report_template_with_mismatched_sections_is_refused(plugins: Path) -> None:
    """Headings in two languages must line up, or the report has a hole in it."""
    _write_plugin(
        plugins,
        "uneven",
        "report_template",
        """
def run(payload):
    return {
        "profession": "uneven",
        "title_ar": "أ",
        "title_en": "A",
        "sections_ar": ["واحد", "اتنين"],
        "sections_en": ["one"],
    }
""",
    )
    _load(plugins)
    assert report_templates.plugin_templates() == {}


def test_every_extension_point_refuses_a_plugin_that_is_not_loaded(plugins: Path) -> None:
    """Calling an id that was never registered names the id rather than failing deep."""
    _load(plugins)
    for call in (
        lambda: extensions.call_analyzer("ghost", ("a",), ((1,),)),
        lambda: extensions.call_domain_pack("ghost"),
        lambda: extensions.call_chart_type("ghost"),
        lambda: extensions.call_report_template("ghost"),
    ):
        with pytest.raises(PluginFailure, match="ghost"):
            call()


def test_an_older_sdk_plugin_still_runs(plugins: Path, tmp_path: Path) -> None:
    """A plugin written against SDK 1 runs unchanged on a build that speaks 2."""
    _write_plugin(
        plugins,
        "legacy",
        "format",
        FORMAT_CODE,
        provides={"suffixes": [".leg"]},
        sdk_version=SDK_MIN_VERSION,
    )
    _load(plugins)
    book = tmp_path / "book.leg"
    book.write_text("day,amount\n2026-01-01,10\n", encoding="utf-8")
    assert detect_kind(book) == "plugin:legacy"
    assert preview(ImportRequest(path=book, table_name="book")).row_count == 1


def test_a_newer_sdk_plugin_is_refused_by_name(plugins: Path) -> None:
    """A plugin that declares a version above this build is refused, not half-run."""
    _write_plugin(
        plugins,
        "future",
        "analyzer",
        "def run(payload):\n    return {'metrics': {}}\n",
        sdk_version=SDK_VERSION + 1,
    )
    registry, refused = PluginRegistry.from_directory(plugins)
    assert len(registry) == 0
    assert refused
    assert "needs SDK" in refused[0]
    assert "future" in refused[0]


def test_the_sdk_floor_and_ceiling_are_both_declared() -> None:
    """The build names the versions it speaks, and refuses below the floor too."""
    assert SDK_MIN_VERSION < SDK_VERSION
    assert SDK_MIN_VERSION >= 1

    def manifest_at(version: int) -> PluginManifest:
        folder = Path(__file__).parent
        return PluginManifest(
            plugin_id="probe",
            name="Probe",
            version="1.0.0",
            sdk_version=version,
            kind=PluginKind.ANALYZER,
            entry="entry.py",
            directory=folder,
        )

    assert compatible(manifest_at(SDK_MIN_VERSION))
    assert compatible(manifest_at(SDK_VERSION))
    assert not compatible(manifest_at(SDK_VERSION + 1))
    assert not compatible(manifest_at(SDK_MIN_VERSION - 1))
    assert refusal(manifest_at(SDK_VERSION)) is None
    below = refusal(manifest_at(SDK_MIN_VERSION - 1))
    assert below is not None
    assert "no longer" in below
