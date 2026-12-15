"""A document's files, as its page reads them: one listing for every type, each type's own.

A page draws a document from its files alone (``GET /api/documents/<id>``'s ``files``, each sent by ``GET
/api/documents/<id>/file?name=``). Which they are is the document's type's to say (``cad._documents``: its
``files``, which ``listing`` asks), and is what the engine can read, never what a share holds:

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

import os
import stat as stat_module
from typing import Any

from cad._documents import Listing, of
from cad._documents.base import file_stamp, together
from cad._documents.gsl import gsl_reads
from cad._documents.mesh import BESIDE, glb_beside
from cad._state.folder import stamp

__all__ = ["BESIDE", "Listing", "entries", "file_of", "file_stamp", "folder_time", "glb_beside", "gsl_reads",
           "listing", "look", "size_of", "state", "together"]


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
    """The files of the document of ``kind`` at ``path``, as its type lists them (``Type.files``);
    ``FileNotFoundError`` once its own file is gone."""
    return of(kind).files(path)
