"""The protocol core with no transport (``core.Core``): JSON-RPC messages in, the messages that answer them out, over
a session ``core.session`` opens on a router of the test's own. Nothing is read from or written to a stream or a
socket: the handshake, the catalog and each tool of Codex's, on a model file in the test's folder."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad_mcp.serve import initialize_params
from cad._telemetry.recorder import Recorder
from cad_server.mcp.core import INTERNAL, Core, session
from cad_server.mcp.sidebar import Views
from tests.python.support.mcp_session import router

CODEX = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"},
         "capabilities": {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}}}
CODEX_APP = {"host": "codex app-server", "renders": True}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"
TOOLS = ["cad_home", "cad_tab", "cad_file", "cad_open", "cad_show", "cad_view", "cad_screenshot", "cad_sync", "cad_http"]


class Analytics:
    """The app's recorder as a session counts its use: one per client, its settings in the test's folder."""

    def __init__(self, state: Path) -> None:
        self.state = state

    def of(self, _client: str | None) -> Recorder:
        return Recorder(path=self.state / "settings.json")


class CoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.model = self.tmp / "project" / "bracket.stl"
        self.model.parent.mkdir()
        self.model.write_bytes(STL)
        page = self.tmp / "app"
        page.mkdir()
        (page / "shell.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        app = router(self.tmp / "state")
        self.launched: list[dict] = []
        sidebar = Views(self.tmp / "sidebar.json")

        def launch(options: dict) -> dict:
            self.launched.append(options)
            return {"url": "http://127.0.0.1:1/page"}

        def opened(params: dict):
            return session(params, router=lambda: app, analytics=Analytics(self.tmp / "state"), launch=launch,
                           sidebar=sidebar)

        self.core = Core(opened)
        self.addCleanup(self.core.close)
        self.ids = iter(range(1, 1 << 20))

    def send(self, method: str, params: dict | None = None) -> dict:
        ident = next(self.ids)
        (answer,) = self.core.handle({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
        self.assertEqual(answer["id"], ident)
        return answer

    def result(self, method: str, params: dict | None = None) -> dict:
        answer = self.send(method, params)
        self.assertNotIn("error", answer)
        return answer["result"]

    def initialize(self) -> dict:
        with mock.patch.dict(os.environ, {"CAD_MCP_PRESENTATION": "", "CAD_MCP_APP_DIR": str(self.tmp / "app")}):
            return self.result("initialize", initialize_params(CODEX, CODEX_APP, app="a" * 43))

    def tool(self, name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        result = self.result("tools/call", {"name": name, "arguments": arguments or {},
                                            "_meta": {"threadId": "t", **(meta or {})}})
        self.assertFalse(result.get("isError"), (name, result))
        return result

    def test_a_session_begins_with_its_initialize_and_only_once(self) -> None:
        self.assertEqual(self.send("tools/list")["error"]["message"], "initialize first")
        self.assertEqual(self.result("ping"), {})
        self.assertEqual(self.initialize()["serverInfo"]["name"], "cad")
        self.assertEqual(self.send("initialize", CODEX)["error"]["message"], "initialize requires a new session")
        self.assertEqual(self.core.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}), [])
        self.assertEqual(self.core.handle({"jsonrpc": "2.0", "id": "asked", "result": {}}), [], "a response: none")
        self.assertEqual(self.core.handle([])[0]["error"]["code"], -32600)
        self.assertEqual(self.send("tools/call", None)["error"]["code"], -32602)
        self.assertEqual(self.send("does/not/exist")["error"]["code"], -32601)

    def test_a_failure_of_cad_s_own_is_said_in_its_words_never_a_traceback(self) -> None:
        self.initialize()
        with mock.patch.object(self.core.server, "handle", side_effect=KeyError("deep inside")), \
                self.assertLogs("cad_server.mcp", "ERROR"):
            self.assertEqual(self.send("tools/list")["error"], {"code": -32603, "message": INTERNAL})

    def test_the_catalog_and_each_tool_on_a_model(self) -> None:
        self.initialize()
        listed = [tool["name"] for tool in self.result("tools/list")["tools"]]
        self.assertEqual(sorted(listed), sorted(TOOLS))
        (resource,) = self.result("resources/list")["resources"]
        self.assertIn("<title>CAD</title>", self.result("resources/read", {"uri": resource["uri"]})["contents"][0]["text"])

        home = self.tool("cad_home")
        self.assertEqual(home["structuredContent"]["launch"]["page"], "home")
        opened = self.tool("cad_open", {"source": str(self.model)})
        self.assertEqual(opened["structuredContent"]["launch"]["model"], str(self.model))
        token = opened["_meta"]["dev.texttocad/httpToken"]
        self.assertEqual(token, "a" * 43, "the capability the transport said its views carry")
        self.assertEqual(self.tool("cad_tab")["structuredContent"]["launch"]["surface"], "tab")
        filed = self.tool("cad_file", {"file": {"name": "bracket.stl", "resourceUri": "x"}},
                          {"openai/resource": {"path": str(self.model)}})
        self.assertEqual(filed["structuredContent"]["launch"]["model"], str(self.model))
        # The sidebar's view syncs, and the agent reads it and shows the model in it.
        synced = self.tool("cad_sync", {"view": "v1", "surface": "agent", "model": str(self.model),
                                        "state": {"selection": ["bracket#f1"]}, "focused": True, "app": token})
        self.assertEqual(synced["structuredContent"].get("requests", []), [])
        (view,) = self.tool("cad_view")["structuredContent"]["views"]
        self.assertEqual(view["selection"], ["bracket#f1"])
        self.assertEqual(self.tool("cad_show", {"source": str(self.model)})["structuredContent"]["view"], "v1")
        with mock.patch("cad_server.mcp.server.OPENING_SECONDS", 0.0), mock.patch("cad_server.mcp.server.CAPTURE_SECONDS", 0.0):
            captured = self.result("tools/call", {"name": "cad_screenshot", "arguments": {},
                                                  "_meta": {"threadId": "t"}})
        self.assertIn("content", captured)
        # The page's own requests, through its tunnel to the router, the update button never among its facts.
        reply = self.tool("cad_http", {"method": "GET", "url": "/api/server", "headers": {"x-cad-app": token}})
        self.assertEqual(reply["structuredContent"]["status"], 200)
        import base64

        server = json.loads(base64.b64decode(reply["structuredContent"]["body"]))
        self.assertIsNone(server.get("update"), "the CAD app is never offered an update")


if __name__ == "__main__":
    unittest.main()
