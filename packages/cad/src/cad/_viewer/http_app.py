"""The HTTP contract: both browser gates, the API's routes (``/api``), the event socket (``watcher.py``), the SPA, and
the hand-over to an earlier release's open page (``HANDOVER_ROUTE``).

The API has no version number: the page, the CAD app and the viewer service are one release's, and ship together. The one
address outside it is what a page of an earlier release, open in a tab while cad updates, asks to learn that the
viewer service it reads is another one now (``handover``).

The viewer service authenticates network requests before this router runs. MCP calls
reach the same router in process through an authenticated session. Two additional
browser gates defend against cross-origin requests:

* Host validation refuses a request whose Host names anything but
  127.0.0.1/localhost/::1 — the DNS-rebinding case, where an attacker domain
  re-resolves to loopback and the browser treats us as same-origin. Skipped when
  bound non-loopback, matching Jupyter's ``allow_remote_access``.
* Every request that changes something -- a POST, PUT, PATCH or DELETE (``CHANGING_METHODS``:
  the model library, a person's settings, an export) -- requires an ``x-cad-viewer``
  header. A cross-origin POST whose params ride the query string is otherwise a no-preflight
  "simple request"; a custom header forces a preflight instead.

No ``Access-Control-*`` headers are served here, deliberately: their absence is what
makes the same-origin policy block cross-origin reads and what makes that
preflight fail. Do not add them; nor does the viewer service in front of this router.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import stat
import sys
import time
from pathlib import Path

from cad._engine.ids import canonical, is_id

from .backend import absolute_path
from .content_types import content_type_for_path, content_type_for_static_asset, extension_of
from .encoding import UriError, strict_decode_uri_component
from .scanner import VIEWER_EXTENSIONS, is_document_file, node_basename, to_posix_path

from .kinds import XBF, file_kind
from .pages import PAGE_PREFIX, document_page
from .projects import Projects, Refused, locate, public
from .response import VERSION_HEADER
from cad._state.folder import stamp

__all__ = [
    "ApiError",
    "CadApp",
    "Caller",
    "POST_GUARD_HEADER",
    "hostname_only",
    "host_is_allowed",
    "read_viewer_version",
    "identity_token",
]

import contextvars
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

_WATCHER_LOCK = threading.Lock()


@dataclass(frozen=True)
class Caller:
    """Who a request on the viewer service's one router comes from where that is not the browser page: an MCP session's view
    (``cad._mcp``), whose requests reach the router in process. What is the session's own and not the router's:
    the recorder its use is counted by (``analytics``, its agent app's) and whose answer a telemetry change is
    (``consent_by``) and the folder its agent works in, which a Quick Edit names files from (``start``). Its reads
    never say a browser page shows a document (``page``). In force for the requests it sends (``CadApp.serving``)."""

    analytics: Any
    start: str
    consent_by: str = "app"


# The caller of the request this thread serves, where it is not the router's own page (``CadApp.serving``).
_CALLER: contextvars.ContextVar[Caller | None] = contextvars.ContextVar("cad_caller", default=None)

POST_GUARD_HEADER = "x-cad-viewer"
# A change to what the home shows is a small JSON body, but a board's or a schematic's picture, which travels as
# base64 in it: 512 KiB of PNG, and room for the rest, an earlier release's page's second picture included (its dark
# theme's, which is not read).
_LIBRARY_BODY_LIMIT = 1536 * 1024
# The changes a page makes to what the home shows (``POST /api/home``), each with what it takes beside its id.
_HOME_ACTIONS = {"star": (), "unstar": (), "opened": (), "picture": ("png", "version")}


_CAD_EXTENSIONS = ", ".join(sorted(VIEWER_EXTENSIONS))
_LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})


def _release() -> str:
    from cad import __version__

    return __version__


def _is_file(path: object) -> bool:
    """Whether ``path`` names a file there now (a model's script may be ephemeral, or gone since)."""
    return isinstance(path, str) and bool(path) and os.path.isfile(path)

def hostname_only(host_header) -> str:
    value = str(host_header or "").strip()
    if value.startswith("["):
        end = value.find("]")
        return (value[1:end] if end != -1 else value).lower()
    index = value.rfind(":")
    if index != -1 and _is_ascii_digits(value[index + 1 :]):
        return value[:index].lower()
    return value.lower()


def _loopback(name: str) -> bool:
    """Whether ``name`` (no port) is this computer's own: one of loopback's names, or an address of loopback's (all
    of 127/8, ``::1``)."""
    if name in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def host_is_allowed(host_header, bound_host) -> bool:
    """DNS-rebinding defense.

    The NAME is compared, never the port: the attack requires a non-local name,
    and ignoring the port keeps odd-port instances and the dev proxy working.
    Skipped when the operator bound an interface that is not loopback — they have
    deliberately left the loopback trust model; any loopback address keeps it,
    and the Host it is reached by is then a loopback name or address. An absent
    Host header is allowed: HTTP/1.0 clients omit it, and the browser (the threat
    this exists for) always sends it.
    """
    # The bound host is an address or name with no port after it: an IPv6 one's last group is none (``::1``).
    bound = str(bound_host or "").strip()
    if not _loopback((bound[1:-1] if bound.startswith("[") and bound.endswith("]") else bound).lower()):
        return True
    if not str(host_header or "").strip():
        return True
    return _loopback(hostname_only(host_header))


def read_viewer_version() -> str:
    """The installed server distribution's version, ``""`` when there is no metadata.

    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        return str(version("cad") or "")
    except PackageNotFoundError:
        return ""
    except Exception:  # noqa: BLE001 - a metadata read that fails tells us nothing
        return ""


def _identity_files(base_dir, suffix: str) -> tuple[str, list[str]]:
    base = os.path.realpath(os.fspath(base_dir))
    files = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(name for name in dirnames if name != "__pycache__")
        for filename in filenames:
            if not suffix or filename.endswith(suffix):
                files.append(os.path.join(dirpath, filename))
    return base, sorted(files)


def _update_identity_digest(digest, base_dir, *, suffix: str = "") -> None:
    """Add one runtime tree's path, names and bytes to ``digest``."""
    base, files = _identity_files(base_dir, suffix)
    digest.update(os.fsencode(base))
    digest.update(b"\0")
    for file_path in files:
        digest.update(os.fsencode(os.path.relpath(file_path, base)))
        digest.update(b"\0")
        try:
            with open(file_path, "rb") as handle:
                while chunk := handle.read(64 * 1024):
                    digest.update(chunk)
        except OSError as error:
            # A tree changing under the walk must not accidentally match a
            # resident. The next stable launch computes the stable identity.
            digest.update(f"!{type(error).__name__}:{error.errno}".encode("ascii"))
        digest.update(b"\0")


# What a page's address answers where no client is built (``_serve_dist``): the sentence ``cad viewer`` says.
NOT_BUILT = "The viewer client is not built; build apps/web or install the cad wheel"


def identity_token(dist_dir: str) -> str:
    """Identity of the Python runtime and exact built client this viewer service uses.

    Computed once per page session. It lets a page notice a changed backend
    or built client; it does not select, replace or restart a process.
    """
    package_dir = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    _update_identity_digest(digest, package_dir, suffix=".py")
    collation = package_dir / "_viewer" / "collation.json"
    if collation.is_file():
        _update_identity_digest(digest, collation.parent, suffix=".json")
    if dist_dir:
        _update_identity_digest(digest, dist_dir)
    else:
        digest.update(b"no-client\0")
    return f"{read_viewer_version()}:{digest.hexdigest()}"


def _is_ascii_digits(value: str) -> bool:
    """JS ``/^\\d+$/``: ASCII only.

    ``str.isdigit()`` is Unicode-aware and would treat ``[::1]:٢`` as a port.
    """
    return bool(value) and value.isascii() and value.isdigit()


# A project's files are served as data, never as pages. Opened straight in the browser, one is a
# sandboxed document that runs no script and has an origin of its own -- a robot description's XML
# can carry an XHTML <script>, which would otherwise run as the viewer, its routes and their guard
# header in reach -- and ``nosniff`` keeps a browser from reading it as anything but its type. The
# viewer's renderers fetch these bytes, and neither header applies to a fetch.
RAW_FILE_HEADERS = (("x-content-type-options", "nosniff"), ("content-security-policy", "default-src 'none'; sandbox"))
# Every page the viewer service answers may be framed by its own origin alone.
PAGE_HEADERS = (("content-security-policy", "frame-ancestors 'self'"),)
# What a page two segments deep is given first in its head, so the build's relative asset URLs (``./assets/...``)
# resolve from the root, as they do from ``/``: after its ``<head>``, else (a head left implicit) its doctype.
_PAGE_BASE = b'<base href="/">'
_HEAD = re.compile(rb"<head\b[^>]*>", re.IGNORECASE)
_DOCTYPE = re.compile(rb"\s*<!doctype\b[^>]*>", re.IGNORECASE)


def with_page_base(page: bytes) -> bytes:
    """The client's ``index.html`` with ``<base href="/">`` first in its head (``_PAGE_BASE``)."""
    head = _HEAD.search(page) or _DOCTYPE.match(page)
    at = head.end() if head is not None else 0
    return page[:at] + _PAGE_BASE + page[at:]


def _working_folder() -> str:
    """The folder this process runs in, or the home folder once that one has been deleted."""
    try:
        return os.getcwd()
    except OSError:
        return os.path.expanduser("~")


# The methods that change something: each must carry the guard header (``POST_GUARD_HEADER``).
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# What to do, said with an error of each status the routes' funnel answers.
# The API's families, each answered by ``_api``; a 404 names them (``_ROUTES_HINT``).
API_ROUTES = ("/api/documents", "/api/derived", "/api/events", "/api/home", "/api/projects", "/api/server",
              "/api/settings", "/api/local", "/api/look/environment")
_ROUTES_HINT = f"the viewer's routes are {', '.join(API_ROUTES[:-1])} and {API_ROUTES[-1]}"
_FUNNEL_HINTS = {400: "fix the request as the error says", 404: "check the path or id", 413: "send less",
                 500: "this is a bug in cad's viewer: report it with the error"}
PREVIEW_MARK = "~preview-"
# A preview's own part of its id (``parameters.Previewing``'s token).
_PREVIEW_TOKEN = re.compile(r"preview-[0-9a-f]{16}")
# What a document's routes under /api are, said with a 404 among them.
_DOCUMENT_HINT = ("a document's routes are GET /api/documents/<id>, GET .../file?name=, GET .../thumbnail, "
                  "GET .../export?format=&version=, POST .../preview, and a GSL model's GET .../field and "
                  "GET .../field/textures/<name>")


def _field_hint(status: int, error: str) -> str:
    """What to do about a field the page cannot have (``fields.FieldAnswers``). gsl compiled the model but could not
    write its GPU shader (its own WGSL to GLSL step) is gsl's fault, not the model's: the commands on its mesh still
    work."""
    if status != 400:
        return _FUNNEL_HINTS.get(status, _ROUTES_HINT)
    if "WGSL to GLSL" in error:
        return ("the model compiles, but gsl could not write the viewer's shader of it: a fault in gsl, not in the "
                "model. `cad inspect FILE` and `cad snapshot FILE OUT.png` still work; report it to omega-core")
    return "fix the model as gsl says: `cad run gsl compile -t ast --no-meta -o - FILE` names the line"
# How long an event socket with nothing to say waits before it pings its page (``_event_socket``): well inside the
# minute a reverse proxy commonly lets a connection idle.
HEARTBEAT_SECONDS = 15.0
# How long an event socket waits for a change before it looks whether its page said something.
_SOCKET_LOOK = 0.25
# What a page may say on its event socket (``CadApp._event_socket``), and what it may watch.
_SOCKET_SAYS = 'a message is {"watch": {"documents": [<id>], "places": [<place>]}, "cursor": <string or null>} or {"keepalive": true}'


def _same_origin(request) -> bool:
    """Whether an event socket's handshake comes from this viewer's own page: no ``Origin`` (no browser's page: a
    program, held to the credential alone), or one whose host and port are the request's own ``Host``, or the
    ``X-Forwarded-Host`` a reverse proxy in front of the viewer says it was asked as. A page cannot set either header
    on a WebSocket's handshake."""
    from urllib.parse import urlsplit

    origin = request.header("origin").strip()
    if not origin:
        return True

    def authority(scheme: str, netloc: str) -> tuple[str, int] | None:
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


class _EventSocket:
    """One page's event socket (``CadApp._event_socket``) over its connection (``websocket.WebSocket``), served on its
    handler's thread until it ends: what the page watches, as one subscription of the watcher (``watcher.py``),
    replaced whole when the page says another, and the batches it is answered."""

    def __init__(self, app: "CadApp", socket) -> None:
        self.app, self.socket = app, socket
        self.subscription = None
        self.seq = 0
        self.said = time.monotonic()

    def send(self, batch: dict) -> bool:
        self.said = time.monotonic()
        return self.socket.send(json.dumps(batch, ensure_ascii=False, separators=(",", ":")))

    def cursor(self) -> str | None:
        return None if self.subscription is None else self.subscription.cursor(self.seq)

    def serve(self) -> None:
        from .websocket import GOING_AWAY, Closed

        watcher = self.app.watcher
        try:
            while True:
                if watcher.closed or watcher.stopping.is_set():
                    self.socket.close(GOING_AWAY, "the viewer stopped")
                    return
                if not self.socket.standing():
                    return
                try:
                    message = self.socket.receive(0.0 if self.subscription is not None else _SOCKET_LOOK)
                except Closed:
                    return
                if message is not None and not self.send(self.answer(message)):
                    return
                if self.subscription is not None:
                    events, self.seq = self.subscription.since(self.seq)
                    if events and not self.send({"events": [{"event": name, "data": data} for name, data in events],
                                                 "cursor": self.cursor()}):
                        return
                if time.monotonic() - self.said >= HEARTBEAT_SECONDS:
                    if not self.socket.ping():
                        return
                    self.said = time.monotonic()
                if self.subscription is not None:
                    self.subscription.wait(self.seq, _SOCKET_LOOK)
        finally:
            if self.subscription is not None:
                self.subscription.__exit__(None, None, None)

    def answer(self, message: str) -> dict:
        """The batch a page's ``message`` is answered with: a watch's, a keepalive's empty one, or a refusal."""
        try:
            said = json.loads(message)
        except ValueError:
            said = None
        if isinstance(said, dict) and set(said) == {"keepalive"}:
            return {"events": [], "cursor": self.cursor()}
        watch = said.get("watch") if isinstance(said, dict) and set(said) <= {"watch", "cursor"} else None
        names = None
        if isinstance(watch, dict) and set(watch) <= {"documents", "places"}:
            names = [watch.get(key, []) for key in ("documents", "places")]
            if not all(isinstance(listed, list) and all(isinstance(item, str) for item in listed) for listed in names):
                names = None
        cursor = said.get("cursor") if isinstance(said, dict) else None
        if names is None or not (cursor is None or isinstance(cursor, str)):
            return {"events": [], "cursor": self.cursor(), "refused": [{"kind": "watch", "error": _SOCKET_SAYS}]}
        refused: list = []
        documents, places, fixed = self.app._subjects(*names, [], refused)
        subscription = self.app.watcher.subscribe(self.app, documents, places, page=self.app.page)
        subscription.__enter__()  # the one it replaces is let go of after, so nothing it shares stops being watched
        before, self.subscription = self.subscription, subscription
        if before is not None:
            before.__exit__(None, None, None)
        events, self.seq, full = subscription.read(cursor)
        if full:
            events[1:1] = fixed
        batch: dict = {"events": [{"event": name, "data": data} for name, data in events], "cursor": self.cursor()}
        if refused:
            batch["refused"] = refused
        return batch
# The status a refused preview of a model's parameters is answered with, by its ``code``
# (``cad._engine.parameters.CODES``): 400 for a request that names what the model has not or gives a value it
# does not take -- the same request fails again --; 409 for one the model's state refuses now -- no live worker
# that recorded where its parameters are, one the code does not spell as a number, a script changed since its
# run, a build of it running, a build at those values that failed.
PARAMETER_STATUS = {"unknown_parameter": 400, "not_a_number": 400, "out_of_range": 400, "no_worker": 409,
                    "not_writable": 409, "script_changed": 409, "busy": 409, "build_failed": 409}
# This start of the viewer service: a page that sees another one (``GET /api/server``'s ``instance``, the ``engine`` event's) is
# served by a viewer service that restarted since it loaded. One per process, the viewer service's.
INSTANCE = secrets.token_hex(8)
# The hand-over to an earlier release's open page (``CadApp.handover``): the one route outside ``/api``'s own, which a
# page of 0.11 and before, and the CAD app's card of one, read to notice that the viewer service came back as another release.
HANDOVER_ROUTE = "/api/v1/server"


def send_json(response, status: int, payload, headers=()) -> None:
    """``payload`` as the JSON answer of ``status``, with ``headers`` beside it."""
    headers = tuple(headers)
    if not headers:
        return response.send_json(status, payload)
    response.send_bytes(status, json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                        "application/json; charset=utf-8", headers)


# What to do about a file the engine may not read (``_unreadable``).
UNREADABLE_HINT = ("another program may have it open, or be writing, syncing or scanning it: close it there or let "
                   "that finish, then open it again; else check that this account may read it")


def _unreadable(path: str, error: PermissionError) -> tuple[int, dict] | None:
    """The 403 of a file the engine may not read (``code`` ``unreadable``), when ``error`` is the
    refusal of the file itself: on Windows, another program holding it (``open`` says so as
    ``[Errno 13]``, as it says a denied account), or this account may not read it. Its person's to
    free, not a fault of its contents nor of cad's. None for a refusal of anything else."""
    named = getattr(error, "filename", None)
    if not named or canonical(os.fsdecode(named)) != canonical(path):  # as the engine spells the file it opened
        return None
    why = error.strerror or "permission denied"
    return 403, {"error": f"{path} cannot be read: {why[:1].lower()}{why[1:]}", "hint": UNREADABLE_HINT,
                 "code": "unreadable"}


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


class CadApp:
    """The viewer service's one router: ``handle(request, response)`` writes exactly one response.

    Unlike the Node app there is no "not mine" return: the Python server always
    serves the client itself, and the dev proxy forwards only the API (``/api``), so
    nothing else can be waiting behind this.

    One app serves every file on this machine, by absolute path (``backend``), over the engine's server (``server``:
    ``cad._engine.serve.Server``, which knows each file by id and holds what the engine read of it). The page names
    each document it shows by id, ``/p/<id>`` (``cad._engine.ids``): a file's once it is registered here (``remember``:
    by a launcher, a read by path, a project's folder). ``start`` is the folder of the most recent launch (the
    working folder by default): what its relative files were read from; it bounds nothing. Nothing here browses the
    disk: a page reads the files it is named and lists the folders of the projects a person opened (``projects.py``).
    The browser page's router and every MCP session's are this one (``EngineApp.default_app``); a session's requests
    are served as its own ``Caller``.
    """

    # The link for the viewer's page (``GET /api/local/link``): the page's own address
    # (``EngineApp.default_app``) and a CAD app card's Copy link (``mcp/http.py``). None: no link here.
    issue_link = None
    # Whether the web viewer's update button is offered (``engine_facts``): never by the router ``cad mcp`` serves the
    # CAD app with, whose release is the agent app's plugin's.
    updates = True

    def __init__(self, server, *, host: str, port: int, dist_dir: str = "", start: str | None = None,
                 identity: str | None = None):
        from cad._viewer.picker import available, takes_either

        from .reveal import available as reveal_available

        self.server = server
        # The browser page's router (``EngineApp.default_app``), whose reads say a page shows a document
        # (``serve.Server.in_page``); never an MCP session's request (``Caller``).
        self.page = False
        self._watcher = None
        self.start = to_posix_path(os.path.abspath(start if start is not None else _working_folder()))
        # Whether this computer has a chooser for the home's Import (``POST /api/local/pick``), and whether
        # one chooser takes a file or a folder there (a Mac's: ``{"any": true}``), so Import is one button; and
        # whether it has a file manager Reveal can open (``reveal.available``).
        self.pick = available()
        self.pick_any = self.pick and takes_either()
        self.reveal = reveal_available()
        self.host = host
        self.port = port
        # dist_dir is compared as a string prefix, so resolve it ONCE here and
        # never re-resolve at request time.
        self.dist_dir = os.path.abspath(dist_dir) if dist_dir else ""
        # Computed ONCE, at start (or handed in by the launcher, which computed it to ask the port):
        # the identity this instance announces is the identity of the code it is actually running.
        self.identity_token = identity if identity is not None else identity_token(self.dist_dir)
        self._library = None
        self._notes = None
        self._projects_store = None
        self._picker = None
        # A file a project's folder lists through a linked folder in it, by its id: the path it was reached by
        # (``projects.Projects.holding``), which its page and its library entry say it is in.
        self._reached_by: dict[str, str] = {}
        # A file a project's folder lists that is no document, by its id: its path, for Open in alone (``open_in``).
        self._listed: dict[str, str] = {}
        # The store of what pages draw of kernel documents (``derived.Store``), once a read asks for it.
        self._derived_store = None
        # What is made of a document where that store holds none (``making.Maker``), once a read asks for it.
        self._maker = None
        # Whether the home's pictures of the documents pages show are drawn here (``pictures.Pictures``, made once
        # one is asked for): the browser page's application's and the CAD app's, which say so; a test's where it asks.
        self.draws_pictures = False
        self._pictures = None
        # A GSL model's field, written by omega's gsl off the request and kept by its bytes (``fields.py``), once a
        # page asks for one.
        self._fields = None
        # The page's recorder; an MCP session's requests are counted by its own (``Caller``).
        self.analytics = None
        self.consent_by = "viewer"

    # What is a caller's own where one is served (``serving``), else this router's: its recorder, whose answer a
    # telemetry change is, the folder a Quick Edit names files from, and whether its reads are a browser page's.

    @property
    def analytics(self):
        caller = _CALLER.get()
        return self._analytics if caller is None else caller.analytics

    @analytics.setter
    def analytics(self, recorder) -> None:
        self._analytics = recorder

    @property
    def consent_by(self) -> str:
        caller = _CALLER.get()
        return self._consent_by if caller is None else caller.consent_by

    @consent_by.setter
    def consent_by(self, by: str) -> None:
        self._consent_by = by

    @property
    def start(self) -> str:
        caller = _CALLER.get()
        return self._start if caller is None else caller.start

    @start.setter
    def start(self, folder: str) -> None:
        self._start = folder

    @property
    def page(self) -> bool:
        return self._page and _CALLER.get() is None

    @page.setter
    def page(self, page: bool) -> None:
        self._page = page

    @staticmethod
    @contextmanager
    def serving(caller: Caller):
        """Serve what runs inside as ``caller``'s (``Caller``): the requests of an MCP session, on the viewer service's one
        router."""
        token = _CALLER.set(caller)
        try:
            yield
        finally:
            _CALLER.reset(token)

    def remember(self, path) -> str:
        """An on-disk file the page or a launcher opens, known by its id from now on (the engine's server keeps it):
        its id."""
        return self.server.remember(path)

    def file_of(self, ident: str) -> str | None:
        """The canonical path of the on-disk file of id ``ident`` the engine's server knows, else None."""
        return self.server.file_of(ident)

    def _file_of(self, ident: str) -> str | None:
        """The path of the file of id ``ident`` while it is there (``projects.locate``: a file this app was
        named, the library's, a project folder's), else None."""
        return locate(ident, self, self.library, self.projects)

    def _reached(self, file, ident) -> str | None:
        """The path the file of id ``ident`` was reached by: the one a page names (``file``) where it is not
        where the file is (a linked folder's), else the one a project's folder listed it by or its library entry
        keeps, either while it still reaches the file (``library.reaching``); None for none."""
        from cad._state.library import reaching

        if file:
            given = os.path.normpath(absolute_path(file))
            if os.path.normcase(given) != os.path.normcase(canonical(given)):
                return given
        path = self.file_of(ident) or ""
        entry = self.library.read()["files"].get(ident) or {}
        return reaching(self._reached_by.get(ident), path) or reaching(entry.get("reached"), path)

    def _project_of(self, reached, where) -> dict | None:
        """The project a document is in (``projects.py``) -- by the path it was ``reached`` by (the page's, else the
        one its library entry keeps: a file in a linked folder inside a project's is that project's), else by
        ``where`` it is --, as ``{"id", "name", "root", "folder"}``, ``folder`` the folder of it the document is in,
        below its root; None for a standalone one."""
        found = self.projects.holding(reached, where)
        if found is None:
            return None
        at = reached if reached and self.projects.of(reached, [found]) else where
        folder = to_posix_path(os.path.relpath(os.path.dirname(at), found["root"]))
        return {**{key: value for key, value in public(found).items() if key in ("id", "name", "root")},
                "folder": "" if folder == "." else folder}

    # --- gates ------------------------------------------------------------

    def _rejected_by_host_check(self, request, response) -> bool:
        host_header = request.header("host")
        if host_is_allowed(host_header, self.host):
            return False
        response.send_json(
            403,
            {
                "error": (
                    f"Host header '{hostname_only(host_header)}' is not a local name; "
                    "refusing (DNS-rebinding defense)"
                ),
                "hint": "open this page at 127.0.0.1 or localhost",
            },
        )
        return True

    def _rejected_as_cross_site_post(self, request, response) -> bool:
        if request.header(POST_GUARD_HEADER):
            return False
        response.send_json(
            403,
            {
                "error": f"missing {POST_GUARD_HEADER} header (cross-site {request.method} blocked)",
                "hint": f"send '{POST_GUARD_HEADER}: 1'",
            },
        )
        return True

    # --- static dist + SPA ------------------------------------------------

    def _serve_file(self, response, file_path, content_type, cache_control="no-store") -> bool:
        try:
            stat_result = os.stat(file_path)
        except (OSError, ValueError):
            # ValueError: a path carrying a NUL byte. Node's statSync throws
            # and the throw is caught, falling through to the SPA at 200.
            return False
        if not os.path.isfile(file_path):
            return False
        page = (content_type or "").startswith("text/html")
        response.stream_file(file_path, stat_result, content_type or "", PAGE_HEADERS if page else (), cache_control=cache_control)
        return True

    def _serve_dist(self, request, response) -> None:
        """Static dist + SPA fallback.

        The page lives at ``/`` and a document's at ``/p/<id>``, and nothing else here is a directory, so
        this is an ordinary static server: serve the file if the bundle has it, otherwise fall back to
        index.html — EXCEPT under ``/assets/``, where a miss must be a 404 rather than HTML, or a stale
        hashed bundle reference turns into an ES-module parse error instead of a readable status, and at
        any other address below the root (``/a/b``, ``/p/<id>/``). The page reads its scripts at
        ``./assets/`` (the build's base is relative, so the hosted service and the CAD app can serve it
        from roots of their own): a document's page, a folder deep, is given ``<base href="/">`` first in
        its head, so they resolve from the root (``_serve_page``). A document's page of a release before
        this address, ``/<id>`` -- a tab left open across an update reloads at it, and a link an agent or
        a person kept from one opens it -- is sent on to ``/p/<id>``, its query kept (a browser keeps the
        fragment).
        """
        if not self.dist_dir:
            # No built client. Answering here rather than joining against an
            # empty base is load-bearing: os.path.join("", x) resolves against
            # the CURRENT WORKING DIRECTORY, which would silently turn the
            # viewer into a static server for wherever it was launched from.
            # It says why, as ``cad viewer`` does: a page link from ``cad viewer`` leads here in a
            # checkout whose client is not built, and a bare "Not found" named nothing to fix.
            response.send_plain(404, NOT_BUILT)
            return
        pathname = request.path
        request_path = "/index.html" if pathname == "/" else pathname
        try:
            decoded = strict_decode_uri_component(request_path)
        except UriError:
            response.send_plain(400, "Bad request")
            return
        file_path = os.path.abspath(os.path.join(self.dist_dir, decoded.lstrip("/")))
        if not (file_path == self.dist_dir or file_path.startswith(self.dist_dir + os.sep)):
            response.send_plain(403, "Forbidden")
            return
        if self._serve_file(response, file_path, content_type_for_static_asset(file_path), cache_control="no-store"):
            return
        if request_path.startswith("/assets/"):
            response.send_plain(404, "Not found")
            return
        index_html = os.path.join(self.dist_dir, "index.html")
        if pathname.startswith(PAGE_PREFIX) and pathname != PAGE_PREFIX and "/" not in pathname[len(PAGE_PREFIX):]:
            self._serve_page(response, index_html)
            return
        if "/" in pathname[1:]:
            response.send_plain(404, "Not found: the viewer's pages are / and /p/<document id>")
            return
        if is_id(pathname[1:]):
            from urllib.parse import urlencode

            query = urlencode(list(request.query))
            response.send_empty(302, [("location", document_page(pathname[1:]) + (f"?{query}" if query else "")),
                                      ("cache-control", "no-store")])
            return
        if not self._serve_file(response, index_html, content_type_for_static_asset(index_html)):
            response.send_plain(404, "Not found")

    def _serve_page(self, response, index_html: str) -> None:
        """The client's ``index.html`` at a document's page, ``/p/<id>``, with ``<base href="/">`` first in its head
        (``_serve_dist``); 404 where the build has none."""
        try:
            with open(index_html, "rb") as opened:
                page = opened.read()
        except OSError:
            response.send_plain(404, "Not found")
            return
        response.send_bytes(200, with_page_base(page), "text/html; charset=utf-8", PAGE_HEADERS)

    # --- dispatch ---------------------------------------------------------

    def handle(self, request, response) -> None:
        """Dispatch one request and record unexpected route failures. Each one is use of the viewer service
        (``serve.Server.touch``)."""
        self.server.touch()
        try:
            self._dispatch(request, response)
        except ConnectionError:
            raise  # the page left mid-request (a Response's own writes never raise it): no crash of ours
        except Exception as error:
            # Past every route's own answer: a crash of this viewer service's, answered as each front end answers
            # one (a 500), and counted by telemetry (``cad/_telemetry/recorder.py``).
            self._crashed(error)
            raise

    def _crashed(self, error: BaseException, *, bugs_only: bool = False) -> None:
        """A route that failed: counted as a crash when it is one (``analytics.signature``), never failing it."""
        if self.analytics is not None:
            self.analytics.crashed(error, "route", bugs_only=bugs_only)

    def _dispatch(self, request, response) -> None:
        method = request.method
        pathname = request.path
        if self._rejected_by_host_check(request, response):
            return
        # Gated before dispatch, not per route, so a route that changes something added later is
        # covered by construction.
        if method in CHANGING_METHODS and self._rejected_as_cross_site_post(request, response):
            return
        if pathname == "/api" or pathname.startswith("/api/"):
            try:
                self._api(request, response)
            except ApiError as refusal:
                refusal.send(response)
            except Exception as error:  # noqa: BLE001
                self._crashed(error, bugs_only=True)  # a bad request is the caller's; a mistake in our code is a crash
                status = 400 if isinstance(error, (ValueError, TypeError)) else 404 if isinstance(error, FileNotFoundError) else 500
                send_json(response, status, {"error": str(error) or type(error).__name__, "hint": _FUNNEL_HINTS[status]})
            return
        if pathname == "/app":
            if method != "GET":
                return ApiError.method(method, pathname, ("GET",)).send(response)
            # The CAD app as one module, which a card's shell imports (``cad._viewer.assets``): the
            # viewer service's release, whatever release the host kept the shell of.
            from cad._viewer.assets import cad_app_code

            code = cad_app_code()
            if code is None:
                from cad._update.launch import repair

                send_json(response, 404, {"error": "this install has no CAD app build", "hint": repair()})
            else:
                response.send_bytes(200, code, "text/javascript; charset=utf-8")
            return
        if method == "GET":
            self._serve_dist(request, response)
            return
        # A page answers GET alone: anything else at a page's path is no route, never the SPA.
        send_json(response, 404, {"error": f"no route {method} {pathname}", "hint": _ROUTES_HINT})

    # --- the API: /api -------------------------------------------------------------------------

    def _api(self, request, response) -> None:
        """One request of the API, answered by its family; ``ApiError`` for one no route answers, or one its route
        refuses: a document's read, its files, its preview and the event socket (``_document_routes``,
        ``_events``), the home's read of a place and its changes (``home_read``, ``_change_home``, the projects opened
        and forgotten), who the viewer service is (``server_read``), the person's settings, this computer's
        actions (``_local``) and the look's environment image; and the hand-over to an earlier release's open page
        (``HANDOVER_ROUTE``), the one route outside these."""
        pathname = request.path
        if pathname == HANDOVER_ROUTE:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.handover())})
        if not pathname.startswith("/api/"):
            raise ApiError(404, f"no route {pathname}", _ROUTES_HINT)
        parts = pathname[len("/api/"):].split("/")
        head, rest = parts[0], parts[1:]
        if head == "documents":
            return self._document_routes(request, response, rest)
        if head == "derived" and not rest:
            return self._methods(request, {"GET": lambda: self._derived_get(request, response)})
        if head == "events" and not rest:
            return self._methods(request, {"GET": lambda: self._events(request, response)})
        if head == "home" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.home_read(request.query.get("place"),
                                                                                                 request.query.get("q") or "")),
                                           "POST": lambda: send_json(response, 200, self._change_home(request))})
        if head == "server" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.server_read())})
        if head == "projects":
            # Opened and forgotten here; read by the home's read of each place (``GET /api/home``).
            if not rest:
                return self._methods(request, {"POST": lambda: self._open_project(request, response)})
            if len(rest) == 1:
                return self._methods(request, {"DELETE": lambda: self._remove_project(response, rest[0])})
        if head == "settings" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.settings()),
                                           "PUT": lambda: send_json(response, 200, self._change_settings(request))})
        if head == "local":
            return self._local(request, response, rest)
        if head == "look" and rest == ["environment"]:
            return self._methods(request, {"GET": lambda: self._look_environment(response)})
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    def _methods(self, request, routes: dict) -> None:
        """The route's answer to the request's method, or a 405 naming the methods it takes."""
        answer = routes.get(request.method)
        if answer is None:
            raise ApiError.method(request.method, request.path, tuple(routes))
        return answer()

    def handover(self) -> dict:
        """``GET /api/v1/server`` (``HANDOVER_ROUTE``): what a page of an earlier release, open while cad updated and
        its viewer service restarted as this one, reads to reload into this release's page -- this viewer service's ``release`` (the
        tab that followed the update reloads once it is another), the start of it (``instance``) and the code and
        client it runs (``identityToken``: any other open tab sees another one, stops, and reloads once it reads
        another ``instance``). Nothing else: such a page asks this alone, and a page of this release never does. Frozen
        (``update_handshake.json``)."""
        return {"release": _release(), "instance": INSTANCE, "identityToken": self.identity_token}

    def server_read(self) -> dict:
        """``GET /api/server``: who this viewer service is -- the facts its event socket says (``engine_facts``:
        ``instance``, ``identityToken``, ``release``, ``update``, ``notices``), the system its file manager is
        (``platform``: darwin, win32 or linux) -- and what it does here for whoever asks (``capabilities``)."""
        return {**self.engine_facts(), "platform": sys.platform if sys.platform in ("darwin", "win32") else "linux",
                "capabilities": self.capabilities()}

    def capabilities(self) -> dict:
        """What this viewer service does for the caller asking, as data: a chooser for the home's Import (``pick``), one that
        takes a file or a folder at once (``pickAny``, a Mac's), a file manager Reveal opens (``reveal``), the page's
        link (``link``: ``GET /api/local/link``) and usage counted (``activity``: ``POST /api/local/activity``); and
        what a computer's service is, against a hosted one (``docs/wire-format.md``): its documents are no signed-in
        account's (``account`` false), it keeps projects (``projects``) and opens a document's files in this computer's
        apps (``openIn``: ``/api/local/open-in``)."""
        return {"pick": self.pick, "pickAny": self.pick_any, "reveal": self.reveal, "link": self.issue_link is not None,
                "activity": self.analytics is not None, "account": False, "projects": True, "openIn": True}

    def _look_environment(self, response) -> None:
        """``GET /api/look/environment``: the image of the environment the regular display modes' look draws in
        (``cad._engine.render.look``), at the address the look's record names. A page of the viewer holds its own copy;
        the parity page, which draws the engine's documents headless, reads it here."""
        from cad._engine.render.look import LOOK

        response.send_bytes(200, LOOK.environment_path.read_bytes(), "image/vnd.radiance", RAW_FILE_HEADERS)

    def settings(self, share=None) -> dict:
        """``GET /api/settings``: the person's settings every CAD view reads -- the language they
        chose (``cad/_state/language.py``), the views' theme (``theme``, ``cad/_state/theme.py``: null where none is
        chosen), the model area's Background (``background``,
        ``cad/_state/background.py``), the control a 3D view's corner turns the camera with
        (``navigation``, ``cad/_state/navigation.py``), whether its 3D views show the grid (``grid``,
        ``cad/_state/grid.py``), whether the navbar shows its Donate and Discord buttons (``community``,
        ``cad/_state/community.py``), whether usage stats are shared (``telemetry``: null
        where this viewer service keeps none), whether cad updates itself (``auto_update``: ``{"on"}``, null where it cannot
        -- no global install, the check turned off for this process -- and always for the CAD app, whose release
        follows the agent app's plugin), whether sharing is on (``share``: ``{"on"}``, ``cad/_share/sharing.py``), the
        releases whose What's new they have seen, with the one
        this installation runs (``whats_new``, ``cad/_viewer/whats_new.py``), and the project's notices they
        dismissed (``notices``, ``cad/_update/notices.py``)."""
        from cad._state import background, community, grid, language, navigation, theme
        from cad._update import notices
        from cad._share import sharing
        from cad._viewer import whats_new

        return {"background": background.read(), "community": community.read(), "grid": grid.read(),
                "language": language.read(), "navigation": navigation.read(),
                "theme": theme.read(), "telemetry": self._consent(share) if self.analytics is not None else None,
                "auto_update": self._auto_update(), "share": {"on": sharing.settings()["on"]}, "whats_new": whats_new.read(),
                "notices": notices.dismissed()}

    def _auto_update(self) -> dict | None:
        """Whether cad updates itself (``auto_update.switches``' ``on``), where the caller can see it do so: a page of
        this viewer service, its cad a global install with the check on (``auto_update.button``'s own rule); else None."""
        if not self.updates or _CALLER.get() is not None:
            return None
        from cad._update import newest as updates
        from cad._update import auto as auto_update

        if not updates.checking() or auto_update.global_install() is None:
            return None
        return {"on": auto_update.switches()["on"]}

    def _change_settings(self, request) -> dict:
        """``PUT /api/settings`` with part of the settings -- ``{"background": {"mode"}}``,
        ``{"community": {"donate"?, "discord"?}}``, ``{"grid": {"show"}}``,
        ``{"language": {"locale"}}``, ``{"navigation": {"gizmo"}}``, ``{"theme": {"mode"}}``, ``{"telemetry": {"share"}}``,
        ``{"auto_update": {"on"}}``, ``{"share": {"on"}}``, ``{"whats_new": {"seen"}}``,
        ``{"notices": {"dismissed"}}`` or several -- answered with the settings as they now are. It takes what ``GET``
        answers: the telemetry's read-only ``reason``, ``policy`` and ``saved`` and What's new's ``release`` ride along
        and are ignored, a null telemetry (a viewer service that keeps none), theme or theme mode (none chosen) or ``auto_update``
        (a cad that does not update itself) changes nothing, and What's new's ``seen`` and the
        notices' ``dismissed`` are added to what is kept, never taken from it, so a page that puts back what it read, one
        value changed, changes that value."""
        from cad._state import background, community, grid, language, navigation, theme
        from cad._update import notices
        from cad._share import sharing
        from cad._viewer import whats_new

        self._limit(request, 4096)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= {"background", "community", "grid", "language", "navigation", "theme",
                                                             "telemetry", "auto_update", "share", "whats_new", "notices"}:
            raise ValueError("a settings change is {\"background\"?: {\"mode\"}, \"community\"?: {\"donate\"?, \"discord\"?}, "
                             "\"grid\"?: {\"show\"}, \"language\"?: {\"locale\"}, "
                             "\"navigation\"?: {\"gizmo\"}, \"theme\"?: {\"mode\"}, \"telemetry\"?: {\"share\"}, "
                             "\"auto_update\"?: {\"on\"}, \"share\"?: {\"on\"}, \"whats_new\"?: {\"seen\"}, "
                             "\"notices\"?: {\"dismissed\"}}")
        switches = {}
        for name in ("auto_update", "share"):
            if payload.get(name) is not None:
                value = payload[name]
                if type(value) is not dict or set(value) != {"on"} or not isinstance(value["on"], bool):
                    raise ValueError(f"a{'n' if name == 'auto_update' else ''} {name} change is {{\"on\": true or false}}")
                switches[name] = value["on"]
        # A theme put back as it was read, none chosen (``{"mode": null}``), changes nothing; any other is checked before
        # anything is written.
        chosen = payload.get("theme")
        if chosen is not None and not (type(chosen) is dict and set(chosen) == {"mode"} and (chosen["mode"] is None or chosen["mode"] in theme.MODES)):
            raise ValueError(f"a theme change is {{\"mode\": one of {', '.join(theme.MODES)}}}")
        if "auto_update" in switches and self._auto_update() is None:
            raise ApiError(409, "this cad does not update itself", "it is updated the way it was installed")
        # Every part checked before any is written: a change refused changes nothing.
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
            if self.analytics is None:
                raise ApiError(409, "this viewer keeps no usage stats", "change it in Settings on CAD's page in your browser")
            share = telemetry["share"]
        if chosen is not None and chosen["mode"] is not None:
            theme.change(chosen)
        if "auto_update" in switches:
            from cad._update import auto as auto_update

            auto_update.change(switches["auto_update"])
        if "share" in switches:
            sharing.change({"set": "on" if switches["share"] else "off"})
        if "background" in payload:
            background.change(payload["background"])
        if "community" in payload:
            community.change(payload["community"])
        if "language" in payload:
            language.change(payload["language"])
        if "navigation" in payload:
            navigation.change(payload["navigation"])
        if "grid" in payload:
            grid.change(payload["grid"])
        if "whats_new" in payload:
            whats_new.change(payload["whats_new"])
        if "notices" in payload:
            notices.dismiss(payload["notices"])
        answer = self.settings(share)
        self.watcher.refresh()  # every page's socket says the settings as they are now
        return answer

    @staticmethod
    def _limit(request, limit: int) -> None:
        """A body over ``limit`` bytes is refused (413) before it is read."""
        if int(request.header("content-length") or 0) > limit:
            raise ApiError(413, f"the request's body is over {limit} bytes", "send less", [("connection", "close")])

    # --- documents ------------------------------------------------------------

    def _named(self, ident) -> str | None:
        """The file document ``ident`` was, there or not: the one this app was named for it, else its library entry's,
        else the one a live worker or a build said of it (``live.LIVE``)."""
        from cad._viewer.live import LIVE

        return self.file_of(ident) or (self.library.read()["files"].get(ident) or {}).get("path") or LIVE.named(ident)

    # --- a document: /api/documents ----------------------------------------------------

    def _document_routes(self, request, response, rest) -> None:
        """``/api/documents``: a document's read (``read_document``), one of its files' bytes (``file``), its
        picture, an export of it and a preview of it at other values of its parameters. A preview
        (``<id>~preview-<token>``) is a document of its own id, read, sent and exported by the same routes."""
        if not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200,
                                                                    self.read_document(path=request.query.get("path")))})
        ident, tail = rest[0], rest[1:]
        if not tail:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.read_document(ident))})
        if tail == ["file"]:
            return self._methods(request, {"GET": lambda: self._document_file(request, response, ident)})
        if tail == ["export"]:
            return self._methods(request, {"GET": lambda: self._export(request, response, ident)})
        if PREVIEW_MARK not in ident:
            if tail == ["thumbnail"]:
                return self._methods(request, {"GET": lambda: self._thumbnail(response, ident)})
            if tail == ["preview"]:
                return self._methods(request, {"POST": lambda: self._preview_document(request, response, ident)})
            if tail == ["field"]:
                return self._methods(request, {"GET": lambda: self._field(request, response, ident)})
            if len(tail) == 3 and tail[:2] == ["field", "textures"]:
                return self._methods(request, {"GET": lambda: self._field_texture(request, response, ident, tail[2])})
        raise ApiError(404, f"no route {request.path}", _DOCUMENT_HINT)

    def _document_path(self, ident) -> tuple[str, str]:
        """The file and kind of document ``ident`` while its file is there; 404 for an id that names nothing, with the
        ``path`` of the file it was where this viewer service knows it, so a page says that file is gone. A preview's
        is the ``.xbf`` it is written to while it is held (``_preview_file``)."""
        if PREVIEW_MARK in str(ident):
            return self._preview_file(ident), XBF
        path = self._file_of(ident) if is_id(ident) else None
        kind = file_kind(path) if path is not None else None
        if path is None or kind is None:
            named = self._named(ident) if is_id(ident) else None
            raise ApiError(404, f"no document {ident} is here", "open the file from where it is now, or run the model's "
                           "script again", **({"path": to_posix_path(named)} if named else {}))
        return path, kind

    def _listing(self, ident, path, kind):
        """The files of document ``ident`` now (``document_files.listing``); 404 once its file is gone."""
        from .document_files import listing

        try:
            return listing(path, kind)
        except FileNotFoundError:
            raise ApiError(404, f"no document {ident} is here: {to_posix_path(path)} is gone", "open the file from "
                           "where it is now, or run the model's script again", path=to_posix_path(path)) from None

    def read_document(self, ident=None, *, path=None) -> dict:
        """``GET /api/documents/<id>``, or ``?path=`` a CAD file's absolute path: the document, as every page reads it
        first, and known by its id from then on. One answer for every type (``docs/wire-format.md``): its ``id``,
        ``kind``, ``name`` (its file's), ``version`` (its files' together) and ``files`` (``document_files``), its
        type's ``facts`` where it has any (a robot's), its
        ``parameters`` where a live worker holds the model (what a preview builds at, each with whether a preview may
        set it), and what this computer knows of it (``local``: its ``path`` and the
        ``project`` it is in)."""
        from .document_files import entries

        given = None
        if path is not None or ident is None:
            if not isinstance(path, str) or not path:
                raise ValueError("a document is read by its id, or ?path= its file's absolute path")
            given = absolute_path(path)
            if file_kind(given) is None or not is_document_file(given):
                raise ApiError(400, f"CAD opens {_CAD_EXTENSIONS} files; {node_basename(given)} is not one.",
                               "name a CAD file by its absolute path")
            if not os.path.isfile(given):
                raise ApiError(404, f"no CAD file at {to_posix_path(given)}", "name a file that exists, by its absolute path")
            ident = self.remember(given)
        elif PREVIEW_MARK in str(ident):
            return self._preview_read(ident)
        target, kind = self._document_path(ident)
        found = self._listing(ident, target, kind)
        answer = {"id": ident, "kind": kind, "name": node_basename(target), "version": found.version,
                  "files": entries(found)}
        if found.facts:
            answer["facts"] = found.facts
        live = self._live_model(ident)
        if live is not None and live["parameters"] is not None:
            answer["parameters"] = live["parameters"]
        answer["local"] = {"path": to_posix_path(target),
                           "project": self._project_of(self._reached(given, ident), canonical(target))}
        return answer

    def _live_model(self, ident) -> dict | None:
        """What the live worker that holds model document ``ident`` recorded of its parameters (``engine.live``, the
        workers' record): ``{"parameters": [...] or None}``, which a preview builds at, each with whether a preview may
        set it (``parameters.served``); None where no live worker holds it, and so no Parameters tab."""
        live = self.server.parameters(ident, None)
        if not isinstance(live, dict):
            return None
        from cad._engine.parameters import served

        rows = live.get("rows")
        return {"parameters": served(rows, live=live) if isinstance(rows, list) else None}

    def _preview_read(self, ident) -> dict:
        """A preview's read (``<id>~preview-<token>``): a document of its own id, one file -- its document's as the
        worker that built it serialised it, written where the viewer keeps it while it is held and named as its
        document's file (``live.Previews``) -- that no picture and no listing names; 404 once it is let go."""
        from .document_files import entries

        path, kind = self._document_path(ident)
        found = self._listing(ident, path, kind)
        return {"id": ident, "kind": kind, "name": node_basename(path), "version": found.version,
                "files": entries(found)}

    def _document_file(self, request, response, ident) -> None:
        """``GET /api/documents/<id>/file?name=<name>``: one file of the document by the name its read lists, its
        version in ``x-cad-version`` (``VERSION_HEADER``), a range answered as every file is (``Response``), its
        ``etag`` naming the bytes themselves (``response.file_etag``). A name the listing does not hold now is a 404:
        the path opened is the listing's own. A file this account may not read is a 403 (``code`` ``unreadable``)."""
        from .document_files import file_of

        name = request.query.get("name")
        if not name:
            raise ValueError("a document's file is named by the name its read lists: ?name=<name>")
        path, kind = self._document_path(ident)
        where = file_of(self._listing(ident, path, kind), name)
        try:
            found = os.stat(where) if where is not None else None
        except OSError:
            found = None
        if found is None or not stat.S_ISREG(found.st_mode):
            raise ApiError(404, f"{name} is no file of document {ident} now", "read the files its read lists")
        if os.path.normcase(os.path.abspath(where)) == os.path.normcase(os.path.abspath(path)):
            self._shown(ident, path, kind, stamp(found))  # a page reads the document's own file: it shows it
        try:
            response.stream_file(where, found, content_type_for_path(where), RAW_FILE_HEADERS, version_of=stamp)
        except PermissionError as error:
            # A file another program holds, or this account may not read: the person's to free, said with what to do.
            refused = _unreadable(where, error)
            if refused is None:
                raise
            raise ApiError(refused[0], refused[1]["error"], refused[1]["hint"], code=refused[1]["code"]) from None

    @property
    def fields(self):
        """The field route's work and its answers (``fields.FieldAnswers``), made on first use."""
        if self._fields is None:
            from .fields import FieldAnswers

            self._fields = FieldAnswers(on_crash=lambda error: self._crashed(error, bugs_only=True))
        return self._fields

    @fields.setter
    def fields(self, answers) -> None:
        self._fields = answers

    def _gsl_path(self, request, ident) -> str:
        """The file of GSL model ``ident``; a 404 for a document of another kind, which has no field."""
        path, kind = self._document_path(ident)
        if kind != "gsl":
            raise ApiError(404, f"no route {request.path}", f"a {kind} has no field: a GSL model's is its own")
        return path

    def _field(self, request, response, ident) -> None:
        """``GET /api/documents/<id>/field``: what the page marches a GSL model with, the shader library omega's gsl
        writes of it (``fields.py`` owns the rules): made off the request and kept by the model's bytes, its 200
        named by ``etag: "<key>"``, 202 ``{"state": "compiling", "retryMs"}`` while it is made, 304 for the key a
        request names (``If-None-Match``). A model gsl does not compile is a 400 in gsl's words; a gsl that cannot run
        on this computer a 503, ``gsl_unavailable``, with its own hint."""
        status, body, key = self.fields.response(self._gsl_path(request, ident),
                                                 if_none_match=request.header("if-none-match"))
        tag = (("etag", f'"{key}"'),) if key else ()
        if status == 304:
            response.send_empty(304, tag)
            return
        if status == 200:
            response.send_bytes(200, body, "application/json; charset=utf-8", (), etag=f'"{key}"')
            return
        if status >= 400 and "hint" not in body:
            body = {**body, "hint": _field_hint(status, str(body.get("error", "")))}
        send_json(response, status, body)

    def _field_texture(self, request, response, ident, name) -> None:
        """``GET /api/documents/<id>/field/textures/<name>``: one texture the model's field reads, as raw texels in the
        format its field names: a file the field's payload names, and no other."""
        found = self.fields.texture(self._gsl_path(request, ident), name)
        if found is None:
            raise ApiError(404, f"the field has no texture {name!r}", "read its names from the document's field")
        response.stream_file(found, os.stat(found), "application/octet-stream", RAW_FILE_HEADERS)

    def _preview_document(self, request, response, ident) -> None:
        """``POST /api/documents/<id>/preview`` with ``{"values": {name: number, ...}, "page": token}``: the model at
        those values, built in the live worker that holds its build and held for that page alone (the engine's
        ``parameters.Previewing``), never written anywhere. Answered ``{"preview": <its read> + {"values", "basis",
        "seconds", "memo"}}`` -- ``basis`` the version of the document it was built from --, ``{"preview": null}``
        for values that are the document's, or ``{"superseded": true}`` for a request a newer one replaced. Refused as
        the engine refuses it, each with its ``code`` (``PARAMETER_STATUS``)."""
        path, kind = self._document_path(ident)
        if kind != XBF:
            raise ApiError(404, f"no route {request.path}", f"a {kind} has no parameters to preview")
        self._limit(request, 65536)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or set(payload) != {"values", "page"} or type(payload["values"]) is not dict:
            raise ValueError('a preview is {"values": {name: number, ...}, "page": token}')

        def answer():
            built = self.preview_parameters(ident, payload["values"], payload["page"])
            if built.get("superseded"):
                return {"superseded": True}
            made = built.get("preview")
            if made is None:
                return {"preview": None}
            return {"preview": {**self._preview_read(made["id"]), "values": made.get("values"),
                                "basis": self._listing(ident, path, kind).version, "seconds": made.get("seconds"),
                                "memo": made.get("memo")}}

        self._parameter_answer(response, answer)

    def _export(self, request, response, ident) -> None:
        """``GET /api/documents/<id>/export?format=<format>&version=<version>``, with the ``x-cad-viewer`` header: the
        document's file written as ``format`` (its type's ``exports``: of an ``.xbf`` or a STEP ``step``, ``stl``,
        ``threemf``, ``glb`` and ``xbf``; of a mesh file the other two mesh kinds), the bytes ``cad export`` writes,
        of the ``version`` of its file the page holds (``x-cad-version`` says it), sent as any file is (a range at a
        time where the page asks so) and named to be saved (``content-disposition``). Made by the document's reader
        and kept (``exporting``; a preview's, of the file it is written to, kept beside it and gone with it); the
        viewer's own process reads no document. Asked with the header alone, as a
        change is, though it changes nothing a page reads: a page of another site cannot have this computer write a
        model as a file. A format the kind is not exported as is a 400; a file in another version now a 409
        (``code`` ``moved``, the ``version`` it is in); an export its reader refuses a 422."""
        from cad._documents import of

        from . import exporting

        if not request.header(POST_GUARD_HEADER):
            raise ApiError(403, f"missing {POST_GUARD_HEADER} header (an export is asked by the viewer's page alone)",
                           f"send '{POST_GUARD_HEADER}: 1'")
        path, kind = self._document_path(ident)
        format = request.query.get("format") or ""  # noqa: A001 - the route's word
        version = request.query.get("version") or ""
        if format not in of(kind).exports():
            known = ", ".join(of(kind).exports()) or "nothing"
            raise ApiError(400, f"a {kind} is exported as {known}, not {format or 'nothing'}", "ask for one of those")
        if not version:
            raise ValueError("an export names the version of the file it is of: ?version=<version>")
        named = (("content-disposition", exporting.disposition(f"{Path(path).stem}{exporting.SUFFIXES[format]}")),)
        try:
            if of(kind).own(format):
                found = os.stat(path)
                if stamp(found) != version:
                    raise exporting.Moved(stamp(found))
                return response.stream_file(path, found, exporting.TYPES[format], (*RAW_FILE_HEADERS, *named),
                                            version_of=stamp)
            # A preview's are kept beside the file it is written to, and go with it.
            kept, data = exporting.export(ident, Path(path), format, version,
                                          Path(path).parent / exporting.EXPORTS if PREVIEW_MARK in ident else None)
        except exporting.Moved as moved:
            raise ApiError(409, f"{node_basename(path)} changed: it is no longer the version asked of",
                           "export it again from the version on screen", code="moved", version=moved.version) from None
        except exporting.Refused as refused:
            raise ApiError(422, refused.error, refused.hint) from None
        except PermissionError as error:
            refused = _unreadable(path, error)
            if refused is None:
                raise
            raise ApiError(refused[0], refused[1]["error"], refused[1]["hint"], code=refused[1]["code"]) from None
        headers = (*RAW_FILE_HEADERS, *named, (VERSION_HEADER, version))
        if kept is None:
            return response.send_bytes(200, data, exporting.TYPES[format], headers,
                                       etag=f'"{hashlib.blake2b(data, digest_size=16).hexdigest()}"')
        response.stream_file(kept, os.stat(kept), exporting.TYPES[format], headers)

    # --- what a page draws of a kernel document: /api/derived -------------------------------

    def _derived(self, kind):
        """The store of what pages draw of kernel documents (``derived.Store``), for a piece of ``kind``: a kind that
        is none is a 400."""
        from . import derived

        if kind not in derived.KINDS:
            raise ValueError(f"an artifact the viewer needs to draw the document is one of {', '.join(derived.KINDS)}: {kind!r} is none")
        if self._derived_store is None:
            self._derived_store = derived.Store()
        return self._derived_store

    def _derived_get(self, request, response) -> None:
        """``GET /api/derived?kind=<kind>&id=<name>&id=...&doc=<id>&version=<version>``:
        each piece of that kind the store holds by those names, in one answer (``derived.answer``: per name four bytes
        of length, little-endian, then the bytes; ``derived.NONE`` for one not held, ``derived.LATER`` for one to ask
        for again), as every server of a page's pieces answers the page's one client of them (``@cad/core``'s
        ``createDerivedClient``), no longer than the request asks (``derived.ANSWER_HEADER``: the CAD app's tunnel
        asks for one reply). A read that names its document (``doc``) and the version of its file the page holds
        (``version``) has what the store lacks of it made by the document's reader (``making``): each such piece
        ``LATER`` until it is made, a read that would carry none of them waiting up to ``making.WAIT_SECONDS`` for
        one first; a document its reader cannot read is a 422. One that names none reads the store alone."""
        from . import derived

        idents = request.query.get_all("id")
        if len(idents) > derived.IDS:
            raise ValueError(f"a read of the artifacts the viewer needs to draw the document names up to {derived.IDS} of them")
        kind = request.query.get("kind")
        store = self._derived(kind)
        most = derived.answer_bytes(request.headers.get(derived.ANSWER_HEADER))
        ident = request.query.get("doc")
        if ident is None:
            response.send_bytes(200, derived.answer(store, kind, idents, most), "application/octet-stream")
            return
        response.send_bytes(200, self._made_answer(store, kind, idents, most, ident, request.query.get("version")),
                            "application/octet-stream")

    def _made_answer(self, store, kind, idents, most, ident, version) -> bytes:
        """The answer of a read that names document ``ident`` and the ``version`` of its file the page holds
        (``_derived_get``)."""
        from . import derived, making

        path, doc_kind = self._document_path(ident)
        if doc_kind not in ("xbf", "step", "dxf"):
            return derived.answer(store, kind, idents, most)
        try:
            current = stamp(os.stat(path))
        except OSError:
            current = None
        if self._maker is None:
            self._maker = making.Maker()
        asked = making.Asked(self._maker, Path(path), version or current or "", current)
        until = time.monotonic() + making.WAIT_SECONDS
        while True:
            try:
                body, pieces, coming = derived.answered(store, kind, idents, most, asked)
            except making.Unmade as unmade:
                raise ApiError(422, unmade.error, unmade.hint) from None
            if pieces or not coming or time.monotonic() >= until:
                if pieces and kind in ("structure", "drawing") and current is not None and version == current:
                    self._shown(ident, path, doc_kind, current, store.get(kind, idents[0]) if kind == "structure" else None)
                return body
            self._maker.wait(until)

    def _shown(self, ident, path, kind, version=None, structure=None) -> None:
        """A page shows document ``ident`` (its file at ``path``, of ``kind``) at ``version`` (its file's now, by
        default): its picture asked for (``pictures.Pictures``, where this application draws them), and, with ``structure`` (the bytes of the structure
        its reader made of that version), its count of part occurrences kept (``pictures.count``) -- each once a
        version, in the cache's note of the file. A preview is none of it: it is no file of the home's."""
        from cad._state.folder import file_version

        from . import pictures

        if PREVIEW_MARK in str(ident):
            return
        version = version or file_version(path)
        if version is None:
            return
        if structure is not None:
            pictures.count(self.notes, ident, path, version, structure)
        if not self.draws_pictures:
            return
        if self._pictures is None:
            self._pictures = pictures.Pictures(self.notes, self.watcher.refresh_home)
        self._pictures.want(ident, path, kind, version)

    # --- the event socket: /api/events ---------------------------------------------------

    def _events(self, request, response) -> None:
        """``GET /api/events``: one page's events, over the WebSocket the request upgrades to (``_event_socket``).
        Asked without an upgrade it is a 426 that says so (``Upgrade: websocket``): the viewer holds no event stream
        of another kind."""
        from . import websocket

        if not websocket.asks_upgrade(request):
            raise ApiError(426, "the viewer's events are a WebSocket: GET /api/events, upgraded",
                           "open it as a WebSocket of version 13 (RFC 6455); a proxy in front of the viewer must pass "
                           "the upgrade on", [("upgrade", "websocket"), ("connection", "Upgrade")])
        return self._event_socket(request, response)

    def _event_socket(self, request, response) -> None:
        """``GET /api/events``, upgraded to a WebSocket (``websocket.py``): one page's event socket. Its messages are
        JSON text. The page says what it watches and where it is, ``{"watch": {"documents": [<id>], "places":
        [<place>]}, "cursor": <the last answer's, or null>}``, as it connects and again, whole, whenever that changes;
        it is answered as ``events_since`` answers a caller without a socket (``{"events": [{"event", "data"}],
        "cursor"}``, and ``refused`` beside them where a name is none): what each thing it names is now (the
        viewer service's facts first, then each document, each place, the settings), or what changed of them since
        the cursor where it is one this viewer gave for them; then a batch of the same shape as each change comes.
        ``{"keepalive": true}``, which a page sends now and then so a proxy does not take the connection for idle, is
        answered with an empty batch. A message it cannot read is answered with its refusal (``{"kind": "watch",
        "error"}``) and changes nothing. A ping goes out after ``HEARTBEAT_SECONDS`` with nothing said. What it
        names is watched while it is open (law 18), and a browser page's socket counts as a page in view (the
        watcher's ``pages``). It ends -- closed with a status that says why -- when the page closes it, the viewer
        service stops (1001) or the page token it was admitted under is replaced (1008: ``Response.stands``).

        The handshake is held to every route's gates (the router's Host check; the credential, before it), and, as
        no browser holds a WebSocket to the same-origin policy, to one of its own: a browser's ``Origin`` must be this
        viewer's own (``_same_origin``). No address names anything but the ``token`` every route takes: what is
        watched is in the messages."""
        from . import websocket

        unknown = sorted({name for name, _value in request.query if name != "token"})
        if unknown:
            raise ApiError(400, f"the event socket names what it watches in its messages, not in {', '.join(unknown)}",
                           'send {"watch": {"documents": [...], "places": [...]}, "cursor": null} once it opens')
        if not _same_origin(request):
            raise ApiError(403, f"a page of {request.header('origin')} may not open this viewer's event socket",
                           "open it from the viewer's own page")
        refusal = websocket.handshake_refusal(request)
        if refusal is not None:
            status, error, headers = refusal
            raise ApiError(status, error, "open it as a WebSocket of version 13 (RFC 6455)", headers)
        if not response.streams:
            raise ApiError(400, "an event socket needs a connection of its own", "read the documents' routes instead")
        socket = response.upgrade(request.header("sec-websocket-key"))
        if socket is None:
            return
        _EventSocket(self, socket).serve()

    def _subjects(self, idents, places, exports, refused: list | None = None) -> tuple[list, list, list]:
        """What a socket or a caller without one names (``_event_socket``, ``events_since``): each document by id, with its
        file and kind where it names one now (``(id, path, kind)``); each place of the home, checked
        (``home.parse_place``); and a preview's ``document`` event each, what it is now (a preview never changes). A
        name that is none of these -- an id that is no document id, a place that is none, any export job (an earlier
        release's page's: the viewer runs none) -- is a ``ValueError``, or, given ``refused``, is left out and
        said there, ``{"kind": "document" | "place" | "export", "name", "error"}``, and the rest stand."""
        from .home import parse_place

        def refuse(kind: str, name: Any, error: str) -> None:
            if refused is None:
                raise ValueError(error)
            refused.append({"kind": kind, "name": name, "error": error})

        documents, fixed = [], []
        for ident in dict.fromkeys(idents):
            base, mark, token = str(ident).partition("~")
            if not is_id(base) or (mark and not _PREVIEW_TOKEN.fullmatch(token)):
                refuse("document", ident, f"{ident!r} is not a document id, nor a preview's (<id>~preview-<token>)")
                continue
            if mark:
                try:
                    read = self._preview_read(ident)
                    fixed.append(("document", {"id": ident, "version": read["version"], "files": read["files"]}))
                except ApiError:
                    fixed.append(("document", {"id": ident, "gone": True}))
                continue
            # The file it names, or the one it named while that is gone: looked for until it is back.
            path = self._file_of(ident) or self._named(ident)
            documents.append((ident, path, file_kind(path) if path is not None else None))
        checked = []
        for place in dict.fromkeys(places):
            try:
                parse_place(place)
            except ValueError as error:
                refuse("place", place, str(error))
                continue
            checked.append(place)
        for job in dict.fromkeys(exports):  # an export is a read of its route (``_export``): the viewer runs no export job
            refuse("export", job, f"{job!r} is no export job of this viewer's")
        return documents, checked, fixed

    def events_since(self, idents, places, exports, cursor: str | None) -> dict:
        """The events a caller that holds no socket reads (the CAD app's sync): what the documents ``idents``, the
        ``places`` of the home are now (``cursor`` None: a socket's first events), else what changed of them since
        ``cursor``, as ``{"events": [{"event", "data"}], "cursor"}``, the cursor to give next, opaque (one of another
        engine, or given for other documents or places, reads as none). A name that is none of these, and every export
        job ``exports`` names (an earlier page's: the viewer runs none), is left out, the rest answered, and said in
        ``refused`` (``_subjects``). What they name
        stays watched a while after each read (``watcher.LEASE``)."""
        refused: list = []
        documents, places, fixed = self._subjects(idents, places, exports, refused)
        events, after = self.watcher.since(self, documents, places, cursor)
        if cursor is None:
            events[1:1] = fixed
        answer = {"events": [{"event": name, "data": data} for name, data in events], "cursor": after}
        if refused:
            answer["refused"] = refused
        return answer

    @property
    def watcher(self):
        """The viewer service's watcher (``watcher.py``): one for every application over one viewer service; this one's own where
        it has none."""
        with _WATCHER_LOCK:
            if self._watcher is None:
                from .watcher import Watcher

                self._watcher = Watcher.of(self.server)
            return self._watcher

    def engine_facts(self) -> dict:
        """What a page's event socket says of the viewer service (``engine``), as ``GET /api/server`` and the update button's
        route (``POST /api/local/update``) say them: this start of it (``instance``: a page that sees another one is
        served by a viewer service that restarted), the code and client it runs (``identityToken``), its ``release`` (a page
        that followed an update reloads once it is another), what the update button shows (``update``:
        ``auto_update.button``, null where cad cannot update itself, and always for the CAD app -- an MCP session's
        request, or a router that serves the CAD app alone (``updates``) --, whose release follows the agent app's
        plugin) and the project's notices for this cad, each a card until the person dismisses it (``notices``:
        ``notices.for_viewer``, ``[{id, text, url?}]``)."""
        from cad._update import notices

        update = None
        if self.updates and _CALLER.get() is None:
            from cad._update import auto as auto_update

            update = auto_update.button()
        return {"instance": INSTANCE, "identityToken": self.identity_token, "release": _release(),
                "update": update, "notices": notices.for_viewer()}

    def home_read(self, place, q: str = "") -> dict:
        """``GET /api/home?place=<place>[&q=<words>]``: the place's read (``home.read``, which the watcher's ``home``
        event says the revision of), 404 where it names nothing now (a project forgotten, a folder gone); the CAD app's
        home launch carries Recents' (``mcp/server.py``). Each file a project's folder answers is known by its id from
        now on (``_remember_rows``)."""
        from .home import read

        if not place:
            raise ValueError("the home is read a place at a time: ?place=recents, starred, projects or project/<id>[/<path>]")
        found = read(self, place, q or "")
        if found.answer is None:
            raise ApiError(404, found.nowhere, "GET /api/home?place=projects lists the projects")
        if place.startswith("project/"):
            self._remember_rows(found.answer["rows"])
        return found.answer

    def _remember_rows(self, rows) -> None:
        """Each file a project's folder listed (``rows``), known by its id from now on: a CAD file's (``remember``), so
        its row's ``id`` opens its page and reads it whether a page opened the file before or not, with the path it
        was reached by where that is not where it is (a linked folder's); any other file's is no document, and its id
        names it to Open in alone (``_listed``). A folder's row names no file."""
        for row in rows:
            if row["folder"]:
                continue
            if row["kind"] is None:
                self._listed[row["id"]] = os.path.normpath(row["path"])
                continue
            if self.file_of(row["id"]) is None:
                self.remember(row["path"])
            reached = os.path.normpath(row["path"])
            if os.path.normcase(reached) != os.path.normcase(self.file_of(row["id"]) or reached):
                self._reached_by[row["id"]] = reached

    def _change_home(self, request) -> dict:
        """``POST /api/home``: a change to what the home shows, of a document by its id (``_HOME_ACTIONS``), answered
        ``{"row"}``, the document's row as it is now: ``star``, ``unstar``, ``opened`` (a page opened it: its library
        entry, made where it had none, and counted, and its picture asked for: ``_shown``), and ``picture`` (``png``,
        with the ``version`` of the file it was drawn at: its state token, its bytes' ``x-cad-version``; kept only while
        the file is that version) of a kind the page's own reader draws (its type's ``pictured``), a 400 of any other,
        whose picture the viewer draws itself. A file that is gone is unstarred all the same. Every page's socket says
        each place as it is now, at once."""
        from cad._state.folder import file_version
        from cad._documents import PAGE, of
        from cad._state.library import reaching

        from .home import picture_png, present, row_of

        self._limit(request, _LIBRARY_BODY_LIMIT)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or payload.get("action") not in _HOME_ACTIONS:
            raise ValueError(f"a change to the home is {{\"action\": {' | '.join(_HOME_ACTIONS)}, \"id\"}}")
        action, ident = payload["action"], payload.get("id")
        takes = ("action", "id", *_HOME_ACTIONS[action])
        if not set(payload) <= set(takes):
            raise ValueError(f"{action} takes {', '.join(takes[1:])}")
        if not is_id(ident):
            raise ValueError(f"{ident!r} is not a document id")
        either = action == "unstar"  # what a file that is gone takes all the same
        path = self._file_of(ident) or (self._named(ident) if either else None)
        if path is None or (not either and present(path) is None):
            named = path or self._named(ident)
            raise ApiError(404, f"no document {ident} is here", "open the file from where it is now",
                           **({"path": to_posix_path(named)} if named else {}))
        if action == "star":
            self.library.pin(path, True)
        elif action == "unstar":
            self.library.pin(path, False)
        elif action == "picture":
            kind = file_kind(path)
            if kind is None or of(kind).pictured() != PAGE:
                raise ApiError(400, f"the viewer draws the picture of a {kind} itself, when a page shows it",
                               "send the picture of a board or a schematic alone: the page's own reader draws those")
            version = payload.get("version")
            if not isinstance(version, str) or not version:
                raise ValueError("a picture takes the version of the file it was drawn at: its x-cad-version")
            png = picture_png(payload.get("png"))
            if version.strip('"') == file_version(path):  # a picture of other bytes than the file's now is none of it
                self.notes.picture(path, png, version.strip('"'))
        else:
            self.library.opened(path, reached=self._reached_by.get(ident))
            self._shown(ident, path, file_kind(path))
            if self.analytics is not None:
                from cad._viewer.live import LIVE

                if LIVE.holds(ident):  # a model a live worker holds
                    self.analytics.opened_document(ident)
                else:
                    self.analytics.opened(path)
        self.watcher.refresh_home()  # every page's socket says its place as it is now
        entry = self.library.read()["files"].get(ident) or {}
        reached = reaching(entry.get("reached"), path) or self._reached_by.get(ident)
        return {"row": row_of(self, ident, path, entry=entry, reached=reached)[0]}

    # --- a model's preview -----------------------------------------------------------------

    def _preview_file(self, ident) -> str:
        """The ``.xbf`` a preview is written to: the engine's (``serve.Server.preview_file``); 404 for one it let go,
        or whose file is gone."""
        try:
            path = self.server.preview_file(ident)
        except ValueError as error:
            if type(error).__name__ != "NotHeld":  # the engine's, for a preview it does not hold
                raise
            raise ApiError(404, str(error), "preview the values again") from None
        if not os.path.isfile(path):
            raise ApiError(404, f"no preview {ident} is here", "preview the values again")
        return path

    def preview_parameters(self, ident, values, page) -> dict:
        """A model's preview (``_preview_document``): the engine's own (``serve.Server.preview_parameters``); none where
        no viewer service serves this page."""
        if self.server.preview_parameters is None:
            raise ApiError(404, "no viewer service serves this page: nothing builds a preview",
                           "open the document in the CAD Viewer: `cad viewer <file>`")
        return self.server.preview_parameters(ident, values, page)

    def _parameter_answer(self, response, asked) -> None:
        """The answer of a preview (``asked``), or its refusal as the routes answer one:
        ``{"error", "hint"}`` with its ``code`` (``PARAMETER_STATUS`` says each one's status), the parameter's
        ``reason`` for ``not_writable``, and a failed build's whole words (``detail``); a document the engine
        does not hold is a 404."""
        from cad._engine.parameters import ParameterRefused

        try:
            answer = asked()
        except ParameterRefused as refused:
            extra = {"code": refused.code}
            if refused.code == "not_writable":
                extra["reason"] = refused.reason
            if isinstance(getattr(refused, "detail", None), str):
                extra["detail"] = refused.detail
            raise ApiError(PARAMETER_STATUS.get(str(refused.code), 409), str(refused),
                           refused.hint or "run the model's script again", **extra) from None
        except ValueError as error:
            if type(error).__name__ != "NotHeld":  # the engine's, for a document it does not hold
                raise
            raise ApiError(404, str(error), "run the model's script again") from None
        send_json(response, 200, answer)

    # --- projects: /api/projects ------------------------------------------------

    def _open_project(self, request, response) -> None:
        """``POST /api/projects`` with ``{"path"}``, a folder's absolute path: that folder opened as a
        project, answered ``201 {"project", "made": true}`` -- or ``200 {"project", "made": false}`` with the
        project it already is, or is inside (projects do not nest by accident). 400 for a folder that is no
        project (the home folder, one above it, a disk's root), 404 for a path that is no folder."""
        self._limit(request, 8192)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or set(payload) != {"path"}:
            raise ValueError("a project opened is {\"path\": its folder's absolute path}")
        try:
            record, made = self.projects.add(payload["path"])
        except FileNotFoundError:
            raise ApiError(404, f"no folder at {payload['path']}", "name a folder that exists, by its absolute path") from None
        except Refused as refusal:
            raise ApiError(400, str(refusal), refusal.hint) from None
        self.watcher.refresh_home()  # every page's socket says its place as it is now
        send_json(response, 201 if made else 200, {"project": public(record), "made": made})

    def _remove_project(self, response, ident) -> None:
        """``DELETE /api/projects/<id>``: the project forgotten; nothing in its folder changes, and its documents are
        standalone again. Answered with the projects as they now are, as every read of the home lists them
        (``home.listed_projects``)."""
        from .home import listed_projects

        if not self.projects.remove(ident):
            raise ApiError(404, f"no project {ident}", "GET /api/home?place=projects lists the projects")
        self.watcher.refresh_home()  # every page's socket says its place as it is now
        send_json(response, 200, {"projects": listed_projects(self.library, self.projects)})

    # --- local: this computer's -------------------------------------------------

    def _local(self, request, response, rest) -> None:
        """``/api/local``: what a local viewer service does on this computer -- Reveal, Open in, the clipboard, Import's
        chooser, the page's link, the page's activity, cad's update (the update button)."""
        if rest == ["reveal"]:
            return self._methods(request, {"POST": lambda: self._reveal(request, response)})
        if rest == ["open-in"]:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.open_in(request.query.get("id")))})
        if rest == ["open"]:
            return self._methods(request, {"POST": lambda: self._open_with(request, response)})
        if rest == ["clipboard"]:
            return self._methods(request, {"POST": lambda: self._clipboard(request, response)})
        if rest == ["pick"]:
            return self._methods(request, {"POST": lambda: self._handle_pick(request, response)})
        if rest == ["link"] and self.issue_link is not None:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.issue_link())})
        if rest == ["activity"] and self.analytics is not None:
            return self._methods(request, {"POST": lambda: self._activity(request, response)})
        if rest == ["update"]:
            return self._methods(request, {"POST": lambda: send_json(response, *self._update(request))})
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    def _reveal(self, request, response) -> None:
        import subprocess

        from .reveal import CannotReveal, reveal_path

        self._limit(request, 8192)
        payload = json.loads(request.body())
        if type(payload) is not dict or set(payload) != {"path"}:
            raise ValueError("Reveal requires a path")
        try:
            reveal_path(payload["path"])
        except (CannotReveal, subprocess.SubprocessError):
            # Not the file's fault: there is nothing here to show it in (``capabilities.reveal`` in /api/server says so),
            # or the one there is would not open (its helper failed or hung).
            raise ApiError(501, "No file manager can be opened on this computer.",
                           "copy the file's path and open its folder another way") from None
        except FileNotFoundError:
            raise ApiError(404, "That file is no longer there.", "open it from where it is now") from None
        response.send_empty(204)

    # Open in: a document's files, each in an app this computer has (``cad._viewer.open_in``).

    def _open_targets(self, ident) -> list[dict]:
        """The file of document ``ident`` Open in offers, ``{target, kind, path}``: its ``source``, the document's own
        file, by its kind (``kinds.file_kind``: an ``.xbf`` is an ``xbf``). A file a project's
        folder listed that is no document is its one target, its kind its extension's (``apps.kind_of``). The paths
        are the viewer service's own: a request only ever names one of these. 404 for an id neither names."""
        if ident in self._listed:
            from cad._viewer.open_in import kind_of

            return [{"target": "source", "kind": kind_of(self._listed[ident]), "path": self._listed[ident]}]
        path, kind = self._document_path(ident)
        return [{"target": "source", "kind": kind, "path": to_posix_path(path)}]

    def open_in(self, ident) -> dict:
        """``GET /api/local/open-in?id=<id>``: the document's files, or the one file a folder listed
        (``_open_targets``), each with its ``name``, whether it is there now (``present``) and the apps this
        computer has that take its kind (``apps``, as last found: never looked for on a request; a KiCad that
        cannot read the file listed with ``refuses: "newer"``), whether the operating system's own handler may
        not open it (``default: false``: every file but those ``apps.defaults`` lists by extension -- code, a
        KiCad file, an extension no list names -- and every file on a computer that has no handler, a Linux
        without ``xdg-open``: ``Detected.handles``), and the desktop's file manager (``fileManager``)."""
        from cad._viewer.open_in import DETECTED, apps_for, defaults, file_manager

        found = DETECTED.found()
        handles = DETECTED.handles(found)
        return {"targets": [{"target": target["target"], "kind": target["kind"],
                             "name": node_basename(target["path"]) if target["path"] else "",
                             "present": _is_file(target["path"]),
                             "apps": apps_for(target["kind"], found, target["path"]),
                             **({} if handles and defaults(target["path"]) else {"default": False})}
                            for target in self._open_targets(ident)],
                "fileManager": file_manager()}

    def _open_with(self, request, response) -> None:
        """``POST /api/local/open`` with ``{"id", "target", "app"}``: one of the document's files, or the
        file a folder listed (``_open_targets``), in an app found for its kind, or the operating system's own
        handler (``"default"``), started detached (``apps.open_file``). 404 for an id or a file not there,
        400 for a target the id does not have, an app not found for that file, a KiCad that cannot
        read it, the default handler of a file it may not open (``apps.defaults``) or on a computer that has
        none (``Detected.handles``), whatever the request says, and an app that could not be started."""
        from cad._viewer import open_in as apps

        self._limit(request, 8192)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or set(payload) != {"id", "target", "app"} \
                or not all(isinstance(value, str) for value in payload.values()):
            raise ValueError('Open takes {"id", "target", "app"}: a document, one of its targets and an app')
        targets = {target["target"]: target for target in self._open_targets(payload["id"])}
        chosen = targets.get(payload["target"])
        if chosen is None:
            raise ApiError(400, f"the document has no target {payload['target']!r}",
                           f"name one of {', '.join(targets)}: GET /api/local/open-in?id= lists them")
        found = apps.DETECTED.found()
        takes_default = apps.defaults(chosen["path"]) and apps.DETECTED.handles(found)
        app = None
        if payload["app"] == "default":
            if not apps.defaults(chosen["path"]) and chosen["path"]:
                raise ApiError(400, f"{node_basename(chosen['path'])} is never opened in its default app from here",
                               "open it in an app Open in lists for it, or reveal it in the file manager and open it there")
            if not apps.DETECTED.handles(found):
                raise ApiError(400, "this computer has no default app to start: xdg-open is not installed",
                               "open it in an app Open in lists for it, or from the file manager")
        else:
            listed = apps.apps_for(chosen["kind"], found, chosen["path"])
            entry = next((item for item in listed if item["id"] == payload["app"]), None)
            if entry is None:
                offered = [item["id"] for item in listed if "refuses" not in item] + (["default"] if takes_default else [])
                raise ApiError(400, f"{payload['app']!r} is not an app found here for {chosen['kind']} files",
                               f"name one of {', '.join(offered)}" if offered else "reveal it in the file manager and open it there")
            if "refuses" in entry:
                raise ApiError(400, f"{entry['name']} cannot open {node_basename(chosen['path'])}: a newer KiCad saved it",
                               "open it in a KiCad as new as the one that saved it")
            app = found[payload["app"]]
        # A target keeps a file's path `/`-separated; an app is handed this system's own spelling
        # (backslashes on Windows, where some apps refuse the other).
        path = os.path.normpath(chosen["path"]) if chosen["path"] else chosen["path"]
        if not _is_file(path):
            raise ApiError(404, "That file is no longer there.", "build the model again, or open the file from where it is now")
        try:
            apps.open_file(path, app, app_id=payload["app"])
        except OSError as error:  # a program missing on the person's computer: not the viewer service's fault
            raise ApiError(400, f"the app could not be started: {error}", "open the file from the file manager instead") from None
        response.send_empty(204)

    def _clipboard(self, request, response) -> None:
        from .clipboard import MAX_PNG_BYTES, NoClipboard, copy_png

        self._limit(request, MAX_PNG_BYTES)
        try:
            copy_png(request.body())
        except NoClipboard:
            # Not the picture's fault, nor the viewer's: nothing here takes one. The page copies it with the browser's
            # own clipboard instead.
            raise ApiError(501, "This computer has no clipboard the viewer can put a picture on.",
                           "copy the picture with the browser's own clipboard") from None
        response.send_empty(204)

    def _activity(self, request, response) -> None:
        # A page's crash report carries its frames (``_report_activity``): room for them, and no more.
        self._limit(request, 16384)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict:
            raise ValueError("an activity report is an object")
        self._report_activity(payload)
        response.send_empty(204)

    # --- the model library and Import's chooser -----------------------------

    @property
    def library(self):
        """The one library every CAD view writes (``cad._state.library``), read lazily; or the one the
        process serving this app already keeps (the CAD app's server hands its own in)."""
        if self._library is None:
            from cad._state.library import Library

            self._library = Library()
        return self._library

    @library.setter
    def library(self, library) -> None:
        self._library = library

    @property
    def notes(self):
        """What the cache notes of each file (``cad._state.library.Notes``): its count, its picture."""
        if self._notes is None:
            from cad._state.library import Notes

            self._notes = Notes()
        return self._notes

    @property
    def projects(self):
        """The folders opened as projects (``projects.py``), the library's."""
        if self._projects_store is None:
            self._projects_store = Projects(self.library)
        return self._projects_store

    @property
    def picker(self):
        """The desktop's chooser of a file or a folder (``cad._viewer.picker``), one for this app."""
        if self._picker is None:
            from cad._viewer.picker import FilePicker

            self._picker = FilePicker()
        return self._picker

    def _thumbnail(self, response, ident):
        """``GET /api/documents/<id>/thumbnail``: the picture the cache keeps of the document's file as it is
        now (``library.Notes.png``), the one picture in either theme."""
        from cad._state.folder import file_version

        path = self._file_of(ident) if is_id(ident) else None
        png = self.notes.png(ident, file_version(path)) if path is not None else None
        if png is None:
            raise ApiError(404, f"no picture of {ident}", "a document's picture is drawn when a page shows it")
        response.send_bytes(200, png, "image/png", RAW_FILE_HEADERS)

    def _handle_pick(self, request, response):
        """Import's chooser: the desktop's own, held open for as long as the person takes (one at a time:
        the picker refuses a second while one is open). A file, or with ``{"folder": true, "start"?}`` a
        folder, the chooser starting at ``start`` (an absolute folder) where one is named; or with
        ``{"any": true}``, where the desktop's one chooser takes either (``pickAny``: a Mac's), whichever the
        person chose, answered with whether it is a folder."""
        from cad._viewer.picker import PickerFailed, takes_either

        self._limit(request, 8192)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= {"folder", "start", "any"} \
                or any(type(payload.get(flag, False)) is not bool for flag in ("folder", "any")) \
                or (payload.get("folder") and payload.get("any")):
            raise ValueError("a pick is {} for a file, {\"folder\": true, \"start\"?: a folder's absolute path} for a "
                             "folder, or {\"any\": true} for either")
        folder, either = payload.get("folder", False), payload.get("any", False)
        if either and not takes_either():
            raise ApiError(400, "This computer's chooser takes a file or a folder, not either in one.",
                           "ask for a file ({}) or a folder ({\"folder\": true}); `capabilities.pickAny` in /api/server says which it has")
        # A file's chooser starts where the desktop last left it: ``start`` is the folder chooser's alone.
        start = absolute_path(payload["start"]) if folder and payload.get("start") is not None else None
        if start is not None and not os.path.isdir(start):
            start = None  # gone since the page named it: the chooser starts where it would
        try:
            chosen = self.picker.choose(folder=folder, start=start, either=either)
        except PickerFailed as failure:
            command = "`cad viewer <file>` or `cad viewer <folder>`" if either else "`cad viewer <folder>`" if folder else "`cad viewer <file>`"
            raise ApiError(500, str(failure), f"open it with {command} instead") from None
        if chosen is None:
            response.send_json(200, {"cancelled": True})
            return
        # One chooser of either: a folder is a folder's answer, anything else a file's.
        chose_folder = folder or (either and os.path.isdir(chosen))
        if chose_folder:
            if not os.path.isdir(chosen):
                raise ApiError(400, f"{chosen} is not a folder", "choose a folder")
        elif extension_of(chosen) not in VIEWER_EXTENSIONS:
            raise ApiError(400, f"CAD opens {_CAD_EXTENSIONS} files; {os.path.basename(chosen)} is not one.",
                           "choose a CAD file, or a folder" if either else "choose a CAD file")
        answer = {"path": to_posix_path(os.path.abspath(chosen))}
        response.send_json(200, {**answer, "folder": chose_folder} if either else answer)

    # --- usage stats (telemetry) --------------------------------------------

    def _consent(self, share=None) -> dict:
        """The app menu's Share anonymous usage data toggle: whether usage stats are shared (``share``,
        the key a change names too) and why, and, from the person's click, their answer, which changes it whenever. Nothing asks: telemetry is on by default once a
        ``cad`` command has said so (``cad/_telemetry/recorder.py``)."""
        from cad._telemetry.recorder import PRIVACY_URL

        changed = self.analytics.choose(share, by=self.consent_by) if isinstance(share, bool) else None
        found = self.analytics.status()
        return {"share": found["sharing"], "reason": found["reason"], "policy": PRIVACY_URL,
                **({"saved": bool(changed.get("saved"))} if changed is not None else {})}

    def _update(self, request) -> tuple[int, dict]:
        """``POST /api/local/update``: the update button. ``{}``: a person's update of cad, as ``cad update`` asks it of
        the viewer service (``Service.update``: PyPI asked now, the attempt underway joined, else begun at once, never past this
        cad's major; ``asked`` in its record, so it spends none of the automatic tries), answered ``202`` with the
        viewer service's facts as they are now (``engine_facts``: what the ``engine`` event and ``GET /api/server`` say).
        ``{"dismiss": at}``: the failure of the attempt begun at ``at`` put away (``auto_update.dismiss``), answered
        ``200`` the same way. Refused (409, its ``cause`` where it is one of ``auto_update.SAID``: ``no_installer``,
        with what to do as its ``hint``, ``auto_update.advice``) where cad cannot update itself, or where no viewer service
        serves this page (a test's server of its own). Behind every check a route that changes something has."""
        from cad._update import newest as updates
        from cad._update import auto as auto_update

        self._limit(request, 1024)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= {"dismiss"} or (
                "dismiss" in payload and (type(payload["dismiss"]) not in (int, float))):
            raise ValueError('an update is {} (update cad now) or {"dismiss": <the attempt\'s at>}')
        if "dismiss" in payload:
            auto_update.dismiss(payload["dismiss"])
            self.watcher.refresh()
            return 200, self.engine_facts()
        hint = "run `cad update` in a terminal"
        ask = self.server.update
        if ask is None:
            raise ApiError(409, "no viewer service serves this page: nothing to update", hint)
        found = auto_update.global_install()
        if found is None:
            raise ApiError(409, auto_update.NOT_THE_TOOL, hint)
        if not updates.checking():
            raise ApiError(409, auto_update.CHECK_OFF, hint)
        blocked = auto_update.blocked(found)
        if blocked is not None:
            said = auto_update.in_words(blocked)
            raise ApiError(409, said, auto_update.advice(blocked), cause=blocked, said=said)
        answer = ask(True)
        if "failed" in answer:
            raise ApiError(409, str(answer["failed"]), hint)
        self.watcher.refresh()  # every page's socket says the update as it is now
        return 202, self.engine_facts()

    def _report_activity(self, payload: dict) -> None:
        """What the page did: a person touched it (``touched``), a Quick Edit was sent (``quickEdit``), used its
        controls (``controls``: each ``{control, count, seconds}``, a name of ``cad._telemetry.recorder.CONTROLS`` and
        how often and how long, taken only as that), or the page crashed (``crash``: its signature, made by the
        page as ``cad._telemetry.recorder.signature`` makes one, and taken only if it is one). Noted in memory, and sent
        only with consent. (A document it shows is counted when a page says it opened it: ``_change_home``.)"""
        from cad._telemetry.recorder import CONTROLS

        if payload.get("touched") is True:
            self.analytics.viewed()
        if payload.get("quickEdit") is True:
            self.analytics.used("quick_edit")
        controls = payload.get("controls")
        for entry in controls[:len(CONTROLS)] if isinstance(controls, list) else ():
            if isinstance(entry, dict) and set(entry) <= {"control", "count", "seconds"}:
                self.analytics.controlled(entry.get("control"), entry.get("count"), entry.get("seconds", 0))
        crash = payload.get("crash")
        if isinstance(crash, dict) and crash.get("where") == "page":
            self.analytics.crashed(crash)
