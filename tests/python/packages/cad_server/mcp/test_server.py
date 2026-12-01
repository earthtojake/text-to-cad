"""`cad-mcp`: its catalog, the launches it computes, and the agent driving a view, for both kinds of host."""

from __future__ import annotations

import base64
import contextlib
import errno
import json
import ntpath
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad_server._internal.picker import FilePicker
from cad_server.viewer import reveal
from cad_mcp.browser import deliver
from cad_server.mcp.browser import OPEN, OPENED
from cad_mcp.shim import initialize_params
from cad_server.mcp.protocol import RequestContext, RpcError
from cad_server.mcp.server import _AGENT_TOOLS, NO_TOOLS_INSTRUCTIONS, UNPROVEN, Server, local_path, no_drive
from cad_server.mcp.tunnel import MAX_REPLY_BYTES
from cad_server.viewer.http_app import Caller
from cad_server.mcp.ui import AppPage
from tests.python.support.mcp_session import session
# A release's process: a checkout is a development build, never told of a release and sending nothing by default,
# unless it is told the version it runs as (``cad_server/_internal/editable.py``).
RELEASE = __import__("cad_server").__version__

CODEX = {"name": "codex-mcp-client", "title": "Codex", "version": "0.159.0"}
CLAUDE = {"name": "claude-ai", "version": "0.1.0"}
# What `codex exec` 0.163 sent with a tool call (measured), less its ids: the turn renders no app.
CODEX_EXEC_TURN = {"x-codex-turn-metadata": {"thread_source": "user", "turn_trigger": "exec", "sandbox": "seatbelt"}}
# The host the shim found among its parents (``host.launcher``): the Codex app's app server, and `codex exec`.
CODEX_APP = {"host": "codex app-server", "renders": True, "command": "codex -c features.code_mode_host=true app-server"}
CODEX_EXEC = {"host": "codex exec", "renders": False, "command": "codex exec --skip-git-repo-check"}
RENDERS_APPS = {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}}
OTHER_HOST = {"name": "some-desktop-app", "version": "0.1.0"}
CURSOR = {"name": "cursor-vscode", "version": "1.0.0"}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"
# The longest message a reply may make: its body's base64 and an envelope. 5.6 MB, under the
# 10 MiB the MCP TypeScript SDK's stdio reader stops at.
MESSAGE_BOUND = MAX_REPLY_BYTES * 4 // 3 + 4096
# What the page's client sends with every POST: the viewer refuses one without its header.
GUARDED = {"x-cad-viewer": "1", "content-type": "application/json"}


def as_codex_spells_it(path: str) -> str:
    """A local file's path as Codex's file tree hands it to ``cad_file``: on Windows, forward slashes
    and a slash before the drive (``/C:/Users/...``); elsewhere, the path itself."""
    return "/" + path.replace("\\", "/") if os.name == "nt" else path


PAGE_TOOLS = ("cad_sync",)


def greet(server: Server, client: dict, offered: dict | None = None, launcher: dict | None = None,
          presentation: str | None = None) -> dict:
    """The server's answer to ``client``'s initialize, through the shim's ``initialize_params``, with the
    development switch ``CAD_MCP_PRESENTATION`` set to ``presentation`` (unset with None)."""
    with mock.patch.dict(os.environ, {"CAD_MCP_PRESENTATION": presentation or ""}):
        params = initialize_params({"protocolVersion": "2025-06-18", "capabilities": offered or {}, "clientInfo": client}, launcher)
    return server.handle("initialize", params, None)


def as_page(server: Server, name: str, arguments: dict | None) -> dict:
    """A page tool's arguments as the page sends them: with its session's app capability, which
    its launch's metadata delivered (``createServer`` in apps/mcp)."""
    arguments = dict(arguments or {})
    if name in PAGE_TOOLS:
        arguments.setdefault("app", server._app_token)
    return arguments


