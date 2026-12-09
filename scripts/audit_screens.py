"""Audit every screen for a figure that did not come from the engine.

A screen can invent a number in two ways, so the audit has two passes.

``literals``
    A figure typed into the source and handed to a widget. This is the defect
    the audit exists for: four cards on the dashboards screen carried a profit
    (``11,479,303.75``) and a matching gap (``12,450.00``) written in the code,
    and a model that refused every query filled all four with the same numbers.
    An f-string is skipped: its figure is computed, not typed.

``runtime``
    The screens are built over a table whose every query fails, then each one
    is opened and read. A card that still shows a *formatted* measure (a
    thousands-separated number, a decimal, a percentage, a duration) is showing
    something it did not get from the table. Plain counts are left alone: the
    row count comes from the table without a query.

``--root`` picks the package to read, ``--report`` writes the JSON report, and
``--baseline`` names the file of exceptions that are true statements rather
than measurements (a keyboard shortcut, a default port). The report is what the
suite asserts on, so a figure typed into a screen fails a test, not a review.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

#: The calls that put text in front of a reader, with the string they were given.
FIGURE_CALL = re.compile(
    r"\b(set_value|setText|setToolTip|setPlaceholderText|QLabel|Kpi|KpiCard)\("
    r"\s*(f?)\"([^\"]*)\""
)

#: Escape sequences carry digits that are not figures (``"\u2039"``).
ESCAPE = re.compile(r"\\u[0-9A-Fa-f]{4}|\\x[0-9A-Fa-f]{2}|\\[nrt]")

#: A formatted measure: what a number looks like once a screen has dressed it up.
MEASURE = re.compile(
    r"\d{1,3}(?:,\d{3})+"          # 11,479,303
    r"|\d+\.\d+"                   # 0.18, 4.2
    r"|\d+\s?%"                    # 18%
    r"|\d+\s?(?:ث|ms|مللي)"        # 0.18ث, 180 مللي
)


def _offending_literals(root: Path, allowed: dict[str, str]) -> list[dict[str, Any]]:
    """Every figure typed into a widget call under ``root``, minus the allowed ones."""
    found: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            for match in FIGURE_CALL.finditer(line):
                call, is_f, argument = match.groups()
                if is_f:
                    continue
                shown = ESCAPE.sub("", argument).strip()
                if not any(character.isdigit() for character in shown):
                    continue
                if shown in allowed:
                    continue
                found.append(
                    {"file": str(path), "line": number, "call": call, "text": shown}
                )
    return found


def _refusing_window() -> tuple[Any, Any]:
    """A window over a table that refuses every query."""
    import duckdb
    import pandas as pd
    from PySide6.QtWidgets import QApplication

    from omni.ui.app import main_window
    from omni.ui.grid import DuckTableModel

    class RefusingModel(DuckTableModel):
        """Every query fails, the way a lost connection does."""

        def query(self, sql: str, params: Any = None) -> list[tuple[Any, ...]]:
            raise RuntimeError(f"query refused: {sql} {params}")

        def totals(self) -> dict[str, Any]:
            """The footer's totals come from the same dead connection."""
            raise RuntimeError("totals refused")

    application = QApplication.instance() or QApplication([])
    frame = pd.DataFrame({"القيد": ["J1", "J2"], "المدين": [100.0, 50.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    window = main_window(RefusingModel(connection, "src"), dataset_label="قيود", with_shell=True)
    window.resize(1440, 900)
    window.show()
    application.processEvents()
    return application, window


def _offending_runtime(allowed: dict[str, str]) -> list[dict[str, Any]]:
    """Every formatted measure still on a screen whose queries all fail."""
    from PySide6.QtWidgets import QLabel

    found: list[dict[str, Any]] = []
    try:
        application, window = _refusing_window()
    except Exception as error:  # a window that cannot even build is a finding of its own
        return [{"screen": "<build>", "text": f"{type(error).__name__}: {error}"}]
    tabs = getattr(window, "tabs", None)
    if tabs is None:
        return [{"screen": "<window>", "text": "the window has no tab strip"}]
    for index in range(tabs.count()):
        tabs.setCurrentIndex(index)
        application.processEvents()
        screen = tabs.widget(index)
        name = tabs.tabText(index)
        for label in screen.findChildren(QLabel):
            shown = label.text().strip()
            if shown in allowed or not MEASURE.search(shown):
                continue
            found.append({"screen": name, "widget": label.objectName(), "text": shown})
    window.close()
    return found


def audit(root: Path, baseline: Path) -> dict[str, Any]:
    """Run both passes and hand back the report the suite asserts on."""
    allowed: dict[str, str] = {}
    if baseline.is_file():
        payload = json.loads(baseline.read_text(encoding="utf-8"))
        allowed = {item["text"]: item["reason"] for item in payload.get("allowed", [])}
    literals = _offending_literals(root, allowed)
    runtime = _offending_runtime(allowed)
    return {
        "root": str(root),
        "baseline": str(baseline),
        "allowed": allowed,
        "literals": literals,
        "runtime": runtime,
        "clean": not literals and not runtime,
    }


def _import_from(root: Path) -> None:
    """Let ``--root`` name the tree the screens are imported from.

    Running the audit on a checkout must read that checkout's package, not
    whichever copy happens to be installed in the environment.
    """
    package = root.resolve().parent.parent
    if (package / "omni").is_dir() and str(package) not in sys.path:
        sys.path.insert(0, str(package))


def main(argv: list[str] | None = None) -> int:
    """Run the audit, write the report, and exit non-zero when it found a figure."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default="src/omni/ui", help="the package to read")
    parser.add_argument("--report", default="", help="where to write the JSON report")
    parser.add_argument(
        "--baseline",
        default=str(Path(__file__).with_name("screen-audit-baseline.json")),
        help="the exceptions that are true statements, not measurements",
    )
    arguments = parser.parse_args(argv)
    _import_from(Path(arguments.root))
    report = audit(Path(arguments.root), Path(arguments.baseline))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if arguments.report:
        Path(arguments.report).write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
