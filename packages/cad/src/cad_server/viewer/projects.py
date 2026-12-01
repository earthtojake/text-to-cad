"""Projects: folders a person opened as one, each shown a folder at a time.

A folder becomes a project only when someone opens it as one: ``cad viewer <folder>``, or Import,
Folder on the viewer's Home (``POST /api/v1/projects``), which a standalone document's menu offers
too, starting at its folder. Nothing else makes one: a run never does, no file in the folder marks
one, and nothing is written to the folder. A project is one entry of the library
(``cad_server.engine.library``: ``root`` the folder's canonical path, its id derived from it,
``ids.derived_id``, when it was first and last opened as one). Remove forgets that entry alone: the
folder and everything in it stay as they are, and its documents are standalone again.

A document belongs to the nearest project above it (``Projects.of``). A file is in the project it is
reached in: one in a linked folder inside a project's is that project's, as one stored there is
(``Projects.holding``: the path a listing or a page reached it by, before its canonical path). So a
folder opened inside a project is that project (``Projects.add`` answers it and makes no entry: projects
do not nest by accident), and a project opened around another leaves the inner one its own.

A project's page under ``/api/v1`` is one folder of it (``Projects.folder``), listed by the one folder walker
(``walker.scan``): a CAD file the library's row where it has an entry, any other file a row with no kind: it is no
document, and has no entry, no note and no page. The folder is the disk's: a file another program drops in is
listed, one deleted is gone, and no file is read to list it. A search (``Projects.search``) is the walker's
(``walker.walk``, ``walker.matching``). Either says when it stopped early (``truncated``), and is kept for
``WALK_KEPT_SECONDS`` after it ends -- longer than any page of that release waits between two reads -- and read by
one reader at a time. The home's read under ``/api`` (``home.py``) lists a folder by the same walker, and keeps
nothing by time.

An id names a file with no record of it (``locate``): the files the engine was named since it started, then
the library's, then the CAD files of the project folders, walked.

The home folder, a folder above it and a disk's root are no project (``Refused``): a walk of one would
be the whole disk's.

Paths go out with ``/`` separators on every platform.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

from cad.engine.ids import canonical, derived_id, file_id
from cad_server.engine.state import stamp

from .backend import absolute_path
from .content_types import extension_of
from .recents import row
from .scanner import VIEWER_EXTENSIONS, to_posix_path
from .walker import matching, scan, walk

# How long a folder's read answers again, from when it ended, before the folder is read anew: longer than a page
# waits between two reads (the home's two seconds, a document's three), so that readers share one.
WALK_KEPT_SECONDS = 4.0


class Refused(ValueError):
    """A folder that is no project, with what to open instead (``hint``)."""

    def __init__(self, words: str, hint: str) -> None:
        super().__init__(words)
        self.hint = hint


class NoFolder(LookupError):
    """A path that names no folder below a project's root."""


def _key(path: str) -> str:
    """``path`` as two paths are compared: the platform's case rule, ``/`` separators."""
    return os.path.normcase(path).replace("\\", "/").rstrip("/") or "/"


def inside(path: str, root: str) -> bool:
    """Whether ``path`` is ``root`` or under it."""
    path, root = _key(path), _key(root)
    return path == root or path.startswith(root if root.endswith("/") else root + "/")


def public(record: dict[str, Any]) -> dict[str, Any]:
    """A project as every route says it: its ``id``, its ``name`` (its folder's), its ``root``, when it was
    first and last opened as one, and whether its folder is gone (``missing``)."""
    root = record["root"]
    return {"id": record["id"], "name": os.path.basename(root.rstrip("/\\")) or root, "root": to_posix_path(root),
            "created": record.get("created"), "opened": record.get("opened"), "missing": not os.path.isdir(root)}


def project_root(path: object) -> str:
    """The canonical folder a project of the folder ``path`` is kept by. ``ValueError`` for a path that is not
    absolute, ``FileNotFoundError`` for one that is no folder, ``Refused`` for the home folder, a folder above
    it or a disk's root."""
    folder = absolute_path(path)
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    root = canonical(folder)
    home = canonical(os.path.expanduser("~"))
    if os.path.dirname(root) == root:
        raise Refused(f"{to_posix_path(root)} is the root of a disk, not one project's folder",
                      "open the folder of one project, inside your home folder")
    if inside(home, root):
        said = "your home folder" if _key(home) == _key(root) else "a folder that holds your home folder"
        raise Refused(f"{to_posix_path(root)} is {said}, not one project's folder",
                      "open the folder of one project inside it")
    return root


