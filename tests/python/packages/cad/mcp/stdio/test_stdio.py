"""``cad mcp`` as an agent app runs it: real processes, on state, cache and record folders of the test's own. One
protocol core answers the same conversation over stdio and over the viewer's ``/mcp`` route, with the viewer service
running there; and with none running, ``cad mcp`` serves the CAD app whole and starts none, its text host's
``cad_show`` saying that nothing was shown and opening nothing."""

from __future__ import annotations

import http.client
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote, urlsplit

from cad._engine.client import request
from cad._mcp.stdio.transport import initialize_params
from tests.python.support import viewer_service

CODEX = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"},
         "capabilities": {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}}}
# What a `codex exec` turn's call carries: the turn shows no app, so a show says nothing was shown.
HEADLESS = {"x-codex-turn-metadata": {"turn_trigger": "exec"}}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"
# A ``BROWSER`` that records each page it is given, and who gave it (its parent's pid), and opens nothing: none should be.
RECORDER = """import json, os, sys
with open({record!r}, 'a', encoding='utf-8') as out:
    out.write(json.dumps({{'pid': os.getppid(), 'url': sys.argv[1]}}) + '\\n')
"""
ANSWER_SECONDS = 120.0


class Stdio:
    """One ``cad mcp`` process, its host this test: a request written, its answer awaited (``ANSWER_SECONDS`` at most,
    the process killed past them)."""

    def __init__(self, test: unittest.TestCase, env: dict[str, str]) -> None:
        self.test = test
        self.process = subprocess.Popen([sys.executable, "-m", "cad._mcp.stdio"], env=env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        test.addCleanup(self.close)
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.ids = iter(range(1, 1 << 20))

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(json.loads(line))
        self.lines.put(None)

    def send(self, method: str, params: dict | None = None) -> dict:
        ident = next(self.ids)
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": ident, "method": method,
                                             "params": params or {}}).encode() + b"\n")
        self.process.stdin.flush()
        while True:
            try:
                message = self.lines.get(timeout=ANSWER_SECONDS)
            except queue.Empty:
                self.process.kill()
                self.test.fail(f"cad mcp did not answer {method}")
            self.test.assertIsNotNone(message, f"cad mcp exited during {method}")
            if message.get("id") == ident:
                return message

    def result(self, method: str, params: dict | None = None) -> dict:
        answer = self.send(method, params)
        self.test.assertNotIn("error", answer)
        return answer["result"]

    def tool(self, name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        return self.result("tools/call", {"name": name, "arguments": arguments or {}, "_meta": {"threadId": "t", **(meta or {})}})

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.test.assertEqual(self.process.wait(timeout=60), 0, "cad mcp leaves with its input")
            finally:
                if self.process.poll() is None:
                    self.process.kill()
                    self.process.wait()
        self.process.stdout.close()


def http_call(method: str, path: str, body: bytes = b"", headers: dict | None = None):
    """One request to the viewer's ``/mcp`` as an earlier release's relay sent it: at the endpoint the door names,
    with the page token it names."""
    endpoint = request({"op": "http"}, timeout=20)
    parsed = urlsplit(endpoint["url"])
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=60)
    try:
        connection.request(method, path, body=body, headers={**(headers or {}), "Authorization": "Bearer " + endpoint["token"]})
        response = connection.getresponse()
        return response.status, {name.lower(): value for name, value in response.getheaders()}, response.read()
    finally:
        connection.close()


