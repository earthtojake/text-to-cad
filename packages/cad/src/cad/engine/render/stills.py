"""A still drawn in the process that asks for it: the file read and meshed by cad-occt here, or what the cache kept of
it read back, and the picture drawn by the software renderer (``core.CoreScene``, through ``service.Held``): no other
process, no OpenGL, no display.

**What is drawn so** (``draw_each``): an ``.xbf`` or a STEP, and a mesh file or a robot its reader reads
(``formats.read``; a GLB's and a robot's reader need the kernel). What the software renderer does not draw yet is
``core.NotDrawnYet``, said before anything is written: a DXF, a part's textures (a GLB's) in a regular view, a still
past what it draws at once, a file cad-occt does not read (its refusal is said in the words of the route that reads it
then) and an install with no cad-occt or no kernel where one is needed. The caller draws those by OpenGL instead.
Preview of a part's textures, and Preview seen from under its floor, are refused in one line
(``core.PREVIEW_REFUSED``).

**The cache** (``read_document``): what a document's read made -- its structure as a page reads it, each part's
mesh and the faces its mesher left without triangles -- kept on disk under the cache folder's folder for the file
(``places.cache_dir() / "documents" / <its id> / "stills"``), one file a version, named by the digest of the file's
bytes and of the reader that read them (cad-occt's version, sources and library, the tessellation, ``FORMAT``). A
still of a file unchanged reads it back and meshes nothing; a file changed is read and meshed again, its parts at once
on threads (each part's mesh the same bytes alone or not), and kept. Written beside its place and moved over it
(``atomic_replace``), so two commands at once each write a whole one and a reader never sees half of one. A file's
folder keeps its ``KEEP`` versions used last (a version read back is marked used: its modification time); the rest go
as one is written. ``cad cache prune`` removes a file's folder once its file is gone, or once nothing in it was written
for 30 days (``cad_server.cli.cache``).
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import hashlib
import json
import os
import struct
import threading
import time
from pathlib import Path
from typing import Any, Iterator

__all__ = ["FORMAT", "KEEP", "draw_each", "read_document"]

#: The kept file's own format: a change to what it holds is another number, so no earlier one is read.
FORMAT = 1
#: The versions of a file whose reads its folder keeps.
KEEP = 2
MAGIC = b"CADSTILL"
_HEAD = struct.Struct("<8sII")  # magic, FORMAT, the header's JSON length; the meshes follow, end to end

DOCUMENTS = (".xbf", ".step", ".stp")
DRAWING = ".dxf"
# The readers that read with the kernel (``formats``): a GLB's (OCCT's glTF reader) and a robot's (its primitives).
KERNEL = (".glb", ".urdf", ".srdf")


def _not_yet(reason: str, **words: Any) -> Exception:
    from cad.engine.render.core import NotDrawnYet

    return NotDrawnYet(reason, **words)


# --- the cache -------------------------------------------------------------------------------------------------


def _reader() -> bytes:
    """What names the reader that read a file, for its kept read's digest: cad-occt's version and sources, its
    library's size and time (a checkout's library built again is another reader), and the tessellation."""
    import cad_occt

    from cad.engine.mesh_format import TESSELLATION, VERSION

    library = cad_occt.library()
    try:
        stat = os.stat(library) if library is not None else None
    except OSError:
        stat = None
    named = [FORMAT, cad_occt.__version__, cad_occt.SOURCES, stat and stat.st_size, stat and stat.st_mtime_ns,
             TESSELLATION, VERSION]
    return json.dumps(named).encode("utf-8")


def folder_of(path: Path) -> Path:
    """Where the cache keeps the reads of the file at ``path``."""
    from cad.engine.ids import file_id
    from cad.engine.places import cache_dir

    return cache_dir() / "documents" / file_id(path) / "stills"


def _load(kept: Path) -> tuple[dict[str, Any], dict[str, bytes]] | None:
    """A kept read: its structure and each part's mesh by key; None where there is none, or none whole."""
    try:
        data = kept.read_bytes()
    except OSError:
        return None
    try:
        magic, form, length = _HEAD.unpack_from(data)
        if magic != MAGIC or form != FORMAT:
            return None
        header = json.loads(data[_HEAD.size:_HEAD.size + length])
        at = _HEAD.size + length
        buffers: dict[str, bytes] = {}
        for key, size in header["meshes"]:
            buffers[key] = data[at:at + size]
            at += size
        if at != len(data):
            return None
        return header["structure"], buffers
    except (struct.error, ValueError, KeyError, TypeError):
        return None


