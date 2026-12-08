"""Request/response value types and the four response writers.

Everything is written through ``send_response_only()`` plus explicit
``send_header()`` calls — never ``send_response()``, which injects ``Server``
and ``Date`` defaults of its own and would put a ``Server:`` header on some
responses but not others. The header set on the wire is part of the contract:

* ``send_json`` / ``send_bytes`` / ``stream_file`` carry ``cache-control:
  no-store`` and an explicit ``content-length``; ``content-type`` appears only
  when truthy. ``send_bytes`` and ``stream_file`` add the caller's
  ``extra_headers`` (the raw-file routes' sandbox, ``http_app.RAW_FILE_HEADERS``).
* ``send_empty`` (the tess 403/404/204 and the method-not-allowed 405) carries
  ONLY ``content-length: 0`` — no content-type, no cache-control.
* ``events`` (``GET /api/events``) is the one answer with no length: ``content-type:
  text/event-stream``, ``cache-control: no-store`` and ``connection: close``, the
  connection closed at its end, which is what delimits it. Its events go out as they
  come (``EventStream``), each written whole and at once, never compressed.
* NO ``Access-Control-*`` header is ever emitted, on any route, at any status.
  Their absence is what makes the same-origin policy block cross-origin reads
  and what makes the POST preflight fail. Do not add them.

A response can be given a GET's ``Range`` (``byte_range``; ``cad-mcp``'s
tunnel gives it one, to carry a long body in parts). Every writer of a 200
answers ``bytes=<first>-<last>`` inside the body with ``206``, that part,
``content-range: bytes <first>-<last>/<length>`` and an ``etag`` naming the
whole body, so parts put together can be told to be of one body. Any other
range is ignored, as RFC 9110 allows: the body is sent whole.
``send_bytes(etag=...)`` names a body whose own name is known (a preview's, its
token) without hashing it.

HEAD suppression lives in each writer rather than at method dispatch. Under
HTTP/1.1 keep-alive a HEAD that ships a body does not merely waste bytes — it
desynchronises the connection exactly like an undrained request body.

A client that hangs up is routine (the page cancels component loads constantly):
every write onto its socket, headers included, takes any ``ConnectionError``
(a broken pipe, a reset, Windows' WSAECONNABORTED) as the page having left. The
connection is closed, every later write is skipped, and nothing is raised, so
no route, fallback or crash report ever answers a socket nobody is reading.
"""

from __future__ import annotations

import email.utils
import hashlib
import io
import json
import os
import re
import selectors
import socket
from typing import Any, Callable, Iterable

__all__ = ["Captured", "EventStream", "Request", "Response", "STREAM_CHUNK_BYTES"]

STREAM_CHUNK_BYTES = 64 * 1024
# Where a rename over a file that any process holds open is refused (``os.replace``: ``MoveFileEx`` without POSIX
# semantics), so a file is let go between the parts of its body (``stream_file``).
WINDOWS = os.name == "nt"
_BYTE_RANGE = re.compile(r"bytes=([0-9]{1,16})-([0-9]{1,16})")
# The header naming the version of a document the bytes of an answer are (a kernel document's ``source``).
VERSION_HEADER = "x-cad-version"


def file_etag(stat_result: os.stat_result) -> str:
    """A strong ``etag`` of a file's bytes as ``stat_result`` finds them: its version (``ids.stamp``: its inode,
    size, time and change time), quoted. A file replaced (a new inode) or rewritten in place (a new change time, which
    no program sets) names other bytes, even where its time and size were kept (``cp -p``, ``rsync -t``)."""
    from cad._engine.ids import stamp

    return f'"{stamp(stat_result)}"'


class Request:
    """One parsed request, with no socket in sight.

    Keeping routing socket-free is what lets the suites drive the router
    directly, without binding a port.
    """

    __slots__ = ("method", "raw_method", "path", "query", "headers", "_read_body", "_body")

    def __init__(self, *, raw_method, path, query, headers, read_body):
        self.raw_method = raw_method
        # HEAD is handled as GET throughout; only the writers know the difference.
        self.method = "GET" if raw_method == "HEAD" else raw_method
        self.path = path
        self.query = query
        self.headers = headers
        self._read_body = read_body
        self._body: bytes | None = None

    @property
    def is_head(self) -> bool:
        return self.raw_method == "HEAD"

    def header(self, name: str, default: str = "") -> str:
        value = self.headers.get(name)
        return default if value is None else value

    def body(self) -> bytes:
        """Read and cache the request body. Raises for an over-cap body."""
        if self._body is None:
            self._body = self._read_body()
        return self._body

    @property
    def body_was_read(self) -> bool:
        return self._body is not None


