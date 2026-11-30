"""A KiCad board's or schematic's project files, as its page reads them to plot it itself.

The page's KiCad reader draws a board or a schematic from its project's text (``@cad/core``'s ``lib/kicad``): this
module says which files of the document's project it may read, and is the only way it reads them.

* ``GET /api/v1/documents/<kicad_pcb|kicad_sch>/<id>/project`` (``listing``): ``{"version", "document", "files"}``
  and, of a schematic, ``"root"``: each file by its ``name`` relative to the document's folder (``/`` between
  folders), its ``version`` (``mtime_ns-size``) and its ``bytes``, the document's own first; ``document`` its own name;
  ``root`` the hierarchy's root sheet; ``version`` what they are together, which changes when any of them does.
* ``GET .../source?name=<name>`` (``file_of``): that file's bytes, its version in ``x-cad-version``; a name the
  listing does not hold now is a 404. The path opened is the listing's own: no path a request names is opened.
* ``GET /api/v1/documents/<id>/version?after=V&wait=S`` (``wait``): the combined version, once it is not ``V`` or
  after ``S`` seconds, in the shape the engine answers a kernel document's in, so a page waits on a KiCad document
  as it waits on a model.

The files are the project's (``cad.kicad._files``): of a board, the board and the ``.kicad_pro`` beside it; of a
schematic, every sheet of its hierarchy from the project's root sheet (``sheet_files``: each ``Sheetfile`` followed)
and the root's ``.kicad_pro``. A file inside the document's own folder, every link on its way resolved, that is a
regular file with a KiCad design file's suffix and no hidden segment, is listed by its path there. A sheet outside
it is listed only where the hierarchy names it (``sheet_files``, links resolved) and it is a regular ``.kicad_sch``
the catalog would open by its path anyway (``scanner.is_catalog_file``: a CAD file, its own name not hidden, as every
document is opened by its absolute path), no hidden folder below the ``..`` steps of its name, which is its path from
the document's folder (``../common/power.kicad_sch``), as the page's reader joins a ``Sheetfile`` to the folder of
the sheet naming it; any other file a hostile schematic names (a key, a link to one, a file of another suffix) is
not, and the page's reader says the sheet is not there. ``source?name=`` sends a listed name alone. Nothing is read
but the sheets' own names of their sheets; a file's version is its ``stat``. What was found is kept by the files'
stamps, and found again only when one changes.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_module
import threading
import time
from pathlib import Path, PurePosixPath

__all__ = ["KINDS", "file_of", "listing", "version", "wait"]

KINDS = frozenset({"kicad_pcb", "kicad_sch"})
# The suffixes a project file the page reads has.
_SUFFIXES = (".kicad_pcb", ".kicad_sch", ".kicad_pro")
# How often a wait looks at the files, in seconds, and the longest it waits (the engine's own wait's).
_LOOK = 0.5
WAIT_LIMIT = 60.0
# What was found of each document (its real path and kind): every file it looked for, there or not, by its path with
# its stamp then (None for none), and the files it found, ``(name, path)``.
_FOUND: dict[tuple[str, str], tuple[tuple[tuple[str, str | None], ...], tuple[tuple[str, str], ...]]] = {}
_FOUND_LIMIT = 256
_LOCK = threading.Lock()


def _stamp(path: str) -> str | None:
    """A regular file's version (``mtime_ns-size``), None for anything else or nothing."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return f"{found.st_mtime_ns}-{found.st_size}" if stat_module.S_ISREG(found.st_mode) else None


def _named(real: str, folder: str) -> str | None:
    """``real``'s name under ``folder`` (both resolved), ``/`` separated, or None for a file a page may not read:
    outside it, hidden on its way, or of another suffix."""
    try:
        relative = os.path.relpath(real, folder)
    except ValueError:  # another drive
        return None
    parts = PurePosixPath(Path(relative).as_posix()).parts
    if not parts or parts[0] == ".." or os.path.isabs(relative) or any(part.startswith(".") for part in parts):
        return None
    return "/".join(parts) if parts[-1].lower().endswith(_SUFFIXES) else None


def _outside(real: str, folder: str) -> str | None:
    """The name of a sheet outside ``folder`` that the hierarchy names (``real``, resolved): its path from ``folder``,
    its ``..`` steps first, ``/`` separated; None for a file a page may not read (see the module): not a
    ``.kicad_sch``, one the catalog would not open, a hidden folder below the steps, or another drive."""
    from .scanner import is_catalog_file

    if not real.lower().endswith(".kicad_sch") or not is_catalog_file(real):
        return None
    try:
        relative = os.path.relpath(real, folder)
    except ValueError:  # another drive
        return None
    parts = PurePosixPath(Path(relative).as_posix()).parts
    ups = next((index for index, part in enumerate(parts) if part != ".."), len(parts))
    if not ups or ups == len(parts) or os.path.isabs(relative) or any(part.startswith(".") for part in parts[ups:]):
        return None
    return "/".join(parts)


