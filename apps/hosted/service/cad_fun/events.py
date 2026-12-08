"""What changed of what a reader names: an account's events, read from its change feed (``storage``) as the local
service reads its own from its watcher (``cad/_viewer/watcher.py``).

``since(app, account, origin, names, cursor)`` is the one reading, the local ``events_since``: what the documents
and the places of the home that ``names`` holds are now, or what changed of them since ``cursor``, as ``{"events":
[{"event", "data"}], "cursor", "refused"?}``. The event socket answers a watch with it (``event_socket.py``), and a
caller that holds no socket reads the same events by calling it again with the cursor it was given.

**The events** are the local ones, with their data:

* ``engine``: the service's facts, ``{"instance", "identityToken", "release", "update", "notices"}``, what
  ``GET /api/server`` says of them (``HostedApp.server_read``);
* ``document``: ``{"id", "version", "files", "facts"?}``, the read's (``app.read``), or ``{"id", "gone": true}`` for a
  document a change names that is not the account's any more;
* ``home``: ``{"place", "revision"}``, the ``revision`` the home's read of the place answers now to who asks at
  ``origin`` (a row names its document by its link, so the revision is the address's), null for a place that names
  nothing (a project: the hosted service has none).

The local service's ``settings`` event has no source here (the service keeps no settings) and is never said.

**What is named** (``Names.of``) is checked as the local service checks it: an id that is no document id and a
place that is none are left out and said in ``refused``, ``{"kind": "document" | "place" | "export", "name",
"error"}``, and the rest stand; so is every export job (the service runs none), and, by ``since``, a document that is
not there or is another account's, in the same words for both (a preview's id, which the local service watches,
among them: the hosted service builds no previews). One limit is this service's own: a reader names at most ``MOST``
documents, and each one more is refused the same way (every document named is read for every answer, since whose
it is must be known).

**A cursor** is opaque and this service's own: ``<feed>.<number>.<names>``, the account's feed and the service's
code together (the feed's ``epoch`` and the facts' ``instance``, digested: a deployment's new code says its facts
again), the feed's number it read up to, and a digest of what was named. One of another feed or deployment, one
given for other names, one ahead of the feed, one whose changes the feed no longer keeps whole (``FEED_DAYS``), or
one more than ``BEHIND`` changes behind reads as none: the current state of all it names, the service's facts first,
then each document, each place. One this service gave for the same names is answered with the subjects that changed
since, each once at its latest state, in the order they last changed.

The number a cursor says is read before the state it comes with, so a change made in between is said again by the
next read, never missed.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Iterable

from cad._engine.ids import is_id
from cad._viewer.home import parse_place
from cad._viewer.http_app import ApiError

from .storage import item, plain
from .who import Asker

__all__ = ["BEHIND", "ENGINE", "MOST", "Names", "Reader", "cursor_of", "since"]

# The service's facts an ``engine`` event says: ``GET /api/server``'s, less what is the page's to ask once.
ENGINE = ("instance", "identityToken", "release", "update", "notices")
# How many changes behind the feed a cursor may be and still be answered with what changed: past it, the current
# state of what it names is fewer reads than the changes.
BEHIND = 1000
# The most documents one reader names: a page watches the few it shows, and each is read for every answer. The home
# lists as many rows at most (``cad._viewer.home.LIMIT``).
MOST = 200
# How many documents DynamoDB reads in one call (``BatchGetItem``).
_TOGETHER = 100
# A preview's own part of its id, ``<id>~preview-<token>``: the local service watches one, and this one builds none.
_PREVIEW_TOKEN = re.compile(r"preview-[0-9a-f]{16}")


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


def absent(ident: str) -> dict[str, Any]:
    """The refusal of a document that is not there or is another account's: the same for both."""
    return {"kind": "document", "name": ident, "error": f"no document {ident} is here"}


