"""A script's worker, from the caller's side: reached through the record (``cad._engine.record``), started when
none is alive, and asked over its door (``cad._engine.door``) in frames (``cad._engine.frames``).

A worker is one process per script, per Python and per release: its key (``key``) is the digest of the script's
canonical path, the interpreter (``sys.executable`` resolved), its environment (``sys.prefix``), the variables that
change how that interpreter starts (``places.RESTARTS``) and the library's release. Another interpreter, another
environment or another release meets another worker; an unused one exits by itself (``worker.IDLE_SECONDS``).

``reach(script)`` sweeps the dead entries, dials the key's entry and, where nothing answers, starts one: an
admission first (``record.admit``: room under the count cap, the least recently used idle worker nobody watches
asked to retire), then the process, detached so that it outlives the script and the command that ran it
(``spawn``: ``places.detached`` and, inside a Windows app package, ``places.outside_package``), and its door
awaited, ``START_SECONDS`` at most. A worker that loses the race for its entry to another started at the same
moment exits at once, and the caller is answered by the one that won; one whose entry is still held by a worker on
its way out waits for it to go, then takes the entry (``record.claim``). ``reach`` answers None, and keeps why in
``last_reason``, where no worker can be had: ``CAD_WORKER=0``, no script file, a record folder the system refuses
or another user's, a start or a door that fails (a sandbox that refuses the bind among them). The caller then
builds in its own process (``api._built``).

``prestart(script, python)`` is ``cad run``'s: the same start, by the environment's own interpreter, not awaited,
so the worker loads the kernel while the program starts; none where that worker answers already.

The requests and their answers are the worker's (``worker.serve``): a request is one frame, and its answer is
frames, a ``log`` or a ``progress`` while it works, then one ``done`` or ``failed``. A connection that ends
before the answer is the worker gone (``WorkerLost``): over its memory ceiling, or exited, with the last lines it
printed.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from cad._engine import frames, record
from cad._state import places
from cad._engine.door import Connection, dial_at
from cad._engine.worker import OTHER_ENV, RETIRING

__all__ = ["END_SECONDS", "MARK", "OPT_OUT", "OTHER_ENV", "RETIRING", "START_SECONDS", "STOP_GRACE_SECONDS",
           "Worker", "WorkerLost", "answers", "awaited", "end", "end_left", "identity", "key", "last_reason",
           "left_of", "own", "prestart", "reach", "retire", "retire_all", "running", "runs", "spawn", "started",
           "stop_all"]

# ``CAD_WORKER=0`` builds every model in its caller's own process, with no worker.
OPT_OUT = "CAD_WORKER"
# How long a start waits for the worker it started to answer at its door: its door opens before it loads the
# kernel, so this is an interpreter's start and the library's import.
START_SECONDS = 10.0
# How long a dial waits for a greeting, once the hello is taken: a live worker greets on a thread of its own.
GREETING_SECONDS = 5.0
# How long ``cad stop`` gives a member it asked to retire to finish what it is doing and go (``stop_all``): a build
# answered within it is answered. Then one still there is ended (``end``), ``END_SECONDS`` given a terminated one
# before it is killed.
STOP_GRACE_SECONDS = 5.0
END_SECONDS = 2.0
# The module a worker runs as.
MODULE = "cad._engine.worker"
# How many of the last lines a lost worker printed its loss says.
TAIL_LINES = 5

# Why the last ``reach`` of this process found no worker; None when it found or started one.
last_reason: str | None = None


class WorkerLost(ConnectionError):
    """A worker gone before it answered: ``reason`` is ``over_memory`` (it passed its memory ceiling,
    ``CAD_WORKER_CEILING_MB``) or ``exited``; the words say which, with the last lines it printed."""

    def __init__(self, words: str, reason: str) -> None:
        super().__init__(words)
        self.reason = reason


def key(script: str | os.PathLike, python: str | None = None, prefix: str | None = None) -> str:
    """The key of ``script``'s worker in this Python, or in the interpreter ``python`` of the environment at
    ``prefix`` (the module's docstring): 16 hexadecimal characters."""
    from cad._engine.client import environment
    from cad._engine.ids import canonical
    from cad._engine.previous import version

    if python is None or prefix is None:
        python, prefix = sys.executable, sys.prefix
    environ = environment()  # a relative PYTHONPATH as this process resolves it
    restarts = [f"{name}={environ.get(name, '')}" for name in sorted(places.RESTARTS)]
    material = "\0".join([canonical(script), os.path.realpath(python), prefix, *restarts, version()])
    return hashlib.sha256(material.encode("utf-8", "surrogatepass")).hexdigest()[:16]


class Worker:
    """A live worker reached at its door: its ``key``, ``pid`` and ``release``, and the connection a request goes
    over (one at a time)."""

    def __init__(self, item: record.Entry, connection: Connection) -> None:
        self.entry = item
        self.key = item.key
        self.connection = connection
        self.release = connection.release
        found = item.record() or {}
        self.pid, self.mark = identity(found)
        connection.watch(self.gone)

    def gone(self) -> bool:
        """Whether the process its record names no longer runs (``runs``; where the record says no start, whether
        any process of that id does): what a request waiting for a frame looks at now and then (``door.Patient``),
        since the pipe it waits on ends only when every process holding its other end has let it go, and the worker
        is not always the only one (a child it forked). Never where its record names none."""
        if self.pid is None:
            return False
        found = runs(self.pid, self.mark)
        return not running(self.pid) if found is None else not found

    def request(self, message: dict[str, Any], on_log: Callable[[dict[str, Any]], None] = lambda _frame: None,
                payload: bytes = b"") -> tuple[dict[str, Any], bytes]:
        """``message`` asked (``payload`` after it), every frame before the answer given to ``on_log`` (a ``log``
        or a ``progress``), and the answer returned with the bytes after it. ``WorkerLost`` when the worker goes
        first: its connection ended, or, with the connection still open in another process, its own process gone
        (``gone``). Nothing is asked twice."""
        try:
            frames.write(self.connection.writer, message, payload)
            while True:
                found = frames.read(self.connection.reader)
                if found is None:
                    break
                answer, data = found
                if "done" in answer or "failed" in answer:
                    return answer, data
                on_log(answer)
        except (OSError, EOFError, ValueError):
            pass
        self.close()
        raise lost(self.entry)

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "Worker":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


def lost(item: record.Entry) -> WorkerLost:
    """Why the worker of ``item`` went before it answered: its state's ``overMemory``, else its exit, with the last
    lines of its ``stderr.log`` (or the crash log a sweep kept of it)."""
    state = item.state() or {}
    if state.get("overMemory"):
        return WorkerLost(over_memory(state.get("ceilingPassed")), "over_memory")
    tail = _tail(item)
    return WorkerLost("the worker exited during the build" + (":\n" + "\n".join(tail) if tail else ""), "exited")


def over_memory(passed: Any) -> str:
    """The words of a build stopped at its worker's memory ceiling, of what its state says of it (``ceilingPassed``:
    the memory it reached, the ceiling, and what the worker held before the model did anything: its kernel loaded,
    ``Serving.held_before``): where the ceiling is below that, the ceiling is the thing to raise; else the model or the
    ceiling."""
    passed = passed if isinstance(passed, dict) else {}
    used, ceiling, before = (passed.get(name) for name in ("used", "ceiling", "before"))
    said = "the worker passed its memory ceiling (CAD_WORKER_CEILING_MB) during the build and was stopped"
    if isinstance(used, (int, float)) and isinstance(ceiling, (int, float)):
        said = (f"the worker passed its memory ceiling during the build ({used:.0f} MB of {ceiling:.0f} MB, "
                "CAD_WORKER_CEILING_MB) and was stopped")
    if isinstance(before, (int, float)) and isinstance(ceiling, (int, float)) and before >= ceiling * 0.9:
        return (f"{said}: the ceiling is below what a worker holds before it builds anything (about {before:.0f} MB): "
                "raise CAD_WORKER_CEILING_MB")
    return f"{said}: the model needs less memory, or a higher ceiling"


def _tail(item: record.Entry) -> list[str]:
    for path in (item.folder / record.STDERR, item.folder.with_name(f"{item.key}.crash.log")):
        try:
            with open(path, "rb") as handle:
                handle.seek(0, os.SEEK_END)
                handle.seek(max(0, handle.tell() - 16384))
                lines = handle.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        return [line for line in lines if line.strip()][-TAIL_LINES:]
    return []


def _none(reason: str) -> None:
    global last_reason
    last_reason = reason
    return None


def _dial(item: record.Entry) -> Worker | None:
    try:
        connection = dial_at(item.folder, timeout=GREETING_SECONDS)
    except OSError:
        return None
    return None if connection is None else Worker(item, connection)


def answers(item: record.Entry, timeout: float = 1.0) -> bool:
    """Whether the member of ``item`` greets at its door within ``timeout`` seconds (``cad status``'s look at one
    whose state says it is idle: a stopped or hung one says so all the same)."""
    try:
        connection = dial_at(item.folder, timeout=timeout)
    except OSError:
        return False
    if connection is None:
        return False
    connection.close()
    return True


def _record_folder() -> str | None:
    """Why the record cannot hold a worker here, or None: its folder made and this user's alone."""
    refusal = record_refusal()
    if refusal is not None:
        return refusal
    try:
        folder = places.make_engine_dir()
    except OSError as error:
        return f"the record folder {places.engine_dir()} is refused: {error.strerror or error}"
    return places.folder_refusal(folder)


def record_refusal() -> str | None:
    """Why the record folder there now cannot be used, making nothing (``cad status``'s): a file or another thing
    where the folder would be, or a folder that is not this user's alone; None where it can be, or is not made yet."""
    folder = places.engine_dir()
    try:
        if not folder.is_dir():
            return None if not os.path.lexists(folder) else (
                f"the record folder {folder} cannot be used: it is not a folder; CAD_RUNTIME_DIR moves it")
    except OSError as error:
        return f"the record folder {folder} is refused: {error.strerror or error}"
    return places.folder_refusal(folder)


def reach(script: str | os.PathLike, *, start: bool = True) -> Worker | None:
    """``script``'s worker: the one alive, else one started (``start``) and awaited; None where none can be had,
    why kept in ``last_reason`` (the module's docstring)."""
    global last_reason
    last_reason = None
    if os.environ.get(OPT_OUT, "").strip() == "0":
        return _none(f"{OPT_OUT}=0")
    script = Path(script)
    if not script.is_file():
        return _none("no script file")
    refusal = _record_folder()
    if refusal is not None:
        return _none(refusal)
    item = record.entry(key(script))
    try:
        record.sweep()
    except OSError as error:
        return _none(f"the record folder is refused: {error.strerror or error}")
    found = _dial(item)
    if found is not None or not start:
        return found
    stuck = stuck_in_build(script, item)
    if stuck is not None:  # its door closed as it retires, its build not done: no start waits for it to go
        return _none(stuck)
    try:
        process = _start(script, item)
    except OSError as error:
        return _none(f"no worker could start: {error.strerror or error}")
    return awaited(item, process)


def _span(seconds: float) -> str:
    seconds = int(max(0.0, seconds))
    return f"{seconds} s" if seconds < 120 else f"{seconds // 60} min"


def busy_with(script: str | os.PathLike, item: record.Entry) -> str | None:
    """Where the worker of ``item`` is in a build or a preview now (its state's ``busySince``), the line a run of
    ``script`` that meets it says: which worker, since when, and how to end it; else None."""
    state = item.state() or {}
    since = state.get("busySince")
    if not isinstance(since, (int, float)) or isinstance(since, bool):
        return None
    pid = identity(item.record())[0]
    return (f"{Path(script).name}'s worker (pid {pid}) is still in a build it began {_span(time.time() - since)} ago"
            " and finishes it before it takes another; `cad stop` ends it")


def stuck_in_build(script: str | os.PathLike, item: record.Entry) -> str | None:
    """Where the worker of ``item`` lives, retiring (its door closed), and still in a build, why no worker can be
    had for ``script`` now (``busy_with``); else None."""
    if not record.lives(item) or not record._retiring(item):
        return None
    said = busy_with(script, item)
    return None if said is None else said.replace("finishes it before it takes another", "is retiring")


def awaited(item: record.Entry, process: Any, what: str = "worker") -> Worker | None:
    """The member of ``item`` that ``process`` is, once it answers at its door, ``START_SECONDS`` at most; None,
    why kept in ``last_reason``, where it exits first or does not answer (``what`` names it there)."""
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        found = _dial(item)
        if found is not None:
            return found
        # Its exit, which the thread that collects it records (``spawn``); ``poll`` alone where none does.
        code = process.returncode if isinstance(process, subprocess.Popen) else process.poll()
        if code:  # it failed at its start; 0 is one that lost its entry to another start, which answers
            tail = _tail(item)
            return _none(f"the {what} exited ({code}) as it started" + (f": {tail[-1]}" if tail else ""))
        time.sleep(0.02)
    return _none(f"the {what} did not answer within {START_SECONDS:g} s")


def _start(script: Path, item: record.Entry) -> Any:
    """``item``'s worker admitted and started for ``script``: the worker an admission asks to retire told so first
    (``retire``), never waited for."""
    admitted = record.admit(item.key)
    if admitted.retire is not None:
        retire(admitted.retire)
    return spawn(script, item)


def retire(item: record.Entry) -> bool:
    """The worker of ``item`` asked to retire: it answers, then exits once its queue is done. Whether it was
    asked: False where nothing answers there."""
    found = _dial(item)
    if found is None:
        return False
    with found:
        try:
            found.request({"op": "retire"})
        except WorkerLost:
            pass
    return True


def retire_all(kind: str = record.WORKERS) -> list[str]:
    """Every live member of ``kind`` in the record (its workers by default) asked to retire (``retire``): the keys of
    those that answered."""
    asked = []
    for item in record.entries(kind):
        if retire(item):
            asked.append(item.key)
    return asked


def stop_all(kind: str = record.WORKERS, grace: float | None = None) -> list[dict[str, Any]]:
    """Every live member of ``kind`` stopped (``cad stop``'s): each asked to retire (``retire``), given ``grace``
    seconds (``STOP_GRACE_SECONDS``) to finish what it is doing and go, and each still there then ended with its
    process group (``end``: the process its record names, by its id and its start, never by its id alone), its entry
    swept. A row per member: its ``key``, ``pid``, ``name`` (its script or file), the ``state`` it was in, whether
    it ``answered`` the request to retire, ``ended`` -- None where it went by itself, else how it was ended
    (``terminated``, ``killed``) --, whether it is ``left`` alive all the same and, where it is, ``why``:
    ``unknown`` (its record says no start to know its process by, an earlier release's, or the system says none:
    nothing was signalled), ``gone`` (the process its record names is gone and another holds its entry) or
    ``stays`` (signalled, and still there). A member is there, and left, by its own process (``runs``) and, where
    that is gone or not known, by its entry while the entry's record still names it: an entry a successor has taken
    since (a run started as this stopped), or one whose folder is emptied and cannot be removed, is not that
    member. What dead members left running is ended first (``record.sweep``)."""
    from concurrent.futures import ThreadPoolExecutor

    grace = STOP_GRACE_SECONDS if grace is None else grace
    if record._members(kind).is_dir():  # a record to read: none, nothing made
        try:
            record.sweep(kind=kind, seconds=END_SECONDS)  # the dead entries, and what their members left running
        except OSError:
            pass
    found = record.alive(kind=kind)
    with ThreadPoolExecutor(max_workers=max(1, min(16, len(found)))) as pool:  # one that does not answer waits alone
        answered = list(pool.map(lambda seen: retire(seen.entry), found))
    rows = []
    for seen, said in zip(found, answered):
        made = seen.entry.record() or {}
        pid, mark = identity(made)
        rows.append({"key": seen.entry.key, "pid": pid, "name": made.get("script") or made.get("path"),
                     "state": seen.state.get("state"), "answered": said, "ended": None, "entry": seen.entry,
                     "mark": mark})
    def there(row: dict[str, Any]) -> str | None:
        """Why the member of ``row`` is still there (the docstring's ``why``), or None where it is gone."""
        pid, mark, item = row["pid"], row["mark"], row["entry"]
        found = None if pid is None else runs(pid, mark)
        if found:
            return "stays"
        if identity(item.record()) != (pid, mark) or not record.lives(item):
            return None  # its entry gone, or another member's now
        return "unknown" if found is None else "gone"

    deadline = time.monotonic() + grace
    while any(there(row) for row in rows) and time.monotonic() < deadline:
        time.sleep(0.05)
    for row in rows:
        if row["pid"] is not None and there(row):
            row["ended"] = end(row["pid"], row["mark"])
    deadline = time.monotonic() + END_SECONDS  # its lock let go a moment after it ends
    while any(row["ended"] and there(row) for row in rows) and time.monotonic() < deadline:
        time.sleep(0.02)
    if rows:
        try:
            record.sweep(kind=kind, seconds=END_SECONDS)
        except OSError:
            pass
    for row in rows:
        why = there(row)
        del row["entry"], row["mark"]
        row["left"] = why is not None  # its process not known, or not ours to end
        if why:
            row["why"] = why
    return rows


def running(pid: int) -> bool:
    """Whether a process ``pid`` runs: neither gone nor a zombie waiting to be collected (Linux's ``/proc``, macOS's
    ``proc_pidinfo``). Which process it is, ``runs`` says."""
    if os.name == "nt":
        import _winapi

        try:
            handle = _winapi.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        except OSError:
            return False
        try:
            return _winapi.WaitForSingleObject(handle, 0) != 0  # WAIT_OBJECT_0: it ended
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as handle:
            return handle.read().rpartition(")")[2].split()[:1] != ["Z"]
    except OSError:
        pass  # no /proc (macOS)
    found = _bsd(pid) if sys.platform == "darwin" else None
    return True if found is None else found[0] != 5  # SZOMB; a system that says nothing: a signal answered


def _bsd(pid: int) -> tuple[int, int, int] | None:
    """macOS's own word on process ``pid`` (``proc_pidinfo``'s ``proc_bsdinfo``, a zombie's too): its status, its
    process group and when it started, in microseconds; None where the system gives none."""
    import ctypes

    class Info(ctypes.Structure):  # proc_bsdinfo
        _fields_ = [*((name, ctypes.c_uint32) for name in (
            "flags", "status", "xstatus", "pid", "ppid", "uid", "gid", "ruid", "rgid", "svuid", "svgid", "rfu_1")),
                    ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32),
                    *((name, ctypes.c_uint32) for name in ("nfiles", "pgid", "pjobc", "tdev", "tpgid")),
                    ("nice", ctypes.c_int32), ("start_tvsec", ctypes.c_uint64), ("start_tvusec", ctypes.c_uint64)]

    try:
        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        ask = system.proc_pidinfo
        ask.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        ask.restype = ctypes.c_int
        info = Info()
        if ask(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info)) != ctypes.sizeof(info):  # PROC_PIDTBSDINFO
            return None
        return info.status, info.pgid, info.start_tvsec * 1_000_000 + info.start_tvusec
    except (OSError, AttributeError, ValueError):
        return None


