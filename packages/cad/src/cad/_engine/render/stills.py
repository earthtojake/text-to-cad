"""A still drawn in the process that asks for it: the file read and meshed by libcad here, or what the cache kept of
it read back, and the picture drawn by the software renderer (``core.CoreScene``, through ``service.Held``): no other
process, no OpenGL, no display.

**What is drawn so** (``draw_each``): every still of a file -- an ``.xbf`` or a STEP, a mesh file or a robot its
reader reads (``formats.read``: numpy, zip and XML, Pillow; no kernel), and a DXF (``drawing.py``). What is not drawn
is refused in one line before anything is written (``snapshot.SnapshotRefused``): a file its reader refuses, in its
words; a still past what the renderer draws (``core.samples_for``); Preview seen from under its floor
(``core.PREVIEW_REFUSED``); and an install where libcad does not load.

**The cache** (``read_document``): what a document's read made -- its structure as a page reads it, each part's
mesh and the faces its mesher left without triangles -- kept on disk under the cache folder's folder for the file
(``places.cache_dir() / "documents" / <its id> / "stills"``), one file a version, named by the digest of the file's
bytes and of the reader that read them (libcad's version, sources and library, the tessellation, ``FORMAT``). A
still of a file unchanged reads it back and meshes nothing; a file changed is read and meshed again, its parts at once
on threads (each part's mesh the same bytes alone or not), and kept. Written beside its place and moved over it
(``atomic_replace``), so two commands at once each write a whole one and a reader never sees half of one. A file's
folder keeps its ``KEEP`` versions used last (a version read back is marked used: its modification time); the rest go
as one is written. ``cad cache prune`` removes a file's folder once its file is gone, or once nothing in it was written
for 30 days (``cad_server.cli.cache``).
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import struct
import threading
import time
from pathlib import Path
from typing import Any

__all__ = ["FORMAT", "KEEP", "draw_each", "read_document"]

#: The kept file's own format: a change to what it holds is another number, so no earlier one is read.
FORMAT = 1
#: The versions of a file whose reads its folder keeps.
KEEP = 2
MAGIC = b"CADSTILL"
_HEAD = struct.Struct("<8sII")  # magic, FORMAT, the header's JSON length; the meshes follow, end to end

DOCUMENTS = (".xbf", ".step", ".stp")
DRAWING = ".dxf"


def _refused(text: str) -> Exception:
    """A still this process will not draw, in one line (``snapshot.SnapshotRefused``, of its source)."""
    from cad._engine.snapshot import SnapshotRefused

    return SnapshotRefused(text, part="source")


# --- the cache -------------------------------------------------------------------------------------------------


def _reader() -> bytes:
    """What names the reader that read a file, for its kept read's digest: libcad's version and sources, its
    library's size and time (a checkout's library built again is another reader), and the tessellation."""
    import cad._libcad

    from cad._engine.mesh_format import TESSELLATION, VERSION

    library = cad._libcad.library()
    try:
        stat = os.stat(library) if library is not None else None
    except OSError:
        stat = None
    named = [FORMAT, cad._libcad.__version__, cad._libcad.SOURCES, stat and stat.st_size, stat and stat.st_mtime_ns,
             TESSELLATION, VERSION]
    return json.dumps(named).encode("utf-8")


def folder_of(path: Path, root: Path | None = None) -> Path:
    """Where the cache keeps the reads of the file at ``path``: in the cache folder, or in ``root`` laid out as it is
    (the spare one, ``places.spare_cache_dir``)."""
    from cad._engine.ids import file_id
    from cad._state.places import cache_dir

    return (cache_dir() if root is None else root) / "documents" / file_id(path) / "stills"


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


def _keep(kept: Path, structure: dict[str, Any], buffers: dict[str, bytes]) -> bool:
    """A read kept at ``kept``, written whole beside it and moved over it; then the folder's oldest past ``KEEP``
    removed. False, and nothing kept, where the folder cannot be written."""
    from cad._engine.atomic_replace import replace_atomic, staging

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
        return False
    _bound(kept.parent)
    return True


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
    where the file's bytes were read before, else read and meshed by libcad here and kept: in the cache folder, or
    where it refuses the write (a sandbox's), in the spare one (``places.spare_cache_dir``), which is read after it."""
    clock = time.perf_counter()
    where = Path(path).resolve()
    with open(where, "rb") as handle:
        stat = os.fstat(handle.fileno())
        data = handle.read()
    digest = hashlib.blake2b(data, digest_size=20).hexdigest()
    kept_as = hashlib.blake2b(_reader() + b"\0" + where.suffix.lower().encode() + b"\0" + digest.encode(),
                              digest_size=20).hexdigest()
    from cad._engine.ids import stamp
    from cad._state.places import make_spare_cache_dir, spare_cache_dir

    version = stamp(stat)
    kept = folder_of(where) / f"{kept_as}.still"
    spare = folder_of(where, spare_cache_dir()) / kept.name
    timings: dict[str, Any] = {"hashMs": round((time.perf_counter() - clock) * 1000)}
    for place in (kept, spare):
        found = _load(place)
        if found is not None:
            structure, buffers = found
            _used(place)
            timings["cache"] = "kept"
            break
    else:
        structure, buffers = _read(where, data, digest, version, (stamp(stat), stat.st_size), timings)
        if not _keep(kept, structure, buffers) and make_spare_cache_dir() is not None:
            _keep(spare, structure, buffers)
        timings["cache"] = "made"
    structure = {**structure, "path": str(where), "version": version}  # this file's, where its bytes were another's
    return structure, buffers, timings


