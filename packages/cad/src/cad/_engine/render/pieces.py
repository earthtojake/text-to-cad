"""The pieces a page reads of a document that the process which holds it for reading writes, so the page derives
neither.

A page reads a kernel document itself and looks for each piece it needs of one -- the document's structure, a part's
mesh, a part's groups, an element's facts -- in the stores that may hold it before it derives it (``cad._viewer.derived``:
the viewer service's, on this computer's disk). Two of those pieces libcad makes the same bytes here as the module a
page reads with does, and those the file's reader writes of the ``.xbf`` it holds, once it is idle after it read a
new version of it (``reading.Reading.tend``), from the document it holds open (``kept.Kept``), which is read no
second time:

- **the document's structure** (``Document.structure``), read under the file's stem: kept by the name a page asks for
  it by, ``structure/xbf:<the file's state>:<its stem>`` (``structure_id``);
- **each part's groups** (``Document.groups``: which faces and which edges are one, whole numbers alone), made from
  the shape bytes the document holds for the part, in a part of its own (``stills.part_groups``: the bytes the
  document says, and nothing kept open for them), kept by ``groups/<the part's geometry key>``, for a part keyed by
  its own geometry (``serve._kept_by``: a key a file's claims made of several geometries names no one part's
  groups, and is the page's to derive).

**A part's mesh is not one of them.** The module and the library do not mesh a part to the same bytes: the points
and normals are the same, but on some faces they are joined into other triangles (across another diagonal), or the
same triangles or points are listed in another order. So no mesh is written for a page: a page meshes the parts no
command meshed. (What a still or an export meshed is kept for the commands, ``kept.Parts``, and the viewer
service's store answers a page those.) **Nor is anything of a STEP**, whose pieces the two are not known to make the
same bytes.

**Where.** In the folder the holder's reader keeps its parts' meshes in (``kept.Parts``, the document's own
``Kept.parts``): written whole and moved into place, one file a piece, read back only by a reader of the same library.
The viewer service's store looks there for a structure and a part's groups before the pages' own folder.

**Bounded by what is new.** A version costs its structure, asked of the open document and written; its parts cost
nothing but the ones whose keys the version before did not hold, each its groups made once and never again while any
reader's folder keeps them. The structure of the version before is removed as the next is written: a document has
one here. A version is written only while its file is in the state it was read in. Before each part the writer asks
whether to go on (``go_on``), so it ends within one part's groups of being told to stop; what was left is written
by the next call.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

__all__ = ["GROUPS", "STRUCTURE", "Pieces", "named", "structure_id"]

#: The kinds of piece a holder writes.
STRUCTURE = "structure"
GROUPS = "groups"


def named(kind: str, ident: str) -> str:
    """The name the piece a page asks for as ``ident`` of ``kind`` is kept by, in any reader's folder."""
    return f"{kind}/{ident}"


def structure_id(where: Path, version: str) -> str:
    """What a page names the structure of the ``.xbf`` at ``where`` by, the file in the state ``version``
    (``ids.stamp``, the version the viewer service says of it): the format, that state and the file's stem, under
    which the structure is read."""
    return f"xbf:{version}:{where.stem}"


class Pieces:
    """The pieces written of the document ``kept`` holds (a ``kept.Kept`` whose document is left open and whose
    parts are kept on disk; the module docstring). It remembers the version it has seen to, the name that
    document's structure is kept by and the keys of the parts it has seen to. For the thread that reads ``kept``,
    between its reads."""

    def __init__(self, kept: Any) -> None:
        self.kept = kept
        self.done: str | None = None  # the version seen to: written, or found not to be written
        self.structure: str | None = None  # what the structure it wrote last is kept by
        self.seen: set[str] = set()  # the keys of the parts seen to, of the version before and this one

    def due(self) -> bool:
        """Whether ``kept`` holds a version not seen to yet."""
        return self.kept.version is not None and self.kept.version != self.done

    def write(self, go_on: Callable[[], bool] = lambda: True) -> dict[str, Any]:
        """The pieces of the version ``kept`` holds written, where it is not seen to. What it did: ``structure``
        (whether it wrote one), ``groups`` (how many parts' it made) and ``whole`` (False where ``go_on`` said to
        stop before every part was seen to: call again). Nothing is written, and the version is seen to, of a
        document that is no ``.xbf``, one not left open or with no parts kept on disk, one whose file is no longer
        in the state it was read in, or where the cache folder cannot be written."""
        from cad._engine.render.stills import part_groups
        from cad._engine.serve import _kept_by

        kept = self.kept
        did: dict[str, Any] = {"structure": False, "groups": 0, "whole": True}
        if not self.due():
            return did
        version = str(kept.version)
        if kept.document is None or kept.parts is None or kept.path.suffix.lower() != ".xbf" or not _as_read(kept):
            self.done = version
            return did
        parts, document = kept.parts, kept.document
        name = named(STRUCTURE, structure_id(kept.path, version))
        if self.structure != name:
            if not parts.put(name, document.structure(), {}):
                self.done = version
                return did
            if self.structure is not None:
                parts.drop(self.structure)
            self.structure = name
            did["structure"] = True
        now: set[str] = set()
        for prototype in kept.read_structure["prototypes"]:
            key = prototype["key"]
            if key in self.seen or key in now:
                now.add(key)
                continue
            if not go_on():
                did["whole"] = False
                break
            kept_as, shape = named(GROUPS, key), kept.shapes[key]
            if parts.get(kept_as) is None and (kept.kept_by.get(key) or _kept_by(key, shape)) == key:
                if not parts.put(kept_as, part_groups(shape), {}):
                    break
                did["groups"] += 1
            now.add(key)
        # Whole: the parts this version holds. Not whole: those and the last's, so the next call sees to the rest.
        if did["whole"]:
            self.seen, self.done = now, version
        else:
            self.seen |= now
        return did


def _as_read(kept: Any) -> bool:
    """Whether the document's file is in the state ``kept`` read it in (a document given from memory: the state it
    was given as), so a piece named by that state is one a page of that file asks for."""
    try:
        return kept.state() == kept.version
    except OSError:
        return False