def below(path: object) -> list[str]:
    """The names of the folder ``path`` names below a project's root (``/``-separated; none: the root itself).
    ``ValueError`` for an absolute path, or one with an empty, ``.`` or ``..`` part."""
    if path is None or path == "":
        return []
    parts = path.split("/") if isinstance(path, str) else [""]
    if any(part in ("", ".", "..") or os.path.basename(part) != part or os.path.splitdrive(part)[0] for part in parts):
        raise ValueError("path is a folder below the project's root: names joined by /, none of them empty, . or ..")
    return parts


class Projects:
    """The projects of ``library`` (``cad_server.engine.library.Library``), and the reads of their folders."""

    def __init__(self, library) -> None:
        self.library = library
        self._lock = threading.Lock()
        # Each folder read (a listing's scan, a search's walk), by what was read and where: when, and its answer.
        self._kept: dict[tuple[str, str], tuple[float, Any]] = {}
        # One lock a folder read: readers that arrive while it is read take that read's answer.
        self._reading: dict[tuple[str, str], threading.Lock] = {}

    # -- the library's entries ----------------------------------------------------

    def list(self) -> list[dict[str, Any]]:
        """Every project, ``{id, root, created, opened}``, in no order."""
        return [{"id": ident, **entry} for ident, entry in self.library.read()["projects"].items()]

    def get(self, ident: str) -> dict[str, Any] | None:
        entry = self.library.read()["projects"].get(ident)
        return {"id": ident, **entry} if entry is not None else None

    def add(self, path: object) -> tuple[dict[str, Any], bool]:
        """Open the folder ``path`` as a project: it, and whether it was made now. A folder in a
        project is that project, opened again; a folder that is one already is too. It raises as
        ``project_root`` does for a folder that is no project."""
        root = project_root(path)
        now = self.library.clock()
        found: list[Any] = []

        def change(data: dict[str, Any]) -> None:
            around = self.of(root, [{"id": ident, **entry} for ident, entry in data["projects"].items()])
            ident = around["id"] if around is not None else derived_id(root)
            entry = data["projects"].setdefault(ident, {"root": root, "created": now})
            entry["opened"] = now
            found[:] = [{"id": ident, **entry}, around is None]

        self.library.change(change)
        return found[0], found[1]

    def remove(self, ident: str) -> bool:
        """Forget project ``ident``: its entry alone. Nothing in its folder changes."""
        if self.get(ident) is None:
            return False
        self.library.change(lambda data: data["projects"].pop(ident, None))
        return True

    # -- membership --------------------------------------------------------------

    def of(self, path: str | None, records: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
        """The project ``path`` (a file, a folder) is in: the nearest above it, or None. ``path`` is
        compared as it is spelled, against each project's canonical folder: a caller holding a path a person
        typed makes it canonical first (``ids.canonical``)."""
        if not path:
            return None
        found = None
        for record in self.list() if records is None else records:
            if inside(path, record["root"]) and (found is None or len(_key(record["root"])) > len(_key(found["root"]))):
                found = record
        return found

    def holding(self, reached: str | None, path: str | None, records: list[dict[str, Any]] | None = None
                ) -> dict[str, Any] | None:
        """The project a file is in: the one the path it was reached by is in (``reached``, as spelled: a file in a
        linked folder inside a project's folder is that project's), else the one its canonical ``path`` is in."""
        return (self.of(reached, records) if reached else None) or self.of(path, records)

    # -- a project's page ----------------------------------------------------------

    def folder(self, record: dict[str, Any], path: object, notes) -> dict[str, Any]:
        """One folder of the project ``record`` as its page shows it (the module): ``{project, path, folders,
        documents, truncated}``, the folder ``path`` names below its root (``below``). ``NoFolder`` where its
        root is there and that is no folder in it."""
        answer, folder = self._place(record, path)
        if folder is not None:
            folders, files, answer["truncated"] = self._read("scan", folder, lambda: scan(folder))
            answer["folders"] = [{"name": name, "path": f"{answer['path']}/{name}".lstrip("/")} for name in folders]
            answer["documents"] = self._rows(record["id"], ((os.path.join(folder, name), ident) for name, ident in files),
                                             notes)
        return answer

    def search(self, record: dict[str, Any], path: object, words: str, notes) -> dict[str, Any]:
        """``folder``'s answer for a search: the files anywhere below that folder whose path below it holds
        every word of ``words``, whatever its case, in the walk's order; no folders."""
        answer, folder = self._place(record, path)
        if folder is not None:
            paths, answer["truncated"] = self._read("search", folder, lambda: walk(folder, every=True))
            matched = matching(paths, folder, words)
            answer["documents"] = self._rows(record["id"], ((found, file_id(found)) for found in matched), notes)
        return answer

    @staticmethod
    def _place(record: dict[str, Any], path: object) -> tuple[dict[str, Any], str | None]:
        """An answer of the project ``record`` with nothing listed yet, and the folder ``path`` names in it:
        None where the project's root is gone."""
        parts, found = below(path), public(record)
        answer = {"project": found, "path": "/".join(parts), "folders": [], "documents": [], "truncated": False}
        if found["missing"]:
            return answer, None
        folder = os.path.join(record["root"], *parts)
        if not os.path.isdir(folder):
            raise NoFolder(f"no folder {answer['path']} in {found['name']}")
        return answer, folder

    def _rows(self, project: str, files, notes) -> list[dict[str, Any]]:
        """The row of each of ``files`` (its path as reached, its id) that is there now, this project's: a CAD
        file's with its library entry and its note; any other file's with neither."""
        entries = self.library.read()["files"]
        rows = []
        for path, ident in files:
            try:
                found = os.stat(path)
            except OSError:
                continue
            document = extension_of(path) in VIEWER_EXTENSIONS
            rows.append(row(ident, to_posix_path(path), entries.get(ident) or {} if document else {},
                            notes.read(ident, stamp(found)) if document else {}, found, project))
        return rows

    def seek(self, ident: str) -> str | None:
        """The CAD file of id ``ident`` in a project's folder, the project opened last looked in first: its path
        as the walk reached it, or None for none a walk lists."""
        for record in sorted(self.list(), key=lambda record: record.get("opened") or 0, reverse=True):
            ids = self._read("ids", record["root"], lambda root=record["root"]: {
                file_id(path): path for path in self._walk(root)[0]})
            if ident in ids:
                return ids[ident]
        return None

    def _walk(self, folder: str) -> tuple[list[str], bool]:
        """``walk`` of ``folder``, kept and shared (``_read``)."""
        return self._read("walk", folder, lambda: walk(folder))

    def _read(self, what: str, folder: str, read: Callable[[], Any]) -> Any:
        """``read()``'s answer for ``folder``: kept ``WALK_KEPT_SECONDS`` from when it ended, and read by one
        reader at a time."""
        key = (what, _key(folder))
        with self._lock:
            reading = self._reading.setdefault(key, threading.Lock())
        with reading:
            with self._lock:
                kept = self._kept.get(key)
            if kept is not None and time.monotonic() - kept[0] < WALK_KEPT_SECONDS:
                return kept[1]
            found = read()
            now = time.monotonic()
            with self._lock:
                # Old reads go: the folders asked for change.
                self._kept = {held: value for held, value in self._kept.items() if now - value[0] < WALK_KEPT_SECONDS}
                self._kept[key] = (now, found)
        return found


def locate(ident: str, server, library, projects: Projects) -> str | None:
    """The path of the file of id ``ident``, with no record of it: the one ``server`` knows it by (every file
    it was named since it started: ``file_of``), else the library's, else the one a project's folder holds
    (``Projects.seek``) -- the first that is a file now, which ``server`` knows from then on (``remember``).
    None: the id names nothing."""
    for look in (lambda: server.file_of(ident), lambda: library.path_of(ident), lambda: projects.seek(ident)):
        path = look()
        if path is not None and os.path.isfile(path):
            return server.file_of(server.remember(path))
    return None
