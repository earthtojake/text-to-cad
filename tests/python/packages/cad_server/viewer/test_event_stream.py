"""The event stream (``GET /api/events``) and the engine's one watcher behind it (``cad_server.viewer.watcher``), against
a live server of this test's own.

The stream's header set is pinned on the raw socket, as every other answer's is (``test_http_layer``): an event
stream has no length, is closed at its end, is never stored and never compressed. Over an engine's server held in
process (``serve.Server``, no daemon) the stream's first events are the current state of what it names, a file
changed is a ``document`` event, a build's frames are ``build`` events, an export job its ``export`` events where it is
named, and the stream ends when the engine stops and lets go of what it named when its page leaves: nothing waits on a
fixed time, each step awaits what it asserts.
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
import time
import unittest
import weakref
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad.engine.serve import Server as EngineServer
from cad_server.viewer import handler as handler_module
from cad_server.viewer import watcher as watcher_module
from cad_server.viewer.engine_app import ViewerApp
from cad_server.viewer.exports import ExportJobs
from cad_server.viewer.http_app import create_cad_app
from cad_server.viewer.response import EventStream

# How long any one awaited condition may take before the test fails: far more than the watcher's half-second look.
PATIENCE = 20.0


class Events:
    """An event stream read on a raw socket: its head, then its events one by one, each awaited."""

    def __init__(self, port: int, target: str, method: str = "GET") -> None:
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=PATIENCE)
        self.socket.sendall(f"{method} {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        self.buffer = b""
        while b"\r\n\r\n" not in self.buffer:
            self._more()
        head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        self.status = lines[0]
        self.headers = [tuple(part.strip() for part in line.split(":", 1)) for line in lines[1:]]
        self.comments = 0

    def _more(self) -> bool:
        chunk = self.socket.recv(65536)
        self.buffer += chunk
        if not chunk:
            raise EOFError("the stream ended")
        return True

    def next(self) -> tuple[str, dict]:
        """The next event, ``(name, data)``; a comment between is counted."""
        while True:
            while b"\n\n" not in self.buffer:
                self._more()
            block, self.buffer = self.buffer.split(b"\n\n", 1)
            lines = block.decode("utf-8").split("\n")
            if all(line.startswith(":") for line in lines):
                self.comments += 1
                continue
            fields = dict(line.split(": ", 1) for line in lines)
            return fields["event"], json.loads(fields["data"])

    def until(self, wanted) -> tuple[str, dict]:
        """The first event ``wanted(name, data)`` holds of."""
        while True:
            name, data = self.next()
            if wanted(name, data):
                return name, data

    def ended(self) -> bool:
        """Whether the server closed the stream: the socket reads its end (any events before it are read past)."""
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
        self.app = ViewerApp(self.engine, host="127.0.0.1", port=0, start=str(self.base))
        self.app.page = True  # the browser page's application
        self.http = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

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
            headers = {"x-cad-viewer": "1", "content-type": "application/json"} if body is not None else {}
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


class TheStreamsHead(unittest.TestCase):
    """The event stream's header set, on the raw socket, from an application with no engine."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.app = create_cad_app(host="127.0.0.1", port=0, start=cls.base)
        cls.http = handler_module.serve(cls.app, "127.0.0.1", 0)
        cls.port = cls.http.server_address[1]
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.server_close)
        cls.addClassCleanup(cls.http.shutdown)
        cls.addClassCleanup(cls.app.watcher.close)

    def test_a_stream_has_no_length_is_closed_at_its_end_never_stored_and_never_compressed(self) -> None:
        stream = Events(self.port, "/api/events")
        self.addCleanup(stream.close)
        self.assertEqual(stream.status, "HTTP/1.1 200 OK")
        self.assertEqual([name for name, _value in stream.headers], ["date", "content-type", "cache-control", "connection"])
        self.assertEqual(dict(stream.headers)["content-type"], "text/event-stream; charset=utf-8")
        self.assertEqual((dict(stream.headers)["cache-control"], dict(stream.headers)["connection"]), ("no-store", "close"))
        self.assertEqual(stream.next()[0], "engine")

    def test_a_head_is_the_headers_alone_and_the_connection_closed(self) -> None:
        stream = Events(self.port, "/api/events", "HEAD")
        self.addCleanup(stream.close)
        self.assertEqual([name for name, _value in stream.headers], ["date", "content-type", "cache-control", "connection"])
        self.assertTrue(stream.ended())
        self.assertEqual(stream.buffer, b"")

    def test_a_name_it_cannot_watch_is_refused_alone_and_only_an_address_naming_something_else_is_a_400(self) -> None:
        ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        cases = {"doc=nothing": ("document", "nothing"), "home=elsewhere": ("place", "elsewhere"),
                 "home=project/": ("place", "project/"), f"doc={ident}~anything": ("document", f"{ident}~anything"),
                 f"doc={ident}~preview-short": ("document", f"{ident}~preview-short"), "export=no-such-job": ("export", "no-such-job")}
        for query, (kind, name) in cases.items():
            with self.subTest(query=query):
                stream = Events(self.port, f"/api/events?{query}&home=recents")
                self.addCleanup(stream.close)
                self.assertEqual(stream.status, "HTTP/1.1 200 OK", "the stream opens for what it can watch")
                said = [stream.next() for _ in range(3)]
                refused = [data for event, data in said if event == "refused"]
                self.assertEqual([(item["kind"], item["name"]) for item in refused], [(kind, name)])
                self.assertTrue(refused[0]["error"])
                self.assertIn(("home", "recents"), [(event, data.get("place")) for event, data in said if event == "home"],
                              "the rest stand")
                stream.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE)
        connection.request("GET", "/api/events?doc=x&page=1")
        response = connection.getresponse()
        self.assertEqual((response.status, response.getheader("content-type")), (400, "application/json; charset=utf-8"))
        self.assertEqual(set(json.loads(response.read())), {"error", "hint"})
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE)
        connection.request("POST", "/api/events", body=b"{}", headers={"x-cad-viewer": "1"})
        self.assertEqual(connection.getresponse().status, 405)
        connection.close()


