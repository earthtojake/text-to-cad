"""A warm worker: one process per model script, the memo living in it for its life.

Started as ``python -P -m cad.engine.worker --serve KEY SCRIPT`` it is a script's own worker (``serve``,
``Serving``): the script's runs reach it through the record (``cad.engine.workers``), at its door, and it serves
their builds, previews and questions until it goes (``docs/running-a-model.md``'s **A script's worker**).

Started with no ``--serve`` it is the running server's (seam S1, below until that server goes).

The daemon starts one per script and talks to it over the worker's stdin and its
original stdout. A request is one JSON object per line: ``{"id", "op": "build", "script",
"functions", "cwd", "run", "env"}`` (``run``: the calling process's run, ``build.build``; ``env``: its
environment, ``adopt``); an export that draws carries the engine's X display too (``display``,
``told_display``). The answers are frames: a JSON object on one line and, when it has
``bytes``, exactly that many bytes after it. A build is answered by ``{"id", "log"}`` frames while it
builds and ``{"id", "progress"}`` frames saying where it is (``progress.py``: each stage, and each
body a build runs), then one ``{"id", "done", "rssMb"}`` (the build's reports, and the worker's
resident memory after it, in MiB; ``"retire": true`` too when it is over its cap, ``retirement``)
or ``{"id", "failed"}`` (with ``kind`` where it is a refusal: ``refusal``; with ``type`` where it is a
failure said in words alone, a file not written: ``frames.failed_type``). A file the build writes
is sent nowhere: a page serving it as a file reads it from the disk, as it reads any file another
program wrote. What the model prints goes to the worker's stderr, which the daemon passes on. The
worker exits when its stdin closes: the daemon's supervisor closes it to retire the worker
(``cad_server.engine.supervisor``, which speaks this protocol to every process the daemon starts).
Its first frame, ``{"ready": pid, "rssMb"}``, says it is up and its resident memory then.

A worker started with ``--standby`` is the daemon's standby: it loads the kernel before it says it is
ready (``load_kernel``) and builds nothing until a build takes it, when the daemon sends
``{"op": "adopt", "home"}`` -- the folder a fresh worker of that script would have started in, where
a request with no ``cwd`` runs -- and the build after it; it answers nothing to the adoption.

A ``{"id", "op": "where", "doc", "key", "kind", "ordinal"}`` request asks what made one
element of a document this worker built (``doc``, its id) (``build.made_by``): it is answered at once,
``{"id", "where": {...} | null}``, by the thread that reads the requests -- during a
build too, from the last build that named the document -- so a page asking about an
element never waits on a build.

An ``export`` request with ``check`` (``{"type", "process", "resolved", "candidates", "given", "token"}``,
``api.check``) and no destinations is a manufacturing check, which the daemon asks of its checks processes
alone -- this program started for a slot of the daemon's pool, never a model's worker -- of a file (``path``)
or of the bytes of a document the engine holds (``document``, its bytes after the line), measured in memory
(``_check``: the integration ``cad.registry.manufacturing_check`` names) and answered ``{"id", "done":
{"checked": ...}}``. Nothing stops a check from within: the daemon holds it to its limits from outside and
kills the process of one it stops, which holds nothing but what it read for checks. A checks process over its
memory cap after a check drops what it read (``shed``) and, still over it, is retired as a worker is after a
build.

A worker whose resident memory alone is over the workers' memory cap after a build
(``CAD_ENGINE_WORKER_RSS_MB``, by default a quarter of the machine's memory, which the daemon holds
all its processes to together: ``Supervisor.shed``; each request carries the daemon's,
``rssCapMb``, so a run's own environment never moves it: ``request_cap``) is retired: its reports
say so (``retired``), its answer says ``retire``, and the daemon closes its stdin: its documents are their
``.xbf`` files from then on (``models.Models.drain``). The daemon starts a fresh one for
the next build, a restart: a model whose xbf holds its closure unchanged is taken in seconds.

A request may carry bytes after its line (``{"bytes": N}``, the frame's form): an export of a
document's bytes (``{"document", "name"}``: the whole document's xbf bytes, as a ``result`` request with
``whole`` answers them) reads them as an on-disk xbf, so the documents worker exports, inspects and draws it, kinematics and
all, with no worker of its script started.

A ``build`` or ``export`` request carries its caller's environment (``env``), and the worker adopts it
before it runs (``adopt``): its ``os.environ`` becomes the caller's, but for what started this
interpreter (``places.RESTARTS``, which a request shares with its worker or is given another) and
what the worker set for itself. A run is the script in its caller's environment, as under
``python SCRIPT``; the worker is the interpreter, kept warm across them.

A ``result`` request with ``document`` reads the bytes after its line (an ``.xbf``'s, a shape's handed
over) as ``export`` does a held document's: its structure and shape bytes, as a built document's.

A ``{"id", "op": "preview", "script", "name", "values", "digest", "cwd", "env"}`` request asks for
one model of the script at other values of its declared parameters, which a page is trying
(``build.preview``): built in this worker's memo and answered with its structure, and its document as an
``.xbf``'s bytes after the line, which the page reads -- never kept, never written,
never said as a build's progress (no page but the one that asked sees it). Its refusals (``ParameterRefused``:
the script's bytes are not the ones the last run read) are answered ``{"id", "done": {"ok": false, "code",
"error", "hint"}}``.

A build runs with the cyclic collector off, and the worker collects once it is idle: the memo
keeps every live result of the last builds, millions of objects, and a full collection walks
all of them -- a second on a large model, paid inside whichever call allocates when it falls
due. It is paid after the worker has answered and no request has come for ``COLLECT_IDLE``
seconds, so a script calling its models one after another (each call a request) never waits
on the collection its last call left; the worker says it collected (``{"collected": seconds}``).
Only a worker over its memory cap after a build collects first, inside the build's answer, and
measures again: the cap judges what the worker holds, not the cycles it has yet to collect.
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
from typing import Any, Callable

from cad.engine import frames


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
    """The resident memory the daemon's workers, its standby and its render processes may hold
    together (``Supervisor.shed``), and so one of them alone after a build or a frame:
    ``CAD_ENGINE_WORKER_RSS_MB`` (``0`` for no cap), else a quarter of the machine's memory, at
    least 2 GiB. None: no cap."""
    given = os.environ.get("CAD_ENGINE_WORKER_RSS_MB", "").strip()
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


def memory_ceiling_mb() -> float | None:
    """The memory one busy process of the daemon may reach before the daemon stops its work
    (``Supervisor.overrun``): a build runs in native code, which nothing of its own interrupts, and
    left alone one that runs away takes the machine. ``CAD_ENGINE_WORKER_CEILING_MB`` (``0`` for
    none), else half the machine's memory, at least 4 GiB. None: no ceiling."""
    given = os.environ.get("CAD_ENGINE_WORKER_CEILING_MB", "").strip()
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