class _Session(unittest.TestCase):
    """A server, a bracket in a project folder and a model elsewhere, greeted by ``client``."""

    client = CODEX
    offered: dict = {}
    launcher: dict | None = None
    presentation: str | None = None  # the development switch, ``CAD_MCP_PRESENTATION``
    viewer_url = None

    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))  # as the viewer spells every path (ids.canonical)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.workspace = self.tmp / "project"
        (self.workspace / "parts").mkdir(parents=True)
        (self.workspace / "parts" / "bracket.stl").write_bytes(STL)
        (self.tmp / "elsewhere").mkdir()
        (self.tmp / "elsewhere" / "loose.stl").write_bytes(STL)
        self.bracket = str(self.workspace / "parts" / "bracket.stl")
        self.loose = str(self.tmp / "elsewhere" / "loose.stl")
        page = self.tmp / "app"
        page.mkdir()
        (page / "shell.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        # What is opened in a browser, recorded and never opened: through the redirect file
        # (``browser_open``) in this test's own engine folder, on a machine with a display. A text
        # host's page is opened by the stdio peer (``call`` delivers each result as it does), the
        # card's Open in browser by the server (``browser_opener``).
        self.opened: list[str] = []
        engine = self.tmp / "opener"
        engine.mkdir(mode=0o700)
        from cad_mcp import browser as transport
        from cad_server.viewer import browser_open
        for patched in (mock.patch.dict(os.environ, {"CAD_ENGINE_DIR": str(engine)}),
                        mock.patch.object(browser_open, "display_refusal", return_value=None),
                        mock.patch.object(transport, "display_refusal", return_value=None)):
            patched.start()
            self.addCleanup(patched.stop)
        self.server = session(self.tmp / "state", page=AppPage(page), viewer_url=self.viewer_url,
                             browser_opener=lambda target: self.opened.append(target) or True)
        self.initialized = greet(self.server, self.client, self.offered, self.launcher, self.presentation)

    def record(self, target: str) -> bool:
        self.opened.append(target)
        return True

    def call(self, name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        """A tool's result as the host is given it: through the stdio peer, which opens what it asks
        and tells the server whether it opened (``tell``)."""
        context = RequestContext(1, {"threadId": "t", **(meta or {})})
        return deliver(self.server.handle("tools/call", {"name": name, "arguments": as_page(self.server, name, arguments)}, context),
                       self.record, self.tell)

    def tell(self, url: str, opened: bool) -> None:
        """The stdio peer's word on a page it was asked to open, on its session (``Proxy._tell``)."""
        self.server.notify(OPENED, {"url": url, "opened": opened})

    def launch(self, name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        return self.call(name, arguments, meta)["structuredContent"]["launch"]

    def http(self, method: str, url: str, body: bytes | dict = b"", headers: dict | None = None) -> tuple[int, dict | bytes]:
        """A request the page sends through ``cad_http``: its status, and its body (JSON decoded). A
        dict body is a JSON POST, with the header the page's client sends."""
        if isinstance(body, dict):
            body, headers = json.dumps(body).encode("utf-8"), {**GUARDED, **(headers or {})}
        reply = self.call("cad_http", {"method": method, "url": url, "headers": {"x-cad-app": self.server._app_token, **(headers or {})},
                                       "body": base64.b64encode(body).decode("ascii")})["structuredContent"]
        data = base64.b64decode(reply.get("body") or "")
        if reply.get("encoding") == "gzip":  # a large JSON body crosses the channel gzipped
            import gzip
            data = gzip.decompress(data)
        return reply["status"], json.loads(data) if reply["headers"].get("content-type", "").startswith("application/json") else data

    def poll_as(self, view: str, surface: str, answers: int, model: str | None = None, png: str = "iVBORw0KGgo=") -> threading.Thread:
        """A view syncing as the page does (every few milliseconds here): its first sync registers it
        and says what it shows; it answers ``answers`` captures with ``png``, each on the sync after it
        was asked."""
        state = {"model": model, "selection": [f"{model}#f:bracket.make_box1.1"]}
        first = self.call("cad_sync", {"view": view, "surface": surface, "model": model, "state": state})["structuredContent"]["requests"]

        def page() -> None:
            asked = 0
            pending = first
            answer: dict | None = None
            while asked < answers or answer is not None:
                sync = {"view": view, "surface": surface, "model": model, **({"capture": answer} if answer else {})}
                answer = None
                requests = pending or self.call("cad_sync", sync)["structuredContent"]["requests"]
                pending = []
                if not requests:
                    time.sleep(0.002)
                for request in requests:
                    asked += 1
                    answer = {"requestId": request["requestId"], "png": png}

        viewer = threading.Thread(target=page, daemon=True)
        viewer.start()
        return viewer


    def waited(self) -> threading.Event:
        """Set once a call is waiting for a view to sync into being (``ViewRegistry.wait`` found none yet)."""
        waiting = threading.Event()
        real = self.server.views.wait

        def wait(found, *, timeout):
            def looked():
                result = found()
                if result is None:
                    waiting.set()
                return result

            return real(looked, timeout=timeout)

        patched = mock.patch.object(self.server.views, "wait", wait)
        patched.start()
        self.addCleanup(patched.stop)
        return waiting

    def opens_later(self, view: str, surface: str, model: str) -> threading.Thread:
        """A view the host is still loading: it syncs for the first time once a call waits for it, then
        answers one capture."""
        waiting = self.waited()

        def load() -> None:
            if waiting.wait(10):
                self.poll_as(view, surface, 1, model).join(10)

        loading = threading.Thread(target=load, daemon=True)
        loading.start()
        self.addCleanup(loading.join, 10)
        return loading

    def syncs_later(self, view: str, surface: str, model: str) -> threading.Thread:
        """A tab the host is still loading: its first sync comes once a call waits for it."""
        waiting = self.waited()

        def load() -> None:
            if waiting.wait(10):
                self.call("cad_sync", {"view": view, "surface": surface, "model": model})

        loading = threading.Thread(target=load, daemon=True)
        loading.start()
        self.addCleanup(loading.join, 10)
        return loading


class TabServerTest(_Session):
    """Codex: tab surfaces the agent opens once and then drives."""

    launcher = CODEX_APP

    def test_http_app_authority_is_in_ui_metadata_and_scoped_to_its_session(self) -> None:
        launch = self.call("cad_tab")
        token = launch["_meta"]["dev.texttocad/httpToken"]
        self.assertNotIn(token, json.dumps({key: value for key, value in launch.items() if key != "_meta"}))
        other = session(self.tmp / "another", page=self.server.page)
        other.handle("initialize", initialize_params({"clientInfo": CODEX}), None)
        def request(url, headers=None, body=None, method="GET"):
            return self.call("cad_http", {"method": method, "url": url, "headers": headers or {},
                                         "body": base64.b64encode(json.dumps(body).encode()).decode() if body is not None else ""})
        # Refused before anything routes it, the range cache included.
        for url in ("/api/v1/server", "/api/v1/local/pick", "/api/v1/documents", "/api/v1/local/files?path=x", "/api/v1/settings",
                    "/api/v1/local/activity", "/api/v1/settings?share=true", "/app"):
            with self.subTest(url=url):
                blocked = request(url, {"x-cad-viewer": "1", "range": "bytes=0-20", "if-range": "guessed"})
                self.assertTrue(blocked["isError"])
                self.assertEqual(blocked["structuredContent"], {"refused": "capability"})  # why alone, nothing routed
        for bad in ("guessed", other._app_token):
            self.assertTrue(request("/api/v1/settings", {"x-cad-app": bad})["isError"])
        self.assertEqual(request("/api/v1/server", {"X-Cad-App": token})["structuredContent"]["status"], 200)
        # App opt-in still reaches the ordinary route and its cross-site guard.
        telemetry = {"telemetry": {"share": True}}
        self.assertEqual(request("/api/v1/settings", {"x-cad-app": token}, telemetry, "PUT")["structuredContent"]["status"], 403)
        with mock.patch.object(self.server.analytics, "choose", return_value={"saved": True}) as choose:
            reply = request("/api/v1/settings", {"x-cad-app": token, **GUARDED}, telemetry, "PUT")
            self.assertEqual(reply["structuredContent"]["status"], 200)
            choose.assert_called_once_with(True, by="app")
        # Removed settings routes have exactly the unknown-route behavior, even with a stale file.
        settings = self.tmp / "settings.json"
        settings.write_text('{"features":{"quickEdit":false}}', encoding="utf-8")
        with mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp)}):
            for method, expected in (("GET", 404), ("POST", 404)):
                self.assertEqual(request("/api/v1/features", {"x-cad-app": token, **GUARDED}, method=method)["structuredContent"]["status"], expected)

    def test_the_page_tools_answer_only_the_page_that_holds_the_session_s_capability(self) -> None:
        # The host is asked to keep app-only tools from the model; the server does not rely on it.
        other = session(self.tmp / "another", page=self.server.page)
        other.handle("initialize", initialize_params({"clientInfo": CODEX}), None)
        context = RequestContext(1, {"threadId": "t"})
        calls = (("cad_sync", {"view": "v9", "surface": "tab", "state": {"selection": ["forged"]}}),
                 ("cad_sync", {"view": "v9", "surface": "tab", "capture": {"requestId": "r1", "png": "iVBORw0KGgo="}}))
        for name, arguments in calls:
            for token in (None, "", "guessed", other._app_token):
                with self.subTest(name=name, token=token):
                    sent = arguments if token is None else {**arguments, "app": token}
                    refused = self.server.handle("tools/call", {"name": name, "arguments": sent}, context)
                    self.assertTrue(refused["isError"])
        self.assertNotIn("v9", self.server.views)
        self.assertEqual(self.call("cad_sync", {"view": "v9", "surface": "tab"})["structuredContent"], {"requests": []})
        self.assertIn("v9", self.server.views)

    def test_the_catalog_names_every_surface_and_keeps_page_tools_from_the_agent(self) -> None:
        tools = {tool["name"]: tool for tool in self.server.handle("tools/list", {}, None)["tools"]}
        meta = {name: tool.get("_meta", {}) for name, tool in tools.items()}
        entrypoints = {name: value["openai/ui"]["entrypoints"][0]["type"] for name, value in meta.items()
                       if "entrypoints" in value.get("openai/ui", {})}
        self.assertEqual(entrypoints, {"cad_home": "global", "cad_tab": "thread", "cad_file": "file"})
        agent = {name for name, value in meta.items() if value.get("ui", {}).get("visibility") != ["app"]}
        self.assertEqual(agent, {"cad_open", "cad_show", "cad_view", "cad_screenshot"})
        # The page's own: its sync, which carries its answer to a capture, and the viewer's routes, which carry the rest.
        page = {name for name, value in meta.items() if value.get("ui", {}).get("visibility") == ["app"]} - set(entrypoints)
        self.assertEqual(page, {"cad_sync", "cad_http"})
        # All but the page's requests (its library, settings and telemetry answer among them) read.
        self.assertEqual([name for name, tool in tools.items() if not tool["annotations"]["readOnlyHint"]], ["cad_http"])
        uri = tools["cad_home"]["_meta"]["ui"]["resourceUri"]
        self.assertRegex(uri, r"^ui://cad/[0-9A-Za-z.+_-]+/[0-9a-f]{16}/app\.html$")
        self.assertEqual(tools["cad_open"]["_meta"]["ui"]["resourceUri"], uri)
        read = self.server.handle("resources/read", {"uri": uri}, None)["contents"][0]
        self.assertEqual((read["mimeType"], read["text"]), ("text/html;profile=mcp-app", "<!doctype html><title>CAD</title>"))
        # The page's capability rides a launch's result alone: no tool's metadata, nor the page, carries it.
        self.assertNotIn(self.server._app_token, json.dumps(self.server.handle("tools/list", {}, None)))
        self.assertNotIn(self.server._app_token, json.dumps(read))

    def test_no_page_and_no_launch_says_a_newer_release_is_out(self) -> None:
        """``/api/v1/server`` and each launch carry the release this server runs and no ``notice`` or ``update`` (what
        the pages of 0.10.0 to 0.11.11 read), whatever the feed as last read says, for every session alike (a
        launcher's ``pin`` is read for nothing); the update button's state, ``cadUpdate``, is none where cad cannot
        update itself (a checkout, no global install)."""
        import cad_server
        from cad_server import updates

        with mock.patch.object(updates, "feed", return_value={"latest": "99.0.0"}), \
                mock.patch.dict(os.environ, {"CAD_UPDATE_CHECK": ""}):
            read = self.http("GET", "/api/v1/server")[1]
            self.assertEqual(read["release"], cad_server.__version__)
            self.assertFalse({"notice", "update"} & set(read))
            self.assertIsNone(read["cadUpdate"])
            self.assertNotIn("notice", self.launch("cad_home"))
            self.assertNotIn("cadUpdate", self.launch("cad_home"))
            self.assertNotIn("notice", self.launch("cad_open", {"source": self.bracket}))
            store = session(self.tmp / "state", app=self.server.app, page=self.server.page)
            params = initialize_params({"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": CODEX})
            params["_meta"]["dev.texttocad/transport"]["pin"] = {"channel": "codex"}  # what PR #835's launchers said
            store.handle("initialize", params, None)
            launch = store.handle("tools/call", {"name": "cad_home", "arguments": {}}, RequestContext(1, {"threadId": "s"}))
            self.assertNotIn("notice", launch["structuredContent"]["launch"])

    def test_an_agent_names_a_model_by_its_absolute_path_and_a_tab_reopens_on_it(self) -> None:
        result = self.call("cad_open", {"source": self.bracket})
        opened = result["structuredContent"]["launch"]
        self.assertEqual({key: opened[key] for key in ("protocol", "page", "model", "surface")},
                         {"protocol": 11, "page": "viewer", "model": self.bracket, "surface": "agent"})
        # What the model reads of a launch: which view, of what, by which release; nothing of this computer's.
        self.assertEqual(sorted(opened), ["model", "page", "protocol", "surface", "version"])
        # Its document's read, as the page's own first read of it answers, so the view's first request is for its
        # bytes: in the result's UI-only metadata, beside the capability, never where the model reads the result.
        read = self.http("GET", f"/api/documents?path={quote(self.bracket, safe='')}")[1]
        self.assertEqual(result["_meta"]["dev.texttocad/document"], read)
        self.assertNotIn(read["id"], json.dumps({key: value for key, value in result.items() if key != "_meta"}))
        # What the page starts on beside it, in the same metadata: the engine's description as it answers this session,
        # what it does for the page as data -- one chooser of a file or a folder where the computer has one (a Mac's: the
        # home's Import is one button), a file manager Reveal can open (the file menus offer Reveal only where it does).
        described = result["_meta"]["dev.texttocad/server"]
        self.assertEqual(described, self.http("GET", "/api/server")[1])
        self.assertEqual(described["capabilities"]["pickAny"], described["capabilities"]["pick"] and sys.platform == "darwin")
        self.assertEqual(described["capabilities"]["reveal"], reveal.available())
        self.assertNotIn("dev.texttocad/home", result["_meta"], "a document's launch carries no home")
        # The thread's tab reopens on what the thread last opened.
        self.assertEqual(self.launch("cad_tab")["model"], self.bracket)
        refused = self.call("cad_open", {"source": "parts/bracket.stl"})
        self.assertTrue(refused["isError"])
        self.assertIn("is not an absolute path", refused["content"][0]["text"])
        # A file the host hands over is shown alone: the host's own file tree is its navigation.
        handed = self.launch("cad_file", {"file": {"name": "loose.stl", "resourceUri": "codex-resource://app-1"}},
                             {"openai/resource": {"path": as_codex_spells_it(self.loose)}})
        self.assertEqual((handed["model"], handed["surface"]), (self.loose, "file"))
        # A launch adds nothing to the library: the view does, once the model is on screen.
        self.assertEqual(self.server.app.library.read()["files"], {})

    def test_a_bad_path_is_the_tools_answer_not_a_protocol_error(self) -> None:
        missing = self.call("cad_open", {"source": str(self.workspace / "parts" / "nope.step")})
        self.assertTrue(missing["isError"])
        self.assertIn("No file at", missing["content"][0]["text"])
        (self.workspace / "notes.txt").write_text("x", encoding="utf-8")
        self.assertIn("is not one", self.call("cad_open", {"source": str(self.workspace / "notes.txt")})["content"][0]["text"])
        # A script is no document: refused as any file CAD does not open is, by cad_open and cad_show.
        script = self.workspace / "parts.py"
        script.write_text("print(1)\n", encoding="utf-8")
        for tool in ("cad_open", "cad_show"):
            self.assertIn("is not one", self.call(tool, {"source": str(script)})["content"][0]["text"], tool)
            self.assertIn("No file at", self.call(tool, {"source": f"{script}::cube"})["content"][0]["text"], tool)

    def test_native_board_is_shown_and_reread_through_the_file_service(self) -> None:
        from tests.python.support.kicad_board import BOARD, write_board

        board = write_board(self.workspace)
        self.call("cad_sync", {"view": "v1", "surface": "tab"})
        shown = self.call("cad_show", {"source": str(board)})
        self.assertEqual(shown["structuredContent"], {"delivered": 1, "view": "v1"})
        event, = self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"]["requests"]
        self.assertEqual(event["launch"]["model"], str(board))
        status, opened = self.http("POST", "/api/v1/documents", {"path": str(board)})
        self.assertEqual((status, opened["kind"]), (201, "kicad_pcb"))
        def read():
            # The page plots the board itself: it lists the project's files and reads each by its name, through the
            # call, as it reads every route.
            status, listing = self.http("GET", f"{opened['api']}/project")
            self.assertEqual((status, [entry["name"] for entry in listing["files"]]), (200, ["blinky.kicad_pcb"]))
            status, data = self.http("GET", f"{opened['api']}/source?name=blinky.kicad_pcb")
            self.assertEqual(status, 200)
            return listing["version"], data

        first = read()
        self.assertEqual(first[1], board.read_bytes())
        board.write_text(BOARD.replace('(width 1) (layer "F.Cu") (net "VBUS")',
                                       '(width 0.5) (layer "F.Cu") (net "VBUS")'), encoding="utf-8")
        changed = read()
        self.assertEqual(changed[1], board.read_bytes())
        self.assertNotEqual(first[0], changed[0], "a saved board is its project's new version")
        self.assertEqual(self.opened, [])

    def test_cad_show_reaches_the_polling_view_without_opening_one(self) -> None:
        self.assertEqual(self.call("cad_show", {"source": self.bracket})["structuredContent"], {"delivered": 0})
        # A sync answers at once: the first registers the view, the next carries what was sent since.
        self.assertEqual(self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"], {"requests": []})
        shown = self.call("cad_show", {"source": self.bracket})
        self.assertEqual(shown["structuredContent"], {"delivered": 1, "view": "v1"})
        (event,) = self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"]["requests"]
        self.assertEqual((event["type"], event["launch"]["model"]), ("show", self.bracket))

    def test_a_tabs_launches_and_shows_carry_their_page_for_open_in_browser_and_the_file_handlers_none(self) -> None:
        asked = []

        def page(model=None) -> str:
            asked.append(model)
            return f"http://127.0.0.1:3245/{'doc' if model else ''}?token=t"

        self.server._viewer_url = page
        # The sidebar's home, the thread's tab and the agent's: each the page of what it shows, and no
        # engine origin (a tab's card always has its channel).
        for name, arguments, url in (("cad_home", {}, "http://127.0.0.1:3245/?token=t"),
                                     ("cad_open", {"source": self.bracket}, "http://127.0.0.1:3245/doc?token=t"),
                                     ("cad_tab", {}, "http://127.0.0.1:3245/doc?token=t")):
            launch = self.launch(name, arguments)
            self.assertEqual((launch.get("browser"), "engine" in launch), (url, False), name)
        # A show the sync carries to a tab carries its page too.
        self.call("cad_sync", {"view": "v1", "surface": "tab"})
        self.call("cad_show", {"source": self.loose, "view": "v1"})
        (event,) = self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"]["requests"]
        self.assertEqual((event["launch"]["model"], event["launch"]["browser"]), (self.loose, "http://127.0.0.1:3245/doc?token=t"))
        # A show the sync carries is the page's alone: it carries the document's read itself.
        self.assertEqual(event["launch"]["document"]["local"]["path"], self.loose.replace(os.sep, "/"))
        # The file handler shows its file alone, with no Open in browser: no page is asked for it.
        before = len(asked)
        launch = self.launch("cad_file", {"file": {"name": "bracket.stl", "resourceUri": "x"}}, {"openai/resource": {"path": self.bracket}})
        self.assertEqual((launch["surface"], "browser" in launch, "engine" in launch, len(asked)), ("file", False, False, before))

    def test_a_tool_0_11_10_removed_answers_with_its_command_and_is_never_listed(self) -> None:
        # A session opened before the update still holds them: its agent is told the command, not "unknown tool".
        listed = [tool["name"] for tool in self.server.tools()]
        context = RequestContext(1, {"threadId": "t"})
        with mock.patch.object(self.server.analytics, "called") as counted:
            for name, command in (("cad_export", "`cad export <file> <out>`"),
                                  ("cad_snapshot", "`cad snapshot <file> <out.png>`"),
                                  ("cad_inspect", "`cad inspect <file> [ref]`")):
                with self.subTest(name=name):
                    self.assertNotIn(name, listed)
                    answered = self.server.handle("tools/call", {"name": name, "arguments": {"source": "x"}}, context)
                    self.assertTrue(answered["isError"])
                    [text] = answered["content"]
                    self.assertIn("removed in cad 0.11.10", text["text"])
                    self.assertIn(command, text["text"])
                    self.assertNotIn("skill", text["text"])
        # Counted as the caller's call naming no tool of cadgen's, never as the system's failure.
        self.assertEqual({call.args for call in counted.call_args_list}, {("cad_unknown", False, "bad_request")})
        with self.assertRaisesRegex(RpcError, "unknown tool 'cad_render'") as refused:
            self.server.handle("tools/call", {"name": "cad_render", "arguments": {}}, context)
        self.assertEqual(refused.exception.code, -32602)

    def test_the_hosts_file_view_shows_the_file_it_opened_and_nothing_the_agent_shows(self) -> None:
        self.call("cad_sync", {"view": "f1", "surface": "file", "model": self.bracket})
        # The agent reads it by its id...
        (view,) = self.call("cad_view")["structuredContent"]["views"]
        self.assertEqual((view["view"], view["surface"]), ("f1", "file"))
        # ...but shows nothing in it: unnamed, a show finds no viewer; named, it is refused, unless
        # the view shows that file already.
        self.assertEqual(self.call("cad_show", {"source": self.loose})["structuredContent"], {"delivered": 0})
        refused = self.call("cad_show", {"source": self.loose, "view": "f1"})
        self.assertTrue(refused["isError"])
        self.assertIn("shows that file alone", refused["content"][0]["text"])
        self.assertEqual(self.call("cad_show", {"source": self.bracket, "view": "f1"})["structuredContent"], {"delivered": 0, "view": "f1"})
        self.assertEqual(self.call("cad_sync", {"view": "f1", "surface": "file", "model": self.bracket})["structuredContent"]["requests"], [])

    def test_the_agent_reads_and_captures_what_the_open_view_shows(self) -> None:
        self.assertTrue(self.call("cad_screenshot")["isError"])
        model = self.bracket
        state = {"model": model, "selection": [f"{model}#f:bracket.make_box1.1"]}
        viewer = self.poll_as("v1", "tab", 1, model)
        # What the view said it shows on its sync, answered at once: nothing asks the view.
        self.assertEqual(self.call("cad_view")["structuredContent"], {"views": [{"view": "v1", "surface": "tab", **state}]})
        shot = self.call("cad_screenshot")
        viewer.join(10)
        self.assertFalse(viewer.is_alive())
        self.assertEqual(shot["content"][0], {"type": "image", "data": "iVBORw0KGgo=", "mimeType": "image/png"})
        self.assertEqual(shot["structuredContent"], {"view": "v1", "model": model})

    def test_a_capture_right_after_cad_open_waits_for_the_tab_to_open(self) -> None:
        # An agent opens a tab and captures it at once, before the host has loaded it: the capture
        # waits for its first sync rather than saying no viewer is open.
        self.call("cad_open", {"source": self.bracket})
        self.opens_later("v1", "agent", self.bracket)
        shot = self.call("cad_screenshot")
        self.assertNotIn("isError", shot)
        self.assertEqual(shot["structuredContent"], {"view": "v1", "model": self.bracket})

    def test_the_tunnel_serves_the_viewer_by_absolute_path_and_keeps_the_hosts_effects_the_hosts(self) -> None:
        # A model under a hidden folder, as an agent's worktree is: shown all the same.
        hidden = self.tmp / "elsewhere" / ".worktree"
        hidden.mkdir()
        (hidden / "part.stl").write_bytes(STL)
        part = str(hidden / "part.stl")
        status, found = self.http("GET", f"http://cad.invalid/api/documents?path={quote(part, safe='')}")
        self.assertEqual((status, found["local"]["path"]), (200, part.replace(os.sep, "/")))
        self.assertEqual(self.http("GET", f"/api/documents/{found['id']}/file?name=part.stl"), (200, STL))
        # A folder opened as a project lists its files, the hidden folder's left out; the home lists it.
        status, opened = self.http("POST", "/api/projects", {"path": str(self.tmp / "elsewhere")})
        self.assertEqual((status, opened["project"]["name"]), (201, "elsewhere"))
        status, project = self.http("GET", f"/api/home?place=project%2F{opened['project']['id']}")
        self.assertEqual((status, [row["name"] for row in project["rows"]]), (200, ["loose.stl"]))
        self.assertEqual([found["id"] for found in self.http("GET", "/api/home?place=projects")[1]["projects"]], [opened["project"]["id"]])
        self.assertEqual(self.http("GET", "/api/documents?path=parts%2Fbracket.stl")[0], 400)
        # A view copies through its host's frame, and no view stops a viewer (this app has no shutdown);
        # nothing outside the API and the CAD app's module is the tunnel's.
        self.assertEqual([self.http("POST", path, {})[0] for path in ("/api/local/clipboard", "/api/shutdown", "/index.html")],
                         [404, 404, 404])
        # A fresh link (a card's Copy link) passes the tunnel to the app, which answers it where it can
        # make one (the engine's, ``mcp/http.py``): none here, and with one, its answer.
        self.assertEqual(self.http("GET", "/api/local/link")[0], 404)
        with mock.patch.object(self.server.tunnel.app, "issue_link", lambda: {"link": "1.mac", "expires": 1}):
            self.assertEqual(self.http("GET", "/api/local/link"), (200, {"link": "1.mac", "expires": 1}))

    def test_a_view_keeps_the_library_and_the_persons_settings_in_this_servers_own(self) -> None:
        # The model on screen joins the library this server lists on the home (each path in this
        # platform's spelling), and is counted once, here.
        read = self.http("GET", f"/api/documents?path={quote(self.bracket, safe='')}")[1]
        with mock.patch.object(self.server.analytics, "opened") as counted:
            status, opened = self.http("POST", "/api/home", {"action": "opened", "id": read["id"]})
        self.assertEqual((status, opened["row"]["path"]), (200, self.bracket.replace(os.sep, "/")))
        counted.assert_called_once()
        # The home's launch carries Recents' read, in its UI-only metadata: the model never reads a person's files.
        home = self.call("cad_home")
        self.assertEqual([row["path"] for row in home["_meta"]["dev.texttocad/home"]["rows"]], [self.bracket.replace(os.sep, "/")])
        self.assertNotIn(Path(self.bracket).name, json.dumps({key: value for key, value in home.items() if key != "_meta"}))
        # Its picture, kept at the version read and read again by its document's id.
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(64)).decode("ascii")
        row = self.http("POST", "/api/home", {"action": "picture", "id": read["id"], "png": png, "version": read["files"][0]["version"]})[1]["row"]
        self.assertEqual(self.http("GET", f"/api/documents/{read['id']}/thumbnail?v={row['picture']}"), (200, base64.b64decode(png)))
        # The home's Open, and the person's answer on the app menu's Share anonymous usage data: the CAD app's own.
        with mock.patch.object(FilePicker, "choose", return_value=self.loose):
            self.assertEqual(self.http("POST", "/api/local/pick", {}), (200, {"path": self.loose.replace(os.sep, "/")}))
        with mock.patch.object(self.server.analytics, "choose", return_value={}) as answered:
            self.assertEqual(self.http("PUT", "/api/settings", {"telemetry": {"share": False}})[0], 200)
        answered.assert_called_once_with(False, by="app")

    def test_a_sync_carries_the_engines_events_since_its_cursor(self) -> None:
        read = self.call("cad_open", {"source": self.bracket})["_meta"]["dev.texttocad/document"]
        watch = {"documents": [read["id"]], "places": ["recents"]}

        def sync(**extra) -> dict:
            return self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": watch, **extra})["structuredContent"]

        # The first answer is what each thing watched is now, as a page's event stream says first: the engine, the
        # document's files (the listing its read carries), the place's revision, the settings.
        first = sync()
        said = {event["event"]: event["data"] for event in first["events"]}
        self.assertEqual(said["document"], {"id": read["id"], "version": read["version"], "files": read["files"]})
        self.assertEqual(set(said), {"engine", "document", "home", "settings"})
        self.assertEqual((said["home"]["place"], first["requests"]), ("recents", []))
        # Nothing changed since its cursor: nothing comes, and a cursor to read from next.
        quiet = sync(cursor=first["cursor"])
        self.assertEqual(quiet["events"], [])
        # The file written: its document's event, once, as it is now.
        Path(self.bracket).write_bytes(STL.replace(b"vertex 1 0 0", b"vertex 2 0 0"))
        cursor, moved, deadline = quiet["cursor"], [], time.monotonic() + 10
        while not moved and time.monotonic() < deadline:
            answer = sync(cursor=cursor)
            cursor, moved = answer["cursor"], [event for event in answer["events"] if event["event"] == "document"]
        [document] = moved
        self.assertNotEqual(document["data"]["version"], read["version"])
        self.assertEqual(document["data"]["files"][0]["size"], Path(self.bracket).stat().st_size)
        # A cursor given for other things watched, or by another engine, reads as none: what each is now.
        for other, cursor in (({"documents": [], "places": ["recents"]}, cursor), (watch, "elsewhere.7.x")):
            answer = self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": other, "cursor": cursor})["structuredContent"]
            self.assertIn("engine", [event["event"] for event in answer["events"]])
        # A name the engine refuses is said, one at a time, the others watched and answered; and the agent's requests
        # still reach the view.
        self.server.views.post(["v1"], {"type": "show", "model": "/a.step"})
        refused = self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": {
            "documents": ["parts/bracket.stl", read["id"]], "places": ["elsewhere"], "exports": ["no-such-job"]}})
        self.assertFalse(refused.get("isError"))
        answered = refused["structuredContent"]
        self.assertEqual([(entry["kind"], entry["name"]) for entry in answered["watchError"]],
                         [("document", "parts/bracket.stl"), ("place", "elsewhere"), ("export", "no-such-job")])
        self.assertIn("not a document id", answered["watchError"][0]["error"])
        self.assertIn("document", [event["event"] for event in answered["events"]])
        self.assertEqual([request["type"] for request in answered["requests"]], ["show"])
        malformed = self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": {"documents": "x"}})["structuredContent"]
        self.assertEqual([entry["kind"] for entry in malformed["watchError"]], ["watch"])
        # A view that watches nothing is told nothing of the engine.
        self.assertEqual(self.call("cad_sync", {"view": "v1", "surface": "tab"})["structuredContent"], {"requests": []})

    def test_a_view_reads_the_home_through_its_tunnel_and_hears_each_change_on_its_sync(self) -> None:
        from cad.engine.ids import file_id

        status, home = self.http("GET", "/api/home?place=recents")
        self.assertEqual((status, home["rows"]), (200, []))
        watch = {"places": ["recents"]}

        def sync(**extra) -> dict:
            return self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": watch, **extra})["structuredContent"]

        # The first answer says the place's revision: the one its read answered.
        first = sync()
        said = {event["event"]: event["data"] for event in first["events"]}
        self.assertEqual(said["home"], {"place": "recents", "revision": home["revision"]})
        # The view's change, through its tunnel: its next sync says the place's new revision, the one its read answers.
        self.assertEqual(self.http("GET", f"/api/documents?path={quote(self.bracket)}")[0], 200)  # its page, opened
        status, changed = self.http("POST", "/api/home", {"action": "star", "id": file_id(self.bracket)})
        self.assertEqual((status, changed["row"]["starred"], changed["row"]["path"]),
                         (200, True, self.bracket.replace(os.sep, "/")))
        cursor, moved, deadline = first["cursor"], [], time.monotonic() + 10
        while not moved and time.monotonic() < deadline:
            answer = sync(cursor=cursor)
            cursor, moved = answer["cursor"], [event for event in answer["events"] if event["event"] == "home"]
        [event] = moved
        status, home = self.http("GET", "/api/home?place=recents")
        self.assertEqual((event["data"]["revision"], [row["id"] for row in home["rows"]]),
                         (home["revision"], [file_id(self.bracket)]))
        # A place has one name: another spelling of one is refused by name, and the rest are answered.
        other = f"project/{file_id(self.workspace)}/"
        refused = self.call("cad_sync", {"view": "v1", "surface": "tab", "watch": {"places": ["recents", other]}})["structuredContent"]
        self.assertEqual([(entry["kind"], entry["name"]) for entry in refused["watchError"]], [("place", other)])
        self.assertEqual(self.http("GET", f"/api/home?place={other}")[0], 400)
        # What the engine does for the view's own server: open the web viewer's page in the person's browser.
        status, server = self.http("GET", "/api/server")
        self.assertEqual((status, server["capabilities"]["openInBrowser"]), (200, True))

    def test_the_sidebar_and_a_tab_with_nothing_to_show_open_the_home(self) -> None:
        read = self.http("GET", f"/api/documents?path={quote(self.bracket, safe='')}")[1]
        self.http("POST", "/api/home", {"action": "opened", "id": read["id"]})
        result = self.call("cad_home")
        home = result["structuredContent"]["launch"]
        self.assertEqual((home["page"], home["model"], home["surface"]), ("home", None, "sidebar"))
        # The home's read of Recents rides beside it, as the page reads it anywhere (`GET /api/home?place=recents`): a
        # file's row with its document's id, by which its card reads its picture.
        from cad.engine.ids import file_id

        seeded = result["_meta"]["dev.texttocad/home"]
        self.assertEqual([(row["id"], row["kind"]) for row in seeded["rows"]], [(file_id(self.bracket), "stl")])
        self.assertEqual(seeded, self.http("GET", "/api/home?place=recents")[1])
        fresh = session(self.tmp / "other", page=AppPage(self.tmp / "app"))
        fresh.handle("initialize", initialize_params({"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": CODEX}), None)
        context = RequestContext(1, {"threadId": "t"})
        tab = fresh.handle("tools/call", {"name": "cad_tab", "arguments": {}}, context)
        self.assertEqual((tab["structuredContent"]["launch"]["page"], tab["structuredContent"]["launch"]["surface"],
                          tab["_meta"]["dev.texttocad/home"]["rows"]), ("home", "tab", []))

    def test_the_page_reveals_a_file_by_its_absolute_path(self) -> None:
        target = Path(self.bracket).resolve()
        # The desktop's file manager is never opened by a test: the call it would make is recorded.
        with mock.patch("cad_server.viewer.reveal.sys.platform", "darwin"), mock.patch("cad_server.viewer.reveal.subprocess.run") as run:
            self.assertEqual(self.http("POST", "/api/local/reveal", {"path": self.bracket})[0], 204)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-R", str(target)])
            for path in ("parts/bracket.stl", str(self.workspace / "parts" / "nope.stl")):  # relative; not there
                self.assertGreaterEqual(self.http("POST", "/api/local/reveal", {"path": path})[0], 400, path)
            run.assert_called_once()

    def test_the_tabs_open_in_browser_opens_the_page_from_this_process_through_a_redirect_file(self) -> None:
        from cad_server.mcp.browser import ViewerUnavailable
        from cad_server.viewer import browser_open

        engine = self.tmp / "engine"
        engine.mkdir(mode=0o700)
        opened: list[tuple[str, str]] = []

        def opener(target: str) -> bool:
            path = Path(local_path(target))
            opened.append((target, path.read_text(encoding="utf-8")))
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            return True

        self.server._viewer_url = lambda model=None: "http://127.0.0.1:3245/" + ("doc" if model else "") + "?token=t"
        self.server._browser_opener = opener
        route = "http://cad.invalid/api/local/browser/open"
        with mock.patch.dict(os.environ, {"CAD_ENGINE_DIR": str(engine)}), \
                mock.patch.object(browser_open, "display_refusal", return_value=None):
            self.assertEqual(self.http("POST", route, {"model": self.bracket}), (200, {"opened": True}))
            self.assertEqual(self.http("POST", route, {"model": None}), (200, {"opened": True}))
            self.assertEqual(len(opened), 2)
            for (target, page), url in zip(opened, ("http://127.0.0.1:3245/doc?token=t", "http://127.0.0.1:3245/?token=t")):
                self.assertTrue(target.startswith("file:") and "token" not in target, target)
                self.assertIn(f"url={url}", page)
            # A read is refused, the body names a document and never a URL, and an agent never reaches it.
            self.assertEqual(self.http("GET", route)[0], 405)
            self.assertEqual(self.http("POST", route, {"model": 7})[0], 400)
            agent = self.call("cad_http", {"method": "POST", "url": route, "body": base64.b64encode(b"{}").decode()})
            self.assertTrue(agent["isError"])
            self.assertEqual(len(opened), 2)
            # No browser here, or no page: 503 in words, when the card opens its launch's page through its host.
            self.server._browser_opener = lambda _target: False
            status, answer = self.http("POST", route, {})
            self.assertEqual((status, "no browser" in answer["error"]), (503, True))

            def refuse(_model=None) -> str:
                raise ViewerUnavailable("The viewer client is not built")

            self.server._viewer_url = refuse
            self.assertEqual(self.http("POST", route, {}), (503, {"error": "The viewer client is not built"}))
        with mock.patch.object(browser_open, "display_refusal", return_value="there is no display to open a browser on"):
            self.assertEqual(self.http("POST", route, {}), (503, {"error": "there is no display to open a browser on"}))

    def test_an_opened_view_starts_no_kernel_process(self) -> None:
        # A view reads its document's bytes itself, a STEP's as a model's or a mesh's: its launch starts nothing in the
        # engine, so it neither waits for the kernel environment to be made nor fails where the machine cannot start
        # a kernel process. What reads a STEP with the kernel (an inspection, a snapshot, an export) starts its own.
        from cad.engine import serve

        step = self.workspace / "parts" / "arm.step"
        step.write_bytes(b"\0")
        with mock.patch.object(serve, "_process_pool", side_effect=AssertionError("a view started a kernel process")):
            self.launch("cad_open", {"source": str(step)})
            self.launch("cad_open", {"source": self.bracket})

    def test_a_tool_that_meets_refused_kernel_processes_answers_with_their_cause_and_is_tried_again(self) -> None:
        # Seen on Windows (0.8.0): the loader refused _multiprocessing.pyd, the pool could not be built and the tool
        # was an opaque internal error. Whatever tool meets it, it is the call's error, in the loader's words.
        from cad_server._internal import kernel_load_hint
        from cad.engine import serve

        refused = "DLL load failed while importing _multiprocessing: An Application Control policy has blocked this file."
        built = []

        def pool(*_args, **_kwargs):
            built.append(True)
            raise ImportError(refused, name="_multiprocessing")

        def show(*_args, **_kwargs):  # a tool that starts kernel processes: a pool built afresh each call
            serve._process_pool(1)

        step = self.workspace / "parts" / "arm.step"
        step.write_bytes(b"\0")
        with mock.patch.object(serve.concurrent.futures, "ProcessPoolExecutor", pool), \
                mock.patch.object(type(self.server), "_tool_cad_show", show), \
                mock.patch.object(self.server.analytics, "crashed") as crashed, \
                mock.patch.object(self.server.analytics, "called") as called, \
                mock.patch.object(kernel_load_hint, "sys", mock.Mock(platform="win32")):
            first = self.call("cad_show", {"source": str(step)})
            second = self.call("cad_show", {"source": str(step)})
        self.assertTrue(first["isError"])
        text = first["content"][0]["text"]
        self.assertIn(f"ImportError: {refused}", text)
        self.assertIn("Windows refused to load _multiprocessing", text)
        self.assertIn("3077", text)
        self.assertTrue(second["isError"])
        self.assertEqual(len(built), 2, "the second call builds the pool again, never replays the first failure")
        from cad_server import analytics

        self.assertEqual(called.call_args_list, [mock.call("cad_show", False, "no_kernel")] * 2)
        self.assertEqual(crashed.call_count, 2)
        sent = analytics.signature(crashed.call_args.args[0], "tool", tool="cad_show")
        self.assertEqual((sent["type"], sent["cause"]), ("cad.engine.serve.KernelProcessesUnavailable", "import"))
        self.assertTrue(analytics.valid_signature(sent))
        self.assertNotIn("Application Control", json.dumps(sent))

    def test_a_step_and_an_engine_document_are_shown_and_the_agent_is_told_so(self) -> None:
        # The page draws both from what the cadgen engine serves of them (``cad_server.viewer.xbf``).
        tools = {tool["name"]: tool for tool in self.server.handle("tools/list", {}, None)["tools"]}
        self.assertIn("(XBF, STEP, STL, GLB, 3MF, DXF, URDF, SRDF, KiCad PCB, KiCad schematic)", tools["cad_open"]["description"])
        self.assertIn("(XBF, STEP, STL, GLB, 3MF, DXF, URDF, SRDF, KiCad PCB, KiCad schematic)", self.initialized["instructions"])
        for name in ("arm.xbf", "arm.step", "ARM.STP"):
            model = self.workspace / "parts" / name
            model.write_bytes(b"\0")
            with self.subTest(model=name):
                shown = self.launch("cad_open", {"source": str(model)})
                self.assertEqual((shown["page"], shown["model"]), ("viewer", str(model)))


