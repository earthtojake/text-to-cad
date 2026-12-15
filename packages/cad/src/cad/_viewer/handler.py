"""Sockets only: the ``ThreadingHTTPServer`` and its request handler.

No routing lives here. The handler builds a :class:`~server.response.Request`,
hands it to ``app.handle(request, response)`` and manages the connection.

Why threads rather than a selector loop: this workload is sendfile-shaped IO
plus one long-lived POST, and a selector loop would have to reimplement
HTTP/1.1 framing, keep-alive and chunked bodies — every one of those a place to
diverge from a contract with 20+ header-level pins. Threads cost nothing here:
a single-user loopback tool sees roughly six browser connections.

Measured on a 483-component package over loopback (967 files, 7.2MB): Node
65ms at concurrency 6, this 86ms. 1.3x slower and imperceptible, because the
bottleneck was never component fetch — it is client-side tessellation.
"""

from __future__ import annotations

import io
import socket
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import url_norm
from .response import Request, Response

__all__ = ["CadHTTPServer", "make_handler_class", "MAX_REQUEST_BODY_BYTES"]

# The most body any request may carry, past every route's own cap (a picture copied to the
# clipboard is the largest: ``clipboard.MAX_PNG_BYTES``); a body over it is refused before
# it is read.
MAX_REQUEST_BODY_BYTES = 256 * 1024 * 1024

# The methods a route may take (``http_app``): the API's PUT, PATCH and DELETE among them.
_ALLOWED_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")

# How long a closing connection waits for each piece of a body its route never read (`_linger`).
LINGER_SECONDS = 1.0
# How long a request's line and headers may take to come in, all of them, counted from when the
# connection waits for the request (the next one, on a kept-alive connection), and a body from when it
# is read, beside the time its bytes take at MIN_BODY_BYTES_PER_SECOND; past it the connection is
# closed. Each read is bounded by what is left (``_Reads``), so a peer that sends nothing, or
# trickles a request a byte at a time, holds no thread past it, before the token gate or after.
REQUEST_TIMEOUT_SECONDS = 30.0
# The least rate a body is read at: each byte that arrives gives it 1/this of a second more than
# REQUEST_TIMEOUT_SECONDS, so a body sent at least this fast is read whatever its size.
MIN_BODY_BYTES_PER_SECOND = 64 * 1024
# The most connections served at once; one more is closed as it is accepted, not queued behind them.
MAX_CONNECTIONS = 256
# The connections that may wait to be accepted (the listening socket's backlog; the system caps it at its own
# most). A page opens several connections at once, and several pages and views do so together: where fewer may
# wait than arrive in one burst, the system drops the rest's first packets, and each is connected only when its
# client sends again, a second later, then three (or is reset, where the wait outlasts the system's patience).
# So a burst as large as the most served at once is taken whole; past that the cap above closes them.
ACCEPT_BACKLOG = MAX_CONNECTIONS


class _Reads(io.RawIOBase):
    """A connection's reads, the handler's ``rfile`` under its buffer: each waits no longer than the socket's own
    timeout nor past what is left of the time the request was given (``until``). The socket's timeout bounds one
    read alone, and a peer that sends a byte inside it every time holds a buffered ``readline`` for as long as it
    likes. Once the time is up, this read and every later one raise ``socket.timeout``."""

    def __init__(self, connection: socket.socket) -> None:
        super().__init__()
        self._connection = connection
        self._deadline: float | None = None
        self._per_byte = 0.0
        self._timed_out = False

    def until(self, seconds: float, per_byte: float = 0.0) -> None:
        """From now, the reads end within ``seconds``, and ``per_byte`` seconds later for each byte they bring."""
        self._deadline = time.monotonic() + seconds
        self._per_byte = per_byte

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        connection = self._connection
        wait = connection.gettimeout()  # each read's own wait, and each write's: put back as it was
        if self._deadline is not None and wait != 0.0:  # a read that does not wait (a WebSocket's take-over) has no time
            left = self._deadline - time.monotonic()
            if self._timed_out or left <= 0:
                self._timed_out = True
                raise socket.timeout("the request did not come in in time")
            connection.settimeout(left if wait is None else min(wait, left))
        try:
            count = connection.recv_into(buffer)
        except socket.timeout:
            self._timed_out = True
            raise
        finally:
            connection.settimeout(wait)
        if self._deadline is not None:
            self._deadline += count * self._per_byte
        return count


class CadHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # Not socketserver's 5: a burst of a page's parallel requests waits to be accepted, none dropped (ACCEPT_BACKLOG).
    request_queue_size = ACCEPT_BACKLOG

    # socketserver sets this to 1 unconditionally. On Windows SO_REUSEADDR
    # permits binding a port another process is actively LISTENING on, which
    # silently defeats both the strict --port refusal and the roll loop. Node
    # does not set it there. On POSIX it cannot steal a listening port, so True
    # matches Node.
    allow_reuse_address = not sys.platform.startswith("win")

    # NOT disable_nagle_algorithm. Measured: TCP_NODELAY made a 483-file fetch
    # 30% SLOWER at concurrency 6 (112ms vs 86ms). It only broke even at
    # concurrency 12. A response of one body is written as ONE write instead,
    # its headers and its body together (``Response``, ``end_headers_with``):
    # with two, the body waited behind the headers until the client's delayed
    # acknowledgement of them, about 40 ms per small answer on a kept connection.

    def __init__(self, address, handler_class, app):
        self.app = app
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        host, port = address
        if ":" in host:  # an IPv6 address (``--host ::1``), bare or in a URL's brackets: a socket of its family
            self.address_family = socket.AF_INET6
            host = host.strip("[]")
        super().__init__((host, port), handler_class)

    def process_request(self, request, client_address):  # noqa: D102
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)  # past MAX_CONNECTIONS: closed now, never a waiting thread
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):  # noqa: D102
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def server_bind(self):  # noqa: D102
        # Not HTTPServer's: it names the host by reverse DNS (socket.getfqdn),
        # which waits 35 s where no resolver answers (GitHub's Macs) — all of it
        # before the URL line. Nothing reads the name.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):  # noqa: D102
        # A client that hangs up mid-stream is routine, not an incident. Only
        # genuine faults reach stderr; the launcher's stdout must stay clean
        # because the launch smoke test parses it.
        exc = sys.exc_info()[1]
        if isinstance(exc, ConnectionError):  # a broken pipe, a reset, Windows' WSAECONNABORTED
            return
        super().handle_error(request, client_address)


