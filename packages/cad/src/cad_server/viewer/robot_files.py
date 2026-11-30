"""A robot description's files, as its page reads them to resolve the robot itself.

The page resolves a URDF, or an SRDF and the URDF it plans for, in the page (``@cad/core``'s ``lib/urdf``): this
module says which files of the robot it may read, and is the only way it reads them. They are the files a share of
the robot holds (``sharing.file_sources``, judged as every file of a share is), by the same paths, so the page shows
what a share of it would show, and a file a share leaves out is left out here too, and said.

* ``GET /api/v1/documents/<urdf|srdf>/<id>/project`` (``listing``): ``{"version", "document", "files", "urdf",
  "packages", "references", "leftOut"}``: each file by its ``name`` (its path under the files' root, ``/`` between
  folders), its ``version`` (``mtime_ns-size``) and its ``bytes``, the description first; ``document`` the
  description's own name; ``version`` what they are together, which changes when any of them does; and what the page
  needs beside them to find each file the description names (``sharing.robot_view``): an SRDF's ``urdf`` among
  them, the folder of each ROS package a ``package://`` reference names, the file each absolute reference names, and
  each file left out, by its path under the root and why (``reason``, said as ``cad share`` says it, ``said``).
* ``GET .../source?name=<name>`` (``file_of``): that file's bytes, its version in ``x-cad-version``; a name the
  listing does not hold now is a 404. The path opened is the listing's own: no path a request names is opened.
* ``GET /api/v1/documents/<id>/version?after=V&wait=S`` (``wait``): the combined version, once it is not ``V`` or
  after ``S`` seconds, in the shape the engine answers a kernel document's in, so a page waits on a robot as it
  waits on a model.

A robot in the home folder itself, which no share holds (``sharing.root_of``), is still read here, from its own
folder: the page is this computer's. What was found is kept by the stamps of every file it looked at (the
description, its URDF, every file it names, there or not, and an SRDF's folder, where its URDF is looked for), and
found again only when one changes; a file's version is its ``stat``.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_module
import threading
import time
from typing import Any

__all__ = ["KINDS", "file_of", "listing", "version", "wait"]

KINDS = frozenset({"urdf", "srdf"})
# How often a wait looks at the files, in seconds, and the longest it waits (the engine's own wait's).
_LOOK = 0.5
WAIT_LIMIT = 60.0
# What was found of each description (its real path and kind): every path it looked at with its stamp then (None for
# none), the files found, ``(name, path)``, the description's own name, and the rest of the listing.
_FOUND: dict[tuple[str, str], tuple[tuple[tuple[str, str | None], ...], tuple[tuple[str, str], ...], str, dict]] = {}
_FOUND_LIMIT = 64
_LOCK = threading.Lock()


def _stamp(path: str) -> str | None:
    """A regular file's version (``mtime_ns-size``), a folder's (its entries changing move it), None for anything
    else or nothing."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    if stat_module.S_ISREG(found.st_mode):
        return f"{found.st_mtime_ns}-{found.st_size}"
    return f"folder-{found.st_mtime_ns}" if stat_module.S_ISDIR(found.st_mode) else None


def _find(real: str, kind: str) -> tuple[list[str], list[tuple[str, str]], str, dict]:
    """The robot's files (``sharing.file_sources``): every path looked at, ``(name, path)`` of each file a page may
    read, the description first, its own name, and the rest of the listing (``sharing.robot_view``)."""
    from cad_server import sharing

    if not os.path.isfile(real):
        raise FileNotFoundError(f"No file at {real}")
    try:
        sources = sharing.file_sources(real, kind, projects=sharing.project_roots())
    except sharing.Unsharable:
        # A robot in the home folder itself: a share holds none, and the page still reads it, from its own folder.
        sources = sharing.file_sources(real, kind, home="", projects=sharing.project_roots())
    view = sharing.robot_view(sources)
    files = [(file.path, str(file.source)) for file in sources.files]
    own = [entry for entry in files if entry[0] == sources.shared]
    files = own + sorted(entry for entry in files if entry[0] != sources.shared)
    looked = [real, *(path for _name, path in files), *(path for path, _why in sources.left_out)]
    if kind == "srdf":
        looked.append(os.path.dirname(real))  # a URDF there now, or gone, pairs it anew
    return list(dict.fromkeys(looked)), files, str(sources.shared), view


def _held(path: str, kind: str) -> tuple[dict[str, str | None], tuple[tuple[str, str], ...], str, dict]:
    """The robot's files now, found again only when a path it looked at is not as it was (changed, gone, or there
    now): the stamps, the files, the description's name and the rest of the listing."""
    real = os.path.realpath(path)
    key = (real, kind)
    with _LOCK:
        held = _FOUND.get(key)
    if held is None or any(_stamp(where) != then for where, then in held[0]):
        looked, files, own, view = _find(real, kind)
        held = (tuple((where, _stamp(where)) for where in looked), tuple(files), own, view)
        with _LOCK:
            _FOUND[key] = held
            while len(_FOUND) > _FOUND_LIMIT:
                _FOUND.pop(next(iter(_FOUND)))
    return dict(held[0]), held[1], held[2], held[3]


def _files(path: str, kind: str) -> tuple[list[tuple[str, str, str]], str, dict]:
    stamps, files, own, view = _held(path, kind)
    found = [(name, where, stamps[where]) for name, where in files if stamps.get(where) is not None]
    if not any(name == own for name, _where, _stamp in found):
        raise FileNotFoundError(f"No file at {path}")
    return found, own, view


def _together(files: list[tuple[str, str, str]]) -> str:
    lines = sorted(f"{name}\0{stamp}" for name, _where, stamp in files)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def listing(path: str, kind: str) -> dict[str, Any]:
    """What ``GET .../project`` answers of the robot description at ``path`` (``kind``: ``urdf``, ``srdf``)."""
    files, own, view = _files(path, kind)
    return {"version": _together(files), "document": own,
            "files": [{"name": name, "version": stamp, "bytes": int(stamp.rsplit("-", 1)[1])} for name, _where, stamp in files],
            **view}


def file_of(path: str, kind: str, name: str) -> str | None:
    """The path of the file ``name`` (as ``listing`` names it) of the robot description at ``path``, or None."""
    for listed, where, _stamp in _files(path, kind)[0]:
        if listed == name:
            return where
    return None


def version(path: str, kind: str) -> str:
    """The version the robot's files are together now (``listing``'s); FileNotFoundError once it is gone."""
    return _together(_files(path, kind)[0])


def wait(path: str, kind: str, after: str | None, seconds: float) -> str:
    """``version`` once it is not ``after``, or after ``seconds`` (at most ``WAIT_LIMIT``), looked at twice a second."""
    deadline = time.monotonic() + min(max(seconds, 0.0), WAIT_LIMIT)
    while True:
        found = version(path, kind)
        left = deadline - time.monotonic()
        if after is None or found != after or left <= 0:
            return found
        time.sleep(min(_LOOK, left))
