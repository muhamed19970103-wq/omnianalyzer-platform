"""The notebook example runs, and every view works with no notebook in front of it.

Two kinds of check: the example notebook is executed twice, once cell by cell in
this process and once in a real Jupyter kernel, and the views are checked to be
plain objects that survive without IPython and escape what came out of a file.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

from omni.notebook import BatchView, ChartView, ProfileView, batch_folder, chart_file, profile_file

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "examples" / "notebook" / "omni_quickstart.ipynb"
CSV = ROOT / "examples" / "sales.csv"
PACKAGE = ROOT / "src" / "omni" / "notebook"


def _cells() -> list[dict[str, Any]]:
    return json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]


def _source(cell: dict[str, Any]) -> str:
    source = cell["source"]
    return "".join(source) if isinstance(source, list) else str(source)


def _run_cell(source: str, namespace: dict[str, Any]) -> Any:
    """Run one cell the way a notebook does: the last expression is the output."""
    tree = ast.parse(source)
    last: ast.Expression | None = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = ast.Expression(tree.body.pop().value)
    exec(compile(tree, "<cell>", "exec"), namespace)  # noqa: S102
    if last is None:
        return None
    return eval(compile(last, "<cell>", "eval"), namespace)  # noqa: S307


def test_the_example_notebook_is_a_valid_nbformat_4_file() -> None:
    """The file is a notebook, not a JSON file that looks like one."""
    data = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    assert data["nbformat"] == 4
    assert data["nbformat_minor"] >= 5
    assert data["metadata"]["kernelspec"]["name"] == "python3"
    cells = data["cells"]
    assert len(cells) >= 10
    assert {cell["cell_type"] for cell in cells} == {"markdown", "code"}
    code = [cell for cell in cells if cell["cell_type"] == "code"]
    assert all(cell["outputs"] == [] and cell["execution_count"] is None for cell in code)


def test_no_cell_needs_a_notebook_front_end() -> None:
    """No magics, no shell escapes: every cell is plain Python."""
    magic = re.compile(r"^\s*[%!]", re.MULTILINE)
    for index, cell in enumerate(_cells()):
        source = _source(cell)
        assert not magic.search(source), f"cell {index} uses a magic or a shell escape"
        if cell["cell_type"] == "code":
            ast.parse(source)


def test_every_code_cell_runs_headless_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole notebook runs in one namespace, with no kernel and no IPython."""
    monkeypatch.chdir(ROOT)
    namespace: dict[str, Any] = {}
    values: list[Any] = []
    for cell in _cells():
        if cell["cell_type"] != "code":
            continue
        values.append(_run_cell(_source(cell), namespace))
    assert values[0] is True
    assert isinstance(namespace["view"], ProfileView)
    assert isinstance(namespace["chart"], ChartView)
    assert isinstance(namespace["batch"], BatchView)
    assert namespace["view"].profile.rows == 5
    assert namespace["batch"].result.failed == 1
    assert isinstance(values[-1], tuple)


def test_profile_view_html_escapes_a_hostile_column_name(tmp_path: Path) -> None:
    """A column name is file content, so it is escaped before it becomes HTML."""
    hostile = tmp_path / "hostile.csv"
    hostile.write_text("<script>alert(1)</script>,v\n1,2\n", encoding="utf-8")
    view = profile_file(hostile)
    rendered = view._repr_html_()
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert rendered.startswith('<table class="omni" dir="rtl">')
    assert view.to_dict()["profiles"][0]["name"] == "<script>alert(1)</script>"


def test_profile_view_str_is_plain_text_carrying_the_file_hash() -> None:
    """The text form names the file, its digest and one line per column."""
    view = profile_file(CSV)
    text = str(view)
    assert "<" not in text
    assert view.sha256[:12] in text
    assert f"rows={view.profile.rows}" in text
    assert text.count("\n") == view.profile.columns


