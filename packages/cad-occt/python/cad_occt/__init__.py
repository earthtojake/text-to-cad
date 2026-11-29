"""cad-occt: what is read from a kernel file (an .xbf, a STEP), answered by one C++ core on OCCT.

The same source is built twice: natively, as the library this package loads with ctypes (``open``), and into two
WebAssembly modules a page runs (``modules``). Bytes in, bytes out: a document's structure and a part's facts are
JSON, its mesh an XBM2 buffer, its exports the files themselves; nothing here parses them.

    import cad_occt
    with cad_occt.open(data, format="step") as doc:
        structure = doc.structure()
        mesh = doc.mesh(0)

A call the core refuses raises ``Refused`` with the core's one line. Calls on different documents may run at once,
from any threads (ctypes lets go of the GIL); calls on one document run one after another.
"""
from __future__ import annotations

import ctypes
import sys
import weakref
from importlib import metadata
from pathlib import Path

__all__ = ["ABI", "OCCT_VERSION", "Document", "Refused", "library", "modules", "open"]

__version__ = metadata.version("cad-occt")
# The package's version is OCCT's release, then this package's build on it.
OCCT_VERSION = ".".join(__version__.split(".")[:3])
# The C ABI this package speaks (include/viewcore.h's VC_ABI_VERSION): a library of another is refused.
ABI = 3

_HERE = Path(__file__).resolve().parent
_NAMES = {"linux": "libcad_occt.so", "darwin": "libcad_occt.dylib", "win32": "cad_occt.dll"}
_KINDS = {"face": 0, "edge": 1, "vertex": 2}
_EXPORTS = {"step": "vc_step", "stl": "vc_stl", "3mf": "vc_3mf", "glb": "vc_glb"}
_ANSWERS = ("vc_structure", "vc_shape_bytes", "vc_mesh", "vc_fact", "vc_groups", "vc_elements", "vc_measure",
            *_EXPORTS.values())


class Refused(Exception):
    """What the core refused, in its own line (vc_last_error)."""


def library() -> Path | None:
    """The native library this wheel carries, or None where it carries none (the wheel of the modules alone)."""
    found = _HERE / _NAMES.get(sys.platform, _NAMES["linux"])
    return found if found.is_file() else None


def modules() -> Path:
    """The folder of the page's two WebAssembly modules (cad-occt.wasm, cad-occt-step.wasm), their manifest
    (manifest.json: each module's file, SHA-256 and size) and OCCT's licence texts, for whoever serves the page."""
    return _HERE / "modules"


_loaded: ctypes.CDLL | None = None


def _core() -> ctypes.CDLL:
    global _loaded
    if _loaded is not None:
        return _loaded
    found = library()
    if found is None:
        raise Refused(f"this cad-occt wheel carries no native library for {sys.platform}: only the page's modules")
    lib = ctypes.CDLL(str(found))
    lib.vc_abi_version.restype = ctypes.c_uint32
    if lib.vc_abi_version() != ABI:
        raise Refused(f"{found.name} speaks ABI {lib.vc_abi_version()}; this package speaks ABI {ABI}")
    u32p = ctypes.POINTER(ctypes.c_uint32)
    lib.vc_last_error.restype = ctypes.c_char_p
    lib.vc_free.argtypes = [ctypes.c_void_p]
    lib.vc_close.argtypes = [ctypes.c_int32]
    for name in ("vc_open_xbf", "vc_open_step"):
        getattr(lib, name).argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
        getattr(lib, name).restype = ctypes.c_int32
    for name in _ANSWERS:
        getattr(lib, name).restype = ctypes.c_void_p
    lib.vc_structure.argtypes = [ctypes.c_int32, u32p]
    for name in ("vc_shape_bytes", "vc_mesh", "vc_groups", "vc_elements", "vc_measure"):
        getattr(lib, name).argtypes = [ctypes.c_int32, ctypes.c_int32, u32p]
    lib.vc_fact.argtypes = [ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, u32p]
    for name in _EXPORTS.values():
        getattr(lib, name).argtypes = [ctypes.c_int32, u32p]
    _loaded = lib
    return lib


def _refused(lib: ctypes.CDLL, what: str) -> Refused:
    said = lib.vc_last_error()
    return Refused(said.decode("utf-8", "replace") if said else f"{what} refused")


def _int32(value: int, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not -(2**31) <= value < 2**31:
        raise ValueError(f"{what} is no 32-bit whole number: {value!r}")
    return value


def open(data: bytes, format: str = "xbf", stem: str = "") -> Document:  # noqa: A001 - the package's verb
    """A document read from a file's bytes: an .xbf (``format="xbf"``) or a STEP (``"step"``). ``stem`` names the
    document where its file does not (the file's stem)."""
    if format not in ("xbf", "step"):
        raise ValueError(f"no format {format!r}: xbf or step")
    data = bytes(data)
    if len(data) >= 2**32:
        raise Refused(f"the document is {len(data)} bytes, more than the core can be given")
    lib = _core()
    name = stem.encode("utf-8")
    handle = getattr(lib, f"vc_open_{format}")(data, len(data), name, len(name))
    if not handle:
        raise _refused(lib, f"vc_open_{format}")
    return Document(lib, handle)


class Document:
    """An open document: each answer the core's bytes. Closed by ``close``, by leaving a ``with``, or when let go."""

    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._handle = handle
        self._closer = weakref.finalize(self, lib.vc_close, handle)

    def _answer(self, name: str, *args: int) -> bytes:
        if not self._closer.alive:
            raise Refused("the document is closed")
        size = ctypes.c_uint32()
        at = getattr(self._lib, name)(self._handle, *args, ctypes.byref(size))
        if not at:
            raise _refused(self._lib, name)
        try:
            return ctypes.string_at(at, size.value)
        finally:
            self._lib.vc_free(at)

    def structure(self) -> bytes:
        """The document's structure, JSON (include/viewcore.h, vc_structure)."""
        return self._answer("vc_structure")

    def shape_bytes(self, part: int) -> bytes:
        """A part's canonical shape bytes (BinTools); blake2b-128 of them is its geometry key."""
        return self._answer("vc_shape_bytes", _int32(part, "a part"))

    def mesh(self, part: int) -> bytes:
        """A part's mesh, an XBM2 buffer, at cad's tessellation."""
        return self._answer("vc_mesh", _int32(part, "a part"))

    def fact(self, part: int, kind: str, ordinal: int) -> bytes:
        """One element's facts, JSON: ``kind`` face, edge or vertex."""
        if kind not in _KINDS:
            raise ValueError(f"no kind {kind!r}: face, edge or vertex")
        return self._answer("vc_fact", _int32(part, "a part"), _KINDS[kind], _int32(ordinal, "an ordinal"))

    def groups(self, part: int) -> bytes:
        """A part's groups, JSON: each face's tangent group, each edge's chain."""
        return self._answer("vc_groups", _int32(part, "a part"))

    def elements(self, part: int) -> bytes:
        """A part's whole table, JSON."""
        return self._answer("vc_elements", _int32(part, "a part"))

    def measure(self, part: int) -> bytes:
        """A part measured as a whole, JSON."""
        return self._answer("vc_measure", _int32(part, "a part"))

    def export(self, format: str) -> bytes:
        """The whole document as a file, as ``cad export`` writes it: step, stl, 3mf or glb."""
        if format not in _EXPORTS:
            raise ValueError(f"no export {format!r}: step, stl, 3mf or glb")
        return self._answer(_EXPORTS[format])

    def close(self) -> None:
        self._closer()

    def __enter__(self) -> Document:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
