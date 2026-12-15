"""The API's service: one route table and its handlers, each written once and answered over a backend (``backend``).

``Service(backend).handle(request, response)`` answers one request: what the backend answers before any route
(``Who.guard``), the header every change carries (``wire.unguarded``), then the API's own route (``ROUTES``) or,
outside ``/api``, the backend's pages. A computer's viewer service and the hosted service are both this, each over
its own backend, so a route says the same thing wherever it is asked.

``ROUTES`` is every route of the API: its method, its address, what answers it and the feature of a backend it is
of, where it is of one. A route of a feature the backend has none of is refused in one place, in one sentence
(``absent``); an address that is no route's is the one 404 (``no_route``), a method its route does not take the one
405; a request that is wrong is a 400 in its error's words, and a failure of the service's own is the backend's to
say (``Server.failed``).

A handler reads the request, refuses what the API refuses of it in the API's own words, asks the backend for what
only it knows -- who asks, the document, its pieces, its bytes -- and writes the one answer. Written once: who the
service is (``Service.server``), the settings, a person's feedback (forwarded to the API: ``feedback``), the home
and a change to it, a document's read, its files, its picture, a preview of it, its deletion, what a page draws of
it (``read_pieces``: ``GET /api/derived``), the document written as another format (``export``), the look's
environment and the event socket's handshake (the socket itself is each backend's). The routes of a family one
backend alone has so far are answered by their part of the backend, each by its own function (``backend``).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Callable

from . import wire
from .backend import Backend, Bytes, Held, Pieces, Stale
from .wire import ApiError, send_json

__all__ = ["ROUTES", "ROUTES_HINT", "Route", "Service", "absent", "export", "no_route", "read_pieces"]

_PIECES = "application/octet-stream"
# How often a read is made again from a new view, where what it read from moved meanwhile.
_AGAIN = 2


def read_pieces(pieces: Pieces, request, response, *, find: Callable[[str], Held],
                admit: Callable[[], object] | None = None) -> None:
    """``GET /api/derived?kind=<kind>&id=<name>&id=...[&doc=<id>&version=<version>]``: each piece of that kind by
    those names, in one answer (``derived.answer``: per name four bytes of length, little-endian, then the bytes;
    ``derived.NONE`` for one not held, ``derived.LATER`` for one to ask for again), as a page's one client of them
    reads it (``@cad/core``'s ``createDerivedClient``), no longer than the request asks (``derived.ANSWER_HEADER``)
    nor than the service carries (``Pieces.answer_bytes``). A read that names its document (``doc``) and the version
    of its file the page holds (``version``: the one it is in now, by default) has what the store lacks of it made
    (``making``): each such piece ``LATER`` until it is made, a read that would carry none of them waiting up to
    ``making.WAIT_SECONDS`` for one first; a document that cannot be read is a 422. One that names none, or one of a
    type no page draws from pieces (its ``artifacts`` are none), reads what is held under no document's name
    (``Pieces.kept``); ``admit`` is who may ask where no document's read says so."""
    from cad._documents import of
    from cad._viewer import derived

    idents = request.query.get_all("id")
    if len(idents) > derived.IDS:
        raise ValueError("a read of the artifacts the viewer needs to draw the document names up to "
                         f"{derived.IDS} of them")
    kind = request.query.get("kind")
    if kind not in derived.KINDS:
        raise ValueError(f"an artifact the viewer needs to draw the document is one of {', '.join(derived.KINDS)}: "
                         f"{kind!r} is none")
    most = min(pieces.answer_bytes, derived.answer_bytes(request.headers.get(derived.ANSWER_HEADER)))
    ident = request.query.get("doc")
    if ident is None:
        if admit is not None:
            admit()
        held = None
    else:
        held = find(ident)
    if held is None or not of(held.kind).artifacts():
        found: Bytes = wire.Blob(derived.answer(pieces.kept(), kind, idents, most), _PIECES)
    else:
        found = _pieces_of(pieces, held, kind, idents, most, request.query.get("version") or held.version or "")
    found.send(response)


def _pieces_of(pieces: Pieces, held: Held, kind: str, idents: list[str], most: int, version: str) -> Bytes:
    """The answer of a read that names its document (``read_pieces``)."""
    from cad._documents import of
    from cad._viewer import derived, making

    until, again = None, 0
    while True:
        store, asked = pieces.view(held, version)
        maker = asked.maker
        if until is None:
            until = maker.clock() + making.WAIT_SECONDS
        try:
            whole = store.ready(kind, idents, most)
            if whole is not None:
                return whole
            body, carried, coming = derived.answered(store, kind, idents, most, asked)
        except making.Unmade as unmade:
            raise ApiError(422, unmade.error, unmade.hint, **{name: said for name, said in (
                ("code", unmade.code), ("integration", unmade.integration)) if said}) from None
        except Stale:
            again += 1
            if again > _AGAIN:  # written again each time meanwhile: not this read's to mend
                raise
            continue
        if carried or not coming or maker.clock() >= until:
            shows = next((each for each in of(held.kind).artifacts() if each.kind == kind and each.shows), None)
            if carried and shows is not None and held.version is not None and version == held.version:
                pieces.shown(held, store.get(kind, idents[0]) if shows.counted else None)
            return wire.Blob(body, _PIECES)
        maker.wait(until)


def export(pieces: Pieces, request, response, ident: str, *, find: Callable[[str], Held]) -> None:
    """``GET /api/documents/<id>/export?format=<format>&version=<version>``: the document written as ``format``,
    the bytes ``cad export`` writes, a format its type is exported as (``exports``), of the ``version`` of its own
    file the page shows, named as a file to save (``content-disposition``). Asked with the header alone, as a change is, though it changes nothing a
    page reads: a page of another site cannot have a service write a model as a file. A format the kind is not
    exported as is a 400; a file in another version now a 409 (``code`` ``moved``, the ``version`` it is in); one
    that cannot be written so a 422."""
    from cad._documents import of
    from cad._viewer import exporting

    if not request.header(wire.POST_GUARD_HEADER):
        raise ApiError(403, f"missing {wire.POST_GUARD_HEADER} header (an export is asked by the viewer's page "
                       "alone)", f"send '{wire.POST_GUARD_HEADER}: 1'")
    held = find(ident)
    format = request.query.get("format") or ""  # noqa: A001 - the route's word
    version = request.query.get("version") or ""
    if format not in of(held.kind).exports():
        known = ", ".join(of(held.kind).exports()) or "nothing"
        raise ApiError(400, f"a {held.kind} is exported as {known}, not {format or 'nothing'}", "ask for one of those")
    if not version:
        raise ValueError("an export names the version of the file it is of: ?version=<version>")
    saved = f"{PurePosixPath(held.name).stem}{of(format).entry.suffix}"
    try:
        if held.version is not None and version != held.version:
            raise exporting.Moved(held.version)
        found = pieces.export(held, format, version, saved)
        found.send(response, (*wire.RAW_FILE_HEADERS, ("content-disposition", exporting.disposition(saved))))
    except exporting.Moved as moved:
        raise ApiError(409, f"{held.name} changed: it is no longer the version asked of",
                       "export it again from the version on screen", code="moved", version=moved.version) from None
    except exporting.Refused as refused:
        raise ApiError(422, refused.error, refused.hint) from None


# --- the service ------------------------------------------------------------------------------------------------

_WRONG_HINT = "fix the request as the error says"


@dataclass(frozen=True)
class Route:
    """One route of the API: its ``method``, its ``path`` (a part in ``<...>`` stands for any one part: an id, a
    name), what answers it (``answer(service, request, response, *named)``, ``named`` the parts the address gives
    for those) and the ``feature`` of a backend it is of (a member of ``backend.Backend``; None: every
    backend's)."""

    method: str
    path: str
    answer: Callable[..., None]
    feature: str | None = None

    def named(self, parts: list[str]) -> list[str] | None:
        """The parts an address gives for this route's ``<...>``, or None where it is not this route's."""
        mine = self.path.split("/")
        if len(mine) != len(parts):
            return None
        found = []
        for part, given in zip(mine, parts):
            if part.startswith("<"):
                if not given:
                    return None
                found.append(given)
            elif part != given:
                return None
        return found


def _its(part: str, function: str) -> Callable[..., None]:
    """What answers a route its part of the backend answers itself: that part's ``function``."""

    def answer(service: "Service", request, response, *named: str) -> None:
        getattr(getattr(service.backend, part), function)(request, response, *named)

    answer.__name__ = f"{part}.{function}"
    return answer


class Service:
    """The API over ``backend`` (the module)."""

    def __init__(self, backend: Backend) -> None:
        self.backend = backend

    def handle(self, request, response) -> None:
        """Answer one request, exactly once."""
        if self.backend.who.guard(request, response):
            return
        # Gated before any route, not per route, so a route that changes something added later is covered by
        # construction.
        refusal = wire.unguarded(request)
        if refusal is not None:
            return refusal.send(response)
        if request.path == "/api" or request.path.startswith("/api/"):
            return self.answered(response, lambda: self.api(request, response))
        self.backend.pages.answer(request, response)

    def answered(self, response, answer: Callable[[], None]) -> None:
        """``answer()``, or what it is refused with: an ``ApiError`` as it says; a request that is wrong (a
        ``ValueError``, a ``TypeError``) a 400 in the error's words; anything else a failure of the service's own,
        the backend's to say (``Server.failed``, which is told of every one)."""
        try:
            answer()
        except ApiError as refusal:
            refusal.send(response)
        except Exception as error:  # noqa: BLE001
            said = self.backend.server.failed(error)
            if isinstance(error, (ValueError, TypeError)):
                said = ApiError(400, str(error) or type(error).__name__, _WRONG_HINT)
            said.send(response)

    def api(self, request, response) -> None:
        """One request of the API, answered by its route (``ROUTES``); an ``ApiError`` where none answers it."""
        parts = request.path.split("/")
        found = [(route, named) for route in ROUTES if (named := route.named(parts)) is not None]
        if not found:
            raise no_route(request.path)
        for route, named in found:
            if route.method == request.method:
                if not self.has(route.feature):
                    raise absent(request.path, route.feature)
                return route.answer(self, request, response, *named)
        here = tuple(route.method for route, _named in found if self.has(route.feature))
        if not here:
            raise absent(request.path, found[0][0].feature)
        raise ApiError.method(request.method, request.path, here)

    def has(self, feature: str | None) -> bool:
        """Whether the backend has ``feature`` now (None: what every backend has)."""
        return feature is None or getattr(self.backend, feature) is not None

    # --- who the service is ---

    def server(self, request=None) -> dict:
        """``GET /api/server``: who the service is -- the facts its event socket says (``Server.facts``:
        ``instance``, ``identityToken``, ``release``, ``update``, ``notices``), the system its file manager is
        (``platform``; null where it is no computer of the asker's) -- and the features it has here for whoever
        sent ``request`` (``features``)."""
        return {**self.backend.server.facts(), "platform": self.backend.server.platform,
                "features": self.features(request)}

    def features(self, request=None) -> dict:
        """The features the backend has for whoever sent ``request`` (``wire.FEATURES``), each with what it says of
        itself (``backend.Feature.offers``): a computer's own actions and which of them it has, the apps it opens a
        document in, projects, previews, cad's update of itself, usage counted, an account's
        documents and the addresses its page reaches the account at, tasks, and a person's feedback where they may
        send one (``Feedback.sends``; None: no one is known to ask). One it has none of is not named: a page shows
        nothing of it, and its routes answer the one refusal (``absent``)."""
        return {key: getattr(self.backend, feature).offers()
                for feature, (key, _of) in wire.FEATURES.items() if self.has(feature)
                and (feature != "feedback" or self.backend.feedback.sends(request))}

    def _server(self, request, response) -> None:
        send_json(response, 200, self.server(request))

    def _handover(self, request, response) -> None:
        """``GET /api/v1/server``: what a page of an earlier release reads to reload into this one
        (``Server.handover``); no route where no such page reads the service."""
        said = self.backend.server.handover()
        if said is None:
            raise no_route(request.path)
        send_json(response, 200, said)

    def _look_environment(self, request, response) -> None:
        """``GET /api/look/environment``: the image of the environment the regular display modes' look draws in
        (``cad._engine.render.look``), at the address the look's record names. A page of the viewer holds its own
        copy; one that draws the engine's documents headless reads it here."""
        from cad._engine.render.look import LOOK

        response.send_bytes(200, LOOK.environment_path.read_bytes(), "image/vnd.radiance", wire.RAW_FILE_HEADERS)

    # --- the settings ---

    def _settings(self, request, response) -> None:
        """``GET /api/settings``: the settings of whoever asks (``Settings.read``)."""
        send_json(response, 200, self.backend.settings.read(self.backend.who.admit(request)))

    def _change_settings(self, request, response) -> None:
        """``PUT /api/settings`` with part of the settings, answered with the settings as they now are. Checked
        whole before anything is kept (``wire.settings_change``); then a switch, or the usage stats' share, of a
        section the backend has none of -- one it reads null -- is refused (``wire.absent_setting``), and the rest
        is the backend's to keep (``Settings.change``)."""
        settings = self.backend.settings
        asker = self.backend.who.admit(request)
        change = wire.settings_change(wire.body(request, wire.SETTINGS_BODY_LIMIT))
        asked = [*change.switches, *(("telemetry",) if change.telemetry is not None else ())]
        if asked:
            now = settings.read(asker)
            for name in sorted(asked):
                if now[name] is None:
                    raise wire.absent_setting(name)
        send_json(response, 200, settings.change(asker, change))

    # --- feedback ---

    def _feedback_context(self, request, response) -> None:
        """``GET /api/feedback``: what this service adds to a person's report (``Feedback.context``), which the
        feedback dialog shows before it is sent; to whoever may send one (``_feedback``)."""
        self.backend.who.admit(request, "cad:read")
        send_json(response, 200, self.backend.feedback.context(request))

    def _feedback(self, request, response) -> None:
        """``POST /api/feedback``: a person's report from the page's feedback dialog, ``{"kind", "message",
        "email"?, "language"?, "alert"?, "screenshots"?, "include_context"}`` (``feedback.MAX_BODY_BYTES`` at most,
        each screenshot ``feedback.MAX_SCREENSHOT_BYTES``: 413 past either), forwarded to the API at the address the
        backend names (``Feedback.address``) with what the service adds (``Feedback.context``; all but ``source``
        left out where ``include_context`` is
        false). A field that is the service's to say (``source``, ``version``) is refused, as is any other a page
        does not send. Answered with the API's status and JSON (``{"id"}`` or ``{"error"}``, and a 429's
        ``Retry-After``), or ``502 {"error": "unreachable"}``. Sent whatever the telemetry setting: the person
        pressed Send. Whoever sends one is admitted first, as one who reads (``Who.admit``): a computer's one
        person, an account on the hosted service, whose requests it counts (the service is no relay for anyone
        else); the API keeps its own limit beside."""
        from . import feedback

        self.backend.who.admit(request, "cad:read")
        part = self.backend.feedback
        payload = wire.body(request, feedback.MAX_BODY_BYTES)
        try:
            sent = feedback.report(payload, part.context(request))
        except feedback.TooLarge as refusal:
            raise ApiError(413, str(refusal), "add a smaller screenshot") from None
        status, answer, headers = feedback.send(sent, part.seconds, part.address)
        send_json(response, status, answer, headers)

    # --- the home ---

    def _home(self, request, response) -> None:
        """``GET /api/home?place=<place>[&q=<words>]``: the read of a place of the home (``Home.read``), a place
        at a time."""
        asker = self.backend.who.admit(request)
        place = request.query.get("place")
        if not place:
            raise ValueError("the home is read a place at a time: ?place=recents, starred, projects or "
                             "project/<id>[/<path>]")
        send_json(response, 200, self.backend.home.read(asker, request, place, request.query.get("q") or ""))

    def _change_home(self, request, response) -> None:
        """``POST /api/home``: a change to what the home shows, of a document by its id (``wire.HOME_ACTIONS``),
        answered ``{"row"}``, the document's row as it is now: ``star``, ``unstar`` (of one whose file is gone
        too), ``opened`` (a page opened it) and ``picture`` (``png``, with the ``version`` of the file it was drawn
        at), a page's own picture of a kind the page's reader draws. Checked in one order everywhere: the body's
        shape first (400), then the document (the backend's 404 of one that is none), then what its type says: a
        picture of a kind the service draws itself is refused (400)."""
        from cad._documents import PAGE, of

        backend = self.backend
        asker = backend.who.admit(request)
        change = wire.home_change(wire.body(request, wire.HOME_BODY_LIMIT))
        held = backend.documents.mine(asker, change.id, gone=change.action == "unstar")
        if change.action == "picture":
            if held.kind is None or of(held.kind).pictured() != PAGE:
                raise ApiError(400, f"the viewer draws the picture of a {held.kind} itself, when a page shows it",
                               "send the picture of a board or a schematic alone: the page's own reader draws those")
            row = backend.home.picture(asker, held, change.png, change.version, request)
        elif change.action == "opened":
            row = backend.home.opened(asker, held, request)
        else:
            row = backend.home.star(asker, held, change.action == "star", request)
        send_json(response, 200, {"row": row})

    # --- a document ---

    def _by_path(self, request, response) -> None:
        """``GET /api/documents?path=<path>``: the document a file of a computer's is, read by its path
        (``Computer.by_path``) and known by its id from then on. A document is read by its id everywhere."""
        backend = self.backend
        path = request.query.get("path")
        if not path:
            raise ValueError("a document is read by its id (GET /api/documents/<id>), or a computer's file by ?path= "
                             "its absolute path")
        if backend.computer is None:
            raise absent(request.path, "computer")
        backend.who.admit(request)
        held = backend.computer.by_path(path)
        send_json(response, 200, wire.read_of(held, backend.documents.listing(held, request)))

    def _read(self, request, response, ident: str) -> None:
        """``GET /api/documents/<id>``: the document, as every page reads it first (``wire.read_of``, of what the
        backend lists of it: ``Documents.listing``)."""
        held = self.backend.documents.find(request, ident)
        send_json(response, 200, wire.read_of(held, self.backend.documents.listing(held, request)))

    def _delete(self, request, response, ident: str) -> None:
        """``DELETE /api/documents/<id>``: the document deleted (``Documents.delete``: a computer's file removed
        from its disk, an account's document gone with its link), its own alone to delete; answered as the event
        says it, ``{"id", "gone": true}``."""
        asker = self.backend.who.admit(request)
        self.backend.documents.delete(asker, self.backend.documents.mine(asker, ident))
        send_json(response, 200, {"id": ident, "gone": True})

    def _file(self, request, response, ident: str) -> None:
        """``GET /api/documents/<id>/file?name=<name>``: one file of the document by the name its read lists
        (``Documents.open``), its version in ``x-cad-version``. A name the read does not list now is a 404."""
        name = request.query.get("name")
        if not name:
            raise ValueError("a document's file is named by the name its read lists: ?name=<name>")
        found = self.backend.documents.open(self.backend.documents.find(request, ident), name)
        if found is None:
            raise ApiError(404, f"{name} is no file of document {ident} now", "read the files its read lists")
        found.send(response, wire.RAW_FILE_HEADERS)

    def _thumbnail(self, request, response, ident: str) -> None:
        """``GET /api/documents/<id>/thumbnail``: the picture kept of the document's file as it is now
        (``Pieces.picture``), the one picture in either theme. The document first (the backend's 404 of one that
        is none), then its picture: a 404 where none is kept yet."""
        png = self.backend.pieces.picture(self.backend.documents.find(request, ident))
        if png is None:
            raise ApiError(404, f"no picture of {ident}", "a document's picture is drawn when a page shows it")
        response.send_bytes(200, png, "image/png", wire.RAW_FILE_HEADERS)

    def _preview(self, request, response, ident: str) -> None:
        """``POST /api/documents/<id>/preview`` with ``{"values": {name: number, ...}, "page": token}``: the model
        at those values, built for that page alone and never written anywhere (``Previews.preview``), refused as
        it refuses, each with its ``code`` (``wire.PARAMETER_STATUS``). Checked in one order everywhere: the
        body's shape first (400), then the document (its owner's alone: the backend's 404), then what the backend
        does: one that builds no previews refuses every one as a model no live worker holds is refused (409,
        ``no_worker``)."""
        backend = self.backend
        asker = backend.who.admit(request)
        payload = wire.body(request, 65536)
        if type(payload) is not dict or set(payload) != {"values", "page"} or type(payload["values"]) is not dict:
            raise ValueError('a preview is {"values": {name: number, ...}, "page": token}')
        held = backend.documents.mine(asker, ident)
        if backend.previews is None:
            raise ApiError(wire.PARAMETER_STATUS["no_worker"],
                           f"{ident} has no live worker that recorded where its parameters are in the code",
                           "this service builds no previews: change the values in the model's script and build it "
                           "again", code="no_worker")
        send_json(response, 200, backend.previews.preview(held, payload["values"], payload["page"]))

    # --- the events ---

    def _events(self, request, response) -> None:
        """``GET /api/events``: one page's events, over the WebSocket the request upgrades to. Asked as a plain
        read it is a 426 that says so (``Upgrade: websocket``): no service holds an event stream of another kind.
        The handshake is held to the credential, then to the socket's own gates (``wire.event_handshake``: an
        address that names nothing, a browser's ``Origin`` the service's own), then to the RFC's (a version other
        than 13 a 426 that names the one spoken, a key that is none a 400); the backend then upgrades the
        connection and serves the socket (``backend.Events.socket``)."""
        asker = self.backend.who.admit(request)
        if not wire.asks_upgrade(request):
            raise wire.not_upgraded()
        wire.event_handshake(request)
        refusal = wire.handshake_refusal(request)
        if refusal is not None:
            raise refusal
        self.backend.events.socket(asker, request, response)

    # --- a document's pieces ---

    def _derived(self, request, response) -> None:
        backend = self.backend
        read_pieces(backend.pieces, request, response, find=lambda ident: backend.documents.find(request, ident),
                    admit=lambda: backend.who.admit(request))

    def _export(self, request, response, ident: str) -> None:
        backend = self.backend
        export(backend.pieces, request, response, ident, find=lambda ident: backend.documents.find(request, ident))


_DOCUMENT = "/api/documents/<id>"
ROUTES: tuple[Route, ...] = (
    Route("GET", "/api/server", Service._server),
    Route("GET", "/api/v1/server", Service._handover),
    Route("GET", "/api/settings", Service._settings),
    Route("PUT", "/api/settings", Service._change_settings),
    Route("GET", "/api/feedback", Service._feedback_context, "feedback"),
    Route("POST", "/api/feedback", Service._feedback, "feedback"),
    Route("GET", "/api/home", Service._home),
    Route("POST", "/api/home", Service._change_home),
    Route("GET", "/api/events", Service._events),
    Route("GET", "/api/derived", Service._derived),
    Route("GET", "/api/documents", Service._by_path),
    Route("POST", "/api/documents", _its("account", "commit"), "account"),
    Route("GET", _DOCUMENT, Service._read),
    Route("DELETE", _DOCUMENT, Service._delete),
    Route("GET", f"{_DOCUMENT}/file", Service._file),
    Route("GET", f"{_DOCUMENT}/thumbnail", Service._thumbnail),
    Route("GET", f"{_DOCUMENT}/export", Service._export),
    Route("POST", f"{_DOCUMENT}/preview", Service._preview),
    Route("POST", f"{_DOCUMENT}/share", _its("account", "share"), "account"),
    Route("POST", "/api/uploads", _its("account", "uploads"), "account"),
    Route("POST", "/api/tasks", _its("tasks", "start"), "tasks"),
    Route("GET", "/api/tasks/<id>", _its("tasks", "read"), "tasks"),
    Route("DELETE", "/api/tasks/<id>", _its("tasks", "cancel"), "tasks"),
    Route("POST", "/api/projects", _its("projects", "add"), "projects"),
    Route("DELETE", "/api/projects/<id>", _its("projects", "remove"), "projects"),
    Route("POST", "/api/local/reveal", _its("computer", "reveal"), "computer"),
    Route("POST", "/api/local/pick", _its("computer", "pick"), "computer"),
    Route("POST", "/api/local/clipboard", _its("computer", "clipboard"), "computer"),
    Route("GET", "/api/local/link", _its("computer", "link"), "computer"),
    Route("GET", "/api/local/open-in", _its("open_in", "apps"), "open_in"),
    Route("POST", "/api/local/open", _its("open_in", "open"), "open_in"),
    Route("POST", "/api/local/activity", _its("usage", "activity"), "usage"),
    Route("POST", "/api/local/update", _its("update", "run"), "update"),
    Route("GET", "/api/look/environment", Service._look_environment),
)


def _families() -> list[str]:
    """The API's families, as its routes name them: what each address begins with, below ``/api``."""
    found = []
    for route in ROUTES:
        parts = route.path.split("/")
        family = "/".join(parts[:4] if parts[2] == "look" else parts[:3])
        if family not in found and parts[2] != "v1":
            found.append(family)
    return sorted(found)


def _under_a_document() -> str:
    """The routes of a document, as a 404 among them says them."""
    said: dict[str, list[str]] = {}
    for route in ROUTES:
        if route.path.startswith(_DOCUMENT):
            said.setdefault(route.path, []).append(route.method)
    return ", ".join(f"{' and '.join(methods)} {path if path == _DOCUMENT else '...' + path[len(_DOCUMENT):]}"
                     for path, methods in said.items())


# What to do, said with a 404 of an address that is no route's: the API's families, and a document's routes.
ROUTES_HINT = f"the API's routes are under {', '.join(_families()[:-1])} and {_families()[-1]}"
_DOCUMENT_HINT = f"a document's routes are {_under_a_document()}; GET /api/server says what this service does"


def no_route(path: str) -> ApiError:
    """The 404 of an address that is no route's."""
    return ApiError(404, f"no route {path}", _DOCUMENT_HINT if path.startswith("/api/documents/") else ROUTES_HINT)


def absent(path: str, feature: str | None) -> ApiError:
    """The refusal of a route of a ``feature`` the backend has none of (``wire.FEATURES``): the one place, the one
    sentence, wherever the service is."""
    return ApiError(501, f"{path} is not offered by this service",
                    f"it is of {wire.FEATURES[feature][1]}, which this service has none of: GET /api/server's features "
                    "say what it does", code="absent")
