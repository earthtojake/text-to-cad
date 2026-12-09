"""The API's wire, said once: what a request must carry and how it is refused, whichever service answers it.

A computer's viewer service (``cad._viewer.http_app``) and the hosted service answer one API. What that API fixes is
here, so neither side writes it again and neither can drift from the other: the header a change carries and the methods
that change something, the refusal every route answers (``ApiError``: ``{"error", "hint"}``), the ways bytes
are answered (``Stream``, ``Blob``, ``Link``) and the headers that go with them, a body under its route's ceiling
(``limit``, and ``body``, which reads its JSON), a change to the home and a change of the settings as
each is checked before either service acts on it (``home_change``, ``settings_change``), the settings a service has
not, refused (``absent_setting``), what a service says it does for who asks (``capabilities``) and the status of a
preview refused (``PARAMETER_STATUS``). ``docs/design/wire-format.md`` is the prose of it.

A check here is of a request's shape alone: it reads no file and no store, so it answers the same on every service.
What a service then does with a request that passed, and what it refuses because of what it holds, is that
service's.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

__all__ = ["CAPABILITIES", "CHANGING_METHODS", "HOME_ACTIONS", "HOME_BODY_LIMIT", "PARAMETER_STATUS",
           "POST_GUARD_HEADER", "RAW_FILE_HEADERS", "SETTINGS_BODY_LIMIT", "SETTINGS_SECTIONS", "VERSION_HEADER",
           "ApiError", "Blob", "HomeChange", "Link", "SettingsChange", "Stream", "absent_setting", "body",
           "capabilities", "home_change", "limit", "read_of", "send_json", "settings_change", "unguarded"]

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
# What a service says it does for who asks (``GET /api/server``'s ``capabilities``), each true or false: a chooser for
# the home's Import (``pick``), one that takes a file or a folder at once (``pickAny``), a file manager Reveal opens
# (``reveal``), the page's link (``link``), usage counted (``activity``), documents that are a signed-in account's
# (``account``), projects (``projects``) and a document's files opened in this computer's apps (``openIn``).
CAPABILITIES = ("pick", "pickAny", "reveal", "link", "activity", "account", "projects", "openIn")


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


def capabilities(**has: bool) -> dict[str, bool]:
    """``GET /api/server``'s ``capabilities``: every key (``CAPABILITIES``), true for those ``has`` says, so a
    service says each one and no service says another."""
    unknown = sorted(set(has) - set(CAPABILITIES))
    if unknown:
        raise ValueError(f"no capability {', '.join(unknown)}: they are {', '.join(CAPABILITIES)}")
    return {name: bool(has.get(name, False)) for name in CAPABILITIES}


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
    beside (a computer's ``local``; an account's ``source``, and what its owner alone reads)."""
    answer = {"id": held.id, "kind": held.kind, "name": held.name, "version": listed.version, "files": listed.files}
    if listed.facts:
        answer["facts"] = listed.facts
    if listed.parameters is not None:
        answer["parameters"] = listed.parameters
    answer.update(listed.more)
    return answer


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
