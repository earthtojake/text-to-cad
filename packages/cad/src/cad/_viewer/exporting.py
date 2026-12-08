"""What a page downloads of a document: its file written as another (``GET /api/documents/<id>/export``), the bytes
``cad export`` writes of it, made by the backend and kept, so the page writes nothing itself.

A document's exports, by its kind (``FORMATS``): of an ``.xbf`` or a STEP, a STEP, an STL, a 3MF and a GLB of the
whole document at the default mesh, and an ``.xbf`` (an ``.xbf``'s own file; a STEP's, written of it by libcad as
``cad export part.step part.xbf`` writes it); of a mesh file (an STL, a 3MF, a GLB), each of the other two mesh
kinds. The viewer's own process reads no document: a document's file answers what it is already (an ``.xbf``'s
``xbf``, a STEP's ``step``), and the rest is written by the document's reader (``holding``'s ``export``), else, where
none can be had -- and for a mesh file, which no reader holds -- by a process of its own that reads the file once
(``making.ask``: ``reading --once``). Each is of the version of the file the page holds (``version``, its
``ids.stamp``): a file in another version now is ``Moved``, and nothing is written of it.

**Kept** in the document's folder of the cache (``documents/<id>/exports/``, beside its note and picture: ``cad
delete`` drops it with the folder, and ``cad cache prune`` once the file is gone; the next asking writes it again),
one file a format, named by the version it was made of, the one of an earlier version removed as a later one is
written. A parameter preview's are kept beside the file it is written to, and go with it (``live.Previews``). A page reads it a range at a time where it must (the CAD app's tunnel), each range a read of the kept file.
Where the cache folder refuses the write, the bytes are answered as they are, and kept nowhere. **Bounded**: at most
``JOBS`` exports (``making``'s) are made at once, one at a time a document's format.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

from cad._viewer.making import JOBS

__all__ = ["FORMATS", "Moved", "Refused", "SUFFIXES", "TYPES", "disposition", "export", "own"]

#: What each kind of document is exported as, by the viewer's names of the formats.
FORMATS: dict[str, tuple[str, ...]] = {
    "xbf": ("step", "stl", "threemf", "glb", "xbf"),
    "step": ("step", "stl", "threemf", "glb", "xbf"),
    "stl": ("threemf", "glb"),
    "3mf": ("stl", "glb"),
    "glb": ("stl", "threemf"),
}
#: Each format's file suffix and media type.
SUFFIXES = {"step": ".step", "stl": ".stl", "threemf": ".3mf", "glb": ".glb", "xbf": ".xbf"}
TYPES = {"step": "model/step", "stl": "model/stl", "threemf": "model/3mf", "glb": "model/gltf-binary",
         "xbf": "application/octet-stream"}
# The folder of a document's exports in its folder of the cache.
EXPORTS = "exports"
# A file's version (``ids.stamp``): hexadecimal parts, the change time's but on Windows. Nothing else names a kept file.
_VERSION = re.compile(r"[0-9a-f]{1,32}(?:-[0-9a-f]{1,32}){2,3}")

_made_at_once = threading.BoundedSemaphore(JOBS)
_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_lock = threading.Lock()


class Moved(Exception):
    """The document's file is in another version than the one asked of: ``version``, the one it is in now (None for
    a file gone)."""

    def __init__(self, version: str | None) -> None:
        super().__init__(version or "gone")
        self.version = version


class Refused(Exception):
    """An export the document's reader, or libcad, will not write: ``error`` in its words, and ``hint``."""

    def __init__(self, error: str, hint: str) -> None:
        super().__init__(error)
        self.error, self.hint = error, hint


def disposition(name: str) -> str:
    """The ``Content-Disposition`` that has a browser save a download as ``name``, as RFC 6266 writes it: the name
    in a quoted string a header can carry (``filename="..."``: a quote, a backslash, a control character and whatever
    is past ASCII each replaced by ``_``), then the name itself percent-encoded (``filename*=UTF-8''...``, RFC 8187),
    which a browser that reads it prefers. A file's name is its owner's word: none of it reaches the header as it is
    but letters, digits and the punctuation a quoted string holds, so no name ends the string, starts another
    parameter, or another header."""
    plain = "".join(each if " " <= each <= "~" and each not in '"\\' else "_" for each in name)
    named = "".join("_" if each < " " or each == "\x7f" else each for each in name)
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(named, safe='')}"


def own(kind: str, format: str) -> bool:  # noqa: A002 - the route's word
    """Whether a document of ``kind`` exported as ``format`` is its file itself: an ``.xbf``'s ``xbf``, a STEP's
    ``step``."""
    return (kind, format) in (("xbf", "xbf"), ("step", "step"))


def _version(path: Path) -> str | None:
    from cad._engine.ids import stamp

    try:
        return stamp(os.stat(path))
    except OSError:
        return None


def _lock(ident: str, format: str) -> threading.Lock:  # noqa: A002
    with _locks_lock:
        return _locks.setdefault((ident, format), threading.Lock())


def folder_of(ident: str) -> Path:
    """Where document ``ident``'s exports are kept (``documents/<id>/exports``)."""
    from cad._state.library import DOCUMENTS
    from cad._state.places import cache_dir

    return cache_dir() / DOCUMENTS / ident / EXPORTS


def export(ident: str, path: Path, format: str, version: str,  # noqa: A002
           folder: Path | None = None) -> tuple[Path | None, bytes]:
    """Document ``ident`` (its file at ``path``) exported as ``format``, of its file's ``version``: the kept file and
    no bytes, or, where the cache folder refused it, no file and the bytes. Kept in ``folder`` where one is given (a
    preview's, which goes with it), else in the document's (``folder_of``). ``Moved`` for a file in another version,
    ``Refused`` for an export its reader will not write; anything else the reader fails at is raised
    (``RuntimeError``)."""
    from cad._engine.atomic_replace import put

    if format not in SUFFIXES:
        raise ValueError(f"no export {format!r}: {', '.join(SUFFIXES)}")
    if not _VERSION.fullmatch(version):
        raise Moved(_version(path))
    folder = folder_of(ident) if folder is None else folder
    kept = folder / f"{format}-{version}{SUFFIXES[format]}"
    if kept.is_file():  # read as it is: a range of it names the file as the first did (its etag), so nothing touches it
        return kept, b""
    with _lock(ident, format):
        if kept.is_file():
            return kept, b""
        if _version(path) != version:
            raise Moved(_version(path))
        with _made_at_once:
            data = _made(path, format)
        if _version(path) != version:
            raise Moved(_version(path))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            put(kept, lambda temporary: temporary.write_bytes(data), compare=False)
        except OSError:
            return None, data
        for earlier in folder.glob(f"{format}-*"):
            if earlier != kept:
                try:
                    earlier.unlink()
                except OSError:
                    pass
        return kept, b""


def _made(path: Path, format: str) -> bytes:  # noqa: A002
    """The file at ``path`` written as ``format`` by its reader, else a process that reads it once (``making.ask``)."""
    from cad._viewer import making

    request: dict[str, Any] = {"op": "export", "destinations": [f"{path.stem}{SUFFIXES[format]}"]}
    answer, data = making.ask(path, request, lambda _frame: None)
    if "done" not in answer:
        said = str(answer.get("failed") or "it failed")
        if answer.get("code") == "refused":
            raise Refused(said, "fix the file, or export it with cad export to see why")
        raise RuntimeError(f"the document's reader failed:\n{said}")
    rows = answer["done"].get("rows") or []
    if len(rows) != 1 or rows[0].get("length") != len(data):
        raise RuntimeError("the document's reader answered no export")
    return data
