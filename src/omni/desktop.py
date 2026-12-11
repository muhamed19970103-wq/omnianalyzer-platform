"""The desktop composition root: the one place that knows every layer.

``omni.ui`` draws and ``omni.imports``/``omni.samples``/``omni.templates``
supply the data, so this module is the only file that wires them together.
Running ``omni-desktop`` opens a window; ``omni-desktop --check`` builds the
same window, reports what it holds and exits, which is how a fresh build is
verified without a display.
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

import duckdb

from omni import __version__
from omni.commercial.demo import DemoSession
from omni.commercial.state import UpdatePaths, state_root
from omni.commercial.updater import apply_pending
from omni.commercial.wiring import CommercialContext, attach
from omni.core.exceptions import OmniError
from omni.core.frozen import (  # the distributor the shipped build used
    run_worker,
    worker_request,
)
from omni.core.licence import commercial_build
from omni.imports import ImportRequest, execute, preview
from omni.samples import list_projects, materialise, open_demo_project
from omni.samples import payloads as sample_payloads
from omni.security import crashdump
from omni.templates import as_payload as template_payloads
from omni.ui.app import apply_theme, create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.scratch import EXPORT_KEEP_DAYS, prune_exports

DEFAULT_TABLE = "src"
#: The designer draws a label column and a value column; fewer cannot be drawn.
MIN_DESIGNER_COLUMNS = 2
DEFAULT_PROJECT = "ledger-sample"
EXIT_OK = 0
EXIT_FAILURE = 1

#: Written the moment the program starts, before anything heavy is imported.
#: A packaged build that dies in the bootloader leaves no line behind, so a check
#: that reads this file can tell "the app opened" from "a dialog is on screen".
STARTUP_MARKER = "OMNI-STARTUP-OK"
#: Written when startup raises. The windowed build has no console to print to,
#: so this line is the only place the failure survives.
FAILED_MARKER = "OMNI-STARTUP-FAILED"
WINDOW_TITLE_MARKER = "window-title="

# Windows consoles still default to a legacy code page (cp1252), and this app
# prints Arabic: writing to such a console raises UnicodeEncodeError. Ask the
# streams for UTF-8 once, and never let an unprintable character kill the run.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")
EXIT_BAD_INPUT = 2


def bundled_tesseract(root: Path | None = None) -> Path | None:
    """The OCR engine shipped inside this build, if the build has one."""
    base = root if root is not None else getattr(sys, "_MEIPASS", None)
    if base is None:
        return None
    candidate = Path(base) / "tesseract"
    names = ("tesseract.exe", "tesseract")
    if any((candidate / name).is_file() for name in names):
        return candidate
    return None


def prepare_bundled_ocr(root: Path | None = None) -> Path | None:
    """Put the shipped OCR engine where the reader looks for it.

    ``omni.extract.ocr`` finds the binary on ``PATH`` and the language files
    through ``OMNI_TESSDATA``. A user who installs this program is not expected
    to install Tesseract beside it, so the build carries its own copy and this
    points both at it. Nothing here is fatal: a build without the engine opens,
    and OCR is the one feature that says it is unavailable.
    """
    engine = bundled_tesseract(root)
    if engine is None:
        return None
    current = os.environ.get("PATH", "")
    if str(engine) not in current.split(os.pathsep):
        os.environ["PATH"] = f"{engine}{os.pathsep}{current}" if current else str(engine)
    data = engine / "tessdata"
    if data.is_dir() and not os.environ.get("OMNI_TESSDATA"):
        os.environ["OMNI_TESSDATA"] = str(data)
    # The reader reads PATH once, when it is imported. If something already
    # imported it, point it at the engine now instead of leaving it empty.
    if "omni.extract.ocr" in sys.modules:
        import shutil  # noqa: PLC0415 - only needed on this path

        from omni.extract import ocr  # noqa: PLC0415 - it is already imported, this is a lookup

        ocr.TESSERACT = shutil.which("tesseract") or ""
    return engine


prepare_bundled_ocr()

#: The one line a reader sees when the program fails at something it did not
#: expect. The traceback goes to the log; a windowed build has no console anyway.
UNEXPECTED_CODE = "OMNI-CORE-000"
UNEXPECTED_ARABIC = "حصل خطأ غير متوقع، والتفاصيل في ملف السجل"


def startup_log_path() -> Path | None:
    """Where the app records how far it got, or ``None`` when nowhere is known."""
    chosen = os.environ.get("OMNI_STARTUP_LOG")
    if chosen:
        return Path(chosen)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME")
    if not base:
        return None
    return Path(base) / "OmniAnalyzer" / "startup.log"


#: Where the log goes when the primary location cannot be written. Set once, so
#: every later line lands in the same file as the line that explains the move.
_FALLBACK_LOG: Path | None = None


def fallback_log_path() -> Path:
    """A log location that does not depend on the user profile being writable."""
    return Path(tempfile.gettempdir()) / "OmniAnalyzer" / "startup.log"


def _append(path: Path, line: str) -> None:
    """Write one line, creating the directory; raises ``OSError`` when it cannot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{line}\n")


