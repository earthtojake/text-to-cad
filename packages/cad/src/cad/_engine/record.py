"""The record: the files on disk that say which workers are alive, what each is doing and who
watches it, in the folder every process of cad finds (``places.engine_dir``, this user's alone).

```
<root>/
  registry.lock            held for an admission, a sweep, a claim or a let-go, never longer
  workers/<key>/           one per live worker (``places.workers_dir``)
  readers/<key>/           one per live document reader (``places.readers_dir``), laid out as a worker's
    admitted               made by an admission (``admit``), its time when; gone once its process takes its lock
    lock                   held by the worker for its whole life: alive iff held
    door, clients/         its door (``door.open_at``); on Windows ``port``, its loopback port and token
    record.json            what it is, written once (``Held.write``)
    state.json             what it does now, written by it alone
    retiring               it goes: an admission asked it to, or it says so itself (``worker.Serving.going``)
    ceiling.json           its memory ceiling passed: written by its watchdog before it ends it (``watchdog``)
    watch/<holder>.lease   a holder watching it, renewed by the file's time (``Lease``)
    stderr.log             what it printed; kept as ``workers/<key>.crash.log`` for a day when it dies
  ids.jsonl                id -> path, one JSON line each, appended under ids.lock; an id forgotten
                           (``ids_forget``) has its lines taken out, under the same lock
```

Every write is atomic (``write_json``: a temporary file beside the target, synced, renamed over it), and a reader
takes a missing file or one that is no JSON object as unknown (``read_json``). Liveness is a held lock, never a
signal: a process a sandbox cannot signal is still seen. An entry's folder is made by an admission (``admit``)
before its process starts and is counted as starting until that process takes its lock (``claim``),
``STARTING_SECONDS`` at most from its ``admitted`` file's time; a folder whose lock is free after that, or that no
admission marks, is a dead process's, which ``sweep`` removes -- again at each sweep while a file a process holds
open keeps it (on Windows, the log a process the dead one started still writes to). Admissions, sweeps, claims and
let-gos each hold ``registry.lock`` for the moment they look and change, so none sees another half done. A process
waits for it ``LOCK_SECONDS`` at most, once while another holds it so (``_exclusive``): one that holds it longer is
stopped or paused as it holds it, and the wait ends in ``Locked``, which names that process. A change then fails; a
look (``alive``, ``lives``) is made without it, which no claim meets while the lock is held so.

One rule decides who goes for another's sake, the count (``admit``): at the cap, the least recently used idle
worker nobody watches is asked to retire; where there is none the cap is exceeded rather than retire one watched or
busy, and given back once workers are idle again (``trim``).
Memory is each member's own: its ceiling, and what it holds after its work (``worker``), never weighed against the
others'.

Each function takes the ``kind`` of member it is of: ``WORKERS`` (a script's worker, ``cad._engine.workers``) by
default, or ``READERS`` (a document's reader, ``cad._engine.readers``), each in a folder of its own under the same
registry lock, counted and swept among its own kind alone.

The standard library alone: a model's worker reads it in the script's own environment.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from cad._state import places
from cad._engine import forked
from cad._engine.atomic_replace import RETRY_DELAYS_SECONDS, replace_atomic
from cad._engine.file_lock import Busy, exclusive

__all__ = ["LEASE_SECONDS", "LEAVING_SECONDS", "LOCK_SECONDS", "READERS", "STARTING_SECONDS", "WORKERS", "Admit",
           "Entry", "Held", "Lease", "Locked", "Seen", "admit", "alive", "claim", "entries", "entry", "ids_append",
           "ids_forget", "ids_lookup", "ids_said", "keep_output", "lives", "read_json", "reader_cap", "refusal",
           "sweep", "trim", "worker_cap", "write_json"]

# The kinds of member the record keeps, each in its own folder (``_members``).
WORKERS = "workers"
READERS = "readers"
LOCK = "lock"
RECORD = "record.json"
ADMITTED = "admitted"
STATE = "state.json"
RETIRING = "retiring"
CEILING = "ceiling.json"
WATCH = "watch"
STDERR = "stderr.log"
REGISTRY_LOCK = "registry.lock"
IDS = "ids.jsonl"
IDS_LOCK = "ids.lock"
# A lease younger than this watches its entry; a holder renews it every third of it.
LEASE_SECONDS = 90.0
# How long an admitted entry whose process has not taken its lock yet counts as starting.
STARTING_SECONDS = 30.0
# How long a start waits for its entry's holder to go, once that holder is retiring (``claim``): as long as a caller
# waits for a start (``workers.START_SECONDS``).
LEAVING_SECONDS = 10.0
# How long a process waits for one of the record's locks (``registry.lock``, ``ids.lock``), which every holder holds
# for a moment only (``_exclusive``): one that holds it longer is stopped or paused as it holds it (a Ctrl-Z, a
# debugger), and is said (``Locked``). As long as a caller waits for a start.
LOCK_SECONDS = 10.0
# How long a dead entry's stderr.log is kept beside the entries, for a listing of the workers to show.
CRASH_LOG_SECONDS = 24 * 3600.0
# What a worker's state says when it may be asked to go: neither starting, building, previewing nor retiring.
IDLE = "idle"
# A key, or a release: a name of one folder, never a path.
_NAME = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}")


@dataclass(frozen=True)
class Entry:
    """A worker's folder in the record: its ``key`` and ``folder``."""

    key: str
    folder: Path

    def record(self) -> dict[str, Any] | None:
        return read_json(self.folder / RECORD)

    def state(self) -> dict[str, Any] | None:
        return read_json(self.folder / STATE)

    def watched(self, now: float | None = None) -> bool:
        """Whether a lease younger than ``LEASE_SECONDS`` watches it. Each lease is judged alone: one its holder drops
        as the folder is read is passed over, never taken for all of them."""
        now = time.time() if now is None else now
        for each in self.leases():
            try:
                if now - each.stat().st_mtime < LEASE_SECONDS:
                    return True
            except OSError:
                continue
        return False

    def leases(self) -> list[os.DirEntry[str]]:
        """Every holder's lease there, young or old: none where the folder is not."""
        try:
            with os.scandir(self.folder / WATCH) as found:
                return [each for each in found if each.name.endswith(".lease")]
        except OSError:
            return []


