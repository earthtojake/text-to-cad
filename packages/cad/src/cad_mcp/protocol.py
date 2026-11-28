"""JSON-RPC 2.0 over newline-delimited stdio: the transport an MCP host speaks (its error codes and
``RpcError`` the server's own, ``cad_server.mcp.protocol``).

One reader thread parses messages. Requests the host sends run on daemon threads, a
bounded number at once, so the process ends with its host even mid-call, and a slow request (a model's bytes, a picture) never blocks the others;
one the system gives no thread is answered with an error, and the reader goes on; ``initialize`` and ``ping``
run on the reader so a handshake is never queued behind work. Every outgoing
message is one line written under one lock. This side only answers: it sends no
requests of its own, so a response that arrives is ignored; the one message it
sends unasked is a notification (``notify``).

The standard output of the process belongs to the protocol alone:
:func:`claim_stdout` moves the original descriptor aside and points descriptor 1
at standard error, so a stray ``print`` -- or a child process inheriting the
descriptor -- can never corrupt a frame.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from collections.abc import Callable, Iterable
from typing import Any, BinaryIO

from cad_server.mcp.protocol import INTERNAL_ERROR, INVALID_REQUEST, PARSE_ERROR, RequestContext, RpcError

LOG = logging.getLogger("cad_mcp")
__all__ = ["Connection", "RequestContext", "RpcError", "claim_stdin", "claim_stdout"]

# Methods answered on the reader thread, in arrival order.
_INLINE_METHODS = frozenset({"initialize", "ping"})


Handler = Callable[[str, dict[str, Any], RequestContext], Any]


def claim_stdout() -> BinaryIO:
    """Return a private binary stream on the original stdout; send fd 1 to stderr."""
    protocol_fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return os.fdopen(protocol_fd, "wb", buffering=0)


def claim_stdin() -> BinaryIO:
    """Return the host's requests on a handle of their own; point fd 0 at the null device.

    On Windows a thread blocked reading a pipe holds every other call on that pipe --
    GetFileType, which a DLL's C runtime asks of the standard handles as it loads -- so a
    request thread loading one would wait for the host's next message (the engine worker's
    deadlock, the CAD server's worker's). Nothing but the reader touches the request pipe."""
    requests = os.fdopen(os.dup(0), "rb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    sys.stdin = open(os.devnull, encoding="utf-8")  # noqa: SIM115 - standard input, for the process's life
    return requests


class Connection:
    """One peer: reads frames from ``reader``, writes frames to ``writer``."""

    def __init__(
        self,
        reader: Iterable[bytes],
        writer: BinaryIO,
        handler: Handler,
        *,
        workers: int = 16,
        notification=None,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._handler = handler
        self._notify = notification
        self._write_lock = threading.Lock()
        self._cancelled: set[Any] = set()
        # Each request runs on a daemon thread of its own, at most ``workers`` at once: a call still in
        # flight when the host goes never holds the process open (a pool's threads are joined at exit).
        self._slots = threading.BoundedSemaphore(workers)
        self._closed = False

    # -- serving -------------------------------------------------------------

    def serve(self) -> None:
        """Serve until the reader ends."""
        try:
            for raw in self._reader:
                line = raw.strip()
                if line:
                    self._receive(line)
        finally:
            self._closed = True  # what is queued is never started

    def is_cancelled(self, request_id: Any) -> bool:
        return request_id in self._cancelled

    def _receive(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            self._send({"jsonrpc": "2.0", "id": None, "error": {"code": PARSE_ERROR, "message": "invalid JSON"}})
            return
        if not isinstance(message, dict):
            self._send({"jsonrpc": "2.0", "id": None, "error": {"code": INVALID_REQUEST, "message": "expected one JSON-RPC object"}})
            return
        method = message.get("method")
        if method is None:
            return  # a response: this side sends no requests
        params = message.get("params") or {}
        if not isinstance(params, dict):
            params = {}
        if "id" not in message:
            self._notification(method, params)
            return
        request_id = message["id"]
        if method in _INLINE_METHODS:
            self._run(request_id, method, params)
        else:
            self._submit(request_id, method, params)

    def _submit(self, request_id: Any, method: str, params: dict[str, Any]) -> None:
        try:
            threading.Thread(target=self._work, args=(request_id, method, params), name="cad-mcp", daemon=True).start()
        except RuntimeError as error:
            # The system gives this process no thread now ("can't start new thread": its memory, or the memory or
            # thread count it is allowed, spent). That request is answered so, and the next is served as ever:
            # the reader never dies of it.
            LOG.error("request %s not started: %s", method, error)
            self._send({"jsonrpc": "2.0", "id": request_id,
                        "error": {"code": INTERNAL_ERROR, "message": f"{type(error).__name__}: {error}"}})

    def _work(self, *job: Any) -> None:
        with self._slots:
            if not self._closed:  # one still waiting when the host went is never started
                self._run(*job)

    def _notification(self, method: str, params: dict[str, Any]) -> None:
        # The one notification read: a request the host gave up on gets no response.
        if method == "notifications/cancelled":
            self._cancelled.add(params.get("requestId"))
        if self._notify is not None:
            try:
                self._notify(method, params)
            except Exception:
                LOG.exception("notification %s failed", method)


    def _run(self, request_id: Any, method: str, params: dict[str, Any]) -> None:
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        context = RequestContext(request_id, meta)
        try:
            result = self._handler(method, params, context)
        except RpcError as error:
            response = {"jsonrpc": "2.0", "id": request_id, "error": error.payload()}
        except Exception as error:  # every request gets an answer
            LOG.exception("request %s failed", method)
            response = {"jsonrpc": "2.0", "id": request_id, "error": {"code": INTERNAL_ERROR, "message": f"{type(error).__name__}: {error}"}}
        else:
            response = {"jsonrpc": "2.0", "id": request_id, "result": result if result is not None else {}}
        # A cancelled request gets no response (MCP cancellation); forget it either way.
        cancelled = request_id in self._cancelled
        self._cancelled.discard(request_id)
        if not cancelled:
            self._send(response)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """A notification sent to the peer, unasked (an MCP ``notifications/...``)."""
        if not self._closed:
            self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def _send(self, message: dict[str, Any]) -> None:
        frame = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        with self._write_lock:
            try:
                self._writer.write(frame)
                self._writer.flush()
            except (BrokenPipeError, ValueError, OSError):
                pass  # the host has gone: the reader ends next, and with it the server