def log_startup(line: str) -> None:
    """Append one line to the startup log, and never fail silently.

    A windowed build has no console: this file is the only evidence that the
    program started. Swallowing the write error left a packaged build that ran,
    exited with 0 and wrote nothing at all - no window, no message, no reason.
    So the write is retried in the temporary directory, the move is recorded in
    both the file and stderr, and only a total failure gives up - loudly.
    """
    global _FALLBACK_LOG  # noqa: PLW0603 - the retry target has to outlive the call
    path = _FALLBACK_LOG or startup_log_path()
    note = ""
    if path is None:
        path = fallback_log_path()
        note = (
            "OMNI-STARTUP-LOG-FALLBACK no log directory is known "
            "(LOCALAPPDATA and XDG_STATE_HOME are both unset)"
        )
    try:
        _append(path, line)
        if note:
            _append(path, note)
    except OSError as error:
        primary = path
        failure = error
    else:
        return
    _FALLBACK_LOG = fallback_log_path()
    try:
        _append(_FALLBACK_LOG, f"OMNI-STARTUP-LOG-FALLBACK {primary}: {failure}")
        _append(_FALLBACK_LOG, line)
    except OSError as second:
        try:
            print(
                f"OMNI-STARTUP-LOG-FAILED {primary}: {failure} / {_FALLBACK_LOG}: {second}",
                file=sys.stderr,
                flush=True,
            )
        except Exception:  # a build with no streams at all has nowhere left to write
            return


def log_target_report() -> dict[str, Any]:
    """Whether the startup log can be written, and where, without writing a line.

    The packaged gate asks this first: a build that cannot write its log looks
    exactly like a build that never started, and the two need different fixes.
    """
    path = _FALLBACK_LOG or startup_log_path() or fallback_log_path()
    parent = path.parent
    writable = False
    problem = ""
    try:
        parent.mkdir(parents=True, exist_ok=True)
        writable = os.access(parent, os.W_OK)
        if not writable:
            problem = f"{parent} is not writable"
    except OSError as error:
        problem = f"{parent}: {error}"
    return {
        "path": str(path),
        "parent": str(parent),
        "parent_writable": writable,
        "exists": path.exists(),
        "problem": problem,
    }


def _install_excepthook() -> None:
    """Record an unhandled exception instead of leaving only a traceback.

    A dump file goes beside the startup log as well, and ``faulthandler`` covers
    the hard crashes the interpreter never gets to report. Both are best effort:
    a machine where the folder cannot be written still logs exactly as before.
    """
    crashdump.install()

    def hook(kind: type[BaseException], error: BaseException, tb: Any) -> None:
        log_startup(f"{FAILED_MARKER} {kind.__name__}: {error}")
        log_startup("".join(traceback.format_exception(kind, error, tb)))
        crashdump.write_dump(kind, error, tb)
        # A traceback is for the log, not for the person in front of the window.
        sys.stderr.write(f"خطأ: {UNEXPECTED_ARABIC} ({UNEXPECTED_CODE})\n")

    sys.excepthook = hook


