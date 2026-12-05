"""A script's worker, from the caller's side: reached through the record (``cad._engine.record``), started when
none is alive, and asked over its door (``cad._engine.door``) in frames (``cad._engine.frames``).

A worker is one process per script, per Python and per release: its key (``key``) is the digest of the script's
canonical path, the interpreter (``sys.executable`` resolved), its environment (``sys.prefix``), the variables that
change how that interpreter starts (``places.RESTARTS``) and the library's release. Another interpreter, another
environment or another release meets another worker; an unused one exits by itself (``worker.IDLE_SECONDS``).

``reach(script)`` sweeps the dead entries, dials the key's entry and, where nothing answers and nothing lives
there that it waits for or gives up (the next paragraph), starts one: an
admission first (``record.admit``: room under the count cap, the least recently used idle worker nobody watches
asked to retire), then the process, detached so that it outlives the script and the command that ran it
(``spawn``: ``places.detached`` and, inside a Windows app package, ``places.outside_package``), and its door
awaited, ``START_SECONDS`` at most. A worker that loses the race for its entry to another started at the same
moment exits at once, and the caller is answered by the one that won; one whose entry is still held by a worker on
its way out waits for it to go, then takes the entry (``record.claim``). ``reach`` answers None, and keeps why in
``last_reason``, where no worker can be had: ``CAD_WORKER=0``, no script file, a record folder the system refuses
or another user's, a start or a door that fails (a sandbox that refuses the bind among them). The caller then
builds in its own process (``api._built``).

**A worker that lives and does not greet** is never taken for gone. The kernel's calls hold the interpreter for as
long as each lasts, and the thread that greets runs only between two of them, so a worker whose state says it is at
work (``_working``: a build or a preview under way, or its kernel loading) is waited for: the run says so once
(``reach``'s ``say``: which worker, since when, and that `cad stop` ends it; at once where it builds, and where its
kernel loads once it has not answered for ``GREETING_SECONDS``), a hello of its waits at the door, ``TURN_SECONDS``
at a time, and it is greeted when the worker comes up, its build next in the line; one that is retiring, its door
closed, is waited for until it has gone, and a fresh one started then. No second worker is started beside it and
nothing is built in the caller's process meanwhile: two builds of one script never run at once, so an older one
never writes its files over a newer one's. The wait has no limit of its own, as a build has none: `cad stop` ends
the worker. One that is idle by its state before and after a hello its door took, and does not greet it within
``GREETING_SECONDS``, is stuck (stopped, or hung): given up once (``readers.given_up``: ended with its group, its
entry swept), said in one line, and a fresh one started, so no later run waits on it. A worker this run started
that does not answer within ``START_SECONDS`` is looked at once more, never dialled again: at work, waited for so;
else the run builds in its own process.

``prestart(script, python)`` is ``cad run``'s: the same start, by the environment's own interpreter, not awaited,
so the worker loads the kernel while the program starts; none where that worker lives already (its entry's lock,
never a dial: the program's own ``reach`` is the one that waits for a worker that does not greet).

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
from cad._engine.worker import OTHER_ENV, RETIRING, goodbye

__all__ = ["END_SECONDS", "OPT_OUT", "OTHER_ENV", "RETIRING", "START_SECONDS", "STOP_GRACE_SECONDS", "Worker",
           "WorkerLost", "answers", "awaited", "end", "key", "last_reason", "prestart", "reach", "retire", "retire_all", "running",
           "spawn", "stop_all"]

# ``CAD_WORKER=0`` builds every model in its caller's own process, with no worker.
OPT_OUT = "CAD_WORKER"
# How long a start waits for the worker it started to answer at its door: its door opens before it loads the
# kernel, so this is an interpreter's start and the library's import.
START_SECONDS = 10.0
# How long a dial waits for a greeting, once the hello is taken: a live worker greets on a thread of its own, which
# runs whenever no call of the kernel holds the interpreter.
GREETING_SECONDS = 5.0
# How often a start that waits for another start's worker asks whether that one still lives (``awaited``), and a run
# that waits for a worker at work with no door to dial looks at the record again (``reach``).
LOOK_SECONDS = 0.25
# How long one hello waits at the door of a worker that is at work before the run looks at the record again
# (``reach``); the wait as a whole has no limit. On Windows a wait for a greeting is a socket's, which Ctrl-C does not
# cut short: there it is a greeting's own.
TURN_SECONDS = GREETING_SECONDS if os.name == "nt" else 30.0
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
        self.pid = found.get("pid") if isinstance(found.get("pid"), int) else None

    def request(self, message: dict[str, Any], on_log: Callable[[dict[str, Any]], None] = lambda _frame: None,
                payload: bytes = b"") -> tuple[dict[str, Any], bytes]:
        """``message`` asked (``payload`` after it), every frame before the answer given to ``on_log`` (a ``log``
        or a ``progress``), and the answer returned with the bytes after it. ``WorkerLost`` when the worker goes
        first -- but one that went by its own rule before it said anything of the request (``retired``: it retired as
        the request crossed) took none of it, and that is answered as it answers a request it will not take, the
        ``retiring`` refusal. Nothing is asked twice."""
        heard = False
        try:
            frames.write(self.connection.writer, message, payload)
        except (OSError, ValueError):
            pass  # it went as this was written: what it said before it went is read all the same
        try:
            while True:
                found = frames.read(self.connection.reader)
                if found is None:
                    break
                answer, data = found
                if "done" in answer or "failed" in answer:
                    return answer, data
                heard = True
                on_log(answer)
        except (OSError, EOFError, ValueError):
            pass
        self.close()
        if not heard and retired(self.entry, self.pid):
            reader = self.entry.folder.parent.name == record.READERS  # a reader's refusal, in its words
            return {**goodbye(), **({"failed": "the reader is retiring"} if reader else {})}, b""
        raise lost(self.entry)

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "Worker":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


def retired(item: record.Entry, pid: int | None) -> bool:
    """Whether the member that was process ``pid`` of ``item``, its connection ended, went as one that retires goes,
    not as one that dies: its entry let go (its folder gone, or another process's by now), or marked retiring
    (``record._retiring``: asked to go, or going by its own rule, whatever ended it then). A member that dies at its
    work leaves its folder, its record and no such mark; one stopped past its memory ceiling says so
    (``ceiling_passed``, ``lost``), and is never this."""
    made = item.record()
    if made is None or made.get("pid") != pid:
        return True
    return ceiling_passed(item) is None and record._retiring(item)


def ceiling_passed(item: record.Entry) -> dict[str, Any] | None:
    """What was said of the member of ``item`` stopped past its memory ceiling: its watchdog's word, written before it
    ended it (``record.CEILING``), else its own state's, where it stopped itself (``overMemory``, ``ceilingPassed``);
    None where it was not."""
    found = record.read_json(item.folder / record.CEILING)
    if found is not None:
        return found
    state = item.state() or {}
    if not state.get("overMemory"):
        return None
    said = state.get("ceilingPassed")
    return said if isinstance(said, dict) else {}


def lost(item: record.Entry) -> WorkerLost:
    """Why the worker of ``item`` went before it answered: past its memory ceiling (``ceiling_passed``), else its
    exit, with the last lines of its ``stderr.log`` (or the crash log a sweep kept of it)."""
    over = ceiling_passed(item)
    if over is not None:
        return WorkerLost(over_memory(over), "over_memory")
    tail = _tail(item)
    return WorkerLost("the worker exited during the build" + (":\n" + "\n".join(tail) if tail else ""), "exited")


def over_memory(passed: Any) -> str:
    """The words of work stopped at its member's memory ceiling, of what was said of it (``passed``: the memory it
    reached, the ceiling, what the worker held before the model did anything -- its kernel loaded,
    ``watchdog.held_before`` --, the file its build was writing and those it had written): where the ceiling is below
    what it held before, the ceiling is the thing to raise; else the model or the ceiling. A build stopped while it
    wrote its files says which it had written, so its run says no less than the disk holds. A reader's are its
    read's."""
    passed = passed if isinstance(passed, dict) else {}
    used, ceiling, before = (passed.get(name) for name in ("used", "ceiling", "before"))
    reader = passed.get("member") == "reader"
    member, during = ("the reader", "during its read") if reader else ("the worker", "during the build")
    writing = passed.get("writing")
    if isinstance(writing, str) and writing:
        during = f"while writing {writing}"
    said = f"{member} passed its memory ceiling (CAD_WORKER_CEILING_MB) {during} and was stopped"
    if isinstance(used, (int, float)) and isinstance(ceiling, (int, float)):
        said = (f"{member} passed its memory ceiling {during} ({used:.0f} MB of {ceiling:.0f} MB, "
                "CAD_WORKER_CEILING_MB) and was stopped")
    written = passed.get("written")
    written = [str(name) for name in written if name] if isinstance(written, list) else []
    if written:
        said += " after writing " + (f"{', '.join(written[:-1])} and {written[-1]}" if written[1:] else written[0])
    if reader:
        return f"{said}: reading its file needs a higher ceiling"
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


