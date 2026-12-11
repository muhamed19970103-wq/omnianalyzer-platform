r"""حارس الحذف لازم يتعامل مع المسارات بأي شكل بيتكتب بيه على ويندوز.

ويندوز بيعدّ `C:\\Windows` و`c:/windows` و`C:\\WINDOWS` مجلد واحد. المقارنة
النصية القديمة كانت case-sensitive، فمسار بحروف صغيرة كان بيعدّي من الحارس في
عملية حذف. التستات دي بتشتغل على لينكس بنصوص ويندوز، فبتختبر القاعدة نفسها
مش سلوك `os.path.normcase` على المنصة اللي شغالة.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.security.purge import _is_system_dir


@pytest.mark.parametrize(
    "path",
    [
        "c:\\windows",
        "C:\\WINDOWS",
        "C:\\Windows",
        "c:/windows",
        "C:\\Windows\\System32",
        "C:\\Program Files\\App",
        "C:\\",
        "/",
        "/usr/lib",
        "/etc",
        "/tmp",  # noqa: S108 - a denylist input, not a temp path
    ],
)
def test_a_system_folder_is_refused(path: str) -> None:
    assert _is_system_dir(Path(path)) is True


@pytest.mark.parametrize(
    "path",
    [
        "C:\\Windows.old",
        "C:\\Users\\someone",
        "C:\\Users\\someone\\projects\\acme",
        "/home/someone/projects/acme",
        "/tmp/omni-bench",  # noqa: S108 - a test path, not a temp file
        "D:\\projects\\acme",
    ],
)
def test_people_work_is_not_a_system_folder(path: str) -> None:
    assert _is_system_dir(Path(path)) is False
