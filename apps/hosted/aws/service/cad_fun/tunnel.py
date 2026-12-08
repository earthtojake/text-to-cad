"""The CAD app's page on the MCP server: the resource an app that shows MCP Apps mounts for ``cad_open``
(``Page``), and ``cad_http`` (``Tunnel``), the page's one way to this service, as the computer's are
(``cad/_mcp/ui.py``, ``cad/_mcp/tunnel.py``).

**The page** is the CAD app's own (``apps/mcp``): its shell (``shell.html``), which greets the host, takes the
launch and loads the app through ``cad_http`` (``GET /app``), and the app it loads (``app.js``), the one the
computer's ``cad mcp`` serves, which speaks the local service's routes (``/api/*``) as this service answers them. Both
are in the bucket's static site (``SITE``: ``mcp/shell.html``, ``mcp/app.js``), beside the view core's files the page
reads (``libcad/``: its manifest, its WebAssembly module and their texts), put there by the deploy
(``scripts/deploy/hosted_aws.py site``): about 16 MB together, which the function's package (under 1 MB, imported
at each cold start) does not carry. The shell is read once an instance, the first time it is listed or read; the
rest a range at a time as the page asks. The resource's URI is the computer's form, ``ui://cad/<build>/app.html``,
its build the first 16 hex of the shell's SHA-256, and any build's URI reads as the current shell. Where the bucket
has no shell, the page says the app is not deployed here.

**What the frame may reach** (``RESOURCE_META``) is what the computer's declares: ``data:`` and ``blob:`` alone, no
network origin. Every byte the page reads comes through ``cad_http``, a tool call on the token the app holds, so no
cookie, no CORS and no credential is in the frame, and this origin needs no place in ``connectDomains``.

**A request** is the page's, as the computer's tunnel takes one: ``/api/*`` (all but the host's own effects,
``/api/local/clipboard``), ``/app`` and the view core's files (``/libcad/<name>``, ``GET`` and ``HEAD``); anything else
is 404. It is answered in process by the service's own route table (``app.HostedApp``) as the asker: the same gates
(the token's account and scopes, its suspension, the ``x-cad-viewer`` header a change needs) and the same answers as
the routes give a page that calls them over HTTP, but the credential is the MCP call's: the request's own
``Authorization`` and cookies are dropped. A document's file (``GET /api/documents/<id>/file``) and its export, which
the routes answer with a link to the bytes, are answered here with the bytes, as is ``/app`` and each file of the view
core, a range at a time from the bucket (``Store.part``), each part named by one ``etag`` (the file's digest, or the
object's): the frame reaches no link.

**A reply** is ``{"status", "headers", "body" (base64), "encoding"?}``, with the local tunnel's limits: a body
travels gzipped where it is JSON past ``GZIP_JSON_MIN_BYTES``, or any other where that saves a tenth of it; a GET
asked as a range (``Range: bytes=<first>-<last>``, as the page asks every one) answers that part (206, with
``content-range`` and the whole body's ``etag``); and no reply carries more than ``MAX_REPLY_BYTES`` of body (4 MiB,
whose base64 is 5.6 MB: under the 6 MB a function answers): one longer is not sent (502).
"""

from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import re
from typing import Any

from cad._viewer import url_norm
from cad._viewer.content_types import content_type_for_path
from cad._viewer.response import Captured, Request, Response

from .storage import SITE, Store, blob_key

__all__ = [
    "GZIP_JSON_MIN_BYTES",
    "GZIP_SAVING",
    "MAX_REPLY_BYTES",
    "MIME",
    "RESOURCE_META",
    "Page",
    "Tunnel",
    "reply",
]

