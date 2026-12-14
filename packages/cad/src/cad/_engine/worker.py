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

A worker's memory is its own, never weighed against the other workers': while it builds, the memory ceiling holds
it (``memory_ceiling_mb``), watched from outside by its watchdog (``watchdog``: a call of the kernel holds the
interpreter, so no thread of its own could look during one), and a build that passes it fails, saying which of its
files it had written; so a worker that holds more than three quarters of its ceiling once its build is answered goes
(``near_ceiling``, ``CEILING_SHARE``), its reports saying so (``retired``), and the next build, a fresh worker's,
always has a quarter of the ceiling to grow in. Its documents are their
``.xbf`` files from then on. Otherwise it stays warm until it is idle (``IDLE_SECONDS``) or the count of workers
needs its place (``record.admit``). A worker of a 166 MB document holds about 3.5 GB between its edits, under the
6 GB that is three quarters of a 16 GB machine's 8 GB ceiling: it stays warm.

A ``build`` request carries its caller's environment (``env``), and the worker adopts it
before it runs (``adopt``): its ``os.environ`` becomes the caller's, but for what started this
interpreter (``places.RESTARTS``, which a request shares with its worker or is given another) and
what the worker set for itself. A run is the script in its caller's environment, as under
``python SCRIPT``; the worker is the interpreter, kept warm across them.

