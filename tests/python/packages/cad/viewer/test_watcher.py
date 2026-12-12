"""The engine's one watcher (``cad._viewer.watcher``), as a page's event socket (``GET /api/events``) and a caller
without one read it, against a live server of this test's own.

A request for the events that is no WebSocket's is told so (426). Over an engine's server held in process
(``serve.Server``, no daemon) a socket's first events are the current state of what it names, a file changed is a
``document`` event (a document's own, or one its read lists beside it: a board's project file, a robot's mesh), a
build is no event of its own (its page hears the file it writes), and the socket ends when the engine stops and lets
go of what it named when its page leaves: nothing waits on a fixed time, each step awaits what it asserts. The socket's
own handshake, frames and batches are ``test_event_socket``'s.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import tempfile
import threading
import gc
import unittest
import weakref
from pathlib import Path
from unittest import mock

from cad._viewer import handler as handler_module
from cad._viewer import watcher as watcher_module
from tests.python.support.event_socket import PATIENCE, EngineFixture, Socket
from tests.python.support.router import router


class TheEventsAddress(unittest.TestCase):
    """What ``/api/events`` answers that is no event socket's, and the names a socket cannot watch, from an
    application of its own."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.app = router(start=cls.base)
        cls.http = handler_module.serve(cls.app, "127.0.0.1", 0)
        cls.port = cls.http.server_address[1]
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.server_close)
        cls.addClassCleanup(cls.http.shutdown)
        cls.addClassCleanup(cls.app.watcher.close)

    def test_a_request_that_is_no_websockets_is_told_to_upgrade_and_a_change_is_refused(self) -> None:
        for method, target in (("GET", "/api/events"), ("GET", "/api/events?doc=x&home=recents"), ("HEAD", "/api/events")):
            with self.subTest(method=method, target=target):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE)
                connection.request(method, target)
                response = connection.getresponse()
                self.assertEqual((response.status, response.getheader("upgrade")), (426, "websocket"))
                if method == "GET":
                    self.assertEqual(set(json.loads(response.read())), {"error", "hint"})
                connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE)
        connection.request("POST", "/api/events", body=b"{}", headers={"x-cad-viewer": "1"})
        self.assertEqual(connection.getresponse().status, 405)
        connection.close()

    def test_a_name_it_cannot_watch_is_refused_alone_and_the_rest_stand(self) -> None:
        ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        cases = {"a document that is none": ([], ["nothing"], ("document", "nothing")),
                 "a place that is none": (["elsewhere"], [], ("place", "elsewhere")),
                 "a project with no id": (["project/"], [], ("place", "project/")),
                 "an id with another's mark": ([], [f"{ident}~anything"], ("document", f"{ident}~anything")),
                 "a preview's id of no token": ([], [f"{ident}~preview-short"], ("document", f"{ident}~preview-short"))}
        for case, (homes, docs, (kind, name)) in cases.items():
            with self.subTest(case=case):
                events = Socket(self.port)
                self.addCleanup(events.close)
                self.assertTrue(events.accepted, "the socket opens for what it can watch")
                events.watch(docs, ["recents", *homes])
                said = [events.next() for _ in range(3)]
                refused = [data for event, data in said if event == "refused"]
                self.assertEqual([(item["kind"], item["name"]) for item in refused], [(kind, name)])
                self.assertTrue(refused[0]["error"])
                self.assertIn(("home", "recents"), [(event, data.get("place")) for event, data in said if event == "home"],
                              "the rest stand")
                events.close()


