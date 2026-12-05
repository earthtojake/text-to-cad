"""JSON-RPC 2.0 over newline-delimited stdio: the transport an MCP host speaks (its error codes and
``RpcError`` the server's own, ``cad._mcp.protocol``). What answers each message is the protocol core
(``cad._mcp.core.Core.handle``: a message in, the messages that answer it out); this module only frames them.

One reader thread parses messages. Requests the host sends run on daemon threads, a
bounded number at once, so the process ends with its host even mid-call, and a slow request (a model's bytes, a picture) never blocks the others;
one the system gives no thread is answered with an error, and the reader goes on, as it does past a message whose id
no request can have (an object, a list, a boolean: ``protocol.valid_id``), answered as an invalid request with no id;
``initialize`` and ``ping``
run on the reader so a handshake is never queued behind work, and so do notifications, in arrival order. A
JSON-RPC batch, an array of messages, is read where the session's revision has servers receive one (MCP 2025-03-26:
``Core.batches``), each of its messages as one alone, and answered with one array once its last request is answered;
elsewhere it is one invalid request. Every
outgoing message is one line written under one lock. This side only answers: it sends no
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

from cad._mcp.protocol import INTERNAL_ERROR, INVALID_ID, INVALID_REQUEST, PARSE_ERROR, RequestContext, RpcError, valid_id

LOG = logging.getLogger("cad._mcp.stdio")
__all__ = ["Connection", "RequestContext", "RpcError", "claim_stdin", "claim_stdout"]

# Methods answered on the reader thread, in arrival order.
_INLINE_METHODS = frozenset({"initialize", "ping"})

# What answers one message: the messages it sends back (``cad._mcp.core.Core.handle``).
Handler = Callable[[dict[str, Any]], list[dict[str, Any]]]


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


class _Batch:
    """A JSON-RPC batch's answers, sent as the one array that answers it once it is all read and its last request
    answered: none for a notification in it or a request the host cancelled, and nothing at all where none is left
    (JSON-RPC 2.0, Batch)."""

    def __init__(self, send: Callable[[list[dict[str, Any]]], None]) -> None:
        self._send = send
        self._lock = threading.Lock()
        self._answers: list[dict[str, Any]] = []
        self._waiting = 1  # its reading, until all of it is read

    def awaits(self) -> None:
        """One more of its messages to be answered."""
        with self._lock:
            self._waiting += 1

    def answered(self, answers: list[dict[str, Any]]) -> None:
        """One of its messages answered (by nothing, for one cancelled), or its reading done."""
        with self._lock:
            self._answers.extend(answers)
            self._waiting -= 1
            done = self._waiting == 0 and self._answers
        if done:
            self._send(self._answers)


class Connection:
    """One peer: reads frames from ``reader``, hands each message to ``handler`` and writes what it answers to
    ``writer``."""

    def __init__(
        self,
        reader: Iterable[bytes],
        writer: BinaryIO,
        handler: Handler,
        *,
        workers: int = 16,
        batches: Callable[[], bool] = lambda: False,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._handler = handler
        # Whether a JSON-RPC batch is read now (``Core.batches``: a session whose revision has a server take them);
        # where not, a batch is one invalid request.
        self._batches = batches
        self._write_lock = threading.Lock()
        # The requests in flight, by id (how many hold each), and those of them the host cancelled: an id is kept
        # only while its request runs, so a cancellation of one that ended, or never was, is nothing.
        self._ids_lock = threading.Lock()
        self._running: dict[Any, int] = {}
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
        with self._ids_lock:
            return request_id in self._cancelled

    def _receive(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            self._send({"jsonrpc": "2.0", "id": None, "error": {"code": PARSE_ERROR, "message": "invalid JSON"}})
            return
        if isinstance(message, list) and message and self._batches():
            # A batch: each of its messages taken as one alone is, their answers sent as one array (``_Batch``).
            batch = _Batch(self._send)
            for each in message:
                self._take(each, batch)
            batch.answered([])  # all of it read
            return
        self._take(message, None)

    def _take(self, message: Any, batch: _Batch | None) -> None:
        """One message, read alone or as one of a ``batch``'s."""
        if not isinstance(message, dict):
            self._reply(batch, [{"jsonrpc": "2.0", "id": None, "error": {"code": INVALID_REQUEST,
                                                                          "message": "expected one JSON-RPC object"}}])
            return
        method = message.get("method")
        if method is None:
            return  # a response: this side sends no requests
        if "id" in message and not valid_id(message["id"]):
            # An id no request can have (an object, a list, a boolean) is no request: answered so, with no id, and
            # the reader goes on.
            self._reply(batch, [{"jsonrpc": "2.0", "id": None, "error": {"code": INVALID_REQUEST, "message": INVALID_ID}}])
            return
        if "id" not in message:
            # The one notification read here: a request in flight the host gave up on gets no response (and the
            # session's server, handed it next, stops what it runs: ``Server.notify``).
            params = message.get("params")
            if method == "notifications/cancelled" and isinstance(params, dict) and "requestId" in params \
                    and valid_id(params["requestId"]):
                with self._ids_lock:
                    if params["requestId"] in self._running:
                        self._cancelled.add(params["requestId"])
            self._run(message, None)
            return
        with self._ids_lock:
            self._running[message["id"]] = self._running.get(message["id"], 0) + 1
        if batch is not None:
            batch.awaits()
        if method in _INLINE_METHODS:
            self._run(message, batch)
        else:
            self._submit(message, batch)

    def _submit(self, message: dict[str, Any], batch: _Batch | None) -> None:
        try:
            threading.Thread(target=self._work, args=(message, batch), name="cad-mcp", daemon=True).start()
        except RuntimeError as error:
            # The system gives this process no thread now ("can't start new thread": its memory, or the memory or
            # thread count it is allowed, spent). That request is answered so, and the next is served as ever:
            # the reader never dies of it.
            LOG.error("request %s not started: %s", message.get("method"), error)
            self._answer(message, [{"jsonrpc": "2.0", "id": message.get("id"),
                                    "error": {"code": INTERNAL_ERROR, "message": f"{type(error).__name__}: {error}"}}],
                         batch)

    def _work(self, message: dict[str, Any], batch: _Batch | None) -> None:
        with self._slots:
            # One still waiting when the host went is never started, nor one the host cancelled while it waited.
            if self._closed or self.is_cancelled(message["id"]):
                self._answer(message, [], batch)
            else:
                self._run(message, batch)

    def _run(self, message: dict[str, Any], batch: _Batch | None) -> None:
        request = "id" in message
        try:
            answers = self._handler(message)
        except Exception as error:  # every request gets an answer
            LOG.exception("message %s failed", message.get("method"))
            answers = [{"jsonrpc": "2.0", "id": message.get("id"),
                        "error": {"code": INTERNAL_ERROR, "message": f"{type(error).__name__}: {error}"}}] if request else []
        if request:
            self._answer(message, answers, batch)

    def _answer(self, message: dict[str, Any], answers: list[dict[str, Any]], batch: _Batch | None) -> None:
        """A request's answers sent (with its batch's, where it came in one), unless the host cancelled it (MCP
        cancellation: no response); its id is forgotten either way, once no other request in flight holds it."""
        ident = message["id"]
        with self._ids_lock:
            cancelled = ident in self._cancelled
            left = self._running.get(ident, 1) - 1
            if left > 0:
                self._running[ident] = left
            else:
                self._running.pop(ident, None)
                self._cancelled.discard(ident)
        answers = [] if cancelled else answers
        if batch is not None:
            batch.answered(answers)
        else:
            for answer in answers:
                self._send(answer)

    def _reply(self, batch: _Batch | None, answers: list[dict[str, Any]]) -> None:
        """What answers a message that is no request it runs (one it cannot read), alone or in its batch."""
        if batch is None:
            for answer in answers:
                self._send(answer)
        else:
            batch.awaits()
            batch.answered(answers)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """A notification sent to the peer, unasked (an MCP ``notifications/...``)."""
        if not self._closed:
            self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def _send(self, message: dict[str, Any] | list[dict[str, Any]]) -> None:
        frame = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        with self._write_lock:
            try:
                self._writer.write(frame)
                self._writer.flush()
            except (BrokenPipeError, ValueError, OSError):
                pass  # the host has gone: the reader ends next, and with it the server
