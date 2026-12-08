"""A script's worker hands each document its build wrote on to that file's reader, once the run is answered: the
description libcad saved the ``.xbf`` of and the parts the reader lacks, so the reader holds the file's new version
with no file read (``reading``'s door: ``lacking``, ``parts``, ``take``).

**What is handed** (``rows``): of a build answered ``done``, each document the run was asked for (the reports' roots,
never their child models) whose ``.xbf`` that build wrote (its report's file ``written``), saved by this process of a
description (``build.handed``: a model taken whole from its file holds none), whose file is still the one the build
moved into place (``document.landed``: a file another process wrote since -- another run of the script, a copy, a
checkout, of any size -- is the document, its reader's to read, and nothing of this build is handed for it), and
where the run's environment does not say ``CAD_READER=0``: its path, the state the build left the file in
(``ids.stamp``), the description, the keys of the parts it names, its build closure, the bytes of the parts this
build gave libcad first (``document.fresh``) and the key of the file's reader (``readers.key``). The worker's state
says so before the run is answered (``promised``: its ``handing``, by file, the version, the reader and when), and
drops each once it is handed, whatever came of it: a read of that file's reader meanwhile waits for it rather than
read the file (``reading``), while the promise is recent or the hand-off under way.

**How** (``Giver``): on threads of the worker's own (``cad-give``), one per file while that file has a version to
hand, never the line's, so a build asked meanwhile runs at once and its run is answered first, and no file's
hand-off waits on another's -- a reader in a long read refuses a version past ``reading.BUSY_SECONDS`` (``busy``),
and one that does not answer holds its own file's thread alone, and only until it has neither said nor taken anything
for ``ANSWER_SECONDS`` (30 s): then the hand-off is dropped, its connection closed and the version not handed (``no
answer``), and the file is read by its reader at the next read, as where nothing is handed. Per file only the newest
version waits, and one the next build rewrote before its turn is the reader's to refuse (``stale``). The thread dials the file's reader, or, where none is alive,
starts one where there is room (``readers.begin``: under the readers' cap, asking none to retire; with no room
nothing is handed, and the file is read by the reader the next read starts), asks what
it ``lacking`` of the version (a reader just started holds nothing, and reads the file, which is it), and sends
the description with the parts it lacks, each in libcad's canonical form (``cad._libcad.canonical``: the reader keeps
it with no second read), in ``take``, or first in ``parts`` frames of ``PARTS_BYTES`` or ``PARTS_COUNT`` parts at most
where they do not fit. A reader that holds the version, or lacks a part this build did not make (one dropped since,
on both sides), is handed nothing more: it reads its file. Nothing waits on the hand-off but a profiled build, which
starts once the one in hand has ended (``_Newest``, ``profiling``); a worker that goes (``stop``) drops what was to
come.

**What a page reads of it** (``write``, ``Writer``): once a version is handed (whatever came of it), a second thread
of the worker's own (``cad-pieces``), at the lowest priority the system gives a thread and paused while a build or a
preview runs or waits, writes where the viewer's store answers a page (``kept.Parts``, this install's reader's folder,
which the commands' meshes are kept in): the mesh of each part this build gave libcad first, made by libcad of its
canonical bytes as a reader makes it, where none is kept yet, then the document's structure, of the document libcad
opens of the description (``open_parts``: the bytes a reader's ``structure()`` of the file answers), by the name a page
asks for it by (``xbf:<the file's state>:<its stem>``) under what decides its bytes (``kept_structure``),
the structure it wrote of the file's version before removed. Nothing is written of a file no longer in the state the
build left it in. A newer version of the file stops it between two parts, the parts it had yet to mesh carried to that
version.

**Of a preview** (``previewed``): a preview is handed to no reader, and nothing waits for the worker to be idle. Before
its answer is sent, the worker writes the mesh of each part the preview gave libcad first where none is kept, on
threads, and makes its structure of the description, which goes back with the ``.xbf``: the viewer keeps it under the
name of the file it writes the preview to (``structure_name``), so a page's first read of either finds it kept and its
reader reads nothing.

**The same pieces, of the file alone** (``page_pieces``): a server that keeps a page's pieces of the documents it
builds (the hosted service's machine, by ``cad._internal.pieces``) makes them of the file's own bytes in a fresh
process, waiting on no worker: libcad makes of the document it opens of the file the bytes it makes of the
description, so the structure and each mesh are what ``write`` and a reader keep, by the same names (``structure_id``,
``mesh_id``). They are the account's claim about its own file, which the server checks as it reads them.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

__all__ = ["Giver", "Row", "Writer", "hand", "kept_structure", "mesh_id", "page_pieces", "previewed", "promised", "rows",
           "structure_id", "structure_name", "write"]

# The most bytes, and parts, one frame carries; past them the parts go first, in ``parts`` frames.
PARTS_BYTES = 8 << 20
PARTS_COUNT = 256
# How long a hand-off waits on a reader that neither answers nor takes what it is sent before it is dropped.
ANSWER_SECONDS = 30.0


@dataclass
class Row:
    """A version of one ``.xbf`` to hand to its reader (the module docstring)."""

    path: str
    version: str
    description: bytes
    keys: list[str]
    closure: str | None
    fresh: dict[str, bytes] = field(default_factory=dict)
    reader: str = ""  # the key of the file's reader it is handed to (``readers.key``)


def rows(reports: list[dict[str, Any]], fresh: dict[str, bytes]) -> list[Row]:
    """What of a build's ``reports`` is handed on (the module docstring); ``fresh`` the parts it gave libcad first, by
    key (``document.fresh``)."""
    from cad._engine import build, document, readers

    if os.environ.get("CAD_READER", "").strip() == "0":
        return []
    found = []
    for report in reports:
        xbf = (report.get("source") or {}).get("xbf")
        if not report.get("ok") or not xbf or not ((report.get("files") or {}).get(xbf) or {}).get("written"):
            continue
        made = build.handed(xbf)
        if made is None:
            continue
        description, keys, closure = made
        version = document.landed(xbf)
        if version is None:
            continue  # written since by another process: the file is the document, its reader's to read
        path = str(Path(xbf).resolve())
        found.append(Row(path, version, description, keys, closure,
                         {key: fresh[key] for key in keys if key in fresh}, readers.key(path)))
    return found


def promised(found: list[Row]) -> dict[str, dict[str, Any]]:
    """What a worker's state says it will hand of ``found`` (its ``handing``), written before its run is answered: by
    file, the version, the key of the reader it goes to and when it said so (``since``). A read of that file's reader
    waits for it while that is recent or the hand-off under way (``reading``)."""
    now = time.time()
    return {row.path: {"version": row.version, "reader": row.reader, "since": now} for row in found}


def hand(row: Row) -> str:
    """``row`` handed to its file's reader, started where none is alive and there is room (the module docstring): what
    came of it -- ``taken``, ``holds``, ``read`` (a reader started, which read the file), ``no room``, ``lacks
    parts``, ``no answer`` (the reader heard or said nothing for ``ANSWER_SECONDS``), or the reader's refusal's
    code."""
    from cad._engine import readers, record, workers

    reader = workers._dial(record.entry(row.reader or readers.key(row.path), record.READERS))
    started = reader is None
    if started:
        reader = readers.begin(row.path)
    if reader is None:
        return "no room"
    with reader:
        reader.connection.answers_within(ANSWER_SECONDS)
        try:
            outcome = _handed(reader, row, started)
        except (workers.WorkerLost, OSError):
            if not reader.connection.silent:
                raise
        return "no answer" if reader.connection.silent else outcome


def _handed(reader: Any, row: Row, started: bool) -> str:
    """``hand``'s exchange with the file's reader, ``reader``, once reached (``started``: by this hand-off)."""
    import cad._libcad

    answer, _ = reader.request({"op": "lacking", "version": row.version, "rule": "canonical", "keys": row.keys})
    if "done" not in answer:
        return str(answer.get("code") or "failed")
    if answer["done"].get("holds"):
        return "read" if started else "holds"
    lacking = [str(key) for key in answer["done"].get("lacking") or []]
    if any(key not in row.fresh for key in lacking):
        return "lacks parts"
    parts = [(key, cad._libcad.canonical(row.fresh[key])) for key in lacking]
    sent = 0
    while sent < len(parts):
        batch, size = [], 0
        for key, data in parts[sent:]:
            if batch and (size + len(data) > PARTS_BYTES or len(batch) >= PARTS_COUNT):
                break
            batch.append((key, data))
            size += len(data)
        if sent + len(batch) == len(parts) and size + len(row.description) <= PARTS_BYTES:
            break  # the rest go with the description
        answer, _ = reader.request({"op": "parts", "version": row.version,
                                    "parts": [[key, len(data)] for key, data in batch]},
                                   payload=b"".join(data for _key, data in batch))
        if "done" not in answer:
            return str(answer.get("code") or "failed")
        sent += len(batch)
    rest = parts[sent:]
    answer, _ = reader.request({"op": "take", "version": row.version, "closure": row.closure,
                                "description": len(row.description),
                                "parts": [[key, len(data)] for key, data in rest]},
                               payload=row.description + b"".join(data for _key, data in rest))
    if "done" not in answer:
        return str(answer.get("code") or "failed")
    return "taken" if answer["done"].get("taken") else "holds"


def structure_id(path: str | os.PathLike, version: str) -> str:
    """What a page names the structure of the document at ``path`` (an ``.xbf``, a STEP) by, the file in state
    ``version`` (its ``CadDocumentFile.version``: here ``ids.stamp``, as the viewer says it; on the hosted service the
    SHA-256 of its bytes): ``<format>:<version>:<stem>``, its format ``xbf`` or ``step``, the stem the name it is read
    under."""
    format_ = "xbf" if Path(path).suffix.lower() == ".xbf" else "step"
    return f"{format_}:{version}:{Path(path).stem}"


def mesh_id(key: str, tessellation: str) -> str:
    """What a page names a part's mesh by: its geometry key and the tessellation it was made at."""
    return f"{key}@{tessellation}"


