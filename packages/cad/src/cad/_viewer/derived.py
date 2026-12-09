"""What a page draws of a kernel document, as the viewer service answers it: the store behind ``/api/derived``.

A page asks the viewer service for each piece it draws of a kernel document it shows (an ``.xbf``, a STEP) -- the
document's structure, each part's mesh -- and what it measures of one (a part's whole element table, at its first
pick in the part), by the names it gives them (``@cad/core``'s ``derivedId``), and derives none of them itself; and of
a DXF, its drawing. This is the store of those pieces: bytes by name, read where the document's reader keeps its
parts (``render.kept.Parts()``, this install's reader's folder of the cache, ``parts/<reader>/``); it opens no document
and holds nothing of a reader. What it lacks of a document a read names is made by that document's reader
(``making``: ``answer``'s ``making``) and kept there, where the next read finds it. What a piece's bytes are is the
page's to check as it reads them.

**Who keeps what.** Every piece is the command line's own, kept by the reader's rules: a mesh is what a still, an
export, an inspection or a page's read had the reader mesh, kept by ``serve._kept_by`` -- the bare key where the key is
the digest of the part's own shape bytes or names no geometry by digest (a STEP's), else the key and the digest of the
bytes held for it -- in a folder named by what decides a mesh's bytes, so a page names a mesh by its part's geometry
key and tessellation (``<key>@<tessellation>``) and the bare key at the reader's tessellation finds exactly the meshes
the reader kept by their own geometry; a key a file's claims made of several geometries is found by what the job that
made that document's meshes says it is kept by (``claimed``). A document's structure is kept by the name a page asks
for it by and what decides its bytes (``giving.kept_structure``), as a script's worker writes it behind each run's
answer (``cad._engine.giving``) and as a reader writes it when a page asks (``holding``'s ``pieces``), so a page that
opens a model a run built finds it at once. A part's element table is kept by what its mesh is kept by and the
rules facts are made by (``giving.kept_elements``), and named by a page as the mesh is. A DXF's drawing is kept by
the name a page asks for it by and the build of libcad that drew it (``giving.kept_drawing``). The library makes a structure
and a mesh the same bytes as the page's module would (they are built from one core); a page checks a structure as it
reads it either way.

**Whose pieces.** The hosted service names the module that reads a piece (``producer``) and answers a page of another
none; here every piece is the one library's, whatever page reads it, so ``producer`` is not looked at.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from cad._documents import of
from cad.registry import DOCUMENT_TYPES

__all__ = ["ANSWER_BYTES", "ANSWER_HEADER", "IDS", "KINDS", "LATER", "NONE", "Store", "answer", "answer_bytes",
           "answered"]

#: The pieces a page reads, each with the most bytes one may be: what every document type says is made of it for a
#: page (its ``artifacts``), in the types' order -- a document's structure, a part's mesh, a part's whole element
#: table and a DXF's drawing.
KINDS = {piece.kind: piece.most for entry in DOCUMENT_TYPES.values() for piece in of(entry.id).artifacts()}
#: The most pieces one read may ask for, and the longest name one may have.
IDS = 256
ID_LENGTH = 512
#: The most bytes one read's answer carries, its lengths among them, before a piece that would pass them is left for
#: the next read (``LATER``) with every name after it, the answer's first piece but.
ANSWER_BYTES = 32 * 2**20
#: The header that asks for shorter answers: the most bytes one is, ``ANSWER_BYTES`` at most. The CAD app's tunnel
#: (``cad._mcp.tunnel``) sends it, so that an answer is one of its replies unless one piece is longer.
ANSWER_HEADER = "x-cad-answer-bytes"
#: In an answer, in place of a piece's length: none is held; not looked for in this answer, ask again.
NONE = 0xFFFFFFFF
LATER = 0xFFFFFFFE
_LENGTH = struct.Struct("<I")


def named(kind: Any, ident: Any) -> str:
    """The name piece ``ident`` of ``kind`` is kept by; a ``ValueError`` for what names no piece."""
    if kind not in KINDS:
        raise ValueError(f"an artifact the viewer needs to draw the document is one of {', '.join(KINDS)}: "
                         f"{kind!r} is none")
    if not isinstance(ident, str) or not ident or len(ident) > ID_LENGTH:
        raise ValueError(f"an artifact the viewer needs to draw the document is named by text of up to {ID_LENGTH} "
                         "characters")
    return f"{kind}/{ident}"


class Store:
    """The pieces this install's reader keeps under ``root`` (the cache folder's ``parts``; the reader's own by
    default), as the page names them (the module docstring)."""

    def __init__(self, root: Path | None = None) -> None:
        self._root = root
        self._own: Any = None

    def _reader(self) -> tuple[Any, str] | None:
        """This install's own reader's parts and its tessellation; None where it has no reader (no library here)."""
        if self._own is None:
            from cad._engine.mesh_format import TESSELLATION
            from cad._engine.render.kept import Parts

            try:
                self._own = (Parts(self._root), TESSELLATION)
            except Exception:  # noqa: BLE001 - no reader in this install: nothing is held
                self._own = False
        return self._own or None

    def ready(self, kind: str, idents: list[str], most: int) -> None:
        """Nothing to make ready for an answer (``backend.PieceStore``): each piece is a file here, read as it is
        asked for, and none is too long to answer."""
        return None

    def get(self, kind: str, ident: str, claimed: dict[str, str] | None = None) -> bytes | None:
        """Piece ``ident`` of ``kind`` where the reader keeps it; None for none. ``claimed``: what the mesh of each key a
        file's claims made of several geometries is kept by, of the document the read is of
        (``making.Made.claimed``)."""
        named(kind, ident)
        reader = self._reader()
        if reader is None:
            return None
        if kind in ("structure", "drawing"):
            from cad._engine.giving import kept_drawing, kept_structure

            found = reader[0].get((kept_structure if kind == "structure" else kept_drawing)(ident))
            return None if found is None else found[0]
        key, mark, tessellation = ident.rpartition("@")
        # A name with a ``~`` is the reader's own for a claimed key's mesh, never a page's: it finds none here; nor
        # does one with a ``/``, which is a piece of another kind kept there, never a part's key.
        if not mark or "~" in key or "/" in key or not key or tessellation != reader[1]:
            return None
        kept_by = (claimed or {}).get(key, key)
        if kind == "elements":
            from cad._engine.giving import kept_elements

            kept_by = kept_elements(kept_by)
        found = reader[0].get(kept_by)
        return None if found is None else found[0]


def answer_bytes(asked: str | None) -> int:
    """The most bytes one answer is, where a request asks for shorter ones (``ANSWER_HEADER``): ``ANSWER_BYTES`` at
    most, and where it asks for none, or for what is no number of bytes."""
    if asked is None or not asked.isdigit():
        return ANSWER_BYTES
    return max(1, min(ANSWER_BYTES, int(asked)))


def answer(store: Store, kind: str, idents: list[str], most: int = ANSWER_BYTES, making: Any = None) -> bytes:
    """Each of ``idents``' pieces of ``kind``, in order, as one answer: four bytes, little-endian -- the piece's
    length, ``NONE`` where none is held, or ``LATER`` -- then the piece's bytes. A piece that would take the answer,
    its lengths among them, past ``most`` (``ANSWER_BYTES``) is left for the next read (``LATER``), and every name
    after it, but the answer's first piece: asked for again, it is looked for then. ``making`` (a
    ``making.Asked``, or None): of a read that names its document, what is made where the store holds none, a piece
    it makes ``LATER`` too. Asked again with the store as it was and nothing being made, the answer is the same
    bytes."""
    return answered(store, kind, idents, most, making)[0]


def answered(store: Store, kind: str, idents: list[str], most: int = ANSWER_BYTES,
             making: Any = None) -> tuple[bytes, int, int]:
    """``answer``, with how many pieces it carries and how many it leaves for later because they are being made."""
    out: list[bytes] = []
    size = 0
    pieces = made = 0
    later = False
    claimed = making.claimed if making is not None else None
    for ident in idents:
        found = None if later else store.get(kind, ident, claimed)
        if found is not None and len(found) < LATER and pieces and size + 4 + len(found) > most:
            later = True
        if later or found is None or len(found) >= LATER:
            coming = not later and making is not None and making.later(kind, ident)
            made += coming
            out.append(_LENGTH.pack(LATER if later or coming else NONE))
            size += 4
            if coming and claimed is not making.claimed:
                claimed = making.claimed  # the version's parts are known now
            continue
        out.append(_LENGTH.pack(len(found)))
        out.append(found)
        size += 4 + len(found)
        pieces += 1
    return b"".join(out), pieces, made
