"""What a peer without the engine's token can make the listener spend: a request's line and headers
come in within REQUEST_TIMEOUT_SECONDS, all of them, and its body within that and the time its bytes
take at MIN_BODY_BYTES_PER_SECOND, however it is trickled; at most MAX_CONNECTIONS are served at once
(one more is closed as it is accepted), a burst of connections up to that waits to be accepted, none
dropped or reset (ACCEPT_BACKLOG), and a request refused at the Host or token gate neither keeps
the engine from retiring nor counts as an active client."""

from __future__ import annotations

import math
import socket
import threading
import time
import types
import unittest
from unittest import mock

from cad._viewer import handler as handler_module

from .test_http_layer import ServerFixture


def closed(sock: socket.socket, within: float) -> bool:
    """Whether the server closes ``sock`` within ``within`` seconds."""
    sock.settimeout(within)
    try:
        return sock.recv(65536) == b""
    except socket.timeout:
        return False
    except (ConnectionResetError, ConnectionAbortedError):  # Windows says a close either way
        return True


def trickled(sock: socket.socket, data: bytes, every: float) -> float:
    """``data`` sent a byte at a time, one each ``every`` seconds while the server keeps the connection open: the
    seconds from the first byte until the server closed it, ``inf`` where it never did."""
    started = time.monotonic()
    for byte in data:
        try:
            sock.sendall(bytes([byte]))
        except OSError:  # the server reset it
            return time.monotonic() - started
        if closed(sock, every):
            return time.monotonic() - started
    return math.inf