def structure_name(path: str | os.PathLike, version: str) -> str:
    """What a page names the structure of the document at ``path`` by (``structure_id``), as a piece kept in a
    reader's folder (``kept.Parts``, ``kept_structure``)."""
    return kept_structure(structure_id(path, version))


def kept_structure(ident: str) -> str:
    """The name the structure a page names ``ident`` is kept by in a reader's folder: under what decides its bytes
    (``stills._structurer``: ``mesh_format.structured_by``, and a checkout's library's build besides). The folder is
    named by what decides a mesh's bytes alone, so a release whose library makes another structure of a file, and
    meshes it alike, reads none an earlier release's worker wrote of it; one that makes the same reads them all."""
    from cad._engine.render.stills import _structurer

    made_by = hashlib.blake2b(_structurer(), digest_size=8).hexdigest()
    return f"structure/{made_by}/{ident}"


def drawing_id(path: str | os.PathLike, version: str) -> str:
    """What a page names the drawing of the DXF at ``path`` by, the file in state ``version`` (``ids.stamp``):
    ``dxf:<version>:<stem>``, as it names a document's structure (``structure_id``)."""
    return f"dxf:{version}:{Path(path).stem}"


def kept_drawing(ident: str) -> str:
    """The name the drawing a page names ``ident`` (``drawing_id``) is kept by in a reader's folder
    (``reading``'s ``drawn``): under the build of libcad that drew it (``stills._library``: a wheel's sources' digest,
    a checkout's library's size and time), which no number of its own names."""
    from cad._engine.render.stills import _library

    made_by = hashlib.blake2b(json.dumps(["drawing"] + _library()).encode("utf-8"), digest_size=8).hexdigest()
    return f"drawing/{made_by}/{ident}"