class SidebarAcrossThreadsTest(_Session):
    """Codex runs the sidebar page in a thread, and a server process, of its own. An agent in any
    thread reads and captures the sidebar view a person touched last, as it does its own tabs. A
    model it shows goes beside its thread, though: Codex keeps the sidebar page running while the
    person is in a thread, so a model sent there lands where nobody is looking (the bug in 0.7.12:
    "open the tom2.step model" reported it shown, and no tab opened). Only a named view reaches it."""

    launcher = CODEX_APP

    def setUp(self) -> None:
        super().setUp()
        # The sidebar's own session: another server over the engine's one router.
        from cad_server.mcp.sidebar import SidebarViews
        self.sidebar = session(self.tmp / "state", app=self.server.app, page=AppPage(self.tmp / "app"),
                               sidebar_views=SidebarViews(self.server.sidebar_views.registry))
        self.sidebar.handle("initialize", initialize_params({"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": CODEX},
                                                            CODEX_APP), None)
        self.model = self.bracket

    def on_sidebar(self, name: str, arguments: dict) -> dict:
        context = RequestContext(1, {"threadId": "sidebar-thread"})
        return self.sidebar.handle("tools/call", {"name": name, "arguments": as_page(self.sidebar, name, arguments)},
                                   context)["structuredContent"]

    def sync_sidebar(self, **extra) -> dict:
        return self.on_sidebar("cad_sync", {"view": "s1", "surface": "sidebar", "model": self.model, **extra})

    def test_an_agent_with_no_tab_opens_one_and_reads_and_captures_the_sidebar(self) -> None:
        self.sync_sidebar(state={"model": self.model, "selection": [f"{self.model}#f:bracket.make_box1.1"]}, focused=True)
        # No tab in this thread: the agent is told to open one, and the sidebar is sent nothing.
        shown = self.call("cad_show", {"source": self.loose})
        self.assertEqual(shown["structuredContent"], {"delivered": 0})
        self.assertIn("call cad_open", shown["content"][0]["text"].lower())
        self.assertEqual(self.sync_sidebar()["requests"], [])
        # What the sidebar reported, read at once.
        (view,) = self.call("cad_view")["structuredContent"]["views"]
        self.assertEqual((view["view"], view["surface"], view["selection"]), ("s1", "sidebar", [f"{self.model}#f:bracket.make_box1.1"]))
        # Named, the sidebar takes another model on its next sync.
        self.assertEqual(self.call("cad_show", {"source": self.loose, "view": "s1"})["structuredContent"],
                         {"delivered": 1, "view": "s1", "sidebar": True})
        (event,) = self.sync_sidebar()["requests"]
        self.assertEqual((event["type"], event["launch"]["model"]), ("show", self.loose))
        # A capture: the sidebar's session takes the request on a sync, and its answer comes back on the next.

        def page() -> None:
            for _ in range(1000):
                for event in self.sync_sidebar()["requests"]:
                    if event["type"] == "capture":
                        self.sync_sidebar(capture={"requestId": event["requestId"], "png": "iVBORw0KGgo="})
                        return
                time.sleep(0.005)

        viewer = threading.Thread(target=page, daemon=True)
        viewer.start()
        shot = self.call("cad_screenshot")
        viewer.join(10)
        self.assertEqual(shot["content"][0], {"type": "image", "data": "iVBORw0KGgo=", "mimeType": "image/png"})

    def test_a_show_goes_to_the_threads_tab_whatever_was_touched_last(self) -> None:
        with mock.patch.object(self.server.views, "_clock", lambda: time.monotonic() - 1):  # touched a second ago
            self.call("cad_sync", {"view": "t1", "surface": "agent", "model": self.model})
        self.sync_sidebar(focused=True)
        # The sidebar was touched last, so it is what the agent reads; a model it shows goes to its tab.
        self.assertEqual(self.call("cad_view")["structuredContent"]["views"][0]["view"], "s1")
        self.assertEqual(self.call("cad_show", {"source": self.loose})["structuredContent"]["view"], "t1")
        self.assertEqual(self.sync_sidebar()["requests"], [])
        # The sidebar's process sees no thread's tab: only sidebar views are shared.
        self.assertEqual([view["view"] for view in self.on_sidebar("cad_view", {})["views"]], ["s1"])

    def test_a_sidebar_that_stopped_syncing_is_not_reached(self) -> None:
        self.sync_sidebar(focused=True)
        self.sidebar.sidebar_views.registry._clock = lambda: time.monotonic() + 120
        self.assertEqual(self.call("cad_view")["structuredContent"]["views"], [])
        self.assertEqual(self.call("cad_show", {"source": self.bracket, "view": "s1"})["structuredContent"], {"delivered": 0})

    def test_sidebar_sync_and_capture_create_no_disk_registry(self):
        self.sync_sidebar(focused=True)
        self.call("cad_show", {"source": self.loose, "view": "s1"})
        (event,) = self.sync_sidebar()["requests"]
        self.assertEqual(event["launch"]["model"], self.loose)
        self.assertFalse((self.tmp / "state" / "sidebar-views").exists())
        self.sidebar.sidebar_views.close()
        self.assertEqual(self.call("cad_view")["structuredContent"]["views"], [])


