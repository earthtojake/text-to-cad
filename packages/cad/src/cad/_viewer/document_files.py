"""A document's files, as its page reads them: one listing for every type, by how the type is viewed.

A page draws a document from its files alone (``GET /api/documents/<id>``'s ``files``, each sent by ``GET
/api/documents/<id>/file?name=``). This module says which they are, for every type, from the registry's ``view``
(``cad.registry``), and is what the engine can read, never what a share holds:

* ``document``, ``drawing``, ``mesh``: the document's own file -- an ``.xbf``, a STEP, a DXF, an STL, a 3MF, a GLB --
  and, of a GLB, the buffers and images it names beside it (``glb_beside``);
* ``field``: a GSL model's own file and the files beside it its field is made of (``gsl_reads``): each mesh, STEP
  body and warp it imports and each ``.gsl`` of a package folder it imports, so a change to any of them moves its
  version; the package folder itself, and a file it names that is not there, are looked at, not listed;
* ``plot``: a KiCad board's or schematic's project (``kicad_project``);
* ``robot``: a robot description's files (``robot_files``), with what its page needs to find each file the
  description names (``facts``: ``urdf``, ``packages``, ``references``, ``unsent``).

Each file is named by its path from the document's folder, ``/`` between folders, the document's own first, with its
size and its version: its state (``state.stamp``, from one ``stat``), an opaque string to a page, never a digest of
its bytes. A document's version is a digest of its files' names and versions (``together``), so it moves when any of
them does. ``looked`` is every path a listing depends on -- its files, and the paths it looked for that are not there
-- which the engine's watcher stats to know when to list a document again (``watcher.py``). Nothing is read of a file
to list it but a KiCad schematic's sheet names, a robot's descriptions, a GLB's JSON and a GSL model's text.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat as stat_module
import struct
from pathlib import PurePosixPath
from typing import Any, NamedTuple
from urllib.parse import unquote, urlparse

from cad.registry import DOCUMENT_TYPES
from cad._state.folder import stamp

__all__ = ["Listing", "VIEWS", "entries", "file_of", "file_stamp", "folder_time", "glb_beside", "gsl_reads", "listing",
           "look", "size_of", "state", "together"]

# How each kind's document is viewed (``cad.registry``'s ``view``), by the kind the API names it by (``wire``).
VIEWS = {entry.wire: entry.view for entry in DOCUMENT_TYPES.values()}
# The files a GLB names beside it that a page reads with it: its buffers and its images.
BESIDE = frozenset({".bin", ".png", ".jpg", ".jpeg", ".webp", ".ktx2"})
_GLB_JSON_LIMIT = 64 << 20
# The most of a GSL model's text read for the files it names: a model is a few kilobytes of text.
_GSL_TEXT_LIMIT = 16 << 20


class Listing(NamedTuple):
    """A document's files now: ``files``, ``(name, path, version)`` each, its own first; ``facts``, what its page needs
    beside them (a robot's); ``looked``, every path the listing depends on."""

    files: tuple[tuple[str, str, str], ...]
    facts: dict[str, Any]
    looked: tuple[str, ...]

    @property
    def version(self) -> str:
        return together(self.files)


def file_stamp(path: str) -> str | None:
    """A regular file's version (``state.stamp``), None for anything else or nothing."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return stamp(found) if stat_module.S_ISREG(found.st_mode) else None


def look(path: str) -> str | None:
    """What a looked-at path is now, as the watcher compares it (``state``); None for nothing there."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return state(found)


def state(found: os.stat_result) -> str | None:
    """What a path one ``stat`` found is, as the watcher compares it: a regular file's version; a folder's state, its
    time (which its entries changing move, ``folder_time``) and its own state token (``state.stamp``: another folder
    put in its place with the same time is another state); None for anything else."""
    if stat_module.S_ISREG(found.st_mode):
        return stamp(found)
    return f"folder-{found.st_mtime_ns}-{stamp(found)}" if stat_module.S_ISDIR(found.st_mode) else None


def folder_time(said: str | None) -> int | None:
    """The time a folder's state (``state``) says its entries last changed, in nanoseconds; None for any other state."""
    if not said or not said.startswith("folder-"):
        return None
    return int(said.split("-", 2)[1])


def together(files) -> str:
    """The version of files together, ``(name, path, version)`` each: a digest of their names and versions."""
    lines = sorted(f"{name}\0{version}" for name, _path, version in files)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def size_of(version: str) -> int:
    """The size a file's version says (``state.stamp``: ``<ino>-<size>-<mtime_ns>-<ctime_ns>``, hexadecimal)."""
    return int(version.split("-")[1], 16)


def entries(found: Listing) -> list[dict[str, Any]]:
    """The files of a listing as a page reads them: ``{"name", "size", "version"}`` each, its own first."""
    return [{"name": name, "size": size_of(version), "version": version} for name, _path, version in found.files]


def file_of(found: Listing, name: str) -> str | None:
    """The path of the file a listing names ``name``, or None: no path a request names is opened."""
    return next((path for listed, path, _version in found.files if listed == name), None)


def listing(path: str, kind: str) -> Listing:
    """The files of the document of ``kind`` at ``path``; ``FileNotFoundError`` once its own file is gone."""
    view = VIEWS.get(kind)
    if view == "plot":
        from . import kicad_project

        return kicad_project.found(path, kind)
    if view == "robot":
        from . import robot_files

        return robot_files.found(path, kind)
    if view is None:
        raise ValueError(f"{kind} is no kind of document")
    own = file_stamp(path)
    if own is None:
        raise FileNotFoundError(f"No file at {path}")
    files = {os.path.basename(path): (path, own)}
    looked = [path]
    folder = os.path.dirname(path)
    if kind == "glb":
        for beside in glb_beside(path):
            name = os.path.relpath(beside, folder).replace(os.sep, "/")
            if os.path.splitext(beside)[1].lower() not in BESIDE or any(part.startswith(".") for part in name.split("/")):
                continue
            looked.append(beside)
            version = file_stamp(beside)
            if version is not None:
                files.setdefault(name, (beside, version))
    elif kind == "gsl":
        for beside in gsl_reads(path):
            looked.append(beside)
            version = file_stamp(beside)
            if version is not None:
                files.setdefault(os.path.relpath(beside, folder).replace(os.sep, "/"), (beside, version))
    own, *beside = ((name, where, version) for name, (where, version) in files.items())
    return Listing((own, *sorted(beside)), {}, tuple(dict.fromkeys(looked)))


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
        if _inside(os.path.realpath(beside), real):
            found.append(beside)
    return found


def gsl_reads(path: str) -> list[str]:
    """The paths beside GSL model ``path`` that its field is made of, by its text (``cad.omega._mesh.reads``, as the
    field's key reads them): each asset it imports and each package folder it imports with that folder's ``.gsl``
    files, each where it is, a name that is not there too. Only in the model's own folder or below it, its real path
    too, never through a ``..`` nor by a hidden name; none of a model that does not read. No omega-core: the text alone.
    """
    from pathlib import Path

    from cad.omega._mesh import reads

    try:
        with open(path, "rb") as handle:
            text = handle.read(_GSL_TEXT_LIMIT).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return []
    folder = os.path.dirname(path)
    real = os.path.realpath(folder)
    found = []
    for named in reads(Path(path), text):
        relative = os.path.relpath(named, folder).replace(os.sep, "/")
        parts = relative.split("/")
        if any(part in ("", "..") or part.startswith(".") or ":" in part or "\\" in part or "\0" in part
               for part in parts):
            continue
        beside = os.path.normpath(os.path.join(folder, *parts))
        if _inside(os.path.realpath(beside), real):
            found.append(beside)
    return found


def _scheme(uri: str) -> bool:
    """Whether ``uri`` names a scheme of its own (``https:``), or is no URL at all (an unclosed ``[``): no file beside."""
    try:
        return bool(urlparse(uri).scheme)
    except ValueError:
        return True


def _inside(path: str, folder: str) -> bool:
    """Whether ``path`` is ``folder`` or below it (both real paths); not on another drive."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive, or one absolute and one not
        return False
