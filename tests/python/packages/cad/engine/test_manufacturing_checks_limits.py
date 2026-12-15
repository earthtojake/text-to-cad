"""A manufacturing check its caller measures (``api.check``) that does not complete: its process, held to a check's
limits from outside (its document's reader's kernel process, ``kernel_child``, else ``manufacturing._watched``), is
stopped past its time or its memory, or lost, and the check is
``not_checked`` by that reason, with what to do; nothing is kept for it, so the next check measures again. In a cache
folder of this file's own."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_sources
from tests.python.support import operations

add_sources()


def _box(case: unittest.TestCase) -> Path:
    """A STEP of a box, in a folder of the test's own."""
    import build123d as bd

    folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-dfm-limits-")))
    case.addCleanup(shutil.rmtree, folder, True)
    step = folder / "part.step"
    bd.export_step(bd.Box(30, 20, 6), str(step))
    return step


class LimitsTest(unittest.TestCase):
    def test_a_check_over_its_memory_or_its_time_is_stopped_and_says_which(self) -> None:
        import cad
        from cad._engine.worker import resident_of

        step = _box(self)
        for setting, value, reason, words in (
                ("CAD_CHECK_RSS_MB", "1", "over_memory", "over a check's memory limit of 1 MB"),
                ("CAD_CHECK_SECONDS", "0.01", "over_time", "over a check's time limit of 0.01 s")):
            with self.subTest(reason=reason):
                if reason == "over_memory" and resident_of(os.getpid()) is None:
                    self.skipTest("this system does not say a process's memory from outside it")
                with mock.patch.dict(os.environ, {setting: value}):
                    found = operations.dfm(step, process="printing")
                self.assertEqual((found.status, found.reason), ("not_checked", reason))
                self.assertIn(words, found.summary + " ".join(finding.message for finding in found.findings))
                self.assertIn(setting, " ".join(finding.message for finding in found.findings))
        self.assertEqual(operations.dfm(step, process="printing").measurements["process"], "printing",
                         "nothing was kept for them: measured now")

    def test_a_check_whose_process_is_lost_says_so(self) -> None:
        import cad
        from cad._internal import manufacturing

        step = _box(self)
        # A fresh process of the caller's own (no reader: ``CAD_READER=0``), not one kept warm by an earlier check.
        with mock.patch.object(manufacturing, "_CHILD", "import os; os._exit(3)"), \
                mock.patch.dict(manufacturing._Child._IDLE, clear=True), mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            found = operations.dfm(step, process="printing")
        self.assertEqual((found.status, found.reason), ("not_checked", "process_lost"))
        self.assertIn("exited (3) before it answered", " ".join(finding.message for finding in found.findings))


if __name__ == "__main__":
    unittest.main()
