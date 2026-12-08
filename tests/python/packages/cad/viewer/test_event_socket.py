"""The event socket (``GET /api/events`` upgraded to a WebSocket: ``cad._viewer.websocket``, ``http_app``'s
``_event_socket``), on real sockets against a live server of this test's own: spoken by a client written here from
RFC 6455 (``tests/python/support/event_socket.py``) and by the ``websockets`` library's, which another project wrote
to the RFC. The handshake and its gates, the frames each way and the ones refused, the batches it answers (what a
watch names now, each change, what changed since a cursor), and how it ends: the page closing it, the viewer
stopping, the token replaced. One client that stops in the middle of a frame holds up no other."""

from __future__ import annotations

import json
import struct
import threading
import time
import unittest
from unittest import mock

from cad._viewer import handler as handler_module
from cad._viewer import http_app
from cad._viewer import websocket as websocket_module
from tests.python.support.event_socket import BINARY, CLOSE, PING, PONG, TEXT, PATIENCE, Socket
from tests.python.support.event_socket import EngineFixture


class TheHandshake(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_it_switches_protocols_with_the_rfcs_accept_key_and_takes_no_extension(self) -> None:
        socket = Socket(self.fixture.port, handshake={"Sec-WebSocket-Extensions": "permessage-deflate; client_max_window_bits"})
        self.addCleanup(socket.close)
        self.assertTrue(socket.accepted, socket.status)
        named = {name.lower() for name, _value in socket.headers}
        self.assertNotIn("sec-websocket-extensions", named, "no compression is agreed")
        self.assertNotIn("sec-websocket-protocol", named)
        self.assertFalse({name for name in named if name.startswith("access-control-")})
        socket.watch()
        self.assertEqual([name for name, _data in (socket.next(), socket.next())], ["engine", "settings"])

    def test_a_handshake_it_cannot_take_is_refused_with_why(self) -> None:
        cases = {"another version": ({"Sec-WebSocket-Version": "8"}, "GET", 426),
                 "a key of other than 16 bytes": ({"Sec-WebSocket-Key": "c2hvcnQ="}, "GET", 400),
                 "no key": ({"Sec-WebSocket-Key": None}, "GET", 400),
                 "another method": ({}, "POST", 403),  # every POST carries the guard header first
                 "another site's page": ({"Origin": "http://example.com"}, "GET", 403),
                 "another port's page": ({"Origin": f"http://127.0.0.1:{self.fixture.port + 1}"}, "GET", 403)}
        for case, (handshake, method, status) in cases.items():
            with self.subTest(case=case):
                socket = Socket(self.fixture.port, handshake=handshake, method=method)
                self.addCleanup(socket.close)
                self.assertEqual(int(socket.status.split()[1]), status, socket.status)
                self.assertFalse(socket.accepted)
                if status != 403 or method == "GET":
                    self.assertEqual(set(socket.body), {"error", "hint"})
                if status == 426:
                    self.assertIn(("sec-websocket-version", "13"), [(name.lower(), value) for name, value in socket.headers])
        socket = Socket(self.fixture.port, "/api/events?doc=x")
        self.addCleanup(socket.close)
        self.assertEqual(socket.status, "HTTP/1.1 400 Bad Request", "what it watches is in its messages")

    def test_its_own_page_opens_it_and_a_proxy_that_says_the_host_it_was_asked_as(self) -> None:
        port = self.fixture.port
        for origin, forwarded in ((f"http://127.0.0.1:{port}", None), (f"http://localhost:{port}", None),
                                  ("https://cad.example.org", "cad.example.org"),
                                  ("http://cad.example.org:8443", "cad.example.org:8443, proxy.internal")):
            with self.subTest(origin=origin):
                handshake = {"Origin": origin, **({"X-Forwarded-Host": forwarded} if forwarded else {})}
                if "localhost" in origin:
                    handshake["Host"] = f"localhost:{port}"
                socket = Socket(port, handshake=handshake)
                self.addCleanup(socket.close)
                self.assertTrue(socket.accepted, socket.status)
        socket = Socket(port, handshake={"Origin": "https://cad.example.org", "X-Forwarded-Host": "elsewhere.example.org"})
        self.addCleanup(socket.close)
        self.assertEqual(socket.status, "HTTP/1.1 403 Forbidden")

    def test_a_request_answered_in_process_has_no_connection_to_hand_over(self) -> None:
        from cad._viewer.response import Captured, Request, Response
        from email.message import Message

        headers = Message()
        for name, value in {"host": "127.0.0.1", "upgrade": "websocket", "connection": "Upgrade",
                            "sec-websocket-version": "13", "sec-websocket-key": "dGhlIHNhbXBsZSBub25jZQ=="}.items():
            headers[name] = value
        captured = Captured()
        request = Request(raw_method="GET", path="/api/events", query=_Query(), headers=headers, read_body=lambda: b"")
        self.fixture.app.handle(request, Response(captured))
        self.assertEqual(captured.status, 400)


class _Query(list):
    def get(self, name, default=None):
        return default

    def get_all(self, name):
        return []


class TheGates(unittest.TestCase):
    """The handshake behind the credential every route takes, before the router: the engine's HTTP application."""

    def setUp(self) -> None:
        from cad._viewer import app as engine_app

        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)
        with mock.patch("cad._telemetry.recorder.Recorder"):
            self.gate = engine_app.EngineApp(self.fixture.engine, "127.0.0.1")
        self.gate._default = self.fixture.app
        self.http = handler_module.serve(self.gate, "127.0.0.1", 0)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.port = self.http.server_address[1]
        self.link = engine_app.link_of(self.gate.token)

    def test_it_opens_with_a_credential_and_never_without_one(self) -> None:
        from cad._viewer import app as engine_app

        cookie = f"{self.gate.cookie}={engine_app.sign(self.gate.token, 'session', 60)}"
        for name, target, headers, status in (
                ("the link in its address", f"/api/events?token={self.link}", {}, 101),
                ("the token as a Bearer", "/api/events", {"Authorization": f"Bearer {self.gate.token}"}, 101),
                ("the session cookie, from its own page", "/api/events", {"Cookie": cookie, "Sec-Fetch-Site": "same-origin"}, 101),
                ("nothing", "/api/events", {}, 403),
                ("a token that is none", f"/api/events?token={'x' * 43}", {}, 403),
                ("the cookie, from another site", "/api/events", {"Cookie": cookie, "Sec-Fetch-Site": "cross-site"}, 403),
                ("a host that is no local name", f"/api/events?token={self.link}", {"Host": "attacker.example"}, 403)):
            with self.subTest(name):
                socket = Socket(self.port, target, handshake=headers)
                self.addCleanup(socket.close)
                self.assertEqual(int(socket.status.split()[1]), status, socket.status)

    def test_it_closes_once_the_token_it_was_opened_with_is_replaced_and_says_nothing_after(self) -> None:
        path, read = self.fixture.document("part.stl", b"solid a\nendsolid a\n")
        socket = Socket(self.port, handshake={"Authorization": f"Bearer {self.gate.token}"})
        self.addCleanup(socket.close)
        socket.watch(docs=[read["id"]])
        socket.until(lambda name, _data: name == "settings")
        self.gate.retoken("r" * 43)
        path.write_bytes(b"solid a\nendsolid a\n\n")
        with self.assertRaises(EOFError, msg="it closed, saying nothing of the change"):
            socket.until(lambda name, _data: name == "document")
        self.assertEqual(socket.closed[0], 1008)


