"""An MCP session's views wait on a document the engine is still reading only briefly, as the engine builds
each session (``cad_server.mcp.http``): a host relays every call its views make through a few slots, so a
call held as long as the browser page's would keep the others' model loads waiting. The browser page's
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

    def test_a_sessions_open_of_a_document_still_read_holds_its_call_briefly_and_the_pages_as_before(self) -> None:
        from cad_server.mcp.tunnel import ENGINE_HOLD_SECONDS, ENGINE_RETRY_MS
        from cad_server.viewer.documents import SERVE_HOLD_SECONDS

        step = self.tmp / "slow.step"
        step.write_bytes(b"ISO-10303-21;\n")
        # The Codex app's session, opened as its stdio peer opens one (``/mcp``), with the capability it hands its views.
        app = secrets.token_urlsafe(32)
        mcp = {"Accept": "application/json, text/event-stream"}
        status, headers, answer, _ = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                                           "params": initialize_params(CODEX, CODEX_APP, app=app)}, mcp)
        self.assertEqual(status, 200, answer)
        mcp["Mcp-Session-Id"] = headers["mcp-session-id"]
        opened = {"path": str(step)}
        call = {"name": "cad_http", "arguments": {"method": "POST", "url": "http://cad.invalid/api/v1/documents",
                                                  "headers": {"x-cad-app": app, "x-cad-viewer": "1", "content-type": "application/json"},
                                                  "body": base64.b64encode(json.dumps(opened).encode("utf-8")).decode("ascii")}}
        status, _, answer, seconds = self.request("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": call}, mcp)
        reply = answer["result"]["structuredContent"]
        self.assertEqual((status, reply["status"]), (200, 202), answer)
        # Asked again a moment later, the call held no longer than the session's hold.
        self.assertEqual(json.loads(base64.b64decode(reply["body"]))["retryMs"], ENGINE_RETRY_MS)
        self.assertLess(seconds, SERVE_HOLD_SECONDS)
        (session,) = self.app.mcp().sessions.values()
        documents = session.server.tunnel.app.engine_documents
        self.assertEqual((documents.hold_seconds, documents.retry_ms), (ENGINE_HOLD_SECONDS, ENGINE_RETRY_MS))
        # The browser page's open of the same document waits as long as it did, and asks again at once.
        status, _, answer, seconds = self.request("/api/v1/documents", opened, {"x-cad-viewer": "1"})
        self.assertEqual((status, answer["retryMs"]), (202, 0), answer)
        self.assertGreaterEqual(seconds, SERVE_HOLD_SECONDS * 0.9)
        page = self.app.default_app().engine_documents
        self.assertEqual((page.hold_seconds, page.retry_ms), (SERVE_HOLD_SECONDS, 0))


def setUpModule() -> None:
    # The registry and cache of the engine this module starts are its own, never the developer's.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
