"""An export at the default mesh of an ``.xbf`` or a STEP to STEP, STL, 3MF or GLB is written by cad-occt in the
caller (``api._by_occt``): the same bytes the kernel's writers write (``worker._export``), on a simple solid, so the
command that writes it needs no kernel. Where cad-occt does not load here, the test skips."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import add_sources

add_sources()

KINDS = ("step", "stl", "3mf", "glb")


class ParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import build123d as bd
        import cad_occt

        from cad.engine import api

        if cad_occt.unavailable():
            raise unittest.SkipTest(f"cad-occt does not load here: {cad_occt.unavailable()}")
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
        """``source`` exported to ``kind`` by cad-occt (``_by_occt``) and by the kernel's writers
        (``worker._export``)."""
        from cad.engine import api, worker

        stem = source.suffix[1:]
        occt, kernel = self.folder / f"occt-{stem}.{kind}", self.folder / f"kernel-{stem}.{kind}"
        order = {"op": "export", "source": {"path": str(source)}, "destinations": [str(occt)], "cwd": str(self.folder)}
        done = api._by_occt(order, lambda _line: None, None)
        self.assertIsNotNone(done, "cad-occt writes it")
        worker._export({**order, "destinations": [str(kernel)]}, lambda _line: None)
        return occt.read_bytes(), kernel.read_bytes()

    def test_an_xbf_and_a_step_export_the_kernel_s_bytes(self) -> None:
        for source in (self.xbf, self.step):
            for kind in KINDS:
                with self.subTest(source=source.suffix, kind=kind):
                    occt, kernel = self._written(source, kind)
                    self.assertGreater(len(occt), 0)
                    self.assertEqual(occt, kernel, f"{source.name} to {kind}: cad-occt's bytes and the kernel's")

    def test_an_export_cad_occt_does_not_write_is_the_kernel_s(self) -> None:
        from cad.engine import api

        for extra in ({"tolerance": 0.5}, {"draw": True}):
            with self.subTest(extra=extra):
                order = {"source": {"path": str(self.xbf)}, "destinations": [str(self.folder / "x.stl")], **extra}
                self.assertIsNone(api._by_occt(order, lambda _line: None, None))
        order = {"source": {"path": str(self.xbf)}, "destinations": [str(self.folder / "x.xml")]}
        self.assertIsNone(api._by_occt(order, lambda _line: None, None), "MJCF: the kernel's")


if __name__ == "__main__":
    unittest.main()
