"""Load the reference screens from this folder, not from the package.

These two screens left ``src/omni`` because their sample data is a licence and a
set of connections that belong to nobody. Their tests stay here with them, and
this file puts each module under the name its test already imports, so the tests
did not have to be rewritten to prove the reference still draws.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
WIDGETS = HERE.parent / "widgets"

# The widgets come first: the screens import them, and a module is loaded by the
# name it is imported under, so the name has to exist before the screen asks.
for _name, _folder, _package in (
    ("connections", WIDGETS, "omni.ui.widgets"),
    ("license", WIDGETS, "omni.ui.widgets"),
    ("connections", HERE, "omni.ui.views"),
    ("license", HERE, "omni.ui.views"),
):
    _full = f"{_package}.{_name}"
    if _full in sys.modules:
        continue
    _spec = importlib.util.spec_from_file_location(_full, _folder / f"{_name}.py")
    assert _spec is not None and _spec.loader is not None
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_full] = _module
    _spec.loader.exec_module(_module)