# A manufacturing check measured this long is stopped (``check_limits``): ``CAD_ENGINE_CHECK_SECONDS``, by
# default half an hour.
CHECK_SECONDS = 1800.0


def check_limits(cap: Callable[[], float | None] = rss_cap_mb) -> tuple[
        float | None, Callable[[], float | None], tuple[str, ...]]:
    """What one manufacturing check may take before whoever watches its process stops it -- the engine, of a
    check in one of its checks processes, or a caller that measures one itself in a process it starts
    (``cad._internal.manufacturing``): the seconds it may measure (None: no limit),
    ``CAD_ENGINE_CHECK_SECONDS``, by default ``CHECK_SECONDS``; its process's resident memory in MiB, asked each
    time it is looked at (None: no limit), ``CAD_ENGINE_CHECK_RSS_MB``, by default ``cap()`` -- the memory the
    engine holds all its processes to together (``rss_cap_mb``: ``CAD_ENGINE_WORKER_RSS_MB``), which one check
    alone never takes; ``0`` for no limit; and what is said of a setting that is no number of zero or more,
    for which the default holds."""
    notes: list[str] = []

    def number(name: str) -> float | None:
        given = os.environ.get(name, "").strip()
        if not given:
            return None
        try:
            value = float(given)
        except ValueError:
            value = -1.0
        if value < 0:
            notes.append(f"{name}={given!r} is no number of zero or more: the default holds")
            return None
        return value

    seconds, memory = number("CAD_ENGINE_CHECK_SECONDS"), number("CAD_ENGINE_CHECK_RSS_MB")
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


def request_cap(request: dict[str, Any]) -> float | None:
    """The memory cap a request holds this process to: the daemon's, which each request of its
    carries (``rssCapMb``; None: no cap); a request with none, this process's own (``rss_cap_mb``)."""
    return request["rssCapMb"] if "rssCapMb" in request else rss_cap_mb()


def retirement(reports: list[dict[str, Any]], resident: float | None, cap: float | None) -> bool:
    """After a build: this worker's resident memory (``resident``) against its cap (``cap``,
    ``request_cap``). Over it, each report says so (``retired``) and the worker is retired: the
    daemon drains and stops it once it has answered, and the next build is a fresh worker's -- a
    restart, which takes a model's xbf when nothing changed."""
    if resident is None or cap is None or resident <= cap:
        return False
    for report in reports:
        report["retired"] = (f"the worker held {resident:.0f} MB after the build, over its {cap:.0f} MB cap "
                             "(CAD_ENGINE_WORKER_RSS_MB): the next build starts a fresh one")
    return True


def resident_after_build(cap: float | None) -> float | None:
    """This worker's resident memory after a build (``resident_mb``), measured again after a
    collection where it is over its cap (``cap``): the cycles the build and the uncollected ones
    before it left are not what the worker holds. Under the cap nothing is collected here: that is
    paid once the worker is idle (the module docstring)."""
    resident = resident_mb()
    if resident is not None and cap is not None and resident > cap:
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

    from cad.engine.kernel import determinism, history, memo, trace  # noqa: F401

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
    set for itself; and, once an export that draws has told it (``told_display``), the engine's X display
    and its authority."""
    from cad.engine.places import BYTECODE, RESTARTS

    return {name: os.environ[name] for name in (*RESTARTS, *BYTECODE, "CAD_ENGINE_WORKER") if name in os.environ}


def told_display(told: Any, own: dict[str, str]) -> None:
    """The engine's X display and its authority (``places.DISPLAY``, ``places.XAUTHORITY``), as an export that
    draws tells them (``display``), kept with what no run's environment replaces (``own``, ``kept``) and set
    now: a still for a run with no ``DISPLAY`` of its own is drawn there (``render.context.display``). Told
    with the first picture, never at the worker's start, so an engine that draws nothing starts no display."""
    from cad.engine.places import DISPLAY, XAUTHORITY

    if not isinstance(told, dict):
        return
    found = {name: told[name] for name in (DISPLAY, XAUTHORITY) if isinstance(told.get(name), str) and told[name]}
    own.update(found)
    os.environ.update(found)


