"""What Codex is served, pinned: other hosts' support must not change a byte of it.

The server answers Codex (its client names itself ``codex-mcp-client``) with tab surfaces the agent
opens once and then drives. ``codex_contract.json`` records that conversation -- initialize, the
catalog, the resource, and the launches each surface returns -- with the engine's release, the page's
build and this run's paths replaced by placeholders. A change to Codex's side has to change that file on
purpose. A verb tool listed as the catalogue gives it (``cad._mcp.catalog``, which ``test_catalog.py`` holds to
its command's parser) is recorded by its name and ``"catalogue": "local"``, so a command's option changes the
catalogue alone.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from cad._mcp.catalog import listed
from cad._mcp.stdio.transport import initialize_params
from cad._mcp.protocol import RequestContext
from cad._mcp.server import Server
from cad._mcp.ui import AppPage
from tests.python.support.mcp_session import session

CONTRACT = Path(__file__).with_name("codex_contract.json")
CODEX_INITIALIZE = {"protocolVersion": "2025-06-18",
                    "capabilities": {"elicitation": {"form": {}, "url": {}}, "experimental": {"codex/auth-change": {}},
                                     "extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}},
                    "clientInfo": {"name": "codex-mcp-client", "title": "Codex", "version": "0.159.0"}}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"


def converse(tmp: Path) -> dict:
    """Codex's side of a session: what it is told, listed, served and launched."""
    bracket = tmp / "project" / "parts" / "bracket.stl"
    bracket.parent.mkdir(parents=True)
    bracket.write_bytes(STL)
    page = tmp / "app"
    page.mkdir()
    (page / "shell.html").write_text("<!doctype html><head><title>CAD</title></head>", encoding="utf-8")
    server = session(tmp / "state", page=AppPage(page))

    def call(name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        context = RequestContext(1, {"threadId": "t", **(meta or {})})
        return server.handle("tools/call", {"name": name, "arguments": arguments or {}}, context)

    initialized = server.handle("initialize", initialize_params(CODEX_INITIALIZE), None)
    initialized["serverInfo"]["version"] = "<version>"
    uri = server.handle("resources/list", {}, None)["resources"][0]["uri"]
    verbs = {tool["name"]: tool for tool in listed("local")}
    record = {
        "initialize": initialized,
        "tools": [{"name": tool["name"], "catalogue": "local"} if verbs.get(tool["name"]) == tool else tool
                  for tool in server.handle("tools/list", {}, None)["tools"]],
        "resources": server.handle("resources/list", {}, None)["resources"],
        "read": {key: value for key, value in server.handle("resources/read", {"uri": uri}, None)["contents"][0].items()},
        "launches": {
            "cad_home": call("cad_home"),
            "cad_open": call("cad_open", {"source": str(bracket)}),
            "cad_tab": call("cad_tab"),
            "cad_file": call("cad_file", {"file": {"name": "bracket.stl", "resourceUri": "x"}}, {"openai/resource": {"path": str(bracket)}}),
            # The tab cad_open launched, still opening: the show never waits for it, and says so.
            "cad_show": call("cad_show", {"source": str(bracket)}),
        },
    }
    for result in record["launches"].values():
        if "dev.texttocad/httpToken" in result.get("_meta", {}):
            result["_meta"]["dev.texttocad/httpToken"] = "<app-token>"
        read = result.get("_meta", {}).get("dev.texttocad/document")
        if isinstance(read, dict):  # its id (of this run's path) and its file's state on this disk
            read.update(id="<id>", version="<version>", files=[{**file, "version": "<version>"} for file in read["files"]])
        launch = (result.get("structuredContent") or {}).get("launch")
        if isinstance(launch, dict) and "version" in launch:  # this run's install, not the contract
            launch["version"] = "<version>"
        described = result.get("_meta", {}).get("dev.texttocad/server")
        if isinstance(described, dict):  # this run's engine and machine: which keys it says is the contract, not their values
            described.update({key: f"<{key}>" for key in described if key != "capabilities"})
            described["capabilities"] = {name: f"<{name}>" for name in described["capabilities"]}
        home = result.get("_meta", {}).get("dev.texttocad/home")
        if isinstance(home, dict):  # a digest of this run's state
            home["revision"] = "<revision>"
    text = json.dumps(record, indent=1, sort_keys=True).replace(str(tmp), "<tmp>")
    return json.loads(re.sub(r"ui://cad/[0-9A-Za-z.+_-]+/[0-9a-f]{16}/", "ui://cad/<release>/<build>/", text))


class CodexContractTest(unittest.TestCase):
    # The record is the exchange as text, its paths spelled as POSIX spells them under <tmp>. Windows
    # spells the same paths with a drive and (JSON-escaped) backslashes, so it cannot read as the
    # same text; the record is pinned where it was recorded, and the catalog test below runs everywhere.
    @unittest.skipIf(os.name == "nt", "the record spells its paths as POSIX does")
    def test_codex_is_served_exactly_what_it_was(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.assertEqual(converse(tmp), json.loads(CONTRACT.read_text(encoding="utf-8")))

    def test_the_processes_codex_starts_only_to_list_tools_are_served_the_same_catalog(self) -> None:
        # They advertise no UI extension; being Codex, they still get Codex's catalog, not the text one.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        server = session(tmp / "state", page=AppPage(tmp))
        server.handle("initialize", initialize_params({**CODEX_INITIALIZE, "capabilities": {"elicitation": {"form": {}, "url": {}}}}), None)
        names = [tool["name"] for tool in json.loads(CONTRACT.read_text(encoding="utf-8"))["tools"]]
        self.assertEqual([tool["name"] for tool in server.handle("tools/list", {}, None)["tools"]], names)


if __name__ == "__main__":
    unittest.main()
