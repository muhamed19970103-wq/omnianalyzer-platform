"""بوابة البناء: الملف التنفيذي المبني هو اللي بيتقاس، مش المصدر.

السويت كانت ٤٣٢٣ اختبار و٠ فشل، والنسخة المبنية على ويندوز كانت بتقفل على أي
ملف: الاختبارات بتجري من المصدر وعلى لينكس، ولينكس بيعمل `fork` للقارئ — يعني
الطريق الوحيد اللي ويندوز بيمشيه (عملية جديدة بنفس الـexe) ما كانش بيتنفذ ولا مرة.

البوابة دي بتشغّل الـexe نفسه على ملف حقيقي بـ`--check`، وتلزم:

* يخرج بصفر،
* يطبع سطر النافذة وفيه `commercial=` و`licence=`،
* سطر السجل فيه `window-title=` (يعني النافذة اتبنت فعلًا)،
* سطر السجل مفيهوش `OMNI-STARTUP-FAILED`،
* اسم الملف اللي اتبعت هو اللي ظهر كاسم الجدول (يعني الملف اتقرأ من حدّ القارئ).

أي بناء بيسقط واحدة من دول = بناء مرفوض، مهما كانت السويت خضرا.

    python scripts/gate_built_exe.py --exe dist/OmniAnalyzer/OmniAnalyzer.exe
    python scripts/gate_built_exe.py --source          # نفس البوابة على الشجرة
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# The gate measures the tree it lives in, not whatever copy is installed: the
# payload it sends to the parser child has to be the same classes the build has.
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
DEFAULT_FILE = ROOT / "examples" / "sales.csv"
GATE_TIMEOUT = 300.0


def _environment(log: Path, *, source: bool) -> dict[str, str]:
    """The environment the gate runs under.

    A built application is measured on its own: no ``PYTHONPATH`` is injected, so
    a module the build forgot cannot be borrowed from the source tree. Only the
    source run needs the tree on the path.
    """
    environment = dict(os.environ)
    environment["OMNI_STARTUP_LOG"] = str(log)
    environment["QT_QPA_PLATFORM"] = "offscreen"
    if source:
        existing = environment.get("PYTHONPATH", "")
        environment["PYTHONPATH"] = os.pathsep.join(
            part for part in (str(ROOT / "src"), existing) if part
        )
    return environment


def _command(exe: Path | None, file: Path) -> list[str]:
    """The exact command line the gate runs: the build itself, or the source tree."""
    if exe is not None:
        return [str(exe), "--file", str(file), "--check"]
    return [sys.executable, "-m", "omni.launcher", "--file", str(file), "--check"]


def _parser_child(exe: Path | None, file: Path, timeout: float) -> tuple[bool, str]:
    """Ask the build to be a parser child and read a real file through that boundary.

    This is the boundary the Windows build died on. The build is asked the same
    way the app asks itself: one flag, one pickled request on standard input, one
    outcome back.
    """
    from omni.imports import ImportRequest  # noqa: PLC0415 - only the payload needs it
    from omni.readers.isolate import PARSER_WORKER_FLAG  # noqa: PLC0415

    payload = pickle.dumps(
        ("preview", (ImportRequest(file, "src"), 3)), protocol=pickle.HIGHEST_PROTOCOL
    )
    if exe is not None:
        command = [str(exe), PARSER_WORKER_FLAG]
    else:
        command = [sys.executable, "-m", "omni.launcher", PARSER_WORKER_FLAG]
    with tempfile.TemporaryDirectory(prefix="omni-gate-child-") as folder:
        environment = _environment(Path(folder) / "child.log", source=exe is None)
        try:
            finished = subprocess.run(  # noqa: S603 - the build under test, no shell
                command,
                input=payload,
                check=False,
                capture_output=True,
                timeout=timeout,
                cwd=str(ROOT),
                env=environment,
            )
        except (subprocess.TimeoutExpired, OSError) as error:
            return False, f"the parser child did not answer: {error}"
    if finished.returncode != 0:
        tail = finished.stderr.decode("utf-8", "replace").strip()[-500:]
        return False, f"the parser child exited {finished.returncode}: {tail}"
    try:
        status, result = pickle.loads(finished.stdout)  # noqa: S301 - written by our own build
    except Exception as error:  # noqa: BLE001 - any unreadable answer is a failure
        return False, f"the parser child answered with something unreadable: {error}"
    if status != "ok":
        return False, f"the parser child reported {status}: {result}"
    if getattr(result, "row_count", 0) < 1:
        return False, "the parser child read the file but found no rows"
    return True, ""


def _window_title(log_text: str) -> str:
    """The title the built window carried, from the startup log."""
    for line in log_text.splitlines():
        if line.startswith("window-title="):
            return line.split("=", 1)[1]
    return ""


def run_gate(exe: Path | None, file: Path, timeout: float = GATE_TIMEOUT) -> dict[str, Any]:
    """Run the build once and report every check with its own verdict."""
    with tempfile.TemporaryDirectory(prefix="omni-gate-") as folder:
        log = Path(folder) / "startup.log"
        try:
            finished = subprocess.run(  # noqa: S603 - the build under test, no shell
                _command(exe, file),
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(ROOT),
                env=_environment(log, source=exe is None),
            )
            stdout, stderr, code = finished.stdout, finished.stderr, finished.returncode
        except subprocess.TimeoutExpired:
            stdout, stderr, code = "", f"the build did not finish within {timeout:.0f}s", -1
        except OSError as error:
            stdout, stderr, code = "", f"the build could not be started: {error}", -1
        log_text = log.read_text(encoding="utf-8") if log.is_file() else ""

    child_ok, child_note = _parser_child(exe, file, timeout)
    checks = {
        "exit": code == 0,
        "summary": "OmniAnalyzer" in stdout,
        "licence_printed": "commercial=" in stdout and "licence=" in stdout,
        "window_built": "window-title=" in log_text,
        # rc == 0 alone let this defect through: the app must actually open the
        # file, so the window it built has to name that file.
        "window_title_has_file": _window_title(log_text).find(file.stem) >= 0,
        "no_failure_line": "OMNI-STARTUP-FAILED" not in log_text,
        "file_opened": file.name in stdout,
        "parser_child": child_ok,
    }
    notes = {"parser_child": child_note}
    return {
        "target": str(exe) if exe is not None else "source",
        "file": str(file),
        "exit_code": code,
        "checks": checks,
        "notes": {name: note for name, note in notes.items() if note},
        "passed": all(checks.values()),
        "stdout": stdout.strip(),
        "stderr": stderr.strip()[-4000:],
        "log": log_text.strip()[-4000:],
    }


def main(argv: list[str] | None = None) -> int:
    """Run the gate and print one verdict per check."""
    parser = argparse.ArgumentParser(prog="gate-built-exe", description="بوابة البناء")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--exe", type=Path, help="الملف التنفيذي المبني")
    target.add_argument("--source", action="store_true", help="نفس البوابة على الشجرة")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE, help="ملف حقيقي يتفتح")
    parser.add_argument("--timeout", type=float, default=GATE_TIMEOUT)
    parser.add_argument("--json", action="store_true", help="اطبع النتيجة كـJSON")
    arguments = parser.parse_args(argv)

    exe = arguments.exe
    if exe is not None and not exe.is_file():
        sys.stderr.write(f"الملف التنفيذي مش موجود: {exe}\n")
        return 2
    if not arguments.file.is_file():
        sys.stderr.write(f"ملف الاختبار مش موجود: {arguments.file}\n")
        return 2

    report = run_gate(exe, arguments.file, arguments.timeout)
    if arguments.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        for name, verdict in report["checks"].items():
            sys.stdout.write(f"{'PASS' if verdict else 'FAIL'}  {name}\n")
        for name, note in report["notes"].items():
            sys.stdout.write(f"      {name}: {note}\n")
        if report["stdout"]:
            sys.stdout.write(f"--- stdout ---\n{report['stdout']}\n")
        if not report["passed"] and report["stderr"]:
            sys.stdout.write(f"--- stderr ---\n{report['stderr']}\n")
        sys.stdout.write(f"gate: {'PASSED' if report['passed'] else 'REJECTED'}\n")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
