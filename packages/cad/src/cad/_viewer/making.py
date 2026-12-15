"""What a page draws of a kernel document, made where the store holds none of it (``derived``): the backend's side of
``/api/derived`` on a miss.

A page asks the viewer service for each piece it draws of a document it shows (an ``.xbf``, a STEP): the document's
structure and each part's mesh, by the names ``derived`` keeps them by; and, at its first pick in a part, that part's
whole element table (what a pick measures). Of a DXF, its drawing, which a process of its own draws (``reading
--once``'s ``drawn``: no reader holds a DXF). Where the store holds one, it is answered.
Where it holds none and the read names the document and the version of its file the page holds (``doc``,
``version``), the document's reader makes them (``cad._engine.holding``'s ``pieces``: the structure, then every
part's mesh, each kept where the reader keeps its parts as its thread has it) and the read answers each it lacks as
``derived.LATER``: the page asks again, and finds each as it is made. The viewer's own process reads no document:
the reader does (``cad._engine.readers.ask``), started where none runs, else -- no reader can be had: ``CAD_READER=0``,
a record folder refused -- a process of its own that reads the file once and goes (``reading --once``), never the
viewer.

**What a job asks is the document's type's to say** (``cad._documents``: its ``make``, and ``later`` for which
names are pieces of a version); this module is the jobs, whatever they make.

**One job a document's version** (``Made``): every read of it that misses joins the job under way, or the one made,
which said which parts its version holds (``keys``) and which of them a file's claims made of several geometries,
with what each one's mesh is kept by (``claimed``, ``serve._kept_by``). A piece the version does not hold, or of a
version the file is no longer in, is none: never made. A version that cannot be read (libcad refuses it) is a
failure the read answers once (``Unmade``) until the file changes. A part's element table is made when it is first
asked for, not with the rest (``Tables``): the parts asked of a version while its reader makes others are asked of it
together next, one job at a time a version. **Bounded**: at most ``JOBS`` jobs run at once, the rest wait in turn; a
document's parts are meshed on its reader's threads, as a still's are (``stills.mesh_parts``), so a page that asks for
500 meshes starts one job. The jobs remembered are the last ``RECORDS``.

**Nothing outlives the viewer** (``halt``, as it stops): a process of its own reading a file once is ended, and no
reader or process is started for it from then on -- a reader it started before is the record's, which ``cad stop``
stops as it stops every reader.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from cad import _documents as document_types
from .kinds import file_kind

__all__ = ["JOBS", "Asked", "Made", "Maker", "Tables", "Unmade", "WAIT_SECONDS", "ask", "halt", "once"]

#: The most jobs run at once; the rest wait their turn. Each document's parts are meshed on its reader's threads.
JOBS = max(1, min(3, (os.cpu_count() or 1) // 2))
#: The jobs remembered: what each version's parts are, and how its job ended.
RECORDS = 64
#: How long a read whose every piece is still being made waits for one before it answers them all for later.
WAIT_SECONDS = 1.0


# The processes of the viewer's own reading a file once now (``once``), and whether it is stopping (``halt``).
_running: set[subprocess.Popen] = set()
_running_lock = threading.Lock()
_halted = threading.Event()


def halt() -> None:
    """The viewer stopping: every process of its own reading a file once ended, and none started from now on, nor a
    reader (``ask`` answers each request as failed)."""
    _halted.set()
    with _running_lock:
        running = list(_running)
    for process in running:
        try:
            process.kill()
        except OSError:
            pass


class Unmade(Exception):
    """A document's version its reader could not make what a page draws of: ``error``, in the reader's words, and
    ``hint``; ``code`` where its type tells the refusal by one, and ``integration``, the one that could not run on
    this install where that is why (``Refused.code``, ``Refused.integration``)."""

    def __init__(self, error: str, hint: str, code: str | None = None, integration: str | None = None) -> None:
        super().__init__(error)
        self.error, self.hint, self.code, self.integration = error, hint, code, integration


class Made:
    """The job of one version of the document at ``path`` (the module docstring): ``state`` ``waiting``, ``making``,
    ``done`` (``keys`` and ``claimed`` say what it holds), ``stale`` (the file is in another version: nothing of it
    is made) or ``failed`` (``failure``)."""

    def __init__(self, path: Path, version: str) -> None:
        self.path, self.version = path, version
        self.state = "waiting"
        self.keys: frozenset[str] | None = None
        self.claimed: dict[str, str] = {}
        self.failure: tuple[Any, ...] | None = None  # ``Unmade``'s: its error and hint, and its code and integration
        self.until: float | None = None  # a failure that is not the file's: when the job may be made anew,
        self.answered = False            # once a read was answered it
        self.again = False  # a piece the job made went missing since: made once more, at most
        self.used = time.monotonic()

    @property
    def under_way(self) -> bool:
        return self.state in ("waiting", "making")

    @property
    def said(self) -> document_types.Made:
        """What the job says of the version so far, as its type reads it (``Type.later``, ``Type.pieces``)."""
        return document_types.Made(self.keys, self.claimed, self.state == "stale")


class Tables:
    """The pieces made at their asking of one version of the document at ``path`` (the module docstring: a part's
    element table), each its kind and its name: those ``wanted`` (asked for, and not yet asked of its reader),
    ``asking`` (asked of it now), ``done`` (asked of it and answered: made, or none to make), each made once more
    at most where it went missing since (``again``), and ``failure`` where its reader could not read the
    version."""

    def __init__(self, path: Path, version: str) -> None:
        self.path, self.version = path, version
        self.wanted: set[tuple[str, str]] = set()
        self.asking: set[tuple[str, str]] = set()
        self.done: set[tuple[str, str]] = set()
        self.again: set[tuple[str, str]] = set()
        self.failure: tuple[Any, ...] | None = None
        self.queued = False  # a job of it is waiting or running
        self.used = time.monotonic()

    @property
    def under_way(self) -> bool:
        return self.queued


Ask = Callable[[Path, dict[str, Any], Callable[[dict[str, Any]], None]], "tuple[dict[str, Any], bytes] | None"]


class Maker:
    """The jobs of what pages draw (the module docstring), at most ``jobs`` at once, each asked by ``asking``
    (``ask``: the document's reader). ``changed``: notified at each piece made and each job's end, so a read
    waiting on one wakes (``wait``)."""

    def __init__(self, asking: Ask | None = None, jobs: int = JOBS, what: str = "draw") -> None:
        self.asking = asking or ask
        self.jobs = max(1, jobs)
        self.what = what  # what a version's job makes (``Type.make``): what a page draws, unless said
        self.changed = threading.Condition()
        self.made: OrderedDict[tuple[str, str], Made] = OrderedDict()
        self.tables: OrderedDict[tuple[str, str], Tables] = OrderedDict()
        self.waiting: list[Made | Tables] = []
        self.running = 0
        self.started = 0  # jobs started, for a test's count

    def find(self, path: Path, version: str) -> Made | None:
        """The job of ``path``'s ``version``, if one was made or is under way. One that failed for what is not the
        file's fault, long enough ago (``Made.until``) and said to a read since, is forgotten: the next asking makes
        it anew."""
        with self.changed:
            found = self.made.get((str(path), version))
            if found is not None and found.state == "failed" and found.until is not None and found.answered \
                    and self.clock() >= found.until:
                del self.made[(str(path), version)]
                return None
            return found

    def make(self, path: Path, version: str) -> Made:
        """The job of ``path``'s ``version``: the one under way or made, else one begun now (waiting its turn). A
        version of the same file waiting is let go (``stale``): the file is in this one now."""
        with self.changed:
            found = self.find(path, version)
            if found is not None:
                found.used = time.monotonic()
                self.made.move_to_end((str(path), version))
                return found
            for other in [each for each in self.waiting if each.path == path]:
                self.waiting.remove(other)
                other.state = "stale"
            made = self.made[(str(path), version)] = Made(path, version)
            self._forget()
            self.waiting.append(made)
            self._start()
            return made

    def again(self, made: Made) -> bool:
        """``made`` made once more, where a piece it made went missing since (a cache pruned): True where it is
        begun now, False where it was made again already (what it lacks then is none)."""
        with self.changed:
            if made.under_way:
                return True
            if made.again or made.state != "done":
                return False
            made.again = True
            made.state = "waiting"
            self.waiting.append(made)
            self._start()
            return True

    def table(self, path: Path, version: str, kind: str, ident: str) -> bool:
        """Whether piece ``ident`` of ``kind``, one made at its asking (``Artifact.asked``: a part's element table)
        of ``path``'s ``version``, which the store lacks, is being made: asked of its reader now, or with the next
        asked of it (``Tables``); False where it was made already, and made once more since (what the store lacks
        then is none). A version its reader could not read is ``Unmade``."""
        key = (kind, ident)
        with self.changed:
            at = (str(path), version)
            tables = self.tables.get(at)
            if tables is None:
                tables = self.tables[at] = Tables(path, version)
                while len(self.tables) > RECORDS:
                    oldest = next((name for name, each in self.tables.items() if not each.under_way), None)
                    if oldest is None:
                        break
                    del self.tables[oldest]
            tables.used = time.monotonic()
            self.tables.move_to_end(at)
            if tables.failure is not None:
                raise Unmade(*tables.failure)
            if key in tables.wanted or key in tables.asking:
                return True
            if key in tables.done:
                if key in tables.again:
                    return False
                tables.again.add(key)
                tables.done.discard(key)
            tables.wanted.add(key)
            if not tables.queued:
                tables.queued = True
                self.waiting.append(tables)
                self._start()
            return True

    @staticmethod
    def clock() -> float:
        """The time now, as ``wait`` counts it."""
        return time.monotonic()

    def wait(self, until: float) -> None:
        """Until something is made or a job ends, or the monotonic time ``until``."""
        with self.changed:
            left = until - time.monotonic()
            if left > 0:
                self.changed.wait(left)

    def _forget(self) -> None:
        while len(self.made) > RECORDS:
            oldest = next((at for at, each in self.made.items() if not each.under_way), None)
            if oldest is None:
                return
            del self.made[oldest]

    def _start(self) -> None:
        """Jobs begun from the waiting while there is room (under ``changed``)."""
        while self.running < self.jobs and self.waiting:
            made = self.waiting.pop(0)
            made.state = "making"
            self.running += 1
            self.started += 1
            threading.Thread(target=self._run, args=(made,), name="cad-making", daemon=True).start()

    def _run(self, made: Made | Tables) -> None:
        try:
            if isinstance(made, Tables):
                self._tables(made)
            else:
                self._made(made)
        except BaseException as error:  # noqa: BLE001 - a job's end is always said
            failure = (f"the document could not be read: {error}", "open it again, or run cad inspect on its file")
            with self.changed:
                if isinstance(made, Tables):
                    made.failure, made.queued = failure, False
                    made.wanted.clear()
                    made.asking.clear()
                else:
                    made.state, made.failure = "failed", failure
        finally:
            with self.changed:
                self.running -= 1
                self._start()
                self.changed.notify_all()

    def _made(self, made: Made) -> None:
        def told(frame: dict[str, Any]) -> None:
            with self.changed:
                if "keys" in frame:
                    made.keys = frozenset(str(key) for key in frame["keys"])
                    made.claimed = {str(key): str(by) for key, by in (frame.get("claimed") or {}).items()}
                self.changed.notify_all()

        try:
            said = _type(made.path).make(document_types.Source(made.path, made.version), self.what, self.asking, told)
        except document_types.Refused as refused:
            with self.changed:
                made.state, made.failure = "failed", (refused.error, refused.hint, refused.code, refused.integration)
                made.until = None if refused.again is None else self.clock() + refused.again
            return
        with self.changed:
            if said.stale:
                made.state = "stale"
                return
            made.keys, made.claimed = said.keys, said.claimed
            made.state = "done"

    def _tables(self, tables: Tables) -> None:
        """The pieces of ``tables`` wanted, asked of the reader together a kind (its type's ``make_asked``), and
        again while more are wanted meanwhile."""
        def told(_frame: dict[str, Any]) -> None:
            with self.changed:
                self.changed.notify_all()

        while True:
            with self.changed:
                if not tables.wanted:
                    tables.queued = False
                    return
                tables.asking, tables.wanted = set(tables.wanted), set()
                asking = sorted(tables.asking)
            failure = None
            source = document_types.Source(tables.path, tables.version)
            try:
                for kind in dict.fromkeys(kind for kind, _ident in asking):
                    _type(tables.path).make_asked(source, kind, [ident for each, ident in asking if each == kind],
                                                  self.asking, told)
            except document_types.Refused as refused:
                failure = (refused.error, refused.hint, refused.code, refused.integration)
            with self.changed:
                if failure is not None:
                    tables.failure, tables.queued = failure, False
                    tables.wanted.clear()
                    tables.asking.clear()
                    return
                tables.done |= tables.asking
                tables.asking = set()
                self.changed.notify_all()


def _type(path: Path) -> document_types.Type:
    """The type of the document at ``path``, whose pieces a job makes; a ``ValueError`` for a file of none."""
    return document_types.of(file_kind(path))


class Asked:
    """What one read asks of the document at ``path``, the page holding its ``version`` (the file's ``ids.stamp``):
    whether a piece the store lacks is being made (``later``: the job begun where none is) or is none. Of a version
    the file is no longer in (``current`` another) nothing is made."""

    def __init__(self, maker: Maker, path: Path, version: str, current: str | None) -> None:
        self.maker, self.path, self.version = maker, path, version
        self.fresh = version == current
        self.made = maker.find(path, version) if self.fresh else None

    @property
    def claimed(self) -> dict[str, str]:
        """What the mesh of each key a file's claims made of several geometries is kept by, once the job knows."""
        return self.made.claimed if self.made is not None else {}

    @property
    def making(self) -> bool:
        return self.made is not None and self.made.under_way

    def later(self, kind: str, ident: str) -> bool:
        """Whether piece ``ident`` of ``kind``, which the store lacks, is being made for this version: one its type
        says a job makes of it (``Type.later``: a structure, or a DXF's drawing, by the name its file's version and
        stem give it; a part's mesh or its element table at cad's tessellation, of a part the version holds), the
        job begun where none was. A version that cannot be read is ``Unmade``."""
        if not self.fresh:
            return False
        try:
            type_ = _type(self.path)
        except ValueError:  # a file of no type: nothing is made of it
            return False
        source = document_types.Source(self.path, self.version)
        if not type_.later(source, None, kind, ident):
            return False
        if self.made is None:
            self.made = self.maker.make(self.path, self.version)
        made = self.made
        if made.state == "failed":
            assert made.failure is not None
            made.answered = True
            raise Unmade(*made.failure)
        if made.state == "stale" or not type_.later(source, made.said, kind, ident):
            return False
        if any(each.kind == kind and each.asked for each in type_.artifacts()):
            # Made at its first asking, once the version's parts are known: the job that makes what the page draws
            # says them, and was begun here where none was.
            return self.maker.table(self.path, self.version, kind, ident)
        return made.under_way or self.maker.again(made)


def ask(path: Path, request: dict[str, Any],
        on_progress: Callable[[dict[str, Any]], None]) -> tuple[dict[str, Any], bytes] | None:
    """``request`` asked of the reader of the document at ``path`` (``readers.ask``), else, where none can be had,
    of a process of its own that reads the file once (``once``): its answer and the bytes after it, each progress
    frame given to ``on_progress`` first."""
    from cad._engine import readers

    if _halted.is_set():
        return _stopping()
    found = readers.ask(path, request, on_progress) if path.suffix.lower() in readers.DOCUMENTS else None
    return found if found is not None else once(path, request, on_progress)


def _stopping() -> tuple[dict[str, Any], bytes]:
    return {"failed": "the viewer is stopping: nothing is read for it now", "code": "error"}, b""


def once(path: Path, request: dict[str, Any],
         on_progress: Callable[[dict[str, Any]], None]) -> tuple[dict[str, Any], bytes]:
    """``request`` answered by a process of its own that reads the document at ``path`` once and goes
    (``python -P -m cad._engine.reading --once PATH``, in a reader's Python and environment): its answer and the
    bytes after it; where it ended before it answered, a failure (``code`` ``error``) in its last words."""
    from cad._engine import frames, readers

    python, _prefix, env = readers.interpreter()
    with tempfile.TemporaryFile() as said:
        with _running_lock:
            if _halted.is_set():
                return _stopping()
            process = subprocess.Popen([python, "-P", "-m", "cad._engine.reading", "--once", str(path)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=said, env=env,
                                       cwd=tempfile.gettempdir())
            _running.add(process)
        try:
            assert process.stdin is not None and process.stdout is not None
            frames.write(process.stdin, request)
            process.stdin.close()
            while True:
                found = frames.read(process.stdout)
                if found is None:
                    break
                message, data = found
                if "progress" in message:
                    on_progress(message["progress"] or {})
                    continue
                return message, data
        except (OSError, EOFError, ValueError):
            pass
        finally:
            if process.stdout is not None:
                process.stdout.close()
            if process.poll() is None:
                process.kill()
            process.wait()
            with _running_lock:
                _running.discard(process)
        said.seek(0)
        last = said.read().decode("utf-8", "replace").strip().splitlines()[-1:] or [f"it exited {process.returncode}"]
    return {"failed": f"the document's reader went before it answered: {last[0]}", "code": "error"}, b""