# The local tunnel's limits (``cad/_mcp/tunnel.py``).
MAX_REPLY_BYTES = 4 * 1024 * 1024
GZIP_JSON_MIN_BYTES = 4 * 1024
GZIP_SAVING = 0.9
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})
_API_PREFIX = "/api/"
_APP_ROUTE = "/app"
_VIEW_CORE_PREFIX = "/libcad/"
_HOST_EFFECT_ROUTES = frozenset({"/api/local/clipboard"})
_FILE_ROUTE = re.compile(r"/api/documents/([^/]+)/file")
_CORE_NAME = re.compile(r"[A-Za-z0-9._-]+")
_RANGE = re.compile(r"bytes=([0-9]{1,16})-([0-9]{1,16})")
# The outer request's headers the page's request is asked with: the address it was asked at (``origin_of``), which
# a link an answer gives names. Its credentials never: the MCP call's asker is the caller.
_ADDRESS = ("host", "x-forwarded-host")
_CREDENTIALS = ("authorization", "cookie")

# The page in the static site, and what the frame may reach (the computer's: ``cad/_mcp/ui.py``).
SHELL = "mcp/shell.html"
APP = "mcp/app.js"
VIEW_CORE = "libcad/"
MIME = "text/html;profile=mcp-app"
RESOURCE_META = {
    "ui": {
        "prefersBorder": False,
        "csp": {"connectDomains": ["data:", "blob:"], "resourceDomains": ["data:", "blob:"]},
        "permissions": {"clipboardWrite": {}},
    },
}
_PREFIX, _SUFFIX = "ui://cad/", "/app.html"
_MISSING = ("<!doctype html><meta charset=utf-8><title>CAD</title><body style=\"font:14px system-ui;margin:24px;"
            "color:#888\"><p><b>CAD's app is not deployed with this service.</b></p>")


def reply(status: int, headers: dict[str, str], body: bytes) -> dict[str, Any]:
    """An answer as one ``cad_http`` reply: the local tunnel's ``_result``."""
    answer: dict[str, Any] = {"status": status, "headers": headers}
    media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type == "application/json" and len(body) > GZIP_JSON_MIN_BYTES:
        body = gzip.compress(body, compresslevel=1, mtime=0)
        answer["encoding"] = "gzip"
    elif len(body) > GZIP_JSON_MIN_BYTES and "content-encoding" not in headers:
        packed = gzip.compress(body, compresslevel=1, mtime=0)
        if len(packed) <= len(body) * GZIP_SAVING:
            body = packed
            answer["encoding"] = "gzip"
    if len(body) > MAX_REPLY_BYTES:
        return reply(502, {"content-type": "application/json; charset=utf-8"},
                     b'{"ok":false,"error":"the answer is longer than one cad_http reply carries"}')
    answer["body"] = base64.b64encode(body).decode("ascii")
    return answer


class Page:
    """The CAD app's page (the module), read from ``store``'s static site once an instance."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self._held: tuple[str, str] | None = None

    def _load(self) -> tuple[str, str]:
        if self._held is None:
            found = self.store.site_file(SHELL)
            html = found.decode("utf-8") if found is not None else _MISSING
            build = hashlib.sha256(html.encode("utf-8")).hexdigest()[:16] if found is not None else "missing"
            self._held = (build, html)
        return self._held

    @property
    def uri(self) -> str:
        return f"{_PREFIX}{self._load()[0]}{_SUFFIX}"

    @staticmethod
    def owns(uri: object) -> bool:
        """Whether ``uri`` names the page, of any build."""
        return isinstance(uri, str) and uri.startswith(_PREFIX) and uri.endswith(_SUFFIX)

    def html(self) -> str:
        return self._load()[1]


class _As:
    """``who.Who`` of one asker: the MCP call's."""

    def __init__(self, asker: Any) -> None:
        self.asker = asker

    def ask(self, request: Any) -> Any:
        return self.asker


