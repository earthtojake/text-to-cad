"""A document's reader, at its door: ``python -P -m cad._engine.reading --serve KEY PATH``, started by
``cad._engine.readers`` (which says who asks it, and when); or, for one request where no reader can be had,
``--once PATH`` (``once``: of a DXF, which no reader holds, its drawing, ``drawn``; of a mesh file, which none holds
either, the file as another mesh kind, ``converted``; of either, or a robot, its picture, ``pictured``). One process
per document file --
an ``.xbf`` or a STEP --,
holding it for reading (``cad._engine.holding``: ``render.kept.Kept``, libcad alone: no kernel is loaded here) between
its versions, in the record as a script's worker is (``cad._engine.record``, its ``READERS``): its entry's lock taken
for its life, its door open in its folder, its ``record.json`` written once and its ``state.json`` as it changes.

**A request** is one frame, answered as a worker answers (``frames``): a ``progress`` frame per stage, then one
``done`` or ``failed``. ``snapshot``, ``inspect``, ``export``, ``pieces`` and ``kernel`` are the reads of the document it holds
(``holding.READS``, which says what each asks and answers; ``kernel`` a job of the document's kernel work, run by
its one kernel process, ``kernel_child``: in the kernel's environment, started on the first such request and kept
until it is idle); ``state`` and ``retire`` are answered at once. Requests that read run one at
a time, each after the file is looked at (``Kept.update``: its state, its bytes' digest only where that changed, and
only the parts whose geometry keys are new meshed). What the reader cannot read is ``failed`` with ``code``
``refused`` (and the refusal's ``part``); what it hits otherwise, ``code`` ``error`` (``holding.failed``). A request
that comes while it goes is ``failed`` with ``code`` ``retiring``.

**A version handed to it** (``lacking``, ``parts``, ``take``): what a script's worker sends once its run is answered,
of the file its build wrote (``cad._engine.giving``). Each is answered on its connection's own thread, never queued
behind a read, and each is of one state of the file (``version``, its ``ids.stamp``), refused ``stale`` once the file
is in another:

- ``{"op": "lacking", "version", "rule", "keys"}``: which of the version's parts (their geometry keys, ``rule``
  ``canonical``) libcad does not keep here (``cad._libcad.parts_lacking``), ``{"done": {"lacking": [...], "holds":
  false}}``; or ``{"done": {"holds": true}}`` where it holds that version already. Before it answers, either way, the
  parts of the version it holds are given to libcad where they were not (a version read from its file holds its
  parts' bytes alone), so what it lacks of this version or the next is what changed. Holding nothing yet, it reads
  the file, which is that version.
- ``{"op": "parts", "version", "parts": [[key, size], ...]}`` and the parts' bytes end to end: each given to libcad
  (``part_give``, any bytes of the part), ``{"done": {"given": n}}``; a part whose bytes make another key than the one
  named is refused ``key``.
- ``{"op": "take", "version", "closure", "description": size, "parts": [[key, size], ...]}`` and the description's
  JSON, then the parts: the parts given, the document opened of the description (``cad._libcad.open_parts``), then,
  where the file is still that version, held (``Kept.take``) as the file's version, ``{"done": {"taken": true,
  "parts", "given", "openMs"}}``. libcad keeps the parts of that version and the one before, and lets go of the rest.

A refusal says its ``code``: ``stale``, ``no_libcad`` (libcad does not load here), ``key``, ``rule`` (a key rule this
reader does not take), ``retiring``, ``busy`` (a read under way here that does not end within ``BUSY_SECONDS``: a
version is taken, and a reader holding nothing reads its file, only between two reads, and a long read holds no
hand-off) or ``refused`` (libcad's line for a description or a part it will not take). A
connection that ends before its ``take`` leaves the version held as it was. **A read asked while a version is
handed** finds the file in a state it does not hold (``await_coming``). Where that state is the one coming over a
connection, lacking at most half its parts, or the one a live script's worker says it hands this reader (its state's
``handing``, written before its run is answered, by file the version, the reader's key and when it said so, dropped
once handed: ``giving.promised``), the read waits for it and is answered from it: while the file stays in that state,
the connection or the worker lives (its lock held), a promise with nothing of it here yet is no older than
``PROMISE_SECONDS``, and the hand-off does something at least every ``STALL_SECONDS``.
Otherwise -- the hand-off refused, dropped or failed, its worker gone, the file another version, a reader holding
nothing -- it reads the file (its state ``awaiting`` while it waits). A read never answers a version other than the
file's. Its
state says how it holds its version
(``held``: ``parts`` or ``file``), the versions it took (``taken``), the parts it was given (``given``) and how often
it read its file (``filesRead``).

**Idle**: ``RELEASE_SECONDS`` after its last request or the last version it took, what its stills allocated is given
back (``Holding.idle``: the renderer's frame samples and the process's light, the parts its facts opened, and the
heap's free pages on Linux, the version before's among them); ``KERNEL_IDLE_SECONDS`` after its kernel process's last job (or its own idle, where that is shorter), that
process is ended; ``IDLE_SECONDS`` after its last request (``CAD_READER_IDLE_SECONDS``), with no
lease watching it, it exits. It goes too as a worker goes (``worker.goes``): asked to (``retire``, ``cad stop``,
cad's update), marked by an admission past the readers' cap, its record gone, or holding more than three quarters of
its memory ceiling once a read or a version it took is done (``worker.near_ceiling``), so the next reader starts with
room; and past the memory ceiling while it reads or takes a version, ended by its watchdog (``watchdog``, which watches
it from outside: a read in native code holds the interpreter), or, where none watches, exiting ``OVER_MEMORY``
(``worker.watch_ceiling``). No other reader's memory is read.
It never takes the lock the ``cad`` commands hold.
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from cad._engine import record, watchdog
from cad._engine.holding import READS, RELEASE_SECONDS, Holding
from cad._engine.worker import Serving

# Its kernel process's last job this long ago (or the reader's own idle, where that is shorter), the process is ended:
# kept warm across a person's edit, run and look between two checks, its memory given back after.
KERNEL_IDLE_SECONDS = 300.0
# Idle this long and unwatched, a reader exits: ``CAD_READER_IDLE_SECONDS`` where its start's environment sets it.
IDLE_SECONDS = 20 * 60.0
IDLE_VARIABLE = "CAD_READER_IDLE_SECONDS"
# How often an idle reader looks at its memory and its idleness.
TEND_SECONDS = 1.0
# Its exit past its memory ceiling.
OVER_MEMORY = 70
RETIRING = "retiring"
# A read waiting for a version handed to it stops waiting, and reads the file, where the hand-off has done nothing this
# long: no frame of it answered or under way here (a worker stuck, never one at work, whose state says it hands it).
STALL_SECONDS = 60.0
# A version a live worker says it hands this reader (its state's ``handing``) is waited for while it said so this
# recently, or a frame of a hand-off is under way here: the worker begins each file's hand-off on a thread of that
# file's own as it answers its run (``giving.Giver``), and its first frame comes within the door's greeting, so a
# promise older than this with nothing of it here is a worker that does not hand it now (stopped, or held): the read
# reads the file.
PROMISE_SECONDS = 10.0
# A version handed waits this long at most for the read under way here to end before it is taken (``take``), or, the
# reader holding nothing, before the file is read for it (``lacking``): past it the hand-off is refused ``busy``, and
# the read after reads the file. A read that runs long -- a check, minutes -- holds no hand-off.
BUSY_SECONDS = 10.0
# How often a read waiting for a version a worker says it hands looks at the record and the file again; any frame of
# the hand-off wakes it at once.
LOOK_SECONDS = 0.1
# The key rule a version is handed by: libcad's canonical one.
RULE = "canonical"
# The requests that hand it a version (the module docstring).
HANDED = ("lacking", "parts", "take")


class Refusal(Exception):
    """A hand-off refused, with its ``code`` (the module docstring)."""

    def __init__(self, text: str, code: str) -> None:
        super().__init__(text)
        self.code = code


class Coming:
    """A version being handed to the reader over one connection: its state, how many of its parts it lacked and
    how many it names, and when its last frame came."""

    def __init__(self, version: str, lacking: int, total: int) -> None:
        self.version, self.lacking, self.total = version, lacking, total
        self.last = time.monotonic()


class Reading:
    """A document's reader, serving its requests at its door (the module docstring)."""

    # Its state written and read, as a worker's is.
    set = Serving.set
    snapshot = Serving.snapshot
    # Whether a read runs, and whether a version handed to it is given or opened: each change said to its watchdog.
    busy = watchdog.Watched()
    taking = watchdog.Watched()

    def __init__(self, held: Any, key: str, path: str) -> None:
        from cad._engine.previous import version
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.serve import MeshCache
        from cad._engine.worker import idle_seconds, memory_ceiling_mb

        self.held, self.key, self.path = held, key, Path(path)
        self.folder: Path = held.entry.folder
        self.release = version()
        self.lock = threading.Lock()  # its state
        self.serial = threading.Lock()  # one request that reads at a time
        self.retiring = threading.Event()
        self.idle = idle_seconds(IDLE_VARIABLE, IDLE_SECONDS)
        # The memory ceiling its reads are held to (``worker.watch_ceiling``), of the environment it started in, and its
        # watchdog, which holds it to it from outside (``watchdog``), started as its door opens (``serve``).
        self.ceiling = memory_ceiling_mb()
        self.watch = watchdog.Watch(self.folder, self.ceiling, "reader")
        # What it holds: its one document, and its kernel process, none until a kernel request needs it.
        self.holding = Holding(self.retiring.set)
        self.kept = self.holding.hold(str(self.path), Kept(self.path, parts=Parts(), meshes=MeshCache(), prune=True,
                                                           open_document=True))
        self.child = self.holding.child
        self.busy = False
        self.taking = False  # a version handed to it is given or opened (``take``): the ceiling watches it too
        self.released = True
        self.door: Any = None
        # The version handed to it now, if any (``Coming``), the frames of a hand-off it answers now (``handling``) and
        # how often either changed (``changes``), under ``arrived``, which wakes the reads waiting on them.
        self.coming: Coming | None = None
        self.handling = 0
        self.changes = 0
        self.arrived = threading.Condition()
        self.pooled: set[str] = set()  # the parts given to libcad here and not let go of since, by key
        self.state: dict[str, Any] = {"state": "idle", "lastUsed": time.time(), "rssMb": None, "path": str(self.path),
                                      "version": None, "parts": None, "requests": 0, "released": True,
                                      "overMemory": False, "kernelMb": None, "held": None, "taken": 0, "given": 0,
                                      "filesRead": 0}
        self.written = 0.0

    # --- the door ------------------------------------------------------------------------------------------

    def connection(self, reader: Any, writer: Any) -> None:
        """One connection: its requests read and answered in turn (``request``). One that ends with a version
        coming over it that was not taken forgets it (``dropped``)."""
        from cad._engine import frames

        sending = threading.Lock()
        mine: dict[str, Any] = {}

        def send(message: dict[str, Any], payload: bytes = b"") -> None:
            with sending:
                try:
                    frames.write(writer, message, payload)
                except (OSError, ValueError):
                    pass  # the caller went

        try:
            while True:
                try:
                    found = frames.read(reader)
                except (OSError, EOFError, ValueError):
                    return
                if found is None:
                    return
                request, payload = found
                self.request(request, payload, send, mine)
        finally:
            self.dropped(mine.get("coming"))

    def request(self, request: dict[str, Any], payload: bytes, send: Callable[..., None],
                mine: dict[str, Any] | None = None) -> None:
        op = request.get("op")
        if op in HANDED:
            self.handed(op, request, payload, send, {} if mine is None else mine)
            return
        if op == "state":
            send({"done": self.snapshot()})
            return
        if op == "retire":
            send({"done": {}})
            self.retire()
            return
        if op not in READS:
            send({"failed": f"unknown request {op!r}"})
            return
        self.await_coming()
        with self.serial:
            if self.retiring.is_set():
                send({"failed": "the reader is retiring", "code": RETIRING})
                return
            self.busy = True
            self.set(state="reading", lastUsed=time.time())
            try:
                answer, data = self.holding.answer(str(self.path), request, payload, send)
            finally:
                self.busy = False
                self.released = False
            self.set(state=RETIRING if self.retiring.is_set() else "idle", lastUsed=time.time(),
                     version=self.kept.version, parts=len(self.kept.shapes), released=False,
                     requests=self.state["requests"] + 1, held=self.kept.held_from, filesRead=self.kept.files_read)
            send(answer, data)

    # --- a version handed to it -----------------------------------------------------------------------------

    def handed(self, op: str, request: dict[str, Any], payload: bytes, send: Callable[..., None],
               mine: dict[str, Any]) -> None:
        """``lacking``, ``parts`` or ``take`` (the module docstring), answered here, on the connection's thread."""
        import cad._libcad

        self._progressed(mine, 1)
        try:
            if self.retiring.is_set():
                raise Refusal("the reader is retiring", RETIRING)
            why = cad._libcad.unavailable()
            if why is not None:
                raise Refusal(f"libcad does not load here: {why}", "no_libcad")
            if self.path.suffix.lower() != ".xbf":
                raise Refusal("only an .xbf is handed to its reader", "refused")
            version = str(request.get("version"))
            if self._stamp() != version:
                raise Refusal(f"{self.path.name} is not in the state handed", "stale")
            if op == "lacking":
                send({"done": self._lacking(request, version, mine)})
            elif op == "parts":
                self._touch(mine, version)
                send({"done": {"given": self._give(request.get("parts") or [], payload)}})
            else:
                send({"done": self._take(request, payload, version, mine)})
        except Refusal as refused:
            if refused.code != "retiring":
                self.dropped(mine.pop("coming", None))
            send({"failed": str(refused), "code": refused.code})
        except cad._libcad.Refused as refused:
            self.dropped(mine.pop("coming", None))
            send({"failed": str(refused), "code": "refused"})
        except BaseException as error:  # noqa: BLE001 - every request is answered
            self.dropped(mine.pop("coming", None))
            send({"failed": f"{type(error).__name__}: {error}", "code": "error"})
        finally:
            self.taking = False
            self._progressed(mine, -1)

    def _progressed(self, mine: dict[str, Any], handling: int) -> None:
        """A frame of a hand-off begun (``handling`` 1) or answered (-1): the version coming over the connection,
        where there is one, heard from now, and the reads waiting on it woken."""
        with self.arrived:
            self.handling += handling
            coming = mine.get("coming")
            if coming is not None:
                coming.last = time.monotonic()
            self.changes += 1
            self.arrived.notify_all()

    @contextlib.contextmanager
    def _unless_busy(self) -> Iterator[None]:
        """``serial`` held for a version handed, where the read under way ends within ``BUSY_SECONDS``; else the
        hand-off refused ``busy``."""
        if not self.serial.acquire(timeout=BUSY_SECONDS):
            raise Refusal("the reader is busy with a read: the read after it reads the file", "busy")
        try:
            yield
        finally:
            self.serial.release()

    def _stamp(self) -> str | None:
        from cad._engine.ids import stamp

        try:
            return stamp(self.path.stat())
        except OSError:
            return None

    def _lacking(self, request: dict[str, Any], version: str, mine: dict[str, Any]) -> dict[str, Any]:
        """What of version ``version`` libcad lacks here (the module docstring); a reader holding nothing reads the
        file first, which is that version."""
        import cad._libcad

        if request.get("rule") != RULE:
            raise Refusal(f"a version is handed by the {RULE} key rule here, not {request.get('rule')!r}", "rule")
        keys = list(dict.fromkeys(str(key) for key in request.get("keys") or []))
        if self.kept.version is None:
            with self._unless_busy():
                self.kept.read()
                self.set(version=self.kept.version, parts=len(self.kept.shapes), held=self.kept.held_from,
                         filesRead=self.kept.files_read, lastUsed=time.time())
        holds = self.kept.version == version
        if not holds:
            self.taking = True
        # Given even where it holds the version (a reader just started, which read it): the next version handed
        # finds them kept, and pays for none of them.
        shapes = self.kept.shapes  # replaced, never changed, by a new version: read as it is now
        for key in list(shapes):
            if key in self.pooled:
                continue
            try:
                shape = shapes[key]
            except KeyError:
                break  # that version let go of meanwhile (``kept.Shapes``): the next is given at the next ``lacking``
            cad._libcad.part_give(shape, canonical=True)
            self.pooled.add(key)  # a key a file's claims made is no part's: never given again
        if holds:
            return {"holds": True}
        lacking = cad._libcad.parts_lacking(keys, canonical=True)
        coming = Coming(version, len(lacking), len(keys))
        self.dropped(mine.get("coming"), prune=False)
        mine["coming"] = coming
        with self.arrived:
            self.coming = coming
            self.changes += 1
            self.arrived.notify_all()
        return {"lacking": lacking, "holds": False}

    def _touch(self, mine: dict[str, Any], version: str) -> None:
        coming = mine.get("coming")
        if coming is None or coming.version != version:
            raise Refusal("no version of that state is being handed on this connection", "stale")
        coming.last = time.monotonic()

    def _give(self, parts: list[Any], payload: bytes) -> int:
        """Each of ``parts`` (``[key, size]``, their bytes end to end in ``payload``) given to libcad, held to the key
        named (``key``)."""
        import cad._libcad

        self.taking = True
        at = 0
        for key, size in parts:
            key, size = str(key), int(size)
            data = payload[at:at + size]
            if len(data) != size:
                raise Refusal("the parts' bytes end before their sizes do", "refused")
            at += size
            if cad._libcad.part_give(data, canonical=True) != key:
                raise Refusal(f"a part's bytes make another key than {key}", "key")
            self.pooled.add(key)
        with self.lock:
            self.state["given"] += len(parts)
        return len(parts)

    def _take(self, request: dict[str, Any], payload: bytes, version: str, mine: dict[str, Any]) -> dict[str, Any]:
        """The version handed held from now on, where the file is still in its state (the module docstring)."""
        import cad._libcad

        self._touch(mine, version)
        size = int(request.get("description") or 0)
        description, parts = payload[:size], payload[size:]
        given = self._give(request.get("parts") or [], parts)
        if self.kept.version == version:
            self.dropped(mine.pop("coming", None), prune=False)
            return {"taken": False, "holds": True, "given": given}
        clock = time.perf_counter()
        document = cad._libcad.open_parts(description)
        opened = round((time.perf_counter() - clock) * 1000)
        try:
            with self._unless_busy():
                if self.retiring.is_set():
                    raise Refusal("the reader is retiring", RETIRING)
                if self._stamp() != version:
                    raise Refusal(f"{self.path.name} is not in the state handed", "stale")
                before = set(self.kept.shapes)
                closure = request.get("closure")
                taken, document = self.kept.take(document, version, closure if isinstance(closure, str) else None), None
        finally:
            if document is not None:
                document.close()
        keeping = before | set(self.kept.shapes)
        cad._libcad.parts_keep(sorted(keeping), canonical=True)
        self.pooled &= keeping
        mine.pop("coming", None)
        with self.arrived:
            if self.coming is not None and self.coming.version == version:
                self.coming = None
            self.changes += 1
            self.arrived.notify_all()
        # What the version before held, and what opening this one allocated, is let go of: given back to the system
        # once it is idle (``tend``), as after a read.
        self.released = False
        self.set(lastUsed=time.time(), version=self.kept.version, parts=len(self.kept.shapes), held="parts",
                 taken=self.state["taken"] + 1, released=False)
        return {"taken": True, "parts": len(self.kept.shapes), "given": given, "openMs": opened,
                "takeMs": taken.get("readMs")}

    def dropped(self, coming: Coming | None, prune: bool = True) -> None:
        """A version that was coming and will not: forgotten, the reads waiting on it woken, and (``prune``) every part
        given for it let go of, libcad keeping the parts of the version held."""
        if coming is None:
            return
        with self.arrived:
            if self.coming is coming:
                self.coming = None
            self.changes += 1
            self.arrived.notify_all()
        if prune:
            import cad._libcad

            keeping = set(self.kept.shapes) & self.pooled
            cad._libcad.parts_keep(sorted(keeping), canonical=True)
            self.pooled = keeping

    def await_coming(self) -> None:
        """A read waits for the version of its file being handed, or about to be (the module docstring): while the
        file is in that version's state and the reader holds another, and either it comes over a connection now,
        lacking at most half its parts, or a live script's worker says it hands it here (``promised``) and said so
        within ``PROMISE_SECONDS`` or a frame of a hand-off is under way here; never past ``STALL_SECONDS`` with
        nothing of the hand-off done. Else, or once it is taken, dropped or refused, it goes on at once: the read
        reads what the file is."""
        began = time.monotonic()
        awaiting = False
        while True:
            held, version = self.kept.version, self._stamp()
            if self.retiring.is_set() or held is None or version is None or version == held:
                return
            with self.arrived:
                coming, handling, seen = self.coming, self.handling, self.changes
            if coming is not None and coming.version == version:
                if 2 * coming.lacking > coming.total:
                    return
                since = coming.last
            elif (said := self.promised(version)) is not None:
                if not handling and said > PROMISE_SECONDS:
                    return  # said a while ago, and nothing of it here: the worker does not hand it now
                since = began
            else:
                return
            if not handling and time.monotonic() - since > STALL_SECONDS:
                return
            if not awaiting:
                awaiting = True
                self.set(state="awaiting")
            with self.arrived:
                if self.changes == seen:
                    self.arrived.wait(LOOK_SECONDS)

    def promised(self, version: str) -> float | None:
        """How long ago a live script's worker said it hands version ``version`` of the file to this reader, in
        seconds: its state's ``handing`` names it, for this reader's key, with when it said so (``giving.promised``:
        ``since``, 0 where it says no time), and its lock is held (``record.alive``). None where none says so."""
        for seen in record.alive(kind=record.WORKERS):
            handing = seen.state.get("handing")
            for said in (handing.values() if isinstance(handing, dict) else ()):
                if isinstance(said, dict) and said.get("version") == version and said.get("reader") == self.key:
                    since = said.get("since")
                    if not isinstance(since, (int, float)) or isinstance(since, bool):
                        return 0.0
                    return max(0.0, time.time() - since)
        return None

    def watching(self) -> None:
        """What its watchdog watches, said to it (``watchdog.Watch.tell``): its memory while it reads or takes a
        version."""
        self.watch.tell(watched=bool(self.busy or self.taking))

    def retire(self) -> None:
        """Asked to go: no request taken from now on, the door closed; it goes once the request it reads is done."""
        if self.retiring.is_set():
            return
        self.retiring.set()
        self.set(state=RETIRING)
        if self.door is not None:
            self.door.close()

    # --- idle --------------------------------------------------------------------------------------------------

    def tend(self) -> bool:
        """An idle reader's look around, every ``TEND_SECONDS``: its kernel process's memory written (``kernelMb``);
        what its stills allocated given back once it has been idle ``RELEASE_SECONDS``; its kernel process once its
        last job was ``KERNEL_IDLE_SECONDS`` ago (its own idle, where that is shorter); whether it goes now
        (``worker.goes``)."""
        from cad._engine.worker import goes

        kernel = self.child.resident()
        old = self.snapshot().get("kernelMb")
        if (kernel is None) != (old is None) or (kernel is not None and abs(kernel - old) >= 1):
            self.set(kernelMb=None if kernel is None else round(kernel))
        if self.child.process is not None and time.monotonic() - self.child.used >= min(KERNEL_IDLE_SECONDS, self.idle):
            with self.serial:
                if not self.busy:
                    self.end_kernel()
        if not self.released and time.time() - float(self.snapshot().get("lastUsed") or 0) >= RELEASE_SECONDS:
            with self.serial:
                if not self.busy:
                    self.holding.idle()
                    _trimmed()
                    self.released = True
            self.set(released=True)
        return goes(self)

    def end_kernel(self) -> None:
        """Its kernel process ended, where it has one, its state saying so first (``kernelMb``)."""
        if self.child.process is not None:
            self.set(kernelMb=None)
            self.child.end()

    def leave(self) -> None:
        """Gone: no request taken, the one it reads finished, its watchdog ended, and its entry let go (its folder
        removed). Its state is written under ``self.lock``, held while the folder goes: a write in flight lands first
        and is removed with it, and one after finds no folder (``set`` passes over that), so nothing is left either
        way."""
        self.retire()
        with self.serial:
            self.child.end()  # its kernel process first: on Windows it holds the reader's log open
            self.watch.end()
            record.let_go_of_output()
            with self.lock:
                self.held.let_go()