def kept_elements(key: str) -> str:
    """The name the whole element table of the part whose mesh is kept by ``key`` (``serve._kept_by``) is kept by in a
    reader's folder (``holding``'s ``pieces``): under the rules facts are made by (``mesh_format.FACTS_VERSION``), and
    a checkout's library's build besides (``stills._library``). The folder is named by what decides a mesh's bytes,
    which the faces a table marks as left without triangles follow; a page names it as it names the part's mesh
    (``mesh_id``)."""
    from cad._engine.mesh_format import FACTS_VERSION
    from cad._engine.render.stills import _library, _wheel

    named: list = ["elements", FACTS_VERSION] + ([] if _wheel() else _library())
    made_by = hashlib.blake2b(json.dumps(named).encode("utf-8"), digest_size=8).hexdigest()
    return f"elements/{made_by}/{key}"


def page_pieces(path: str | os.PathLike, version: str, held: frozenset[str] | set[str] = frozenset(), *,
                data: bytes | None = None) -> Iterator[tuple[str, str, bytes | None]]:
    """What a page reads of the ``.xbf`` at ``path`` (the file in state ``version``; ``data``, where given, its bytes,
    read from nowhere else, ``path`` only naming it), made of its own bytes, with no
    hand-off and nothing kept read: the pieces ``write`` and the reader would keep of it, by the names a page asks for
    them by -- its structure (``structure_id``), then, in prototype order, the mesh of each part a reader keeps by its
    bare key (``serve._kept_by``: a part keyed by its own geometry; a key a file's claims made of several finds none,
    as a page's read of it in a reader's folder does), at cad's tessellation (``mesh_id``), each once. Each is
    ``(kind, id, bytes)``; a mesh named in ``held`` is ``(kind, id, None)``, not made. A document libcad opens at
    another tessellation than cad's gives its structure alone. libcad makes each piece of the document it opens of
    the file the bytes ``write`` makes of the description the file was saved of, as a reader does."""
    import cad._libcad

    from cad._engine.mesh_format import TESSELLATION
    from cad._engine.serve import _kept_by

    with cad._libcad.open(Path(path).read_bytes() if data is None else data, "xbf", Path(path).stem) as document:
        structure = document.structure()
        yield "structure", structure_id(path, version), structure
        parsed = json.loads(structure)
        if str(parsed.get("tessellation")) != TESSELLATION:
            return
        seen: set[str] = set()
        for prototype in parsed.get("prototypes") or []:
            key = str(prototype["key"])
            if key in seen:
                continue
            seen.add(key)
            ident = mesh_id(key, TESSELLATION)
            if "~" in key or "/" in key or _kept_by(key, document.shape_bytes(prototype["index"])) != key:
                continue
            yield "mesh", ident, None if ident in held else document.mesh(prototype["index"])