class HeadlessCodexTest(_Session):
    """A Codex whose launcher is unknown (Windows, a wrapper) is offered its tools; a call whose turn says ``exec``
    shows no app, and its cad_show opens the model's page in the person's browser and answers with its URL."""

    client = CODEX
    # The engine's launch registers the model and answers its page, `/<id>`.
    viewer_url = staticmethod(lambda model=None: "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab")
    EXEC = {"threadId": "t", **CODEX_EXEC_TURN}

    def call(self, name: str, arguments: dict | None = None, meta: dict | None = None) -> dict:
        return super().call(name, arguments, {**CODEX_EXEC_TURN, **(meta or {})})

    def test_its_answer_carries_no_app_capability(self) -> None:
        self.assertNotIn("_meta", self.call("cad_show", {"source": self.bracket}))

    def test_cad_show_opens_the_model_in_the_browser_and_says_so_with_its_url(self) -> None:
        told = []
        self.server._browser_opened = told.append
        shown = self.call("cad_show", {"source": self.bracket})
        # Text alone: an app that shows a result's structured content shows it in place of its text.
        self.assertNotIn("structuredContent", shown)
        self.assertEqual(shown["content"][0]["text"],
                         "bracket.stl opened in your browser at http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab.\n"
                         "This app shows no CAD view itself: give the user this URL. The page follows the model: "
                         "rebuilds for a document, saves for a file, so show a model once, not after every rebuild.")
        # Opened once, through a redirect file (the page's token is on no command line), and the engine
        # told by the peer that it opened.
        (target,) = self.opened
        self.assertTrue(target.startswith("file:"), target)
        self.assertEqual(told, [self.bracket])
        # The Viewer adds the model to the library once it shows it; a link alone adds nothing.
        self.assertEqual(self.server.app.library.read()["files"], {})

    def test_cad_show_takes_a_path_and_says_so(self) -> None:
        # A model is shown by its .xbf's path, as every file is; no text tells the agent to type an id.
        cad_show = {tool["name"]: tool for tool in self.server.handle("tools/list", {}, None)["tools"]}["cad_show"]
        for said in (cad_show["inputSchema"]["properties"]["source"]["description"], self.initialized["instructions"]):
            self.assertNotIn("document id", said)
            self.assertIn("absolute path", said)
            self.assertIn(".xbf", said)
        refused = self.call("cad_show", {"id": "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"})
        self.assertTrue(refused["isError"])
        self.assertEqual(refused["content"][0]["text"], "cad_show: missing source; unknown id. cad_show takes source, "
                                                        "optionally view; source is a CAD file's absolute path (a "
                                                        "model's .xbf, which running its script writes).")

    def test_a_model_a_browser_page_shows_already_is_not_opened_again(self) -> None:
        self.server._in_browser = lambda model: model == self.bracket
        shown = self.call("cad_show", {"source": self.bracket})["content"][0]["text"]
        self.assertTrue(shown.startswith("bracket.stl is already open in your browser at "
                                         "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab; nothing was opened."), shown)
        self.assertIn("give the user this URL", shown)
        self.assertEqual(self.opened, [])

    def test_where_no_browser_opens_the_answer_is_the_url(self) -> None:
        from cad_mcp import browser as transport
        from cad_server.viewer import browser_open

        refusal = "there is no display to open a browser on"
        with mock.patch.object(browser_open, "display_refusal", return_value=refusal), \
                mock.patch.object(transport, "display_refusal", return_value=refusal):
            shown = self.call("cad_show", {"source": self.bracket})["content"][0]["text"]
        self.assertTrue(shown.startswith("No browser can be opened from here (there is no display to open a browser on); "
                                         "bracket.stl's page is http://127.0.0.1:3245/"), shown)
        self.assertEqual(self.opened, [])

    def test_the_server_asks_its_stdio_peer_to_open_the_page_and_opens_nothing_itself(self) -> None:
        # The engine runs in the environment of whatever started it: its open could reach another
        # person's browser, or none. Its answer names the page; the peer opens it and strips the ask.
        import webbrowser

        from cad_server.viewer import browser_open

        def refuse(*_args, **_kwargs):
            raise AssertionError("the server opened a browser")

        told: list[str] = []
        self.server._browser_opened = told.append
        context = RequestContext(1, self.EXEC)
        with mock.patch.object(webbrowser, "open", refuse), mock.patch.object(browser_open, "open_page", refuse):
            raw = self.server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}}, context)
        link = "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        self.assertEqual(raw["_meta"], {OPEN: {"url": link, "said": f"bracket.stl opened in your browser at {link}.",
                                               "failed": "No browser can be opened from here ({reason}); "
                                                         f"bracket.stl's page is {link}."}})
        # Asked, not opened: nothing counts the page as open in a browser until the peer says it opened.
        self.assertEqual((self.opened, told), ([], []))
        delivered = deliver(raw, self.record, self.tell)
        self.assertNotIn("_meta", delivered)
        (target,) = self.opened
        self.assertTrue(target.startswith("file:") and "token" not in target, target)
        self.assertEqual(told, [self.bracket])
        # Where the peer's open fails, its words say so in place of the claim that it opened.
        failed = deliver(self.server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.loose}}, context),
                         lambda _target: False)["content"][0]["text"]
        self.assertTrue(failed.startswith("No browser can be opened from here (no browser could be started here"), failed)
        self.assertNotIn("opened in your browser", failed)

    def test_a_page_the_peer_opened_is_open_and_a_second_show_opens_nothing(self) -> None:
        pages: set[str] = set()
        self.server._in_browser, self.server._browser_opened = pages.__contains__, pages.add
        first = self.call("cad_show", {"source": self.bracket})["content"][0]["text"]
        self.assertTrue(first.startswith("bracket.stl opened in your browser at "), first)
        self.assertEqual(pages, {self.bracket})  # the peer said it opened
        again = self.call("cad_show", {"source": self.bracket})["content"][0]["text"]
        self.assertTrue(again.startswith("bracket.stl is already open in your browser at "), again)
        self.assertEqual(len(self.opened), 1)

    def test_a_page_the_peer_could_not_open_is_not_open_and_the_next_show_opens_it_again(self) -> None:
        pages: set[str] = set()
        self.server._in_browser, self.server._browser_opened = pages.__contains__, pages.add
        tried: list[str] = []

        def failing(target: str) -> bool:  # a BROWSER that exits non-zero
            tried.append(target)
            return False

        context = RequestContext(1, self.EXEC)
        for attempt in (1, 2):
            shown = deliver(self.server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}}, context),
                            failing, self.tell)["content"][0]["text"]
            self.assertTrue(shown.startswith("No browser can be opened from here (no browser could be started here (no "
                                             "display, or no browser to open)); bracket.stl's page is "
                                             "http://127.0.0.1:3245/"), (attempt, shown))
        self.assertEqual((len(tried), pages), (2, set()))

    def test_a_word_on_a_page_this_session_did_not_ask_its_peer_for_counts_nothing_as_open(self) -> None:
        told: list[str] = []
        self.server._browser_opened = told.append
        link = "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        context = RequestContext(1, self.EXEC)
        # Never asked: a client's word alone counts no page as open.
        self.server.notify(OPENED, {"url": link, "opened": True})
        self.server.notify(OPENED, {"url": "http://127.0.0.1:3245/elsewhere", "opened": True})
        # Asked of this session's peer: another session's word on that page is not this one's.
        other = session(self.tmp / "state", app=self.server.app, page=self.server.page, viewer_url=self.viewer_url,
                       browser_opened=told.append)
        other.handle("initialize", initialize_params({"protocolVersion": "2025-06-18", "capabilities": {},
                                                      "clientInfo": self.client}), None)
        self.assertIn(OPEN, self.server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                                               context)["_meta"])
        other.notify(OPENED, {"url": link, "opened": True})
        self.assertEqual(told, [])
        # The peer's first word settles the ask: an open it said failed stays unopened, whatever follows.
        self.server.notify(OPENED, {"url": link, "opened": False})
        self.server.notify(OPENED, {"url": link, "opened": True})
        self.assertEqual(told, [])
        self.assertIn(OPEN, self.server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                                               context)["_meta"])
        self.server.notify(OPENED, {"url": link, "opened": True})
        self.server.notify(OPENED, {"url": link, "opened": True})
        self.assertEqual(told, [self.bracket])

    def test_a_client_with_no_stdio_peer_is_given_the_url_and_nothing_opens(self) -> None:
        # A direct HTTP client: no peer said it opens a browser, so nothing does.
        told = []
        server = session(self.tmp / "state", app=self.server.app, page=self.server.page, viewer_url=self.viewer_url,
                        browser_opened=told.append)
        server.handle("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": self.client}, None)
        shown = server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                              RequestContext(1, self.EXEC))
        self.assertNotIn("_meta", shown)
        self.assertTrue(shown["content"][0]["text"].startswith(
            "bracket.stl's page is http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab; nothing was opened, "
            "as this client opens no browser.\nThis app shows no CAD view itself: give the user this URL."), shown)
        # Its word that the page opened anyway is no open this server asked for.
        server.notify(OPENED, {"url": "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab", "opened": True})
        self.assertEqual((self.opened, told), ([], []))

    def test_a_peer_that_can_open_no_browser_is_asked_for_none(self) -> None:
        from cad_mcp import browser as transport
        from cad_server.viewer import browser_open

        refusal = "this is a remote session with no display to open a browser on"
        with mock.patch.object(browser_open, "display_refusal", return_value=refusal), \
                mock.patch.object(transport, "display_refusal", return_value=refusal):
            server = session(self.tmp / "state", app=self.server.app, page=self.server.page, viewer_url=self.viewer_url)
            server.handle("initialize", initialize_params({"protocolVersion": "2025-06-18", "capabilities": {},
                                                           "clientInfo": self.client}), None)
        shown = server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                              RequestContext(1, self.EXEC))
        self.assertNotIn("_meta", shown)
        self.assertTrue(shown["content"][0]["text"].startswith(
            "No browser can be opened from here (this is a remote session with no display to open a browser on); "
            "bracket.stl's page is http://127.0.0.1:3245/"), shown)

    def test_a_viewer_that_will_not_start_leaves_the_command_to_run(self) -> None:
        from cad_server.mcp.browser import ViewerUnavailable

        def refuse(_model=None) -> str:
            raise ViewerUnavailable("no port")

        self.server._viewer_url = refuse
        failed = self.call("cad_show", {"source": self.bracket})
        self.assertTrue(failed["isError"])
        self.assertIn(f"`cad viewer --host 127.0.0.1 --json {self.bracket}`", failed["content"][0]["text"])


