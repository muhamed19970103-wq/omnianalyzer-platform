# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the desktop app.

Build from the folder that holds this repository:

    pyinstaller packaging/omnianalyzer.spec

The result lands in ``dist/OmniAnalyzer/`` and starts with
``OmniAnalyzer.exe``; nothing else has to be installed on the machine.
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "omni"

# The commercial gates are a build-time choice, burnt into the executable so an
# installed copy cannot open itself with an environment variable. Default: off,
# which is the build the office runs - every feature open. `OMNI_COMMERCIAL=1
# pyinstaller packaging/omnianalyzer.spec` makes the edition that needs a licence.
COMMERCIAL = os.environ.get("OMNI_COMMERCIAL", "0").strip().lower() in {"1", "true", "yes", "on"}
FLAGS_DIR = ROOT / "build" / "_flags"
FLAGS_DIR.mkdir(parents=True, exist_ok=True)
(FLAGS_DIR / "omni_build_flags.py").write_text(
    '"""Baked in by packaging/omnianalyzer.spec at build time; do not edit."""\n\n'
    f"COMMERCIAL = {COMMERCIAL!r}\n",
    encoding="utf-8",
)

datas = [
    (str(PKG / "ui" / "tokens"), "omni/ui/tokens"),
    (str(PKG / "ui" / "fonts"), "omni/ui/fonts"),
    (str(PKG / "ui" / "assets" / "theme"), "omni/ui/assets/theme"),
    (str(PKG / "ui" / "assets" / "domains"), "omni/ui/assets/domains"),
    (str(PKG / "ui" / "assets" / "theme" / "screens"), "omni/ui/assets/theme/screens"),
    (str(PKG / "ui" / "assets" / "theme" / "assets" / "fonts"), "omni/ui/assets/theme/assets/fonts"),
    # The interface reads its words from these files while it imports, so a
    # build without them opens a traceback instead of a window: the packaged
    # app failed on 'No such file: _internal/omni/branding/strings/ar.json'.
    (str(PKG / "branding" / "strings"), "omni/branding/strings"),
    # The decree, gazette and holiday texts the assurance rules read at run time:
    # without them the rules that arrived with assurance v15 are silently missing
    # from the packaged application.
    (str(PKG / "assurance" / "data"), "omni/assurance/data"),
    # pack ledger and the Law 151/2026 income pack (read by omni.fiscal)
    (str(PKG / "fiscal" / "data"), "omni/fiscal/data"),
    # The Arabic numeral reader loads its digit model from here: a build
    # without it has the reader but no model, and every numeral it was
    # written to read comes back unread.
    (str(PKG / "extract"), "omni/extract"),
    (str(ROOT / "schemas"), "schemas"),
    (str(ROOT / "config"), "config"),
    # The licence report ships inside the installer (P21-53) and the fiscal
    # integrity check reads docs/sources/source-manifest.json at run time.
    (str(ROOT / "docs" / "sources"), "docs/sources"),
    # The month-end sign-off screen reads its records from docs/signoff. Without
    # them a built application says "not reviewed" about packs that were reviewed.
    (str(ROOT / "docs" / "signoff"), "docs/signoff"),
]
# The public keys this installation trusts for a licence or an update. The folder
# is a vendor input: when the owner has placed his key there, it must travel with
# the build, because load_trusted_keys() reads it next to the module and a build
# that carries none falls back to the state folder or the environment.
_trusted = PKG / "commercial" / "trusted_keys"
if _trusted.is_dir():
    datas.append((str(_trusted), "omni/commercial/trusted_keys"))
datas += collect_data_files("hijridate")

# The OCR engine and its Arabic/English language data, carried inside the build
# so the user does not install Tesseract themselves. Fill vendor/tesseract from
# the official UB Mannheim installer first (packaging/BUNDLED-OCR.md).
#
# A build without it is stopped here rather than shipped: an installer that
# advertises OCR and answers "unavailable" is worse than no build at all. A build
# that is not an installer can opt out with OMNI_ALLOW_NO_OCR=1, and then says
# what it is missing.
sys.path.insert(0, str(ROOT / "packaging"))
from ocr_bundle import ALLOW_ENV, VENDOR_FOLDER, problems  # noqa: E402

OCR_PROBLEMS = problems(ROOT)
if OCR_PROBLEMS:
    if os.environ.get(ALLOW_ENV) == "1":
        sys.stderr.write("WARNING: building without OCR: " + "; ".join(OCR_PROBLEMS) + "\n")
        sys.stderr.flush()
    else:
        raise SystemExit(
            "this build would ship without OCR: "
            + "; ".join(OCR_PROBLEMS)
            + f". Fill {VENDOR_FOLDER} as packaging/BUNDLED-OCR.md says, or set "
            + f"{ALLOW_ENV}=1 for a build that is not an installer."
        )
else:
    datas.append((str(ROOT / VENDOR_FOLDER), "tesseract"))

