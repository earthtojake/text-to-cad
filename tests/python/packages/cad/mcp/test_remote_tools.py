"""The CAD app's verb tools on the remote, over the protocol core with no transport (``test_mcp_core``'s) and the
hosted service's own code in this process (``remote_service``): a tool follows its command. ``cad_inspect``,
``cad_snapshot``, ``cad_export`` and ``cad_dfm`` given a document's link run there and answer the command's JSON,
what they write written at the ``dst`` of this computer's; ``cad_build`` with ``remote`` builds a script there;
``cad_open`` shows a file of this computer's and refuses such a link, saying which tools take one. A call stopped
while its command waits for the remote cancels the task there before the command ends, so nothing runs on for a call
nobody reads."""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import unittest
from unittest import mock

from tests.python.hosted.aws_tasks import PNG, STEP
from tests.python.packages.cad import remote_service
from tests.python.packages.cad.mcp.test_mcp_core import _Core
from tests.python.support.paths import SOURCE_PATH

NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
ARM = "from cad import xbf\n\n\n@xbf\ndef arm():\n    ...\n"


@unittest.skipIf(os.name == "nt", "the stand-in for the remote's CAD functions is a command of a POSIX shell")
class RemoteToolsTest(_Core):
    def setUp(self) -> None:
        super().setUp()
        self.remote = remote_service.start(self.addCleanup)
        self.account, self.token = self.remote.account("ada")
        paths = os.pathsep.join(filter(None, [SOURCE_PATH, os.environ.get("PYTHONPATH")]))
        patch = mock.patch.dict(os.environ, {
            **NO_PROXY, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": self.token, "CAD_TELEMETRY": "0",
            "CAD_UPDATE_CHECK": "0", "PYTHONPATH": paths, "CAD_STATE_DIR": str(self.tmp / "cad-state"),
            "CAD_CACHE_DIR": str(self.tmp / "cad-cache"), "CAD_RUNTIME_DIR": str(self.tmp / "cad-engine")})
        patch.start()
        self.addCleanup(patch.stop)
        self.script = self.tmp / "project" / "arm.py"
        self.script.write_text(ARM, encoding="utf-8")
        self.initialize()

    def tasks(self, method: str) -> list[str]:
        """The tasks' requests of ``method`` the remote saw, each by its path."""
        return [path for seen, path, _headers in self.remote.seen if seen == method and path.startswith("/api/tasks")]

    def test_a_tool_given_a_documents_link_runs_its_command_on_the_remote_and_writes_here(self) -> None:
        built = self.tool("cad_build", {"source": str(self.script), "remote": True, "name": "arms/arm.py"})
        report = built["structuredContent"]
        link = report["document"]["link"]
        self.assertEqual((report["ok"], report["document"]["location"], report["remote"], link),
                         (True, "arms/arm.xbf", self.remote.url, f"{self.remote.url}/p/{report['document']['id']}"))
        self.assertEqual(json.loads(self.remote.sent[0][2]), {"kind": "build", "name": "arms/arm.py", "code": ARM})

        inspected = self.tool("cad_inspect", {"source": link, "query": "summary"})["structuredContent"]
        self.assertEqual((inspected["summary"]["volume"], inspected["summary"]["state"]["path"]), (4800.0, "arm.xbf"))
        checked = self.tool("cad_dfm", {"source": link, "process": "cnc"})["structuredContent"]
        self.assertEqual((checked["ok"], checked["measurements"]), (True, {"process": "cnc"}))
        # What a tool writes is written on this computer, at the absolute path its dst names.
        step = self.tmp / "out" / "arm.step"
        exported = self.tool("cad_export", {"source": link, "dst": str(step)})["structuredContent"]
        self.assertEqual((exported["files"][0]["path"], step.read_bytes()), (str(step), STEP))
        picture = self.tmp / "out" / "arm.png"
        drawn = self.tool("cad_snapshot", {"source": link, "dst": str(picture), "camera": "front"})
        self.assertEqual((drawn["structuredContent"]["output"], picture.read_bytes()), (str(picture), PNG))
        (image,) = [item for item in drawn["content"] if item["type"] == "image"]  # read from the file written here
        self.assertEqual(base64.b64decode(image["data"]), PNG)
        self.assertEqual([json.loads(body)["kind"] for method, path, body in self.remote.sent
                          if method == "POST" and path == "/api/tasks"],
                         ["build", "inspect", "dfm", "export", "snapshot"])
        # The command's refusal there is the tool's error, with its JSON.
        refused = self.result("tools/call", {"name": "cad_inspect", "arguments": {"source": link, "ref": "#none"},
                                             "_meta": {"threadId": "t"}})
        self.assertTrue(refused["isError"])
        self.assertEqual(refused["structuredContent"]["reason"], "invalid_argument")
        # A tool that shows a file of this computer's takes no document's link, and says which tools do.
        shown = self.result("tools/call", {"name": "cad_open", "arguments": {"source": link},
                                           "_meta": {"threadId": "t"}})
        self.assertTrue(shown["isError"])
        self.assertIn(f"{link} is a document on {self.remote.url.split('//')[1]}, not a file of this computer's",
                      shown["content"][0]["text"])
        self.assertIn("cad_inspect, cad_snapshot, cad_export and cad_dfm take it as their source",
                      shown["content"][0]["text"])

    def test_a_call_stopped_while_its_command_waits_cancels_the_task_on_the_remote(self) -> None:
        self.remote.hold()  # no function runs the build: its command waits
        answered: dict = {}

        def run() -> None:
            (answered["answer"],) = self.core.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {
                "name": "cad_build", "arguments": {"source": str(self.script), "remote": True},
                "_meta": {"threadId": "t"}}})

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 60
        while not self.tasks("GET"):  # the command holds its task's id, and waits for it
            self.assertLess(time.monotonic(), deadline, "the command never asked for its task")
            self.assertTrue(thread.is_alive(), answered)
            time.sleep(0.01)
        self.core.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
        thread.join(60)
        self.assertFalse(thread.is_alive())
        self.assertIn("cad build was stopped before it answered", answered["answer"]["result"]["content"][0]["text"])
        (cancel,) = self.tasks("DELETE")
        self.assertEqual(self.remote.service.read(self.token, cancel.rsplit("/", 1)[1])["state"], "canceled")
        self.assertEqual(self.remote.documents(self.account), [])


if __name__ == "__main__":
    unittest.main()
