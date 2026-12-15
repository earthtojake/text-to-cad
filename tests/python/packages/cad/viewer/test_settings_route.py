"""Settings' rows the page writes through `/api/settings` beside the language and Display's: the theme, whether cad
updates itself and whether sharing is on, each kept in the person's settings, where every CAD view reads the same
choice, beside what a release does not know."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cad._update import newest as updates
from cad._update import auto as auto_update
from cad._viewer import handler as handler_module
from tests.python.support.router import router


class ViewerSettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        environment = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "state")})
        environment.start()
        self.addCleanup(environment.stop)
        self.state = self.tmp / "state" / "settings.json"
        self.app = router()
        server = handler_module.serve(self.app, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def request(self, method: str, body: object = None, *, guard: bool = True) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            headers = {"content-type": "application/json"} if body is not None else {}
            if body is not None and guard:
                headers["x-cad-viewer"] = "1"
            connection.request(method, "/api/settings", body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            data = response.read()
            return response.status, json.loads(data) if data else {}
        finally:
            connection.close()

    def kept(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def test_the_theme_is_none_until_chosen_then_kept_for_every_view(self) -> None:
        self.assertEqual(self.request("GET")[1]["theme"], {"mode": None})
        self.assertEqual(self.request("PUT", {"theme": {"mode": "sepia"}})[0], 400)
        self.assertEqual(self.request("PUT", {"theme": {"mode": "dark", "colour": 1}})[0], 400)
        # None chosen, put back as it was read: nothing changes, and nothing is written.
        self.assertEqual(self.request("PUT", {"theme": {"mode": None}})[1]["theme"], {"mode": None})
        self.assertNotIn("theme", self.kept())
        status, answer = self.request("PUT", {"theme": {"mode": "dark"}})
        self.assertEqual((status, answer["theme"]), (200, {"mode": "dark"}))
        self.assertEqual(self.kept()["theme"], {"mode": "dark"})
        # System is a choice too: kept, so nothing a tab held is carried over again.
        self.assertEqual(self.request("PUT", {"theme": {"mode": "system"}})[1]["theme"], {"mode": "system"})
        self.assertEqual(self.request("GET")[1]["theme"], {"mode": "system"})
        # A page that puts back what it read, none chosen, changes nothing; a cross-site change is refused.
        self.assertEqual(self.request("PUT", {"theme": None})[0], 200)
        self.assertEqual(self.request("PUT", {"theme": {"mode": "light"}}, guard=False)[0], 403)
        self.assertEqual(self.kept()["theme"], {"mode": "system"})

    def test_sharing_is_on_until_turned_off_and_its_agreement_stays(self) -> None:
        self.state.parent.mkdir(parents=True)
        self.state.write_text(json.dumps({"share": {"agreed": "2026-12-01T10:00:00Z"}, "tomorrow": {"on": True}}), encoding="utf-8")
        self.assertEqual(self.request("GET")[1]["share"], {"on": True})
        self.assertEqual(self.request("PUT", {"share": {"on": "no"}})[0], 400)
        self.assertEqual(self.request("PUT", {"share": {"on": False}})[1]["share"], {"on": False})
        self.assertEqual(self.kept()["share"], {"agreed": "2026-12-01T10:00:00Z", "on": False})
        self.assertEqual(self.request("PUT", {"share": {"on": True}})[1]["share"], {"on": True})
        self.assertEqual((self.kept()["share"], self.kept()["tomorrow"]), ({"agreed": "2026-12-01T10:00:00Z"}, {"on": True}))

    def test_a_change_refused_for_any_part_changes_nothing(self) -> None:
        """A change of several settings that is refused for one of them -- whichever, wherever it comes -- writes none
        of the others: the page or agent told it failed finds every setting as it was."""
        self.assertEqual(self.request("PUT", {"theme": {"mode": "light"}})[0], 200)
        before = self.request("GET")[1]
        kept = self.kept()
        refused = [
            {"theme": {"mode": "dark"}, "background": {"mode": "dark"}, "grid": {"show": "no"}},
            {"share": {"on": False}, "navigation": {"gizmo": "cube"}, "language": {"locale": "xx"}},
            {"grid": {"show": False}, "whats_new": {"seen": ["0.11"]}, "notices": {"dismissed": [1]}},
            {"language": {"locale": "fr"}, "whats_new": {"seen": "0.11"}},
            {"background": {"mode": "light"}, "navigation": {"gizmo": "teapot"}},
            {"notices": {"dismissed": ["old-windows"]}, "background": {"mode": "sepia"}},
            {"navigation": {"gizmo": "cube"}, "telemetry": {"share": "no"}},
        ]
        for change in refused:
            with self.subTest(change=change):
                self.assertEqual(self.request("PUT", change)[0], 400)
                self.assertEqual(self.request("GET")[1], before)
                self.assertEqual(self.kept(), kept)

    def test_automatic_updates_only_where_cad_updates_itself(self) -> None:
        # A development checkout, or the check turned off: no row to show, and a change is refused.
        with mock.patch.object(updates, "checking", lambda: False):
            self.assertIsNone(self.request("GET")[1]["auto_update"])
            self.assertEqual(self.request("PUT", {"auto_update": {"on": False}})[0], 409)
        self.assertNotIn("auto_update", self.kept())
        with mock.patch.object(updates, "checking", lambda: True), \
                mock.patch.object(auto_update, "global_install", lambda *_: auto_update.Global(self.tmp, None)):
            self.assertEqual(self.request("GET")[1]["auto_update"], {"on": True})
            self.assertEqual(self.request("PUT", {"auto_update": {"on": "off"}})[0], 400)
            self.assertEqual(self.request("PUT", {"auto_update": {"on": False}})[1]["auto_update"], {"on": False})
            self.assertEqual(self.kept()["auto_update"], {"on": False})
            # Put back as it was read, null on another page, it changes nothing.
            self.assertEqual(self.request("PUT", {"auto_update": None})[1]["auto_update"], {"on": False})
        # The CAD app's own router serves no update: it has none to show.
        self.app.updates = False
        with mock.patch.object(updates, "checking", lambda: True), \
                mock.patch.object(auto_update, "global_install", lambda *_: auto_update.Global(self.tmp, None)):
            self.assertIsNone(self.request("GET")[1]["auto_update"])


if __name__ == "__main__":
    unittest.main()