def test_chart_view_embeds_the_png_it_wrote_and_hashes_its_bytes(tmp_path: Path) -> None:
    """The embedded picture is the file, and the hash is of those same bytes."""
    out = tmp_path / "chart.png"
    view = chart_file(CSV, x="region", y="qty", out=out, title_ar="الكمية", title_en="Quantity")
    written = out.read_bytes()
    assert view.sha256 == hashlib.sha256(written).hexdigest()
    assert view.to_dict()["dataset_hash"] == profile_file(CSV).sha256
    rendered = view._repr_html_()
    assert rendered.startswith("<img alt=")
    assert "data:image/png;base64," in rendered
    assert str(view).startswith(str(out))


def test_batch_view_lists_failures_first_and_keeps_all_of_them(tmp_path: Path) -> None:
    """The table leads with what went wrong; ``to_dict`` keeps every file in order."""
    for index in range(30):
        (tmp_path / f"f{index:02d}.csv").write_text("a\n1\n", encoding="utf-8")
    for index in (3, 27):
        (tmp_path / f"f{index:02d}.csv").write_bytes(b"")
    view = batch_folder(tmp_path, workers=3)
    assert view.result.failed == 2
    data = view.to_dict()
    assert data["files"] == 30
    names = [item["name"] for item in data["outcomes"]]
    assert names == sorted(names)
    rendered = view._repr_html_()
    assert rendered.index("f03.csv") < rendered.index("f00.csv")
    assert "معروض 25" in rendered
    assert "2 فاشل" in rendered


def test_the_package_imports_no_notebook_library() -> None:
    """Nothing in ``omni.notebook`` imports IPython, nbformat, nbclient or Jupyter."""
    forbidden = ("IPython", "nbformat", "nbclient", "ipykernel", "jupyter")
    files = sorted(PACKAGE.glob("*.py"))
    assert files
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert not name.startswith(forbidden), f"{path.name} imports {name}"


def test_the_notebook_runs_in_a_real_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    """Executed by a Jupyter kernel, every cell finishes and the notebook shows HTML.

    على ويندوز بايثون بيشتغل بـ``ProactorEventLoop`` افتراضيًا، والـloop ده مفيهوش
    ``add_reader`` اللي ``zmq.asyncio`` محتاجه. المكتبة بتتعامل مع الحالة دي بنفسها:
    ``zmq/asyncio.py`` بيسجّل خيط selector من tornado وبيشتغل عادي. بس **بتقول ده
    بتحذير**، و``filterwarnings = error`` في إعداداتنا بيحوّل التحذير لاستثناء،
    فالتست كان بيقع على ويندوز بسبب إعداد عندنا مش بسبب عيب في الكيرنل.

    التحذير ده **بعينه** هو اللي بيتجاهل هنا، بنفس اللي في
    ``src/omni/readers/isolate.py``: مش كاتم تحذيرات، ولا بيغيّر الـevent loop
    العالمي للعملية كلها. وعلى لينكس التحذير مش بيطلع أصلاً، فالفلتر ساكت.

    والكيرنل لو مات بجد الاختبار لسه بيفشل: مفيش ``execute_result`` ولا HTML،
    وأول تأكيد تحت بيقول كده.
    """
    nbformat = pytest.importorskip("nbformat")
    nbclient = pytest.importorskip("nbclient")
    monkeypatch.chdir(ROOT)
    notebook = nbformat.read(str(NOTEBOOK), as_version=4)
    client = nbclient.NotebookClient(
        notebook, timeout=180, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}}
    )
    with warnings.catch_warnings():
        # الرسالة مكتوبة بالبادئة اللي pyzmq بيبعتها بيها، مش بنص كامل: لو
        # المكتبة غيّرت آخر الجملة، الفلتر يفضل شغال.
        warnings.filterwarnings(
            "ignore",
            message="Proactor event loop does not implement add_reader",
            category=RuntimeWarning,
        )
        executed = client.execute()
    errors = [
        output
        for cell in executed.cells
        for output in cell.get("outputs", [])
        if output.get("output_type") == "error"
    ]
    assert not errors, errors
    rendered = [
        output
        for cell in executed.cells
        for output in cell.get("outputs", [])
        if output.get("output_type") == "execute_result"
    ]
    assert any("text/html" in output["data"] for output in rendered)
