"""Downloading a verified update, and putting it in place without losing the old one.

Four steps, and each one refuses to hand its result to the next until it has
checked it:

1. **Download** the archive in chunks, resuming from a ``.part`` file when one is
   already there, and compare the SHA-256 with the digest inside the *signed*
   manifest. A file whose hash does not match is deleted, not kept "just in
   case": a half-trusted archive on disk is a trap for the next run.
2. **Stage** it: unpack beside the installation folder, refusing any member that
   would land outside it, so a hostile archive cannot write through the updater.
3. **Apply** it: rename the current folder out of the way, rename the staged one
   in, and if that second rename fails, put the old folder back. The swap is a
   rename on the same volume, which is the one step an operating system performs
   atomically; the restore is the safety net for the step after it.
4. **Record** it: one JSON line per attempt in an append-only history, plus a
   small ``installed.json`` that names the current version and where the copy it
   replaced is kept. That is what makes "go back to the version that worked" a
   command instead of a reinstall.

Because Windows will not let a running program's folder be replaced, an update is
staged and then applied at the *next* start, before the interface opens. The note
that says so is ``pending.json``; :func:`apply_pending` is what the desktop calls
before it builds a window.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from omni import __version__
from omni.commercial.state import UpdatePaths, ensure_dir
from omni.commercial.updates import UpdateManifest
from omni.core.exceptions import OmniError

__all__ = [
    "CHUNK_BYTES",
    "Downloaded",
    "InstallRecord",
    "StagedUpdate",
    "UpdateError",
    "UpdateInstallError",
    "UpdateIntegrityError",
    "append_history",
    "apply_pending",
    "apply_staged",
    "download_update",
    "file_sha256",
    "installed_state",
    "mark_pending",
    "pending_update",
    "prune_backups",
    "read_history",
    "rollback_last",
    "stage_update",
]

#: How much is read and written per step; large enough to be quick, small enough
#: that a progress bar moves and a cancel would land in under a second.
CHUNK_BYTES: Final = 256 * 1024

Progress = Callable[[int, int], None]
Mover = Callable[[Path, Path], None]


class UpdateError(OmniError):
    """Raised when an update cannot be downloaded, verified or installed."""

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        """Carry the reason under the update code."""
        super().__init__(message, code="OMNI-UPD-003", context=context)


class UpdateIntegrityError(UpdateError):
    """Raised when bytes on disk do not match what the signed manifest promised."""

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        """Carry the mismatch under its own code, so a caller can retry on it."""
        super().__init__(message, context=context)
        self.code = "OMNI-UPD-004"


class UpdateInstallError(UpdateError):
    """Raised when the swap fails; ``rolled_back`` says whether the old one is back."""

    def __init__(
        self, message: str, *, rolled_back: bool, context: dict[str, Any] | None = None
    ) -> None:
        """Carry whether the previous version was restored."""
        super().__init__(message, context=context)
        self.code = "OMNI-UPD-005"
        self.rolled_back = rolled_back


@dataclass(frozen=True)
class Downloaded:
    """An archive that has been downloaded and whose digest has been checked."""

    path: Path
    sha256: str
    size: int


@dataclass(frozen=True)
class StagedUpdate:
    """An archive unpacked beside the installation, ready to be swapped in."""

    version: str
    root: Path
    files: int
    sha256: str


@dataclass(frozen=True)
class InstallRecord:
    """One line of the version history."""

    version: str
    previous: str
    sha256: str
    at: str
    result: str  # installed | rolled-back | failed | skipped
    reason: str = ""
    target: str = ""
    backup: str = ""

    def as_dict(self) -> dict[str, Any]:
        """The record as plain data, in the shape the history file holds."""
        return {
            "version": self.version,
            "previous": self.previous,
            "sha256": self.sha256,
            "at": self.at,
            "result": self.result,
            "reason": self.reason,
            "target": self.target,
            "backup": self.backup,
        }

    @classmethod
    def from_dict(cls, body: dict[str, Any]) -> InstallRecord:
        """Read one history line back, tolerating a line written by an older build."""
        return cls(
            version=str(body.get("version", "")),
            previous=str(body.get("previous", "")),
            sha256=str(body.get("sha256", "")),
            at=str(body.get("at", "")),
            result=str(body.get("result", "")),
            reason=str(body.get("reason", "")),
            target=str(body.get("target", "")),
            backup=str(body.get("backup", "")),
        )


def file_sha256(path: Path) -> str:
    """The SHA-256 of a file, read in chunks so a large archive stays out of memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def _stamp(moment: datetime | None) -> str:
    return (moment or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _move(source: Path, destination: Path) -> None:
    """Rename within a volume, which is atomic; fall back to a copy across volumes."""
    if destination.exists():
        raise FileExistsError(str(destination))
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        source.replace(destination)
    except OSError:
        shutil.move(str(source), str(destination))


#: The only hosts allowed to serve an update over plain HTTP: this machine.
LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "::1", "localhost"})