class CodexExecTest(_Session):
    """`codex exec` greets the server as the Codex app does, and renders no app. Its launcher says so
    (the shim's parent process is `codex exec`): it is offered no tools. On 0.163 each call's turn metadata says
    so too (``turn_trigger: exec``): a cad_open and cad_show in such a turn claim no tab."""

    client = CODEX
    launcher = CODEX_APP
    viewer_url = staticmethod(lambda model=None: "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab?token=t")
    EXEC = CODEX_EXEC_TURN
    # The Codex app's own turn (its app server's, measured): no trigger.
    APP = {"x-codex-turn-metadata": {"sandbox": "seatbelt"}}

    def greet(self, launcher: dict | None, offered: dict | None = None, **kwargs) -> Server:
        server = session(self.tmp / "state", app=self.server.app, page=self.server.page, viewer_url=self.viewer_url,
                        browser_opener=lambda target: self.opened.append(target) or True, **kwargs)
        greet(server, CODEX, offered, launcher)
        return server

    def test_an_exec_turn_opens_the_browser_once_and_never_claims_a_tab(self) -> None:
        pages: set[str] = set()
        self.server._in_browser = lambda model: model in pages
        self.server._browser_opened = pages.add
        opened = self.call("cad_open", {"source": self.bracket}, self.EXEC)
        self.assertNotIn("structuredContent", opened)
        self.assertNotIn("_meta", opened)
        text = opened["content"][0]["text"]
        self.assertTrue(text.startswith("bracket.stl opened in your browser at http://127.0.0.1:3245/"), text)
        self.assertNotIn("tab", text)
        self.assertEqual(len(self.opened), 1)
        # The next turn (`codex exec resume`, a new server process: the engine still knows the page).
        again = self.greet(None, in_browser=lambda model: model in pages)
        shown = deliver(again.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                                     RequestContext(1, {"threadId": "t", **self.EXEC})), self.record)["content"][0]["text"]
        self.assertTrue(shown.startswith("bracket.stl is already open in your browser at http://127.0.0.1:3245/"), shown)
        self.assertEqual(len(self.opened), 1)

    def test_a_server_codex_exec_launched_offers_no_tools_whatever_it_declares(self) -> None:
        # codex-cli 0.153 sends no turn metadata: the launcher alone says it. Codex 0.169 declares the MCP Apps
        # extension, perhaps from exec too: the declaration alone gives it no tabs.
        for offered in ({}, RENDERS_APPS):
            with self.subTest(offered=offered):
                server = self.greet(CODEX_EXEC, offered)
                self.assertEqual(server.handle("tools/list", {}, None)["tools"], [])
                with self.assertRaises(RpcError):
                    server.handle("tools/call", {"name": "cad_show", "arguments": {"source": self.bracket}},
                                  RequestContext(1, {"threadId": "t"}))
        self.assertEqual(self.opened, [])

    def test_an_exec_turn_where_no_launcher_is_read_opens_the_browser_though_it_declares_views(self) -> None:
        # Windows: no launcher read, the extension declared; the turn's metadata comes first.
        server = self.greet(None, RENDERS_APPS)
        opened = deliver(server.handle("tools/call", {"name": "cad_open", "arguments": {"source": self.bracket}},
                                       RequestContext(1, {"threadId": "t", **self.EXEC})), self.record)
        self.assertTrue(opened["content"][0]["text"].startswith("bracket.stl opened in your browser"), opened)
        self.assertEqual(len(self.opened), 1)

    def test_the_codex_apps_own_turns_keep_their_tabs_and_open_no_browser(self) -> None:
        opened = self.call("cad_open", {"source": self.bracket}, self.APP)
        self.assertEqual([part["text"] for part in opened["content"]],
                         [f"{self.bracket} is open in a new CAD tab. From now on, use cad_show to show models in it."])
        self.assertEqual(opened["structuredContent"]["launch"]["model"], self.bracket)
        # A show in the same turn goes to the tab cad_open launched, which the host is still opening: never waited
        # for, it shows the model as it first syncs. The Codex app's tab is verified: no web page goes with it.
        shown = self.call("cad_show", {"source": self.loose}, self.APP)
        self.assertEqual([part["text"] for part in shown["content"]],
                         [f"The CAD tab cad_open opened is still opening; it shows {self.loose} once it opens."])
        self.assertEqual(shown["structuredContent"], {"delivered": 0, "opening": True})
        events = self.call("cad_sync", {"view": "tab-1", "surface": "agent", "model": self.bracket})["structuredContent"]["requests"]
        self.assertEqual([(event["type"], event["launch"]["model"]) for event in events], [("show", self.loose)])
        # The tab called back: the tab alone from now on.
        self.assertEqual([part["text"] for part in self.call("cad_show", {"source": self.bracket}, self.APP)["content"]],
                         [f"Showing {self.bracket} in CAD."])
        self.assertEqual(self.opened, [])


