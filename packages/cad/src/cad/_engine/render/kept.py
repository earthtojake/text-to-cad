"""A document held in memory for reading, with no kernel (libcad alone): one file -- an ``.xbf`` or a STEP -- as its
read, each part's shape, each part's mesh by its geometry key, and the scene its stills are drawn from, kept between
versions of the file.

**A version** (``Kept.update``): the file at its path now, read by libcad (``stills.read_shapes``: its structure
as a page reads it and each part's shape bytes, by key), unless it is in the state last read (``ids.stamp``), when
nothing is read, or its bytes are those last read (their digest, taken only when the state changed), when nothing is
parsed. A part's key names its geometry, so a part whose key it held already is not meshed again: its mesh is
taken from memory (``meshes``: the process's one mesh cache, ``serve.MESHES``, unless another is given -- the
kernel's mesher and libcad's make a part's mesh the same bytes, so whichever made it is the one), else from the parts kept on disk (``Parts``), and
only the parts whose keys are new are meshed (``stills.mesh_parts``, at once on threads; one another process kept on
disk meanwhile, as a script's worker meshes the parts its run made, is read as its turn comes), then kept in both. The
stills' ``Held`` takes the version (``Held.hold``): the face groups of every part it shares with the last are kept,
the new ones made. A STEP's keys are made from its bytes' digest, so a STEP changed is meshed whole. Each update says
what it did and how long each stage took (``read``, ``key``, ``mesh``, ``scene``).

**A version taken from parts** (``Kept.take``): the document libcad opened of a build's description and the parts
given to it (``cad._libcad.open_parts``), which answers what the document read from the ``.xbf`` that build wrote
answers, and the state of that file (``ids.stamp``) it is the version of. Nothing is read of the file. What it holds
is carried by key: a part it held already keeps its shape bytes, its mesh, its facts and its face groups, and only the
parts whose keys are new are pulled from the document (their shape bytes). It is held as the file's version is, and
only while the file is in that state: a look at a file in another state (``read``) reads the file.

An export takes the version's meshes alone (``Kept.mesh``), no scene made; a still after it meshes nothing.

**A still** (``Kept.draw``) is drawn from what is held, by the same reader, the same mesher and the same renderer as
a file's still in the process that asks (``stills.draw_each``): the same picture, byte for byte.

**Memory.** What it holds of a document is its read (each part's shape bytes and the structure), each part's mesh
and the stills' face groups: about the file's size again in meshes. A holder that keeps its document open (a
reader's) keeps no shape bytes of its own: each part's are asked of the document as they are needed (``Shapes``),
libcad's copy the one held. A still draws on the holder's own thread, and
libcad's renderer keeps the samples of the last frame that thread drew (8 bytes a sample, 8 samples a pixel: 120 MB
at 1600x1200) for its next still, and the process keeps the look's light as the renderer made it (its cube map and
baked texels, and the bytes it was read back from: about 40 MB); ``idle`` (or ``draw(..., release=True)``) ends the
thread and gives both back, the light kept in the cache folder first, so the next still reads it back from there.

**The parts on disk** (``Parts``): each part's mesh and the faces its mesher left without triangles, one file a part
under the cache folder (``parts/<reader>/<two>/<digest of the key>.part``; where the cache folder refuses the write,
the spare one, ``places.spare_cache_dir``), its reader named only by what decides a mesh's bytes
(``stills._reader``: libcad's library, the mesh's format, the mesher's number, the OCCT release and the tessellation,
``mesh_format.meshed_by``), so a mesh is read back only by a mesher that would make the same bytes, and every install
of cad on the computer that would -- any release, any Python, its files linked or copied -- reads and writes the one
folder; a checkout's names its library's size and time besides, so a library built again reads nothing the one
before kept. Written whole beside its place and moved over it; a file not whole, or of another key, is no mesh. A
process that starts with them meshes no part one before it meshed. ``cad cache prune`` removes another reader's
folders, and the parts used longest ago past ``PARTS_BYTES`` (``cad._cli.cache``).
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

__all__ = ["Kept", "Parts", "Shapes"]

#: The part file's own format: a change to what it holds is another number, so no earlier one is read.
FORMAT = 1
MAGIC = b"CADPART\0"
_HEAD = struct.Struct("<8sII")  # magic, FORMAT, the header's JSON length; the mesh follows
#: The parts' facts a holder keeps, the oldest let go first.
FACTS_HELD = 4096


class Parts:
    """Each part's mesh kept on disk by its key (the module docstring), under ``root`` (the cache folder's
    ``parts``), in the folder of this process's reader; or of the reader ``reader`` names (``reader_folder``): the
    pages' (``cad._viewer.derived``), which keep what they derived the same way, in folders no command reads."""

    def __init__(self, root: Path | None = None, reader: str | None = None) -> None:
        from cad._state.places import cache_dir, spare_cache_dir

        if reader is None:
            from cad._engine.render.stills import _reader

            reader = reader_folder(_reader())
        self.reader = reader
        self.folder = (Path(root) if root is not None else cache_dir() / "parts") / self.reader
        # Where the cache folder refuses the write (a sandbox's), the spare one, laid out as it is.
        self.spare = spare_cache_dir() / "parts" / self.reader if root is None else None

    def path(self, key: str, folder: Path | None = None) -> Path:
        named = hashlib.blake2b(key.encode("utf-8"), digest_size=20).hexdigest()
        return (folder or self.folder) / named[:2] / f"{named}.part"

    def get(self, key: str) -> tuple[bytes, dict[str, str]] | None:
        """Part ``key``'s mesh and the faces its mesher left without triangles, from the cache folder, else the spare
        one; None where none is kept whole. One read is marked used (``places.used``: ``cad cache prune`` removes the
        parts used longest ago first)."""
        from cad._state.places import used

        for folder in (self.folder, self.spare):
            if folder is None:
                continue
            path = self.path(key, folder)
            found = self._read(path, key)
            if found is not None:
                used(path)
                return found
        return None

    @staticmethod
    def _read(path: Path, key: str) -> tuple[bytes, dict[str, str]] | None:
        try:
            data = path.read_bytes()
        except OSError:
            return None
        try:
            magic, form, length = _HEAD.unpack_from(data)
            if magic != MAGIC or form != FORMAT:
                return None
            header = json.loads(data[_HEAD.size:_HEAD.size + length])
            buffer = data[_HEAD.size + length:]
            if header.get("key") != key or header.get("bytes") != len(buffer):
                return None
            return buffer, dict(header.get("unmeshed") or {})
        except (struct.error, ValueError, TypeError, AttributeError):
            return None

    def has(self, key: str) -> bool:
        """Whether a file is kept for ``key``, in the cache folder or the spare one (not read: ``get`` checks it)."""
        return any(folder is not None and self.path(key, folder).is_file() for folder in (self.folder, self.spare))

    def drop(self, key: str) -> None:
        """What is kept for ``key`` removed, where it is."""
        for folder in (self.folder, self.spare):
            if folder is not None:
                try:
                    self.path(key, folder).unlink()
                except OSError:
                    pass

    def put(self, key: str, buffer: bytes, unmeshed: dict[str, str]) -> bool:
        """Part ``key``'s mesh kept, written whole beside its place and moved over it: in the cache folder, else the
        spare one. False where neither can be written."""
        from cad._engine.atomic_replace import replace_atomic, staging
        from cad._state.places import make_spare_cache_dir

        header = json.dumps({"key": key, "bytes": len(buffer), "unmeshed": unmeshed},
                            separators=(",", ":")).encode("utf-8")
        for folder in (self.folder, self.spare):
            if folder is None or (folder is self.spare and make_spare_cache_dir() is None):
                continue
            path = self.path(key, folder)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with staging(path) as temporary:
                    with open(temporary, "wb") as handle:
                        handle.write(_HEAD.pack(MAGIC, FORMAT, len(header)))
                        handle.write(header)
                        handle.write(buffer)
                    replace_atomic(temporary, path)
            except OSError:
                continue
            return True
        return False


