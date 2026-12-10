"""حدّ القارئ المعزول: المبنية بتطلب طفلها من نفسها بعلم، مش بـ`-m`.

النسخة المبنية على ويندوز كانت بتقفل على أي ملف قبل ما النافذة تظهر:

    omni-desktop: error: unrecognized arguments: -m omni.readers.worker

`sys.executable` في المبنية هو الـexe نفسه، والـexe مالوش `-m`. الاختبارات كلها
كانت بتجري من المصدر وعلى لينكس، ولينكس بيعمل `fork` — يعني الطريق الوحيد اللي
ويندوز بيمشيه (`_spawned`) ما كانش بيتنفذ في أي اختبار. الملف ده بيثبته.
"""

from __future__ import annotations

import os
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from omni import desktop
from omni.imports import ImportRequest
from omni.readers import isolate

ROOT = Path(__file__).resolve().parents[1]
SALES = ROOT / "examples" / "sales.csv"


def test_a_frozen_build_asks_the_exe_for_a_parser_child(monkeypatch: pytest.MonkeyPatch) -> None:
    """في المبنية: نفس الـexe ومعاه علم، ومفيش `-m` في الأمر خالص."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    command = isolate.command()

    assert command == [sys.executable, isolate.PARSER_WORKER_FLAG]
    assert "-m" not in command
    assert isolate.WORKER_MODULE not in command


def test_a_source_run_asks_the_interpreter_for_the_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """ومن المصدر: بايثون والموديول، زي ما كان."""
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert isolate.command() == [sys.executable, "-m", isolate.WORKER_MODULE]


def test_the_spawned_parser_is_started_with_that_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_spawned` بيستخدم الأمر المحسوب، مش أمر مكتوب بالإيد جواه."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    seen: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        seen.append(list(command))
        return subprocess.CompletedProcess(command, returncode=2, stdout=b"", stderr=b"boom")

    monkeypatch.setattr(isolate.subprocess, "run", fake_run)

    with pytest.raises(isolate.IsolationError):
        isolate._spawned("preview", (ImportRequest(SALES, "src"),), 5.0)

    assert seen == [[sys.executable, isolate.PARSER_WORKER_FLAG]]


def test_the_launcher_answers_as_a_parser_child_in_a_real_process() -> None:
    """عملية حقيقية بالعلم: تقرا الطلب من stdin وترجّع النتيجة، من غير نافذة."""
    payload = pickle.dumps(
        ("preview", (ImportRequest(SALES, "src"), 3)), protocol=pickle.HIGHEST_PROTOCOL
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    environment["QT_QPA_PLATFORM"] = "offscreen"

    finished = subprocess.run(  # noqa: S603 - our own interpreter running our own module
        [sys.executable, "-m", "omni.launcher", isolate.PARSER_WORKER_FLAG],
        input=payload,
        check=False,
        capture_output=True,
        timeout=180,
        cwd=str(ROOT),
        env=environment,
    )

    assert finished.returncode == 0, finished.stderr.decode("utf-8", "replace")[-2000:]
    status, result = pickle.loads(finished.stdout)  # noqa: S301 - written by our own child
    assert status == "ok"
    assert type(result).__name__ == "ImportPreview"
    assert len(result.rows) == 3
    assert result.row_count == 5


def test_the_desktop_main_answers_the_parser_flag_without_a_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ولو النداء جه على `desktop.main` بالعلم، يرد كطفل وميبنيش نافذة."""
    seen: list[tuple[str, list[str]]] = []

    def fake_worker(module: str, rest: list[str]) -> int:
        seen.append((module, rest))
        return 7

    monkeypatch.setattr(desktop, "run_worker", fake_worker)

    def explode(*_args, **_kwargs):  # noqa: ANN002, ANN003, ANN202 - must not be called
        raise AssertionError("the window was built for a parser child")

    monkeypatch.setattr(desktop, "build_window", explode)

    assert desktop.main([isolate.PARSER_WORKER_FLAG]) == 7
    assert seen == [("omni.readers.worker", [])]


def test_check_prints_the_licence_state_and_whether_the_build_is_commercial() -> None:
    """اللي بيتحسب لازم يطبع: `commercial` و`licence` كانوا بيتحسبوا ومش بيتطبعوا."""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    environment["QT_QPA_PLATFORM"] = "offscreen"

    finished = subprocess.run(
        [sys.executable, "-m", "omni.launcher", "--check"],
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
        cwd=str(ROOT),
        env=environment,
    )

    assert finished.returncode == 0, finished.stderr[-2000:]
    assert "commercial=" in finished.stdout
    assert "licence=" in finished.stdout


