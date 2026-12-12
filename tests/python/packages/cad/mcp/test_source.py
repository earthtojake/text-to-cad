"""A tool's source is a file or a link, read by the one resolver every command reads one by: a model's ``.xbf`` by
its absolute path, with no viewer running and with one, and the link of its page in this computer's viewer, the file
that page shows. The id in that link, given alone, names nothing: it is refused as any other word that is neither a
file nor a link is."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad._engine import record
from cad._engine.ids import file_id
from cad._mcp.stdio.transport import initialize_params
from cad._mcp.protocol import RequestContext
from cad._mcp.ui import AppPage
from tests.python.support import viewer_service
from tests.python.support.mcp_session import session

CODEX = {"name": "codex-mcp-client", "version": "0.159.0"}
CODEX_APP = {"host": "codex app-server", "renders": True}
# A whole .xbf, as a release of the engine wrote it: a show refuses one a read would (``Server._drawable``).
XBF = Path(__file__).resolve().parents[1] / "engine" / "fixtures" / "xbf9_plate.xbf"


class SourceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # A record of this test's own, which no viewer serves until a test starts one there.
        engine = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)
        self.addCleanup(shutil.rmtree, engine, True)
        self.env = {**os.environ, "CAD_RUNTIME_DIR": engine, "CAD_STATE_DIR": str(self.tmp / "state"),
                    "CAD_CACHE_DIR": str(self.tmp / "cache")}
        patched = mock.patch.dict(os.environ, self.env)
        patched.start()
        self.addCleanup(patched.stop)
        os.makedirs(engine, mode=0o700, exist_ok=True)
        self.xbf = self.tmp / "models" / "arm.xbf"
        self.xbf.parent.mkdir()
        self.xbf.write_bytes(XBF.read_bytes())
        self.ident = file_id(self.xbf)
        record.ids_append(self.ident, str(self.xbf))  # what the model's build says of it
        page = self.tmp / "app"
        page.mkdir()
        (page / "shell.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        self.server = session(self.tmp / "state", page=AppPage(page))
        with mock.patch.dict(os.environ, {"CAD_MCP_PRESENTATION": ""}):
            params = initialize_params({"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": CODEX},
                                       CODEX_APP)
        self.server.handle("initialize", params, None)

    def call(self, name: str, arguments: dict) -> dict:
        if name == "cad_sync":
            arguments = {**arguments, "app": self.server._app_token}
        return self.server.handle("tools/call", {"name": name, "arguments": arguments},
                                  RequestContext(1, {"threadId": "t"}))

    def shows_its_xbf(self, source: str) -> None:
        self.call("cad_sync", {"view": "v1", "surface": "tab"})
        shown = self.call("cad_show", {"source": source})
        self.assertFalse(shown.get("isError"), shown)
        self.assertEqual(shown["structuredContent"], {"delivered": 1, "view": "v1"})
        (event,) = self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"]["requests"]
        self.assertEqual((event["type"], event["launch"]["model"]), ("show", str(self.xbf)))

    def test_with_no_viewer_running(self) -> None:
        from cad._engine import client

        self.assertIsNone(client.request({"op": "pid"}, start=False))
        self.shows_its_xbf(str(self.xbf))

    def test_with_a_viewer_running(self) -> None:
        from cad._engine import client

        viewer_service.start(self.env, self.addCleanup)
        self.assertIsNotNone(client.request({"op": "pid"}, start=False))
        self.shows_its_xbf(str(self.xbf))
        # Its page's link, as the viewer prints it: the file that page shows.
        page = client.request({"op": "serve", "path": str(self.xbf)})["url"]
        self.assertIn(f"/p/{self.ident}", page)
        self.shows_its_xbf(page)

    def test_an_id_alone_is_refused_as_any_other_word_is(self) -> None:
        self.call("cad_sync", {"view": "v1", "surface": "tab"})
        for word in (self.ident, "bracket"):
            with self.subTest(word=word):
                for tool in ("cad_show", "cad_open"):
                    shown = self.call(tool, {"source": word})
                    self.assertTrue(shown["isError"], tool)
                    self.assertEqual(shown["content"][0]["text"], f"{word} is not an absolute path: name the model by "
                                                                  "its absolute path, or by a link to it.")
                # A verb tool's source the same: refused before its command runs.
                for tool, rest in (("cad_inspect", {}), ("cad_snapshot", {"out": str(self.tmp / "a.png")}),
                                   ("cad_export", {"dst": str(self.tmp / "a.step")}),
                                   ("cad_dfm", {"process": "printing"})):
                    refused = self.call(tool, {"source": word, **rest})
                    self.assertTrue(refused["isError"], tool)
                    self.assertIn(f"{tool}: source {word} is not an absolute path: name it by its absolute path, or "
                                  "by a link to it.", refused["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