def _dial(item: record.Entry, timeout: float | None = None) -> Worker | None:
    try:
        connection = dial_at(item.folder, timeout=GREETING_SECONDS if timeout is None else timeout)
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


def reach(script: str | os.PathLike, *, start: bool = True,
          say: Callable[[str], None] | None = None) -> Worker | None:
    """``script``'s worker: the one alive, else one started (``start``) and awaited; None where none can be had,
    why kept in ``last_reason`` (the module's docstring). One that lives and does not greet is waited for while it
    is at work, and given up where it is idle (the module's docstring): ``say`` takes the one line said of either."""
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
    if not start:
        return _dial(item)
    began = time.monotonic()  # the seconds a line says this run waited are counted from here
    told = started = False
    why: str | None = None  # why the worker this run started did not answer

    def tell(working: str) -> None:
        """The one line of a worker at work this run waits for: at once where it builds, and where its kernel loads
        once it has not answered for ``GREETING_SECONDS``."""
        nonlocal told
        waited = time.monotonic() - began
        if say is None or told or (working != "building" and waited < GREETING_SECONDS):
            return
        said = _waited_for(script, item, working, waited)
        if said is not None:
            told = True
            say(said)

    try:
        alive, working, leaving = _look(item)
    except OSError as error:
        return _none(f"the record folder is refused: {error.strerror or error}")
    if working is not None:
        tell(working)
    dial = True
    while True:
        unanswered = False  # whether a hello of this run was taken at its door and nothing greeted it
        timeout = TURN_SECONDS if working is not None and (told or working == "building") else GREETING_SECONDS
        if dial:
            dialled = time.monotonic()
            found = _dial(item, timeout)
            if found is not None:
                last_reason = None
                return found
            unanswered = time.monotonic() - dialled >= 0.9 * timeout
        dial = True
        idle = alive and working is None and not leaving  # what it was as the hello waited
        try:
            alive, working, leaving = _look(item)
        except OSError as error:
            return _none(f"the record folder is refused: {error.strerror or error}")
        if working is not None:  # at work: its turn waited for, nothing started beside it and nothing built here
            tell(working)
            if not unanswered:
                time.sleep(LOOK_SECONDS)  # no door to dial (it goes, or is not open yet), or one that answers nobody
            continue
        if alive and not leaving and unanswered:
            if not idle:
                continue  # it came off its work as the hello waited: dialled again, idle
            # Idle as its door took the hello and after it, and no greeting: stuck (stopped, or hung).
            from cad._engine import readers

            pid = (item.record() or {}).get("pid")
            if readers.given_up(item, record.WORKERS):
                if say is not None:
                    say(f"{script.name}'s worker (pid {pid}) was idle and did not answer within {timeout:g} s: it was "
                        "ended, and a fresh one builds")
                continue
            try:
                stays = record.lives(item) and not record._retiring(item)
            except OSError:
                stays = False
            if stays:
                return _none(f"{script.name}'s worker (pid {pid}) is idle and does not answer, and could not be "
                             "ended; `cad stop` ends it")
            continue  # it went meanwhile
        if started:  # the one this run started did not answer, and none is at work there
            return _none(why or "no worker answered")
        started = True
        try:
            process = _start(script, item)
        except OSError as error:
            return _none(f"no worker could start: {error.strerror or error}")
        found = awaited(item, process)
        if found is not None:
            return found
        why = last_reason
        dial = False  # looked at once more, with no second wait at its door: one at work there is waited for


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
    pid = (item.record() or {}).get("pid")
    return (f"{Path(script).name}'s worker (pid {pid}) is still in a build it began {_span(time.time() - since)} ago"
            " and finishes it before it takes another; `cad stop` ends it")


