"""Project file format: a directory with a manifest, a catalog and a store.

Layout::

    project/
      manifest.json     format version, project id, name, state, key id
      journal.jsonl     append-only record of create/commit boundaries
      catalog.db        SQLite metadata catalog (WAL)
      objects/          content-addressed objects
      tmp/              scratch space for atomic writes
      keys/project.key  only when encryption at rest is enabled

Crash safety comes from three rules, and all three are tested by killing a
process with ``SIGKILL`` mid-write:

1. the project is built in a sibling temporary directory and renamed into place,
   so a half-built project is never visible at the final path;
2. the manifest is replaced atomically, so it is either the old or the new one;
3. every commit is bracketed in the journal (``commit_begin`` / ``commit_end``),
   and the catalog commit itself is a single SQLite transaction. An interrupted
   commit therefore leaves no version row, and :meth:`Project.open` reports it
   instead of pretending the commit happened.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pyarrow as pa

from omni import ENGINE_VERSION
from omni.core.exceptions import OmniError
from omni.storage.budget import MemoryBudget
from omni.storage.cache import ParsedResultCache
from omni.storage.catalog import Catalog
from omni.storage.crypto import EncryptionKey
from omni.storage.keyprotect import SCHEME_DPAPI, protection_note
from omni.storage.schema import require_unique_columns
from omni.storage.store import ContentAddressedStore
from omni.storage.versioning import DatasetVersion, VersionStore

FORMAT_VERSION: Final[int] = 1
MANIFEST_NAME: Final[str] = "manifest.json"
JOURNAL_NAME: Final[str] = "journal.jsonl"
CATALOG_NAME: Final[str] = "catalog.db"
STATE_CREATING: Final[str] = "creating"
STATE_READY: Final[str] = "ready"


class ProjectError(OmniError):
    """Raised when a project cannot be created, opened or recovered."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-070", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_atomic(path: Path, payload: str) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)
    _fsync_dir(path.parent)


#: How many times the finished staging directory is moved into place before the
#: caller is told the folder is busy. Windows refuses the rename while any handle
#: is open inside the directory - the catalog's SQLite connection and its WAL
#: files, an antivirus scan, or the search indexer - and all of those but a real
#: lock clear within a moment. Measured cause of `PermissionError: [WinError 5]
#: Access is denied: ...\.proj.creating-xxxx -> ...\proj` on Windows.
MOVE_ATTEMPTS: Final[int] = 8
MOVE_DELAY_SECONDS: Final[float] = 0.15


def _is_busy(error: OSError) -> bool:
    """Whether the rename failed because something still holds the directory."""
    if isinstance(error, PermissionError):
        return True
    return getattr(error, "winerror", None) in (5, 32)


def _move_into_place(staging: Path, target: Path) -> None:
    """Rename the finished project directory, retrying while Windows holds it."""
    delay = MOVE_DELAY_SECONDS
    last: OSError | None = None
    for _attempt in range(MOVE_ATTEMPTS):
        try:
            staging.replace(target)
        except OSError as error:
            last = error
            if not _is_busy(error):
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)
        else:
            return
    # The half-built directory is not a project and would only confuse the next
    # attempt; a failed create leaves nothing behind.
    shutil.rmtree(staging, ignore_errors=True)
    raise ProjectError(
        "تعذّر تثبيت مجلد المشروع: فيه ملف أو مجلد مفتوح في مكانه. اقفل أي برنامج "
        "فاتح المجلد وأعد المحاولة.",
        code="OMNI-STORE-072",
        context={"root": str(target), "reason": str(last)},
    ) from last