class TheFrames(unittest.TestCase):
    """What a client may send, and what ends its connection: each refusal a close that says why."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def open(self) -> Socket:
        socket = Socket(self.fixture.port)
        self.addCleanup(socket.close)
        self.assertTrue(socket.accepted)
        return socket

    def closed_with(self, socket: Socket) -> int:
        self.assertTrue(socket.ended())
        return socket.closed[0]

    def test_a_ping_is_answered_with_its_pong_and_a_message_in_fragments_is_one(self) -> None:
        socket = self.open()
        socket.frame(PING, b"are you there")
        self.assertEqual(socket.receive(), (PONG, b"are you there"))
        message = json.dumps({"watch": {"documents": [], "places": ["recents"]}, "cursor": None}).encode()
        socket.frame(TEXT, message[:10], final=False)
        socket.frame(PING, b"between")  # a control frame between a message's fragments
        socket.frame(0x0, message[10:20], final=False)
        socket.frame(0x0, message[20:])
        self.assertEqual(socket.receive(), (PONG, b"between"))
        self.assertEqual([socket.next()[0] for _ in range(3)], ["engine", "home", "settings"])

    def test_a_close_is_answered_with_a_close(self) -> None:
        socket = self.open()
        socket.frame(CLOSE, struct.pack("!H", 1000) + b"bye")
        self.assertEqual(self.closed_with(socket), 1000)

    def test_each_frame_it_does_not_take_ends_the_connection_saying_why(self) -> None:
        cases = {"an unmasked frame": (lambda socket: socket.frame(TEXT, b"{}", masked=False), 1002),
                 "a binary message": (lambda socket: socket.frame(BINARY, b"\x00\x01"), 1003),
                 "text that is not UTF-8": (lambda socket: socket.frame(TEXT, b"\xff\xfe"), 1007),
                 # Refused by its head: the rest is never sent.
                 "a message past its size": (lambda socket: socket.socket.sendall(
                     struct.pack("!BBQ", 0x81, 0x80 | 127, websocket_module.MAX_MESSAGE_BYTES + 1) + b"mask"), 1009),
                 "a ping past 125 bytes": (lambda socket: socket.frame(PING, b"x" * 126), 1002),
                 "a fragmented ping": (lambda socket: socket.frame(PING, b"x", final=False), 1002),
                 "an extension's bit": (lambda socket: socket.frame(TEXT, b"{}", rsv=0x40), 1002),
                 "a continuation of nothing": (lambda socket: socket.frame(0x0, b"{}"), 1002)}
        for case, (send, code) in cases.items():
            with self.subTest(case=case):
                socket = self.open()
                send(socket)
                self.assertEqual(self.closed_with(socket), code)

    def test_a_frame_that_never_comes_whole_ends_its_own_connection_and_holds_up_no_other(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        stuck = self.open()
        stuck.watch(docs=[read["id"]])
        stuck.until(lambda name, _data: name == "settings")
        with mock.patch.object(websocket_module, "FRAME_SECONDS", 1.0):
            stuck.socket.sendall(b"\x81\xfe")  # a text frame's first two bytes, its length and the rest never sent
            other = self.open()
            began = time.monotonic()
            other.watch(docs=[read["id"]])
            self.assertEqual(other.until(lambda name, _data: name == "document")[1]["id"], read["id"])
            self.assertLess(time.monotonic() - began, PATIENCE / 2)
            other.send({"keepalive": True})
            self.assertEqual(other.batch(), {"events": [], "cursor": other.cursor})
        self.assertEqual(self.closed_with(stuck), 1008)


class TheBatches(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_a_watch_is_answered_with_what_each_is_now_then_each_change_as_it_comes(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        socket = Socket(self.fixture.port)
        self.addCleanup(socket.close)
        socket.watch(docs=[read["id"]], homes=["recents"])
        first = socket.batch()
        self.assertEqual(set(first), {"events", "cursor"})
        self.assertEqual([event["event"] for event in first["events"]], ["engine", "document", "home", "settings"])
        self.assertEqual(first["events"][1]["data"], {"id": read["id"], "version": read["version"], "files": read["files"]})
        path.write_bytes(b"ISO-10303-21; saved again")
        moved = socket.batch()
        self.assertEqual([event["event"] for event in moved["events"]], ["document"])
        self.assertNotEqual(moved["cursor"], first["cursor"])
        self.assertEqual(moved["events"][0]["data"]["version"], self.fixture.request("GET", f"/api/documents/{read['id']}")[1]["version"])
        socket.send({"keepalive": True})
        self.assertEqual(socket.batch(), {"events": [], "cursor": moved["cursor"]})

    def test_the_answer_is_the_shape_events_since_answers_a_caller_without_a_socket(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        socket = Socket(self.fixture.port)
        self.addCleanup(socket.close)
        socket.watch(docs=["nothing", read["id"]], homes=["elsewhere", "recents"])
        said = socket.batch()
        since = self.fixture.app.events_since(["nothing", read["id"]], ["elsewhere", "recents"], [], None)
        self.assertEqual(set(said), set(since))
        self.assertEqual(said["refused"], since["refused"])
        self.assertEqual([event["event"] for event in said["events"]], [event["event"] for event in since["events"]])

    def test_a_page_that_comes_back_with_its_cursor_hears_what_changed_since_and_another_cursor_reads_as_none(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        holder = Socket(self.fixture.port)  # another page, which keeps what the watcher found of the document
        self.addCleanup(holder.close)
        holder.watch(docs=[read["id"]])
        holder.until(lambda name, _data: name == "settings")
        socket = Socket(self.fixture.port)
        socket.watch(docs=[read["id"]])
        cursor = socket.batch()["cursor"]
        socket.close()
        again = Socket(self.fixture.port)
        again.watch(docs=[read["id"]], cursor=cursor)
        self.assertEqual(again.batch()["events"], [], "nothing changed since")
        again.close()
        path.write_bytes(b"ISO-10303-21; while it was away")
        holder.until(lambda name, _data: name == "document")
        back = Socket(self.fixture.port)
        self.addCleanup(back.close)
        back.watch(docs=[read["id"]], cursor=cursor)
        self.assertEqual([event["event"] for event in back.batch()["events"]], ["document"])
        for other in (f"{'0' * 16}.1.{cursor.split('.')[2]}", "garbled"):
            with self.subTest(cursor=other):
                back.watch(docs=[read["id"]], cursor=other)
                self.assertEqual([event["event"] for event in back.batch()["events"]], ["engine", "document", "settings"])

    def test_a_message_it_cannot_read_is_refused_and_changes_nothing(self) -> None:
        socket = Socket(self.fixture.port)
        self.addCleanup(socket.close)
        socket.watch(homes=["recents"])
        cursor = socket.batch()["cursor"]
        for message in ("not json", [], {"watch": {"docs": []}}, {"watch": {"documents": [1]}},
                        {"watch": {}, "cursor": 7}, {"watch": {}, "page": 1}, {}):
            with self.subTest(message=message):
                socket.send(message)
                said = socket.batch()
                self.assertEqual((said["events"], said["cursor"]), ([], cursor))
                self.assertEqual([entry["kind"] for entry in said["refused"]], ["watch"])

    def test_a_watch_replaced_keeps_watching_what_both_name_and_lets_go_of_the_rest(self) -> None:
        _one_path, one = self.fixture.document("one.step", b"ISO-10303-21;")
        _two_path, two = self.fixture.document("two.step", b"ISO-10303-21; two")
        engine, watcher = self.fixture.engine, self.fixture.app.watcher
        dropped = []
        unwatch = engine.unwatch

        def counted(ident, page=False):
            dropped.append(ident) if engine.watchers.get(ident) == 1 else None
            return unwatch(ident, page)

        socket = Socket(self.fixture.port)
        self.addCleanup(socket.close)
        with mock.patch.object(engine, "unwatch", counted):
            socket.watch(docs=[one["id"]])
            socket.until(lambda name, _data: name == "settings")
            socket.watch(docs=[one["id"], two["id"]])
            self.assertEqual(socket.until(lambda name, data: name == "document" and data["id"] == two["id"])[1]["version"],
                             two["version"])
            socket.until(lambda name, _data: name == "settings")
            socket.watch(docs=[two["id"]])
            socket.until(lambda name, _data: name == "settings")
            self.assertEqual(dropped, [one["id"]], "the one both named was never let go of")
            self.assertEqual(watcher.pages, 1, "one page in view, whatever it watched")
        socket.close()
        self.fixture.settled(lambda: watcher.pages == 0 and not watcher.documents)

    def test_a_ping_goes_out_after_a_while_with_nothing_said(self) -> None:
        with mock.patch.object(http_app, "HEARTBEAT_SECONDS", 0.2):
            socket = Socket(self.fixture.port)
            self.addCleanup(socket.close)
            socket.watch()
            opcode, _payload = socket.receive()
            while opcode != PING:
                opcode, _payload = socket.receive()
            socket.frame(PONG)
            socket.send({"keepalive": True})
            self.assertEqual(socket.batch()["events"], [])


class ItsEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_it_closes_going_away_when_the_viewer_stops_whether_or_not_it_watches(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        watching, idle = Socket(self.fixture.port), Socket(self.fixture.port)
        self.addCleanup(watching.close)
        self.addCleanup(idle.close)
        watching.watch(docs=[read["id"]])
        watching.next()
        self.fixture.engine.stop()
        for socket in (watching, idle):
            self.assertTrue(socket.ended())
            self.assertEqual(socket.closed[0], 1001)

    def test_a_page_that_leaves_frees_its_thread_and_what_it_watched(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        ident, watcher = read["id"], self.fixture.app.watcher
        before = {thread.ident for thread in threading.enumerate()}
        socket = Socket(self.fixture.port)
        socket.watch(docs=[ident], homes=["recents"])
        socket.next()
        self.assertIn(ident, self.fixture.engine.watchers)
        self.assertEqual(watcher.pages, 1)
        socket.close()
        self.fixture.settled(lambda: not watcher.documents and not watcher.places and watcher.pages == 0)
        self.assertNotIn(ident, self.fixture.engine.watchers)
        serving = [thread for thread in threading.enumerate() if thread.ident not in before and thread.name != "cad-viewer-watcher"]
        for thread in serving:
            thread.join(PATIENCE)
        self.assertFalse(any(thread.is_alive() for thread in serving), "the socket's thread outlived its page")


class AnotherProjectsClient(unittest.TestCase):
    """The ``websockets`` library's client, written to the RFC by another project, as a browser would be."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_it_watches_hears_a_change_pings_and_closes(self) -> None:
        from websockets.sync.client import connect

        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        with connect(f"ws://127.0.0.1:{self.fixture.port}/api/events", open_timeout=PATIENCE) as socket:
            socket.send(json.dumps({"watch": {"documents": [read["id"]], "places": ["recents"]}, "cursor": None}))
            first = json.loads(socket.recv(timeout=PATIENCE))
            self.assertEqual([event["event"] for event in first["events"]], ["engine", "document", "home", "settings"])
            path.write_bytes(b"ISO-10303-21; saved again")
            moved = json.loads(socket.recv(timeout=PATIENCE))
            self.assertEqual([event["event"] for event in moved["events"]], ["document"])
            self.assertTrue(socket.ping(b"alive").wait(PATIENCE), "a pong came back")
            socket.send(json.dumps({"keepalive": True}))
            self.assertEqual(json.loads(socket.recv(timeout=PATIENCE)), {"events": [], "cursor": moved["cursor"]})
            self.assertEqual(self.fixture.app.watcher.pages, 1)
        self.fixture.settled(lambda: self.fixture.app.watcher.pages == 0)


if __name__ == "__main__":
    unittest.main()
