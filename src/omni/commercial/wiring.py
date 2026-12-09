"""One call that puts the commercial layer on a window that knows nothing about it.

``omni.ui`` draws the product and ``omni.desktop`` composes it; neither imports
this module. The window gets the licence state, the version badge, the activation
screen and the update check through :func:`attach`, which is the single line the
composition root adds - so the interface keeps its shape and the commercial layer
stays replaceable.

What the window shows after ``attach``:

* two permanent widgets on the right of the status bar: the licence badge (which
  opens the activation screen when clicked) and the version badge;
* a menu with "تنشيط الترخيص", "التحقق من التحديثات" and "سجل الإصدارات";
* on an expired licence, the activation screen opens with the licence's own
  Arabic reason and the status bar says what is shut - the behaviour the
  checklist asks for, in words rather than a silent refusal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QWidget

from omni.commercial import active
from omni.commercial.activation import (
    LicenceStatus,
    decide,
    load_trusted_keys,
    resolve_status,
)
from omni.commercial.licence_ui import (
    ActivationDialog,
    HistoryDialog,
    LicenceBadge,
    UpdateDialog,
    VersionBadge,
)
from omni.commercial.state import UpdatePaths, state_root
from omni.commercial.updates import SignedUpdate, UpdateStatus, read_signed_manifest
from omni.licensing.keys import TrustedKeys

__all__ = ["CommercialContext", "CommercialUi", "attach"]


@dataclass(frozen=True)
class CommercialContext:
    """Everything the commercial layer needs, gathered in one place."""

    version: str
    root: Path | None = None
    trusted: TrustedKeys | None = None
    manifest: Path | None = None
    target: Path | None = None
    build: str = ""
    today: date | None = None

    def state_dir(self) -> Path:
        """The folder the licence, updates and history live in."""
        return self.root or state_root()

    def keys(self) -> TrustedKeys:
        """The public keys this build trusts."""
        return self.trusted if self.trusted is not None else load_trusted_keys(self.state_dir())

    def update_paths(self) -> UpdatePaths:
        """The update layout under this installation's state folder."""
        return UpdatePaths(self.state_dir())


class CommercialUi(QObject):
    """The licence and update surface, attached to a window it does not own."""

    licence_changed = Signal(object)

    def __init__(self, window: QMainWindow, context: CommercialContext) -> None:
        """Hold the window and the context; nothing is drawn until ``install``."""
        super().__init__(window)
        self.window = window
        self.context = context
        self.badge: LicenceBadge | None = None
        self.version_badge: VersionBadge | None = None
        self.menu: Any = None
        self.activate_action: QAction | None = None
        self.update_action: QAction | None = None
        self.history_action: QAction | None = None
        self.activation_dialog: ActivationDialog | None = None
        self.update_dialog: UpdateDialog | None = None

    def install(self) -> CommercialUi:
        """Add the badges, the menu and their wiring to the window."""
        status = resolve_status(
            self.context.state_dir(), self.context.keys(), today=self.context.today
        )
        active.install(status)
        self.badge = LicenceBadge(status, self.window)
        self.badge.clicked.connect(self.open_activation)
        self.version_badge = VersionBadge(self.context.version, self.context.build, self.window)
        bar = self.window.statusBar()
        bar.addPermanentWidget(self.version_badge)
        bar.addPermanentWidget(self.badge)

        self.menu = self.window.menuBar().addMenu("الترخيص والتحديث")
        self.activate_action = self._action("تنشيط الترخيص…", self.open_activation)
        self.update_action = self._action("التحقق من التحديثات…", self.check_updates)
        self.history_action = self._action("سجل الإصدارات…", self.show_history)
        self.menu.addAction(self.activate_action)
        self.menu.addAction(self.update_action)
        self.menu.addAction(self.history_action)
        return self

    def _action(self, text: str, handler: Any) -> QAction:
        action = QAction(text, self.window)
        action.triggered.connect(lambda _checked=False: handler())
        return action

    @property
    def status(self) -> LicenceStatus:
        """The status the badge is showing right now."""
        return self.badge.status if self.badge is not None else self._resolve()

    def _resolve(self) -> LicenceStatus:
        return resolve_status(
            self.context.state_dir(), self.context.keys(), today=self.context.today
        )

    def refresh(self) -> LicenceStatus:
        """Re-read the licence from disk and repaint the badge."""
        status = self._resolve()
        if self.badge is not None:
            self.badge.set_status(status)
        self.licence_changed.emit(status)
        return status

    def open_activation(self) -> ActivationDialog:
        """Open the activation screen, and refresh the badge when it succeeds."""
        dialog = ActivationDialog(
            status=self.status,
            trusted=self.context.keys(),
            root=self.context.state_dir(),
            today=self.context.today,
            parent=self.window,
        )
        dialog.activated.connect(lambda _status: self.refresh())
        self.activation_dialog = dialog
        dialog.show()
        return dialog

    def prompt_if_needed(self) -> bool:
        """Say what is wrong at startup, and open the screen that fixes it.

        Returns whether anything was said, so a caller can decide to log it.
        """
        decision = decide(self.status)
        if decision.quiet:
            return False
        dialog = self.open_activation()
        dialog.result_label.setText(decision.prompt_ar)
        if self.window.statusBar() is not None:
            self.window.statusBar().showMessage(decision.prompt_ar)
        return True

    def read_update(self) -> SignedUpdate:
        """Verify the signed manifest, if this build was given one."""
        manifest = self.context.manifest
        if manifest is None:
            return SignedUpdate(
                state=UpdateStatus.MISSING,
                message_ar="مفيش قناة تحديث مضبوطة على الجهاز ده.",
                current=self.context.version,
            )
        return read_signed_manifest(manifest, self.context.keys(), current=self.context.version)

    def check_updates(self, *, prompt: bool = True) -> SignedUpdate:
        """Check for a newer release and, when there is one, offer to fetch it."""
        update = self.read_update()
        if prompt:
            if update.available and update.manifest is not None:
                self.open_update(update.manifest)
            elif self.window.statusBar() is not None:
                self.window.statusBar().showMessage(update.message_ar, 10000)
        return update

    def open_update(self, manifest: Any) -> UpdateDialog:
        """Open the update prompt for a verified release."""
        target = self.context.target or Path(self.context.version)
        dialog = UpdateDialog(
            manifest, target=target, paths=self.context.update_paths(), parent=self.window
        )
        self.update_dialog = dialog
        dialog.show()
        return dialog

    def show_history(self) -> HistoryDialog:
        """Show every install, rollback and failure this machine recorded."""
        dialog = HistoryDialog(self.context.update_paths().history, parent=self.window)
        dialog.show()
        return dialog


def attach(window: QMainWindow | QWidget, context: CommercialContext) -> CommercialUi:
    """Put the licence badge, the version badge and the menu on ``window``."""
    return CommercialUi(window, context).install()  # type: ignore[arg-type]
