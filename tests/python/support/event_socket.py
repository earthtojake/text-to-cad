"""A WebSocket client written from RFC 6455 on a raw socket, and the viewer's event socket (``GET /api/events``) read
through it: its handshake, its frames as they come, and its batches' events one by one, each awaited."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time

# How long any one awaited condition may take before the test fails: far more than the watcher's half-second look.
PATIENCE = 20.0
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TEXT, BINARY, CLOSE, PING, PONG = 0x1, 0x2, 0x8, 0x9, 0xA


class Socket:
    """A WebSocket on a raw socket, as the RFC's client opens and speaks it: the opening handshake (``status`` and
    ``headers`` of its answer; ``accepted`` where it switched protocols with the accept key the RFC computes), then
    masked frames out and the server's frames in. ``handshake`` names headers to send in place of the RFC's own."""

    def __init__(self, port: int, target: str = "/api/events", headers: dict[str, str] | None = None,
                 handshake: dict[str, str] | None = None, method: str = "GET") -> None:
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=PATIENCE)
        self.key = base64.b64encode(os.urandom(16)).decode()
        sent = {"Host": f"127.0.0.1:{port}", "Upgrade": "websocket", "Connection": "Upgrade",
                "Sec-WebSocket-Key": self.key, "Sec-WebSocket-Version": "13", **(handshake or {}), **(headers or {})}
        lines = "".join(f"{name}: {value}\r\n" for name, value in sent.items() if value is not None)
        self.socket.sendall(f"{method} {target} HTTP/1.1\r\n{lines}\r\n".encode())
        self.buffer = b""
        while b"\r\n\r\n" not in self.buffer:
            self._more()
        head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        self.status = lines[0]
        self.headers = [tuple(part.strip() for part in line.split(":", 1)) for line in lines[1:]]
        named = {name.lower(): value for name, value in self.headers}
        expected = base64.b64encode(hashlib.sha1((self.key + GUID).encode()).digest()).decode()
        self.accepted = self.status.startswith("HTTP/1.1 101") and named.get("sec-websocket-accept") == expected
        if not self.status.startswith("HTTP/1.1 101"):
            length = int(named.get("content-length", "0"))
            while len(self.buffer) < length:
                self._more()
            self.body = json.loads(self.buffer[:length] or b"null")
        self.pending: list[tuple[str, dict]] = []
        self.closed: tuple[int, str] | None = None
        self.pings = 0
        self.cursor: str | None = None

    def _more(self, deadline: float | None = None) -> None:
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise AssertionError("the socket said no such thing in time")
            self.socket.settimeout(left)
        try:
            chunk = self.socket.recv(65536)
        except TimeoutError:
            raise AssertionError("the socket said no such thing in time") from None
        if not chunk:
            raise EOFError("the connection ended")
        self.buffer += chunk

    def _take(self, count: int, deadline: float) -> bytes:
        while len(self.buffer) < count:
            self._more(deadline)
        taken, self.buffer = self.buffer[:count], self.buffer[count:]
        return taken

    def frame(self, opcode: int, payload: bytes = b"", *, final: bool = True, masked: bool = True, rsv: int = 0) -> None:
        """One frame, as a client sends it: masked, unless told otherwise."""
        length = len(payload)
        first = (0x80 if final else 0) | rsv | opcode
        if length < 126:
            head = struct.pack("!BB", first, (0x80 if masked else 0) | length)
        elif length < 1 << 16:
            head = struct.pack("!BBH", first, (0x80 if masked else 0) | 126, length)
        else:
            head = struct.pack("!BBQ", first, (0x80 if masked else 0) | 127, length)
        if masked:
            mask = os.urandom(4)
            payload = mask + bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.socket.sendall(head + payload)

    def send(self, message) -> None:
        """A message: JSON text of ``message``, or text as it is."""
        self.frame(TEXT, (message if isinstance(message, str) else json.dumps(message)).encode())

    def receive(self, deadline: float | None = None) -> tuple[int, bytes]:
        """The server's next frame, whole: ``(opcode, payload)``. The server's frames are never masked."""
        deadline = time.monotonic() + PATIENCE if deadline is None else deadline
        first, second = self._take(2, deadline)
        assert not second & 0x80, "a server's frame is never masked"
        assert first & 0x80, "the server sends each message in one frame"
        length = second & 0x7F
        if length == 126:
            (length,) = struct.unpack("!H", self._take(2, deadline))
        elif length == 127:
            (length,) = struct.unpack("!Q", self._take(8, deadline))
        return first & 0x0F, self._take(length, deadline)

    def batch(self, deadline: float | None = None) -> dict:
        """The next batch the server sends, a ping answered and counted on the way; ``EOFError`` once it closed."""
        while True:
            opcode, payload = self.receive(deadline)
            if opcode == PING:
                self.pings += 1
                self.frame(PONG, payload)
                continue
            if opcode == CLOSE:
                self.closed = (struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1005,
                               payload[2:].decode("utf-8"))
                raise EOFError(f"the server closed the socket: {self.closed}")
            assert opcode == TEXT, opcode
            return json.loads(payload)

    # --- the event socket's events, one at a time, as the batches carry them ---

    def watch(self, docs=(), homes=(), cursor=None) -> None:
        self.send({"watch": {"documents": list(docs), "places": list(homes)}, "cursor": cursor})

    def next(self, deadline: float | None = None) -> tuple[str, dict]:
        """The next event, ``(name, data)``, of the batches as they come (a refused name is ``("refused", item)``,
        after its batch's first event), awaited ``PATIENCE`` seconds at most (or until ``deadline``)."""
        while not self.pending:
            batch = self.batch(deadline)
            self.cursor = batch["cursor"]
            events = [(event["event"], event["data"]) for event in batch["events"]]
            events[1:1] = [("refused", item) for item in batch.get("refused", [])]
            self.pending += events
        return self.pending.pop(0)

    def until(self, wanted, patience: float = PATIENCE) -> tuple[str, dict]:
        """The first event ``wanted(name, data)`` holds of, awaited ``patience`` seconds at most."""
        deadline = time.monotonic() + patience
        while True:
            name, data = self.next(deadline)
            if wanted(name, data):
                return name, data

    def ended(self) -> bool:
        """Whether the server closed the socket (its close, or the connection's end), whatever came before it."""
        try:
            while True:
                self.batch()
        except EOFError:
            return True

    def close(self) -> None:
        self.socket.close()