def make_handler_class(app):
    class CadRequestHandler(BaseHTTPRequestHandler):
        # Python defaults to HTTP/1.0, which means no keep-alive. The client
        # fetches many parts' meshes and tables in parallel; without keep-alive every
        # component pays a fresh connection. Safe because every response here
        # carries an explicit content-length.
        protocol_version = "HTTP/1.1"
        # Each read's wait (``StreamRequestHandler.setup``), and a request's whole time (``_Reads.until``).
        timeout = REQUEST_TIMEOUT_SECONDS
        seconds_per_body_byte = 1 / MIN_BODY_BYTES_PER_SECOND

        def setup(self):
            super().setup()
            # On a socket, the standard reader is replaced by one whose reads end with the request's time
            # (``_Reads``); a connection that is no socket (one made in process) is read the standard way.
            self._reads = _Reads(self.connection) if isinstance(self.connection, socket.socket) else None
            if self._reads is not None:
                self.rfile.close()
                self.rfile = io.BufferedReader(self._reads)

        def _until(self, seconds: float, per_byte: float = 0.0) -> None:
            """The request's time, from now (``_Reads.until``), where its reads keep one."""
            if self._reads is not None:
                self._reads.until(seconds, per_byte)

        # No Server header is emitted anywhere: every response goes through
        # send_response_only + explicit send_header, and version_string() feeds
        # only send_response(), which is never called. Node sends none either.
        # Overriding version_string() to "" would be WRONG — it produces a
        # literal `Server: ` with an empty value, which is present, not absent.

        # --- diagnostics ---------------------------------------------------

        def log_message(self, fmt, *args):  # noqa: D102, ARG002
            # Silent by default: the launcher's stdout carries a machine-read
            # contract and an access log would corrupt it.
            return

        def log_error(self, fmt, *args):  # noqa: D102, ARG002
            return

        def send_response_only(self, code, message=None):
            """Always emit a status line.

            The stdlib suppresses it whenever ``request_version`` is
            ``HTTP/0.9`` — which is the class DEFAULT, still in place when
            ``parse_request`` rejects a bad version. A request like
            ``GET / HTTP/9.9`` would then get no response bytes at all, where
            Node answers a normal status. Nothing speaks 0.9 to this server, so
            unconditional framing is both safe and the only consistent answer.
            """
            if self.request_version == "HTTP/0.9":
                self.request_version = "HTTP/1.0"
                self.close_connection = True
            super().send_response_only(code, message)

        def end_headers_with(self, body: bytes) -> None:
            """The headers ended and ``body`` written after them, in one write (``CadHTTPServer``'s note on Nagle)."""
            self._headers_buffer.append(b"\r\n")
            data = b"".join(self._headers_buffer) + body
            self._headers_buffer = []
            self.wfile.write(data)

        def send_error(self, code, message=None, explain=None):  # noqa: ARG002
            """Status plus ``content-length: 0``, never HTML.

            ``BaseHTTPRequestHandler`` reaches this on its own for a malformed
            request line, an unsupported HTTP version, an over-long request
            line and an over-long header block, and its default emits a
            361-byte ``text/html`` body with ``Server``/``Date``/``Connection``
            headers that appear on no other route. That would break the
            byte-level header contract in a place no status-code assertion can
            see.
            """
            self.close_connection = True
            try:
                self.send_response_only(code)
                self.send_header("date", self.date_time_string())
                self.send_header("content-length", "0")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        # --- body ----------------------------------------------------------

        def _read_body(self) -> bytes:
            # Framing was validated at dispatch, so content-length is present,
            # numeric and within the cap by the time anything reads a body.
            raw_length = self.headers.get("content-length")
            if not raw_length:
                return b""
            self._until(self.timeout, self.seconds_per_body_byte)
            return self.rfile.read(int(raw_length))

        def _drain_body(self, seconds: float | None = None) -> None:
            """Discard an unread body so the NEXT request on this connection parses.

            A route whose parameters ride the query string never reads its
            body, so a body sent with it goes unread.
            Node discards them harmlessly; an HTTP/1.1 handler that leaves
            content-length bytes in the buffer mis-parses the next request, and
            the symptom is intermittent garbage under the client's parallel
            component fetches rather than a clean failure.
            """
            raw_length = self.headers.get("content-length")
            if not raw_length:
                return
            try:
                remaining = int(raw_length)
            except ValueError:
                self.close_connection = True
                return
            if remaining < 0 or remaining > MAX_REQUEST_BODY_BYTES:
                self.close_connection = True
                return
            self._until(self.timeout if seconds is None else seconds, self.seconds_per_body_byte)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 64 * 1024))
                if not chunk:
                    self.close_connection = True
                    return
                remaining -= len(chunk)

        def _linger(self) -> None:
            """Read the rest of a body before a closing connection closes.

            A socket closed with bytes unread is reset, not closed, and a reset
            takes the answer just sent with it: the client of a route that
            refused a body unread (a 413) loses the 413 -- on Windows even for
            a small body, and anywhere once the body is big enough that the
            client is still writing it. So what is left is read first, for as
            long as the client keeps sending at a body's least rate, and a client
            that stops is let go after ``LINGER_SECONDS``: it is closing either way.
            """
            try:
                self.connection.settimeout(LINGER_SECONDS)
                self._drain_body(LINGER_SECONDS)
            except OSError:  # a client that stopped sending (a timeout) or went away
                self.close_connection = True

        # --- dispatch ------------------------------------------------------

        def _raw_target(self) -> str:
            """The request target as it arrived on the wire.

            NOT ``self.path``: ``parse_request`` collapses a leading ``//`` to
            ``/`` (a 3.11 open-redirect fix for SimpleHTTPRequestHandler), which
            turns ``//evil.example/api/server`` into a path segment instead of
            an authority Node would discard. Routing on it would answer the SPA
            where Node answers the API.
            """
            try:
                parts = self.raw_requestline.decode("iso-8859-1").rstrip("\r\n").split()
            except (AttributeError, UnicodeDecodeError):
                return self.path
            return parts[1] if len(parts) >= 2 else self.path

        def _validate_body_framing(self, response) -> bool:
            """Refuse a body we cannot frame, BEFORE routing.

            Doing this at dispatch rather than inside a body reader makes the
            guarantee route-independent: a route that never reads its body
            still cannot leave unframed bytes in the buffer for the next
            request on this connection.
            """
            transfer_encoding = (self.headers.get("transfer-encoding") or "").lower()
            if "chunked" in transfer_encoding:
                # The stdlib decodes no chunked framing at all: content-length
                # is None and rfile sits on the chunk header. Refuse rather
                # than hand a route a mangled body.
                response.send_json(400, {"ok": False, "error": "chunked request bodies are not supported"})
                self.close_connection = True
                return False
            raw_length = self.headers.get("content-length")
            if raw_length:
                try:
                    length = int(raw_length)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_REQUEST_BODY_BYTES:
                    # Answer FIRST, then close. Node's req.destroy() races the
                    # 400 and the client usually never sees it.
                    response.send_json(400, {"ok": False, "error": "request body too large"})
                    self.close_connection = True
                    return False
            return True

        def _dispatch(self) -> None:
            target = url_norm.target_from_request_line(self._raw_target())
            request = Request(
                raw_method=self.command,
                path=url_norm.request_pathname(target),
                query=url_norm.request_query(target),
                headers=self.headers,
                read_body=self._read_body,
            )
            response = Response(self, head_only=request.is_head)
            if not self._validate_body_framing(response):
                return
            try:
                app.handle(request, response)
            except Exception:  # noqa: BLE001 - a handler fault must not kill the connection silently
                if not response.written:
                    response.send_json(500, {"ok": False, "error": "Internal server error"})
                self.close_connection = True
                raise
            finally:
                if not request.body_was_read:
                    if self.close_connection:
                        self._linger()
                    else:
                        self._drain_body()

        def do_GET(self):  # noqa: N802
            self._dispatch()

        def do_HEAD(self):  # noqa: N802
            self._dispatch()

        def do_DELETE(self):
            self._dispatch()

        def do_PUT(self):  # noqa: N802
            self._dispatch()

        def do_PATCH(self):  # noqa: N802
            self._dispatch()

        def do_POST(self):  # noqa: N802
            self._dispatch()

        def handle_one_request(self):
            # Every method a route never takes answers 405 instead of
            # hanging. The Node server dropped handle()'s false return on the
            # floor, so OPTIONS/PUT/DELETE/PATCH stalled until Node's 300s
            # requestTimeout — unpinned, unused by any client, and a trivial
            # connection-exhaustion vector against an unbounded threading
            # server. This is the ONE deliberate behaviour change in the port.
            try:
                self._until(self.timeout)  # the request's line and headers, all of them
                self.raw_requestline = self.rfile.readline(65537)
                if len(self.raw_requestline) > 65536:
                    self.requestline = ""
                    self.request_version = ""
                    self.command = ""
                    self.send_error(414)
                    return
                if not self.raw_requestline:
                    self.close_connection = True
                    return
                if not self.parse_request():
                    return
                if self.command not in _ALLOWED_METHODS:
                    if "chunked" in (self.headers.get("transfer-encoding") or "").lower():
                        # Nothing here can frame a chunked body, so the only
                        # safe answer is to stop reusing the connection.
                        self.close_connection = True
                    else:
                        self._drain_body()
                    Response(self).send_empty(405, [("allow", ", ".join(_ALLOWED_METHODS))])
                    self.wfile.flush()
                    return
                method = getattr(self, f"do_{self.command}", None)
                if method is None:
                    self.send_error(501)
                    return
                method()
                self.wfile.flush()
            except socket.timeout:
                self.close_connection = True
            except ConnectionError:
                self.close_connection = True

    return CadRequestHandler


def serve(app, host: str, port: int) -> CadHTTPServer:
    """Bind and return the server. Requests are only accepted by serve_forever.

    Binding in the constructor and only then attaching the app reproduces the
    Node launcher's guarantee that the handler is in place in the same tick as
    the successful bind, so ``serverInfo().port`` always names the port the
    process actually took.
    """
    return CadHTTPServer((host, port), make_handler_class(app), app)