def test_a_deliberate_failure_prints_one_arabic_line_and_no_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """الفشل المتعمّد: سطر عربي واحد بالكود، والـtraceback في اللوج مش على الشاشة."""
    from omni.core.exceptions import OmniError  # noqa: PLC0415 - the error the reader sees

    monkeypatch.setenv("OMNI_STARTUP_LOG", str(tmp_path / "startup.log"))

    def explode(_argv: list[str] | None = None) -> None:
        raise OmniError("تعذّر قراءة الملف", code="OMNI-IO-010")

    monkeypatch.setattr(desktop, "build_window", explode)

    assert desktop.main(["--check"]) == desktop.EXIT_FAILURE

    captured = capsys.readouterr()
    assert "خطأ: تعذّر قراءة الملف (OMNI-IO-010)" in captured.err
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out
    log = (tmp_path / "startup.log").read_text(encoding="utf-8")
    assert "OMNI-IO-010" in log
    assert "Traceback" in log


def test_a_spawned_preview_survives_a_build_with_no_module_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """الطريق اللي ويندوز بيمشيه بالظبط: الـexe نفسه، ومفيش `-m` يتقبل.

    البوابة هنا شيم بيشتغل زي المبنية: بيفشل لو اتبعتله `-m`، وبيشتغل لو اتبعتله
    العلم. لو `command()` رجعت `-m` تاني، القراءة بتموت بالرسالة اللي المستخدم شافها.
    """
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))

    if os.name == "nt":
        # Windows cannot run a script as an executable: `Popen` on a shell script
        # is WinError 193, "%1 is not a valid Win32 application", which is what
        # this test hit there. A copy of the interpreter is a real image, and the
        # one word after it is a script path: the same shape the build uses for
        # its flag, one argument and no `-m`. That is the claim being measured -
        # `_spawned` starts the command the rule built, verbatim, and a real
        # preview comes back from a real process.
        shim = tmp_path / "omni-desktop.exe"
        shutil.copy2(sys.executable, shim)
        stand_in = tmp_path / "omni-desktop-child.py"
        stand_in.write_text(
            "import sys\nfrom omni.readers.worker import main\nraise SystemExit(main())\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(isolate, "PARSER_WORKER_FLAG", str(stand_in))
        monkeypatch.setattr(sys, "executable", str(shim))
        assert isolate.command() == [str(shim), str(stand_in)]
    else:
        shim = tmp_path / "omni-desktop"
        shim.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "-m" ]; then\n'
            '  echo "omni-desktop: error: unrecognized arguments: $1 $2" >&2\n'
            "  exit 2\n"
            "fi\n"
            f'exec "{sys.executable}" -m omni.launcher "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(0o755)
        monkeypatch.setattr(sys, "executable", str(shim))
        assert isolate.command() == [str(shim), isolate.PARSER_WORKER_FLAG]

    preview = isolate._spawned("preview", (ImportRequest(SALES, "src"), 3), 120.0)

    assert type(preview).__name__ == "ImportPreview"
    assert preview.row_count == 5
    assert len(preview.rows) == 3


def test_the_rule_lives_in_one_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """`worker_command` هي القاعدة الوحيدة: مبنية بتاخد العلم، مصدرية بتاخد `-m`."""
    from omni.core.frozen import worker_command  # noqa: PLC0415 - the rule itself

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert worker_command("--flag", "omni.mod") == [sys.executable, "--flag"]

    monkeypatch.delattr(sys, "frozen", raising=False)
    assert worker_command("--flag", "omni.mod") == [sys.executable, "-m", "omni.mod"]


def test_the_plugin_child_uses_the_same_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """الإضافات كانت بتكتب `-m` بإيدها كمان، فكانت هتفضل مكسورة في المبنية.

    الحارس بيقيس **الأمر** اللي الطفل بيتشغّل بيه، مش الدالة اللي بتشغّله. لين B
    حوّل الإطلاق من `subprocess.run` لـ`subprocess.Popen` عشان Windows Job Object
    والـtimeout، فالاعتراض بقى على `Popen`. الإطلاق نفسه بيتوقف هنا برمي `OSError`
    من `Popen`، والكود بيحوّله لنتيجة فاشلة، فمفيش عملية بتتشغّل فعلًا.
    """
    from omni.plugins import sandbox  # noqa: PLC0415 - the plugin host

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    seen: list[list[str]] = []

    def fake_popen(command: list[str], **_kwargs: object) -> object:
        seen.append(list(command))
        raise OSError("stop here")

    monkeypatch.setattr(sandbox.subprocess, "Popen", fake_popen)
    manifest = type(
        "Manifest",
        (),
        {
            "directory": Path(),
            "entry": Path("plugin.py"),
            "callable_name": "run",
            "plugin_id": "demo",
        },
    )()
    result = sandbox.run_in_sandbox(manifest, {}, timeout_s=1.0)

    assert seen == [[sys.executable, sandbox.PLUGIN_WORKER_FLAG]]
    assert not result.ok
    assert "stop here" in (result.error or "")