def write(row: Row, go_on: Callable[[], bool] = lambda: True, before: str | None = None) -> dict[str, Any]:
    """What a page reads of ``row``'s version written (the module docstring): each part of ``row.fresh`` meshed where
    no mesh of it is kept, by its key (a part a build made is keyed by its geometry: a reader keeps its mesh by that
    key, ``serve._kept_by``), taken from ``row.fresh`` as it is seen to, then the structure (``before``: the name of the
    structure written of the version before, removed). ``go_on`` is asked before each; where it says no, what is left
    stays in ``row.fresh``. What it did: ``meshed``, ``structure`` (its name, or None) and ``whole``."""
    import cad._libcad

    from cad._engine.ids import stamp
    from cad._engine.render.kept import Parts

    did: dict[str, Any] = {"meshed": 0, "structure": None, "whole": False}
    parts = Parts()
    did["meshed"], gone_on = _meshed(row.keys, row.fresh, parts, go_on)
    if not gone_on or not go_on():
        return did

    def current() -> bool:
        try:
            return stamp(os.stat(row.path)) == row.version
        except OSError:
            return False

    did["whole"] = True
    if not current():
        return did
    with cad._libcad.open_parts(row.description) as document:
        structure = document.structure()
    name = structure_name(row.path, row.version)
    if current() and parts.put(name, structure, {}):
        did["structure"] = name
        if before is not None and before != name:
            parts.drop(before)
    return did


def _mesh_one(key: str, data: bytes, parts: Any) -> bool:
    """The part ``key`` written as ``data`` (the bytes it was given to libcad in) meshed into ``parts`` where no mesh of
    it is kept: whether one was written."""
    import cad._libcad

    data = cad._libcad.canonical(data)
    if parts.has(key):
        return False
    with cad._libcad.open_shape(data) as part:
        mesh, unmeshed = part.mesh(0), json.loads(part.unmeshed(0))
    return bool(parts.put(key, mesh, unmeshed))


