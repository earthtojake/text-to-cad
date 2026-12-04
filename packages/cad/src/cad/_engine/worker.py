"""A warm worker: one process per model script, the memo living in it for its life.

Started as ``python -P -m cad._engine.worker --serve KEY SCRIPT`` it is a script's own worker (``serve``,
``Serving``): the script's runs reach it through the record (``cad._engine.workers``), at its door, and it serves
their builds, previews and questions until it goes (``docs/running-a-model.md``'s **A script's worker**).

A request is one JSON object, ``{"op", ...}``, sent at the worker's door (``cad._engine.door``); the answers are
frames: a JSON object and, when it has ``bytes``, exactly that many bytes after it. A build is answered by ``log``
frames while it builds and ``progress`` frames saying where it is (``progress.py``: each stage, and each body a build
runs), then one ``done`` (the build's reports) or ``failed`` (with ``kind`` where it is a refusal: ``refusal``; with
``type`` where it is a failure said in words alone, a file not written: ``frames.failed_type``). A file the build
writes is sent nowhere: a page serving it reads it from the disk, as it reads any file another program wrote. What
the model prints goes to the worker's log.

Once a build is answered, the worker asks the workers' memory rule (``record.shed_order``: their resident memory
together over ``CAD_WORKER_RSS_MB``, by default a quarter of the machine's memory, ``rss_cap_mb``) whether it goes,
as an idle worker asks it every ``TEND_SECONDS``, itself idle and just used (``sheds``). Where it does, its reports
say so (``retired``) and it goes once it has answered; its documents are their ``.xbf`` files from then on, and the
next build starts a fresh one. The rule keeps the last worker, so one alone stays warm over the cap: retiring it
would give back memory no other worker needs, and its next build would run every body again. While it builds, the
memory ceiling holds it (``memory_ceiling_mb``), and a build that passes it fails; so a worker that holds more than
three quarters of its ceiling once its build is answered goes too, alone or not (``CEILING_SHARE``), and the next
build, a fresh worker's, always has a quarter of the ceiling to grow in. A worker of a 166 MB document holds about
3.5 GB between its edits, under the 6 GB that is three quarters of a 16 GB machine's 8 GB ceiling: it stays warm.

A ``build`` request carries its caller's environment (``env``), and the worker adopts it
before it runs (``adopt``): its ``os.environ`` becomes the caller's, but for what started this
interpreter (``places.RESTARTS``, which a request shares with its worker or is given another) and
what the worker set for itself. A run is the script in its caller's environment, as under
``python SCRIPT``; the worker is the interpreter, kept warm across them.

A ``{"op": "preview", "document", "values"}`` request asks for one model of the script at other values of its
declared parameters, which a page is trying (``previewing``, ``build.preview``): checked against the parameters
the last build recorded for that document, built in this worker's memo, in the working folder and environment of
that build, and answered ``{"done": ...}`` with its document as an ``.xbf``'s bytes after the line, which the page
reads -- never kept, never written, never said as a build's progress (no page but the one that asked sees it).
Values that change nothing are answered with no preview (``"preview": null``); a refusal (``ParameterRefused``,
or ``busy`` while a build runs or waits) is answered ``{"failed", "code", "hint"}``.

A worker builds and answers no read: a still, an inspection, an element's facts or an export of a document its build
wrote is its file's, read by that file's reader (``cad._engine.readers``), and any other request is answered
``{"failed": "unknown request ..."}``. Once a build is answered, each document it wrote is handed on to its file's
reader, started where none is alive and there is room (``giving``: the description libcad saved it of and the parts
the reader lacks), on a thread of its own, so the reader holds the new version with no file read and no build waits
on it; the state the run's answer follows says which versions it will hand (``handing``, which a read of the file's
reader waits for), and it says what came of each (``handed``). Then, on another thread, at the lowest priority and only while
no build or preview runs or waits, it writes what a page reads of that version where the viewer's store answers it:
the mesh of each part the build made new, and the document's structure (``giving.Writer``; its state's ``pieces``).

A build runs with the cyclic collector off, and the worker collects once it is idle: the memo
keeps every live result of the last builds, millions of objects, and a full collection walks
all of them -- a second on a large model, paid inside whichever call allocates when it falls
due. It is paid after the worker has answered and no request has come for ``COLLECT_IDLE``
seconds, so a script calling its models one after another (each call a request) never waits
on the collection its last call left; the worker says it collected (``{"collected": seconds}``).
Then, and once it has written what a page reads of a version where no build or preview runs or
waits (``wrote``; else at the idle point after that build), it hands back to the system the pages
its allocator freed (``serve._give_back``: glibc's ``malloc_trim``), which glibc keeps resident
otherwise, each thread's arena apart: what the build, the hand-off and the writer each freed stays
resident beside the others' and adds to the next build's peak. A worker of a
166 MB document holds 3.5 GB between its edits so, not 4.5, and its edits peak about 0.8 GB lower
(measured). The next build takes again, as page faults, what it touches of what was given back: a
fraction of a second.
Only a worker the memory rule would retire after a build collects first, inside the build's answer,
and measures again: the rule judges what the worker holds, not the cycles it has yet to collect.
"""

from __future__ import annotations

import gc
import io
import json
import os
import queue
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable

from cad._engine import frames


# How long the worker waits for a next request, once it has answered, before it collects.
COLLECT_IDLE = 0.5
# A build on a worker whose kernel is not loaded (a fresh worker, or one that came before the
# standby was ready) loads it first (``kernel``); a load still going after this many seconds is said
# to the caller, once (a ``{"id", "notice"}`` frame): the operating system's first look at a fresh
# installation's native libraries (macOS checks each once) takes up to about 50 s, where a load
# it has already looked at takes 2 to 3.
KERNEL_PATIENCE = 5.0
KERNEL_NOTICE = "loading the CAD kernel for the first time in this environment, up to a minute"
# --- the worker's memory cap ----------------------------------------------------------------------


