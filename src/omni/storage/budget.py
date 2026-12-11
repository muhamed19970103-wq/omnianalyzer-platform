"""Memory budget manager with spill-to-disk.

The budget is the only place that decides whether a batch fits in memory. Every
caller that materialises Arrow data asks for a reservation first; when the
reservation does not fit, the caller spills the table to disk and works on it in
chunks instead of dying with a ``MemoryError`` on a 2 GB Windows laptop.

Two numbers matter and they are different:

* **accounted bytes** - what the engine believes it holds, the value the budget
  enforces;
* **resident bytes** - what the OS reports for the process, sampled when a probe
  is supplied. The budget exposes it so a caller can see drift, and it never
  silently substitutes one for the other.
"""

from __future__ import annotations

import os
import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import pyarrow as pa
from pyarrow import ipc

from omni.core.exceptions import OmniError

MIB: Final[int] = 1024 * 1024
DEFAULT_LIMIT: Final[int] = 256 * MIB


class BudgetError(OmniError):
    """Raised when a reservation cannot fit inside the configured budget."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-020", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def arrow_nbytes(table: pa.Table) -> int:
    """Bytes Arrow reports for the table's buffers."""
    return int(table.nbytes)


@dataclass(slots=True)
class BudgetStats:
    """Snapshot of budget activity."""

    limit_bytes: int
    used_bytes: int
    peak_bytes: int
    reservations: int
    refusals: int
    spills: int
    spilled_bytes: int

    def to_dict(self) -> dict[str, int]:
        """Serialise for the audit trail and the report."""
        return {
            "limit_bytes": self.limit_bytes,
            "used_bytes": self.used_bytes,
            "peak_bytes": self.peak_bytes,
            "reservations": self.reservations,
            "refusals": self.refusals,
            "spills": self.spills,
            "spilled_bytes": self.spilled_bytes,
        }


@dataclass(slots=True)
class SpillFile:
    """An Arrow IPC file on disk holding a table that did not fit in memory."""

    path: Path
    rows: int
    nbytes: int
    schema: pa.Schema

    def read(self) -> pa.Table:
        """Load the spilled table back."""
        with pa.memory_map(str(self.path), "r") as source:
            return ipc.open_file(source).read_all()

    def iter_batches(self, batch_rows: int) -> Iterator[pa.Table]:
        """Stream the spilled table back in slices of ``batch_rows``."""
        table = self.read()
        for offset in range(0, table.num_rows, batch_rows):
            yield table.slice(offset, batch_rows)

    def delete(self) -> None:
        """Remove the spill file."""
        self.path.unlink(missing_ok=True)


