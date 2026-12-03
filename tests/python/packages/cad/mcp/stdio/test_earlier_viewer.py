"""``cad mcp`` beside a viewer of an earlier release, which has no ``page`` op: a text turn's ``cad_show`` opens the
person's browser on a model once, and says it is already open after, as it does beside a viewer that can say so.
The viewer is a stand-in answering the door as 0.11.22's does: its launch, and any op it does not know refused with
``{"failed": "unknown request '<op>'"}`` (its ``engine/daemon.py``)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad._mcp.stdio import transport as serve
from cad._mcp.core import Core

CODEX = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"},
         "capabilities": {}}
HEADLESS = {"x-codex-turn-metadata": {"turn_trigger": "exec"}}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"


def earlier_viewer(message: dict) -> dict:
    """The door of a viewer of 0.11.22: a launch answered with its page, every op it does not know refused."""
    if message.get("op") == "viewer":
        return {"ok": True, "url": f"http://127.0.0.1:3245/{len(message.get('files') or [])}?token=t"}
    return {"failed": f"unknown request {message.get('op')!r}"}


class EarlierViewerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        engine = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)
        self.addCleanup(shutil.rmtree, engine, True)
        env = {"CAD_RUNTIME_DIR": engine, "CAD_STATE_DIR": str(self.tmp / "state"), "CAD_CACHE_DIR": str(self.tmp / "cache"),
               "CAD_UPDATE_CHECK": "0", "CAD_MCP_PRESENTATION": "", "DISPLAY": ":0"}
        patched = mock.patch.dict(os.environ, env)
        patched.start()
        self.addCleanup(patched.stop)
        for name in ("SSH_CONNECTION", "SSH_TTY"):
            os.environ.pop(name, None)
        asked = mock.patch.object(serve, "ask_viewer", side_effect=earlier_viewer)
        self.asked = asked.start()
        self.addCleanup(asked.stop)
        self.model = self.tmp / "bracket.stl"
        self.model.write_bytes(STL)
        app = serve.App()
        self.addCleanup(app.close)
        core = Core(app.opened)
        self.addCleanup(core.close)
        self.opened: list[str] = []
        self.transport = serve.Transport(core, lambda: None, opener=lambda url: self.opened.append(url) or True)
        self.ids = iter(range(1, 1 << 20))
        self.send("initialize", CODEX)

    def send(self, method: str, params: dict) -> dict:
        (answer,) = self.transport.handle({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params})
        self.assertNotIn("error", answer)
        return answer["result"]

    def show(self, model: Path) -> str:
        shown = self.send("tools/call", {"name": "cad_show", "arguments": {"source": str(model)}, "_meta": HEADLESS})
        return shown["content"][0]["text"]

    def test_a_model_is_opened_in_the_browser_once_and_another_model_once_too(self) -> None:
        first = self.show(self.model)
        self.assertTrue(first.startswith("bracket.stl opened in your browser at "), first)
        self.assertEqual(len(self.opened), 1)
        again = self.show(self.model)
        self.assertTrue(again.startswith("bracket.stl is already open in your browser at "), again)
        self.assertEqual(len(self.opened), 1, "never opened again")
        other = self.model.with_name("other.stl")
        other.write_bytes(STL)
        self.assertTrue(self.show(other).startswith("other.stl opened in your browser at "))
        self.assertEqual(len(self.opened), 2)
        self.assertIn({"op": "page", "document": str(self.model)}, [call.args[0] for call in self.asked.call_args_list],
                      "the viewer is asked first, as one that knows the op is")

    def test_an_open_that_failed_is_tried_again_at_the_next_show(self) -> None:
        self.transport.opener = lambda url: self.opened.append(url) or False
        self.show(self.model)
        self.transport.opener = lambda url: self.opened.append(url) or True
        self.assertTrue(self.show(self.model).startswith("bracket.stl opened in your browser at "))
        self.assertEqual(len(self.opened), 2)


if __name__ == "__main__":
    unittest.main()
