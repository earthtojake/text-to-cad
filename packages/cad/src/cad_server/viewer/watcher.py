"""The engine's one watcher: what open event streams name, looked at for them, and their events.

A page holds one event stream (``GET /api/events?doc=<id>&home=<place>&export=<job>``, ``http_app``), which names what
it shows: documents by id, a place of the home, the export jobs it asked for (every caller of the one router shares
its jobs, so a job nobody names is nobody's news). A stream is its own subscription (``Watcher.subscribe``): what it names is
watched while it is open, and nothing is kept of it after (law 19: no page sessions). One thread, this one, looks for
a change on behalf of every stream: it holds the state (``look``) of every path what they name depends on -- each
document's files and the paths its listing looked for (``document_files.listing``), the records a place of the home is
read from (``home.Read``) -- and states them again twice a second (``LOOK``); it also wakes on the engine's own
condition (``serve.Server.changed``), which a build's every frame moves, and on an export job's change
(``jobs.Jobs.heard``). A place is read again (``home.read``, which digests it into the revision its ``home`` event
says) only when what its read depends on moved (``home.Read``): at every look, its records by their state (the
library's file; a project folder's own folder, whose entries changing moves it, and which is read again at every look
for ``RACY_NS`` after its time) and each project's folder by whether it is there, no more; its rows' files
``HOME_LOOKS`` a look, in turn, so a folder of thousands of files costs that many stats a look and no walk; or when
the cache's notes say something new (``library.notes_written``, counted in this process, which alone writes them);
or at once after a change this engine made to what a place shows (``refresh_home``). A read that fails says nothing
new, keeps what the place is looked at by, and is made again at the next look. The engine's facts and the person's
settings, records with no notice of their own, are read again every ``FACTS`` seconds while a stream is open, and at
once after a change this engine made (``refresh``). The thread starts with the first stream and stops with the last;
it ends when the engine stops.

What it finds is kept as the latest state of each subject -- a document's listing, its build, a place's revision,
the engine's facts, the settings, an export job -- each with the sequence number of its last change. A stream's
first events are the current state of what it names, looked at afresh as it opens (never the last look's), and each
later read the subjects it names that changed since the number it last read, each once, as it is now: what a page
reconnecting reads is the current state again, never a backlog. A caller that cannot hold a stream (the CAD app's
sync, one call a second) reads the same events the same way (``Watcher.since``), by an opaque cursor this watcher
alone reads: one of another engine, one ahead of it, or one given for other documents, places or export jobs reads as
none, the current state of all it names. What it names stays watched for ``LEASE`` seconds after each read.

The thread, and every look, runs in an empty context (``threads.start_shared``): what it finds is every
subscriber's, never computed as the caller whose request happened to ask first (``http_app.Caller``).

No file is read or stated under the watcher's lock, which every stream's read takes: what to look at is taken under
it, looked at with no lock held, and what was found published under it again, the newest look of each subject
winning (``_Looked``). A change it is told of (``poke``, ``refresh``, ``refresh_home``) wakes its thread at once.

A stream marks its documents watched while it is open, for every kind (``serve.Server.watch``: law 18, a watched
model keeps its worker; a browser page's stream shows its documents there, ``in_page``). The browser pages' streams
open now are counted (``pages``): a page holds its stream while it is shown alone, so the count is the pages in view,
which cad's own update waits on before it restarts the viewer (the viewer service's ``status``, ``visible``).
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import secrets
import threading
import time
from typing import Any

from cad_server.engine.library import notes_written

from .document_files import entries, folder_time, listing, look
from .home import read
from .threads import start_shared

__all__ = ["FACTS", "HOME_LOOKS", "LEASE", "LOOK", "Subscription", "Watcher"]

# How often what streams name is looked at, in seconds (twice a second).
LOOK = 0.5
# The most of a place's rows' files stated at one look (``home.Read.rows``), in turn: a folder of thousands of files
# costs this many stats a look, and each of its files is stated again within ``LOOK`` times its count over this.
HOME_LOOKS = 256
# How often the engine's facts and the person's settings are read again while a stream is open.
FACTS = 2.0
# How long what a caller without a stream names stays watched after its read (``Watcher.since``).
LEASE = 10.0

# How long after a folder's time it is read again at every look all the same, in nanoseconds: a system keeps a
# folder's time to a grain (a few milliseconds, two seconds on some), so an entry added in the grain of the change a
# look saw leaves its time as it was ("racy" as git calls it), and is seen by a read made once the grain has passed:
# the coarsest grain and one look more. It compares this computer's clock with the file system's: a folder on a share
# whose clock is behind this one's by more is read again for less long, or not at all.
RACY_NS = 3_000_000_000

# Guards the one watcher an engine's server holds (``Watcher.of``).
_WATCHERS_LOCK = threading.Lock()


def _racy(state: str | None, now: int) -> bool:
    """Whether a path's state (``document_files.state``) is a folder's changed less than ``RACY_NS`` before ``now``
    (``time.time_ns``): one whose entries may have changed again since with its time kept."""
    changed = folder_time(state)
    return changed is not None and 0 <= now - changed < RACY_NS


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


class _Document:
    """A document watched: its id, its file and kind (its path kept while it is gone, so it is looked for again), how
    many streams name it, until when a caller without a stream keeps it, the paths its listing depends on, its build's
    count, what its last ``document`` event said, and when the look that said it began."""

    __slots__ = ("ident", "path", "kind", "refs", "until", "looked", "count", "said", "seen")

    def __init__(self, ident: str, path: str | None, kind: str | None) -> None:
        self.ident, self.path, self.kind = ident, path, kind
        self.refs = 0
        self.until = 0.0
        self.looked: tuple[str, ...] = (path,) if path else ()
        self.count = -1
        self.said: Any = None
        self.seen = float("-inf")


class _Place:
    """A place of the home watched: its app's read answers it (``home.read``), ``fixed`` the records' paths stated at
    every look, ``roots`` the projects' folders, looked at for whether each is there, ``rows`` its rows' files, stated
    ``HOME_LOOKS`` at a time from ``turn``, ``revision`` what its last ``home`` event said, ``seen`` when the look that
    said it began, and whether its last read failed (``failed``: it is read again at the next look)."""

    __slots__ = ("place", "app", "refs", "until", "fixed", "roots", "rows", "watched", "turn", "revision", "seen",
                 "failed")

    def __init__(self, place: str, app: Any) -> None:
        self.place, self.app = place, app
        self.refs = 0
        self.until = 0.0
        self.fixed: tuple[str, ...] = ()
        self.roots: frozenset[str] = frozenset()
        self.rows: tuple[str, ...] = ()
        self.watched: frozenset[str] = frozenset()
        self.turn = 0
        self.revision: Any = ()
        self.seen = float("-inf")
        self.failed = False

    def window(self) -> tuple[str, ...]:
        """The rows' files to state at this look: the next ``HOME_LOOKS`` of them, in turn."""
        if len(self.rows) <= HOME_LOOKS:
            return self.rows
        # Where the last look left off, whatever the read since: rows read again and again never starve the others.
        start = self.turn % len(self.rows)
        self.turn = (start + HOME_LOOKS) % len(self.rows)
        taken = self.rows[start:start + HOME_LOOKS]
        return taken + self.rows[:HOME_LOOKS - len(taken)]