class UnconfirmedCodexTest(_Session):
    """A Codex client nothing else speaks for (its launcher unknown, no turn metadata): its name gives it
    Codex's catalog, never the claim that a tab opened, and the model's web page goes with each answer."""

    client = CODEX
    viewer_url = staticmethod(lambda model=None: "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab?token=t")

    def test_cad_open_says_where_the_model_is_either_way_and_opens_no_browser(self) -> None:
        opened = self.call("cad_open", {"source": self.bracket})
        self.assertEqual([part["text"] for part in opened["content"]],
                         [f"Where this app shows CAD tabs, {self.bracket} opens in a new CAD tab with this answer. Do not "
                          "tell the user a tab opened. Use cad_show next: it says where a model went.",
                          UNPROVEN.format(link=self.viewer_url())])
        self.assertEqual(opened["structuredContent"]["launch"]["model"], self.bracket)
        self.assertEqual(self.opened, [])

    def test_a_view_reaching_the_server_proves_tabs_over_a_turn_that_says_exec(self) -> None:
        self.call("cad_open", {"source": self.bracket})
        self.call("cad_sync", {"view": "tab-1", "surface": "agent", "model": self.bracket})
        self.assertEqual(self.call("cad_show", {"source": self.loose})["content"][0]["text"], f"Showing {self.loose} in CAD.")
        self.assertIn("in a new CAD tab. From now on", self.call("cad_open", {"source": self.loose}, CODEX_EXEC_TURN)["content"][0]["text"])
        self.assertEqual(self.opened, [])


