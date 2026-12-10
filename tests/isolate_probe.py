"""Two functions the isolation tests run on the other side of the boundary.

They live in their own module because the child imports the module by name: a
parser that returns, one that raises, one that dies without a word, and one that
hangs are the four things the boundary has to survive.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any


def returns(value: Any) -> Any:
    """Hand the value back, so the parent can prove the result crossed."""
    return value


def raises(message: str) -> Any:
    """Fail the way a reader fails: an exception the parent has to report."""
    raise ValueError(message)


def dies(exit_code: int) -> Any:
    """Die without reporting, the way a native crash inside a codec does."""
    os._exit(int(exit_code))


def hangs(seconds: float) -> Any:
    """Stay busy until the parent's clock runs out."""
    deadline = time.monotonic() + float(seconds)
    while time.monotonic() < deadline:
        time.sleep(0.05)
    return "the parent did not stop me"


def heartbeat(beat: str, seconds: float) -> Any:
    """Keep touching a file, so the parent can prove the child stopped."""
    path = Path(beat)
    deadline = time.monotonic() + float(seconds)
    while time.monotonic() < deadline:
        path.write_text(str(time.monotonic()), encoding="utf-8")
        time.sleep(0.05)
    return "the parent did not stop me"