def checked_url(url: str) -> str:
    """The manifest's URL, or a refusal.

    An update arrives over https, or from a loopback server standing in for one in
    a test. ``file://`` is why this exists: a manifest is signed, but a downloader
    that opens a local path turns the signed URL into a way to read any file on the
    machine it runs on and then "install" it.
    """
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return url
    if scheme == "http" and host in LOOPBACK_HOSTS:
        return url
    raise UpdateError(
        f"رابط التحديث مرفوض ({scheme or 'بدون بروتوكول'}): التحديث بيتحمّل من https بس، "
        "أو من نفس الجهاز في الاختبار.",
        context={"code": "OMNI-UPD-006", "url": url, "scheme": scheme},
    )


def download_update(
    manifest: UpdateManifest,
    folder: Path,
    *,
    chunk_bytes: int = CHUNK_BYTES,
    resume: bool = True,
    timeout: float = 30.0,
    progress: Progress | None = None,
    opener: Callable[..., Any] | None = None,
) -> Downloaded:
    """Fetch the manifest's archive into ``folder`` and check it before returning.

    A ``.part`` file left by an interrupted run is continued with an HTTP range
    request rather than thrown away. A server that ignores the range and sends
    the whole file again is handled by starting the file over, so the result is
    never a file with the first half twice.
    """
    checked_url(manifest.url)
    ensure_dir(folder)
    name = manifest.file_name or f"OmniAnalyzer-{manifest.version}.zip"
    target = folder / Path(name).name
    part = target.with_name(target.name + ".part")
    if not resume and part.exists():
        part.unlink()
    start = part.stat().st_size if part.exists() else 0
    if start > manifest.size:
        part.unlink()
        start = 0
    request = Request(manifest.url, headers={"Range": f"bytes={start}-"} if start else {})  # noqa: S310 - the scheme was checked when the manifest verified
    fetch = opener or urlopen
    written = start
    try:
        response = fetch(request, timeout=timeout)
    except HTTPError as error:
        # An HTTP error is itself a response holding an open socket; closing it
        # here is what keeps a refused download from leaking a connection.
        error.close()
        raise UpdateError(
            f"سيرفر التحديث رفض الطلب ({error.code})؛ الملف مش موجود أو الرابط اتغيّر.",
            context={"url": manifest.url, "status": error.code},
        ) from error
    except URLError as error:
        raise UpdateError(
            f"مش ممكن الوصول لسيرفر التحديث ({error.reason})؛ اتأكد من الشبكة وأعد المحاولة.",
            context={"url": manifest.url},
        ) from error
    with response:
        status = getattr(response, "status", None)
        if start and status not in (206, None):
            # The server sent the whole file from zero; keeping our prefix would
            # duplicate it, so the file is written again from the start.
            start = 0
            written = 0
        with part.open("ab" if start else "wb") as handle:
            while True:
                block = response.read(chunk_bytes)
                if not block:
                    break
                handle.write(block)
                written += len(block)
                if progress is not None:
                    progress(written, manifest.size)
    if written != manifest.size:
        raise UpdateIntegrityError(
            f"التنزيل ناقص: وصل {written} بايت والمتوقع {manifest.size}؛ أعد المحاولة "
            "(التنزيل بيكمل من مكانه).",
            context={"written": written, "expected": manifest.size, "url": manifest.url},
        )
    digest = file_sha256(part)
    if digest != manifest.sha256:
        part.unlink()
        raise UpdateIntegrityError(
            "بصمة الملف اللي نزل مش مطابقة للبصمة الموقّعة؛ الملف اتمسح وماراحش يتثبّت.",
            context={"expected": manifest.sha256, "actual": digest, "url": manifest.url},
        )
    _move(part, target)
    return Downloaded(path=target, sha256=digest, size=written)


def _members(bundle: zipfile.ZipFile) -> Iterable[zipfile.ZipInfo]:
    """Every member of the archive, after refusing the ones that would escape."""
    for member in bundle.infolist():
        name = member.filename.replace("\\", "/")
        pure = PurePosixPath(name)
        escapes = pure.is_absolute() or ".." in pure.parts or (len(name) > 1 and name[1] == ":")
        if escapes:
            raise UpdateIntegrityError(
                f"أرشيف التحديث فيه مسار خارج مجلد التثبيت ({member.filename})؛ "
                "الأرشيف اترفض قبل ما يتفك.",
                context={"member": member.filename},
            )
        if stat.S_ISLNK(member.external_attr >> 16):
            raise UpdateIntegrityError(
                f"أرشيف التحديث فيه رابط رمزي ({member.filename})؛ ده مش مسموح.",
                context={"member": member.filename},
            )
        yield member