@dataclass(slots=True)
class MemoryBudget:
    """Enforces a byte limit and spills what does not fit."""

    limit_bytes: int = DEFAULT_LIMIT
    spill_dir: Path | None = None
    rss_probe: Callable[[], int] | None = None
    used_bytes: int = 0
    peak_bytes: int = 0
    reservations: int = 0
    refusals: int = 0
    spills: int = 0
    spilled_bytes: int = 0
    _spill_files: list[SpillFile] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Validate the limit and create the spill directory."""
        if self.limit_bytes <= 0:
            raise BudgetError(
                "budget limit must be positive",
                code="OMNI-STORE-021",
                context={"limit": self.limit_bytes},
            )
        if self.spill_dir is None:
            self.spill_dir = Path(os.environ.get("OMNI_SPILL_DIR", Path.cwd() / ".omni-spill"))
        self.spill_dir = Path(self.spill_dir)
        self.spill_dir.mkdir(parents=True, exist_ok=True)

    # ---- accounting ---------------------------------------------------
    @property
    def available(self) -> int:
        """Bytes that can still be reserved."""
        return max(0, self.limit_bytes - self.used_bytes)

    def reserve(self, nbytes: int, *, what: str = "table") -> None:
        """Reserve bytes or raise :class:`BudgetError`."""
        if nbytes < 0:
            raise BudgetError("reservation must be non-negative", code="OMNI-STORE-022")
        if nbytes > self.limit_bytes:
            self.refusals += 1
            raise BudgetError(
                f"{what} needs {nbytes} bytes, more than the whole budget {self.limit_bytes}",
                code="OMNI-STORE-023",
                context={"what": what, "needed": nbytes, "limit": self.limit_bytes},
            )
        if self.used_bytes + nbytes > self.limit_bytes:
            self.refusals += 1
            raise BudgetError(
                f"budget exhausted: {what} needs {nbytes} bytes, {self.available} available",
                code="OMNI-STORE-024",
                context={
                    "what": what,
                    "needed": nbytes,
                    "available": self.available,
                    "limit": self.limit_bytes,
                },
            )
        self.used_bytes += nbytes
        self.reservations += 1
        self.peak_bytes = max(self.peak_bytes, self.used_bytes)

    def release(self, nbytes: int) -> None:
        """Give bytes back; never drops below zero."""
        self.used_bytes = max(0, self.used_bytes - nbytes)

    @contextmanager
    def hold(self, nbytes: int, *, what: str = "table") -> Iterator[None]:
        """Reserve for the duration of a ``with`` block."""
        self.reserve(nbytes, what=what)
        try:
            yield
        finally:
            self.release(nbytes)

    def try_reserve(self, nbytes: int, *, what: str = "table") -> bool:
        """Reserve when possible; ``False`` instead of raising."""
        try:
            self.reserve(nbytes, what=what)
        except BudgetError:
            return False
        return True

    @property
    def rss_bytes(self) -> int | None:
        """Resident bytes reported by the probe, when one is configured."""
        return self.rss_probe() if self.rss_probe is not None else None

    # ---- spill --------------------------------------------------------
    def spill(self, table: pa.Table, *, tag: str = "spill") -> SpillFile:
        """Write ``table`` to an Arrow IPC file and return its handle."""
        spill_dir = Path(self.spill_dir) if self.spill_dir is not None else Path.cwd()
        path = spill_dir / f"{tag}-{uuid.uuid4().hex}.arrow"
        nbytes = arrow_nbytes(table)
        with ipc.new_file(str(path), table.schema) as writer:
            writer.write_table(table)
        spill = SpillFile(path=path, rows=table.num_rows, nbytes=nbytes, schema=table.schema)
        self.spills += 1
        self.spilled_bytes += path.stat().st_size
        self._spill_files.append(spill)
        return spill

    @property
    def spill_files(self) -> tuple[SpillFile, ...]:
        """Every spill file this budget created, in order."""
        return tuple(self._spill_files)

    def cleanup(self) -> None:
        """Delete every spill file created by this budget."""
        for spill in self._spill_files:
            spill.delete()
        self._spill_files.clear()

    def stats(self) -> BudgetStats:
        """Snapshot of the counters."""
        return BudgetStats(
            limit_bytes=self.limit_bytes,
            used_bytes=self.used_bytes,
            peak_bytes=self.peak_bytes,
            reservations=self.reservations,
            refusals=self.refusals,
            spills=self.spills,
            spilled_bytes=self.spilled_bytes,
        )


#: Pressure levels, worst last. The names are what the interface shows.
LEVEL_OK: Final[str] = "ok"
LEVEL_SOFT: Final[str] = "soft"
LEVEL_HARD: Final[str] = "hard"


@dataclass(frozen=True, slots=True)
class Admission:
    """The manager's answer to "may I take this many bytes?"."""

    allowed: bool
    action: str
    nbytes: int
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the oplog and the report."""
        return {
            "allowed": self.allowed,
            "action": self.action,
            "nbytes": self.nbytes,
            "reason": self.reason,
        }


@dataclass(slots=True)
class MemoryBudgetManager:
    """A resident-set budget that sheds work instead of freezing the interface.

    :class:`MemoryBudget` answers a narrower question - does this reservation fit
    in an accounted pool - and raises when it does not. A reader on a 2 GB laptop
    needs the other half of the answer: *how close are we*, and what do we give
    back first. This manager samples the process, reports a pressure level,
    reclaims from registered caches before refusing anything, and defers work it
    cannot admit instead of blocking the caller.

    It never blocks: :meth:`admit` returns a decision, :meth:`defer` queues a
    callable, and :meth:`drain` runs queued work when there is room again.
    """

    limit_bytes: int = 1024 * MIB
    probe: Callable[[], int] | None = None
    soft_ratio: float = 0.80
    hard_ratio: float = 0.92
    reclaimers: list[tuple[str, Callable[[], int]]] = field(default_factory=list)
    deferred: list[tuple[str, Callable[[], Any]]] = field(default_factory=list)
    reclaimed_bytes: int = 0
    deferred_count: int = 0
    refused_count: int = 0
    peak_rss: int = 0
    samples: int = 0
    _watchdog: Any = None
    _stop: Any = None

    def __post_init__(self) -> None:
        """Validate the ratios so a level is always decidable."""
        if not 0 < self.soft_ratio < self.hard_ratio <= 1.0:
            raise BudgetError(
                "soft_ratio must be below hard_ratio and both inside (0, 1]",
                code="OMNI-STORE-025",
                context={"soft": self.soft_ratio, "hard": self.hard_ratio},
            )

    # ---- observation --------------------------------------------------
    @property
    def rss_bytes(self) -> int:
        """Resident bytes now, or zero when no probe was supplied."""
        if self.probe is None:
            return 0
        value = int(self.probe())
        self.samples += 1
        self.peak_rss = max(self.peak_rss, value)
        return value

    def level(self) -> str:
        """``ok``, ``soft`` (shed what you can) or ``hard`` (defer or refuse)."""
        rss = self.rss_bytes
        if rss <= 0:
            return LEVEL_OK
        if rss >= self.limit_bytes * self.hard_ratio:
            return LEVEL_HARD
        if rss >= self.limit_bytes * self.soft_ratio:
            return LEVEL_SOFT
        return LEVEL_OK

    @property
    def fetch_share(self) -> float:
        """How much of a normal batch to ask for at the current pressure."""
        level = self.level()
        if level == LEVEL_HARD:
            return 0.25
        if level == LEVEL_SOFT:
            return 0.5
        return 1.0

    # ---- admission ----------------------------------------------------
    def admit(self, nbytes: int, *, what: str = "work") -> Admission:  # noqa: ARG002
        """Decide whether ``nbytes`` more may be taken right now."""
        level = self.level()
        if level == LEVEL_OK:
            return Admission(True, "admit", nbytes)
        freed = self.reclaim()
        level = self.level()
        if level == LEVEL_OK:
            return Admission(True, "admit", nbytes, f"reclaimed {freed} bytes")
        if level == LEVEL_SOFT:
            return Admission(True, "reduce", max(1, nbytes // 2), "soft pressure")
        self.refused_count += 1
        return Admission(False, "defer", 0, "hard pressure")

    def reclaim(self) -> int:
        """Ask every registered cache to give bytes back; returns the total."""
        freed = 0
        for _name, reclaimer in list(self.reclaimers):
            try:
                freed += int(reclaimer() or 0)
            except Exception:
                continue
        self.reclaimed_bytes += freed
        return freed

    def register_reclaimer(self, name: str, reclaimer: Callable[[], int]) -> Callable[[], None]:
        """Register a cache that can give memory back; returns the remover."""
        self.reclaimers.append((name, reclaimer))

        def remove() -> None:
            self.reclaimers = [item for item in self.reclaimers if item[0] != name]

        return remove

    def note_reclaimed(self, nbytes: int, *, what: str = "cache") -> None:  # noqa: ARG002
        """Record bytes a caller gave back on its own initiative."""
        if nbytes > 0:
            self.reclaimed_bytes += int(nbytes)

    # ---- deferral -----------------------------------------------------
    def defer(self, work: Callable[[], Any], *, what: str = "work") -> bool:
        """Queue work for when there is room; ``False`` when it was not queued."""
        self.deferred.append((what, work))
        self.deferred_count += 1
        return True

    def drain(self, *, limit: int = 1) -> int:
        """Run queued work while the budget is not hard-pressed; returns how many."""
        ran = 0
        while self.deferred and ran < limit and self.level() != LEVEL_HARD:
            _what, work = self.deferred.pop(0)
            work()
            ran += 1
        return ran

    # ---- watchdog -----------------------------------------------------
    def start_watchdog(self, interval: float = 0.5) -> None:
        """Sample the process in the background and shed caches at soft pressure."""
        import threading

        if self._watchdog is not None:
            return
        stop = threading.Event()
        self._stop = stop

        def loop() -> None:
            while not stop.wait(interval):
                if self.level() != LEVEL_OK:
                    self.reclaim()

        thread = threading.Thread(target=loop, name="omni-memory-watchdog", daemon=True)
        thread.start()
        self._watchdog = thread

    def stop_watchdog(self) -> None:
        """Stop the background sampler."""
        if self._stop is not None:
            self._stop.set()
        self._watchdog = None
        self._stop = None

    def stats(self) -> dict[str, Any]:
        """Snapshot for the oplog and the report."""
        return {
            "limit_bytes": self.limit_bytes,
            "level": self.level(),
            "rss_bytes": self.rss_bytes,
            "peak_rss_bytes": self.peak_rss,
            "reclaimed_bytes": self.reclaimed_bytes,
            "deferred": len(self.deferred),
            "deferred_total": self.deferred_count,
            "refused": self.refused_count,
            "reclaimers": [name for name, _ in self.reclaimers],
        }


def rss_probe() -> int:
    """Resident bytes of this process, using whatever the platform offers."""
    try:
        import psutil

        return int(psutil.Process().memory_info().rss)
    except Exception:
        pass
    try:
        with open("/proc/self/statm", encoding="utf-8") as handle:
            pages = int(handle.read().split()[1])
        return pages * 4096
    except (OSError, IndexError, ValueError):
        return 0


def peak_rss_bytes() -> int | None:
    """Peak resident bytes of this process, or ``None`` when the platform will not say.

    ``resource.getrusage`` does not exist on Windows, and a Windows build that
    cannot read its own peak cannot report what a scan cost. The Windows call is
    ``GetProcessMemoryInfo`` from ``psapi``; the peak is ``PeakWorkingSetSize``.

    The answer is ``None`` and not ``0`` when the counters cannot be read: zero
    means "this process used no memory", which is a number a caller can act on,
    and not knowing is a different answer. The Windows branch used to return zero
    on every call because the pseudo handle was truncated to 32 bits.
    """
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF)
        # Linux reports kilobytes, macOS reports bytes.
        return int(usage.ru_maxrss) * (1024 if sys.platform != "darwin" else 1)
    except ImportError:
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        # The signatures are declared, not assumed: ctypes otherwise types every
        # argument and every return as a 32-bit int, and `GetCurrentProcess`
        # returns the pseudo handle -1, whose high half a 32-bit int drops.
        # ``ctypes.WinDLL`` exists on Windows only, so it is looked up rather
        # than named: naming it fails the type gate on the Linux runner before
        # this function ever runs there.
        win_dll: Any = getattr(ctypes, "WinDLL", None)
        kernel32 = win_dll("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = win_dll("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        process = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize)
    except Exception:
        pass
    return None


def manager_for(limit_bytes: int | None = None, *, reserve: float = 0.25) -> MemoryBudgetManager:
    """A manager sized to this machine, keeping ``reserve`` of it spare."""
    total = 0
    try:
        import psutil

        total = int(psutil.virtual_memory().total)
    except Exception:
        try:
            with open("/proc/meminfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("MemTotal:"):
                        total = int(line.split()[1]) * 1024
                        break
        except OSError:
            total = 0
    if limit_bytes is not None:
        return MemoryBudgetManager(limit_bytes=limit_bytes, probe=rss_probe)
    if total <= 0:
        return MemoryBudgetManager(probe=rss_probe)
    return MemoryBudgetManager(limit_bytes=int(total * (1.0 - reserve)), probe=rss_probe)
