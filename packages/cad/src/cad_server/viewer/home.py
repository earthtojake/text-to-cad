"""The home: one read for each place, one row for every list in it, and each place's revision.

A page's home shows one place at a time beside the projects (``GET /api/home?place=<place>[&q=<words>]``,
``http_app``), and its event stream names the place it shows (``home=<place>``, ``watcher.py``). The places:

* ``recents``: the library's files (``cad_server.engine.library``: a CAD file a page opened or a person starred, a
  model's ``.xbf`` a run wrote), starred first, then by their last activity, at most ``LIMIT``;
* ``starred``: those of them a person starred, by their last activity;
* ``projects``: no rows, the projects alone;
* ``project/<id>`` and ``project/<id>/<path below its root>``: one folder of a project, by the one folder walker
  (``walker.scan``): its subfolders, then its files, each in natural order.

Every read answers the place's ``rows``, the ``projects`` (each project as ``projects.public`` says it, the latest
activity first: when it was last opened as one, or a file in it was opened), whether that is not all (``truncated``)
and the place's ``revision``: a digest of what it answers, which the place's ``home`` event carries too (``read`` is
the one function both use), so a page reads a place again only when its event says another revision. A search (``q``)
is of a place's documents: Recents' and Starred's rows whose name or path holds every word, a project folder's files
anywhere below it whose path below it holds every word (``walker.search``, flat); it answers no revision, since nothing
watches a search: a page asks it again as the person types, or when its place's revision moves.

A row is one file's or one folder's (``row``), the same in every list: where it is, what kind of document it is (none
for a file no page reads, or a folder), its state (``version``, the one token of a file's state, ``ids.stamp``, with
its ``size`` and when it changed, ``updated``), what the library keeps of it (``opened``, ``starred``) and what the
cache's note says of it as it is now (``picture``, ``parts``). A library's file that is not there now is listed as
``gone``, and as it is again once it is back. Nothing is read of a file to list it: one ``stat`` each.

What a place's answer depends on (``Read``): records stated on every look (``fixed``: the library's file, each
project's folder, a project folder's own folder, whose entries changing moves it), and each row's file with its
state as the read found it (``rows``), which the watcher states a bounded number at a time (``watcher.HOME_LOOKS``).
The cache's notes are this process's alone to write, so the watcher counts their writes rather than stating them
(``library.notes_written``).

Paths go out with ``/`` separators on every platform.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from typing import Any, NamedTuple

from cad.engine.ids import file_id, is_id, stamp
from cad_server.engine.library import LIBRARY, reaching

from . import walker
from .document_files import state
from .kinds import file_kind
from .projects import below, public

__all__ = ["LIMIT", "PLACES", "Read", "listed_projects", "parse_place", "picture_png", "present", "read", "row", "row_of"]

# The most rows Recents and Starred list.
LIMIT = 200
# The largest picture a page keeps of a file.
MAX_PICTURE_BYTES = 512 * 1024
# The places that are no project's folder.
PLACES = ("recents", "starred", "projects")


class Read(NamedTuple):
    """A place's read: its ``answer`` (None where the place names nothing now: a project forgotten, a folder gone, said
    in ``nowhere``), the paths stated on every look of it (``fixed``), and each row's file with its state as the read
    found it (``rows``: ``(path, state)``)."""

    answer: dict[str, Any] | None
    nowhere: str
    fixed: tuple[str, ...]
    rows: tuple[tuple[str, str | None], ...]


def parse_place(place: object) -> tuple[str, str | None, list[str]]:
    """A place of the home: ``recents``, ``starred``, ``projects``, or ``project/<id>`` and ``project/<id>/<path below
    its root>`` (``projects.below``), as ``(what, project, the folder's names below its root)``; ``ValueError`` for
    anything else."""
    if place in PLACES:
        return str(place), None, []
    what, _, rest = str(place or "").partition("/")
    project, _, path = rest.partition("/")
    if what != "project" or not is_id(project):
        raise ValueError(f"{place!r} is no place of the home: name recents, starred, projects or "
                         "project/<id>[/<path below its root>]")
    return what, project, below(path or None)


def row(path: str, ident: str, found: os.stat_result | None, *, entry: dict[str, Any] | None = None,
        note: dict[str, Any] | None = None, project: dict[str, Any] | None = None, at: str | None = None,
        folder: bool = False, paths=os.path) -> dict[str, Any]:
    """The row of the file -- or, with ``folder``, the folder -- at ``path`` (as it was reached) of id ``ident``: its
    ``stat`` (None: not there now), its library ``entry``, the cache's ``note`` of it as it is now, and the ``project``
    it is in (``projects.public``'s record), at ``at`` below its root where it was reached by another path (a linked
    folder's). ``paths`` is the platform's path module (``os.path``)."""
    entry, note = entry or {}, note or {}
    there = found is not None and not folder
    pictured = note.get("pictured")
    return {"id": ident, "kind": None if folder else file_kind(path), "name": paths.basename(path),
            "path": path.replace(paths.sep, "/"),
            "project": None if project is None else {"id": project["id"],
                                                     "path": _within(at or path, project["root"], paths)},
            "folder": folder, "gone": not folder and found is None,
            "version": stamp(found) if there else None, "size": found.st_size if there else None,
            "updated": found.st_mtime if there else None,
            "opened": entry.get("opened"), "starred": bool(entry.get("pinned")),
            # A token that changes with the picture: what a page's picture address carries.
            "picture": str(round(pictured * 1000)) if pictured else None, "parts": note.get("parts")}


def present(path: str) -> os.stat_result | None:
    """The ``stat`` of the CAD file at ``path``, of a type every view opens; None for none there."""
    if file_kind(path) is None:
        return None
    return _stat(path)[0]


def picture_png(encoded: object) -> bytes:
    """A picture as a page sends it, base64; ``ValueError`` for anything but a small PNG."""
    import base64
    import binascii

    try:
        png = base64.b64decode(encoded if isinstance(encoded, str) else "", validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError("the picture is not base64") from error
    if not png.startswith(b"\x89PNG") or len(png) > MAX_PICTURE_BYTES:
        raise ValueError("a picture is a PNG of at most 512 KiB")
    return png


def _within(path: str, root: str, paths) -> str:
    """``path``'s path below ``root``, ``/``-separated (``""``: the root itself)."""
    found = paths.relpath(path, root)
    return "" if found == paths.curdir else found.replace(paths.sep, "/")


def _stat(path: str) -> tuple[os.stat_result | None, str | None]:
    """The ``stat`` of the regular file at ``path`` (None for none there) and what the watcher compares of the path
    (``document_files.state``), from one ``stat``."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None, None
    return (found if stat.S_ISREG(found.st_mode) else None), state(found)


def row_of(app, ident: str, path: str, *, entry: dict[str, Any] | None = None, reached: str | None = None,
           records: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], str | None]:
    """The row of the file of id ``ident`` at ``path`` as the library knows it (``app``'s library, notes and projects):
    with its library entry (``entry``, else the library's), the project it is in by the path it was ``reached`` by,
    else by where it is (``projects.Projects.holding``), and what the watcher compares of its path."""
    if entry is None:
        entry = app.library.read()["files"].get(ident) or {}
    found, said = _stat(path)
    project = app.projects.holding(reached, path, records)
    at = reached if reached and project is not None and app.projects.of(reached, [project]) else None
    note = app.notes.read(ident, stamp(found)) if found is not None and file_kind(path) else {}
    return row(path, ident, found, entry=entry, note=note, project=project, at=at), said


def listed_projects(library, projects) -> list[dict[str, Any]]:
    """Every project (``projects.public``), the one with the latest activity first: when it was last opened as one, or a
    file in it was opened. No folder is read."""
    records = projects.list()
    activity = {record["id"]: record.get("opened") or 0 for record in records}
    for entry in library.read()["files"].values():
        found = projects.holding(reaching(entry.get("reached"), entry["path"]), entry["path"], records) \
            if entry.get("opened") else None
        if found is not None:
            activity[found["id"]] = max(activity[found["id"]], entry["opened"])
    return [public(record) for record in sorted(records, key=lambda record: activity[record["id"]], reverse=True)]


def _revision(answer: dict[str, Any]) -> str:
    """A place's revision: a digest of what its read answers."""
    said = {key: answer[key] for key in ("place", "rows", "projects", "truncated")}
    return hashlib.sha256(json.dumps(said, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _holds(words: list[str], *texts: str) -> bool:
    """Whether every one of ``words`` (folded) is in one of ``texts``, whatever its case."""
    text = "\n".join(texts).casefold()
    return all(word in text for word in words)


def read(app, place: str, words: str = "") -> Read:
    """What the home's read of ``place`` answers now (the module), from ``app``'s library, notes and projects; with
    ``words``, a search of its documents. ``ValueError`` for a place that is none, or a search of the projects."""
    what, project, parts = parse_place(place)
    words = " ".join(str(words or "").split())
    if words and what == "projects":
        raise ValueError("a search is of a place's documents: recents, starred or a project's folder")
    records = app.projects.list()
    fixed = [str(app.library.state.path(LIBRARY)), *(os.path.normpath(record["root"]) for record in records)]
    looked: list[tuple[str, str | None]] = []
    rows: list[dict[str, Any]] = []
    truncated = False
    if what in ("recents", "starred"):
        needles = words.casefold().split()
        found = []
        for ident, entry in app.library.read()["files"].items():
            path = entry["path"]
            if file_kind(path) is None or (what == "starred" and not entry.get("pinned")):
                continue
            listed, said = row_of(app, ident, path, entry=entry, reached=reaching(entry.get("reached"), path),
                                  records=records)
            if _holds(needles, listed["name"], listed["path"]):
                found.append((listed, (path, said)))
        found.sort(key=lambda each: (what == "recents" and not each[0]["starred"],
                                     -max(each[0]["opened"] or 0, each[0]["updated"] or 0)))
        truncated = len(found) > LIMIT
        rows, looked = [listed for listed, _ in found[:LIMIT]], [said for _, said in found[:LIMIT]]
    elif what == "project":
        record = app.projects.get(project)
        if record is None:
            return Read(None, f"no project {project}", tuple(fixed), ())
        folder = os.path.join(record["root"], *parts)
        fixed.append(os.path.normpath(folder))
        if os.path.isdir(record["root"]):
            if not os.path.isdir(folder):
                return Read(None, f"no folder {'/'.join(parts)} in {public(record)['name']}", tuple(fixed), ())
            rows, looked, truncated = _folder(app, record, folder, words)
    answer = {"place": place, **({"q": words} if words else {}), "rows": rows,
              "projects": listed_projects(app.library, app.projects), "truncated": truncated}
    answer["revision"] = None if words else _revision(answer)
    return Read(answer, "", tuple(fixed), tuple(looked))


def _folder(app, record: dict[str, Any], folder: str, words: str):
    """The rows of the folder ``folder`` of the project ``record`` (``walker.scan``: its subfolders, then its files),
    or with ``words`` the files below it whose path holds every word (``walker.search``); each file's path with what
    the watcher compares of it; and whether that is not all."""
    entries = app.library.read()["files"]
    rows, looked = [], []
    if words:
        names, truncated = walker.search(folder, words)
        files = [(found, file_id(found)) for found in names]
    else:
        folders, listed, truncated = walker.scan(folder)
        for name in folders:
            path = os.path.join(folder, name)
            rows.append(row(path, file_id(path), None, project=record, folder=True))
        files = [(os.path.join(folder, name), ident) for name, ident in listed]
    for path, ident in files:
        found, said = _stat(path)
        if found is None:  # gone, or no regular file, since the folder was read
            continue
        document = file_kind(path) is not None
        rows.append(row(path, ident, found, entry=entries.get(ident) if document else None,
                        note=app.notes.read(ident, said) if document else None, project=record))
        looked.append((path, said))
    return rows, looked, truncated
