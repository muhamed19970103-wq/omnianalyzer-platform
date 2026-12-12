"""Every number on every screen, and who computes it.

The same defect came back three times in one day: the dashboards screen carried
figures nothing computed, a KPI card read 0 for a check that never ran, and the
sidebar showed the design's own 58, 41 and 17 beside the account groups. Each was
found by eye, one screen at a time. This walks every screen twice, with no data
and with a table loaded, and asks one question of every digit it can see: who
computed this?

A number on a screen with no data at all is invented by definition: there is
nothing to count. Those are reported as ``invented``. A number that matches a
value in the token file is a design number and is reported as ``token``. Anything
else has to be named in SOURCES below, which says which computation puts it
there; an unnamed number is reported as ``unaccounted`` and is a defect.

Usage:
    python scripts/audit_numbers.py --root . --report /tmp/numbers.json
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

DIGITS = re.compile(r"\d[\d.,:/]*")

#: Who computes a number, by the object name of the widget that shows it. Every
#: entry names a real computation; a number that is not here is unaccounted.
SOURCES: dict[str, str] = {
    "KpiValue": "the shell's KPI strip: a count or a measure the open table computed",
    "CardValue": "a dashboard card, computed from the open table's own column",
    "StatusBar": "the status line: rows read, or the elapsed time of the last read",
    "rowCountLabel": "the grid's row count, from the table's own rows",
    "reviewersTable": (
        "the reviewers screen: the ids and names read from config/reviewers.json, "
        "which the program ships and the reader edits; no dataset is involved"
    ),
    "CardSub": "a screen's own sentence about the open table: counts, findings, links",
    "FooterText": "the pager: which rows of the open table are on screen",
    "FooterPage": "the pager: the page number, which starts at one",
    "ProjectChip": "the project bar: the open table's own row count and column count",
    "SourceCaption": (
        "the name of the source chosen in a linked-comparison box: the file's own name, "
        "or the table's place in the project's list. A name, not a count of anything"
    ),
    "cardRange": (
        "the line under the grid: which of the table's own rows are on screen, from "
        "the model's row count and the first and last row the view reports"
    ),
}


def _texts(root: Any) -> list[tuple[str, str, str, str]]:
    """Every visible text under a widget: (object name, class name, text, source).

    ``source`` is the computation the widget declares for its number, when it
    declares one. A badge that says «٥ صف» carries ``len(rows)``; a number typed
    into a label carries nothing, and nothing is what keeps it red.
    """
    from PySide6.QtWidgets import (
        QAbstractButton,
        QLabel,
        QTableWidget,
        QTreeWidget,
    )

    found: list[tuple[str, str, str, str]] = []

    def declared(widget: Any) -> str:
        return str(widget.property("numberSource") or "")

    for widget in root.findChildren(QLabel) + root.findChildren(QAbstractButton):
        if widget.isVisible():
            found.append(
                (widget.objectName(), type(widget).__name__, widget.text(), declared(widget))
            )
    for table in root.findChildren(QTableWidget):
        if not table.isVisible():
            continue
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                item = table.item(row, column)
                if item is not None and item.text():
                    found.append((table.objectName(), "QTableWidgetItem", item.text(), ""))
    for tree in root.findChildren(QTreeWidget):
        if not tree.isVisible():
            continue
        for index in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(index)
            for column in range(tree.columnCount()):
                if item.text(column):
                    found.append((tree.objectName(), "QTreeWidgetItem", item.text(column), ""))
    return found


def _token_numbers(root: Path) -> set[str]:
    """Every number the design file itself carries, as the design's own figures."""
    numbers: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, (int, float)):
            numbers.add(str(node))
            numbers.add(str(int(node)) if float(node).is_integer() else str(node))
        elif isinstance(node, str):
            numbers.update(DIGITS.findall(node))

    for path in sorted((root / "tokens").glob("*.json")):
        walk(json.loads(path.read_text(encoding="utf-8")))
    return numbers


ORDINAL = re.compile(r"^\s*\d+\s*[.)]")


