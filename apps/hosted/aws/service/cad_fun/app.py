"""The hosted service's routes: the local viewer service's API (``cad/_viewer/http_app.py``), answered from an account's
documents, in the same route-table style, with the same refusals and framing.

``HostedApp.handle(request, response)`` takes the local service's own ``Request`` and writes one answer through its
own ``Response`` (``cad/_viewer/response.py``), so an answer's headers are the local one's: what is the same is cad's
code, imported, and only what the backend is differs. The routes built:

* ``GET /api/server``: who this service is and what it does (``capabilities``): the local service's five keys, each
  false, as no computer of the asker's is here;
* ``GET /api/home?place=&q=``: the home's read of a place, the account's documents as its rows, each with its
  picture's token and its count of parts where the service has drawn it (``pieces.said``); ``POST /api/home``: a
  change to what it shows (``star``, ``unstar``; ``opened``, a page shows the document: its picture started where
  none is, ``pieces.shown``; ``picture``, a page's own picture, which no kind this service keeps has), answered
  ``{"row"}``, as the local service answers it;
* ``GET`` and ``PUT /api/settings``: the account's settings, the local wire (``preferences.py``);
* ``POST /api/uploads``: links to PUT the bytes of files the account does not hold yet (``documents.py``);
* ``POST /api/documents``: a commit, the next version of the account's document of a name, or a new one
  (``documents.py``), answered with its read and its ``link``;
* ``GET /api/documents/<id>``: the document's read, the local shape with no ``local`` (no computer knows it);
  ``DELETE``: the document gone;
* ``GET /api/documents/<id>/file?name=``: its file, answered by a short-lived link to the bytes (``307``): a
  function's answer is at most about 6 MB, and its bytes are named by their digest, so the link names the version;
* ``POST /api/documents/<id>/share`` ``{"shared"}``: whether anyone with its link reads it;
* ``GET /api/documents/<id>/thumbnail``: the picture the ``read`` function drew of its file as it is now, a
  computer's answer (``pieces.picture``); ``POST .../preview``: refused as the local service refuses a model no live
  worker holds (409, ``code`` ``no_worker``): the hosted service builds no previews;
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

The local families this service does not offer yet (``ABSENT``) answer 501, saying so; anything else is the local
404. Every route but ``/api/server`` and the page asks who is asking (``who.Who``): 401 for no one, 403 for a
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

import sys
import traceback
from dataclasses import dataclass
from typing import Any

from cad._engine.ids import is_id
from cad._engine.parameters import served
from cad._viewer.content_types import content_type_for_path
from cad._viewer.home import LIMIT, _holds, _revision, parse_place
from cad._viewer.http_app import (_DOCTYPE, _HEAD, _PAGE_BASE, CHANGING_METHODS, PARAMETER_STATUS, POST_GUARD_HEADER,
                                  ApiError, send_json)
from cad._viewer.pages import PAGE_PREFIX, document_page
from cad._viewer.response import VERSION_HEADER

from cad._viewer.home import picture_png
from cad._viewer.http_app import _HOME_ACTIONS, _LIBRARY_BODY_LIMIT
from cad._viewer.kinds import file_kind
from cad._viewer.pictures import PAGE_DRAWN

from . import documents, event_socket, page, pieces, tasks
from .auth.basics import origin_of
from .limits import Limits
from .mcp import McpServer
from .moderation import Withheld
from .preferences import Preferences
from .storage import LINK_SECONDS, Conflict, Missing, OverBudget, Store, TooLarge
from .views import Views
from .who import Asker, Who

__all__ = ["ABSENT", "Facts", "HostedApp", "OWNER_ONLY", "ROUTES", "VISITOR"]

# The API's families this service answers, and the local service's it does not offer (yet).
ROUTES = ("/api/derived", "/api/documents", "/api/events", "/api/home", "/api/server", "/api/settings",
          "/api/uploads")
ABSENT = ("/api/projects", "/api/local", "/api/look/environment")
_ROUTES_HINT = f"the hosted service's routes are {', '.join(ROUTES[:-1])} and {ROUTES[-1]}"
_ABSENT_HINT = "GET /api/server's capabilities say what this service offers"
_DOCUMENT_HINT = ("a document's routes are GET and DELETE /api/documents/<id>, GET .../file?name=, "
                  "POST .../share, GET .../thumbnail, GET .../export?format=&version=, POST .../preview; "
                  "POST /api/documents commits one")
# What a visitor of a shared document reaches (the module), by method and path, and what of its read only its owner
# reads. Everything else answers a visitor as a document that is not shared.
VISITOR = (("GET", "/p/<id>"), ("GET", "/api/server"), ("GET", "/api/documents/<id>"),
           ("GET", "/api/documents/<id>/file"), ("GET", "/api/documents/<id>/thumbnail"),
           ("GET", "/api/documents/<id>/export"), ("GET", "/api/derived"))
OWNER_ONLY = ("location", "shared", "link", "takenDown")
_SHARE_SHAPE = "a share is {\"shared\": true or false}"
# What this service does for who asks: the local service's keys (``docs/design/wire-format.md``), each said: none of a
# computer's (a chooser, a file manager, the page's link, usage counted, projects, Open in), and its documents an
# account's.
CAPABILITIES = {"pick": False, "pickAny": False, "reveal": False, "link": False, "activity": False, "account": True,
                "projects": False, "openIn": False}


@dataclass(frozen=True)
class Facts:
    """Who this service is, as a deployment says it: ``instance`` (a page that sees another reloads: one deployment's,
    the same in every function instance), ``identity`` (its code's) and the ``release`` of cad it answers as."""

    instance: str
    identity: str
    release: str


class HostedApp:
    """The route table (the module) over an account's documents (``store``), asking ``who`` who is asking."""

    def __init__(self, store: Store, who: Who, facts: Facts, auth: Any = None, views: Views | None = None,
                 work: tasks.Tasks | None = None, limits: Limits | None = None, reports: Any = None) -> None:
        self.store, self.who, self.facts, self.auth = store, who, facts, auth
        self.limits, self.reports = limits, reports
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
        # Where a document's file is answered with its bytes, not a link: the CAD app's page's reads (``tunnel.py``),
        # ``inline(response, account, listed)``.
        self.inline: Any = None
        # The same of any object of the bucket a route answers by a link (an export):
        # ``inline_at(response, key, content_type, version)``.
        self.inline_at: Any = None
        # The MCP server at /mcp (``mcp.py``), where there is a views table: sign-in hands it its callers.
        self.mcp = McpServer(self, views, secret=auth.origin_secret if auth is not None else None) \
            if views is not None else None
        if self.mcp is not None and auth is not None:
            auth.serve_mcp = self._metered(self.mcp.serve)

    def handle(self, request, response) -> None:
        """Answer one request, exactly once: the report form first (``reports.py``), then sign-in's routes
        (``auth.routes.Auth``), then the table's."""
        if self.reports is not None and self.reports.answers(request, response):
            return
        if self.auth is not None and self.auth.answers(request, response):
            return
        if request.method in CHANGING_METHODS and not request.header(POST_GUARD_HEADER):
            return send_json(response, 403, {"error": f"missing {POST_GUARD_HEADER} header (cross-site "
                                                      f"{request.method} blocked)",
                                             "hint": f"send '{POST_GUARD_HEADER}: 1'"})
        try:
            self._dispatch(request, response)
        except ApiError as refusal:
            refusal.send(response)
        except (ValueError, TypeError) as error:
            send_json(response, 400, {"error": str(error) or type(error).__name__,
                                      "hint": "fix the request as the error says"})
        except Exception as error:  # noqa: BLE001 -- a mistake of ours: logged whole, said by its kind alone (what a
            # backend's error says, its resources' names, is not the caller's)
            traceback.print_exc(file=sys.stderr)
            send_json(response, 500, {"error": f"the hosted service failed to answer ({type(error).__name__})",
                                      "hint": "this is a bug in the hosted service: report it with the request"})

    def _dispatch(self, request, response) -> None:
        path = request.path
        if path.startswith(PAGE_PREFIX) and path != PAGE_PREFIX and "/" not in path[len(PAGE_PREFIX):]:
            return self._methods(request, {"GET": lambda: self._document_page(request, response,
                                                                                path[len(PAGE_PREFIX):])})
        if path == page.HOME:
            return self._methods(request, {"GET": lambda: self._home_page(request, response)})
        if not path.startswith("/api/"):
            raise ApiError(404, f"no route {request.method} {path}", _ROUTES_HINT)
        parts = path[len("/api/"):].split("/")
        head, rest = parts[0], parts[1:]
        if head == "server" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.server_read())})
        if head == "home" and not rest:
            return self._methods(request, {
                "GET": lambda: send_json(response, 200, self.home_read(
                    self._asker(request), request.query.get("place"), request.query.get("q") or "", origin_of(request))),
                "POST": lambda: send_json(response, 200, self.home_change(request))})
        if head == "settings" and not rest:
            return self._methods(request, {
                "GET": lambda: send_json(response, 200, self.preferences.read(self._asker(request).account)),
                "PUT": lambda: send_json(response, 200, self.preferences.change(self._asker(request).account, request))})
        if head == "uploads" and not rest:
            return self._methods(request, {"POST": lambda: send_json(response, 200, documents.uploads(
                self.store, self._asker(request).account, documents.body(request)))})
        if head == "documents":
            return self._document_routes(request, response, rest)
        if head == "events" and not rest:  # the event socket is the WebSocket API's (event_socket.py): no upgrade here
            return self._methods(request, {"GET": lambda: event_socket.not_upgraded(self._asker(request))})
        if head == "tasks":  # builds and the command's verbs, as tasks (``tasks``)
            return tasks.answer(self, request, response, rest)
        if head == "derived" and not rest:  # what a page draws of a document (``pieces``)
            return self._methods(request, {"GET": lambda: pieces.read(self, request, response)})
        family = f"/api/{head}" if head != "look" else "/api/look/environment"
        if family in ABSENT:
            raise ApiError(501, f"{family} is not offered by the hosted service", _ABSENT_HINT)
        raise ApiError(404, f"no route {path}", _ROUTES_HINT)

    @staticmethod
    def _methods(request, routes: dict) -> None:
        answer = routes.get(request.method)
        if answer is None:
            raise ApiError.method(request.method, request.path, tuple(routes))
        return answer()

    def _asker(self, request, scope: str | None = None) -> Asker:
        """Who asks, with the scope the request needs: ``scope`` where the route says it (a task's), else
        ``cad:build`` to change something and ``cad:read`` to read. 401 for no one; 403 for a suspended account, and
        for a credential without that scope."""
        return self._checked(request, self.who.ask(request), scope)

    def _checked(self, request, asker: Asker | None, scope: str | None = None) -> Asker:
        """``_asker``'s gates, of the asker found already, and the account's requests counted: 429 past its
        limit."""
        if asker is None:
            raise ApiError(401, f"{request.path} is an account's: no credential came with the request",
                           "sign in to cad.fun first: cad login, or a token in CAD_TOKEN (Authorization: Bearer "
                           "<token>)", [("www-authenticate", "Bearer")])
        if asker.suspended is not None:
            raise ApiError(403, asker.suspended, "write to the address the line names")
        scope = scope or ("cad:build" if request.method in CHANGING_METHODS else "cad:read")
        if scope not in asker.scopes:
            raise ApiError(403, f"this needs the {scope} scope, which this credential does not carry",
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

    def server_read(self) -> dict[str, Any]:
        """``GET /api/server``: the local answer's shape. No update (null) and no notices: a deployment is what
        changes the service; no ``platform`` (null): the system it runs on is no computer of the asker's."""
        return {"instance": self.facts.instance, "identityToken": self.facts.identity, "release": self.facts.release,
                "update": None, "notices": [], "platform": None, "capabilities": dict(CAPABILITIES)}

    # --- the home ----------------------------------------------------------------------------------------------

    def home_read(self, asker: Asker, place: Any, q: str, origin: str) -> dict[str, Any]:
        """``GET /api/home?place=<place>[&q=<words>]``: the local read's shape. ``recents`` and ``starred`` are the
        account's documents (starred first in Recents, then the last changed), each row's ``path`` its link; there
        are no projects, so ``projects`` lists none and a project's place names nothing (404)."""
        if not place:
            raise ValueError("the home is read a place at a time: ?place=recents, starred, projects or project/<id>[/<path>]")
        what, project, _parts = parse_place(place)
        words = " ".join(str(q or "").split())
        if words and what == "projects":
            raise ValueError("a search is of a place's documents: recents, starred or a project's folder")
        if what == "project":
            raise ApiError(404, f"no project {project}", "GET /api/home?place=projects lists the projects")
        rows: list[dict[str, Any]] = []
        truncated = False
        if what in ("recents", "starred"):
            found, truncated = self.store.documents(asker.account, LIMIT)
            needles = words.casefold().split()
            for record in found:
                listed = row(record, origin)
                if (what == "recents" or listed["starred"]) and _holds(needles, listed["name"], listed["path"],
                                                                       listed["location"] or ""):
                    rows.append(listed)
            rows.sort(key=lambda listed: (what == "recents" and not listed["starred"], -listed["updated"]))
        answer = {"place": place, "q": words or None, "rows": rows, "recent": [], "projects": [],
                  "truncated": truncated}
        answer["revision"] = None if words else _revision(answer)
        return answer

    # --- a document --------------------------------------------------------------------------------------------

    def home_change(self, request) -> dict[str, Any]:
        """``POST /api/home``: a change to what the home shows, of a document by its id, the local wire
        (``_HOME_ACTIONS``), answered ``{"row"}``: ``star`` and ``unstar`` kept (a change in the account's feed, which
        the home's places hear); ``opened``, a page shows the document: its picture started where none is kept or
        being drawn, and its row brought up to what is kept (``pieces.shown``; when it was opened is kept nowhere);
        and ``picture`` (``png``, of a kind the page's own reader draws: a 400 of any other, as the local service
        answers), which no document here takes: the service keeps no kind a page pictures (a board, a schematic), so
        every one's picture is the service's own."""
        asker = self._asker(request)
        payload = documents.body(request, _LIBRARY_BODY_LIMIT)
        if type(payload) is not dict or payload.get("action") not in _HOME_ACTIONS:
            raise ValueError(f"a change to the home is {{\"action\": {' | '.join(_HOME_ACTIONS)}, \"id\"}}")
        action, ident = payload["action"], payload.get("id")
        takes = ("action", "id", *_HOME_ACTIONS[action])
        if not set(payload) <= set(takes):
            raise ValueError(f"{action} takes {', '.join(takes[1:])}")
        if not is_id(ident):
            raise ValueError(f"{ident!r} is not a document id")
        record = self._mine(asker, ident)
        if "version" in _HOME_ACTIONS[action]:
            version = payload.get("version")
            if not isinstance(version, str) or not version:
                raise ValueError(f"{action} takes the version of the file it was read at: its x-cad-version")
        if action == "picture":
            kind = file_kind(record["name"])
            if kind not in PAGE_DRAWN:
                raise ApiError(400, f"the viewer draws the picture of a {kind} itself, when a page shows it",
                               "send the picture of a board or a schematic alone: the page's own reader draws those")
            picture_png(payload.get("png"))
        elif action == "opened":
            if self.tasks is not None:
                record = pieces.shown(self.tasks, record, True)
        elif bool(record.get("starred")) != (action == "star"):
            record = self._changed(asker, ident, {"starred": action == "star"}, ["recents", "starred"])
        return {"row": row(record, origin_of(request))}

    # --- a document --------------------------------------------------------------------------------------------

    def _document_routes(self, request, response, rest: list[str]) -> None:
        if not rest:
            return self._methods(request, {"GET": lambda: self._by_path(),
                                           "POST": lambda: self._commit(request, response)})
        ident, tail = rest[0], rest[1:]
        if not tail:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self._read(request, ident)),
                                           "DELETE": lambda: send_json(response, 200, self._delete(request, ident))})
        if tail == ["file"]:
            return self._methods(request, {"GET": lambda: self._file(request, response, ident)})
        if tail == ["share"]:
            return self._methods(request, {"POST": lambda: send_json(response, 200, self._share(request, ident))})
        if tail == ["thumbnail"]:
            return self._methods(request, {"GET": lambda: pieces.picture(self, request, response, ident)})
        if tail == ["preview"]:
            return self._methods(request, {"POST": lambda: self._preview(request, ident)})
        if tail == ["export"]:
            return self._methods(request, {"GET": lambda: pieces.export(self, request, response, ident)})
        raise ApiError(404, f"no route {request.path}", _DOCUMENT_HINT)

    @staticmethod
    def _by_path() -> None:
        raise ValueError("the hosted service reads a document by its id, GET /api/documents/<id>: it has no paths")

    @staticmethod
    def _absent(ident: str) -> ApiError:
        return ApiError(404, f"no document {ident} is here", "check its link, or sign in as the account that holds it")

    def _mine(self, asker: Asker, ident: str) -> dict[str, Any]:
        """``asker``'s document ``ident``; 404 for one that is not there or is another account's."""
        record = self.store.document(ident) if is_id(ident) else None
        if record is None or record.get("account") != asker.account:
            raise self._absent(ident)
        return record

    def _owned(self, request, ident: str) -> dict[str, Any]:
        """The asker's document ``ident``; 404 for one that is not there or is another account's."""
        return self._mine(self._asker(request), ident)

    def _readable(self, request, ident: str) -> tuple[dict[str, Any], bool]:
        """The document ``ident`` as the request reads it, and whether it is its owner's (the module's **A shared
        document**): its owner's with a credential of its account; anyone's where it is shared and its account is not
        suspended; else refused as one that is not there (401 with no credential, 404 with another account's)."""
        asker = self.who.ask(request)
        record = self.store.document(ident) if is_id(ident) else None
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

    def _read(self, request, ident: str) -> dict[str, Any]:
        record, owner = self._readable(request, ident)
        return owned_read(record, origin_of(request)) if owner else read(record)

    def _commit(self, request, response) -> None:
        """``POST /api/documents``: a commit (``documents.py``); 201 with the read of a new document, 200 of the next
        version of one; 409 for bytes the account does not hold (``code`` ``missing``, ``missing`` their digests) and
        for a version that moved (``code`` ``conflict``); 413 past a ceiling."""
        asker = self._asker(request)
        given = documents.checked_commit(documents.body(request))
        try:
            record = documents.commit(self.store, asker.account, given)
        except Missing as missing:
            raise ApiError(409, f"the account does not hold the bytes of {len(missing.shas)} of these files",
                           "upload them first: POST /api/uploads", code="missing", missing=missing.shas) from None
        except Conflict as conflict:
            raise ApiError(409, str(conflict), "read the document again and commit onto its version",
                           code="conflict") from None
        except OverBudget as over:
            raise ApiError(413, str(over), "delete documents the account no longer needs, then commit it again") \
                from None
        except TooLarge as large:
            raise ApiError(413, str(large), "commit a smaller document") from None
        except Withheld as withheld:
            raise _withheld(withheld) from None
        send_json(response, 201 if record["created"] == record["updated"] else 200,
                  owned_read(record, origin_of(request)))

    def _delete(self, request, ident: str) -> dict[str, Any]:
        """``DELETE /api/documents/<id>``: the document gone, and with it its name and its link (a ``gone`` change in
        the account's feed, which a page watching it hears); answered as the event says it, ``{"id", "gone": true}``."""
        asker = self._asker(request)
        try:
            self.store.delete(asker.account, ident if is_id(ident) else "")
        except LookupError:
            raise self._absent(ident) from None
        return {"id": ident, "gone": True}

    def _share(self, request, ident: str) -> dict[str, Any]:
        """``POST /api/documents/<id>/share`` ``{"shared": true|false}``: whether anyone with its link reads it, its
        owner's alone to say; answered with its read."""
        asker = self._asker(request)
        payload = documents.body(request, 4096)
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

    def _file(self, request, response, ident: str) -> None:
        """``GET /api/documents/<id>/file?name=<name>``: a ``307`` to a link that reads its bytes for a few minutes,
        ``x-cad-version`` the file's version (the digest the link names, so the bytes it reads are that version); one
        of its files or of its source."""
        name = request.query.get("name")
        if not name:
            raise ValueError("a document's file is named by the name its read lists: ?name=<name>")
        record, _owner = self._readable(request, ident)
        listed = next((each for each in [*record["files"], *(record.get("source") or ())] if each["name"] == name), None)
        if listed is None:
            raise ApiError(404, f"{name} is no file of document {ident} now", "read the files its read lists")
        if self.inline is not None:  # the CAD app's page, through cad_http: the bytes themselves (tunnel.py)
            return self.inline(response, record["account"], listed)
        link = self.store.link(record["account"], listed["version"], content_type_for_path(name), LINK_SECONDS)
        response.send_empty(307, [("location", link), ("cache-control", "no-store"), (VERSION_HEADER, listed["version"])])

    def _preview(self, request, ident: str) -> None:
        """``POST /api/documents/<id>/preview``: refused as the local service refuses a model no live worker holds."""
        self._owned(request, ident)
        raise ApiError(PARAMETER_STATUS["no_worker"],
                       f"{ident} has no live worker that recorded where its parameters are in the code",
                       "the hosted service builds no previews: change the values in the model's script and send it again",
                       code="no_worker")

    # --- the page ----------------------------------------------------------------------------------------------

    def _home_page(self, request, response) -> None:
        """``GET /home``: the page, for a browser signed in; one signed in to none goes to sign in, and back."""
        if self.who.ask(request) is None:
            return page.to_signin(response, page.HOME)
        self._page(request, response)

    def _document_page(self, request, response, ident: str) -> None:
        """``GET /p/<id>``: the page, where the request reads the document (``_readable``'s rule: its owner, and anyone
        where it is shared and its account is not suspended); else one page that shows nothing, the same for an id
        that is no document's as for another account's, so it never says a document is there."""
        asker = self.who.ask(request)
        record = self.store.document(ident) if is_id(ident) else None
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
        head = _HEAD.search(built) or _DOCTYPE.match(built)
        at = head.end() if head is not None else 0
        served = built[:at] + _PAGE_BASE + built[at:]
        response.send_bytes(200, served, "text/html; charset=utf-8",
                            page.headers(served, origin_of(request), self.store.bucket_origin()))


