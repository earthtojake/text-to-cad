"""A still drawn in the process that asks for it: the file read by libcad here, each part's mesh taken from the
parts kept on disk by its geometry key or meshed here, and the picture drawn by the software renderer
(``core.CoreScene``, through ``service.Held``): no OpenGL, no display. A B-rep document's stills are its reader's
(``cad._engine.readers``), which draws them by the same component (``kept.Kept``); this is what a reader, and the
command that reaches none, draws by.

**What is drawn so** (``draw_each``): every still of a file -- an ``.xbf`` or a STEP, a mesh file or a robot its
reader reads (``formats.read``: numpy, zip and XML, Pillow; no kernel), and a DXF (``drawing.py``). What is not drawn
is refused in one line before anything is written (``snapshot.SnapshotRefused``): a file its reader refuses, in its
words; a still past what the renderer draws (``core.samples_for``); Preview seen from under its floor
(``core.PREVIEW_REFUSED``); and an install where libcad does not load.

**The read** (``read_shapes``, ``mesh_parts``): a document -- an ``.xbf`` or a STEP -- read by libcad, its structure
as a page reads it and each part's shape bytes by its geometry key; the parts whose meshes are kept nowhere meshed at
once on threads (each part's mesh the same bytes alone or not). What is kept of it is each part's mesh, by its key, in
the cache folder (``kept.Parts``: ``parts/``): a file another version of which was drawn before meshes only its parts
that are new, and a file unchanged meshes nothing. ``_reader`` names what decides a kept mesh's bytes, so a part kept
by a mesher that would make other bytes is never read back.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["draw_each", "measure_part", "mesh_parts", "meshed_structure", "parts_structure", "read_shapes"]

DOCUMENTS = (".xbf", ".step", ".stp")
DRAWING = ".dxf"


def _refused(text: str) -> Exception:
    """A still this process will not draw, in one line (``snapshot.SnapshotRefused``, of its source)."""
    from cad._engine.snapshot import SnapshotRefused

    return SnapshotRefused(text, part="source")


# --- the read --------------------------------------------------------------------------------------------------


def _wheel() -> bool:
    """Whether this process's libcad is a wheel's, which carries the digest of the core's sources its library and
    module were built from (``cad._libcad.SOURCES``), and not a checkout's, built again as its sources change."""
    import cad._libcad

    return cad._libcad.SOURCES is not None


def _library() -> list[Any]:
    """What names the build of libcad this process has: the digest of the core's sources its wheel carries
    (``cad._libcad.SOURCES``); in a checkout, which carries none, its library's size and time, so a library built
    again is another."""
    import cad._libcad

    if _wheel():
        return [cad._libcad.SOURCES]
    library = cad._libcad.library()
    try:
        stat = os.stat(library) if library is not None else None
    except OSError:
        stat = None
    return [stat and stat.st_size, stat and stat.st_mtime_ns]


def _reader() -> bytes:
    """What names the folder the meshes this process makes are kept in (``kept.Parts``): only what decides a mesh's
    bytes (``mesh_format.meshed_by``: libcad's library, the mesh's format, the mesher's number, the OCCT release and
    the tessellation), so every install on a computer whose library meshes the same bytes keeps them in one folder,
    whatever its release, its Python or how its files were laid down. In a checkout its library's size and time
    besides (``_library``): one built again reads nothing an earlier build kept. Read without loading the library."""
    from cad._engine.mesh_format import meshed_by

    named = meshed_by("native")
    if not _wheel():
        named += _library()
    return json.dumps(named).encode("utf-8")


def _structurer() -> bytes:
    """What names the structures this process's library makes (``giving.kept_structure``, ``cad._internal.pieces``):
    only what decides their bytes (``mesh_format.structured_by``), so every release whose library makes the same
    structure of a file reads the ones another kept; in a checkout its library's size and time besides
    (``_library``), as for its meshes (``_reader``). Read without loading the library."""
    from cad._engine.mesh_format import structured_by

    named = structured_by()
    if not _wheel():
        named += _library()
    return json.dumps(named).encode("utf-8")


