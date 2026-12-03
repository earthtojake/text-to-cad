"""The engine's MCP sessions (``cad_server.mcp.http``) are served by its one router, the browser page's, each as its
own caller, and no session is a page: what a session's views watch stays watched while they sync (law 18)."""
from __future__ import annotations

import http.client
import json
import secrets
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from cad_mcp.serve import initialize_params

CODEX = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "codex-mcp-client", "version": "0.169.0"}}
CODEX_APP = {"host": "codex app-server", "renders": True}


class SessionHoldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from cad._engine.serve import Server
        from cad_server._internal.engine_host import http_factory

        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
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
        # The session's views are served by the engine's one router, the browser page's, as the session's own caller;
        # and a session is no page: the engine lists none for it.
        (session,) = self.app.mcp().sessions.values()
        self.assertIs(session.core.server.app, self.app.default_app())
        self.assertEqual(self.request("/api/home", {}, {"x-cad-viewer": "1"})[0], 400)  # the browser page's, refused
        self.assertEqual([row["kind"] for row in self.app.sessions()], ["viewer", "mcp"])


def setUpModule() -> None:
    # The registry and cache of the engine this module starts are its own, never the developer's.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