def started(pid: int) -> int | None:
    """When process ``pid`` started, as the system marks it: one number for the whole life of a process, and another
    for any later process the system gives the same id. An id alone is no process's identity -- the system hands a
    dead process's id to a new one --, so what is recorded of a process is its id and this (``identity``), and only
    a process that still has both is signalled, measured or waited for (``runs``). Linux: its start in clock ticks
    since the system started (``/proc/<pid>/stat``, field 22); macOS: its start time in microseconds
    (``proc_pidinfo``); Windows: its creation time in 100 ns (``GetProcessTimes``). None for no such process, and on
    a system that says none."""
    try:
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/stat", "rb") as handle:
                return int(handle.read().rpartition(b")")[2].split()[19])
        if sys.platform == "darwin":
            found = _bsd(pid)
            return None if found is None else found[2]
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # its own: the types set are no one else's
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            times = kernel.GetProcessTimes
            times.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
            times.restype = wintypes.BOOL
            handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                created, ended, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
                if not times(handle, ctypes.byref(created), ctypes.byref(ended), ctypes.byref(kernel_time),
                             ctypes.byref(user_time)):
                    return None
                return (created.dwHighDateTime << 32) | created.dwLowDateTime
            finally:
                kernel.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - a system that will not say: the process is known by nothing
        return None
    return None


