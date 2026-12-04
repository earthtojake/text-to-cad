"""A document's reader, at its door: ``python -P -m cad._engine.reading --serve KEY PATH``, started by
``cad._engine.readers`` (which says who asks it, and when). One process per document file -- an ``.xbf`` or a STEP --,
holding it for reading (``cad._engine.holding``: ``render.kept.Kept``, libcad alone: no kernel is loaded here) between
its versions, in the record as a script's worker is (``cad._engine.record``, its ``READERS``): its entry's lock taken
for its life, its door open in its folder, its ``record.json`` written once and its ``state.json`` as it changes.

**A request** is one frame, answered as a worker answers (``frames``): a ``progress`` frame per stage, then one
``done`` or ``failed``. ``snapshot``, ``inspect``, ``export`` and ``kernel`` are the reads of the document it holds
(``holding.READS``, which says what each asks and answers; ``kernel`` a job of the document's kernel work, run by
its one kernel process, ``kernel_child``: in the kernel's environment, started on the first such request and kept
until it is idle); ``state`` and ``retire`` are answered at once. Requests that read run one at
a time, each after the file is looked at (``Kept.update``: its state, its bytes' digest only where that changed, and
only the parts whose geometry keys are new meshed). What the reader cannot read is ``failed`` with ``code``
``refused`` (and the refusal's ``part``); what it hits otherwise, ``code`` ``error`` (``holding.failed``). A request
that comes while it goes is ``failed`` with ``code`` ``retiring``.

**The pieces a page reads** (``render.pieces``): ``PIECES_SECONDS`` after its last request, where it read a new
version of an ``.xbf`` since it last wrote them, it writes that version's structure and each new part's groups from
the document it holds open, by the names a page asks the viewer service's store for them by, so a page that opens
the file derives neither. Never on a read's way to its answer: it begins only with no request come, asks before
each part whether one has, and stops there if so, the rest written from its next look around.

**Idle**: ``RELEASE_SECONDS`` after its last request, what its stills allocated is given back (``Holding.idle``: the
renderer's frame samples and the process's light, the parts its facts opened, and the heap's free pages on
Linux); ``KERNEL_IDLE_SECONDS`` after its kernel process's last job (or its own idle, where that is shorter), that
process is ended; ``IDLE_SECONDS`` after its last request (``CAD_READER_IDLE_SECONDS``), with no
lease watching it, it exits. It goes too as a worker goes (``worker.goes``): asked to (``retire``, ``cad stop``,
cad's update), marked by an admission past the readers' cap, its record gone, or first in the memory rule's order
among the readers; and past the memory ceiling while it reads (``worker.watch_ceiling``), exiting ``OVER_MEMORY``.
It never takes the lock the ``cad`` commands hold.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from cad._engine import record
from cad._engine.holding import READS, RELEASE_SECONDS, Holding
from cad._engine.worker import Serving

# Its kernel process's last job this long ago (or the reader's own idle, where that is shorter), the process is ended:
# kept warm across a person's edit, run and look between two checks, its memory given back after.
KERNEL_IDLE_SECONDS = 300.0
# Idle this long and unwatched, a reader exits: ``CAD_READER_IDLE_SECONDS`` where its start's environment sets it.
IDLE_SECONDS = 20 * 60.0
IDLE_VARIABLE = "CAD_READER_IDLE_SECONDS"
# How often an idle reader looks at its memory, the other readers' and its idleness.
TEND_SECONDS = 1.0
# Its last request this long ago, a reader writes the pieces a page reads of the version it holds (``write_pieces``).
PIECES_SECONDS = 0.5
# Its exit past its memory ceiling.
OVER_MEMORY = 70
RETIRING = "retiring"


class Reading:
    """A document's reader, serving its requests at its door (the module docstring)."""

    # Its state written and read, and a connection's requests read and answered in turn, as a worker's are.
    set = Serving.set
    snapshot = Serving.snapshot
    connection = Serving.connection

    def __init__(self, held: Any, key: str, path: str) -> None:
        from cad._engine.previous import version
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.render.pieces import Pieces
        from cad._engine.serve import MeshCache
        from cad._engine.worker import idle_seconds

        self.held, self.key, self.path = held, key, Path(path)
        self.folder: Path = held.entry.folder
        self.release = version()
        self.lock = threading.Lock()  # its state
        self.serial = threading.Lock()  # one request that reads at a time
        self.retiring = threading.Event()
        self.idle = idle_seconds(IDLE_VARIABLE, IDLE_SECONDS)
        # What it holds: its one document, and its kernel process, none until a kernel request needs it.
        self.holding = Holding(self.retiring.set)
        self.kept = self.holding.hold(str(self.path), Kept(self.path, parts=Parts(), meshes=MeshCache(), prune=True,
                                                           open_document=True))
        self.child = self.holding.child
        self.pieces = Pieces(self.kept)  # what a page reads of the version it holds, written when idle
        self.asked = 0  # the requests that read come and not answered yet, under ``self.lock``
        self.busy = False
        self.released = True
        self.door: Any = None
        self.state: dict[str, Any] = {"state": "idle", "lastUsed": time.time(), "rssMb": None, "path": str(self.path),
                                      "version": None, "parts": None, "requests": 0, "released": True,
                                      "overMemory": False, "kernelMb": None, "pieces": None}
        self.written = 0.0

    # --- the door ------------------------------------------------------------------------------------------

    def request(self, request: dict[str, Any], payload: bytes, send: Callable[..., None]) -> None:
        op = request.get("op")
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
        with self.lock:
            self.asked += 1  # said before it waits its turn: what is written when idle stops for it (``write_pieces``)
        try:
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
                         requests=self.state["requests"] + 1)
                send(answer, data)
        finally:
            with self.lock:
                self.asked -= 1

    def retire(self) -> None:
        """Asked to go: no request taken from now on, the door closed; it goes once the request it reads is done."""
        if self.retiring.is_set():
            return
        self.retiring.set()
        self.set(state=RETIRING)
        if self.door is not None:
            self.door.close()

    # --- idle --------------------------------------------------------------------------------------------------

    def tend(self, pressure: Any) -> bool:
        """An idle reader's look around, every ``TEND_SECONDS``: what its stills allocated given back once it has
        been idle ``RELEASE_SECONDS``; its kernel process once its last job was ``KERNEL_IDLE_SECONDS`` ago (its own
        idle, where that is shorter), and first under the memory rule (``shed_kernel``); whether it goes now
        (``worker.goes``); and, first, the pieces a page reads of a version it has not written them of
        (``write_pieces``)."""
        from cad._engine.worker import goes

        self.write_pieces()
        self.shed_kernel(pressure)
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
        return goes(self, pressure, record.READERS)

    def write_pieces(self) -> None:
        """The pieces a page reads of the version it holds written (``render.pieces``: its structure and each new
        part's groups), where it holds one it has not seen to and no request has come for ``PIECES_SECONDS``. It
        is the idle reader's own work, on the thread that looks around, in a read's turn: it begins only where no
        request reads or waits, and before each part it stops for one that has come, which then waits for no more
        than the one piece being made; the rest is written from the next look around. No request's answer waits
        for it otherwise, and it counts as no use of the reader. Its state says the version seen to (``pieces``).
        What it cannot write (a document libcad cannot read the groups of) is left unwritten for that version: a
        piece is kept for speed alone, and the page derives its own."""
        if not self.pieces.due() or self.asked or self.retiring.is_set():
            return
        if time.time() - float(self.snapshot().get("lastUsed") or 0) < PIECES_SECONDS:
            return
        if not self.serial.acquire(blocking=False):
            return
        try:
            self.pieces.write(lambda: not self.asked and not self.retiring.is_set())
        except Exception as error:  # noqa: BLE001 - a piece not written is the page's to derive
            self.pieces.done = self.kept.version
            print(f"cad: the reader wrote no pieces of {self.path.name}: {error}", file=sys.stderr, flush=True)
        finally:
            self.serial.release()
        if self.pieces.done != self.state["pieces"]:
            self.set(pieces=self.pieces.done)

    def shed_kernel(self, pressure: Any) -> None:
        """Its kernel process's memory written to its state (``kernelMb``), and the process ended, idle, where the
        processes of the memory rule hold more than its cap (``record.over``): what a reader's kernel process holds
        goes before any reader is retired (``record.shed_order`` counts it apart)."""
        from cad._engine.worker import rss_cap_mb

        kernel = self.child.resident()
        if kernel is not None and not self.busy:
            cap = rss_cap_mb()
            try:
                under = bool(pressure()) if cap is not None else False
            except Exception:  # noqa: BLE001 - a signal that cannot be read is no pressure
                under = False
            if cap is not None and record.over(record.survey(time.time(), record.READERS), cap, under):
                with self.serial:
                    if not self.busy:
                        self.end_kernel()
                        kernel = None
        old = self.snapshot().get("kernelMb")
        if (kernel is None) != (old is None) or (kernel is not None and abs(kernel - old) >= 1):
            self.set(kernelMb=None if kernel is None else round(kernel))

    def end_kernel(self) -> None:
        """Its kernel process ended, where it has one, its state saying so first (``kernelMb``)."""
        if self.child.process is not None:
            self.set(kernelMb=None)
            self.child.end()

    def leave(self) -> None:
        """Gone: no request taken, the one it reads finished, and its entry let go (its folder removed). Its state
        is written under ``self.lock``, held while the folder goes: a write in flight lands first and is removed
        with it, and one after finds no folder (``set`` passes over that), so nothing is left either way."""
        self.retire()
        with self.serial:
            self.child.end()  # its kernel process first: on Windows it holds the reader's log open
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
    from cad._engine.worker import _neutral_folder, _pressure, watch_ceiling

    held = record.claim(key, record.READERS)
    if held is None:
        return 0  # another start took it: that one answers
    reading = Reading(held, key, path)
    try:
        os.chdir(_neutral_folder())
    except OSError:
        pass
    held.write(record.RECORD, {"format": "cad reader/1", "pid": os.getpid(), "path": path, "python": sys.executable,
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

    def stop(used: float, ceiling: float) -> None:
        print(f"cad: the reader passed the memory ceiling ({used:.0f} MB of {ceiling:.0f} MB, "
              "CAD_WORKER_CEILING_MB): it stops", file=sys.stderr, flush=True)
        reading.set(overMemory=True)
        os._exit(OVER_MEMORY)

    threading.Thread(target=watch_ceiling, args=(lambda: reading.busy, stop), name="cad-ceiling", daemon=True).start()
    pressure = _pressure()
    while not reading.retiring.wait(TEND_SECONDS):
        if reading.tend(pressure):
            break
    reading.leave()
    sys.stderr.flush()
    os._exit(0)


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--serve"] and len(argv) == 3:
        return serve(argv[1], argv[2])
    print("usage: python -P -m cad._engine.reading --serve KEY PATH (a document's reader, started by cad itself)",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
