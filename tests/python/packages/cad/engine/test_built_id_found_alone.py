"""A model built in its script's worker is found by its id afterwards with nothing running: the build records where
its ``.xbf`` is (``record.ids_append``), and ``cad snapshot <id>`` and ``cad inspect <id>`` read that file through
the ``cad`` command's lookup (``api.LOCATE``), once the worker is gone and with no viewer started for them."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest

from tests.python.packages.cad.engine.test_worker_channel import WorkerCase, awaited
from tests.python.support.paths import add_sources

SRC = add_sources()

PLATE = """\
    import build123d as bd
    from cad import model


    @model("plate.xbf")
    def plate():
        return bd.Box(10, 20, 4)
"""


class BuiltIdFoundAloneTest(WorkerCase):
    def cad(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(SRC), "CAD_ENGINE_MESH": "inline"}
        return subprocess.run([sys.executable, "-m", "cad_server.engine", *args], cwd=self.root, env=env,
                              capture_output=True, text=True, timeout=300)

    def nothing_runs(self) -> None:
        shown = self.cad("status")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("viewer    not running", shown.stdout)
        self.assertIn("workers   0 of ", shown.stdout)

    def test_snapshot_and_inspect_by_id_read_the_built_file_with_nothing_running(self) -> None:
        from cad._engine import api, record, workers

        script = self.script("plate", textwrap.dedent(PLATE))
        report = api.build_script(script, progress=False)
        self.assertTrue(report.ok, report.models)
        self.assertIsNotNone(report.fresh, "built in the script's worker")
        [built] = report.models
        ident, xbf = built["id"], script.parent / "plate.xbf"
        self.assertEqual(record.ids_lookup(ident), str(xbf), "the build said where its id's file is")

        workers.retire_all()
        awaited(lambda: not record.sweep() and not record.entries(), 30.0, "the worker gone")
        self.nothing_runs()

        out = self.root / "plate.png"
        drawn = self.cad("snapshot", ident, str(out), "--width", "160", "--height", "120")
        self.assertEqual(drawn.returncode, 0, drawn.stderr)
        self.assertEqual(out.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

        shown = self.cad("inspect", ident)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        lines = shown.stdout.splitlines()
        self.assertEqual(lines[0], f"plate  {ident}")
        self.assertEqual(lines[1], f"state       file {xbf}")
        self.assertIn("bounds      10 x 20 x 4 mm, from (-5, -10, -2)", lines)
        self.nothing_runs()


if __name__ == "__main__":
    unittest.main()
