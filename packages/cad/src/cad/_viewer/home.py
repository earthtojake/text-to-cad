"""The home: one read for each place, one row for every list in it, and each place's revision.

A page's home shows one place at a time beside the projects (``GET /api/home?place=<place>[&q=<words>]``,
``http_app``), and its event socket names the place it shows (its watch's ``places``, ``watcher.py``). The places, each
with one name:

* ``recents``: the library's files (``cad._state.library``: a CAD file a page opened or a person starred, a
  model's ``.xbf`` a run wrote), starred first, then by their last activity, at most ``LIMIT``;
* ``starred``: those of them a person starred, by their last activity;
* ``projects``: no rows, the projects alone;
* ``project/<id>`` and ``project/<id>/<path below its root>``: one folder of a project, by the one folder walker
  (``walker.scan``): its subfolders, then its files, each in natural order.

Every read answers one shape: the place's ``rows``; ``recent``, which a project's top folder leads with -- the
library's files of that project below its top folder, by their last activity, at most ``LIMIT`` of them -- and which
is empty for every other place; the ``projects`` (each project as ``projects.public`` says it, the latest activity
first: when it was last opened as one, or a file in it was opened); whether that is not all (``truncated``); and the
place's ``revision``: a digest of what it answers, which the place's ``home`` event carries too (``read`` is the one
function both use), so a page reads a place again only when its event says another revision. A search (``q``, null
with none) is of a place's documents: Recents' and Starred's rows whose name or path holds every word, a project
folder's files anywhere below it whose path below it holds every word (``walker.search``, flat); it answers no
revision, since nothing watches a search: a page asks it again as the person types, or when its place's revision
moves.

A row is one file's or one folder's (``row``), the same in every list: where it is, what kind of document it is (none
for a file no page reads, or a folder), its state (``version``, the one token of a file's state, ``ids.stamp``, with
its ``size`` and when it changed, ``updated``), what the library keeps of it (``opened``, ``starred``) and what the
cache's note says of it as it is now (``picture``, ``parts``). A library's file that is not there now is listed as
``gone``, and as it is again once it is back. Nothing is read of a file to list it: one ``stat`` each.

What a place's answer depends on (``Read``), which the watcher looks at to know when to read it again: the records
stated on every look (``fixed``: the library's file, and a project folder's own folder, whose entries changing moves
it); each project's folder, of which the answer says only whether it is there (``roots``: an entry added to a
project's top folder is no news to any other place); and each file the answer could list, with its state as the read
found it (``rows``: every candidate of Recents, of Starred and of ``recent``, those past the cut too, since one that
changes rises into the list; each file a folder lists), which the watcher states a bounded number at a time
(``watcher.HOME_LOOKS``). The cache's notes are this process's alone to write, so the watcher counts their writes
rather than stating them (``library.notes_written``).

A folder's read is bounded as its listing is (``walker.SCAN_SECONDS`` to list it, and as long again to state its
files): what it had by then is listed, and ``truncated`` says so.

**With no application.** Everything a read answers is in files -- the library's (the state folder), the cache's notes
and the record's ids (``live.know_built``) -- so a process that serves no page reads a place by the same function,
over the same three (``State``): ``cad list`` (``cad._cli.list_``), which starts nothing and answers what a running
viewer's ``GET /api/home`` does. A folder's path names its place (``place_of``).

**Forgetting** (``forget``). A file the library knows is forgotten whole: the
ids a build said of it (``record.ids_forget``, so no read lists it again until a run writes it again), its entry
(``Library.forget``: off Recents, Starred and its project's ``recent``, with its star and what it is on a remote) and
the cache's folder of it (``Notes.forget``). A project is forgotten as the home's Remove from CAD forgets it
(``projects.Projects.remove``, ``DELETE /api/projects/<id>``): its entry alone, its documents standalone again. No
file and no folder of the person's is touched, and a file a project's folder holds is listed there still, as the disk
is. It is what is left to do of a file that is gone, and all that is ever done of a project.

**Deleting** (``delete``, ``DELETE /api/documents/<id>``; ``remove``, ``cad delete PATH``: ``cad._cli.delete``). A
document deleted on a computer is its file deleted: the file removed from the disk, and what cad keeps of it
forgotten with it, as above (its entry, the ids its builds said, the cache's folder of it: its count and picture,
its kept exports). Only a file the home lists is deleted so -- one the library knows, or one a project's folder
holds -- and only the document's own file, where it really is (a file reached through a linked folder is the file
that folder holds): no other file its read lists, and never a folder. A model built from code is its ``.xbf``
alone: its script stays, and running it writes the model again. A project is never deleted: removing one un-lists
it, and nothing in its folder changes. A command names what it deletes by a path (``named`` says what that is, and
changes nothing, so the command can ask first; ``remove`` does it): a project's own folder is the project
un-listed, a file the home lists is deleted, and one that is gone already is forgotten. The viewer that runs does
both for the command (``answer``: ``{"op": "delete"}``, and ``{"op": "forget"}`` for a release before it), as it
does every write a command asks of the library, and says every place again at once; with none, the command does
it, and a viewer started later reads the library as it then is.

Paths go out with ``/`` separators on every platform.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import time
from typing import Any, NamedTuple

from cad._engine.ids import canonical, file_id, is_id, stamp
from cad._state.library import LIBRARY, reaching

from . import walker
from .document_files import state
from .kinds import file_kind
from .projects import below, public

__all__ = ["LIMIT", "PLACES", "NotListed", "Read", "State", "answer", "answered", "asked", "delete", "forget", "named",
           "remove",
           "holds_words", "listed_projects", "parse_place", "picture_png", "place_of", "place_revision", "present",
           "read", "row", "row_of"]

# The most rows Recents and Starred list.
LIMIT = 200
# The largest picture a page keeps of a file (a board's or a schematic's, which its page draws).
MAX_PICTURE_BYTES = 512 * 1024
# The places that are no project's folder.
PLACES = ("recents", "starred", "projects")


class Read(NamedTuple):
    """A place's read: its ``answer`` (None where the place names nothing now: a project forgotten, a folder gone, said
    in ``nowhere``); the paths stated on every look of it (``fixed``); each project's folder with whether it is there
    (``roots``); and each file the answer could list with its state as the read found it (``rows``: ``(path,
    state)``)."""

    answer: dict[str, Any] | None
    nowhere: str
    fixed: tuple[str, ...]
    roots: tuple[tuple[str, bool], ...]
    rows: tuple[tuple[str, str | None], ...]


class State:
    """What the home is read from and changed in, held by a process that serves no page (the module's **With no
    application**): the library, the cache's notes and the projects, as an application holds them (``http_app.CadApp``).
    They are this computer's (``places.state_dir``, ``places.cache_dir``) unless given."""

    def __init__(self, library: Any = None, notes: Any = None) -> None:
        from cad._state.library import Library, Notes

        from .projects import Projects

        self.library = library if library is not None else Library()
        self.notes = notes if notes is not None else Notes()
        self.projects = Projects(self.library)


