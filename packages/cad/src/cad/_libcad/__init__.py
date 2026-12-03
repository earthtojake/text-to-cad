"""libcad: what is read from a kernel file (an .xbf, a STEP) or a drawing (a DXF), answered by one C++ core on OCCT.

The same source (packages/libcad) is built twice: natively, as the library this package loads with ctypes
(``open``), and into the WebAssembly modules a page runs (``modules``). cad's wheel carries both, built from the same
core as this loader, beside it (``library``, ``modules``); a checkout reads what packages/libcad's scripts built into
its ``dist/``. Bytes in, bytes out: a document's structure and a part's facts are
JSON, its mesh an XBM2 buffer, its exports the files themselves; nothing here parses them.

    import cad._libcad
    with cad._libcad.open(data, format="step") as doc:
        structure = doc.structure()
        mesh = doc.mesh(0)
        data = doc.shape_bytes(0)
    with cad._libcad.open_shape(data) as part:   # a part's shape bytes, by themselves
        facts = part.measure(0)
    with cad._libcad.open(data, format="dxf") as drawing:
        payload = drawing.drawing()           # the drawing flattened, JSON (include/libcad.h, cad_drawing)
    png = cad._libcad.render(scene, payloads)    # a still drawn in software (include/libcad.h, cad_render)
    glb = cad._libcad.convert(data, "stl", "glb", name="part.stl")  # a mesh file as another (cad_convert_mesh)
    packed = cad._libcad.zip([("3D/3dmodel.model", text)])  # texts zipped as the core's 3MF is (cad_zip)

A call the core refuses raises ``Refused`` with the core's one line. Calls on different documents may run at once,
from any threads (ctypes lets go of the GIL); calls on one document run one after another.
"""
from __future__ import annotations

import ctypes
import sys
import weakref
from pathlib import Path

__all__ = ["ABI", "Document", "MESHES", "Refused", "Unavailable", "convert", "library", "modules", "occt_version",
           "open", "open_shape", "render", "unavailable", "zip"]

# The C ABI this package speaks (include/libcad.h's CAD_ABI_VERSION): a checkout's library of another is refused.
ABI = 4

_HERE = Path(__file__).resolve().parent
_NAMES = {"linux": "libcad.so", "darwin": "libcad.dylib", "win32": "libcad.dll"}
_KINDS = {"face": 0, "edge": 1, "vertex": 2}
_EXPORTS = {"step": "cad_step", "stl": "cad_stl", "3mf": "cad_3mf", "glb": "cad_glb"}
# The mesh files one is converted between (``convert``).
MESHES = ("stl", "3mf", "glb")
_PARTS = ("cad_shape_bytes", "cad_mesh", "cad_unmeshed", "cad_groups", "cad_elements", "cad_measure")
_ANSWERS = ("cad_structure", *_PARTS, "cad_fact", *_EXPORTS.values(), "cad_drawing")
# A checkout of the package (an editable install, ``uv sync``'s): the built files are where its scripts leave them.
_TREE = _HERE.parents[3] / "libcad" if (_HERE.parents[3] / "libcad" / "include" / "libcad.h").is_file() else None
# The digest of the core's sources the wheel's library and modules were built from (packages/libcad/scripts/sources.py),
# which cad's wheel carries; None in a checkout, whose sources are the tree as it is (sources.py prints their digest).
SOURCES = (_HERE / "SOURCES").read_text(encoding="utf-8").strip() if (_HERE / "SOURCES").is_file() else None


class Refused(Exception):
    """What the core refused, in its own line (cad_last_error)."""


class Unavailable(Refused):
    """This install has no native library to read with (``unavailable`` says why): a refusal of the install, never of
    the file it was asked to read."""


def library() -> Path | None:
    """The native library: the one cad's wheel carries beside this package; in a checkout, the one packages/libcad's
    ``scripts/library.sh`` built into its ``dist/``, or None before it has."""
    name = _NAMES.get(sys.platform, _NAMES["linux"])
    if _TREE is None:
        return _HERE / name
    found = _TREE / "dist" / name
    return found if found.is_file() else None