# What a member's ``record.json`` says of its process beside its ``pid``: ``started``'s mark of it.
MARK = "processStarted"


def own() -> dict[str, Any]:
    """This process as a member's ``record.json`` names it: its ``pid`` and when it started (``MARK``, ``started``;
    None on a system that says none)."""
    return {"pid": os.getpid(), MARK: started(os.getpid())}


def identity(made: dict[str, Any] | None) -> tuple[int | None, int | None]:
    """The process a member's ``record.json`` (``made``) names: its id and when it started (``MARK``), each None
    where the record says none. A record written by an earlier release, or by a build before this one, says no
    start: its process is known by nothing, and is never signalled or measured (``runs`` says None of it). An id
    that is no process's own -- 0, which a signal reads as the caller's whole process group, a negative one, which
    it reads as a group or as every process, and 1, the system's first -- is none: a record is a file, and what a
    damaged one says is never signalled."""
    made = made or {}
    pid, mark = made.get("pid"), made.get(MARK)
    return (pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 1 else None,
            mark if isinstance(mark, int) and not isinstance(mark, bool) else None)


def runs(pid: int, mark: int | None) -> bool | None:
    """Whether the process ``pid`` that started at ``mark`` (``identity``) still runs: False where no process has
    that id, or the one that has it started at another time (the id was given to another process); None where that
    cannot be told -- no ``mark`` recorded, or a system that does not say when a process started."""
    if mark is None or pid <= 0:
        return None
    if not running(pid):
        return False
    found = started(pid)
    return None if found is None else found == mark