@dataclass(slots=True)
class RecoveryReport:
    """What :meth:`Project.open` had to repair."""

    recovered: bool
    incomplete_commits: int
    journal_entries: int
    catalog_integrity: str
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the CLI and the report."""
        return {
            "recovered": self.recovered,
            "incomplete_commits": self.incomplete_commits,
            "journal_entries": self.journal_entries,
            "catalog_integrity": self.catalog_integrity,
            "notes": list(self.notes),
        }


class Project:
    """An OmniAnalyzer project on disk."""

    def __init__(
        self,
        root: Path,
        *,
        catalog: Catalog,
        store: ContentAddressedStore,
        manifest: dict[str, Any],
        recovery: RecoveryReport,
    ) -> None:
        """Use :meth:`create` or :meth:`open` instead of this constructor."""
        self.root = Path(root)
        self.catalog = catalog
        self.store = store
        self.manifest = manifest
        self.recovery = recovery
        self.versions = VersionStore(catalog, store)
        self.cache = ParsedResultCache(catalog, store)

    # ---- lifecycle ----------------------------------------------------
    @classmethod
    def create(
        cls,
        root: Path,
        name: str,
        *,
        encrypt: bool = False,
        key: EncryptionKey | None = None,
    ) -> Project:
        """Create a new project atomically at ``root``."""
        root = Path(root)
        if root.exists() and any(root.iterdir()):
            raise ProjectError(
                "project directory already exists and is not empty",
                code="OMNI-STORE-071",
                context={"root": str(root)},
            )
        root.parent.mkdir(parents=True, exist_ok=True)
        staging = root.parent / f".{root.name}.creating-{uuid.uuid4().hex[:8]}"
        staging.mkdir(parents=True)
        project_id = f"proj:{uuid.uuid4().hex[:16]}"
        manifest: dict[str, Any] = {
            "format_version": FORMAT_VERSION,
            "project_id": project_id,
            "name": name,
            "engine_version": ENGINE_VERSION,
            "created_at": _now(),
            "state": STATE_CREATING,
            "encryption": {"enabled": False, "key_id": None},
        }
        _write_atomic(staging / MANIFEST_NAME, json.dumps(manifest, indent=2, ensure_ascii=False))
        journal = staging / JOURNAL_NAME
        with journal.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"at": _now(), "event": "create_begin"}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        catalog = Catalog(staging / CATALOG_NAME)
        if encrypt:
            used_key = key or EncryptionKey.generate()
            keys_dir = staging / "keys"
            keys_dir.mkdir(exist_ok=True)
            keyfile = keys_dir / "project.key"
            used_key.save(keyfile)
            manifest["encryption"] = {
                "enabled": True,
                "key_id": used_key.key_id,
                "key_protection": EncryptionKey.keyfile_scheme(keyfile),
            }
        else:
            used_key = None
        store = ContentAddressedStore(staging, key=used_key)
        manifest["state"] = STATE_READY
        _write_atomic(staging / MANIFEST_NAME, json.dumps(manifest, indent=2, ensure_ascii=False))
        with journal.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"at": _now(), "event": "create_end"}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if root.exists():
            root.rmdir()
        # Close the catalog before the directory moves. On Windows a directory
        # that still has an open file inside it cannot be renamed, and the
        # catalog is exactly that: a SQLite connection plus its WAL and SHM
        # files. The catalog is reopened at the final path below, so every later
        # write follows the project and not the staging directory.
        catalog.close()
        _move_into_place(staging, root)
        _fsync_dir(root.parent)
        # The store and the catalog were created against the staging path;
        # reopen both at the final location.
        store = ContentAddressedStore(root, key=used_key)
        catalog = Catalog(root / CATALOG_NAME)
        report = RecoveryReport(
            recovered=False,
            incomplete_commits=0,
            journal_entries=2,
            catalog_integrity=catalog.integrity_check(),
        )
        return cls(root, catalog=catalog, store=store, manifest=manifest, recovery=report)

    @staticmethod
    def _key_protection(
        keyfile: Path, notes: list[str], manifest: dict[str, Any], manifest_path: Path
    ) -> str:
        """Wrap a plain or legacy keyfile when this machine can wrap it.

        Returns the scheme the keyfile uses now. The raw key does not change, so
        data encrypted before the upgrade keeps decrypting.
        """
        protection = EncryptionKey.keyfile_scheme(keyfile)
        if protection == SCHEME_DPAPI:
            return protection
        upgraded = EncryptionKey.migrate_keyfile(keyfile)
        if upgraded is None:
            notes.append(protection_note({"scheme": protection}))
            return protection
        if manifest["encryption"].get("key_protection") != upgraded:
            manifest["encryption"]["key_protection"] = upgraded
            _write_atomic(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False))
        return upgraded

    @classmethod
    def open(cls, root: Path, *, key: EncryptionKey | None = None) -> Project:
        """Open an existing project, repairing an interrupted create or commit."""
        root = Path(root)
        manifest_path = root / MANIFEST_NAME
        if not manifest_path.exists():
            raise ProjectError(
                "not an OmniAnalyzer project: manifest is missing",
                code="OMNI-STORE-072",
                context={"root": str(root)},
            )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if int(manifest.get("format_version", 0)) != FORMAT_VERSION:
            raise ProjectError(
                "unsupported project format version",
                code="OMNI-STORE-073",
                context={"found": manifest.get("format_version"), "expected": FORMAT_VERSION},
            )
        notes: list[str] = []
        encryption = manifest.get("encryption", {})
        used_key: EncryptionKey | None = None
        if encryption.get("enabled"):
            keyfile = root / "keys" / "project.key"
            if key is None:
                if not keyfile.exists():
                    raise ProjectError(
                        "project is encrypted but the keyfile is missing",
                        code="OMNI-STORE-074",
                        context={"root": str(root)},
                    )
                used_key = EncryptionKey.load(keyfile)
            else:
                used_key = key
            if key is None:
                cls._key_protection(keyfile, notes, manifest, manifest_path)
            if used_key.key_id != encryption.get("key_id"):
                raise ProjectError(
                    "wrong key for this project",
                    code="OMNI-STORE-075",
                    context={"expected": encryption.get("key_id"), "found": used_key.key_id},
                )
        entries = cls._read_journal(root / JOURNAL_NAME)
        catalog = Catalog(root / CATALOG_NAME)
        integrity = catalog.integrity_check()
        if integrity != "ok":
            catalog.close()
            raise ProjectError(
                "catalog failed its integrity check",
                code="OMNI-STORE-076",
                context={"integrity": integrity},
            )
        incomplete = cls._incomplete_commits(entries)
        recovered = False
        if manifest.get("state") != STATE_READY:
            manifest["state"] = STATE_READY
            _write_atomic(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False))
            notes.append("manifest state repaired to ready")
            recovered = True
        if incomplete:
            notes.append(f"{incomplete} commit(s) were interrupted and left no version row")
            recovered = True
        store = ContentAddressedStore(root, key=used_key)
        report = RecoveryReport(
            recovered=recovered,
            incomplete_commits=incomplete,
            journal_entries=len(entries),
            catalog_integrity=integrity,
            notes=notes,
        )
        project = cls(root, catalog=catalog, store=store, manifest=manifest, recovery=report)
        if recovered:
            project._journal("recovered", incomplete=incomplete)
        return project

    @staticmethod
    def _read_journal(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        entries: list[dict[str, Any]] = []
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                # A torn last line is exactly what a crash produces; it is not a
                # reason to refuse the project, it is a reason to report it.
                entries.append({"event": "torn"})
        return entries

    @staticmethod
    def _incomplete_commits(entries: list[dict[str, Any]]) -> int:
        depth = 0
        incomplete = 0
        for entry in entries:
            event = entry.get("event")
            if event == "commit_begin":
                if depth:
                    incomplete += 1
                depth = 1
            elif event == "commit_end" and depth:
                depth = 0
            elif event == "torn" and depth:
                incomplete += 1
                depth = 0
        return incomplete + depth

    def _journal(self, event: str, **fields: Any) -> None:
        record = {"at": _now(), "event": event, **fields}
        with (self.root / JOURNAL_NAME).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    # ---- work ---------------------------------------------------------
    def commit_table(
        self,
        dataset_id: str,
        table: pa.Table,
        *,
        operation_id: str | None = None,
        content_hash: str | None = None,
    ) -> DatasetVersion:
        """Commit a table as a new dataset version, journaled around the write."""
        # A table the version store will refuse must not open a journal entry: the
        # next open would report an interrupted commit that never happened.
        require_unique_columns(table, where="a saved table")
        self._journal("commit_begin", dataset_id=dataset_id, rows=table.num_rows)
        version = self.versions.commit(
            dataset_id, table, operation_id=operation_id, content_hash=content_hash
        )
        self._journal("commit_end", dataset_id=dataset_id, version=version.version)
        return version

    def budget(self, limit_bytes: int, *, spill_dir: Path | None = None) -> MemoryBudget:
        """A memory budget that spills into this project's scratch space."""
        return MemoryBudget(limit_bytes=limit_bytes, spill_dir=spill_dir or (self.root / "tmp"))

    def close(self) -> None:
        """Checkpoint the WAL and close the catalog."""
        try:
            self.catalog.checkpoint()
        finally:
            self.catalog.close()

    def info(self) -> dict[str, Any]:
        """Summary for the CLI and the report."""
        return {
            "root": str(self.root),
            "project_id": self.manifest["project_id"],
            "name": self.manifest["name"],
            "format_version": self.manifest["format_version"],
            "engine_version": self.manifest["engine_version"],
            "encrypted": bool(self.manifest["encryption"]["enabled"]),
            "key_id": self.manifest["encryption"]["key_id"],
            "catalog": self.catalog.stats(),
            "store": self.store.stats(),
            "recovery": self.recovery.to_dict(),
        }

    def destroy(self) -> None:
        """Delete the project directory (used by tests and explicit user action)."""
        self.close()
        shutil.rmtree(self.root, ignore_errors=True)
