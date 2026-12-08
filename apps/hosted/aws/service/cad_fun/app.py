"""The hosted service's routes: the local viewer service's API (``cad/_viewer/http_app.py``), answered from an account's
documents, in the same route-table style, with the same refusals and framing.

``HostedApp.handle(request, response)`` takes the local service's own ``Request`` and writes one answer through its
own ``Response`` (``cad/_viewer/response.py``), so an answer's headers are the local one's: what is the same is cad's
code, imported, and only what the backend is differs. The routes built:

* ``GET /api/server``: who this service is and what it does (``capabilities``): the local service's five keys, each
  false, as no computer of the asker's is here;
* ``GET /api/home?place=&q=``: the home's read of a place, the account's documents as its rows;
* ``GET /api/documents/<id>``: the document's read, the local shape with no ``local`` (no computer knows it);
* ``GET /api/documents/<id>/file?name=``: its file, answered by a short-lived link to the bytes (``307``): a
  function's answer is at most about 6 MB, and its bytes are named by their digest, so the link names the version;
* ``GET /api/documents/<id>/thumbnail``: none yet (404); ``POST .../preview``: refused as the local service refuses
  a model no live worker holds (409, ``code`` ``no_worker``): the hosted service builds no previews;
* ``GET /p/<id>``: the page, the viewer's ``index.html`` from the static site with ``<base href="/">``, as the local
  service serves it;
* ``/api/tasks``: a build of a model and the command's verbs on a document, each a task (``tasks``).

The local families this service does not offer yet (``ABSENT``) answer 501, saying so; anything else is the local
404. Every route but ``/api/server`` and the page asks who is asking (``who.Who``): 401 for no one, 403 for a
suspended account or a credential without the scope the request needs (``cad:read`` to read, ``cad:build`` to change
something), and a document of another account is a 404, as one that is not there. Sign-in's routes
(``auth.routes.Auth``, given as ``auth``) are answered before any of these.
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
from cad._viewer.http_app import (_DOCTYPE, _HEAD, _PAGE_BASE, CHANGING_METHODS, PAGE_HEADERS, PARAMETER_STATUS,
                                  POST_GUARD_HEADER, ApiError, send_json)
from cad._viewer.pages import PAGE_PREFIX, document_page
from cad._viewer.response import VERSION_HEADER

from . import tasks
from .storage import LINK_SECONDS, Store
from .who import Asker, Who

__all__ = ["ABSENT", "Facts", "HostedApp", "ROUTES"]

# The API's families this service answers, and the local service's it does not offer (yet).
ROUTES = ("/api/documents", "/api/home", "/api/server")
ABSENT = ("/api/derived", "/api/events", "/api/projects", "/api/settings", "/api/local", "/api/look/environment")
_ROUTES_HINT = f"the hosted service's routes are {', '.join(ROUTES[:-1])} and {ROUTES[-1]}"
_ABSENT_HINT = "GET /api/server's capabilities say what this service offers"
_DOCUMENT_HINT = ("a document's routes are GET /api/documents/<id>, GET .../file?name=, GET .../thumbnail, "
                  "POST .../preview")
# What this service does for who asks: the local service's keys, and no others, each false: they are a computer's.
CAPABILITIES = {"pick": False, "pickAny": False, "reveal": False, "link": False, "activity": False}


@dataclass(frozen=True)
class Facts:
    """Who this service is, as a deployment says it: ``instance`` (a page that sees another reloads: one deployment's,
    the same in every function instance), ``identity`` (its code's) and the ``release`` of cad it answers as."""

    instance: str
    identity: str
    release: str


class HostedApp:
    """The route table (the module) over an account's documents (``store``), asking ``who`` who is asking."""

    def __init__(self, store: Store, who: Who, facts: Facts, auth: Any = None) -> None:
        self.store, self.who, self.facts, self.auth = store, who, facts, auth

    def handle(self, request, response) -> None:
        """Answer one request, exactly once: sign-in's routes first (``auth.routes.Auth``), then the table's."""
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
            return self._methods(request, {"GET": lambda: self._page(response)})
        if not path.startswith("/api/"):
            raise ApiError(404, f"no route {request.method} {path}", _ROUTES_HINT)
        parts = path[len("/api/"):].split("/")
        head, rest = parts[0], parts[1:]
        if head == "server" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.server_read())})
        if head == "home" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.home_read(
                self._asker(request), request.query.get("place"), request.query.get("q") or "", self._origin(request)))})
        if head == "documents":
            return self._document_routes(request, response, rest)
        if head == "tasks":  # builds and the command's verbs, as tasks (``tasks``)
            return tasks.answer(self, request, response, rest)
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
        """Who asks, with the scope the request needs: ``scope`` where the route says it, else ``cad:build`` to change
        something and ``cad:read`` to read. 401 for no one; 403 for a suspended account, and for a credential without
        that scope."""
        asker = self.who.ask(request)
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
        return asker

    def renewal(self, request, headers: dict[str, str], cookies: list[str]) -> str | None:
        """The cookie that renews the browser's session with this answer, where it was due (``auth``)."""
        return self.auth.renewal(request, headers, cookies) if self.auth is not None else None

    @staticmethod
    def _origin(request) -> str:
        """This service's address as the request reached it: the host CloudFront was asked for, else the request's."""
        host = request.header("x-forwarded-host") or request.header("host")
        return f"https://{host}"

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
                if (what == "recents" or listed["starred"]) and _holds(needles, listed["name"], listed["path"]):
                    rows.append(listed)
            rows.sort(key=lambda listed: (what == "recents" and not listed["starred"], -listed["updated"]))
        answer = {"place": place, "q": words or None, "rows": rows, "recent": [], "projects": [],
                  "truncated": truncated}
        answer["revision"] = None if words else _revision(answer)
        return answer

    # --- a document --------------------------------------------------------------------------------------------

    def _document_routes(self, request, response, rest: list[str]) -> None:
        if not rest:
            return self._methods(request, {"GET": lambda: self._by_path()})
        ident, tail = rest[0], rest[1:]
        if not tail:
            return self._methods(request, {"GET": lambda: send_json(response, 200, read(self._owned(request, ident)))})
        if tail == ["file"]:
            return self._methods(request, {"GET": lambda: self._file(request, response, ident)})
        if tail == ["thumbnail"]:
            return self._methods(request, {"GET": lambda: self._thumbnail(request, ident)})
        if tail == ["preview"]:
            return self._methods(request, {"POST": lambda: self._preview(request, ident)})
        raise ApiError(404, f"no route {request.path}", _DOCUMENT_HINT)

    @staticmethod
    def _by_path() -> None:
        raise ValueError("the hosted service reads a document by its id, GET /api/documents/<id>: it has no paths")

    def _owned(self, request, ident: str) -> dict[str, Any]:
        """The asker's document ``ident``; 404 for one that is not there or is another account's."""
        asker = self._asker(request)
        record = self.store.document(ident) if is_id(ident) else None
        if record is None or record.get("account") != asker.account:
            raise ApiError(404, f"no document {ident} is here", "check its link, or sign in as the account that holds it")
        return record

    def _file(self, request, response, ident: str) -> None:
        """``GET /api/documents/<id>/file?name=<name>``: a ``307`` to a link that reads its bytes for a few minutes,
        ``x-cad-version`` the file's version (the digest the link names, so the bytes it reads are that version)."""
        name = request.query.get("name")
        if not name:
            raise ValueError("a document's file is named by the name its read lists: ?name=<name>")
        record = self._owned(request, ident)
        listed = next((each for each in record["files"] if each["name"] == name), None)
        if listed is None:
            raise ApiError(404, f"{name} is no file of document {ident} now", "read the files its read lists")
        link = self.store.link(record["account"], listed["version"], content_type_for_path(name), LINK_SECONDS)
        response.send_empty(307, [("location", link), ("cache-control", "no-store"), (VERSION_HEADER, listed["version"])])

    def _thumbnail(self, request, ident: str) -> None:
        self._owned(request, ident)
        raise ApiError(404, f"no picture of {ident}", "the hosted service keeps no pictures of documents yet")

    def _preview(self, request, ident: str) -> None:
        """``POST /api/documents/<id>/preview``: refused as the local service refuses a model no live worker holds."""
        self._owned(request, ident)
        raise ApiError(PARAMETER_STATUS["no_worker"],
                       f"{ident} has no live worker that recorded where its parameters are in the code",
                       "the hosted service builds no previews: change the values in the model's script and send it again",
                       code="no_worker")

    # --- the page ----------------------------------------------------------------------------------------------

    def _page(self, response) -> None:
        """A document's page: the viewer's ``index.html`` with ``<base href="/">`` first in its head, as the local
        service serves it; 404 where the static site has none."""
        page = self.store.site_file("index.html")
        if page is None:
            return response.send_plain(404, "Not found: the viewer's page is not deployed here")
        head = _HEAD.search(page) or _DOCTYPE.match(page)
        at = head.end() if head is not None else 0
        response.send_bytes(200, page[:at] + _PAGE_BASE + page[at:], "text/html; charset=utf-8", PAGE_HEADERS)


