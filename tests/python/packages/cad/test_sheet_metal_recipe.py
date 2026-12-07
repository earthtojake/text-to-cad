"""A part modelled with build123d's sheet metal, as a model declares it: its solid as a STEP (the sheet
thickened) and its flat pattern as a DXF (the sheet unfolded, each bend's record read from the face map before
the pattern is cleaned into one outline, the bend lines on a layer for the way each folds). The files are what
a cutting and bending shop gets, and the checks read them: the blank and its bend lines where the bend
allowances put them, the drawing checks clean, and the sheet check passing with the sheet's own thickness,
bend radius and K-factor."""

from __future__ import annotations

import hashlib
import math
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

import build123d as bd
import ezdxf

import cad
from tests.python.support.shape_checks import sheet_metal
from cad._engine import api
from cad._engine.export.dxf import validate_drawing_document
from tests.python.support.paths import SOURCE_PATH
from tests.python.support.tmp_root import temporary_directory
from tests.python.support import operations

T, R, K = 2.0, 2.0, 0.42

BRACKET = f"""
import build123d as bd
from cad import dxf, step

T, R, K = {T}, {R}, {K}


def folded():
    with bd.BuildSheet(thickness=T, bend_radius=R, k_factor=K) as sheet:
        with bd.BuildSketch():
            bd.Rectangle(60, 40)
            with bd.Locations((10, 0)):
                bd.Circle(3, mode=bd.Mode.SUBTRACT)
        bd.flange(sheet.rims().sort_by(bd.Axis.X)[-1], length=25, angle=90)
        bd.flange(sheet.rims().sort_by(bd.Axis.X)[0], length=15, angle=-60)
    return sheet.sheet, sheet.sheet_parameters


@step
def bracket():
    shell, parameters = folded()
    return bd.thicken(shell, sheet_parameters=parameters)


@dxf
def bracket_flat():
    shell, parameters = folded()
    flat, face_map = bd.unfold(shell, parameters, align=bd.Align.MIN)
    bends = [face_map[face] for face in flat.faces() if face_map[face].is_bend]
    cut = flat.clean()
    cut.label = "CUT"
    up = bd.Compound([bend.bend_line for bend in bends if bend.up], label="BEND_UP")
    down = bd.Compound([bend.bend_line for bend in bends if not bend.up], label="BEND_DOWN")
    return bd.Compound(children=[cut, up, down])
"""


def allowance(angle: float) -> float:
    return math.radians(angle) * (R + K * T)


class SheetMetalRecipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        folder = temporary_directory(prefix="sheet-recipe-")
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        (cls.folder / "bracket.py").write_text(textwrap.dedent(BRACKET), encoding="utf-8")
        report = api.build_script(cls.folder / "bracket.py", daemon=False)
        for built in report.models:
            assert built["ok"], built

    def test_the_flat_pattern_is_the_blank_with_its_bend_lines_on_a_layer_for_each_way(self) -> None:
        path = self.folder / "bracket_flat.dxf"
        self.assertEqual([finding.render() for finding in validate_drawing_document(ezdxf.readfile(str(path)))], [])
        drawing = ezdxf.readfile(path)
        layers: dict[str, list] = {}
        for entity in drawing.modelspace():
            layers.setdefault(entity.dxf.layer, []).append(entity)
        self.assertEqual(sorted(layers), ["BEND_DOWN", "BEND_UP", "CUT"])
        # Laid from x = 0: the 15 mm flange, the 60 degree bend's strip, the 60 mm base, the 90 degree bend's,
        # and the 25 mm flange.
        points = [point for line in layers["CUT"] if line.dxftype() == "LINE" for point in (line.dxf.start, line.dxf.end)]
        xs, ys = [point.x for point in points], [point.y for point in points]
        self.assertAlmostEqual(max(xs) - min(xs), 15 + allowance(60) + 60 + allowance(90) + 25, places=3)
        self.assertAlmostEqual(max(ys) - min(ys), 40, places=6)
        self.assertEqual([circle.dxf.radius for circle in layers["CUT"] if circle.dxftype() == "CIRCLE"], [3.0])
        (down,), (up,) = layers["BEND_DOWN"], layers["BEND_UP"]
        self.assertAlmostEqual(down.dxf.start.x, 15 + allowance(60) / 2, places=3)
        self.assertAlmostEqual(up.dxf.start.x, 15 + allowance(60) + 60 + allowance(90) / 2, places=3)
        for line in (down, up):
            self.assertAlmostEqual(line.dxf.start.x, line.dxf.end.x, places=6)
            self.assertAlmostEqual(abs(line.dxf.end.y - line.dxf.start.y), 40, places=6)
        # Dashed, so a shop that reads line types rather than layer names does not cut them.
        self.assertEqual({name: drawing.layers.get(name).dxf.linetype for name in layers},
                         {"CUT": "Continuous", "BEND_UP": "DASHED", "BEND_DOWN": "DASHED"})

        # The cut-file check reads both layers as bends' centre lines.
        checked = operations.dfm(path, thickness=T)
        self.assertEqual(checked.status, "ok", checked.human_lines())
        read = [finding for finding in checked.findings if finding.code == "sheet.bend_lines_read"]
        self.assertEqual(len(read), 1)
        self.assertIn("2 bend line(s)", read[0].message)

    def test_the_solid_passes_the_sheet_check_with_the_sheet_s_own_parameters(self) -> None:
        part = bd.import_step(self.folder / "bracket.step")
        checked = sheet_metal(part, thickness=T, bend_radius=R, k_factor=K)
        self.assertEqual(checked.status, "ok", checked.human_lines())
        bends = sorted(checked.measurements["bends"]["items"], key=lambda bend: bend["angle_deg"])
        self.assertEqual([(bend["angle_deg"], bend["inside_radius_mm"], bend["k_factor"]) for bend in bends],
                         [(60.0, R, K), (90.0, R, K)])
        self.assertEqual([bend["bend_allowance_mm"] for bend in bends],
                         [round(allowance(60), 4), round(allowance(90), 4)])

    def test_the_retired_unfold_answers_what_its_warning_s_recipe_gives(self) -> None:
        # cad.build123d.unfold is build123d's own sheet metal now, as its warning says: a part's sheet found by
        # sheet_shells, developed by unfold with the K the call used (Hubs's chart's where it gave none: 0.38 for
        # steel bent to 1 t) and cleaned into one outline, its bend lines from the face map. The pattern lies as the
        # sheet does, which may be the other side up from the retired call's: this bracket's lies the same way, one
        # modelled as filleted boxes the other, and turned over it is the same blank, hole for hole.
        import warnings

        import cad.build123d

        def blank(cut: bd.Shape, lines: list[bd.Edge]) -> tuple:
            box = cut.bounding_box()
            holes = sorted(tuple(round(c, 3) for c in edge.arc_center) for edge in cut.edges()
                           if edge.geom_type == bd.GeomType.CIRCLE)
            ends = sorted(tuple(sorted(tuple(round(c, 3) for c in point) for point in (line @ 0, line @ 1)))
                          for line in lines)
            return round(cut.area, 3), tuple(round(c, 3) for c in (*box.min, *box.max)), holes, ends

        def recipe(part: bd.Shape, k: float, turned: bool) -> tuple:
            sheet, _other, thickness = bd.sheet_shells(part)
            self.assertAlmostEqual(thickness, T, places=6)
            flat, face_map = bd.unfold(sheet, bd.SheetMetalParameters(thickness=thickness, k_factor=k))
            lines = [face_map[face].bend_line for face in flat.faces() if face_map[face].is_bend]
            cut = flat.clean()
            if turned:
                cut, lines = cut.mirror(bd.Plane.YZ), [line.mirror(bd.Plane.YZ) for line in lines]
            return blank(cut, lines)

        legs = (bd.Box(60, 40, T, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
                + bd.Box(T, 40, 30, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN)))
        along = legs.edges().filter_by(bd.Axis.Y)
        inside = [edge for edge in along if abs(edge.center().X - T) < 1e-6 and abs(edge.center().Z - T) < 1e-6]
        outside = [edge for edge in along if abs(edge.center().X) < 1e-6 and abs(edge.center().Z) < 1e-6]
        boxes = legs.fillet(R, inside).fillet(R + T, outside) - bd.Pos(40, 10, 0) * bd.Cylinder(3, 10)

        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            retired = cad.build123d.unfold(bd.import_step(self.folder / "bracket.step"), k_factor=K, bend_lines=True)
        self.assertTrue(any("bd.sheet_shells" in str(warning.message) for warning in said), [str(w.message) for w in said])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", cad.CadDeprecationWarning)
            charted = cad.build123d.unfold(boxes, bend_lines=True)
        for name, (cut, lines), part, k, turned in (
                ("the bracket", retired.children, bd.import_step(self.folder / "bracket.step"), K, False),
                ("the filleted boxes", charted.children, boxes, 0.38, True)):
            with self.subTest(name):
                self.assertEqual(recipe(part, k, turned), blank(cut, lines.edges()))
                self.assertNotEqual(recipe(part, k, not turned), blank(cut, lines.edges()))


