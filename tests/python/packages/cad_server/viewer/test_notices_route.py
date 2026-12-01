"""The project's notices a person dismissed, through `/api/v1/settings`: kept in the person's settings file, added to
and never taken from, so a dismissal in one CAD view holds in every view of both apps."""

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

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app


class ViewerNoticesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        environment = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(state)})
        environment.start()
        self.addCleanup(environment.stop)
        self.settings = state / "settings.json"
        server = handler_module.serve(create_cad_app(host="127.0.0.1", port=0), "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def request(self, method: str, body: object = None) -> tuple[int, object]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            headers = {"content-type": "application/json", "x-cad-viewer": "1"} if body is not None else {}
            payload = None if body is None else json.dumps({"notices": body})
            connection.request(method, "/api/v1/settings", body=payload, headers=headers)
            response = connection.getresponse()
            answer = json.loads(response.read() or b"null")
            return response.status, answer["notices"] if response.status == 200 else answer
        finally:
            connection.close()

    def test_a_dismissal_is_kept_in_the_settings_and_only_ever_added_to(self) -> None:
        self.assertEqual(self.request("GET"), (200, {"dismissed": []}))
        for refused in ({"dismissed": ["Not A Slug"]}, {"dismissed": "old-windows"}, {"dismissed": [], "more": 1}):
            with self.subTest(refused=refused):
                self.assertEqual(self.request("PUT", refused)[0], 400)
        self.assertEqual(self.request("PUT", {"dismissed": ["old-windows"]}), (200, {"dismissed": ["old-windows"]}))
        # Another view puts back what it read, with one more: both are kept, and nothing is taken away.
        self.assertEqual(self.request("PUT", {"dismissed": ["python-39", "old-windows"]}),
                         (200, {"dismissed": ["old-windows", "python-39"]}))
        self.assertEqual(self.request("PUT", {"dismissed": []}), (200, {"dismissed": ["old-windows", "python-39"]}))
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8"))["notices"],
                         {"dismissed": ["old-windows", "python-39"]})
        self.assertEqual(self.request("GET"), (200, {"dismissed": ["old-windows", "python-39"]}))


if __name__ == "__main__":
    unittest.main()
