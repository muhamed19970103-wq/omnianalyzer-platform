"""The import screen says which sheet and which encoding it will read."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import openpyxl
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.imports.service import ImportRequest, preview
from omni.ui.app import create_app
from omni.ui.shell.import_screen import ImportScreen


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


def three_sheets(path: Path) -> Path:
    """A workbook with three named sheets, the shape a real file has."""
    workbook = openpyxl.Workbook()
    workbook.active.title = "يناير"
    workbook.active.append(["الشهر", "المبيعات"])
    workbook.active.append(["يناير", 10])
    for name, value in (("فبراير", 20), ("مارس", 30)):
        sheet = workbook.create_sheet(name)
        sheet.append(["الشهر", "المبيعات"])
        sheet.append([name, value])
    workbook.save(path)
    return path


def previewer(path: str, sheet: str | None = None) -> dict[str, Any]:
    """The same callable the window hands the screen."""
    return preview(ImportRequest(Path(path), "t", sheet=sheet)).as_dict()


def test_sheet_chooser_lists_every_sheet_and_repreviews(tmp_path: Path) -> None:
    """The chooser offers all three sheets, and picking one reads that one."""
    path = three_sheets(tmp_path / "s.xlsx")
    screen = ImportScreen(previewer)
    screen.path_field.setText(str(path))
    first = screen.request_preview()
    assert first is not None
    assert not screen.sheet_box.isHidden()
    assert [screen.sheet_box.itemText(i) for i in range(screen.sheet_box.count())] == [
        "يناير",
        "فبراير",
        "مارس",
    ]
    assert screen.sheet_box.currentText() == "يناير"
    screen.sheet_box.setCurrentText("مارس")
    assert screen.preview is not None
    assert screen.preview["sheet"] == "مارس"
    assert screen.preview["rows"][0] == ["مارس", 30]
    assert screen.chosen_sheet() == "مارس"


def test_a_single_sheet_file_hides_the_chooser(tmp_path: Path) -> None:
    """A CSV has no sheets, so the chooser stays out of the way."""
    path = tmp_path / "q.csv"
    path.write_text("الاسم,المبلغ\nأحمد,1200\n", encoding="utf-8")
    screen = ImportScreen(previewer)
    screen.path_field.setText(str(path))
    screen.request_preview()
    assert screen.sheet_box.isHidden()
    assert screen.chosen_sheet() is None


def test_the_encoding_is_named_on_screen(tmp_path: Path) -> None:
    """A cp1256 file says so, and its Arabic shows unbroken."""
    path = tmp_path / "q.csv"
    path.write_bytes("الاسم,المبلغ\nأحمد,1200\n".replace("\n", "\r\n").encode("cp1256"))
    screen = ImportScreen(previewer)
    screen.path_field.setText(str(path))
    screen.request_preview()
    assert "cp1256" in screen.notes.text()
    assert screen.table.horizontalHeaderItem(0).text() == "الاسم"
    assert screen.table.item(0, 0).text() == "أحمد"
