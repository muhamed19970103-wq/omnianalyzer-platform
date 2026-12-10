"""The child process: import one plugin module, answer one call, exit.

It reads one JSON request from stdin and writes one JSON answer to stdout. Every
failure inside the plugin becomes ``{"ok": false}`` on stdout rather than a
traceback the host has to parse, and a crash that prevents even that is read by
the host as a non-zero exit.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path
from typing import Any


def _load(entry: Path) -> Any:
    """Import a plugin module from its file, without touching ``sys.path``."""
    if not entry.is_file():
        raise FileNotFoundError(f"plugin entry not found: {entry}")
    spec = importlib.util.spec_from_file_location(f"omni_plugin_{entry.stem}", entry)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {entry}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    """Answer the one request on stdin."""
    # The protocol is one request, read to the end of stdin. Whoever starts this
    # process owns closing stdin: a parent that keeps the pipe open leaves this
    # line waiting for an end that never comes, and on Windows a spawned child
    # inherits a console stdin that nobody closes. Every caller in the program
    # sends its request and closes the pipe (see omni.readers.isolate).
    request: dict[str, Any] = json.loads(sys.stdin.read())
    entry = Path(str(request["entry"]))
    payload = request.get("payload", {})
    try:
        module = _load(entry)
        answer = getattr(module, str(request.get("callable", "run")))
        value = answer(payload)
    except Exception as error:  # a plugin's failure is data for the host, not a crash
        failure = {
            "ok": False,
            "error": f"{type(error).__name__}: {error}",
            "trace": traceback.format_exc(),
        }
        sys.stdout.write(json.dumps(failure, ensure_ascii=False))
        return 0
    sys.stdout.write(json.dumps({"ok": True, "value": value}, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