class _App:
    """An application streams are served by: its engine's facts and settings as last said, when they were last read
    (``at``) and when the look that said them began (``seen``), and its export jobs' sequences as last seen."""

    __slots__ = ("app", "refs", "until", "engine", "settings", "at", "seen", "sequences")

    def __init__(self, app: Any) -> None:
        self.app = app
        self.refs = 0
        self.until = 0.0
        self.engine = self.settings = None
        self.at = float("-inf")
        self.seen = float("-inf")
        self.sequences: dict[str, int] = {}


class _Looked:
    """What one look found, with no lock held, of the subjects taken for it: published by ``Watcher._apply``, each
    subject's only where no later look of it was published first (``started``)."""

    def __init__(self, started: float) -> None:
        self.started = started
        self.states: dict[str, str | None] = {}
        self.roots: dict[str, bool] = {}
        self.documents: list[tuple[_Document, Any, tuple[str, ...]]] = []
        self.places: list[tuple[_Place, Any]] = []  # each with its read (``home.Read``), None for one that failed
        self.builds: list[tuple[_Document, dict[str, Any]]] = []
        self.facts: list[tuple[_App, Any, Any]] = []
        self.exports: list[tuple[_App, dict[str, tuple[int, dict]]]] = []


class Watcher:
    """The engine's watcher (the module), one per engine (``of``); ``server`` the engine's ``serve.Server``, or None
    for an application with no engine (a test's), which wakes on its own condition alone."""

    def __init__(self, server: Any = None) -> None:
        self.server = server
        self.wake = server.changed if server is not None else threading.Condition()
        self.stopping = server.stopping if server is not None else threading.Event()
        self.lock = threading.RLock()
        self.published = threading.Condition(self.lock)
        # This watcher's own: a cursor names it, so one of another engine (or another start of it) reads as none.
        self.instance = secrets.token_hex(8)
        self.seq = 0
        # Each subject's latest event and the sequence number of its last change.
        self.latest: dict[tuple, tuple[int, str, dict]] = {}
        self.documents: dict[str, _Document] = {}
        self.places: dict[str, _Place] = {}
        self.apps: dict[int, _App] = {}
        self.stamps: dict[str, str | None] = {}
        # Whether each project's folder the places name is there, as last looked at.
        self.there: dict[str, bool] = {}
        self.looked_at = float("-inf")
        # Told of a change since its thread last looked (``poke``), under ``wake``; the facts, and the places of the home,
        # to read again at once (``refresh``, ``refresh_home``), flags no lock guards; the cache's notes written as last
        # seen (``library.notes_written``).
        self.woken = False
        self.refreshing = False
        self.homing = False
        self.written = notes_written()
        self.closed = False
        self.thread: threading.Thread | None = None
        # The browser pages' streams open now (``Subscription``): the pages in view (see the module).
        self.pages = 0

    @classmethod
    def of(cls, server: Any) -> "Watcher":
        """The engine's one watcher, which its server holds (``serve.Server.watcher``: every application over it
        shares it, and it goes with the server); a new one of its own for None."""
        if server is None:
            return cls(None)
        with _WATCHERS_LOCK:
            if server.watcher is None:
                server.watcher = cls(server)
            return server.watcher

    # --- what is named --------------------------------------------------------------------------

    def subscribe(self, app: Any, documents, places, exports=(), *, page: bool = False) -> "Subscription":
        """A stream's subscription to ``documents`` (``(id, path, kind)`` each, the path None for an id that names
        no file this engine knows), ``places`` of the home and ``exports`` (``app``'s export jobs, by id), served by
        ``app``; ``page``: a browser page's. Watched until it closes."""
        return Subscription(self, app, list(documents), list(places), list(exports), page)

    def since(self, app: Any, documents, places, exports, cursor: str | None) -> tuple[list[tuple[str, dict]], str]:
        """The events a caller without a stream reads (the module): what ``documents``, ``places`` and ``exports``
        are now (``cursor`` None, or one this watcher did not give for them), else what changed of them since
        ``cursor``; and the cursor to read from next, opaque. What they name stays watched for ``LEASE`` seconds."""
        documents, exports = list(documents), list(exports)
        idents = [ident for ident, _path, _kind in documents]
        named = _digest([sorted(idents), sorted(places), sorted(exports)])
        with self.lock:
            after = self._read(cursor, named)
            held, taken, found = self._take(app, documents, places, until=time.monotonic() + LEASE)
        if after is None:
            looked = self._look(held, taken, found)
        else:  # what this watcher holds no state of yet
            looked = self._look(held if held.seen == float("-inf") else None,
                                [document for document in taken if document.said is None],
                                [place for place in found if place.revision == ()])
        with self.lock:
            self._apply(looked)
            events, seq = self._events(app, idents, places, exports, after), self.seq
        if self.server is not None:
            for ident in idents:
                self.server.sync(ident)  # watched for ``LIVE`` seconds more (law 18)
        return events, f"{self.instance}.{seq}.{named}"

    def _read(self, cursor: Any, named: str) -> int | None:
        """The sequence number a cursor of this watcher names, given for the same subjects (``named``); None for any
        other: one of another watcher, one ahead of this one, one for other subjects, or no cursor."""
        instance, _, rest = str(cursor or "").partition(".")
        seq, _, subjects = rest.partition(".")
        if instance != self.instance or subjects != named or not seq.isdigit() or int(seq) > self.seq:
            return None
        return int(seq)

    def refresh(self) -> None:
        """Read the engine's facts and the settings again at once: this engine changed one (a settings change, an
        update asked for). Takes no lock a stream's read waits on."""
        self.refreshing = True
        self.poke()

    def refresh_home(self) -> None:
        """Read every place of the home watched again at once: this engine changed what one shows (a star, an open, a
        picture, a project opened or forgotten). Takes no lock a stream's read waits on."""
        self.homing = True
        self.poke()

    def poke(self) -> None:
        """Wake the watcher's thread at once: something it watches may have changed."""
        with self.wake:
            self.woken = True
            self.wake.notify_all()

    def close(self) -> None:
        """The watcher ended (its engine stopping): every stream ends."""
        with self.published:
            self.closed = True
            self.published.notify_all()
        self.poke()

    # --- under the lock: interest, events ----------------------------------------------------------

    def _take(self, app: Any, documents, places, *, refs: int = 0, until: float = 0.0):
        """What a subscription or a read names, taken: each tracked from now on (its state found by a look after),
        and the thread started. The app's, the documents' and the places' records."""
        key = id(app)
        held = self.apps.get(key)
        if held is None:
            held = self.apps[key] = _App(app)
        held.refs += refs
        held.until = max(held.until, until)
        taken = []
        for ident, path, kind in documents:
            document = self.documents.get(ident)
            if document is None:
                document = self.documents[ident] = _Document(ident, path, kind)
            elif document.path is None and path is not None:  # an id that named nothing names a file now
                document.path, document.kind, document.looked = path, kind, (path,)
            document.refs += refs
            document.until = max(document.until, until)
            taken.append(document)
        found = []
        for place in places:
            known = self.places.get(place)
            if known is None:
                known = self.places[place] = _Place(place, app)
            known.refs += refs
            known.until = max(known.until, until)
            found.append(known)
        self._start()
        return held, taken, found

    def _let_go(self, app: Any, documents, places) -> None:
        """A subscription closed: what it named is no longer watched for it."""
        held = self.apps.get(id(app))
        if held is not None:
            held.refs -= 1
        for ident, _path, _kind in documents:
            document = self.documents.get(ident)
            if document is not None:
                document.refs -= 1
        for place in places:
            known = self.places.get(place)
            if known is not None:
                known.refs -= 1
        self._expire(time.monotonic())
        self.published.notify_all()

    def _expire(self, now: float) -> None:
        """What nothing names any more, let go of, its events with it."""
        for ident, document in list(self.documents.items()):
            if document.refs <= 0 and document.until <= now:
                del self.documents[ident]
                self.latest.pop(("document", ident), None)
                self.latest.pop(("build", ident), None)
        for place, known in list(self.places.items()):
            if known.refs <= 0 and known.until <= now:
                del self.places[place]
                self.latest.pop(("home", place), None)
        for key, held in list(self.apps.items()):
            if held.refs <= 0 and held.until <= now:
                del self.apps[key]
                for subject in [subject for subject in self.latest if subject[0] in ("engine", "settings", "export")
                                and subject[1] == key]:
                    del self.latest[subject]

    def _publish(self, subject: tuple, event: str, data: dict) -> None:
        self.seq += 1
        self.latest[subject] = (self.seq, event, data)
        self.published.notify_all()

    def _events(self, app: Any, documents, places, exports, cursor: int | None) -> list[tuple[str, dict]]:
        """What a subscriber of ``app`` naming ``documents``, ``places`` and ``exports`` reads (the module): the
        current state of each (``cursor`` None: the engine's facts first, each document and its build where one is
        under way or failed, each place, each export job it names, the settings), else what changed of them since
        ``cursor``. An export job it does not name is never its news: every caller of one router shares its jobs."""
        key = id(app)
        if cursor is None:
            subjects = [("engine", key)]
            for ident in documents:
                subjects.append(("document", ident))
                build = self.latest.get(("build", ident))
                if build is not None and build[2]["state"] != "idle":
                    subjects.append(("build", ident))
            subjects += [("home", place) for place in places]
            subjects += [("export", key, ident) for ident in exports]
            subjects.append(("settings", key))
            return [(self.latest[subject][1], self.latest[subject][2]) for subject in subjects if subject in self.latest]
        named = {("engine", key), ("settings", key), *(("document", ident) for ident in documents),
                 *(("build", ident) for ident in documents), *(("home", place) for place in places),
                 *(("export", key, ident) for ident in exports)}
        changed = sorted((seq, event, data) for subject, (seq, event, data) in self.latest.items()
                         if seq > cursor and subject in named)
        return [(event, data) for _seq, event, data in changed]

    # --- a look, with no lock held, and what it found published ------------------------------------

    def _look(self, held: _App | None, documents, places, *, facts: bool = True, states=None, roots=()) -> _Looked:
        """One look at what was taken, with no lock held: each document listed (``document_files.listing``) and its
        build as the engine has it, each place's read (``home.read``), the app's facts and settings (``facts``) and its
        export jobs, the paths of ``states`` stated and each of ``roots`` asked whether it is a folder. In an empty context, whoever asks (a caller's read,
        ``since``): what it finds is every subscriber's, never one caller's (``http_app.Caller``)."""
        return contextvars.Context().run(self._looking, held, documents, places, facts, states, roots)

    def _looking(self, held: _App | None, documents, places, facts: bool, states, roots) -> _Looked:
        looked = _Looked(time.monotonic())
        for path in states or ():
            looked.states[path] = look(path)
        for path in roots:
            looked.roots[path] = os.path.isdir(path)
        for document in documents:
            found, paths = _listed(document.ident, document.path, document.kind)
            looked.documents.append((document, found, paths))
            if self.server is not None and document.path is not None:
                looked.builds.append((document, self.server.build_of(document.ident)))
        for place in places:
            try:
                looked.places.append((place, read(place.app, place.place)))
            except Exception:  # noqa: BLE001 - a place that does not read is read again, and never stops the thread
                looked.places.append((place, None))
        if held is not None:
            if facts:
                looked.facts.append((held, _read(held.app.engine_facts), _read(held.app.settings)))
        return looked

    def _apply(self, looked: _Looked) -> None:
        """What a look found published (under the lock): each subject whose state differs from what its last event
        said, where it is still watched and no later look of it was published first. A place whose read failed keeps
        what it last said and what it is looked at by, and is read again at the next look."""
        started = looked.started
        self.stamps.update(looked.states)
        self.there.update(looked.roots)
        for document, found, paths in looked.documents:
            if self.documents.get(document.ident) is not document or started < document.seen:
                continue
            document.seen, document.looked = started, paths
            if found != document.said:
                document.said = found
                self._publish(("document", document.ident), "document", found)
        for document, build in looked.builds:
            if self.documents.get(document.ident) is not document or build["progress"] <= document.count:
                continue
            document.count = build["progress"]
            state = "building" if build["building"] else "failed" if build["failed"] else "idle"
            self._publish(("build", document.ident), "build", {"id": document.ident, "state": state,
                                                               "progress": build["building"], "failure": build["failed"]})
        for place, found in looked.places:
            if self.places.get(place.place) is not place or started < place.seen:
                continue
            place.seen, place.failed = started, found is None
            if found is None:
                revision = None if place.revision == () else place.revision
            else:
                revision = None if found.answer is None else found.answer["revision"]
                place.fixed, place.rows = found.fixed, tuple(path for path, _ in found.rows)
                place.roots = frozenset(path for path, _ in found.roots)
                place.watched = frozenset((*place.fixed, *place.rows))
                # The rows' files and the projects' folders as the read found them: a later look compares with these.
                self.stamps.update(found.rows)
                self.there.update(found.roots)
            if revision != place.revision:
                place.revision = revision
                self._publish(("home", place.place), "home", {"place": place.place, "revision": revision})
        for held, engine, settings in looked.facts:
            key = id(held.app)
            if self.apps.get(key) is not held or started < held.seen:
                continue
            held.seen = held.at = started
            if engine is not None and engine != held.engine:
                held.engine = engine
                self._publish(("engine", key), "engine", engine)
            if settings is not None and settings != held.settings:
                held.settings = settings
                self._publish(("settings", key), "settings", settings)
        for held, found in looked.exports:
            key = id(held.app)
            if self.apps.get(key) is not held:
                continue
            for ident, (sequence, public) in found.items():
                if held.sequences.get(ident, -1) < sequence:
                    held.sequences[ident] = sequence
                    self._publish(("export", key, ident), "export", public)
            for ident in [ident for ident in held.sequences if ident not in found]:
                # A job the app let go of (fetched, expired, past its history): its last event is no longer read.
                del held.sequences[ident]
                self.latest.pop(("export", key, ident), None)

    # --- the thread ----------------------------------------------------------------------------------

    def _start(self) -> None:
        if self.thread is None and not self.closed:
            self.thread = start_shared(self._run, name="cad-viewer-watcher")

    def _generation(self) -> int:
        """The engine's count of its changes (``serve.Server.generation``), which a build's every frame moves."""
        return self.server.generation if self.server is not None else 0

    def _run(self) -> None:
        generation = self._generation()
        while True:
            with self.wake:
                self.wake.wait_for(lambda: self.woken or self._generation() != generation or self.stopping.is_set(),
                                   LOOK)
                self.woken = False
                generation = self._generation()
            if self.stopping.is_set():
                self.close()
            with self.lock:
                if self.closed or not (self.documents or self.places or self.apps):
                    self.thread = None
                    return
                now = time.monotonic()
                self._expire(now)
                states = None
                if now - self.looked_at >= LOOK:  # the paths stated twice a second, however often it wakes
                    self.looked_at = now
                    states = {path for document in self.documents.values() for path in document.looked}
                    wanted = states.union(*(known.watched for known in self.places.values()))
                    for path in [path for path in self.stamps if path not in wanted]:
                        del self.stamps[path]
                    for known in self.places.values():  # a place's records, and the next of its rows' files
                        states.update(known.fixed, known.window())
                    before = {path: self.stamps[path] for path in states if path in self.stamps}
                    roots = frozenset().union(*(known.roots for known in self.places.values()))
                    for path in [path for path in self.there if path not in roots]:
                        del self.there[path]
                    there = dict(self.there)
                refreshing, self.refreshing = self.refreshing, False
                homing, self.homing = self.homing, False
                written = notes_written()
                if written != self.written:  # a note said something new: a count, a picture
                    self.written, homing = written, True
                documents, places = list(self.documents.values()), list(self.places.values())
                apps = [(held, refreshing or now - held.at >= FACTS) for held in self.apps.values()]
            looked = self._look(None, [], [], states=states, roots=roots if states is not None else ())
            documents_again, places_again = [], places if homing else [known for known in places if known.failed]
            if states is not None:
                wall = time.time_ns()
                moved = {path for path, state in looked.states.items()
                         if path not in before or before[path] != state or _racy(state, wall)}
                came = {path for path, found in looked.roots.items() if there.get(path) is not found}
                documents_again = [document for document in documents if moved.intersection(document.looked)]
                if not homing:
                    places_again = [known for known in places if known.failed or not moved.isdisjoint(known.watched)
                                    or not came.isdisjoint(known.roots)]
            if documents_again or places_again:
                again = self._look(None, documents_again, places_again)
                looked.documents, looked.places = again.documents, again.places
            looked.builds = [(document, self.server.build_of(document.ident)) for document in documents
                             if document.path is not None] if self.server is not None else []
            for held, due in apps:
                found = self._look(held, [], [], facts=due)
                looked.facts += found.facts
                looked.exports += found.exports
            with self.lock:
                self._apply(looked)


