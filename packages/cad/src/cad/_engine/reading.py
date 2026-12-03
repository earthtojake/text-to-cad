"""A document's reader, at its door: ``python -P -m cad._engine.reading --serve KEY PATH``, started by
``cad._engine.readers`` (which says who asks it, and when). One process per document file -- an ``.xbf`` or a STEP --,
holding it for reading (``render.kept.Kept``, libcad alone: no kernel is loaded here) between its versions, in the
record as a script's worker is (``cad._engine.record``, its ``READERS``): its entry's lock taken for its life, its door
open in its folder, its ``record.json`` written once and its ``state.json`` as it changes.

**A request** is one frame, answered as a worker answers (``frames``): a ``progress`` frame per stage, then one
``done`` or ``failed``. ``snapshot`` (``{"stills": [Still.as_json()...]}``) answers each still's report, and the PNGs'
bytes after it, end to end (``lengths``); ``read`` (``{"route", "version"}``) a read of the document's facts as a
page's is answered (its structure, its parts' volumes and boxes, an element's: ``Server.read``), its status and its
body after it; ``state`` and ``retire`` are answered at once. Requests that read run one at
a time, each after the file is looked at (``Kept.update``: its state, its bytes' digest only where that changed, and
only the parts whose geometry keys are new meshed). What the reader cannot read is ``failed`` with ``code``
``refused`` (and the refusal's ``part``); what it hits otherwise, ``code`` ``error``. A request that comes while it
goes is ``failed`` with ``code`` ``retiring``.

**Idle**: ``RELEASE_SECONDS`` after its last request, what its stills allocated is given back (``Kept.idle``: the
renderer's frame samples and the process's light, the parts its facts opened, and the heap's free pages on
Linux); ``IDLE_SECONDS`` after it (``CAD_READER_IDLE_SECONDS``), with no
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
import traceback
from pathlib import Path
from typing import Any, Callable

from cad._engine import frames, record
from cad._engine.worker import Serving

# Idle this long, a reader gives back what its stills allocated (``Kept.idle``); the next still allocates it again.
RELEASE_SECONDS = 5.0
# Idle this long and unwatched, a reader exits: ``CAD_READER_IDLE_SECONDS`` where its start's environment sets it.
IDLE_SECONDS = 20 * 60.0
IDLE_VARIABLE = "CAD_READER_IDLE_SECONDS"
# How often an idle reader looks at its memory, the other readers' and its idleness.
TEND_SECONDS = 1.0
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
        from cad._engine.serve import MeshCache
        from cad._engine.worker import idle_seconds

        self.held, self.key, self.path = held, key, Path(path)
        self.folder: Path = held.entry.folder
        self.release = version()
        self.lock = threading.Lock()  # its state
        self.serial = threading.Lock()  # one request that reads at a time
        self.retiring = threading.Event()
        self.idle = idle_seconds(IDLE_VARIABLE, IDLE_SECONDS)
        self.kept = Kept(self.path, parts=Parts(), meshes=MeshCache(), prune=True)
        self.busy = False
        self.released = True
        self.door: Any = None
        self.reads: tuple[Any, str] | None = None  # its reader of files and the file's id there (``inspection``)
        self.state: dict[str, Any] = {"state": "idle", "lastUsed": time.time(), "rssMb": None, "path": str(self.path),
                                      "version": None, "parts": None, "requests": 0, "released": True,
                                      "overMemory": False}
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
        with self.serial:
            if self.retiring.is_set():
                send({"failed": "the reader is retiring", "code": RETIRING})
                return
            self.busy = True
            self.set(state="reading", lastUsed=time.time())
            try:
                answer, data = READS[op](self, request, payload, send)
            except BaseException as error:  # noqa: BLE001 - the reader answers every request
                answer, data = failed(error), b""
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    self.retiring.set()
            finally:
                self.busy = False
                self.released = False
            self.set(state=RETIRING if self.retiring.is_set() else "idle", lastUsed=time.time(),
                     version=self.kept.version, parts=len(self.kept.shapes), released=False,
                     requests=self.state["requests"] + 1)
            send(answer, data)

    def retire(self) -> None:
        """Asked to go: no request taken from now on, the door closed; it goes once the request it reads is done."""
        if self.retiring.is_set():
            return
        self.retiring.set()
        self.set(state=RETIRING)
        if self.door is not None:
            self.door.close()

    def inspection(self) -> tuple[Any, str]:
        """Its reader of files (``api.file_reader``), made at its first ``read``, and its file's id there."""
        if self.reads is None:
            from cad._engine.api import file_reader

            server = file_reader()
            self.reads = (server, server.add(self.path))
        return self.reads

    # --- idle --------------------------------------------------------------------------------------------------

    def tend(self, pressure: Any) -> bool:
        """An idle reader's look around, every ``TEND_SECONDS``: what its stills allocated given back once it has been
        idle ``RELEASE_SECONDS``; whether it goes now (``worker.goes``)."""
        from cad._engine.worker import goes

        if not self.released and time.time() - float(self.snapshot().get("lastUsed") or 0) >= RELEASE_SECONDS:
            with self.serial:
                if not self.busy:
                    self.kept.idle()
                    if self.reads is not None:
                        from cad._engine.serve import _let_go_parts

                        _let_go_parts()  # the parts its facts opened: each opened again from its bytes
                    _trimmed()
                    self.released = True
            self.set(released=True)
        return goes(self, pressure, record.READERS)

    def leave(self) -> None:
        """Gone: no request taken, the one it reads finished, and its entry let go (its folder removed)."""
        self.retire()
        with self.serial:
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


