"""A WebSocket (RFC 6455) on the standard library: the opening handshake a route answers, and the frames of the
connection it took over from the HTTP handler. The event socket's carrier (``GET /api/events``, ``http_app``).

What is spoken and no more: version 13, no subprotocol and no extension (a browser's offer of compression is not
taken, so no frame is compressed), text messages each way, a client's binary message refused, ping and pong, and the
close handshake. A client's frames are masked, as the RFC requires (an unmasked one ends the connection, 1002); the
server's never are, and it sends each message whole, in one frame. A message is at most ``MAX_MESSAGE_BYTES``,
fragments together (1009 past it); a control frame at most 125 bytes and never fragmented (1002); a text message is
UTF-8 (1007 where it is not).

A connection is one handler thread's, as every request of the viewer service is (``handler``): nothing it does takes
a lock another connection waits on. Each write is bounded by the socket's own timeout (the handler's), so a peer that
stops reading ends its own connection and nothing else; once a frame has begun, the rest of it must come within
``FRAME_SECONDS``.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import selectors
import socket
import struct
import time

__all__ = ["Closed", "MAX_MESSAGE_BYTES", "WebSocket", "accept_key", "asks_upgrade", "handshake_refusal"]

# The RFC's own constant, joined to a client's key to make the answer's ``Sec-WebSocket-Accept``.
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
VERSION = "13"
# The most a client's message may hold, its fragments together: far more than a watch of thousands of documents.
MAX_MESSAGE_BYTES = 1024 * 1024
# How long the rest of a frame may take once its first byte came.
FRAME_SECONDS = 10.0
# How long, once this side has sent its close, the peer's is waited for.
CLOSE_SECONDS = 1.0
# A close's status codes (RFC 6455, 7.4.1).
NORMAL, GOING_AWAY, PROTOCOL_ERROR, UNSUPPORTED, NO_STATUS, ABNORMAL, NOT_TEXT, POLICY, TOO_BIG = (
    1000, 1001, 1002, 1003, 1005, 1006, 1007, 1008, 1009)

_CONTINUATION, _TEXT, _BINARY, _CLOSE, _PING, _PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class Closed(Exception):
    """The connection ended: by the peer's close (its ``code``), by its going (``ABNORMAL``), or by this side for a
    frame it could not take (the code it closed with)."""

    def __init__(self, code: int, reason: str = "") -> None:
        super().__init__(f"{code} {reason}".strip())
        self.code, self.reason = code, reason


def _tokens(value: str) -> set[str]:
    return {token.strip().lower() for token in (value or "").split(",") if token.strip()}


def asks_upgrade(request) -> bool:
    """Whether ``request`` asks to become a WebSocket (``Upgrade: websocket``, ``Connection: upgrade``)."""
    return "websocket" in _tokens(request.header("upgrade")) and "upgrade" in _tokens(request.header("connection"))


def handshake_refusal(request) -> tuple[int, str, list[tuple[str, str]]] | None:
    """Why an upgrade ``request`` cannot be answered as the RFC's opening handshake, as ``(status, error, headers)``:
    a method other than GET, a version other than 13 (426, naming the one spoken), a key that is not 16 bytes in
    base64; None for one that can."""
    if request.raw_method != "GET":
        return 400, f"a WebSocket opens with GET, not {request.raw_method}", []
    if request.header("sec-websocket-version").strip() != VERSION:
        return 426, f"this viewer speaks WebSocket version {VERSION}", [("sec-websocket-version", VERSION)]
    try:
        key = base64.b64decode(request.header("sec-websocket-key").strip(), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 16:
        return 400, "Sec-WebSocket-Key is not 16 bytes in base64", []
    return None


def accept_key(key: str) -> str:
    """The ``Sec-WebSocket-Accept`` that answers a client's ``Sec-WebSocket-Key``."""
    return base64.b64encode(hashlib.sha1((key.strip() + _GUID).encode("ascii")).digest()).decode("ascii")


def _frame(opcode: int, payload: bytes) -> bytes:
    """One whole, unmasked frame: the server's."""
    length = len(payload)
    if length < 126:
        head = struct.pack("!BB", 0x80 | opcode, length)
    elif length < 1 << 16:
        head = struct.pack("!BBH", 0x80 | opcode, 126, length)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, length)
    return head + payload