class _CadMcp(unittest.TestCase):
    """A test's own folders, a model and a recording ``BROWSER``; a viewer service started there where ``viewer``."""

    viewer = True

    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-mcp-")))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        engine = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)  # a short door path
        self.addCleanup(shutil.rmtree, engine, True)
        os.chmod(engine, 0o700)
        page = self.tmp / "page"
        page.mkdir()
        for name in ("index.html", "shell.html"):  # the web viewer's page and the CAD app's shell
            (page / name).write_text("<!doctype html><title>test app</title>", encoding="utf-8")
        self.record = self.tmp / "opened.jsonl"
        browser = self.tmp / "browser"
        browser.write_text(f"#!{sys.executable}\n" + RECORDER.format(record=str(self.record)), encoding="utf-8")
        browser.chmod(0o755)
        # uv's tools of its own, none, which no `cad mcp` adds to.
        self.tools = self.tmp / "tools"
        self.env = viewer_service.watched({
            **os.environ, "CAD_RUNTIME_DIR": engine, "CAD_STATE_DIR": str(self.tmp / "state"),
            "CAD_CACHE_DIR": str(self.tmp / "cache"), "CAD_UPDATE_CHECK": "0",
            "CAD_VIEWER_DIST": str(page), "CAD_MCP_APP_DIR": str(page), "CAD_MCP_PRESENTATION": "tabs",
            "UV_TOOL_DIR": str(self.tools), "BROWSER": str(browser), "DISPLAY": ":0", "CI": ""},
            self.addCleanup, started=self.viewer)
        for name in ("SSH_CONNECTION", "SSH_TTY"):
            self.env.pop(name, None)
        patched = mock.patch.dict(os.environ, self.env)
        patched.start()
        self.addCleanup(patched.stop)
        self.model = self.tmp / "project" / "bracket.stl"
        self.model.parent.mkdir()
        self.model.write_bytes(STL)


class CadMcpTest(_CadMcp):
    def test_one_core_answers_the_same_conversation_over_stdio_and_over_the_viewer_s_route(self) -> None:
        stdio = Stdio(self, self.env)
        stdio.result("initialize", CODEX)
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        status, replied, body = http_call("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                                                      "params": initialize_params(CODEX)}).encode(), headers)
        self.assertEqual(status, 200, body)
        session = {**headers, "Mcp-Session-Id": replied["mcp-session-id"], "MCP-Protocol-Version": "2025-06-18"}
        self.addCleanup(http_call, "DELETE", "/mcp", headers={"Mcp-Session-Id": replied["mcp-session-id"]})

        def routed(ident: int, method: str, params: dict) -> dict:
            status, _, body = http_call("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": ident, "method": method,
                                                                    "params": params}).encode(), session)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        self.assertEqual(stdio.result("tools/list"), routed(2, "tools/list", {}))
        opened = {"name": "cad_open", "arguments": {"source": str(self.model)}, "_meta": {"threadId": "t"}}
        launches = [answer["structuredContent"]["launch"] for answer in (stdio.result("tools/call", opened),
                                                                          routed(3, "tools/call", opened))]
        self.assertEqual(launches[0], launches[1])
        self.assertEqual(launches[0]["model"], str(self.model))


class NoViewerTest(_CadMcp):
    """No viewer service runs, as on a computer where the agent app's plugin line is the only cad: ``cad mcp`` serves
    every part of the CAD app by itself and starts none."""

    viewer = False

    def test_cad_mcp_serves_the_app_with_no_viewer_and_starts_none(self) -> None:
        stdio = Stdio(self, {**self.env, "CAD_MCP_PRESENTATION": ""})
        stdio.result("initialize", CODEX)
        self.assertIn("cad_show", [tool["name"] for tool in stdio.result("tools/list")["tools"]])
        # A text turn's show (before any view calls back, which proves the app shows tabs): an answer, never an
        # error, that says nothing was shown and where the model's page is.
        shown = stdio.tool("cad_show", {"source": str(self.model)}, HEADLESS)
        self.assertNotIn("isError", shown)
        self.assertIn(f"`cad viewer --json {self.model}`", shown["content"][0]["text"])
        # A tab: its launch carries no viewer service's page, and the page's own reads are answered here.
        opened = stdio.tool("cad_open", {"source": str(self.model)})
        self.assertNotIn("browser", opened["structuredContent"]["launch"])
        token = opened["_meta"]["dev.texttocad/httpToken"]
        for url in ("/api/server", f"/api/documents?path={quote(str(self.model), safe='')}"):
            reply = stdio.tool("cad_http", {"method": "GET", "url": url, "headers": {"x-cad-app": token}})
            self.assertEqual(reply["structuredContent"]["status"], 200, url)
        link = stdio.tool("cad_http", {"method": "GET", "url": "/api/local/link", "headers": {"x-cad-app": token}})
        self.assertEqual(link["structuredContent"]["status"], 404, "no Copy link: the page's link is the viewer's")
        # Nothing started a viewer, nothing opened a browser, and nothing was installed with uv.
        self.assertIsNone(request({"op": "status"}, start=False))
        self.assertFalse(self.record.exists())
        self.assertFalse(self.tools.exists())


if __name__ == "__main__":
    unittest.main()
