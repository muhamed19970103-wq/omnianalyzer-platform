"""Guards that apply to every test in this tree."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

try:  # a machine without Qt runs no UI test at all
    from PySide6.QtWidgets import QFileDialog, QMessageBox
except ImportError:  # pragma: no cover - depends on the machine, not the code
    QFileDialog = None  # type: ignore[assignment]
    QMessageBox = None  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def no_real_dialogs(monkeypatch: Any) -> None:
    """A test that opens a modal dialog waits forever; make it fail instead.

    The home-screen buttons really do open a file picker and really do report a
    failure in a message box, so a test that presses one without patching these
    used to hang the whole run. A test that wants to inspect the call patches the
    same names itself, which replaces this guard for that test.
    """

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("a test opened a real dialog: patch it in the test instead")

    if QFileDialog is None or QMessageBox is None:
        return
    for name in ("getOpenFileName", "getSaveFileName"):
        monkeypatch.setattr(QFileDialog, name, staticmethod(refuse))
    for name in ("critical", "warning", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))


@pytest.fixture(autouse=True)
def _closed_windows_are_destroyed_between_tests() -> Iterator[None]:
    """Run the deferred deletes a real event loop runs, so a closed window is gone.

    `MainWindow` sets `WA_DeleteOnClose`, which asks Qt to destroy the window on
    close. Qt does that through a deferred delete, and a deferred delete only
    happens when an event loop processes it - which a test that calls `close()`
    and returns never does. Without this, every window a test opened stayed in
    `QApplication.allWidgets()`, and the next theme switch walked all of them:
    measured at 681 extra widgets and a setup time growing 0.48 -> 3.40s over six
    windows. The application itself always has an event loop; the session is what
    has to be made to behave like one.
    """
    yield
    try:
        from PySide6.QtCore import QEvent  # noqa: PLC0415
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415
    except ImportError:  # a machine without Qt runs no UI test at all
        return
    application = QApplication.instance()
    if application is None:
        return
    # Hidden top-levels are the windows a test opened and never closed: they are
    # what made every later theme switch walk them all. A window a fixture keeps
    # on purpose is shown (see test_ui_nav_entries), so it is not touched here.
    for widget in list(application.topLevelWidgets()):
        if widget.isHidden():
            widget.deleteLater()
    application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()


@pytest.fixture(autouse=True)
def _no_licence_gate_leaks_between_tests() -> Iterator[None]:
    """A window built by one test installs its licence; the next test starts open."""
    from omni.commercial import active  # noqa: PLC0415

    active.install(None)
    yield
    active.install(None)


@pytest.fixture(autouse=True)
def _server_connectors_are_licensed_in_tests() -> Iterator[None]:
    """Open the connector licence gate for the whole suite.

    A real run with no licence refuses to import from a server engine, and that
    is the behaviour to keep. These tests exercise the connectors themselves
    with fake drivers, so they install the guard the licensing module documents
    for tests; ``test_connectors_licensing`` clears it again in its own cases to
    prove the refusal still happens.
    """
    from omni.connectors.licensing import (  # noqa: PLC0415 - imported here so a bare checkout still runs
        DatabaseImportGuard,
        install_guard,
        reset_guard,
    )

    install_guard(DatabaseImportGuard.unrestricted())
    yield
    reset_guard()
