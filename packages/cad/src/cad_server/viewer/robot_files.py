"""A robot description's files, as its page on this computer reads them to resolve the robot itself.

The page resolves a URDF, or an SRDF and the URDF it plans for, in the page (``@cad/core``'s ``lib/urdf``): this
module says which files of the robot it may read here, and is the only way it reads them. They are every file the
robot is drawn from that the engine reads, wherever it is on this computer: the description, an SRDF's URDF (the one
same-folder ``.urdf`` whose ``<robot name>`` is its own, ``urdf_source.read_srdf``; of an SRDF that pairs with none,
the ``.urdf`` files beside it, of which its page says which robot each is), each mesh file a visual or a collision
names as the engine resolves a reference (``urdf_source.mesh_file``: a path, an absolute one, ``file:``,
``package://`` in the ROS package the description is in, a ROS install's among them), and the files a GLB among them
names beside it (its external buffers and images). What a share of the robot holds is ``sharing.file_sources``'s
alone, and decided only when it is shared: a file a share would leave out is read here all the same.

* ``GET /api/v1/documents/<urdf|srdf>/<id>/project`` (``listing``): ``{"version", "document", "files", "urdf",
  "packages", "references", "unsent"}``: each file by its ``name``, its path from the description's folder (``/`` between
  folders, ``..`` steps where it is outside it; a file on another drive by its own path), its ``version``
  (``mtime_ns-size``) and its ``bytes``, the description first; ``document`` the description's own name;
  ``version`` what they are together, which changes when any of them does; ``urdf``, an SRDF's URDF among them;
  ``packages``, the folder of each ROS package a ``package://`` reference names, by such a name; ``references``, the
  file each reference by an absolute path or a ``file:`` URI names (or by a relative one spelt with ``\\``), by its
  name; ``unsent``, the name of each file a reference names that is there but is no file a page reads (an ``.obj``),
  so its page says why it draws none. Nothing is read of a file to list it but the descriptions and a GLB's JSON: a file's version is its ``stat``.
* ``GET .../source?name=<name>`` (``file_of``): that file's bytes, its version in ``x-cad-version``; a name the
  listing does not hold now is a 404. The path opened is the listing's own: no path a request names is opened.
* ``GET /api/v1/documents/<id>/version?after=V&wait=S`` (``wait``): the combined version, once it is not ``V`` or
  after ``S`` seconds, in the shape the engine answers a kernel document's in, so a page waits on a robot as it
  waits on a model.

What may be listed is what the engine's page read before it resolved robots itself, and no more: a mesh file is a CAD
file whose own name is not hidden (``scanner.is_served_cad_asset``, the files route's rule); a GLB's neighbour is a
buffer or an image (``_BESIDE``) in the GLB's own folder or below it, its own name not hidden; each a regular file.
What was found is kept by the stamps of every path it looked at (the descriptions, every file they name, there or
not, a GLB's neighbours, and an SRDF's folder, where its URDF is looked for), and found again only when one changes.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat as stat_module
import struct
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlparse

__all__ = ["KINDS", "file_of", "listing", "version", "wait"]

KINDS = frozenset({"urdf", "srdf"})
# The files a GLB names beside it that a page reads with it: its buffers and its images.
_BESIDE = frozenset({".bin", ".png", ".jpg", ".jpeg", ".webp", ".ktx2"})
# How often a wait looks at the files, in seconds, and the longest it waits (the engine's own wait's).
_LOOK = 0.5
WAIT_LIMIT = 60.0
_GLB_JSON_LIMIT = 64 << 20
# What was found of each description (its real path and kind): every path it looked at with its stamp then (None for
# none), the files found, ``(name, path)``, and the rest of the listing.
_FOUND: dict[tuple[str, str], tuple[tuple[tuple[str, str | None], ...], tuple[tuple[str, str], ...], dict]] = {}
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


def _regular(path: str) -> bool:
    stamp = _stamp(path)
    return stamp is not None and not stamp.startswith("folder-")


def _name(path: str, folder: str) -> str:
    """``path``'s name in the listing: its path from ``folder``, ``/`` separated, ``..`` steps where it is outside it;
    its own path where no relative one reaches it (another drive)."""
    try:
        return Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:  # another drive
        return Path(path).as_posix()


def _glb_beside(path: str) -> list[str]:
    """The files a GLB names beside it (its buffers' and images' URIs that are no ``data:`` URI), each where it is:
    in the GLB's own folder or below it, never through a ``..`` out of it. None of a GLB that does not read."""
    from cad.engine.export.glb import JSON_CHUNK, MAGIC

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
    found = []
    for item in [*(document.get("buffers") or []), *(document.get("images") or [])] if isinstance(document, dict) else []:
        uri = item.get("uri") if isinstance(item, dict) else None
        if not isinstance(uri, str) or not uri or uri.lower().startswith("data:") or urlparse(uri).scheme:
            continue
        relative = PurePosixPath(unquote(uri.split("#", 1)[0].split("?", 1)[0]))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            continue
        found.append(os.path.normpath(os.path.join(folder, *relative.parts)))
    return found