class WebSocket:
    """One connection's frames, both ways, after the opening handshake: ``connection`` the socket, ``early`` what the
    HTTP handler had read of it past the request's head (none, from a client that waits for the handshake's answer, as
    the RFC says it must). ``stands``, where given, is asked before each send: once it says no, the connection is
    closed (``POLICY``) and nothing more is sent. Sends and receives are one thread's."""

    def __init__(self, connection: socket.socket, early: bytes = b"", stands=None) -> None:
        self._connection = connection
        self._buffer = bytearray(early)
        self._stands = stands
        self._message = bytearray()
        self._fragmented: int | None = None
        self.gone = False
        self._closing = False
        # When the peer last sent anything at all, by ``time.monotonic``.
        self.heard = time.monotonic()

    # --- sending ------------------------------------------------------------------------------------

    def _write(self, data: bytes) -> bool:
        if self.gone:
            return False
        try:
            self._connection.sendall(data)
        except OSError:  # a reset or a broken pipe, or a peer that stopped reading for the socket's whole timeout
            self.gone = True
            return False
        return True

    def standing(self) -> bool:
        """Whether the credential the connection was opened with still stands; once it does not, the connection is
        closed (``POLICY``)."""
        if self.gone:
            return False
        if self._stands is None or self._stands():
            return True
        self.close(POLICY, "the credential this socket was opened with was replaced")
        return False

    def send(self, text: str) -> bool:
        """One text message, whole; whether the connection still stands."""
        return not self.gone and self.standing() and self._write(_frame(_TEXT, text.encode("utf-8")))

    def ping(self, data: bytes = b"") -> bool:
        """A ping, which the peer answers with a pong (a browser does by itself): it keeps a connection a proxy holds
        from looking idle. Whether the connection still stands."""
        return not self.gone and self.standing() and self._write(_frame(_PING, data[:125]))

    def close(self, code: int = NORMAL, reason: str = "", *, answering: bool = False) -> None:
        """Send a close (once), and write nothing after it. Where this side closes first (not ``answering`` the
        peer's), what the peer still sends is read and dropped until its close comes, it goes or ``CLOSE_SECONDS``
        pass: a connection ended with bytes unread is reset, and a reset can take the close with it. The connection
        itself is the handler's to end."""
        if self.gone or self._closing:
            return
        self._closing = True
        payload = struct.pack("!H", code) + reason.encode("utf-8")[:123] if code not in (NO_STATUS, ABNORMAL) else b""
        sent = self._write(_frame(_CLOSE, payload))
        self.gone = True
        if sent and not answering:
            self._drain(time.monotonic() + CLOSE_SECONDS)

    def _drain(self, deadline: float) -> None:
        while True:
            size = _frame_size(self._buffer)
            while size is not None and len(self._buffer) >= size[1]:
                if size[0] == _CLOSE:
                    return
                del self._buffer[:size[1]]
                size = _frame_size(self._buffer)
            if not self._readable(deadline - time.monotonic()):
                return
            try:
                chunk = self._connection.recv(65536)
            except OSError:
                return
            if not chunk:
                return
            self._buffer += chunk

    # --- receiving ----------------------------------------------------------------------------------

    def _readable(self, timeout: float) -> bool:
        """Whether the socket has bytes (or its end) within ``timeout`` seconds."""
        try:
            # ``selectors``, not ``select.select``: a socket numbered past 1023 is one select cannot name on POSIX.
            with selectors.DefaultSelector() as selector:
                selector.register(self._connection, selectors.EVENT_READ)
                return bool(selector.select(max(0.0, timeout)))
        except (OSError, ValueError):
            return True  # the next read says what became of it

    def _fill(self, deadline: float) -> None:
        """More bytes into the buffer, waiting until ``deadline`` at most: ``Closed`` once the peer is gone or the
        rest of a frame did not come in time."""
        if not self._readable(deadline - time.monotonic()):
            self.close(POLICY, "a frame did not come whole in time")
            raise Closed(POLICY, "a frame did not come whole in time")
        try:
            chunk = self._connection.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            chunk = b""
        if not chunk:
            self.gone = True
            raise Closed(ABNORMAL, "the peer went without a close")
        self.heard = time.monotonic()
        self._buffer += chunk

    def _take(self, count: int, deadline: float) -> bytes:
        while len(self._buffer) < count:
            self._fill(deadline)
        taken = bytes(self._buffer[:count])
        del self._buffer[:count]
        return taken

    def _fail(self, code: int, reason: str) -> Closed:
        self.close(code, reason)
        return Closed(code, reason)

    def receive(self, timeout: float) -> str | None:
        """The next whole text message, waiting ``timeout`` seconds at most for one to begin; None where none did.
        A ping is answered and a pong taken on the way. ``Closed`` once the connection has ended: the peer's close
        (answered with this side's), its going, or a frame this side refused, which it closed with the code that
        says why."""
        if self.gone:
            raise Closed(ABNORMAL, "the connection has ended")
        until = time.monotonic() + max(0.0, timeout)
        while True:
            if not self._buffer:
                if not self._readable(until - time.monotonic()):
                    return None
                self._fill(time.monotonic() + FRAME_SECONDS)
            deadline = time.monotonic() + FRAME_SECONDS
            first, second = self._take(2, deadline)
            final, opcode, masked, length = first & 0x80, first & 0x0F, second & 0x80, second & 0x7F
            if first & 0x70:
                raise self._fail(PROTOCOL_ERROR, "no extension was agreed")
            if not masked:
                raise self._fail(PROTOCOL_ERROR, "a client's frame is masked")
            if length == 126:
                (length,) = struct.unpack("!H", self._take(2, deadline))
            elif length == 127:
                (length,) = struct.unpack("!Q", self._take(8, deadline))
            control = opcode & 0x8
            if control and (length > 125 or not final):
                raise self._fail(PROTOCOL_ERROR, "a control frame is whole and at most 125 bytes")
            if not control and len(self._message) + length > MAX_MESSAGE_BYTES:
                raise self._fail(TOO_BIG, f"a message is at most {MAX_MESSAGE_BYTES} bytes")
            mask = self._take(4, deadline)
            data = _unmask(self._take(length, deadline), mask)
            if opcode == _PING:
                self._write(_frame(_PONG, data))
                continue
            if opcode == _PONG:
                continue
            if opcode == _CLOSE:
                code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else NO_STATUS
                self.close(code if code not in (NO_STATUS, ABNORMAL) else NORMAL, answering=True)
                raise Closed(code, data[2:].decode("utf-8", "replace"))
            if opcode == _BINARY or (opcode == _CONTINUATION and self._fragmented == _BINARY):
                raise self._fail(UNSUPPORTED, "the event socket takes text messages")
            if opcode == _TEXT:
                if self._fragmented is not None:
                    raise self._fail(PROTOCOL_ERROR, "a message began inside another")
                self._fragmented = _TEXT
            elif opcode == _CONTINUATION:
                if self._fragmented is None:
                    raise self._fail(PROTOCOL_ERROR, "a continuation of no message")
            else:
                raise self._fail(PROTOCOL_ERROR, f"no frame has opcode {opcode}")
            self._message += data
            if not final:
                continue
            whole, self._message, self._fragmented = bytes(self._message), bytearray(), None
            try:
                return whole.decode("utf-8")
            except UnicodeDecodeError:
                raise self._fail(NOT_TEXT, "a text message is UTF-8") from None


def _frame_size(buffer: bytearray) -> tuple[int, int] | None:
    """The opcode and whole length of the frame ``buffer`` begins with, as far as its head says; None until it holds
    the head."""
    if len(buffer) < 2:
        return None
    length, head = buffer[1] & 0x7F, 2
    if length == 126:
        if len(buffer) < 4:
            return None
        (length,), head = struct.unpack("!H", buffer[2:4]), 4
    elif length == 127:
        if len(buffer) < 10:
            return None
        (length,), head = struct.unpack("!Q", buffer[2:10]), 10
    return buffer[0] & 0x0F, head + (4 if buffer[1] & 0x80 else 0) + length


def _unmask(data: bytes, mask: bytes) -> bytes:
    """``data`` unmasked by ``mask``: as one integer, not a byte at a time."""
    repeated = (mask * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(repeated, "big")).to_bytes(len(data), "big")

