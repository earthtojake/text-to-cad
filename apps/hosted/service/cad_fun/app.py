"""The hosted service: the API (``cad.hosted``'s ``service``: one route table, its handlers written once), answered
from an account's documents by this service's backend (``backend.Backend``), and the page's addresses.

``HostedApp.handle(request, response)`` takes the local service's own ``Request`` and writes one answer through its
own ``Response`` (``cad/_viewer/response.py``), so an answer's headers are the local one's: what is the same is cad's
code, imported, and only what the backend is differs. What the routes answer here:

* ``GET /api/server``: who this service is and the features it has (``features``): ``account``, with the
  addresses its page reaches the account at, and ``tasks`` where its functions are deployed; none of a
  computer's, as no computer of the asker's is here;
* ``GET /api/home?place=&q=``: the home's read of a place, the account's documents as its rows, each with its
  picture's token and its count of parts where the service has drawn it (``pieces.said``); ``POST /api/home``: a
  change to what it shows, checked and answered ``{"row"}`` by the API's one handler (``star``, ``unstar``;
  ``opened``, a page shows the document: its picture started where none is, ``pieces.shown``; ``picture``, a
  page's own picture, which no kind this service keeps has);
* ``GET`` and ``PUT /api/settings``: the account's settings, the local wire (``preferences.py``);
* ``POST /api/uploads``: links to PUT the bytes of files the account does not hold yet (``documents.py``);
* ``POST /api/documents``: a commit, the next version of the account's document of a name, or a new one
  (``documents.py``), answered with its read and its ``link``;
* ``GET /api/documents/<id>``: the document's read, the local shape with no ``local`` (no computer knows it);
  ``DELETE``: the document gone;
* ``GET /api/documents/<id>/file?name=``: its file, answered by a short-lived link to the bytes (``307``): a
  function's answer is at most about 6 MB, and its bytes are named by their digest, so the link names the version;
* ``POST /api/documents/<id>/share`` ``{"shared"}``: whether anyone with its link reads it;
* ``GET /api/documents/<id>/thumbnail``: the picture the ``read`` function drew of its file as it is now
  (``pieces.Pieces.picture``); ``POST .../preview``: checked as the API checks one, then refused as a model no
  live worker holds is (409, ``code`` ``no_worker``): this backend builds no previews;
* ``GET /api/documents/<id>/export?format=&version=``: the document written as another file, a computer's answer
  (the ``x-cad-viewer`` header, else 403), its bytes by a link (``pieces.py``);
* ``GET /api/derived?kind=&id=&doc=&version=``: the pieces a page draws the document from, a computer's answer,
  made by the ``read`` function and kept in the bucket (``pieces.py``);
* ``GET /api/events``: the local 426, to someone it knows: the event socket is a WebSocket API's
  (``event_socket.py``), and this function upgrades nothing;
* ``GET /home`` and ``GET /p/<id>``: the page (``page.py``), the viewer's ``index.html`` from the static site with
  ``<base href="/">``, as the local service serves it, under the page's own security headers: the account's home for a
  browser signed in (one signed in to none is sent to sign in, and back); a document's page for its owner, and for
  anyone where it is shared; anything else one "nothing is here" page, the same for every id;
* ``/api/tasks``: a build of a model and the command's verbs on a document, each a task (``tasks``).

A route of what a deployment has none of -- a computer's own actions, its apps, projects -- is refused as the API
refuses any route of a feature its backend lacks (``service.absent``); anything else is the API's 404. Every route but ``/api/server`` and the page asks who is asking (``who.Who``): 401 for no one, 403 for a
suspended account or a credential without the scope the request needs (``cad:read`` to read, ``cad:build`` to change
something), and a document of another account is a 404, as one that is not there. Sign-in's routes
(``auth.routes.Auth``, given as ``auth``) are answered before any of these.

**A shared document** is read by anyone with its link, as it is now (``VISITOR``): its read (without what only its
owner reads, ``OWNER_ONLY``), its files and its source, its thumbnail's answer; with no credential, or with another
account's. Nothing else of its account answers a visitor: not the home, no other document, no change, no event socket.
A document that is not shared, or whose account is suspended, is to a visitor as before: 401 with no credential, 404
with another account's. A document an operator took down is shared no more (``moderation.py``): its owner reads it as
before, its row and its read saying so (``takenDown``: the reason and when), and sharing it, or a document with any of
its files' bytes, is refused (403, ``code`` ``taken_down``).

**Limits** (``limits.py``, where given): an account's requests counted a minute, here and at its MCP server; a
visitor's of a shared document by their address; each past its limit answered 429 with ``Retry-After``. ``/report``
(``reports.py``, where given) is answered before every other route: anyone's, with no credential.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from cad.hosted import (Held, Listed, PAGE_PREFIX, document_page, home, ids, kinds, parameters_served, service, wire,
                        with_page_base)

from . import documents, page, pieces, tasks
from .backend import Backend
from .auth.basics import origin_of, signing_in
from .limits import Limits
from .mcp import McpServer
from .moderation import Withheld
from .preferences import Preferences
from .storage import Conflict, Missing, OverBudget, Store, TooLarge
from .views import Views
from .who import Asker, Who

__all__ = ["Facts", "HostedApp", "OWNER_ONLY", "VISITOR"]

# What a visitor of a shared document reaches (the module), by method and path, and what of its read only its owner
# reads. Everything else answers a visitor as a document that is not shared.
VISITOR = (("GET", "/p/<id>"), ("GET", "/api/server"), ("GET", "/api/documents/<id>"),
           ("GET", "/api/documents/<id>/file"), ("GET", "/api/documents/<id>/thumbnail"),
           ("GET", "/api/documents/<id>/export"), ("GET", "/api/derived"))
OWNER_ONLY = ("location", "shared", "link", "takenDown")
_SHARE_SHAPE = "a share is {\"shared\": true or false}"


@dataclass(frozen=True)
class Facts:
    """Who this service is, as a deployment says it: ``instance`` (a page that sees another reloads: one deployment's,
    the same in every function instance), ``identity`` (its code's) and the ``release`` of cad it answers as."""

    instance: str
    identity: str
    release: str


class HostedApp:
    """The service (the module) over an account's documents (``store``), asking ``who`` who is asking."""

    def __init__(self, store: Store, who: Who, facts: Facts, auth: Any = None, views: Views | None = None,
                 work: tasks.Tasks | None = None, limits: Limits | None = None, reports: Any = None,
                 api: str = "") -> None:
        self.store, self.who, self.facts, self.auth = store, who, facts, auth
        self.limits, self.reports = limits, reports
        # The base of the project's API a person's feedback is sent to (its ``/feedback``): the stage's own, as its
        # stack names it (``API_URL``). None named, or one that is not http(s), the service offers no feedback
        # (``backend.Feedback``): it never sends a stage's reports to another stage's API.
        self.api = api.rstrip("/") if api.startswith(("https://", "http://")) else ""
        if auth is not None and limits is not None:
            auth.limits = limits
        # The task mechanism (``tasks.py``), where the deployment has the CAD functions: /api/tasks and the MCP
        # server's CAD tools are both its callers; a wait of either is held to the limits' count of waits.
        self.tasks = work
        if work is not None:  # every commit starts what its document's page draws (``pieces``)
            store.committed = lambda record: pieces.committed(work, record)
        if work is not None and limits is not None:
            work.holds = limits.wait
        self.preferences = Preferences(store, lambda: self.facts.release)
        # Where an object of the bucket a route answers by a link (a document's file, an export) is answered with
        # its bytes instead: the CAD app's page's reads (``tunnel.py``), ``inline(key, content_type, version)``, the
        # bytes to send (``backend.Bytes``).
        self.inline: Any = None
        # Whose page the requests are: the viewer's (``viewer``), or the CAD app's (``app``, through ``tunnel.py``),
        # which a person's feedback names as its ``source`` (``backend.Feedback.context``).
        self.page_of = "viewer"
        # The MCP server at /mcp (``mcp.py``), where there is a views table: sign-in hands it its callers.
        self.mcp = McpServer(self, views, secret=auth.origin_secret if auth is not None else None) \
            if views is not None else None
        if self.mcp is not None and auth is not None:
            auth.serve_mcp = self._metered(self.mcp.serve)
        # The API, answered over this service's backend.
        self.backend = Backend(self)
        self.service = service.Service(self.backend)

    def handle(self, request, response) -> None:
        """Answer one request, exactly once: the report form first (``reports.py``), then sign-in's routes
        (``auth.routes.Auth``), then the API's or the page's (``service.Service.handle``)."""
        self.service.handle(request, response)

    def over(self, **own: Any) -> "HostedApp":
        """This app with some of what it holds another's (``own``: who asks, the limits, how bytes are answered),
        and a backend and a service of its own over them: what the CAD app's page is answered by
        (``tunnel.py``)."""
        other = copy.copy(self)
        vars(other).update(own)
        other.backend = Backend(other)
        other.service = service.Service(other.backend)
        return other

    def pages(self, request, response) -> None:
        """An address outside the API: a document's page, the home's; anything else is no route."""
        path = request.path
        if path.startswith(PAGE_PREFIX) and path != PAGE_PREFIX and "/" not in path[len(PAGE_PREFIX):]:
            if request.method != "GET":
                raise wire.ApiError.method(request.method, path, ("GET",))
            return self._document_page(request, response, path[len(PAGE_PREFIX):])
        if path == page.HOME:
            if request.method != "GET":
                raise wire.ApiError.method(request.method, path, ("GET",))
            return self._home_page(request, response)
        raise wire.ApiError(404, f"no route {request.method} {path}", service.ROUTES_HINT)

    def _asker(self, request, scope: str | None = None) -> Asker:
        """Who asks, with the scope the request needs: ``scope`` where the route says it (a task's), else
        ``cad:build`` to change something and ``cad:read`` to read. 401 for no one; 403 for a suspended account, and
        for a credential without that scope."""
        return self._checked(request, self.who.ask(request), scope)

    def _checked(self, request, asker: Asker | None, scope: str | None = None) -> Asker:
        """``_asker``'s gates, of the asker found already, and the account's requests counted: 429 past its
        limit."""
        if asker is None:
            name, login = signing_in(origin_of(request))
            raise wire.ApiError(401, f"{request.path} is an account's: no credential came with the request",
                           f"sign in to {name} first: {login}, or a token in CAD_TOKEN (Authorization: Bearer "
                           "<token>)", [("www-authenticate", "Bearer")])
        if asker.suspended is not None:
            raise wire.ApiError(403, asker.suspended, "write to the address the line names")
        scope = scope or ("cad:build" if request.method in wire.CHANGING_METHODS else "cad:read")
        if scope not in asker.scopes:
            raise wire.ApiError(403, f"this needs the {scope} scope, which this credential does not carry",
                           f"sign in again asking for {scope}, or use a token made with it")
        wait = self.limits.account(asker.account) if self.limits is not None else None
        if wait is not None:
            raise _too_many(wait, "this account")
        return asker

    def _visited(self, request) -> None:
        """A visitor's read of a shared document counted by their address: 429 past its limit."""
        wait = self.limits.visitor(request) if self.limits is not None else None
        if wait is not None:
            raise _too_many(wait, "this address")

    def _metered(self, serve):
        """The MCP server's ``serve``, the account's calls counted with its other requests: 429 past the limit."""

        def metered(request, response, asker, challenge) -> None:
            wait = self.limits.account(asker.account) if self.limits is not None else None
            if wait is not None:
                return _too_many(wait, "this account").send(response)
            serve(request, response, asker, challenge)

        return metered

    def renewal(self, request, headers: dict[str, str], cookies: list[str]) -> str | None:
        """The cookie that renews the browser's session with this answer, where it was due (``auth``)."""
        return self.auth.renewal(request, headers, cookies) if self.auth is not None else None

    # --- who this service is -----------------------------------------------------------------------------------

    def server_read(self, request: Any = None) -> dict[str, Any]:
        """``GET /api/server``, as the API answers it (``Service.server``) over this service's backend, for whoever
        sent ``request``: no update (null) and no notices; no ``platform`` (null): the system it runs on is no
        computer of the asker's."""
        return self.service.server(request)

    # --- the home ----------------------------------------------------------------------------------------------

    def home_read(self, asker: Asker, place: Any, q: str, origin: str) -> dict[str, Any]:
        """``GET /api/home?place=<place>[&q=<words>]``: the local read's shape. ``recents`` and ``starred`` are the
        account's documents (starred first in Recents, then the last changed), each row's ``path`` its link; there
        are no projects, so ``projects`` lists none and a project's place names nothing (404)."""
        if not place:
            raise ValueError("the home is read a place at a time: ?place=recents, starred, projects or project/<id>[/<path>]")
        what, project, _parts, words = home.asked(place, q)
        if what == "project":
            raise wire.ApiError(404, f"no project {project}", "GET /api/home?place=projects lists the projects")
        rows: list[dict[str, Any]] = []
        truncated = False
        if what in ("recents", "starred"):
            found, truncated = self.store.documents(asker.account, home.LIMIT)
            needles = words.casefold().split()
            for record in found:
                listed = row(record, origin)
                if (what == "recents" or listed["starred"]) and home.holds_words(needles, listed["name"], listed["path"],
                                                                            listed["location"] or ""):
                    rows.append(listed)
            rows.sort(key=lambda listed: (what == "recents" and not listed["starred"], -listed["updated"]))
        return home.answered(place, words, rows, [], [], truncated)

    # --- a document --------------------------------------------------------------------------------------------

    @staticmethod
    def _absent(ident: str) -> wire.ApiError:
        return wire.ApiError(404, f"no document {ident} is here", "check its link, or sign in as the account that holds it")

    def _mine(self, asker: Asker, ident: str) -> dict[str, Any]:
        """``asker``'s document ``ident``; 404 for one that is not there or is another account's."""
        record = self.store.document(ident) if ids.is_id(ident) else None
        if record is None or record.get("account") != asker.account:
            raise self._absent(ident)
        return record

    def _readable(self, request, ident: str) -> tuple[dict[str, Any], bool]:
        """The document ``ident`` as the request reads it, and whether it is its owner's (the module's **A shared
        document**): its owner's with a credential of its account; anyone's where it is shared and its account is not
        suspended; else refused as one that is not there (401 with no credential, 404 with another account's)."""
        asker = self.who.ask(request)
        record = self.store.document(ident) if ids.is_id(ident) else None
        if record is not None and asker is not None and record.get("account") == asker.account:
            self._checked(request, asker)
            return record, True
        if record is not None and self._open_to_all(record):
            self._visited(request)
            return record, False
        self._checked(request, asker)  # 401 for no one, 403 for a suspended account or a scope it lacks
        raise self._absent(ident)

    def _open_to_all(self, record: dict[str, Any]) -> bool:
        """Whether anyone may read ``record`` (a visitor's every path: the routes, the page, a source an agent or a
        task names): it is shared, not taken down (whatever ``shared`` says: a takedown ends the share, and a
        record that says both is refused), and its account is not suspended."""
        return bool(record.get("shared")) and not record.get("taken_down") and not self._suspended(record["account"])

    def _suspended(self, account: str) -> bool:
        """Whether the account's shared documents are refused their visitors: it is suspended, gone, or being
        deleted."""
        accounts = getattr(self.auth, "accounts", None)
        return accounts is not None and accounts.withheld(account)

    def _changed(self, asker: Asker, ident: str, values: dict[str, Any], places: list[str]) -> dict[str, Any]:
        try:
            return self.store.change(asker.account, ident, values, places)
        except LookupError:
            raise self._absent(ident) from None

    def _commit(self, request, response) -> None:
        """``POST /api/documents``: a commit (``documents.py``); 201 with the read of a new document, 200 of the next
        version of one; 409 for bytes the account does not hold (``code`` ``missing``, ``missing`` their digests) and
        for a version that moved (``code`` ``conflict``); 413 past a ceiling."""
        asker = self._asker(request)
        given = documents.checked_commit(wire.body(request, documents.BODY_LIMIT))
        try:
            record = documents.commit(self.store, asker.account, given)
        except Missing as missing:
            raise wire.ApiError(409, f"the account does not hold the bytes of {len(missing.shas)} of these files",
                           "upload them first: POST /api/uploads", code="missing", missing=missing.shas) from None
        except Conflict as conflict:
            raise wire.ApiError(409, str(conflict), "read the document again and commit onto its version",
                           code="conflict") from None
        except OverBudget as over:
            raise wire.ApiError(413, str(over), "delete documents the account no longer needs, then commit it again") \
                from None
        except TooLarge as large:
            raise wire.ApiError(413, str(large), "commit a smaller document") from None
        except Withheld as withheld:
            raise _withheld(withheld) from None
        wire.send_json(response, 201 if record["created"] == record["updated"] else 200,
                  owned_read(record, origin_of(request)))

    def _share(self, request, ident: str) -> dict[str, Any]:
        """``POST /api/documents/<id>/share`` ``{"shared": true|false}``: whether anyone with its link reads it, its
        owner's alone to say; answered with its read."""
        asker = self._asker(request)
        payload = wire.body(request, 4096)
        if type(payload) is not dict or set(payload) != {"shared"} or not isinstance(payload["shared"], bool):
            raise ValueError(_SHARE_SHAPE)
        record = self._mine(asker, ident)
        if bool(record.get("shared")) != payload["shared"]:
            places = ["recents", "starred"] if record.get("starred") else ["recents"]
            try:
                record = self._changed(asker, ident, {"shared": payload["shared"]}, places)
            except Withheld as withheld:
                raise _withheld(withheld) from None
        return owned_read(record, origin_of(request))

    # --- the page ----------------------------------------------------------------------------------------------

    def _home_page(self, request, response) -> None:
        """``GET /home``: the page, for a browser signed in; one signed in to none goes to the site's front page."""
        if self.who.ask(request) is None:
            return page.to_front(response)
        self._page(request, response)

    def _document_page(self, request, response, ident: str) -> None:
        """``GET /p/<id>``: the page, where the request reads the document (``_readable``'s rule: its owner, and anyone
        where it is shared and its account is not suspended); else one page that shows nothing, the same for an id
        that is no document's as for another account's, so it never says a document is there."""
        asker = self.who.ask(request)
        record = self.store.document(ident) if ids.is_id(ident) else None
        mine = record is not None and asker is not None and record.get("account") == asker.account
        if mine or (record is not None and self._open_to_all(record)):
            if not mine and self.limits is not None and self.limits.visitor(request) is not None:
                return response.send_plain(429, "Too many requests from this address: wait a minute.")
            return self._page(request, response)
        page.nothing_here(response, f"{PAGE_PREFIX}{ident}", signed_in=asker is not None)

    def _page(self, request, response) -> None:
        """The viewer's ``index.html`` with ``<base href="/">`` first in its head, as the local service serves it, under
        the page's security headers (``page.headers``); 404 where the static site has none."""
        built = self.store.site_file("index.html")
        if built is None:
            return response.send_plain(404, "Not found: the viewer's page is not deployed here")
        served = with_page_base(built)
        response.send_bytes(200, served, "text/html; charset=utf-8",
                            page.headers(served, origin_of(request), self.store.bucket_origin()))


def _too_many(wait: int, who: str) -> wire.ApiError:
    return wire.ApiError(429, f"too many requests from {who}: wait {wait} seconds", "slow down, then ask again",
                    [("retry-after", str(wait))], code="rate_limited")


def _withheld(withheld: Withheld) -> wire.ApiError:
    return wire.ApiError(403, str(withheld), "keep it unshared, or write to contact@cad.fun", code="taken_down")


def _entries(listed: Any) -> list[dict[str, Any]]:
    return [{"name": each["name"], "size": each["size"], "version": each["version"]} for each in listed or ()]


def held(record: dict[str, Any], owner: bool = True) -> Held:
    """``record`` as the API's handlers hold a document (``Held``): its own file's kind and name, the version that
    file is in, whether whoever asks owns it, and the record its handle."""
    own = record["files"][0]
    return Held(record["id"], kinds.file_kind(own["name"]), PurePosixPath(own["name"]).name, own["version"], owner, record)


def listed(record: dict[str, Any], origin: str | None = None) -> Listed:
    """What a read says of ``record`` (``Listed``): its ``version`` and ``files`` (what its page draws: its own
    first, then its assets), its ``facts`` where it has any, the ``parameters`` it records as the local service
    answers a model no live worker holds (none writable, ``reason`` ``no_worker``), and, of a model sent with its
    source, ``source`` beside them (the same shape: what a clone writes, never a page's to fetch); no ``local``.
    With ``origin``, what its owner alone reads too (``OWNER_ONLY``): the account's name of it (``location``, null
    for one it names none), whether it is ``shared``, its ``link``, ``<origin>/p/<id>``, and where an operator took
    it down, why and when (``takenDown``: ``{"reason", "at"}``)."""
    more: dict[str, Any] = {}
    if record.get("source"):
        more["source"] = _entries(record["source"])
    if origin is not None:
        more.update({"location": record.get("location"), "shared": bool(record.get("shared")),
                     "link": origin + document_page(record["id"])})
        if record.get("taken_down"):
            more["takenDown"] = record["taken_down"]
    parameters = parameters_served(record["parameters"], live=None) if isinstance(record.get("parameters"), list) \
        else None
    return Listed(record["version"], _entries(record["files"]), record.get("facts") or None, parameters, more)


def read(record: dict[str, Any]) -> dict[str, Any]:
    """A document's read as a visitor of a shared document reads it (``wire.read_of``, of ``listed``)."""
    return wire.read_of(held(record, False), listed(record))


def owned_read(record: dict[str, Any], origin: str) -> dict[str, Any]:
    """The read its owner reads (``OWNER_ONLY`` beside ``read``)."""
    return wire.read_of(held(record), listed(record, origin))


def row(record: dict[str, Any], origin: str) -> dict[str, Any]:
    """A document's row of the home, the local row's keys: ``name`` its own file's, ``path`` its link, no project,
    never a folder or gone, its own file's ``version`` and ``size``, ``updated`` when it last changed, its
    ``picture``'s token and its count of ``parts`` where the service has drawn its file as it is now
    (``pieces.said``). Beside them, the account's name of it (``location``: ``parts/arm.xbf``, its folder what
    comes before the last ``/``; null for a document it names none), whether it is ``shared``, and where an operator took
    it down, why and when (``takenDown``)."""
    own = record["files"][0]
    return {"id": record["id"], "kind": record["kind"], "name": record["name"],
            "path": origin + document_page(record["id"]), "project": None, "folder": False, "gone": False,
            "version": own["version"], "size": own["size"], "updated": record["updated"], "opened": None,
            "starred": bool(record.get("starred")), **pieces.said(record),
            "location": record.get("location"), "shared": bool(record.get("shared")),
            **({"takenDown": record["taken_down"]} if record.get("taken_down") else {})}