def _trimmed() -> None:
    """What the process's heap holds free given back to the system where its allocator keeps it (glibc's
    ``malloc_trim``): the stills' Python objects and the renderer's light leave pages the allocator keeps otherwise."""
    import gc

    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            import ctypes

            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass


def serve(key: str, path: str) -> int:
    """``python -P -m cad._engine.reading --serve KEY PATH``: the reader of the record's entry ``KEY`` for the file
    ``PATH`` (the module docstring). It takes its entry (``record.claim``: another holding it that is not on its way
    out, exits 0), opens its door, and serves until it goes."""
    os.environ["CAD_ENGINE_READER"] = "1"
    from cad._engine import door
    from cad._engine.worker import _neutral_folder, watch_ceiling
    from cad._engine.workers import own

    held = record.claim(key, record.READERS)
    if held is None:
        return 0  # another start took it: that one answers
    record.keep_output(held.entry.folder)
    reading = Reading(held, key, path)
    try:
        os.chdir(_neutral_folder())
    except OSError:
        pass
    held.write(record.RECORD, {"format": "cad reader/1", **own(), "path": path, "python": sys.executable,
                               "prefix": sys.prefix, "release": reading.release,
                               "channel": "loopback" if door.LOOPBACK else "fifo", "started": time.time(),
                               "key": key})
    reading.set()
    try:
        reading.door = door.open_at(reading.folder, reading.connection, release=reading.release)
    except OSError as error:
        # Its entry left as a dead one's, its log with it, which says why to the caller that waits; the next sweep
        # removes it.
        print(f"cad: the reader's door could not open: {error}", file=sys.stderr, flush=True)
        return 1

    reading.set(watchdog=reading.watch.start(_neutral_folder()))  # held to its ceiling from outside from here

    def stop(used: float, ceiling: float) -> None:
        print(f"cad: the reader passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
              "CAD_WORKER_CEILING_MB): it stops", file=sys.stderr, flush=True)
        reading.set(overMemory=True, ceilingPassed={"member": "reader", "used": round(used), "ceiling": round(ceiling)})
        os._exit(OVER_MEMORY)

    threading.Thread(target=watch_ceiling, args=(lambda: reading.watch.watched, stop, reading.ceiling, reading.watch),
                     name="cad-ceiling", daemon=True).start()
    while not reading.retiring.wait(TEND_SECONDS):
        if reading.tend():
            break
    reading.leave()
    sys.stderr.flush()
    os._exit(0)


