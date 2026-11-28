"""The viewer's HTTP routes, served in-process for a view with no network.

A view sends exactly the requests the web client sends (``/api/v1/*``) as tool
calls; this module hands each one to the viewer's own router -- one :class:`~cad_server.viewer.http_app.CadApp`, made on the first
request, for every view of this server -- and returns the status, headers and
body bytes. There is one backend, not two: the router, its checks and its limits
are the ones the web app uses, the model library, the home's Open, Reveal, Open in, the
person's analytics answer and language, and the update check included. The app
keeps the server's own library and analytics, so a model a view opens is
counted once, by this process.

A body travels base64 inside the host's JSON, and a JSON body of more than
``GZIP_JSON_MIN_BYTES`` travels gzipped as well, flagged ``encoding: "gzip"``: the
page inflates it before the client sees it, and the headers describe the inflated
body. A large model's descriptor is 1.43 MB of base64 as it is and 0.28 MB gzipped,
for about 5 ms of level-1 compression. Any other body travels gzipped where that saves
a tenth of it (``GZIP_SAVING``): the view core's module and a model's ``.xbf`` shrink to
about two fifths, at about 30 ms a part; a mesh, an image or an archive does not, and
travels as it is. A part of a long body is compressed on its own, its range the
inflated body's.

A reply is one message on the host's channel, and a host reads that channel with
a ceiling on one message: past it, the connection closes, and its shim connection and
every view using it disconnect. So no reply carries more than ``MAX_REPLY_BYTES`` of body.
The page asks for every GET as a byte range of at most that (``Range``), and a
longer body answers with its first part, ``content-range`` and an ``etag``
(``cad_server.viewer.response``): the page reads the rest a range at a time, from
the same body. Any reply still longer is not sent: that request fails (502).

A long body is produced once. The reply carrying its first part keeps the whole
of it, and the page asks for every later part naming it (``if-range: <its
etag>``): those parts are cut from what was kept, never by running the route
again, which re-read the file and the store and hashed the whole body for every
4 MiB. A kept body goes when its last part is sent, after
``KEPT_BODY_SECONDS``, or to make room under ``KEPT_BODIES_MAX_BYTES``; a part
asked for after that runs the route, as every part once did.

The view core's files (``/viewcore/``: its manifest and its WebAssembly module, which reads every model, ``.xbf``
and STEP in the page) are served here too, from the viewer's build (``cad_server.assets.viewer_dist_dir``), where
the web viewer serves them beside its page: the CAD app's page reads them through the call as it reads the
API, the module a range at a time as any long body.

A drawing whose bytes the viewer holds no answer for renders off the request
(``cad_server.viewer.drawings``): here a request waits on it only briefly
(``DRAWING_HOLD_SECONDS``), since calls share a host's few slots, and the 202
has the page ask again a moment later (``DRAWING_RETRY_MS``). So does a STEP or
an ``.xbf`` the engine is still reading (``cad_server.viewer.documents``:
``ENGINE_HOLD_SECONDS``, ``ENGINE_RETRY_MS``); and the page's wait for its next
version is answered at once rather than held: the page asks again a second later.
"""

from __future__ import annotations

import base64
import gzip
import re
import threading
import time
from collections import OrderedDict
from typing import Any

from cad_server.viewer import url_norm
from cad_server.viewer.response import Captured, Request, Response

MAX_REQUEST_BODY_BYTES = 256 * 1024 * 1024
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})
_API_PREFIXES = ("/api/v1/",)
# Beside the API, the CAD app's module (``GET /app``), which a card's shell loads through its host.
_APP_ROUTE = "/app"
# And the view core's files, beside the viewer's page (the module docstring): a file of that folder, by its name.
_VIEW_CORE_ROUTE = "/viewcore/"
_VIEW_CORE_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
# The routes whose effect belongs to the host: a view copies through its host's frame, never
# through the server's clipboard. (The page's link, ``local/link``, is the card's too: its Copy link.)
_HOST_EFFECT_ROUTES = frozenset({"/api/v1/local/clipboard"})
# How long one catalog read answers every view of a file that asks for its revision: views sync
# each second, and N of them on one file then cost one read, not N.
CATALOG_REVISION_SECONDS = 0.75
# A JSON body above this size travels gzipped (the module docstring); one below it gains too
# little to be worth the page's inflating it.
GZIP_JSON_MIN_BYTES = 4 * 1024
# A body other than JSON travels gzipped only where it comes to this share of itself, or less.
GZIP_SAVING = 0.9
# The most body one reply carries (the module docstring): its base64, and so the message, is under
# 5.6 MB. The MCP TypeScript SDK's stdio reader takes 10 MiB a message unless a host sets more
# (Claude Code reads 16 MiB, Claude Desktop sets 32 MiB). The page's `TUNNEL_REPLY_MAX_BYTES`.
MAX_REPLY_BYTES = 4 * 1024 * 1024
# A long body kept for its later parts (the module docstring): for how long, and in all at most.
KEPT_BODY_SECONDS = 60.0
KEPT_BODIES_MAX_BYTES = 256 * 1024 * 1024
# How long a drawing request waits on its render, and when the page asks again (the module
# docstring): about one call a second while a large drawing renders, as a view's sync makes.
DRAWING_HOLD_SECONDS = 0.25
DRAWING_RETRY_MS = 750
# A STEP or an .xbf the engine is still reading holds a call no longer than a drawing does.
ENGINE_HOLD_SECONDS = 0.25
ENGINE_RETRY_MS = 750
_CONTENT_RANGE = re.compile(r"bytes [0-9]+-([0-9]+)/([0-9]+)")


