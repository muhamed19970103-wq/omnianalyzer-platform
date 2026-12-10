r"""هل الملف مقفول على صاحبه بس؟ سؤال ليه إجابة مختلفة على كل منصة.

على POSIX الإجابة في `st_mode`. على ويندوز مفيش بتات صلاحيات POSIX أصلاً: كل ملف
بيرجّع `0o666` (33206)، فالـmode مش بيقول حاجة، والتوكيد القديم `== 0o600` كان
بيفشل على ويندوز مهما عمل البرنامج. المكافئ الحقيقي على ويندوز هو الـACL: `icacls`
بيقول مين يقدر يقرا الملف، وملف بيسمّي `Everyone` أو `BUILTIN\\Users` مقروء لأي
حد على الجهاز.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

#: Principals that mean "anyone on this machine can read it" on Windows.
PUBLIC_PRINCIPALS = ("Everyone", "BUILTIN\\Users", "Authenticated Users", "BUILTIN\\Users")


def owner_only(path: Path) -> tuple[bool, str]:
    """Whether only the owner can read ``path``, with what was measured."""
    if os.name != "nt":
        mode = path.stat().st_mode & 0o777
        return mode == 0o600, f"mode {mode:04o}"
    finished = subprocess.run(  # noqa: S603 - a fixed system tool, one path argument
        ["icacls", str(path)],  # noqa: S607 - a fixed system tool, found on PATH by name
        capture_output=True,
        text=True,
        check=False,
    )
    listing = finished.stdout
    exposed = sorted({name for name in PUBLIC_PRINCIPALS if name in listing})
    return finished.returncode == 0 and not exposed, (
        f"icacls exit {finished.returncode}, exposed {exposed}, listing {listing.strip()[:400]!r}"
    )


__all__ = ["PUBLIC_PRINCIPALS", "owner_only"]
