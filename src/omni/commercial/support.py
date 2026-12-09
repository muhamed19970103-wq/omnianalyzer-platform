"""A support bundle: the facts a person can send when something goes wrong.

It collects what explains a failure and nothing else. No workbook, no ledger, no
file the user opened: a bundle carries the version, the platform, the licence
state, and the tail of the log files the caller names, so sending one cannot
leak the data the program was working on. The caller decides which logs to add;
this module only ever reads the paths it is given, and it says in the manifest
which of them it could not read.
"""

from __future__ import annotations

import json
import platform
import sys
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

__all__ = ["BUNDLE_VERSION", "LOG_TAIL_BYTES", "SupportBundle", "build_bundle"]

#: Bumped when the layout of the archive changes.
BUNDLE_VERSION: Final = 1

#: How much of each log file travels. A startup log is short; a long one is cut
#: to its end, which is where the failure is.
LOG_TAIL_BYTES: Final = 64_000

MANIFEST_NAME: Final = "manifest.json"
SUMMARY_NAME: Final = "summary.txt"


@dataclass(frozen=True)
class SupportBundle:
    """What was written, so the caller can show it and name it."""

    path: Path
    entries: tuple[str, ...]
    missing: tuple[str, ...]
    bytes_written: int


def _tail(path: Path, limit: int = LOG_TAIL_BYTES) -> bytes:
    """The end of a file, without reading a huge one into memory whole."""
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(size - limit, 0))
        return handle.read()


def _summary(facts: Mapping[str, str], entries: Sequence[str], missing: Sequence[str]) -> str:
    lines = ["حزمة دعم — OmniAnalyzer", ""]
    for key in sorted(facts):
        lines.append(f"{key}: {facts[key]}")
    lines.append("")
    lines.append("الملفات المرفقة:")
    lines.extend(f"  - {name}" for name in entries)
    if missing:
        lines.append("")
        lines.append("ملفات طُلبت ولم تُقرأ:")
        lines.extend(f"  - {name}" for name in missing)
    lines.append("")
    lines.append("الحزمة لا تحتوى على أي ملف بيانات للمستخدم، ولا على نصوص الدفاتر.")
    return "\n".join(lines) + "\n"


def build_bundle(
    target: Path,
    *,
    facts: Mapping[str, str],
    logs: Sequence[Path] = (),
    now: datetime | None = None,
) -> SupportBundle:
    """Write one zip with a manifest, a readable summary and the logs' tails."""
    created = now or datetime.now(UTC)
    written: list[str] = []
    missing: list[str] = []
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for log in logs:
            if not log.is_file():
                missing.append(log.name)
                continue
            try:
                payload = _tail(log)
            except OSError:
                missing.append(log.name)
                continue
            name = f"logs/{log.name}"
            archive.writestr(name, payload)
            written.append(name)
        archive.writestr(SUMMARY_NAME, _summary(facts, written, missing))
        manifest = {
            "bundle_version": BUNDLE_VERSION,
            "created_at": created.isoformat(),
            "facts": dict(facts),
            "entries": written,
            "missing": missing,
        }
        archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    size = target.stat().st_size
    return SupportBundle(
        path=target,
        entries=tuple(written),
        missing=tuple(missing),
        bytes_written=size,
    )


def environment_facts(version: str) -> dict[str, str]:
    """The machine facts a maintainer needs first, and nothing about the user."""
    return {
        "app_version": version,
        "bundle_version": str(BUNDLE_VERSION),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "frozen": str(bool(getattr(sys, "frozen", False))).lower(),
    }