def _result(status: int, headers: dict[str, str], body: bytes) -> dict[str, Any]:
    reply: dict[str, Any] = {"status": status, "headers": headers}
    media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type == "application/json" and len(body) > GZIP_JSON_MIN_BYTES:
        body = gzip.compress(body, compresslevel=1, mtime=0)
        reply["encoding"] = "gzip"
    elif len(body) > GZIP_JSON_MIN_BYTES and "content-encoding" not in headers:
        # Any other body travels gzipped where that saves a tenth of it: the view core's module (6.2 MB to 2.7) and a
        # model's .xbf (10 MB to 3.6) do; a mesh, an image, an archive does not, and travels as it is.
        packed = gzip.compress(body, compresslevel=1, mtime=0)
        if len(packed) <= len(body) * GZIP_SAVING:
            body = packed
            reply["encoding"] = "gzip"
    if len(body) > MAX_REPLY_BYTES:
        # Sent, it would close the host's connection (the module docstring).
        return _result(502, {"content-type": "application/json; charset=utf-8"},
                       b'{"ok":false,"error":"the answer is longer than one cad_http reply carries"}')
    reply["body"] = base64.b64encode(body).decode("ascii")
    return reply


class ViewerTunnel:
    """The viewer backend every view of this server shares, made when the first one asks."""

    def __init__(self, *, library=None, analytics=None, clock=time.monotonic, app=None) -> None:
        self._app = app
        self._library = library
        self._analytics = analytics
        self._lock = threading.Lock()
        self._clock = clock
        self._revisions: dict[str, tuple[float, str]] = {}
        # Long bodies kept for their later parts, by etag: (bytes, content type, extra headers, when).
        self._kept: OrderedDict[str, tuple[bytes, str, tuple, float]] = OrderedDict()

    @property
    def app(self):
        with self._lock:
            if self._app is None:
                from cad_server.viewer.http_app import create_cad_app

                app = create_cad_app(host="127.0.0.1", port=0)
                if self._library is not None:
                    app.library = self._library
                # The server's recorder: a person's answer on a card here is the CAD app's.
                app.analytics, app.consent_by = self._analytics, "app"
                app.drawings.hold_seconds, app.drawings.retry_ms = DRAWING_HOLD_SECONDS, DRAWING_RETRY_MS
                app.boards.hold_seconds, app.boards.retry_ms = DRAWING_HOLD_SECONDS, DRAWING_RETRY_MS
                app.engine_documents.hold_seconds, app.engine_documents.retry_ms = ENGINE_HOLD_SECONDS, ENGINE_RETRY_MS
                self._app = app
            return self._app

    # What a view watches, answered on its sync (``cad_sync``) rather than as requests of its own.

    def catalog_revision(self, file: str) -> str:
        """A digest of the catalog the view reads (its document's envelope, ``GET /api/v1/documents``'s
        ``path=`` or ``/api/v1/documents/<id>``: its ``revision``): it moves whenever
        anything the view would see in it does, and the view reads the catalog again only then."""
        now = self._clock()
        with self._lock:
            cached = self._revisions.get(file)
            if cached is not None and now - cached[0] < CATALOG_REVISION_SECONDS:
                return cached[1]
        revision = str(self.app.read_catalog(file).get("revision") or "")
        with self._lock:
            if len(self._revisions) > 64:
                self._revisions = {name: value for name, value in self._revisions.items() if now - value[0] < 60.0}
            self._revisions[file] = (now, revision)
        return revision

    def serve(self, *, method: str, url: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        # ``url`` is already text (the view's fetch URL, often absolute against
        # a placeholder origin); the router's own parser drops the authority.
        method = method.upper()
        path = url_norm.request_pathname(url)
        if method not in _ALLOWED_METHODS:
            return _result(405, {"allow": ", ".join(sorted(_ALLOWED_METHODS)), "content-length": "0"}, b"")
        if path.startswith(_VIEW_CORE_ROUTE):
            return self._view_core(method, path[len(_VIEW_CORE_ROUTE):], headers)
        if not (path.startswith(_API_PREFIXES) or path == _APP_ROUTE) or path in _HOST_EFFECT_ROUTES:
            return _result(404, {"content-type": "text/plain; charset=utf-8"}, b"Not found")
        if len(body) > MAX_REQUEST_BODY_BYTES:
            return _result(400, {"content-type": "application/json; charset=utf-8"}, b'{"ok":false,"error":"request body too large"}')
        lowered = {name.lower(): str(value) for name, value in headers.items()}
        lowered.pop("host", None)  # a loopback name the router accepts; absent is accepted too
        if body:
            lowered["content-length"] = str(len(body))
        query = url_norm.request_query(url)
        byte_range = lowered.get("range") if method == "GET" else None
        if byte_range and lowered.get("if-range"):
            part = self._kept_part(lowered["if-range"], byte_range)
            if part is not None:
                return part
        request = Request(raw_method=method, path=path, query=query, headers=lowered, read_body=lambda: body)
        handler = Captured()
        response = Response(handler, head_only=request.is_head, byte_range=byte_range, on_parts=self._keep)
        try:
            self.app.handle(request, response)
        except Exception:
            if not response.written:
                response.send_json(500, {"ok": False, "error": "Internal server error"})
            raise
        if not response.written:
            response.send_json(500, {"ok": False, "error": "the route wrote no response"})
        if handler.close_connection:
            return _result(502, {"content-type": "application/json; charset=utf-8"},
                           b'{"ok":false,"error":"the file changed or could not be read completely"}')
        return _result(handler.status, handler.headers, handler.wfile.getvalue())

    def _view_core(self, method: str, name: str, headers: dict[str, str]) -> dict[str, Any]:
        """A file of the view core's folder in the viewer's build, the part of it a GET's range asks for."""
        from cad_server.assets import viewer_dist_dir
        from cad_server.viewer.content_types import content_type_for_static_asset

        if method not in ("GET", "HEAD"):
            return _result(405, {"allow": "GET, HEAD", "content-length": "0"}, b"")
        folder = viewer_dist_dir() / "viewcore"
        path = folder / name
        if not _VIEW_CORE_FILE.fullmatch(name) or not path.is_file():
            return _result(404, {"content-type": "text/plain; charset=utf-8"}, b"Not found: this build packages no such view core file")
        byte_range = {key.lower(): value for key, value in headers.items()}.get("range") if method == "GET" else None
        handler = Captured()
        response = Response(handler, head_only=method == "HEAD", byte_range=byte_range)
        response.stream_file(path, path.stat(), content_type_for_static_asset(str(path)))
        return _result(handler.status, handler.headers, handler.wfile.getvalue())

    # A long body's later parts, cut from the body its first part kept (the module docstring).

    def _keep(self, etag: str, data: bytes, content_type: str, extra_headers: tuple) -> None:
        if len(data) > KEPT_BODIES_MAX_BYTES:
            return
        with self._lock:
            self._kept.pop(etag, None)
            self._kept[etag] = (data, content_type, extra_headers, self._clock())
            self._prune_kept()

    def _prune_kept(self) -> None:
        now = self._clock()
        total = sum(len(kept[0]) for kept in self._kept.values())
        for etag in list(self._kept):
            data, _type, _extra, when = self._kept[etag]
            if total <= KEPT_BODIES_MAX_BYTES and now - when <= KEPT_BODY_SECONDS:
                continue
            del self._kept[etag]
            total -= len(data)

    def _kept_part(self, etag: str, byte_range: str) -> dict[str, Any] | None:
        with self._lock:
            self._prune_kept()
            kept = self._kept.get(etag)
        if kept is None:
            return None
        data, content_type, extra_headers, _when = kept
        handler = Captured()
        Response(handler, byte_range=byte_range).send_bytes(200, data, content_type, extra_headers, etag=etag)
        sent = _CONTENT_RANGE.fullmatch(handler.headers.get("content-range", ""))
        if sent is None or int(sent.group(1)) + 1 == int(sent.group(2)):
            # The last part (or the whole body): nothing will ask for this body again.
            with self._lock:
                self._kept.pop(etag, None)
        return _result(handler.status, handler.headers, handler.wfile.getvalue())