def _read(answer) -> Any:
    """What ``answer()`` reads (a record of the engine's or the person's), None for one that does not read."""
    try:
        return answer()
    except Exception:  # noqa: BLE001 - a record that does not read says nothing new
        return None


def _listed(ident: str, path: str | None, kind: str | None) -> tuple[dict, tuple[str, ...]]:
    """A document's ``document`` event as its files are now -- its files and their version (and its type's facts),
    or ``gone`` -- and the paths its listing depends on (its own path while it is gone, so it is looked for again)."""
    try:
        found = listing(path, kind) if path is not None and kind is not None else None
    except Exception:  # noqa: BLE001 - a listing that fails says the document is not there, never stops the thread
        found = None
    if found is None:
        return {"id": ident, "gone": True}, (path,) if path else ()
    said = {"id": ident, "version": found.version, "files": entries(found)}
    if found.facts:
        said["facts"] = found.facts
    return said, found.looked


class Subscription:
    """One stream's subscription (``Watcher.subscribe``), a context: what it names is watched from its start to its
    end, and the engine counts each document watched (``serve.Server.watch``). Its first state is a look of its own."""

    def __init__(self, watcher: Watcher, app: Any, documents: list, places: list, exports: list, page: bool) -> None:
        self.watcher, self.app, self.documents, self.places, self.page = watcher, app, documents, places, page
        self.exports = exports
        self.idents = [ident for ident, _path, _kind in documents]

    def __enter__(self) -> "Subscription":
        watcher = self.watcher
        with watcher.lock:
            held, taken, found = watcher._take(self.app, self.documents, self.places, refs=1)
        looked = watcher._look(held, taken, found)
        with watcher.lock:
            watcher._apply(looked)
        if watcher.server is not None:
            for ident in self.idents:
                watcher.server.watch(ident, self.page)
        if self.page:
            with watcher.lock:
                watcher.pages += 1
        return self

    def __exit__(self, *_exc: Any) -> None:
        watcher = self.watcher
        if self.page:
            with watcher.lock:
                watcher.pages -= 1
        if watcher.server is not None:
            for ident in self.idents:
                watcher.server.unwatch(ident, self.page)
        with watcher.lock:
            watcher._let_go(self.app, self.documents, self.places)

    def since(self, cursor: int | None) -> tuple[list[tuple[str, dict]], int]:
        """Its events (``Watcher._events``) and the sequence number to read from next."""
        watcher = self.watcher
        with watcher.lock:
            return watcher._events(self.app, self.idents, self.places, self.exports, cursor), watcher.seq

    def wait(self, cursor: int, timeout: float) -> bool:
        """Wait up to ``timeout`` seconds for an event after ``cursor``; False once the watcher has ended."""
        watcher = self.watcher
        with watcher.published:
            watcher.published.wait_for(lambda: watcher.closed or watcher.seq > cursor, timeout)
            return not watcher.closed
