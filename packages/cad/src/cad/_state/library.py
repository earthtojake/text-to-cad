"""The library: the one file of what a person keeps in cad, and the note the cache keeps of each file.

``<state>/library.json`` (``places.state_dir``) is one JSON object, written whole::

    {"schema": 1,
     "projects": {"<project id>": {"root": "/abs/folder", "created": 1764000000.0, "opened": 1764000100.0}},
     "files": {"<file id>": {"path": "/abs/file.xbf", "created": 1764000000.0, "opened": 1764000100.0,
                             "pinned": true, "reached": "/abs/as/a/page/named/it.xbf",
                             "remote": {"https://cad.fun": {"id": "<document id>", "name": "plate.xbf",
                                                            "version": "<the version pushed last>"}},
                             "origin": {"link": "https://cad.fun/p/<document id>", "owned": true,
                                        "id": "<document id>", "name": "plate.xbf"}}}}

A project is a folder a person opened as one, keyed by ``ids.derived_id`` of its canonical ``root``. A file is
a CAD file a page opened, a launch named (``cad viewer FILE``: its link outlives the engine that printed it), a
person pinned, a run wrote as a model's ``.xbf``, ``cad push`` pushed or ``cad clone`` wrote, keyed by
``ids.file_id`` of its canonical ``path``: ``created`` when the library first knew it, ``opened`` once a page opened
it, ``pinned`` only when true, ``reached`` only while a page named it by another path that still
reaches it (a file in a linked folder); ``remote`` only once it is pushed, by each remote's origin: the document
it is there (its id, which its link is made of, its name in the account, which the next push commits to, and the
version this computer pushed last); whether it is shared is the account's to say, never kept;
``origin`` only for a file a clone wrote, the link it came from and whether the account owns it, with, of one it
owns, its document's id and its file's name, which a push of it commits to again. ``cad._share.sharing`` keeps
both. Nothing else is kept of a document: it is its file, and everything said of it is read from the file or worked
out from its path. An entry goes with any write once its file is gone, unless it is pinned: a pinned file comes back
with its file; and it goes, whole, with a file a person deletes through cad, or one gone already that they have it
forget (``Library.forget``, which touches no file: ``cad delete`` and the home's Delete remove the file first). The file is this user's alone to read or write (0600 where the system has modes).

``<cache>/documents/<id>/note.json`` (``places.cache_dir``) is what was last seen of the file of that id, with
``picture.png`` beside it::

    {"schema": 1, "path": "/abs/arm.xbf", "version": "1764000000123456789-20480", "parts": 3, "pictured": 1764000100.5}

``path`` is the file's canonical path, the one its id is of, so that the folder's file is known without the
library: ``cad cache prune`` removes the folder of a file that is gone (a note an earlier build wrote names none).
``version`` is the file's (``state.file_version``) when the note was written, and a note is read only while it
is the file's version now: a file that changed has no count and no picture until one is in hand again (a page
shows it, and the viewer draws and counts it: ``cad._viewer.pictures``; a run builds it), which replaces the note
whole. Nothing is read to fill one. The cache folder
deleted loses nothing that is not made again, and a file forgotten loses its folder there (``Notes.forget``).

Several processes write the library (the viewer, each CAD app's server, a command that pushes or clones a
file, a worker), of this release and of others: a change (``Library.update``) is a read and a write under the state
folder's one lock (``file_lock.state``, which a thread of this process holds once however many changes nest), the
file read again under it, so no process's change undoes another's, and landed whole (``state.Folder.write``), so
no reader meets half a file. What this release does not know is kept as it was read: a field of the file's top
level, a field of an entry (a share's too), and an entry that names no path or whose key is no id, which this
release lists no more than before but writes back. Adding a field is a change a release makes freely; renaming,
removing or retyping one is not (``test_state_formats.py`` holds today's). A library file that does not read is
set aside as ``library.json.unreadable`` and started again.

What an earlier release kept, a record per document (``<state>/documents/<id>/document.json``) and per project
(``<state>/projects/<id>.json``), is carried into the library the first time it is read with them there, and
removed (``Library.migrate``).
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

from cad._engine.ids import canonical, derived_id, file_id, is_id
from cad._state import file_lock
from cad._state.folder import Folder, file_version, lock

__all__ = ["LIBRARY", "Library", "Notes", "notes_written", "reaching"]

LIBRARY = "library.json"
SCHEMA = 1
# The library: this user's alone to read or write.
MODE = 0o600
# Where the cache keeps what it derived of the file of an id: its note and picture here, its kept checks, a
# board's kept exports and a page's downloads (``exports/``) beside them.
DOCUMENTS = "documents"
NOTE = "note.json"
PICTURE = "picture.png"
# What an earlier release kept in the state folder (``Library.migrate``).
_EARLIER = ("documents", "projects", "recents")

# Per state folder: the library as last read, by its file's stamp, with the rows it holds that this release does not
# list (``_parsed``); and whether its earlier records were looked for.
_READ: dict[str, tuple[Any, dict[str, Any], dict[str, dict[str, Any]]]] = {}
_LOOKED: set[str] = set()
# Per cache folder and id: the note as last read or written.
_NOTES: dict[tuple[str, str], dict[str, Any]] = {}
# How many notes this process has written that said something new (``notes_written``).
_WRITTEN = 0


def notes_written() -> int:
    """How many notes this process has written that changed what one says. A note is read from disk once and then as
    this process last wrote it (``Notes``), so this count moves exactly when what this process says of a file's count or
    picture does: what a watcher of the home compares, rather than stating every note (``viewer/watcher.py``)."""
    return _WRITTEN


def reaching(given: Any, path: str) -> str | None:
    """``given`` while it is another spelling of the file at canonical ``path`` that still reaches it (a path
    through a linked folder); else None."""
    if not isinstance(given, str) or not given or os.path.normcase(given) == os.path.normcase(path):
        return None
    try:
        return given if os.path.normcase(canonical(given)) == os.path.normcase(path) else None
    except (OSError, ValueError):
        return None


def _kept(entry: dict[str, Any]) -> bool:
    """Whether a file's ``entry`` stays as the library is written: pinned, or its file there."""
    return bool(entry.get("pinned")) or os.path.isfile(entry["path"])