class Tunnel:
    """``cad_http`` over the route table ``app`` and its store (the module)."""

    def __init__(self, app: Any, store: Store) -> None:
        self.app, self.store = app, store

    def serve(self, outer: Any, asker: Any, *, method: str, url: str, headers: dict[str, str],
              body: bytes) -> dict[str, Any]:
        method = method.upper()
        path = url_norm.request_pathname(url)
        if method not in _ALLOWED_METHODS:
            return reply(405, {"allow": ", ".join(sorted(_ALLOWED_METHODS)), "content-length": "0"}, b"")
        if (path.startswith(_VIEW_CORE_PREFIX) or path == _APP_ROUTE) and method not in ("GET", "HEAD"):
            return reply(405, {"allow": "GET, HEAD", "content-length": "0"}, b"")
        if not (path.startswith((_API_PREFIX, _VIEW_CORE_PREFIX)) or path == _APP_ROUTE) or path in _HOST_EFFECT_ROUTES:
            return reply(404, {"content-type": "text/plain; charset=utf-8"}, b"Not found")
        lowered = {name.lower(): str(value) for name, value in headers.items() if name.lower() not in _CREDENTIALS}
        for name in _ADDRESS:
            lowered.pop(name, None)
            if outer.header(name):
                lowered[name] = outer.header(name)
        if body:
            lowered["content-length"] = str(len(body))
        byte_range = lowered.get("range") if method == "GET" else None
        request = Request(raw_method=method, path=path, query=url_norm.request_query(url), headers=lowered,
                          read_body=lambda: body)
        handler = Captured()
        response = Response(handler, head_only=request.is_head, byte_range=byte_range)
        if path == _APP_ROUTE:
            self._bytes(response, SITE + APP, "text/javascript; charset=utf-8", request, None)
        elif path.startswith(_VIEW_CORE_PREFIX):
            name = path[len(_VIEW_CORE_PREFIX):]
            if not _CORE_NAME.fullmatch(name):
                return reply(404, {"content-type": "text/plain; charset=utf-8"}, b"Not found")
            self._bytes(response, SITE + VIEW_CORE + name, content_type_for_path(name), request, None)
        else:
            app = copy.copy(self.app)
            app.who = _As(asker)
            app.limits = None  # counted once, as the MCP call it rides in
            app.inline = lambda answer, account, listed: self._bytes(
                answer, blob_key(account, listed["version"]), content_type_for_path(listed["name"]), request,
                listed["version"])
            app.inline_at = lambda answer, key, content_type, version: self._bytes(answer, key, content_type,
                                                                                   request, version)
            app.handle(request, response)
        if not response.written:
            response.send_json(500, {"ok": False, "error": "the route wrote no response"})
        return reply(handler.status, handler.headers, handler.wfile.getvalue())

    def _bytes(self, response: Response, key: str, content_type: str, request: Request, version: str | None) -> None:
        """The bytes at ``key`` of the bucket, or the part of them the GET's range asks for, as one answer: each part
        named by one ``etag``, the file's ``version`` where it has one, else the object's."""
        asked = _RANGE.fullmatch(request.header("range")) if request.method == "GET" else None
        span = (int(asked.group(1)), int(asked.group(2))) if asked else None
        if span is not None and span[1] < span[0]:
            span = None  # no range a body answers (RFC 9110): the body whole
        found = self.store.part(key, span, head=request.is_head)
        if found is None:
            return response.send_json(404, {"ok": False, "error": f"{request.path} is not here"})
        etag = f'"{version}"' if version else found["etag"] or f'"{key}"'
        named = [("etag", etag)] + ([("x-cad-version", version)] if version else [])
        total = found["total"]
        if request.is_head:
            return response.send_bytes(200, b"", content_type, [*named, ("content-length", total)])
        if found["body"] is None:  # a range past the body's end
            return response.send_bytes(416, b"", "", [("content-range", f"bytes */{total}"), ("etag", etag)])
        if span is not None and (found["first"], found["last"]) != (0, total - 1):
            return response.send_bytes(206, found["body"], content_type, [
                ("content-range", f"bytes {found['first']}-{found['last']}/{total}"), *named])
        response.send_bytes(200, found["body"], content_type, named[1:], etag=etag)