def adopt(environment: dict[str, str] | None, own: dict[str, str]) -> None:
    """A run's environment (its caller's) as ``os.environ``, but for ``own`` (``kept``); a
    request with none leaves it as it is. Only what differs is set or unset."""
    if not environment:
        return
    from cad.engine.places import BYTECODE, RESTARTS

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
    from cad.engine import places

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
    from cad.engine import build as engine_build
    from cad.engine import export

    tolerance = export.tolerance_of(request.get("tolerance"), request["destinations"])
    angle = export.angle_of(request.get("angle"), request["destinations"])
    zero = export.zero_of(request.get("zero"), request["destinations"])
    source_spec = request["source"]
    built: list[dict[str, Any]] = []
    if "id" in source_spec:
        # The daemon names a held document's worker or bytes (``Daemon.document``); in this process, none is.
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
        from cad.engine.progress import say

        path = Path(source_spec["path"])
        clock = time.perf_counter()
        say("read", detail=path.name)
        source = export.Source.read(path)
        log(f"read {path.name} in {time.perf_counter() - clock:.2f}s")
    if source.path is not None:
        for destination in request["destinations"]:  # every one, before anything is written
            why = export.refused(source.path, destination)
            if why:
                raise export.ExportRefused(why)
    if request.get("expected") and "document" not in source_spec:
        from cad.engine.export.viewer import check
        check(source, request["expected"])  # a held document's revision is the daemon's to check
    from cad.engine.progress import say

    destinations = [Path(destination) for destination in request["destinations"]]
    # Every destination checked, and drawn where its kind can refuse only once drawn (a DXF, a GLB, a
    # robot description), before any is written: a refusal leaves no file of the export behind. Its
    # time is its row's; its frames are its write's, below, so the count only goes up.
    prepared: list[tuple[Any, float]] = []
    for target in destinations:
        clock = time.perf_counter()
        if request.get("original"):
            prepared.append((None, 0.0))
            continue
        prepared.append((export.prepare(source, None, target, tolerance, angle, zero), time.perf_counter() - clock))
    files = []
    for index, (target, (ready, drew)) in enumerate(zip(destinations, prepared)):
        clock = time.perf_counter()
        # Each destination written, counted of them all (``progress.py``: an export's ``write``).
        say("write", detail=target.name, count=[index, len(destinations)])
        before = _stat(target)
        robot: list[dict[str, Any]] = []
        try:
            if ready is None:
                from cad.engine.export.viewer import original
                size = original(source, target, request["expected"])
            else:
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
        from cad.engine import snapshot

        options = dict(request["draw"])
        out = Path(options.pop("out"))
        clock = time.perf_counter()
        drawn = snapshot.draw(source, out, **options)
        files.append({"path": str(out), "kind": "png", "bytes": drawn["bytes"],
                      "seconds": round(time.perf_counter() - clock, 4)})
    if request.get("draw_still"):
        from cad.engine.snapshot import Still, _occt

        options = request["draw_still"]
        out = Path(options["out"])
        drawn = _occt(source.path or out.with_suffix(".xbf"), out, Still.from_json(options["still"]),
                      False, source, time.perf_counter())
    return {"reports": built, "files": files, "drawn": drawn}


def job_progress(send: Callable[[dict[str, Any]], None], request: dict[str, Any], *,
                 cwd: str | None = None) -> Any:
    """An ``export`` request's progress (``progress.py``), each frame to ``send``: a snapshot's for a
    request that draws (``draw``, ``draw_still``), an export's otherwise, named for what it is of --
    a model as its report names it (``script::function``), a held document by its name, a file by
    its name -- and the files it writes (its destinations, or its picture)."""
    from cad.engine.progress import Progress

    source = request["source"]
    drawing = request.get("draw") or request.get("draw_still")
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


