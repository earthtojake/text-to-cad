"""An export at the default mesh of a document to STEP, STL, 3MF or GLB is libcad's, whoever asks for it: ``cad
export`` of an ``.xbf`` or a STEP, written in the caller (``api._by_occt``), and the kernel's export
(``export.prepare``: ``worker._export`` of a file, a build's declared files, ``cad.export`` of a shape's bytes) write
the same bytes, on a simple solid and on a model of nested, turned placements whose numbers the kernel's reader moves
at every read, the case where its own writers wrote other last digits than libcad. An export at its own tolerance,
and one libcad does not write, is the kernel's. Where libcad does not load here, the test skips."""

from __future__ import annotations

import os
import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_sources

add_sources()

KINDS = ("step", "stl", "3mf", "glb")

# Parts placed by turned placements three levels deep, three at each: of its 39 placements, six move at every read of
# the file by the kernel's reader (its matrices made again, ``gp_Trsf.SetValues``), never to rest.
NESTED = """
import build123d as bd
from cad._engine import glb, model, step, stl, threemf


def level(depth, plate, pin):
    children = []
    for i in range(3):
        turn = 37.0 + 23.0 * i + 11.0 * depth
        placed = bd.Location((7.3 * i + 0.1, 3.1 * depth, 1.7 * i), (1, 2 + i, 3 - depth), turn)
        if depth == 3:
            child = (plate if i % 2 else pin).moved(placed)
            child.label = f"leaf{depth}_{i}"
        else:
            child = level(depth + 1, plate, pin).moved(placed)
            child.label = f"asm{depth}_{i}"
        children.append(child)
    return bd.Compound(children=children)


@model("nested.xbf")
@step("nested.step")
@stl("nested.stl")
@threemf("nested.3mf")
@glb("nested.glb")
def nested():
    plate = bd.Box(10, 6, 2) - bd.Cylinder(1.5, 2)
    plate.label = "plate"
    pin = bd.Cylinder(1, 8)
    pin.label = "pin"
    top = level(1, plate, pin)
    top.label = "nested"
    return top
"""


class ParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import build123d as bd
        import cad._libcad

        from cad._engine import api

        if cad._libcad.unavailable():
            raise unittest.SkipTest(f"libcad does not load here: {cad._libcad.unavailable()}")
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-occt-parity-")))
        box = bd.Box(10, 20, 30)
        box.label = "box"
        cls.xbf = cls.folder / "box.xbf"
        api.write_shape(box, "xbf", cls.xbf, "box")
        cls.step = cls.folder / "box.step"
        bd.export_step(box, str(cls.step))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def _written(self, source: Path, kind: str) -> tuple[bytes, bytes]:
        """``source`` exported to ``kind`` by libcad (``_by_occt``) and by the kernel's writers
        (``worker._export``)."""
        from cad._engine import api, worker

        stem = source.suffix[1:]
        occt, kernel = self.folder / f"occt-{stem}.{kind}", self.folder / f"kernel-{stem}.{kind}"
        order = {"op": "export", "source": {"path": str(source)}, "destinations": [str(occt)], "cwd": str(self.folder)}
        done = api._by_occt(order, lambda _line: None, None)
        self.assertIsNotNone(done, "libcad writes it")
        worker._export({**order, "destinations": [str(kernel)]}, lambda _line: None)
        return occt.read_bytes(), kernel.read_bytes()

    def test_an_xbf_and_a_step_export_the_kernel_s_bytes(self) -> None:
        for source in (self.xbf, self.step):
            for kind in KINDS:
                with self.subTest(source=source.suffix, kind=kind):
                    occt, kernel = self._written(source, kind)
                    self.assertGreater(len(occt), 0)
                    self.assertEqual(occt, kernel, f"{source.name} to {kind}: libcad's bytes and the kernel's")

    def test_an_export_libcad_does_not_write_is_the_kernel_s(self) -> None:
        from cad._engine import api

        for extra in ({"tolerance": 0.5}, {"draw": True}):
            with self.subTest(extra=extra):
                order = {"source": {"path": str(self.xbf)}, "destinations": [str(self.folder / "x.stl")], **extra}
                self.assertIsNone(api._by_occt(order, lambda _line: None, None))
        order = {"source": {"path": str(self.xbf)}, "destinations": [str(self.folder / "x.xml")]}
        self.assertIsNone(api._by_occt(order, lambda _line: None, None), "MJCF: the kernel's")


class NestedTest(unittest.TestCase):
    """A build's declared files, ``cad export`` of its ``.xbf``, the kernel's export of that file and of its bytes held
    in memory, byte for byte, on placements the kernel's reader never settles."""

    @classmethod
    def setUpClass(cls) -> None:
        import cad._libcad

        from cad._engine import build as engine_build

        if cad._libcad.unavailable():
            raise unittest.SkipTest(f"libcad does not load here: {cad._libcad.unavailable()}")
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-occt-nested-")))
        script = cls.folder / "nested.py"
        script.write_text(textwrap.dedent(NESTED), encoding="utf-8")
        [report] = engine_build.build(script, ["nested"], cwd=cls.folder)
        assert report["ok"], report
        cls.xbf = cls.folder / "nested.xbf"

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_the_kernel_s_reader_moves_a_placement_of_the_model(self) -> None:
        """The model holds the case: a placement the kernel reads from the file is not the one it reads again from
        its own numbers, so a writer of the kernel's read and libcad's (its placements canonical) part in last bits."""
        from nanocct.gp import gp_Trsf

        from cad._engine import document

        def numbers(trsf: gp_Trsf) -> list[float]:
            return [trsf.Value(row, column) for row in (1, 2, 3) for column in (1, 2, 3, 4)]

        moved = 0
        for location in document.Loaded(self.xbf).locals.values():
            read = numbers(location.Transformation())
            again = gp_Trsf()
            again.SetValues(*read)
            moved += numbers(again) != read
        self.assertGreater(moved, 0)

    def test_every_export_of_the_document_writes_the_same_bytes(self) -> None:
        from cad._engine import api, export, worker

        for kind in KINDS:
            with self.subTest(kind=kind):
                declared = (self.folder / f"nested.{kind}").read_bytes()
                occt, kernel, held = (self.folder / f"{who}.{kind}" for who in ("occt", "kernel", "held"))
                order = {"op": "export", "source": {"path": str(self.xbf)}, "destinations": [str(occt)],
                         "cwd": str(self.folder)}
                self.assertIsNotNone(api._by_occt(order, lambda _line: None, None), "libcad writes it")
                worker._export({**order, "destinations": [str(kernel)]}, lambda _line: None)
                export.translate(export.Held(self.xbf.read_bytes(), "nested"), None, held)
                self.assertGreater(len(declared), 0)
                self.assertEqual(occt.read_bytes(), declared, f"cad export's {kind} and the build's")
                self.assertEqual(kernel.read_bytes(), declared, f"the kernel's export of the file to {kind}")
                self.assertEqual(held.read_bytes(), declared, f"the kernel's export of the bytes held to {kind}")

    def test_an_export_at_its_own_tolerance_is_the_kernel_s(self) -> None:
        from cad._engine import export

        with mock.patch.object(export, "_by_libcad", side_effect=AssertionError("libcad wrote it")):
            for kind in ("stl", "3mf", "glb"):
                with self.subTest(kind=kind):
                    target = self.folder / f"fine.{kind}"
                    export.translate(export.Held(self.xbf.read_bytes(), "nested"), None, target, tolerance=0.05)
                    self.assertGreater(target.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