def _verdict(object_name: str, text: str, tokens: set[str], state: str, source: str = "") -> str:
    """Who computed this number: a token, a named source, or nobody.

    A widget that declares its computation is accounted for by the declaration,
    whatever it is called and whatever the words around the number say. That is
    the only way a badge can pass: by naming the count it shows.
    """
    if ORDINAL.match(text) or object_name == "StepLabel":
        # A step's own number is the order of the steps, not a figure about data.
        return "label"
    if source.strip():
        return "accounted"
    if object_name in SOURCES:
        return "accounted"
    if state == "empty":
        # Nothing is loaded, so nothing can be counted: a figure here is drawn
        # from the design, not from data.
        return "invented"
    digits = DIGITS.findall(text)
    if digits and all(item.strip(".,:") in tokens for item in digits):
        return "token"
    return "unaccounted"


def _window(root: Path, *, loaded: bool) -> Any:
    """A real window, with or without a table in front of it."""
    sys.path.insert(0, str(root / "src"))
    import duckdb

    from omni.samples import payloads as sample_payloads
    from omni.templates import as_payload as template_payloads
    from omni.ui.app import create_app, main_window
    from omni.ui.grid import DuckTableModel

    create_app([])
    connection = duckdb.connect()
    # A table with no rows at all: the empty pass has to be empty, or every
    # figure it shows is a figure about the probe's own one row.
    connection.execute("CREATE TABLE src AS SELECT * FROM (VALUES (1, 'أ')) t(id, name) LIMIT 0")
    window = main_window(
        DuckTableModel(connection, "src"),
        dataset_label="",
        with_shell=True,
        templates=template_payloads(),
        samples=sample_payloads(),
    )
    window.resize(1400, 900)
    if loaded:
        window.shell.load_path(root / "examples" / "sales.csv")
        window.shell.wait_for_load()
    window.show()
    return window


#: What a string that reads as data looks like: a company, a licence, seats, a
#: date, a row count, a file name, a machine fingerprint.
DATA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("company", re.compile(r"شركة\s+[\w\u0600-\u06FF]+")),
    ("licence_id", re.compile(r"\b[A-Z0-9]{4}(?:-[A-Z0-9]{4}){2,}\b")),
    ("fingerprint", re.compile(r"\b[A-F0-9]{4}(?:-[A-F0-9]{4}){3}\b")),
    ("seats", re.compile(r"\b\d+\s*/\s*\d+\b")),
    ("date", re.compile(r"\b\d{2}/\d{2}/\d{4}\b")),
    ("row_count", re.compile(r"\b\d{1,3}(?:,\d{3})+\b")),
    ("file_name", re.compile(r"[\w\u0600-\u06FF.-]+\.(?:zip|pdf|xlsx|csv|lic|json)\b")),
)


#: Data-shaped strings that are not data: an output file name the program writes
#: itself, named here with the reason so the sweep stays strict everywhere else.
ALLOWED: dict[tuple[str, str], str] = {
    (
        "src/omni/ui/views/dashboards.py",
        "dashboards-export.csv",
    ): "the name this screen writes its own export to, not a document it read",
}


def _docstrings(tree: Any) -> set[int]:
    """The line numbers of every docstring, which talk about data without being it."""
    lines: set[int] = set()
    for node in [tree, *ast.walk(tree)]:
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            lines.add(first.value.lineno)
    return lines