def parse_place(place: object) -> tuple[str, str | None, list[str]]:
    """A place of the home: ``recents``, ``starred``, ``projects``, or ``project/<id>`` and ``project/<id>/<path below
    its root>`` (``projects.below``), as ``(what, project, the folder's names below its root)``; ``ValueError`` for
    anything else. A place has one name: a project's top folder is ``project/<id>``, never ``project/<id>/``."""
    if place in PLACES:
        return str(place), None, []
    what, _, rest = str(place or "").partition("/")
    project, slash, path = rest.partition("/")
    if what != "project" or not is_id(project) or (slash and not path):
        raise ValueError(f"{place!r} is no place of the home: name recents, starred, projects or "
                         "project/<id>[/<path below its root>]")
    return what, project, below(path or None)


def place_of(app, folder: str | os.PathLike) -> str | None:
    """The place the folder ``folder`` is: ``project/<id>`` for a project's own, ``project/<id>/<path below its
    root>`` for one below it, by the path it is named by where that is in a project (a linked folder inside one) and
    else by where it is (``projects.Projects.holding``); None for a folder in no project. Nothing is read of the
    folder: one that is gone names its place all the same, which a read then says of."""
    named = os.path.normpath(os.path.abspath(os.fspath(folder)))
    found = canonical(named)
    record = app.projects.holding(named, found)
    if record is None:
        return None
    at = named if app.projects.of(named, [record]) else found
    inside = _within(at, record["root"], os.path)
    return f"project/{record['id']}" + (f"/{inside}" if inside else "")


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