def _meshed(keys: list[str], fresh: dict[str, bytes], parts: Any,
            go_on: Callable[[], bool] = lambda: True) -> tuple[int, bool]:
    """Each part of ``fresh`` that ``keys`` names meshed into ``parts`` where no mesh of it is kept, by its key, taken
    from ``fresh`` as it is seen to: how many were written, and whether ``go_on`` said yes to each."""
    meshed = 0
    # From the other end of the document than a reader's threads take its parts, so the two mesh one part twice the
    # least.
    for key in [key for key in reversed(keys) if key in fresh]:
        if not go_on():
            return meshed, False
        meshed += _mesh_one(key, fresh.pop(key), parts)
    return meshed, True


def previewed(description: bytes, keys: list[str], fresh: dict[str, bytes]) -> tuple[bytes, int]:
    """What a page reads of a preview (the module docstring), made as the preview is answered: the mesh of each part of
    ``fresh`` (the parts the preview gave libcad first, by key) that its description names written where none is kept,
    as ``write`` writes a build's but on threads, as a reader meshes a version's new parts, and the structure of the
    document libcad opens of ``description`` returned, with how many meshes were written. The viewer keeps the
    structure under the name of the file it writes the preview to (``structure_name``), which only it knows."""
    import concurrent.futures

    import cad._libcad

    from cad._engine.render.kept import Parts

    parts = Parts()
    new = [key for key in dict.fromkeys(keys) if key in fresh]
    if len(new) > 1:  # on threads, as a reader meshes a version's new parts: the page waits on them
        with concurrent.futures.ThreadPoolExecutor(min(len(new), os.cpu_count() or 1)) as threads:
            meshed = sum(threads.map(lambda key: _mesh_one(key, fresh[key], parts), new))
    else:
        meshed = sum(_mesh_one(key, fresh[key], parts) for key in new)
    with cad._libcad.open_parts(description) as document:
        return document.structure(), meshed


class _Newest:
    """Threads of the worker's own that see to rows, only the newest of each file waiting (``give``): one thread, the
    files in turn, or (``apart``) one per file, so no file's row waits on another's; each while a row waits. ``stop``
    drops what waits and ends them.

    A build that follows runs beside them, profiled too (``profiling``): each row is seen to in a unit of the thread's
    (``profiling.unit``; the writer's, a piece at a time, ``Writer.go_on``), so a profile starts once the row or piece
    in hand is done, and a build that is not profiled never waits for one. A thread starts where nothing records (its
    starter waits for it to stand at its first unit) and leaves inside its last (``profiling.leave``)."""

    name = "cad-give"
    apart = False

    def __init__(self) -> None:
        self.waiting: "OrderedDict[str, Row]" = OrderedDict()
        self.lock = threading.Lock()  # over ``waiting``, ``stopped`` and ``threads``
        self.stopped = False
        self.threads: dict[str | None, threading.Thread] = {}  # by file where ``apart``, else the one thread's (None)

    def give(self, found: list[Row]) -> None:
        if not found:
            return
        starting = []
        with self.lock:
            if self.stopped:
                return
            for row in found:
                older = self.waiting.pop(row.path, None)
                if older is not None:
                    self.carried(older, row)
                self.waiting[row.path] = row
                which = row.path if self.apart else None
                if which not in self.threads:
                    ready = threading.Lock()
                    ready.acquire()
                    self.threads[which] = threading.Thread(target=self._run, args=(which, ready), name=self.name,
                                                           daemon=True)
                    self.threads[which].start()
                    starting.append(ready)
        for ready in starting:  # each at its first unit, which waits for any profile that records
            ready.acquire()

    @staticmethod
    def carried(older: Row, row: Row) -> None:
        """What of ``older``, a row of the same file not seen to, ``row`` takes on: the parts it was given first that
        ``row``'s version names too."""
        keys = set(row.keys)
        for key, data in older.fresh.items():
            if key in keys:
                row.fresh.setdefault(key, data)

    def stop(self) -> None:
        with self.lock:
            self.stopped = True
            self.waiting.clear()

    def started(self) -> None:
        """Its thread, as it starts."""

    def _run(self, which: str | None, ready: Any) -> None:
        """The rows of file ``which`` (each file's in turn where it is None), until none waits (or ``stop``), each in
        a unit of the thread's (the class docstring): between two it runs no Python, only takes ``quiet`` then its
        own lock."""
        from cad._engine import profiling

        held, own = profiling.quiet(), profiling.unit()
        self.started()
        ready.release()
        with held:
            own.acquire()
        while True:
            with self.lock:
                if self.stopped:
                    row = None
                elif which is None:
                    row = self.waiting.popitem(last=False)[1] if self.waiting else None
                else:
                    row = self.waiting.pop(which, None)
                if row is None:
                    del self.threads[which]  # the next row starts another
                    profiling.leave(own)
            if row is None:
                own.release()
                return
            try:
                self.see_to(row, own)
            except Exception:  # noqa: BLE001 - what it heard of the row failed: the unit ends all the same
                traceback.print_exc()
            own.release()  # a profile that waits for this unit starts here
            with held:
                own.acquire()

    def see_to(self, row: Row, own: Any) -> None:
        """``row`` seen to, inside the unit ``own`` holds."""
        raise NotImplementedError


