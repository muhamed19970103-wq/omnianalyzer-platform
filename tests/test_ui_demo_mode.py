"""Demo mode on screen: the banner is there, it says demo, and there is one of it."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.commercial.demo import begin_session, detect_session
from omni.samples import open_demo_project
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel


def model() -> DuckTableModel:
    """A small dataset, enough for a window with a shell."""
    frame = pd.DataFrame({"finding": ["نقص مستندات"], "amount": [1200.5]})
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


def session(tmp_path: Path):
    """A recorded demonstration of one sample project."""
    return begin_session(
        tmp_path, project_id="ledger-sample", project_name="دفتر نموذجي", files=["ledger.csv"]
    )


def test_a_window_without_a_demo_carries_no_banner() -> None:
    window = main_window(model(), dataset_label="بيانات")
    assert window.shell is not None
    assert window.shell.demo is None
    assert window.shell.demo_banner is None
    window.close()


def test_a_demo_puts_one_banner_in_the_shell_toolbar(tmp_path: Path) -> None:
    demo = session(tmp_path)
    window = main_window(model(), dataset_label="بيانات", demo=demo)
    assert window.shell is not None
    banner = window.shell.demo_banner
    assert banner is not None
    assert banner.text() == t("shell.demo.banner")
    assert banner.objectName() == "demoBanner"
    assert window.shell.toolbar is not None
    assert window.shell.toolbar.findChild(type(banner), "demoBanner") is banner
    window.close()


def test_the_banner_names_the_project_it_demonstrates(tmp_path: Path) -> None:
    demo = session(tmp_path)
    window = main_window(model(), dataset_label="بيانات", demo=demo)
    assert window.shell is not None
    banner = window.shell.demo_banner
    assert banner is not None
    assert banner.toolTip() == t("shell.demo.project", name="دفتر نموذجي")
    window.close()


def test_asking_twice_leaves_one_banner(tmp_path: Path) -> None:
    demo = session(tmp_path)
    window = main_window(model(), dataset_label="بيانات", demo=demo)
    assert window.shell is not None
    first = window.shell.set_demo(demo)
    second = window.shell.set_demo(demo)
    assert first is second
    assert window.shell.toolbar is not None
    assert len(window.shell.toolbar.findChildren(type(first), "demoBanner")) == 1
    window.close()


def test_a_demo_project_is_written_and_recorded(tmp_path: Path) -> None:
    demo = open_demo_project(tmp_path, "ledger-sample")
    assert demo.marker.is_file()
    assert demo.files, "the demonstration must say which files it wrote"
    for name in demo.files:
        assert (demo.root / name).is_file()
    found = detect_session(demo.root)
    assert found is not None
    assert found.project_id == demo.project_id