def test_desktop_answers_the_plugin_flag_without_a_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ولو النداء جه بعلم الإضافات، يرد كطفل إضافات وميبنيش نافذة."""
    from omni.core.frozen import PLUGIN_WORKER_FLAG  # noqa: PLC0415

    seen: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(
        desktop, "run_worker", lambda module, rest: (seen.append((module, rest)), 9)[1]
    )

    def explode(*_args, **_kwargs):  # noqa: ANN002, ANN003, ANN202 - must not be called
        raise AssertionError("the window was built for a plugin child")

    monkeypatch.setattr(desktop, "build_window", explode)

    assert desktop.main([PLUGIN_WORKER_FLAG]) == 9
    assert seen == [("omni.plugins.worker", [])]


def test_the_entry_point_frees_multiprocessing_before_anything_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`freeze_support()` أول سطر: طفل multiprocessing بيعيد تشغيل الـentry point.

    من غيرها، spawn في المبنية بيعيد تشغيل البرنامج نفسه بدل ما يشغّل الشغل اللي
    اتبعتله — وده مسار الصور والـOCR كله.
    """
    order: list[str] = []

    def fake_freeze() -> None:
        order.append("freeze_support")

    def fake_build(_argv: list[str] | None = None):  # noqa: ANN202 - stands in for build_window
        order.append("build_window")
        raise RuntimeError("stop here")

    monkeypatch.setattr(desktop.multiprocessing, "freeze_support", fake_freeze)
    monkeypatch.setattr(desktop, "build_window", fake_build)
    monkeypatch.setenv("OMNI_STARTUP_LOG", str(tmp_path / "startup.log"))

    desktop.main(["--check"])

    assert order == ["freeze_support", "build_window"]


def test_no_module_switch_is_written_by_hand_anywhere_but_the_rule() -> None:
    """مفيش مكان تالت بيكتب `-m` بإيده، وإلا العيب بيرجع من الباب التاني."""
    offenders: list[str] = []
    for path in (ROOT / "src" / "omni").rglob("*.py"):
        if path.name == "frozen.py" or "__pycache__" in path.parts:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if '"-m"' in line or "'-m'" in line:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{number}")

    assert not offenders, f"module switch written by hand: {offenders}"


def test_a_child_request_is_read_in_both_forms() -> None:
    """العلم الصريح، وكمان `-m module` للتوافق مع أي مستدعي قديم."""
    from omni.core.frozen import worker_request  # noqa: PLC0415 - the distributor

    assert worker_request(["--omni-parser-worker"]) == ("omni.readers.worker", [])
    assert worker_request(["-m", "omni.plugins.worker"]) == ("omni.plugins.worker", [])
    assert worker_request(["--check"]) is None
    assert worker_request(["-m", "omni.ui.app"]) is None


def test_every_spawn_site_in_the_package_goes_through_the_rule() -> None:
    """أي مكان في `src/` بيشغّل بايثون تاني لازم يستخدم `worker_command`.

    الاختبار اللي كان غايب: السويت كانت بتختبر الدوال، ومحدش بصّ على المواضع اللي
    بتولّد عاملًا جديدًا. مكان واحد بيكتب `sys.executable` بإيده = عيب مبني جديد.
    """
    import ast  # noqa: PLC0415 - only this test needs the parse

    spawners = {"run", "Popen", "check_output", "call", "check_call"}
    #: The one place that starts a plain script file, not a module: the scenario
    #: that needs a real child to kill. There is no module switch to get wrong.
    runs_a_script_not_a_module = {"src/omni/extract/workers.py"}
    for allowed in runs_a_script_not_a_module:
        assert (ROOT / allowed).is_file(), f"allowlist points at nothing: {allowed}"
    offenders: list[str] = []
    for path in (ROOT / "src" / "omni").rglob("*.py"):
        if path.name == "frozen.py" or "__pycache__" in path.parts:
            continue
        if path.relative_to(ROOT).as_posix() in runs_a_script_not_a_module:
            continue
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name not in spawners:
                continue
            segment = ast.get_source_segment(text, node) or ""
            if "sys.executable" not in segment:
                continue
            if "worker_command(" in segment:
                continue
            offenders.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")

    assert not offenders, f"a child is started without the shared rule: {offenders}"