def _keep(kept: Path, structure: dict[str, Any], buffers: dict[str, bytes]) -> None:
    """A read kept at ``kept``, written whole beside it and moved over it; then the folder's oldest past ``KEEP``
    removed. A cache folder that cannot be written keeps nothing."""
    from cad.engine.atomic_replace import replace_atomic, staging

    header = json.dumps({"structure": structure, "meshes": [[key, len(data)] for key, data in buffers.items()]},
                        separators=(",", ":")).encode("utf-8")
    try:
        kept.parent.mkdir(parents=True, exist_ok=True)
        with staging(kept) as temporary:
            with open(temporary, "wb") as handle:
                handle.write(_HEAD.pack(MAGIC, FORMAT, len(header)))
                handle.write(header)
                for data in buffers.values():
                    handle.write(data)
            replace_atomic(temporary, kept)
    except OSError:
        return
    _bound(kept.parent)


def _bound(folder: Path) -> None:
    """The folder's ``KEEP`` reads used last kept, the others removed."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.endswith(".still") and entry.is_file(follow_symlinks=False):
                    try:
                        found.append((entry.stat(follow_symlinks=False).st_mtime_ns, entry.path))
                    except OSError:
                        continue
    except OSError:
        return
    for _when, path in sorted(found, reverse=True)[KEEP:]:
        try:
            os.remove(path)
        except OSError:
            pass


def _used(kept: Path) -> None:
    """A kept read marked used: its modification time now, so the folder keeps it (``_bound``) and the folder reads
    as written (``cad cache prune``)."""
    try:
        os.utime(kept)
    except OSError:
        pass


def read_document(path: Path) -> tuple[dict[str, Any], dict[str, bytes], dict[str, Any]]:
    """The document at ``path`` (an ``.xbf`` or a STEP) as a still draws it: its structure as a page reads it
    (each part with the faces its mesher left without triangles), each part's mesh by its key, and how it was come by
    (``timings``: ``hashMs``, then ``cache`` "kept" or ``readMs`` and ``meshMs`` and "made"). Read back from the cache
    where the file's bytes were read before, else read and meshed by cad-occt here and kept."""
    clock = time.perf_counter()
    where = Path(path).resolve()
    with open(where, "rb") as handle:
        stat = os.fstat(handle.fileno())
        data = handle.read()
    digest = hashlib.blake2b(data, digest_size=20).hexdigest()
    kept_as = hashlib.blake2b(_reader() + b"\0" + where.suffix.lower().encode() + b"\0" + digest.encode(),
                              digest_size=20).hexdigest()
    from cad.engine.ids import stamp

    version = stamp(stat)
    kept = folder_of(where) / f"{kept_as}.still"
    timings: dict[str, Any] = {"hashMs": round((time.perf_counter() - clock) * 1000)}
    found = _load(kept)
    if found is not None:
        structure, buffers = found
        _used(kept)
        timings["cache"] = "kept"
    else:
        structure, buffers = _read(where, data, digest, version, (stamp(stat), stat.st_size), timings)
        _keep(kept, structure, buffers)
        timings["cache"] = "made"
    structure = {**structure, "path": str(where), "version": version}  # this file's, where its bytes were another's
    return structure, buffers, timings