def _find(real: str, kind: str) -> tuple[list[str], list[tuple[str, str]]]:
    """The project files of the document at ``real`` (resolved): every path looked for, and ``(name, path)`` of
    each found that a page may read, its own first."""
    from cad.kicad._files import root_sheet, sheet_files

    folder = os.path.dirname(real)
    candidates: list[str] = [real]
    sheets: set[str] = set()  # the hierarchy's sheets, resolved: those alone may be outside the folder
    if kind == "kicad_pcb":
        candidates.append(str(Path(real).with_suffix(".kicad_pro")))
    else:
        try:
            named = [str(sheet) for sheet in sheet_files(real)]
        except (OSError, ValueError):  # a hierarchy that does not read: the page's reader says why, of its own file
            named = []
        candidates += named
        sheets = {os.path.realpath(sheet) for sheet in named}
        candidates.append(str(root_sheet(real).with_suffix(".kicad_pro")))
    found: dict[str, str] = {}
    for candidate in candidates:
        resolved = os.path.realpath(candidate)
        name = _named(resolved, folder)
        if name is None and resolved in sheets:
            name = _outside(resolved, folder)
        if name is not None and name not in found and _stamp(resolved) is not None:
            found[name] = resolved
    own = os.path.basename(real)
    files = [(own, found[own])] + sorted((name, path) for name, path in found.items() if name != own) if own in found else []
    return list(dict.fromkeys([*candidates, *(path for _name, path in files)])), files


def _files(path: str, kind: str) -> list[tuple[str, str, str]]:
    """The document's project files now, ``(name, path, version)``, found again only when a file it looked for is
    not as it was (changed, gone, or there now)."""
    real = os.path.realpath(path)
    key = (real, kind)
    with _LOCK:
        held = _FOUND.get(key)
    if held is None or any(_stamp(where) != then for where, then in held[0]):
        looked, found = _find(real, kind)
        held = (tuple((where, _stamp(where)) for where in looked), tuple(found))
        with _LOCK:
            _FOUND[key] = held
            while len(_FOUND) > _FOUND_LIMIT:
                _FOUND.pop(next(iter(_FOUND)))
    stamps = dict(held[0])
    return [(name, where, stamps[where]) for name, where in held[1] if stamps.get(where) is not None]  # type: ignore[misc]


def _together(files: list[tuple[str, str, str]]) -> str:
    lines = sorted(f"{name}\0{stamp}" for name, _where, stamp in files)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def listing(path: str, kind: str) -> dict:
    """What ``GET .../project`` answers of the document at ``path`` (``kind``: ``kicad_pcb``, ``kicad_sch``)."""
    files = _files(path, kind)
    if not files:
        raise FileNotFoundError(f"No file at {path}")
    answer: dict = {"version": _together(files), "document": files[0][0],
                    "files": [{"name": name, "version": stamp, "bytes": int(stamp.rsplit("-", 1)[1])}
                              for name, _where, stamp in files]}
    if kind == "kicad_sch":
        from cad.kicad._files import root_sheet

        root = _named(os.path.realpath(root_sheet(os.path.realpath(path))), os.path.dirname(os.path.realpath(path)))
        answer["root"] = root if root in {name for name, _where, _stamp in files} else files[0][0]
    return answer


def file_of(path: str, kind: str, name: str) -> str | None:
    """The path of the project file ``name`` (as ``listing`` names it) of the document at ``path``, or None."""
    for listed, where, _stamp in _files(path, kind):
        if listed == name:
            return where
    return None


def version(path: str, kind: str) -> str:
    """The version the document's project files are together now (``listing``'s); FileNotFoundError once it is gone."""
    files = _files(path, kind)
    if not files:
        raise FileNotFoundError(f"No file at {path}")
    return _together(files)


def wait(path: str, kind: str, after: str | None, seconds: float) -> str:
    """``version`` once it is not ``after``, or after ``seconds`` (at most ``WAIT_LIMIT``), looked at twice a second."""
    deadline = time.monotonic() + min(max(seconds, 0.0), WAIT_LIMIT)
    while True:
        found = version(path, kind)
        left = deadline - time.monotonic()
        if after is None or found != after or left <= 0:
            return found
        time.sleep(min(_LOOK, left))
