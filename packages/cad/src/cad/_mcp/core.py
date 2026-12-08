"""The MCP protocol as cad answers it, with no transport: one connection's JSON-RPC message in, the messages that
answer it out (``Core.handle``). It reads and writes no stream and no socket: what carries the messages does that.
Two things do, each handing a Core every message it reads and sending back what it answers: ``cad mcp``'s standard
input and output (``cad._mcp.stdio.transport``), and the viewer's ``/mcp`` route (``http.py``), which earlier releases' stdio
relays post to, a Core per session id.

A connection is one MCP session: its ``initialize`` opens the session's server (``server.Server``, made by the
``opened`` the Core is given, ``session``), whose tools, views and catalog answer every request after it; a request
before it is refused, and a second one too. ``ping`` is answered at any time. A notification is answered with
nothing (the session's server reads the one it heeds, ``Server.notify``), and so is a response: cad asks the client
nothing.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable

from cad._viewer.http_app import Caller
from cad._viewer.scanner import to_posix_path

from .capability import users
from .protocol import INTERNAL_ERROR, INVALID_ID, INVALID_PARAMS, INVALID_REQUEST, RequestContext, RpcError, valid_id
from .server import BATCHED, Server
from .ui import AppPage

LOG = logging.getLogger("cad._mcp")

# What a request that failed for no reason its client gave is answered with: the session's server counted it
# (``Server.handle``), and its words are cad's own, never a traceback's.
INTERNAL = "internal MCP request failure"
# The facts a transport adds to the client's initialize about itself (``cad._mcp.stdio.transport.initialize_params``): the
# folder its agent works in, the program that launched it, its browser, the development switch, the CAD app's page
# folder, and, from an earlier release's relay, the name of its hold and the capability its views carry.
TRANSPORT = "dev.texttocad/transport"


def _error(ident: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


class Core:
    """One MCP connection: the session ``opened(params)`` makes at its ``initialize``, and every message after it."""

    def __init__(self, opened: Callable[[dict[str, Any]], Server]) -> None:
        self._opened = opened
        self._lock = threading.Lock()
        self.server: Server | None = None

    def handle(self, message: Any) -> list[dict[str, Any]]:
        """The messages that answer ``message``: one response to a request, nothing for a notification or a
        response. Never raises."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return [_error(None, INVALID_REQUEST, "expected one JSON-RPC 2.0 object")]
        if "method" not in message:
            return []  # a response: cad asks the client nothing
        request = "id" in message
        ident = message.get("id")
        if not valid_id(ident):
            return [_error(None, INVALID_REQUEST, INVALID_ID)]  # an object, a list, a boolean: no request's id
        method = message.get("method")
        params = message.get("params")
        params = {} if params is None else params
        if not isinstance(method, str) or not isinstance(params, dict):
            return [_error(ident, INVALID_PARAMS, "method and object params required")] if request else []
        if not request:
            server = self.server
            if server is not None:
                try:
                    server.notify(method, params)
                except Exception:  # noqa: BLE001 - a notification is answered with nothing, whatever it meets
                    LOG.exception("notification %s failed", method)
            return []
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        try:
            result = self._answer(method, params, RequestContext(ident, meta))
        except RpcError as error:
            return [{"jsonrpc": "2.0", "id": ident, "error": error.payload()}]
        except Exception:  # noqa: BLE001 - every request gets an answer
            LOG.exception("request %s failed", method)
            return [_error(ident, INTERNAL_ERROR, INTERNAL)]
        return [{"jsonrpc": "2.0", "id": ident, "result": {} if result is None else result}]

    def _answer(self, method: str, params: dict[str, Any], context: RequestContext) -> Any:
        if method == "ping":
            return {}
        if method == "initialize":
            if not isinstance(params.get("_meta", {}), dict):
                raise RpcError(INVALID_PARAMS, "initialize's _meta must be an object")
            with self._lock:
                if self.server is not None:
                    raise RpcError(INVALID_REQUEST, "initialize requires a new session")
                server = self._opened(params)
                result = server.handle("initialize", params, context)
                self.server = server
            return result
        server = self.server
        if server is None:
            raise RpcError(INVALID_REQUEST, "initialize first")
        return server.handle(method, params, context)

    def batches(self) -> bool:
        """Whether this connection takes JSON-RPC batches now: once its initialize settled a revision whose
        servers must receive them (``server.BATCHED``)."""
        server = self.server
        return server is not None and server.protocol in BATCHED

    def close(self) -> None:
        """The connection ends: its session's calls still in flight are stopped (``Server.close``)."""
        server = self.server
        if server is not None:
            server.close()


def transport(params: dict[str, Any]) -> dict[str, Any]:
    """What a transport said of itself in an initialize's ``_meta`` (``TRANSPORT``), or nothing."""
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    said = meta.get(TRANSPORT)
    return said if isinstance(said, dict) else {}


def session(params: dict[str, Any], *, router: Callable[[], Any], analytics: Any, launch: Callable[[dict], dict],
            in_browser: Callable[[str], bool] = lambda _model: False,
            browser_opened: Callable[[str], None] = lambda _model: None) -> Server:
    """The session's server an ``initialize`` opens (``params``): over the one ``router`` (``http_app.CadApp``), served
    as the session's own caller (``http_app.Caller``: its use counted under the app its client names, by
    ``analytics.of``, and the folder its agent works in); its views the CAD app's page (the transport's ``appDir``, a
    development app's copy, else the installed one); the web viewer's page of a model what ``launch`` answers (the
    viewer's launch, ``EngineApp.launch``); and whether a browser page shows a model, and that one was opened on it,
    ``in_browser`` and ``browser_opened``."""
    from .browser import ViewerUnavailable

    told = transport(params)
    directory = told.get("appDir")
    page = AppPage(Path(directory)) if isinstance(directory, str) and directory else AppPage()
    client = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
    cwd = told.get("cwd")
    start = to_posix_path(os.path.abspath(cwd if isinstance(cwd, str) and cwd else os.path.expanduser("~")))

    def viewer_url(model: str | None = None) -> str:
        answer = launch({"start": start, "files": [model] if model else []})
        answer = answer if isinstance(answer, dict) else {}
        if "failed" in answer or not isinstance(answer.get("url"), str):
            raise ViewerUnavailable(str(answer.get("failed") or "the viewer gave no page"))
        return answer["url"]

    # The capability every view this session launches carries: the user's (``capability.users``), which any later
    # ``cad mcp`` of theirs takes too. One an earlier release's relay names for its host (``told["app"]``) is not
    # used: the user's outlives the relay as it outlives this process. Where it cannot be kept, the session's own.
    token = users()
    return Server(router=router, caller=Caller(analytics=analytics.of(client.get("name")), start=start), page=page,
                  app_token=token, viewer_url=viewer_url, in_browser=in_browser, browser_opened=browser_opened)
