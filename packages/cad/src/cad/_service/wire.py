"""The API's wire, said once: what a request must carry and how it is refused, whichever service answers it.

A computer's viewer service (``cad._viewer.http_app``) and the hosted service answer one API. What that API fixes is
here, so neither side writes it again and neither can drift from the other: the header a change carries and the methods
that change something, the refusal every route answers (``ApiError``: ``{"error", "hint"}``), the ways bytes
are answered (``Stream``, ``Blob``, ``Link``) and the headers that go with them, a body under its route's ceiling
(``limit``, and ``body``, which reads its JSON), a change to the home and a change of the settings as
each is checked before either service acts on it (``home_change``, ``settings_change``), the settings a service has
not, refused (``absent_setting``), the event socket's handshake, its messages and its batches (``event_handshake``,
``socket_said``, ``Names``, ``batch``), the features a service may have, as it names them (``FEATURES``), and the
status of a preview refused (``PARAMETER_STATUS``). ``docs/design/wire-format.md`` is the prose of it.

A check here is of a request's shape alone: it reads no file and no store, so it answers the same on every service.
What a service then does with a request that passed, and what it refuses because of what it holds, is that
service's.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

__all__ = ["CHANGING_METHODS", "FEATURES", "HOME_ACTIONS", "HOME_BODY_LIMIT", "PARAMETER_STATUS",
           "POST_GUARD_HEADER", "PREVIEW_TOKEN", "RAW_FILE_HEADERS", "SETTINGS_BODY_LIMIT", "SETTINGS_SECTIONS",
           "SOCKET_SAYS", "VERSION_HEADER", "WEBSOCKET_VERSION", "ApiError", "Blob", "HomeChange", "Link", "Names",
           "Said", "SettingsChange", "Stream", "absent_setting", "asks_upgrade", "batch", "body",
           "event_handshake", "handshake_refusal", "home_change", "limit", "no_socket", "not_upgraded", "read_of",
           "same_origin", "send_json", "settings_change", "socket_said", "unguarded", "unread"]

# The header every request that changes something carries: a page of another site cannot set it without a preflight,
# which fails (no ``Access-Control-*`` is ever answered).
POST_GUARD_HEADER = "x-cad-viewer"
# The methods that change something: each must carry the guard header.
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# The header naming the version of a document the bytes of an answer are (a kernel document's ``source``).
VERSION_HEADER = "x-cad-version"
# A document's files are served as data, never as pages. Opened straight in the browser, one is a
# sandboxed document that runs no script and has an origin of its own -- a robot description's XML
# can carry an XHTML <script>, which would otherwise run as the viewer, its routes and their guard
# header in reach -- and ``nosniff`` keeps a browser from reading it as anything but its type. The
# viewer's renderers fetch these bytes, and neither header applies to a fetch.
RAW_FILE_HEADERS = (("x-content-type-options", "nosniff"), ("content-security-policy", "default-src 'none'; sandbox"))
# A change to what the home shows is a small JSON body, but a board's or a schematic's picture, which travels as
# base64 in it: 512 KiB of PNG, and room for the rest, an earlier release's page's second picture included (its dark
# theme's, which is not read).
HOME_BODY_LIMIT = 1536 * 1024
# The changes a page makes to what the home shows (``POST /api/home``), each with what it takes beside its id.
HOME_ACTIONS = {"star": (), "unstar": (), "opened": (), "picture": ("png", "version")}
# The ceiling of a settings change, and the sections one takes (``GET /api/settings`` answers each).
SETTINGS_BODY_LIMIT = 4096
SETTINGS_SECTIONS = ("background", "community", "grid", "language", "navigation", "theme", "telemetry", "auto_update",
                     "share", "whats_new", "notices")
_SETTINGS_SHAPE = ("a settings change is {\"background\"?: {\"mode\"}, \"community\"?: {\"donate\"?, \"discord\"?}, "
                   "\"grid\"?: {\"show\"}, \"language\"?: {\"locale\"}, "
                   "\"navigation\"?: {\"gizmo\"}, \"theme\"?: {\"mode\"}, \"telemetry\"?: {\"share\"}, "
                   "\"auto_update\"?: {\"on\"}, \"share\"?: {\"on\"}, \"whats_new\"?: {\"seen\"}, "
                   "\"notices\"?: {\"dismissed\"}}")
# A section a service answers null because it has none of it, and what a change of it is refused with (409).
_ABSENT_SETTINGS = {"auto_update": ("this cad does not update itself", "it is updated the way it was installed"),
                    "share": ("this service shares each document by its own switch",
                              "share a document with POST /api/documents/<id>/share {\"shared\": true}"),
                    "telemetry": ("this viewer keeps no usage stats",
                                  "change it in Settings on CAD's page in your browser")}
# The status a refused preview of a model's parameters is answered with, by its ``code``
# (``cad._engine.parameters.CODES``): 400 for a request that names what the model has not or gives a value it
# does not take -- the same request fails again --; 409 for one the model's state refuses now -- no live worker
# that recorded where its parameters are, one the code does not spell as a number, a script changed since its
# run, a build of it running, a build at those values that failed.
PARAMETER_STATUS = {"unknown_parameter": 400, "not_a_number": 400, "out_of_range": 400, "no_worker": 409,
                    "not_writable": 409, "script_changed": 409, "busy": 409, "build_failed": 409}
# The features a backend may have, by the backend's member of each (``backend.Backend``), the one list of them. First,
# the key ``GET /api/server``'s ``features`` names it by: one for each the backend has, its descriptor the feature's
# own (``backend.Feature.offers``); a key that is not there is a feature it has none of. Then what a route of it is
# said to be of, where the backend has none (``app.absent``).
FEATURES = {"computer": ("computer", "a computer's own files, file manager, clipboard and chooser"),
            "open_in": ("openIn", "the apps a computer opens a document's files in"),
            "projects": ("projects", "folders opened as projects"),
            "previews": ("previews", "a model built at other values of its parameters"),
            "update": ("update", "an update cad runs of itself"),
            "usage": ("usage", "usage counted"),
            "account": ("account", "an account's documents, sent to it and shared from it"),
            "tasks": ("tasks", "CAD work run as tasks"),
            "feedback": ("feedback", "a person's feedback, sent on to the project")}


def send_json(response, status: int, payload, headers=()) -> None:
    """``payload`` as the JSON answer of ``status``, with ``headers`` beside it."""
    headers = tuple(headers)
    if not headers:
        return response.send_json(status, payload)
    response.send_bytes(status, json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                        "application/json; charset=utf-8", headers)


class ApiError(Exception):
    """An API request refused: its status, what is wrong (``error``) and what to do (``hint``), the
    answer every route gives (``{"error", "hint"}``, and any ``extra`` keys)."""

    def __init__(self, status: int, error: str, hint: str, headers=(), **extra) -> None:
        super().__init__(error)
        self.status, self.error, self.hint, self.headers, self.extra = status, error, hint, tuple(headers), extra

    @classmethod
    def method(cls, method: str, path: str, allowed) -> "ApiError":
        """The 405 of a route ``method`` does not reach, naming the methods it takes."""
        allowed = tuple(allowed)
        named = ", ".join((*allowed, "HEAD") if "GET" in allowed else allowed)
        return cls(405, f"{method} is not allowed on {path}", f"use {' or '.join(allowed)}", [("allow", named)])

    def send(self, response) -> None:
        send_json(response, self.status, {"error": self.error, "hint": self.hint, **self.extra}, self.headers)


def _versioned(version: str | None) -> tuple[tuple[str, str], ...]:
    return ((VERSION_HEADER, version),) if version is not None else ()


@dataclass(frozen=True)
class Stream:
    """A file's bytes, streamed from ``path`` as ``content_type`` (a range of them where the request asks for one):
    how a computer answers bytes it has as a file (``backend.Bytes``). Their ``version`` is said as given; or, with
    ``stamped``, as that says it of the file opened (its ``os.stat_result``), with an ``etag`` of it."""

    path: Any
    content_type: str
    version: str | None = None
    stamped: Callable[[os.stat_result], str] | None = None

    def send(self, response, headers: Iterable[tuple[str, Any]] = ()) -> None:
        if self.stamped is not None:
            return response.stream_file(self.path, os.stat(self.path), self.content_type, tuple(headers),
                                        version_of=self.stamped)
        response.stream_file(self.path, os.stat(self.path), self.content_type,
                             (*headers, *_versioned(self.version)))


@dataclass(frozen=True)
class Blob:
    """Bytes a service holds, answered themselves as ``content_type`` (``backend.Bytes``): of ``version`` where
    they are a document's, named by ``etag`` where they have a name of their own."""

    data: bytes
    content_type: str
    version: str | None = None
    etag: str | None = None

    def send(self, response, headers: Iterable[tuple[str, Any]] = ()) -> None:
        response.send_bytes(200, self.data, self.content_type, (*headers, *_versioned(self.version)), etag=self.etag)


