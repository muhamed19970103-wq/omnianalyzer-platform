"""The shipped app must open a real window, so it may never choose a display.

A build that set ``QT_QPA_PLATFORM=offscreen`` for itself opened no window at all
on Windows while its own startup log said ``OMNI-STARTUP-OK``: the process ran
the offscreen event loop, answered the mouse and reported a window title, and
nothing was ever painted on a screen. The Windows smoke test could not catch it
because the workflow exports the same variable for every step, so the check was
exercising the offscreen loop instead of the one a user gets.

The check below runs ``create_app`` in a clean environment with no display
available, so it can fail on the day someone puts the shortcut back.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

# ``QApplication`` needs a display, which this check must not need: the stand-in
# keeps the call honest (create_app builds one application and configures it)
# while leaving the platform question to the environment.
SCRIPT = """
import os, sys
sys.path.insert(0, {src!r})
os.environ.pop("QT_QPA_PLATFORM", None)

import omni.ui.app as module


class FakeApplication:
    def __init__(self, argv):
        self.argv = argv

    @staticmethod
    def instance():
        return None

    def setLayoutDirection(self, *_args):
        pass

    def setApplicationName(self, *_args):
        pass


module.QApplication = FakeApplication
module.register_fonts = lambda: None
module.create_app([])
print("QT_QPA_PLATFORM=" + repr(os.environ.get("QT_QPA_PLATFORM")))
"""


def test_create_app_leaves_the_platform_to_the_environment():
    """Starting the app must not pick a display platform behind the user's back."""
    environment = {key: value for key, value in os.environ.items() if key != "QT_QPA_PLATFORM"}
    # The command is this interpreter with a fixed script and no outside input,
    # which is what S603 asks about; check=False because a non-zero exit is the
    # result the assertion below inspects.
    finished = subprocess.run(  # noqa: S603
        [sys.executable, "-c", SCRIPT.format(src=str(SRC))],
        capture_output=True,
        text=True,
        env=environment,
        timeout=120,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    assert "QT_QPA_PLATFORM=None" in finished.stdout, finished.stdout