def _imported_names(root: Path) -> set[str]:
    """Every module name any file under src/ imports, so an orphan can be spotted."""
    names: set[str] = set()
    for path in sorted((root / "src").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # a file that does not parse is not an import source
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
                names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def static_report(root: Path) -> dict[str, Any]:
    """Every screen file nothing imports, and every data-shaped string in it.

    The tab walk cannot see a screen that is not a tab. The connections and
    licence screens were exactly that: a licence issued to another company, seat
    counts and a support pack name, in files no import reached. This reads the
    source instead of the screen, so an unwired module cannot hide its sample data.
    """
    imported = _imported_names(root)
    findings: list[dict[str, Any]] = []
    orphans: list[str] = []
    for folder in ("src/omni/ui", "design/reference"):
        for path in sorted((root / folder).rglob("*.py")):
            if path.name == "__init__.py" or "tests" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            module = (
                path.relative_to(root / "src").with_suffix("").as_posix().replace("/", ".")
                if folder.startswith("src")
                else ""
            )
            wired = bool(module) and module in imported
            if module and not wired:
                orphans.append(module)
            docstrings = _docstrings(tree)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                if node.lineno in docstrings:
                    continue
                for kind, pattern in DATA_PATTERNS:
                    if (path.relative_to(root).as_posix(), node.value.strip()) in ALLOWED:
                        break
                    if pattern.search(node.value):
                        findings.append(
                            {
                                "file": path.relative_to(root).as_posix(),
                                "line": node.lineno,
                                "kind": kind,
                                "wired": wired,
                                "text": node.value.strip()[:120],
                            }
                        )
                        break
    unwired = [item for item in findings if not item["wired"]]
    # A reference screen outside src/ may keep the design's sample data: that is
    # what it is for. Sample data inside src/ is the defect this sweep is for.
    in_package = [item for item in unwired if item["file"].startswith("src/")]
    return {
        "orphan_modules": orphans,
        "findings": findings,
        "unwired_findings": unwired,
        "package_findings": in_package,
    }


def audit(root: Path) -> dict[str, Any]:
    """Walk the window empty and loaded, and hand back every number it shows."""
    from PySide6.QtWidgets import QApplication

    tokens = _token_numbers(root)
    rows: list[dict[str, str]] = []
    for state in ("empty", "loaded"):
        window = _window(root, loaded=state == "loaded")
        application = QApplication.instance()
        if application is not None:
            application.processEvents()
        tabs = window.tabs
        for index in range(tabs.count()):
            tabs.setCurrentIndex(index)
            if application is not None:
                application.processEvents()
            screen = tabs.tabText(index)
            for object_name, kind, text, source in _texts(window):
                if not DIGITS.search(text):
                    continue
                rows.append(
                    {
                        "state": state,
                        "screen": screen,
                        "widget": object_name or kind,
                        "text": text.strip(),
                        "numbers": " ".join(DIGITS.findall(text)),
                        "verdict": _verdict(object_name, text, tokens, state, source),
                    }
                )
        window.close()
    invented = [row for row in rows if row["verdict"] == "invented"]
    unaccounted = [row for row in rows if row["verdict"] == "unaccounted"]
    static = static_report(root)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    return {
        "clean": not invented and not unaccounted and not static["package_findings"],
        "numbers": len(rows),
        "verdicts": dict(sorted(counts.items())),
        "orphan_modules": static["orphan_modules"],
        "unwired_findings": static["unwired_findings"],
        "package_findings": static["package_findings"],
        "invented": invented,
        "unaccounted": unaccounted,
        "all": rows,
    }


def main() -> int:
    """Run the sweep and write its report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="the project root")
    parser.add_argument("--report", default="", help="where to write the JSON report")
    arguments = parser.parse_args()
    root = Path(arguments.root).resolve()
    report = audit(root)
    if arguments.report:
        Path(arguments.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        json.dumps(
            {key: report[key] for key in ("clean", "numbers", "verdicts")}, ensure_ascii=False
        )
    )
    for row in report["invented"][:40]:
        print("invented   ", row["state"], "|", row["screen"], "|", row["widget"], "|", row["text"])
    for row in report["unaccounted"][:40]:
        print("unaccounted", row["state"], "|", row["screen"], "|", row["widget"], "|", row["text"])
    for row in report["package_findings"][:40]:
        print("in package", row["file"], ":", row["line"], "|", row["kind"], "|", row["text"])
    print(f"reference findings (outside the package, expected): {len(report['unwired_findings'])}")
    print("orphan modules:", ", ".join(report["orphan_modules"]) or "none")
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