def _empty() -> dict[str, Any]:
    return {"schema": SCHEMA, "projects": {}, "files": {}}


_SECTIONS = (("projects", "root"), ("files", "path"))


def _parsed(raw: bytes) -> tuple[dict[str, Any], dict[str, dict[str, Any]]] | None:
    """The library ``raw`` holds, and the rows it holds that name no absolute path or are keyed by no id, which the
    library lists no more but keeps (``Library.update`` writes them back), by section. The top level's fields this
    release does not know stay in the library. None for bytes that are no library of this schema."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return None
    found = {**data, **_empty()}
    unlisted: dict[str, dict[str, Any]] = {}
    for section, key in _SECTIONS:
        rows = data.get(section)
        for ident, entry in (rows.items() if isinstance(rows, dict) else ()):
            if is_id(ident) and isinstance(entry, dict) and isinstance(entry.get(key), str) \
                    and os.path.isabs(entry[key]):
                found[section][ident] = entry
            else:
                unlisted.setdefault(section, {})[ident] = entry
    return found, unlisted


class Library:
    """The library file of the state folder ``state`` (``places.state_dir`` by default); ``cache``: the cache
    folder an earlier release's copies are removed from (``migrate``); ``clock`` says when."""

    def __init__(self, state: Folder | Path | str | None = None, cache: Path | str | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        from cad._state.places import state_dir

        self.state = state if isinstance(state, Folder) else Folder(state or state_dir())
        self._cache = cache
        self.clock = clock
        # What ``migrate`` did when this object's read ran it: ``{"files", "projects", "skipped"}``; None: nothing.
        self.carried: dict[str, Any] | None = None

    def _local(self):
        """What threads of this process take turns by."""
        return lock(f"{self.state.root}|library")

    @contextlib.contextmanager
    def _lock(self):
        """A change's hold: this process's turn, then the state folder's one lock, which every process of every
        release that writes the folder's small files takes (``file_lock.state``). Held once by a thread however
        many changes nest in it."""
        with self._local():
            self.state.root.mkdir(parents=True, exist_ok=True)
            with file_lock.state(self.state.root):
                yield

    # --- read and change ---------------------------------------------------------------------

    def read(self) -> dict[str, Any]:
        """The library as its file holds it now, parsed once per state of the file. Not to be changed in place:
        ``update`` changes it. A read takes no lock of the file's: it lands whole."""
        with self._local():
            return self._snapshot()[0]

    def _snapshot(self) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """The library as its file is now, and the rows kept unlisted (``_parsed``)."""
        key = str(self.state.root)
        if key not in _LOOKED:
            _LOOKED.add(key)
            if any(self.state.path(name).is_dir() for name in _EARLIER):
                self.migrate()
        path = self.state.path(LIBRARY)
        try:
            found = os.stat(path)
            stamp = (found.st_ino, found.st_mtime_ns, found.st_size)
        except OSError:
            stamp = None
        kept = _READ.get(key)
        if kept is not None and kept[0] == stamp:
            return kept[1], kept[2]
        data, unlisted = self._load() if stamp is not None else (_empty(), {})
        _READ[key] = (stamp, data, unlisted)
        return data, unlisted

    def _load(self) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """The file, parsed; one that does not read set aside (the module) and read as empty."""
        raw = self.state.read(LIBRARY)
        if raw is None:
            return _empty(), {}
        found = _parsed(raw)
        if found is None:
            found = _empty(), {}
            try:
                self.state.write(f"{LIBRARY}.unreadable", raw, MODE)
            except OSError:
                pass
            print(f"cad: {self.state.path(LIBRARY)} does not read: set aside as {LIBRARY}.unreadable, and started "
                  "again", file=sys.stderr, flush=True)
        return found

    def update(self, fn: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
        """``fn(the library)`` changes it in place, under the state folder's one lock with the file read again
        under it; written when it differs, without the entries that are not pinned and whose file is gone
        (``_kept``), and readable by this user alone (``MODE``). Every field the library holds that
        ``fn`` does not change stays as it is, those of a release that knows more included (the module). ``fn`` may
        run another change of the library: it joins this one. The library as it is then; ``OSError`` where the
        state folder cannot be written."""
        with self._lock():
            before, unlisted = self._snapshot()
            data = copy.deepcopy(before)
            fn(data)
            if data == before:
                return before
            data["files"] = {ident: entry for ident, entry in data["files"].items() if _kept(entry)}
            held = {section: {**unlisted.get(section, {}), **data[section]} for section, _ in _SECTIONS}
            text = json.dumps({**data, **held}, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
            path = self.state.write(LIBRARY, text.encode("utf-8"), MODE)
            found = os.stat(path)
            _READ[str(self.state.root)] = ((found.st_ino, found.st_mtime_ns, found.st_size), data, unlisted)
            return data

    # --- files -------------------------------------------------------------------------------

    def path_of(self, ident: str) -> str | None:
        """The path of the file of id ``ident``, where the library knows it."""
        entry = self.read()["files"].get(ident)
        return entry["path"] if entry is not None else None

    def know(self, path: str | os.PathLike) -> bool:
        """The file at ``path`` known from now on (``created``), where it was not; whether it was made now."""
        found = canonical(path)
        ident = file_id(found)
        if ident in self.read()["files"]:
            return False
        self.update(lambda data: data["files"].setdefault(ident, {"path": found, "created": self.clock()}))
        return True

    def opened(self, path: str | os.PathLike, reached: str | None = None) -> dict[str, Any]:
        """The file at ``path`` opened on a page now: its entry, made now where it had none. ``reached``: the
        path it was reached by where the page names it by its canonical one (a project's listing knows)."""
        found = canonical(path)
        ident, now = file_id(found), self.clock()
        named = reaching(os.path.normpath(os.path.abspath(path)), found) or reaching(reached, found)

        def change(data: dict[str, Any]) -> None:
            entry = data["files"].setdefault(ident, {"path": found, "created": now})
            entry["opened"] = now
            kept = named or reaching(entry.get("reached"), found)
            if kept:
                entry["reached"] = kept
            else:
                entry.pop("reached", None)

        return self.update(change)["files"][ident]

    def pin(self, path: str | os.PathLike, on: bool) -> None:
        """The file at ``path`` pinned (its entry made where it had none) or not."""
        found = canonical(path)
        ident = file_id(found)

        def change(data: dict[str, Any]) -> None:
            if on:
                data["files"].setdefault(ident, {"path": found, "created": self.clock()})["pinned"] = True
            elif ident in data["files"]:
                data["files"][ident].pop("pinned", None)

        self.update(change)

    def forget(self, path: str | os.PathLike) -> dict[str, Any] | None:
        """The file at ``path`` known no more: its entry gone, whole -- its star, when a page opened it, what it is on
        a remote and where a clone took it from. The entry as it was; None where the library knew no such file. No
        file is touched: the file is as it was, and is known again once a page opens it, a person stars it or a run
        writes it."""
        ident = file_id(canonical(path))
        gone: list[dict[str, Any]] = []

        def change(data: dict[str, Any]) -> None:
            entry = data["files"].pop(ident, None)
            if entry is not None:
                gone[:] = [entry]

        self.update(change)
        return gone[0] if gone else None

    # --- an earlier release's records ----------------------------------------------------------

    def migrate(self) -> dict[str, Any]:
        """What an earlier release recorded, carried into the library and removed: each document record that
        names a file that is there (a file's ``root/home``; a model's or a shape's ``root/saved``) becomes
        that file's entry, with when it was made and opened and whether it was pinned; each project record
        its project. An entry the library has stays as it is. Then the records, the pictures kept beside them
        (``recents/``) and each copy of a model's document in the cache (``documents/<id>/document.xbf``)
        are removed, only once the library has landed. A record that names no file -- 0.11.17's of a model
        names none -- is not carried: its model is listed again, by its ``.xbf``, when its script next runs.
        What was done: ``{"files", "projects", "skipped"}``, the ids of the records not carried."""
        with self._lock():
            now = self.clock()
            found: dict[str, dict[str, Any]] = {"files": {}, "projects": {}}
            skipped: list[str] = []
            for name in self.state.names("documents"):
                record = _record(self.state.read(f"documents/{name}/document.json"))
                root, named = record.get("root"), record.get("home" if record.get("kind") == "file" else "saved")
                try:
                    path = canonical(os.path.join(root, named)) if os.path.isabs(root) else ""
                except (OSError, TypeError, ValueError):
                    path = ""
                if not os.path.isfile(path):
                    skipped.append(name)
                    continue
                times = _times(record)
                found["files"][file_id(path)] = {"path": path, "created": times.get("opened", now), **times,
                                                 **({"pinned": True} if record.get("pinned") is True else {})}
            for name in self.state.names("projects"):
                record = _record(self.state.read(f"projects/{name}"))
                root = record.get("root")
                if isinstance(root, str) and os.path.isabs(root) and f"{derived_id(root)}.json" == name:
                    found["projects"][name[:-5]] = {"root": root, **_times(record)}

            def merge(data: dict[str, Any]) -> None:
                for section, entries in found.items():
                    for ident, entry in entries.items():
                        data[section].setdefault(ident, entry)

            _LOOKED.add(str(self.state.root))
            self.update(merge)
            for name in _EARLIER:
                self.state.remove(name)
            from cad._state.places import cache_dir

            cache = Folder(self._cache or cache_dir())
            for name in cache.names(DOCUMENTS):
                cache.remove(f"{DOCUMENTS}/{name}/document.xbf")
            self.carried = {"files": len(found["files"]), "projects": len(found["projects"]), "skipped": skipped}
            if any(self.carried.values()):
                print(f"cad: {said(self.carried)}", file=sys.stderr, flush=True)
            return self.carried


def said(carried: dict[str, Any]) -> str:
    """What ``Library.migrate`` did, in one line."""
    return (f"library: carried {carried['files']} files and {carried['projects']} projects from the records of an "
            f"earlier release; {len(carried['skipped'])} not carried")


def _record(raw: bytes | None) -> dict[str, Any]:
    """An earlier release's record as its file holds it; ``{}`` for one that does not read."""
    try:
        record = json.loads(raw or b"")
    except ValueError:
        return {}
    return record if isinstance(record, dict) and record.get("schema") == 1 else {}


def _times(record: dict[str, Any]) -> dict[str, float]:
    """When an earlier release's ``record`` was made and opened, each where it says."""
    return {key: float(record[key]) for key in ("created", "opened")
            if type(record.get(key)) in (int, float) and record[key] > 0}


class Notes:
    """The notes of the cache folder ``cache`` (``places.cache_dir`` by default): see the module."""

    def __init__(self, cache: Folder | Path | str | None = None) -> None:
        from cad._state.places import cache_dir

        self.cache = cache if isinstance(cache, Folder) else Folder(cache or cache_dir())

    def _lock(self, ident: str):
        return lock(f"{self.cache.root}|{ident}")

    def _kept(self, ident: str) -> dict[str, Any]:
        """The note of id ``ident`` as its file holds it (``{}``: none), read once until it is written."""
        key = (str(self.cache.root), ident)
        note = _NOTES.get(key)
        if note is None:
            try:
                note = json.loads(self.cache.read(f"{DOCUMENTS}/{ident}/{NOTE}") or b"{}")
            except ValueError:
                note = {}
            if not isinstance(note, dict) or note.get("schema") != SCHEMA:
                note = {}
            _NOTES[key] = note
        return note

    def read(self, ident: str, version: str | None) -> dict[str, Any]:
        """What the note of id ``ident`` says of its file at ``version`` (the file's now): ``parts``,
        ``pictured``, each where known; nothing of a file at another version."""
        note = self._kept(ident) if is_id(ident) and version else {}
        return note if note.get("version") == version else {}

    def count(self, path: str | os.PathLike, parts: int, version: str | None = None) -> None:
        """The file at ``path`` holds ``parts`` part occurrences at ``version`` (its version now, by default)."""
        self._fill(path, version, {"parts": int(parts)})

    def picture(self, path: str | os.PathLike, png: bytes, version: str | None = None) -> None:
        """``png`` kept as the picture of the file at ``path`` at ``version`` (its version now, by default). The
        picture already kept of that version, byte for byte, is kept as it is, with when it was taken: only another
        picture is news."""
        self._fill(path, version, {"pictured": time.time()}, png)

    def _fill(self, path: str | os.PathLike, version: str | None, fields: dict[str, Any],
              png: bytes | None = None) -> None:
        """``fields`` merged into the file's note where it is of ``version``, else a new note of them alone,
        the picture of the other version gone. A cache folder that cannot be written keeps nothing."""
        global _WRITTEN
        found = canonical(path)
        ident = file_id(found)
        version = version or file_version(found)
        if version is None:
            return
        inside = f"{DOCUMENTS}/{ident}"
        with self._lock(ident):
            old = self._kept(ident)
            if png is not None and old.get("version") == version and "pictured" in old \
                    and self.cache.read(f"{inside}/{PICTURE}") == png:
                return
            note = {**(old if old.get("version") == version else {}), "schema": SCHEMA, "path": found,
                    "version": version, **fields}
            try:
                if png is not None:
                    self.cache.write(f"{inside}/{PICTURE}", png)
                elif "pictured" not in note:
                    self.cache.remove(f"{inside}/{PICTURE}")
                if note != old:
                    text = json.dumps(note, indent=1, sort_keys=True) + "\n"
                    self.cache.write(f"{inside}/{NOTE}", text.encode("utf-8"))
            except OSError:
                return
            _NOTES[(str(self.cache.root), ident)] = note
            if note != old:
                _WRITTEN += 1

    def forget(self, ident: str) -> bool:
        """What the cache keeps of the file of id ``ident``, removed: its folder, whole (``documents/<id>``: the note
        and the picture, and what else is kept there by the file's id -- its kept checks, a board's kept exports,
        a page's downloads (``exports/``)), each made again when the file is next opened, built, checked or
        downloaded. Whether there was one. Nothing kept by a part's geometry or a file's bytes is its alone (a
        part's mesh, a page's pieces: ``parts/``), and stays."""
        global _WRITTEN
        if not is_id(ident):
            return False
        inside = f"{DOCUMENTS}/{ident}"
        with self._lock(ident):
            there = self.cache.path(inside).is_dir()
            self.cache.remove(inside)
            if _NOTES.pop((str(self.cache.root), ident), None):
                _WRITTEN += 1  # what this process says of the file's count and picture moved (``notes_written``)
        return there

    def png(self, ident: str, version: str | None) -> bytes | None:
        """The picture of the file of id ``ident`` at ``version``; None where there is none of that version."""
        if "pictured" not in self.read(ident, version):
            return None
        return self.cache.read(f"{DOCUMENTS}/{ident}/{PICTURE}")