def _working(item: record.Entry) -> str | None:
    """What the member of ``item`` is at, where its state says it is at work: ``building`` (a build or a preview
    under way, its ``busySince``) or ``starting`` (its kernel loading); else None. At work, each call of the kernel
    holds the interpreter for as long as it lasts, and nothing greets at its door meanwhile."""
    state = item.state() or {}
    since = state.get("busySince")
    if isinstance(since, (int, float)) and not isinstance(since, bool):
        return "building"
    return "starting" if state.get("state") == "starting" else None


def _look(item: record.Entry) -> tuple[bool, str | None, bool]:
    """What the record says of the member of ``item``: whether it lives (``record.lives``), what it is at where its
    state says it is at work (``_working``), and whether it goes (``record._retiring``)."""
    if not record.lives(item):
        return False, None, False
    return True, _working(item), record._retiring(item)


def _waited_for(script: str | os.PathLike, item: record.Entry, working: str, waited: float) -> str | None:
    """The one line a run of ``script`` says as it waits for its worker at work (``_working``), which has not greeted
    it for ``waited`` seconds: in a build (``busy_with``; retiring, that a fresh one builds once it has gone), or
    starting."""
    if working == "building":
        said = busy_with(script, item)
        if said is not None and record._retiring(item):
            said = said.replace("finishes it before it takes another",
                                "is retiring: a fresh one builds once it has gone")
        return said
    pid = (item.record() or {}).get("pid")
    return (f"{Path(script).name}'s worker (pid {pid}) is starting and has not answered for {_span(waited)}: it is "
            "waited for; `cad stop` ends it")