def _read(where: Path, data: bytes, digest: str, version: str, state: tuple[str, int],
          timings: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """``data``, the file at ``where``, read by libcad and each part meshed, on threads: the structure as the
    page reads it and each part's mesh by key. A file libcad refuses is refused in the engine's words."""
    import cad._libcad  # noqa: F401 - loaded before the read is timed, as it always was

    from cad._engine import serve  # noqa: F401

    clock = time.perf_counter()
    structure, shapes = read_shapes(where, data, digest, state)
    timings["readMs"] = round((time.perf_counter() - clock) * 1000)
    clock = time.perf_counter()
    made = mesh_parts(where, shapes)
    timings["meshMs"] = round((time.perf_counter() - clock) * 1000)
    return meshed_structure(structure, made), {key: buffer for key, (buffer, _unmeshed) in made.items()}


def read_shapes(where: Path, data: bytes, digest: str, state: tuple[str, int]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """``data``, the file at ``where`` (an ``.xbf``, or a STEP whose bytes' digest is ``digest``; ``state`` its
    ``ids.stamp`` and size), read by libcad: its structure as the page reads it, before any part is meshed, and each
    part's shape bytes by its key. A file libcad refuses is refused in the engine's words."""
    import cad._libcad

    from cad._engine import serve

    step = where.suffix.lower() != ".xbf"
    try:
        with cad._libcad.open(data, format="step" if step else "xbf", stem=where.stem) as doc:
            found = json.loads(doc.structure())
            shapes = {p["key"]: doc.shape_bytes(p["index"]) for p in found["prototypes"]}
    except (cad._libcad.Refused, cad._libcad.Unavailable) as error:  # in the words every other verb says it in
        raise _refused(str(serve._unread(where, error))) from None
    if step and any(not key.startswith(f"step-{digest[:20]}-") for key in shapes):
        raise _refused(f"{where.name}: libcad keyed its parts by another file's bytes")
    structure = serve._as_loaded(found, where, state)
    if not step:
        structure = serve._closed(structure, where)
    return structure, shapes


def mesh_parts(where: Path, shapes: dict[str, bytes]) -> dict[str, tuple[bytes, dict[str, str]]]:
    """Each of ``shapes`` (a part's shape bytes, by key) meshed by libcad, at once on threads (each part's mesh the
    same bytes alone or not): its mesh and the faces its mesher left without triangles, by key. A part libcad
    refuses is refused in its words, the file at ``where`` named."""
    import cad._libcad

    def meshed(shape: bytes) -> tuple[bytes, dict[str, str]]:
        with cad._libcad.open_shape(shape) as part:  # a part of its own: parts are meshed at once, a document's in turn
            return part.mesh(0), json.loads(part.unmeshed(0))

    keys = list(shapes)
    if not keys:
        return {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max(1, min(len(keys), os.cpu_count() or 1))) as threads:
            return dict(zip(keys, threads.map(meshed, [shapes[key] for key in keys])))
    except cad._libcad.Refused as error:
        raise _refused(f"{where.name}: {error}") from None


def meshed_structure(structure: dict[str, Any], made: dict[str, tuple[bytes, dict[str, str]]]) -> dict[str, Any]:
    """``structure`` (``read_shapes``'s) with each part's faces its mesher left without triangles (``made``: each
    part's mesh and those faces, by key), as a page reads it."""
    prototypes = []
    for prototype in structure["prototypes"]:
        unmeshed = {int(ordinal): said for ordinal, said in made[prototype["key"]][1].items()}
        if unmeshed:
            prototype = {**prototype, "unmeshed": sorted(unmeshed),
                         "unmeshedCheck": {str(ordinal): text for ordinal, text in sorted(unmeshed.items())}}
        prototypes.append(prototype)
    return {**structure, "prototypes": prototypes}


# --- the stills ------------------------------------------------------------------------------------------------


def _warm(preview: bool) -> None:
    from cad._engine.render.core import warm

    try:
        warm(preview)
    except Exception:  # noqa: BLE001 - nothing is drawn by it: the still's own frame says what fails
        pass


def _keep_light() -> None:
    from cad._engine.render.core import keep_light

    try:
        keep_light()
    except Exception:  # noqa: BLE001 - the stills are drawn: a light not kept is made again by the next process
        pass


def draw_each(document: Path, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
    """Each of ``stills`` (``snapshot.Still``) of the file at ``document`` drawn here (see the module): the PNG's bytes
    and what was drawn, as the stills' renderer reports it (``service.Held.draw``), with how the file was come by
    (``timings``). What is not drawn refused in one line (``snapshot.SnapshotRefused``), before any still is
    answered."""
    suffix = document.suffix.lower()
    _readable()
    return _drawn_here(document, stills, suffix)


def draw_held(document: Path, structure: dict[str, Any], buffers: dict[str, bytes], stills: list[Any],
              name: str | None = None) -> list[tuple[bytes, dict[str, Any]]]:
    """``draw_each`` of a document already read and meshed (a build's, held in this process's memory): its structure
    as a page reads it and each part's mesh by key, drawn here in software; ``name`` what refusals call it (its file's
    name by default). Refused as ``draw_each`` refuses."""
    from cad._engine.render.service import Held, _drawn

    _readable()
    warming = threading.Thread(target=_warm, args=(bool(stills and stills[0].preview),), daemon=True)
    warming.start()
    held = Held(document, name=name)
    try:
        held.hold(structure, buffers)
        drawn = _drawn(held, stills)
    finally:
        held.close()
    _keep_light()
    return drawn


def _readable() -> None:
    """Refused in one line where libcad, whose renderer draws every still, cannot be loaded here."""
    try:
        import cad._libcad
    except ImportError:
        raise _refused("a still is drawn by libcad's renderer, and libcad is not installed here") from None
    why = cad._libcad.unavailable()
    if why is not None:
        raise _refused(f"a still is drawn by libcad's renderer, which does not load here: {why}")


def _drawn_here(document: Path, stills: list[Any], suffix: str) -> list[tuple[bytes, dict[str, Any]]]:
    from cad._engine.progress import say
    from cad._engine.render.service import Held, _drawn

    say("scene", detail=document.name)
    # The renderer made ready for the first still's light while the file is read (``core.warm``); a drawing has none.
    if suffix != DRAWING:
        threading.Thread(target=_warm, args=(bool(stills and stills[0].preview),), daemon=True).start()
    held: Any = Held(document)
    started = time.perf_counter()
    if suffix in DOCUMENTS:
        structure, buffers, timings = read_document(document)
        held.hold(structure, buffers)
    elif suffix == DRAWING:
        from cad._engine.formats import FormatError
        from cad._engine.render.drawing import Held as Drawing

        held = Drawing(document)
        try:
            opened = held.open()
        except FormatError as error:
            raise _refused(str(error)) from None
        timings = {"readMs": opened["readMs"]}
    else:
        from cad._engine.formats import FormatError

        try:
            opened = held.open()
        except FormatError as error:
            raise _refused(str(error)) from None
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