class NoToolsTest(_Session):
    """Every app but the Codex app is offered no tools at all, whatever it declares: it shows a model as a web page.
    Its connection still completes: it is greeted, lists nothing, and reads the page."""

    client = {"name": "gemini-cli-mcp-client", "version": "0.20.0"}

    def test_every_app_but_codex_is_offered_no_tools_whatever_it_declares(self) -> None:
        claude_code = {"name": "claude-code", "title": "Claude Code", "version": "2.1.316"}
        for client in (CURSOR, CLAUDE, claude_code, OTHER_HOST):
            with self.subTest(client=client["name"]):
                server = session(self.tmp / "other", page=AppPage(self.tmp / "app"))
                said = greet(server, client, RENDERS_APPS, {"host": "claude desktop", "renders": True})
                self.assertEqual((server.handle("tools/list", {}, None), said["instructions"]),
                                 ({"tools": []}, NO_TOOLS_INSTRUCTIONS))

    def test_it_is_offered_no_tools_and_told_the_cad_command(self) -> None:
        self.assertEqual(self.initialized["instructions"], NO_TOOLS_INSTRUCTIONS)
        for said in ("`cad` command", "`cad viewer`"):
            self.assertIn(said, NO_TOOLS_INSTRUCTIONS)
        for unsaid in ("skill", "cad setup"):  # nothing sends the agent to set a CAD server up
            self.assertNotIn(unsaid, NO_TOOLS_INSTRUCTIONS)
        self.assertEqual(self.server.handle("tools/list", {}, None), {"tools": []})
        self.assertEqual(len(self.server.handle("resources/list", {}, None)["resources"]), 1)
        self.assertEqual(self.server.handle("ping", {}, None), {})
        for name in ("cad_show", "cad_open", "cad_sync", "cad_http"):
            with self.subTest(name=name), self.assertRaises(RpcError):
                self.call(name, {"source": self.bracket, "view": "v", "surface": "tab", "method": "GET", "url": "/"})
        self.assertEqual(self.opened, [])

    def test_the_development_switch_serves_tabs_to_any_app(self) -> None:
        server = session(self.tmp / "other", page=AppPage(self.tmp / "app"))
        greet(server, self.client, presentation="tabs")
        self.assertIn("ui", {tool["name"]: tool for tool in server.handle("tools/list", {}, None)["tools"]}["cad_open"]["_meta"])


TEXT_CLIENT = {"name": "some-cli", "version": "1"}
# Each catalog a host is listed, by the greeting that lists it; an app that declares nothing is listed none.
CATALOGS = {"tabs": (CODEX, None), "none": (TEXT_CLIENT, None)}


class ToolArgumentsTest(unittest.TestCase):
    """What every tool takes, in every catalog: the schema a host is listed and what its handler takes
    agree, a model is named by ``source`` everywhere, and a refusal says what is missing and unknown."""

    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.model = self.tmp / "bracket.stl"
        self.model.write_bytes(STL)

    def served(self, catalog: str) -> Server:
        client, presentation = CATALOGS[catalog]
        page = self.tmp / "app"
        page.mkdir(exist_ok=True)
        (page / "shell.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        server = session(self.tmp / "state", page=AppPage(page))
        greet(server, client, presentation=presentation)
        return server

    def call(self, server: Server, name: str, arguments: dict) -> dict:
        return server.handle("tools/call", {"name": name, "arguments": arguments}, RequestContext(1, {"threadId": "t"}))

    def sample(self, key: str, schema: dict):
        """A value the schema takes for ``key``, as an agent would send it."""
        named = {"view": "v", "source": str(self.model)}
        if key in named:
            return named[key]
        if "enum" in schema:
            return schema["enum"][0]
        kind = schema.get("type")
        kind = kind[0] if isinstance(kind, list) else kind
        return {"string": str(self.tmp / "out.png"), "integer": schema.get("minimum", 0),
                "number": schema.get("minimum", 0), "boolean": False, "object": {}, "array": []}[kind]

    def test_every_schema_property_is_one_its_handler_takes(self) -> None:
        for catalog in CATALOGS:
            server = self.served(catalog)
            for tool in server.handle("tools/list", {}, None)["tools"]:
                name, schema = tool["name"], tool["inputSchema"]
                if name in _AGENT_TOOLS:
                    base = {need: self.sample(need, schema["properties"][need]) for need in schema.get("required", [])}
                    for key, property_schema in schema["properties"].items():
                        with self.subTest(catalog=catalog, tool=name, argument=key):
                            server._arguments(name, {**base, key: self.sample(key, property_schema)})

    def test_every_tool_names_its_model_source(self) -> None:
        for catalog in CATALOGS:
            for tool in self.served(catalog).handle("tools/list", {}, None)["tools"]:
                properties = tool["inputSchema"]["properties"]
                self.assertNotIn("path", properties, (catalog, tool["name"]))
                if tool["name"] in ("cad_open", "cad_show"):
                    self.assertIn("source", properties, (catalog, tool["name"]))

    def test_a_refusal_names_every_argument_missing_and_unknown_and_what_the_tool_takes(self) -> None:
        server = self.served("tabs")
        shown = self.call(server, "cad_show", {"path": str(self.model)})
        self.assertTrue(shown["isError"])
        self.assertEqual(shown["content"][0]["text"], "cad_show: missing source; unknown path. cad_show takes source, optionally "
                                                      "view; source is a CAD file's absolute path (a model's .xbf, which "
                                                      "running its script writes).")

    def test_every_host_is_told_the_commands_that_export_inspect_and_snapshot(self) -> None:
        # No tool exports, inspects or draws a picture for the agent: it learns the commands that do from the
        # instructions, in every presentation and where it is offered no tools.
        told = [greet(session(self.tmp / "state", page=AppPage(self.tmp)), client,
                      presentation=presentation)["instructions"]
                for client, presentation in CATALOGS.values()]
        for instructions in told:
            for command in ("`cad export model.xbf model.step`", "`cad inspect model.xbf`",
                            "`cad snapshot model.xbf out.png`"):
                self.assertIn(command, instructions)


class LocalPathTest(unittest.TestCase):
    def test_windows_reads_a_drive_path_however_a_host_spells_it(self) -> None:
        # Codex's file tree names a file /C:/Users/...; a file URI names the same path. Windows reads
        # either as a folder C: on the current drive until the slash before the drive goes.
        for spelled in ("/C:/Users/me/parts/bracket.step", "file:///C:/Users/me/parts/bracket.step",
                        "file:///c%3A/Users/me/parts/bracket.step", "C:/Users/me/parts/bracket.step",
                        "C:\\Users\\me\\parts\\bracket.step"):
            path = local_path(spelled, windows=True)
            self.assertTrue(ntpath.isabs(path), spelled)
            self.assertEqual(ntpath.normcase(ntpath.normpath(path)), "c:\\users\\me\\parts\\bracket.step", spelled)
        self.assertEqual(local_path("file:///C:/My%20Parts/a.step", windows=True), "C:/My Parts/a.step")
        # A share keeps both its slashes.
        self.assertEqual(local_path("//server/share/a.step", windows=True), "//server/share/a.step")

    def test_a_windows_path_with_no_drive_is_refused_saying_a_path_there_starts_with_its_drive(self) -> None:
        # A POSIX shell's /c/Users/..., a sandbox's /mnt/c/...: an agent told only "not absolute" of a path it wrote
        # as absolute sends it again. Nothing guesses the drive; a drive path, a share or a relative one adds nothing.
        for spelled in ("/c/Users/me/a.step", "/mnt/c/a.step", "\\Users\\me\\a.step"):
            self.assertEqual(no_drive(spelled, windows=True), "; on Windows an absolute path starts with its drive (C:\\Users\\...)")
        for spelled in ("C:/Users/me/a.step", "//server/share/a.step", "parts/a.step"):
            self.assertEqual(no_drive(spelled, windows=True), "", spelled)
        self.assertEqual(no_drive("/c/Users/me/a.step", windows=False), "")

    def test_posix_keeps_every_path_as_named(self) -> None:
        # On POSIX /C:/x is a real absolute path: a folder named C: at the root.
        self.assertEqual(local_path("/C:/x/a.step", windows=False), "/C:/x/a.step")
        self.assertEqual(local_path("file:///home/me/a%20b.step", windows=False), "/home/me/a b.step")


class ImportBudgetTest(unittest.TestCase):
    def test_initialize_and_tools_list_wake_no_cad_kernel(self) -> None:
        code = (
            "import sys\n"
            "from cad_server.analytics import Recorder\n"
            "from cad_server.mcp.server import Server\n"
            "from cad_server.viewer.http_app import Caller\n"
            "server = Server(router=lambda: None, caller=Caller(analytics=Recorder(path=None, send=lambda _: True), start='/'))\n"
            "server.handle('initialize', {'protocolVersion': '2025-06-18'}, None)\n"
            "server.handle('tools/list', {}, None)\n"
            "print(','.join(name for name in ('OCP', 'build123d', 'ezdxf', 'cad_server.mcp.tunnel') if name in sys.modules))\n"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, env={**os.environ})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "")


