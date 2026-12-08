"""The protocol core with no transport (``core.Core``): JSON-RPC messages in, the messages that answer them out, over
a session ``core.session`` opens on a router of the test's own. Nothing is read from or written to a stream or a
socket: the handshake, the catalog and each tool of Codex's, on a model file in the test's folder."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._mcp import capability, catalog
from cad._mcp import server as server_module
from cad._mcp.stdio.transport import Transport, initialize_params
from cad._telemetry.recorder import Recorder
from cad._mcp.core import INTERNAL, Core, session
from tests.python.support.mcp_session import router

CODEX = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"},
         "capabilities": {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}}}
CODEX_APP = {"host": "codex app-server", "renders": True}
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid t\n"
TOOLS = ["cad_home", "cad_tab", "cad_file", "cad_open", "cad_show", "cad_build", "cad_inspect", "cad_snapshot", "cad_export",
         "cad_dfm", "cad_list", "cad_delete", "cad_push", "cad_clone", "cad_resume", "cad_sync", "cad_http"]


class Analytics:
    """The app's recorder as a session counts its use: one per client, its settings in the test's folder."""

    def __init__(self, state: Path) -> None:
        self.state = state

    def of(self, _client: str | None) -> Recorder:
        return Recorder(path=self.state / "settings.json")


class _Core(unittest.TestCase):
    """A core whose session ``core.session`` opens on a router of the test's own, and a model in the test's folder."""

    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.model = self.tmp / "project" / "bracket.stl"
        self.model.parent.mkdir()
        self.model.write_bytes(STL)
        page = self.tmp / "app"
        page.mkdir()
        (page / "shell.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        # The user's state folder, where their views' capability is kept (``capability.py``): the test's own.
        patched = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "state")})
        patched.start()
        self.addCleanup(patched.stop)
        app = router(self.tmp / "state")
        self.launched: list[dict] = []

        def launch(options: dict) -> dict:
            self.launched.append(options)
            return {"url": "http://127.0.0.1:1/page"}

        def opened(params: dict):
            return session(params, router=lambda: app, analytics=Analytics(self.tmp / "state"), launch=launch)

        self.opened = opened
        self.core = Core(opened)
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


class CoreTest(_Core):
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

    def test_a_message_whose_id_no_request_can_have_is_an_invalid_request_with_no_id(self) -> None:
        refused = [{"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "a request's id is a string or a number"}}]
        for ident in ({}, [], True, float("inf")):
            with self.subTest(id=ident):
                self.assertEqual(self.core.handle({"jsonrpc": "2.0", "id": ident, "method": "ping"}), refused)
                self.assertEqual(self.core.handle({"jsonrpc": "2.0", "id": ident, "method": "initialize",
                                                   "params": initialize_params(CODEX, CODEX_APP)}), refused)
        self.assertIsNone(self.core.server, "no session opened")
        self.initialize()
        self.assertEqual(self.core.handle({"jsonrpc": "2.0", "id": {"a": 1}, "method": "tools/list"}), refused)
        self.assertEqual(self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": {}}}), [])
        self.assertIn("tools", self.result("tools/list"))
        for ident in ("a", 0, -7, 2.5, None):  # a string, a number, and JSON-RPC's null: each answered as itself
            with self.subTest(id=ident):
                self.assertEqual(self.core.handle({"jsonrpc": "2.0", "id": ident, "method": "ping"}),
                                 [{"jsonrpc": "2.0", "id": ident, "result": {}}])

    def test_a_revision_it_does_not_speak_is_answered_with_the_newest_it_does(self) -> None:
        for asked, answered in (("2099-01-01", "2025-11-25"), (None, "2025-11-25"), ("2025-03-26", "2025-03-26")):
            with self.subTest(asked=asked):
                core = Core(self.opened)
                (answer,) = core.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                         "params": initialize_params({**CODEX, "protocolVersion": asked}, CODEX_APP)})
                self.assertEqual(answer["result"]["protocolVersion"], answered)
                self.assertEqual(core.batches(), answered == "2025-03-26")  # the one revision that takes batches

    def test_an_initialize_whose_meta_is_no_object_is_invalid_params_in_words(self) -> None:
        # Through the transport, which says what it knows of itself in that object, and straight to the core.
        transport = Transport(self.core)
        for meta in ("a string", [1], 3, None):
            with self.subTest(meta=meta):
                message = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {**CODEX, "_meta": meta}}
                for handle in (transport.handle, self.core.handle):
                    self.assertEqual(handle(message), [{"jsonrpc": "2.0", "id": 1, "error": {
                        "code": -32602, "message": "initialize's _meta must be an object"}}])
        self.assertIsNone(self.core.server, "no session opened")
        self.assertEqual(self.initialize()["serverInfo"]["name"], "cad")

    def test_a_failure_of_cad_s_own_is_said_in_its_words_never_a_traceback(self) -> None:
        self.initialize()
        with mock.patch.object(self.core.server, "handle", side_effect=KeyError("deep inside")), \
                self.assertLogs("cad._mcp", "ERROR"):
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
        self.assertEqual(token, capability.users(), "the user's, whatever capability the transport said (initialize)")
        self.assertEqual(self.tool("cad_tab")["structuredContent"]["launch"]["surface"], "tab")
        filed = self.tool("cad_file", {"file": {"name": "bracket.stl", "resourceUri": "x"}},
                          {"openai/resource": {"path": str(self.model)}})
        self.assertEqual(filed["structuredContent"]["launch"]["model"], str(self.model))
        # The agent's tab syncs, and the agent shows the model in it.
        synced = self.tool("cad_sync", {"view": "v1", "surface": "agent", "model": str(self.model), "focused": True, "app": token})
        self.assertEqual(synced["structuredContent"].get("requests", []), [])
        self.assertEqual(self.tool("cad_show", {"source": str(self.model)})["structuredContent"]["view"], "v1")
        # The page's own requests, through its tunnel to the router, the update button never among its facts.
        reply = self.tool("cad_http", {"method": "GET", "url": "/api/server", "headers": {"x-cad-app": token}})
        self.assertEqual(reply["structuredContent"]["status"], 200)
        import base64

        server = json.loads(base64.b64decode(reply["structuredContent"]["body"]))
        self.assertIsNone(server.get("update"), "the CAD app is never offered an update")

    def test_a_view_one_cad_mcp_launched_goes_on_through_the_next(self) -> None:
        # A chat app keeps a launch's result and hands it to the view again whenever it draws the chat: after the
        # ``cad mcp`` that launched it ended, and another was started for the chat (Codex starts one a thread).
        self.initialize()
        launched = self.tool("cad_open", {"source": str(self.model)})
        token = launched["_meta"]["dev.texttocad/httpToken"]
        self.core.close()
        self.core = Core(self.opened)  # another process's session, over the same user's state
        self.initialize()
        synced = self.tool("cad_sync", {"view": "kept", "surface": "agent", "model": str(self.model), "app": token})
        self.assertEqual(synced["structuredContent"].get("requests", []), [])
        reply = self.tool("cad_http", {"method": "GET", "url": "/api/server", "headers": {"x-cad-app": token}})
        self.assertEqual(reply["structuredContent"]["status"], 200)
        # Another user's (another state folder's) is not taken: their key is another.
        with mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "another")}):
            other = Core(self.opened)
            (answer,) = other.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                      "params": initialize_params(CODEX, CODEX_APP)})
        self.assertIn("result", answer)
        (refused,) = other.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "cad_sync", "arguments": {"view": "kept", "surface": "agent", "app": token}}})
        self.assertEqual(refused["result"]["structuredContent"], {"refused": "stale"})


# What a verb tool's command does here in place of its command (after its words and its leash, ``_LEASHED``): it starts
# a process it keeps on that process's standard input (as a check's process is kept), and one it does not, says the
# three pids (``PIDS``), and waits.
WORK = ("import subprocess, time\n"
        "quiet = {'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}\n"
        "held = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.buffer.read()'], stdin=subprocess.PIPE,"
        " **quiet)\n"
        "loose = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], stdin=subprocess.DEVNULL,"
        " **quiet)\n"
        "with open(PIDS + '.part', 'w') as out:\n"
        "    out.write(f'{os.getpid()} {held.pid} {loose.pid}')\n"
        "os.replace(PIDS + '.part', PIDS)\n"
        "time.sleep(120)\n")


class StoppedCommands:
    """A verb tool's command, run as ``WORK``, and what of it is gone when it is stopped."""

    def work(self, folder: Path) -> tuple[str, Path]:
        pids = folder / "pids"
        return server_module._LEASHED + WORK.replace("PIDS", repr(str(pids))), pids

    def started(self, pids: Path) -> list[int]:
        """The three pids ``WORK`` says, once it has; each killed at the test's end, whatever it asserted."""
        deadline = time.monotonic() + 60
        while not pids.exists():
            self.assertLess(time.monotonic(), deadline, "the command never started")
            time.sleep(0.01)
        found = [int(word) for word in pids.read_text(encoding="utf-8").split()]
        for pid in found:
            self.addCleanup(_kill, pid)
        return found

    def assertGone(self, *pids: int) -> None:
        """Each of ``pids`` ended (gone, or a zombie no one has collected yet), within 30 s."""
        from cad._engine.workers import running

        deadline = time.monotonic() + 30
        while (left := [pid for pid in pids if running(pid)]) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(left, [], "still running")

    def ended_with_it(self, command: int, held: int, loose: int) -> None:
        """The command and the process it kept on its input are gone; on macOS and Linux the other process of its
        session too (on Windows that one runs on, the call's no longer: ``_kill`` ends it here)."""
        self.assertGone(command, held, *([] if os.name == "nt" else [loose]))