def read(record: dict[str, Any]) -> dict[str, Any]:
    """A document's read, the local shape: ``id``, ``kind``, ``name``, ``version``, ``files``, its ``facts`` where it
    has any, and the ``parameters`` it records as the local service answers a model no live worker holds (none
    writable, ``reason`` ``no_worker``); no ``local``."""
    answer = {"id": record["id"], "kind": record["kind"], "name": record["name"], "version": record["version"],
              "files": [{"name": each["name"], "size": each["size"], "version": each["version"]}
                        for each in record["files"]]}
    if record.get("facts"):
        answer["facts"] = record["facts"]
    if isinstance(record.get("parameters"), list):
        answer["parameters"] = served(record["parameters"], live=None)
    return answer


def row(record: dict[str, Any], origin: str) -> dict[str, Any]:
    """A document's row of the home, the local row's keys: ``path`` its link, no project, never a folder or gone, its
    own file's ``version`` and ``size``, ``updated`` when it last changed; no picture or count of its parts yet."""
    own = record["files"][0]
    return {"id": record["id"], "kind": record["kind"], "name": record["name"],
            "path": origin + document_page(record["id"]), "project": None, "folder": False, "gone": False,
            "version": own["version"], "size": own["size"], "updated": record["updated"], "opened": None,
            "starred": bool(record.get("starred")), "picture": None, "parts": None}
