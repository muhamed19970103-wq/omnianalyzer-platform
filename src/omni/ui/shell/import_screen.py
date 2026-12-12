"""The import screen: see the file before it becomes a table."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.core.exceptions import OmniError
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.shell.db_connect import DbConnectPanel
from omni.ui.tokens import load_tokens

COLUMN_WIDTH = 140


SHEET_PLACEHOLDER = "—"


class ImportScreen(QWidget):
    """A path, a preview, a table name, and one button that loads it.

    The reading and loading themselves are handed in as callables, so this
    widget knows nothing about duckdb or the file formats.
    """

    import_requested = Signal(str, str)
    preview_requested = Signal(str)

    def __init__(  # noqa: PLR0915
        self,
        previewer: Callable[..., dict[str, Any]] | None = None,
        theme_name: str = "light",
        parent: QWidget | None = None,
        measurement_previewer: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        """Build the screen; ``previewer`` reads a path and returns plain data."""
        super().__init__(parent)
        self.setObjectName("importScreen")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._previewer = previewer
        # قارئ ملفات القياس بيتنادى صراحةً من زراره، ومش بيدخل الكشف التلقائي.
        self._measurement_previewer = measurement_previewer
        self.preview: dict[str, Any] | None = None

        self.heading = QLabel(t("shell.import.title"), self)
        self.heading.setObjectName("type-title")
        self.hint = QLabel(t("shell.import.subtitle"), self)
        self.hint.setObjectName("muted")
        self.path_field = QLineEdit(self)
        self.path_field.setPlaceholderText(t("shell.import.path_placeholder"))
        self.browse_button = Button(t("shell.import.browse"), kind="secondary", parent=self)
        self.browse_button.clicked.connect(self.choose_path)
        self.preview_button = Button(t("shell.import.preview"), kind="secondary", parent=self)
        self.preview_button.clicked.connect(lambda _checked=False: self.request_preview())
        self.measurement_button = Button(
            t("shell.import.measurement"), kind="secondary", parent=self
        )
        self.measurement_button.clicked.connect(
            lambda _checked=False: self.request_measurement_preview()
        )
        self.db_button = Button(t("shell.import.from_database"), kind="secondary", parent=self)
        self.db_button.setObjectName("dbToggleButton")
        self.db_button.clicked.connect(self.toggle_database)
        self.db_panel = DbConnectPanel(parent=self)
        self.db_panel.setVisible(False)
        self.kind_badge = Badge(t("shell.import.no_file"), tone="neutral", parent=self)
        self.notes = QLabel("", self)
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        self.table = QTableWidget(self)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.sheet_label = QLabel(t("shell.import.sheet"), self)
        self.sheet_label.setObjectName("muted")
        self.sheet_box = QComboBox(self)
        self.sheet_box.setObjectName("sheetChooser")
        self.sheet_box.setMinimumWidth(160)
        # A combo with no items has nothing for a screen reader to name, so it
        # carries one placeholder until a workbook brings its sheets.
        self.sheet_box.addItem(SHEET_PLACEHOLDER)
        self.sheet_box.setAccessibleName(t("shell.import.sheet"))
        self.sheet_box.currentTextChanged.connect(self._sheet_chosen)
        self.sheet_label.setVisible(False)
        self.sheet_box.setVisible(False)
        self.name_field = QLineEdit(self)
        self.name_field.setPlaceholderText(t("shell.import.table_name"))
        self.import_button = Button(t("shell.common.import"), kind="primary", parent=self)
        self.import_button.clicked.connect(self.request_import)
        self.status = QLabel("", self)
        self.status.setObjectName("muted")

        top = QGridLayout()
        top.addWidget(self.path_field, 0, 0)
        top.addWidget(self.browse_button, 0, 1)
        top.addWidget(self.preview_button, 0, 2)
        top.addWidget(self.measurement_button, 0, 3)
        top.addWidget(self.kind_badge, 0, 4)
        top.addWidget(self.db_button, 0, 5)
        bottom = QGridLayout()
        bottom.addWidget(self.sheet_label, 0, 0)
        bottom.addWidget(self.sheet_box, 0, 1)
        bottom.addWidget(self.name_field, 0, 2)
        bottom.addWidget(self.import_button, 0, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
        )
        layout.setSpacing(self._tokens.space["sm"])
        layout.addWidget(self.heading)
        layout.addWidget(self.hint)
        layout.addLayout(top)
        layout.addWidget(self.db_panel)
        layout.addWidget(self.notes)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        layout.addWidget(self.status)

    def toggle_database(self) -> bool:
        """Show or hide the database connection form; returns whether it is shown."""
        shown = not self.db_panel.isVisibleTo(self)
        self.db_panel.setVisible(shown)
        return shown

    def choose_path(self) -> str | None:
        """Ask for a file, put it in the field and show its preview."""
        path, _selected = QFileDialog.getOpenFileName(
            self,
            t("shell.import.browse"),
            str(Path.home()),
            t("shell.controller.file_filters"),
        )
        if not path:
            return None
        self.path_field.setText(path)
        self.request_preview()
        return path

    def request_preview(self, sheet: str | None = None) -> dict[str, Any] | None:
        """Ask for a preview of the typed path, from one sheet when one is named."""
        path = self.path_field.text().strip()
        if not path:
            self.status.setText(t("shell.import.need_path"))
            return None
        self.preview_requested.emit(path)
        if self._previewer is None:
            return None
        # A previewer that only takes a path keeps working: the sheet is an
        # addition to the contract, not a replacement for it.
        try:
            payload = self._previewer(path, sheet) if sheet else self._previewer(path)
        except OmniError as refusal:
            self.show_refusal(refusal)
            return None
        except Exception as error:
            # أي حاجة تانية من القارئ (ملف تالف، محرك ناقص) بتوصل كسطر عربي.
            # قبل كده كانت بتطلع من الزرار كاستثناء، فالمستخدم ما يشوفش أي رسالة.
            self.status.setText(t("shell.import.preview_failed", reason=str(error)))
            return None
        self.set_preview(payload)
        return payload

    def request_measurement_preview(self) -> dict[str, Any] | None:
        """اقرا المسار كملف قياس واعرضه قبل أي استيراد.

        الرفض بيتعرض بكوده ورسالته بالمصري، ومفيش traceback بيوصل للمستخدم.
        """
        path = self.path_field.text().strip()
        if not path:
            self.status.setText(t("shell.import.need_path"))
            return None
        if self._measurement_previewer is None:
            self.status.setText(t("shell.import.measurement_off"))
            return None
        try:
            payload = self._measurement_previewer(path)
        except OmniError as refusal:
            self.show_refusal(refusal)
            return None
        except Exception as error:
            self.status.setText(t("shell.import.preview_failed", reason=str(error)))
            return None
        self.set_preview(payload)
        return payload

    def show_refusal(self, refusal: OmniError) -> None:
        """الملف اترفض: الكود والرسالة، والجدول بيتفضّى — مش معاينة نصها صح."""
        self.preview = None
        self.table.clear()
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self.notes.setText("")
        self.kind_badge.setText(t("shell.import.refused"))
        self.kind_badge.setProperty("tone", "danger")
        self.kind_badge.style().unpolish(self.kind_badge)
        self.kind_badge.style().polish(self.kind_badge)
        self.status.setText(
            t("shell.import.refused_message", code=refusal.code, message=refusal.message)
        )

    def _sheet_chosen(self, name: str) -> None:
        """The user picked another sheet: read it and show what it holds."""
        if not name or not self.preview:
            return
        if name == self.preview.get("sheet"):
            return
        self.request_preview(name)

    def chosen_sheet(self) -> str | None:
        """The sheet the user chose, or None when the file has a single sheet."""
        if not self.sheet_box.isVisibleTo(self) or self.sheet_box.count() <= 1:
            return None
        return self.sheet_box.currentText() or None

    def set_preview(self, payload: dict[str, Any]) -> None:
        """Fill the badge, the notes and the table from a preview payload."""
        self.preview = payload
        self.kind_badge.setText(str(payload.get("kind", t("shell.import.file"))))
        self.kind_badge.setProperty("tone", "info")
        self.kind_badge.style().unpolish(self.kind_badge)
        self.kind_badge.style().polish(self.kind_badge)
        self._fill_sheets(payload)
        notes = list(payload.get("notes", []))
        notes.append(t("shell.import.rows", count=f"{payload.get('row_count', 0):,}"))
        self.notes.setText(" • ".join(notes))
        columns = [str(column) for column in payload.get("columns", [])]
        rows = list(payload.get("rows", []))
        self.table.clear()
        self.table.setColumnCount(len(columns))
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels(columns)
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                self.table.setItem(row_index, column_index, QTableWidgetItem(str(value)))
        for column_index in range(self.table.columnCount()):
            self.table.setColumnWidth(column_index, COLUMN_WIDTH)
        if not self.name_field.text().strip():
            stem = str(payload.get("source", "table")).rsplit(".", 1)[0]
            self.name_field.setText(stem or "table")
        self.status.setText(t("shell.import.ready", kind=payload.get("source")))

    def _fill_sheets(self, payload: dict[str, Any]) -> None:
        """Offer the workbook's sheets, and hide the chooser when there is one."""
        sheets = [str(name) for name in payload.get("sheets", [])]
        self.sheet_box.blockSignals(True)
        self.sheet_box.clear()
        self.sheet_box.addItems(sheets)
        current = str(payload.get("sheet") or (sheets[0] if sheets else ""))
        if current:
            self.sheet_box.setCurrentText(current)
        self.sheet_box.blockSignals(False)
        many = len(sheets) > 1
        self.sheet_label.setVisible(many)
        self.sheet_box.setVisible(many)

    def request_import(self) -> tuple[str, str] | None:
        """Ask for the import with the typed path and table name."""
        path = self.path_field.text().strip()
        name = self.name_field.text().strip()
        if not path or not name:
            self.status.setText(t("shell.import.need_path_and_name"))
            return None
        self.import_requested.emit(path, name)
        self.status.setText(t("shell.import.imports", name=name))
        return (path, name)
