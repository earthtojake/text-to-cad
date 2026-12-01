"""The engine's one watcher: what open event streams name, looked at for them, and their events.

A page holds one event stream (``GET /api/events?doc=<id>&home=<place>``, ``http_app``), which names what it shows:
documents by id, a place of the home. A stream is its own subscription (``Watcher.subscribe``): what it names is
watched while it is open, and nothing is kept of it after (law 19: no page sessions). One thread, this one, looks for
a change on behalf of every stream: it holds the state (``look``) of every path what they name depends on -- each
document's files and the paths its listing looked for (``document_files.listing``), the records a place of the home is
read from -- and states them again twice a second (``LOOK``); it also wakes on the engine's own condition
(``serve.Server.changed``), which a build's every frame moves, and on an export job's change (``jobs.Jobs.heard``).
The engine's facts and the person's settings, records with no notice of their own, are read again every ``FACTS``
seconds while a stream is open, and at once after a change this engine made (``refresh``). The thread starts with
the first stream and stops with the last; it ends when the engine stops.

What it finds is kept as the latest state of each subject -- a document's listing, its build, a place's revision,
the engine's facts, the settings, an export job -- each with the sequence number of its last change. A stream's
first events are the current state of what it names (``since(None)``), and each later read the subjects it names
that changed since the number it last read (``since(cursor)``), each once, as it is now: what a page reconnecting
reads is the current state again, never a backlog. A caller that cannot hold a stream (the CAD app's sync, one call
a second) reads the same events the same way (``Watcher.since``): what it names stays watched for ``LEASE`` seconds
after each read.

A stream marks its documents watched while it is open, for every kind (``serve.Server.watch``: law 18, a watched
model keeps its worker; a browser page's stream shows its documents there, ``in_page``).
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import weakref
from typing import Any

from .document_files import entries, listing, look

__all__ = ["FACTS", "LEASE", "LOOK", "Subscription", "Watcher", "parse_place"]

# How often what streams name is looked at, in seconds (twice a second).
LOOK = 0.5
# How often the engine's facts and the person's settings are read again while a stream is open.
FACTS = 2.0
# How long what a caller without a stream names stays watched after its read (``Watcher.since``).
LEASE = 10.0

_WATCHERS: "weakref.WeakKeyDictionary[Any, Watcher]" = weakref.WeakKeyDictionary()
_WATCHERS_LOCK = threading.Lock()


def parse_place(place: str) -> tuple[str, str | None, str | None]:
    """A place of the home a stream names: ``recents`` (the home's documents), ``projects`` (its projects), or
    ``project/<id>`` and ``project/<id>/<path below its root>`` (a project's folder), as ``(what, project, path)``;
    ``ValueError`` for anything else."""
    if place in ("recents", "projects"):
        return place, None, None
    what, _, rest = place.partition("/")
    project, _, path = rest.partition("/")
    if what != "project" or not project:
        raise ValueError(f"{place!r} is no place of the home: name recents, projects or project/<id>[/<path>]")
    return what, project, path or None


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


class _Document:
    """A document watched: its id, its file and kind, how many streams name it (of them browser pages), until when a
    caller without a stream keeps it, its listing as last found (None: gone), the paths it depends on and its build's
    count."""

    __slots__ = ("ident", "path", "kind", "refs", "pages", "until", "found", "looked", "count", "said")

    def __init__(self, ident: str, path: str | None, kind: str | None) -> None:
        self.ident, self.path, self.kind = ident, path, kind
        self.refs = self.pages = 0
        self.until = 0.0
        self.found = None
        self.looked: tuple[str, ...] = (path,) if path else ()
        self.count = 0
        self.said: Any = None


class _Place:
    """A place of the home watched: its app's reads answer it, ``looked`` its records' states (``look``)."""

    __slots__ = ("place", "app", "refs", "until", "looked", "revision")

    def __init__(self, place: str, app: Any) -> None:
        self.place, self.app = place, app
        self.refs = 0
        self.until = 0.0
        self.looked: tuple[str, ...] = ()
        self.revision: str | None = None


class _App:
    """An application streams are served by: its engine's facts and settings as last read, when, and its export jobs'
    sequences as last seen."""

    __slots__ = ("app", "refs", "until", "engine", "settings", "at", "sequences")

    def __init__(self, app: Any) -> None:
        self.app = app
        self.refs = 0
        self.until = 0.0
        self.engine = self.settings = None
        self.at = 0.0
        self.sequences: dict[str, int] = {}


class Watcher:
    """The engine's watcher (the module), one per engine (``of``); ``server`` the engine's ``serve.Server``, or None
    for an application with no engine (a test's), which wakes on its own condition alone."""

    def __init__(self, server: Any = None) -> None:
        self.server = server
        self.wake = server.changed if server is not None else threading.Condition()
        self.stopping = server.stopping if server is not None else threading.Event()
        self.published = threading.Condition(threading.RLock())
        self.seq = 0
        # Each subject's latest event and the sequence number of its last change.
        self.latest: dict[tuple, tuple[int, str, dict]] = {}
        self.documents: dict[str, _Document] = {}
        self.places: dict[str, _Place] = {}
        self.apps: dict[int, _App] = {}
        self.stamps: dict[str, str | None] = {}
        self.looked_at = 0.0
        self.closed = False
        self.thread: threading.Thread | None = None

    @classmethod
    def of(cls, server: Any) -> "Watcher":
        """The engine's one watcher: ``server``'s (every application over it shares it), or a new one for None."""
        if server is None:
            return cls(None)
        with _WATCHERS_LOCK:
            found = _WATCHERS.get(server)
            if found is None:
                found = _WATCHERS[server] = cls(server)
            return found

    # --- what is named --------------------------------------------------------------------------

    def subscribe(self, app: Any, documents, places, *, page: bool = False) -> "Subscription":
        """A stream's subscription to ``documents`` (``(id, path, kind)`` each, the path None for an id that names
        nothing) and ``places`` of the home, served by ``app``; ``page``: a browser page's. Watched until it closes."""
        return Subscription(self, app, list(documents), list(places), page)

    def since(self, app: Any, documents, places, cursor: int | None) -> tuple[list[tuple[str, dict]], int]:
        """The events a caller without a stream reads (the module): what ``documents`` and ``places`` are now
        (``cursor`` None), else what changed of them since ``cursor``; and the cursor to read from next. What they
        name stays watched for ``LEASE`` seconds."""
        documents = list(documents)
        until = time.monotonic() + LEASE
        with self.published:
            self._take(app, documents, places, until=until)
            found = self._events(app, [ident for ident, _path, _kind in documents], places, cursor)
            seq = self.seq
        if self.server is not None:
            for ident, path, _kind in documents:
                if path is not None:
                    self.server.sync(ident)  # watched for ``LIVE`` seconds more (law 18)
        return found, seq

    def refresh(self) -> None:
        """Read the engine's facts and the settings again at once: this engine changed one (a settings change, an
        update asked for)."""
        with self.published:
            for held in self.apps.values():
                held.at = 0.0
        self.poke()

    def poke(self) -> None:
        """Wake the watcher's thread: something it watches may have changed."""
        with self.wake:
            self.wake.notify_all()

    def close(self) -> None:
        """The watcher ended (its engine stopping): every stream ends."""
        with self.published:
            self.closed = True
            self.published.notify_all()
        self.poke()

    # --- under the lock: interest, events ----------------------------------------------------------

    def _take(self, app: Any, documents, places, *, refs: int = 0, pages: int = 0, until: float = 0.0) -> None:
        """What a subscription or a read names, taken: each tracked from now on, its state found where it was not."""
        key = id(app)
        held = self.apps.get(key)
        if held is None:
            held = self.apps[key] = _App(app)
            self._facts(held)
            self._exports(held)
        held.refs += refs
        held.until = max(held.until, until)
        for ident, path, kind in documents:
            document = self.documents.get(ident)
            if document is None:
                document = self.documents[ident] = _Document(ident, path, kind)
                self._list(document)
                self._build(document)
            elif document.path is None and path is not None:  # an id that named nothing names a file now
                document.path, document.kind = path, kind
                self._list(document)
                self._build(document)
            document.refs += refs
            document.pages += pages
            document.until = max(document.until, until)
        for place in places:
            found = self.places.get(place)
            if found is None:
                found = self.places[place] = _Place(place, app)
                self._home(found)
            found.refs += refs
            found.until = max(found.until, until)
        self._start()

    def _let_go(self, app: Any, documents, places, *, pages: int) -> None:
        """A subscription closed: what it named is no longer watched for it."""
        now = time.monotonic()
        held = self.apps.get(id(app))
        if held is not None:
            held.refs -= 1
        for ident, _path, _kind in documents:
            document = self.documents.get(ident)
            if document is not None:
                document.refs -= 1
                document.pages -= pages
        for place in places:
            found = self.places.get(place)
            if found is not None:
                found.refs -= 1
        self._expire(now)
        self.published.notify_all()

    def _expire(self, now: float) -> None:
        """What nothing names any more, let go of, its events with it."""
        for ident, document in list(self.documents.items()):
            if document.refs <= 0 and document.until <= now:
                del self.documents[ident]
                self.latest.pop(("document", ident), None)
                self.latest.pop(("build", ident), None)
        for place, found in list(self.places.items()):
            if found.refs <= 0 and found.until <= now:
                del self.places[place]
                self.latest.pop(("home", place), None)
        for key, held in list(self.apps.items()):
            if held.refs <= 0 and held.until <= now:
                del self.apps[key]
                for subject in [subject for subject in self.latest if subject[0] in ("engine", "settings", "export")
                                and subject[1] == key]:
                    del self.latest[subject]
                jobs = held.app._exports
                if jobs is not None and getattr(jobs, "heard", None) == self.poke:
                    jobs.heard = None

    def _publish(self, subject: tuple, event: str, data: dict) -> None:
        self.seq += 1
        self.latest[subject] = (self.seq, event, data)
        self.published.notify_all()

    def _events(self, app: Any, documents, places, cursor: int | None) -> list[tuple[str, dict]]:
        """What a subscriber of ``app`` naming ``documents`` and ``places`` reads (the module): the current state
        of each (``cursor`` None: the engine's facts first, each document and its build where one is under way or
        failed, each place, the export jobs under way or ready, the settings), else what changed since ``cursor``."""
        key = id(app)
        if cursor is None:
            subjects = [("engine", key)]
            for ident in documents:
                subjects.append(("document", ident))
                build = self.latest.get(("build", ident))
                if build is not None and build[2]["state"] != "idle":
                    subjects.append(("build", ident))
            subjects += [("home", place) for place in places]
            subjects += [subject for subject, (_seq, _event, data) in self.latest.items()
                         if subject[0] == "export" and subject[1] == key
                         and data.get("state") in ("queued", "running", "ready")]
            subjects.append(("settings", key))
            return [(self.latest[subject][1], self.latest[subject][2]) for subject in subjects if subject in self.latest]
        named = {("engine", key), ("settings", key), *(("document", ident) for ident in documents),
                 *(("build", ident) for ident in documents), *(("home", place) for place in places)}
        changed = sorted((seq, event, data) for subject, (seq, event, data) in self.latest.items() if seq > cursor
                         and (subject in named or (subject[0] == "export" and subject[1] == key)))
        return [(event, data) for _seq, event, data in changed]

    # --- what is found ----------------------------------------------------------------------------

    def _list(self, document: _Document) -> None:
        """A document's listing found again, its event published where it differs from the last: its files and their
        version (and its facts, where its type has any), or ``gone`` once its file is."""
        try:
            found = listing(document.path, document.kind) if document.path is not None else None
        except (FileNotFoundError, ValueError):
            found = None
        except Exception:  # noqa: BLE001 - a listing that fails says the document is not there, never stops the thread
            found = None
        document.found = found
        if found is None:
            document.looked = (document.path,) if document.path else ()
            said: dict[str, Any] = {"id": document.ident, "gone": True}
        else:
            document.looked = found.looked
            said = {"id": document.ident, "version": found.version, "files": entries(found)}
            if found.facts:
                said["facts"] = found.facts
        if said != document.said:
            document.said = said
            self._publish(("document", document.ident), "document", said)

    def _build(self, document: _Document) -> None:
        """A document's build, as the engine has it (``serve.Server.build_of``), published when its count moved:
        ``building`` with its last frame (``progress``), ``failed`` with what failed (``failure``), else ``idle``."""
        if self.server is None or document.path is None:
            return
        build = self.server.build_of(document.ident)
        if ("build", document.ident) in self.latest and build["progress"] == document.count:
            return
        document.count = build["progress"]
        state = "building" if build["building"] else "failed" if build["failed"] else "idle"
        self._publish(("build", document.ident), "build", {"id": document.ident, "state": state,
                                                           "progress": build["building"], "failure": build["failed"]})

    def _home(self, found: _Place) -> None:
        """A place's revision found again: a digest of what the home's read of it answers now, and the records that
        answer depends on (``looked``); published when it moved."""
        try:
            answer, looked = found.app.home_place(found.place)
        except Exception:  # noqa: BLE001 - a place that does not read has no revision, never stops the thread
            answer, looked = None, ()
        found.looked = tuple(looked)
        revision = None if answer is None else _digest(answer)
        if revision != found.revision or ("home", found.place) not in self.latest:
            found.revision = revision
            self._publish(("home", found.place), "home", {"place": found.place, "revision": revision})

    def _facts(self, held: _App) -> None:
        """The engine's facts and the settings read again (``app.engine_facts``, ``app.settings``), each published
        when it differs from the last."""
        key = id(held.app)
        held.at = time.monotonic()
        try:
            engine = held.app.engine_facts()
        except Exception:  # noqa: BLE001 - a record that does not read says nothing new
            engine = held.engine
        if engine is not None and engine != held.engine:
            held.engine = engine
            self._publish(("engine", key), "engine", engine)
        try:
            settings = held.app.settings()
        except Exception:  # noqa: BLE001
            settings = held.settings
        if settings is not None and settings != held.settings:
            held.settings = settings
            self._publish(("settings", key), "settings", settings)

    def _exports(self, held: _App) -> None:
        """The app's export jobs whose state moved since last seen, each published as ``GET /api/exports/<job>``
        answers it; a job gone since, said once as ``expired``."""
        jobs = held.app._exports
        if jobs is None:
            return
        jobs.heard = self.poke  # woken by every change of a job from now on
        key = id(held.app)
        with jobs.changed:
            found = {ident: (job["sequence"], jobs.public(job)) for ident, job in jobs.jobs.items()}
        for ident, (sequence, public) in found.items():
            if held.sequences.get(ident) != sequence:
                held.sequences[ident] = sequence
                self._publish(("export", key, ident), "export", public)
        for ident in [ident for ident in held.sequences if ident not in found]:
            del held.sequences[ident]
            self.latest.pop(("export", key, ident), None)

    # --- the thread ----------------------------------------------------------------------------------

    def _start(self) -> None:
        if self.thread is None and not self.closed:
            self.thread = threading.Thread(target=self._run, name="cad-viewer-watcher", daemon=True)
            self.thread.start()

    def _run(self) -> None:
        while True:
            with self.wake:
                self.wake.wait(LOOK)
            if self.stopping.is_set():
                self.close()
            with self.published:
                if self.closed or not (self.documents or self.places or self.apps):
                    self.thread = None
                    return
                self._tick(time.monotonic())

    def _tick(self, now: float) -> None:
        """One look (the module): the paths what is named depends on, stated again at most ``LOOK`` apart, and what
        moved listed or read again; every build; every app's export jobs, and its facts each ``FACTS`` seconds."""
        self._expire(now)
        if now - self.looked_at >= LOOK:
            self.looked_at = now
            paths = {path for document in self.documents.values() for path in document.looked}
            paths.update(path for found in self.places.values() for path in found.looked)
            moved = set()
            for path in paths:
                state = look(path)
                if path not in self.stamps or self.stamps[path] != state:
                    moved.add(path)
                self.stamps[path] = state
            for path in [path for path in self.stamps if path not in paths]:
                del self.stamps[path]
            for document in self.documents.values():
                if moved.intersection(document.looked):
                    self._list(document)
            for found in self.places.values():
                if moved.intersection(found.looked):
                    self._home(found)
        for document in self.documents.values():
            self._build(document)
        for held in self.apps.values():
            self._exports(held)
            if now - held.at >= FACTS:
                self._facts(held)


class Subscription:
    """One stream's subscription (``Watcher.subscribe``), a context: what it names is watched from its start to its
    end, and the engine counts each document watched (``serve.Server.watch``)."""

    def __init__(self, watcher: Watcher, app: Any, documents: list, places: list, page: bool) -> None:
        self.watcher, self.app, self.documents, self.places, self.page = watcher, app, documents, places, page
        self.idents = [ident for ident, _path, _kind in documents]

    def __enter__(self) -> "Subscription":
        watcher = self.watcher
        with watcher.published:
            watcher._take(self.app, self.documents, self.places, refs=1, pages=1 if self.page else 0)
        if watcher.server is not None:
            for ident in self.idents:
                watcher.server.watch(ident, self.page)
        return self

    def __exit__(self, *_exc: Any) -> None:
        watcher = self.watcher
        if watcher.server is not None:
            for ident in self.idents:
                watcher.server.unwatch(ident, self.page)
        with watcher.published:
            watcher._let_go(self.app, self.documents, self.places, pages=1 if self.page else 0)

    def since(self, cursor: int | None) -> tuple[list[tuple[str, dict]], int]:
        """Its events (``Watcher._events``) and the cursor to read from next."""
        watcher = self.watcher
        with watcher.published:
            return watcher._events(self.app, self.idents, self.places, cursor), watcher.seq

    def wait(self, cursor: int, timeout: float) -> bool:
        """Wait up to ``timeout`` seconds for an event after ``cursor``; False once the watcher has ended."""
        watcher = self.watcher
        with watcher.published:
            watcher.published.wait_for(lambda: watcher.closed or watcher.seq > cursor, timeout)
            return not watcher.closed
