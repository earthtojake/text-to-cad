"""The engine's MCP sessions (``cad_server.mcp.http``) are served by its one router, the browser page's, each as its
own caller: what a session's views watch stays watched while they sync (law 18), and a session's open of a document
the engine is still reading holds its call only briefly -- a host relays every call its views make through a few
slots, so a call held as long as the browser page's would keep the others' model loads waiting. The browser page's
hold is its own, and stays as it was."""
from __future__ import annotations

import base64
import http.client
import json
import secrets
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cad_mcp.shim import initialize_params

CODEX = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "codex-mcp-client", "version": "0.169.0"}}
CODEX_APP = {"host": "codex app-server", "renders": True}


class SessionHoldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from cad.engine.serve import Server
        from cad_server._internal.engine_host import http_factory
        from cad_server.viewer.documents import EngineDocuments

        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        # The engine's read of a document, held until the class ends: every open of it waits on the engine.
        cls.read = threading.Event()
        cls.addClassCleanup(cls.read.set)
        reading = mock.patch.object(EngineDocuments, "serve", lambda _documents, _path: cls.read.wait(60) and {"doc": "never"})
        reading.start()
        cls.addClassCleanup(reading.stop)
        cls.server = Server(isolated=True, mesh_mode="inline", http_factory=http_factory)
        cls.server.start()
        cls.addClassCleanup(cls.server.stop)
        cls.app = cls.server.http.app

    def request(self, path: str, body: dict, headers: dict | None = None) -> tuple[int, dict, dict, float]:
        """``(status, headers, body, seconds)`` of a POST to the engine, as one of its own clients sends it."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=60)
        started = time.monotonic()
        try:
            connection.request("POST", path, body=json.dumps(body).encode("utf-8"),
                               headers={"Host": f"127.0.0.1:{self.server.port}", "Authorization": f"Bearer {self.app.token}",
                                        "Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            return response.status, {name.lower(): value for name, value in response.getheaders()}, json.loads(data), \
                time.monotonic() - started
        finally:
            connection.close()

    def session(self) -> tuple[dict, str]:
        """The Codex app's session, opened as its stdio peer opens one (``/mcp``): its headers, and the capability it
        hands its views."""
        app = secrets.token_urlsafe(32)
        mcp = {"Accept": "application/json, text/event-stream"}
        status, headers, answer, _ = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                                           "params": initialize_params(CODEX, CODEX_APP, app=app)}, mcp)
        self.assertEqual(status, 200, answer)
        return {**mcp, "Mcp-Session-Id": headers["mcp-session-id"]}, app

    def call(self, mcp: dict, name: str, arguments: dict) -> tuple[dict, float]:
        status, _, answer, seconds = self.request("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                           "params": {"name": name, "arguments": arguments}}, mcp)
        self.assertEqual(status, 200, answer)
        return answer["result"], seconds

    def test_a_sessions_open_of_a_document_still_read_holds_its_call_briefly_and_the_pages_as_before(self) -> None:
        from cad_server.viewer.documents import SERVE_HOLD_SECONDS
        from cad_server.viewer.http_app import Caller

        step = self.tmp / "slow.step"
        step.write_bytes(b"ISO-10303-21;\n")
        mcp, app = self.session()
        opened = {"path": str(step)}
        result, seconds = self.call(mcp, "cad_http", {
            "method": "POST", "url": "http://cad.invalid/api/v1/documents",
            "headers": {"x-cad-app": app, "x-cad-viewer": "1", "content-type": "application/json"},
            "body": base64.b64encode(json.dumps(opened).encode("utf-8")).decode("ascii")})
        reply = result["structuredContent"]
        self.assertEqual(reply["status"], 202, result)
        # Asked again a moment later, the call held no longer than the session's hold.
        brief_seconds, brief_retry = Caller.__dataclass_fields__["hold"].default
        self.assertEqual(json.loads(base64.b64decode(reply["body"]))["retryMs"], brief_retry)
        self.assertLess(seconds, SERVE_HOLD_SECONDS)
        (session,) = self.app.mcp().sessions.values()
        # The session's views are served by the engine's one router, the browser page's, as the session's own caller.
        self.assertIs(session.server.app, self.app.default_app())
        self.assertEqual(session.server.caller.hold, (brief_seconds, brief_retry))
        # The browser page's open of the same document waits as long as it did, and asks again at once.
        status, _, answer, seconds = self.request("/api/v1/documents", opened, {"x-cad-viewer": "1"})
        self.assertEqual((status, answer["retryMs"]), (202, 0), answer)
        self.assertGreaterEqual(seconds, SERVE_HOLD_SECONDS * 0.9)
        page = self.app.default_app().engine_documents
        self.assertEqual((page.hold_seconds, page.retry_ms), (SERVE_HOLD_SECONDS, 0))
        # A session is no page: the engine lists none for it.
        self.assertEqual([row["kind"] for row in self.app.sessions()], ["viewer", "mcp"])

    def test_what_a_view_watches_stays_watched_while_it_syncs(self) -> None:
        stl = self.tmp / "watched.stl"
        stl.write_bytes(b"solid t\nendsolid t\n")
        mcp, app = self.session()
        result, _ = self.call(mcp, "cad_open", {"source": str(stl)})
        read = result["_meta"]["dev.texttocad/document"]  # the page's alone: UI-only metadata
        self.assertNotIn(read["id"], self.server.watched())
        result, _ = self.call(mcp, "cad_sync", {"view": "v1", "surface": "agent", "app": app,
                                                "watch": {"documents": [read["id"]]}})
        [document] = [event["data"] for event in result["structuredContent"]["events"] if event["event"] == "document"]
        self.assertEqual(document["version"], read["version"])
        # Law 18: a document a view watches keeps its worker, for as long as the view syncs.
        self.assertIn(read["id"], self.server.watched())


def setUpModule() -> None:
    # The registry and cache of the engine this module starts are its own, never the developer's.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
