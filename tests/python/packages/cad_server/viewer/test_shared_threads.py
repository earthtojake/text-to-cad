"""What the engine's one router shares across everything it serves -- the watcher's looks and thread, an engine read
the export jobs' cleanup -- runs as no caller (``http_app.Caller``), whichever
session's request happened to start it: its engine facts and settings are every subscriber's, and the thread never
counts or answers as that session (``viewer.threads.start_shared``)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from cad_server.viewer.http_app import _CALLER, Caller
from cad_server.viewer.threads import start_shared
from tests.python.support.router import router

SESSION = Caller(analytics=None, start="/session/folder")


class SharedThreadsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.app = router(start=self.base)
        self.app.page = True
        self.addCleanup(self.app.watcher.close)

    def test_a_shared_thread_started_by_a_caller_runs_as_none(self) -> None:
        seen: list = []
        done = threading.Event()
        with self.app.serving(SESSION):
            start_shared(lambda: (seen.append((_CALLER.get(), self.app.page, self.app.start)), done.set()), name="probe")
        self.assertTrue(done.wait(10))
        self.assertEqual(seen, [(None, True, self.app.start)])

    def test_a_callers_read_of_the_events_looks_at_the_engine_as_no_caller(self) -> None:
        seen: list = []
        real = type(self.app).engine_facts

        def facts(app):
            seen.append((app.page, app.start))
            return real(app)

        self.app.engine_facts = facts.__get__(self.app)
        with self.app.serving(SESSION):
            self.app.events_since([], ["recents"], [], None)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {(True, self.app.start)})

    @unittest.skipIf(sys.version_info < (3, 14), "a thread inherits its starter's context from Python 3.14 on")
    def test_where_threads_inherit_their_starters_context_the_watcher_runs_as_no_caller(self) -> None:
        code = (
            "import threading, time\n"
            "from cad.engine.serve import Server\n"
            "from cad_server.viewer.http_app import CadApp, Caller\n"
            "app = CadApp(Server(mesh_mode='inline'), host='127.0.0.1', port=0, start=%r)\n"
            "app.page = True\n"
            "seen, real = [], type(app).engine_facts\n"
            "def facts(self):\n"
            "    if threading.current_thread().name == 'cad-viewer-watcher':\n"
            "        seen.append((self.page, self.start))\n"
            "    return real(self)\n"
            "type(app).engine_facts = facts\n"
            "with app.serving(Caller(analytics=None, start='/session/folder')):\n"
            "    app.events_since([], ['recents'], [], None)\n"
            "deadline = time.monotonic() + 30\n"
            "while not seen and time.monotonic() < deadline:\n"
            "    app.watcher.refresh()\n"
            "    time.sleep(0.05)\n"
            "print(seen[0] == (True, app.start), seen[:1])\n"
        ) % str(Path(self.base))
        done = subprocess.run([sys.executable, "-X", "thread_inherit_context=1", "-c", code], capture_output=True,
                              text=True, timeout=120, env={**os.environ})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith("True"), done.stdout)


if __name__ == "__main__":
    unittest.main()
