"""The engine's one router serves the browser page and every MCP session at once (``cad._mcp.http``), each
session's requests as its own caller (``http_app.Caller``): on a real engine, with two sessions and the page
asking side by side, each session's use is counted by its own recorder and the page's by the page's, and a
session's reads never say a browser page shows a document."""
from __future__ import annotations

import base64
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad._mcp.stdio.transport import initialize_params

CODEX_APP = {"host": "codex app-server", "renders": True}
ROUNDS = 12


class SharedRouterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from cad._engine.serve import Server
        from cad._viewer.host import http_factory

        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.server = Server(http_factory=http_factory)
        cls.server.start()
        cls.addClassCleanup(cls.server.stop)
        cls.app = cls.server.http.app

    def request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict, dict]:
        """``(status, headers, body)`` of a request to the engine, as one of its own clients sends it."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=60)
        try:
            connection.request(method, path, body=None if body is None else json.dumps(body).encode("utf-8"),
                               headers={"Host": f"127.0.0.1:{self.server.port}", "Authorization": f"Bearer {self.app.token}",
                                        **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            return response.status, {name.lower(): value for name, value in response.getheaders()}, json.loads(data or b"null")
        finally:
            connection.close()

    def session(self, client: str, cwd: Path) -> tuple[dict, str]:
        """A session of agent app ``client`` whose agent works in ``cwd``, opened as its stdio peer opens one, and the
        capability its views carry, as a launch hands it over."""
        with mock.patch.dict(os.environ, {"CAD_MCP_PRESENTATION": "tabs"}):  # whatever the app, tabs (the development switch)
            params = initialize_params({"protocolVersion": "2025-11-25", "capabilities": {},
                                        "clientInfo": {"name": client, "version": "1.0"}}, CODEX_APP)
        params["_meta"]["dev.texttocad/transport"]["cwd"] = str(cwd)
        mcp = {"Accept": "application/json, text/event-stream"}
        status, headers, answer = self.request("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}, mcp)
        self.assertEqual(status, 200, answer)
        mcp = {**mcp, "Mcp-Session-Id": headers["mcp-session-id"]}
        status, _, answer = self.request("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                          "params": {"name": "cad_home", "arguments": {}}}, mcp)
        self.assertEqual(status, 200, answer)
        return mcp, answer["result"]["_meta"]["dev.texttocad/httpToken"]

    def through(self, session: tuple[dict, str], method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        """A request a session's view sends through ``cad_http``: its status and its body (JSON decoded)."""
        mcp, app = session
        headers = {"x-cad-app": app, **({"x-cad-viewer": "1", "content-type": "application/json"} if body is not None else {})}
        call = {"name": "cad_http", "arguments": {"method": method, "url": f"http://cad.invalid{path}", "headers": headers,
                                                  "body": base64.b64encode(json.dumps(body).encode() if body is not None else b"").decode()}}
        status, _, answer = self.request("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": call}, mcp)
        self.assertEqual(status, 200, answer)
        reply = answer["result"]["structuredContent"]
        data = base64.b64decode(reply.get("body") or "")
        if reply.get("encoding") == "gzip":
            import gzip
            data = gzip.decompress(data)
        return reply["status"], json.loads(data or b"null")

    def test_two_sessions_and_the_page_side_by_side_each_as_itself(self) -> None:
        folders = {name: self.tmp / name for name in ("one", "two", "page")}
        for name, folder in folders.items():
            folder.mkdir()
            (folder / f"{name}.stl").write_bytes(b"solid t\nendsolid t\n")
        (folders["page"] / "part.step").write_bytes(b"ISO-10303-21;\n")
        one, two = self.session("agent-one", folders["one"]), self.session("agent-two", folders["two"])
        self.app.launch({"start": str(folders["page"]), "files": [], "api_only": True})  # the page, launched in its own folder
        sessions = {ident: held.core.server for ident, held in self.app.mcp().sessions.items()}
        by_client = {server._app: server for server in sessions.values()}
        router = self.app.default_app()
        self.assertTrue(all(server.app is router for server in sessions.values()), "one router, every session's")
        # Each recorder counts the files its own views show, and nothing of the others'.
        counted: dict[str, list[str]] = {"agent-one": [], "agent-two": [], "page": []}
        recorders = {"agent-one": by_client["agent-one"].caller.analytics, "agent-two": by_client["agent-two"].caller.analytics,
                     "page": self.app.viewer_analytics}
        self.assertEqual(len({id(recorder) for recorder in recorders.values()}), 3)
        for name, recorder in recorders.items():
            patched = mock.patch.object(recorder, "opened", lambda path, _name=name: counted[_name].append(Path(path).name))
            patched.start()
            self.addCleanup(patched.stop)
        failures: list = []

        def asks(name: str, ask) -> threading.Thread:
            def run() -> None:
                try:
                    for _ in range(ROUNDS):
                        status, answer = ask("GET", "/api/server")
                        assert status == 200, (name, answer)
                        path = str(folders[name] / f"{name}.stl")
                        status, read = ask("GET", f"/api/documents?path={quote(path, safe='')}")
                        assert status == 200, (name, read)
                        assert ask("POST", "/api/home", {"action": "opened", "id": read["id"]})[0] == 200, name
                except BaseException as error:  # noqa: BLE001 - said on the test's thread
                    failures.append(error)
            return threading.Thread(target=run)

        def page(method: str, path: str, body: dict | None = None) -> tuple[int, object]:
            status, _, answer = self.request(method, path, body, {"x-cad-viewer": "1"} if body is not None else None)
            return status, answer

        threads = [asks("one", lambda *a: self.through(one, *a)), asks("two", lambda *a: self.through(two, *a)), asks("page", page)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        self.assertEqual(failures, [])
        self.assertEqual({name: set(files) for name, files in counted.items()},
                         {"agent-one": {"one.stl"}, "agent-two": {"two.stl"}, "page": {"page.stl"}})
        self.assertEqual([len(files) for files in counted.values()], [ROUNDS] * 3)
        # A session's read of a document is no browser page's; the page's event socket is.
        step = str(folders["page"] / "part.step")
        status, opened = self.through(one, "GET", f"/api/documents?path={quote(step, safe='')}")
        self.assertEqual(status, 200, opened)
        self.assertEqual(self.through(one, "GET", f"/api/documents/{opened['id']}")[0], 200)
        self.assertFalse(self.server.in_page(opened["id"]))
        from tests.python.support.event_socket import Socket

        events = Socket(self.server.port, headers={"Authorization": f"Bearer {self.app.token}"})
        self.addCleanup(events.close)
        events.watch([opened["id"]])
        events.until(lambda name, data: name == "document")
        self.assertTrue(self.server.in_page(opened["id"]))
        self.assertTrue(router.page, "the router is the page's: only a session's requests are not")


def setUpModule() -> None:
    # The registry and cache of the engine this module starts are its own, never the developer's.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
