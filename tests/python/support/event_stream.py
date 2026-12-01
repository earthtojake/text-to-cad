"""A live engine's application on a port of a test's own, and its event stream read on a raw socket: what the tests of
the event stream and of the home read and await (``cad_server.viewer.watcher``)."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

from cad.engine.serve import Server as EngineServer
from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import CadApp

# How long any one awaited condition may take before the test fails: far more than the watcher's half-second look.
PATIENCE = 20.0


class Events:
    """An event stream read on a raw socket: its head, then its events one by one, each awaited."""

    def __init__(self, port: int, target: str, method: str = "GET", headers: dict[str, str] | None = None) -> None:
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=PATIENCE)
        lines = "".join(f"{name}: {value}\r\n" for name, value in (headers or {}).items())
        self.socket.sendall(f"{method} {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{lines}\r\n".encode())
        self.buffer = b""
        while b"\r\n\r\n" not in self.buffer:
            self._more()
        head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        self.status = lines[0]
        self.headers = [tuple(part.strip() for part in line.split(":", 1)) for line in lines[1:]]
        self.comments = 0

    def _more(self, deadline: float | None = None) -> bool:
        """More of the stream read; with ``deadline`` (``time.monotonic``), a failure once it has passed with none."""
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise AssertionError("the stream said no such event in time")
            self.socket.settimeout(left)
        try:
            chunk = self.socket.recv(65536)
        except TimeoutError:
            raise AssertionError("the stream said no such event in time") from None
        self.buffer += chunk
        if not chunk:
            raise EOFError("the stream ended")
        return True

    def next(self, deadline: float | None = None) -> tuple[str, dict]:
        """The next event, ``(name, data)``, awaited ``PATIENCE`` seconds at most (or until ``deadline``); a comment
        between is counted."""
        deadline = time.monotonic() + PATIENCE if deadline is None else deadline
        while True:
            while b"\n\n" not in self.buffer:
                self._more(deadline)
            block, self.buffer = self.buffer.split(b"\n\n", 1)
            lines = block.decode("utf-8").split("\n")
            if all(line.startswith(":") for line in lines):
                self.comments += 1
                continue
            fields = dict(line.split(": ", 1) for line in lines)
            return fields["event"], json.loads(fields["data"])

    def until(self, wanted, patience: float = PATIENCE) -> tuple[str, dict]:
        """The first event ``wanted(name, data)`` holds of, awaited ``patience`` seconds at most: other events and the
        stream's comments do not keep a test waiting for one that never comes."""
        deadline = time.monotonic() + patience
        while True:
            name, data = self.next(deadline)
            if wanted(name, data):
                return name, data

    def ended(self) -> bool:
        """Whether the server closed the stream: the socket reads its end (any events before it are read past)."""
        self.socket.settimeout(PATIENCE)
        try:
            while self._more():
                pass
        except EOFError:
            return True
        return False

    def close(self) -> None:
        self.socket.close()


class EngineFixture:
    """The engine's application over an engine's server held in process, served on a port of this test's own, in a
    folder of its own with its own engine folder, state and cache."""

    def __init__(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp()))
        self._saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_ENGINE_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = str(self.base / folder)
        self.engine = EngineServer(mesh_mode="inline")
        self.app = CadApp(self.engine, host="127.0.0.1", port=0, start=str(self.base))
        self.app.page = True  # the browser page's application
        self.http = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self._looks: threading.Condition | None = None

    def close(self) -> None:
        self.engine.stop()
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=5)
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, method: str, target: str, body: dict | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE)
        try:
            data = json.dumps(body).encode() if body is not None else None
            # The page's header on every request: what a change (a POST, a PUT, a DELETE) carries.
            headers = {"x-cad-viewer": "1", **({"content-type": "application/json"} if body is not None else {})}
            connection.request(method, target, body=data, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"null")
        finally:
            connection.close()

    def document(self, name: str, data: bytes) -> tuple[Path, dict]:
        """A file of this test's, read as its page reads it first."""
        path = self.base / name
        path.write_bytes(data)
        status, read = self.request("GET", f"/api/documents?path={quote(str(path))}")
        assert status == 200, read
        return path, read

    def events(self, *, docs=(), homes=(), exports=(), method: str = "GET") -> Events:
        query = "&".join([*(f"doc={ident}" for ident in docs), *(f"home={place}" for place in homes),
                          *(f"export={job}" for job in exports)])
        stream = Events(self.port, f"/api/events?{query}", method)
        return stream

    def settled(self, condition) -> None:
        """Await ``condition()`` of the watcher, which it notifies of each change it makes."""
        watcher = self.app.watcher
        with watcher.published:
            assert watcher.published.wait_for(condition, PATIENCE), "the watcher never got there"

    def looked(self, condition) -> None:
        """Await ``condition()`` of the watcher as of a look it made, a change or none: asked again after each look
        it takes in (this test's own notice of one, which the watcher gives nobody)."""
        watcher = self.app.watcher
        if self._looks is None:
            self._looks = threading.Condition()
            taken = watcher._apply

            def apply(looked) -> None:
                taken(looked)
                with self._looks:
                    self._looks.notify_all()

            watcher._apply = apply
        with self._looks:
            assert self._looks.wait_for(condition, PATIENCE), "the watcher never looked that far"
