"""The line under the run line, in an engine of the test's own: a model's parts, bounds, joints and
configuration sequences against its build before (``delta``). A first build has nothing to compare;
an edit that adds parts says how many and the bounds they were; an edit that keeps the bounds says
how many parts' geometry changed, or that only their materials did; a failed build says none; and
the report a build returns carries it as data. The bounds are each part's exact box placed where it
stands, as ``cad inspect`` measures it, where the kernel's quick box is wrong: a free-form
face bulging past its edges, a spline edge's poles, a torus's octagons."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.kernel.bounds import box_limits
from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

# A row of ``COUNT`` 10 mm cubes, 20 mm apart, each with a hole of radius ``HOLE`` (none at 0) and
# coloured ``COLOR`` (none when None); ``FAIL`` makes the body raise. cad is imported
# first, so its lazy kernel binds ``build123d``.
SCRIPT = """
import json
import sys

from cad import xbf

import build123d as bd

COUNT, FAIL, HOLE, COLOR = {count}, {fail}, {hole}, {color!r}


@xbf
def row():
    assert not FAIL, "the row needs a cube"
    cube = bd.Box(10, 10, 10) - bd.Cylinder(HOLE, 10) if HOLE else bd.Box(10, 10, 10)
    cubes = [bd.Pos(20 * at, 0, 0) * cube for at in range(COUNT)]
    for at, cube in enumerate(cubes):
        cube.label = f"cube{{at}}"
        if COLOR:
            cube.color = bd.Color(COLOR)
    return bd.Compound(children=cubes, label="row")


if __name__ == "__main__":
    if sys.argv[1:] == ["--report"]:
        print(json.dumps(row.build().models[0]["delta"]))
    else:
        row()