def _load_sample(connection: duckdb.DuckDBPyConnection, project_id: str) -> tuple[str, str]:
    """Write one sample project to a temp folder, load it, and name it."""
    project = next((item for item in list_projects() if item.project_id == project_id), None)
    if project is None:
        known = ", ".join(item.project_id for item in list_projects())
        raise SystemExit(f"مشروع نموذجي غير معروف: {project_id}؛ المتاح: {known}")
    directory = Path(tempfile.mkdtemp(prefix="omni-sample-"))
    written = materialise(project.project_id, directory)
    first = next(iter(written.values()))
    execute(ImportRequest(first, DEFAULT_TABLE), connection)
    return project.name, str(first)


def _load_file(
    connection: duckdb.DuckDBPyConnection,
    path: Path,
    sheet: str | None,
) -> tuple[str, str]:
    """Load a user's file through the import service."""
    request = ImportRequest(path, DEFAULT_TABLE, sheet=sheet)
    preview(request, limit=1)
    execute(request, connection)
    return path.name, str(path)


#: The themes the screens can draw today, in the order a reader meets them.
DRAWABLE_THEMES: tuple[str, ...] = ("light", "dark")


def build_window(argv: list[str] | None = None) -> tuple[Any, Any, dict[str, Any]]:
    """Parse the arguments, load the data and build the window."""
    parser = argparse.ArgumentParser(
        prog="omni-desktop",
        description="المحلل الاحترافي: افتح ملفًا أو مشروعًا نموذجيًا.",
    )
    parser.add_argument("--file", type=Path, help="ملف csv/tsv/xlsx/parquet لفتحه")
    parser.add_argument("--sheet", help="اسم ورقة الإكسل")
    parser.add_argument("--sample", default=DEFAULT_PROJECT, help="معرّف المشروع النموذجي")
    # The component library draws two modes. A third palette ships as tokens
    # (ui/tokens/high_contrast.json) but the screens cannot paint it yet, so
    # the command line does not offer it: a theme that kills --check is worse
    # than a theme that is not there.
    parser.add_argument("--theme", default="light")
    parser.add_argument("--check", action="store_true", help="ابنِ النافذة واخرج")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="شغّل وضع العرض التجريبي على مشروع نموذجي",
    )
    parser.add_argument("--version", action="version", version=f"OmniAnalyzer {__version__}")
    arguments = parser.parse_args(argv)
    if arguments.theme not in DRAWABLE_THEMES:
        raise SystemExit("الثيم ده لسه مش جاهز")

    connection = duckdb.connect()
    demo: DemoSession | None = None
    if arguments.file is not None:
        if not arguments.file.is_file():
            raise SystemExit(f"الملف غير موجود: {arguments.file}")
        label, source = _load_file(connection, arguments.file, arguments.sheet)
    elif arguments.demo:
        demo = open_demo_project(tempfile.mkdtemp(prefix="omni-demo-"), arguments.sample)
        first = demo.root / demo.files[0]
        execute(ImportRequest(first, DEFAULT_TABLE), connection)
        label, source = demo.project_name, str(first)
    else:
        label, source = _load_sample(connection, arguments.sample)

    app = create_app([])
    apply_theme(app, arguments.theme)
    window = main_window(
        _model(connection),
        dataset_label=label,
        theme_name=arguments.theme,
        templates=template_payloads(),
        previewer=_previewer,
        samples=sample_payloads(),
        frame=_frame(connection),
        demo=demo,
    )
    # Opening a file from the command line used to fill the table and nothing
    # else: the analysis, review and assurance screens still said "no table is
    # open yet", because the only code that wires them is the shell's own
    # post-load step and nothing called it on this path. This is the path a
    # Windows shortcut and "open with" take, so it is the first thing a reader
    # sees.
    if arguments.file is not None or arguments.demo:
        shell = getattr(window, "shell", None)
        after_load = getattr(shell, "_after_load", None)
        if callable(after_load):
            after_load(
                {
                    "dataset": label,
                    "rows": window.grid.model().rowCount(),
                    "columns": window.grid.model().columnCount(),
                }
            )
    manifest_env = os.environ.get("OMNI_UPDATE_MANIFEST")
    # The office build is not a commercial one: no licence badge, no activation
    # menu, no gate. A build made with OMNI_COMMERCIAL=1 gets all of it.
    commercial = (
        attach(
            window,
            CommercialContext(
                version=__version__,
                root=state_root(),
                manifest=Path(manifest_env) if manifest_env else None,
                target=Path(sys.executable).resolve().parent,
            ),
        )
        if commercial_build()
        else None
    )
    facts = {
        "version": __version__,
        "dataset": label,
        "source": source,
        "rows": window.grid.model().rowCount(),
        "columns": window.grid.model().columnCount(),
        "tabs": window.tabs.count(),
        "theme": arguments.theme,
        "demo": demo.project_id if demo is not None else "",
        "commercial": commercial_build(),
    }
    if arguments.check:
        # "open" is not a licence state: it says this build asks for none.
        facts["licence"] = commercial.status.state if commercial is not None else "open"
    return app, window, facts