def reader_folder(named: bytes) -> str:
    """The folder a reader keeps its parts in (``parts/<reader>``), from what names it."""
    return hashlib.blake2b(named, digest_size=10).hexdigest()


def page_reader(module: str) -> str:
    """The folder the viewer's pages keep what they derived of a document in (``cad._viewer.derived``), under
    ``parts``: a reader's of its own, named by the module those pages read with (``module``, its SHA-256), which no
    command reads. Their meshes too, but where a wheel's module made them (``page_meshes``)."""
    return reader_folder(json.dumps(["page", module]).encode("utf-8"))


def page_meshes(module: str, carried: str | None) -> str:
    """The folder the viewer's pages of module ``module`` keep the meshes they made in: where it is ``carried``, the
    module cad's wheel carries (built from the same core as its library, ``stills._wheel``), the one named by
    what decides a mesh's bytes (``mesh_format.meshed_by``, made by the ``wasm`` mesher), which every install whose
    module meshes the same bytes shares; else -- a checkout's module, built again as its sources change, or another
    build a viewer was pointed at -- the module's own (``page_reader``)."""
    from cad._engine.render.stills import _wheel

    if not _wheel() or module != carried:
        return page_reader(module)
    return mesher_folder("wasm")


def page_structures(module: str, carried: str | None) -> str:
    """The folder the viewer's pages of module ``module`` keep the structures they made in: where it is ``carried``,
    the module cad's wheel carries, the one named by what decides a structure's bytes (``structurer_folder``), which
    the library and every module of the same numbers make alike, so a page of a later release reads the structures
    an earlier one kept; else -- a checkout's module, or another build a viewer was pointed at -- the module's own
    (``page_reader``)."""
    from cad._engine.render.stills import _wheel

    if not _wheel() or module != carried:
        return page_reader(module)
    return structurer_folder()


