"""The viewer's HTTP routes, served in-process for a view with no network.

A view sends exactly the requests the web client sends (``/api/*``) as tool calls, and a card's shell the CAD app's
module (``/app``) and the hand-over an earlier release's card asks across an update (``GET /api/v1/server``,
``http_app.HANDOVER_ROUTE``, which the router answers as it answers the rest); this module hands each one to the engine's one router (``EngineApp.default_app``), the one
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
(``cad._viewer.response``): the page reads the rest a range at a time, from
the same body. Any reply still longer is not sent: that request fails (502).

A file is read a range at a time from the file itself (``Response.stream_file``), each part named by the file's
own ``etag``; a preview's ``.xbf``, which the engine holds in memory, a part at a time from what the engine holds,
each part named by its token. The page checks each part's ``etag`` against its first's: a body that changed between
two parts is read again.

The view core's files (``/libcad/``: its manifest, its WebAssembly module, which reads every model, ``.xbf``
and STEP in the page and draws every DXF, and the texts that go with it) are files of the viewer's build, which the
router serves beside its page as it serves the web viewer's (``CadApp._serve_dist``): the CAD app's page reads them
through the call as it reads the API, the module a range at a time as any long body, and keeps the module itself.

What the viewer's pages derived of kernel documents (``GET /api/derived``, the computer's disk cache of them) the
CAD app's page reads through the call as the web page reads it, and never writes (the tunnel refuses a write there,
405): what the frame derives it keeps in its own store. Each read is asked to answer one reply at most (``derived.ANSWER_HEADER``), the pieces past it left for
the page's next read; a piece longer than one reply comes alone, in parts as any long body, each part of the same
answer (the store as it was: a piece is written once, by its name), named by its digest.
"""

from __future__ import annotations

import base64
import gzip
from typing import Any

from cad._viewer import url_norm
from cad._viewer.derived import ANSWER_HEADER, IDS
from cad._viewer.response import Captured, Request, Response

MAX_REQUEST_BODY_BYTES = 256 * 1024 * 1024
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})
_API_PREFIX = "/api/"
# What the viewer's pages derived (the module docstring), whose answers are asked for one reply long.
_DERIVED_ROUTE = "/api/derived"
# Its reads, all the CAD app's page may ask of it: a read by its query (GET), and by its body (POST, a page of the
# release before's); never a write (PUT).
_DERIVED_READS = ("GET", "HEAD", "POST")
# Beside the API, the CAD app's module (``GET /app``), which a card's shell loads through its host.
_APP_ROUTE = "/app"
# And the view core's files, the viewer's build's beside its page (the module docstring).
_VIEW_CORE_PREFIX = "/libcad/"
# The routes whose effect belongs to the host: a view copies through its host's frame, never
# through the server's clipboard. (The page's link, ``local/link``, is the card's too: its Copy link.)
_HOST_EFFECT_ROUTES = frozenset({"/api/local/clipboard"})
# A JSON body above this size travels gzipped (the module docstring); one below it gains too
# little to be worth the page's inflating it.
GZIP_JSON_MIN_BYTES = 4 * 1024
# A body other than JSON travels gzipped only where it comes to this share of itself, or less.
GZIP_SAVING = 0.9
# The most body one reply carries (the module docstring): its base64, and so the message, is under
# 5.6 MB. The MCP TypeScript SDK's stdio reader takes 10 MiB a message unless a host sets more
# (Claude Code reads 16 MiB, Claude Desktop sets 32 MiB). The page's `TUNNEL_REPLY_MAX_BYTES`.
MAX_REPLY_BYTES = 4 * 1024 * 1024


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
    requests served as ``caller``'s (``http_app.Caller``)."""

    def __init__(self, router, caller) -> None:
        if caller is None:
            raise TypeError("a tunnel serves one session's views, as its caller: never as the router's own page")
        self._router = router
        self.caller = caller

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
        if path.startswith(_VIEW_CORE_PREFIX) and method not in ("GET", "HEAD"):
            return _result(405, {"allow": "GET, HEAD", "content-length": "0"}, b"")
        if path == _DERIVED_ROUTE and method not in _DERIVED_READS:
            # Read only (the module docstring): the frame keeps what it derives in its own store.
            return _result(405, {"allow": ", ".join(_DERIVED_READS), "content-length": "0"}, b"")
        if not (path.startswith((_API_PREFIX, _VIEW_CORE_PREFIX)) or path == _APP_ROUTE) or path in _HOST_EFFECT_ROUTES:
            return _result(404, {"content-type": "text/plain; charset=utf-8"}, b"Not found")
        if len(body) > MAX_REQUEST_BODY_BYTES:
            return _result(400, {"content-type": "application/json; charset=utf-8"}, b'{"ok":false,"error":"request body too large"}')
        lowered = {name.lower(): str(value) for name, value in headers.items()}
        lowered.pop("host", None)  # a loopback name the router accepts; absent is accepted too
        if body:
            lowered["content-length"] = str(len(body))
        query = url_norm.request_query(url)
        if path == _DERIVED_ROUTE:
            # An answer of pieces is one reply at most, but for one piece longer (the module docstring).
            lowered[ANSWER_HEADER] = str(MAX_REPLY_BYTES - 4 * IDS)
        byte_range = lowered.get("range") if method == "GET" else None
        request = Request(raw_method=method, path=path, query=query, headers=lowered, read_body=lambda: body)
        handler = Captured()
        response = Response(handler, head_only=request.is_head, byte_range=byte_range)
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