def stage_update(
    downloaded: Downloaded, manifest: UpdateManifest, staging_dir: Path
) -> StagedUpdate:
    """Unpack a verified archive into ``staging_dir``, refusing anything unsafe.

    The digest is checked again here: the file has been sitting on disk since it
    was downloaded, and the point of a signature is that it covers the bytes that
    are about to be installed, not the bytes that were once downloaded.
    """
    archive = downloaded.path
    if not archive.is_file():
        raise UpdateIntegrityError(
            f"ملف التحديث مش موجود: {archive}", context={"archive": str(archive)}
        )
    digest = file_sha256(archive)
    if digest != manifest.sha256:
        raise UpdateIntegrityError(
            "بصمة الأرشيف اتغيّرت بعد التنزيل؛ التثبيت اتوقف.",
            context={"expected": manifest.sha256, "actual": digest},
        )
    root = staging_dir / f"{manifest.version}"
    if root.exists():
        shutil.rmtree(root)
    ensure_dir(root)
    with zipfile.ZipFile(archive) as bundle:
        members = list(_members(bundle))
        if not members:
            raise UpdateIntegrityError("أرشيف التحديث فاضي.", context={"archive": str(archive)})
        bundle.extractall(root)
    files = sum(1 for item in root.rglob("*") if item.is_file())
    if files == 0:
        raise UpdateIntegrityError(
            "الأرشيف اتفك لكن مفيش فيه أي ملف.", context={"staging": str(root)}
        )
    return StagedUpdate(version=manifest.version, root=root, files=files, sha256=digest)


def append_history(path: Path, record: InstallRecord) -> Path:
    """Add one record to the append-only version history."""
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record.as_dict(), ensure_ascii=False) + "\n")
    return path


