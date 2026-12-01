"""The HTTP contract: both browser gates, the API's routes (``/api``, and ``/api/v1`` with its ``kinds.py`` until the
page reads the former), the event stream (``watcher.py``) and the SPA.

The engine authenticates network requests before this router runs. MCP calls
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
preflight fail. Do not add them; nor does the engine in front of this router.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import sys
import time
from pathlib import Path

from cad.engine.ids import canonical, file_id, is_id

from .backend import absolute_path, asset_path
from .content_types import content_type_for_path, content_type_for_static_asset, extension_of
from .encoding import UriError, strict_decode_uri_component
from .scanner import CAD_CATALOG_SCHEMA_VERSION, VIEWER_EXTENSIONS, catalog_entry, is_catalog_file, node_basename, to_posix_path
from .documents import EngineDocuments
from cad.registry import DOCUMENT_TYPES

from .kinds import API, ENGINE_KINDS, EXPORTS, KINDS, PAGE_KINDS, ROBOT_KINDS, XBF, document_api, file_format, file_kind
from .kicad_project import KINDS as KICAD_KINDS
from .projects import NoFolder, Projects, Refused, locate, public
from .response import VERSION_HEADER
from cad_server.engine.state import stamp
from . import view_core

__all__ = [
    "ApiError",
    "CadApp",
    "Caller",
    "POST_GUARD_HEADER",
    "hostname_only",
    "host_is_allowed",
    "read_viewer_version",
    "identity_token",
    "os_user",
    "create_cad_app",
]

import contextvars
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

_EXPORTS_LOCK = threading.Lock()


@dataclass(frozen=True)
class Caller:
    """Who a request on the engine's one router comes from where that is not the browser page: an MCP session's view
    (``cad_server.mcp``), whose requests reach the router in process. What is the session's own and not the router's:
    the recorder its use is counted by (``analytics``, its agent app's) and whose answer a telemetry change is
    (``consent_by``), the folder its agent works in, which a Quick Edit names files from (``start``), and how long an
    open of a document the engine is still reading holds its call, and when it asks again (``hold``: seconds,
    milliseconds), brief, since a host's views share a few call slots. Its reads never say a browser page shows a
    document (``page``). In force for the requests it sends (``CadApp.serving``)."""

    analytics: Any
    start: str
    consent_by: str = "app"
    hold: tuple[float, int] = (0.25, 750)


# The caller of the request this thread serves, where it is not the router's own page (``CadApp.serving``).
_CALLER: contextvars.ContextVar[Caller | None] = contextvars.ContextVar("cad_caller", default=None)

POST_GUARD_HEADER = "x-cad-viewer"
# A thumbnail travels as base64 in the change's JSON: 512 KiB of PNG, and room for the rest, an earlier
# release's page's second picture included (its dark theme's, which is not read).
_LIBRARY_BODY_LIMIT = 1536 * 1024
# The changes a page makes to what the home shows (``POST /api/home``), each with what it takes beside its id.
_HOME_ACTIONS = {"star": (), "unstar": (), "opened": (), "remove": (), "picture": ("png", "version"),
                 "count": ("parts", "version")}


_CAD_EXTENSIONS = ", ".join(sorted(VIEWER_EXTENSIONS))
_LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
# The kinds of documents the engine reads, and what each exports (``GET /api/server``'s ``kinds``).
_KINDS_READ = {"reads": list(KINDS), "exports": {kind: list(formats) for kind, formats in EXPORTS.items()}}


def _release() -> str:
    from cad_server import __version__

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


def host_is_allowed(host_header, bound_host) -> bool:
    """DNS-rebinding defense.

    The NAME is compared, never the port: the attack requires a non-local name,
    and ignoring the port keeps odd-port instances and the dev proxy working.
    Skipped when the operator bound a non-loopback interface — they have
    deliberately left the loopback trust model. An absent Host header is
    allowed: HTTP/1.0 clients omit it, and the browser (the threat this exists
    for) always sends it.
    """
    if hostname_only(bound_host) not in _LOOPBACK_NAMES:
        return True
    if not str(host_header or "").strip():
        return True
    return hostname_only(host_header) in _LOOPBACK_NAMES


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
    """Identity of the Python runtime and exact built client this server uses.

    Computed once per page session. It lets a page notice a changed backend
    or built client; it does not select, replace or restart a process.
    """
    package_dir = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    _update_identity_digest(digest, package_dir, suffix=".py")
    collation = package_dir / "viewer" / "collation.json"
    if collation.is_file():
        _update_identity_digest(digest, collation.parent, suffix=".json")
    if dist_dir:
        _update_identity_digest(digest, dist_dir)
    else:
        digest.update(b"no-client\0")
    return f"{read_viewer_version()}:{digest.hexdigest()}"


def os_user():
    """This process's OS user, as ``/api/v1/server`` names it (``user``): the uid on POSIX, the
    account name on Windows."""
    if hasattr(os, "getuid"):
        return os.getuid()
    import getpass

    return getpass.getuser()


def _is_ascii_digits(value: str) -> bool:
    """JS ``/^\\d+$/``: ASCII only.

    ``str.isdigit()`` is Unicode-aware and would treat ``[::1]:٢`` as a port.
    """
    return bool(value) and value.isascii() and value.isdigit()


def catalog_revision(entries) -> str:
    """A digest of a catalog's entries: it moves whenever anything a client would see in them does."""
    return hashlib.sha256(json.dumps(entries, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]


# A project's files are served as data, never as pages. Opened straight in the browser, one is a
# sandboxed document that runs no script and has an origin of its own -- a robot description's XML
# can carry an XHTML <script>, which would otherwise run as the viewer, its routes and their guard
# header in reach -- and ``nosniff`` keeps a browser from reading it as anything but its type. The
# viewer's renderers fetch these bytes, and neither header applies to a fetch.
RAW_FILE_HEADERS = (("x-content-type-options", "nosniff"), ("content-security-policy", "default-src 'none'; sandbox"))
# Every page the server answers may be framed by its own origin alone.
PAGE_HEADERS = (("content-security-policy", "frame-ancestors 'self'"),)


def _working_folder() -> str:
    """The folder this process runs in, or the home folder once that one has been deleted."""
    try:
        return os.getcwd()
    except OSError:
        return os.path.expanduser("~")


# The methods that change something: each must carry the guard header (``POST_GUARD_HEADER``).
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# What to do, said with an error of each status the routes' funnel answers.
_ROUTES_HINT = "the engine's routes are under /api; GET /api/server says what this engine reads"
_FUNNEL_HINTS = {400: "fix the request as the error says", 404: "check the path or id", 413: "send less",
                 500: "this is a bug in the CAD server: report it with the error"}
# A kernel document's: its file's bytes (an .xbf's, a STEP's), which its page reads and derives everything it
# shows from.
_ENGINE_ROUTES = "source (the document's file: an .xbf's or a STEP's bytes)"
# A model's own: a look at other values of its parameters (a preview), for one built from code.
_MODEL_ROUTES = _ENGINE_ROUTES + ", POST preview (built from code)"
# What a preview (``<id>~preview-<token>``, the engine's ``parameters.Previewing``) is read at: its bytes, which its
# page draws and measures, nothing else.
_PREVIEW_ROUTES = "source"
PREVIEW_MARK = "~preview-"
# A preview's own part of its id (``parameters.Previewing``'s token).
_PREVIEW_TOKEN = re.compile(r"preview-[0-9a-f]{16}")
# What a document's routes under /api are, said with a 404 among them.
_DOCUMENT_HINT = ("a document's routes are GET /api/documents/<id>, GET .../file?name=, GET .../thumbnail, POST .../exports, "
                  "POST .../preview")
# How often an event stream with nothing to say sends a comment (``_events``), and how often, meanwhile, it looks
# whether its page has left.
HEARTBEAT_SECONDS = 15.0
_STREAM_LOOK = 0.5
# What each kind's collection answers, by how its document type is viewed (``cad.registry``).
_VIEW_ROUTES = {"document": _ENGINE_ROUTES, "drawing": "source (the drawing's file, which its page draws)",
                "robot": "project, source (the robot's files, which its page resolves)", "mesh": "source",
                "plot": "project, source"}
# The status a refused preview of a model's parameters is answered with, by its ``code``
# (``cad.engine.parameters.CODES``): 400 for a request that names what the model has not or gives a value it
# does not take -- the same request fails again --; 409 for one the model's state refuses now -- no live worker
# that recorded where its parameters are, one the code does not spell as a number, a script changed since its
# run, a build of it running, a build at those values that failed.
PARAMETER_STATUS = {"unknown_parameter": 400, "not_a_number": 400, "out_of_range": 400, "no_worker": 409,
                    "not_writable": 409, "script_changed": 409, "busy": 409, "build_failed": 409}
# An xbf's: a model's, whose document it is (``_MODEL_ROUTES``).
_KIND_ROUTES = {entry.wire: _MODEL_ROUTES if entry.wire == XBF else _VIEW_ROUTES[entry.view] for entry in DOCUMENT_TYPES.values()}
# This start of the engine: a page that sees another one (``GET /api/v1/server``'s ``instance``) is
# served by an engine that restarted since it loaded. One per process, the engine's.
INSTANCE = secrets.token_hex(8)


# The documents of several files, which ``/api/v1`` lists (``GET <api>/project``) and sends each by its name
# (``GET <api>/source?name=``): a KiCad board's or schematic's project (``kicad_project``), a robot's
# (``robot_files``). A page reads them as its document's files under ``/api`` instead (``document_files``).
FILES_KINDS = KICAD_KINDS | ROBOT_KINDS


def _files_of(kind: str):
    """The module that says which files of a document of ``kind`` its page reads (``FILES_KINDS``)."""
    if kind in KICAD_KINDS:
        from . import kicad_project

        return kicad_project
    from . import robot_files

    return robot_files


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


class CadApp:
    """``handle(request, response)`` writes exactly one response.

    Unlike the Node app there is no "not mine" return: the Python server always
    serves the client itself, and the dev proxy forwards only the API (``/api``), so
    nothing else can be waiting behind this.

    One app serves every file on this machine, by absolute path (``backend``). The page names
    each document it shows by id, ``/<id>`` (``cad.engine.ids``): a model's, or a file's once it
    is registered here (``remember``: by the launcher, or by the catalog's answer for its path).
    ``start`` is the folder of the most recent launch (the working folder by default): what its
    relative files were read from; it bounds nothing. Nothing here browses the disk: a page reads the
    files it is named and lists the folders of the projects a person opened (``projects.py``).
    """

    # The link for the engine's page (``GET /api/v1/local/link``): the page's own address
    # (``EngineApp.default_app``) and a CAD app card's Copy link (``mcp/http.py``). None: no link here.
    issue_link = None

    def __init__(self, *, host: str, port: int, dist_dir: str = "", start: str | None = None, identity: str | None = None, documents=None):
        from cad_server._internal.picker import available, takes_either

        from .reveal import available as reveal_available

        # The engine's documents (an .xbf, a STEP): each served off the request, and the page's
        # reads dispatched directly to its document server (``documents.py``).
        self.engine_documents = documents or EngineDocuments(on_crash=lambda error: self._crashed(error, bugs_only=True))
        # The browser page's router (``EngineApp.default_app``), whose reads say a page shows a document
        # (``serve.Server.in_page``); never an MCP session's request (``Caller``).
        self.page = False
        self._exports = None
        self._watcher = None
        self.start = to_posix_path(os.path.abspath(start if start is not None else _working_folder()))
        # Whether this computer has a chooser for the home's Import (``POST /api/v1/local/pick``), and whether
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
        # The files this app knows by id (``remember``); the engine's app keeps them in its server.
        self._files: dict[str, str] = {}
        # A file a project's folder lists through a linked folder in it, by its id: the path it was reached by
        # (``projects.Projects.holding``), which its page and its library entry say it is in.
        self._reached_by: dict[str, str] = {}
        # A file a project's folder lists that is no document, by its id: its path, for Open in alone (``open_in``).
        self._listed: dict[str, str] = {}
        # Each document's kind, by its id, once known (``kind_of``): an id never changes kind.
        self._kinds: dict[str, str] = {}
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
        """Serve what runs inside as ``caller``'s (``Caller``): the requests of an MCP session, on the engine's one
        router."""
        token = _CALLER.set(caller)
        try:
            yield
        finally:
            _CALLER.reset(token)

    @property
    def exports(self):
        # CadApp handles concurrent requests; construct exactly one coordinator per session.
        from .exports import ExportJobs
        with _EXPORTS_LOCK:
            if self._exports is None:
                self._exports = ExportJobs(self.engine_documents.server)
            return self._exports

    # --- server info ------------------------------------------------------

    def server_info(self) -> dict:
        from cad_server import __version__

        return {
            "app": "cad-viewer",
            # The release this server runs: a page that sees another answer after its engine came back
            # reloads into it (an update).
            "release": __version__,
            # The start-time token, NOT identity_token() re-evaluated: a
            # session reports the code it was created with,
            # not the code now on disk. It is also what the browser's reload
            # watcher compares against to notice that this server has become
            # other code on the same port (a restarted checkout, an upgrade).
            "identityToken": self.identity_token,
            # Which file manager Reveal opens: darwin, win32 or linux.
            "platform": sys.platform if sys.platform in ("darwin", "win32") else "linux",
            # The OS identity of the engine serving this page.
            "user": os_user(),
            # The person's home folder: a page says a path in it from ``~``, and it is no project.
            "home": to_posix_path(os.path.expanduser("~")),
            # The folder of the most recent launch, its relative files' folder. Not a boundary.
            "start": self.start,
            "pick": self.pick,
            # Whether this computer has a file manager Reveal can open: the page offers it only where it does.
            "reveal": self.reveal,
            # Whether that chooser takes a file or a folder in one (a Mac's): the home's Import is one button.
            "pickAny": self.pick_any,
            "port": self.port,
            "pid": os.getpid(),
        }

    def remember(self, path) -> str:
        """An on-disk file the page or a launcher opens, known by its id from now on: its id."""
        found = canonical(path)
        ident = file_id(found)
        self._files[ident] = found
        return ident

    def file_of(self, ident: str) -> str | None:
        """The canonical path of the on-disk file of id ``ident`` this app knows, else None."""
        return self._files.get(ident)

    def _file_of(self, ident: str) -> str | None:
        """The path of the file of id ``ident`` while it is there (``projects.locate``: a file this app was
        named, the library's, a project folder's), else None."""
        return locate(ident, self, self.library, self.projects)

    def _reached(self, file, ident) -> str | None:
        """The path the file of id ``ident`` was reached by: the one a page names (``file``) where it is not
        where the file is (a linked folder's), else the one a project's folder listed it by or its library entry
        keeps, either while it still reaches the file (``library.reaching``); None for none."""
        from cad_server.engine.library import reaching

        if file:
            given = os.path.normpath(absolute_path(file))
            if os.path.normcase(given) != os.path.normcase(canonical(given)):
                return given
        path = self.file_of(ident) or ""
        entry = self.library.read()["files"].get(ident) or {}
        return reaching(self._reached_by.get(ident), path) or reaching(entry.get("reached"), path)

    def _catalog(self, file=None, ident=None) -> tuple[dict, dict | None]:
        """The catalog of one document -- ``file``, an absolute path, registered by its id
        (``remember``), or ``ident``, a document's id: a file's or a model's the engine holds -- its
        row, with its ``id`` and the project it is in (``project``: ``{id, name, root, folder}``, null for a
        standalone one), or none when it has none (``missing`` says why for an id), and its
        revision -- a digest of the entries; and the model the engine holds where the row is a model's
        (``model_catalog.held``), else None. A file is written whole, by rename, by every writer
        cadgen has, so a read never meets one half written."""
        from .model_catalog import held, row

        missing = ""
        entry = model = None
        if ident:
            if not is_id(ident):
                raise ValueError(f"{ident} is not a document id")
            path = self._file_of(ident)
            # A model a live worker holds is the model; else its .xbf, read as the file it is.
            if path is None or path.lower().endswith(".xbf"):
                model = held(ident)
            entry = row(ident, model) if model is not None else catalog_entry(path) if path is not None else None
            if entry is None:
                missing = f"no document {ident} is held"
        elif file:
            path = absolute_path(file)
            entry = catalog_entry(path)
            if entry is not None:
                found = self.remember(path)
                if path.lower().endswith(".xbf"):
                    model = held(found)  # opened by its path: the model, live, while a worker holds it
                    if model is not None:
                        entry = row(found, model)
        if entry is not None and "id" not in entry:
            entry["id"] = file_id(entry["file"])
        if entry is not None:
            # The project it is in (``projects.py``) and the folder of it the document is in, by the path it was
            # reached by (the page's, else the one its library entry keeps: a file in a linked folder inside a
            # project's is that project's), else by where it is.
            source = (model.get("source") or {}).get("xbf") if model is not None else entry["file"]
            entry["project"] = self._project_of(self._reached(file, entry["id"]) if model is None else None,
                                                canonical(source) if source else None)
        entries = [entry] if entry else []
        answer = {"schemaVersion": CAD_CATALOG_SCHEMA_VERSION, "entries": entries, "revision": catalog_revision(entries)}
        if missing:
            answer["missing"] = missing
        return answer, model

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

        The page lives at ``/`` and nothing else here is a directory, so this is
        an ordinary static server: serve the file if the bundle has it,
        otherwise fall back to index.html — EXCEPT under ``/assets/``, where a
        miss must be a 404 rather than HTML, or a stale hashed bundle reference
        turns into an ES-module parse error instead of a readable status, and
        at an address below the root (``/a/b``, ``/<id>/``): the page reads its
        scripts at ``./assets/`` (the build's base is relative, so the share
        service and the CAD app can serve it from roots of their own), which from
        there is a folder that does not exist, and the page would be blank.
        """
        if not self.dist_dir:
            # No built client. Answering here rather than joining against an
            # empty base is load-bearing: os.path.join("", x) resolves against
            # the CURRENT WORKING DIRECTORY, which would silently turn the
            # viewer into a static server for wherever it was launched from.
            # It says why, as ``cad viewer`` does: a build's ``view:`` link leads here in a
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
        if self._serve_file(response, file_path, content_type_for_static_asset(file_path)):
            return
        if request_path.startswith("/assets/"):
            response.send_plain(404, "Not found")
            return
        if "/" in pathname[1:]:
            response.send_plain(404, "Not found: the viewer's pages are / and /<document id>")
            return
        index_html = os.path.join(self.dist_dir, "index.html")
        if not self._serve_file(response, index_html, content_type_for_static_asset(index_html)):
            response.send_plain(404, "Not found")

    # --- dispatch ---------------------------------------------------------

    def handle(self, request, response) -> None:
        """Dispatch one request and record unexpected route failures."""
        try:
            self._dispatch(request, response)
        except ConnectionError:
            raise  # the page left mid-request (a Response's own writes never raise it): no crash of ours
        except Exception as error:
            # Past every route's own answer: a crash of this server's, answered as each front end answers
            # one (a 500), and counted by telemetry (``cad_server/analytics.py``).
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
            # The CAD app as one module, which a card's shell imports (``cad_server.assets``): the
            # engine's release, whatever release the host kept the shell of.
            from cad_server.assets import cad_app_code

            code = cad_app_code()
            if code is None:
                from cad_server._internal.launch import reinstall_command

                send_json(response, 404, {"error": "this install has no CAD app build",
                                          "hint": f"install cad again: `{reinstall_command()}`"})
            else:
                response.send_bytes(200, code, "text/javascript; charset=utf-8")
            return
        if method == "GET":
            if pathname.startswith(view_core.ROUTE):
                # The page's view core, beside it: cad-occt's module and its texts, never a copy in the page's build
                # (``view_core``). Its module is named by its content, so the browser keeps it, and the code it
                # compiled from it, for good.
                view_core.answer(response, pathname[len(view_core.ROUTE):], immutable=True)
                return
            self._serve_dist(request, response)
            return
        # A page answers GET alone: anything else at a page's path is no route, never the SPA.
        send_json(response, 404, {"error": f"no route {method} {pathname}", "hint": _ROUTES_HINT})

    # --- the API: /api, and /api/v1 until the page reads the new routes -------------------------

    def _api(self, request, response) -> None:
        """One request of the API, answered by its family; ``ApiError`` for one no route answers, or one its route
        refuses. Under ``/api``, a document's read, its files, its preview, its exports and the event stream
        (``_document_routes``, ``_events``); under ``/api/v1``, the routes the page read before them (``kinds.py``).
        The families that are the same under both (``server``, ``settings``, ``projects``, ``exports``, ``local``)
        answer at either, by one implementation (``_family``)."""
        pathname = request.path
        if pathname.startswith(API + "/"):
            parts = pathname[len(API) + 1:].split("/")
            head, rest = parts[0], parts[1:]
            if head == "look" and rest == ["environment"]:
                # The environment the look of the regular display modes draws in, as the engine serves it.
                return self._methods(request, {"GET": lambda: self._relay(request, response, "/api/v1/look/environment")})
            if head == "documents":
                return self._documents(request, response, rest)
            if head == "server" and not rest:
                return self._methods(request, {"GET": lambda: send_json(response, 200, self.api_server())})
            if head == "projects":
                return self._projects(request, response, rest)
            return self._family(request, response, head, rest)
        if not pathname.startswith("/api/"):
            raise ApiError(404, f"no route {pathname}", _ROUTES_HINT)
        parts = pathname[len("/api/"):].split("/")
        head, rest = parts[0], parts[1:]
        if head == "documents":
            return self._document_routes(request, response, rest)
        if head == "events" and not rest:
            return self._methods(request, {"GET": lambda: self._events(request, response)})
        if head == "home" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self._home(request.query)),
                                           "POST": lambda: send_json(response, 200, self._change_home(request))})
        if head == "server" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.server_read())})
        if head == "projects":
            # Opened and forgotten here; read by the home's read of each place (``GET /api/home``).
            if not rest:
                return self._methods(request, {"POST": lambda: self._open_project(request, response)})
            if len(rest) == 1:
                return self._methods(request, {"DELETE": lambda: self._remove_project(response, rest[0])})
            raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)
        return self._family(request, response, head, rest)

    def _family(self, request, response, head, rest) -> None:
        """A family the same under ``/api`` and ``/api/v1``: the person's settings, the export jobs, this computer's
        actions."""
        if head == "settings" and not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.settings()),
                                           "PUT": lambda: send_json(response, 200, self._change_settings(request))})
        if head == "exports":
            return self._export_jobs(request, response, rest)
        if head == "local":
            return self._local(request, response, rest)
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    def _methods(self, request, routes: dict) -> None:
        """The route's answer to the request's method, or a 405 naming the methods it takes."""
        answer = routes.get(request.method)
        if answer is None:
            raise ApiError.method(request.method, request.path, tuple(routes))
        return answer()

    def api_server(self) -> dict:
        """``GET /api/v1/server``: who this engine is (``server_info``), the token of this start of it
        (``instance``: a page that sees another one reloads), the kinds of documents it reads and
        what each exports, and the release this server runs (``release``)."""
        return {**self.server_info(), **self._version(), "kinds": _KINDS_READ}

    def server_read(self) -> dict:
        """``GET /api/server``: who this engine is -- the engine's facts its event stream says (``engine_facts``:
        ``instance``, ``identityToken``, ``release``, ``update``, ``notices``), the system its file manager is
        (``platform``), the person's home folder and the folder of the most recent launch (``home``, ``start``) --,
        what it does here for whoever asks (``capabilities``) and the kinds of documents it reads and what each
        exports (``kinds``)."""
        info = self.server_info()
        return {"app": info["app"], **self.engine_facts(), "platform": info["platform"], "home": info["home"],
                "start": info["start"], "capabilities": self.capabilities(), "kinds": _KINDS_READ}

    def capabilities(self) -> dict:
        """What this engine does for the caller asking, as data: a chooser for the home's Import (``pick``), one that
        takes a file or a folder at once (``pickAny``, a Mac's), a file manager Reveal opens (``reveal``), the page's
        link (``link``: ``GET /api/local/link``), the web viewer's page opened in the person's browser by the caller's
        own server (``openInBrowser``: a CAD app's, on a computer with a display; the browser page is a browser), and
        usage counted (``activity``: ``POST /api/local/activity``)."""
        from .browser_open import display_refusal

        return {"pick": self.pick, "pickAny": self.pick_any, "reveal": self.reveal, "link": self.issue_link is not None,
                "openInBrowser": _CALLER.get() is not None and display_refusal() is None,
                "activity": self.analytics is not None}

    def settings(self, share=None) -> dict:
        """``GET /api/v1/settings``: the person's settings every CAD view reads -- the language they
        chose (``cad_server/language.py``), whether usage stats are shared (``telemetry``: null
        where this server keeps none), the releases whose What's new they have seen, with the one
        this installation runs (``whats_new``, ``cad_server/whats_new.py``), and the project's notices they
        dismissed (``notices``, ``cad_server/notices.py``)."""
        from cad_server import language, notices, whats_new

        return {"language": language.read(), "telemetry": self._consent(share) if self.analytics is not None else None,
                "whats_new": whats_new.read(), "notices": notices.dismissed()}

    def _change_settings(self, request) -> dict:
        """``PUT /api/v1/settings`` with part of the settings -- ``{"language": {"locale"}}``,
        ``{"telemetry": {"share"}}``, ``{"whats_new": {"seen"}}``, ``{"notices": {"dismissed"}}`` or several --
        answered with the settings as they now are. It takes what ``GET`` answers: the telemetry's read-only
        ``reason``, ``policy`` and ``saved`` and What's new's ``release`` ride along and are ignored, a null
        telemetry (a server that keeps none) changes nothing, and What's new's ``seen`` and the notices'
        ``dismissed`` are added to what is kept, never taken from it, so a page that puts back what it read, one
        value changed, changes that value."""
        from cad_server import language, notices, whats_new

        self._limit(request, 4096)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= {"language", "telemetry", "whats_new", "notices"}:
            raise ValueError("a settings change is {\"language\"?: {\"locale\"}, \"telemetry\"?: {\"share\"}, "
                             "\"whats_new\"?: {\"seen\"}, \"notices\"?: {\"dismissed\"}}")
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
        share = None
        if payload.get("telemetry") is not None:
            telemetry = payload["telemetry"]
            if type(telemetry) is not dict or not isinstance(telemetry.get("share"), bool) \
                    or not set(telemetry) <= {"share", "reason", "policy", "saved"}:
                raise ValueError("a telemetry change is {\"share\": true or false}")
            if self.analytics is None:
                raise ApiError(409, "this server keeps no usage stats", "change it in the app menu of CAD's page in your browser")
            share = telemetry["share"]
        answer = self.settings(share)
        self.watcher.refresh()  # every page's stream says the settings as they are now
        return answer

    @staticmethod
    def _limit(request, limit: int) -> None:
        """A body over ``limit`` bytes is refused (413) before it is read."""
        if int(request.header("content-length") or 0) > limit:
            raise ApiError(413, f"the request's body is over {limit} bytes", "send less", [("connection", "close")])

    # --- documents ------------------------------------------------------------

    def _documents(self, request, response, rest) -> None:
        if not rest:
            return self._methods(request, {
                "GET": lambda: send_json(response, 200, self.documents(request.query)),
                "POST": lambda: self._open(request, response),
                "PATCH": lambda: self._patch_documents(request, response)})
        first = rest[0]
        if first in KINDS and len(rest) > 1:
            return self._kind_route(request, response, first, rest[1], rest[2:])
        ident = first
        if PREVIEW_MARK in ident:
            # A page's preview is no document: it has no envelope, version, thumbnail or export.
            raise ApiError(404, f"no route {request.path}", f"a preview's routes are {_PREVIEW_ROUTES}, "
                           "under /api/v1/documents/xbf/<id>~preview-<token>/")
        if len(rest) == 1:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.envelope(ident))})
        if rest[1:] == ["version"] and self.kind_of(ident) in FILES_KINDS:
            # A KiCad document's, a robot's: its files' version together (``kicad_project``, ``robot_files``),
            # answered here.
            return self._methods(request, {"GET": lambda: self._files_version(request, response, ident)})
        if rest[1:] == ["version"]:
            # Waited on by a page: answered as soon as the document's version is not ``after``.
            return self._methods(request, {"GET": lambda: self._relay(request, response, f"/api/doc/{ident}/version",
                                                                      request.query)})
        if rest[1:] == ["thumbnail"]:
            return self._methods(request, {"GET": lambda: self._thumbnail(response, ident)})
        if rest[1:] == ["exports"]:
            return self._methods(request, {"POST": lambda: self._export(request, response, ident)})
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    def documents(self, query) -> dict:
        """``GET /api/v1/documents``: Recents (``recents.py``: the library's files that are there, a model its
        ``.xbf``), each its row with its document's ``id``, ``kind`` and ``api`` and the id of the project it is in
        (``project``: ``projects.py``; null for a standalone one). With ``path``, the file at that absolute path
        alone, as its envelope (``envelope``), known by its id from then on; none for a file no page reads."""
        from .recents import listing

        if query.get("path") is not None:
            catalog, model = self._catalog(query.get("path"), None)
            return {"documents": [self._envelope(catalog, model)] if catalog["entries"] else []}
        return {"documents": listing(self.library, self.notes, self.projects)}

    def envelope(self, ident) -> dict:
        """``GET /api/v1/documents/<id>``: what the document of id ``ident`` is (``_envelope``); 404
        for an id that names nothing: no worker holds it and its file is not there."""
        return self._envelope(*self._known(ident))

    def _known(self, ident) -> tuple[dict, dict | None]:
        """``_catalog`` of the document of id ``ident``; 404 for an id no document has (``envelope``), with the
        ``path`` of the file it named where this server knows it (``_named``): a page says that file is gone."""
        if not is_id(ident):
            raise ApiError(404, f"{ident} is not a document id", "a document's id is the one its page, /<id>, names")
        catalog, model = self._catalog(None, ident)
        if not catalog["entries"]:
            named = self._named(ident)
            raise ApiError(404, catalog["missing"], "run the model's script again, or open the file from where it is now",
                           **({"path": to_posix_path(named)} if named else {}))
        return catalog, model

    def _named(self, ident) -> str | None:
        """The file document ``ident`` was, there or not: the one this app was named for it, else its library entry's."""
        return self.file_of(ident) or (self.library.read()["files"].get(ident) or {}).get("path") or None

    def _envelope(self, catalog: dict, model: dict | None) -> dict:
        """A document as every page reads it first: its ``id`` and ``kind``, its ``name``, its
        ``version``, its ``state`` (a model's, the engine's: ``live`` while a worker holds it,
        ``held``, ``building``, ``failed``; a file's ``live``: it follows its disk), its ``source``
        (the script and function that build a model, a file's path, and whether that file is there
        now, ``present``: a page offers what acts on the file only then), who made it (``producers``),
        where its kind's reads are (``api``), the formats it exports (``exports``) -- and its catalog
        row as the page shows it (``entry``) with that row's digest (``revision``, which a page that
        only watches for change compares). A document the engine serves (a model's, an ``.xbf``'s,
        a STEP's) says whether the engine holds its read now (``held``), asked without starting one. An
        ``.xbf`` is a model's document opened from disk (kind ``xbf``): its ``source`` the file, no producer,
        and what it exports (``kinds.EXPORTS``: an ``.xbf``'s the same, whoever made it)."""
        from cad_server import __version__

        row = catalog["entries"][0]
        ident = row["id"]
        if model is not None:
            source = model.get("source") or {}
            state = str(model.get("state") or "held")
            kind = XBF
            # Named by its .xbf's file name, as its row is and as the same document read from that file is.
            found = {"name": str(row.get("name") or source.get("name") or ""),
                     "version": str(model.get("version") if model.get("version") is not None else row.get("hash") or ""),
                     "state": state,
                     # `/`-separated, as a file's path is (its row's ``file``), whichever way its id was found.
                     "source": {"type": "script", "path": to_posix_path(source["script"]) if source.get("script") else None,
                                "function": source.get("name"),
                                "present": _is_file(source.get("script"))},
                     "producers": [{"tool": "cad", "release": __version__ if state == "live" else None,
                                    "at": model.get("builtAt")}]}
        else:
            kind = file_kind(row["file"])
            found = {"name": node_basename(row["file"]), "version": str(row.get("hash") or ""), "state": "live",
                     "source": {"type": "file", "path": row["file"], "present": _is_file(row["file"])}, "producers": []}
        if kind in ENGINE_KINDS:
            # Held: read and served now (``serve.Server.listing``: an .xbf's or a STEP's read), or a live model's,
            # registered; a file only known by its id is not (``serve.Server.holds_read``).
            server = self.engine_documents.server
            found["held"] = server is not None and server.holds_read(ident)
        return {"id": ident, "kind": kind, **found, "api": document_api(kind, ident),
                "exports": list(EXPORTS[kind]),
                "schemaVersion": catalog["schemaVersion"], "entry": row, "revision": catalog["revision"]}

    def _open(self, request, response) -> None:
        """``POST /api/v1/documents``: a file opened as a document -- ``{"path"}``, its absolute path
        -- or a model the engine holds made served -- ``{"id"}`` -- answered ``201 {"id", "kind",
        "api", "name"}``, ``name`` the name the engine gives a document its file names none of (``_fallback_name``).
        The engine reads nothing of an ``.xbf`` or a STEP for it: its page reads the file (``source``).
        A model the engine holds is served off the request (``documents.py``): while it is, ``202`` with the same
        body, its ``state`` ``reading`` and when to ask again (``retryMs``, and ``Retry-After``)."""
        self._limit(request, 8192)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or len(payload) != 1 or not set(payload) <= {"path", "id"}:
            raise ValueError("a document opened is {\"path\": its absolute path} or {\"id\": a model's id}")
        if "id" in payload:
            ident = payload["id"]
            if not isinstance(ident, str) or not is_id(ident):
                raise ValueError(f"{ident!r} is not a document id")
            kind = self.kind_of(ident)
            if kind is None:
                self.envelope(ident)  # its 404, the engine's reason
                raise ApiError(404, f"no document {ident}", "run the model's script again")
            target = ident
        else:
            target = absolute_path(payload["path"])
            kind = file_kind(target)
            if kind is None or extension_of(target) not in VIEWER_EXTENSIONS:
                raise ApiError(400, f"CAD opens {_CAD_EXTENSIONS} files; {node_basename(target)} is not one.",
                               "name a CAD file by its absolute path")
            if not os.path.isfile(target):
                raise ApiError(404, f"no CAD file at {target}", "name a file that exists, by its absolute path")
            ident = self.remember(target)
        if kind in ENGINE_KINDS:
            caller = _CALLER.get()
            status, body = self.engine_documents.response(target, *(caller.hold if caller is not None else ()))
            if status == 202:
                retry = max(1, -(-int(body.get("retryMs") or 0) // 1000))
                return send_json(response, 202, {"id": ident, "kind": kind, "api": document_api(kind, ident),
                                                 "name": self._fallback_name(target), **body},
                                 [("retry-after", retry)])
            if status != 200:
                # A file the engine may not read names its own remedy and ``code`` (``documents._unreadable``).
                raise ApiError(status, str(body.get("error") or "the engine would not serve it"),
                               body.get("hint") or "check that the file is whole, then open it again",
                               **{key: body[key] for key in ("code",) if key in body})
            ident = body["doc"]
        send_json(response, 201, {"id": ident, "kind": kind, "api": document_api(kind, ident),
                                  "name": self._fallback_name(target)})

    @staticmethod
    def _fallback_name(target: str) -> str:
        """The name the engine gives a document, or a root of one, that its file names none of: the stem of its file
        (an ``.xbf``'s, a STEP's: ``Path.stem``, as ``document.Loaded`` names it), or for a model opened by its id,
        its ``.xbf``'s stem, else its function's name. A file of several roots is named by it, and each unnamed root
        by it with its place among them from 1 (``plate2``); one root named nothing is named by it."""
        if is_id(target):
            from .model_catalog import held

            source = (held(target) or {}).get("source") or {}
            xbf = source.get("xbf")
            return os.path.splitext(re.split(r"[\\/]", xbf)[-1])[0] if isinstance(xbf, str) and xbf \
                else str(source.get("name") or "")
        return os.path.splitext(node_basename(target))[0]

    def _patch_documents(self, request, response) -> None:
        """``PATCH /api/v1/documents``: a change to Recents (``_change_recents``), answered with Recents
        as it now is."""
        self._limit(request, _LIBRARY_BODY_LIMIT)
        self._change_recents(json.loads(request.body() or b"{}"))
        send_json(response, 200, self.documents(request.query))

    def _export(self, request, response, ident) -> None:
        """``POST /api/v1/documents/<id>/exports``: an export of that document, its job answered at
        once (202, ``exports.ExportJobs``), read at ``/api/v1/exports/<job>``. The request names the
        document as the page shows it (``source``: ``{doc, revision}``, a mesh file's ``doc`` its
        path), which must be this one."""
        self._limit(request, 65536)
        payload = json.loads(request.body() or b"{}")
        doc = (payload.get("source") or {}).get("doc") if type(payload) is dict else None
        if not isinstance(doc, str) or not (doc == ident or (not is_id(doc) and self._same_file(doc, ident))):
            raise ApiError(400, f"the export's source is not document {ident}", "export the document the page shows")
        self.exports.answer(response, lambda jobs: (202, jobs.create(payload)))

    def _same_file(self, path, ident) -> bool:
        try:
            return canonical(absolute_path(path)) == self._file_of(ident)
        except (OSError, ValueError):
            return False

    def _export_jobs(self, request, response, rest) -> None:
        """``/api/v1/exports``: the session's epoch (``GET``), a job's state (``GET <job>``) and its
        file (``GET <job>/file``, a browser download)."""
        if len(rest) <= 2 and (len(rest) < 2 or rest[1] == "file") and all(rest):
            return self._methods(request, {"GET": lambda: self.exports.handle(request, response, rest)})
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    # --- a document: /api/documents ----------------------------------------------------

    def _document_routes(self, request, response, rest) -> None:
        """``/api/documents``: a document's read (``read_document``), one of its files' bytes (``file``), its
        picture, an export of it and a preview of it at other values of its parameters. A preview
        (``<id>~preview-<token>``) is a document of its own id, read and sent by the same two routes."""
        if not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200,
                                                                    self.read_document(path=request.query.get("path")))})
        ident, tail = rest[0], rest[1:]
        if not tail:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.read_document(ident))})
        if tail == ["file"]:
            return self._methods(request, {"GET": lambda: self._document_file(request, response, ident)})
        if PREVIEW_MARK not in ident:
            if tail == ["thumbnail"]:
                return self._methods(request, {"GET": lambda: self._thumbnail(response, ident)})
            if tail == ["exports"]:
                return self._methods(request, {"POST": lambda: self._export_document(request, response, ident)})
            if tail == ["preview"]:
                return self._methods(request, {"POST": lambda: self._preview_document(request, response, ident)})
        raise ApiError(404, f"no route {request.path}", _DOCUMENT_HINT)

    def _document_path(self, ident) -> tuple[str, str]:
        """The file and kind of document ``ident`` while its file is there; 404 for an id that names nothing, with the
        ``path`` of the file it was where this server knows it, so a page says that file is gone."""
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
        type's ``facts`` where it has any (a robot's), its ``build`` where the engine has one (a model whose build a
        live worker holds, a build under way or failed), its ``parameters`` where a live worker holds its build (what a
        preview builds at, each with whether a preview may set it), the formats it ``exports``, and what this computer knows of it (``local``: its ``path``,
        the ``project`` it is in, its ``producers``, whether their source is there, ``sourcePresent``)."""
        from .document_files import entries

        given = None
        if path is not None or ident is None:
            if not isinstance(path, str) or not path:
                raise ValueError("a document is read by its id, or ?path= its file's absolute path")
            given = absolute_path(path)
            if file_kind(given) is None or not is_catalog_file(given):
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
        build = self._build_of(ident, live is not None)
        if build is not None:
            answer["build"] = build
        if live is not None and live["parameters"] is not None:
            answer["parameters"] = live["parameters"]
        answer["exports"] = list(EXPORTS[kind])
        source = (live or {}).get("source") or {}
        script = source.get("script")
        answer["local"] = {
            "path": to_posix_path(target),
            "project": self._project_of(self._reached(given, ident), canonical(target)),
            "producers": [{"tool": "cad", "release": _release(), "at": source.get("builtAt"),
                           "script": to_posix_path(script) if script else None, "function": source.get("name")}]
            if live is not None else [],
            "sourcePresent": _is_file(script)}
        return answer

    def _live_model(self, ident) -> dict | None:
        """What the engine knows of document ``ident`` while a live worker holds the build that wrote its file:
        ``{"source": {"script", "name", "builtAt"}, "parameters": [...] or None}``; None for every other file, and for
        an application with no engine. The engine's application says (``engine_app.ViewerApp``)."""
        return None

    def _build_of(self, ident, live: bool) -> dict | None:
        """Document ``ident``'s build as the engine has it (``serve.Server.build_of``): ``{"state": "idle" |
        "building" | "failed", "progress": its last frame, "failure": what failed}``, for a model a live worker holds
        and for any document the engine has seen a build or an import of; None for any other."""
        server = self.engine_documents.server
        build = server.build_of(ident) if server is not None else None
        if build is None or (not live and not build["progress"]):
            return None
        return {"state": "building" if build["building"] else "failed" if build["failed"] else "idle",
                "progress": build["building"], "failure": build["failed"]}

    def _preview_read(self, ident) -> dict:
        """A preview's read (``<id>~preview-<token>``): a document of its own id, one file -- its document's as the
        worker that built it serialised it, named as its document's file -- that no export, no picture and no
        listing names; 404 once it is let go."""
        from .document_files import together

        base = ident.split("~", 1)[0]
        path = self._file_of(base) if is_id(base) else None
        if path is None or file_kind(path) != XBF:
            raise ApiError(404, f"no preview {ident}", "preview the values again")
        data, version = self._preview_source(ident)
        name = node_basename(path)
        return {"id": ident, "kind": XBF, "name": name, "version": together([(name, path, version)]),
                "files": [{"name": name, "size": len(data), "version": version}], "exports": []}

    def _document_file(self, request, response, ident) -> None:
        """``GET /api/documents/<id>/file?name=<name>``: one file of the document by the name its read lists, its
        version in ``x-cad-version`` (``VERSION_HEADER``), a range answered as every file is (``Response``), its
        ``etag`` naming the bytes themselves (``response.file_etag``; a preview's, its token). A name the listing does
        not hold now is a 404: the path opened is the listing's own. A file this account may not read is a 403
        (``code`` ``unreadable``)."""
        from .document_files import file_of

        name = request.query.get("name")
        if not name:
            raise ValueError("a document's file is named by the name its read lists: ?name=<name>")
        if PREVIEW_MARK in ident:
            read = self._preview_read(ident)
            if name != read["name"]:
                raise ApiError(404, f"{name} is no file of {ident}", "read the files its read lists")
            data, version = self._preview_source(ident)
            return response.send_bytes(200, data, "application/octet-stream", (*RAW_FILE_HEADERS, (VERSION_HEADER, version)),
                                       etag=f'"{version}"')
        path, kind = self._document_path(ident)
        where = file_of(self._listing(ident, path, kind), name)
        try:
            found = os.stat(where) if where is not None else None
        except OSError:
            found = None
        if found is None or not stat.S_ISREG(found.st_mode):
            raise ApiError(404, f"{name} is no file of document {ident} now", "read the files its read lists")
        try:
            response.stream_file(where, found, content_type_for_path(where), RAW_FILE_HEADERS, version_of=stamp)
        except PermissionError as error:
            # A file another program holds, or this account may not read: the person's to free, said with what to do.
            from .documents import _unreadable

            refused = _unreadable(where, error)
            if refused is None:
                raise
            raise ApiError(refused[0], refused[1]["error"], refused[1]["hint"], code=refused[1]["code"]) from None

    def _export_document(self, request, response, ident) -> None:
        """``POST /api/documents/<id>/exports``: an export of the document as the page shows it, its job answered at
        once (202, ``exports.ExportJobs``), read at ``/api/exports/<job>``. Its ``source`` is ``{"doc": <id>,
        "revision": <its read's version>}``: refused (409) where the document's files are not that version now, and by
        the export itself where its file changes after (its file's version, which the job checks again)."""
        from .exports import ExportError

        self._limit(request, 65536)
        payload = json.loads(request.body() or b"{}")
        source = payload.get("source") if type(payload) is dict else None
        if not isinstance(source, dict) or source.get("doc") != ident:
            raise ApiError(400, f"the export's source is not document {ident}", "export the document the page shows")
        path, kind = self._document_path(ident)
        if payload.get("format") not in EXPORTS[kind]:
            offered = ", ".join(EXPORTS[kind]) or "nothing"
            raise ApiError(400, f"a {kind} does not export as {payload.get('format')!r}", f"name one it offers: {offered}")
        found = self._listing(ident, path, kind)

        def create(jobs):
            if source.get("revision") != found.version:
                raise ExportError("The source changed. Open Export again to use the displayed revision.", 409)
            return 202, jobs.create(payload, file=found.files[0][1:])

        self.exports.answer(response, create)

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

    # --- the event stream: /api/events ---------------------------------------------------

    def _events(self, request, response) -> None:
        """``GET /api/events?doc=<id>&doc=<id>&home=<place>&export=<job>``: one page's event stream
        (``text/event-stream``, ``watcher.py``): first what each thing it names is now -- the engine (``engine``), each
        document's files (``document``) and its build where one is under way or failed (``build``), each place of the
        home's revision (``home``), each export job it names (``export``), the settings (``settings``) -- then each
        change as it comes, and a comment every ``HEARTBEAT_SECONDS`` when there is none. It ends when the page leaves
        or the engine stops; a page that connects again reads the current state again. Its documents are watched while
        it is open (law 18). A name it cannot watch -- an id that is no document's, a place that is none, a job this
        engine does not hold (one of an engine before a restart) -- is left out and said, one ``refused`` event each
        (``{"kind": "document" | "place" | "export", "name", "error"}``, as a sync says it), and the rest stand; only an
        address that names something else than ``doc``, ``home`` and ``export`` is a 400."""
        unknown = sorted({name for name, _value in request.query if name not in ("doc", "home", "export")})
        if unknown:
            raise ApiError(400, f"an event stream names doc, home and export, not {', '.join(unknown)}",
                           "name documents by doc=<id>, places by home=<place>, export jobs by export=<job>")
        refused: list = []
        documents, places, exports, fixed = self._subjects(request.query.get_all("doc"), request.query.get_all("home"),
                                                           request.query.get_all("export"), refused)
        if not response.streams:
            raise ApiError(400, "an event stream needs a connection of its own", "read the documents' routes instead")
        with self.watcher.subscribe(self, documents, places, exports, page=self.page) as subscription:
            stream = response.events()
            events, cursor = subscription.since(None)
            events[1:1] = [*fixed, *(("refused", item) for item in refused)]
            beat = time.monotonic()
            while not stream.gone:
                for name, data in events:
                    if not stream.send(name, data):
                        return
                if events:
                    beat = time.monotonic()
                elif time.monotonic() - beat >= HEARTBEAT_SECONDS:
                    if not stream.comment():
                        return
                    beat = time.monotonic()
                if not subscription.wait(cursor, max(0.0, min(_STREAM_LOOK, beat + HEARTBEAT_SECONDS - time.monotonic()))) \
                        or stream.left():
                    return
                events, cursor = subscription.since(cursor)

    def _subjects(self, idents, places, exports, refused: list | None = None) -> tuple[list, list, list, list]:
        """What a stream or a caller without one names (``_events``, ``events_since``): each document by id, with its
        file and kind where it names one now (``(id, path, kind)``); each place of the home, checked
        (``home.parse_place``); each export job, one of this router's; and a preview's ``document`` event each, what
        it is now (a preview never changes). A name that is none of these -- an id that is no document id, a place
        that is none, a job this router does not hold -- is a ``ValueError``, or, given ``refused``, is left out and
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
        jobs, held = self._exports, []
        for job in dict.fromkeys(exports):
            known = False
            if jobs is not None:
                with jobs.changed:
                    known = job in jobs.jobs
            if not known:
                refuse("export", job, f"{job!r} is no export job of this engine's")
                continue
            held.append(job)
        return documents, checked, held, fixed

    def events_since(self, idents, places, exports, cursor: str | None) -> dict:
        """The events a caller that holds no stream reads (the CAD app's sync): what the documents ``idents``, the
        ``places`` of the home and the export jobs ``exports`` are now (``cursor`` None: the stream's first events),
        else what changed of them since ``cursor``, as ``{"events": [{"event", "data"}], "cursor"}``, the cursor to
        give next, opaque (one of another engine, or given for other documents, places or jobs, reads as none). A name
        that is none of these is left out, the rest answered, and said in ``refused`` (``_subjects``). What they name
        stays watched a while after each read (``watcher.LEASE``)."""
        refused: list = []
        documents, places, exports, fixed = self._subjects(idents, places, exports, refused)
        events, after = self.watcher.since(self, documents, places, exports, cursor)
        if cursor is None:
            events[1:1] = fixed
        answer = {"events": [{"event": name, "data": data} for name, data in events], "cursor": after}
        if refused:
            answer["refused"] = refused
        return answer

    @property
    def watcher(self):
        """The engine's watcher (``watcher.py``): one for every application over one engine; this one's own where
        it has none."""
        with _EXPORTS_LOCK:
            if self._watcher is None:
                from .watcher import Watcher

                self._watcher = Watcher.of(self.engine_documents.server)
            return self._watcher

    def engine_facts(self) -> dict:
        """What a page's event stream says of the engine (``engine``): this start of it (``instance``), the code and
        client it runs (``identityToken``), its ``release``, what the update button shows (``update``) and the
        project's notices for this cad (``notices``), as ``GET /api/server`` says them."""
        found = self._version()
        return {"instance": found["instance"], "identityToken": self.identity_token, "release": found["release"],
                "update": found["cadUpdate"], "notices": found["cadNotices"]}

    def home_place(self, place, words: str = ""):
        """The home's read of ``place`` now (``home.read``: Recents, Starred, the projects, a project's folder; with
        ``words``, a search of its documents): what ``GET /api/home`` answers, and what the watcher's ``home`` event
        says the revision of. One function for both."""
        from .home import read

        return read(self, place, words)

    def _home(self, query) -> dict:
        """``GET /api/home?place=<place>[&q=<words>]``: the place's read (``home.py``), 404 where it names nothing now (a
        project forgotten, a folder gone). Each CAD file a project's folder answers is known by its id from now on
        (``remember``), so its row's ``id`` opens its page and reads it; any other file there is no document, and its
        id names it to Open in alone (``_listed``)."""
        place = query.get("place")
        if not place:
            raise ValueError("the home is read a place at a time: ?place=recents, starred, projects or project/<id>[/<path>]")
        found = self.home_place(place, query.get("q") or "")
        if found.answer is None:
            raise ApiError(404, found.nowhere, "GET /api/home?place=projects lists the projects")
        if place.startswith("project/"):
            for row in found.answer["rows"]:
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
        return found.answer

    def _change_home(self, request) -> dict:
        """``POST /api/home``: a change to what the home shows, of a document by its id (``_HOME_ACTIONS``), answered
        ``{"row"}``, the document's row as it is now: ``star``, ``unstar``, ``opened`` (a page opened it: its library
        entry, made where it had none, and counted), ``remove`` (forgotten from Recents: its entry, and what the engine
        holds of it; no file changes), ``picture`` (``png``) and ``count`` (``parts``), each with the ``version`` of the
        file it was read at (its state token, its bytes' ``x-cad-version``) and kept only while the file is that
        version. A file that is gone is unstarred and forgotten all the same. Every page's stream says each place as it
        is now, at once."""
        from cad_server.engine.library import reaching
        from cad_server.engine.state import file_version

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
        either = action in ("unstar", "remove")  # what a file that is gone takes all the same
        path = self._file_of(ident) or (self._named(ident) if either else None)
        if path is None or (not either and present(path) is None):
            named = path or self._named(ident)
            raise ApiError(404, f"no document {ident} is here", "open the file from where it is now",
                           **({"path": to_posix_path(named)} if named else {}))
        version = payload.get("version")
        if "version" in _HOME_ACTIONS[action]:
            if not isinstance(version, str) or not version:
                raise ValueError(f"{action} takes the version of the file it was read at: its x-cad-version")
            version = version.strip('"')
        if action == "star":
            self.library.pin(path, True)
        elif action == "unstar":
            self.library.pin(path, False)
        elif action == "remove":
            self.forget(ident)
        elif action == "picture":
            png = picture_png(payload.get("png"))
            if version == file_version(path):  # a picture of other bytes than the file's now is none of it
                self.notes.picture(path, png, version)
        elif action == "count":
            parts = payload.get("parts")
            if type(parts) is not int or parts < 0:
                raise ValueError("a count's parts is a whole number")
            if version == file_version(path):  # a count of other bytes than the file's now is no note of it
                self.notes.count(path, parts, version)
        else:
            self.library.opened(path, reached=self._reached_by.get(ident))
            if self.analytics is not None:
                if self._holds_model(ident):
                    self.analytics.opened_document(ident)
                else:
                    self.analytics.opened(path)
        self.watcher.refresh_home()  # every page's stream says its place as it is now
        entry = self.library.read()["files"].get(ident) or {}
        reached = reaching(entry.get("reached"), path) or self._reached_by.get(ident)
        return {"row": row_of(self, ident, path, entry=entry, reached=reached)[0]}

    # --- a kind's documents: /api/v1/documents/<kind>/<id>/... --------------------------

    def kind_of(self, ident) -> str | None:
        """The kind of the document ``ident`` names (a preview's id, ``<id>~preview-<token>``, its document's):
        a file's by its extension (a model's ``.xbf``, ``xbf``), a model's the engine holds ``xbf``; None for
        no document."""
        base = str(ident or "").split("~", 1)[0]
        if not is_id(base):
            return None
        kind = self._kinds.get(base)
        if kind is None:
            path = self._file_of(base)
            kind = file_kind(path) if path is not None else XBF if self._holds_model(base) else None
            if kind is not None:
                self._kinds[base] = kind
        return kind

    def _holds_model(self, ident) -> bool:
        """Whether the engine holds a model of id ``ident`` (``model_catalog.held``)."""
        from .model_catalog import held

        return held(ident) is not None

    def _kind_route(self, request, response, kind, ident, rest) -> None:
        actual = self.kind_of(ident)
        if actual is None:
            self.envelope(ident.split("~", 1)[0])  # its 404, the engine's reason
            raise ApiError(404, f"no document {ident}", _ROUTES_HINT)
        if actual != kind:
            raise ApiError(404, f"{ident} is a {actual}", f"read it at {document_api(actual, ident)}")
        # A preview's id (``<id>~preview-<token>``) names its document's file: a model's its .xbf.
        path = self._file_of(ident.split("~", 1)[0])
        if rest == ["source"] and kind in PAGE_KINDS:
            return self._methods(request, {"GET": lambda: self._engine_source(request, response, kind, ident, path)})
        if kind in FILES_KINDS and (rest == ["project"] or (rest == ["source"] and request.query.get("name") is not None)):
            return self._methods(request, {"GET": lambda: self._document_files(request, response, kind, path, rest)})
        if rest == ["source"] and path is not None:
            return self._methods(request, {"GET": lambda: self._stream(response, path)})
        if kind in ENGINE_KINDS:
            return self._engine_route(request, response, kind, ident, rest)
        raise ApiError(404, f"no route {request.path}", f"a {kind}'s routes are {_KIND_ROUTES[kind]}")

    def _engine_source(self, request, response, kind, ident, path) -> None:
        """``GET .../source`` of a kernel document, or a drawing (``PAGE_KINDS``): its bytes, which its page reads
        itself -- a model's or an ``.xbf``'s file, a STEP's file, a DXF's, a preview's document as an ``.xbf``'s bytes,
        which the worker that built it serialised. Every answer names the version its bytes are, as the version route spells it, in
        ``x-cad-version`` (``VERSION_HEADER``): a page that waited for a version and reads other bytes reads again
        once the version moves. Its ``etag``, on a 200 and on each part of a ranged read (``Range``), names the bytes
        themselves (a file's ``file_etag``, a preview's token, which is its alone): a file replaced with the same
        time and size is the same version but other bytes, which a ranged read never joins to the first's parts.
        Nothing is read by the engine for it."""
        headers = RAW_FILE_HEADERS
        if PREVIEW_MARK in ident:
            data, version = self._preview_source(ident)
            return response.send_bytes(200, data, "application/octet-stream", (*headers, (VERSION_HEADER, version)),
                                       etag=f'"{version}"')
        if path is None:
            self.envelope(ident.split("~", 1)[0])  # its 404, the engine's reason
            raise ApiError(404, f"no document {ident}", _ROUTES_HINT)
        try:
            stat_result = os.stat(path)
        except (OSError, ValueError):
            stat_result = None
        if stat_result is None or not stat.S_ISREG(stat_result.st_mode):
            raise ApiError(404, f"No file at {path}", "the file was moved or deleted: open it from where it is now")
        base = ident.split("~", 1)[0]
        try:
            response.stream_file(path, stat_result, content_type_for_path(path), headers,
                                 version_of=lambda found: self._source_version(base, found))
        except PermissionError as error:
            # A file another program holds, or this account may not read: the person's to free, said with what to do.
            from .documents import _unreadable

            refused = _unreadable(path, error)
            if refused is None:
                raise
            raise ApiError(refused[0], refused[1]["error"], refused[1]["hint"], code=refused[1]["code"]) from None

    def _document_files(self, request, response, kind, path, rest) -> None:
        """A document's files as its page reads them, a KiCad document's project (``kicad_project``) or a robot's
        (``robot_files``): ``GET .../project``, their listing, and ``GET .../source?name=<name>``, one of them by the
        name the listing gives it, its version in ``x-cad-version``. A name the listing does not hold is a 404: the
        path opened is the listing's own."""
        from cad_server.sharing import Unsharable

        files = _files_of(kind)
        if path is None:
            raise ApiError(404, "the document's file is not there", "the file was moved or deleted: open it from where it is now")
        try:
            if rest == ["project"]:
                return send_json(response, 200, files.listing(path, kind))
            name = request.query.get("name") or ""
            found = files.file_of(path, kind, name)
        except FileNotFoundError:
            raise ApiError(404, f"No file at {path}", "the file was moved or deleted: open it from where it is now") from None
        except Unsharable as error:  # a robot whose files cannot be named (``sharing.file_sources``), in its words
            raise ApiError(400, str(error), "rename or move the file as it says") from None
        if found is None:
            raise ApiError(404, f"{name} is no file of this document's {'project' if kind in KICAD_KINDS else 'robot'}",
                           "read the files its listing names (GET <api>/project)")
        try:
            stat_result = os.stat(found)
        except OSError:
            raise ApiError(404, f"{name} is no file of this document's {'project' if kind in KICAD_KINDS else 'robot'}",
                           "list its files again") from None
        response.stream_file(found, stat_result, content_type_for_path(found), RAW_FILE_HEADERS,
                             version_of=stamp)

    def _files_version(self, request, response, ident) -> None:
        """``GET /api/v1/documents/<id>/version?after=V&wait=S`` of a KiCad document or a robot: its files' version
        together (``kicad_project.wait``, ``robot_files.wait``), in the shape the engine answers a kernel document's
        in (no build, no parameters)."""
        import math

        from cad_server.sharing import Unsharable

        path = self._file_of(ident)
        if path is None:
            self.envelope(ident)  # its 404, saying why
            raise ApiError(404, f"no document {ident}", _ROUTES_HINT)
        try:
            seconds = float(request.query.get("wait") or 0)
        except ValueError:
            raise ValueError("wait is a number of seconds") from None
        if not math.isfinite(seconds):
            raise ValueError("wait is a number of seconds")
        kind = self.kind_of(ident)
        try:
            found = _files_of(kind).wait(path, kind, request.query.get("after"), seconds)
        except FileNotFoundError:
            raise ApiError(404, f"No file at {path}", "the file was moved or deleted: open it from where it is now") from None
        except Unsharable as error:
            raise ApiError(400, str(error), "rename or move the file as it says") from None
        send_json(response, 200, {"version": found, "building": None, "failed": None, "progress": None, "parameters": None})

    def _source_version(self, ident, found) -> str:
        """The version of the bytes of document ``ident``'s file in the state ``found`` (its ``stat``): the file's
        (``state.stamp``); the engine's application says a live model's generation."""
        return stamp(found)

    def _preview_source(self, ident) -> tuple[bytes, str]:
        """A preview's bytes and version: the engine's (``serve.Server.preview_source``)."""
        raise ApiError(404, "documents are served by the installation's engine",
                       "open the document in the CAD Viewer: `cad viewer <file>`")

    def _engine_route(self, request, response, kind, ident, rest) -> None:
        """A model's own request of the engine: its parameters previewed (a model built from code), which
        the engine refuses while no live worker holds it (``no_worker``). A kernel document's page reads its bytes
        (``source``, ``_engine_source``) and derives everything it shows from them: the engine answers nothing else
        of it."""
        if PREVIEW_MARK in ident:
            raise ApiError(404, f"no route {request.path}", f"a preview's routes are {_PREVIEW_ROUTES}")
        if rest == ["preview"] and kind == XBF:
            return self._methods(request, {"POST": lambda: self._preview(request, response, ident)})
        raise ApiError(404, f"no route {request.path}", f"a {kind}'s routes are {_KIND_ROUTES[kind]}")

    def _preview(self, request, response, ident) -> None:
        """``POST /api/v1/documents/xbf/<id>/preview`` with ``{"values": {name: number, ...}, "page": token}``:
        the model at those values, built in its worker and held for that page alone (``preview_parameters``: the
        engine's ``parameters.Previewing``), never written to its script or its document. Answered ``200`` with
        ``{"id", "preview": {"id", "version", "basis", "values", "seconds", "memo"}}`` -- the preview's own id, read
        as an ``.xbf``'s bytes at ``/api/v1/documents/xbf/<that id>/source`` --, ``{"id", "preview": null}``
        for values that are the document's (the page's previews let go: Reset, a new version that holds them), or
        ``{"id", "superseded": true}`` for a request a newer one replaced before it built. A refusal carries its
        ``code`` (``PARAMETER_STATUS`` says each one's status). The request names parameters, numbers and the page's
        own token alone: never a path, never text the engine runs."""
        self._limit(request, 65536)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or set(payload) != {"values", "page"} or type(payload["values"]) is not dict:
            raise ValueError('a preview is {"values": {name: number, ...}, "page": token}')
        self._parameter_answer(response, lambda: self.preview_parameters(ident, payload["values"], payload["page"]))

    def preview_parameters(self, ident, values, page) -> dict:
        """A model's preview (``_preview``): the engine's, so an application with none under it has none."""
        raise ApiError(404, "documents are served by the installation's engine",
                       "open the document in the CAD Viewer: `cad viewer <file>`")

    def _parameter_answer(self, response, asked) -> None:
        """The answer of a preview (``asked``), or its refusal as the routes answer one:
        ``{"error", "hint"}`` with its ``code`` (``PARAMETER_STATUS`` says each one's status), the parameter's
        ``reason`` for ``not_writable``, and a failed build's whole words (``detail``); a document the engine
        does not hold is a 404."""
        from cad.engine.parameters import ParameterRefused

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

    def _read(self, request, route: str, query=()) -> tuple[int, str, dict, bytes]:
        """The engine's answer to one of its reads a page waits on (``route``: ``/api/doc/<id>/version``,
        ``/api/v1/look...``): ``(status, content type, headers, body)``. Documents are the engine's: an
        application with none under it serves none."""
        raise ApiError(404, "documents are served by the installation's engine",
                       "open the document in the viewer: `cad viewer <file>`")

    def _relay(self, request, response, route: str, query=()) -> None:
        """The engine's answer to ``route``, sent on: its error, a JSON object, gains a ``hint``."""
        self._send_read(response, self._read(request, route, query))

    @staticmethod
    def _send_read(response, answer) -> None:
        """One of the engine's answers (``_read``) sent on, its error with a ``hint``."""
        status, content_type, headers, body = answer
        if status >= 400 and content_type.startswith("application/json"):
            try:
                found = json.loads(body)
            except ValueError:
                found = None
            if isinstance(found, dict) and "hint" not in found:
                found["hint"] = _FUNNEL_HINTS.get(status, _ROUTES_HINT)
                body = json.dumps(found, separators=(",", ":")).encode("utf-8")
        response.send_bytes(status, body, content_type, list(headers.items()))

    def _stream(self, response, path) -> None:
        """A file's bytes, as data (``RAW_FILE_HEADERS``); 404 once it is gone."""
        try:
            stat_result = os.stat(path)
        except (OSError, ValueError):
            stat_result = None
        if stat_result is None or not stat.S_ISREG(stat_result.st_mode):
            raise ApiError(404, f"No file at {path}", "the file was moved or deleted: open it from where it is now")
        response.stream_file(path, stat_result, content_type_for_path(path), RAW_FILE_HEADERS)

    # --- projects: /api/v1/projects ---------------------------------------------

    def _projects(self, request, response, rest) -> None:
        if not rest:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.project_list()),
                                           "POST": lambda: self._open_project(request, response)})
        if len(rest) == 1:
            return self._methods(request, {"GET": lambda: send_json(response, 200, self.project(rest[0], request.query)),
                                           "DELETE": lambda: self._remove_project(response, rest[0])})
        raise ApiError(404, f"no route {request.path}", _ROUTES_HINT)

    def project_list(self) -> dict:
        """``GET /api/v1/projects``: every project, the one with the latest activity first (``home.listed_projects``,
        what every read of the home answers)."""
        from .home import listed_projects

        return {"projects": listed_projects(self.library, self.projects)}

    def project(self, ident, query) -> dict:
        """``GET /api/v1/projects/<id>``: one folder of the project (``projects.Projects.folder``) -- ``path``,
        below its root; none: the root -- or, with ``q``, the files anywhere below that folder whose path
        holds every word (``Projects.search``). Each CAD file answered is known by its id from now on
        (``remember``): a row's ``id`` opens its page and reads its envelope whether a page opened the file before
        or not. Any other file answered is no document, and its id names it to Open in alone (``_listed``)."""
        record = self.projects.get(ident)
        if record is None:
            raise ApiError(404, f"no project {ident}", "GET /api/v1/projects lists the projects")
        words = (query.get("q") or "").strip()
        try:
            found = self.projects.search(record, query.get("path"), words, self.notes) if words \
                else self.projects.folder(record, query.get("path"), self.notes)
        except NoFolder as error:
            raise ApiError(404, str(error), "list the project's folder: leave path out") from None
        for row in found["documents"]:
            if row["kind"] is None:
                self._listed[row["id"]] = os.path.normpath(row["path"])
                continue
            if self.file_of(row["id"]) is None:
                self.remember(row["path"])
            reached = os.path.normpath(row["path"])
            if os.path.normcase(reached) != os.path.normcase(self.file_of(row["id"]) or reached):
                self._reached_by[row["id"]] = reached
        return found

    def _open_project(self, request, response) -> None:
        """``POST /api/v1/projects`` with ``{"path"}``, a folder's absolute path: that folder opened as a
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
        self.watcher.refresh_home()  # every page's stream says its place as it is now
        send_json(response, 201 if made else 200, {"project": public(record), "made": made})

    def _remove_project(self, response, ident) -> None:
        """``DELETE /api/v1/projects/<id>``: the project forgotten; nothing in its folder changes,
        and its documents are standalone again. Answered with the projects as they now are, as
        ``GET /api/v1/projects`` lists them."""
        if not self.projects.remove(ident):
            raise ApiError(404, f"no project {ident}", "GET /api/v1/projects lists the projects")
        self.watcher.refresh_home()  # every page's stream says its place as it is now
        send_json(response, 200, self.project_list())

    # --- local: this computer's -------------------------------------------------

    def _local(self, request, response, rest) -> None:
        """``/api/v1/local``: what a local engine does on this computer -- files by path, Reveal, Open in, the clipboard, Import's chooser, the page's link, the page's activity, cad's update (the update
        button)."""
        if rest == ["files"]:
            return self._methods(request, {"GET": lambda: self._handle_file(response, request.query)})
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
        from .reveal import CannotReveal, reveal_path

        self._limit(request, 8192)
        payload = json.loads(request.body())
        if type(payload) is not dict or set(payload) != {"path"}:
            raise ValueError("Reveal requires a path")
        try:
            reveal_path(payload["path"])
        except CannotReveal:
            # Not the file's fault: there is nothing here to show it in (`reveal` in /api/v1/server says so).
            raise ApiError(501, "No file manager can be opened on this computer.",
                           "copy the file's path and open its folder another way") from None
        except FileNotFoundError:
            raise ApiError(404, "That file is no longer there.", "open it from where it is now") from None
        response.send_empty(204)

    # Open in: a document's files, each in an app this computer has (``cad_server._internal.apps``).

    def _open_targets(self, ident) -> list[dict]:
        """The files of document ``ident`` Open in offers, each ``{target, kind, path}``: its ``source``
        -- a model's script (kind ``script``), a file's own path -- then, for a model, one
        ``export:<kind>`` for each kind of file its last build wrote, as the engine holds the build
        (``model_info``'s ``files``: none for a model taken up from the cache, which no build wrote
        yet). A file a project's folder listed that is no document is its one target, its kind its
        extension's (``apps.kind_of``). The paths are the server's own: a request only ever names one of
        these. 404 for an id neither names."""
        if ident in self._listed:
            from cad_server._internal.apps import kind_of

            return [{"target": "source", "kind": kind_of(self._listed[ident]), "path": self._listed[ident]}]
        catalog, model = self._known(ident)
        envelope = self._envelope(catalog, model)
        path = envelope["source"].get("path")
        # Each by its file's format: a model's .xbf is an ``xbf`` (``kinds.file_format``).
        targets = [{"target": "source", "kind": "script" if model is not None else file_format(path) or envelope["kind"],
                    "path": path if isinstance(path, str) and path else None}]
        for written in (model or {}).get("files") or ():
            kind = file_format(written)
            if kind is not None and all(target["kind"] != kind for target in targets[1:]):
                targets.append({"target": f"export:{kind}", "kind": kind, "path": str(written)})
        return targets

    def open_in(self, ident) -> dict:
        """``GET /api/v1/local/open-in?id=<id>``: the document's files, or the one file a folder listed
        (``_open_targets``), each with its ``name``, whether it is there now (``present``) and the apps this
        computer has that take its kind (``apps``, as last found: never looked for on a request; a KiCad that
        cannot read the file listed with ``refuses: "newer"``), whether the operating system's own handler may
        not open it (``default: false``: every file but those ``apps.defaults`` lists by extension -- code, a
        KiCad file, an extension no list names -- and every file on a computer that has no handler, a Linux
        without ``xdg-open``: ``Detected.handles``), and the desktop's file manager (``fileManager``)."""
        from cad_server._internal.apps import DETECTED, apps_for, defaults, file_manager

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
        """``POST /api/v1/local/open`` with ``{"id", "target", "app"}``: one of the document's files, or the
        file a folder listed (``_open_targets``), in an app found for its kind, or the operating system's own
        handler (``"default"``), started detached (``apps.open_file``). 404 for an id or a file not there,
        400 for a target the id does not have, an app not found for that file, a KiCad that cannot
        read it, the default handler of a file it may not open (``apps.defaults``) or on a computer that has
        none (``Detected.handles``), whatever the request says, and an app that could not be started."""
        from cad_server._internal import apps

        self._limit(request, 8192)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or set(payload) != {"id", "target", "app"} \
                or not all(isinstance(value, str) for value in payload.values()):
            raise ValueError('Open takes {"id", "target", "app"}: a document, one of its targets and an app')
        targets = {target["target"]: target for target in self._open_targets(payload["id"])}
        chosen = targets.get(payload["target"])
        if chosen is None:
            raise ApiError(400, f"the document has no target {payload['target']!r}",
                           f"name one of {', '.join(targets)}: GET /api/v1/local/open-in?id= lists them")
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
        # The catalog keeps a file's path `/`-separated; an app is handed this system's own spelling
        # (backslashes on Windows, where some apps refuse the other).
        path = os.path.normpath(chosen["path"]) if chosen["path"] else chosen["path"]
        if not _is_file(path):
            raise ApiError(404, "That file is no longer there.", "build the model again, or open the file from where it is now")
        try:
            apps.open_file(path, app, app_id=payload["app"])
        except OSError as error:  # a program missing on the person's computer: not the server's fault
            raise ApiError(400, f"the app could not be started: {error}", "open the file from the file manager instead") from None
        response.send_empty(204)

    def _clipboard(self, request, response) -> None:
        from .clipboard import MAX_PNG_BYTES, copy_png

        self._limit(request, MAX_PNG_BYTES)
        copy_png(request.body())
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
        """The one library every CAD view writes (``cad_server.engine.library``), read lazily; or the one the
        process serving this app already keeps (the CAD app's server hands its own in)."""
        if self._library is None:
            from cad_server.engine.library import Library

            self._library = Library()
        return self._library

    @library.setter
    def library(self, library) -> None:
        self._library = library

    @property
    def notes(self):
        """What the cache notes of each file (``cad_server.engine.library.Notes``): its count, its picture."""
        if self._notes is None:
            from cad_server.engine.library import Notes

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
        """The desktop's chooser of a file or a folder (``cad_server._internal.picker``), one for this app."""
        if self._picker is None:
            from cad_server._internal.picker import FilePicker

            self._picker = FilePicker()
        return self._picker

    def _change_recents(self, payload) -> None:
        """A change to the library -- ``{action, path, png?}``, a file by its absolute path or its document's id:
        opened on a page (``open``: its entry, made where it had none; counted for analytics, a document a live
        worker holds under its own ``model`` kind), pinned or not (``pin``, ``unpin``), forgotten (``remove``:
        ``forget``; no file changes), pictured (``thumbnail``: the cache's note of it, no entry), or counted
        (``count`` with ``parts`` and ``version``: how many part occurrences the page read in the file at that
        version, its bytes' ``etag``, which the cache's note keeps while the file is that version; the engine reads
        no document to count it)."""
        from .home import picture_png as thumbnail_png, present

        if type(payload) is not dict:
            raise ValueError("a recents change is {action, path}")
        action, named = payload.get("action"), payload.get("path")
        ident = named if is_id(named) else None
        path = self._file_of(ident) if ident is not None else absolute_path(named)
        if action == "remove":
            self.forget(ident or file_id(path))
        elif action not in ("open", "pin", "unpin", "thumbnail", "count"):
            raise ValueError(f"unknown recents action {action!r}")
        elif path is None:
            raise ValueError(f"no document {ident} is held")  # an id whose file is gone names nothing
        elif action == "unpin":
            self.library.pin(path, False)
        elif present(path) is None:
            raise ValueError(f"no CAD file at {path}")
        elif action == "pin":
            self.library.pin(path, True)
        elif action == "thumbnail":
            self.notes.picture(path, thumbnail_png(payload.get("png")))
        elif action == "count":
            parts, version = payload.get("parts"), payload.get("version")
            if type(parts) is not int or parts < 0 or not isinstance(version, str) or not version:
                raise ValueError("a count is {action: \"count\", path, parts: a whole number, version: the x-cad-version of the bytes it read}")
            from cad_server.engine.state import file_version

            if version.strip('"') == file_version(path):  # a count of other bytes than the file's now is no note of it
                self.notes.count(path, parts, version.strip('"'))
        else:
            # Its entry is its canonical path's, and says the path it was reached by: the page's, or a project's listing's.
            key = ident or file_id(path)
            self.library.opened(path, reached=self._reached_by.get(key))
            if self.analytics is not None:
                if ident is not None and self._holds_model(ident):
                    self.analytics.opened_document(ident)
                else:
                    self.analytics.opened(path)

    def forget(self, ident) -> None:
        """Document ``ident`` forgotten (the home's Remove): its library entry -- and, from the engine's own page
        (``engine_app.ViewerApp``), what the engine holds of it first. Never a file of the person's, nor the cache's
        note of it, which is the file's (``library.Notes``)."""
        self.library.forget(ident)
        self._files.pop(ident, None)

    def _thumbnail(self, response, ident):
        """``GET /api/v1/documents/<id>/thumbnail``: the picture the cache keeps of the document's file as it is
        now (``library.Notes.png``), the one picture in either theme."""
        from cad_server.engine.state import file_version

        path = self._file_of(ident) if is_id(ident) else None
        png = self.notes.png(ident, file_version(path)) if path is not None else None
        if png is None:
            raise ApiError(404, f"no picture of {ident}", "a document's picture is taken when its page shows it")
        response.send_bytes(200, png, "image/png", RAW_FILE_HEADERS)

    def _handle_pick(self, request, response):
        """Import's chooser: the desktop's own, held open for as long as the person takes (one at a time:
        the picker refuses a second while one is open). A file, or with ``{"folder": true, "start"?}`` a
        folder, the chooser starting at ``start`` (an absolute folder) where one is named; or with
        ``{"any": true}``, where the desktop's one chooser takes either (``pickAny``: a Mac's), whichever the
        person chose, answered with whether it is a folder."""
        from cad_server._internal.picker import PickerFailed, takes_either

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
                           "ask for a file ({}) or a folder ({\"folder\": true}); `pickAny` in /api/v1/server says which it has")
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
        ``cadgen`` command has said so (``cad_server/analytics.py``)."""
        from cad_server.analytics import PRIVACY_URL

        changed = self.analytics.choose(share, by=self.consent_by) if isinstance(share, bool) else None
        found = self.analytics.status()
        return {"share": found["sharing"], "reason": found["reason"], "policy": PRIVACY_URL,
                **({"saved": bool(changed.get("saved"))} if changed is not None else {})}

    def _version(self) -> dict:
        """The release this engine runs, which a page compares with its own to reload into a new one, the token
        of this start of it (``instance``), what the update button shows (``cadUpdate``: ``auto_update.button``,
        null where cad cannot update itself), and the project's notices for this cad, each a card until the person
        dismisses it (``cadNotices``: ``notices.for_viewer``, ``[{id, text, url?}]``, ``[]`` where there is none)."""
        from cad_server import __version__, notices
        from cad_server._internal import auto_update

        return {"release": __version__, "instance": INSTANCE, "cadUpdate": auto_update.button(),
                "cadNotices": notices.for_viewer()}

    def _update(self, request) -> tuple[int, dict]:
        """``POST /api/v1/local/update``: the update button. ``{}``: a person's update of cad, as ``cad update`` asks it
        of the engine (``Daemon.update``: PyPI asked now, the attempt underway joined, else begun at once, never past
        this cad's major; ``asked`` in its record, so it spends none of the automatic tries),
        answered ``202`` with ``GET /api/v1/server``'s ``release``, ``instance`` and ``cadUpdate``. ``{"dismiss": at}``:
        the failure of the attempt begun at ``at`` put away (``auto_update.dismiss``), answered ``200`` the same way.
        Refused (409, its ``cause`` where it is one of ``auto_update.SAID``: ``no_installer``, with what
        to do as its ``hint``, ``auto_update.advice``) where cad cannot update itself, or where no engine serves this page (a test's server of its own). Behind every check a route that changes something has."""
        from cad_server import updates
        from cad_server._internal import auto_update

        self._limit(request, 1024)
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= {"dismiss"} or (
                "dismiss" in payload and (type(payload["dismiss"]) not in (int, float))):
            raise ValueError('an update is {} (update cad now) or {"dismiss": <the attempt\'s at>}')
        if "dismiss" in payload:
            auto_update.dismiss(payload["dismiss"])
            self.watcher.refresh()
            return 200, self._version()
        hint = "run `cad update` in a terminal"
        ask = getattr(getattr(self, "server", None), "update", None)
        if not callable(ask):
            raise ApiError(409, "no engine serves this page: nothing to update", hint)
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
        self.watcher.refresh()  # every page's stream says the update as it is now
        return 202, self._version()

    def _report_activity(self, payload: dict) -> None:
        """What the page did: a person touched it (``touched``), a Quick Edit was sent (``quickEdit``), used its
        controls (``controls``: each ``{control, count, seconds}``, a name of ``cad_server.analytics.CONTROLS`` and
        how often and how long, taken only as that), or the page crashed (``crash``: its signature, made by the
        page as ``cad_server.analytics.signature`` makes one, and taken only if it is one). Noted in memory, and sent
        only with consent. (A model it shows is counted when it joins the library: ``_change_recents``.)"""
        from cad_server.analytics import CONTROLS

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

    # --- routes ----------------------------------------------------------

    def _handle_file(self, response, query):
        """``GET /api/v1/local/files?path=<abs>``: a CAD file's bytes, by absolute path (a robot's link
        meshes, a file a model's file names beside it). A 404 names the path and why: the page shows
        the sentence as the reason a model did not load (a robot's missing link mesh among them),
        and a bare "Not found" left nothing to fix."""
        ref = query.get("path") or ""
        candidate = asset_path(ref)
        if not candidate:
            raise ApiError(404, f"{ref} is not a file the viewer sends: it sends CAD files "
                                f"({_CAD_EXTENSIONS}) whose names are not hidden", "name a CAD file by its absolute path")
        self._stream(response, candidate)


def create_cad_app(*, host: str, port: int, dist_dir: str = "", start: str | None = None, identity: str | None = None) -> CadApp:
    return CadApp(host=host, port=port, dist_dir=dist_dir, start=start, identity=identity)