@dataclass(frozen=True)
class Names:
    """What a reader names, checked (the module): the ``documents`` whose ids are ids (a preview's among them) and the
    ``places`` that are places, each once in the order given, and what was ``refused``."""

    documents: tuple[str, ...]
    places: tuple[str, ...]
    refused: tuple[dict[str, Any], ...] = ()

    @classmethod
    def of(cls, documents: Iterable[Any], places: Iterable[Any], exports: Iterable[Any] = ()) -> "Names":
        refused: list[dict[str, Any]] = []
        idents = []
        for ident in dict.fromkeys(documents):
            base, mark, token = str(ident).partition("~")
            if not is_id(base) or (mark and not _PREVIEW_TOKEN.fullmatch(token)):
                refused.append({"kind": "document", "name": ident,
                                "error": f"{ident!r} is not a document id, nor a preview's (<id>~preview-<token>)"})
            elif len(idents) == MOST:
                refused.append({"kind": "document", "name": ident,
                                "error": f"one reader names at most {MOST} documents: {ident} is one more"})
            else:  # a preview's id among them: no document of this service's, which ``since`` says as it reads it
                idents.append(ident)
        checked = []
        for place in dict.fromkeys(places):
            try:
                parse_place(place)
            except ValueError as error:
                refused.append({"kind": "place", "name": place, "error": str(error)})
                continue
            checked.append(place)
        for job in dict.fromkeys(exports):
            refused.append({"kind": "export", "name": job, "error": f"{job!r} is no export job of this service's"})
        return cls(tuple(idents), tuple(checked), tuple(refused))

    @property
    def named(self) -> str:
        """What is named, as a cursor names it."""
        return _digest([sorted(self.documents), sorted(self.places)])


def cursor_of(instance: str, feed: dict[str, Any], named: str, seq: int | None = None) -> str:
    """The cursor of ``feed`` (``Store.feed``'s ``{"epoch", "seq"}``) at number ``seq`` (the feed's own where none
    is given), for what ``named`` digests, as the deployment ``instance`` gives it."""
    return f"{_digest([feed.get('epoch'), instance])}.{feed['seq'] if seq is None else seq}.{named}"


