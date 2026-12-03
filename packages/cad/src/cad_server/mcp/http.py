"""Streamable HTTP MCP on the viewer's ``/mcp``, with one MCP session per negotiated session id.

Kept for earlier releases' stdio relays, which post an agent app's messages here; ``cad mcp`` serves the CAD app in
its own process. Each session is one protocol core (``core.Core``), the one ``cad mcp`` answers its standard input
with: this route reads the HTTP framing and the session's headers, and hands the core the message. JSON responses
implement the 2025-11-25 transport without an optional SSE stream. A session's removal releases only its state, never
the viewer.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .core import Core, session, transport
from .protocol import INVALID_REQUEST, INVALID_PARAMS, PARSE_ERROR
from .server import _PROTOCOL_VERSIONS
from .sidebar import Views, location

IDLE = 3600.0
# The tools a CAD page calls of its own, never an agent: an update's drain does not wait for them.
PAGE_TOOLS = frozenset({"cad_http", "cad_sync"})


@dataclass
class Session:
    core: Core
    protocol: str
    client: str
    touched: float = field(default_factory=time.monotonic)
    active: int = 0
    holder: str | None = None  # the name of the stdio server's hold it was opened under (``release``)
    released: bool = False  # that hold is gone: the session ends once nothing runs in it
    calls: int = 0  # an agent's tool calls in flight (``Sessions.working``)

    def close(self):
        self.core.close()


class Sessions:
    def __init__(self, engine):
        self.engine = engine
        self.lock = threading.RLock()
        self.sessions: dict[str, Session] = {}
        # The CAD sidebar's views: the file every process serving the app reads (``sidebar.py``).
        self.sidebar = Views(location())

    def close(self):
        with self.lock:
            for session in self.sessions.values():
                session.close()
            self.sessions.clear()

    def _expire(self):
        for ident, session in list(self.sessions.items()):
            if not session.active and (session.released or time.monotonic() - session.touched > IDLE):
                del self.sessions[ident]
                session.close()

    def release(self, holder):
        """The hold ``holder`` names gone (``EngineApp.hold_ended``): its stdio server exited, or was
        killed before it could end its sessions itself (``DELETE``). Each session it opened ends now,
        or once the request in it finishes."""
        with self.lock:
            for session in self.sessions.values():
                if session.holder == holder:
                    session.released = True
            self._expire()

    def working(self):
        """Whether an agent's tool call is in flight in any session: what an update's drain waits for. A
        page's own calls (``PAGE_TOOLS``) are not."""
        with self.lock:
            return any(s.calls for s in self.sessions.values())

    def listing(self):
        with self.lock:
            self._expire()
            return [{'id': ident, 'kind': 'mcp', 'client': session.client,
                     'idle': round(time.monotonic()-session.touched, 1)}
                    for ident, session in self.sessions.items()]

    def _opened(self, params):
        """The session's server an initialize opens (``core.session``), over the viewer's one router: its web page of a
        model the viewer's own launch, and its browser pages the viewer's."""
        return session(params, router=self.engine.default_app, analytics=self.engine.analytics,
                       launch=self.engine.launch, sidebar=self.sidebar, in_browser=self.engine.server.in_page,
                       browser_opened=self.engine.server.page_opening)

    def handle(self, request, response):
        origin = request.header('origin')
        if origin:
            parsed = urlsplit(origin)
            if parsed.scheme != 'http' or parsed.netloc != request.header('host'):
                return response.send_json(403, {'error': 'cross-origin MCP request refused'})
        if request.raw_method in ('GET', 'HEAD'):
            return response.send_empty(405, [('allow', 'POST, DELETE')])
        ident = request.header('mcp-session-id')
        with self.lock:
            self._expire()
            session = self.sessions.get(ident)
            if ident and session is None:
                return response.send_json(404, {'error': 'MCP session expired; initialize again'})
            if session:
                session.active += 1
                session.touched = time.monotonic()
        try:
            if request.raw_method == 'DELETE':
                if not session:
                    return response.send_json(400, {'error': 'Mcp-Session-Id required'})
                with self.lock:
                    self.sessions.pop(ident, None)
                session.close()
                return response.send_empty(200)
            if request.raw_method != 'POST':
                return response.send_empty(405, [('allow', 'POST, DELETE')])
            if request.header('content-type').split(';')[0].strip() != 'application/json':
                return response.send_json(415, {'error': 'application/json required'})
            accept = request.header('accept')
            if 'application/json' not in accept or 'text/event-stream' not in accept:
                return response.send_json(406, {'error': 'accept application/json and text/event-stream'})
            version = request.header('mcp-protocol-version')
            if version and version not in _PROTOCOL_VERSIONS:
                return response.send_json(400, {'error': 'unsupported MCP protocol version'})
            try:
                message = json.loads(request.body())
            except (ValueError, UnicodeError):
                return self._error(response, None, PARSE_ERROR, 'invalid JSON', status=400)
            if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
                return self._error(response, None, INVALID_REQUEST, 'expected one JSON-RPC 2.0 object', status=400)
            method, request_id = message.get('method'), message.get('id')
            params = message.get('params', {})
            if not isinstance(method, str) or not isinstance(params, dict):
                return self._error(response, request_id, INVALID_PARAMS, 'method and object params required', status=400)
            if method == 'initialize':
                if session or 'id' not in message:
                    return self._error(response, request_id, INVALID_REQUEST, 'initialize requires a new session', status=400)
                core = Core(self._opened)
                (answer,) = core.handle(message)
                if 'error' in answer:
                    return response.send_json(200, answer)
                holder = transport(params).get('holder')
                holder = holder if isinstance(holder, str) and 0 < len(holder) <= 64 else None
                client = params.get('clientInfo') if isinstance(params.get('clientInfo'), dict) else {}
                ident = secrets.token_urlsafe(32)
                with self.lock:
                    self.sessions[ident] = Session(core, answer['result']['protocolVersion'],
                                                   str(client.get('name', 'unknown')), holder=holder)
                return response.send_bytes(200, json.dumps(answer).encode('utf-8'), 'application/json',
                                           [('Mcp-Session-Id', ident)])
            if not session:
                return response.send_json(400, {'error': 'Mcp-Session-Id required'})
            if 'id' not in message:
                # A notification, answered with nothing: the session's core hands its server the one it heeds,
                # its stdio peer's word on a page it asked it to open (``Server.notify``).
                session.core.handle(message)
                return response.send_empty(202)
            agent = method == 'tools/call' and params.get('name') not in PAGE_TOOLS
            if agent:
                with self.lock:
                    session.calls += 1
            try:
                (answer,) = session.core.handle(message)
            finally:
                if agent:
                    with self.lock:
                        session.calls -= 1
                    # The end of a command (the viewer's ``Service.stamp``), as a command through its door is.
                    worked = getattr(self.engine, 'worked', None)
                    if callable(worked):
                        worked()
            return response.send_bytes(200, json.dumps(answer).encode('utf-8'), 'application/json')
        finally:
            if session:
                with self.lock:
                    session.active -= 1
                    session.touched = time.monotonic()

    @staticmethod
    def _error(response, ident, code, message, *, status=200, data=None):
        error = {'code': code, 'message': message}
        if data is not None:
            error['data'] = data
        response.send_json(status, {'jsonrpc': '2.0', 'id': ident, 'error': error})