def end(pid: int, mark: int | None, seconds: float | None = None) -> str | None:
    """The member whose record names process ``pid``, started at ``mark`` (``identity``), ended, with every process
    of its group (it leads one: ``spawn`` starts it in a session of its own; its kernel process among them):
    terminated (and continued, so a stopped one takes it), and killed where it is still there ``seconds``
    (``END_SECONDS``) later. ``terminated`` or ``killed``; None where nothing was signalled: it was gone already
    with none of its group left, or nothing says the process ``pid`` now is the member (``runs``: no ``mark``, or
    another start) -- an id alone is never signalled, since the system gives a dead process's id to another. Where
    the member is gone and processes of its group are left (``left_of``), those are ended. On Windows, ended at once
    (``TerminateProcess``, which returns before the process is gone) and waited for, up to ``seconds``, until it is:
    ``killed``."""
    import signal

    seconds = END_SECONDS if seconds is None else seconds
    if pid <= 1 or pid == os.getpid():
        return None  # no member's process: 0 and the negatives are groups to a signal, and this one is the caller
    found = runs(pid, mark)
    if found is None:
        return None
    if not found:
        return end_left(pid, mark, seconds)
    if os.name == "nt":
        try:
            os.kill(pid, signal.SIGTERM)  # TerminateProcess
        except OSError:
            return None
        deadline = time.monotonic() + seconds
        while running(pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        return "killed"
    try:
        group = os.getpgid(pid) == pid
    except OSError:
        return None

    def send(number: int) -> None:
        try:
            (os.killpg if group else os.kill)(pid, number)
        except OSError:
            pass

    def there() -> bool:
        return runs(pid, mark) is True

    send(signal.SIGTERM)
    send(signal.SIGCONT)  # a stopped one takes it
    deadline = time.monotonic() + seconds
    while there() and time.monotonic() < deadline:
        time.sleep(0.02)
    how = "killed" if there() else "terminated"
    if there() or (group and left_of(pid, mark)):
        send(signal.SIGKILL)  # the leader where it stays, and any of its group left behind it
    deadline = time.monotonic() + seconds
    while there() and time.monotonic() < deadline:
        time.sleep(0.02)
    return how


def left_of(pid: int, mark: int | None) -> list[int]:
    """The processes left running of the process group a member led -- the member, process ``pid`` started at
    ``mark``, gone --: those of group ``pid`` that started no earlier than it did. A group's id is its leader's
    process id, which the system gives to no other process while one of the group lives; so the group is the
    member's unless the id is another process's now (then none is: ``pid`` runs, with another start), and one that
    started before the member did is none of its. None without a ``mark``, and on Windows, where no member leads a
    group that is ended."""
    if mark is None or pid <= 1 or os.name == "nt" or running(pid):
        return []
    found = []
    for member in _group(pid):
        began = started(member)
        if began is not None and began >= mark and running(member):
            found.append(member)
    return found


def _group(group: int) -> list[int]:
    """The ids of the processes in process group ``group``: Linux's ``/proc``, else ``ps``."""
    found: list[int] = []
    if sys.platform.startswith("linux"):
        try:
            listed = [int(name) for name in os.listdir("/proc") if name.isdigit()]
        except OSError:
            return []
        for member in listed:
            try:
                with open(f"/proc/{member}/stat", "rb") as handle:
                    if int(handle.read().rpartition(b")")[2].split()[2]) == group:
                        found.append(member)
            except (OSError, ValueError, IndexError):
                continue
        return found
    try:
        said = subprocess.run(["ps", "-A", "-o", "pid=,pgid="], capture_output=True, text=True, timeout=10,
                              check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    for line in said.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0].isdigit() and fields[1] == str(group):
            found.append(int(fields[0]))
    return found


def end_left(pid: int, mark: int | None, seconds: float | None = None) -> str | None:
    """What a dead member left running of its process group (``left_of``) ended: each terminated (and continued),
    and, with ``seconds`` to wait (``END_SECONDS``; 0: none, terminated alone), killed where it is still there then.
    ``terminated`` or ``killed``; None where nothing was left."""
    import signal

    seconds = END_SECONDS if seconds is None else seconds
    left = left_of(pid, mark)
    if not left:
        return None

    def send(number: int) -> None:
        for member in left_of(pid, mark):  # looked at again: only what is still the group's
            try:
                os.kill(member, number)
            except OSError:
                pass

    send(signal.SIGTERM)
    send(signal.SIGCONT)
    if seconds <= 0:
        return "terminated"
    deadline = time.monotonic() + seconds
    while left_of(pid, mark) and time.monotonic() < deadline:
        time.sleep(0.02)
    if not left_of(pid, mark):
        return "terminated"
    send(signal.SIGKILL)
    deadline = time.monotonic() + seconds
    while left_of(pid, mark) and time.monotonic() < deadline:
        time.sleep(0.02)
    return "killed"


def child_environment() -> dict[str, str]:
    """The environment a process this library starts in its own Python runs in: this process's
    (``client.environment``, a relative ``PYTHONPATH`` made absolute), the library's folder first on its
    ``PYTHONPATH`` where this environment would not find it -- a source tree --, and its bytecode kept as the
    library keeps it (``places.bytecode``)."""
    from cad._engine.client import environment

    env = environment()
    root, path = places.engine_root(), env.get("PYTHONPATH", "")
    inside = os.path.normcase(os.path.realpath(sys.prefix)).rstrip(os.sep) + os.sep
    if not os.path.normcase(os.path.realpath(root)).startswith(inside) and root not in path.split(os.pathsep):
        env["PYTHONPATH"] = os.pathsep.join(item for item in (root, path) if item)
    places.bytecode(env)
    return env


def own_cache() -> Path | None:
    """The record's own cache folder (``<record>/cache``, this user's alone) where the cache folder
    (``places.cache_dir``) refuses a write -- a sandbox that lets a process write the temporary folder alone,
    macOS's for one, where the cache folder is under Library --, made; None where the cache folder takes one."""
    import tempfile

    try:
        folder = places.cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".probe-"):
            pass
        return None
    except OSError:
        pass
    fallback = places.engine_dir() / "cache"
    try:
        fallback.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError:
        return None
    return fallback


