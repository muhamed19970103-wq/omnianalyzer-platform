"""The three pieces of the commercial layer the user actually touches.

A badge in the status bar that says where the licence stands, a badge beside it
that says which version is running, and the activation screen those badges open.
Plus the update prompt, which is where a signed manifest turns into "download and
restart" for a person rather than a JSON file.

Nothing here decides anything: the status comes from
:mod:`omni.commercial.activation`, the download from
:mod:`omni.commercial.updater`. That is what keeps the screen testable without a
network and the logic testable without a screen.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from omni.commercial.activation import (
    ActivationResult,
    LicenceStatus,
    activate_from_file,
    activate_from_key,
    start_trial,
)
from omni.commercial.state import UpdatePaths
from omni.commercial.updater import (
    StagedUpdate,
    UpdateError,
    download_update,
    mark_pending,
    read_history,
    stage_update,
)
from omni.commercial.updates import UpdateManifest
from omni.licensing.keys import TrustedKeys

__all__ = [
    "ActivationDialog",
    "HistoryDialog",
    "LicenceBadge",
    "UpdateDialog",
    "UpdateWorker",
    "VersionBadge",
]


class LicenceBadge(QLabel):
    """The licence state, as one clickable word in the status bar."""

    clicked = Signal()

    def __init__(self, status: LicenceStatus, parent: QWidget | None = None) -> None:
        """Paint the badge from a status and remember it."""
        super().__init__(parent)
        self.setObjectName("badge")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_status(status)

    def set_status(self, status: LicenceStatus) -> None:
        """Show another status: the word, its tone, and the long message on hover."""
        self._status = status
        self.setText(status.badge_text)
        self.setProperty("tone", status.tone)
        self.setToolTip(f"{status.message_ar}\nاضغط لتنشيط الترخيص أو عرض حالته.")  # noqa: RUF001
        self.setAccessibleName(f"حالة الترخيص: {status.badge_text}")
        self.style().unpolish(self)
        self.style().polish(self)

    @property
    def status(self) -> LicenceStatus:
        """The status this badge is currently showing."""
        return self._status

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt's name
        """A click is the shortcut to the activation screen."""
        self.clicked.emit()
        super().mousePressEvent(event)


class VersionBadge(QLabel):
    """Which version is running, in the corner where such things are looked for."""

    def __init__(self, version: str, build: str = "", parent: QWidget | None = None) -> None:
        """Show the version, and put the build id in the tooltip."""
        super().__init__(parent)
        self.setObjectName("badge")
        self.setProperty("tone", "neutral")
        self.version = version
        self.build = build
        self.setText(f"الإصدار {version}")
        tooltip = f"OmniAnalyzer {version}"
        if build:
            tooltip += f"\nالبناء: {build}"  # noqa: RUF001
        self.setToolTip(tooltip)
        self.setAccessibleName(f"إصدار البرنامج {version}")


class ActivationDialog(QDialog):
    """The screen that turns a key or a licence file into a licensed installation."""

    activated = Signal(object)

    def __init__(  # noqa: PLR0915 - one method builds the whole screen, like Shell.install
        self,
        *,
        status: LicenceStatus,
        trusted: TrustedKeys,
        root: Path | None = None,
        today: date | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Build the screen around the status it was handed."""
        super().__init__(parent)
        self.setWindowTitle("تنشيط الترخيص")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(560)
        self.root = root
        self.trusted = trusted
        self.today = today
        self.file_path: Path | None = None

        layout = QVBoxLayout(self)
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        key_box = QGroupBox("مفتاح التفعيل", self)
        key_layout = QVBoxLayout(key_box)
        self.key_input = QLineEdit(key_box)
        self.key_input.setPlaceholderText("OMNI1.… — انسخ المفتاح كامل من رسالة الترخيص")
        self.key_input.setClearButtonEnabled(True)
        self.key_button = QPushButton("تفعيل بالمفتاح", key_box)
        self.key_button.clicked.connect(self.activate_key)
        key_layout.addWidget(self.key_input)
        key_layout.addWidget(self.key_button)
        layout.addWidget(key_box)

        file_box = QGroupBox("ملف ترخيص", self)
        file_layout = QVBoxLayout(file_box)
        self.file_label = QLabel("لم يُختَر ملف", file_box)
        self.file_label.setWordWrap(True)
        self.choose_button = QPushButton("اختيار ملف…", file_box)
        self.choose_button.clicked.connect(self.choose_file)
        self.file_button = QPushButton("تفعيل بالملف", file_box)
        self.file_button.clicked.connect(self.activate_file)
        row = QHBoxLayout()
        row.addWidget(self.file_label, 1)
        row.addWidget(self.choose_button)
        row.addWidget(self.file_button)
        file_layout.addLayout(row)
        layout.addWidget(file_box)

        self.result_label = QLabel("", self)
        self.result_label.setWordWrap(True)
        self.result_label.setObjectName("muted")
        layout.addWidget(self.result_label)

        buttons = QHBoxLayout()
        self.trial_button = QPushButton("ابدأ النسخة التجريبية", self)
        self.trial_button.clicked.connect(self.begin_trial)
        self.close_button = QPushButton("إغلاق", self)
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.trial_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.set_status(status)

    def set_status(self, status: LicenceStatus) -> None:
        """Show the installation's current standing above the fields."""
        self._status = status
        self.status_label.setText(f"الحالة الحالية: {status.badge_text}\n{status.message_ar}")
        self.trial_button.setVisible(status.state == "missing")

    @property
    def status(self) -> LicenceStatus:
        """The status the dialog is showing."""
        return self._status

    def choose_file(self) -> None:
        """Ask for a licence file and remember the choice."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self, "ملف الترخيص", "", "ترخيص OmniAnalyzer (*.json *.omnil);;كل الملفات (*)"
        )
        if chosen:
            self.file_path = Path(chosen)
            self.file_label.setText(str(self.file_path))

    def activate_key(self) -> None:
        """Activate from the pasted key."""
        result = activate_from_key(self.key_input.text(), self.root, self.trusted, today=self.today)
        self._report(result)

    def activate_file(self) -> None:
        """Activate from the chosen file."""
        if self.file_path is None:
            self.result_label.setText("اختار ملف ترخيص الأول.")
            return
        result = activate_from_file(self.file_path, self.root, self.trusted, today=self.today)
        self._report(result)

    def begin_trial(self) -> None:
        """Start the trial, and say how long is left."""
        result = start_trial(self.root, today=self.today)
        self._report(result)

    def _report(self, result: ActivationResult) -> None:
        """Say what happened, and let the window update when it worked."""
        self.set_status(result.status)
        self.result_label.setText(result.message_ar)
        if result.ok:
            self.activated.emit(result.status)


class UpdateWorker(QThread):
    """Download, verify and stage one update without freezing the window."""

    progressed = Signal(int, int)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        manifest: UpdateManifest,
        *,
        target: Path,
        paths: UpdatePaths,
        parent: QWidget | None = None,
    ) -> None:
        """Remember what to fetch and where it goes."""
        super().__init__(parent)
        self.manifest = manifest
        self.target = target
        self.paths = paths

    def run(self) -> None:
        """The whole download path, ending in a staged update or a message."""
        try:
            downloaded = download_update(
                self.manifest,
                self.paths.downloads,
                progress=self._progress,
            )
            staged = stage_update(downloaded, self.manifest, self.paths.staging)
            mark_pending(self.paths, staged, self.target)
        except UpdateError as error:
            self.failed.emit(str(error))
            return
        self.succeeded.emit(staged)

    def _progress(self, done: int, total: int) -> None:
        """Pass one download step to whoever is drawing the bar."""
        self.progressed.emit(done, total)


class UpdateDialog(QDialog):
    """What is new, how big it is, and one button that fetches and stages it."""

    def __init__(
        self,
        manifest: UpdateManifest,
        *,
        target: Path,
        paths: UpdatePaths,
        parent: QWidget | None = None,
    ) -> None:
        """Build the prompt for one signed release."""
        super().__init__(parent)
        self.setWindowTitle("تحديث متاح")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(560)
        self.manifest = manifest
        self.target = target
        self.paths = paths
        self.worker: UpdateWorker | None = None

        layout = QVBoxLayout(self)
        self.headline = QLabel(f"الإصدار {manifest.version} جاهز للتنزيل", self)
        self.headline.setObjectName("type-headline")
        layout.addWidget(self.headline)
        self.details = QLabel(f"الحجم: {manifest.size:,} بايت • القناة: {manifest.channel}", self)
        self.details.setObjectName("muted")
        layout.addWidget(self.details)
        self.notes = QPlainTextEdit(manifest.notes_ar, self)
        self.notes.setReadOnly(True)
        self.notes.setMinimumHeight(120)
        layout.addWidget(self.notes)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.status_label = QLabel("", self)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        self.start_button = QPushButton("تنزيل وتجهيز", self)
        self.start_button.clicked.connect(self.start)
        self.close_button = QPushButton("لاحقًا", self)
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.start_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def start(self) -> None:
        """Begin the download in a worker thread and follow its signals."""
        if self.worker is not None:
            return
        self.start_button.setEnabled(False)
        self.status_label.setText("بيتم التنزيل…")
        self.worker = UpdateWorker(self.manifest, target=self.target, paths=self.paths, parent=self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_staged)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setValue(int(done * 100 / total) if total else 0)

    def _on_staged(self, staged: Any) -> None:
        if isinstance(staged, StagedUpdate):
            self.progress.setValue(100)
            self.status_label.setText(
                f"اتنزّل واتحقق واتجهّز ({staged.files} ملفًا). هيتثبّت لما تقفل البرنامج وتفتحه تاني."
            )
        self.close_button.setText("إغلاق")

    def _on_failed(self, message: str) -> None:
        self.start_button.setEnabled(True)
        self.worker = None
        self.status_label.setText(message)


class HistoryDialog(QDialog):
    """The version history, in the order it happened."""

    def __init__(self, history_path: Path, parent: QWidget | None = None) -> None:
        """Read the history file and lay it out as text."""
        super().__init__(parent)
        self.setWindowTitle("سجل الإصدارات")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(620, 360)
        layout = QVBoxLayout(self)
        records = read_history(history_path)
        lines = [
            f"{record.at} • {record.version} (من {record.previous or '—'}) • {record.result}"
            + (f" • {record.reason}" if record.reason else "")
            for record in records
        ]
        body = QPlainTextEdit("\n".join(lines) if lines else "مفيش تحديثات مسجّلة بعد.", self)
        body.setReadOnly(True)
        layout.addWidget(body)
        close = QPushButton("إغلاق", self)
        close.clicked.connect(self.accept)
        layout.addWidget(close)
        self.body = body
