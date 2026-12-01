"""The viewer's HTTP routes, served in-process for a view with no network.

A view sends exactly the requests the web client sends (``/api/*``, and ``/api/v1/*`` while the page still reads
those) as tool calls; this module hands each one to the engine's one router (``EngineApp.default_app``), the one
the browser page is served by, as its session's caller (``http_app.Caller``: its recorder, its agent's folder), and
returns the status, headers and body bytes. There is one backend, not two: the router, its checks, its limits and
what it keeps are the ones the web app uses -- the model library, the home's Open, Reveal, Open in, the person's
analytics answer and language, and the update check included -- and a model a view opens is counted once, by the
session's recorder.

A body travels base64 inside the host's JSON, which makes it a third longer, so a body of more than
``GZIP_JSON_MIN_BYTES`` travels gzipped as well, flagged ``encoding: "gzip"``: the
page inflates it before the client sees it, and the headers describe the inflated
body. A JSON body always does: a listing (Recents, a project's folder, a robot's structure) is its keys again
and again, and 300 rows of Recents, 166 kB, are 37 kB gzipped, for about a millisecond of level-1 compression.
Any other body travels gzipped where that saves a tenth of it (``GZIP_SAVING``): a document's file, which the page
reads itself (a STEP, an ``.xbf``, a drawing, a board), most often does, as does the view core's module (13.6 MB
in four parts, 5.0 MB gzipped, about 45 ms a part) and the CAD app's own code (``/app``, 2.0 MB, one part, 1.5 MB
gzipped); a mesh, an image or an archive does not, and travels as it is. A part of a long body is compressed on its
own, its range the inflated body's.

A reply is one message on the host's channel, and a host reads that channel with
a ceiling on one message: past it, the connection closes, and its shim connection and
every view using it disconnect. So no reply carries more than ``MAX_REPLY_BYTES`` of body.
The page asks for every GET as a byte range of at most that (``Range``), and a
longer body answers with its first part, ``content-range`` and an ``etag``
(``cad_server.viewer.response``): the page reads the rest a range at a time, from
the same body. Any reply still longer is not sent: that request fails (502).

A file is read a range at a time from the file itself (``Response.stream_file``), each part named by the file's
own ``etag``. A body a route makes in memory (a preview's ``.xbf``, an engine read the ``/api/v1`` routes relay, a
long JSON list) is produced once: the reply carrying its first part keeps the whole of it, and the page asks for every
later part naming it (``if-range: <its etag>``): those parts are cut from what was kept, never by running the route
again. A kept body goes when its last part is sent, after ``KEPT_BODY_SECONDS``, or to make room under
``KEPT_BODIES_MAX_BYTES``; a part asked for after that runs the route.

The view core's files (``/cad-occt/``: its manifest, its WebAssembly module, which reads every model, ``.xbf``
and STEP in the page and draws every DXF, and the texts that go with it) are served here too, from the cad-occt
distribution, as the web viewer serves them beside its page (``cad_server.viewer.view_core``): the CAD app's page
reads them through the call as it reads the API, the module a range at a time as any long body, and keeps the
module itself.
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
_API_PREFIX = "/api/"
# Beside the API, the CAD app's module (``GET /app``), which a card's shell loads through its host.
_APP_ROUTE = "/app"
# And the view core's files, beside the viewer's page (the module docstring).
_VIEW_CORE_ROUTE = "/cad-occt/"
# The routes whose effect belongs to the host: a view copies through its host's frame, never
# through the server's clipboard. (The page's link, ``local/link``, is the card's too: its Copy link.)
_HOST_EFFECT_ROUTES = frozenset({"/api/local/clipboard", "/api/v1/local/clipboard"})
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
_CONTENT_RANGE = re.compile(r"bytes [0-9]+-([0-9]+)/([0-9]+)")


def _result(status: int, headers: dict[str, str], body: bytes) -> dict[str, Any]:
    reply: dict[str, Any] = {"status": status, "headers": headers}
    media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type == "application/json" and len(body) > GZIP_JSON_MIN_BYTES:
        body = gzip.compress(body, compresslevel=1, mtime=0)
        reply["encoding"] = "gzip"
    elif len(body) > GZIP_JSON_MIN_BYTES and "content-encoding" not in headers:
        # Any other body travels gzipped where that saves a tenth of it (the module docstring): the view core's module and
        # most documents' files do; a mesh, an image, an archive does not, and travels as it is.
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
    """One MCP session's way to the engine's router (``router``: what gives it, ``EngineApp.default_app``), its
    requests served as ``caller``'s (``http_app.Caller``), and the long bodies kept for their later parts."""

    def __init__(self, router, caller, *, clock=time.monotonic) -> None:
        if caller is None:
            raise TypeError("a tunnel serves one session's views, as its caller: never as the router's own page")
        self._router = router
        self.caller = caller
        self._lock = threading.Lock()
        self._clock = clock
        # Long bodies kept for their later parts, by etag: (bytes, content type, extra headers, when).
        self._kept: OrderedDict[str, tuple[bytes, str, tuple, float]] = OrderedDict()

    @property
    def app(self):
        """The engine's router."""
        return self._router()

    def serve(self, *, method: str, url: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        # ``url`` is already text (the view's fetch URL, often absolute against
        # a placeholder origin); the router's own parser drops the authority.
        method = method.upper()
        path = url_norm.request_pathname(url)
        if method not in _ALLOWED_METHODS:
            return _result(405, {"allow": ", ".join(sorted(_ALLOWED_METHODS)), "content-length": "0"}, b"")
        if path.startswith(_VIEW_CORE_ROUTE):
            return self._view_core(method, path[len(_VIEW_CORE_ROUTE):], headers)
        if not (path.startswith(_API_PREFIX) or path == _APP_ROUTE) or path in _HOST_EFFECT_ROUTES:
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
        app = self.app
        try:
            with app.serving(self.caller):
                app.handle(request, response)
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
        """A file of the view core (``cad_server.viewer.view_core``), the part of it a GET's range asks for. Sent
        ``no-store``: the page keeps the module itself, since no browser cache sees what the call carries."""
        from cad_server.viewer import view_core

        if method not in ("GET", "HEAD"):
            return _result(405, {"allow": "GET, HEAD", "content-length": "0"}, b"")
        byte_range = {key.lower(): value for key, value in headers.items()}.get("range") if method == "GET" else None
        handler = Captured()
        response = Response(handler, head_only=method == "HEAD", byte_range=byte_range)
        view_core.answer(response, name, immutable=False)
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