# A tray whose corner is relieved to continue the gap its two flanges leave (build123d gathers the corner's
# walls in a set, ordered by where each face's object sits in memory) and whose third flange stops short of
# the edge, its bend's ends relieved.
TRAY = """
import build123d as bd
from cad import dxf, step, xbf


def folded():
    with bd.BuildSheet(thickness=2, bend_radius=2, k_factor=0.42) as sheet:
        with bd.BuildSketch():
            bd.Rectangle(60, 40)
        bd.flange(sheet.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[-1], length=20)
        bd.flange(sheet.rims().filter_by(bd.Axis.X).sort_by(bd.Axis.Y)[-1], length=20)
        base = sheet.flats().sort_by(bd.Axis.Z)[0]
        bd.corner_relief(base.vertices().sort_by(lambda v: v.X + v.Y)[-1], bd.ReliefType.CONSTANT_WIDTH, depth=4)
        bd.flange(sheet.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[0], length=15, gaps=8)
        bd.bend_relief(sheet.bends().sort_by(bd.Axis.X)[0], bd.ReliefType.OBROUND)
    return sheet.sheet, sheet.sheet_parameters


@xbf
@step
def tray():
    shell, parameters = folded()
    return bd.thicken(shell, sheet_parameters=parameters)


@dxf
def tray_flat():
    shell, parameters = folded()
    flat, face_map = bd.unfold(shell, parameters, align=bd.Align.MIN)
    lines = [face_map[face].bend_line for face in flat.faces() if face_map[face].is_bend]
    cut = flat.clean()
    cut.label = "CUT"
    return bd.Compound(children=[cut, bd.Compound(lines, label="BEND")])
"""


class ReliefRunOrderTest(unittest.TestCase):
    #: Cold builds in fresh processes, each with its own hash seed and address layout and a different number of
    #: shapes made before the tray. The order build123d meets faces in follows where they sit in memory, which
    #: two processes share half the time when two faces can come either way round; eight all share it one time
    #: in 128. Four at a time, they take about 7 seconds on eight cores and 14 on two.
    PROCESSES = 8

    def test_relieved_corners_and_bend_ends_are_the_same_bytes_in_every_process(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        folder = temporary_directory(prefix="sheet-reliefs-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)

        def build(index: int) -> tuple[subprocess.CompletedProcess, dict[str, str]]:
            here = root / str(index)
            here.mkdir()
            (here / "tray.py").write_text(textwrap.dedent(TRAY), encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": SOURCE_PATH, "PYTHONHASHSEED": str(1 + 7919 * index),
                   "CAD_RUNTIME_DIR": str(here / "runtime"), "CAD_STATE_DIR": str(here / "state"),
                   "CAD_CACHE_DIR": str(here / "cache")}
            done = subprocess.run([sys.executable, "-B", "-c", "import build123d as bd; "
                                   f"made = [bd.Box(1, 1, 1 + n) for n in range({5 * index})]; "
                                   "import tray; tray.tray.build(daemon=False); tray.tray_flat.build(daemon=False)"],
                                  cwd=here, env=env, capture_output=True, text=True, timeout=300)
            files = {name: hashlib.sha256((here / name).read_bytes()).hexdigest() if done.returncode == 0 else ""
                     for name in ("tray.xbf", "tray.step", "tray_flat.dxf")}
            return done, files

        with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
            runs = list(pool.map(build, range(self.PROCESSES)))
        for done, _files in runs:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        first = runs[0][1]
        self.assertTrue(all(first.values()))
        for index, (_done, files) in enumerate(runs[1:], start=1):
            self.assertEqual(first, files, f"process {index} wrote other bytes than process 0")


if __name__ == "__main__":
    unittest.main()
