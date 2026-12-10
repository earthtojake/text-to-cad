"""Document ids: one formula for every document, and the one canonical spelling of a path.

An id is a lower-case canonical UUID string, made by one formula (``derived_id``)::

    uuid5(NAMESPACE, canonical(scope) + "::" + name)

``scope`` is a path and ``name`` a name in it: a file's path and no name (``file_id``). A model's document is
its ``.xbf``, so a model's id is that file's (``Model.id``: its ``.xbf`` at ``@xbf``'s path, else ``<name>.xbf``
beside its script), and so is a shape handed over's (``xbf(shape, name=...)``: its ``.xbf`` at the path given,
else ``<name>.xbf`` beside the calling script, or in the working folder where there is none). Any process that
knows the path knows the id without asking the engine. Whether a text is an id is ``is_id``; what an id names is
the engine's to say, never the uuid's version.

``canonical`` is the one spelling of a path the engine and the viewer key by: ``realpath``,
then, on macOS, each name as the file system spells it (``getattrlist``, which opens nothing), so
a symlink, a ``..`` and a case variant of one file are one key. On Windows ``realpath`` resolves
the final path, except through a link whose target does not exist yet: that comes back as the
target the link names, its folders unresolved (a short ``RUNNER~1`` name, a ``..``), so it is
asked again until the answer stands -- a canonical path is its own canonical spelling. A part of
the path that does not exist keeps the spelling it was given below the deepest part that does.
Ids hash the canonical path exactly, with no case folding.

A piece a page draws of a document is named here too, by what it is of: a document's structure by its file's version and
stem (``structure_id``), a DXF's drawing alike (``drawing_id``) and a part's mesh by its geometry key and tessellation
(``mesh_id``). A page asks for each by that name, a computer's viewer service and the hosted one answer it, and a
reader and a script's worker keep each piece under it, so every one of them says it from here.

Nothing here reads, builds or persists a document, and nothing imports the kernel.
"""
from __future__ import annotations

import os
import re
import sys
import uuid
from pathlib import PurePath
from typing import Any

__all__ = ["NAMESPACE", "canonical", "check_name", "derived_id", "drawing_id", "file_id", "is_id", "mesh_id", "stamp",
           "structure_id"]

# cad's namespace for derived ids: written once, never changed.
NAMESPACE = uuid.UUID("ad198b15-841c-4d1f-81be-6aa78d2737c0")

WINDOWS = sys.platform == "win32"

_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")


_GETATTRLIST: Any = None


def _getattrlist() -> Any:
    """macOS's ``getattrlist(2)``, bound once; False where it cannot be."""
    global _GETATTRLIST
    if _GETATTRLIST is None:
        try:
            import ctypes

            class AttrList(ctypes.Structure):
                _fields_ = [("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16),
                            ("commonattr", ctypes.c_uint32), ("volattr", ctypes.c_uint32),
                            ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32),
                            ("forkattr", ctypes.c_uint32)]

            call = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).getattrlist
            call.argtypes = [ctypes.c_char_p, ctypes.POINTER(AttrList), ctypes.c_void_p, ctypes.c_size_t,
                             ctypes.c_ulong]
            call.restype = ctypes.c_int
            _GETATTRLIST = (call, AttrList, ctypes)
        except (OSError, AttributeError):
            _GETATTRLIST = False
    return _GETATTRLIST


def _spelled(path: str) -> str | None:
    """The name of ``path``'s last part as the file system spells it (macOS: ``getattrlist``'s
    ``ATTR_CMN_NAME``, which opens nothing, so a model body's file reads never hear it); None for
    a path that does not exist, or where it cannot be asked."""
    bound = _getattrlist()
    if not bound:
        return None
    call, AttrList, ctypes = bound
    wanted = AttrList(5, 0, 0x00000001, 0, 0, 0, 0)  # ATTR_BIT_MAP_COUNT, ATTR_CMN_NAME
    answer = ctypes.create_string_buffer(12 + 1024)
    if call(os.fsencode(path), ctypes.byref(wanted), answer, len(answer), 1) != 0:  # FSOPT_NOFOLLOW
        return None
    raw = answer.raw
    offset = int.from_bytes(raw[4:8], sys.byteorder, signed=True)
    length = int.from_bytes(raw[8:12], sys.byteorder)
    return os.fsdecode(raw[4 + offset:4 + offset + length].split(b"\0", 1)[0])