class AStream(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_its_first_events_are_the_current_state_and_a_file_changed_is_a_document_event(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        stream = self.fixture.events(docs=[read["id"]], homes=["recents"])
        self.addCleanup(stream.close)
        first = [stream.next() for _ in range(4)]
        self.assertEqual([name for name, _data in first], ["engine", "document", "home", "settings"])
        engine = first[0][1]
        self.assertEqual(set(engine), {"instance", "identityToken", "release", "update", "notices"})
        self.assertEqual(first[1][1], {"id": read["id"], "version": read["version"], "files": read["files"]})
        self.assertEqual(first[2][1]["place"], "recents")
        path.write_bytes(b"ISO-10303-21; saved again")
        _name, moved = stream.until(lambda name, data: name == "document")
        status, again = self.fixture.request("GET", f"/api/documents/{read['id']}")
        self.assertEqual((moved["version"], moved["files"]), (again["version"], again["files"]))
        self.assertNotEqual(moved["version"], read["version"])
        path.unlink()
        self.assertEqual(stream.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})

    def test_a_build_is_build_events_and_its_document_is_watched_while_the_stream_is_open(self) -> None:
        _path, read = self.fixture.document("part.xbf", b"XBF")
        ident, engine = read["id"], self.fixture.engine
        stream = self.fixture.events(docs=[ident])
        self.addCleanup(stream.close)
        self.assertEqual([stream.next()[0] for _ in range(3)], ["engine", "document", "settings"])
        # Law 18: a document a page's stream names is watched, and shown in a page, while the stream is open.
        self.assertIn(ident, engine.watched())
        self.assertTrue(engine.in_page(ident))
        engine.building({"kind": "build", "stage": "Building part"}, [ident])
        _name, building = stream.until(lambda name, data: name == "build")
        self.assertEqual(building, {"id": ident, "state": "building", "progress": {"kind": "build", "stage": "Building part"},
                                    "failure": None})
        engine.built({ident: {"error": "it broke"}})
        failed = stream.until(lambda name, data: name == "build")[1]
        self.assertEqual((failed["state"], failed["failure"]), ("failed", {"error": "it broke"}))
        # A stream opened now starts with the failed build, the current state.
        later = self.fixture.events(docs=[ident])
        self.addCleanup(later.close)
        self.assertEqual([later.next()[0] for _ in range(3)], ["engine", "document", "build"])
        self.assertEqual(self.fixture.request("GET", f"/api/documents/{ident}")[1]["build"]["state"], "failed")

    def test_an_export_is_its_jobs_events(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        written = threading.Event()
        jobs = self.fixture.app._exports = ExportJobs(self.fixture.engine, root=str(self.fixture.base),
                                                      run=lambda spec, target, _progress: (target.write_bytes(b"solid"),
                                                                                           written.set()))

        def asked(revision):
            return self.fixture.request("POST", f"/api/documents/{read['id']}/exports", {
                "requestId": f"request-{revision}-0123456789", "epoch": jobs.epoch,
                "source": {"doc": read["id"], "revision": revision}, "format": "stl"})

        self.assertEqual(asked("not-the-version")[0], 409)
        status, job = asked(read["version"])
        self.assertEqual(status, 202, job)
        # A stream that names the job hears it, from its state as it opens; one router's jobs are every page's and
        # view's, so a stream or a caller that does not name it never does.
        named = self.fixture.events(exports=[job["id"]])
        self.addCleanup(named.close)
        ready = named.until(lambda name, data: name == "export" and data["state"] == "ready")[1]
        self.assertEqual((ready["id"], ready["filename"]), (job["id"], "part.stl"))
        self.assertTrue(written.is_set())
        app = self.fixture.app
        self.assertNotIn("export", [event["event"] for event in app.events_since([read["id"]], [], [], None)["events"]])
        said = [event["data"] for event in app.events_since([], [], [job["id"]], None)["events"] if event["event"] == "export"]
        self.assertEqual([(data["id"], data["state"]) for data in said], [(job["id"], "ready")])


    def test_an_export_of_a_format_its_kind_does_not_offer_is_refused_and_one_whose_file_changed_since_fails(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        running, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)

        def run(spec, target, _progress):
            if spec["format"] == "stl":  # the first job holds the queue until the file has changed
                running.set()
                go.wait(PATIENCE)
            target.write_bytes(b"made")

        jobs = self.fixture.app._exports = ExportJobs(self.fixture.engine, root=str(self.fixture.base), run=run)

        def asked(request, format):
            return self.fixture.request("POST", f"/api/documents/{read['id']}/exports", {
                "requestId": f"request-{request}-0123456789", "epoch": jobs.epoch,
                "source": {"doc": read["id"], "revision": read["version"]}, "format": format})

        status, refused = asked("gerbers", "gerbers")
        self.assertEqual((status, set(refused)), (400, {"error", "hint"}), "a STEP exports no Gerbers")
        self.assertEqual(asked("first", "stl")[0], 202)
        self.assertTrue(running.wait(PATIENCE))
        status, queued = asked("second", "glb")  # checked against the file as it is now, then queued
        self.assertEqual(status, 202, queued)
        path.write_bytes(b"ISO-10303-21; saved since")
        go.set()
        with jobs.changed:
            self.assertTrue(jobs.changed.wait_for(lambda: jobs.jobs[queued["id"]]["state"] in ("ready", "failed"), PATIENCE))
        self.assertEqual(jobs.jobs[queued["id"]]["state"], "failed")
        self.assertIn("The source changed", jobs.jobs[queued["id"]]["error"])

    def test_a_settings_change_is_a_settings_event_on_every_stream(self) -> None:
        stream = self.fixture.events()
        self.addCleanup(stream.close)
        _name, before = stream.until(lambda name, data: name == "settings")
        status, after = self.fixture.request("PUT", "/api/settings", {"language": {"locale": "ja"}})
        self.assertEqual(status, 200, after)
        _name, said = stream.until(lambda name, data: name == "settings")
        self.assertEqual((said, said["language"]["locale"]), (after, "ja"))
        self.assertNotEqual(said, before)

    def test_a_notice_dismissed_through_the_settings_is_said_on_every_other_stream(self) -> None:
        streams = [self.fixture.events(), self.fixture.events()]
        for stream in streams:
            self.addCleanup(stream.close)
            _name, before = stream.until(lambda name, data: name == "settings")
            self.assertEqual(before["notices"], {"dismissed": []})
        for prefix in ("/api", "/api/v1"):
            status, read = self.fixture.request("GET", f"{prefix}/settings")
            self.assertEqual((status, read["notices"]), (200, {"dismissed": []}), prefix)
        status, after = self.fixture.request("PUT", "/api/settings", {"notices": {"dismissed": ["old-windows"]}})
        self.assertEqual((status, after["notices"]), (200, {"dismissed": ["old-windows"]}), after)
        for stream in streams:
            _name, said = stream.until(lambda name, data: name == "settings")
            self.assertEqual(said, after)
        self.assertEqual(self.fixture.request("GET", "/api/v1/settings"), (200, after))

    def test_it_ends_when_the_engine_stops(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        stream = self.fixture.events(docs=[read["id"]])
        self.addCleanup(stream.close)
        stream.next()
        self.fixture.engine.stop()
        self.assertTrue(stream.ended())

    def test_a_page_that_leaves_frees_its_stream_and_what_it_named(self) -> None:
        _path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        ident, watcher = read["id"], self.fixture.app.watcher
        before = {thread.ident for thread in threading.enumerate()}
        stream = self.fixture.events(docs=[ident], homes=["recents"])
        stream.next()
        self.assertIn(ident, self.fixture.engine.watchers)
        stream.close()
        self.fixture.settled(lambda: not watcher.documents and not watcher.places)
        self.assertNotIn(ident, self.fixture.engine.watchers)
        streaming = [thread for thread in threading.enumerate() if thread.ident not in before
                     and thread.name != "cad-viewer-watcher"]
        for thread in streaming:
            thread.join(PATIENCE)
        self.assertFalse(any(thread.is_alive() for thread in streaming), "the stream's thread outlived its page")


class TheWatcher(unittest.TestCase):
    """The watcher as a caller with no stream reads it (``Watcher.since``), and a place of the home's revision."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)

    def test_a_caller_without_a_stream_reads_the_current_state_then_what_changed_since(self) -> None:
        path, read = self.fixture.document("part.dxf", b"0\nEOF\n")
        app, watcher = self.fixture.app, self.fixture.app.watcher
        named = [(read["id"], str(path), "dxf")]
        first, cursor = watcher.since(app, named, ["recents"], [], None)
        self.assertEqual([name for name, _data in first], ["engine", "document", "home", "settings"])
        self.assertEqual(watcher.since(app, named, ["recents"], [], cursor)[0], [])
        said = watcher.latest[("document", read["id"])][0]
        path.write_bytes(b"0\nEOF\n\n")
        self.fixture.settled(lambda: watcher.latest[("document", read["id"])][0] > said)
        changed, _cursor = watcher.since(app, named, ["recents"], [], cursor)
        self.assertEqual([name for name, _data in changed], ["document"])
        self.assertIn(read["id"], self.fixture.engine.watched(), "a caller's read keeps its documents watched")

    def test_the_application_says_the_same_events_to_a_caller_without_a_stream(self) -> None:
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
        first, cursor = watcher.since(app, [], ["recents"], [], None)
        before = dict(first)["home"]
        said = watcher.latest[("home", "recents")][0]
        app.library.opened(str(path))  # a page opened it: Recents lists it now
        self.fixture.settled(lambda: watcher.latest[("home", "recents")][0] > said)
        after = dict(watcher.since(app, [], ["recents"], [], cursor)[0])["home"]
        self.assertEqual(after["place"], "recents")
        self.assertNotEqual(after["revision"], before["revision"])
        self.assertEqual(json.loads(json.dumps(after))["revision"], after["revision"])
        del read


if __name__ == "__main__":
    unittest.main()


class TheWatchersCursor(unittest.TestCase):
    """A caller without a stream reads by an opaque cursor: one it was not given for what it names now reads as none."""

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


class AStreamsFirstState(unittest.TestCase):
    """A stream's first events are a look of their own, its document looked for while its file is gone, and its
    watcher's thread woken at once by what it is told."""

    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)
        # A look twice a minute: nothing below may wait on the watcher's next look.
        slow = mock.patch.object(watcher_module, "LOOK", 30.0)
        slow.start()
        self.addCleanup(slow.stop)

    def test_a_stream_opened_while_its_file_is_gone_says_when_it_is_back(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        path.unlink()
        stream = self.fixture.events(docs=[read["id"]])
        self.addCleanup(stream.close)
        self.assertEqual(stream.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})
        with mock.patch.object(watcher_module, "LOOK", 0.5):
            path.write_bytes(b"ISO-10303-21; back")
            self.fixture.app.watcher.poke()
            back = stream.until(lambda name, data: name == "document")[1]
        self.assertEqual(back, {key: value for key, value in self.fixture.request("GET", f"/api/documents/{read['id']}")[1].items()
                                if key in ("id", "version", "files")})

    def test_a_streams_first_state_is_looked_at_as_it_opens(self) -> None:
        path, read = self.fixture.document("part.step", b"ISO-10303-21;")
        watching = self.fixture.events(docs=[read["id"]])
        self.addCleanup(watching.close)
        watching.until(lambda name, data: name == "settings")
        path.unlink()  # the watcher's next look is half a minute away
        stream = self.fixture.events(docs=[read["id"]])
        self.addCleanup(stream.close)
        self.assertEqual(stream.until(lambda name, data: name == "document")[1], {"id": read["id"], "gone": True})

    def test_a_build_told_while_the_watcher_looks_is_said_at_once(self) -> None:
        _path, read = self.fixture.document("part.xbf", b"XBF")
        ident, engine = read["id"], self.fixture.engine
        stream = self.fixture.events(docs=[ident])
        self.addCleanup(stream.close)
        stream.until(lambda name, data: name == "settings")
        looking, go = threading.Event(), threading.Event()
        real = watcher_module.look

        def held(path):
            looking.set()
            go.wait(PATIENCE)
            return real(path)

        with mock.patch.object(watcher_module, "look", held):
            self.fixture.app.watcher.looked_at = float("-inf")  # its next look states its paths: it is held there
            self.fixture.app.watcher.poke()
            self.assertTrue(looking.wait(PATIENCE))
            engine.building({"kind": "build", "stage": "Building part"}, [ident])  # told while it looks
            go.set()
            self.assertEqual(stream.until(lambda name, data: name == "build")[1]["state"], "building")

    def test_a_slow_look_holds_up_no_other_page_and_no_settings_change(self) -> None:
        slowpath, slow = self.fixture.document("slow.step", b"ISO-10303-21;")
        _path, other = self.fixture.document("part.step", b"ISO-10303-21;")
        stream = self.fixture.events(docs=[slow["id"]])
        self.addCleanup(stream.close)
        stream.until(lambda name, data: name == "settings")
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
class AStreamOnAHighDescriptor(unittest.TestCase):
    def test_a_stream_whose_socket_is_numbered_past_1023_still_asks_whether_its_page_left(self) -> None:
        import fcntl
        import resource

        from cad_server.viewer.response import Response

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

        class Handler:  # what a response writes to
            connection, close_connection = high, False

        stream = EventStream(Response(Handler()))
        self.assertFalse(stream.left(), "a page still there has not left")
        theirs.close()
        self.assertTrue(stream.left())