class Captured:
    """The slice of ``BaseHTTPRequestHandler`` a ``Response`` writes to, for a request answered in
    process: its ``status``, its ``headers`` (names lower-case) and its body (``wfile``) kept, not sent."""

    def __init__(self) -> None:
        self.status = 500
        self.headers: dict[str, str] = {}
        self.wfile = io.BytesIO()
        self.close_connection = False
        self.connection = self

    def send_response_only(self, status: int, message: str | None = None) -> None:
        self.status = status

    def send_header(self, name: str, value: str) -> None:
        self.headers[name.lower()] = value

    def date_time_string(self) -> str:
        return email.utils.formatdate(usegmt=True)

    def end_headers(self) -> None:
        pass

    def shutdown(self, how: int) -> None:
        pass


class Response:
    """Writes one response onto a ``BaseHTTPRequestHandler``."""

    __slots__ = ("_handler", "_head_only", "_range", "written", "gone", "also", "stands")

    def __init__(self, handler, head_only: bool = False, byte_range: str | None = None):
        self._handler = handler
        self._head_only = head_only
        self._range = byte_range
        self.written = False
        self.gone = False  # the client hung up: nothing more is written
        self.also: tuple[tuple[str, Any], ...] = ()  # headers whatever is sent carries too (a renewed cookie)
        # Whether the credential that admitted the request stands still (``app.EngineApp``), asked by an event stream
        # before each write (``EventStream``); None for a request no credential admitted.
        self.stands: Callable[[], bool] | None = None

    def _span(self, length: int) -> tuple[int, int] | None:
        """The part of a ``length``-byte body the range asks for; None for the whole body."""
        match = _BYTE_RANGE.fullmatch(self._range or "")
        if match is None:
            return None
        first, last = int(match.group(1)), min(int(match.group(2)), length - 1)
        return (first, last) if first <= last and (first, last) != (0, length - 1) else None

    def _send_part(self, data: bytes, content_type: str, extra_headers: Iterable[tuple[str, Any]],
                   etag: str | None = None) -> bool:
        """206 with the part of ``data`` the range asks for; False when it asks for all of it."""
        span = self._span(len(data))
        if span is None:
            return False
        first, last = span
        extra = tuple(extra_headers)
        etag = etag or f'"{hashlib.sha256(data).hexdigest()}"'
        headers: list[tuple[str, Any]] = [
            ("cache-control", "no-store"),
            ("content-length", last - first + 1),
            ("content-range", f"bytes {first}-{last}/{len(data)}"),
            ("etag", etag),
        ]
        if content_type:
            headers.append(("content-type", content_type))
        headers.extend(extra)
        self._begin(206, headers)
        self._write(data[first:last + 1])
        return True

    # --- header plumbing ---------------------------------------------------

    def _begin(self, status: int, headers: Iterable[tuple[str, Any]]) -> None:
        # Written, even to a client that has gone: this response was the answer, and no
        # fallback may write another after it.
        self.written = True
        if self.gone:
            return
        handler = self._handler
        try:
            handler.send_response_only(status)
            # Node sends Date on every response and no Server header at all.
            handler.send_header("date", handler.date_time_string())
            for name, value in (*headers, *self.also):
                handler.send_header(name, str(value))
            handler.end_headers()
        except ConnectionError:
            self._left()

    def _left(self) -> None:
        """The client hung up (the module docstring): close, and write nothing more. No traceback
        either, into the launcher's stdout, which the launch smoke test parses."""
        self.gone = True
        self._handler.close_connection = True

    def _write(self, data: bytes) -> None:
        if self._head_only or not data or self.gone:
            return
        try:
            self._handler.wfile.write(data)
        except ConnectionError:
            self._left()

    # --- writers -----------------------------------------------------------

    def send_json(self, status: int, payload) -> None:
        # Compact, non-escaped UTF-8: JSON.stringify's exact bytes, which
        # content-length is then derived from.
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if status == 200 and self._send_part(body, "application/json; charset=utf-8", ()):
            return
        self._begin(
            status,
            [
                ("content-type", "application/json; charset=utf-8"),
                ("cache-control", "no-store"),
                ("content-length", len(body)),
            ],
        )
        self._write(body)

    def send_bytes(self, status: int, data: bytes, content_type: str = "",
                   extra_headers: Iterable[tuple[str, Any]] = (), etag: str | None = None) -> None:
        extra_headers = tuple(extra_headers)
        if status == 200 and self._send_part(data, content_type, extra_headers, etag):
            return
        headers: list[tuple[str, Any]] = [
            ("cache-control", "no-store"),
            ("content-length", len(data)),
        ]
        if status == 200 and etag:
            headers.append(("etag", etag))  # the whole body named as each of its parts would be
        if content_type:
            headers.append(("content-type", content_type))
        headers.extend(extra_headers)
        self._begin(status, headers)
        self._write(data)

    def send_plain(self, status: int, text: str) -> None:
        """``sendPlain``: a content-type ONLY for 404.

        400 "Bad request" and 403 "Forbidden" go out with no content-type at
        all. Unpinned but shipped, and harmonising it is a separate decision.
        """
        self.send_bytes(
            status,
            text.encode("utf-8"),
            "text/plain; charset=utf-8" if status == 404 else "",
        )

    def send_empty(self, status: int, extra_headers: Iterable[tuple[str, Any]] = ()) -> None:
        """Status plus ``content-length: 0`` and nothing else."""
        self._begin(status, [*extra_headers, ("content-length", 0)])

    @property
    def streams(self) -> bool:
        """Whether this response is written onto a connection of its own (a socket), which an event stream needs; an
        answer captured in process (``Captured``: the CAD app's tunnel) is one body, sent once."""
        return isinstance(getattr(self._handler, "connection", None), socket.socket)

    def events(self) -> "EventStream":
        """Begin an event stream (``text/event-stream``): 200 with no length, the connection closed at its end. A
        HEAD is answered with the headers alone, and its stream has ended (``EventStream.gone``)."""
        self._handler.close_connection = True
        self._begin(200, [("content-type", "text/event-stream; charset=utf-8"), ("cache-control", "no-store"),
                          ("connection", "close")])
        if self._head_only:
            self.gone = True
        else:
            self._flush()
        return EventStream(self)

    def upgrade(self, key: str):
        """Answer a WebSocket's opening handshake (101, ``Sec-WebSocket-Accept`` for ``key``) and hand the connection
        over to it (``websocket.WebSocket``): the handler reads and writes nothing more of it, and closes it once the
        route returns. What the handler had read past the request's head goes with it. None where the peer went
        before the answer was sent."""
        from .websocket import WebSocket, accept_key

        handler = self._handler
        handler.close_connection = True
        self._begin(101, [("upgrade", "websocket"), ("connection", "Upgrade"), ("sec-websocket-accept", accept_key(key))])
        self._flush()
        if self.gone:
            return None
        connection = handler.connection
        early = b""
        wait = connection.gettimeout()
        try:
            # The handler's buffered reader may hold bytes past the head: taken without waiting for more.
            connection.setblocking(False)
            early = handler.rfile.read1(65536) or b""
        except (BlockingIOError, OSError, ValueError):
            early = b""
        finally:
            connection.settimeout(wait)
        return WebSocket(connection, early, self.stands)

    def _flush(self) -> None:
        if self.gone:
            return
        try:
            self._handler.wfile.flush()
        except OSError:  # a peer gone, or one that stopped reading for the socket's whole timeout
            self._left()

    def stream_file(self, file_path, stat_result: os.stat_result, content_type: str = "",
                    extra_headers: Iterable[tuple[str, Any]] = (), version_of=None, cache_control: str = "no-store") -> None:
        """200 (206 for a range: read from where it starts), chunked, never buffered whole.

        A 500MB GLB must not become 500MB of RSS, and 200 concurrent asset GETs
        must stay bounded at ``STREAM_CHUNK_BYTES`` per thread. Opening the file
        and calling fstat on that handle answers existence and content-length
        up front, so the status line is always
        correct. A part's ``etag`` names the bytes of the file opened (``file_etag``):
        a rewrite changes it, even one that keeps the file's time and size.
        ``version_of``, where given, says the version of a document those bytes
        are (from that ``fstat``), in ``x-cad-version``, and the ``etag`` is sent
        on a 200 too. ``cache_control`` is ``no-store``
        but for a file named by its content, which never changes (the view core's modules: immutable).

        On Windows the file is held open while a part of it is read, never while the client takes that part
        (``WINDOWS``): a page that takes it slowly -- a download paused -- would hold a build's rename onto it past
        the wait its writer gives (``atomic_replace``). Each part is read from the file first opened (``_reopened``):
        one another took the name of since ends the body as a file cut short does.
        """
        handle = open(file_path, "rb")
        try:
            # Routing may have statted an inode replaced atomically before open.
            # Headers and every byte below must describe the same open file.
            stat_result = os.fstat(handle.fileno())
            span = self._span(stat_result.st_size)
            first, last = span or (0, stat_result.st_size - 1)
            headers: list[tuple[str, Any]] = [
                ("cache-control", cache_control),
                ("content-length", last - first + 1),
            ]
            if span:
                headers.append(("content-range", f"bytes {first}-{last}/{stat_result.st_size}"))
            if span or version_of is not None:
                headers.append(("etag", file_etag(stat_result)))
            if version_of is not None:
                headers.append((VERSION_HEADER, version_of(stat_result)))
            if content_type:
                headers.append(("content-type", content_type))
            headers.extend(extra_headers)
            self._begin(206 if span else 200, headers)
            if self._head_only or self.gone:
                return
            try:
                handle.seek(first)
                position, end = first, last + 1
                while position < end:
                    if handle.closed:
                        handle = _reopened(file_path, stat_result)
                        handle.seek(position)
                    chunk = handle.read(min(STREAM_CHUNK_BYTES, end - position))
                    if not chunk:
                        raise OSError("the file is shorter than it was")
                    if WINDOWS:
                        handle.close()  # let go while the client takes the part
                    self._handler.wfile.write(chunk)
                    position += len(chunk)
            except ConnectionError:
                self._left()
            except OSError:
                # Headers are already gone, so a clean end() would present a
                # TRUNCATED body as a complete response — and content-length would
                # be a lie some clients accept silently. Kill the socket instead, so
                # the failure is unambiguous.
                self._handler.close_connection = True
                try:
                    self._handler.connection.shutdown(2)
                except OSError:
                    pass
        finally:
            handle.close()


