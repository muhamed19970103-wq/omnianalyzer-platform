"""حدّ العامل المعزول: قارئ بيقع ما بيوقّعش البرنامج معاه.

برومبت 1 بند «Isolated worker processes for risky parsers» — الدليل
`omni/readers/isolate.py` — والناقص كان **مفيش اختبار على الوحدة**. الاختبار ده
بيثبت العقد نفسه: نتيجة بتعدّي، استثناء بيوصل كخطأ مفهوم، عملية بتموت من غير
كلمة بترجع كفشل مش كسقوط للتطبيق، وعملية بتعلّق بتتقتل بعد مهلتها وبتبطّل
تضرب نبض. وأي واحدة منهم ما بتأثرش على اللي بعدها.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from omni.readers import isolate

PROBE = "tests.isolate_probe"


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def probe_is_importable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The spawned child has to be able to import the probe module by name.

    A forked child inherits the parent's ``sys.path``; a spawned one starts from
    the environment it is given. Without this the Windows route reaches the child
    as "no module named tests", which is a fact about the test's own import path
    and not about the reader.
    """
    environment = dict(os.environ)
    parts = [str(ROOT), environment.get("PYTHONPATH", "")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(part for part in parts if part))


@pytest.fixture(autouse=True)
def tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    """The four probes, registered the way a reader is registered."""
    table = {
        **isolate.TASKS,
        "probe_returns": (PROBE, "returns"),
        "probe_raises": (PROBE, "raises"),
        "probe_dies": (PROBE, "dies"),
        "probe_hangs": (PROBE, "hangs"),
        "probe_heartbeat": (PROBE, "heartbeat"),
    }
    monkeypatch.setattr(isolate, "TASKS", table)


def test_a_result_crosses_the_boundary() -> None:
    """النتيجة بترجع زي ما هي، والقراءة بتشتغل في عملية تانية مش هنا."""
    assert isolate.run("probe_returns", ({"rows": 3},)) == {"rows": 3}


def test_an_exception_in_the_child_is_reported_and_the_app_lives() -> None:
    """استثناء جوه الطفل بيوصل كخطأ، والعملية اللي بعده بتشتغل عادي."""
    with pytest.raises(Exception, match="the reader gave up") as caught:
        isolate.run("probe_raises", ("the reader gave up",))
    assert "the reader gave up" in str(caught.value)

    assert isolate.run("probe_returns", ("still alive",)) == "still alive"


def test_a_child_that_dies_without_a_word_is_a_failure_not_a_crash() -> None:
    """عملية بتموت بكود خروج: فشل بيتقال، مش سقوط للتطبيق."""
    with pytest.raises(isolate.IsolationError) as caught:
        isolate.run("probe_dies", (7,))
    # A child that exits without writing a word is reported as that, and the code
    # is in the message when the platform lets the parent read it.
    assert "died without reporting" in str(caught.value) or "code 7" in str(caught.value)

    assert isolate.run("probe_returns", ("after the crash",)) == "after the crash"


def test_a_child_that_hangs_is_stopped_and_stops_beating(tmp_path: Path) -> None:
    """عملية بتعلّق: بتتقتل بعد المدة، ونبضها بيقف — يعني اتقتلت فعلًا."""
    beat = tmp_path / "beat.txt"
    started = time.monotonic()

    with pytest.raises(isolate.IsolationError) as caught:
        isolate.run("probe_heartbeat", (str(beat), 30.0), timeout=2.0)

    elapsed = time.monotonic() - started
    assert elapsed < 25.0, "the timeout did not stop the child"
    assert "did not finish" in str(caught.value) or "stopped" in str(caught.value)

    # The child kept beating while it ran, then the kill stopped it: a file that
    # never changed would mean the child never started.
    assert beat.exists()
    first = beat.read_text(encoding="utf-8")
    time.sleep(0.6)
    assert beat.read_text(encoding="utf-8") == first, "the child is still running after the kill"


def test_a_task_the_caller_registered_crosses_a_spawned_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The route Windows takes: no fork, so the child is a fresh interpreter.

    A fresh interpreter has an empty registry, so a task the caller registered
    itself - which is how a plugin's reader arrives - used to fail there with a
    ``KeyError`` for a task the parent had just run. Removing ``os.fork`` here
    runs the Windows route on whatever machine the suite is on.
    """
    monkeypatch.delattr(os, "fork", raising=False)
    assert not hasattr(os, "fork")

    assert isolate.run("probe_returns", ({"rows": 3},)) == {"rows": 3}

    with pytest.raises(Exception, match="the reader gave up") as caught:
        isolate.run("probe_raises", ("the reader gave up",))
    assert "the reader gave up" in str(caught.value)


def test_a_task_that_is_not_registered_fails_loudly() -> None:
    """مهمة مش مسجّلة: خطأ واضح، ومفيش عملية بتتبعت بالغلط."""
    with pytest.raises(KeyError):
        isolate.run("probe_does_not_exist", ())


def test_the_boundary_is_a_different_process() -> None:
    """القارئ بيشتغل في عملية تانية، مش في عملية التطبيق.

    الدليل إن العملية الأب مش متلوّثة: `in_child()` بتفضل False بعد الاستدعاء،
    والقيمة بتعدّي من الطرف التاني.
    """
    assert isolate.in_child() is False
    assert isolate.run("probe_returns", ("from the child",)) == "from the child"
    assert isolate.in_child() is False