def _snapshot(reading: Reading, request: dict[str, Any], _payload: bytes,
              send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``snapshot``: each still asked drawn of the file as it is now (``Kept.update``, then ``Kept.draw``)."""
    from cad._engine.snapshot import Still

    stills = [Still.from_json(each) for each in request.get("stills") or []]
    send({"progress": {"stage": "scene", "detail": reading.path.name}})
    update = reading.kept.update()
    drawn: list[tuple[bytes, dict[str, Any]]] = []
    for index, still in enumerate(stills):
        send({"progress": {"stage": "draw", **({"count": [index, len(stills)]} if len(stills) > 1 else {})}})
        drawn.extend(reading.kept.draw([still]))
    stages = {key: update[key] for key in ("readMs", "keyMs", "meshMs", "sceneMs") if key in update}
    stages.update(meshed=update["meshed"], reused=update["reused"])
    reports = [{**report, "timings": {**stages, **report["timings"]}} for _data, report in drawn]
    return ({"done": {"update": update, "reports": reports, "lengths": [len(data) for data, _report in drawn]}},
            b"".join(data for data, _report in drawn))


def _read(reading: Reading, request: dict[str, Any], _payload: bytes,
          send: Callable[..., None]) -> tuple[dict[str, Any], bytes]:
    """``read`` (``{"route", "version", "counted"}``): a read of the document's (``route`` under ``/api/doc/<id>``:
    its structure, its parts' facts, an element's), answered as this process's reader of files answers it
    (``api.file_reader``, ``Server.read``: the file's state looked at first, read again only where it changed, each
    part's facts measured once by its geometry key): its status, and its body after it. ``counted``: each part's
    facts, as they are measured, a progress frame (``{"counted": [done, total, key]}``)."""
    server, ident = reading.inspection()

    def counted(done: int, total: int, key: str) -> None:
        send({"progress": {"counted": [done, total, key]}})

    status, body = server.read(f"/api/doc/{ident}{request.get('route') or ''}",
                               counted if request.get("counted") else None, fresh=True, version=request.get("version"))
    return {"done": {"status": status}}, body


# What a reader reads for, by its request's ``op``: each one at a time, the file looked at first.
READS: dict[str, Callable[..., tuple[dict[str, Any], bytes]]] = {"snapshot": _snapshot, "read": _read}


def failed(error: BaseException) -> dict[str, Any]:
    """A request's failure as its answer: a refusal of the file's (``snapshot.SnapshotRefused``, ``formats``'
    ``FormatError``, a file gone), in its words, ``code`` ``refused``; anything else with its traceback, ``error``."""
    from cad._engine.formats import FormatError
    from cad._engine.snapshot import SnapshotRefused

    if isinstance(error, SnapshotRefused):
        return {"failed": str(error), "code": "refused", "part": error.part}
    if isinstance(error, FormatError):
        return {"failed": str(error), "code": "refused", "part": "source"}
    if isinstance(error, FileNotFoundError):
        return {"failed": f"no document {error.filename}", "code": "refused", "part": "source"}
    return {"failed": "".join(traceback.format_exception(type(error), error, error.__traceback__)), "code": "error"}


def serve(key: str, path: str) -> int:
    """``python -P -m cad._engine.reading --serve KEY PATH``: the reader of the record's entry ``KEY`` for the file
    ``PATH`` (the module docstring). It takes its entry (another holding it: exits 0 at once), opens its door, and
    serves until it goes."""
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
              "CAD_ENGINE_WORKER_CEILING_MB): it stops", file=sys.stderr, flush=True)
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
