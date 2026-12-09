"""Capture the shell as images: three themes, the screens a person is shown.

Run with ``python scripts/capture_shell.py <output-dir>``. Every image is a real
grab of a real widget, taken offscreen, so what a screenshot shows is what the
application draws and not a mock-up of it.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import duckdb
import pandas as pd

from omni.samples import open_demo_project
from omni.samples import payloads as sample_payloads
from omni.templates import as_payload as template_payloads
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel

#: The two modes the screens can draw. The high-contrast palette ships as
#: tokens but no component can paint it yet, so it is not captured.
THEMES = ("light", "dark")


def _model() -> DuckTableModel:
    frame = pd.DataFrame(
        {
            "الشهر": ["يناير", "فبراير", "مارس"],
            "الحساب": ["حساب 101", "حساب 102", "حساب 103"],
            "المبلغ": [12000.0, 84500.5, -3200.0],
            "المستند": ["INV-1001", "INV-1002", "INV-1003"],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


def capture(out: Path) -> list[Path]:
    """Grab the shell's screens in every theme and return what was written."""
    out.mkdir(parents=True, exist_ok=True)
    create_app([])
    written: list[Path] = []
    demo = open_demo_project(tempfile.mkdtemp(prefix="omni-shots-"), "ledger-sample")
    for theme in THEMES:
        window = main_window(
            _model(),
            dataset_label="دفتر أستاذ تجريبي",
            theme_name=theme,
            templates=template_payloads(),
            samples=sample_payloads(),
            demo=demo,
        )
        window.resize(1440, 900)
        window.show()
        window.repaint()
        target = out / f"shell-home-{theme}.png"
        window.grab().save(str(target))
        written.append(target)
        if window.shell is not None:
            palette = window.shell.open_palette()
            palette.repaint()
            target = out / f"shell-palette-{theme}.png"
            palette.grab().save(str(target))
            written.append(target)
            window.shell.notify("انتهى استيراد: src • 36 صفًا", tone="success")
            if window.shell.notifications is not None:
                window.shell.notifications.repaint()
                target = out / f"shell-notifications-{theme}.png"
                window.shell.notifications.grab().save(str(target))
                written.append(target)
        window.close()
    return written


if __name__ == "__main__":
    directory = Path(sys.argv[1] if len(sys.argv) > 1 else "/downloads/13b9")
    for path in capture(directory):
        print(path, path.stat().st_size)