def read_history(path: Path, *, limit: int | None = None) -> list[InstallRecord]:
    """Every record in the history, newest last; unreadable lines are skipped."""
    if not path.is_file():
        return []
    records: list[InstallRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            body = json.loads(line)
        except ValueError:
            continue
        if isinstance(body, dict):
            records.append(InstallRecord.from_dict(body))
    return records[-limit:] if limit else records


def installed_state(paths: UpdatePaths) -> dict[str, Any]:
    """What is installed now: version, what it replaced, and where that copy is."""
    if not paths.installed.is_file():
        return {}
    try:
        body = json.loads(paths.installed.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return body if isinstance(body, dict) else {}


def _write_installed(paths: UpdatePaths, body: dict[str, Any]) -> None:
    ensure_dir(paths.installed.parent)
    paths.installed.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", "utf-8")


def apply_staged(
    staged: StagedUpdate,
    target: Path,
    *,
    paths: UpdatePaths,
    mover: Mover | None = None,
    now: datetime | None = None,
) -> InstallRecord:
    """Swap a staged folder in, and put the old one back if the swap fails.

    ``mover`` is the one seam a test needs: it is the filesystem step that has to
    fail for a rollback to be exercised, and passing a mover that refuses the
    second rename is a truer simulation than deleting a folder mid-flight.
    """
    move = mover or _move
    # No record yet means this is the first update: the version that is running
    # (and about to be replaced) is the one the build itself carries.
    previous = str(installed_state(paths).get("version", "")) or __version__
    moment = _stamp(now)
    backup = paths.backups / f"{target.name}-{previous or 'unknown'}-{moment}"
    if not staged.root.is_dir():
        raise UpdateInstallError(
            f"مجلد التحديث المجهّز مش موجود: {staged.root}",
            rolled_back=False,
            context={"staging": str(staged.root)},
        )
    ensure_dir(paths.backups)
    backed_up = False
    if target.exists():
        try:
            move(target, backup)
        except OSError as error:
            raise UpdateInstallError(
                f"مش ممكن أزيح النسخة الحالية ({target}) عشان أركّب الجديدة: {error}",
                rolled_back=False,
                context={"target": str(target), "backup": str(backup)},
            ) from error
        backed_up = True
    try:
        move(staged.root, target)
    except OSError as error:
        restored = False
        if backed_up:
            try:
                move(backup, target)
                restored = True
            except OSError:
                restored = False
        record = InstallRecord(
            version=staged.version,
            previous=previous,
            sha256=staged.sha256,
            at=moment,
            result="rolled-back" if restored else "failed",
            reason=str(error),
            target=str(target),
            backup=str(backup),
        )
        append_history(paths.history, record)
        raise UpdateInstallError(
            (
                f"تثبيت التحديث فشل: {error}. "
                + (
                    "النسخة القديمة رجعت مكانها زي ما كانت."
                    if restored
                    else f"النسخة القديمة محفوظة في {backup} ومحتاجة ترجع بإيد."
                )
            ),
            rolled_back=restored,
            context={"target": str(target), "backup": str(backup)},
        ) from error
    record = InstallRecord(
        version=staged.version,
        previous=previous,
        sha256=staged.sha256,
        at=moment,
        result="installed",
        target=str(target),
        backup=str(backup) if backed_up else "",
    )
    append_history(paths.history, record)
    _write_installed(
        paths,
        {
            "version": staged.version,
            "previous": previous,
            "sha256": staged.sha256,
            "at": moment,
            "target": str(target),
            "backup": str(backup) if backed_up else "",
        },
    )
    return record


def mark_pending(paths: UpdatePaths, staged: StagedUpdate, target: Path) -> Path:
    """Note that an unpacked update waits for the next start to be applied."""
    ensure_dir(paths.pending.parent)
    body = {
        "version": staged.version,
        "sha256": staged.sha256,
        "staging": str(staged.root),
        "target": str(target),
        "files": staged.files,
    }
    paths.pending.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return paths.pending


def pending_update(paths: UpdatePaths) -> dict[str, Any] | None:
    """The update waiting for a restart, or ``None`` when nothing is waiting."""
    if not paths.pending.is_file():
        return None
    try:
        body = json.loads(paths.pending.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(body, dict) or not body.get("version"):
        return None
    return body


def _clear_pending(paths: UpdatePaths) -> None:
    try:
        paths.pending.unlink()
    except FileNotFoundError:
        return


def apply_pending(
    paths: UpdatePaths,
    *,
    mover: Mover | None = None,
    now: datetime | None = None,
) -> InstallRecord | None:
    """Apply the update that was staged before this run started, if there is one.

    Called before the interface is built: at that moment no file of the program
    is open, so the folder can be renamed. A staging folder that has since been
    deleted is reported as skipped and the note is cleared, so the next start
    does not try the same dead path forever.
    """
    waiting = pending_update(paths)
    if waiting is None:
        return None
    staging = Path(str(waiting.get("staging", "")))
    target = Path(str(waiting.get("target", "")))
    if not staging.is_dir():
        record = InstallRecord(
            version=str(waiting.get("version", "")),
            previous=str(installed_state(paths).get("version", "")),
            sha256=str(waiting.get("sha256", "")),
            at=_stamp(now),
            result="skipped",
            reason=f"مجلد التجهيز مش موجود: {staging}",
            target=str(target),
        )
        append_history(paths.history, record)
        _clear_pending(paths)
        return record
    staged = StagedUpdate(
        version=str(waiting.get("version", "")),
        root=staging,
        files=int(waiting.get("files", 0) or 0),
        sha256=str(waiting.get("sha256", "")),
    )
    record = apply_staged(staged, target, paths=paths, mover=mover, now=now)
    _clear_pending(paths)
    return record


def rollback_last(
    paths: UpdatePaths,
    target: Path,
    *,
    mover: Mover | None = None,
    now: datetime | None = None,
) -> InstallRecord:
    """Put the version that was replaced back, from the copy the last install kept."""
    state = installed_state(paths)
    backup = Path(str(state.get("backup", "")))
    current = str(state.get("version", ""))
    previous = str(state.get("previous", ""))
    if not state or not backup.is_dir():
        raise UpdateInstallError(
            "مفيش نسخة سابقة محفوظة أرجع لها؛ التحديث ده اتعمل من غير نسخة قديمة.",
            rolled_back=False,
            context={"backup": str(backup), "previous": previous},
        )
    aside = paths.backups / f"{target.name}-{current or 'current'}-{_stamp(now)}"
    record = InstallRecord(
        version=previous or "unknown",
        previous=current,
        sha256="",
        at=_stamp(now),
        result="rolled-back",
        reason="طلب رجوع لإصدار سابق",
        target=str(target),
        backup=str(backup),
    )
    move = mover or _move
    if target.exists():
        move(target, aside)
    try:
        move(backup, target)
    except OSError as error:
        raise UpdateInstallError(
            f"الرجوع للإصدار السابق فشل: {error}؛ النسخة الحالية محفوظة في {aside}.",
            rolled_back=False,
            context={"target": str(target), "aside": str(aside)},
        ) from error
    append_history(paths.history, record)
    _write_installed(
        paths,
        {
            "version": previous,
            "previous": "",
            "sha256": "",
            "at": record.at,
            "target": str(target),
            "backup": "",
        },
    )
    return record


def prune_backups(paths: UpdatePaths, *, keep: int = 2) -> list[Path]:
    """Delete all but the newest ``keep`` backups, and return what was removed."""
    if keep < 0 or not paths.backups.is_dir():
        return []
    folders = sorted(
        (item for item in paths.backups.iterdir() if item.is_dir()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for folder in folders[keep:]:
        shutil.rmtree(folder, ignore_errors=True)
        removed.append(folder)
    return removed
