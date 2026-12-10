"""Print what a theme switch costs, phase by phase, and what the windows leave behind.

A single number ("the theme switch took 2.7 s") cannot say where the time went.
This prints one line per window with the phases broken out, and beside them the
counts that decide whether the cost is more objects or slower ones: live widgets,
top-level windows, style objects, font families and graphics effects.

    python scripts/theme_timing.py --windows 5
    OMNI_THEME_TIMING=1 python scripts/theme_timing.py --windows 1

The same script runs on Linux and on the Windows build; the numbers are only
comparable between two runs of this script, not against a different machine.
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omni.ui import b_theme  # noqa: E402
from omni.ui.app import main_window  # noqa: E402


def flush(application: QApplication) -> None:
    """Run the deferred deletes a real event loop would run on its own."""
    application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()
    gc.collect()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", type=int, default=5, help="how many windows to open in a row")
    parser.add_argument("--screen", default=None, help="measure the design sheet for this screen")
    arguments = parser.parse_args()

    from test_ui_review_screen import model  # noqa: PLC0415 - needs the paths above

    application = QApplication.instance() or QApplication([])
    print(f"platform {application.platformName()}, windows {arguments.windows}")
    started_all = time.perf_counter()
    for index in range(arguments.windows):
        window = main_window(model(), dataset_label=f"window {index}", with_shell=True)
        mode = "dark" if index % 2 else "light"
        profile = b_theme.switch_profile(application, mode, screen=arguments.screen)
        print(f"window {index + 1}: {b_theme.profile_line(mode, profile)}")
        window.close()
        flush(application)
    print(f"all {arguments.windows} windows: {time.perf_counter() - started_all:.2f} s")

    # Which font names the sheet asks for, and what Qt resolves them to. A name
    # that resolves to another family is a substitution paid on every restyle.
    # With a window open: a sheet set on an empty application has nothing to
    # polish, so the measurement would be meaningless.
    window = main_window(model(), dataset_label="font probe", with_shell=True)
    b_theme.apply(application, "light")
    sheet = application.styleSheet()
    available = set(b_theme.QFontDatabase.families())
    fallbacks = b_theme.font_fallbacks(sheet)
    print(
        f"fonts: {len(b_theme.sheet_families(sheet))} named, "
        f"{len(available)} families available on this machine"
    )
    for name, resolved in fallbacks.items():
        state = "ok" if resolved == name and name in available else f"SUBSTITUTED -> {resolved}"
        print(f"  {name}: {state}")

    # The same sheet without any font-family: the difference is what the font
    # names cost on this machine.
    plain = b_theme.without_font_families(sheet)
    print(f"sheet {len(sheet)} chars, without font-family {len(plain)} chars")
    # The shipped sheet first: Qt skips a sheet identical to the one in force,
    # so measuring the stripped one first would measure a no-op.
    application.setStyleSheet("")
    began = time.perf_counter()
    application.setStyleSheet(sheet)
    with_fonts = (time.perf_counter() - began) * 1000
    application.setStyleSheet("")
    began = time.perf_counter()
    application.setStyleSheet(plain)
    without_fonts = (time.perf_counter() - began) * 1000
    print(
        f"setStyleSheet as it ships: {with_fonts:.1f} ms | without any font-family: {without_fonts:.1f} ms"
    )
    window.close()
    flush(application)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
