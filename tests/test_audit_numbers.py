"""Every number on every screen has to answer one question: who computed it?

The same defect came back three times in one day (the dashboards screen, a KPI
card, the sidebar's account counts): a figure drawn from the design, read as a
figure about the reader's data. Then the connections and licence screens turned
up with a licence issued to a company that is not the reader's, in files nothing
imported at all, where a walk over the tabs could never see them.

So there are two passes here. The first walks every tab of a real window twice,
with no rows and with a real file loaded. The second reads the source, so a screen
that is not a tab cannot hide its sample data.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]


def _module() -> Any:
    """The sweep script, loaded as a module so the test runs the same code."""
    path = ROOT / "scripts" / "audit_numbers.py"
    spec = importlib.util.spec_from_file_location("audit_numbers", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_no_screen_shows_a_number_nobody_computed() -> None:
    """The tab walk is clean: nothing invented, nothing unaccounted for.

    The walk opens the real window, so it needs the GUI toolkit. Without it the
    sweep cannot see a screen at all, and a red test would say "the screens are
    wrong" when the truth is "there is no screen here": skipped, with the reason.
    """
    pytest.importorskip("PySide6", reason="the tab walk opens the real window")
    report = _module().audit(ROOT)
    invented = [(row["screen"], row["widget"], row["text"]) for row in report["invented"]]
    unaccounted = [(row["screen"], row["widget"], row["text"]) for row in report["unaccounted"]]
    assert invented == []
    assert unaccounted == []
    assert report["numbers"] > 0


def test_no_sample_data_is_left_inside_the_package() -> None:
    """No file under src/ carries a company name, a licence, seats or a row count."""
    pytest.importorskip("PySide6", reason="audit() walks the window before the source pass")
    report = _module().audit(ROOT)
    offenders = [
        (row["file"], row["line"], row["kind"], row["text"]) for row in report["package_findings"]
    ]
    assert offenders == []


def test_the_source_pass_sees_what_the_tab_walk_cannot() -> None:
    """The reference screens are not tabs, and the sweep still reports their data."""
    pytest.importorskip("PySide6", reason="audit() walks the window before the source pass")
    report = _module().audit(ROOT)
    files = {row["file"] for row in report["unwired_findings"]}
    assert "design/reference/widgets/license.py" in files
    assert any(row["kind"] == "company" for row in report["unwired_findings"])