def _kill(pid: int) -> None:
    """A process a test started and left running, ended."""
    from cad._engine.workers import running

    if running(pid):
        try:
            os.kill(pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
        except OSError:
            pass


class StoppedCallTest(StoppedCommands, _Core):
    """A verb tool's call stopped: its client's cancellation, or the connection's end, ends its command at once, and
    the call answers that it was stopped."""

    def call(self, ident: int, answered: dict) -> threading.Thread:
        """``cad_inspect`` called as request ``ident``, on a thread of its own: its answer put in ``answered``."""
        def run() -> None:
            (answered["answer"],) = self.core.handle({"jsonrpc": "2.0", "id": ident, "method": "tools/call", "params": {
                "name": "cad_inspect", "arguments": {"source": str(self.model)}, "_meta": {"threadId": "t"}}})

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def stopped(self, stop) -> None:
        self.initialize()
        command, pids = self.work(self.tmp)
        answered: dict = {}
        with mock.patch.object(server_module, "_COMMAND", command):
            thread = self.call(7, answered)
            started = self.started(pids)
            stop()
            thread.join(30)
        self.assertFalse(thread.is_alive())
        result = answered["answer"]["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["content"][0]["text"],
                         "cad inspect was stopped before it answered: its call was cancelled, or CAD is closing.")
        self.ended_with_it(*started)

    def test_a_cancelled_call_ends_its_command_and_what_it_runs_of_its_own(self) -> None:
        self.stopped(lambda: self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                               "params": {"requestId": 7, "reason": "the person pressed Esc"}}))

    def test_the_connections_end_ends_the_commands_still_running(self) -> None:
        self.stopped(self.core.close)

    def test_a_cancellation_of_another_call_or_of_none_stops_nothing(self) -> None:
        self.initialize()
        command, pids = self.work(self.tmp)
        answered: dict = {}
        with mock.patch.object(server_module, "_COMMAND", command):
            thread = self.call(7, answered)
            started = self.started(pids)
            for ident in (8, "7", True, None):
                self.assertEqual(self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                                   "params": {"requestId": ident}}), [])
            thread.join(1)
            self.assertTrue(thread.is_alive(), answered)  # its command still running
            self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
            thread.join(30)
        self.assertIn("was stopped before it answered", answered["answer"]["result"]["content"][0]["text"])
        self.ended_with_it(*started)

    def test_a_call_cancelled_before_its_command_starts_starts_none(self) -> None:
        self.initialize()
        entered, go = threading.Event(), threading.Event()
        words = catalog.command_line

        def waiting(name, given):
            entered.set()
            go.wait(10)
            return words(name, given)

        answered: dict = {}
        with mock.patch.object(catalog, "command_line", waiting), mock.patch.object(server_module, "_spawned") as spawned:
            thread = self.call(7, answered)
            self.assertTrue(entered.wait(10))
            self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
            go.set()
            thread.join(30)
        spawned.assert_not_called()
        self.assertIn("was stopped before it answered", answered["answer"]["result"]["content"][0]["text"])


class LeashTest(StoppedCommands, unittest.TestCase):
    """A verb tool's command whose starter goes without a word (killed, as an app's ``cad mcp`` is when the app is
    killed): the end of its standard input, its leash, ends it, and what it started of its own as a stopped call's."""

    def test_a_command_ends_when_the_process_that_started_it_is_killed(self) -> None:
        tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        command, pids = self.work(tmp)
        # The starter starts the command as ``_verb`` does, hands it its words as ``_verb`` does, and holds it.
        starter = subprocess.Popen([sys.executable, "-c", (
            "import sys, threading, time\n"
            "from cad._mcp import server\n"
            f"server._COMMAND = {command!r}\n"
            "process = server._spawned(None)\n"
            "threading.Thread(target=server._answered, args=(process, b'[\"inspect\"]\\n'), daemon=True).start()\n"
            "time.sleep(120)\n")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(starter.wait, 30)
        self.addCleanup(_kill, starter.pid)
        started = self.started(pids)
        starter.kill()
        self.ended_with_it(*started)


if __name__ == "__main__":
    unittest.main()