def place_revision(answer: dict[str, Any]) -> str:
    """A place's revision: a digest of what its read answers."""
    said = {key: answer[key] for key in ("place", "rows", "recent", "projects", "truncated")}
    return hashlib.sha256(json.dumps(said, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def holds_words(words: list[str], *texts: str) -> bool:
    """Whether every one of ``words`` (folded) is in one of ``texts``, whatever its case."""
    text = "\n".join(texts).casefold()
    return all(word in text for word in words)


def _activity(listed: dict[str, Any]) -> float:
    """A row's last activity: the later of when a page opened it and when it changed."""
    return max(listed["opened"] or 0, listed["updated"] or 0)


def asked(place: str, words: str = "") -> tuple[str, str | None, list[str], str]:
    """What a read of the home asks (``GET /api/home?place=&q=``), checked, on whatever service: the place's kind,
    its project and the folder below its root (``parse_place``), and the search's words as one line. ``ValueError``
    for a place that is none, or a search of the projects."""
    what, project, parts = parse_place(place)
    words = " ".join(str(words or "").split())
    if words and what == "projects":
        raise ValueError("a search is of a place's documents: recents, starred or a project's folder")
    return what, project, parts, words


def answered(place: str, words: str, rows: list, recent: list, projects: list, truncated: bool) -> dict[str, Any]:
    """A place's read as ``GET /api/home`` answers it, on whatever service: what it lists, the search it was
    (``q``, null for none) and its ``revision`` (null for a search's)."""
    answer = {"place": place, "q": words or None, "rows": rows, "recent": recent, "projects": projects,
              "truncated": truncated}
    answer["revision"] = None if words else place_revision(answer)
    return answer


def read(app, place: str, words: str = "") -> Read:
    """What the home's read of ``place`` answers now (the module), from ``app``'s library, notes and projects; with
    ``words``, a search of its documents. ``ValueError`` for a place that is none, or a search of the projects."""
    from cad._viewer.live import know_built

    what, project, parts, words = asked(place, words)
    know_built(app.library, app.notes)  # what the runs since built, listed as any file the library knows
    records = app.projects.list()
    projects = listed_projects(app.library, app.projects)
    missing = {listed["id"]: listed["missing"] for listed in projects}
    roots = tuple((os.path.normpath(record["root"]), not missing[record["id"]]) for record in records)
    fixed = [str(app.library.state.path(LIBRARY))]
    looked: list[tuple[str, str | None]] = []
    rows: list[dict[str, Any]] = []
    recent: list[dict[str, Any]] = []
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
            if holds_words(needles, listed["name"], listed["path"]):
                found.append((listed, (path, said)))
        found.sort(key=lambda each: (what == "recents" and not each[0]["starred"], -_activity(each[0])))
        truncated = len(found) > LIMIT
        # Every candidate is watched, the ones past the cut too: one that changes rises into the list.
        rows, looked = [listed for listed, _ in found[:LIMIT]], [said for _, said in found]
    elif what == "project":
        record = app.projects.get(project)
        if record is None:
            return Read(None, f"no project {project}", tuple(fixed), roots, ())
        folder = os.path.join(record["root"], *parts)
        fixed.append(os.path.normpath(folder))
        if not missing[project]:
            if not os.path.isdir(folder):
                return Read(None, f"no folder {'/'.join(parts)} in {public(record)['name']}", tuple(fixed), roots, ())
            rows, looked, truncated = _folder(app, record, folder, words)
            if not parts and not words:
                recent, below_top, more = _recent(app, record, records)
                looked, truncated = looked + below_top, truncated or more
    return Read(answered(place, words, rows, recent, projects, truncated), "", tuple(fixed), roots, tuple(looked))


def _recent(app, record: dict[str, Any], records: list[dict[str, Any]]):
    """What the top folder of the project ``record`` leads with: the library's files of that project that are below
    its top folder, not in it (the folder lists those), by their last activity, at most ``LIMIT``; every such file's
    path with what the watcher compares of it; and whether there were more."""
    found = []
    for ident, entry in app.library.read()["files"].items():
        path = entry["path"]
        reached = reaching(entry.get("reached"), path)
        held = app.projects.holding(reached, path, records)
        if file_kind(path) is None or held is None or held["id"] != record["id"]:
            continue
        listed, said = row_of(app, ident, path, entry=entry, reached=reached, records=records)
        if "/" in listed["project"]["path"]:
            found.append((listed, (path, said)))
    found.sort(key=lambda each: -_activity(each[0]))
    return [listed for listed, _ in found[:LIMIT]], [said for _, said in found], len(found) > LIMIT


def _folder(app, record: dict[str, Any], folder: str, words: str):
    """The rows of the folder ``folder`` of the project ``record`` (``walker.scan``: its subfolders, then its files),
    or with ``words`` the files below it whose path holds every word (``walker.search``); each file's path with what
    the watcher compares of it; and whether that is not all: the folder holds more, or stating its files took longer
    than its listing may (``walker.SCAN_SECONDS``), and those stated by then are listed."""
    entries = app.library.read()["files"]
    rows, looked = [], []
    if words:
        names, truncated = walker.search(folder, words)
        listed = [(found, None) for found in names]
    else:
        folders, files, truncated = walker.scan(folder)
        listed = [(os.path.join(folder, name), False) for name in folders]
        listed += [(os.path.join(folder, name), ident) for name, ident in files]
    deadline = time.monotonic() + walker.SCAN_SECONDS
    for at, (path, ident) in enumerate(listed):
        if at % walker.SCAN_CLOCK_FILES == 0 and time.monotonic() > deadline:
            truncated = True
            break
        if ident is False:  # a subfolder
            rows.append(row(path, file_id(path), None, project=record, folder=True))
            continue
        found, said = _stat(path)
        if found is None:  # gone, or no regular file, since the folder was read
            continue
        ident = ident or file_id(path)
        document = file_kind(path) is not None
        rows.append(row(path, ident, found, entry=entries.get(ident) if document else None,
                        note=app.notes.read(ident, said) if document else None, project=record))
        looked.append((path, said))
    return rows, looked, truncated


def forget(app, path: str | os.PathLike) -> dict[str, Any] | None:
    """What this computer keeps of ``path``, forgotten (the module's **Forgetting**), from ``app``'s library, notes and
    projects; None where ``path`` names nothing it knows. Of a project's own folder, the project: ``{"forgot":
    "project", "project": <projects.public's record of it>}``. Of a file the library knows, there or gone:
    ``{"forgot": "file", "row": <its row as the home listed it>, "cache": <whether the cache kept a folder of it>}``,
    with the entry's ``remote`` and ``origin`` as the library kept them where it had them, which went with it. No file
    or folder is touched. ``OSError`` where the state folder or the record cannot be written, nothing forgotten."""
    from cad._engine import record
    from cad._viewer.live import know_built

    from .projects import _key

    know_built(app.library, app.notes)  # what a read would list of the runs since, known first
    found = canonical(os.path.normpath(os.path.abspath(os.fspath(path))))
    project = next((each for each in app.projects.list() if _key(each["root"]) == _key(found)), None)
    if project is not None:
        said = public(project)
        app.projects.remove(project["id"])
        return {"forgot": "project", "project": said}
    ident = file_id(found)
    entry = app.library.read()["files"].get(ident)
    if entry is None:
        return None
    listed = row_of(app, ident, entry["path"], entry=entry, reached=reaching(entry.get("reached"), entry["path"]))[0]
    record.ids_forget(ident)  # first: a read between the two would know it again from what its build said
    app.library.forget(entry["path"])
    cached = app.notes.forget(ident)
    return {"forgot": "file", "row": listed, "cache": cached,
            **{key: entry[key] for key in ("remote", "origin") if isinstance(entry.get(key), dict)}}


class NotListed(Exception):
    """A file the home lists nowhere (``delete``): none of its to delete."""


def delete(app, ident: str, path: str, reached: str | None = None) -> bool:
    """The file of id ``ident`` at ``path`` deleted (the module's **Deleting**), for the page and for the command
    alike: removed from the disk, then forgotten as ``forget`` forgets one; whether the cache kept a folder of it.
    Only a file the home lists: one the library has an entry of, or one a project's folder holds (by the path it
    was ``reached`` by, else by where it is); ``NotListed`` for any other, and for a folder. ``OSError`` where the
    file cannot be removed, nothing forgotten; one gone already is forgotten all the same."""
    from cad._engine import record

    entry = app.library.read()["files"].get(ident)
    if os.path.isdir(path) or (entry is None and app.projects.holding(reached, path) is None):
        raise NotListed(path)
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    record.ids_forget(ident)
    app.library.forget(entry["path"] if entry is not None else path)
    return app.notes.forget(ident)


def _listed(app, path: str | os.PathLike) -> tuple[str, str, dict[str, Any] | None, dict[str, Any] | None]:
    """What ``path`` is to the home: ``(the path as it was named, where it really is, the project whose own folder
    it is, the library's entry of the file it is)``, each of the last two None where it is not that."""
    from .projects import _key

    asked = os.path.normpath(os.path.abspath(os.fspath(path)))
    found = canonical(asked)
    project = next((each for each in app.projects.list() if _key(each["root"]) == _key(found)), None)
    entry = None if project is not None else app.library.read()["files"].get(file_id(found))
    return asked, found, project, entry


def named(app, path: str | os.PathLike) -> dict[str, Any] | None:
    """What ``path`` names of the home, as the command that deletes it says it before it asks (the module's
    **Deleting**), and nothing changed: ``{"what": "project", "project": <projects.public's record>}`` for a
    project's own folder; ``{"what": "file", "path": <where the file really is, the one path that would be removed>,
    "there": <whether a file is there>, "row": <its row as the home lists it>}`` for a file the home lists (one the
    library knows, there or gone, or one a project's folder holds), with ``"remote"`` where the library keeps a
    push of it; None for anything else: a folder that is no project's own, a file the home lists nowhere."""
    from cad._viewer.live import know_built

    know_built(app.library, app.notes)  # what a read would list of the runs since, known first
    asked, found, project, entry = _listed(app, path)
    if project is not None:
        return {"what": "project", "project": public(project)}
    reached = (reaching(entry.get("reached"), entry["path"]) if entry is not None else None) or reaching(asked, found)
    if os.path.isdir(found) or (entry is None and (not os.path.isfile(found)
                                                    or app.projects.holding(reached, found) is None)):
        return None
    listed = row_of(app, file_id(found), found, entry=entry, reached=reached)[0]
    return {"what": "file", "path": found.replace(os.sep, "/"), "there": os.path.isfile(found), "row": listed,
            **({"remote": entry["remote"]} if entry is not None and isinstance(entry.get("remote"), dict) else {})}


def remove(app, path: str | os.PathLike) -> dict[str, Any] | None:
    """``path`` deleted as a command deletes one (the module's **Deleting**), by what ``named`` says it is. A
    project's own folder: the project un-listed and nothing in its folder changed, ``forget``'s ``{"forgot":
    "project", "project"}``. A file the home lists that is there: removed from the disk where it really is, and what
    cad keeps of it forgotten, ``{"deleted": "file", "path": <the path removed>, "row": <its row as the home listed
    it>, "cache": <whether the cache kept a folder of it>}``, with the entry's ``remote`` and ``origin`` where the
    library had them, which went with it. One that is gone already: forgotten, ``forget``'s ``{"forgot": "file",
    ...}``. None for anything else, nothing changed. ``OSError`` where the file cannot be removed, or the state
    folder written: nothing forgotten."""
    said = named(app, path)
    if said is None:
        return None
    if said["what"] == "project" or not said["there"]:
        return forget(app, path)
    asked, found, _project, entry = _listed(app, path)
    try:
        cached = delete(app, file_id(found), found, reaching(asked, found))
    except NotListed:  # it left the home since the look
        return None
    return {"deleted": "file", "path": said["path"], "row": said["row"], "cache": cached,
            **{key: entry[key] for key in ("remote", "origin") if entry is not None and isinstance(entry.get(key), dict)}}


def answer(request: dict[str, Any], watcher: Any = None) -> dict[str, Any]:
    """The viewer service's answer to what ``cad delete`` asks of it, so a shell whose sandbox may not write cad's
    folders deletes and forgets with no permission asked, and what this process holds of the file goes with it; then
    every place a socket watches is read again at once (``watcher``).

    ``{"op": "delete", "path": <an absolute path>}``: ``remove`` made for the command, ``{"ok": true, "removed":
    <remove's answer, or null>}``; with ``"look": true``, ``named`` and nothing changed, ``{"ok": true, "named":
    <named's answer, or null>}``. ``{"op": "forget", "path"}``, what a release before this asks: ``forget``,
    ``{"ok": true, "forgotten": <forget's answer, or null>}``. ``{"failed"}`` in one line where it could not."""
    path = request.get("path")
    deleting = request.get("op") == "delete"
    if not isinstance(path, str) or not os.path.isabs(path):
        return {"failed": f"what is {'deleted' if deleting else 'forgotten'} is named by its absolute path"}
    if deleting and request.get("look") is True:
        try:
            return {"ok": True, "named": named(State(), path)}
        except OSError as error:
            return {"failed": f"could not read it: {error.strerror or error}"}
    try:
        done = remove(State(), path) if deleting else forget(State(), path)
    except OSError as error:
        return {"failed": f"could not {'delete' if deleting else 'forget'} it: {error.strerror or error}"}
    if done is not None and watcher is not None:
        watcher.refresh_home()
    return {"ok": True, "removed" if deleting else "forgotten": done}
