"""A KiCad board's or schematic's project files, as its page reads them to plot it itself.

The page's KiCad reader draws a board or a schematic from its project's text (``@cad/core``'s ``lib/kicad``): this
module says which files of the document's project it may read, and is the only way it reads them.

``GET /api/documents/<id>`` (``found``) lists the files as every document's are listed (``document_files``): each by
its ``name`` relative to the document's folder (``/`` between folders), its version (its state, ``state.stamp``) and
its size, the document's own first, each sent by ``GET /api/documents/<id>/file?name=``; nothing beside them. A name
the listing does not hold now is a 404: the path opened is the listing's own, and no path a request names is opened.

The files are the project's (``cad.kicad._files``): of a board, the board and the ``.kicad_pro`` beside it; of a
schematic, every sheet of its hierarchy from the project's root sheet (``sheet_files``: each ``Sheetfile`` followed)
and the root's ``.kicad_pro``. A file inside the document's own folder, every link on its way resolved, that is a
regular file with a KiCad design file's suffix and no hidden segment, is listed by its path there. A sheet outside
it is listed only where the hierarchy names it (``sheet_files``, links resolved) and it is a regular ``.kicad_sch``
a page would open by its path anyway (``scanner.is_document_file``: a CAD file, its own name not hidden, as every
document is read by its absolute path), no hidden folder below the ``..`` steps of its name, which is its path from
the document's folder (``../common/power.kicad_sch``), as the page's reader joins a ``Sheetfile`` to the folder of
the sheet naming it; any other file a hostile schematic names (a key, a link to one, a file of another suffix) is
not, and the page's reader says the sheet is not there. Nothing is read
but the sheets' own names of their sheets; a file's version is its ``stat``. What was found is kept by the files'
stamps, and found again only when one changes.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path, PurePosixPath

from .document_files import Listing, file_stamp

__all__ = ["found"]

# The suffixes a project file the page reads has.
_SUFFIXES = (".kicad_pcb", ".kicad_sch", ".kicad_pro")
# What was found of each document (its real path and kind): every file it looked for, there or not, by its path with
# its stamp then (None for none), and the files it found, ``(name, path)``.
_FOUND: dict[tuple[str, str], tuple[tuple[tuple[str, str | None], ...], tuple[tuple[str, str], ...]]] = {}
_FOUND_LIMIT = 256
_LOCK = threading.Lock()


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
    ``.kicad_sch``, one a page would not open, a hidden folder below the steps, or another drive."""
    from .scanner import is_document_file

    if not real.lower().endswith(".kicad_sch") or not is_document_file(real):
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
        if name is not None and name not in found and file_stamp(resolved) is not None:
            found[name] = resolved
    own = os.path.basename(real)
    files = [(own, found[own])] + sorted((name, path) for name, path in found.items() if name != own) if own in found else []
    return list(dict.fromkeys([*candidates, *(path for _name, path in files)])), files


def _files(path: str, kind: str) -> tuple[list[tuple[str, str, str]], tuple[str, ...]]:
    """The document's project files now, ``(name, path, version)``, found again only when a file it looked for is
    not as it was (changed, gone, or there now), and every path it looked for."""
    real = os.path.realpath(path)
    key = (real, kind)
    with _LOCK:
        held = _FOUND.get(key)
    if held is None or any(file_stamp(where) != then for where, then in held[0]):
        looked, found = _find(real, kind)
        held = (tuple((where, file_stamp(where)) for where in looked), tuple(found))
        with _LOCK:
            _FOUND[key] = held
            while len(_FOUND) > _FOUND_LIMIT:
                _FOUND.pop(next(iter(_FOUND)))
    stamps = dict(held[0])
    return ([(name, where, stamps[where]) for name, where in held[1] if stamps.get(where) is not None],  # type: ignore[misc]
            tuple(stamps))


def found(path: str, kind: str) -> Listing:
    """The document's project files as every document's are listed (``document_files.listing``): no facts beside
    them; ``FileNotFoundError`` once it is gone."""
    files, looked = _files(path, kind)
    if not files:
        raise FileNotFoundError(f"No file at {path}")
    return Listing(tuple(files), {}, looked)