def _too_many(wait: int, who: str) -> ApiError:
    return ApiError(429, f"too many requests from {who}: wait {wait} seconds", "slow down, then ask again",
                    [("retry-after", str(wait))], code="rate_limited")


def _withheld(withheld: Withheld) -> ApiError:
    return ApiError(403, str(withheld), "keep it unshared, or write to contact@cad.fun", code="taken_down")


def _entries(listed: Any) -> list[dict[str, Any]]:
    return [{"name": each["name"], "size": each["size"], "version": each["version"]} for each in listed or ()]


def read(record: dict[str, Any]) -> dict[str, Any]:
    """A document's read, the local shape: ``id``, ``kind``, ``name``, ``version``, ``files`` (what its page draws:
    its own first, then its assets), its ``facts`` where it has any, and the ``parameters`` it records as the local
    service answers a model no live worker holds (none writable, ``reason`` ``no_worker``); no ``local``. A model sent
    with its source has ``source`` beside them (the same shape: what a clone writes, never a page's to fetch). What a
    visitor of a shared document reads."""
    answer = {"id": record["id"], "kind": record["kind"], "name": record["name"], "version": record["version"],
              "files": _entries(record["files"])}
    if record.get("source"):
        answer["source"] = _entries(record["source"])
    if record.get("facts"):
        answer["facts"] = record["facts"]
    if isinstance(record.get("parameters"), list):
        answer["parameters"] = served(record["parameters"], live=None)
    return answer


def owned_read(record: dict[str, Any], origin: str) -> dict[str, Any]:
    """The read its owner reads (``OWNER_ONLY`` beside ``read``): the account's name of it (``location``, null for one
    it names none), whether it is ``shared``, its ``link``, ``<origin>/p/<id>``, and where an operator took it down,
    why and when (``takenDown``: ``{"reason", "at"}``)."""
    answer = {**read(record), "location": record.get("location"), "shared": bool(record.get("shared")),
              "link": origin + document_page(record["id"])}
    if record.get("taken_down"):
        answer["takenDown"] = record["taken_down"]
    return answer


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