@dataclass(frozen=True)
class Link:
    """Bytes answered by a short-lived link to them (``307``): how the hosted service answers what a function
    cannot carry (``backend.Bytes``). The link's own answer says their type and what else goes with them; this one
    says their ``version``."""

    url: str
    version: str | None = None

    def send(self, response, headers: Iterable[tuple[str, Any]] = ()) -> None:
        response.send_empty(307, [("location", self.url), ("cache-control", "no-store"), *_versioned(self.version)])


def unguarded(request) -> ApiError | None:
    """The refusal of a request that changes something and carries no guard header (403), before any route is
    looked for; None for one that may go on."""
    if request.method not in CHANGING_METHODS or request.header(POST_GUARD_HEADER):
        return None
    return ApiError(403, f"missing {POST_GUARD_HEADER} header (cross-site {request.method} blocked)",
                    f"send '{POST_GUARD_HEADER}: 1'")


def limit(request, most: int) -> None:
    """A body over ``most`` bytes refused (413): by the length it says, before any of it is read, and by what it
    sent; 400 for a ``Content-Length`` that is no number."""
    said = (request.header("content-length") or "0").strip()
    if not (said.isascii() and said.isdigit()):
        raise ApiError(400, "the request's Content-Length is not a number", "send the body's length in bytes")
    if int(said) > most or len(request.body() or b"") > most:
        raise ApiError(413, f"the request's body is over {most} bytes", "send less", [("connection", "close")])