def _load_packs_at_startup() -> None:
    """Load the domain and tax packs before the window opens, and log what loaded."""
    try:
        from omni.domain import loader  # noqa: PLC0415 - the packs are not needed at import
        from omni.fiscal import integrity  # noqa: PLC0415

        counts = loader.summary()
        tax = integrity.summary()
    except Exception as error:  # a broken pack must not stop the window from opening
        log_startup(f"packs: {type(error).__name__}: {error}")
        return
    log_startup(f"packs: {counts['packs_whole']}/{counts['packs']} domain packs whole")
    log_startup(f"packs: tax {tax['clean']}/{tax['packs']} clean")


def _apply_pending_update() -> None:
    """Finish a downloaded update before the window opens; never block start-up."""
    try:
        outcome = apply_pending(UpdatePaths(state_root()))
    except Exception as error:
        log_startup(f"OMNI-UPDATE-FAILED {type(error).__name__}: {error}")
        return
    if outcome is not None:
        log_startup(f"OMNI-UPDATE-{outcome.result.upper()} {outcome.version}")


def _frame(connection: duckdb.DuckDBPyConnection) -> Any:
    """A small copy of the table for the designer, or None when it cannot draw.

    The designer needs at least a label column and a value column; a one-column
    table gets no designer rather than a designer that fails on its first paint.
    """
    frame = connection.execute(
        f"SELECT * FROM {DEFAULT_TABLE} LIMIT 2000"  # noqa: S608 - DEFAULT_TABLE is a constant
    ).df()
    return frame if frame.shape[1] >= MIN_DESIGNER_COLUMNS else None


def _model(connection: duckdb.DuckDBPyConnection) -> Any:
    """The table model bound to the loaded table."""
    return DuckTableModel(connection, DEFAULT_TABLE)


def _previewer(path: str, sheet: str | None = None) -> dict[str, Any]:
    """Read a file's first rows for the import screen, from one sheet if asked."""
    return preview(ImportRequest(Path(path), DEFAULT_TABLE, sheet=sheet or None)).as_dict()


def report_ocr() -> int:
    """Print what OCR can do in this build, and exit.

    The windowed build has no console, so the answer to "does OCR work on this
    machine" has to be askable from a shell: which engine, which language folder,
    which languages. It needs no window and no Qt.
    """
    from omni.extract import ocr  # noqa: PLC0415 - only the diagnosis needs the reader

    languages = ocr.available_languages()
    data = ocr.tessdata_dir()
    sys.stdout.write(f"ocr engine: {ocr.TESSERACT or '(not found on PATH)'}\n")
    sys.stdout.write(f"tessdata: {data if data is not None else '(not found)'}\n")
    sys.stdout.write(f"languages: {', '.join(languages) if languages else '(none)'}\n")
    sys.stdout.write(f"arabic: {'yes' if 'ara' in languages else 'no'}\n")
    # Arabic is the language this product is for: a build whose engine cannot read
    # it is not a passing build, whatever else it has.
    return EXIT_OK if "ara" in languages else EXIT_FAILURE


