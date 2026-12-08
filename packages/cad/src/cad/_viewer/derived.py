"""What a page derived of a kernel document, kept on this computer's disk: the store behind ``/api/derived``.

A page reads a kernel document (an ``.xbf``, a STEP) itself, with the module it was served, and looks for each piece
it needs of one -- the document's structure, a part's mesh, an element's facts -- in what it holds,
then in the browser's store, then here; only what none of them holds does it derive, and that it writes here. This is
a store: bytes by name, got and put; it opens no document and holds nothing of a reader. What it lacks of a document
a read names is made by that document's reader (``making``: ``answer``'s ``making``), and kept where the reader keeps
its parts, where this store reads it as it reads a command's. What a piece's bytes are is the page's to check as it
reads them, as it checks its own.

**Kept as a part's mesh is.** A page's pieces are kept the way the command line keeps a part's mesh
(``render.kept.Parts``: one file a piece under the cache folder's ``parts/<reader>/``, written whole and moved into
place, a file not whole or of another name no piece, each read marked used), in folders of the pages' own, which no
command reads, so a still never depends on what a page wrote: the module and the native library are built from one
core and held to each other within a tolerance, not to the same bytes. An element's facts are kept in the folder named
by the module's SHA-256 (``kept.page_reader``): what else of a module they depend on is not numbered, so they are its
alone. A document's structure is kept by what decides its bytes (``kept.page_structures``: ``mesh_format.STRUCTURE``,
the OCCT release and the tessellation), which a wheel's module and library make alike: every release whose module
makes the same structures reads the ones an earlier one kept, and one whose number moved reads none of them (they
are left for ``cad cache prune``). Until this release they were kept in the module's own folder, and are not read.
Its meshes are kept by what decides their bytes, as the command line's are (``kept.page_meshes``): every install on
the computer whose wheel's module meshes the same bytes keeps them in one folder, whatever its release. ``cad cache prune`` holds the pages' folders and the command line's to one size
together and removes every other reader's.

**A mesh the command line made is read, never written.** A part's mesh is looked for first where this install's own
reader keeps the ones it meshed (``Parts()``: what a still, an export or an inspection read), so a page meshes no
part a command meshed. A page names a mesh by its part's geometry key and tessellation (``<key>@<tessellation>``); the
reader keeps one by ``serve._kept_by``: the bare key where the key is the digest of the part's own shape bytes or
names no geometry by digest (a STEP's), else the key and the digest of the bytes held for it. So the bare key at the
reader's tessellation finds exactly the meshes the reader kept by their own geometry, and a key a file's claims made
of several geometries finds none, and is the page's to mesh and keep in its own folder.

**A structure a script's worker wrote is read the same way.** Behind each run's answer, a script's worker writes,
of each ``.xbf`` its build wrote, the document's structure, of the document libcad opens of what it saved the file
of, under the name a page asks for it by and what decides its bytes (``giving.kept_structure``: a release whose
library makes other structures reads none an earlier one's worker wrote), and each new part's mesh, in this
install's reader's folder (``cad._engine.giving``); a structure is looked for there first, so a page that opens a
model a run built derives none, and of a part the worker meshed reads the mesh as it reads a command's. The library
makes a structure the same bytes as the module (a page checks a structure as it reads it either way); nothing ties
the two but the release that carries both, so a checkout whose library was built from other sources than its module
is the one place they could differ.

**Whose pieces.** A request names its producer, the SHA-256 of the module that derived the piece or would read it; one
that is not the module this viewer serves (a page an earlier release left open) is refused, so a page reads and writes
only through the viewer of its own module. No fact another module's page wrote is ever answered; a structure or a mesh
is where another release's viewer kept it in the folder both name alike (``kept.page_structures``,
``kept.page_meshes``), which only modules that make the same bytes do. A page reads a structure from here as it reads
its core's (its prototypes and instances, every placement finite numbers, each prototype's index and key); one that
does not read is derived, never a failed read, and one its core's own does not confirm, where the core is open to mesh,
is read again by the core's and kept in its place.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

__all__ = ["ANSWER_BYTES", "ANSWER_HEADER", "IDS", "KINDS", "LATER", "NONE", "Store", "answer", "answer_bytes",
           "answered"]

#: The pieces a page keeps, each with the most bytes one may be: a document's structure, a part's mesh and an
#: element's facts.
KINDS = {"structure": 256 * 2**20, "mesh": 256 * 2**20, "fact": 2**20}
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
    """The pieces the pages of module ``module`` keep (the module docstring), under ``root`` (the cache folder's
    ``parts``): an element's facts in the module's folder (``page``), the structures in the folder
    ``kept.page_structures`` names (``structures``), the meshes in the one ``kept.page_meshes`` names (``meshes``)."""

    def __init__(self, module: str, root: Path | None = None) -> None:
        from cad._engine.render.kept import Parts, page_meshes, page_reader, page_structures

        from .assets import page_module, runtime_root

        self.page = Parts(root, reader=page_reader(module))
        carried = page_module(runtime_root() / "viewer")
        meshes, structures = page_meshes(module, carried), page_structures(module, carried)
        self.meshes = self.page if meshes == self.page.reader else Parts(root, reader=meshes)
        self.structures = self.page if structures == self.page.reader else Parts(root, reader=structures)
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

    def get(self, kind: str, ident: str, claimed: dict[str, str] | None = None) -> bytes | None:
        """Piece ``ident`` of ``kind``: a mesh the command line's reader kept or a structure a script's worker wrote
        where this install's reader keeps its parts, else the pages' own; None for none. ``claimed``: what the mesh of
        each key a file's claims made of several geometries is kept by in the reader's folder, of the document the
        read is of (``making.Made.claimed``)."""
        name = named(kind, ident)
        if kind == "structure":
            from cad._engine.giving import kept_structure

            reader = self._reader()
            found = reader[0].get(kept_structure(ident)) if reader is not None else None
            if found is not None:
                return found[0]
        elif kind == "mesh":
            key, mark, tessellation = ident.rpartition("@")
            # A name with a ``~`` is the reader's own for a claimed key's mesh, never a page's: it finds none here;
            # nor does one with a ``/``, which is a piece of another kind kept there, never a part's key.
            reader = self._reader() if mark and "~" not in key and "/" not in key else None
            if reader is not None and tessellation == reader[1]:
                found = reader[0].get((claimed or {}).get(key, key))
                if found is not None:
                    return found[0]
        found = self._folder(kind).get(name)
        return None if found is None else found[0]

    def _folder(self, kind: str) -> Any:
        return self.meshes if kind == "mesh" else self.structures if kind == "structure" else self.page

    def put(self, kind: str, ident: str, data: bytes) -> bool:
        """Piece ``ident`` of ``kind`` kept in the pages' own folder for it; False where it cannot be written."""
        return self._folder(kind).put(named(kind, ident), data, {})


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