hiddenimports = [
    "omni_build_flags",
    # hijridate is reached through importlib.import_module in
    # omni/values/temporal.py, so PyInstaller never sees it. collect_data_files
    # below adds its data, not the module: without this line the packaged build
    # answers "the Umm al-Qura calendar is unavailable".
    "hijridate",
    "omni.launcher",
    "omni.desktop",
    "omni.readers.worker",
    # Same reason for the plugin sandbox: the exe is started with
    # ``--omni-plugin-worker`` and the module is imported by name at run time.
    "omni.plugins.worker",
    "omni.ui.grid",
    "omni.ui.designer",
    "omni.ui.pipeline",
    "omni.ui.inspector",
    "omni.ui.shell",
    # Packages the window reaches through a screen or a command rather than
    # through a top-level import: PyInstaller follows imports from desktop.py,
    # so a package only a screen loads was left out of the build in silence.
    "omni.analysis",
    "omni.analysis.cross_source",
    # The optional assistant is switched on by settings, so nothing imports
    # it at start-up and PyInstaller would leave it out of the build.
    "omni.assistant",
    "omni.api",
    "omni.assurance",
    "omni.audit",
    "omni.bank",
    "omni.batch",
    "omni.business",
    "omni.cli",
    "omni.datasci",
    "omni.domain",
    "omni.dataset",
    "omni.engineering",
    "omni.fiscal",
    "omni.normalization",
    "omni.notebook",
    "omni.oplog",
    # The five persona tasks (P17-20) are reached from scripts/persona_tasks.py
    # and the tests, not from omni.desktop, so PyInstaller never sees the import.
    "omni.personas",
    "omni.provenance",
    "omni.reporting",
    "omni.rules",
    "omni.security",
    "omni.service",
    # The package still holds the mock dashboards screen, which left the tab
    # strip but stays as code; the connections and licence screens that used to
    # live beside it are now design/reference/views, outside the package.
    "omni.ui.views",
    "omni.ui.widgets",
    "omni.validation",
    "cv2",
    "duckdb",
    "pyarrow",
    "polars",
]

# The domain packs name their modules as strings and resolve them with
# importlib.import_module (omni/domain/registry.py), so nothing imports these at
# start-up and PyInstaller leaves them out. A package name in the list above
# brings in its ``__init__`` only: these are the modules that are imported by
# name and by nothing else.
hiddenimports += [
    "omni.business.budget",
    "omni.business.cashflow",
    "omni.business.cohorts",
    "omni.business.kpi",
    "omni.business.scenarios",
    "omni.datasci.automl",
    "omni.datasci.baseline",
    "omni.datasci.explain",
    "omni.datasci.leakage",
    "omni.datasci.tracking",
    "omni.engineering.bom",
    "omni.engineering.reliability",
    "omni.engineering.series",
    "omni.engineering.spc",
    "omni.engineering.tolerance",
    "omni.engineering.units",
    "omni.fiscal.auditfile",
    "omni.fiscal.bank",
    "omni.fiscal.brackets",
    "omni.fiscal.classify",
    "omni.fiscal.consolidation",
    "omni.fiscal.depreciation",
    "omni.fiscal.einvoice",
    "omni.fiscal.framework",
    "omni.fiscal.fx",
    "omni.fiscal.incometax",
    "omni.fiscal.ledger",
    "omni.fiscal.mapping",
    "omni.fiscal.packlock",
    "omni.fiscal.ratios",
    "omni.fiscal.recompute",
    "omni.fiscal.risk",
    "omni.fiscal.settings",
    "omni.fiscal.sourcecheck",
    "omni.fiscal.transferpricing",
    "omni.fiscal.variance",
    "omni.fiscal.vat",
    "omni.fiscal.withholding",
]

# numpy 2.5 moved its compiled modules under ``numpy._core``; PyInstaller 6.11.1
# predates that layout, so name the submodules explicitly instead of relying on
# the bundled hook.
hiddenimports += collect_submodules("numpy")

# cv2 loads its own compiled library from beside its package, which the numpy
# rule does not cover: name the binaries so the packaged app can preprocess a scan.
binaries = collect_dynamic_libs("cv2")

a = Analysis(
    [str(ROOT / "src" / "omni" / "launcher.py")],
    pathex=[str(ROOT / "src"), str(FLAGS_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "paddleocr",
        "paddlepaddle",
        "matplotlib.tests",
        "pandas.tests",
        "PySide6.QtWebEngineCore",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OmniAnalyzer",
    debug=False,
    strip=False,
    upx=False,
    # A console build is what the diagnosis job compares against the shipped
    # windowed one: the same code, one difference, so a hang can be attributed.
    console=os.environ.get("OMNI_CONSOLE", "0") == "1",
    # The bootloader's own traceback dialog is a window that answers the mouse,
    # so a "is it alive and responding" check would pass on a crash. Our own
    # startup log records the failure instead, and the check reads that.
    disable_windowed_traceback=True,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="OmniAnalyzer",
)