class ASocket(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_a_build_is_never_an_event_nor_in_a_read_and_only_the_file_it_writes_is(self) -> None:
        from cad._engine import record
        from cad._engine.api import told_error
        from cad._engine.ids import stamp

        path, read = self.fixture.document("part.xbf", b"XBF")
        ident = read["id"]
        events = self.fixture.events(docs=[ident])
        self.addCleanup(events.close)
        events.until(lambda name, data: name == "settings")
        # A worker's entry, held by this process as a worker holds its own: alive while its lock is held.
        held = record.claim("worker-test")
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"pid": os.getpid(), "script": str(self.fixture.base / "part.py")})
        frame = {"kind": "build", "stage": "body", "job": "part.py::part", "outputs": [str(path)], "detail": "rib",
                 "done": 2, "total": None, "elapsedMs": 40}
        held.write(record.STATE, {"state": "building", "progress": frame, "documents": {}})
        error = "Traceback (the model's frames):\nValueError: the plate is too thin"
        failed = {"model": "part.py::part", "error": error, "progress": frame, "told": told_error({"error": error})}
        held.write(record.STATE, {"state": "idle", "progress": None, "documents": {ident: {
            "xbf": str(path), "version": stamp(os.stat(path)), "name": "part", "generation": "g", "failed": failed}}})
        self.assertNotIn("build", self.fixture.request("GET", f"/api/documents/{ident}")[1],
                         "a read says the file, never a build")

        # The file the next build writes is the one event its page hears; nothing about the build came before it.
        path.write_bytes(b"XBF, again")
        said = []
        events.until(lambda name, data: said.append(name) or name == "document")
        self.assertNotIn("build", said)

    def test_its_first_events_are_the_current_state_and_a_file_changed_is_a_document_event(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        events = self.fixture.events(docs=[read["id"]], homes=["recents"])
        self.addCleanup(events.close)
        first = [events.next() for _ in range(4)]
        self.assertEqual([name for name, _data in first], ["engine", "document", "home", "settings"])
        engine = first[0][1]
        self.assertEqual(set(engine), {"instance", "identityToken", "release", "update", "notices"})
        self.assertEqual(first[1][1], {"id": read["id"], "version": read["version"], "files": read["files"]})
        self.assertEqual(first[2][1]["place"], "recents")
        path.write_bytes(b"ISO-10303-21; saved again")
        _name, moved = events.until(lambda name, data: name == "document")
        status, again = self.fixture.request("GET", f"/api/documents/{read['id']}")
        self.assertEqual((moved["version"], moved["files"]), (again["version"], again["files"]))
        self.assertNotEqual(moved["version"], read["version"])
        path.unlink()
        self.assertEqual(events.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})

    def sibling_moves(self, document: Path, sibling: Path) -> None:
        """A socket naming ``document`` says it again, as a ``document`` event at a new version listing the
        sibling's, when ``sibling`` -- one of the files its read lists beside its own -- is written again."""
        from urllib.parse import quote

        status, read = self.fixture.request("GET", f"/api/documents?path={quote(str(document))}")
        self.assertEqual(status, 200, read)
        name = sibling.relative_to(document.parent).as_posix()
        self.assertIn(name, [entry["name"] for entry in read["files"]], read)
        events = self.fixture.events(docs=[read["id"]])
        self.addCleanup(events.close)
        self.assertEqual(events.until(lambda event, data: event == "document")[1]["version"], read["version"])
        sibling.write_bytes(sibling.read_bytes() + b"\n")  # saved again, by another program: its size moves
        _event, moved = events.until(lambda event, data: event == "document")
        status, again = self.fixture.request("GET", f"/api/documents/{read['id']}")
        self.assertEqual((moved["version"], moved["files"]), (again["version"], again["files"]))
        self.assertNotEqual(moved["version"], read["version"])
        before = {entry["name"]: entry["version"] for entry in read["files"]}
        after = {entry["name"]: entry["version"] for entry in moved["files"]}
        self.assertEqual([listed for listed in after if after[listed] != before.get(listed)], [name],
                         "the sibling moved, and nothing else")

    def test_a_boards_project_file_saved_again_is_its_boards_document_event(self) -> None:
        board = self.fixture.base / "blinky.kicad_pcb"
        board.write_bytes(b"(kicad_pcb (version 20240108) (generator pcbnew))\n")
        project = self.fixture.base / "blinky.kicad_pro"
        project.write_bytes(b'{"net_settings": {}}')
        self.sibling_moves(board, project)

    def test_a_robots_mesh_saved_again_is_its_descriptions_document_event(self) -> None:
        (self.fixture.base / ".git").mkdir()  # the robot's project: a checkout's root
        (self.fixture.base / "meshes").mkdir()
        mesh = self.fixture.base / "meshes" / "head.stl"
        mesh.write_bytes(b"solid head\nendsolid head\n")
        urdf = self.fixture.base / "arm.urdf"
        urdf.write_bytes(b"""<?xml version="1.0"?>
<robot name="arm">
  <link name="base"><visual><geometry><box size="0.4 0.4 0.1"/></geometry></visual></link>
  <link name="head"><visual><geometry><mesh filename="meshes/head.stl"/></geometry></visual></link>
  <joint name="nod" type="revolute"><parent link="base"/><child link="head"/><origin xyz="0 0 0.2"/><axis xyz="0 1 0"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
""")
        self.sibling_moves(urdf, mesh)

    def test_a_file_a_gsl_model_reads_saved_again_is_its_models_document_event(self) -> None:
        # The files its field is made of (``cad.omega._mesh.reads``): a mesh it imports, a package's ``.gsl``.
        (self.fixture.base / "scan.stl").write_bytes(b"solid scan\nendsolid scan\n")
        (self.fixture.base / "lib").mkdir()
        shapes = self.fixture.base / "lib" / "shapes.gsl"
        shapes.write_text("export knob = sphere(1.0);\n", encoding="utf-8")
        model = self.fixture.base / "ball.gsl"
        model.write_text('@scene(24)\nimport s "lib";\nimportMesh 0 "scan.stl";\nimportMesh 1 "gone.stl";\n'
                         'return sphere(8.0);\n', encoding="utf-8")
        self.sibling_moves(model, self.fixture.base / "scan.stl")
        self.sibling_moves(model, shapes)
    def test_a_settings_change_is_a_settings_event_on_every_socket(self) -> None:
        events = self.fixture.events()
        self.addCleanup(events.close)
        _name, before = events.until(lambda name, data: name == "settings")
        status, after = self.fixture.request("PUT", "/api/settings", {"language": {"locale": "ja"}})
        self.assertEqual(status, 200, after)
        _name, said = events.until(lambda name, data: name == "settings")
        self.assertEqual((said, said["language"]["locale"]), (after, "ja"))
        self.assertNotEqual(said, before)
        # Settings' Community: a change of one button is merged into what is kept, and said whole.
        status, after = self.fixture.request("PUT", "/api/settings", {"community": {"donate": False}})
        self.assertEqual((status, after["community"]), (200, {"donate": False, "discord": True}))
        _name, said = events.until(lambda name, data: name == "settings" and not data["community"]["donate"])
        self.assertEqual(said, after)

    def test_a_notice_dismissed_through_the_settings_is_said_on_every_other_socket(self) -> None:
        pages = [self.fixture.events(), self.fixture.events()]
        for events in pages:
            self.addCleanup(events.close)
            _name, before = events.until(lambda name, data: name == "settings")
            self.assertEqual(before["notices"], {"dismissed": []})
        status, read = self.fixture.request("GET", "/api/settings")
        self.assertEqual((status, read["notices"]), (200, {"dismissed": []}))
        status, after = self.fixture.request("PUT", "/api/settings", {"notices": {"dismissed": ["old-windows"]}})
        self.assertEqual((status, after["notices"]), (200, {"dismissed": ["old-windows"]}), after)
        for events in pages:
            _name, said = events.until(lambda name, data: name == "settings")
            self.assertEqual(said, after)
        self.assertEqual(self.fixture.request("GET", "/api/settings"), (200, after))

    def test_it_ends_when_the_engine_stops(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        events = self.fixture.events(docs=[read["id"]])
        self.addCleanup(events.close)
        events.next()
        self.fixture.engine.stop()
        self.assertTrue(events.ended())

    def test_it_ends_once_the_token_it_was_opened_with_is_replaced_and_says_nothing_after(self) -> None:
        """A socket a credential opened closes as the page token is replaced (``cad server --rotate-token``), before it
        says what changed after: whoever held the link the one before signed hears no more, and is refused again."""
        from cad._viewer import app as engine_app

        with mock.patch("cad._telemetry.recorder.Recorder"):
            gate = engine_app.EngineApp(self.fixture.engine, "127.0.0.1")  # the credential's gate before the router
        gate._default = self.fixture.app
        http = handler_module.serve(gate, "127.0.0.1", 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        port, old = http.server_address[1], gate.token
        path, read = self.fixture.document("part.stl", b"solid a\nendsolid a\n")
        events = Socket(port, headers={"Authorization": f"Bearer {old}"})
        self.addCleanup(events.close)
        self.assertTrue(events.accepted, events.status)
        events.watch([read["id"]])
        events.until(lambda name, _data: name == "settings")  # its first events said
        gate.retoken("r" * 43)
        path.write_bytes(b"solid a\nendsolid a\n\n")  # changed once the token was replaced
        with self.assertRaises(EOFError, msg="the socket closed, saying nothing of the change"):
            events.until(lambda name, _data: name == "document")
        self.assertEqual(events.closed[0], 1008)
        for token, status in ((old, "HTTP/1.1 403 Forbidden"), ("r" * 43, "HTTP/1.1 101 Switching Protocols")):
            again = Socket(port, headers={"Authorization": f"Bearer {token}"})
            self.addCleanup(again.close)
            self.assertEqual(again.status, status)

    def test_the_printed_links_token_in_its_address_opens_it_as_on_every_route(self) -> None:
        """A socket asked for the way a printed link asks every route (``?token=``) opens, as one with the token in a
        header does; any other name in its address is a 400, and a token that is none is refused."""
        from cad._viewer import app as engine_app

        with mock.patch("cad._telemetry.recorder.Recorder"):
            gate = engine_app.EngineApp(self.fixture.engine, "127.0.0.1")
        gate._default = self.fixture.app
        http = handler_module.serve(gate, "127.0.0.1", 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        port = http.server_address[1]
        _path, read = self.fixture.document("part.stl", b"solid a\nendsolid a\n")
        link = engine_app.link_of(gate.token)  # what a launch prints, signed by the token
        for target, status in ((f"/api/events?token={link}", "HTTP/1.1 101 Switching Protocols"),
                               (f"/api/events?token={gate.token}", "HTTP/1.1 101 Switching Protocols"),
                               (f"/api/events?token={gate.token}&doc=x", "HTTP/1.1 400 Bad Request"),
                               (f"/api/events?token={'x' * 43}", "HTTP/1.1 403 Forbidden")):
            with self.subTest(target=target.replace(gate.token, "<token>")):
                events = Socket(port, target)
                self.addCleanup(events.close)
                self.assertEqual(events.status, status)
                if events.accepted:
                    events.watch([read["id"]])
                    events.until(lambda name, data: name == "document" and data.get("id") == read["id"])

    def test_a_page_that_leaves_frees_its_socket_and_what_it_named(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        ident, watcher = read["id"], self.fixture.app.watcher
        before = {thread.ident for thread in threading.enumerate()}
        events = self.fixture.events(docs=[ident], homes=["recents"])
        events.next()
        self.assertIn(ident, self.fixture.engine.watchers)
        events.close()
        self.fixture.settled(lambda: not watcher.documents and not watcher.places)
        self.assertNotIn(ident, self.fixture.engine.watchers)
        serving = [thread for thread in threading.enumerate() if thread.ident not in before
                     and thread.name != "cad-viewer-watcher"]
        for thread in serving:
            thread.join(PATIENCE)
        self.assertFalse(any(thread.is_alive() for thread in serving), "the socket's thread outlived its page")


class TheWatcher(unittest.TestCase):
    """The watcher as a caller with no socket reads it (``Watcher.since``), and a place of the home's revision."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_a_caller_without_a_socket_reads_the_current_state_then_what_changed_since(self) -> None:
        path, read = self.fixture.document("part.dxf", b"0\nEOF\n")
        app, watcher = self.fixture.app, self.fixture.app.watcher
        named = [(read["id"], str(path), "dxf")]
        first, cursor = watcher.since(app, named, ["recents"], None)
        self.assertEqual([name for name, _data in first], ["engine", "document", "home", "settings"])
        self.assertEqual(watcher.since(app, named, ["recents"], cursor)[0], [])
        said = watcher.latest[("document", read["id"])][0]
        path.write_bytes(b"0\nEOF\n\n")
        self.fixture.settled(lambda: watcher.latest[("document", read["id"])][0] > said)
        changed, _cursor = watcher.since(app, named, ["recents"], cursor)
        self.assertEqual([name for name, _data in changed], ["document"])
        self.assertIn(read["id"], self.fixture.engine.watched(), "a caller's read keeps its documents watched")

    def test_the_application_says_the_same_events_to_a_caller_without_a_socket(self) -> None:
        path, read = self.fixture.document("part.stl", b"solid part\nendsolid part\n")
        app = self.fixture.app
        first = app.events_since([read["id"]], ["projects"], [], None)
        self.assertEqual([event["event"] for event in first["events"]], ["engine", "document", "home", "settings"])
        self.assertEqual(first["events"][1]["data"], {"id": read["id"], "version": read["version"], "files": read["files"]})
        watcher = app.watcher
        said = watcher.latest[("document", read["id"])][0]
        path.unlink()
        self.fixture.settled(lambda: watcher.latest[("document", read["id"])][0] > said)
        self.assertEqual(app.events_since([read["id"]], ["projects"], [], first["cursor"])["events"],
                         [{"event": "document", "data": {"id": read["id"], "gone": True}}])
        # A name that is none is left out and said, one at a time: the rest stand.
        refused = app.events_since(["nothing", read["id"]], ["elsewhere"], ["no-such-job"], None)
        self.assertEqual([(entry["kind"], entry["name"]) for entry in refused["refused"]],
                         [("document", "nothing"), ("place", "elsewhere"), ("export", "no-such-job")])
        self.assertIn("document", [event["event"] for event in refused["events"]])

    def test_a_places_revision_moves_when_what_its_read_answers_does(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        app, watcher = self.fixture.app, self.fixture.app.watcher
        first, cursor = watcher.since(app, [], ["recents"], None)
        before = dict(first)["home"]
        said = watcher.latest[("home", "recents")][0]
        app.library.opened(str(path))  # a page opened it: Recents lists it now
        self.fixture.settled(lambda: watcher.latest[("home", "recents")][0] > said)
        after = dict(watcher.since(app, [], ["recents"], cursor)[0])["home"]
        self.assertEqual(after["place"], "recents")
        self.assertNotEqual(after["revision"], before["revision"])
        self.assertEqual(json.loads(json.dumps(after))["revision"], after["revision"])
        del read


class TheWatchersCursor(unittest.TestCase):
    """A caller without a socket reads by an opaque cursor: one it was not given for what it names now reads as none."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_a_cursor_of_another_engine_one_ahead_or_a_garbled_one_reads_the_current_state(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        app = self.fixture.app
        first = app.events_since([read["id"]], [], [], None)
        instance, seq, named = first["cursor"].split(".")
        for cursor in (f"{'0' * 16}.{seq}.{named}", f"{instance}.{int(seq) + 1000}.{named}", "garbled", 7):
            with self.subTest(cursor=cursor):
                again = app.events_since([read["id"]], [], [], cursor)
                self.assertEqual([event["event"] for event in again["events"]], ["engine", "document", "settings"])
        self.assertEqual(app.events_since([read["id"]], [], [], first["cursor"])["events"], [])

    def test_a_document_named_anew_under_an_old_cursor_reads_its_state(self) -> None:
        _first_path, first = self.fixture.document("one.step", b"ISO-10303-21;")
        _second_path, second = self.fixture.document("two.step", b"ISO-10303-21; two")
        app = self.fixture.app
        app.events_since([second["id"]], [], [], None)  # watched by another caller: its state is old news to this one
        cursor = app.events_since([first["id"]], [], [], None)["cursor"]
        both = app.events_since([first["id"], second["id"]], [], [], cursor)["events"]
        self.assertIn({"event": "document", "data": {"id": second["id"], "version": second["version"],
                                                     "files": second["files"]}}, both)


class ASocketsFirstState(unittest.TestCase):
    """A socket's first events are a look of their own, its document looked for while its file is gone, and its
    watcher's thread woken at once by what it is told."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)
        # A look twice a minute: nothing below may wait on the watcher's next look.
        slow = mock.patch.object(watcher_module, "LOOK", 30.0)
        slow.start()
        self.addCleanup(slow.stop)

    def test_a_socket_opened_while_its_file_is_gone_says_when_it_is_back(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        path.unlink()
        events = self.fixture.events(docs=[read["id"]])
        self.addCleanup(events.close)
        self.assertEqual(events.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})
        with mock.patch.object(watcher_module, "LOOK", 0.5):
            path.write_bytes(b"ISO-10303-21; back")
            self.fixture.app.watcher.poke()
            back = events.until(lambda name, data: name == "document")[1]
        self.assertEqual(back, {key: value for key, value in self.fixture.request("GET", f"/api/documents/{read['id']}")[1].items()
                                if key in ("id", "version", "files")})

    def test_a_sockets_first_state_is_looked_at_as_it_opens(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        watching = self.fixture.events(docs=[read["id"]])
        self.addCleanup(watching.close)
        watching.until(lambda name, data: name == "settings")
        path.unlink()  # the watcher's next look is half a minute away
        events = self.fixture.events(docs=[read["id"]])
        self.addCleanup(events.close)
        self.assertEqual(events.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})

    def test_a_slow_look_holds_up_no_other_page_and_no_settings_change(self) -> None:
        slowpath, slow = self.fixture.document("slow.step", b"ISO-10303-21;")
        _path, other = self.fixture.document("part.step", b"ISO-10303-21;")
        events = self.fixture.events(docs=[slow["id"]])
        self.addCleanup(events.close)
        events.until(lambda name, data: name == "settings")
        looking, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)
        real = watcher_module.look

        def hung(path):  # a file on a share that does not answer
            if path.endswith("slow.step"):
                looking.set()
                go.wait(PATIENCE)
            return real(path)

        with mock.patch.object(watcher_module, "look", hung):
            self.fixture.app.watcher.looked_at = float("-inf")
            self.fixture.app.watcher.poke()
            self.assertTrue(looking.wait(PATIENCE))
            status, _settings = self.fixture.request("PUT", "/api/settings", {"language": {"locale": "ja"}})
            another = self.fixture.events(docs=[other["id"]])
            self.addCleanup(another.close)
            self.assertEqual(another.next()[0], "engine")
            self.assertEqual((status, go.is_set()), (200, False), "answered while the look still hangs")
            go.set()


class TheWatchersPlace(unittest.TestCase):
    def test_an_engines_watcher_goes_with_its_server(self) -> None:
        class Server:  # what a watcher reads of an engine's server
            def __init__(self) -> None:
                self.changed, self.stopping, self.watcher, self.generation = threading.Condition(), threading.Event(), None, 0

        server = Server()
        watcher = watcher_module.Watcher.of(server)
        self.assertIs(watcher_module.Watcher.of(server), watcher)
        gone = weakref.ref(server)
        del server, watcher
        gc.collect()
        self.assertIsNone(gone(), "nothing keeps a server alive for its watcher")


@unittest.skipUnless(os.name == "posix", "a descriptor's number past select's set is POSIX's")
class ASocketOnAHighDescriptor(unittest.TestCase):
    def test_a_socket_numbered_past_1023_still_asks_whether_its_page_said_something_or_left(self) -> None:
        import fcntl
        import resource

        from cad._viewer.websocket import Closed, WebSocket

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if max(soft, hard if hard != resource.RLIM_INFINITY else 4096) < 1200:
            self.skipTest("this account may hold too few files")
        if soft < 1200:
            resource.setrlimit(resource.RLIMIT_NOFILE, (min(hard, 4096) if hard != resource.RLIM_INFINITY else 4096, hard))
            self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        high = socket.socket(fileno=fcntl.fcntl(ours.fileno(), fcntl.F_DUPFD, 1100))
        ours.close()
        self.addCleanup(high.close)
        self.assertGreaterEqual(high.fileno(), 1024)
        page = WebSocket(high)
        self.assertIsNone(page.receive(0.0), "a page still there that said nothing")
        theirs.close()
        with self.assertRaises(Closed):
            page.receive(0.0)


if __name__ == "__main__":
    unittest.main()