def _result(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """A ``result`` request: the document of a model this worker built, as its structure and each
    part's shape bytes (``[key, size]`` in ``shapes``, the bytes after the line in order)."""
    from cad.engine import build as engine_build

    if request.get("document"):
        # The bytes of a document no worker holds (an .xbf's, a shape's handed over): read as a file's are.
        source = engine_build.held_source(request.get("payload") or b"", str(request.get("name") or "document"))
    else:
        source = engine_build.held(Path(request["script"]), request["name"])
    if source is None:
        raise engine_build.BuildError(f"no model named {request['name']!r} is built in this worker")
    keys = [prototype["key"] for prototype in source.structure["prototypes"]]
    data = [source.shape_data(key) for key in keys]
    from cad.engine import previous

    _writer, closure = previous.read_record(source.xcaf)
    answer = {"structure": source.structure, "closure": json.loads(closure) if closure else None,
              "shapes": [[key, len(part)] for key, part in zip(keys, data)],
              "placements": [[list(path), matrix] for path, matrix in source.locals().items()]}
    if request.get("whole"):
        # A check's: the whole document as the xbf bytes ``@xbf('….xbf')`` writes, after the shapes -- for
        # one taken from its .xbf, the bytes it was taken with (a read is never written).
        from cad.engine import document

        whole = (None if request.get("document") else engine_build.taken(Path(request["script"]), request["name"])) \
            or document.to_bytes(source.xcaf, source.shapes.values())
        answer["xbf"] = len(whole)
        data.append(whole)
    return answer, b"".join(data)


def _preview(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """A ``preview`` request: one model at other values of its parameters (``build.preview``)."""
    from cad.engine import build as engine_build
    from cad.engine.parameters import ParameterRefused

    values = request.get("values")
    if not isinstance(values, dict):
        raise ValueError("a preview names its values: {name: number}")
    cwd = request.get("cwd")
    try:
        return engine_build.preview(Path(request["script"]), str(request["name"]), values,
                                    cwd=Path(cwd) if cwd else None, digest=request.get("digest"))
    except ParameterRefused as refused:
        return {"ok": False, "code": refused.code, "error": str(refused), "hint": refused.hint}, b""


# --- a manufacturing check, in a checks process ---------------------------------------------------------


# The files a checks process holds, by path: each the digest of the bytes it read, their source and their size,
# the most recent last. A file is read once while its bytes stay as they were, whatever its modification time
# says, and a new digest replaces the old one's. Held to ``_FILES_KEPT`` files and ``KEPT_BYTES`` of them (their
# bytes on disk, the size a read source takes in memory is said by), and dropped whole when the process is over
# its memory cap (``shed``).
_FILES: "dict[str, tuple[str, Any, int]]" = {}
_FILES_KEPT = 4
# The bytes each of a checks process's memos of what a check read holds at most (``_FILES``, ``_DOCUMENTS``):
# one larger is read for its check and not kept.
KEPT_BYTES = 256 * 2**20


def _bounded(memo: "dict[str, Any]", count: int, size: Callable[[Any], int]) -> None:
    """``memo`` held to ``count`` entries and ``KEPT_BYTES`` of them (``size`` of each), the least recently
    used (the first) going first."""
    while memo and (len(memo) > count or sum(size(held) for held in memo.values()) > KEPT_BYTES):
        memo.pop(next(iter(memo)))


def shed() -> None:
    """What this checks process holds of the checks it measured, dropped: the files and documents it read
    (``_FILES``, ``_DOCUMENTS``)."""
    _FILES.clear()
    _DOCUMENTS.clear()


def resident_after_check(cap: float | None) -> float | None:
    """A checks process's resident memory after a check (``resident_mb``): over its cap (``cap``), what it read
    for checks is dropped first (``shed``) and it is measured again after a collection, so it is retired only
    for what it cannot let go."""
    resident = resident_mb()
    if resident is not None and cap is not None and resident > cap:
        shed()
        gc.collect()
        resident = resident_mb()
    return resident


def _file(path: Path) -> tuple[Any, str | None, bool]:
    """A STEP's or an xbf's file as a source, read once while its bytes stay as they were (``_FILES``), the
    digest of the bytes it was read from -- None where they changed while it was read, so nothing is measured
    of them -- and whether it was read now."""
    import hashlib

    from cad.engine import document, export

    def digest() -> str:
        found = hashlib.blake2b(digest_size=20)
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                found.update(block)
        return found.hexdigest()

    before = digest()
    held = _FILES.pop(str(path), None)
    if held is not None and held[0] == before:
        _FILES[str(path)] = held
        return held[1], before, False
    source = export.Source.from_loaded(document.Loaded(path))
    if digest() != before:
        return source, None, True  # rewritten while it was read: no version of the file is what was read
    try:
        size = path.stat().st_size
    except OSError:
        size = KEPT_BYTES + 1
    if size <= KEPT_BYTES:
        _FILES[str(path)] = (before, source, size)
        _bounded(_FILES, _FILES_KEPT, lambda row: row[2])
    return source, before, True


# The held documents' bytes a checks process holds, by their id: each the version it was sent at (the
# daemon's generation of it), its source and its bytes' size, the most recent last. A version read once: a
# new one replaces it. Held to ``_DOCUMENTS_KEPT`` and ``KEPT_BYTES``, and shed with ``_FILES``.
_DOCUMENTS: "dict[str, tuple[str, Any, int]]" = {}
_DOCUMENTS_KEPT = 4


def _document(spec: dict[str, Any], payload: bytes) -> tuple[Any, bool]:
    """A held document's bytes as a source (``build.held_source``), read once per version (``_DOCUMENTS``)
    where the request says its version, and whether they were read now."""
    from cad.engine import build as engine_build

    ident, version = str(spec["document"]), spec.get("version")
    held = _DOCUMENTS.pop(ident, None)
    if held is not None and version is not None and held[0] == version:
        _DOCUMENTS[ident] = held
        return held[1], False
    reads = engine_build.held_reads
    source = engine_build.held_source(payload, str(spec.get("name") or "document"), origin=spec.get("origin"))
    if version is not None and len(payload) <= KEPT_BYTES:
        _DOCUMENTS[ident] = (str(version), source, len(payload))
        _bounded(_DOCUMENTS, _DOCUMENTS_KEPT, lambda row: row[2])
    return source, engine_build.held_reads != reads


def _check(request: dict[str, Any]) -> dict[str, Any]:
    """An ``export`` request with ``check``: the document it names -- the bytes of one the engine holds
    (``document``, read once per version: ``_document``) or a STEP's or an xbf's file (``_file``) -- checked in
    memory (its integration's ``held``). Answers ``{"reports": [], "files": [], "checked"}``, the ``checked``
    saying the release that measured it, what measures here (``measures``), whether it read the document anew
    (``read``) and, for a file, the digest of the bytes it measured -- or, where they changed while it read
    them, ``changed`` and nothing measured: no version of the file is those bytes. A caller of other code or
    libraries than this process's is answered with no ``checked``, nothing measured."""
    from cad.engine import export
    from cad.engine.contract import measures_for, measuring, release
    from cad.registry import interference_check, manufacturing_check

    spec = request["source"]
    check = request["check"]
    mine = measuring()
    if not measures_for(check.get("measures"), mine):
        # Another code or library than the caller's: nothing measured, and the caller measures it its own way.
        return {"reports": [], "files": [], "release": release(), "measures": mine}
    said = {"release": release(), "measures": mine}
    read = Path(spec["path"]).name if "path" in spec else None  # how a reading failure names it
    digest, fresh = None, False
    try:
        if "document" in spec:
            source, fresh = _document(spec, request.get("payload") or b"")
        elif "path" in spec:
            source, digest, fresh = _file(Path(spec["path"]))
            if digest is None:
                return {"reports": [], "files": [], "checked": {**said, "read": True, "digest": None, "changed": True}}
        else:
            raise export.ExportRefused("a check reads a document the engine holds or a STEP's or an xbf's file")
    except export.ExportRefused:
        raise
    except Exception as error:  # noqa: BLE001 - a document that does not read is the check's answer
        checked = {"unmeasured": {"code": "document_unreadable",
                                  "message": f"failed to read {read or 'the document'}: {error}"}}
    else:
        # A check is its family's to measure: an interference check's (``cad._internal.interference``), else a manufacturing one's.
        measurer = interference_check() if check.get("process") == "interference" else manufacturing_check()
        checked = measurer.held(source, check, read)
    return {"reports": [], "files": [], "checked": {**checked, **said, "read": fresh,
                                                    **({"digest": digest} if "path" in spec else {})}}


def refusal(error: BaseException) -> dict[str, str]:
    """A refusal's type, carried beside its words: a ``ValueError`` (an ``ExportRefused``, a
    ``SnapshotRefused``, a ``KinematicsError``, ...) answered as ``kind``, ``module:name``, so the
    caller raises it as that type (``api._failed``) and a refused export or snapshot is refused the
    same through the daemon as in the caller's own process (``daemon=False``), with the part of the
    request a snapshot's refusal named (``part``: ``SnapshotRefused.part``). Anything else is no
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
# How often a build's progress is written to its state at most, and how often its memory is read.
STATE_SECONDS = 0.1
CEILING_SECONDS = 1.0
# What its ``stderr.log`` holds at most before it is rotated, once (``stderr.log.1``).
LOG_BYTES = 1 << 20
# Its exit past its memory ceiling, which no build answers.
OVER_MEMORY = 70
# The refusals a caller builds in its own process after (``api._in_worker``): a build whose key is another's (another
# environment's), and any build or preview asked of a worker that is going.
OTHER_ENV = "other_env"
RETIRING = "retiring"


def idle_seconds() -> float:
    """How long this worker waits idle and unwatched before it exits: ``CAD_WORKER_IDLE_SECONDS`` (a number of zero
    or more), else ``IDLE_SECONDS``."""
    try:
        value = float(os.environ.get(IDLE_VARIABLE, "").strip() or "nan")
    except ValueError:
        value = float("nan")
    return value if value >= 0 else IDLE_SECONDS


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
                from cad.engine.atomic_replace import replace_atomic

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
        from cad.engine.previewing import Book
        from cad.engine.previous import version

        self.held, self.key, self.script = held, key, script
        self.folder: Path = held.entry.folder
        self.release = version()
        self.book = Book()
        self.lock = threading.Lock()
        self.jobs: "queue.Queue[_Job | None]" = queue.Queue()
        self.waiting: dict[str, _Job] = {}  # per document, the preview that waits
        self.builds_waiting = 0
        self.busy = False
        self.retiring = threading.Event()
        self.kernel_ready = threading.Event()
        self.listener: Callable[[dict[str, Any]], None] | None = None
        self.built = 0
        self.home = os.path.dirname(script)
        # Where it stands between requests: never its own folder, which it removes as it goes, nor a project's.
        self.neutral = _neutral_folder()
        self.own = kept()
        self.idle = idle_seconds()
        self.door: Any = None
        self.said_cache: str | None = None
        self.state: dict[str, Any] = {"state": "starting", "lastUsed": time.time(), "rssMb": None,
                                      "kernelLoaded": False, "progress": None, "outcome": None, "queued": 0,
                                      "documents": {}, "parameters": {}, "overMemory": False}
        self.written = 0.0

    # --- its state ------------------------------------------------------------------------------------------

    def set(self, force: bool = True, **fields: Any) -> None:
        """Fields of ``state.json`` changed and the file written (by this process alone); a progress frame at
        most every ``STATE_SECONDS`` unless ``force``."""
        with self.lock:
            self.state.update(fields)
            now = time.monotonic()
            if not force and now - self.written < STATE_SECONDS:
                return
            self.written = now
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
        if not self.kernel_ready.wait(KERNEL_PATIENCE):
            say(KERNEL_NOTICE)
            self.kernel_ready.wait()

    def cache(self) -> None:
        """Where the cache folder refuses this process (a sandbox's), its cache in the record's own folder from now
        on (``workers.own_cache``), said once, to the first build."""
        from cad.engine import places
        from cad.engine.workers import own_cache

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
        """A build past the memory ceiling (``memory_ceiling_mb``), read twice ``CEILING_SECONDS`` apart, stops the
        worker: its state says so (``overMemory``, an ``over_memory`` outcome), and it exits ``OVER_MEMORY``. A
        build runs in native code nothing interrupts, and one that runs away takes the machine."""
        ceiling = memory_ceiling_mb()
        if ceiling is None:
            return
        over = 0
        while True:
            time.sleep(CEILING_SECONDS)
            used = footprint_mb(os.getpid()) if self.busy else None
            over = over + 1 if used is not None and used > ceiling else 0
            if over >= 2:
                print(f"cad: the build passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
                      "CAD_ENGINE_WORKER_CEILING_MB): the worker stops", file=sys.stderr, flush=True)
                self.set(overMemory=True, outcome={"failed": "over_memory", "at": time.time(),
                                                   "error": "over_memory"})
                os._exit(OVER_MEMORY)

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
        from cad.engine.parameters import ParameterRefused
        from cad.engine.profiling import quiet
        from cad.engine.previewing import busy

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
                elif op == "where":
                    from cad.engine.build import made_by

                    try:
                        found = made_by(str(request.get("document")), str(request.get("key")),
                                        str(request.get("kind")), int(request.get("ordinal") or 0))
                    except Exception:  # noqa: BLE001 - a question it cannot answer is answered with nothing
                        found = None
                    send({"done": found})
                elif op == "retire":
                    send({"done": {}})
                    self.retire()
                else:
                    send({"failed": f"unknown request {op!r}"})
            except ParameterRefused as refused:
                send({"failed": str(refused), "code": refused.code, "hint": refused.hint})

    def retire(self) -> None:
        """Asked to go: no request taken from now on, the door closed, and the worker gone once the line is done."""
        if self.retiring.is_set():
            return
        self.retiring.set()
        self.set(state="retiring")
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
        from cad.engine import facts
        from cad.engine.build import BuildError, build
        from cad.engine.progress import Progress, building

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
                self.set(force=False, progress=frame)

            said = Progress(progressed, script=script, cwd=cwd)
            with building(said):
                said.load()
                self.kernel(lambda text: send({"log": text, "stream": "notice"}))
                reports = build(script, request.get("functions") or None, log=lambda text: send({"log": text}),
                                cwd=Path(cwd) if cwd else None, verify=bool(request.get("verify")),
                                profile=bool(request.get("profile")), run=request.get("run"), take=True)
            said.attach(reports)
            cap = rss_cap_mb()
            resident = resident_after_build(cap)
            if retirement(reports, resident, cap):
                self.retiring.set()  # over its cap after the build: it answers, then goes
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
            self.set(outcome={"failed": True, "at": time.time(), "error": last_words(answer["failed"])})
        with self.lock:
            self.builds_waiting -= 1
        # Its state first, then the answer: a caller answered reads the state the build left.
        self.set(state=RETIRING if self.retiring.is_set() else "idle", progress=None, lastUsed=time.time(),
                 documents=self.book.documents(), parameters=self.book.parameters())
        self.drain()
        send(answer)
        try:
            from cad.engine import api

            result = api.Report(reports, round(time.perf_counter() - began, 4), fresh) if "done" in answer else None
            error = api._failed(answer) if "failed" in answer else None
            facts.spool("build", env=request.get("env") or {}, facts=api._facts(
                "build", (), {}, {"worker": {"fresh": fresh}}, result, error, time.perf_counter() - began))
        except Exception:  # noqa: BLE001 - a count never fails the build it counts
            pass
        if self.retiring.is_set():
            self.jobs.put(None)

    def _preview(self, job: _Job) -> None:
        from cad.engine import build as engine_build
        from cad.engine.parameters import ParameterRefused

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
            self.set(state=RETIRING if self.retiring.is_set() else "idle", lastUsed=time.time())

    # --- idle ------------------------------------------------------------------------------------------------

    def tend(self, pressure: Any) -> bool:
        """An idle worker's look around, every ``TEND_SECONDS``: its memory written; whether it goes now -- asked
        to, its record gone, idle ``idle`` seconds with no lease watching it, or first in the memory rule's order
        (``record.shed_order``)."""
        from cad.engine import record

        resident = resident_mb()
        with self.lock:
            old = self.state.get("rssMb")
        if resident is not None and (old is None or abs(resident - old) >= 1):
            self.set(rssMb=round(resident))
        if self.retiring.is_set() or (self.folder / record.RETIRING).exists():
            return True  # asked to, or marked by an admission that could not ask
        if not (self.folder / record.RECORD).exists():
            return True  # its record removed (its folder with it): nobody can reach it
        now = time.time()
        if now - float(self.snapshot().get("lastUsed") or now) >= self.idle and not self.held.entry.watched(now):
            return True
        cap = rss_cap_mb()
        if cap is None:
            return False
        try:
            under = pressure()
        except Exception:  # noqa: BLE001 - a signal that cannot be read is no pressure
            under = False
        return any(each.key == self.key for each in record.shed_order(record.survey(now), cap, under))

    def leave(self) -> None:
        """Gone: no request taken, what is in the line answered, and the entry let go (its folder removed)."""
        self.retiring.set()
        self.set(state=RETIRING)
        if self.door is not None:
            self.door.close()
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                break
            if job is not None:
                self.run(job)
        self.held.let_go()


def last_words(text: Any) -> str:
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _pressure() -> Callable[[], bool]:
    """The memory-pressure signal the memory rule halves its cap under: ``CAD_ENGINE_PRESSURE`` where set, else
    the system's (``serve.Pressure``)."""
    from cad.engine.serve import Pressure

    try:
        signal = Pressure.from_environment() if os.environ.get(Pressure.ENVIRONMENT, "").strip() else Pressure()
    except ValueError:
        signal = Pressure()
    return signal.under


def serve(key: str, script: str) -> int:
    """``python -P -m cad.engine.worker --serve KEY SCRIPT``: the worker of the record's entry ``KEY``, for the
    script ``SCRIPT`` (``cad.engine.workers``). It takes its entry (another holding it: exits 0 at once), opens its
    door before it loads the kernel, and serves until it goes: asked to, idle and unwatched, shed for memory, or
    past its memory ceiling. Each build and preview runs in one line, in the order asked; a ``state``, a
    ``parameters``, a ``where`` and a ``retire`` are answered at once, during a build too."""
    os.environ["CAD_ENGINE_WORKER"] = "1"
    from cad.engine import door, record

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
    threading.Thread(target=serving.load, name="cad-kernel", daemon=True).start()
    threading.Thread(target=serving.watch_ceiling, name="cad-ceiling", daemon=True).start()
    pressure = _pressure()
    gc.disable()
    owed = False
    while True:
        try:
            job = serving.jobs.get(timeout=COLLECT_IDLE if owed else TEND_SECONDS)
        except queue.Empty:
            if owed:
                gc.collect()  # idle: the cycles the last builds left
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
    # seam S1: the stdin protocol below is the old server's, which still starts its own workers and standby.
    os.environ["CAD_ENGINE_WORKER"] = "1"
    from cad.engine.contract import measuring

    measuring()  # what measures its checks: its code as it starts, before anything a check measures with loads
    protocol = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # the model's prints go where the daemon reads logs from
    sys.stdout = sys.stderr
    # The daemon's requests come on a handle of the worker's own, and standard input is the null
    # device (``places.standard_input_aside``): on Windows a model's first import would otherwise wait
    # for the daemon's next request, which waits for the build -- a worker that never builds. And a
    # model reading its input reads none of the protocol.
    from cad.engine.places import standard_input_aside

    asked = os.fdopen(standard_input_aside(), "rb")

    lock = threading.Lock()

    def send(message: dict[str, Any], payload: bytes = b"") -> None:
        with lock:  # a frame is whole: the build's thread and the reader's both send
            frames.write(protocol, message, payload)

    from cad.engine.build import BuildError, build, made_by
    from cad.engine.export import ExportIncomplete
    from cad.engine.profiling import quiet
    from cad.engine.progress import Progress, building

    def progress(ident: Any, **where: Any) -> Progress:
        """A build request's progress, each frame sent as ``{"id", "progress"}`` (``progress.py``)."""
        return Progress(lambda frame: send({"id": ident, "progress": frame}), **where)

    requests: "queue.Queue[dict[str, Any] | None]" = queue.Queue()

    def read() -> None:
        """Every request as it comes: a ``where`` answered here and now, the rest queued
        for the build loop."""
        try:
            for line in asked:
                if not line.strip():
                    continue
                with quiet():  # a request read while a build is profiled waits for the profile (``profiling``)
                    request = json.loads(line)
                    if request.get("bytes"):
                        request["payload"] = asked.read(int(request["bytes"]))
                    if request.get("op") == "where":
                        try:
                            found = made_by(request["doc"], request["key"], request["kind"], int(request["ordinal"]))
                        except Exception:  # noqa: BLE001 - a question it cannot answer is answered with nothing
                            found = None
                        send({"id": request.get("id"), "where": found})
                    else:
                        requests.put(request)
        finally:
            requests.put(None)

    # A request runs in its folder (its ``cwd``, else the one this worker started in: its script's),
    # so a model's relative reads resolve as before; between requests the worker stands in the
    # engine's own folder where it is this user's alone (``places.folder_refusal``), else the
    # temporary folder, so an idle worker holds no project folder open (on Windows, a folder a
    # process stands in cannot be renamed or deleted) and never stands in a folder others write.
    home, neutral = os.getcwd(), _neutral_folder()
    os.chdir(neutral)
    own = kept()

    def leave() -> None:
        try:
            os.chdir(neutral)
        except OSError:
            pass

    if "--standby" in sys.argv[1:]:
        load_kernel()
    resident = resident_mb()
    send({"ready": os.getpid(), "rssMb": None if resident is None else round(resident)})
    gc.disable()
    threading.Thread(target=read, daemon=True).start()
    owed = False  # a collection, since the last request answered
    while True:
        if owed:
            try:
                request = requests.get(timeout=COLLECT_IDLE)
            except queue.Empty:
                clock = time.perf_counter()
                gc.collect()  # idle: the cycles the last builds left
                owed = False
                send({"collected": round(time.perf_counter() - clock, 4)})
                continue
        else:
            request = requests.get()
        if request is None:
            break
        ident = request.get("id")
        op = request.get("op")
        if op in ("export", "result", "preview"):
            try:
                told_display(request.get("display"), own)
                adopt(request.get("env"), own)
                cwd = request.get("cwd")
                os.chdir(cwd or home)
                if op == "export" and request.get("check"):
                    # A manufacturing check, measured in memory; over the cap after it, retired as after a build.
                    from cad.engine.export import ExportRefused

                    try:
                        done = _check(request)
                    except ExportRefused:
                        raise  # a request that names nothing to check: refused by its type, below
                    except Exception as error:  # noqa: BLE001 - the check's own failure: its words, not its stack
                        traceback.print_exc()  # the stack on this process's stderr, never in the answer
                        send({"id": ident, "failed": f"{type(error).__name__}: {error}"})
                    else:
                        cap = request_cap(request)
                        resident = resident_after_check(cap)
                        retire = resident is not None and cap is not None and resident > cap
                        send({"id": ident, "done": done, "rssMb": None if resident is None else round(resident),
                              **({"retire": True} if retire else {})})
                elif op == "export":
                    # An export's frames, or a snapshot's for a request that draws (``job_progress``).
                    said = job_progress(lambda frame: send({"id": ident, "progress": frame}), request, cwd=cwd)
                    with building(said):
                        done = _export(request, lambda text: send({"id": ident, "log": text}))
                    said.attach(done.get("reports") or [])
                    cap = request_cap(request)
                    resident = resident_after_build(cap)
                    # Said in its reports, and to the daemon (``retire``), which retires it.
                    retire = bool(done.get("reports")) and retirement(done["reports"], resident, cap)
                    send({"id": ident, "done": done, "rssMb": None if resident is None else round(resident),
                          **({"retire": True} if retire else {})})
                elif op == "preview":
                    answer, payload = _preview(request)
                    resident = resident_mb()
                    send({"id": ident, "done": answer, "rssMb": None if resident is None else round(resident)}, payload)
                else:
                    answer, payload = _result(request)
                    send({"id": ident, "done": answer}, payload)
            except (BuildError, ValueError, OSError) as error:
                # A refusal by its type and part; a failure (a file not written, a BuildError) by its type.
                send({"id": ident, "failed": str(error), **(refusal(error) or frames.failed_type(error))})
            except ExportIncomplete as error:  # an export that wrote some files: what failed, by its cause's type
                send({"id": ident, "failed": str(error), **error.failed_type()})
            except BaseException as error:  # noqa: BLE001 - the worker answers every request
                send({"id": ident, "failed": "".join(traceback.format_exception(type(error), error,
                                                                                error.__traceback__))})
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    return 1
            finally:
                leave()
            owed = True
            continue
        if op == "adopt":
            home = str(request.get("home") or home)  # the standby, taken: its script's folder from now on
            continue
        if op != "build":
            send({"id": ident, "failed": f"unknown request {op!r}"})
            continue
        try:
            adopt(request.get("env"), own)
            cwd = request.get("cwd")
            os.chdir(cwd or home)
            script = Path(request["script"])
            # Where the build is, frame by frame; each report holds its model's last.
            said = progress(ident, script=script, cwd=cwd)
            with building(said):
                said.load()
                kernel(lambda text: send({"id": ident, "notice": text}))
                reports = build(script, request.get("functions") or None,
                                log=lambda text: send({"id": ident, "log": text}), cwd=Path(cwd) if cwd else None,
                                verify=bool(request.get("verify")), profile=bool(request.get("profile")),
                                run=request.get("run"), take=bool(request.get("take")))
            said.attach(reports)
            cap = request_cap(request)
            resident = resident_after_build(cap)
            # Said in its reports, and to the daemon (``retire``), which drains it, then retires it.
            retire = retirement(reports, resident, cap)
            # Its memory now, which the daemon's status shows (``rssMb``).
            send({"id": ident, "done": reports, "rssMb": None if resident is None else round(resident),
                  **({"retire": True} if retire else {})})
        except BuildError as error:
            send({"id": ident, "failed": str(error), **frames.failed_type(error)})
        except BaseException as error:  # noqa: BLE001 - the worker answers every request
            send({"id": ident, "failed": "".join(traceback.format_exception(type(error), error, error.__traceback__))})
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                return 1
        finally:
            leave()
        owed = True  # answered: the cycles the build left, collected once idle
    return 0


if __name__ == "__main__":
    sys.exit(main())