def unavailable(load: bool = False) -> str | None:
    """Why this install has no native reader, in one line, or None where it has one: a checkout before its
    ``scripts/library.sh`` has built the library, or one built from another core than this package's; a library that
    does not load (the loader's reason: a system library it needs missing, say). The library is found, not loaded,
    unless ``load`` asks (the first read loads it, ``_core``): without it, a load is said only once one has failed in
    this process."""
    if library() is None:
        return f"libcad's native library is not built in {_TREE}: its scripts/library.sh builds it into dist/"
    if load and _loaded is None and _failed is None:
        try:
            _core()
        except Unavailable:
            pass
    return _failed


def _stale(found: Path, what: str) -> str:
    """A checkout's library built from another core than this package's (``what`` it is), in one line: what makes it
    again. cad's wheel carries the library built with this package, so an install never meets one."""
    return (f"libcad's native library {found.name} {what}: it was built from another core (its scripts/library.sh "
            f"in {_TREE} builds it again)")


def modules() -> Path:
    """The folder of the page's WebAssembly module (libcad.wasm), its manifest (manifest.json: the module's file,
    SHA-256 and size), OCCT's licence texts and the notice, for whoever serves the page; in a checkout of the package,
    its ``dist/``, where its ``scripts/core.sh`` builds the module, with the manifest and the texts laid out there
    (``_modules``), refused in one line before the module is built."""
    if _TREE is None:
        return _HERE / "modules"
    from cad._libcad import _modules

    if not _modules.built(_TREE / "dist"):
        raise Refused(f"libcad's page module is not built in {_TREE}: its scripts/core.sh builds it into dist/")
    return _modules.lay_out(_TREE / "dist", _TREE / "licenses")


_loaded: ctypes.CDLL | None = None
# Why the library could not be taken, once that was found in this process (``_core``): ``unavailable``'s line.
_failed: str | None = None


def _core() -> ctypes.CDLL:
    """The native library, loaded once (a checkout's checked to speak this package's ABI); ``Unavailable`` where this
    install has none to read with (``unavailable``), said once found and remembered."""
    global _loaded, _failed
    if _loaded is not None:
        return _loaded
    reason = _failed or unavailable()
    if reason is not None:
        raise Unavailable(reason)
    found = library()
    try:
        lib = ctypes.CDLL(str(found))
        lib.cad_abi_version.restype = ctypes.c_uint32
        speaks = lib.cad_abi_version()
    except (OSError, AttributeError) as error:  # not loadable here, or no library of this core's
        _failed = f"libcad's native library {found.name} does not load: {error}"
        raise Unavailable(_failed) from None
    if _TREE is not None and speaks != ABI:
        _failed = _stale(found, f"speaks ABI {speaks}, and this package speaks ABI {ABI}")
        raise Unavailable(_failed)
    lacking = [name for name in ("cad_open_shape", "cad_open_dxf", *_ANSWERS, "cad_render", "cad_convert_mesh",
                                 "cad_xbf", "cad_zip", "cad_give_mesh", "cad_occt_version") if not hasattr(lib, name)]
    if _TREE is not None and lacking:
        _failed = _stale(found, f"lacks {', '.join(lacking)}, which ABI {ABI} declares")
        raise Unavailable(_failed)
    u32p = ctypes.POINTER(ctypes.c_uint32)
    lib.cad_last_error.restype = ctypes.c_char_p
    lib.cad_occt_version.restype = ctypes.c_char_p
    lib.cad_free.argtypes = [ctypes.c_void_p]
    lib.cad_close.argtypes = [ctypes.c_int32]
    for name in ("cad_open_xbf", "cad_open_step"):
        getattr(lib, name).argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
        getattr(lib, name).restype = ctypes.c_int32
    for name in ("cad_open_shape", "cad_open_dxf"):
        getattr(lib, name).argtypes = [ctypes.c_char_p, ctypes.c_uint32]
        getattr(lib, name).restype = ctypes.c_int32
    for name in _ANSWERS:
        getattr(lib, name).restype = ctypes.c_void_p
    lib.cad_structure.argtypes = [ctypes.c_int32, u32p]
    for name in _PARTS:
        getattr(lib, name).argtypes = [ctypes.c_int32, ctypes.c_int32, u32p]
    lib.cad_fact.argtypes = [ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, u32p]
    for name in (*_EXPORTS.values(), "cad_drawing"):
        getattr(lib, name).argtypes = [ctypes.c_int32, u32p]
    lib.cad_render.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32, u32p]
    lib.cad_render.restype = ctypes.c_void_p
    lib.cad_convert_mesh.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                    ctypes.c_uint32, u32p]
    lib.cad_convert_mesh.restype = ctypes.c_void_p
    lib.cad_xbf.argtypes = [ctypes.c_int32, ctypes.c_char_p, ctypes.c_uint32, u32p]
    lib.cad_xbf.restype = ctypes.c_void_p
    lib.cad_zip.argtypes = [ctypes.c_char_p, ctypes.c_uint32, u32p]
    lib.cad_give_mesh.argtypes = [ctypes.c_int32, ctypes.c_int32, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p,
                                 ctypes.c_uint32]
    lib.cad_give_mesh.restype = ctypes.c_int32
    lib.cad_zip.restype = ctypes.c_void_p
    _loaded = lib
    return lib


