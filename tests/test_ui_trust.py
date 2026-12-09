"""The trust widgets: pills, score badges, the popover and the legend."""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.trust import Confidence, Provenance, ValueKind
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.trust import (
    KIND_NOTES,
    NO_SCORE_TEXT,
    ConfidenceBadge,
    KindPill,
    ProvenancePopover,
    TrustLegend,
)


@pytest.fixture(scope="module")
def app():
    """One application for the whole module."""
    return create_app([])


def model() -> DuckTableModel:
    """A tiny dataset with one empty cell for the review queue."""
    frame = pd.DataFrame({"finding": ["نقص مستندات", None, "تأخر سداد"], "amount": [1.0, 2.0, 3.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.mark.usefixtures("app")
def test_the_kind_pill_says_what_the_number_is() -> None:
    pill = KindPill(ValueKind.COMPUTED)
    assert pill.text() == "محسوب"
    assert pill.tone == "neutral"
    pill.set_kind(ValueKind.SUGGESTION)
    assert pill.text() == "اقتراح"
    assert pill.tone == "warning"
    assert pill.kind is ValueKind.SUGGESTION


@pytest.mark.usefixtures("app")
def test_an_unscored_badge_says_there_is_no_score() -> None:
    badge = ConfidenceBadge(None)
    assert badge.text() == NO_SCORE_TEXT
    assert badge.tone == "neutral"
    assert "مخترعة" in badge.toolTip()


@pytest.mark.usefixtures("app")
def test_a_scored_badge_shows_the_percentage_and_the_engine() -> None:
    badge = ConfidenceBadge(Confidence(0.82, "محرك القواعد"))
    assert badge.text() == "درجة الثقة 82%"
    assert badge.tone == "success"
    assert "محرك القواعد" in badge.toolTip()
    badge.set_confidence(None)
    assert badge.text() == NO_SCORE_TEXT


@pytest.mark.usefixtures("app")
def test_the_popover_lists_the_source_and_the_steps() -> None:
    popover = ProvenancePopover()
    record = Provenance(
        kind=ValueKind.FACT,
        source="ورقة قيود • خلية D12",
        steps=("قراءة الملف", "فحص النوع"),
    )
    assert popover.show_provenance(record) == len(record.lines())
    assert "ورقة قيود" in popover.source_label.text()
    assert "1. قراءة الملف" in popover.steps_label.text()
    assert popover.provenance is record
    assert popover.kind_pill.kind is ValueKind.FACT
    assert popover.confidence.text() == NO_SCORE_TEXT


@pytest.mark.usefixtures("app")
def test_the_legend_explains_all_four_kinds() -> None:
    legend = TrustLegend()
    assert set(legend.rows) == set(ValueKind)
    for kind, (_pill, note) in legend.rows.items():
        assert note.text() == KIND_NOTES[kind]
    assert legend.accessibleName() == "دليل أنواع الأرقام"


@pytest.mark.usefixtures("app")
def test_the_review_queue_has_a_confidence_slot_that_starts_empty() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    assert window.review_confidence.text() == NO_SCORE_TEXT
    assert window.review_scores == {}


@pytest.mark.usefixtures("app")
def test_a_real_engine_score_reaches_the_selected_review_item() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    assert window.review_items, "the fixture must leave one cell to review"
    row, column, _reason = window.review_items[0]
    window.review.setCurrentRow(0)
    assert window.review_confidence.text() == NO_SCORE_TEXT
    window.set_review_confidence(row, column, Confidence(0.91, "محرك القواعد"))
    assert window.review_confidence.text() == "درجة الثقة 91%"
    assert window.review_confidence.tone == "success"


@pytest.mark.usefixtures("app")
def test_the_shell_opens_the_provenance_panel_for_the_selected_cell() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    assert window.shell is not None
    window.grid.setCurrentIndex(window.grid.model().index(0, 0))
    record = window.shell.provenance_for_selection()
    assert record.kind is ValueKind.FACT
    assert "صف 1" in record.source
    assert record.confidence.has_score is False
    panel = window.shell.show_provenance(record)
    assert panel is window.shell.provenance
    assert "صف 1" in panel.source_label.text()