def drawn(path: str, request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """``drawing`` (``{"version"}``) of the DXF at ``path``: its drawing as libcad draws it (``cad_drawing``: its
    modelspace flattened, JSON), kept where a reader keeps its parts by the name a page asks for it by
    (``giving.kept_drawing``), as ``holding``'s ``pieces`` keeps a document's structure. Of the file's ``version``
    alone: where the file is another now, nothing is drawn and the answer says so (``{"done": {"stale": true,
    "version"}}``); a file libcad does not read as a DXF is refused in its words."""
    import cad._libcad
    from cad._engine.atomic_replace import open_read
    from cad._engine.giving import kept_drawing
    from cad._engine.ids import drawing_id
    from cad._engine.ids import stamp
    from cad._engine.render.kept import Parts

    with open_read(Path(path)) as handle:
        version = stamp(os.fstat(handle.fileno()))
        if version != str(request.get("version") or ""):
            return {"done": {"stale": True, "version": version}}, b""
        data = handle.read()
    try:
        with cad._libcad.open(data, format="dxf") as drawing:
            payload = drawing.drawing()
    except cad._libcad.Refused as error:
        return {"failed": f"cannot read {Path(path).name}: {error}", "code": "refused"}, b""
    Parts().put(kept_drawing(drawing_id(path, version)), payload, {})
    return {"done": {"version": version, "keys": [], "claimed": {}}}, b""


def converted(path: str, request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """``export`` (``{"destinations"}``) of the mesh file (an STL, a 3MF, a GLB) at ``path``: the file written as each
    destination's mesh kind as ``cad export`` writes it (``cad._libcad.convert``, no document opened and no kernel
    used), answered as a reader answers an export (``holding``'s ``export``): each one's row (``kind``, ``seconds``,
    ``told``, ``length``), the bytes end to end after it. A file libcad will not convert is refused in its words."""
    import cad._libcad
    from cad._engine.export import kind_of

    source = Path(path)
    named = {"threemf": "3mf"}
    data = source.read_bytes()
    rows: list[dict[str, Any]] = []
    made: list[bytes] = []
    for target in request.get("destinations") or []:
        clock = time.perf_counter()
        kind = kind_of(target)
        try:
            written = cad._libcad.convert(data, source.suffix.lower()[1:], named.get(kind, kind), name=source.name)
        except (cad._libcad.Refused, ValueError) as error:
            return {"failed": str(error), "code": "refused"}, b""
        rows.append({"kind": kind, "told": [], "seconds": time.perf_counter() - clock, "length": len(written)})
        made.append(written)
    return {"done": {"rows": rows}}, b"".join(made)


def pictured(path: str, request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """``snapshot`` (``{"stills"}``) of a file no reader holds (a DXF, a mesh file, a robot): each still drawn here
    (``stills.draw_each``), answered as a reader answers a snapshot (``holding``'s): each still's report and length,
    the PNGs' bytes end to end after it. A file the stills will not draw is refused in their words."""
    from cad._engine.formats import FormatError
    from cad._engine.render.stills import draw_each
    from cad._engine.snapshot import SnapshotRefused, Still

    try:
        drawn = draw_each(Path(path), [Still.from_json(each) for each in request.get("stills") or []])
    except (SnapshotRefused, FormatError) as refused:
        return {"failed": str(refused), "code": "refused"}, b""
    return ({"done": {"reports": [report for _data, report in drawn], "lengths": [len(data) for data, _report in drawn]}},
            b"".join(data for data, _report in drawn))


def once(path: str) -> int:
    """``python -P -m cad._engine.reading --once PATH``: one request (a frame on standard input, one of
    ``holding.READS``) answered of the file ``PATH`` on standard output, as a reader answers it at its door, and gone:
    what the viewer service asks where no reader can be had (``cad._viewer.making``). It holds the document as a
    reader does, its parts kept where a reader keeps them; it is in no record and takes no lock. A file no reader
    holds is asked what it alone answers: a DXF its drawing (``drawn``), a mesh file an export (``converted``), and
    each of them and a robot its picture (``pictured``). What libcad says on its standard output goes to its standard
    error, so the frames are its output's alone."""
    os.environ["CAD_ENGINE_READER"] = "1"
    from cad._engine import frames
    from cad._engine.render.kept import Kept, Parts
    from cad._engine.serve import MeshCache

    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        found = frames.read(sys.stdin.buffer)
    except (OSError, EOFError, ValueError):
        found = None
    if found is None:
        return 2
    request, payload = found
    sending = threading.Lock()

    def send(message: dict[str, Any], data: bytes = b"") -> None:
        with sending:
            frames.write(out, message, data)

    meshes = ({"export": converted, "snapshot": pictured}, "a mesh file is asked an export or a picture alone")
    robots = ({"snapshot": pictured}, "a robot is asked its picture alone")
    alone = {".dxf": ({"drawing": drawn, "snapshot": pictured}, "a DXF is asked its drawing or its picture alone"),
             ".stl": meshes, ".3mf": meshes, ".glb": meshes, ".urdf": robots, ".srdf": robots}.get(Path(path).suffix.lower())
    if alone is not None:
        answers, refusal = alone
        answering = answers.get(str(request.get("op")))
        if answering is None:
            answer, data = {"failed": f"{refusal}, not {request.get('op')!r}", "code": "error"}, b""
        else:
            answer, data = answering(path, request)
        send(answer, data)
        out.close()
        return 0
    holding = Holding()
    holding.hold(path, Kept(path, parts=Parts(), meshes=MeshCache(), open_document=True))
    answer, data = holding.answer(path, request, payload, send)
    send(answer, data)
    out.close()
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--serve"] and len(argv) == 3:
        return serve(argv[1], argv[2])
    if argv[:1] == ["--once"] and len(argv) == 2:
        return once(argv[1])
    print("usage: python -P -m cad._engine.reading --serve KEY PATH | --once PATH (a document's reader, started by "
          "cad itself)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