def _find(real: str, kind: str) -> tuple[list[str], list[tuple[str, str]], dict[str, Any]]:
    """The robot's files: every path looked at, ``(name, path)`` of each file the page may read, the description
    first, and the rest of the listing."""
    from cad.engine import mesh_uri
    from cad_server import sharing

    from .scanner import is_hidden_name, is_served_cad_asset

    if not os.path.isfile(real):
        raise FileNotFoundError(f"No file at {real}")
    folder = os.path.dirname(real)
    looked: list[str] = [real]
    files: dict[str, str] = {os.path.basename(real): real}
    view: dict[str, Any] = {"urdf": None, "packages": {}, "references": {}, "unsent": []}

    def take(path: str) -> str | None:
        looked.append(path)
        if not _regular(path):
            return None
        name = _name(path, folder)
        files.setdefault(name, path)
        return name

    urdf: Path | None = Path(real)
    if kind == "srdf":
        looked.append(folder)  # a URDF there now, or gone, pairs it anew
        urdf = sharing.paired_urdf(real)
        if urdf is None:
            # An SRDF that pairs with none: the .urdf files beside it, of which its page says which robot each is.
            try:
                beside = sorted(entry.path for entry in os.scandir(folder)
                                if entry.name.lower().endswith(".urdf") and not is_hidden_name(entry.name))
            except OSError:
                beside = []
            for path in beside:
                take(path)
        else:
            view["urdf"] = take(os.path.normpath(os.path.abspath(urdf)))
    if urdf is not None:
        base = urdf.parent
        for reference in sharing.mesh_references(urdf):
            if mesh_uri.scheme(reference) == "package":
                package = unquote(urlparse(reference).netloc).strip()
                root = mesh_uri.package_root(package, base.resolve()) if package else None
                if root is not None:
                    view["packages"].setdefault(package, _name(str(root), folder))
                named = sharing.as_named(reference, base)
            else:
                local = mesh_uri.local_path(reference)
                named = os.path.normpath(os.path.join(base, local)) if local is not None else None
                if named is not None and (os.path.isabs(local) or "\\" in local):
                    view["references"].setdefault(reference, _name(named, folder))
            if named is None:
                continue
            if not is_served_cad_asset(named):
                # There, but no file the page reads (an .obj, a .dae): named, so its page says why it draws none.
                looked.append(named)
                if _regular(named):
                    view["unsent"].append(_name(named, folder))
                continue
            if take(named) is not None and named.lower().endswith(".glb"):
                for beside in _glb_beside(named):
                    if os.path.splitext(beside)[1].lower() in _BESIDE and not is_hidden_name(os.path.basename(beside)):
                        take(beside)
    own = os.path.basename(real)
    ordered = [(own, real)] + sorted((name, path) for name, path in files.items() if name != own)
    return list(dict.fromkeys(looked)), ordered, view


def _held(path: str, kind: str) -> tuple[dict[str, str | None], tuple[tuple[str, str], ...], dict]:
    """The robot's files now, found again only when a path it looked at is not as it was (changed, gone, or there
    now): the stamps, the files and the rest of the listing."""
    real = os.path.realpath(path)
    key = (real, kind)
    with _LOCK:
        held = _FOUND.get(key)
    if held is None or any(_stamp(where) != then for where, then in held[0]):
        looked, files, view = _find(real, kind)
        held = (tuple((where, _stamp(where)) for where in looked), tuple(files), view)
        with _LOCK:
            _FOUND[key] = held
            while len(_FOUND) > _FOUND_LIMIT:
                _FOUND.pop(next(iter(_FOUND)))
    return dict(held[0]), held[1], held[2]


def _files(path: str, kind: str) -> tuple[list[tuple[str, str, str]], dict]:
    stamps, files, view = _held(path, kind)
    found = [(name, where, stamps[where]) for name, where in files if stamps.get(where) is not None]
    if not found or found[0][1] != files[0][1]:
        raise FileNotFoundError(f"No file at {path}")
    return found, view


def _together(files: list[tuple[str, str, str]]) -> str:
    lines = sorted(f"{name}\0{stamp}" for name, _where, stamp in files)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def listing(path: str, kind: str) -> dict[str, Any]:
    """What ``GET .../project`` answers of the robot description at ``path`` (``kind``: ``urdf``, ``srdf``)."""
    files, view = _files(path, kind)
    return {"version": _together(files), "document": files[0][0],
            "files": [{"name": name, "version": stamp, "bytes": int(stamp.rsplit("-", 1)[1])}
                      for name, _where, stamp in files],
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