def resident_mb() -> float | None:
    """This process's resident memory now, in MiB; None where the platform will not say."""
    try:
        if sys.platform == "darwin":
            import ctypes

            class Info(ctypes.Structure):  # mach_task_basic_info
                _fields_ = [("virtual_size", ctypes.c_uint64), ("resident_size", ctypes.c_uint64),
                            ("resident_size_max", ctypes.c_uint64), ("user_time", ctypes.c_uint32 * 2),
                            ("system_time", ctypes.c_uint32 * 2), ("policy", ctypes.c_int32),
                            ("suspend_count", ctypes.c_int32)]

            system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            info, count = Info(), ctypes.c_uint32(ctypes.sizeof(Info) // 4)
            task = ctypes.c_uint32.in_dll(system, "mach_task_self_")
            if system.task_info(task, 20, ctypes.byref(info), ctypes.byref(count)) != 0:  # MACH_TASK_BASIC_INFO
                return None
            return info.resident_size / 2**20
        if sys.platform.startswith("linux"):
            with open("/proc/self/statm", encoding="ascii") as handle:
                return int(handle.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            # Typed: the current process's pseudo-handle is -1, a HANDLE; passed as a C int the call
            # fails, and a Windows worker had no memory cap.
            current = ctypes.windll.kernel32.GetCurrentProcess
            current.restype = wintypes.HANDLE
            info = ctypes.windll.psapi.GetProcessMemoryInfo
            info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            info.restype = wintypes.BOOL
            if not info(current(), ctypes.byref(counters), counters.cb):
                return None
            return counters.WorkingSetSize / 2**20
    except Exception:  # noqa: BLE001 - a platform that will not say has no cap
        return None
    return None


def _physical_mb() -> float | None:
    try:
        if sys.platform == "darwin":
            import ctypes

            system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            size, length = ctypes.c_uint64(0), ctypes.c_size_t(8)
            if system.sysctlbyname(b"hw.memsize", ctypes.byref(size), ctypes.byref(length), None, 0) == 0:
                return size.value / 2**20
            return None
        if os.name == "nt":  # no sysconf: GlobalMemoryStatusEx's ullTotalPhys
            status = _memory_status()
            return None if status is None else status.ullTotalPhys / 2**20
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**20
    except (AttributeError, OSError, ValueError):
        return None


def _memory_status() -> Any:
    """Windows' ``GlobalMemoryStatusEx``: its ``MEMORYSTATUSEX`` (the machine's physical memory, and
    the system's commit limit and what is left of it, ``ullTotalPageFile`` and ``ullAvailPageFile``),
    or None where the call fails. Windows only: elsewhere ``ctypes.windll`` is missing
    (``AttributeError``)."""
    import ctypes
    from ctypes import wintypes

    class Status(ctypes.Structure):  # MEMORYSTATUSEX
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    *((name, ctypes.c_uint64) for name in (
                        "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                        "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual"))]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ask = ctypes.windll.kernel32.GlobalMemoryStatusEx
    ask.argtypes, ask.restype = [ctypes.POINTER(Status)], wintypes.BOOL
    return status if ask(ctypes.byref(status)) else None


def rss_cap_mb() -> float | None:
    """The resident memory the scripts' workers may hold together (``record.shed_order``):
    ``CAD_WORKER_RSS_MB`` (``0`` for no cap), else a quarter of the machine's memory, at
    least 2 GiB. None: no cap."""
    from cad._compat import env

    given = (env.get("CAD_WORKER_RSS_MB") or "").strip()
    if given:
        try:
            value = float(given)
        except ValueError:
            value = -1.0
        if value >= 0:
            return value or None
    physical = _physical_mb()
    return None if physical is None else max(physical / 4, 2048.0)


def footprint_mb(pid: int) -> float | None:
    """The memory the system charges process ``pid`` now, in MiB, its compressed and swapped pages
    with it -- what Activity Monitor shows on macOS, resident and swapped on Linux, the private
    commit on Windows; None where the platform will not say. Read from outside the process: a busy
    one says its own memory only when it answers (``Supervisor.overrun``)."""
    try:
        if sys.platform == "darwin":
            import ctypes

            class Usage(ctypes.Structure):  # rusage_info_v0
                _fields_ = [("uuid", ctypes.c_uint8 * 16),
                            *((name, ctypes.c_uint64) for name in (
                                "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins",
                                "wired_size", "resident_size", "phys_footprint", "proc_start_abstime",
                                "proc_exit_abstime"))]

            usage = Usage()
            system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            if system.proc_pid_rusage(pid, 0, ctypes.byref(usage)) != 0:  # RUSAGE_INFO_V0
                return None
            return usage.phys_footprint / 2**20
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/status", encoding="ascii") as handle:
                held = [line.split() for line in handle if line.startswith(("VmRSS:", "VmSwap:"))]
            return sum(int(row[1]) for row in held) / 2**10 if held else None  # kB
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            *((name, ctypes.c_size_t) for name in (
                                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                "PagefileUsage", "PeakPagefileUsage"))]

            kernel = ctypes.windll.kernel32
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                counters = Counters()
                counters.cb = ctypes.sizeof(Counters)
                info = ctypes.windll.psapi.GetProcessMemoryInfo
                info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
                info.restype = wintypes.BOOL
                return counters.PagefileUsage / 2**20 if info(handle, ctypes.byref(counters), counters.cb) else None
            finally:
                kernel.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - a platform that will not say has no ceiling
        return None
    return None


# After a build a worker holding more than this share of its memory ceiling goes, alone or not (``sheds``): the next
# build, a fresh worker's, then always has a quarter of the ceiling to grow in before it is stopped.
CEILING_SHARE = 0.75


def near_ceiling(resident: float | None, ceiling: float | None) -> bool:
    """Whether a worker holding ``resident`` MiB after a build holds more than ``CEILING_SHARE`` of its memory
    ``ceiling`` (``memory_ceiling_mb``); never where there is no ceiling or its memory is unknown."""
    return resident is not None and ceiling is not None and resident > ceiling * CEILING_SHARE


def memory_ceiling_mb() -> float | None:
    """The memory one busy worker may reach before it stops its work (``Serving.watch_ceiling``): a build runs in native code, which nothing of its own interrupts, and
    left alone one that runs away takes the machine. ``CAD_WORKER_CEILING_MB`` (``0`` for
    none), else half the machine's memory, at least 4 GiB. None: no ceiling."""
    from cad._compat import env

    given = (env.get("CAD_WORKER_CEILING_MB") or "").strip()
    if given:
        try:
            value = float(given)
        except ValueError:
            value = -1.0
        if value >= 0:
            return value or None
    physical = _physical_mb()
    return None if physical is None else max(physical / 2, 4096.0)


# --- a manufacturing check's limits ---------------------------------------------------------------

# A manufacturing check measured this long is stopped (``check_limits``): ``CAD_CHECK_SECONDS``, by
# default half an hour.
CHECK_SECONDS = 1800.0


def check_limits(cap: Callable[[], float | None] = rss_cap_mb) -> tuple[
        float | None, Callable[[], float | None], tuple[str, ...]]:
    """What one manufacturing check may take before the caller that measures it in a process it starts
    (``cad._internal.manufacturing``) stops it: the seconds it may measure (None: no limit),
    ``CAD_CHECK_SECONDS``, by default ``CHECK_SECONDS``; its process's resident memory in MiB, asked each
    time it is looked at (None: no limit), ``CAD_CHECK_RSS_MB``, by default ``cap()`` -- the memory the
    engine holds all its processes to together (``rss_cap_mb``: ``CAD_WORKER_RSS_MB``), which one check
    alone never takes; ``0`` for no limit; and what is said of a setting that is no number of zero or more,
    for which the default holds."""
    from cad._compat import env

    notes: list[str] = []

    def number(name: str) -> float | None:
        given = (env.get(name) or "").strip()
        if not given:
            return None
        try:
            value = float(given)
        except ValueError:
            value = -1.0
        if value < 0:
            notes.append(f"{env.named(name)}={given!r} is no number of zero or more: the default holds")
            return None
        return value

    seconds, memory = number("CAD_CHECK_SECONDS"), number("CAD_CHECK_RSS_MB")
    return (CHECK_SECONDS if seconds is None else (seconds or None),
            cap if memory is None else (lambda: memory or None), tuple(notes))


def resident_of(pid: int | None) -> float | None:
    """The resident memory of process ``pid`` now, in MiB, read from outside it (``/proc`` on Linux, the
    system's own count on Windows, ``ps`` elsewhere), as whoever holds a manufacturing check to its limits
    reads its process's (``check_limits``); None where the system does not say, which holds a check to no
    memory limit there."""
    if not pid:
        return None
    try:
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/statm", encoding="ascii") as handle:
                return int(handle.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS, as ``resident_mb`` reads its own
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                counters = Counters()
                counters.cb = ctypes.sizeof(Counters)
                if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                    return None
                return counters.WorkingSetSize / 2**20
            finally:
                kernel32.CloseHandle(handle)
        import subprocess

        said = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=5,
                              check=False).stdout.split()
        return int(said[0]) / 1024 if said else None
    except Exception:  # noqa: BLE001 - a system that will not say holds a check to no memory limit
        return None


def sheds(entry: Any, resident: float | None, cap: float | None, pressure: bool, watched: bool,
          others: Iterable[Any], ceiling: float | None = None) -> bool:
    """Whether this worker goes once its build is answered: ``entry``, idle and just used, holding ``resident`` MiB,
    watched or not, beside ``others`` (the record's workers as ``record.survey`` sees them; this one's own state there,
    a build's, is not read). It goes, alone or not, where it holds more than three quarters of its memory ``ceiling``
    (``near_ceiling``; None: no such rule), so the next build has a quarter of the ceiling to grow in; and where the
    workers' memory rule (``record.shed_order``, under ``cap``, halved under ``pressure``) puts it in its order, never
    as the last worker. Another worker that says it builds is seen as it will be once its build is answered, idle as
    of its last use, judging itself by this same rule: of two workers whose builds end together, each over the cap
    only beside the other, at most one goes, where each taking the other, busy, for the one that stays would retire
    both."""
    from cad._engine import record

    if near_ceiling(resident, ceiling):
        return True
    if resident is None or cap is None:
        return False
    mine = record.Seen(entry, {"state": record.IDLE, "rssMb": resident, "lastUsed": time.time()}, watched)
    members = [record.Seen(each.entry, {**each.state, "state": record.IDLE}, each.watched)
               if each.state.get("state") == "building" else each
               for each in others if each.entry.key != entry.key]
    return any(each.key == entry.key for each in record.shed_order([*members, mine], cap, pressure))


def retirement(reports: list[dict[str, Any]], resident: float | None, cap: float | None, ceiling: float | None,
               goes: Callable[[float], bool]) -> bool:
    """After a build: whether this worker, holding ``resident`` MiB, goes (``goes``, ``sheds``: near its memory
    ``ceiling``, or by the workers' memory rule under ``cap``, ``rss_cap_mb``). Where it does, each report says so
    (``retired``) and the worker is retired: it goes once it has answered, and the next build is a fresh worker's --
    a restart, which takes a model's xbf when nothing changed."""
    if resident is None or not goes(resident):
        return False
    if near_ceiling(resident, ceiling):
        said = (f"this worker held {resident:.0f} MB after the build, more than three quarters of its {ceiling:.0f} MB "
                "memory ceiling (CAD_WORKER_CEILING_MB), which the next build could pass: the next build starts a "
                "fresh one")
    elif cap is not None:
        said = (f"the workers held more than their {cap:.0f} MB cap together (CAD_WORKER_RSS_MB), this one "
                f"{resident:.0f} MB after the build, and it was the one to go: the next build starts a fresh one")
    else:
        return False
    for report in reports:
        report["retired"] = said
    return True


def resident_after_build(goes: Callable[[float], bool]) -> float | None:
    """This worker's resident memory after a build (``resident_mb``), measured again after a
    collection where the memory rule would retire it holding that much (``goes``): the cycles the build and the
    uncollected ones before it left are not what the worker holds. Otherwise nothing is collected here: that is
    paid once the worker is idle (the module docstring)."""
    resident = resident_mb()
    if resident is not None and goes(resident):
        gc.collect()
        resident = resident_mb()
    return resident


def load_kernel() -> None:
    """The kernel loaded, as a standby loads it before it is ready: OCP's native libraries and
    build123d imported, the engine's kernel layer with them (imported, never installed: a build
    installs it in its run's environment, ``build._build``), and one shape made. A fresh
    worker pays this in its first build; the operating system's first look at a fresh
    installation's native libraries (macOS checks each once) is paid here, while nobody waits."""
    import build123d
    import OCP.TopoDS  # noqa: F401

    from cad._engine.kernel import determinism, history, memo, trace  # noqa: F401

    build123d.Box(1, 1, 1)
    global _KERNEL_LOADED
    _KERNEL_LOADED = True


_KERNEL_LOADED = False


def kernel(say: Callable[[str], None]) -> None:
    """The kernel loaded before a build of this worker, unless it is (``load_kernel``): a load that
    takes longer than ``KERNEL_PATIENCE`` is said once, while it goes on (``KERNEL_NOTICE``), and
    a warm worker says nothing. An environment without the build123d integration (a script whose
    imports name none of it: the server's ``cad run`` makes it with the integrations they name) loads
    none: what its build imports is its own."""
    if _KERNEL_LOADED or not _has_kernel():
        return
    told = threading.Timer(KERNEL_PATIENCE, say, (KERNEL_NOTICE,))
    told.daemon = True
    told.start()
    try:
        load_kernel()
    finally:
        told.cancel()
        told.join()  # gone before the build: a profile records every thread's calls (``profiling``)


def _has_kernel() -> bool:
    """Whether this environment has build123d installed (found, not loaded)."""
    import importlib.util

    try:
        return importlib.util.find_spec("build123d") is not None
    except (ImportError, ValueError):
        return False


def kept() -> dict[str, str]:
    """What of this worker's environment no run's replaces (``adopt``): what started its
    interpreter (``places.RESTARTS``; the engine's own folder is on its PYTHONPATH), what it
    set for itself."""
    from cad._state.places import BYTECODE, RESTARTS

    return {name: os.environ[name] for name in (*RESTARTS, *BYTECODE, "CAD_IN_WORKER") if name in os.environ}


def adopt(environment: dict[str, str] | None, own: dict[str, str]) -> None:
    """A run's environment (its caller's) as ``os.environ``, but for ``own`` (``kept``); a
    request with none leaves it as it is. Only what differs is set or unset."""
    if not environment:
        return
    from cad._state.places import BYTECODE, RESTARTS

    # The worker's bytecode is the daemon's (``places.bytecode``), never a run's.
    wanted = {name: value for name, value in environment.items() if name not in (*RESTARTS, *BYTECODE)}
    wanted.update(own)
    for name in [name for name in os.environ if name not in wanted]:
        del os.environ[name]
    for name, value in wanted.items():
        if os.environ.get(name) != value:
            os.environ[name] = value


def _neutral_folder() -> str:
    """Where an idle worker stands: the engine's folder on POSIX when it is this user's alone,
    else the temporary folder (``main``)."""
    from cad._state import places

    folder = places.engine_dir()
    if not places.WINDOWS and folder.is_dir() and places.folder_refusal(folder) is None:
        return str(folder)
    return tempfile.gettempdir()


def _export(request: dict[str, Any], log: Callable[[str], None]) -> dict[str, Any]:
    """An ``export`` request: the document -- one this worker holds (``held``: a document named
    by its id, read as it is and never built), a ``Model`` this program built first (its own
    explicit call), or a file (read as a file, a declared one too, whichever model's build wrote
    it; a mesh file read as its triangles, no kernel loaded) -- written
    to each destination, and drawn into ``draw``'s
    PNG where the request has one (``{"out", option: value}``, the snapshot verb's: a
    model's picture is drawn from the document in this worker's memory). A GLB, an STL or a 3MF is
    meshed to within the request's ``tolerance`` and ``angle`` where it gives either
    (``export/__init__.py``), and its row says it; a robot description (an MJCF, a URDF) is taken at the
    request's ``zero`` state where it gives one, its row saying it, and its row carries what it holds
    (``robot``: ``Description.summary``, with its notes). Answers what was written."""
    from cad._engine import build as engine_build
    from cad._engine import export

    tolerance = export.tolerance_of(request.get("tolerance"), request["destinations"])
    angle = export.angle_of(request.get("angle"), request["destinations"])
    zero = export.zero_of(request.get("zero"), request["destinations"])
    source_spec = request["source"]
    built: list[dict[str, Any]] = []
    if "id" in source_spec:
        # A document named by its id is its file, which the caller reads (``api._file_of``); here, none is held.
        raise export.ExportRefused(f"no document {source_spec['id']} is held in this process: a document id is "
                                   "the engine's, read through its server")
    if "document" in source_spec:
        source = engine_build.held_source(request.get("payload") or b"", str(source_spec.get("name") or "document"),
                                          origin=source_spec.get("origin"))
    elif source_spec.get("held") and "script" in source_spec:
        source = engine_build.held(Path(source_spec["script"]), source_spec.get("function"))
        if source is None:
            raise export.ExportRefused(f"{source_spec.get('function')} is no longer held: run the program that "
                                       "builds it again")
    elif "script" in source_spec:
        # ``daemon=False`` alone (``api._called``): a model named by its function, built here, cold.
        script = Path(source_spec["script"])
        function = source_spec.get("function")
        # Built as it declares, its children as theirs (law 10); the exports are this request's.
        reports = engine_build.build(script, [function] if function else None, log=log,
                                     cwd=Path(request["cwd"]) if request.get("cwd") else None)
        if len(reports) != 1:
            raise engine_build.BuildError(f"{script.name} defines {len(reports)} models: export one of them")
        built = reports
        if not reports[0].get("ok"):
            return {"reports": reports, "files": []}
        function = reports[0]["source"]["name"]
        source = engine_build.held(script.resolve(), function)
        if source is None:
            xbf = next((path for path, row in reports[0]["files"].items() if row.get("kind") == "xbf"), None)
            if xbf is None:
                raise engine_build.BuildError(f"{function} of {script.name}: the build left no document")
            source = export.Source.read(xbf)
    else:
        # A file path is the file: read as a file document, whichever model's build declared it.
        from cad._engine.progress import say

        path = Path(source_spec["path"])
        clock = time.perf_counter()
        say("read", detail=path.name)
        if (not request.get("draw") and tolerance is None and angle is None and path.suffix.lower() in export.SOURCES
                and all(export.kind_of(target) in export.LIBCAD for target in request["destinations"])):
            source = export.Held.file(path)  # every file libcad's: read by libcad as it writes them, not by the kernel
        else:
            source = export.Source.read(path)
        log(f"read {path.name} in {time.perf_counter() - clock:.2f}s")
    if source.path is not None:
        for destination in request["destinations"]:  # every one, before anything is written
            why = export.refused(source.path, destination)
            if why:
                raise export.ExportRefused(why)
    from cad._engine.progress import say

    destinations = [Path(destination) for destination in request["destinations"]]
    # Every destination checked, and drawn where its kind can refuse only once drawn (a DXF, a GLB, a
    # robot description), before any is written: a refusal leaves no file of the export behind. Its
    # time is its row's; its frames are its write's, below, so the count only goes up.
    prepared: list[tuple[Any, float]] = []
    for target in destinations:
        clock = time.perf_counter()
        prepared.append((export.prepare(source, None, target, tolerance, angle, zero), time.perf_counter() - clock))
    files = []
    for index, (target, (ready, drew)) in enumerate(zip(destinations, prepared)):
        clock = time.perf_counter()
        # Each destination written, counted of them all (``progress.py``: an export's ``write``).
        say("write", detail=target.name, count=[index, len(destinations)])
        before = _stat(target)
        robot: list[dict[str, Any]] = []
        try:
            size = ready.land(log, robot.append)
        except Exception as error:
            if not index:
                raise
            # Some are written: said, never a refusal (which says nothing was).
            raise export.ExportIncomplete([row.name for row in destinations[:index]], target.name,
                                          [row.name for row in destinations[index + 1:]], error) from error
        seconds = drew + time.perf_counter() - clock
        # A file that held these bytes already is left as it was (``atomic_replace.put``): unchanged.
        kind = export.kind_of(target)
        files.append({"path": str(target), "kind": kind, "bytes": size,
                      "seconds": round(seconds, 4), "written": before is None or _stat(target) != before,
                      # An xbf's parts' occurrences, of the document it was written from: the engine records them for
                      # the file, which it then never reads to count (``Models.exported``).
                      **({"parts": len((getattr(source, "structure", None) or {}).get("instances") or [])} if kind == "xbf" else {}),
                      **({"tolerance": tolerance} if tolerance is not None else {}),
                      **({"angle": angle} if angle is not None else {}),
                      **({"zero": zero} if zero is not None else {}),
                      **({"robot": robot[0]} if robot else {})})
    drawn = None
    if request.get("draw"):
        from cad._engine import snapshot

        options = dict(request["draw"])
        out = Path(options.pop("out"))
        clock = time.perf_counter()
        drawn = snapshot.draw(source, out, **options)
        files.append({"path": str(out), "kind": "png", "bytes": drawn["bytes"],
                      "seconds": round(time.perf_counter() - clock, 4)})
    return {"reports": built, "files": files, "drawn": drawn}


def job_progress(send: Callable[[dict[str, Any]], None], request: dict[str, Any], *,
                 cwd: str | None = None) -> Any:
    """An ``export`` request's progress (``progress.py``), each frame to ``send``: a snapshot's for a
    request that draws (``draw``), an export's otherwise, named for what it is of --
    a model as its report names it (``script::function``), a held document by its name, a file by
    its name -- and the files it writes (its destinations, or its picture)."""
    from cad._engine.progress import Progress

    source = request["source"]
    drawing = request.get("draw")
    said = Progress(send, kind="snapshot" if drawing else "export", script=source.get("script"),
                    cwd=cwd or request.get("cwd"))
    if source.get("script"):
        said.job = said.name(source["script"], source.get("function"))
    elif source.get("path"):
        said.job = Path(source["path"]).name
    else:
        said.job = str(source.get("name") or source.get("id") or "")
    said.outputs = [str(drawing["out"])] if drawing else [str(path) for path in request.get("destinations") or []]
    return said


def _stat(path: Path) -> tuple[int, int, int] | None:
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_ino, found.st_size, found.st_mtime_ns


def refusal(error: BaseException) -> dict[str, str]:
    """A refusal's type, carried beside its words: a ``ValueError`` (an ``ExportRefused``, a
    ``SnapshotRefused``, a ``KinematicsError``, ...) answered as ``kind``, ``module:name``, so the
    caller raises it as that type (``api._failed``) and a refused export or snapshot is refused the
    same from the kernel's environment (``cad._internal.operation``) as in the caller's own process, with the part
    of the request a snapshot's refusal named (``part``: ``SnapshotRefused.part``). Anything else is no
    refusal: its words alone."""
    if not isinstance(error, ValueError):
        return {}
    kind = type(error)
    part = getattr(error, "part", None)
    return {"kind": f"{kind.__module__}:{kind.__qualname__}", **({"part": part} if isinstance(part, str) else {})}


# --- a script's worker, at its door (``--serve``) --------------------------------------------------------------

# A worker nobody watches exits once it has had no request for this long: ``CAD_WORKER_IDLE_SECONDS`` where its
# start's environment sets it (``idle_seconds``).
IDLE_SECONDS = 20 * 60.0
IDLE_VARIABLE = "CAD_WORKER_IDLE_SECONDS"
# How often an idle worker looks at its memory, the others' and its idleness.
TEND_SECONDS = 2.0
# How often a build's memory is read.
CEILING_SECONDS = 1.0
# What its ``stderr.log`` holds at most before it is rotated, once (``stderr.log.1``).
LOG_BYTES = 1 << 20
# Its exit past its memory ceiling, which no build answers.
OVER_MEMORY = 70
# The refusals a caller builds in its own process after (``api._in_worker``): a build whose key is another's (another
# environment's), and any build or preview asked of a worker that is going.
OTHER_ENV = "other_env"
RETIRING = "retiring"


def idle_seconds(variable: str = IDLE_VARIABLE, default: float = IDLE_SECONDS) -> float:
    """How long this worker waits idle and unwatched before it exits: ``CAD_WORKER_IDLE_SECONDS`` (a number of zero
    or more), else ``IDLE_SECONDS``; another member of the record, by its own ``variable`` and ``default``."""
    try:
        value = float(os.environ.get(variable, "").strip() or "nan")
    except ValueError:
        value = float("nan")
    return value if value >= 0 else default


class _Job:
    """One request a connection asked that runs in the worker's one line (a build, a preview): what it asked, the
    bytes after it, how its frames go back (``send``), and when it is answered (``done``)."""

    def __init__(self, request: dict[str, Any], payload: bytes, send: Callable[..., None]) -> None:
        self.request, self.payload, self.send = request, payload, send
        self.done = threading.Event()
        self.started = False
        self.dropped = False  # answered before it ran: a preview superseded, or one a build came before


class _Lines(io.TextIOBase):
    """A worker's ``sys.stdout`` and ``sys.stderr`` (``Serving.take_output``): each whole line written to the log
    (file descriptor 2) at once, rotated past ``LOG_BYTES`` (``stderr.log.1``, once), and given to the request
    running (``Serving.listener``)."""

    def __init__(self, serving: "Serving") -> None:
        super().__init__()
        self.serving = serving
        self.pending = ""
        self.lock = threading.RLock()

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return "utf-8"

    @property
    def errors(self) -> str:  # type: ignore[override]
        return "replace"

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        return 2

    @property
    def buffer(self) -> "_Lines":
        """Bytes written through it (``sys.stdout.buffer.write``) said as their text."""
        return self

    def write(self, text: Any) -> int:
        if isinstance(text, (bytes, bytearray)):
            text = bytes(text).decode("utf-8", "replace")
        with self.lock:
            self.pending += str(text)
            if "\n" in self.pending:
                *lines, self.pending = self.pending.split("\n")
                for line in lines:
                    self._said(line)
        return len(text)

    def flush(self) -> None:
        pass  # a line is said whole: ``end`` says the last part of one

    def end(self) -> None:
        with self.lock:
            if self.pending:
                line, self.pending = self.pending, ""
                self._said(line)

    def _said(self, line: str) -> None:
        log = self.serving.folder / "stderr.log"
        try:
            if os.fstat(2).st_size > LOG_BYTES:
                from cad._engine.atomic_replace import replace_atomic

                replace_atomic(log, log.with_name("stderr.log.1"))
                fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                os.dup2(fd, 1)
                os.dup2(fd, 2)
                os.close(fd)
        except OSError:
            pass
        try:
            os.write(2, (line + "\n").encode("utf-8", "replace"))
        except OSError:
            pass
        listener = self.serving.listener
        if listener is not None:
            listener({"log": line, "stream": "model"})


class Serving:
    """A script's worker, serving its runs at its door (``serve``): see ``docs/running-a-model.md``'s **A script's
    worker** for the requests and the record it keeps."""

    def __init__(self, held: Any, key: str, script: str) -> None:
        from cad._engine.giving import Giver
        from cad._engine.previewing import Book
        from cad._engine.previous import version

        self.held, self.key, self.script = held, key, script
        self.folder: Path = held.entry.folder
        self.release = version()
        self.book = Book()
        self.lock = threading.Lock()
        self.saying = threading.Lock()  # what its state says it hands on (``handing``), changed by one thread at a time
        self.jobs: "queue.Queue[_Job | None]" = queue.Queue()
        self.waiting: dict[str, _Job] = {}  # per document, the preview that waits
        self.builds_waiting = 0
        self.busy = False
        self.retiring = threading.Event()
        # The system's memory-pressure signal the memory rule halves its cap under (``_pressure``; ``serve`` sets it).
        self.pressure: Callable[[], bool] = lambda: False
        self.kernel_ready = threading.Event()
        self.loader: threading.Thread | None = None  # the thread that loads the kernel (``load``)
        self.listener: Callable[[dict[str, Any]], None] | None = None
        self.built = 0
        self.home = os.path.dirname(script)
        # Where it stands between requests: never its own folder, which it removes as it goes, nor a project's.
        self.neutral = _neutral_folder()
        self.own = kept()
        self.idle = idle_seconds()
        # The memory ceiling its builds are held to (``watch_ceiling``), of the environment it started in: a run's
        # changes none.
        self.ceiling = memory_ceiling_mb()
        self.door: Any = None
        self.said_cache: str | None = None
        self.state: dict[str, Any] = {"state": "starting", "lastUsed": time.time(), "rssMb": None,
                                      "kernelLoaded": False, "progress": None, "outcome": None, "builds": 0,
                                      "queued": 0, "documents": {}, "parameters": {}, "overMemory": False,
                                      "handing": {}, "handed": {}, "pieces": {}}
        # What its builds wrote, handed on to each file's reader once the run is answered, and what a page reads of
        # it written while the worker is idle (``giving``).
        self.giver = Giver(self.handed, self.wrote, self.idle_now)

    # --- its state ------------------------------------------------------------------------------------------

    def set(self, **fields: Any) -> None:
        """Fields of ``state.json`` changed and the file written (by this process alone), each time: a build's
        progress frames come ``progress.INTERVAL`` apart at most, and the last one, which a stalled build shows
        until it moves, is never skipped."""
        with self.lock:
            self.state.update(fields)
            try:
                self.held.write("state.json", self.state)
            except OSError:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self.state))

    # --- what it prints -------------------------------------------------------------------------------------

    def take_output(self) -> None:
        """What it prints from Python said line by line, as it comes (``_Lines``): to its ``stderr.log`` (its
        standard output and error, which its start opened there), written before the next line is, so a worker
        that dies keeps its last lines; and, while a request runs, to the connection that asked it as
        ``{"log", "stream": "model"}``. What native code prints goes to the log alone."""
        lines = _Lines(self)
        sys.stdout = sys.stderr = lines  # type: ignore[assignment]
        self.lines = lines

    def drain(self) -> None:
        """A line printed in part said, before the answer that follows it."""
        lines = getattr(self, "lines", None)
        if lines is not None:
            lines.end()

    # --- the kernel, the cache and the ceiling ---------------------------------------------------------------

    def load(self) -> None:
        """The kernel loaded on a thread of its own, while the door already answers (the first build waits)."""
        try:
            if _has_kernel():
                load_kernel()
        except BaseException:  # noqa: BLE001 - a kernel that cannot load is the build's to meet
            traceback.print_exc()
        finally:
            self.kernel_ready.set()
            with self.lock:
                starting = self.state["state"] == "starting"
            self.set(kernelLoaded=_KERNEL_LOADED, **({"state": "idle"} if starting else {}))

    def kernel(self, say: Callable[[str], None]) -> None:
        """The kernel loaded before a build (``load``), a long load said once, and its thread gone: what it does
        after the kernel is ready (its state written) would be booked against a profiled build (``profiling``)."""
        if not self.kernel_ready.wait(KERNEL_PATIENCE):
            say(KERNEL_NOTICE)
            self.kernel_ready.wait()
        if self.loader is not None:
            self.loader.join()

    def cache(self) -> None:
        """Where the cache folder refuses this process (a sandbox's), its cache in the record's own folder from now
        on (``workers.own_cache``), said once, to the first build."""
        from cad._state import places
        from cad._engine.workers import own_cache

        fallback = own_cache()
        if fallback is None:
            return
        refused = places.cache_dir()
        os.environ["CAD_CACHE_DIR"] = str(fallback)
        self.own["CAD_CACHE_DIR"] = str(fallback)
        self.said_cache = (f"cad: the cache folder {refused} refuses this worker (a sandbox's): it keeps its cache in "
                           f"{fallback}")
        print(self.said_cache, file=sys.stderr, flush=True)

    def watch_ceiling(self) -> None:
        """A build past the memory ceiling stops the worker (``watch_ceiling``): its state says so (``overMemory``,
        an ``over_memory`` outcome), and it exits ``OVER_MEMORY``."""

        def stop(used: float, ceiling: float) -> None:
            print(f"cad: the build passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
                  "CAD_WORKER_CEILING_MB): the worker stops", file=sys.stderr, flush=True)
            self.set(overMemory=True, outcome={"failed": "over_memory", "at": time.time(), "error": "over_memory"})
            os._exit(OVER_MEMORY)

        watch_ceiling(lambda: self.busy, stop, self.ceiling)

    # --- the door ------------------------------------------------------------------------------------------

    def connection(self, reader: Any, writer: Any) -> None:
        """One connection: its requests read and answered in turn (``request``)."""
        sending = threading.Lock()

        def send(message: dict[str, Any], payload: bytes = b"") -> None:
            with sending:
                try:
                    frames.write(writer, message, payload)
                except (OSError, ValueError):
                    pass  # the caller went: its work goes on, and updates the state

        while True:
            try:
                found = frames.read(reader)
            except (OSError, EOFError, ValueError):
                return
            if found is None:
                return
            request, payload = found
            self.request(request, payload, send)

    def request(self, request: dict[str, Any], payload: bytes, send: Callable[..., None]) -> None:
        from cad._engine.parameters import ParameterRefused
        from cad._engine.profiling import quiet
        from cad._engine.previewing import busy

        op = request.get("op")
        if op in ("build", "preview"):
            with quiet(), self.lock:
                refusal = None
                if self.retiring.is_set():
                    refusal = {"failed": "the worker is retiring", "code": RETIRING}
                elif op == "build" and request.get("key") != self.key:
                    refusal = {"failed": "this worker builds for another environment", "code": OTHER_ENV}
                elif op == "preview" and (self.builds_waiting or self.state["state"] == "building"):
                    refused = busy(f"{Path(self.script).name} is building now")
                    refusal = {"failed": str(refused), "code": refused.code, "hint": refused.hint}
                job = _Job(request, payload, send)
                if refusal is None and op == "build":
                    self.builds_waiting += 1
                    for waiting in self.waiting.values():  # a build comes first
                        refused = busy("a build of the script came first")
                        waiting.dropped = True
                        waiting.send({"failed": str(refused), "code": refused.code, "hint": refused.hint})
                        waiting.done.set()
                    self.waiting.clear()
                elif refusal is None:
                    ident = str(request.get("document"))
                    replaced = self.waiting.get(ident)
                    if replaced is not None and not replaced.started:
                        replaced.dropped = True
                        replaced.send({"failed": "a newer preview took its place", "code": "superseded"})
                        replaced.done.set()
                    self.waiting[ident] = job
            if refusal is not None:
                send(refusal)
                return
            self.jobs.put(job)
            self.set(queued=self.jobs.qsize())
            job.done.wait()
            return
        with quiet():
            try:
                if op == "state":
                    send({"done": self.snapshot()})
                elif op == "parameters":
                    send({"done": self.book.parameters(str(request.get("document")))})
                elif op == "retire":
                    send({"done": {}})
                    self.retire()
                else:
                    send({"failed": f"unknown request {op!r}"})
            except ParameterRefused as refused:
                send({"failed": str(refused), "code": refused.code, "hint": refused.hint})

    def handed(self, row: Any, outcome: str) -> None:
        """What came of handing a document on (``giving``), in its state's ``handed``: by file, the version and the
        outcome; and that version no longer said to be coming (``handing``)."""
        with self.saying:
            with self.lock:
                handed = dict(self.state.get("handed") or {})
                handing = {path: said for path, said in (self.state.get("handing") or {}).items()
                           if path != row.path or said.get("version") != row.version}
            handed[row.path] = {"version": row.version, "outcome": outcome}
            self.set(handed=handed, handing=handing)

    def wrote(self, row: Any, did: dict[str, Any]) -> None:
        """What was written for a page of a version handed on (``giving.Writer``), in its state's ``pieces``: by file,
        the version, how many parts it meshed and the structure's name (None for none). Then what its meshes and the
        document it opened freed is handed back to the system (the module docstring) where no build or preview runs
        or waits: a trim holds the allocator a build would wait on, so with one under way it is left to the idle
        point after that build."""
        with self.lock:
            pieces = dict(self.state.get("pieces") or {})
        pieces[row.path] = {"version": row.version, **did}
        self.set(pieces=pieces)
        if self.idle_now():
            from cad._engine.serve import _give_back

            _give_back()

    def idle_now(self) -> bool:
        """Whether no build or preview runs or waits."""
        with self.lock:
            return not self.busy and self.builds_waiting == 0 and not self.waiting and self.jobs.empty()

    def retire(self) -> None:
        """Asked to go: no request taken from now on, the door closed, nothing more handed on, and the worker gone
        once the line is done."""
        if self.retiring.is_set():
            return
        self.retiring.set()
        self.giver.stop()
        with self.saying:
            self.set(state="retiring", handing={})
        if self.door is not None:
            self.door.close()
        self.jobs.put(None)

    # --- the line: one build or preview at a time, in the order asked ----------------------------------------

    def run(self, job: _Job) -> None:
        if job.dropped:
            return
        self.set(queued=self.jobs.qsize())
        with self.lock:
            job.started = True
            if job.request.get("op") == "preview":
                ident = str(job.request.get("document"))
                if self.waiting.get(ident) is job:
                    del self.waiting[ident]
        self.listener = job.send
        try:
            if job.request.get("op") == "build":
                self._build(job)
            else:
                self._preview(job)
        finally:
            self.listener = None
            self.drain()
            job.done.set()
            try:
                os.chdir(self.neutral)
            except OSError:
                pass

    def _build(self, job: _Job) -> None:
        from cad._engine import facts
        from cad._engine.build import BuildError, build
        from cad._engine.progress import Progress, building

        request, send = job.request, job.send
        began = time.perf_counter()
        fresh = self.built == 0
        self.busy = True
        self.set(state="building", progress=None, lastUsed=time.time())
        reports: list[dict[str, Any]] = []
        answer: dict[str, Any]
        try:
            if self.said_cache and fresh:
                send({"log": self.said_cache, "stream": "notice"})
            adopt(request.get("env"), self.own)
            cwd = request.get("cwd")
            os.chdir(cwd or self.home)
            script = Path(request["script"])

            def progressed(frame: dict[str, Any]) -> None:
                send({"progress": frame})
                self.set(progress=frame)

            said = Progress(progressed, script=script, cwd=cwd)
            with building(said):
                said.load()
                self.kernel(lambda text: send({"log": text, "stream": "notice"}))
                reports = build(script, request.get("functions") or None, log=lambda text: send({"log": text}),
                                cwd=Path(cwd) if cwd else None, verify=bool(request.get("verify")),
                                profile=bool(request.get("profile")), run=request.get("run"), take=True)
            said.attach(reports)
            cap = rss_cap_mb()
            resident = resident_after_build(self.sheds(cap))
            # The record read again once the collection is paid: what the other workers say now.
            if retirement(reports, resident, cap, self.ceiling, self.sheds(cap)):
                self.retiring.set()  # near its ceiling, or in the memory rule's order: it answers, then goes
            self.book.built(reports, request)
            self.built += 1
            answer = {"done": reports, "worker": {"pid": os.getpid(), "fresh": fresh}, "release": self.release}
            ok = all(report.get("ok") for report in reports)
            outcome = {"ok" if ok else "failed": True, "at": time.time(),
                       **({} if ok else {"error": last_words(next((row.get("error") for row in reports
                                                                   if not row.get("ok")), ""))})}
            self.set(rssMb=None if resident is None else round(resident), outcome=outcome)
        except BuildError as error:
            answer = {"failed": str(error), **frames.failed_type(error)}
        except BaseException as error:  # noqa: BLE001 - the worker answers every request
            answer = {"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__))}
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                self.retiring.set()
        finally:
            self.busy = False
        if "failed" in answer:
            # No report: the documents the build was at when it failed (its last frame's files, every one before
            # any) say so, as a failed report's do.
            from cad._engine.previewing import failure

            with self.lock:
                frame = self.state.get("progress") or {}
            self.book.failed(failure({"model": frame.get("job") or Path(self.script).name, "error": answer["failed"],
                                      "progress": frame or None}), list(frame.get("outputs") or ()))
            self.set(outcome={"failed": True, "at": time.time(), "error": last_words(answer["failed"])})
        from cad._engine import document, giving

        made = document.fresh()  # the parts this build gave libcad first
        handing: list[Any] = []
        if "done" in answer and not self.retiring.is_set():
            try:
                handing = giving.rows(reports, made)
            except Exception:  # noqa: BLE001 - a document not handed on is read from its file
                traceback.print_exc()
        with self.lock:
            self.builds_waiting -= 1
        # Its state first, then the answer: a caller answered reads the state the build left, and what it hands on
        # (``handing``), which its files' readers wait for.
        with self.saying:
            with self.lock:
                promised = {**(self.state.get("handing") or {}), **giving.promised(handing)}
            self.set(state=RETIRING if self.retiring.is_set() else "idle", progress=None, lastUsed=time.time(),
                     documents=self.book.documents(), parameters=self.book.parameters(), builds=self.built,
                     handing=promised)
        self.drain()
        send(answer)
        self.giver.give(handing)
        try:
            from cad._engine import api

            result = api.Report(reports, round(time.perf_counter() - began, 4), fresh) if "done" in answer else None
            error = api._failed(answer) if "failed" in answer else None
            facts.spool("build", env=request.get("env") or {}, facts=api._facts(
                "build", (), {}, {"worker": {"fresh": fresh}}, result, error, time.perf_counter() - began))
        except Exception:  # noqa: BLE001 - a count never fails the build it counts
            pass
        if self.retiring.is_set():
            self.jobs.put(None)

    def _preview(self, job: _Job) -> None:
        from cad._engine import build as engine_build
        from cad._engine.parameters import ParameterRefused

        request, send = job.request, job.send
        ident = str(request.get("document"))
        self.busy = True
        self.set(state="previewing", lastUsed=time.time())
        try:
            row, found, last = self.book.checked(ident, request.get("values"))
            if not found:
                send({"done": {"ok": True, "preview": None, "generation": row["generation"]}})
                return
            adopt(last.get("env"), self.own)
            cwd = last.get("cwd")
            os.chdir(cwd or self.home)
            asked = {each["name"]: value for each, value in found}
            answer, payload = engine_build.preview(Path(str(found[0][0]["file"])), str(row["name"]), asked,
                                                   cwd=Path(cwd) if cwd else None, digest=found[0][0].get("digest"))
            send({"done": {**answer, "values": asked, "generation": row["generation"]}}, payload)
        except ParameterRefused as refused:
            send({"failed": str(refused), "code": refused.code, "hint": refused.hint,
                  **({"reason": refused.reason} if refused.reason else {})})
        except BaseException as error:  # noqa: BLE001 - the worker answers every request
            send({"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__))})
        finally:
            self.busy = False
            from cad._engine import document

            document.fresh()  # a preview's parts are handed on to nobody
            self.set(state=RETIRING if self.retiring.is_set() else "idle", lastUsed=time.time())

    # --- idle ------------------------------------------------------------------------------------------------

    def tend(self, pressure: Any) -> bool:
        """An idle worker's look around, every ``TEND_SECONDS``: its memory written; whether it goes now
        (``goes``)."""
        return goes(self, pressure)

    def sheds(self, cap: float | None) -> Callable[[float], bool]:
        """Whether this worker goes once its build is answered, holding so much (``sheds``): near its memory ceiling
        (``self.ceiling``), or by the memory rule under ``cap``, the record's workers, this one's lease and the
        system's memory pressure read once, here."""
        if cap is None:
            return lambda resident: near_ceiling(resident, self.ceiling)
        from cad._engine import record

        now = time.time()
        others, watched = record.survey(now), self.held.entry.watched(now)
        try:
            under = bool(self.pressure())
        except Exception:  # noqa: BLE001 - a signal that cannot be read is no pressure
            under = False
        return lambda resident: sheds(self.held.entry, resident, cap, under, watched, others, self.ceiling)

    def leave(self) -> None:
        """Gone: no request taken, what is in the line answered, nothing more handed on, and the entry let go (its
        folder removed)."""
        self.retiring.set()
        self.giver.stop()
        with self.saying:
            self.set(state=RETIRING, handing={})
        if self.door is not None:
            self.door.close()
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                break
            if job is not None:
                self.run(job)
        from cad._engine import record

        record.let_go_of_output()  # or on Windows its folder would stay, counted as starting for a while
        with self.lock:  # no state write in flight while its folder goes (``Reading.leave``)
            self.held.let_go()


def watch_ceiling(busy: Callable[[], bool], stop: Callable[[float, float], None], ceiling: float | None) -> None:
    """A member of the record past its memory ``ceiling`` (``memory_ceiling_mb``, read as it starts) while ``busy``,
    read twice ``CEILING_SECONDS`` apart, stopped: ``stop(used, ceiling)``, which ends the process. Its work runs in
    native code nothing interrupts, and one that runs away takes the machine. Returns at once where there is no
    ceiling."""
    from cad._engine.profiling import quiet

    if ceiling is None:
        return
    over = 0
    held = quiet()
    while True:
        time.sleep(CEILING_SECONDS)
        with held:  # read only once a profiled build's profile is recorded (``profiling``)
            used = footprint_mb(os.getpid()) if busy() else None
        over = over + 1 if used is not None and used > ceiling else 0
        if over >= 2 and used is not None:
            stop(used, ceiling)


def goes(member: Any, pressure: Any, kind: str = "workers") -> bool:
    """An idle member's look around (a worker's ``Serving``, a document's reader), every ``TEND_SECONDS``: its memory
    written to its state; whether it goes now -- asked to (``member.retiring``, or marked by an admission), its record
    gone, idle ``member.idle`` seconds with no lease watching it, or first in the memory rule's order among its
    ``kind`` (``record.shed_order``). ``member`` has ``held``, ``folder``, ``key``, ``lock``, ``state``, ``set``,
    ``snapshot``, ``retiring`` and ``idle``, as ``Serving`` has."""
    from cad._engine import record

    resident = resident_mb()
    with member.lock:
        old = member.state.get("rssMb")
    if resident is not None and (old is None or abs(resident - old) >= 1):
        member.set(rssMb=round(resident))
    if member.retiring.is_set() or (member.folder / record.RETIRING).exists():
        return True  # asked to, or marked by an admission that could not ask
    if not (member.folder / record.RECORD).exists():
        return True  # its record removed (its folder with it): nobody can reach it
    now = time.time()
    if now - float(member.snapshot().get("lastUsed") or now) >= member.idle and not member.held.entry.watched(now):
        return True
    cap = rss_cap_mb()
    if cap is None:
        return False
    try:
        under = pressure()
    except Exception:  # noqa: BLE001 - a signal that cannot be read is no pressure
        under = False
    return any(each.key == member.key for each in record.shed_order(record.survey(now, kind), cap, under))


def last_words(text: Any) -> str:
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _pressure() -> Callable[[], bool]:
    """The memory-pressure signal the memory rule halves its cap under: ``CAD_ENGINE_PRESSURE`` where set, else
    the system's (``serve.Pressure``)."""
    from cad._engine.serve import Pressure

    try:
        signal = Pressure.from_environment() if os.environ.get(Pressure.ENVIRONMENT, "").strip() else Pressure()
    except ValueError:
        signal = Pressure()
    return signal.under


def serve(key: str, script: str) -> int:
    """``python -P -m cad._engine.worker --serve KEY SCRIPT``: the worker of the record's entry ``KEY``, for the
    script ``SCRIPT`` (``cad._engine.workers``). It takes its entry (``record.claim``: another holding it that is not
    on its way out, exits 0), opens its door before it loads the kernel, and serves until it goes: asked to, idle and
    unwatched, shed for memory, or past its memory ceiling. Each build and preview runs in one line, in the order
    asked; a ``state``, a ``parameters``, a ``where`` and a ``retire`` are answered at once, during a build too."""
    os.environ["CAD_IN_WORKER"] = "1"
    from cad._engine import document, door, record

    document.note_fresh()  # the parts each build makes, handed on to its files' readers (``giving``)
    held = record.claim(key)
    if held is None:
        return 0  # another start took it: that one answers
    serving = Serving(held, key, script)
    try:
        os.chdir(serving.neutral)
    except OSError:
        pass
    serving.take_output()
    held.write("record.json", {"format": "cad worker/1", "pid": os.getpid(), "script": script,
                               "python": sys.executable, "prefix": sys.prefix, "release": serving.release,
                               "channel": "loopback" if door.LOOPBACK else "fifo", "started": time.time(),
                               "key": key})
    serving.set()
    try:
        serving.door = door.open_at(serving.folder, serving.connection, release=serving.release)
    except OSError as error:
        # Its entry left as a dead one's, its log with it, which says why to the caller that waits for it; the next
        # sweep removes it (``record.sweep``: its last lines kept as a crash log).
        print(f"cad: the worker's door could not open: {error}", file=sys.stderr, flush=True)
        return 1
    serving.cache()
    serving.loader = threading.Thread(target=serving.load, name="cad-kernel", daemon=True)
    serving.loader.start()
    threading.Thread(target=serving.watch_ceiling, name="cad-ceiling", daemon=True).start()
    pressure = serving.pressure = _pressure()
    from cad._engine.serve import _give_back

    gc.disable()
    owed = False
    while True:
        try:
            job = serving.jobs.get(timeout=COLLECT_IDLE if owed else TEND_SECONDS)
        except queue.Empty:
            if owed:
                gc.collect()  # idle: the cycles the last builds left
                _give_back()  # and the pages they freed (the module docstring)
                owed = False
                continue
            if serving.kernel_ready.is_set() and serving.tend(pressure):
                break
            continue
        if job is None:
            if serving.retiring.is_set():
                break
            continue
        serving.run(job)
        owed = True
    serving.leave()
    sys.stderr.flush()
    os._exit(0)


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--serve"] and len(argv) == 3:
        return serve(argv[1], argv[2])
    print("usage: python -P -m cad._engine.worker --serve KEY SCRIPT (a script's worker, started by cad itself)",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
