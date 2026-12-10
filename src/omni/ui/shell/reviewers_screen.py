"""شاشة الخبراء: قائمة اللي بيوقّعوا على الحزم، تتعدّل من غير ملف ولا أمر.

محمد بيعدّل الأسماء هنا: يكتب اسمًا جديدًا في الخانة ويضغط «إضافة خبير»، أو
يعدّل الاسم في مكانه في الجدول، أو يوقف خبيرًا بالمفتاح. كل تعديل بيتحفظ في
``config/reviewers.json`` في وقته، والمعرّف ما بيتغيّرش أبدًا من الشاشة — هو
اللي التسجيلات بتشاور عليه.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.assurance.reviewers import ReviewerError, ReviewerList, load_reviewers, save_reviewers
from omni.branding.catalog import t
from omni.ui.components.buttons import Button
from omni.ui.components.fields import Field

#: أعمدة الجدول، بمفاتيح الكتالوج اللي بتتترجم، بالترتيب اللي بتتعرض بيه.
COLUMNS = (
    "shell.reviewers.column_id",
    "shell.reviewers.column_name",
    "shell.reviewers.column_name_en",
    "shell.reviewers.column_active",
)
ID_COLUMN, NAME_COLUMN, NAME_EN_COLUMN, ACTIVE_COLUMN = range(len(COLUMNS))


class ReviewersScreen(QWidget):
    """قائمة الخبراء ومعاها إضافة وتعديل وإيقاف، والتحفظ في نفس اللحظة."""

    def __init__(
        self,
        path: str | Path | None = None,
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """يقرا القائمة من الملف ويرسمها، أو يورّي سبب الفشل."""
        super().__init__(parent)
        self.setObjectName("reviewersScreen")
        self.theme_name = theme_name
        self.path = Path(path) if path is not None else None
        self._reviewers = ReviewerList()
        self._error = ""
        try:
            self._reviewers = load_reviewers(self.path)
        except ReviewerError as error:
            self._error = str(error)

        self._build(theme_name)
        self.refresh()
        if self._error:
            self.status.setText(t("shell.reviewers.no_file", error=self._error))

    def _build(self, theme_name: str) -> None:
        """يرسم العنوان والجدول والخانات والزرار، ويرتّبهم في الشاشة."""
        self.heading = QLabel(t("shell.reviewers.title"), self)
        self.heading.setObjectName("cardTitle")
        self.hint = QLabel(t("shell.reviewers.hint"), self)
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)

        self.table = QTableWidget(0, len(COLUMNS), self)
        self.table.setObjectName("reviewersTable")
        self.table.setHorizontalHeaderLabels([t(key) for key in COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.table.itemChanged.connect(self._on_item_changed)

        self.name_field = Field(
            t("shell.reviewers.new_name"), t("shell.reviewers.new_name_hint"), theme_name, self
        )
        self.name_en_field = Field(
            t("shell.reviewers.new_name_en"),
            t("shell.reviewers.new_name_en_hint"),
            theme_name,
            self,
        )
        self.add_button = Button(t("shell.reviewers.add"), "primary", "md", self)
        self.add_button.setObjectName("addReviewer")
        self.add_button.clicked.connect(self.add_from_fields)

        self.status = QLabel("", self)
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.empty_label = QLabel(t("shell.reviewers.empty"), self)
        self.empty_label.setObjectName("emptyHint")
        self.empty_label.setWordWrap(True)

        form = QHBoxLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.name_field, 1)
        form.addWidget(self.name_en_field, 1)
        form.addWidget(self.add_button, 0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(self.heading)
        layout.addWidget(self.hint)
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.status)

    @property
    def reviewers(self) -> ReviewerList:
        """القائمة اللي على الشاشة دلوقتي، زي ما هي في الذاكرة."""
        return self._reviewers

    def names(self) -> tuple[str, ...]:
        """الأسماء المعروضة، بالترتيب."""
        return self._reviewers.names()

    def refresh(self) -> None:
        """يرسم الجدول من القائمة، والصفوف بتتبني من غير ما تشغّل تعديلًا."""
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(self._reviewers.reviewers))
            for row, entry in enumerate(self._reviewers.reviewers):
                identity = QTableWidgetItem(entry.id)
                identity.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                identity.setData(Qt.ItemDataRole.UserRole, entry.id)
                name = QTableWidgetItem(entry.name_ar)
                name.setData(Qt.ItemDataRole.UserRole, entry.id)
                name_en = QTableWidgetItem(entry.name_en)
                name_en.setData(Qt.ItemDataRole.UserRole, entry.id)
                active = QTableWidgetItem("")
                active.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                active.setCheckState(
                    Qt.CheckState.Checked if entry.active else Qt.CheckState.Unchecked
                )
                active.setData(Qt.ItemDataRole.UserRole, entry.id)
                for column, item in enumerate((identity, name, name_en, active)):
                    self.table.setItem(row, column, item)
            self.table.resizeColumnsToContents()
        finally:
            self.table.blockSignals(False)
        self.empty_label.setVisible(not self._reviewers.reviewers)

    def add_from_fields(self) -> str | None:
        """يضيف الخبير المكتوب فوق ويحفظ. بيرجّع المعرّف الجديد أو ``None``."""
        name_ar = self.name_field.edit.text()
        name_en = self.name_en_field.edit.text()
        try:
            updated, entry = self._reviewers.with_added(name_ar, name_en)
        except ReviewerError as error:
            self.name_field.set_error(str(error))
            self.status.setText(t("shell.reviewers.failed", error=error))
            return None
        self.name_field.set_error("")
        if not self._commit(updated):
            return None
        self.name_field.edit.clear()
        self.name_en_field.edit.clear()
        self.status.setText(t("shell.reviewers.added", name=entry.name_ar))
        return entry.id

    def rename(self, reviewer_id: str, name_ar: str) -> bool:
        """يغيّر اسم خبير ويسيب معرّفه، ويحفظ. ``False`` لو الاسم مرفوض."""
        try:
            updated = self._reviewers.with_renamed(reviewer_id, name_ar=name_ar)
        except ReviewerError as error:
            self.status.setText(t("shell.reviewers.failed", error=error))
            self.refresh()
            return False
        return self._commit(updated)

    def set_active(self, reviewer_id: str, active: bool) -> bool:
        """يوقف خبيرًا أو يرجّعه، ويحفظ."""
        try:
            updated = self._reviewers.with_active(reviewer_id, active)
        except ReviewerError as error:
            self.status.setText(t("shell.reviewers.failed", error=error))
            self.refresh()
            return False
        return self._commit(updated)

    def _commit(self, updated: ReviewerList) -> bool:
        """يكتب القائمة على القرص، ويرجّع ``False`` ويسيب الشاشة زي ما هي لو فشل."""
        try:
            target = save_reviewers(updated, self.path)
        except OSError as error:
            self.status.setText(t("shell.reviewers.failed", error=error))
            return False
        self._reviewers = updated
        self._error = ""
        self.refresh()
        self.status.setText(t("shell.reviewers.saved", path=target))
        return True

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """تعديل في الجدول: الاسم بيتحفظ، والمفتاح بيوقف أو بيرجّع."""
        reviewer_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(reviewer_id, str):
            return
        if item.column() == NAME_COLUMN:
            self.rename(reviewer_id, item.text())
        elif item.column() == NAME_EN_COLUMN:
            self._rename_en(reviewer_id, item.text())
        elif item.column() == ACTIVE_COLUMN:
            self.set_active(reviewer_id, item.checkState() == Qt.CheckState.Checked)

    def _rename_en(self, reviewer_id: str, name_en: str) -> None:
        """الاسم الإنجليزي بيتحفظ كمان، ومن غير ما يلمس المعرّف."""
        try:
            updated = self._reviewers.with_renamed(reviewer_id, name_en=name_en)
        except ReviewerError as error:
            self.status.setText(t("shell.reviewers.failed", error=error))
            self.refresh()
            return
        self._commit(updated)
