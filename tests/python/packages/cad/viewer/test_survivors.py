"""``viewer_service.survivors``, which a test that starts a viewer asserts finds none of its processes left, on
Windows: there a freed process id is soon handed to another process, on CI another test file's, so a process the
journal names is the one that has its id only if that one was created no later than the journaled one began. The
id's new holder is neither reported nor killed; the journaled process, still running, is both."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.python.support import viewer_service


@unittest.skipUnless(os.name == "nt", "POSIX gives ids in turn: one comes round again only after the whole range")
class SurvivorsTest(unittest.TestCase):
    def setUp(self) -> None:
        journal = Path(tempfile.mkdtemp(prefix="viewer-journal-"))
        self.addCleanup(shutil.rmtree, journal, True)
        self.env = {viewer_service.JOURNAL: str(journal)}
        self.process = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
        self.addCleanup(self.process.wait, 30)
        self.addCleanup(self.process.kill)
        self.addCleanup(self.process.stdin.close)  # its read ends, whatever started it (a venv's launcher)
        self.entry = journal / f"process-{self.process.pid}.txt"

    def journaled(self, began: float) -> None:
        self.entry.write_text(f"{began:.3f} start parent=1 argv=python\n", encoding="utf-8")

    def test_a_process_that_took_a_journaled_id_is_not_the_journaled_one(self) -> None:
        self.journaled(time.time() - 60)  # began a minute before this process was created, and has exited
        self.assertEqual(viewer_service.survivors(self.env, within=0), [])
        self.assertIsNone(self.process.poll(), "the id's new holder is not killed")

    def test_the_journaled_process_still_running_survives_and_is_killed(self) -> None:
        self.journaled(time.time())  # began once this process was created: the one the journal names
        self.assertEqual(viewer_service.survivors(self.env, within=0), [("process", self.process.pid)])
        self.assertEqual(self.process.wait(30), 15, "ended by survivors, with SIGTERM's code as before")


if __name__ == "__main__":
    unittest.main()