A ``{"op": "preview", "document", "values"}`` request asks for one model of the script at other values of its
declared parameters, which a page is trying (``previewing``, ``build.preview``): checked against the parameters
the last build recorded for that document, built in this worker's memo, in the working folder and environment of
that build, and answered ``{"done": ...}`` with its document as an ``.xbf``'s bytes after the line, which the
viewer writes to a file of its own for the page -- never kept here, never written to the model's files, never said
as a build's progress (no page but the one that asked sees it) -- and that document's structure after them, the mesh
of each part it made new written first where the viewer's store answers a page (``giving.previewed``), so the page's
first reads of it find them kept.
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
on the collection its last call left -- after a preview, ``COLLECT_IDLE_PREVIEW``, so a drag's
next value never waits on one either; the worker says it collected (``{"collected": seconds}``).
Then, and once it has written what a page reads of a version where no build or preview runs or
waits (``wrote``; else at the idle point after that build), it hands back to the system the pages
its allocator freed (``serve._give_back``: glibc's ``malloc_trim``), which glibc keeps resident
otherwise, each thread's arena apart: what the build, the hand-off and the writer each freed stays
resident beside the others' and adds to the next build's peak. A worker of a
166 MB document holds 3.5 GB between its edits so, not 4.5, and its edits peak about 0.8 GB lower
(measured). The next build takes again, as page faults, what it touches of what was given back: a
fraction of a second.
Only a worker near its ceiling after a build collects first, inside the build's answer, and measures
again: the rule judges what the worker holds, not the cycles it has yet to collect.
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

from cad._engine import frames, watchdog
# The one measure of a member's memory, read from outside it: its watchdog's (``watchdog``).
from cad._engine.watchdog import footprint_mb


# How long the worker waits for a next request, once it has answered, before it collects.
COLLECT_IDLE = 0.5
# The same once it has answered a preview: a drag's values come less than this apart, and a collection is not
# interrupted, so a preview that came as one began would wait for all of it.
COLLECT_IDLE_PREVIEW = 2.0
# A build on a worker whose kernel is not loaded (a fresh worker, or one that came before the
# standby was ready) loads it first (``kernel``); a load still going after this many seconds is said
# to the caller, once (a ``{"id", "notice"}`` frame): the operating system's first look at a fresh
# installation's native libraries (macOS checks each once) takes up to about 50 s, where a load
# it has already looked at takes 2 to 3.
KERNEL_PATIENCE = 5.0
KERNEL_NOTICE = "loading the CAD kernel for the first time in this environment, up to a minute"
# --- the worker's memory --------------------------------------------------------------------------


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


def _usable_mb() -> float | None:
    """The memory this process may use, in MiB: the machine's, or on Linux its control group's limit where that is
    less (``_cgroup_mb``: a container's, a CI runner's, a sandbox's), past which the system ends a process with no
    word. None where neither says."""
    known = [held for held in (_physical_mb(), _cgroup_mb()) if held is not None]
    return min(known) if known else None


def _cgroup_mb(listed: str = "/proc/self/cgroup", mounted: str = "/sys/fs/cgroup") -> float | None:
    """The least memory limit set on this process's control group or on any group above it, in MiB (Linux: v2's
    ``memory.max``, v1's ``memory.limit_in_bytes``, where they are mounted), or None where none is set or the system
    has none (no ``/proc``: macOS, Windows). A group named outside the mount's namespace is read from the mount's
    root, which is the namespace's own group."""
    try:
        with open(listed, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    limits: list[int] = []
    for line in lines:
        _number, _, rest = line.partition(":")
        controllers, _, group = rest.partition(":")
        if not controllers:
            root, name = Path(mounted), "memory.max"
        elif "memory" in controllers.split(","):
            root, name = Path(mounted) / "memory", "memory.limit_in_bytes"
        else:
            continue
        parts = [part for part in group.split("/") if part]
        folder = root.joinpath(*parts) if ".." not in parts else root
        while True:
            try:
                text = (folder / name).read_text(encoding="ascii").strip()
                if text != "max":
                    limits.append(int(text))
            except (OSError, ValueError):
                pass
            if folder == root:
                break
            folder = folder.parent
    return min(limits) / 2**20 if limits else None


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


def check_memory_mb() -> float | None:
    """The resident memory one manufacturing check may reach by default (``check_limits``): a quarter of the memory
    this process may use (``_usable_mb``), at least 2 GiB but never more than half of it. None where the machine will
    not say."""
    usable = _usable_mb()
    return None if usable is None else min(max(usable / 4, 2048.0), usable / 2)


# After a build a worker holding more than this share of its memory ceiling goes (``near_ceiling``), and so does an
# idle reader: the next build or read, a fresh process's, then always has a quarter of the ceiling to grow in.
CEILING_SHARE = 0.75


def near_ceiling(resident: float | None, ceiling: float | None) -> bool:
    """Whether a member holding ``resident`` MiB after its work holds more than ``CEILING_SHARE`` of its memory
    ``ceiling`` (``memory_ceiling_mb``); never where there is no ceiling or its memory is unknown."""
    return resident is not None and ceiling is not None and resident > ceiling * CEILING_SHARE


def memory_ceiling_mb() -> float | None:
    """The memory one busy worker may reach before its watchdog ends it (``watchdog``, ``Serving.watch_ceiling``): a
    build runs in native code, which nothing of its own interrupts, and left alone one that runs away takes the
    machine. ``CAD_WORKER_CEILING_MB`` (``0`` for none), else half the memory this process may use (``_usable_mb``:
    a container's limit where it is less than the machine's, which the system would end the worker at with no word),
    at least 4 GiB but never more than three quarters of it. None: no ceiling."""
    from cad._compat import env

    given = (env.get("CAD_WORKER_CEILING_MB") or "").strip()
    if given:
        try:
            value = float(given)
        except ValueError:
            value = -1.0
        if value >= 0:
            return value or None
    usable = _usable_mb()
    return None if usable is None else min(max(usable / 2, 4096.0), usable * 0.75)


# --- a manufacturing check's limits ---------------------------------------------------------------

# A manufacturing check measured this long is stopped (``check_limits``): ``CAD_CHECK_SECONDS``, by
# default half an hour.
CHECK_SECONDS = 1800.0


def check_limits(cap: Callable[[], float | None] = check_memory_mb) -> tuple[
        float | None, Callable[[], float | None], tuple[str, ...]]:
    """What one manufacturing check may take before the caller that measures it in a process it starts
    (``cad._internal.manufacturing``) stops it: the seconds it may measure (None: no limit),
    ``CAD_CHECK_SECONDS``, by default ``CHECK_SECONDS``; its process's resident memory in MiB, asked each
    time it is looked at (None: no limit), ``CAD_CHECK_RSS_MB``, by default ``cap()`` (``check_memory_mb``: a
    quarter of the memory this process may use); ``0`` for no limit; and what is said of a setting that is no
    number of zero or more, for which the default holds."""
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

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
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


def retirement(reports: list[dict[str, Any]], resident: float | None, ceiling: float | None) -> bool:
    """After a build: whether this worker, holding ``resident`` MiB, goes: where it holds more than three quarters of
    its memory ``ceiling`` (``near_ceiling``), alone or not. Where it does, each report says so (``retired``) and the
    worker is retired: it goes once it has answered, and the next build is a fresh worker's -- a restart, which takes
    a model's xbf when nothing changed. No other worker's memory is read: a worker under its own ceiling stays."""
    if not near_ceiling(resident, ceiling):
        return False
    said = (f"this worker held {resident:.0f} MB after the build, more than three quarters of its {ceiling:.0f} MB "
            "memory ceiling (CAD_WORKER_CEILING_MB), which the next build could pass: the next build starts a "
            "fresh one")
    for report in reports:
        report["retired"] = said
    return True


def resident_after_build(ceiling: float | None) -> float | None:
    """This worker's memory after a build, by the one measure its ceiling is judged by (``footprint_mb``, as the
    watch during a build reads it), measured again after a collection where it would be near its ``ceiling`` holding
    that much (``near_ceiling``): the cycles the build and the uncollected ones before it left are not what the worker
    holds. Otherwise nothing is collected here: that is paid once the worker is idle (the module docstring)."""
    resident = footprint_mb(os.getpid())
    if near_ceiling(resident, ceiling):
        gc.collect()
        resident = footprint_mb(os.getpid())
    return resident


def load_kernel() -> None:
    """The kernel loaded, as a standby loads it before it is ready: nanocct's native libraries and
    build123d imported, the engine's kernel layer with them (imported, never installed: a build
    installs it in its run's environment, ``build._build``), and one shape made. A fresh
    worker pays this in its first build; the operating system's first look at a fresh
    installation's native libraries (macOS checks each once) is paid here, while nobody waits."""
    import build123d
    import nanocct.TopoDS  # noqa: F401

    from cad._engine.kernel import history, memo, trace  # noqa: F401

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
    request with none leaves it as it is. Only what differs is set or unset, and a ``TZ`` changed is read again."""
    if not environment:
        return
    from cad._state.places import BYTECODE, RESTARTS

    # The worker's bytecode is the daemon's (``places.bytecode``), never a run's.
    wanted = {name: value for name, value in environment.items() if name not in (*RESTARTS, *BYTECODE)}
    wanted.update(own)
    zone = os.environ.get("TZ")
    for name in [name for name in os.environ if name not in wanted]:
        del os.environ[name]
    for name, value in wanted.items():
        if os.environ.get(name) != value:
            os.environ[name] = value
    if os.environ.get("TZ") != zone and hasattr(time, "tzset"):
        time.tzset()  # the run's time zone, which the C library reads again only when asked (POSIX)


def _neutral_folder() -> str:
    """Where an idle worker stands: the runtime folder on POSIX when it is this user's alone,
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
        raise export.ExportRefused(f"no document {source_spec['id']} is held in this process: a document id "
                                   "names a file, which the command that asks reads")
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
        log(f"read {path} in {time.perf_counter() - clock:.2f}s")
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
# How often an idle worker looks at its memory and its idleness.
TEND_SECONDS = 2.0
# How long an idle member whose leases all read old waits, by its own clock from the look that finds them so, for one
# to be renewed before it goes (``goes``): a lease's age is read by the wall clock and its holder renews it every third
# of ``record.LEASE_SECONDS`` by a clock of its own, so after the computer sleeps, the holder is paused or the wall
# clock steps forward, every lease reads old until its holder's next renewal.
LEASE_GRACE_SECONDS = 45.0
# How often a build's memory is read.
CEILING_SECONDS = 1.0
# What its ``stderr.log`` holds at most before it is rotated, once (``stderr.log.1``).
LOG_BYTES = 1 << 20
# Its exit past its memory ceiling, which no build answers.
OVER_MEMORY = 70
# The refusals no build follows in this worker (``api._in_worker``): a build whose key is another's (another
# environment's), which its caller builds in its own process, and any build or preview asked of a worker that is
# going, which its caller asks of the script's next worker.
OTHER_ENV = "other_env"
RETIRING = "retiring"
# How long a worker that goes gives the connections still open at its door to end, each told it goes
# (``Serving.farewell``): a run greeted as the door closed sends its build, reads that answer and hangs up within
# milliseconds; a caller that holds a connection and asks nothing costs the exit this long.
LINGER_SECONDS = 1.0


def idle_seconds(variable: str = IDLE_VARIABLE, default: float = IDLE_SECONDS) -> float:
    """How long this worker waits idle and unwatched before it exits: ``CAD_WORKER_IDLE_SECONDS`` (a number of zero
    or more), else ``IDLE_SECONDS``; another member of the record, by its own ``variable`` and ``default``."""
    try:
        value = float(os.environ.get(variable, "").strip() or "nan")
    except ValueError:
        value = float("nan")
    return value if value >= 0 else default


def _previewed(answer: dict[str, Any], payload: bytes,
               described: tuple[bytes, list[str]]) -> tuple[dict[str, Any], bytes]:
    """A preview's answer with what a page reads of it made first (``giving.previewed``): the meshes of the parts it
    made new written where the viewer's store answers a page, and its structure sent after the ``.xbf``
    (``pieces``: its size and how many meshes were written; ``timings``' ``pieces``: how long that took). Where that
    fails, the answer as it was: a page's reads make what it lacks."""
    from cad._engine import document, giving

    clock = time.perf_counter()
    try:
        structure, meshed = giving.previewed(described[0], described[1], document.fresh())
    except Exception:  # noqa: BLE001 - nothing kept: a page's reads make it
        return answer, payload
    timings = {**(answer.get("timings") or {}), "pieces": round(time.perf_counter() - clock, 4)}
    return {**answer, "timings": timings, "pieces": {"structure": len(structure), "meshed": meshed}}, payload + structure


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

    # Whether a build or a preview runs: each change said to its watchdog (``watching``).
    busy = watchdog.Watched()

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
        self.connections: set[Callable[..., None]] = set()  # how each connection open now is answered (its ``send``)
        self.waiting: dict[str, _Job] = {}  # per document, the preview that waits
        self.builds_waiting = 0
        self.busy = False
        self.retiring = threading.Event()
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
        self.before: int | None = None  # what it held as its build or preview under way began, in MiB
        self.loaded: int | None = None  # what it held once its kernel was in, before any model ran (``load``), in MiB
        # The files its build under way has written and writes now, and whether all are written (``wrote_to``).
        self.written: list[str] = []
        self.writing: str | None = None
        self.files_done = False
        # Its watchdog, which holds it to its ceiling from outside (``watchdog``), started as its door opens.
        self.watch = watchdog.Watch(self.folder, self.ceiling, "worker")
        self.door: Any = None
        self.said_cache: str | None = None
        self.state: dict[str, Any] = {"state": "starting", "lastUsed": time.time(), "rssMb": None, "busySince": None,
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
        until it moves, is never skipped. A child a model forked writes nothing (``forked_child``)."""
        if getattr(self, "clone", False):
            return
        with self.lock:
            self.state.update(fields)
            try:
                self.held.write("state.json", self.state)
            except OSError:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self.state))

    # --- a child a model forks ------------------------------------------------------------------------------

    # Whether this process is a child a model forked from the worker, not the worker (``forked_child``).
    clone = False

    def forked_child(self) -> None:
        """In a child a model forks (its ``multiprocessing`` pool started by fork, its ``os.fork()``), which starts
        as a copy of the worker: it is no worker. It holds no copy of the entry's lock, the door or a connection
        (``forked``); from here it writes no state and relays no line to the run (what it prints goes to the
        worker's log), and where it comes back to the worker's own code it ends (``only_the_worker``)."""
        self.clone = True
        self.listener = None

    def only_the_worker(self) -> None:
        """Past a model's code: a child the model forked that came back here -- its body returned or raised in the
        child, with no ``os._exit`` -- ends, as it would at the end of the script under ``python SCRIPT``. Nothing
        of the worker's is its to answer, hand on, or let go."""
        if self.clone:
            self.drain()
            os._exit(0)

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
            # Measured before a build waiting for the kernel can go on: what a worker holds before it builds anything.
            held = footprint_mb(os.getpid())
            self.loaded = None if held is None else round(held)
            self.watching(ready=True)  # its watchdog told first: the build that waits may enter a kernel call at once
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
        """A build past the memory ceiling stops the worker: its watchdog ends it from outside (``watchdog``); where
        none watches, this thread stops it (``watch_ceiling``): its state says so (``overMemory``, an ``over_memory``
        outcome), and it exits ``OVER_MEMORY``."""

        def stop(used: float, ceiling: float) -> None:
            # To its log alone (not a model's line, which the run would show): the run says it once, of the state.
            try:
                os.write(2, (f"cad: the build passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
                             "CAD_WORKER_CEILING_MB): the worker stops\n").encode())
            except OSError:
                pass
            said = self.watch.said
            self.set(overMemory=True, ceilingPassed={"used": round(used), "ceiling": round(ceiling),
                                                     "before": self.held_before(used), "writing": said.get("writing"),
                                                     "written": said.get("written") or []},
                     outcome={"failed": "over_memory", "at": time.time(), "error": "over_memory"})
            os._exit(OVER_MEMORY)

        watch_ceiling(lambda: self.watch.watched, stop, self.ceiling, self.watch)

    def held_before(self, used: float) -> int | None:
        """What this worker held before the model did anything, as a stop at ``used`` MiB says it
        (``watchdog.held_before``, of its kernel's load and what it held as its work began)."""
        return watchdog.held_before(used, self.kernel_ready.is_set(), self.before, self.loaded)

    def watching(self, ready: bool | None = None) -> None:
        """What its watchdog watches, said to it (``watchdog.Watch.tell``): a build's or a preview's memory while it
        runs (``busy``), but neither while its build writes its ``.xbf`` -- libcad's save of the document it holds,
        which a stop would leave half written or leave the run told of no document where it is on disk -- nor once its
        files are all written; with what it held before the model did anything (``held_before``'s: its kernel ``ready``,
        or about to be) and the files its build writes and has written, which a stop says."""
        if not self.busy:
            self.written, self.writing, self.files_done = [], None, False
        paused = self.files_done or (self.writing or "").lower().endswith(".xbf")
        self.watch.tell(watched=bool(self.busy) and not paused, before=self.before, loaded=self.loaded,
                        ready=self.kernel_ready.is_set() if ready is None else ready, writing=self.writing,
                        written=list(self.written))

    def wrote_to(self, frame: dict[str, Any] | None) -> None:
        """Where its build is, as its watchdog is told (``watching``): a file it was writing is written once its next
        frame comes; a ``write`` frame names the file it writes now; None, its build is over and its files written."""
        if self.writing is not None:
            self.written.append(self.writing)
            self.writing = None
        if frame is None:
            self.files_done = True
        elif frame.get("stage") == "write" and frame.get("detail"):
            self.writing = str(frame["detail"])
        self.watching()

    # --- the door ------------------------------------------------------------------------------------------

    def connection(self, reader: Any, writer: Any) -> None:
        """One connection: its requests read and answered in turn (``request``). One greeted as the worker goes (its
        hello read before the door closed) is told so at once, as every connection still open is when it leaves
        (``farewell``): whatever it asks, that is its answer."""
        sending = threading.Lock()

        def send(message: dict[str, Any], payload: bytes = b"") -> None:
            with sending:
                try:
                    frames.write(writer, message, payload)
                except (OSError, ValueError):
                    pass  # the caller went: its work goes on, and updates the state

        with self.lock:
            self.connections.add(send)
        try:
            if self.retiring.is_set():
                send(goodbye())
            while True:
                try:
                    found = frames.read(reader)
                except (OSError, EOFError, ValueError):
                    return
                if found is None:
                    return
                request, payload = found
                self.request(request, payload, send)
        finally:
            with self.lock:
                self.connections.discard(send)

    def request(self, request: dict[str, Any], payload: bytes, send: Callable[..., None]) -> None:
        from cad._engine.parameters import ParameterRefused
        from cad._engine.profiling import quiet
        from cad._engine.previewing import busy

        op = request.get("op")
        if op in ("build", "preview"):
            with quiet(), self.lock:
                refusal = None
                if self.retiring.is_set():
                    refusal = goodbye()
                elif op == "build" and request.get("key") != self.key:
                    refusal = {"failed": "this worker builds for another environment", "code": OTHER_ENV}
                elif op == "preview" and (self.builds_waiting or self.state["state"] == "building"):
                    refused = busy(f"{self.script} is building now")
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
                if refusal is None:
                    # In the line before the lock is let go: a worker that leaves takes this lock to say so
                    # (``leave``), and then finds in the line every request that was let in.
                    self.jobs.put(job)
            if refusal is not None:
                send(refusal)
                return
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
        self.giver.stop()
        self.going(handing={})
        self.jobs.put(None)

    def going(self, **said: Any) -> None:
        """It goes once its line is done -- asked to, near its ceiling after a build, interrupted in one, or leaving:
        no build or preview is taken from here, and the record says so (the entry's ``retiring`` mark, which a build
        still in the line does not write over, and its state, with ``said``) before the door closes. So a run that
        finds no door reads why: its start waits for the entry (``record.claim``) rather than for an answer nobody
        gives, and no run is greeted by a worker that takes no build."""
        from cad._engine import record

        self.retiring.set()
        try:
            (self.folder / record.RETIRING).touch()
        except OSError:
            pass
        with self.saying:
            self.set(state=RETIRING, **said)
        if self.door is not None:
            self.door.close()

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
        from cad._engine.build import BuildError, Unsettled, build
        from cad._engine.progress import Progress, building

        request, send = job.request, job.send
        began = time.perf_counter()
        fresh = self.built == 0
        held = footprint_mb(os.getpid())  # as the ceiling reads it
        self.before = None if held is None else round(held)
        self.busy = True
        self.set(state="building", progress=None, lastUsed=time.time(), busySince=time.time())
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
                self.wrote_to(frame)  # its watchdog told before the stage begins (an .xbf's save among them)
                send({"progress": frame})
                self.set(progress=frame)

            said = Progress(progressed, script=script, cwd=cwd)
            with building(said):
                said.load()
                self.kernel(lambda text: send({"log": text, "stream": "notice"}))
                reports = build(script, request.get("functions") or None, log=lambda text: send({"log": text}),
                                cwd=Path(cwd) if cwd else None, verify=bool(request.get("verify")),
                                profile=bool(request.get("profile")), run=request.get("run"), take=True,
                                argv=request.get("argv") or [str(script)], umask=request.get("umask"))
            self.wrote_to(None)  # its files written: no stop from here tells the run otherwise
            said.attach(reports)
            resident = resident_after_build(self.ceiling)
            if retirement(reports, resident, self.ceiling):
                self.going(busySince=None)  # near its ceiling: its door closed, it answers, then goes
            self.book.built(reports, request)
            self.built += 1
            answer = {"done": reports, "worker": {"pid": os.getpid(), "fresh": fresh}, "release": self.release}
            ok = all(report.get("ok") for report in reports)
            outcome = {"ok" if ok else "failed": True, "at": time.time(),
                       **({} if ok else {"error": last_words(next((row.get("error") for row in reports
                                                                   if not row.get("ok")), ""))})}
            self.set(rssMb=None if resident is None else round(resident), outcome=outcome)
        except Unsettled as error:  # what an earlier load ran may remain here: the run builds, then a fresh worker
            # It built nothing, and no run is greeted by it again (``going``): the run builds in its own process.
            answer = {"failed": str(error), "code": RETIRING, "unsettled": True}
            self.going(busySince=None)
        except BuildError as error:
            answer = {"failed": str(error), **frames.failed_type(error)}
        except SystemExit as error:
            # The model's own exit, as under ``python SCRIPT``: its status carried to the run, which exits with it
            # (``api._in_worker``), and the worker stays, as it stays after a model's exception.
            answer = {"failed": f"the model exited ({error.code})", "exit": exit_status(error.code)}
        except BaseException as error:  # noqa: BLE001 - the worker answers every request
            answer = {"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__))}
            if isinstance(error, KeyboardInterrupt):
                self.going(busySince=None)
        finally:
            self.busy = False
        self.only_the_worker()
        if "failed" in answer and answer.get("code") != RETIRING:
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
                     busySince=None, documents=self.book.documents(), parameters=self.book.parameters(), builds=self.built,
                     handing=promised)
        self.drain()
        send(answer)
        self.trim()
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
        held = footprint_mb(os.getpid())  # as the ceiling reads it
        self.before = None if held is None else round(held)
        self.busy = True
        self.set(state="previewing", lastUsed=time.time(), busySince=time.time())
        try:
            row, found, last = self.book.checked(ident, request.get("values"))
            if not found:
                send({"done": {"ok": True, "preview": None, "generation": row["generation"]}})
                return
            adopt(last.get("env"), self.own)
            cwd = last.get("cwd")
            os.chdir(cwd or self.home)
            asked = {each["name"]: value for each, value in found}
            described: list[tuple[bytes, list[str]]] = []
            answer, payload = engine_build.preview(Path(str(found[0][0]["file"])), str(row["name"]), asked,
                                                   cwd=Path(cwd) if cwd else None, digest=found[0][0].get("digest"),
                                                   argv=last.get("argv") or [str(found[0][0]["file"])],
                                                   umask=last.get("umask"), described=described)
            if answer.get("ok") and described:
                answer, payload = _previewed(answer, payload, described[0])
            send({"done": {**answer, "values": asked, "generation": row["generation"]}}, payload)
        except ParameterRefused as refused:
            send({"failed": str(refused), "code": refused.code, "hint": refused.hint,
                  **({"reason": refused.reason} if refused.reason else {})})
        except BaseException as error:  # noqa: BLE001 - the worker answers every request
            send({"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__))})
        finally:
            self.only_the_worker()
            self.busy = False
            from cad._engine import document

            document.fresh()  # a preview's parts are handed on to nobody
            self.set(state=RETIRING if self.retiring.is_set() else "idle", lastUsed=time.time(), busySince=None)
            self.trim()

    def trim(self) -> None:
        """Idle again: where the workers' count is over its cap (exceeded while every worker was busy), the least
        recently used idle ones nobody watches marked to retire until it is back at the cap -- this one too, where it
        is that one (``record.trim``)."""
        from cad._engine import record

        try:
            record.trim()
        except OSError:
            pass

    # --- idle ------------------------------------------------------------------------------------------------

    def tend(self) -> bool:
        """An idle worker's look around, every ``TEND_SECONDS``: its memory written; whether it goes now
        (``goes``)."""
        return goes(self)

    def leave(self) -> None:
        """Gone: no request taken, what is in the line answered, each connection still open told (``farewell``),
        nothing more handed on, its watchdog ended, and the entry let go (its folder removed)."""
        with self.lock:  # every build or preview let in before this is in the line by now (``request``), none after
            self.retiring.set()
        self.giver.stop()
        self.going(handing={})
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                break
            if job is not None:
                self.run(job)
        self.farewell()
        self.watch.end()
        from cad._engine import record

        record.let_go_of_output()  # or on Windows its folder would stay, counted as starting for a while
        with self.lock:  # no state write in flight while its folder goes (``Reading.leave``)
            self.held.let_go()

    def farewell(self) -> None:
        """Each connection still open as the worker leaves told it goes (``goodbye``), and given ``LINGER_SECONDS`` to
        end. Its door is closed, so none comes after; but a run greeted a moment before has a build on its way, and
        would read the end of its connection -- a worker lost under a build -- where the worker only went by its own
        rule. Told first, it reads the refusal a caller reaches the script's next worker after, whenever its request
        lands. The telling has a thread of its own: a caller that reads nothing holds the exit no longer than the
        others."""
        with self.lock:
            told = list(self.connections)
        if self.door is None or not (told or self.door.held()):
            return

        def tell() -> None:
            for send in told:
                send(goodbye())

        deadline = time.monotonic() + LINGER_SECONDS
        teller = threading.Thread(target=tell, name="cad-farewell", daemon=True)
        teller.start()
        teller.join(LINGER_SECONDS)
        while self.door.held() and time.monotonic() < deadline:
            time.sleep(0.005)


def goodbye() -> dict[str, Any]:
    """What a worker that goes answers a build or a preview, and tells each connection it leaves open: the refusal a
    caller reaches the script's next worker after (``RETIRING``: ``api._in_worker``)."""
    return {"failed": "the worker is retiring", "code": RETIRING}


def watch_ceiling(busy: Callable[[], bool], stop: Callable[[float, float], None], ceiling: float | None,
                  watch: watchdog.Watch | None = None) -> None:
    """A member of the record past its memory ``ceiling`` (``memory_ceiling_mb``, read as it starts) while ``busy``,
    read twice ``CEILING_SECONDS`` apart, stopped: ``stop(used, ceiling)``, which ends the process. Its work runs in
    native code nothing interrupts, and one that runs away takes the machine. From this thread only where its
    watchdog (``watch``) does not watch it -- none could start, or it went (``watchdog.Watch.absent``): a thread of the
    member runs between two of the kernel's calls alone, the watchdog during one too, and exactly one of them
    watches. Returns at once where there is no ceiling."""
    from cad._engine.profiling import quiet

    if ceiling is None:
        return
    if watch is not None:
        watch.absent.wait()
    over = 0
    held = quiet()
    while True:
        time.sleep(CEILING_SECONDS)
        with held:  # read only once a profiled build's profile is recorded (``profiling``)
            used = footprint_mb(os.getpid()) if busy() else None
        over = over + 1 if used is not None and used > ceiling else 0
        if over >= 2 and used is not None:
            stop(used, ceiling)


def goes(member: Any) -> bool:
    """An idle member's look around (a worker's ``Serving``, a document's reader), every ``TEND_SECONDS``: its memory
    written to its state; whether it goes now -- asked to (``member.retiring``, or marked by an admission), its record
    gone, idle ``member.idle`` seconds with no lease watching it, or holding more than three quarters of its own
    memory ceiling (``member.ceiling``, ``near_ceiling``), so the next build or read, a fresh process's, has room to
    grow, judged only while it neither reads nor takes a version. Where it has leases but every one reads old -- the
    computer slept, a holder was paused, the wall clock stepped forward -- it goes only once none is renewed within
    ``LEASE_GRACE_SECONDS`` of its own monotonic clock, counted from the look that first finds them so
    (``member.stale_since``); with no lease left, at once. Its folder no longer its own (``record.Held.ours``) is its
    record gone. No other member's memory is read. ``member`` has ``held``,
    ``folder``, ``key``, ``lock``, ``state``, ``set``, ``snapshot``, ``retiring``, ``idle``, ``busy`` and
    ``ceiling``, as ``Serving`` has."""
    from cad._engine import record

    resident = footprint_mb(os.getpid())  # the measure its ceiling is judged by during its work too
    with member.lock:
        old = member.state.get("rssMb")
    if resident is not None and (old is None or abs(resident - old) >= 1):
        member.set(rssMb=round(resident))
    if member.retiring.is_set() or (member.folder / record.RETIRING).exists():
        return True  # asked to, or marked by an admission that could not ask
    if not (member.folder / record.RECORD).exists():
        return True  # its record removed (its folder with it): nobody can reach it
    if not member.held.ours():
        return True  # its folder made again by the next of its key, or its lock removed: nobody can see it
    now = time.time()
    if now - float(member.snapshot().get("lastUsed") or now) >= member.idle and not member.held.entry.watched(now):
        if not member.held.entry.leases():
            return True  # nobody watches
        stale = getattr(member, "stale_since", None)
        if stale is None:
            member.stale_since = time.monotonic()
        elif time.monotonic() - stale >= LEASE_GRACE_SECONDS:
            return True  # none renewed: its holders are gone
    else:
        member.stale_since = None
    return not (member.busy or getattr(member, "taking", False)) and near_ceiling(resident, member.ceiling)


def exit_status(code: Any) -> int | str | None:
    """A ``SystemExit``'s code as it can be carried in an answer and raised again: None (exit 0) and an int as they
    are, anything else as its text, which Python prints and exits 1 for."""
    if code is None or (isinstance(code, int) and not isinstance(code, bool)):
        return code
    return str(code)


def last_words(text: Any) -> str:
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def serve(key: str, script: str) -> int:
    """``python -P -m cad._engine.worker --serve KEY SCRIPT``: the worker of the record's entry ``KEY``, for the
    script ``SCRIPT`` (``cad._engine.workers``). It takes its entry (``record.claim``: another holding it that is not
    on its way out, exits 0), opens its door before it loads the kernel, and serves until it goes: asked to, idle and
    unwatched, near its memory ceiling once idle, or past it while it builds. Each build and preview runs in one line, in the order
    asked; a ``state``, a ``parameters``, a ``where`` and a ``retire`` are answered at once, during a build too."""
    os.environ["CAD_IN_WORKER"] = "1"
    from cad._engine import document, door, forked, record

    document.note_fresh()  # the parts each build makes, handed on to its files' readers (``giving``)
    held = record.claim(key)
    if held is None:
        return 0  # another start took it: that one answers
    record.keep_output(held.entry.folder)
    serving = Serving(held, key, script)
    forked.in_child(serving.forked_child)  # a child a model forks is no worker
    try:
        os.chdir(serving.neutral)
    except OSError:
        pass
    serving.take_output()
    from cad._engine.ids import canonical
    from cad._engine.workers import own

    # Its script by the one spelling its key is made of (``workers.key``), whichever spelling its first run used;
    # its process by its id and when it started (``workers.own``): an id alone is no process's for long.
    held.write("record.json", {"format": "cad worker/1", **own(), "script": canonical(script),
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
    serving.set(watchdog=serving.watch.start(serving.neutral))  # held to its ceiling from outside before any build
    serving.cache()
    serving.loader = threading.Thread(target=serving.load, name="cad-kernel", daemon=True)
    serving.loader.start()
    threading.Thread(target=serving.watch_ceiling, name="cad-ceiling", daemon=True).start()
    run_line(serving)
    serving.leave()
    sys.stderr.flush()
    os._exit(0)


def run_line(serving: Any) -> None:
    """The worker's one line: each request in it run in turn (``Serving.run``), until the worker goes, asked to or
    idle (``Serving.tend``). The collector runs once the worker has been idle ``COLLECT_IDLE`` seconds after a build,
    ``COLLECT_IDLE_PREVIEW`` after a preview (the module docstring)."""
    from cad._engine.serve import _give_back

    gc.disable()
    owed: float | None = None  # how long the worker waits idle before it collects, once it owes a collection
    while True:
        try:
            job = serving.jobs.get(timeout=TEND_SECONDS if owed is None else owed)
        except queue.Empty:
            if owed is not None:
                gc.collect()  # idle: the cycles the last builds left
                _give_back()  # and the pages they freed (the module docstring)
                owed = None
                continue
            if serving.kernel_ready.is_set() and serving.tend():
                break
            continue
        if job is None:
            if serving.retiring.is_set():
                break
            continue
        serving.run(job)
        owed = COLLECT_IDLE_PREVIEW if job.request.get("op") == "preview" else COLLECT_IDLE


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--serve"] and len(argv) == 3:
        return serve(argv[1], argv[2])
    print("usage: python -P -m cad._engine.worker --serve KEY SCRIPT (a script's worker, started by cad itself)",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