def structurer_folder() -> str:
    """What names the structures a wheel's library and module make (``mesh_format.structured_by``): a folder of the
    pages' structures (``page_structures``), and what a server that keeps a page's structures names them by
    (``pieces_json``)."""
    from cad._engine.mesh_format import structured_by

    return reader_folder(json.dumps(structured_by()).encode("utf-8"))


def mesher_folder(mesher: str) -> str:
    """The folder the meshes ``mesher`` makes are kept in where only what decides their bytes names it
    (``mesh_format.meshed_by``): every install whose ``mesher`` meshes the same bytes keeps them there, and a server
    that keeps a page's meshes names them by it (``pieces_json``)."""
    from cad._engine.mesh_format import meshed_by

    return reader_folder(json.dumps(meshed_by(mesher)).encode("utf-8"))


def pieces_json() -> str:
    """What names the meshes a wheel's library makes (``mesher_folder("native")``) and its structures
    (``structurer_folder``), as the hosted service's machine and its Worker both read them
    (``apps/hosted/builder/pieces.generated.json``): a revision's meshes are answered to a page while the service's
    library meshes the same bytes, and its structure while it makes the same structures, whatever module of the page
    they were kept beside."""
    from cad._engine.mesh_format import meshed_by, structured_by

    return json.dumps({"meshed_by": meshed_by("native"), "mesher": mesher_folder("native"),
                       "structured_by": structured_by(), "structurer": structurer_folder()}, indent=2) + "\n"


class Shapes(Mapping):
    """Each part's shape bytes, by key, as the document libcad holds open answers them (``Document.shape_bytes``, of
    each key's ``index``), fetched as they are asked for: libcad's one copy of them, none kept here. Closed with its
    document (``close``, the holder's); a part asked of it then is none (a ``KeyError``), so a thread that reads it
    while another lets the version go finds it gone, never a closed document."""

    def __init__(self, document: Any, index: dict[str, int]) -> None:
        self.document: Any = document
        self.index = index
        self.lock = threading.Lock()

    def __getitem__(self, key: str) -> bytes:
        at = self.index[key]
        with self.lock:
            if self.document is None:
                raise KeyError(key)
            return self.document.shape_bytes(at)

    def __iter__(self) -> Iterator[str]:
        return iter(self.index)

    def __reversed__(self) -> Iterator[str]:
        return reversed(self.index)

    def __len__(self) -> int:
        return len(self.index)

    def __contains__(self, key: object) -> bool:
        return key in self.index

    def close(self) -> None:
        with self.lock:
            document, self.document = self.document, None
        if document is not None:
            document.close()