def occt_version() -> str:
    """The OCCT release the native library was built on (include/libcad.h, cad_occt_version), loading it."""
    return _core().cad_occt_version().decode("ascii")


def _refused(said: bytes | None, what: str) -> Refused:
    """The core's line for a refused call, ``said`` being cad_last_error() read in the very expression that saw the
    refusal, before any Python function runs (and with it, a collection's finalizers). The core keeps the line
    besides: only a refused call sets it, and a close (a finalizer's) or a call that succeeds leaves it as it was."""
    return Refused(said.decode("utf-8", "replace") if said else f"{what} refused")


def _int32(value: int, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not -(2**31) <= value < 2**31:
        raise ValueError(f"{what} is no 32-bit whole number: {value!r}")
    return value


def open(data: bytes, format: str = "xbf", stem: str = "") -> Document:  # noqa: A001 - the package's verb
    """A document read from a file's bytes: an .xbf (``format="xbf"``) or a STEP (``"step"``); or a DXF
    (``"dxf"``), a drawing that answers ``drawing`` alone. ``stem`` names a document where its file does not (the
    file's stem); a drawing takes none."""
    if format not in ("xbf", "step", "dxf"):
        raise ValueError(f"no format {format!r}: xbf, step or dxf")
    data = bytes(data)
    if len(data) >= 2**32:
        raise Refused(f"the document is {len(data)} bytes, more than the core can be given")
    lib = _core()
    name = stem.encode("utf-8")
    if format == "dxf":
        handle = lib.cad_open_dxf(data, len(data))
    else:
        handle = getattr(lib, f"cad_open_{format}")(data, len(data), name, len(name))
    if not handle:
        raise _refused(lib.cad_last_error(), f"cad_open_{format}")
    return Document(lib, handle)


def open_shape(data: bytes) -> Document:
    """One part's canonical shape bytes (``Document.shape_bytes``) opened by themselves: a document of that one part,
    index 0, which answers what a part does (its shape bytes are ``data``) and has no structure and no exports."""
    data = bytes(data)
    if len(data) >= 2**32:
        raise Refused(f"the shape is {len(data)} bytes, more than the core can be given")
    lib = _core()
    handle = lib.cad_open_shape(data, len(data))
    if not handle:
        raise _refused(lib.cad_last_error(), "cad_open_shape")
    return Document(lib, handle)


def render(scene: bytes | str, payloads: bytes = b"") -> bytes:
    """A still drawn in software: ``scene`` the JSON include/libcad.h's cad_render says, ``payloads`` the bytes its
    "payloads" lengths cut, end to end. The picture's bytes as the scene's "format" asks (RGBA, a PNG or the depth),
    the same however many threads draw it; a scene the core refuses raises ``Refused`` with its line. Stills may be
    drawn at once from any threads."""
    text = scene.encode("utf-8") if isinstance(scene, str) else bytes(scene)
    payloads = bytes(payloads)
    if len(text) >= 2**32 or len(payloads) >= 2**32:
        raise Refused("the scene or its payloads are more bytes than the core can be given")
    lib = _core()
    size = ctypes.c_uint32()
    at = lib.cad_render(text, len(text), payloads, len(payloads), ctypes.byref(size))
    if not at:
        raise _refused(lib.cad_last_error(), "cad_render")
    try:
        return ctypes.string_at(at, size.value)
    finally:
        lib.cad_free(at)


def convert(data: bytes, source: str, to: str, name: str = "mesh") -> bytes:
    """A mesh file's bytes (``source``: "stl", "3mf" or "glb") as another of the three (``to``), the bytes ``cad
    export`` writes of it, no document opened and no kernel used (include/libcad.h, cad_convert_mesh). ``name`` is
    the file's name: a refusal says it, and its stem names what is written. A file the core refuses (written as its
    own kind, not read as ``source``, holding no triangle) raises ``Refused`` with its line."""
    for kind in (source, to):
        if kind not in MESHES:
            raise ValueError(f"no mesh format {kind!r}: stl, 3mf or glb")
    data = bytes(data)
    if len(data) >= 2**32:
        raise Refused(f"the mesh is {len(data)} bytes, more than the core can be given")
    lib = _core()
    said = name.encode("utf-8", "surrogateescape")
    size = ctypes.c_uint32()
    at = lib.cad_convert_mesh(data, len(data), source.encode(), to.encode(), said, len(said), ctypes.byref(size))
    if not at:
        raise _refused(lib.cad_last_error(), "cad_convert_mesh")
    try:
        return ctypes.string_at(at, size.value)
    finally:
        lib.cad_free(at)


def zip(entries: list[tuple[str, bytes | str]]) -> bytes:  # noqa: A001 - the package's verb
    """``entries``, each a name and its text (str as UTF-8), packed in a zip by the core as its 3MF is (include/libcad.h,
    cad_zip): each deflated by the core's own zlib, so the same texts make the same bytes on every machine."""
    framed = bytearray()
    for name, text in entries:
        for piece in (name.encode("utf-8"), text.encode("utf-8") if isinstance(text, str) else bytes(text)):
            if len(piece) >= 2**32:
                raise Refused(f"a zip entry of {len(piece)} bytes is more than the core can be given")
            framed += len(piece).to_bytes(4, "little") + piece
    if len(framed) >= 2**32:
        raise Refused(f"the zip's entries are {len(framed)} bytes, more than the core can be given")
    lib = _core()
    size = ctypes.c_uint32()
    at = lib.cad_zip(bytes(framed), len(framed), ctypes.byref(size))
    if not at:
        raise _refused(lib.cad_last_error(), "cad_zip")
    try:
        return ctypes.string_at(at, size.value)
    finally:
        lib.cad_free(at)


class Document:
    """An open document: each answer the core's bytes. Closed by ``close``, by leaving a ``with``, or when let go."""

    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._handle = handle
        self._closer = weakref.finalize(self, lib.cad_close, handle)

    def _answer(self, name: str, *args: int) -> bytes:
        if not self._closer.alive:
            raise Refused("the document is closed")
        size = ctypes.c_uint32()
        at = getattr(self._lib, name)(self._handle, *args, ctypes.byref(size))
        if not at:
            raise _refused(self._lib.cad_last_error(), name)
        try:
            return ctypes.string_at(at, size.value)
        finally:
            self._lib.cad_free(at)

    def structure(self) -> bytes:
        """The document's structure, JSON (include/libcad.h, cad_structure)."""
        return self._answer("cad_structure")

    def shape_bytes(self, part: int) -> bytes:
        """A part's canonical shape bytes (BinTools); blake2b-128 of them is its geometry key."""
        return self._answer("cad_shape_bytes", _int32(part, "a part"))

    def mesh(self, part: int) -> bytes:
        """A part's mesh, an XBM2 buffer, at cad's tessellation."""
        return self._answer("cad_mesh", _int32(part, "a part"))

    def unmeshed(self, part: int) -> bytes:
        """The faces a part's mesh leaves without triangles, JSON: each ordinal (as text) with what the mesher and the
        checker say of it; ``{}`` for none."""
        return self._answer("cad_unmeshed", _int32(part, "a part"))

    def give_mesh(self, part: int, mesh: bytes, unmeshed: str = "{}") -> None:
        """A part's mesh given rather than made (include/libcad.h, cad_give_mesh): the XBM2 buffer ``mesh`` answered
        of the same part before, and the faces it leaves without triangles as ``unmeshed`` answered them (JSON). The
        exports, ``mesh`` and ``unmeshed`` answer from it. A buffer that does not hold together raises ``Refused``."""
        if not self._closer.alive:
            raise Refused("the document is closed")
        mesh = bytes(mesh)
        if len(mesh) >= 2**32:
            raise Refused(f"the mesh is {len(mesh)} bytes, more than the core can be given")
        said = unmeshed.encode("utf-8")
        if not self._lib.cad_give_mesh(self._handle, _int32(part, "a part"), mesh, len(mesh), said, len(said)):
            raise _refused(self._lib.cad_last_error(), "cad_give_mesh")

    def fact(self, part: int, kind: str, ordinal: int) -> bytes:
        """One element's facts, JSON: ``kind`` face, edge or vertex."""
        if kind not in _KINDS:
            raise ValueError(f"no kind {kind!r}: face, edge or vertex")
        return self._answer("cad_fact", _int32(part, "a part"), _KINDS[kind], _int32(ordinal, "an ordinal"))

    def groups(self, part: int) -> bytes:
        """A part's groups, JSON: each face's tangent group, each edge's chain."""
        return self._answer("cad_groups", _int32(part, "a part"))

    def elements(self, part: int) -> bytes:
        """A part's whole table, JSON."""
        return self._answer("cad_elements", _int32(part, "a part"))

    def measure(self, part: int) -> bytes:
        """A part measured as a whole, JSON."""
        return self._answer("cad_measure", _int32(part, "a part"))

    def drawing(self) -> bytes:
        """A DXF's drawing, JSON: its modelspace flattened (include/libcad.h, cad_drawing). A document of any other
        format refuses it."""
        return self._answer("cad_drawing")

    def export(self, format: str) -> bytes:
        """The whole document as a file, as ``cad export`` writes it: step, stl, 3mf or glb."""
        if format not in _EXPORTS:
            raise ValueError(f"no export {format!r}: step, stl, 3mf or glb")
        return self._answer(_EXPORTS[format])

    def xbf(self, release: str = "") -> bytes:
        """A STEP's document as the ``.xbf`` ``cad export FILE.step OUT.xbf`` writes (include/libcad.h, cad_xbf),
        its writer record naming ``release`` (cad's; empty for ``0+unknown``). A document read from an ``.xbf``
        refuses it: its ``.xbf`` is its own file."""
        if not self._closer.alive:
            raise Refused("the document is closed")
        said = release.encode("utf-8", "surrogateescape")
        size = ctypes.c_uint32()
        at = self._lib.cad_xbf(self._handle, said, len(said), ctypes.byref(size))
        if not at:
            raise _refused(self._lib.cad_last_error(), "cad_xbf")
        try:
            return ctypes.string_at(at, size.value)
        finally:
            self._lib.cad_free(at)

    def close(self) -> None:
        self._closer()

    def __enter__(self) -> Document:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