def body(request, most: int) -> Any:
    """The request's JSON body, of ``most`` bytes at most (``limit``); ``{}`` where it sent none."""
    limit(request, most)
    return json.loads(request.body() or b"{}")


@dataclass(frozen=True)
class HomeChange:
    """A change to what the home shows that passed its checks (``home_change``): its ``action``, the ``id`` of the
    document it is of and, of a ``picture``, its ``png`` (the bytes) and the ``version`` of the file it was drawn
    at."""

    action: str
    id: str
    png: bytes | None = None
    version: str | None = None


def home_change(payload: Any) -> HomeChange:
    """A change to what the home shows (``POST /api/home``'s body), checked as far as its shape goes, before any
    document is looked for: its action (``HOME_ACTIONS``) and the id of the document it is of, with nothing beside
    what the action takes; and of a picture, the version of the file it was drawn at and the picture itself (a
    small PNG, base64)."""
    from cad._engine.ids import is_id

    if type(payload) is not dict or payload.get("action") not in HOME_ACTIONS:
        raise ValueError(f"a change to the home is {{\"action\": {' | '.join(HOME_ACTIONS)}, \"id\"}}")
    action, ident = payload["action"], payload.get("id")
    takes = ("action", "id", *HOME_ACTIONS[action])
    if not set(payload) <= set(takes):
        raise ValueError(f"{action} takes {', '.join(takes[1:])}")
    if not is_id(ident):
        raise ValueError(f"{ident!r} is not a document id")
    if action != "picture":
        return HomeChange(action, ident)
    from cad._viewer.home import picture_png

    version = payload.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError("a picture takes the version of the file it was drawn at: its x-cad-version")
    return HomeChange(action, ident, picture_png(payload.get("png")), version.strip('"'))