class Kept:
    """The document at ``path`` held for reading (the module docstring): ``update`` takes the file's version now,
    or one taken from parts (``take``),
    ``draw`` draws stills of it, ``idle`` gives back what its stills allocated, ``close`` lets go of its scenes too. ``parts``: the parts kept on disk (``Parts``),
    or None for none; ``meshes``: the meshes in memory (a ``serve.MeshCache``; the process's own by default);
    ``prune``: the meshes of parts neither this version nor the one before holds dropped from them at each version (a
    holder's own cache, as a document's reader keeps it); ``open_document``: the document libcad read kept open for
    ``export`` (a reader's), and each part's shape bytes asked of it as they are needed (``Shapes``: libcad's one copy
    of them), else closed once read, each part's bytes kept here. Not for two threads at once, but for ``shapes``,
    which another thread may read as it is (``Shapes``)."""

    def __init__(self, path: str | os.PathLike, *, parts: Parts | None = None, meshes: Any = None,
                 prune: bool = False, open_document: bool = False) -> None:
        from cad._engine.render.service import Held
        from cad._engine.serve import MESHES

        self.path = Path(path).resolve()
        self.parts = parts
        self.meshes = MESHES if meshes is None else meshes
        self.prune = prune
        self.digest: str | None = None  # of the bytes last read
        self.version: str | None = None
        self.held_from: str | None = None  # how the version held came: ``file`` (``read``) or ``parts`` (``take``)
        self.files_read = 0  # how often the file's bytes were read (``read``)
        self.read_structure: dict[str, Any] | None = None  # as a page reads it, before any part is meshed
        self.structure: dict[str, Any] | None = None  # the same, each part's unmeshed faces with it, once its scene is held
        # Each part's mesh and the faces its mesher left without triangles, by key, once the version is meshed.
        self.made: dict[str, tuple[bytes, dict[str, str]]] | None = None
        # The version as libcad read it, left open (``cad._libcad.Document``): what an export writes from (``export``).
        self.document: Any = None
        self.open_document = open_document  # whether ``document`` is kept: else each version's is closed once read
        self.given: dict[int, bool] = {}  # the parts of ``document`` given their meshes, by index
        self.shapes: Mapping[str, bytes] = {}  # each part's shape bytes, by key (``Shapes`` with ``open_document``)
        self.before: set[str] = set()  # what the version before's meshes are kept by (``_kept_by``)
        self.kept_by: dict[str, str] = {}  # what each part's mesh is kept by, by its key, once found
        self.facts: OrderedDict[str, Any] = OrderedDict()  # each part's facts as a whole, by its geometry
        self.summaries: dict[bool, str] = {}  # the version's summary as JSON, measured and not (``summary``)
        self.held = Held(self.path)
        self.warmed = False
        self.drawer: Any = None  # the thread its stills are drawn on (``idle``)

    def read(self) -> dict[str, Any]:
        """The file's version now read, nothing meshed (the module docstring): its structure (``read_structure``) and
        each part's shape bytes. What it did: ``changed`` (False: the file is in the state held, or holds the bytes
        held), and ``readMs`` where it looked at the bytes. Refused as a file's still is
        (``snapshot.SnapshotRefused``) where libcad cannot read it; what is held then stays as it was. A file a build
        is renaming over at that moment is read once the rename is done (``atomic_replace.open_read``)."""
        from cad._engine.atomic_replace import open_read
        from cad._engine.ids import stamp
        from cad._engine.render.stills import _readable

        _readable()
        clock = time.perf_counter()
        with open_read(self.path) as handle:
            stat = os.fstat(handle.fileno())
            version = stamp(stat)
            if version == self.version:
                return {"changed": False}
            data = handle.read()
        self.files_read += 1
        return self._held_as(data, version, clock)

    def take(self, document: Any, version: str, closure: str | None = None) -> dict[str, Any]:
        """The version libcad opened of a description and its parts held from now on, nothing meshed (the module
        docstring): ``document`` (a ``cad._libcad.Document`` of ``open_parts``, the holder's from now on: kept open
        with ``open_document``, else closed here), the version of the file at ``path`` in the state ``version``
        (``ids.stamp``), with the build closure the description says (``closure``, its text). What it did, as
        ``read`` says it, and ``pulled``: the parts whose shape bytes were taken from the document, the ones it did
        not hold. What made an element (``fact``'s ``made_by``) is still asked of the file, which that state is of."""
        from cad._engine.render.stills import _readable, parts_structure

        _readable()
        clock = time.perf_counter()
        try:
            structure = parts_structure(self.path, document, version, closure)
            index: dict[str, int] = {}
            for prototype in structure["prototypes"]:
                index.setdefault(prototype["key"], prototype["index"])
            shapes: Mapping[str, bytes]
            if self.open_document:
                shapes = Shapes(document, index)
                pulled = sum(1 for key in index if key not in self.shapes)
                # A part given by its key is that key's geometry: what it held kept by the key alone is carried.
                carried = {key: by for key, by in self.kept_by.items() if key in index and by == key}
            else:
                shapes = {key: self.shapes.get(key) or document.shape_bytes(at) for key, at in index.items()}
                pulled = sum(1 for key, shape in shapes.items() if self.shapes.get(key) is not shape)
                carried = {key: by for key, by in self.kept_by.items()
                           if key in shapes and shapes[key] is self.shapes.get(key)}
        except BaseException:
            document.close()
            raise
        self._let_go()
        if not self.open_document:
            document.close()
            document = None
        self.document, self.given = document, {}
        self.before = set(self.kept_by.values())
        self.kept_by = carried
        self.version, self.read_structure, self.shapes, self.digest = version, structure, shapes, None
        self.held_from = "parts"
        self.structure = self.made = None  # not meshed yet
        self.summaries = {}
        return {"changed": True, "pulled": pulled, "readMs": _ms(clock, time.perf_counter())}

    def _held_as(self, data: bytes, version: str, clock: float) -> dict[str, Any]:
        """``data`` in the state ``version`` held from now on, read by libcad unless they are the bytes held
        (``read``, ``take``)."""
        from cad._engine.render.stills import open_shapes

        step = self.path.suffix.lower() != ".xbf"
        digest = hashlib.blake2b(data, digest_size=20).hexdigest()
        if digest == self.digest and self.read_structure is not None:
            # The same bytes in another state (touched, copied over): what is held is this version, its read the
            # same one, saying the state it is in now.
            self.version, self.held_from = version, "file"
            self.read_structure["version"] = version
            if self.structure is not None:
                self.structure = {**self.structure, "version": version}
            return {"changed": False, "readMs": _ms(clock, time.perf_counter())}
        structure, found, document = open_shapes(self.path, data, digest if step else "", (version, len(data)),
                                                 fetch=not self.open_document)
        self._let_go()
        shapes: Mapping[str, bytes] = found
        if self.open_document:
            shapes = Shapes(document, found)
        else:
            document.close()
            document = None
        self.document, self.given = document, {}
        self.before = set(self.kept_by.values())
        self.kept_by = {}
        self.version, self.read_structure, self.shapes, self.digest = version, structure, shapes, digest
        self.held_from = "file"
        self.structure = self.made = None  # not meshed yet
        self.summaries = {}
        return {"changed": True, "readMs": _ms(clock, time.perf_counter())}

    def _let_go(self) -> None:
        """The document of the version held closed, its ``Shapes`` with it."""
        if isinstance(self.shapes, Shapes):
            self.shapes.close()
        elif self.document is not None:
            self.document.close()
        self.document = None

    def state(self) -> str:
        """The state what is read of the document now is of (``ids.stamp``): its file's."""
        from cad._engine.ids import stamp

        return stamp(self.path.stat())

    def mesh(self, told: Any = None) -> dict[str, Any]:
        """The file's version now taken (``read``) and each of its parts' meshes found (``made``), no scene made (the
        module docstring): what an export writes from. Each part meshed now is kept on disk as its thread has it, and
        ``told(key)``, where given, hears it then (a page's read of it finds it as it comes). What it did: ``changed``
        (False: the version held was meshed already), the distinct parts (``parts``), how many were ``meshed`` now and
        how many ``reused`` (``memory``, ``disk``), and each stage's milliseconds (``readMs``, ``keyMs``,
        ``meshMs``)."""
        from cad._engine.render.stills import mesh_parts
        from cad._engine.serve import _kept_by

        found = self.read()
        if self.made is not None:
            return {**found, "changed": False, "parts": len(self.shapes), "meshed": 0,
                    "reused": {"memory": len(self.shapes), "disk": 0}}
        read = time.perf_counter()
        shapes = self.shapes
        # Each part's mesh is kept by what the file holds for its key (``serve._kept_by``): a key a file's claims made
        # of several geometries is another file's mesh in no cache, in memory or on disk.
        carried = self.kept_by
        by = self.kept_by = {key: carried.get(key) or _kept_by(key, shapes[key]) for key in shapes}
        made: dict[str, tuple[bytes, dict[str, str]]] = {}
        memory = disk = 0
        new: dict[str, bytes] = {}
        for key in shapes:
            buffer = self.meshes.get(by[key])
            if buffer is not None:
                made[key] = (buffer, dict(self.meshes.unmeshed(by[key]) or {}))
                memory += 1
                continue
            found_on_disk = self.parts.get(by[key]) if self.parts is not None else None
            if found_on_disk is not None:
                made[key] = found_on_disk
                disk += 1
                continue
            new[key] = shapes[key]
        keyed = time.perf_counter()
        # A part another process meshes meanwhile (a script's worker, behind its run: ``giving``) is read, not meshed.
        late: set[str] = set()

        def kept(key: str) -> tuple[bytes, dict[str, str]] | None:
            found = self.parts.get(by[key]) if self.parts is not None else None
            if found is not None:
                late.add(key)
            return found

        def each(key: str, mesh: tuple[bytes, dict[str, str]], found: bool) -> None:
            if self.parts is not None and not found and not self.parts.has(by[key]):
                self.parts.put(by[key], *mesh)
            if told is not None:
                told(key)

        meshed = mesh_parts(self.path, new, kept, each)
        made.update(meshed)
        for key, (buffer, unmeshed) in made.items():
            self.meshes.put(by[key], buffer, unmeshed)
        disk += len(late)
        if self.prune:
            keeping = set(by.values()) | self.before
            self.meshes.drop([key for key in self.meshes.keys() if key not in keeping])
        self.made = made
        return {"changed": True, "parts": len(shapes), "meshed": len(meshed) - len(late),
                "reused": {"memory": memory, "disk": disk},
                "readMs": found.get("readMs", 0), "keyMs": _ms(read, keyed), "meshMs": _ms(keyed, time.perf_counter())}

    def update(self) -> dict[str, Any]:
        """The file's version now taken and meshed (``mesh``) and its stills' scene held (the module docstring). What
        it did: ``mesh``'s answer, ``changed`` False where the version's scene was held already, and the face groups
        the scene made and kept, with its milliseconds (``sceneMs``)."""
        from cad._engine.render.stills import meshed_structure

        found = self.mesh()
        if self.structure is not None:
            return found
        assert self.made is not None
        meshing = time.perf_counter()
        structure = {**meshed_structure(self.read_structure, self.made), "path": str(self.path),
                     "version": self.version}
        held = self.held.hold(structure, {key: buffer for key, (buffer, _unmeshed) in self.made.items()})
        self.structure = structure
        return {**found, "changed": True, "groups": {"made": held["made"], "kept": held["kept"]},
                "readMs": found.get("readMs", 0), "keyMs": found.get("keyMs", 0), "meshMs": found.get("meshMs", 0),
                "sceneMs": _ms(meshing, time.perf_counter())}

    def export(self, destinations: list[Path], tell: Any = None) -> tuple[list[tuple[bytes, dict[str, Any]]], dict[str, Any] | None]:
        """The file's version now (``read``) written as each of ``destinations`` (``api.occt_exports``) from the
        document it read, no second read: a mesh file (STL, 3MF, GLB) from the parts' meshes (``mesh``: those held,
        the new ones meshed now), given to libcad's writers (``Document.give_mesh``), so they mesh nothing; a STEP
        from the document alone. Each one's bytes and row, and what ``mesh`` did (None where nothing was meshed for
        it)."""
        from cad._engine.api import occt_exports
        from cad._engine.export import kind_of

        self.read()
        if self.document is None:
            raise RuntimeError("no document is kept open: hold it with open_document")
        done = None
        if any(kind_of(target) != "step" for target in destinations):
            done = self.mesh()
            assert self.made is not None
            for prototype in self.read_structure["prototypes"]:
                given = self.made.get(prototype["key"])
                if given is not None and not self.given.get(prototype["index"]):
                    self.document.give_mesh(prototype["index"], given[0], json.dumps(given[1], separators=(",", ":")))
                    self.given[prototype["index"]] = True
        return occt_exports(self.path, destinations, tell, document=self.document), done

    # --- an inspection's facts ------------------------------------------------------------------------------

    def inspected(self, version: str | None = None) -> dict[str, Any]:
        """The structure an inspection reads of the file's version now (``read``): its parameters as a page reads
        them, none said writable (no worker's record is read here), and nothing meshed. ``version``: the version an
        inspection began on, refused where the file is another now."""
        from cad._engine import parameters

        self.read()
        if version is not None and version != self.version:
            raise ValueError(f"{self.path} changed during inspection; inspect it again")
        structure = dict(self.read_structure or {})
        structure["parameters"] = parameters.served(structure.get("parameters"), live=None)
        return structure

    def summary(self, version: str | None = None, measured: bool = True, counted: Any = None) -> dict[str, Any]:
        """What ``cad inspect`` says of the file's version now (``api.summary_of``, its parts' facts measured with
        it unless not ``measured``), computed once for the version and kept; with what of its structure the asking
        process reads beside it (``structure``: its name, path, version and closure). ``counted(done, total, name)``
        told each part's facts as ``measured`` tells them, by the part's name."""
        from cad._engine.api import summary_of

        structure = self.inspected(version)
        head = {name: structure.get(name) for name in ("name", "path", "version", "closure")}
        names: dict[str, str] = {}
        for prototype in structure.get("prototypes") or []:
            names.setdefault(prototype["key"], str(prototype.get("name") or ""))
        told = None if counted is None else (lambda done, total, key: counted(done, total, names.get(key, "")))
        found = self.summaries.get(measured)
        if found is None:
            each: dict[str, Any] = {}
            if measured and names:
                each = self.measured(None, version, told)
            found = self.summaries[measured] = json.dumps(summary_of(structure, each, measured))
        elif measured and told is not None and self.shapes:
            # Every part's facts held: told at once, as ``measured`` tells them.
            told(len(self.shapes), len(self.shapes), next(reversed(self.shapes)))
        return {"structure": head, "summary": json.loads(found)}

    def measured(self, keys: list[str] | None = None, version: str | None = None,
                 counted: Any = None) -> dict[str, Any]:
        """Each part's facts as a whole (libcad's ``measure``: its volume, solids and box in its own frame), by its
        key: of ``keys``, else of every part the file holds now. Each is kept by its geometry (``serve._kept_by``,
        the rules facts are made by with it), so a part is measured once across versions, the new ones on threads;
        ``counted(done, total, key)`` told the ones held at once, then each as it is measured. A part the file does
        not hold is a ``KeyError``."""
        import concurrent.futures

        from cad._engine.render.stills import measure_part
        from cad._engine.serve import _held, _kept_by

        self.inspected(version)
        wanted = list(dict.fromkeys(self.shapes if keys is None else keys))
        for key in wanted:
            if key not in self.shapes:
                raise KeyError("no such part")
        for key in wanted:
            if key not in self.kept_by:
                self.kept_by[key] = _kept_by(key, self.shapes[key])
        by = {key: _held(self.kept_by[key]) for key in wanted}
        found = {key: self.facts[by[key]] for key in wanted if by[key] in self.facts}
        for key in found:
            self.facts.move_to_end(by[key])

        def tell(key: str) -> None:
            if counted is not None:
                counted(len(found), len(wanted), key)

        if found:
            tell(next(reversed(found)))
        fresh = [key for key in wanted if key not in found]
        if fresh:
            with concurrent.futures.ThreadPoolExecutor(max(1, min(len(fresh), os.cpu_count() or 1))) as threads:
                futures = {threads.submit(measure_part, self.shapes[key]): key for key in fresh}
                for future in concurrent.futures.as_completed(futures):
                    key = futures[future]
                    found[key] = self.facts[by[key]] = future.result()
                    tell(key)
            while len(self.facts) > FACTS_HELD:
                self.facts.popitem(last=False)
        return {key: found[key] for key in wanted}

    def fact(self, key: str, kind: str, ordinal: int, version: str | None = None) -> dict[str, Any]:
        """What libcad measures of one face, edge or vertex of part ``key`` now (``serve._topology_fact``), with,
        of an ``.xbf``, ``made_by``: what made the element, as the
        record its build wrote in the file says it of the element's name (``provenance.made_by``), else None. A part
        the file does not hold, or an ordinal past its elements, is a ``KeyError`` saying so."""
        from cad._engine import provenance
        from cad._engine.serve import _topology_fact

        self.inspected(version)
        if key not in self.shapes:
            raise KeyError("no such part")
        found = _topology_fact(key, self.shapes[key], kind, (ordinal,))
        if self.path.suffix.lower() == ".xbf":
            structure = self.read_structure or {}
            prototype = next((p for p in structure.get("prototypes") or [] if p["key"] == key), {})
            name = (prototype.get(f"{kind}Names") or {}).get(str(ordinal))
            try:
                found["made_by"] = provenance.made_by(self.path, key, name, structure.get("closure"))
            except Exception:  # noqa: BLE001 - what made it never fails the facts
                found["made_by"] = None
        return found

    def draw(self, stills: list[Any], *, release: bool = False) -> list[tuple[bytes, dict[str, Any]]]:
        """Each of ``stills`` (``snapshot.Still``) drawn from what is held (``update`` first): the PNG's bytes and
        the report, as ``stills.draw_each`` draws them of the same file. Drawn on the holder's own drawing thread
        (``idle``); ``release``: what the stills allocated given back once they are drawn (``idle``)."""
        if self.structure is None:
            raise RuntimeError("nothing is held: update first")
        if self.drawer is None:
            import concurrent.futures

            self.drawer = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="cad-stills")
        try:
            return self.drawer.submit(self._draw, stills).result()
        finally:
            if release:
                self.idle()

    def _draw(self, stills: list[Any]) -> list[tuple[bytes, dict[str, Any]]]:
        from cad._engine.render.service import _drawn
        from cad._engine.render.stills import _keep_light, _warm

        if not self.warmed:
            _warm(bool(stills and stills[0].preview))
            self.warmed = True
        drawn = _drawn(self.held, stills)
        _keep_light()
        return drawn

    def idle(self) -> None:
        """What the stills allocated given back: libcad's renderer keeps a frame's samples -- each one's depth and
        colour, 8 bytes a sample, 8 samples a pixel: 120 MB at 1600x1200 -- for the next still drawn by the same
        thread (unless they pass 64 MB each), so stills are drawn on a thread of the holder's own, which ends here, and
        those samples with it; and the process's light, the look's image and the shadow map (``core.release``), which
        the next still reads back from the cache folder (``core.keep_light`` kept it). The next still starts another
        thread. The read, the meshes and the scene stay."""
        drawer, self.drawer = self.drawer, None
        if drawer is not None:
            from cad._engine.render.core import release

            try:
                drawer.submit(release).result()
            finally:
                drawer.shutdown(wait=True)
            self.warmed = False

    def close(self) -> None:
        """The scenes let go (``Held.close``) and what the stills allocated (``idle``); the read and the meshes
        stay."""
        self.idle()
        self.held.close()


def _ms(start: float, end: float) -> int:
    return round((end - start) * 1000)
