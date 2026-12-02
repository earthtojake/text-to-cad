"""The CAD app's sidebar views are one file, ``sidebar.json``, read and changed under a lock: two processes serving
the same app see the same views, queue requests for each other's and answer each other's captures. The processes
here are real ones."""

from __future__ import annotations

import json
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

from tests.python.support.paths import REPO_ROOT, SOURCE_PATH, add_sources

add_sources()

from cad_server._internal.file_lock import exclusive  # noqa: E402
from cad_server.mcp import views  # noqa: E402
from cad_server.mcp.sidebar import SidebarViews, Views, location  # noqa: E402

PAGE = {"model": "/work/arm.xbf", "state": {"model": "/work/arm.xbf", "selection": ["/work/arm.xbf#f:1"]}}
POSTS = 20
# A launch is a page's read of a model: kilobytes, so a request that is queued without the lock meets another's.
PAYLOAD = "x" * 20_000


def _page(path: str) -> None:
    """The sidebar page's own process: it publishes its view, hands what is queued for it to the test, answers a
    capture, and closes its session when told to."""
    sidebar = SidebarViews(Views(path))
    sidebar.publish("s1", model=PAGE["model"], state=PAGE["state"], touched=True)
    print("published", flush=True)
    captured = False
    while not captured:
        for request in sidebar.take("s1"):
            print(json.dumps(request), flush=True)
            if request["type"] == "capture":
                sidebar.answer(request["requestId"], {"png": "iVBORw0KGgo="})
                captured = True
    sys.stdin.readline()
    sidebar.close()
    print("closed", flush=True)


def _poster(path: str, who: str) -> None:
    """Another process's agent: queues ``POSTS`` requests for the view ``p1``."""
    sidebar = SidebarViews(Views(path))
    print("ready", flush=True)
    for index in range(POSTS):
        sidebar.post("p1", {"type": "show", "who": who, "n": index, "launch": PAYLOAD})
    print("done", flush=True)


class SidebarFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="sidebar-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = self.tmp / "mcp" / "sidebar.json"
        self.env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(REPO_ROOT), SOURCE_PATH])}

    def child(self, *args: str) -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, __file__, *args, str(self.path)], env=self.env, cwd=REPO_ROOT,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.reap, process)
        return process

    @staticmethod
    def reap(process: subprocess.Popen) -> None:
        if process.poll() is None:
            process.kill()
        for stream in (process.stdin, process.stdout):
            stream.close()
        process.wait()

    def test_the_views_are_kept_in_the_engines_folder(self) -> None:
        engine = self.tmp / "engine"
        with mock.patch.dict(os.environ, {"CAD_ENGINE_DIR": str(engine), "CAD_STATE_DIR": str(self.tmp / "state"),
                                          "CAD_CACHE_DIR": str(self.tmp / "cache")}):
            self.assertEqual(location(), Path(os.path.realpath(engine)) / "mcp" / "sidebar.json")

    def test_a_view_another_process_serves_is_read_asked_and_answered_through_the_file(self) -> None:
        page = self.child("page")
        self.assertEqual(page.stdout.readline().strip(), "published")
        agent = SidebarViews(Views(self.path))
        (view,) = agent.live()
        self.assertEqual((view.id, view.model, view.state), ("s1", PAGE["model"], PAGE["state"]))
        self.assertGreater(view.touched, 0)
        # A model shown: queued here, taken by the page's process on its next sync, once.
        agent.post("s1", {"type": "show", "launch": {"model": "/work/plate.xbf"}})
        shown = json.loads(page.stdout.readline())
        self.assertEqual((shown["type"], shown["launch"]), ("show", {"model": "/work/plate.xbf"}))
        # A capture: asked here, answered by the page's process on a sync, the answer read here.
        self.assertEqual(agent.ask("s1", timeout=60), {"png": "iVBORw0KGgo="})
        self.assertEqual(json.loads(page.stdout.readline())["type"], "capture")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["replies"], {}, "no question is left")
        # Its session closing takes its views from every process.
        page.stdin.write("close\n")
        page.stdin.flush()
        self.assertEqual(page.stdout.readline().strip(), "closed")
        self.assertEqual(page.wait(30), 0)
        self.assertEqual(agent.live(), [])
        self.assertEqual(agent.ask("s1", timeout=1), None, "a view that is gone is asked of no one")

    def test_requests_two_processes_queue_at_once_are_all_taken_once_in_order(self) -> None:
        page = SidebarViews(Views(self.path))
        page.publish("p1", model=None, state=None, touched=False)
        posters = [self.child("poster", who) for who in ("a", "b")]
        with exclusive(self.path.with_name("sidebar.lock")):  # each starts its requests as the others do
            for poster in posters:
                self.assertEqual(poster.stdout.readline().strip(), "ready")
        for poster in posters:
            self.assertEqual(poster.stdout.readline().strip(), "done")
            self.assertEqual(poster.wait(60), 0)
        taken = page.take("p1")
        self.assertEqual(len(taken), 2 * POSTS)
        self.assertEqual(len({request["seq"] for request in taken}), 2 * POSTS, "each has a number of its own")
        for who in ("a", "b"):
            self.assertEqual([request["n"] for request in taken if request["who"] == who], list(range(POSTS)))
        self.assertEqual(page.take("p1"), [], "handed over once")

    def test_threads_of_one_process_share_one_store_and_a_stale_view_is_forgotten(self) -> None:
        now = [1_764_000_000.0]
        store = Views(self.path, clock=lambda: now[0])
        serving, asking = SidebarViews(store), SidebarViews(Views(self.path, clock=lambda: now[0]))
        serving.publish("gone", model=None, state=None, touched=True)
        asking.post("gone", {"type": "show"})
        now[0] += views.LIVE_SECONDS + 1
        serving.publish("here", model="/m.xbf", state={"a": 1}, touched=False)
        self.assertEqual([view.id for view in asking.live()], ["here"])
        self.assertEqual(serving.take("gone"), [])
        self.assertEqual(serving.live(), [], "a session lists the views of the others")
        # A capture waits for the answer the view's session gives on a sync, and reads it from the file.
        answers: list[object] = []
        for reply in ({"png": "x"}, {"error": "no gl"}):
            asked = threading.Thread(target=lambda: answers.append(asking.ask("here", timeout=60)), daemon=True)
            asked.start()
            (request,) = self.until(lambda: serving.take("here"))
            self.assertEqual(request["type"], "capture")
            self.assertTrue(serving.answer(request["requestId"], reply))
            asked.join(60)
        # An answer that carries an error is no capture, as a question never answered is none.
        self.assertEqual(answers, [{"png": "x"}, None])

    def until(self, found, seconds: float = 60.0):
        """What ``found`` answers once it answers something."""
        deadline = time.monotonic() + seconds
        while not (result := found()):
            self.assertLess(time.monotonic(), deadline, "it did not come")
            threading.Event().wait(0.005)
        return result

    def test_where_the_file_cannot_be_kept_the_views_are_this_processs_alone(self) -> None:
        blocker = self.tmp / "file"
        blocker.write_text("not a folder", encoding="utf-8")
        store = Views(blocker / "sidebar.json")
        page, agent = SidebarViews(store), SidebarViews(store)
        with self.assertLogs("cad_server.mcp.sidebar", "WARNING"):
            page.publish("s1", model="/m.xbf", state=None, touched=True)
        self.assertEqual([view.id for view in agent.live()], ["s1"])
        agent.post("s1", {"type": "show"})
        self.assertEqual([request["type"] for request in page.take("s1")], ["show"])

    def test_a_file_that_does_not_read_is_no_views_and_what_a_release_does_not_know_stays(self) -> None:
        self.path.parent.mkdir()
        self.path.write_text("{ not json", encoding="utf-8")
        sidebar = SidebarViews(Views(self.path))
        self.assertEqual(sidebar.live(), [])
        future = {"schema": 1, "seq": 4, "tabs": {"t": 1}, "replies": {}, "views": {
            "s9": {"owner": "other", "model": None, "state": {}, "seen": 9e12, "focused": 9e12, "requests": [],
                   "pane": "left"}}}
        self.path.write_text(json.dumps(future), encoding="utf-8")
        sidebar.publish("s1", model=None, state=None, touched=False)
        found = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual((found["tabs"], found["views"]["s9"]["pane"], sorted(found["views"])), ({"t": 1}, "left", ["s1", "s9"]))


if __name__ == "__main__":
    if sys.argv[1:2] == ["page"]:
        _page(sys.argv[2])
    elif sys.argv[1:2] == ["poster"]:
        _poster(sys.argv[3], sys.argv[2])
    else:
        unittest.main()