def read_of(held: Any, listed: Any) -> dict[str, Any]:
    """A document's read (``GET /api/documents/<id>``), the one answer for every type and every service: its ``id``,
    ``kind`` and ``name`` (its file's: ``backend.Held``), and what its backend lists of it (``backend.Listed``): its
    ``version`` (its files' together) and ``files`` (``{"name", "size", "version"}`` each, its own first), its
    type's ``facts`` where it has any, its ``parameters`` where it records any, and what the backend knows of it
    beside (a computer's ``local``; an account's ``source``, and what its owner alone reads). And what a page may
    ask of it, which its type says: ``artifacts``, the kinds of piece made of it for a page and the version they are
    of (its own file's, or the document's where they are made of every file it is: ``Type.whole``), and
    ``exports``, the formats it is written as and the one that is its own file as it is; neither where it has
    none."""
    from cad._documents import of

    type_ = of(held.kind)
    answer = {"id": held.id, "kind": held.kind, "name": held.name, "version": listed.version, "files": listed.files}
    if type_.pieces_made():
        answer["artifacts"] = {"kinds": list(type_.pieces_made()),
                               "version": listed.version if type_.whole() else listed.files[0]["version"]}
    if type_.exports():
        own = next((format for format in type_.exports() if type_.own(format)), None)  # noqa: A001 - the route's word
        answer["exports"] = {"formats": list(type_.exports()), **({"own": own} if own else {})}
    if listed.facts:
        answer["facts"] = listed.facts
    if listed.parameters is not None:
        answer["parameters"] = listed.parameters
    answer.update(listed.more)
    return answer


# --- the event socket: GET /api/events -------------------------------------------------------------------------------

# What a page may say on its event socket, the refusal of a message that is neither.
SOCKET_SAYS = ('a message is {"watch": {"documents": [<id>], "places": [<place>]}, "cursor": <string or null>} or '
               '{"keepalive": true}')
# A preview's own part of its id, ``<id>~preview-<token>``.
PREVIEW_TOKEN = re.compile(r"preview-[0-9a-f]{16}")
# The one version of the WebSocket protocol spoken (RFC 6455).
WEBSOCKET_VERSION = "13"
_UPGRADE_HINT = f"open it as a WebSocket of version {WEBSOCKET_VERSION} (RFC 6455)"


def not_upgraded() -> ApiError:
    """``GET /api/events`` asked as a plain read: the events are a WebSocket, and nothing else answers them."""
    return ApiError(426, "the events are a WebSocket: GET /api/events, upgraded",
                    f"{_UPGRADE_HINT}; a proxy in front of the service must pass the upgrade on",
                    [("upgrade", "websocket"), ("connection", "Upgrade")])


def asks_upgrade(request) -> bool:
    """Whether ``request`` asks to become a WebSocket (``Upgrade: websocket``, ``Connection: upgrade``)."""
    def tokens(value: str) -> set[str]:
        return {token.strip().lower() for token in (value or "").split(",") if token.strip()}

    return "websocket" in tokens(request.header("upgrade")) and "upgrade" in tokens(request.header("connection"))