class Reader:
    """One reading of an account's state for its events: each document and each place read once, however many
    readers of the account name it (``app`` the route table, whose reads the events' data are)."""

    def __init__(self, app: Any, account: str) -> None:
        self.app, self.account = app, account
        self._records: dict[str, dict[str, Any] | None] = {}
        self._revisions: dict[tuple[str, str], str | None] = {}

    def _mine(self, found: dict[str, Any] | None) -> dict[str, Any] | None:
        return found if found is not None and found.get("account") == self.account else None

    def record(self, ident: str) -> dict[str, Any] | None:
        """The account's document ``ident`` as it is now; None for one that is not there or is another account's."""
        if ident not in self._records:
            self._records[ident] = self._mine(self.app.store.document(ident))
        return self._records[ident]

    def fetch(self, idents: Iterable[str]) -> None:
        """Read the documents ``idents`` now, together (``_TOGETHER`` a call), so each ``record`` of them is read."""
        store = self.app.store
        table = store.tables.documents
        wanted = [ident for ident in dict.fromkeys(idents) if ident not in self._records]
        for ident in wanted:
            self._records[ident] = None
        wanted = [ident for ident in wanted if is_id(ident)]
        for start in range(0, len(wanted), _TOGETHER):
            keys = [item({"id": ident}) for ident in wanted[start:start + _TOGETHER]]
            while keys:  # what one call did not read (an answer is of at most 16 MB) is asked again
                page = store.dynamodb.batch_get_item(RequestItems={table: {"Keys": keys, "ConsistentRead": True}})
                for each in (page.get("Responses") or {}).get(table, []):
                    found = plain(each) or {}
                    self._records[found["id"]] = self._mine(found)
                keys = ((page.get("UnprocessedKeys") or {}).get(table) or {}).get("Keys") or []

    def engine(self) -> dict[str, Any]:
        facts = self.app.server_read()
        return {"event": "engine", "data": {key: facts[key] for key in ENGINE}}

    def document(self, ident: str) -> dict[str, Any]:
        record = self.record(ident)
        if record is None:
            return {"event": "document", "data": {"id": ident, "gone": True}}
        data = {"id": record["id"], "version": record["version"],
                "files": [{"name": each["name"], "size": each["size"], "version": each["version"]}
                          for each in record["files"]]}
        if record.get("facts"):
            data["facts"] = record["facts"]
        return {"event": "document", "data": data}

    def home(self, place: str, origin: str) -> dict[str, Any]:
        key = (place, origin)
        if key not in self._revisions:
            try:
                read = self.app.home_read(Asker(self.account, "events"), place, "", origin)
                self._revisions[key] = read["revision"]
            except ApiError:  # a place that names nothing
                self._revisions[key] = None
        return {"event": "home", "data": {"place": place, "revision": self._revisions[key]}}

    def now(self, origin: str, documents: Iterable[str], places: Iterable[str]) -> list[dict[str, Any]]:
        """What each thing named is now: the service's facts first, then each document, each place."""
        return [self.engine(), *(self.document(ident) for ident in documents),
                *(self.home(place, origin) for place in places)]

    def changed(self, origin: str, documents: Iterable[str], places: Iterable[str],
                changes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """What ``changes`` (the feed's, any order) changed of what is named: each subject once, as it is now, in the
        order they last changed (a change's document before the places it moved)."""
        documents, places = set(documents), set(places)
        last: dict[tuple[int, str], int] = {}
        for change in changes:
            if change.get("document") in documents:
                subject = (0, change["document"])
                last[subject] = max(last.get(subject, 0), change["seq"])
            for place in change.get("places") or ():
                if place in places:
                    last[(1, place)] = max(last.get((1, place), 0), change["seq"])
        ordered = sorted(last, key=lambda subject: (last[subject], subject))
        return [self.home(name, origin) if kind else self.document(name) for kind, name in ordered]


def _after(app: Any, account: str, feed: dict[str, Any], cursor: Any, named: str) -> list[dict[str, Any]] | None:
    """The account's changes after ``cursor``, where it is one this service gave for what ``named`` digests and the
    feed keeps every change since; None for any other (the module's **A cursor**)."""
    head, _, rest = str(cursor or "").partition(".")
    number, _, subjects = rest.partition(".")
    if head != cursor_of(app.facts.instance, feed, named).partition(".")[0] or subjects != named:
        return None
    if not (number.isascii() and number.isdigit()):
        return None
    after, seq = int(number), feed["seq"]
    if after > seq or seq - after > BEHIND:
        return None
    if after == seq:
        return []
    found = app.store.changes(account, after)
    now = app.store.clock()
    kept = [change["seq"] for change in found if change["seq"] <= seq and change.get("expires", now + 1) > now]
    if kept != list(range(after + 1, seq + 1)):
        return None
    return found


def since(app: Any, account: str, origin: str, names: Names, cursor: Any, *,
          feed: dict[str, Any] | None = None) -> dict[str, Any]:
    """The events of what ``names`` holds, for ``account`` asking at ``origin`` (the module): what each is now
    (``cursor`` none, or one that reads as none), else what changed of them since ``cursor``; the cursor to give next;
    and what was refused, where anything was. ``feed``: the account's feed (``Store.feed``) where the caller read it
    already, before anything it did that this read must follow."""
    feed = feed if feed is not None else app.store.feed(account)
    reader = Reader(app, account)
    reader.fetch(names.documents)
    documents = [ident for ident in names.documents if reader.record(ident) is not None]
    # Said in the local order: the documents refused, then the places, then the exports.
    refused = sorted([*names.refused, *(absent(ident) for ident in names.documents if ident not in documents)],
                     key=lambda each: ("document", "place", "export").index(each["kind"]))
    changes = _after(app, account, feed, cursor, names.named)
    if changes is None:
        events = reader.now(origin, documents, names.places)
    else:
        events = reader.changed(origin, documents, names.places, changes)
    answer: dict[str, Any] = {"events": events, "cursor": cursor_of(app.facts.instance, feed, names.named)}
    if refused:
        answer["refused"] = refused
    return answer
