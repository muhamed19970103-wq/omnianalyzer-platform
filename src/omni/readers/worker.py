"""The child interpreter for a reader on platforms without ``os.fork``.

The parent writes one pickle of ``(task, args)`` to standard input and reads one
pickle of the outcome from standard output; nothing else crosses the boundary, so
a child that dies leaves the parent with a short error instead of a crash.
"""

from __future__ import annotations

import pickle
import sys

from omni.readers import isolate


def main() -> int:
    """Read one request, run it, write one outcome."""
    payload = sys.stdin.buffer.read()
    if not payload:
        sys.stderr.write("no request on standard input\n")
        return 64
    task, args = pickle.loads(payload)  # noqa: S301 - written by the parent process
    isolate.mark_child()
    # `task` is the resolved (module, attribute) the parent sent; str() would
    # turn it into a name this process has no registry entry for.
    sys.stdout.buffer.write(isolate.outcome_bytes(task, tuple(args)))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
