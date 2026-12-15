"""A document's reader, from the caller's side: the one route every read of a B-rep document file (an ``.xbf``, a
``.step`` or ``.stp``) takes, by path or by id (an id is its file first, ``api._file_of``).

A reader is one process per document (``cad._engine.reading``), kept in the record beside the scripts' workers
(``record.READERS``) and reached as a worker is (``workers``: the same admission, start, door, dial and retirement).
Its key (``key``) is the digest of the file's canonical path (``ids.canonical``), the Python it runs in, that
Python's environment and the library's release. It runs cad's own code in the Python of the installation the caller
belongs to (``interpreter``): the ``cad`` command's own, and, for a program's process in an environment the
installation made (``places.HOME``: a model's script ``cad run`` runs), that installation's -- never the program's
environment, so the command and a program meet the same reader.

``ask(path, message)`` dials the document's reader and, where none answers, starts one (an admission first: room
under the readers' cap, ``record.reader_cap``, the least recently used idle reader nobody watches asked to retire),
then asks it. It answers None where no reader can be had, why kept in ``last_reason``: ``CAD_READER=0``, a process
that is a reader or a worker itself, a record folder refused, a start or a door that fails, a reader gone before it
answered. The caller then reads the file itself, in its own process, with the same component (``here``): that is the
only other way, and it draws the same bytes.

``draw(path, stills)`` is a still's: each still's PNG bytes and report, drawn by the reader (``snapshot``);
``export(path, destinations)`` an export's at the default mesh: each file's bytes (``export``); an inspection's reads
are ``api._inspected``'s (``inspect``). The reader returns bytes; the caller writes the files. ``kernel(path, job)``
is the document's kernel work -- a manufacturing or an interference check (``api.check``), the joint stops, an
export by the kernel's writers (``api._here_or_kernel``) -- run by the reader's one kernel process
(``kernel_child``); with no reader, the caller runs it as it always did.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import Any, Callable

from cad._state import places
from cad._engine import record

__all__ = ["OPT_OUT", "DOCUMENTS", "ask", "begin", "draw", "export", "here", "interpreter", "kernel", "key", "last_reason",
           "given_up", "listed", "reach", "retire", "retire_all", "stop_all"]

# ``CAD_READER=0`` reads every document in the asking process, with no reader.
OPT_OUT = "CAD_READER"
# The files a reader holds: the B-rep documents libcad reads.
DOCUMENTS = (".xbf", ".step", ".stp")
# The module a reader runs as.
MODULE = "cad._engine.reading"
# The documents a process holds for its own reads where no reader can be had (``api._held_here``).
HELD_HERE = 4

# Why the last ``ask`` of this process reached no reader; None when it reached one.
last_reason: str | None = None


def interpreter() -> tuple[str, str, dict[str, str]]:
    """The Python a reader runs in, its environment's folder, and the environment it starts in (the module docstring):
    this process's own, unless it runs in an environment the installation made (``places.HOME``), where the
    installation's, its library's folder first on ``PYTHONPATH`` where that environment would not find it."""
    from cad._engine.workers import child_environment

    env = child_environment()
    home = places.HOME
    if home and os.path.isfile(str(home.get("executable"))):
        python, prefix, root = str(home["executable"]), str(home["prefix"]), str(home["root"])
        inside = os.path.normcase(os.path.realpath(prefix)).rstrip(os.sep) + os.sep
        if os.path.normcase(os.path.realpath(root)).startswith(inside):
            env.pop("PYTHONPATH", None)  # the program's own: never the reader's
        else:
            env["PYTHONPATH"] = root
        return python, prefix, env
    return sys.executable, sys.prefix, env


def key(path: str | os.PathLike, python: str | None = None, prefix: str | None = None) -> str:
    """The key of ``path``'s reader (the module docstring): 16 hexadecimal characters."""
    from cad._engine.ids import canonical
    from cad._engine.previous import version

    if python is None or prefix is None:
        python, prefix, _env = interpreter()
    material = "\0".join(["reader", canonical(path), os.path.realpath(python), prefix, version()])
    return hashlib.sha256(material.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def _none(reason: str) -> None:
    global last_reason
    last_reason = reason
    return None


def reach(path: str | os.PathLike, *, start: bool = True) -> Any:
    """``path``'s reader (a ``workers.Worker``: its connection): the one alive, else one started (``start``) and
    awaited; None where none can be had, why kept in ``last_reason``."""
    from cad._engine import workers

    global last_reason
    last_reason = None
    if os.environ.get(OPT_OUT, "").strip() == "0":
        return _none(f"{OPT_OUT}=0")
    from cad._compat import env as variables  # ``env`` is the reader's environment, below

    if os.environ.get("CAD_ENGINE_READER") == "1" or variables.get("CAD_IN_WORKER") == "1":
        return _none("a reader or a worker reads in its own process")
    path = Path(path).resolve()
    if not path.is_file():
        return _none("no file")
    refusal = workers._record_folder()
    if refusal is not None:
        return _none(refusal)
    python, prefix, env = interpreter()
    item = record.entry(key(path, python, prefix), record.READERS)
    try:
        record.sweep(kind=record.READERS)
    except OSError as error:
        return _none(f"the record folder is refused: {error.strerror or error}")
    from cad._engine.door import dial_at

    refused = False
    try:
        connection = dial_at(item.folder, timeout=workers.GREETING_SECONDS)
    except PermissionError:  # this process may not make its pair there (a sandbox's): no sign the reader is stuck
        connection, refused = None, True
    except OSError:
        connection = None
    found = None if connection is None else workers.Worker(item, connection)
    if found is not None or not start:
        return found
    if not refused:
        given_up(item)
    try:
        admitted = record.admit(item.key, kind=record.READERS)
        if admitted.retire is not None:
            workers.retire(admitted.retire)
    except OSError as error:
        return _none(f"no reader could start: {error.strerror or error}")
    return _started(path, item, python, env)


def given_up(item: record.Entry, kind: str = record.READERS) -> bool:
    """The reader of ``item`` given up on where it lives, its record written, its door open and not retiring, yet did
    not answer at its door within the greeting's time (``workers.GREETING_SECONDS``; a reader greets on a thread of its own, its
    reads releasing the interpreter, so one that does not is stuck: stopped, or hung): ended with its group
    (``workers.end``) and its entry swept, so this read starts a fresh one rather than wait on it at every read.
    Whether it was. With ``kind`` (``record.WORKERS``), a worker whose state says it is idle, given up so by a run
    (``workers.reach``)."""
    from cad._engine import workers

    from cad._engine import door

    pid, mark = workers.identity(item.record())
    if pid is None or record._retiring(item) or not record.lives(item):
        return False
    if not (item.folder / (door.PORT if door.LOOPBACK else door.DOOR)).exists():
        return False  # its door not open yet: still starting, and a start that fails ends by itself
    if workers.end(pid, mark) is None:
        return False  # nothing signalled: gone already, or nothing says which process it is (``workers.runs``)
    import time

    deadline = time.monotonic() + workers.END_SECONDS  # its lock let go a moment after it ends
    while record.lives(item) and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        record.sweep(kind=kind)
    except OSError:
        pass
    return True


def _started(path: Path, item: record.Entry, python: str, env: dict[str, str]) -> Any:
    """The reader of the admitted entry ``item`` started for ``path`` and awaited (``workers.spawn``,
    ``workers.awaited``); None, why kept in ``last_reason``, where it does not start or answer."""
    from cad._engine import workers

    try:
        process = workers.spawn(path, item, module=MODULE, python=python, env=env)
    except OSError as error:
        return _none(f"no reader could start: {error.strerror or error}")
    found = workers.awaited(item, process, "reader")
    if found is None:
        _none(workers.last_reason or "no reader answered")
    return found


def begin(path: str | os.PathLike) -> Any:
    """``path``'s reader started behind a build's answer (``giving``), where none is alive or starting and there is
    room: under the readers' cap with no reader asked to retire (``record.room``). In the environment a command's
    start gives it, never marked a worker's (``CAD_IN_WORKER`` and its earlier spelling taken out), so the reader and
    its kernel process are the same whoever started them. Its connection, or None."""
    from cad._engine import workers

    path = Path(path).resolve()
    if workers._record_folder() is not None:
        return None
    python, prefix, env = interpreter()
    from cad._compat.env import EARLIER

    for name in ("CAD_IN_WORKER", EARLIER["CAD_IN_WORKER"]):
        env.pop(name, None)
    item = record.entry(key(path, python, prefix), record.READERS)
    try:
        record.sweep(kind=record.READERS)
        if not record.room(item.key, kind=record.READERS):
            return None
    except OSError:
        return None
    return _started(path, item, python, env)


def ask(path: str | os.PathLike, message: dict[str, Any],
        on_progress: Callable[[dict[str, Any]], None] = lambda _frame: None) -> tuple[dict[str, Any], bytes] | None:
    """``message`` asked of ``path``'s reader (``reach``), each progress frame before its answer given to
    ``on_progress``: its answer and the bytes after it. None where no reader can be had, or the one reached goes
    before it answers (``retiring``, or gone), and a second, started then, too: the caller reads the file itself."""
    from cad._engine.workers import WorkerLost

    for _attempt in range(2):
        reader = reach(path)
        if reader is None:
            return None
        with reader:
            try:
                answer, data = reader.request(message, lambda frame: on_progress(frame.get("progress") or {}))
            except WorkerLost as error:
                _none(f"the reader went before it answered: {error}")
                continue
        if answer.get("code") == "retiring":
            _none("the reader was going")
            continue
        return answer, data
    return None


def here(path: Path, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
    """The stills of the document at ``path`` drawn in this process, by the reader's own component
    (``stills.draw_each``)."""
    from cad._engine.render.stills import draw_each

    return draw_each(path, stills)


def draw(path: Path, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
    """Each of ``stills`` (``snapshot.Still``) of the document at ``path`` drawn by its reader -- else in this process
    (``here``) --: the PNG's bytes and the report, as ``stills.draw_each`` draws them. Its stages are this process's
    job's (``progress.say``). What the reader refuses is refused in its words (``snapshot.SnapshotRefused``)."""
    from cad._engine.snapshot import SnapshotRefused

    found = ask(path, {"op": "snapshot", "stills": [still.as_json() for still in stills]}, _said)
    if found is None:
        return here(path, stills)
    answer, data = found
    if "done" not in answer:
        if answer.get("code") == "refused":
            raise SnapshotRefused(str(answer.get("failed")), part=str(answer.get("part") or "source"))
        raise RuntimeError(f"the document's reader failed:\n{answer.get('failed')}")
    return list(zip(_bytes(data, answer["done"]["lengths"]), answer["done"]["reports"]))


def _said(frame: dict[str, Any]) -> None:
    """A reader's progress frame said as this process's job's stage (``progress.say``)."""
    from cad._engine.progress import say

    if frame.get("stage"):
        say(str(frame["stage"]), **{name: frame[name] for name in ("detail", "count") if name in frame})


def _bytes(data: bytes, lengths: list[int]) -> list[bytes]:
    found, at = [], 0
    for length in lengths:
        found.append(data[at:at + length])
        at += length
    return found


def export(path: Path, destinations: list[Path]) -> list[tuple[bytes, dict[str, Any]]]:
    """The document at ``path`` written as each of ``destinations`` by its reader -- else in this process by the same
    component (``api.occt_exports``) --: each one's bytes and row (``kind``, ``seconds``, ``told``, and of a mesh file
    the reader wrote from the meshes it holds, ``mesh``: the parts ``meshed`` for it and ``reused``); the caller writes
    the files. What the reader refuses is refused in its words (``ValueError``)."""
    from cad._engine.api import occt_exports

    found = ask(path, {"op": "export", "destinations": [str(target) for target in destinations]}, _said)
    if found is None:
        return occt_exports(path, destinations)
    answer, data = found
    if "done" not in answer:
        if answer.get("code") == "refused":
            raise ValueError(str(answer.get("failed")))
        raise RuntimeError(f"the document's reader failed:\n{answer.get('failed')}")
    rows = answer["done"]["rows"]
    return list(zip(_bytes(data, [row["length"] for row in rows]), rows))


def kernel(path: Path, job: dict[str, Any], python: str, limits: dict[str, Any],
           told: Callable[[dict[str, Any]], None] = lambda _line: None) -> dict[str, Any] | None:
    """``job`` -- a check of the file, an operation of its type, an export by the kernel's writers -- run by the
    kernel process of the document's reader (``holding._kernel``, ``kernel_child``: in ``python``, the kernel's
    environment, held to ``limits``), each of its log lines and frames given to ``told``: its answer (``done`` or
    ``failed``, or ``stopped`` with its reason), with ``started`` the kernel processes started for it and ``pid`` the
    one that answered. None where no
    reader can be had: the caller runs it as it would with none. What the reader fails at is raised
    (``RuntimeError``)."""
    def heard(frame: dict[str, Any]) -> None:
        if isinstance(frame.get("kernel"), dict):
            told(frame["kernel"])

    found = ask(path, {"op": "kernel", "python": python, "limits": limits, "job": job}, heard)
    if found is None:
        return None
    answer, _data = found
    if "done" not in answer:
        raise RuntimeError(f"the document's reader failed:\n{answer.get('failed')}")
    return {**answer["done"]["answer"], "started": answer["done"]["started"], "pid": answer["done"].get("pid")}


def listed() -> list[dict[str, Any]]:
    """Every live reader, as ``cad status`` lists it (``workers`` alike): its key, process (its id and when it started), file, Python and release,
    state, memory and its kernel process's (``kernelMb``, None with none), how long since it was used, whether a page
    watches it, its file's version and parts."""
    import time

    from cad._engine import workers

    now = time.time()
    found = []
    for seen in record.alive(now, record.READERS):
        made = seen.entry.record() or {}
        pid, mark = workers.identity(made)
        used = record._number(seen.state.get("lastUsed"))  # a time, or nothing to count from
        found.append({"key": seen.entry.key, "pid": pid, workers.MARK: mark, "path": made.get("path"),
                      "python": made.get("python"), "release": made.get("release"), "state": seen.state.get("state"),
                      "rssMb": seen.state.get("rssMb"), "kernelMb": seen.state.get("kernelMb"), "watched": seen.watched,
                      "idle": round(max(0.0, now - used), 1) if used > 0 else 0.0,
                      "version": seen.state.get("version"), "parts": seen.state.get("parts"),
                      "requests": seen.state.get("requests")})
    return found


def retire(path: str | os.PathLike) -> bool:
    """``path``'s reader asked to retire (``workers.retire``), where one is alive: a file nobody reads again (a
    preview's, let go). Whether one answered."""
    from cad._engine.workers import retire as retire_one

    python, prefix, _env = interpreter()
    return retire_one(record.entry(key(path, python, prefix), record.READERS))


def retire_all() -> list[str]:
    """Every live reader asked to retire (``workers.retire``): the keys of those that answered."""
    from cad._engine.workers import retire_all as retire_every

    return retire_every(record.READERS)


def stop_all(grace: float | None = None) -> list[dict[str, Any]]:
    """Every live reader stopped as ``cad stop`` stops the workers (``workers.stop_all``): asked to retire, and ended
    where it has not gone within the grace period, or does not answer."""
    from cad._engine.workers import stop_all as stop_every

    return stop_every(record.READERS, grace)
