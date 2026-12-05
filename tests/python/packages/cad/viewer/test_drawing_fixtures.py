"""The DXF pane's committed drawings are what the view core draws of its committed DXFs.

The page draws a ``.dxf`` by the view core (libcad's ``cad_open_dxf`` and ``cad_drawing``, the module's drawing the
native library's byte for byte), and the UI's tests, which load no module, hand the page's stand-in for it the drawing
the core made of each fixture (``packages/ui/src/renderers/dxf/__fixtures__``). This holds those drawings to the core:
a core that draws a fixture otherwise fails here, naming the script that writes them again.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import cad._libcad

FIXTURES = Path(__file__).resolve().parents[5] / "packages" / "ui" / "src" / "renderers" / "dxf" / "__fixtures__"


class TheFixturesAreTheCoresDrawings(unittest.TestCase):
    def test_each_committed_drawing_is_what_the_core_draws_of_its_dxf(self) -> None:
        for name in ("sample", "layered"):
            with self.subTest(fixture=name):
                with cad._libcad.open((FIXTURES / f"{name}.dxf").read_bytes(), format="dxf") as drawing:
                    drawn = json.loads(drawing.drawing())
                committed = json.loads((FIXTURES / f"{name}.drawing.json").read_text(encoding="utf-8"))
                self.assertEqual(committed, drawn, f"{name}.drawing.json is not the core's drawing of {name}.dxf: run "
                                                   "packages/ui/src/renderers/dxf/__fixtures__/make_fixture.py")
                self.assertEqual(drawn["schemaVersion"], 4)
                self.assertEqual(drawn["skipped"], {}, "the fixtures hold nothing the core leaves undrawn")


if __name__ == "__main__":
    unittest.main()