def until(condition, within: float = 10.0) -> bool:
    """Whether ``condition()`` comes true within ``within`` seconds (polled; a condition, not a sleep)."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


class ListenerBoundsTest(unittest.TestCase):
    def fixture(self) -> ServerFixture:
        fixture = ServerFixture()
        self.addCleanup(fixture.close)
        return fixture

    def test_a_connection_that_stops_sending_is_closed_after_the_read_timeout(self) -> None:
        with mock.patch.object(handler_module, "REQUEST_TIMEOUT_SECONDS", 0.5):
            fixture = self.fixture()
        sock = socket.create_connection(("127.0.0.1", fixture.port), timeout=10)
        self.addCleanup(sock.close)
        sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n")  # headers never finished
        started = time.monotonic()
        self.assertTrue(closed(sock, 10), "the half-sent request was let go")
        self.assertLess(time.monotonic() - started, 10)

    def test_a_request_trickled_a_byte_at_a_time_is_closed_when_its_time_is_up(self) -> None:
        # Each byte comes well inside the wait for one read: only a bound on the whole request ends it.
        with mock.patch.object(handler_module, "REQUEST_TIMEOUT_SECONDS", 1.0):
            fixture = self.fixture()
        sock = socket.create_connection(("127.0.0.1", fixture.port), timeout=10)
        self.addCleanup(sock.close)
        took = trickled(sock, b"GET /api/server HTTP/1.1\r\nHost: localhost\r\n\r\n", every=0.25)
        self.assertLess(took, 5, "a request trickled in held its connection past its time")

    def test_a_body_trickled_a_byte_at_a_time_is_closed_when_its_time_is_up(self) -> None:
        # A body its route never reads is read after the answer, so the next request on the connection parses
        # (``_drain_body``): that read is bounded as a route's own is.
        with mock.patch.object(handler_module, "REQUEST_TIMEOUT_SECONDS", 1.0):
            fixture = self.fixture()
        sock = socket.create_connection(("127.0.0.1", fixture.port), timeout=10)
        self.addCleanup(sock.close)
        sock.sendall(b"GET /assets/app.js HTTP/1.1\r\nHost: localhost\r\nContent-Length: 40\r\n\r\n")
        answer = b""
        while b"export const x = 1;\n" not in answer:
            chunk = sock.recv(65536)
            self.assertTrue(chunk, "the request was answered")
            answer += chunk
        self.assertLess(trickled(sock, b"x" * 40, every=0.25), 5, "a body trickled in held its connection past its time")

    def test_connections_past_the_cap_are_closed_as_they_are_accepted(self) -> None:
        with mock.patch.object(handler_module, "MAX_CONNECTIONS", 2):
            fixture = self.fixture()
        held = [socket.create_connection(("127.0.0.1", fixture.port), timeout=10) for _ in range(2)]
        for sock in held:
            self.addCleanup(sock.close)
            sock.sendall(b"GET / HTTP/1.1\r\n")  # each holds a slot
        self.assertTrue(until(lambda: fixture.server._slots._value == 0), "both connections hold a slot")
        third = socket.create_connection(("127.0.0.1", fixture.port), timeout=10)
        self.addCleanup(third.close)
        self.assertTrue(closed(third, 5), "a connection past the cap is closed at once")
        for sock in held:
            sock.close()
        self.assertTrue(until(lambda: fixture.server._slots._value == 2), "slots come back as connections end")
        status, _headers, _body = fixture.request("GET", "/api/server", headers={"Host": "localhost"})
        self.assertEqual(status, 200)


    def test_a_burst_of_connections_waits_to_be_accepted_and_every_one_is_answered(self) -> None:
        # A page asks for an assembly's parts on several connections at once, and several pages and views do so
        # together, while the process is busy serving the ones before. Past the listening socket's backlog the
        # system drops a connection's first packet: its client connects only when it sends again, a second
        # later (then three), or is reset. So the backlog is as large as the most served at once.
        self.assertGreaterEqual(handler_module.CadHTTPServer.request_queue_size, handler_module.MAX_CONNECTIONS)
        fixture = self.fixture()
        accepting = threading.Event()
        accept = fixture.server.get_request

        def held():  # the accept loop busy: nothing is accepted until the whole burst has arrived
            accepting.wait(30)
            return accept()

        fixture.server.get_request = held
        self.addCleanup(accepting.set)
        burst = 64  # under the least a system caps a backlog at (macOS: 128)
        connected: list[socket.socket] = []
        refused: list[BaseException] = []
        lock = threading.Lock()

        def connect() -> None:
            try:
                # Two seconds: more than a connection taken at once needs, less than one whose first packet was
                # dropped and sent again needs where every place before it is still waiting.
                sock = socket.create_connection(("127.0.0.1", fixture.port), timeout=2)
            except OSError as error:
                with lock:
                    refused.append(error)
                return
            with lock:
                connected.append(sock)

        threads = [threading.Thread(target=connect) for _ in range(burst)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        for sock in connected:
            self.addCleanup(sock.close)
        self.assertEqual((len(connected), refused), (burst, []), "every connection of the burst waits to be accepted")
        for sock in connected:
            sock.sendall(b"GET /assets/app.js HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        accepting.set()
        for sock in connected:
            sock.settimeout(30)
            answer = b""
            while True:
                chunk = sock.recv(65536)  # a reset raises here
                if not chunk:
                    break
                answer += chunk
            self.assertTrue(answer.startswith(b"HTTP/1.1 200") and answer.endswith(b"export const x = 1;\n"), answer[:80])


class GateOrderTest(unittest.TestCase):
    """EngineApp counts a request as use only once it has passed the gates."""

    def engine(self):
        from cad._viewer import app as engine_app

        server = types.SimpleNamespace(port=4242, touch=mock.Mock(), url="http://127.0.0.1:4242")
        with mock.patch("cad._telemetry.recorder.Recorder"):
            app = engine_app.EngineApp(server, "127.0.0.1")
        return app, server

    def request(self, *, host="127.0.0.1:4242", token=""):
        headers = {"host": host, "authorization": f"Bearer {token}" if token else ""}
        return types.SimpleNamespace(header=lambda name, default="": headers.get(name, default), query={},
                                     path="/api/server", method="GET")

    def test_a_refused_request_neither_touches_the_engine_nor_counts_as_active(self) -> None:
        app, server = self.engine()
        seen = []
        response = types.SimpleNamespace(send_json=lambda status, body: seen.append((status, app.active_requests)),
                                         send_bytes=lambda status, *rest: seen.append((status, app.active_requests)))
        app.handle(self.request(host="evil.example"), response)
        app.handle(self.request(token="guessed"), response)
        self.assertEqual([status for status, _active in seen], [403, 403])
        self.assertEqual([active for _status, active in seen], [0, 0])
        server.touch.assert_not_called()
        with mock.patch.object(app, "default_app") as default:
            default.return_value.handle.side_effect = lambda request, response: seen.append(("served", app.active_requests))
            app.handle(self.request(token=app.token), response)
        self.assertEqual(seen[-1], ("served", 1))
        self.assertEqual(app.active_requests, 0)
        self.assertGreaterEqual(server.touch.call_count, 1)

    def test_a_documents_page_load_starts_nothing_in_the_engine(self) -> None:
        # A page reads its document's bytes itself, a STEP's as an .xbf's: loading it starts no kernel process (a
        # model built in an environment of its own leaves the CAD kernel's unmade, which a page never waits on).
        from cad._state import places
        from cad._engine import readers

        app, server = self.engine()
        ident = "31eaed41-89d6-5b23-ada5-2f249f1ebb9d"
        request = types.SimpleNamespace(header=lambda name, default="": {"host": "127.0.0.1:4242"}.get(name, default),
                                        query={"token": app.token}, path=f"/{ident}", method="GET")
        served = []
        with mock.patch.object(app, "default_app") as default, \
                mock.patch.object(places, "kernel", side_effect=AssertionError("a page waited on the kernel environment")), \
                mock.patch.object(readers, "reach", side_effect=AssertionError("a page started a document's reader")):
            default.return_value.handle.side_effect = lambda _request, _response: served.append(True)
            for path in ("/models/part.step", "/models/part.xbf"):
                server.file_of = lambda _ident, path=path: path
                app.handle(request, types.SimpleNamespace(also=()))
        self.assertEqual(len(served), 2, "each page served, and no kernel process started for it")


if __name__ == "__main__":
    unittest.main()
