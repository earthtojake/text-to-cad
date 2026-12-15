"""A program that imports ``OCP``, the kernel binding build123d 0.14 ran on, stops at that import as Python says it,
then one line naming nanocct and the guide (``cad._internal.program``): in its own process, and where its model's
body imported it in the script's worker. cad keeps no ``OCP`` that stands in for nanocct."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import add_sources

SOURCE_PATH = add_sources()

from cad._internal import program  # noqa: E402

GUIDE = "https://github.com/earthtojake/text-to-cad/blob/main/docs/migrations/migrating-to-build123d-0.15.md"


class KernelMovedTest(unittest.TestCase):
    def run_program(self, source: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "model.py"
            script.write_text(source, encoding="utf-8")
            return subprocess.run([sys.executable, "-P", "-m", "cad._internal.program", str(script)],
                                  capture_output=True, text=True, encoding="utf-8", cwd=folder, timeout=120,
                                  env={**os.environ, "PYTHONPATH": SOURCE_PATH})

    def test_an_import_of_ocp_names_nanocct_and_the_guide_in_one_line(self) -> None:
        done = self.run_program("from OCP.gp import gp_Pnt\n")
        self.assertEqual(done.returncode, 1, done.stderr)
        *failure, last = done.stderr.rstrip().splitlines()
        self.assertIn("No module named 'OCP'", failure[-1])
        self.assertTrue(last.startswith("OCP is no longer installed: build123d 0.15 runs on nanocct"), last)
        self.assertIn("`from nanocct.gp import gp_Pnt`", last)
        self.assertTrue(last.endswith(GUIDE), last)

    def test_a_model_s_body_that_imported_it_in_its_worker_is_answered_the_same(self) -> None:
        # The worker reports the body's failure in words: Python's line is all the script's process has.
        said = RuntimeError("Traceback (the model's frames):\n  ...\nModuleNotFoundError: No module named 'OCP'")
        self.assertEqual(program.fix(said), program.KERNEL_MOVED)
        self.assertEqual(program.fix(ModuleNotFoundError("No module named 'OCP.TopoDS'", name="OCP.TopoDS")),
                         program.KERNEL_MOVED)
        self.assertIsNone(program.fix(ModuleNotFoundError("No module named 'OCPX'", name="OCPX")))

    def test_the_line_is_one_line_and_names_no_installer(self) -> None:
        self.assertNotIn("\n", program.KERNEL_MOVED)
        self.assertNotRegex(program.KERNEL_MOVED, r"\b(pip|uv|uvx)\b", "nothing to install: the import is the fix")
        guide = Path(__file__).resolve().parents[4] / "docs" / "migrations" / GUIDE.rpartition("/")[2]
        self.assertTrue(guide.is_file(), guide)


if __name__ == "__main__":
    unittest.main()
