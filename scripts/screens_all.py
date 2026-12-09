"""One image per tab, taken offscreen: the interface exactly as it draws itself.

Run it with one argument, the folder the images go to::

    python scripts/screens_all.py /downloads/screens

It sets ``QT_QPA_PLATFORM=offscreen`` itself, so it works on a machine with no
display and inside a headless session, and every image is a real ``grab()`` of
the real window rather than a mock-up. That is what makes it usable when the
window manager cannot show a window: the pixels still come from the widget tree.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import duckdb
from ui_screens import sample_frame, sample_graph

from omni.samples import open_demo_project
from omni.samples import payloads as sample_payloads
from omni.templates import as_payload as template_payloads
from omni.ui.app import apply_theme, create_app, main_window
from omni.ui.grid import DuckTableModel


def _model(frame: object) -> DuckTableModel:
    """A model over the same rows the designer is given, so both agree."""
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


def _file_name(index: int, title: str) -> str:
    """A stable, ASCII-safe name for one tab's image."""
    kept = "".join(character if character.isalnum() else "-" for character in title)
    kept = "-".join(part for part in kept.split("-") if part)[:40]
    return f"tab{index}-{kept or 'screen'}.png"


def capture(directory: Path, theme: str = "light") -> list[Path]:
    """Grab every tab of the shell and return the files written."""
    directory.mkdir(parents=True, exist_ok=True)
    app = create_app([])
    apply_theme(app, theme)
    frame = sample_frame()
    demo = open_demo_project(tempfile.mkdtemp(prefix="omni-shots-"), "ledger-sample")
    window = main_window(
        _model(frame),
        dataset_label="دفتر أستاذ تجريبي",
        theme_name=theme,
        graph=sample_graph(),
        frame=frame,
        templates=template_payloads(),
        samples=sample_payloads(),
        demo=demo,
    )
    window.resize(1440, 900)
    window.show()
    app.processEvents()

    written: list[Path] = []
    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        app.processEvents()
        window.repaint()
        app.processEvents()
        target = directory / _file_name(index, window.tabs.tabText(index))
        window.grab().save(str(target))
        print(index, window.tabs.tabText(index), target, target.stat().st_size)
        written.append(target)
    window.close()
    return written


if __name__ == "__main__":
    where = Path(sys.argv[1] if len(sys.argv) > 1 else "/downloads/screens")
    for path in capture(where):
        print(path, path.stat().st_size)