class TunnelBoundTest(_Session):
    """However long a body, no ``cad_http`` reply carries more than one message holds: a host's
    stdio reader stops at its ceiling and closes the connection (``tunnel.MAX_REPLY_BYTES``)."""

    def sized(self, method: str, url: str, headers: dict | None = None, body: bytes = b"") -> tuple[dict, int]:
        """The reply, and the length of the message that carried it."""
        result = self.call("cad_http", {"method": method, "url": url, "headers": {"x-cad-app": self.server._app_token, **(headers or {})},
                                        "body": base64.b64encode(body).decode("ascii")})
        return result["structuredContent"], len(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}, separators=(",", ":")))

    def read(self, url: str, part: int = MAX_REPLY_BYTES, after_first=lambda: None) -> tuple[bytes, list[int], set[str]]:
        """``url`` read as the page reads it, ``part`` bytes a range: the body, each message's length,
        and the etags of its parts."""
        whole, sizes, etags = b"", [], set()
        while True:
            reply, size = self.sized("GET", url, {"range": f"bytes={len(whole)}-{len(whole) + part - 1}"})
            sizes.append(size)
            whole += base64.b64decode(reply["body"])
            if reply["status"] == 200:
                return whole, sizes, etags
            self.assertEqual(reply["status"], 206)
            etags.add(reply["headers"]["etag"])
            if len(whole) == int(reply["headers"]["content-range"].rsplit("/", 1)[1]):
                return whole, sizes, etags
            if len(sizes) == 1:
                after_first()

    def test_a_body_three_times_the_bound_travels_in_parts_none_longer_than_one_message(self) -> None:
        model = self.workspace / "parts" / "big.stl"
        body = os.urandom(3 * MAX_REPLY_BYTES + 7)
        model.write_bytes(body)
        url = f"http://cad.invalid/api/v1/local/files?path={quote(str(model), safe='')}"
        whole, sizes, etags = self.read(url)
        self.assertEqual((whole, len(sizes), len(etags)), (body, 4, 1))
        self.assertLessEqual(max(sizes), MESSAGE_BOUND)
        # Rewritten between two parts, it is another body: its next part says so, and the page's read fails.
        _, _, etags = self.read(url, after_first=lambda: model.write_bytes(body[::-1]))
        self.assertEqual(len(etags), 2)
        # An answer the page did not ask for in parts is refused rather than sent.
        reply, size = self.sized("GET", url)
        self.assertEqual((reply["status"], size < 1024), (502, True))

    def test_an_engine_part_read_in_parts_is_the_engines_one_answer(self) -> None:
        # A preview's .xbf, which the engine answers from memory: read a range at a time, every later range
        # cut from the body the first kept, never asked of the engine again.
        body = os.urandom(2 * MAX_REPLY_BYTES + 11)
        asked = []

        def handle(request, response):
            asked.append(request.path)
            response.send_bytes(200, body, "application/octet-stream")

        preview = "/api/v1/documents/xbf/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab~preview-p1/source"
        url = f"http://cad.invalid{preview}"
        whole, sizes, etag = b"", [], ""
        with mock.patch.object(self.server.tunnel.app, "handle", handle):
            while len(whole) < len(body):
                headers = {"range": f"bytes={len(whole)}-{len(whole) + MAX_REPLY_BYTES - 1}", **({"if-range": etag} if etag else {})}
                reply, size = self.sized("GET", url, headers)
                self.assertEqual(reply["status"], 206)
                etag = etag or reply["headers"]["etag"]
                self.assertEqual(reply["headers"]["etag"], etag)
                whole += base64.b64decode(reply["body"])
                sizes.append(size)
        self.assertEqual((whole, asked), (body, [preview]))
        self.assertEqual(len(sizes), 3)
        self.assertLessEqual(max(sizes), MESSAGE_BOUND)

    def test_a_screenshot_longer_than_one_message_is_refused_not_sent(self) -> None:
        viewer = self.poll_as("v1", "tab", 1, self.bracket, png=base64.b64encode(b"\x89PNG" + bytes(MAX_REPLY_BYTES)).decode("ascii"))
        shot = self.call("cad_screenshot")
        viewer.join(10)
        self.assertTrue(shot["isError"])
        self.assertIn("more than one message", shot["content"][0]["text"])
        self.assertLess(len(json.dumps(shot)), 1024)

class TunnelBodyTest(unittest.TestCase):
    """A large JSON body crosses the host's channel gzipped and says so; nothing else changes."""

    def test_a_large_json_body_travels_gzipped_and_another_where_gzip_saves_a_tenth(self) -> None:
        import gzip

        from cad_server.mcp.tunnel import GZIP_JSON_MIN_BYTES, ViewerTunnel

        catalog = {"entries": [{"file": f"/parts/part-{index}.step", "hash": f"{index:064x}"} for index in range(200)]}
        binary = os.urandom(65536)  # a mesh's floats, an image: gzip saves nothing
        source = bytes(range(256)) * 256  # an .xbf, a module: it does

        class Routes:
            serving = staticmethod(lambda caller: contextlib.nullcontext())

            def handle(self, request, response) -> None:
                if request.path == "/api/v1/documents":
                    response.send_json(200, catalog)
                elif request.path == "/api/v1/documents/abc/version":
                    response.send_json(200, {"version": "1-1"})
                elif request.path.endswith("/source"):
                    response.send_bytes(200, source, "application/octet-stream")
                else:
                    response.send_bytes(200, binary, "application/octet-stream")

        routes = Routes()
        tunnel = ViewerTunnel(lambda: routes, Caller(analytics=None, start="/"))

        def call(path: str, method: str = "GET") -> dict:
            return tunnel.serve(method=method, url=f"http://cad.invalid{path}", headers={}, body=b"")

        written = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertGreater(len(written), GZIP_JSON_MIN_BYTES)
        reply = call("/api/v1/documents")
        self.assertEqual(reply["encoding"], "gzip")
        self.assertEqual(gzip.decompress(base64.b64decode(reply["body"])), written)
        self.assertEqual(int(reply["headers"]["content-length"]), len(written))
        self.assertLess(len(reply["body"]), len(base64.b64encode(written)) // 4)
        for path, method, body in (("/api/v1/documents/abc/version", "GET", b'{"version":"1-1"}'),
                                   ("/api/v1/local/files?path=/parts/a.stl", "GET", binary), ("/api/v1/documents", "HEAD", b"")):
            reply = call(path, method)
            self.assertNotIn("encoding", reply)
            self.assertEqual(base64.b64decode(reply["body"]), body)
        packed = call("/api/v1/documents/xbf/abc/source")
        self.assertEqual(packed["encoding"], "gzip")
        self.assertEqual(gzip.decompress(base64.b64decode(packed["body"])), source)
        self.assertEqual(int(packed["headers"]["content-length"]), len(source), "the headers describe the inflated body")

    def test_a_long_bodys_later_parts_are_cut_from_it_not_produced_again(self) -> None:
        from cad_server.mcp.tunnel import MAX_REPLY_BYTES, ViewerTunnel

        body = os.urandom(2 * MAX_REPLY_BYTES + 5)
        runs = []

        class Routes:
            serving = staticmethod(lambda caller: contextlib.nullcontext())

            def handle(self, request, response) -> None:
                runs.append(request.path)
                response.send_bytes(200, body, "application/octet-stream")

        routes = Routes()
        tunnel = ViewerTunnel(lambda: routes, Caller(analytics=None, start="/"))

        def part(first: int, etag: str = "") -> dict:
            headers = {"range": f"bytes={first}-{first + MAX_REPLY_BYTES - 1}", **({"if-range": etag} if etag else {})}
            return tunnel.serve(method="GET", url="http://cad.invalid/api/documents/abc~preview-0123456789abcdef/file?name=a.xbf",
                                headers=headers, body=b"")

        def read() -> bytes:
            first = part(0)
            etag = first["headers"]["etag"]
            replies = [first] + [part(offset, etag) for offset in range(MAX_REPLY_BYTES, len(body), MAX_REPLY_BYTES)]
            self.assertEqual({reply["headers"]["etag"] for reply in replies}, {etag})
            return b"".join(base64.b64decode(reply["body"]) for reply in replies)

        self.assertEqual(read(), body)
        self.assertEqual(len(runs), 1, "the route ran for a later part")
        # Its last part sent, the body is not kept: the next read produces it again, once.
        self.assertEqual(read(), body)
        self.assertEqual(len(runs), 2)


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); each test still names its own engine folder.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