def main(argv: list[str] | None = None) -> int:
    """Open the window, or report what it would hold when ``--check`` is given.

    ``argv`` is what this process was asked to do, not ``sys.argv``: a built
    application reaches this function through ``omni.launcher``, which passes the
    arguments it was given. When those arguments ask for a parser child, this
    answers as one and never builds a window.
    """
    # First statement, before argument parsing and before anything heavy: a
    # multiprocessing child re-runs this entry point, and without this call it
    # starts a window or a second app instead of the job it was given. The OCR
    # path spawns that way, so without this line a built app loops or dies there.
    multiprocessing.freeze_support()
    # Before the log, before the window, before any import that can fail: one
    # line on stderr. A windowed build has no console, but a build that dies
    # before this line and one that dies after it are different bugs, and this
    # is the only marker that tells them apart without a debugger.
    try:
        target = log_target_report()
        print(
            f"OMNI-STARTUP-ENTER pid={os.getpid()} log={target['path']} "
            f"writable={target['parent_writable']}",
            file=sys.stderr,
            flush=True,
        )
    except Exception:  # noqa: S110 - reporting must never be the thing that stops the app
        pass
    tokens = list(sys.argv[1:] if argv is None else argv)
    if "--ocr-check" in tokens:
        return report_ocr()
    request = worker_request(tokens)
    if request is not None:
        return run_worker(*request)
    log_startup(f"{STARTUP_MARKER} {__version__} pid={os.getpid()}")
    _install_excepthook()
    try:
        return _run(tokens)
    except OmniError as error:
        # A deliberate failure has a sentence and a code. The reader gets the
        # sentence; the traceback goes to the log.
        log_startup(f"{FAILED_MARKER} {error.code}: {error.message}")
        log_startup(traceback.format_exc())
        sys.stderr.write(f"خطأ: {error.message} ({error.code})\n")
        return EXIT_FAILURE
    except Exception as error:  # the windowed build has no console to print to
        log_startup(f"{FAILED_MARKER} {type(error).__name__}: {error}")
        log_startup(traceback.format_exc())
        sys.stderr.write(f"خطأ: {UNEXPECTED_ARABIC} ({UNEXPECTED_CODE})\n")
        return EXIT_FAILURE


def _prune_old_exports() -> None:
    """Drop exported files older than a week, so the folder cannot grow for ever.

    An export is a file the reader is handed the path of, so it stays after the
    window closes. It is the one folder that survives the process, so it is the
    one that would grow without a limit: a year of sessions would leave thousands
    of files with nothing saying which are stale. Nothing newer than a week is
    touched, and a failure here never stops the window from opening.
    """
    try:
        removed = prune_exports()
    except OSError as error:  # a startup that cannot tidy is still a startup
        log_startup(f"export pruning skipped: {error}")
        return
    if removed:
        log_startup(f"pruned {removed} exported file(s) older than {EXPORT_KEEP_DAYS} days")


def _run(argv: list[str] | None = None) -> int:
    """Build the window and hand control to it."""
    _load_packs_at_startup()
    _prune_old_exports()
    _apply_pending_update()
    app, window, facts = build_window(argv)
    log_startup(f"{WINDOW_TITLE_MARKER}{window.windowTitle()}")
    if "--check" in (argv if argv is not None else sys.argv[1:]):
        sys.stdout.write(
            "OmniAnalyzer {version}: {dataset} • {rows} صفًا • {columns} عمودًا • "
            "{tabs} تبويبًا • المظهر {theme}\n".format(**facts)
        )
        # A number that is computed and never printed is not measured: the build
        # gate reads these two off the printed line, not out of the code.
        sys.stdout.write("commercial={commercial} licence={licence}\n".format(**facts))
        window.close()
        return EXIT_OK
    window.resize(1440, 900)
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