def spawn(script: str | os.PathLike, item: record.Entry, *, module: str = MODULE, python: str | None = None,
          env: dict[str, str] | None = None) -> Any:
    """``script``'s worker started for the admitted entry ``item`` (its folder made), detached: by this process's
    own Python, standing in the entry's folder, its standard input the null device and its output that folder's
    ``stderr.log`` until it takes them over itself, in a session (on Windows a process group) of its own, out of
    the starter's job where it allows it. ``module`` (``--serve KEY SCRIPT``), ``python`` and ``env`` start another
    member the same way: a document's reader (``readers``), by the installation's Python, in its environment."""
    env = child_environment() if env is None else env
    fallback = own_cache() if env.get("PYTHONDONTWRITEBYTECODE") else None
    if fallback is not None:
        # The cache folder refused (a sandbox's): the worker's bytecode in the record's, as its other cache is.
        folder = fallback / places.PYCACHE / places.bytecode_tag()
        try:
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            env["PYTHONPYCACHEPREFIX"] = str(folder)
            env.pop("PYTHONDONTWRITEBYTECODE", None)
        except OSError:
            pass
    log = open(item.folder / record.STDERR, "ab")  # noqa: SIM115 - handed to the child, closed here after
    try:
        process = places.outside_package(
            [python or sys.executable, "-P", "-m", module, "--serve", item.key, str(script)], stdin=subprocess.DEVNULL,
            stdout=log, stderr=log, env=env, cwd=str(item.folder), **places.detached(breakaway=True))
    finally:
        log.close()
    if isinstance(process, subprocess.Popen):
        # Its exit collected whenever it comes, while this process lives: a caller that lives long (a viewer, a
        # test) keeps no exited worker as a zombie.
        threading.Thread(target=process.wait, name="cad-worker-exit", daemon=True).start()
    return process


