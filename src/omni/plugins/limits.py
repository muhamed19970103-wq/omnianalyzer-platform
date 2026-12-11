"""The limits a plugin child runs under, and the ones no platform here enforces.

Python offers no secure isolation inside one interpreter: a plugin imported into
the host's own process can reach every object the host holds, and no amount of
auditing the plugin's code changes that. The only boundary this program can
honestly offer is an operating-system one - a separate process, with ceilings the
kernel enforces and the host does not have to be trusted to apply.

This module holds those ceilings, applies them where the platform enforces them,
and names the ones it cannot. The names are the point: a report that says
"isolated" without saying which wall is missing is exactly the claim ADDENDUM A
forbids, so :data:`NOT_ENFORCED` is part of the public surface and the tests read
it rather than trusting a paragraph in a document.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Final

#: The limits, named the way a report names them.
ADDRESS_SPACE: Final = "address-space"
CPU_TIME: Final = "cpu-time"
FILE_SIZE: Final = "file-size"
OPEN_FILES: Final = "open-files"
CHILD_PROCESSES: Final = "child-processes"

#: What a plugin child can still do on every platform this ships on. Each entry
#: names the wall that is missing and why it is missing, because a limit nobody
#: can enforce has to be reported as a gap and not quietly dropped.
NOT_ENFORCED: Final[tuple[str, ...]] = (
    "network: a plugin process can open a socket; neither platform here gives an "
    "unprivileged process a network namespace, and replacing the socket module is a "
    "convention a plugin can undo",
    "reads: the child runs as the same user, so it can read every file that user can read",
    "writes: only the size of one written file is capped, not where it goes",
    "wall-clock: the parent's deadline is what ends a hung plugin, so a plugin that "
    "never yields inside a C call is killed rather than interrupted",
    "devices: gpu and other device handles are not restricted",
)

#: The limits a POSIX child enforces on itself through ``setrlimit``.
POSIX_LIMITS: Final[tuple[str, ...]] = (ADDRESS_SPACE, CPU_TIME, FILE_SIZE, OPEN_FILES)
#: The limits a Windows child is held to through a Job Object.
WINDOWS_LIMITS: Final[tuple[str, ...]] = (ADDRESS_SPACE, CHILD_PROCESSES)

#: Whether this run is on Windows. A named constant rather than a comparison at
#: each site, so the type checker keeps both branches of every platform check.
WINDOWS: Final = sys.platform == "win32"

_MIB: Final = 1024 * 1024
#: Job Object flags and the information class the limits are set with.
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS: Final = 0x00000008
_JOB_OBJECT_LIMIT_PROCESS_MEMORY: Final = 0x00000100
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: Final = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION: Final = 9


@dataclass(frozen=True, slots=True)
class PluginLimits:
    """The ceilings one plugin call runs under, in bytes and seconds."""

    memory_bytes: int = 512 * _MIB
    cpu_seconds: int = 120
    file_bytes: int = 64 * _MIB
    open_files: int = 64
    child_processes: int = 1

    def __post_init__(self) -> None:
        """Refuse a ceiling that is not a positive whole number."""
        names = ("memory_bytes", "cpu_seconds", "file_bytes", "open_files", "child_processes")
        for name in names:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive whole number, not {value!r}")

    def to_dict(self) -> dict[str, int]:
        """The limits as plain data, for a log line or a report."""
        return {
            "memory_bytes": self.memory_bytes,
            "cpu_seconds": self.cpu_seconds,
            "file_bytes": self.file_bytes,
            "open_files": self.open_files,
            "child_processes": self.child_processes,
        }


DEFAULT_LIMITS: Final = PluginLimits()


def enforced() -> tuple[str, ...]:
    """The limit names this platform actually enforces on a plugin child."""
    return WINDOWS_LIMITS if WINDOWS else POSIX_LIMITS


def not_enforced() -> tuple[str, ...]:
    """The limit names no platform here enforces."""
    return NOT_ENFORCED


def report(limits: PluginLimits = DEFAULT_LIMITS) -> dict[str, Any]:
    """What a run under ``limits`` enforces, and what it leaves open."""
    return {
        "limits": limits.to_dict(),
        "enforced": list(enforced()),
        "not_enforced": list(NOT_ENFORCED),
    }


def child_environment() -> dict[str, str]:
    """The environment a plugin child starts with: the host's secrets left behind.

    A plugin is someone else's code. Handing it ``dict(os.environ)`` hands it every
    token, key and connection string the host was started with, which is how a
    plugin becomes a way to read the user's credentials. Only the variables a
    Python child needs in order to start are passed; the home and temp folders are
    the caller's own, so a library that writes a cache writes it into the scratch
    folder the host deletes and not into the user's profile.
    """
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL")
    environment = {name: os.environ[name] for name in keep if name in os.environ}
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONNOUSERSITE"] = "1"
    return environment


def apply_posix(limits: PluginLimits = DEFAULT_LIMITS) -> None:
    """Lower this process's own ceilings, from inside the child.

    The child calls this before it imports the plugin, and not the parent through
    a ``preexec_fn``: running Python in a forked child that may have inherited a
    lock from another thread is how a worker deadlocks before it starts. Only the
    child can lower its own ceilings this way, and ``setrlimit`` never lets an
    unprivileged process raise one back.

    ``setrlimit`` only ever lowers a ceiling for an unprivileged process, so the
    plugin cannot raise it back afterwards: the limit is set before the plugin's
    module is imported, and the import is the first thing the child does.
    """
    import resource  # noqa: PLC0415 - POSIX only, and the import is the platform check

    pairs = (
        (resource.RLIMIT_AS, limits.memory_bytes),
        (resource.RLIMIT_CPU, limits.cpu_seconds),
        (resource.RLIMIT_FSIZE, limits.file_bytes),
        (resource.RLIMIT_NOFILE, limits.open_files),
    )
    for which, value in pairs:
        resource.setrlimit(which, (value, value))


def kill_tree(process: subprocess.Popen[str], job: WindowsJob | None = None) -> None:
    """End the child and every process it started.

    On POSIX the child is started in a session of its own, so killing the group
    reaches the grandchildren. On Windows the job object is what reaches them;
    without one, ``Popen.kill`` ends the child and leaves its own children running,
    which is the gap the job object exists to close.
    """
    if WINDOWS:  # pragma: no cover - Windows only
        if job is not None:
            job.terminate()
        with contextlib.suppress(OSError):
            process.kill()
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.kill()


def _kernel32(ctypes: Any, wintypes: Any) -> Any:
    """kernel32 with the job-object signatures declared.

    Without ``argtypes`` and ``restype`` ctypes types every argument and every
    return as a 32-bit int. The handles here are small today, so the truncation
    happens to be lossless - the code works by luck, and the first handle whose
    value does not fit in 32 bits turns the job object into an OSError instead of
    a memory ceiling.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


