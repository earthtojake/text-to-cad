"""The browser viewer's telemetry -- the menu's toggle, the same saved answer as the CAD app's, and what its
page did -- and the update notice the CAD app shows too."""

from __future__ import annotations

import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import cad
from cad._telemetry.recorder import PRIVACY_URL, Recorder
from cad._viewer import handler as handler_module
from cad._viewer import local
from tests.python.support.router import router
# A release's process: a checkout is a development build, never told of a release and sending nothing by default,
# unless it is told the version it runs as (``cad/_update/editable.py``).
RELEASE = __import__("cad").__version__

STL = b"solid t\nendsolid t\n"


class _ClientThatLeft:
    """A connection whose page cancelled its fetch: its request arrived, and its ``fails_at``-th write
    onto the socket (the first is the status line and headers, and a small answer's body with them) finds it
    gone, as Windows says it (WinError 10053, a ``ConnectionAbortedError``)."""

    def __init__(self, request: bytes, fails_at: int = 1) -> None:
        self._request = io.BytesIO(request)
        self._fails_at = fails_at
        self.writes = 0

    def makefile(self, *_args, **_kwargs):
        return self._request

    def sendall(self, data: bytes) -> None:
        self.writes += 1
        if self.writes >= self._fails_at:
            raise ConnectionAbortedError(10053, "An established connection was aborted by the software in your host machine")

    def settimeout(self, _seconds) -> None:
        pass

    def shutdown(self, _how) -> None:
        pass

    def close(self) -> None:
        pass


class ViewerAnalyticsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "models"
        (self.root / "parts").mkdir(parents=True)
        (self.root / "parts" / "a.stl").write_bytes(STL)
        # A plugin's install outside CI, where the default holds (a checkout is a development install, which sends
        # nothing by default).
        environment = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "state"), "DO_NOT_TRACK": "", "CAD_TELEMETRY": "",
                                                   "CAD_INSTALLATION_VERSION": RELEASE, "CI": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.state = self.tmp / "state" / "settings.json"
        self.sent: list[dict] = []
        self.app = router(start=str(self.root))
        self.app.analytics = Recorder(process="viewer", path=self.state, send=lambda payload: self.sent.append(payload) or True)
        self.app.analytics.started(client={"name": "cad-viewer", "version": "0"}, presentation="browser")
        self.port = self.serve(self.app)

    def serve(self, app) -> int:
        server = handler_module.serve(app, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def request(self, method: str, path: str, body: dict | None = None, port: int | None = None,
                guard: bool = True) -> tuple[int, dict | None]:
        connection = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=10)
        try:
            headers = {"content-type": "application/json"} if body is not None else {}
            if body is not None and guard:
                headers["x-cad-viewer"] = "1"
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            data = response.read()
            return response.status, json.loads(data) if data else None
        finally:
            connection.close()

    def test_the_viewer_never_asks_and_a_no_is_kept_for_every_cad_app(self) -> None:
        status, settings = self.request("GET", "/api/settings")
        self.assertEqual((status, settings["telemetry"]), (200, {"share": False, "reason": "untold", "policy": PRIVACY_URL}))
        status, answered = self.request("PUT", "/api/settings", {"telemetry": {"share": False}})
        answered = answered["telemetry"]
        self.assertEqual((status, answered["share"], answered["reason"], answered["saved"]), (200, False, "choice", True))
        # The answer is the person's, in the state directory every CAD app reads: the CAD app's
        # server sees the same no. Settings' switch changes it whenever.
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["telemetry"]["choice"], "off")
        self.assertEqual(self.request("PUT", "/api/settings", {"telemetry": {"share": True}})[1]["telemetry"]["share"], True)
        # A change that is not one is refused, and changes nothing.
        for change in ({"telemetry": {"share": "yes"}}, {"telemetry": True}, {"colour": "red"}):
            with self.subTest(change=change):
                self.assertEqual(self.request("PUT", "/api/settings", change)[0], 400)
        self.assertEqual(self.request("GET", "/api/settings")[1]["telemetry"]["share"], True)
        # What a read answers, put back with one value changed, changes that value: the telemetry's
        # read-only reason and policy ride along.
        read = self.request("GET", "/api/settings")[1]
        read["telemetry"]["share"] = False
        status, written = self.request("PUT", "/api/settings", read)
        self.assertEqual((status, written["telemetry"]["share"], written["telemetry"]["reason"]), (200, False, "choice"))
        self.assertEqual(self.request("PUT", "/api/settings", {"telemetry": {"share": True, "colour": 1}})[0], 400)

    def opened(self, path) -> int:
        """A page's read of the file at ``path``, then its word that it opened it (``POST /api/home``): the status."""
        status, read = self.request("GET", f"/api/documents?path={quote(str(path), safe='')}")
        self.assertEqual(status, 200, read)
        return self.request("POST", "/api/home", {"action": "opened", "id": read["id"]})[0]

    def test_what_the_page_did_is_sent_only_with_consent_and_a_file_only_as_a_count(self) -> None:
        # A touch is reported; a file the page shows is counted as the page says it opened it.
        model = self.root / "parts" / "a.stl"
        self.request("POST", "/api/local/activity", {"touched": True})
        self.opened(model)
        self.assertFalse(self.app.analytics.flush())  # nobody told yet: nothing goes
        self.request("PUT", "/api/settings", {"telemetry": {"share": True}})
        self.assertEqual(self.request("POST", "/api/local/activity", {"touched": True})[0], 204)
        self.assertEqual(self.opened(model), 200)
        self.assertEqual(self.request("POST", "/api/home", {"action": "opened", "id": "parts/a.stl"})[0], 400)
        self.assertTrue(self.app.analytics.flush())
        [payload] = self.sent
        self.assertEqual((payload["process"], payload["presentation"], payload["client"]["name"]), ("viewer", "browser", "cad-viewer"))
        # The file was shown before the yes too: counted once that day, and that count was never sent.
        self.assertEqual(payload["events"], [{"name": "view", "calls": 1}])
        (self.root / "b.stl").write_bytes(STL)
        self.assertEqual(self.opened(self.root / "b.stl"), 200)
        self.assertTrue(self.app.analytics.flush())
        self.assertEqual(self.sent[-1]["events"], [{"name": "files", "kind": "stl", "count": 1}])
        self.assertNotIn(".stl", json.dumps(self.sent))

    def test_a_models_page_is_counted_apart_from_an_xbf_file_once_a_day(self) -> None:
        # A model whose build a live worker holds and an actual XBF file are counted separately, each once a day, and
        # never as builds.
        from cad._engine.ids import file_id

        saved = self.root / "cube.xbf"
        saved.write_bytes(b"its document")
        ident, gone = self.app.remember(saved), file_id(self.root / "gone.xbf")  # its .xbf, as a run's page knows it
        from unittest import mock

        from cad._viewer.live import LIVE

        held = mock.patch.object(LIVE, "holds", side_effect=lambda asked: asked == ident)  # a live worker holds it
        held.start()
        self.addCleanup(held.stop)
        self.request("PUT", "/api/settings", {"telemetry": {"share": True}})
        for _ in range(2):  # shown, then again: a reload, the home's card
            self.assertEqual(self.request("POST", "/api/home", {"action": "opened", "id": ident})[0], 200)
        # An id no document has is no page shown.
        self.assertEqual(self.request("POST", "/api/home", {"action": "opened", "id": gone})[0], 404)
        path = self.root / "exported.xbf"
        path.write_bytes(b"file fixture")
        for _ in range(2):
            self.assertEqual(self.opened(path), 200)
        self.assertTrue(self.app.analytics.flush())
        [payload] = self.sent
        self.assertEqual(payload["events"], [{"name": "files", "kind": "model", "count": 1},
                                           {"name": "files", "kind": "xbf", "count": 1}])
        self.assertNotIn(ident, json.dumps(payload))
        self.assertNotIn(str(path), json.dumps(payload))

    def test_a_page_says_its_quick_edits_and_its_crashes_and_a_route_that_breaks_is_one(self) -> None:
        self.request("PUT", "/api/settings", {"telemetry": {"share": True}})
        crash = {"where": "page", "type": "TypeError", "handled": False,
                 "frames": [{"file": "index-Bx3k2.js", "function": "Kt", "line": 1, "column": 48213}]}
        for activity in ({"quickEdit": True}, {"crash": crash},
                         {"crash": {**crash, "message": "reading 'secret'"}},  # not one cad would make: dropped
                         {"crash": {**crash, "where": "tool"}}):  # a page speaks only for a page
            self.assertEqual(self.request("POST", "/api/local/activity", activity)[0], 204)
        # A route that breaks for no reason its caller gave is the server's crash; a bad request is not.
        with mock.patch.object(local.Computer, "by_path", side_effect=KeyError("secret")):
            self.assertEqual(self.request("GET", "/api/documents?path=/x.stl")[0], 500)
        self.assertEqual(self.request("GET", "/api/documents?path=relative.stl")[0], 400)
        self.assertTrue(self.app.analytics.flush())
        events = self.sent[-1]["events"]
        self.assertEqual([event for event in events if event["name"] == "feature"], [{"name": "feature", "feature": "quick_edit", "count": 1}])
        crashes = [(event["where"], event["type"]) for event in events if event["name"] == "exception"]
        self.assertEqual(crashes, [("page", "TypeError"), ("route", "KeyError")])
        self.assertNotIn("secret", json.dumps(self.sent))

    def test_a_page_that_leaves_mid_answer_is_no_crash_and_a_route_that_breaks_still_is(self) -> None:
        self.request("PUT", "/api/settings", {"telemetry": {"share": True}})
        handler_class = handler_module.make_handler_class(self.app)
        # A small answer is one write, its headers and body together: a page that leaves after the first has it all.
        for path, fails_at, writes in (("/api/server", 1, 1), ("/api/server", 2, 1),
                                       ("/api/documents?path=/x.stl", 1, 1)):
            with self.subTest(path=path, fails_at=fails_at), \
                    mock.patch.object(local.Computer, "by_path", side_effect=KeyError("secret")):
                client = _ClientThatLeft(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n".encode(), fails_at)
                handler_class(client, ("127.0.0.1", 50000), None)  # the server's own path: raises nothing
                # The answer stopped where the page left: the broken route's 400 is not tried after it.
                self.assertEqual(client.writes, writes)
        self.assertTrue(self.app.analytics.flush())
        crashes = [(event["where"], event["type"]) for event in self.sent[-1]["events"] if event["name"] == "exception"]
        self.assertEqual(crashes, [("route", "KeyError")], "the route's own mistake, once; never the page leaving")

    def test_the_server_says_its_release_and_the_update_button(self) -> None:
        # A page reloads on another release (or start) of the engine. The update button's state is ``update``: none
        # here, a checkout being no global install; and no daemon under this app, so its update is refused. The
        # address an earlier release's page asks says the release alone, never ``notice`` or ``update``, which the
        # pages of 0.10.0 to 0.11.11 read (``update_handshake.json``).
        status, answer = self.request("GET", "/api/server")
        self.assertEqual((status, answer["release"]), (200, cad.__version__))
        self.assertIsNone(answer["update"])
        status, handover = self.request("GET", "/api/v1/server")
        self.assertEqual((status, handover["release"]), (200, cad.__version__))
        self.assertFalse({"notice", "update"} & set(handover))
        self.assertEqual(self.request("POST", "/api/server", {})[0], 405)
        self.assertEqual(self.request("GET", "/api/local/update")[0], 405)
        self.assertEqual(self.request("POST", "/api/local/update", {})[0], 409)
        self.assertNotIn("updates", self.request("GET", "/api/settings")[1])
        self.assertEqual(self.request("PUT", "/api/settings", {"updates": {"automatic": False}})[0], 400)

    def test_an_install_with_no_cad_app_build_names_the_command_that_installs_cad_again(self) -> None:
        from cad._update.launch import reinstall_command
        from cad._mcp import tunnel

        self.assertEqual(reinstall_command(), "uv tool install --force cad")

        with mock.patch("cad._viewer.assets.cad_app_code", return_value=None):
            status, answer = self.request("GET", tunnel._APP_ROUTE)
        self.assertEqual((status, answer), (404, {"error": "this install has no CAD app build",
                                                  "hint": f"install cad again: `{reinstall_command()}`"}))
        # The CAD app (``cad mcp``) runs from uv's cache, where no `cad` command need be installed: it is started again.
        from cad._update import launch

        with mock.patch("cad._viewer.assets.cad_app_code", return_value=None), mock.patch.object(launch, "APP", True):
            status, answer = self.request("GET", tunnel._APP_ROUTE)
            self.assertEqual((status, answer["hint"]), (404, launch.repair()))
        self.assertIn("start a new chat", answer["hint"])
        self.assertNotIn("uv tool install", answer["hint"])

    def test_an_app_with_no_recorder_serves_no_analytics(self) -> None:
        # The viewer process and the CAD app's server each attach theirs; an app given none counts nothing.
        port = self.serve(router())
        self.assertEqual(self.request("GET", "/api/settings", port=port)[1]["telemetry"], None)
        self.assertEqual(self.request("PUT", "/api/settings", {"telemetry": {"share": True}}, port=port)[0], 409)
        # Usage is a feature a service with no recorder has none of: its route is the API's refusal of one.
        status, refused = self.request("POST", "/api/local/activity", {"touched": True}, port=port)
        self.assertEqual((status, refused["code"]), (501, "absent"))


if __name__ == "__main__":
    unittest.main()