class Giver(_Newest):
    """The threads that hand a worker's documents on, one per file (the module docstring): ``give`` queues a build's
    rows, the newest per file; ``stop`` drops what waits and ends them, its ``writer`` too. ``told(row, outcome)``
    hears what came of each, and ``wrote(row, did)`` what was written of it for a page (``Writer``, paused while
    ``idle`` says no)."""

    apart = True

    def __init__(self, told: Callable[[Row, str], None] = lambda _row, _outcome: None,
                 wrote: Callable[[Row, dict[str, Any]], None] = lambda _row, _did: None,
                 idle: Callable[[], bool] = lambda: True) -> None:
        super().__init__()
        self.told = told
        self.writer = Writer(wrote, idle)

    def stop(self) -> None:
        super().stop()
        self.writer.stop()

    def see_to(self, row: Row, own: Any) -> None:
        try:
            outcome = hand(row)
        except Exception as error:  # noqa: BLE001 - a hand-off that fails leaves the file to be read
            outcome = f"failed: {type(error).__name__}: {error}"
        self.told(row, outcome)
        self.writer.give([row])


class Writer(_Newest):
    """The thread that writes what a page reads of each version handed (the module docstring), at the lowest
    priority, while ``idle`` says the worker is; ``wrote(row, did)`` hears what it wrote of each."""

    name = "cad-pieces"
    PAUSE_SECONDS = 0.05

    def __init__(self, wrote: Callable[[Row, dict[str, Any]], None], idle: Callable[[], bool]) -> None:
        super().__init__()
        self.wrote = wrote
        self.idle = idle
        self.structures: dict[str, str] = {}  # by file, the structure written of its last version

    def started(self) -> None:
        if sys.platform.startswith("linux"):  # a thread's own priority: Linux's alone
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
            except (OSError, AttributeError):
                pass

    def go_on(self, row: Row, own: Any) -> bool:
        """Whether to write the next piece of ``row``: once the worker is idle; not where it goes or a newer version
        of the file waits. Each piece in a unit of its own (``own``, the class docstring): the one before ends here,
        and the next begins once no profile records, looked for again every ``PAUSE_SECONDS`` while the worker is
        not idle."""
        from cad._engine.profiling import quiet

        held = quiet()
        own.release()
        while True:
            with held:
                own.acquire()
            with self.lock:
                if self.stopped or row.path in self.waiting:
                    return False
            if self.idle():
                return True
            own.release()
            time.sleep(self.PAUSE_SECONDS)

    def see_to(self, row: Row, own: Any) -> None:
        try:
            did = write(row, lambda: self.go_on(row, own), self.structures.get(row.path))
        except Exception as error:  # noqa: BLE001 - nothing written: a page derives what it needs
            did = {"failed": f"{type(error).__name__}: {error}"}
        if did.get("structure"):
            self.structures[row.path] = did["structure"]
        with self.lock:
            newer = self.waiting.get(row.path)
            if newer is not None and row.fresh:
                self.carried(row, newer)
        row.fresh = {}
        self.wrote(row, did)
