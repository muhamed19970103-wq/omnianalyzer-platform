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


def test_a_declared_computation_accounts_for_the_number() -> None:
    """A badge that names its count passes; the same text without a name does not.

    The badge «٥ صف» is `len(rows)` at the moment it is drawn. What makes it
    accounted for is the declaration, not the word «صف»: a hand-written «٥ صف»
    in a label is still a number nobody computed.
    """
    module = _module()

    assert module._verdict("Badge", "٥ صف", set(), "loaded", "len(rows)") == "accounted"
    assert module._verdict("Badge", "٤ عمود", set(), "loaded", "len(columns)") == "accounted"
    assert module._verdict("Badge", "٥ صف", set(), "loaded", "") == "unaccounted"
    assert module._verdict("QLabel", "٥ صفوف مطابقة", set(), "loaded", "") == "unaccounted"


def test_every_badge_with_a_number_declares_where_it_came_from() -> None:
    """The project bar's counts are `len(rows)` and `len(columns)`, and they say so."""
    pytest.importorskip("PySide6", reason="the bar is built in the real window")
    window = _module()._window(ROOT, loaded=True)
    from omni.ui.widgets.chrome import Chip  # noqa: PLC0415 - beside the claim it makes

    counted = [chip for chip in window.findChildren(Chip) if _has_digit(chip.text())]
    assert counted, "no chip with a number in it: the bar changed shape"
    assert all(chip.source() for chip in counted), [
        (chip.text(), chip.source()) for chip in counted if not chip.source()
    ]
    window.close()


def _has_digit(text: str) -> bool:
    return any(character.isdigit() for character in text)
