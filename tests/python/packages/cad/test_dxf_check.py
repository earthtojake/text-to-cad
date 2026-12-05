"""``cad.dxf.check(path)``: the drawing checks a DXF export runs, on any DXF on disk -- the public name of what a
script reached through the engine's module before."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad.dxf  # noqa: E402
from cad._engine.export.dxf import validate_dxf_file  # noqa: E402


class Check(unittest.TestCase):
    def test_it_is_the_export_s_checks_on_a_file_whoever_wrote_it(self) -> None:
        import ezdxf

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plate.dxf"
            drawing = ezdxf.new()
            drawing.modelspace().add_lwpolyline([(0, 0), (40, 0), (40, 20), (0, 20)], close=True)
            drawing.saveas(path)
            found = cad.dxf.check(path)
            self.assertIsInstance(found, list)
            self.assertEqual([(each.severity, each.code) for each in found],
                             [(each.severity, each.code) for each in validate_dxf_file(path)])
            self.assertEqual(cad.dxf.check(str(path)), found)


if __name__ == "__main__":
    unittest.main()
