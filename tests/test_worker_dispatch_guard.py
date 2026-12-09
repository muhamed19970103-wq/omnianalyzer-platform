"""غطاء العقد اللي الملفات الضايعة كانت بتحميه: العامل بيقرا من stdin وبيرد على stdout.

الأصل من `72666eb5` مش موجود في الأرشيف، فالملفات دي اتكتبت من جديد بنفس العقد
مش بنفس الكود: العاملان (القارئ والإضافة) بيتشغّلوا في **عملية حقيقية** بالشكل
اللي الـexe المبنية بتستخدمه — بالعلم، وكمان `-m module` للتوافق — وبيقراوا طلبًا
من stdin ويردّوا على stdout برد مش فاضي وexit 0. ولو موديول عامل مش مذكور في
`packaging/omnianalyzer.spec`، الاختبار بيفشل: ده اللي ضيّع `omni.plugins.worker`
من البناء.
"""

from __future__ import annotations

import json
import os
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

from omni.core.frozen import (
    PARSER_WORKER_FLAG,
    PARSER_WORKER_MODULE,
    PLUGIN_WORKER_FLAG,
    PLUGIN_WORKER_MODULE,
    WORKERS,
    worker_command,
)
from omni.imports import ImportRequest

ROOT = Path(__file__).resolve().parents[1]
SALES = ROOT / "examples" / "sales.csv"
TIMEOUT = 180


def _environment() -> dict[str, str]:
    environment = dict(os.environ)
    existing = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(ROOT / "src"), existing) if part
    )
    environment["QT_QPA_PLATFORM"] = "offscreen"
    return environment


def _run_child(arguments: list[str], payload: bytes) -> subprocess.CompletedProcess[bytes]:
    """Start the frozen entry point as a worker, the way the built app does."""
    return subprocess.run(  # noqa: S603 - our own interpreter running our own module
        [sys.executable, "-m", "omni.launcher", *arguments],
        input=payload,
        check=False,
        capture_output=True,
        timeout=TIMEOUT,
        cwd=str(ROOT),
        env=_environment(),
    )


@pytest.mark.parametrize("arguments", [[PARSER_WORKER_FLAG], ["-m", PARSER_WORKER_MODULE]])
def test_the_reader_worker_answers_a_request_on_stdin(arguments: list[str]) -> None:
    """القارئ: طلب على stdin، ورد على stdout، وخروج بصفر."""
    payload = pickle.dumps(
        ("preview", (ImportRequest(SALES, "src"), 3)), protocol=pickle.HIGHEST_PROTOCOL
    )

    finished = _run_child(arguments, payload)

    assert finished.returncode == 0, finished.stderr.decode("utf-8", "replace")[-2000:]
    assert finished.stdout, "the reader worker answered nothing on stdout"
    status, result = pickle.loads(finished.stdout)  # noqa: S301 - written by our own child
    assert status == "ok"
    assert result.row_count == 5
    assert len(result.rows) == 3


@pytest.mark.parametrize("arguments", [[PLUGIN_WORKER_FLAG], ["-m", PLUGIN_WORKER_MODULE]])
def test_the_plugin_worker_answers_a_request_on_stdin(
    arguments: list[str], tmp_path: Path
) -> None:
    """الإضافة: نفس العقد، والرد JSON مش فاضي."""
    entry = tmp_path / "probe_plugin.py"
    entry.write_text(
        "def run(payload):\n"
        '    return {"probe": payload.get("probe", ""), "answer": 42}\n',
        encoding="utf-8",
    )
    request = json.dumps({"entry": str(entry), "callable": "run", "payload": {"probe": "ok"}})

    finished = _run_child(arguments, request.encode("utf-8"))

    assert finished.returncode == 0, finished.stderr.decode("utf-8", "replace")[-2000:]
    assert finished.stdout, "the plugin worker answered nothing on stdout"
    answer = json.loads(finished.stdout)
    assert answer == {"ok": True, "value": {"probe": "ok", "answer": 42}}


def test_a_frozen_build_starts_each_worker_with_its_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """في المبنية كل عامل بيتبعت بعلمه، مش بـ`-m`."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    for flag, module in WORKERS.items():
        assert worker_command(flag, module) == [sys.executable, flag]


def test_the_build_recipe_carries_every_worker() -> None:
    """البناء من غير موديول عامل = exe مالوش عامل. ده اللي ضيّع الإضافات."""
    spec = (ROOT / "packaging" / "omnianalyzer.spec").read_text(encoding="utf-8")

    missing = [module for module in WORKERS.values() if f'"{module}"' not in spec]
    assert not missing, f"worker modules the build would not carry: {missing}"
