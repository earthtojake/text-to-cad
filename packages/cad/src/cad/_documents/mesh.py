"""``MeshFile`` and ``Glb``: a file of triangles, an STL, a 3MF or a GLB."""

from __future__ import annotations

import json
import os
import struct
from collections.abc import Mapping
from pathlib import PurePosixPath
from urllib.parse import unquote, urlparse

from .base import Listing, inside, own_file
from .engine import PRINTER, EngineFile

__all__ = ["BESIDE", "Glb", "MeshFile", "Stl", "glb_beside"]

# The files a GLB names beside it that a page reads with it: its buffers and its images.
BESIDE = frozenset({".bin", ".png", ".jpg", ".jpeg", ".webp", ".ktx2"})
_GLB_JSON_LIMIT = 64 << 20


# The mesh kinds, by their types' ids, in the order a page offers them.
_MESHES = ("stl", "threemf", "glb")


class MeshFile(EngineFile):
    """An STL or a 3MF: one file, which its page reads as it is, pictured by a still and exported as each of the
    other mesh kinds."""

    def exports(self) -> tuple[str, ...]:
        return tuple(kind for kind in _MESHES if kind != self.entry.id)

    def local_options(self, verb: str) -> Mapping[str, str]:
        return PRINTER if verb == "dfm" else {}

    def apps(self) -> tuple[str, ...]:
        """The slicers, and FreeCAD."""
        return ("bambu", "orca", "prusa", "freecad")


class Stl(MeshFile):
    """An STL."""

    def apps(self) -> tuple[str, ...]:
        """Blender too, which imports an STL (``cad._viewer.open_in.BLENDER_SCRIPT``) and no 3MF without an
        add-on."""
        return (*super().apps(), "blender")


class Glb(MeshFile):
    """A GLB: its file, and the buffers and images it names beside it."""

    def apps(self) -> tuple[str, ...]:
        """Blender, which imports a GLB (``cad._viewer.open_in.BLENDER_SCRIPT``); no slicer takes one."""
        return ("blender",)

    def files(self, path: str) -> Listing:
        """The GLB and each file it names beside it (``glb_beside``) that is a buffer or an image (``BESIDE``) with no
        hidden name on its way."""
        folder = os.path.dirname(path)

        def beside() -> list[str]:
            return [each for each in glb_beside(path)
                    if os.path.splitext(each)[1].lower() in BESIDE
                    and not any(part.startswith(".")
                                for part in os.path.relpath(each, folder).replace(os.sep, "/").split("/"))]

        return own_file(path, beside)


def glb_beside(path: str) -> list[str]:
    """The files a GLB names beside it (its buffers' and images' URIs that are no ``data:`` URI), each where it is: in
    the GLB's own folder or below it, its real path too (a link out of the folder names nothing), never through a
    ``..``, and never by a name with a ``\\`` or a ``:`` (a drive's, a share's, a stream's), which a URI does not
    spell and Windows would read as a path of its own, nor a NUL, which no path holds. None of a GLB that does not
    read, and none of a part of its JSON that is not what glTF says (``buffers`` that is no list, a URI no URL)."""
    from cad._engine.export.glb import JSON_CHUNK, MAGIC

    try:
        with open(path, "rb") as handle:
            head = handle.read(20)
            if len(head) < 20:
                return []
            magic, _version, _length, size, kind = struct.unpack("<IIIII", head)
            if magic != MAGIC or kind != JSON_CHUNK or size > _GLB_JSON_LIMIT:
                return []
            document = json.loads(handle.read(size).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, struct.error):
        return []
    folder = os.path.dirname(path)
    real = os.path.realpath(folder)
    found = []
    lists = (document.get("buffers"), document.get("images")) if isinstance(document, dict) else ()
    for item in [item for items in lists if isinstance(items, list) for item in items]:
        uri = item.get("uri") if isinstance(item, dict) else None
        if not isinstance(uri, str) or not uri or uri.lower().startswith("data:") or _scheme(uri):
            continue
        named = unquote(uri.split("#", 1)[0].split("?", 1)[0])
        relative = PurePosixPath(named)
        if "\\" in named or ":" in named or "\0" in named or relative.is_absolute() or ".." in relative.parts \
                or not relative.parts:
            continue
        beside = os.path.normpath(os.path.join(folder, *relative.parts))
        if inside(os.path.realpath(beside), real):
            found.append(beside)
    return found


def _scheme(uri: str) -> bool:
    """Whether ``uri`` names a scheme of its own (``https:``), or is no URL at all (an unclosed ``[``): no file beside."""
    try:
        return bool(urlparse(uri).scheme)
    except ValueError:
        return True