def _reopened(path, opened: os.stat_result):
    """``path`` opened again for the next part of a body read from the file ``opened`` describes (its ``fstat``):
    ``OSError`` where it is another file now (``ids.stamp``: renamed over, or written in place), whose bytes are not
    the rest of that body."""
    from cad._engine.ids import stamp

    handle = open(path, "rb")
    try:
        if stamp(os.fstat(handle.fileno())) != stamp(opened):
            raise OSError("the file was replaced as it was read")
    except OSError:
        handle.close()
        raise
    return handle


class EventStream:
    """The writer of one event stream (``Response.events``): each event (``send``) and each heartbeat (``comment``) is
    written whole and flushed at once. A peer that hangs up, or stops reading for the socket's whole timeout, ends it
    (``gone``): nothing more is written, and nothing is raised. ``left`` asks the socket, without waiting, whether
    the peer has closed it, so a stream with nothing to say notices a page that left before its next heartbeat. So
    does a stream whose credential no longer stands (``Response.stands``: the page token it was admitted under was
    replaced), before it writes anything more."""

    __slots__ = ("_response",)

    def __init__(self, response: Response) -> None:
        self._response = response

    @property
    def gone(self) -> bool:
        return self._response.gone

    def send(self, event: str, data: Any) -> bool:
        """One event, its data one line of JSON; whether the stream is still open."""
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        return self._write(f"event: {event}\ndata: {text}\n\n".encode("utf-8"))

    def comment(self, text: str = "") -> bool:
        """A comment line, which a reader ignores: a heartbeat. Whether the stream is still open."""
        return self._write(f": {text}\n\n".encode("utf-8"))

    def _revoked(self) -> bool:
        """Whether the credential that admitted the stream no longer stands: then it has ended, as a peer gone."""
        response = self._response
        if response.gone or response.stands is None or response.stands():
            return False
        response._left()
        return True

    def _write(self, data: bytes) -> bool:
        response = self._response
        if self._revoked() or response.gone:
            return False
        try:
            response._handler.wfile.write(data)
        except OSError:  # a reset or a broken pipe (``ConnectionError``), or a write blocked past the socket's timeout
            response._left()
            return False
        response._flush()
        return not response.gone

    def left(self) -> bool:
        """Whether the peer has gone: its end of the socket closed (readable, with nothing to read), looked at without
        waiting. Ended for good once it is."""
        response = self._response
        if self._revoked() or response.gone:
            return True
        connection = response._handler.connection
        try:
            # ``selectors``, not ``select.select``: a socket numbered past 1023 is one select cannot name on POSIX.
            with selectors.DefaultSelector() as selector:
                selector.register(connection, selectors.EVENT_READ)
                readable = selector.select(0)
            if readable and not connection.recv(1, socket.MSG_PEEK):
                response._left()
        except (OSError, ValueError):
            response._left()
        return response.gone