def _members(kind: str) -> Path:
    """The folder of the record's members of ``kind`` (``WORKERS``, ``READERS``)."""
    if kind == WORKERS:
        return places.workers_dir()
    if kind == READERS:
        return places.readers_dir()
    raise ValueError(f"the record keeps workers and readers, not {kind!r}")



def let_go_of_output() -> None:
    """A member leaving lets go of its folder's ``stderr.log``, which its standard output and error are from its start
    (``workers``' spawn): on Windows, where no file a process holds open is removed, they are the null device from
    here, or its folder would stay when its entry is let go, counted as starting for a while. Elsewhere nothing."""
    if os.name != "nt":
        return
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(null, 2)
        os.close(null)
    except OSError:
        pass


def keep_output(folder: Path) -> None:
    """A member that took its entry as the holder before it went (``claim`` waited for it) was started with its output
    in that holder's ``stderr.log``, removed with the holder's folder: where its standard error is a file no folder
    names any more, its output is its own folder's ``stderr.log`` from here, so its last lines are found where a
    caller that lost it looks. Windows removes no folder that holds an open file: nothing there."""
    if os.name == "nt":
        return
    try:
        found = os.fstat(2)
        if not stat.S_ISREG(found.st_mode) or found.st_nlink:
            return
        fd = os.open(folder / STDERR, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.dup2(fd, 1)
        os.dup2(fd, 2)
        os.close(fd)
    except OSError:
        pass


def entry(key: str, kind: str = WORKERS) -> Entry:
    """The entry of ``kind`` named ``key``; ``ValueError`` for a key that is no folder's name."""
    if not _NAME.fullmatch(key):
        raise ValueError(f"an entry's key is a folder's name, not {key!r}")
    return Entry(key, _members(kind) / key)


def entries(kind: str = WORKERS) -> list[Entry]:
    """Every entry of ``kind`` whose folder is there, live or not, sorted by key."""
    try:
        with os.scandir(_members(kind)) as listed:
            found = [Entry(item.name, Path(item.path)) for item in listed
                     if _NAME.fullmatch(item.name) and item.is_dir(follow_symlinks=False)]
    except OSError:
        return []
    return sorted(found, key=lambda item: item.key)


# --- files --------------------------------------------------------------------------------------------------


def write_json(path: Path, value: Any) -> None:
    """``value`` as JSON at ``path``, whole or not at all: written beside it, synced and renamed over it."""
    staged = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(staged, "w", encoding="utf-8") as file:
            json.dump(value, file, separators=(",", ":"))
            file.flush()
            os.fsync(file.fileno())
        replace_atomic(staged, path)
    finally:
        with contextlib.suppress(OSError):
            staged.unlink(missing_ok=True)


def read_json(path: Path) -> dict[str, Any] | None:
    """The JSON object at ``path``, or None for a file that is not there or holds no JSON object, whatever bytes it
    holds (``_parsed``). Windows refuses a reader while the file is renamed over (EACCES): that waits out the
    writer's ladder first."""
    for delay in (*RETRY_DELAYS_SECONDS, None):
        try:
            data = path.read_bytes()
            break
        except PermissionError:
            if delay is None or not places.WINDOWS:
                return None
            time.sleep(delay)
        except OSError:
            return None
    value = _parsed(data)
    return value if isinstance(value, dict) else None


def _parsed(data: bytes) -> Any:
    """The JSON value ``data`` holds, as UTF-8; None for any bytes that are not one -- not UTF-8, cut short, nested past
    what the parser takes: a file of the record is written by another process, or by none of cad's."""
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None


class Locked(OSError):
    """One of the record's locks not to be had (``_exclusive``): held by another process past ``LOCK_SECONDS`` --
    ``holder``, its id, where the lock's file names a process that still runs --, or a file that cannot be opened.
    Its words say which, and what to do."""

    def __init__(self, words: str, holder: int | None = None) -> None:
        super().__init__(words)
        self.holder = holder


# Since when this process has waited for one of the record's locks without having it, by its file (``_exclusive``):
# a wait for it ends ``LOCK_SECONDS`` after that, so a command that asks the record many times while another process
# holds the lock waits that long once. Gone once the lock is had.
_WAITING: dict[Path, float] = {}
# This process as the record's locks name their holder (``workers.own``), by its id: a child it forks is another.
_OWN: dict[int, bytes] = {}


def _holder() -> bytes:
    pid = os.getpid()
    if pid not in _OWN:
        from cad._engine import workers  # the caller's side of a member: a process, known by its id and start

        _OWN.clear()
        _OWN[pid] = json.dumps(workers.own(), separators=(",", ":")).encode("utf-8")
    return _OWN[pid]


def _held(path: Path, said: str | None) -> Locked:
    """``path`` held by another process past ``LOCK_SECONDS``, said: that process named where its file names one that
    still runs (``workers.runs``), else "another process": an earlier release's holder names none, and leaves the
    name of one gone there."""
    from cad._engine import workers

    try:
        named = json.loads(said) if said else None
    except ValueError:
        named = None
    pid, mark = workers.identity(named if isinstance(named, dict) else None)
    if pid is not None and workers.runs(pid, mark) is False:
        pid = None
    who, it = (f"process {pid}", f"process {pid}") if pid is not None else ("another process", "it")
    return Locked(f"the record's lock {path} is held by {who}, which has not let it go in {LOCK_SECONDS:g} s: "
                  f"stopped or paused as it held it (a Ctrl-Z, a debugger); continue {it} or end it", pid)


@contextlib.contextmanager
def _exclusive(path: Path) -> Iterator[None]:
    """``path`` locked for this process alone, this process named in it while it holds it (``workers.own``), waited
    for ``LOCK_SECONDS`` at most, counted from the first of this process's waits that has not had it since
    (``_WAITING``): held for a moment only, by whoever holds it. ``Locked`` past that wait, which names its holder,
    and where its file cannot be opened; ``PermissionError`` where the record folder is refused."""
    folder = places.make_engine_dir()
    refusal = places.folder_refusal(folder)
    if refusal is not None:
        raise PermissionError(refusal)
    now, began = time.monotonic(), _WAITING.get(path)
    seconds = LOCK_SECONDS if began is None else max(0.0, began + LOCK_SECONDS - now)
    holding = contextlib.ExitStack()
    try:
        holding.enter_context(exclusive(path, seconds=seconds, holder=_holder(),
                                        waiting=lambda: _WAITING.setdefault(path, now)))
    except Busy as busy:
        raise _held(path, busy.said) from None
    except OSError as error:
        raise Locked(f"the record's lock {path} cannot be opened ({error.strerror or error}): no process can take "
                     "it; remove it, and cad makes it again") from None
    _WAITING.pop(path, None)
    with holding:
        yield


def _registry() -> contextlib.AbstractContextManager[None]:
    return _exclusive(places.engine_dir() / REGISTRY_LOCK)


# --- liveness -------------------------------------------------------------------------------------------------


def _alive(item: Entry, now: float) -> bool:
    """Whether ``item``'s process lives: its lock is held, or it was admitted and has not had time to take it (its
    ``ADMITTED`` file younger than ``STARTING_SECONDS``: a folder's own time moves with every file made or removed in
    it, and a dead entry's folder that a held file keeps is no admission). Asked under ``registry.lock`` alone, so no
    claim meets the lock taken here to look."""
    if not (item.folder / RECORD).exists():
        try:
            if now - os.stat(item.folder / ADMITTED).st_mtime < STARTING_SECONDS:
                return True
        except OSError:
            if not item.folder.is_dir():
                return False  # gone: never made again by the look below
    try:
        handle = places.lock(item.folder / LOCK)
    except OSError:
        return False
    if handle is None:
        return True
    places.unlock(handle)
    return False


def lives(item: Entry, now: float | None = None) -> bool:
    """Whether ``item``'s process lives now (``_alive``: its lock held, or admitted and starting), its folder there,
    asked under ``registry.lock``; where that cannot be had (``Locked``), asked without it, as ``alive`` reads."""
    now = time.time() if now is None else now
    try:
        with _registry():
            return item.folder.is_dir() and _alive(item, now)
    except Locked:
        return item.folder.is_dir() and _alive(item, now)


def _remove(item: Entry) -> None:
    """A dead entry's folder removed, its stderr.log kept beside it as ``<key>.crash.log`` where it said
    anything. Its admission goes first: what a file held open keeps of the folder is a dead entry's, which the next
    sweep removes, never one admitted and starting."""
    with contextlib.suppress(OSError):
        (item.folder / ADMITTED).unlink(missing_ok=True)
    log = item.folder / STDERR
    with contextlib.suppress(OSError):
        if log.stat().st_size:
            replace_atomic(log, item.folder.with_name(f"{item.key}.crash.log"))
    shutil.rmtree(item.folder, ignore_errors=True)


def sweep(now: float | None = None, kind: str = WORKERS, seconds: float = 0.0) -> list[str]:
    """Every dead entry of ``kind`` removed (``_alive``), and crash logs older than ``CRASH_LOG_SECONDS``: the keys
    removed. What a dead member left running of the process group it led -- its kernel process, a model's own
    processes: a member that ends by itself ends them, one that was killed could not -- is ended once the registry
    is let go (``workers.end_left``: only the group of the process its record names, by its id and its start):
    terminated, and with ``seconds`` to wait (``cad stop``'s) killed where still there then."""
    now = time.time() if now is None else now
    removed: list[str] = []
    dead: list[dict[str, Any]] = []
    with _registry():
        for item in entries(kind):
            if not _alive(item, now):
                made = item.record()
                if made:
                    dead.append(made)
                _remove(item)
                removed.append(item.key)
        try:
            with os.scandir(_members(kind)) as listed:
                logs = [each for each in listed if each.name.endswith(".crash.log")]
        except OSError:
            logs = []
        for each in logs:
            with contextlib.suppress(OSError):
                if now - each.stat(follow_symlinks=False).st_mtime > CRASH_LOG_SECONDS:
                    os.unlink(each.path)
    if dead:
        from cad._engine import workers  # the caller's side of a member: its process, known and ended

        for made in dead:
            pid, mark = workers.identity(made)
            if pid is not None:
                with contextlib.suppress(OSError):
                    workers.end_left(pid, mark, seconds)
    return removed


# --- an entry's own process ------------------------------------------------------------------------------------


class Held:
    """An entry this process holds for its life (``claim``): its lock open and taken, and this process's alone -- a
    child it forks holds no copy of it (``forked.alone``), so the lock is let go when this process ends, whatever it
    started."""

    def __init__(self, item: Entry, handle: Any) -> None:
        self.entry = item
        self.handle = handle
        forked.alone(handle.fileno())

    def ours(self) -> bool:
        """Whether its folder is still its own: the lock file there the one it holds (``places.names``). A folder
        removed under it -- a sweep of the temporary folder -- and made again by the next of its key is that one's,
        and one whose lock file was removed is no one's."""
        return places.names(self.handle, self.entry.folder / LOCK)

    def write(self, name: str, value: Any) -> None:
        """One of its files written (``RECORD``, ``STATE``): only the holder writes them, and only while its folder is
        its own (``ours``)."""
        if self.ours():
            write_json(self.entry.folder / name, value)

    def let_go(self) -> None:
        """Its folder removed and its lock let go: a clean exit, which leaves nothing. On POSIX the folder goes
        while the lock is held (a lock file gone names no lock, ``places.names``); Windows removes no open
        file, so there the lock goes first. A folder no longer its own (``ours``) is left as it is. Where
        ``registry.lock`` cannot be had (``Locked``), its lock alone is let go: its folder is a dead entry's, which the
        next sweep removes. Nothing where its lock is let go already: its folder, if left, is a dead entry's too."""
        if self.handle.closed:
            return
        try:
            with _registry():
                ours = self.ours()
                if ours and not places.WINDOWS:
                    shutil.rmtree(self.entry.folder, ignore_errors=True)
                forked.shared(self.handle.fileno())
                self.handle.close()
                if ours and places.WINDOWS:
                    shutil.rmtree(self.entry.folder, ignore_errors=True)
                return
        except Locked:
            pass
        forked.shared(self.handle.fileno())
        self.handle.close()


def claim(key: str, kind: str = WORKERS) -> Held | None:
    """The entry ``key`` of ``kind`` taken by this process for its life: its folder made (where an admission
    has not made it), its lock taken, its admission and a dead holder's record, state, retirement and passed ceiling
    cleared. None when another process holds it -- but a holder on its way out (``_retiring``: its door is closed, so
    it answers no one) is waited for, ``LEAVING_SECONDS`` at most, and the entry taken as it goes."""
    item = entry(key, kind)
    deadline = time.monotonic() + LEAVING_SECONDS
    while True:
        with _registry():
            item.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle = places.lock(item.folder / LOCK)
            if handle is not None:
                for name in (ADMITTED, RECORD, STATE, RETIRING, CEILING):
                    with contextlib.suppress(OSError):
                        (item.folder / name).unlink(missing_ok=True)
                return Held(item, handle)
            leaving = _retiring(item)
        if not leaving or time.monotonic() >= deadline:
            return None
        time.sleep(0.02)


# --- the count ----------------------------------------------------------------------------------------------


def worker_cap() -> int:
    """The live workers' cap: ``CAD_WORKERS``, else the computer's cores."""
    from cad._compat import env

    try:
        given = int((env.get("CAD_WORKERS") or "").strip() or 0)
    except ValueError:
        given = 0
    return given if given > 0 else (os.cpu_count() or 1)


def reader_cap() -> int:
    """The live document readers' cap: ``CAD_ENGINE_READERS``, else the computer's cores."""
    try:
        given = int(os.environ.get("CAD_ENGINE_READERS", "").strip() or 0)
    except ValueError:
        given = 0
    return given if given > 0 else (os.cpu_count() or 1)


@dataclass(frozen=True)
class Admit:
    """An admission's answer: the worker it asked to retire (None for none), and whether it exceeded the cap
    (``over``) because every worker at the cap was busy or watched. The admitted worker starts either way."""

    retire: Entry | None
    over: bool = False


def _retiring(item: Entry) -> bool:
    if (item.folder / RETIRING).exists():
        return True
    return (item.state() or {}).get("state") == "retiring"


def admit(key: str, *, cap: int | None = None, now: float | None = None, kind: str = WORKERS) -> Admit:
    """Room for the worker ``key`` is about to start, decided under ``registry.lock``: its folder made, so the
    next admission counts it as starting. Below the cap (``worker_cap``) nothing else changes. At the cap, the
    least recently used idle worker nobody watches is marked to retire, which the caller asks of it; with none,
    the cap is exceeded rather than retire a watched or busy one (``over``). Members of ``kind`` alone are counted
    (``READERS``: under ``reader_cap``, unless ``cap`` says)."""
    cap = (worker_cap() if kind == WORKERS else reader_cap()) if cap is None else cap
    now = time.time() if now is None else now
    own = entry(key, kind)
    with _registry():
        if own.folder.exists() and not _alive(own, now):
            _remove(own)
        live = [item for item in entries(kind)
                if item.key != key and not _retiring(item) and _alive(item, now)]
        own.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (own.folder / ADMITTED).touch()  # starting from now (``STARTING_SECONDS``)
        if len(live) < cap:
            return Admit(None)
        idle = []
        for item in live:
            state = item.state() or {}
            if state.get("state") == IDLE and not item.watched(now):
                idle.append((_number(state.get("lastUsed")), item.key, item))
        if not idle:
            return Admit(None, over=True)
        victim = min(idle)[2]
        (victim.folder / RETIRING).touch()
        return Admit(victim)


def trim(*, cap: int | None = None, now: float | None = None, kind: str = WORKERS) -> list[Entry]:
    """The count given back once a member is idle (its caller, a worker whose build or preview is answered): where
    more members of ``kind`` live than the cap (``admit`` exceeded it while every one was busy or watched), the least
    recently used idle ones nobody watches marked to retire, as many as the count is over, each going at its next look
    around (``worker.goes``), decided under ``registry.lock``. The entries marked."""
    cap = (worker_cap() if kind == WORKERS else reader_cap()) if cap is None else cap
    now = time.time() if now is None else now
    with _registry():
        live = [item for item in entries(kind) if not _retiring(item) and _alive(item, now)]
        if len(live) <= cap:
            return []
        idle = []
        for item in live:
            state = item.state() or {}
            if state.get("state") == IDLE and not item.watched(now):
                idle.append((_number(state.get("lastUsed")), item.key, item))
        marked = [found for _used, _key, found in sorted(idle)[:len(live) - cap]]
        for item in marked:
            (item.folder / RETIRING).touch()
        return marked


def room(key: str, *, cap: int | None = None, now: float | None = None, kind: str = READERS) -> bool:
    """Whether the member ``key`` of ``kind`` may start where nothing must make way for it, decided under
    ``registry.lock``: where none of that key is alive or starting and the live members are under the cap
    (``reader_cap``, unless ``cap`` says), its folder made, as ``admit`` makes it, and True; else nothing changes and
    False. Never asks another to retire: what a build starts behind its answer (``giving``) takes only free room."""
    cap = (worker_cap() if kind == WORKERS else reader_cap()) if cap is None else cap
    now = time.time() if now is None else now
    own = entry(key, kind)
    with _registry():
        if own.folder.exists():
            if _alive(own, now):
                return False
            _remove(own)
        live = [item for item in entries(kind) if item.key != key and not _retiring(item) and _alive(item, now)]
        if len(live) >= cap:
            return False
        own.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (own.folder / ADMITTED).touch()  # starting from now (``STARTING_SECONDS``)
        return True


# --- the living ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Seen:
    """A live member as another process reads it: its entry, its ``state.json`` and whether a lease watches it."""

    entry: Entry
    state: dict[str, Any]
    watched: bool


def alive(now: float | None = None, kind: str = WORKERS) -> list[Seen]:
    """Every entry whose process lives now (its lock held, or admitted and starting), each with its state and whether
    a lease watches it: what another process reads to find the documents a worker holds. Read under
    ``registry.lock``; where that cannot be had (``Locked``: held by another process past ``LOCK_SECONDS``, or a file
    that cannot be opened), read without it -- no claim takes an entry while it cannot be had, so none meets the locks
    taken here to look (``_alive``) --, never taken for none (``refusal`` says why). Empty where the record folder is
    refused (``workers.record_refusal``)."""
    now = time.time() if now is None else now
    if not _members(kind).is_dir():
        return []  # none ever started here: nothing to read, and no registry made to read it

    def living() -> list[Entry]:
        return [item for item in entries(kind) if (item.folder / RECORD).exists() and _alive(item, now)]

    try:
        with _registry():
            found = living()
    except Locked:
        found = living()
    except OSError:
        return []
    return [Seen(item, item.state() or {}, item.watched(now)) for item in found]


def refusal() -> str | None:
    """Why the record's lock cannot be had now (``Locked``'s words: which process holds it, or why its file cannot be
    opened), waited for as every change waits (``_exclusive``); None where it can, or where no member was ever
    recorded here (nothing to lock, and nothing is made). ``cad status`` and ``cad stop`` say it."""
    if not (_members(WORKERS).is_dir() or _members(READERS).is_dir()):
        return None
    try:
        with _registry():
            return None
    except Locked as error:
        return str(error)
    except OSError:
        return None  # a record folder refused: ``workers.record_refusal`` says it


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


# --- leases -------------------------------------------------------------------------------------------------


class Lease:
    """A holder's watch of an entry (``folder``): ``watch/<holder>.lease``, whose time is when it was renewed.
    ``holder``: a name of one folder (the viewer, a page, a ``cad mcp`` process)."""

    def __init__(self, folder: Path, holder: str) -> None:
        if not _NAME.fullmatch(holder):
            raise ValueError(f"a lease's holder is a name of letters, digits and .+_-, not {holder!r}")
        self.path = folder / WATCH / f"{holder}.lease"

    def renew(self) -> None:
        """Made where it is not, and its time now. ``OSError`` when the entry is gone."""
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        self.path.touch()

    def drop(self) -> None:
        with contextlib.suppress(OSError):
            self.path.unlink(missing_ok=True)


# --- ids ----------------------------------------------------------------------------------------------------


def _ids() -> Iterator[dict[str, Any]]:
    try:
        lines = (places.engine_dir() / IDS).read_bytes().splitlines()
    except OSError:
        return
    for line in lines:
        found = _parsed(line)  # None for a line cut short by a writer killed mid-append
        if isinstance(found, dict) and isinstance(found.get("id"), str) and isinstance(found.get("path"), str):
            yield found


def ids_said() -> dict[str, dict[str, Any]]:
    """Every id a build said, with the last line it said of it: its ``path``, and where the build said them, the
    ``parts`` its file held at ``version`` (``ids.stamp``)."""
    return {found["id"]: found for found in _ids()}


def ids_lookup(ident: str) -> str | None:
    """The path ``ident`` names (``ids.file_id``'s canonical path), as last said; None for an id never said."""
    path = None
    for found in _ids():
        if found["id"] == ident:
            path = found["path"]
    return path


def ids_append(ident: str, path: str, parts: int | None = None, version: str | None = None) -> None:
    """``ident`` said to name ``path`` (its file holding ``parts`` part occurrences at ``version``, where they are
    known), appended under ids.lock where that is not the last line said of it."""
    said = {"id": ident, "path": path, **({"parts": parts, "version": version} if parts is not None else {})}
    with _exclusive(places.engine_dir() / IDS_LOCK):
        if ids_said().get(ident) == said:
            return
        line = json.dumps(said, separators=(",", ":")).encode("utf-8") + b"\n"
        with open(places.engine_dir() / IDS, "a+b") as file:
            file.seek(0, os.SEEK_END)
            if file.tell():
                file.seek(-1, os.SEEK_END)
                if file.read(1) != b"\n":
                    line = b"\n" + line  # after a line a writer killed mid-append cut short
            file.write(line)


def ids_forget(ident: str) -> bool:
    """Every line said of ``ident`` taken out of ids.jsonl, under ids.lock, the file landed whole and every other
    line kept as it is: the id names no path from then on, until a build says it again. Whether any was said; with
    none, nothing is locked or written."""
    if ident not in ids_said():
        return False
    path = places.engine_dir() / IDS
    with _exclusive(places.engine_dir() / IDS_LOCK):
        try:
            lines = path.read_bytes().splitlines(keepends=True)
        except OSError:
            return False

        def said(line: bytes) -> bool:
            found = _parsed(line)
            return isinstance(found, dict) and found.get("id") == ident

        kept = [line for line in lines if not said(line)]
        if len(kept) == len(lines):
            return False
        staged = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        try:
            with open(staged, "wb") as file:
                file.write(b"".join(kept))
                file.flush()
                os.fsync(file.fileno())
            replace_atomic(staged, path)
        finally:
            with contextlib.suppress(OSError):
                staged.unlink(missing_ok=True)
    return True