def read_shapes(where: Path, data: bytes, digest: str, state: tuple[str, int]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """``data``, the file at ``where`` (an ``.xbf``, or a STEP whose bytes' digest is ``digest``; ``state`` its
    ``ids.stamp`` and size), read by libcad: its structure as the page reads it, before any part is meshed, and each
    part's shape bytes by its key. A file libcad refuses is refused in the engine's words."""
    structure, shapes, doc = open_shapes(where, data, digest, state)
    doc.close()
    return structure, shapes


def open_shapes(where: Path, data: bytes, digest: str, state: tuple[str, int],
                fetch: bool = True) -> tuple[dict[str, Any], dict[str, Any], Any]:
    """``read_shapes``, with the document libcad read left open (``cad._libcad.Document``, the caller's to close): what
    an export writes from without reading the file again. Read from ``data`` alone, an ``.xbf``'s build closure with
    it (its head's): no file is opened. Not ``fetch``: each part's index in the document by its key, in place of its
    shape bytes, which the open document holds (``kept.Shapes``)."""
    import cad._libcad

    from cad._engine import serve

    step = where.suffix.lower() != ".xbf"
    try:
        doc = cad._libcad.open(data, format="step" if step else "xbf", stem=where.stem)
        try:
            found = json.loads(doc.structure())
            shapes: dict[str, Any] = {}
            for prototype in found["prototypes"]:
                if prototype["key"] not in shapes:
                    shapes[prototype["key"]] = doc.shape_bytes(prototype["index"]) if fetch else prototype["index"]
        except BaseException:
            doc.close()
            raise
    except (cad._libcad.Refused, cad._libcad.Unavailable) as error:  # in the words every other verb says it in
        raise _refused(str(serve._unread(where, error))) from None
    if step and any(not key.startswith(f"step-{digest[:20]}-") for key in shapes):
        doc.close()
        raise _refused(f"{where.name}: libcad keyed its parts by another file's bytes")
    structure = serve._as_loaded(found, where, state)
    if not step:
        structure = serve._closed(structure, where, data)
    return structure, shapes, doc


def parts_structure(where: Path, document: Any, version: str, closure: str | None) -> dict[str, Any]:
    """The structure, as a page reads it, of ``document``: one libcad opened of a description and its parts
    (``cad._libcad.open_parts``) for the ``.xbf`` at ``where`` in the state ``version``, made as a file's is
    (``open_shapes``), its build closure the description's (``closure``, its text) where a file's is its head's."""
    from cad._engine import serve

    structure = serve._as_loaded(json.loads(document.structure()), where, (version, 0))
    return {**structure, "closure": json.loads(closure) if closure else None}


def mesh_parts(where: Path | None, shapes: dict[str, bytes], kept: Any = None,
               each: Any = None) -> dict[str, tuple[bytes, dict[str, str]]]:
    """Each of ``shapes`` (a part's shape bytes, by key) meshed by libcad, at once on threads (each part's mesh the
    same bytes alone or not): its mesh and the faces its mesher left without triangles, by key; or, where ``kept``
    (a key's mesh kept elsewhere, or None) finds it as its turn comes, that. ``each(key, made, found)``, where given,
    is told each part as its thread has it (``found``: ``kept`` found it), on that thread. A part libcad refuses is
    refused in its words, the file at ``where`` named (a still's refusal); with no ``where`` (an export's), in libcad's
    own."""
    import cad._libcad

    def meshed(key: str) -> tuple[bytes, dict[str, str]]:
        found = kept(key) if kept is not None else None
        if found is None:
            with cad._libcad.open_shape(shapes[key]) as part:  # a part of its own: parts are meshed at once, a document's in turn
                made = part.mesh(0), json.loads(part.unmeshed(0))
        else:
            made = found
        if each is not None:
            each(key, made, found is not None)
        return made

    keys = list(shapes)
    if not keys:
        return {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max(1, min(len(keys), os.cpu_count() or 1))) as threads:
            return dict(zip(keys, threads.map(meshed, keys)))
    except cad._libcad.Refused as error:
        if where is None:
            raise
        raise _refused(f"{where.name}: {error}") from None


def mesh_parts_within(keys: list[str], shape: Callable[[str], bytes], tolerance: float | None,
                      angle: float | None) -> dict[str, bytes] | None:
    """Each part of ``keys`` meshed by libcad to within an export's own ``tolerance`` (mm) and ``angle`` (degrees),
    its XBM2 buffer by key (``cad._libcad.Document.mesh_within``: the bytes ``engine.mesh.mesh_shape`` makes at
    them), at once on threads, each part handed to them as ``shape`` answers its shape bytes; None where libcad does
    not load -- none built, or one that is there and will not load (loaded here first, so its threads never meet
    that) -- and the caller meshes by the kernel. A part libcad refuses is refused in its words."""
    import cad._libcad

    if cad._libcad.unavailable(load=True) is not None:
        return None

    def meshed(data: bytes) -> bytes:
        with cad._libcad.open_shape(data) as part:  # a part of its own: parts are meshed at once, a document's in turn
            return part.mesh_within(0, tolerance, angle)

    if not keys:
        return {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max(1, min(len(keys), os.cpu_count() or 1))) as threads:
            made = {key: threads.submit(meshed, shape(key)) for key in keys}
            return {key: future.result() for key, future in made.items()}
    except cad._libcad.Unavailable:
        return None  # the install's refusal, never the part's: the kernel meshes them


def measure_part(shape: bytes) -> Any:
    """A part's facts as a whole, from its shape bytes, by libcad (``measure``: its volume, solids and box in its own
    frame), in a part of its own: parts are measured at once on threads, as they are meshed."""
    import cad._libcad

    with cad._libcad.open_shape(shape) as part:
        return json.loads(part.measure(0))


def part_elements(shape: bytes) -> bytes:
    """A part's whole element table (libcad's ``elements``: every face's, edge's and vertex's facts, by kind and
    ordinal, JSON), from its shape bytes, in a part of its own (``Kept.elements`` of a version held by its parts)."""
    import cad._libcad

    with cad._libcad.open_shape(shape) as part:
        return part.elements(0)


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
    # The renderer made ready for the first still's light while the file is read (``core.warm``); a drawing has none.
    # Over before they are answered, drawn or refused: in a script's worker the next build, profiled perhaps, runs
    # beside no thread of a still's (``profiling``).
    warming = None if suffix == DRAWING else _warming(stills)
    try:
        return _drawn_here(document, stills, suffix)
    finally:
        if warming is not None:
            warming.join()


def draw_held(document: Path, structure: dict[str, Any], buffers: dict[str, bytes], stills: list[Any],
              name: str | None = None) -> list[tuple[bytes, dict[str, Any]]]:
    """``draw_each`` of a document already read and meshed (a build's, held in this process's memory): its structure
    as a page reads it and each part's mesh by key, drawn here in software; ``name`` what refusals call it (its file's
    name by default). Refused as ``draw_each`` refuses."""
    from cad._engine.render.service import Held, _drawn

    _readable()
    warming = _warming(stills)  # over before they are answered, as ``draw_each``'s
    try:
        held = Held(document, name=name)
        try:
            held.hold(structure, buffers)
            drawn = _drawn(held, stills)
        finally:
            held.close()
    finally:
        warming.join()
    _keep_light()
    return drawn


def _warming(stills: list[Any]) -> threading.Thread:
    """``core.warm`` for the first of ``stills``, started on a thread of its own."""
    warming = threading.Thread(target=_warm, args=(bool(stills and stills[0].preview),), daemon=True)
    warming.start()
    return warming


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
    held: Any = Held(document)
    started = time.perf_counter()
    if suffix in DOCUMENTS:
        from cad._engine.render.kept import Kept, Parts

        kept = Kept(document, parts=Parts())
        update = kept.update()
        held = kept.held
        timings = {key: update[key] for key in ("readMs", "keyMs", "meshMs", "sceneMs") if key in update}
        timings["meshed"], timings["reused"] = update["meshed"], update["reused"]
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