def awaited(item: record.Entry, process: Any, what: str = "worker") -> Worker | None:
    """The member of ``item`` that ``process`` is, once it answers at its door, ``START_SECONDS`` at most (a dial
    under way as they end is cut there); None, why kept in ``last_reason``, where it exits first or does not answer
    (``what`` names it there). A start that exits 0 lost its entry to another start, which answers in its place: that
    one is awaited only while it lives (``record.lives``, asked every ``LOOK_SECONDS``), never for the seconds
    left once nobody starts there any more."""
    deadline = time.monotonic() + START_SECONDS
    looked = 0.0
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        found = _dial(item, min(GREETING_SECONDS, left))
        if found is not None:
            return found
        # Its exit, which the thread that collects it records (``spawn``); ``poll`` alone where none does.
        code = process.returncode if isinstance(process, subprocess.Popen) else process.poll()
        if code:  # it failed at its start; 0 is one that lost its entry to another start, which answers
            tail = _tail(item)
            return _none(f"the {what} exited ({code}) as it started" + (f": {tail[-1]}" if tail else ""))
        if code == 0 and time.monotonic() - looked >= LOOK_SECONDS:
            looked = time.monotonic()
            try:
                gone = not record.lives(item)
            except OSError:
                gone = True
            if gone:  # the start that took the entry went before it answered: nobody starts there now
                tail = _tail(item)
                return _none(f"the {what} another start began went before it answered"
                             + (f": {tail[-1]}" if tail else ""))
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
    process group (``end``), its entry swept. A row per member: its ``key``, ``pid``, ``name`` (its script or file),
    the ``state`` it was in, whether it ``answered`` the request to retire, ``ended`` -- None where it went by
    itself, else how it was ended (``terminated``, ``killed``) -- and whether it is ``left`` alive all the same."""
    from concurrent.futures import ThreadPoolExecutor

    grace = STOP_GRACE_SECONDS if grace is None else grace
    found = record.alive(kind=kind)
    with ThreadPoolExecutor(max_workers=max(1, min(16, len(found)))) as pool:  # one that does not answer waits alone
        answered = list(pool.map(lambda seen: retire(seen.entry), found))
    rows = []
    for seen, said in zip(found, answered):
        made = seen.entry.record() or {}
        pid = made.get("pid")
        rows.append({"key": seen.entry.key, "pid": pid if isinstance(pid, int) and not isinstance(pid, bool) else None,
                     "name": made.get("script") or made.get("path"), "state": seen.state.get("state"),
                     "answered": said, "ended": None, "entry": seen.entry})
    deadline = time.monotonic() + grace
    while any(record.lives(row["entry"]) for row in rows) and time.monotonic() < deadline:
        time.sleep(0.05)
    for row in rows:
        if row["pid"] is not None and record.lives(row["entry"]):
            row["ended"] = end(row["pid"])
    deadline = time.monotonic() + END_SECONDS  # its lock let go a moment after it ends
    while any(row["ended"] and record.lives(row["entry"]) for row in rows) and time.monotonic() < deadline:
        time.sleep(0.02)
    if rows:
        try:
            record.sweep(kind=kind)
        except OSError:
            pass
    for row in rows:
        row["left"] = record.lives(row.pop("entry"))  # its process not known, or not ours to end
    return rows


def running(pid: int) -> bool:
    """Whether process ``pid`` runs: neither gone nor a zombie waiting to be collected (Linux's ``/proc``)."""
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
        return True  # no /proc (macOS): a signal answered


def end(pid: int, seconds: float | None = None) -> str | None:
    """Member ``pid`` ended, with every process of its group (it leads one: ``spawn`` starts it in a session of its
    own; its kernel process among them): terminated (and continued, so a stopped one takes it), and killed where it
    is still there ``seconds`` (``END_SECONDS``) later. ``terminated`` or ``killed``; None where it was gone
    already. On Windows, ended at once (``TerminateProcess``, which returns before the process is gone) and waited
    for, up to ``seconds``, until it is: ``killed``."""
    import signal

    seconds = END_SECONDS if seconds is None else seconds
    if not running(pid):
        return None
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

    send(signal.SIGTERM)
    send(signal.SIGCONT)  # a stopped one takes it
    deadline = time.monotonic() + seconds
    while running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    how = "killed" if running(pid) else "terminated"
    send(signal.SIGKILL)  # the leader where it stays, and any of its group left behind it
    deadline = time.monotonic() + seconds
    while running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    return how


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
    (this process's by default): a short process of that Python's that starts it as ``reach`` would, and none
    of it waited for. Nothing is said where it cannot start: the program's own first build then starts one. It
    stands in its Python's own folder, never in the caller's, as the worker stands in its entry's: a process left
    standing in a person's folder holds it on Windows, where the folder cannot then be removed or renamed. With the
    folder of ``python``'s environment (``prefix``), none is started where that worker lives already and is not on
    its way out (``_held``): asked of its entry's lock, never of its door, so a worker that does not greet -- at
    work in a call of the kernel, or stuck -- costs ``cad run`` no wait here."""
    if prefix is not None and _held(record.entry(key(script, python, prefix))):
        return
    try:
        subprocess.Popen([python, "-P", "-m", __name__, "--start", os.path.abspath(script)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=env, cwd=os.path.dirname(os.path.abspath(python)) or None, **places.detached())
    except OSError:
        pass


def _held(item: record.Entry) -> bool:
    """Whether a worker lives in ``item``, or starts there, and is not on its way out: nothing for ``prestart`` to
    start. False where the record cannot say."""
    try:
        return item.folder.is_dir() and record.lives(item) and not record._retiring(item)
    except OSError:
        return False


def main(argv: list[str]) -> int:
    """``python -P -m cad._engine.workers --start SCRIPT``: ``prestart``'s process. It starts none for a script this
    Python cannot compile: its program stops at Python's ``SyntaxError`` before it asks any build, and a worker started
    for it would hold a place under the cap until its idle time is up."""
    if len(argv) != 2 or argv[0] != "--start":
        print("usage: python -P -m cad._engine.workers --start SCRIPT", file=sys.stderr)
        return 2
    script = Path(argv[1])
    if os.environ.get(OPT_OUT, "").strip() == "0" or not script.is_file() or _record_folder() is not None:
        return 0
    try:
        compile(script.read_bytes(), str(script), "exec", dont_inherit=True)
    except (SyntaxError, ValueError, OSError):
        return 0
    item = record.entry(key(script))
    try:
        record.sweep()
        if _held(item):
            return 0
        _start(script, item)
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