def canonical(path: str | os.PathLike) -> str:
    """The one spelling of ``path`` every document key is made from (the module docstring)."""
    real = os.path.realpath(os.fspath(path))
    if WINDOWS:
        for _ in range(8):  # a link to a missing target: the target as the link names it (the docstring)
            again = os.path.realpath(real)
            if again == real:
                break
            real = again
        return real
    if sys.platform != "darwin":
        return real
    parts = real.split("/")[1:]
    spelled = ""
    for at, part in enumerate(parts):
        found = _spelled(f"{spelled}/{part}") if part else None
        if found is None:
            return "/".join([spelled, *parts[at:]])
        # The case alone is the file system's to say; any other difference (a hard link) is not.
        spelled = f"{spelled}/{found if found.casefold() == part.casefold() else part}"
    return spelled or "/"


def derived_id(scope: str | os.PathLike, name: str = "") -> str:
    """The one formula: uuid5 of ``scope``'s canonical path and ``name`` (the module docstring)."""
    return str(uuid.uuid5(NAMESPACE, canonical(scope) + "::" + name))


def file_id(path: str | os.PathLike) -> str:
    """A file's document id: its canonical path, with no name. A model's is its ``.xbf``'s."""
    return derived_id(path)


def check_name(name: object, what: str = "name") -> str:
    """A document's name as a declaration gives it: readable -- a
    non-empty string with no surrounding space and no control character -- and with no ``::``, the
    formula's separator, so that no scope and name spell another's; else refused by name."""
    if not isinstance(name, str) or not name or name != name.strip() or any(ord(c) < 32 for c in name):
        raise ValueError(f"{what} is a readable name (no surrounding space, no control character), not {name!r}")
    if "::" in name:
        raise ValueError(f"{what} {name!r} holds '::', which separates a scope from a name in an id: drop it")
    return name


def is_id(text: object) -> bool:
    """Whether ``text`` is a document id: a lower-case canonical UUID string."""
    return isinstance(text, str) and _ID.fullmatch(text) is not None


def structure_id(path: str | os.PathLike, version: str) -> str:
    """What a page names the structure of the document at ``path`` (an ``.xbf``, a STEP) by, the file in state
    ``version`` (its ``CadDocumentFile.version``: here ``stamp``, as the viewer says it; on the hosted service the
    SHA-256 of its bytes): ``<format>:<version>:<stem>``, its format ``xbf`` or ``step``, the stem the name it is read
    under."""
    format_ = "xbf" if PurePath(path).suffix.lower() == ".xbf" else "step"
    return f"{format_}:{version}:{PurePath(path).stem}"


def drawing_id(path: str | os.PathLike, version: str) -> str:
    """What a page names the drawing of the DXF at ``path`` by, the file in state ``version``: ``dxf:<version>:<stem>``,
    as it names a document's structure (``structure_id``)."""
    return f"dxf:{version}:{PurePath(path).stem}"


def mesh_id(key: str, tessellation: str) -> str:
    """What a page names a part's mesh by: its geometry key and the tessellation it was made at."""
    return f"{key}@{tessellation}"


def stamp(found: os.stat_result) -> str:
    """The state of a file as one ``stat`` found it, as one opaque token: its inode, size, modification time and
    change time, hexadecimal (``<ino>-<size>-<mtime_ns>-<ctime_ns>``). Every reader of a file's version says this one:
    a page's (a file's ``version``, ``x-cad-version``, its ``etag``), an export's check that the file is still the one
    a page showed, the cache's note of a file -- each from a ``stat`` of the file by its name or of a handle open on it
    (``os.fstat``, a served file's), never a folder's entry (``os.DirEntry.stat``, which names no inode on Windows).
    A file rewritten in place moves its change time, which no program sets, and one replaced by another (a rename) is
    another inode: either is another state, even where its size and time were kept (``cp -p``, ``rsync -t``, a
    restore).

    On Windows the token has no change time (``<ino>-<size>-<mtime_ns>``): Python's ``st_ctime`` there is the
    creation time from one call and the change time from another (a ``stat`` by name and an ``fstat`` of the same
    file, unchanged, answer two), so it would name one file two ways. Its inode, the file's index on its volume, is the
    same from either: a rename is another state there too, and a rewrite in place that keeps its size and time is not
    seen, as it was not before the change time was in the token."""
    if WINDOWS:
        return f"{found.st_ino:x}-{found.st_size:x}-{found.st_mtime_ns:x}"
    return f"{found.st_ino:x}-{found.st_size:x}-{found.st_mtime_ns:x}-{found.st_ctime_ns:x}"

