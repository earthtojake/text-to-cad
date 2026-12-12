"""Send feedback, as a computer's viewer service forwards it: ``POST /api/feedback`` takes what the page's dialog
sends, adds where it comes from and, unless the person left it out, the release, the platform and the agent app, and
posts it to the API (``cad._service.feedback``), answering the page with the API's own status and JSON. The API here
is a stand-in on this machine (``CAD_API_URL``), which answers as it is told; nothing reaches the network."""

from __future__ import annotations

import base64
import http.client
import http.server
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cad._service import feedback
from cad._telemetry.recorder import Recorder, installation_version, platform_name
from cad._viewer import handler as handler_module
from cad._viewer.http_app import Caller, CadApp
from tests.python.support.router import router


# The smallest PNG: its signature, a 1 x 1 image's header, its pixel and its end.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


class FeedbackRouteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.received: list[dict] = []
        # What the stand-in answers next: its status, its body and its headers.
        self.answer: tuple[int, bytes, dict] = (201, b'{"id": "0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e"}', {})
        received, test = self.received, self

        class Api(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                received.append({"path": self.path, "type": self.headers.get("Content-Type"), "report": json.loads(body)})
                status, answer, headers = test.answer
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args) -> None:
                pass

        self.api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)
        environment = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "state"),
                                                   "CAD_API_URL": f"http://127.0.0.1:{self.api.server_address[1]}/v1"})
        environment.start()
        self.addCleanup(environment.stop)
        self.app = router(start=str(self.tmp), page=True)
        # Telemetry off: feedback goes all the same, the person pressed Send. Nothing of telemetry is sent here.
        recorder = Recorder(process="viewer", path=self.tmp / "state" / "settings.json", send=lambda payload: True)
        self.app.analytics = recorder.of("claude-code")
        self.port = self.serve(self.app)

    def serve(self, app) -> int:
        server = handler_module.serve(app, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def post(self, body, *, guard: bool = True) -> tuple[int, dict | None, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            headers = {"content-type": "application/json", **({"x-cad-viewer": "1"} if guard else {})}
            connection.request("POST", "/api/feedback", body=json.dumps(body), headers=headers)
            response = connection.getresponse()
            data = response.read()
            return response.status, json.loads(data) if data else None, {name.lower(): value for name, value in response.getheaders()}
        finally:
            connection.close()

    def test_a_report_goes_to_the_api_with_what_the_server_knows_and_its_id_comes_back(self) -> None:
        alert = {"title": "Couldn’t load the model", "message": "“gear.step” could not be loaded.", "reason": "EOFError",
                 "details": "File: gear.step", "file": "gear.step"}
        status, answer, _ = self.post({"kind": "bug", "message": "It went grey.", "email": " ada@example.com ",
                                       "language": "ja", "alert": alert, "include_context": True})
        self.assertEqual((status, answer), (201, {"id": "0b8f2c1e-6a4d-4c1b-9d7e-2f3a4b5c6d7e"}))
        [sent] = self.received
        self.assertEqual((sent["path"], sent["type"]), ("/v1/feedback", "application/json"))
        added = {"source": "viewer", "version": installation_version(), "platform": platform_name(), "app": "claude-code"}
        self.assertEqual(sent["report"], {"schema": 1, "kind": "bug", "message": "It went grey.", "email": "ada@example.com",
                                          "language": "ja", "alert": alert, **added})
        # What the server adds is what the dialog shows before it is sent.
        self.assertEqual(self.get(), (200, added))

    def get(self) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request("GET", "/api/feedback")
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_a_computer_offers_it_to_whoever_its_service_admits(self) -> None:
        # What the page reads of its service names feedback, so it shows Feedback; the CAD app's launch says the same.
        self.assertEqual(self.app.server_read()["features"]["feedback"], {})
        self.assertTrue(self.app.backend.feedback.sends(None))

    def test_left_out_the_server_adds_nothing_of_this_computer(self) -> None:
        status, _, _ = self.post({"kind": "idea", "message": "Bolts.", "email": "", "include_context": False})
        self.assertEqual(status, 201)
        self.assertEqual(self.received[0]["report"], {"schema": 1, "kind": "idea", "message": "Bolts.", "source": "viewer"})

    def test_a_bug_that_carries_its_error_card_needs_no_message_and_sends_none(self) -> None:
        alert = {"title": "Couldn’t load the model", "file": "gear.step"}
        for message in (None, "", "   "):
            with self.subTest(message=message):
                self.received.clear()
                payload = {"kind": "bug", "alert": alert, "include_context": False}
                status, _, _ = self.post(payload if message is None else {**payload, "message": message})
                self.assertEqual(status, 201)
                self.assertEqual(self.received[0]["report"], {"schema": 1, "kind": "bug", "source": "viewer", "alert": alert})
        # Without a card, a report says something: no message is refused, and nothing is sent.
        self.received.clear()
        for wrong in ({"kind": "bug", "include_context": True}, {"kind": "idea", "message": "", "include_context": True},
                      {"kind": "other", "message": None, "include_context": True}):
            with self.subTest(wrong=wrong):
                status, answer, _ = self.post(wrong)
                self.assertEqual(status, 400)
                self.assertIn("a report says something", answer["error"])
        self.assertEqual(self.received, [])

    def test_the_cad_app_s_page_is_its_source(self) -> None:
        # The CAD app's requests reach the one router as its MCP session's (``Caller``), counted by its own recorder.
        recorder = Recorder(process="viewer", path=self.tmp / "state" / "settings.json", send=lambda payload: True)
        session = Caller(analytics=recorder.of("codex"), start=str(self.tmp))
        with CadApp.serving(session):
            self.assertEqual(self.app.backend.feedback.context(None),
                             {"source": "app", "version": installation_version(), "platform": platform_name(), "app": "codex"})
        app = router(start=str(self.tmp))
        app.consent_by = "app"
        self.port = self.serve(app)
        self.assertEqual(self.post({"kind": "other", "message": "Hi", "include_context": True})[0], 201)
        # No recorder here, so no app named; an app detected as none is never named either.
        self.assertEqual({key: self.received[0]["report"].get(key) for key in ("source", "app")}, {"source": "app", "app": None})
        self.assertNotIn("app", self.get()[1])

    def test_the_api_s_refusals_reach_the_page_as_they_came(self) -> None:
        for status, body, headers in ((400, b'{"error": "message is longer than 5000 characters"}', {}),
                                      (429, b'{"error": "too many reports"}', {"Retry-After": "60"}),
                                      (503, b"Service Unavailable", {})):
            with self.subTest(status=status):
                self.answer = (status, body, headers)
                got, answer, said = self.post({"kind": "other", "message": "Hi", "include_context": True})
                self.assertEqual(got, status)
                self.assertEqual(answer, json.loads(body) if body.startswith(b"{") else {"error": f"HTTP {status}"})
                self.assertEqual(said.get("retry-after"), headers.get("Retry-After"))

    def test_an_api_out_of_reach_is_unreachable(self) -> None:
        self.api.shutdown()
        self.api.server_close()
        self.assertEqual(self.post({"kind": "other", "message": "Hi", "include_context": True})[:2], (502, {"error": "unreachable"}))

    def test_what_is_the_server_s_to_say_and_what_is_no_report_is_refused_and_nothing_is_sent(self) -> None:
        good = {"kind": "bug", "message": "Hi", "include_context": True}
        for wrong in ({**good, "source": "docs"}, {**good, "version": "9.9.9"}, {**good, "app": "codex"}, {**good, "schema": 1},
                      {**good, "kind": "praise"}, {**good, "message": 7}, {"kind": "bug", "message": "Hi"},
                      {**good, "include_context": "yes"}, {**good, "email": 7},
                      {**good, "kind": "idea", "alert": {"title": "T"}}, {**good, "alert": {"message": "no title"}},
                      {**good, "alert": {"title": "T", "path": "/home/ada/a.step"}}, ["Hi"]):
            with self.subTest(wrong=wrong):
                status, answer, _ = self.post(wrong)
                self.assertEqual(status, 400)
                self.assertIn("a report is", answer["error"])
        # A page that is no page of ours (no guard header) is refused before anything is read.
        self.assertEqual(self.post(good, guard=False)[0], 403)
        self.assertEqual(self.received, [])

    def test_screenshots_go_as_they_came_and_one_too_many_or_too_large_is_refused_before_anything_is_sent(self) -> None:
        png = base64.b64encode(PNG).decode("ascii")
        shots = [{"type": "image/png", "data": png}, {"type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xff").decode()}]
        # Any kind of report may carry them, and they go whether or not diagnostics do: they are the person's own.
        self.assertEqual(self.post({"kind": "idea", "message": "Like this.", "screenshots": shots, "include_context": False})[0], 201)
        self.assertEqual(self.received[0]["report"]["screenshots"], shots)
        self.assertTrue(base64.b64decode(self.received[0]["report"]["screenshots"][0]["data"]).startswith(b"\x89PNG\r\n\x1a\n"))
        self.received.clear()
        good = {"kind": "bug", "message": "Hi", "include_context": True}
        for wrong in ([shots[0]] * 4, [{"type": "image/gif", "data": png}], [{"type": "image/png", "data": f"data:image/png;base64,{png}"}],
                      [{"type": "image/png", "data": "not base64!"}], [{"type": "image/png", "data": png, "name": "a.png"}],
                      [{"type": "image/png", "data": ""}], {"type": "image/png", "data": png}):
            with self.subTest(wrong=str(wrong)[:60]):
                self.assertEqual(self.post({**good, "screenshots": wrong})[0], 400)
        # One past what can arrive is refused unread, in the service's words, before anything is sent on; a body past
        # its ceiling likewise.
        large = base64.b64encode(b"\0" * (feedback.MAX_SCREENSHOT_BYTES + 1)).decode("ascii")
        status, answer, _ = self.post({**good, "screenshots": [{"type": "image/png", "data": large}]})
        self.assertEqual((status, answer["error"]), (413, f"a screenshot is over {feedback.MAX_SCREENSHOT_BYTES} bytes"))
        over = base64.b64encode(b"\0" * feedback.MAX_SCREENSHOT_BYTES).decode("ascii")
        status, answer, _ = self.post({**good, "message": "x" * 100_000, "screenshots": [{"type": "image/png", "data": over}]})
        self.assertEqual((status, answer["error"]), (413, f"the request's body is over {feedback.MAX_BODY_BYTES} bytes"))
        self.assertEqual(self.received, [])


class SizesTest(unittest.TestCase):
    """What a report may be, the same from the page to the API: the page's screenshots fit the service's body, which,
    with what the service adds, fits the API's, which fits one request to a Lambda function (6 MB)."""

    def test_the_page_fits_the_service_and_the_service_fits_the_api(self) -> None:
        from tests.python.support.paths import REPO_ROOT

        page = (REPO_ROOT / "packages/ui/src/feedback/screenshots.ts").read_text(encoding="utf-8")
        api = (REPO_ROOT / "apps/api/src/feedback.mjs").read_text(encoding="utf-8")
        self.assertIn("export const SCREENSHOTS_MAX_BYTES = 4 * 1024 * 1024;", page)
        self.assertIn("export const SCREENSHOT_SHARE_BYTES = Math.floor(SCREENSHOTS_MAX_BYTES / MAX_SCREENSHOTS);", page)
        self.assertIn(f"export const MAX_SCREENSHOTS = {feedback.MAX_SCREENSHOTS};", page)
        total = 4 * 1024 * 1024
        share = total // feedback.MAX_SCREENSHOTS
        # The API's ceilings, from its own arithmetic: 6 MB less the event's 64 KiB; less the text's 96 KiB, as base64.
        self.assertIn("const LAMBDA_REQUEST_BYTES = 6_000_000;", api)
        self.assertIn("const EVENT_BYTES = 64 * 1024;", api)
        self.assertIn("const TEXT_BYTES = 96 * 1024;", api)
        self.assertIn("export const MAX_FEEDBACK_BYTES = LAMBDA_REQUEST_BYTES - EVENT_BYTES;", api)
        api_body = 6_000_000 - 64 * 1024
        self.assertEqual((feedback.LAMBDA_REQUEST_BYTES, feedback.EVENT_BYTES, feedback.TEXT_BYTES),
                         (6_000_000, 64 * 1024, 96 * 1024))
        # A page's report at its largest: three shares as base64 (each padded to 4), and the text at its longest.
        page_body = feedback.MAX_SCREENSHOTS * 4 * -(-share // 3) + feedback.TEXT_BYTES
        self.assertLessEqual(page_body, feedback.MAX_BODY_BYTES)
        self.assertLessEqual(share, feedback.MAX_SCREENSHOT_BYTES)
        # What the service sends on: the page's body and what it adds, within the API's.
        self.assertLessEqual(feedback.MAX_BODY_BYTES + feedback.ADDED_BYTES, api_body)
        self.assertEqual(feedback.MAX_BODY_BYTES, 5_933_440)
        self.assertEqual(feedback.MAX_SCREENSHOT_BYTES, (feedback.MAX_BODY_BYTES - feedback.TEXT_BYTES) * 3 // 4)
        # What the service adds is within its 1 KiB at its longest: a version of 64, a platform of 32, an app of 40.
        added = feedback.context(source="viewer", version="v" * 64, platform="p" * 32, app="a" * 40)
        self.assertLess(len(json.dumps({**added, "schema": 1}, separators=(",", ":"))), feedback.ADDED_BYTES)


if __name__ == "__main__":
    unittest.main()