"""


class BoundsTest(unittest.TestCase):
    """The facts walk in this process, on trees ``document.collect`` makes of build123d results."""

    def bounds(self, result) -> list:
        from cad._engine import delta, document

        tree = document.collect(result, "model")
        for part in tree.parts:
            part.key = document.part_key(part.shape)
        return delta._walked(tree)["bounds"]

    @staticmethod
    def exact(*placed) -> list:
        """The world box's size from each (shape, location) pair's exact box (``AddOptimal``) in the
        shape's own frame placed at the location, as ``cad inspect`` measures it, to the run line's
        figures."""
        from nanocct.Bnd import Bnd_Box
        from nanocct.BRepBndLib import BRepBndLib
        from nanocct.gp import gp_Pnt

        from cad._engine.delta import _shown

        low, high = [float("inf")] * 3, [float("-inf")] * 3
        for shape, location in placed:
            box = Bnd_Box()
            BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
            x0, y0, z0, x1, y1, z1 = box_limits(box)
            for x in (x0, x1):
                for y in (y0, y1):
                    for z in (z0, z1):
                        point = gp_Pnt(x, y, z)
                        if location:
                            point = point.Transformed(location.wrapped.Transformation())
                        for axis, value in enumerate((point.X(), point.Y(), point.Z())):
                            low[axis], high[axis] = min(low[axis], value), max(high[axis], value)
        return [_shown(b - a) for a, b in zip(low, high)]

    def test_a_free_form_part_is_measured_where_it_bulges_and_its_shape_is_left_as_it_was(self) -> None:
        import build123d as bd

        loft = bd.loft([bd.Plane.XY.offset(z) * bd.Circle(r) for z, r in ((0, 10), (20, 30), (40, 10))])
        side = next(face for face in loft.faces() if face.geom_type == bd.GeomType.BSPLINE)
        from nanocct.BRep import BRep_Tool

        surface = BRep_Tool.Surface_s(side.wrapped)
        poles = [(surface.Pole(i, j).X(), surface.Pole(i, j).Z()) for i in range(1, surface.NbUPoles() + 1)
                 for j in range(1, surface.NbVPoles() + 1)]
        self.assertEqual(self.bounds(loft), [60.0, 60.0, 40.0], "not its edges' 47.88 x 20.75 x 40")
        self.assertEqual(poles, [(surface.Pole(i, j).X(), surface.Pole(i, j).Z())
                                 for i in range(1, surface.NbUPoles() + 1) for j in range(1, surface.NbVPoles() + 1)],
                         "the face's own surface is not cut")
        # A torus's quick box is the octagon about its circles: 43.3 mm across a 40 mm cylinder.
        self.assertEqual(self.bounds(bd.fillet(bd.Cylinder(20, 30).edges(), 3)), [40.0, 40.0, 30.0])

    def test_sweeps_and_spline_edges_are_their_exact_boxes_placed_where_they_stand(self) -> None:
        import build123d as bd

        path = bd.Spline((0, 0, 0), (30, 20, 10), (60, -10, 40), (90, 0, 0))
        sweep = bd.sweep(bd.Plane(path @ 0, z_dir=path % 0) * bd.Circle(3), path)
        outline = bd.Spline((0, 0), (20, 25), (45, -5), (60, 10))
        blob = bd.extrude(bd.make_face(bd.Wire([outline, bd.Line((60, 10), (60, -20)), bd.Line((60, -20), (0, -20)),
                                                bd.Line((0, -20), (0, 0))])), 10)
        self.assertEqual(self.bounds(sweep), self.exact((sweep, None)))
        self.assertEqual(self.bounds(blob), [60.0, 47.49, 10.0], "not its spline's poles' 50.11")
        turned = bd.Rot(20, 0, 35) * bd.Pos(80, 0, 0) * sweep
        turned.label = "turned"
        blob.label = "blob"
        self.assertEqual(self.bounds(bd.Compound(children=[turned, blob], label="pair")),
                         self.exact((sweep, turned.location), (blob, None)))

    def test_a_periodic_surface_cut_from_a_hair_below_its_first_knot_is_measured_whole(self) -> None:
        """A face's parameter range on a periodic B-spline can start a hair below the first knot and span
        a whole period (motorbike's exhaust: -8.9e-16 to 2 pi + 2.6e-14). OCCT 8.0 cuts such a surface
        to one with no poles (no box: the face kept its coarser one) over a hair less than a period, and
        over a whole period or more crashes the process; the range is cut as one it handles
        (``delta._in_period``)."""
        import math

        from nanocct.Geom import Geom_CylindricalSurface, Geom_RectangularTrimmedSurface
        from nanocct.GeomConvert import GeomConvert
        from nanocct.gp import gp_Ax3

        from cad._engine import delta

        surface = GeomConvert.SurfaceToBSplineSurface_s(
            Geom_RectangularTrimmedSurface(Geom_CylindricalSurface(gp_Ax3(), 10.0), 0.0, 2 * math.pi, 0.0, 20.0))
        surface.SetUPeriodic()
        period = surface.UPeriod()
        hull = delta._hull(surface, -8.881784197001252e-16, period - 1e-12, 0.0, 20.0)
        self.assertIsNotNone(hull)
        for axis in range(2):
            self.assertLessEqual(hull[axis], -10.0 + 1e-6, "the whole circle, not a line at its seam")
            self.assertGreaterEqual(hull[axis + 3], 10.0 - 1e-6)
        whole = (0.0, period)
        self.assertEqual(delta._in_period(-8.881784197001252e-16, period + 2.6e-14, *whole), whole)
        self.assertEqual(delta._in_period(-1e-12, period - 1e-12, *whole), whole)
        self.assertEqual(delta._in_period(-1e-12, 3.0, *whole), (0.0, 3.0 + 1e-12))
        self.assertEqual(delta._in_period(period - 1e-12, period + 3.0, *whole), (0.0, 3.0 + 1e-12))
        start, end = delta._in_period(-1.0, 2.0, *whole)
        self.assertAlmostEqual(start, period - 1.0, places=12)
        self.assertAlmostEqual(end - start, 3.0, places=12)
        self.assertEqual(delta._in_period(1.0, 4.0, *whole), (1.0, 4.0))


class DeltaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-delta-")))
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.addClassCleanup(shutil.rmtree, engine, True)
        cls.env = viewer_service.watched({**os.environ, "PYTHONPATH": str(SRC), "CAD_RUNTIME_DIR": str(engine),
                                         "CAD_STATE_DIR": str(cls.folder / "state"),
                                         "CAD_CACHE_DIR": viewer_service.unwritable(cls.folder)},
                                        cls.addClassCleanup)
        cls.addClassCleanup(cls.run_, "-m", "cad._cli.engine_verbs", "stop")

    @classmethod
    def run_(cls, *args: str):
        return viewer_service.run([sys.executable, *args], cwd=cls.folder, env=cls.env)

    def built(self, count: int, *args: str, fail: bool = False, hole: float = 0, color: str | None = None):
        (self.folder / "row.py").write_text(textwrap.dedent(SCRIPT.format(count=count, fail=fail, hole=hole, color=color)),
                                            encoding="utf-8")
        return self.run_("row.py", *args)

    def delta(self, done) -> str:
        lines = done.stdout.splitlines()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(lines[0].startswith("built row.py::row"), done.stdout)
        return lines[1].replace("×", "x").replace("·", "|")

    def test_a_build_says_its_parts_and_bounds_against_the_build_before(self) -> None:
        self.assertEqual(self.delta(self.built(2)), "  parts 2 | bounds 30 x 10 x 10 mm | joints 0 | sequences 0")
        self.assertEqual(self.delta(self.built(4)),
                         "  parts 4 (+2) | bounds 70 x 10 x 10 mm (was 30 x 10 x 10) | joints 0 | sequences 0")
        failed = self.built(4, fail=True)
        self.assertEqual(failed.returncode, 1)
        self.assertNotIn("parts", failed.stdout + failed.stderr)
        self.assertEqual(json.loads(self.built(5, "--report").stdout.splitlines()[-1]),
                         {"first": False, "parts": {"now": 5, "was": 4}, "bounds": {"now": [90.0, 10.0, 10.0],
                                                                                     "was": [70.0, 10.0, 10.0]},
                          "joints": {"now": 0}, "sequences": {"now": 0}, "warnings": {"now": 0},
                          "changed": {"parts": 0, "looks": False}})
        # Edits that keep the bounds: a hole in every cube, then only a colour.
        self.assertEqual(self.delta(self.built(5, hole=2)),
                         "  parts 5 | bounds 90 x 10 x 10 mm | joints 0 | sequences 0 | changed 5")
        self.assertEqual(self.delta(self.built(5, hole=2, color="red")),
                         "  parts 5 | bounds 90 x 10 x 10 mm | joints 0 | sequences 0 | materials changed")


class RunLineTest(unittest.TestCase):
    def test_a_declared_file_is_said_once_by_the_report_and_by_the_log_only_where_the_writing_fails(self) -> None:
        from types import SimpleNamespace

        from cad._engine import build, export, said

        folder = Path(tempfile.gettempdir())
        xbf = SimpleNamespace(kind="xbf", path=folder / "sized.xbf")
        step = SimpleNamespace(kind="step", path=folder / "sized.step", tolerance=None, angle=None)
        # Written whole, the model's report holds each file, sized as an export sizes it: the log hears none.
        heard: list[str] = []
        report: dict = {}
        build._outputs([xbf], report, heard.append, lambda _path: (True, 21_990), lambda: None)
        self.assertEqual(heard, [])
        self.assertEqual([line.split(os.sep)[-1] for line in said.files(report)], ["sized.xbf (written, 21.5 KB)"])
        # A file that fails after another landed leaves no report of either: the log says the one on the disk.
        report = {}
        with mock.patch.object(export, "translate", side_effect=export.ExportRefused("the kernel refused it")):
            with self.assertRaisesRegex(export.ExportRefused, "the kernel refused it"):
                build._outputs([step, xbf], report, heard.append, lambda _path: (True, 21_990), lambda: None)
        self.assertEqual(len(heard), 1, heard)
        self.assertRegex(heard[0], r"^wrote .*sized\.xbf \(21\.5 KB\) in \d+\.\d\ds$")
        self.assertNotIn("files", report)
        # One that held its bytes already was not written, and is not said.
        heard.clear()
        with mock.patch.object(export, "translate", side_effect=export.ExportRefused("the kernel refused it")):
            with self.assertRaises(export.ExportRefused):
                build._outputs([step, xbf], {}, heard.append, lambda _path: (False, 21_990), lambda: None)
        self.assertEqual(heard, [])

    def test_a_run_s_report_is_flushed_as_it_is_said(self) -> None:
        # Through a pipe stdout is block-buffered: the report would wait for whatever the script does
        # after the call (a self-check loading the kernel), and the .xbf it names with it.
        import io
        from unittest import mock

        from cad._engine import said

        class Pipe(io.StringIO):
            flushed = ""

            def flush(self) -> None:
                self.flushed = self.getvalue()

        pipe = Pipe()
        report = {"ok": True, "model": "m.py::m", "memo": {"bodies_loaded": 1}, "timings": {}, "bodies": {},
                  "cache": {"from": "memory"}}
        with mock.patch("sys.stdout", pipe):
            said.reported([report], 0.1, None, False)
        self.assertTrue(pipe.flushed.startswith("took m.py::m in 0.10s: "), pipe.flushed)
        self.assertEqual(pipe.flushed, pipe.getvalue())

    def test_a_run_s_report_is_said_where_its_process_has_no_standard_output(self) -> None:
        # A program started with its standard output closed (as some schedulers start one): Python's is None, what
        # goes there goes nowhere, and what failed is said on stderr all the same.
        import io
        from types import SimpleNamespace
        from unittest import mock

        from cad._engine import said

        built = {"ok": True, "model": "m.py::m", "memo": {"bodies_loaded": 1}, "timings": {}, "bodies": {},
                 "cache": {"from": "memory"}, "id": "an-id"}
        failed = {"ok": False, "model": "m.py::n", "error": "n failed: no shape", "timings": {}}
        row = SimpleNamespace(written=True, path=Path("arm.urdf"), bytes=2048, seconds=0.01, robot={"links": 2})
        err = io.StringIO()
        with mock.patch("sys.stdout", None), mock.patch("sys.stderr", err), \
                mock.patch.object(said, "robot", return_value=["arm: 2 links"]):
            self.assertEqual(said.reported([built, failed], 0.1, None, False), 1)
            said.written([row])
        self.assertIn("n failed: no shape", err.getvalue())
        self.assertIn("arm: 2 links", err.getvalue())

    def test_a_stopped_run_names_unbuilt_models_only_where_its_code_calls_one_after(self) -> None:
        from types import SimpleNamespace

        from cad._engine import model as engine_model

        folder = Path(tempfile.mkdtemp(prefix="engine-after-"))
        self.addCleanup(shutil.rmtree, folder, True)
        script = folder / "parts.py"
        script.write_text("first()\nsecond()\nprint('done')\n", encoding="utf-8")
        models = {"first": engine_model.Model(lambda: None), "second": engine_model.Model(lambda: None), "print": print}
        frame = lambda line: SimpleNamespace(f_code=SimpleNamespace(co_filename=str(script)), f_lineno=line, f_globals=models)  # noqa: E731
        self.assertTrue(engine_model._calls_after(frame(1)), "second() comes after first()")
        self.assertFalse(engine_model._calls_after(frame(2)), "only a print after the last model")

    def test_one_miss_and_one_hit_are_singular(self) -> None:
        from cad._engine import said

        report = {"ok": True, "model": "m.py::m", "memo": {"misses": 1, "hits": 1}, "bodies": {"m": "run"},
                  "timings": {}}
        self.assertEqual(said.describe(report, 0.1, None), "built m.py::m in 0.10s: bodies 1 run; 1 miss, 1 hit")
        report["memo"] = {"misses": 2, "hits": 0}
        self.assertEqual(said.describe(report, 0.1, None), "built m.py::m in 0.10s: bodies 1 run; 2 misses, 0 hits")
        # Calls that ran uncached are counted beside the hits, and why their body is not retained is said under
        # the line with its remedy: the first four reasons, then how many more.
        report["memo"] = {"misses": 2, "hits": 9, "uncached": 6}
        report["bodies"] = {"m.py::m": "run"}
        report["retention"] = {"fallbacks": {"m.py::m": [f"runs OCCT's Maker{n} uncached (1 call): remedy" for n in range(6)],
                                             "m.py::other": ["runs OCCT's Maker uncached (1 call): another model's"]}}
        self.assertEqual(said.describe(report, 0.1, None).splitlines(), [
            "built m.py::m in 0.10s: bodies 1 run; 2 misses, 9 hits, 6 uncached",
            *(f"  not retained: m.py::m runs OCCT's Maker{n} uncached (1 call): remedy" for n in range(4)),
            "  not retained: and 2 more reasons"])
        # A run in a fresh worker says cold, one in a worker that built the script before warm.
        cold = {"ok": True, "model": "m.py::m", "memo": {"misses": 2, "hits": 0}, "bodies": {"m.py::m": "run"},
                "timings": {}}
        self.assertEqual(said.describe(cold, 67.7, True), "built m.py::m cold in 67.70s: bodies 1 run; 2 misses, 0 hits")
        self.assertEqual(said.describe(cold, 0.1, False), "built m.py::m warm in 0.10s: bodies 1 run; 2 misses, 0 hits")
        took = {"ok": True, "model": "m.py::m", "memo": {"bodies_loaded": 3}, "timings": {}, "bodies": {}, "cache": {"from": "memory"}}
        self.assertEqual(said.describe(took, 0.1, None), "took m.py::m in 0.10s: its document in memory holds the model's key, "
                                                          "3 bodies loaded, nothing ran")

    def test_a_build_that_waited_for_its_scripts_running_one_says_what_it_did_with_it(self) -> None:
        from cad._engine import said

        waited = {"script": "turbine.py", "ago": 21, "seconds": 206}
        took = {"ok": True, "model": "turbine.py::turbine", "memo": {"bodies_loaded": 1}, "timings": {},
                "bodies": {"turbine.py::turbine": "loaded"}, "cache": {"used": True, "from": "memory"}, "waited": waited}
        self.assertEqual(said.describe(took, 3.61, False),
                         "took turbine.py::turbine warm in 3.61s: its document in memory holds the model's key, "
                         "1 body loaded, nothing ran; took the build of turbine.py it waited 206s for")
        replayed = {"ok": True, "model": "turbine.py::turbine", "memo": {"misses": 0, "hits": 0}, "timings": {},
                    "bodies": {"turbine.py::turbine": "replayed"}, "waited": waited}
        self.assertEqual(said.describe(replayed, 3.61, False),
                         "built turbine.py::turbine warm in 3.61s: bodies 1 replayed; 0 misses, 0 hits; replayed "
                         "the build of turbine.py it waited 206s for")


if __name__ == "__main__":
    unittest.main()
