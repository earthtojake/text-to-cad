"""What a page derived of a kernel document, kept on this computer's disk: the store behind ``/api/derived``.

A page reads a kernel document (an ``.xbf``, a STEP) itself, with the module it was served, and looks for each piece
it needs of one -- the document's structure, a part's mesh, a part's groups, an element's facts -- in what it holds,
then in the browser's store, then here; only what none of them holds does it derive, and that it writes here. This is
a store and nothing more: bytes by name, got and put. It opens no document, starts and asks no process, and holds
nothing of a reader; what a piece's bytes are is the page's to check as it reads them, as it checks its own.

**Kept as a part's mesh is.** A page's pieces are kept the way the command line keeps a part's mesh
(``render.kept.Parts``: one file a piece under the cache folder's ``parts/<reader>/``, written whole and moved into
place, a file not whole or of another name no piece, each read marked used), in the folder of the page's own reader,
named by its module's SHA-256 (``kept.page_reader``). No command reads that folder, so a still never depends on what a
page wrote: the module and the native library are built from one core and held to each other within a tolerance, not
to the same bytes. ``cad cache prune`` holds the two folders to one size together and removes every other reader's.

**A mesh the command line made is read, never written.** A part's mesh is looked for first where this install's own
reader keeps the ones it meshed (``Parts()``: what a still, an export or an inspection read), so a page meshes no
part a command meshed. A page names a mesh by its part's geometry key and tessellation (``<key>@<tessellation>``); the
reader keeps one by ``serve._kept_by``: the bare key where the key is the digest of the part's own shape bytes or
names no geometry by digest (a STEP's), else the key and the digest of the bytes held for it. So the bare key at the
reader's tessellation finds exactly the meshes the reader kept by their own geometry, and a key a file's claims made
of several geometries finds none, and is the page's to mesh and keep in its own folder.

**What a file's reader wrote is read the same way.** The process that holds an ``.xbf`` for reading writes, of
each version it read, the document's structure and each part's groups (``cad._engine.render.pieces``), in the same
folder of the reader's, by the names a page asks for them by; a structure and a part's groups are looked for there
first, so a page that opens a file its reader has read derives neither. These two the reader and the module make the
same bytes, which is why they may stand for the page's own; a mesh they do not (the same points, some faces'
triangles other ones or in another order), so none is written for a page, and the only meshes of the reader's a page
is answered are the ones a command meshed for itself. Nothing ties the library to the module but the release that
carries both: a checkout whose library was built from other sources than its module was is the one place the two
could differ.

**Whose pieces.** A request names its producer, the SHA-256 of the module that derived the piece or would read it; one
that is not the module this viewer serves (a page an earlier release left open) is refused, so nothing a page of
another module wrote is ever answered and the cache holds one page reader's folder.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

__all__ = ["ANSWER_BYTES", "IDS", "KINDS", "LATER", "NONE", "Store", "answer"]

#: The pieces a page keeps, each with the most bytes one may be: a document's structure, a part's mesh, a part's
#: groups and an element's facts.
KINDS = {"structure": 256 * 2**20, "mesh": 256 * 2**20, "groups": 64 * 2**20, "fact": 2**20}
#: The most pieces one read may ask for, and the longest name one may have.
IDS = 256
ID_LENGTH = 512
#: The most bytes one read's answer carries before the pieces after are left for the next read (``LATER``).
ANSWER_BYTES = 32 * 2**20
#: In an answer, in place of a piece's length: none is held; not looked for in this answer, ask again.
NONE = 0xFFFFFFFF
LATER = 0xFFFFFFFE
_LENGTH = struct.Struct("<I")
#: The kinds a file's reader writes for the pages that open the file (``cad._engine.render.pieces``).
_WRITTEN_BY_READERS = ("structure", "groups")


def named(kind: Any, ident: Any) -> str:
    """The name piece ``ident`` of ``kind`` is kept by; a ``ValueError`` for what names no piece."""
    if kind not in KINDS:
        raise ValueError(f"a piece is one of {', '.join(KINDS)}: {kind!r} is none")
    if not isinstance(ident, str) or not ident or len(ident) > ID_LENGTH:
        raise ValueError(f"a piece is named by text of up to {ID_LENGTH} characters")
    from cad._engine.render import pieces

    return pieces.named(kind, ident)


class Store:
    """The pieces the pages of module ``module`` keep (the module docstring), under ``root`` (the cache folder's
    ``parts``)."""

    def __init__(self, module: str, root: Path | None = None) -> None:
        from cad._engine.render.kept import Parts, page_reader

        self.page = Parts(root, reader=page_reader(module))
        self._root = root
        self._own: Any = None

    def _reader(self) -> tuple[Any, str] | None:
        """This install's own reader's parts and its tessellation; None where it has no reader (no library here)."""
        if self._own is None:
            from cad._engine.mesh_format import TESSELLATION
            from cad._engine.render.kept import Parts

            try:
                self._own = (Parts(self._root), TESSELLATION)
            except Exception:  # noqa: BLE001 - no reader in this install: the pages' own folder alone
                self._own = False
        return self._own or None

    def get(self, kind: str, ident: str) -> bytes | None:
        """Piece ``ident`` of ``kind``: a mesh the command line's reader kept, a structure or a part's groups a
        file's reader wrote, else the pages' own; None for none."""
        name = named(kind, ident)
        if kind == "mesh":
            key, mark, tessellation = ident.rpartition("@")
            # A name with a ``~`` is the reader's own for a claimed key's mesh, never a page's: it finds none here;
            # nor does one with a ``/``, which is a reader's piece of another kind, never a part's key.
            reader = self._reader() if mark and "~" not in key and "/" not in key else None
            if reader is not None and tessellation == reader[1]:
                found = reader[0].get(key)
                if found is not None:
                    return found[0]
        elif kind in _WRITTEN_BY_READERS:
            reader = self._reader()
            found = reader[0].get(name) if reader is not None else None
            if found is not None:
                return found[0]
        found = self.page.get(name)
        return None if found is None else found[0]

    def put(self, kind: str, ident: str, data: bytes) -> bool:
        """Piece ``ident`` of ``kind`` kept in the pages' own folder; False where it cannot be written."""
        return self.page.put(named(kind, ident), data, {})


def answer(store: Store, kind: str, idents: list[str]) -> bytes:
    """Each of ``idents``' pieces of ``kind``, in order, as one answer: four bytes, little-endian -- the piece's
    length, ``NONE`` where none is held, or ``LATER`` once the answer holds ``ANSWER_BYTES`` (asked for again, it is
    looked for then) -- then the piece's bytes."""
    out: list[bytes] = []
    held = 0
    for ident in idents:
        if held >= ANSWER_BYTES:
            out.append(_LENGTH.pack(LATER))
            continue
        found = store.get(kind, ident)
        if found is None or len(found) >= LATER:
            out.append(_LENGTH.pack(NONE))
            continue
        out.append(_LENGTH.pack(len(found)))
        out.append(found)
        held += len(found)
    return b"".join(out)