class WindowsJob:
    """A Job Object holding the plugin child and everything it starts.

    A job object is the Windows mechanism for a process tree: the child is put in
    the job before it can start anything of its own, the job carries the memory
    ceiling and a one-process limit, and ``TerminateJobObject`` ends the whole
    tree at once. Without it a plugin that spawns a helper leaves the helper
    running after the plugin is killed, and the host has no handle on it.

    This class is written but has not run on Windows in this session; the report
    says so and gives the command that exercises it there.
    """

    def __init__(self, limits: PluginLimits = DEFAULT_LIMITS) -> None:
        """Create the job and set its limits; a POSIX run has no job to create."""
        if not WINDOWS:  # pragma: no cover - the POSIX branch
            raise RuntimeError("a Job Object exists only on Windows")
        self._limits: PluginLimits = limits
        self._handle: Any = None
        self._ctypes: Any = None
        self._kernel32: Any = None
        self._open()

    def _open(self) -> None:  # pragma: no cover - Windows only
        """Create the job object and write the limits into it."""
        import ctypes  # noqa: PLC0415 - only a Windows run needs ctypes
        from ctypes import wintypes  # noqa: PLC0415

        class _BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimits),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = _kernel32(ctypes, wintypes)
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise OSError("could not create a job object for the plugin child")
        information = _ExtendedLimits()
        information.BasicLimitInformation.LimitFlags = (
            _JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        information.BasicLimitInformation.ActiveProcessLimit = self._limits.child_processes
        information.ProcessMemoryLimit = self._limits.memory_bytes
        written = kernel32.SetInformationJobObject(
            handle,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(information),
            ctypes.sizeof(information),
        )
        if not written:
            kernel32.CloseHandle(handle)
            raise OSError("could not set the job object's limits")
        self._ctypes = ctypes
        self._kernel32 = kernel32
        self._handle = handle

    def assign(self, process: subprocess.Popen[str]) -> bool:  # pragma: no cover - Windows only
        """Put ``process`` in the job; ``False`` when Windows refused."""
        if self._handle is None:
            return False
        # The Windows process handle, which the stub for Popen does not name.
        handle = getattr(process, "_handle", None)
        if handle is None:
            return False
        return bool(self._kernel32.AssignProcessToJobObject(self._handle, int(handle)))

    def terminate(self) -> None:  # pragma: no cover - Windows only
        """End every process in the job."""
        if self._handle is None:
            return
        self._kernel32.TerminateJobObject(self._handle, 1)

    def close(self) -> None:  # pragma: no cover - Windows only
        """Close the handle; the job ends with it because of the close-on-kill flag."""
        if self._handle is None:
            return
        self._kernel32.CloseHandle(self._handle)
        self._handle = None