def _read(where: Path, data: bytes, digest: str, version: str, state: tuple[str, int],
          timings: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """``data``, the file at ``where``, read by cad-occt and each part meshed, on threads: the structure as the
    page reads it and each part's mesh by key. A file cad-occt refuses is not drawn here (``NotDrawnYet``), so the
    route that reads it says why in its words."""
    import cad_occt

    from cad.engine import serve

    clock = time.perf_counter()
    step = where.suffix.lower() != ".xbf"
    try:
        with cad_occt.open(data, format="step" if step else "xbf", stem=where.stem) as doc:
            found = json.loads(doc.structure())
            shapes = {p["key"]: doc.shape_bytes(p["index"]) for p in found["prototypes"]}
    except (cad_occt.Refused, cad_occt.Unavailable):
        raise _not_yet("unread") from None
    if step and any(not key.startswith(f"step-{digest[:20]}-") for key in shapes):
        raise _not_yet("unread")
    structure = serve._as_loaded(found, where, state)
    if not step:
        structure = serve._closed(structure, where)
    timings["readMs"] = round((time.perf_counter() - clock) * 1000)
    clock = time.perf_counter()

    def meshed(shape: bytes) -> tuple[bytes, dict[str, str]]:
        with cad_occt.open_shape(shape) as part:  # a part of its own: parts are meshed at once, a document's in turn
            return part.mesh(0), json.loads(part.unmeshed(0))

    keys = list(shapes)
    try:
        with concurrent.futures.ThreadPoolExecutor(max(1, min(len(keys), os.cpu_count() or 1))) as threads:
            made = dict(zip(keys, threads.map(meshed, [shapes[key] for key in keys])))
    except cad_occt.Refused:
        raise _not_yet("unread") from None
    timings["meshMs"] = round((time.perf_counter() - clock) * 1000)
    prototypes = []
    for prototype in structure["prototypes"]:
        unmeshed = {int(ordinal): said for ordinal, said in made[prototype["key"]][1].items()}
        if unmeshed:
            prototype = {**prototype, "unmeshed": sorted(unmeshed),
                         "unmeshedCheck": {str(ordinal): text for ordinal, text in sorted(unmeshed.items())}}
        prototypes.append(prototype)
    structure = {**structure, "prototypes": prototypes}
    return structure, {key: buffer for key, (buffer, _unmeshed) in made.items()}


# --- the stills ------------------------------------------------------------------------------------------------


def _kernel() -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec("OCP") is not None
    except (ImportError, ValueError):
        return False


def _warm(preview: bool) -> None:
    from cad.engine.render.core import warm

    try:
        warm(preview)
    except Exception:  # noqa: BLE001 - nothing is drawn by it: the still's own frame says what fails
        pass


def _keep_light() -> None:
    from cad.engine.render.core import keep_light

    try:
        keep_light()
    except Exception:  # noqa: BLE001 - the stills are drawn: a light not kept is made again by the next process
        pass


def draw_each(document: Path, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
    """Each of ``stills`` (``snapshot.Still``) of the file at ``document`` drawn here (see the module): the PNG's bytes
    and what was drawn, as the stills' renderer reports it (``service.Held.draw``), with how the file was come by
    (``timings``). ``core.NotDrawnYet`` for what is drawn by OpenGL instead, before any still is answered; what Preview
    does not draw refused (``snapshot.SnapshotRefused``)."""
    suffix = document.suffix.lower()
    _readable()
    if suffix in KERNEL and not _kernel():
        raise _not_yet("kernel")
    with _refusing(stills):
        return _drawn_here(document, stills, suffix)


def draw_held(document: Path, structure: dict[str, Any], buffers: dict[str, bytes], stills: list[Any],
              name: str | None = None) -> list[tuple[bytes, dict[str, Any]]]:
    """``draw_each`` of a document already read and meshed (a build's, held in this process's memory): its structure
    as a page reads it and each part's mesh by key, drawn here in software; ``name`` what refusals call it (its file's
    name by default). ``core.NotDrawnYet`` and Preview's refusals as ``draw_each``'s."""
    from cad.engine.render.service import Held, _drawn

    _readable()
    with _refusing(stills):
        warming = threading.Thread(target=_warm, args=(bool(stills and stills[0].preview),), daemon=True)
        warming.start()
        held = Held(document, name=name, software=True)
        try:
            held.hold(structure, buffers)
            drawn = _drawn(held, stills)
        finally:
            held.close()
    _keep_light()
    return drawn


def _readable() -> None:
    """``core.NotDrawnYet`` where cad-occt cannot be loaded here."""
    try:
        import cad_occt
    except ImportError:
        raise _not_yet("unread") from None
    if cad_occt.unavailable() is not None:
        raise _not_yet("unread")


@contextlib.contextmanager
def _refusing(stills: list[Any]) -> Iterator[None]:
    """What Preview does not draw refused in one line (``core.PREVIEW_REFUSED``), not drawn by OpenGL instead."""
    from cad.engine.render.core import PREVIEW_REFUSED, NotDrawnYet

    try:
        yield
    except NotDrawnYet as said:
        if said.reason == "textures" and any(still.preview for still in stills):
            from cad.engine.snapshot import SnapshotRefused

            raise SnapshotRefused(PREVIEW_REFUSED["textures"], part="display") from None
        raise


def _drawn_here(document: Path, stills: list[Any], suffix: str) -> list[tuple[bytes, dict[str, Any]]]:
    from cad.engine.progress import say
    from cad.engine.render.service import Held, _drawn

    say("scene", detail=document.name)
    # The renderer made ready for the first still's light while the file is read (``core.warm``); a drawing has none.
    if suffix != DRAWING:
        threading.Thread(target=_warm, args=(bool(stills and stills[0].preview),), daemon=True).start()
    held: Any = Held(document, software=True)
    started = time.perf_counter()
    if suffix in DOCUMENTS:
        structure, buffers, timings = read_document(document)
        held.hold(structure, buffers)
    elif suffix == DRAWING:
        from cad.engine.formats import FormatError
        from cad.engine.render.drawing import Held as Drawing
        from cad.engine.snapshot import SnapshotRefused

        held = Drawing(document)
        try:
            opened = held.open()
        except FormatError as error:
            raise SnapshotRefused(str(error), part="source") from None
        timings = {"readMs": opened["readMs"]}
    else:
        from cad.engine.formats import FormatError

        try:
            opened = held.open()
        except FormatError:
            raise _not_yet("unread") from None  # said by the route that reads it, in its words
        timings = {"readMs": opened["readMs"]}
    timings["holdMs"] = round((time.perf_counter() - started) * 1000)
    try:
        drawn = _drawn(held, stills)
    finally:
        held.close()
    _keep_light()
    for _data, report in drawn:
        report["timings"] = {**timings, **report["timings"]}
    return drawn