def prestart(script: str | os.PathLike, python: str, env: dict[str, str] | None = None,
             prefix: str | None = None) -> None:
    """``script``'s worker started by the interpreter ``python`` (an environment's, ``cad run``'s), in ``env``
    (this process's by default) as the engine is handed it (``client.environment``: a relative ``PYTHONPATH`` entry
    or folder of cad's made absolute here): a short process of that Python's that starts it as ``reach`` would, and none
    of it waited for. Nothing is said where it cannot start: the program's own first build then starts one. It
    stands in its Python's own folder, never in the caller's, as the worker stands in its entry's: a process left
    standing in a person's folder holds it on Windows, where the folder cannot then be removed or renamed. With the
    folder of ``python``'s environment (``prefix``), none is started where that worker answers already."""
    if prefix is not None:
        found = _dial(record.entry(key(script, python, prefix)))
        if found is not None:
            found.close()
            return
    try:
        from cad._engine.client import environment

        subprocess.Popen([python, "-P", "-m", __name__, "--start", os.path.abspath(script)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=environment(env), cwd=os.path.dirname(os.path.abspath(python)) or None, **places.detached())
    except OSError:
        pass


def main(argv: list[str]) -> int:
    """``python -P -m cad._engine.workers --start SCRIPT``: ``prestart``'s process."""
    if len(argv) != 2 or argv[0] != "--start":
        print("usage: python -P -m cad._engine.workers --start SCRIPT", file=sys.stderr)
        return 2
    script = Path(argv[1])
    if os.environ.get(OPT_OUT, "").strip() == "0" or not script.is_file() or _record_folder() is not None:
        return 0
    item = record.entry(key(script))
    try:
        record.sweep()
        found = _dial(item)
        if found is not None:
            found.close()
            return 0
        _start(script, item)
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