def handshake_refusal(request) -> ApiError | None:
    """Why an upgrade ``request`` cannot be answered as the RFC's opening handshake (RFC 6455): a method other
    than GET, a version other than 13 (426, naming the one spoken), a key that is not 16 bytes in base64; None for
    one that can."""
    import base64
    import binascii

    if request.raw_method != "GET":
        return ApiError(400, f"a WebSocket opens with GET, not {request.raw_method}", _UPGRADE_HINT)
    if request.header("sec-websocket-version").strip() != WEBSOCKET_VERSION:
        return ApiError(426, f"this service speaks WebSocket version {WEBSOCKET_VERSION}", _UPGRADE_HINT,
                        [("sec-websocket-version", WEBSOCKET_VERSION)])
    try:
        key = base64.b64decode(request.header("sec-websocket-key").strip(), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 16:
        return ApiError(400, "Sec-WebSocket-Key is not 16 bytes in base64", _UPGRADE_HINT)
    return None


def no_socket() -> ApiError:
    """A handshake where there is no connection to hand over to a socket: an answer that is one body, sent once."""
    return ApiError(400, "an event socket needs a connection of its own", "read the documents' routes instead")


def same_origin(request) -> bool:
    """Whether an event socket's handshake comes from the service's own page: no ``Origin`` (no browser's page: a
    program, held to the credential alone), or one whose host and port are the request's own ``Host``, or the first
    ``X-Forwarded-Host`` (what a proxy in front of the service says it was asked as). A page can set neither header
    on a WebSocket's handshake."""
    from urllib.parse import urlsplit

    origin = request.header("origin").strip()
    if not origin:
        return True

    def authority(scheme: str, netloc: str) -> tuple[str, int | None] | None:
        try:
            parts = urlsplit(f"{scheme}://{netloc.strip()}")
            port = parts.port or {"http": 80, "https": 443}.get(scheme)
        except ValueError:
            return None
        return (parts.hostname or "", port) if parts.hostname else None

    try:
        said = urlsplit(origin)
    except ValueError:
        return False
    if said.scheme not in ("http", "https") or said.path or said.query:
        return False
    page = authority(said.scheme, said.netloc)
    asked = [request.header("host"), request.header("x-forwarded-host").split(",")[0]]
    return page is not None and any(authority(said.scheme, host) == page for host in asked if host.strip())


def event_handshake(request) -> None:
    """An event socket's handshake held to its own gates, after the credential: its address names nothing but the
    ``token`` every route takes (400: what is watched is in the messages), and, as no browser holds a WebSocket to
    the same-origin policy, a browser's ``Origin`` is the service's own (403, ``same_origin``)."""
    unknown = sorted({name for name, _value in request.query if name != "token"})
    if unknown:
        raise ApiError(400, f"the event socket names what it watches in its messages, not in {', '.join(unknown)}",
                       'send {"watch": {"documents": [...], "places": [...]}, "cursor": null} once it opens')
    if not same_origin(request):
        raise ApiError(403, f"a page of {request.header('origin')} may not open this service's event socket",
                       "open it from the service's own page")


@dataclass(frozen=True)
class Said:
    """What a page said on its event socket (``socket_said``): a ``keepalive``, else what it watches -- the
    ``documents`` and the ``places`` of the home, as it named them -- and the ``cursor`` it holds."""

    keepalive: bool = False
    documents: tuple[str, ...] = ()
    places: tuple[str, ...] = ()
    cursor: str | None = None


def socket_said(message: Any) -> Said | None:
    """A page's message on its event socket, read: ``{"watch": {"documents"?: [<id>], "places"?: [<place>]},
    "cursor"?: <string or null>}`` or ``{"keepalive": true}``; None for one that is neither (``SOCKET_SAYS``)."""
    try:
        said = json.loads(message) if isinstance(message, str) else None
    except ValueError:
        said = None
    if not isinstance(said, dict):
        return None
    if set(said) == {"keepalive"}:
        return Said(keepalive=True)
    watch = said.get("watch") if set(said) <= {"watch", "cursor"} else None
    if not isinstance(watch, dict) or not set(watch) <= {"documents", "places"}:
        return None
    named = [watch.get(key, []) for key in ("documents", "places")]
    if not all(isinstance(listed, list) and all(isinstance(each, str) for each in listed) for listed in named):
        return None
    cursor = said.get("cursor")
    if not (cursor is None or isinstance(cursor, str)):
        return None
    return Said(False, tuple(named[0]), tuple(named[1]), cursor)


def batch(events: Iterable[dict[str, Any]], cursor: str | None, refused: Iterable[dict[str, Any]] = ()
          ) -> dict[str, Any]:
    """What an event socket says, and what a caller that holds no socket reads: ``{"events": [{"event", "data"}],
    "cursor"}``, the cursor to give next, and ``refused`` beside them where a name was none."""
    answer: dict[str, Any] = {"events": list(events), "cursor": cursor}
    refused = list(refused)
    if refused:
        answer["refused"] = refused
    return answer


def unread(cursor: str | None) -> dict[str, Any]:
    """The batch that answers a message a socket cannot read: nothing changes, and it is told what one is."""
    return batch([], cursor, [{"kind": "watch", "error": SOCKET_SAYS}])


@dataclass(frozen=True)
class Names:
    """What a reader of the events names, checked (``of``): the ``documents`` by id and the ``places`` of the
    home that stand, each once, in the order given, and what was ``refused`` of the rest."""

    documents: tuple[str, ...]
    places: tuple[str, ...]
    refused: tuple[dict[str, Any], ...] = ()

    @classmethod
    def of(cls, documents: Iterable[Any], places: Iterable[Any], exports: Iterable[Any] = (),
           most: int | None = None) -> "Names":
        """The names a socket's watch or a caller without one gives, each checked by its shape alone: a document's
        id or a preview's (``<id>~preview-<token>``), a place of the home (``home.parse_place``). A name that is
        none of these, every export job (an earlier release's page's: no service runs one), and each document past
        ``most`` where a backend reads so many at most, is left out and said in ``refused``, ``{"kind": "document"
        | "place" | "export", "name", "error"}``, and the rest stand."""
        from cad._engine.ids import is_id
        from cad._viewer.home import parse_place

        refused: list[dict[str, Any]] = []
        idents: list[str] = []
        for ident in dict.fromkeys(documents):
            base, mark, token = str(ident).partition("~")
            if not is_id(base) or (mark and not PREVIEW_TOKEN.fullmatch(token)):
                refused.append({"kind": "document", "name": ident,
                                "error": f"{ident!r} is not a document id, nor a preview's (<id>~preview-<token>)"})
            elif most is not None and len(idents) == most:
                refused.append({"kind": "document", "name": ident,
                                "error": f"one reader names at most {most} documents: {ident} is one more"})
            else:
                idents.append(ident)
        checked: list[str] = []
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


# --- the settings ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SettingsChange:
    """A settings change that passed its checks (``settings_change``): the ``sections`` it carries as they came (each
    one's own module's to keep), the theme's ``mode`` where it chose one (None: none chosen, nothing to change), the
    ``switches`` it sets (``auto_update``, ``share``: on or off) and whether usage stats are shared (``telemetry``,
    None where it says nothing of them)."""

    sections: dict[str, Any]
    mode: str | None = None
    switches: dict[str, bool] = field(default_factory=dict)
    telemetry: bool | None = None


def settings_change(payload: Any) -> SettingsChange:
    """A settings change (``PUT /api/settings``'s body) checked whole, before anything is written: part of what
    ``GET`` answers, each section by its own module's rule. It takes what ``GET`` answers back: the telemetry's
    read-only ``reason``, ``policy`` and ``saved`` ride along, and a null section, theme or theme mode changes
    nothing. What a service then cannot do of it is that service's to refuse (``absent_setting``)."""
    from cad._state import background, community, grid, language, navigation, theme
    from cad._update import notices
    from cad._viewer import whats_new

    if type(payload) is not dict or not set(payload) <= set(SETTINGS_SECTIONS):
        raise ValueError(_SETTINGS_SHAPE)
    switches = {}
    for name in ("auto_update", "share"):
        if payload.get(name) is not None:
            value = payload[name]
            if type(value) is not dict or set(value) != {"on"} or not isinstance(value["on"], bool):
                raise ValueError(f"a{'n' if name == 'auto_update' else ''} {name} change is {{\"on\": true or false}}")
            switches[name] = value["on"]
    # A theme put back as it was read, none chosen (``{"mode": null}``), changes nothing.
    chosen = payload.get("theme")
    if chosen is not None and not (type(chosen) is dict and set(chosen) == {"mode"}
                                   and (chosen["mode"] is None or chosen["mode"] in theme.MODES)):
        raise ValueError(f"a theme change is {{\"mode\": one of {', '.join(theme.MODES)}}}")
    for name, check in (("background", background.check), ("community", community.check),
                        ("language", language.check), ("navigation", navigation.check), ("grid", grid.check),
                        ("whats_new", whats_new.check), ("notices", notices.check)):
        if name in payload:
            check(payload[name])
    share = None
    if payload.get("telemetry") is not None:
        telemetry = payload["telemetry"]
        if type(telemetry) is not dict or not isinstance(telemetry.get("share"), bool) \
                or not set(telemetry) <= {"share", "reason", "policy", "saved"}:
            raise ValueError("a telemetry change is {\"share\": true or false}")
        share = telemetry["share"]
    return SettingsChange(payload, chosen["mode"] if chosen is not None else None, switches, share)


def absent_setting(name: str) -> ApiError:
    """The refusal of a change to a section this service has none of (409): ``auto_update`` where cad does not
    update itself, ``share`` where no switch says whether documents are shared to a remote at all, ``telemetry``
    where no usage stats are kept."""
    error, hint = _ABSENT_SETTINGS[name]
    return ApiError(409, error, hint)
