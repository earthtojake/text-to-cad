"""Body retention: a model body whose bytes are what they were is not run; its last run is
replayed, its result the same objects and its trace the one a run leaves -- so names, the
file and the caller's own calls are what they would be had it run."""

from __future__ import annotations

import json
import multiprocessing
import os
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

import build123d as bd

from cad._engine import build as engine_build
from cad._engine import document
from cad._engine.kernel import memo

SHARED = """
WIDTH = {width}
"""

LEFT = """
import build123d as bd
from cad._engine import model
from shared import WIDTH


@model("XBF/left.xbf")
def left():
    plate = bd.fillet(bd.Box(WIDTH, 8, 3).edges().filter_by(bd.Axis.Z), 1)
    plate = plate - bd.Cylinder(1.5, 10)
    plate.label = "left"
    return plate
"""

RIGHT = """
import build123d as bd
from cad._engine import model
from shared import WIDTH


@model("XBF/right.xbf")
def right():
    return bd.Box(WIDTH, 4, 4) - bd.Pos(1, 0, 0) * bd.Box(2, 2, 10)
"""

BOUGHT = """
from pathlib import Path

import build123d as bd
from cad._engine import model, read_step


@model("XBF/bought.xbf")
def bought():
    return read_step(Path(__file__).parent / "bought.step")
"""

ROOT = """
import build123d as bd
from cad._engine import model
from left import left
from right import right
from bought import bought

HOLE = {hole}


@model("XBF/root.xbf")
def root():
    before = bd.Box(1, 1, 1)
    one = left().shape
    two = left().shape.moved(bd.Location((0, 20, 0)))
    two.label = "two"
    plate = left().shape.moved(bd.Location((0, 40, 0))) - bd.Pos(3, 40, 0) * bd.Cylinder(HOLE, 10)
    plate.label = "plate"
    after = bd.Box(1, 1, 1).moved(bd.Location((0, -20, 0)))
    after.label = "after"
    before.label = "before"
    return bd.Compound(children=[one, two, plate, right().shape.moved(bd.Location((40, 0, 0))),
                                 bought().shape.moved(bd.Location((-40, 0, 0))), before, after], label="root")
"""


def _counts(report: dict) -> tuple[int, int]:
    return report["memo"]["bodies_run"], report["memo"]["bodies_skipped"]


def _replays_unchanged(case: unittest.TestCase) -> None:
    """Body retention is what these tests watch, on unchanged builds too: the whole-model skip
    a warm worker takes when its document holds the model's key (``build._previous``, held by
    test_previous) is set aside, so an unchanged root is replayed as a body."""
    patch = mock.patch.object(engine_build, "_previous", return_value=({"used": False, "reason": "set aside"}, None))
    patch.start()
    case.addCleanup(patch.stop)


class BodiesCase(unittest.TestCase):
    def setUp(self) -> None:
        memo.clear()
        engine_build._WRITTEN.clear()
        engine_build._PARTS.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("CAD_ENGINE_BODIES", None)
        os.environ.pop("CAD_ENGINE_MEMO", None)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-bodies-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.write("shared.py", SHARED.format(width=10))
        self.write("left.py", LEFT)
        self.write("right.py", RIGHT)
        self.write("bought.py", BOUGHT)
        self.write("root.py", ROOT.format(hole=1.0))
        self.stock(3)

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        os.utime(path, ns=(time.time_ns(), time.time_ns()))

    def stock(self, size: float) -> None:
        path = self.folder / "bought.step"
        bd.export_step(bd.Compound(children=[bd.Solid.make_box(size, 2, 2)]), str(path))
        os.utime(path, ns=(time.time_ns(), time.time_ns()))

    def build(self) -> dict:
        report = engine_build.build(self.folder / "root.py", ["root"], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report

    def document(self) -> tuple[bytes, dict]:
        path = self.folder / "XBF/root.xbf"
        loaded = document.load(path)
        return path.read_bytes(), {p.name: (dict(p.face_names), dict(p.edge_names)) for p in loaded.prototypes}


class RetentionTest(BodiesCase):
    def test_names_and_the_file_are_the_same_whether_a_child_ran_or_was_replayed(self) -> None:
        self.build()
        self.write("root.py", ROOT.format(hole=1.25))
        report = self.build()
        self.assertEqual(_counts(report), (1, 3), "the root ran, its three children were replayed")
        replayed = self.document()
        # The same sources built by a process that has run nothing: every body runs.
        memo.clear()
        engine_build._WRITTEN.clear()
        engine_build._PARTS.clear()
        (self.folder / "XBF/root.xbf").unlink()
        self.assertEqual(_counts(self.build()), (4, 0))
        ran = self.document()
        self.assertEqual(replayed[1], ran[1], "every element name")
        self.assertTrue(any(names[0] for names in ran[1].values()))
        self.assertEqual(replayed[0], ran[0], "the xbf's bytes")

    def test_an_edit_in_a_module_two_bodies_import_reruns_both(self) -> None:
        self.build()
        self.write("shared.py", SHARED.format(width=12))
        self.assertEqual(_counts(self.build()), (3, 1), "left, right and the root ran; bought was replayed")

    def test_a_changed_file_input_reruns_the_body_that_reads_it(self) -> None:
        self.build()
        self.stock(5)
        report = self.build()
        # The reader ran, and the root whose result holds it; left and right were replayed.
        self.assertEqual(_counts(report), (2, 2))
        self.assertGreater(report["memo"]["misses"], 0)

    def test_an_edit_in_the_root_reruns_the_root_alone(self) -> None:
        self.build()
        self.write("root.py", ROOT.format(hole=1.5))
        report = self.build()
        self.assertEqual(_counts(report), (1, 3))
        self.assertEqual(_counts(self.build()), (0, 4), "nothing changed: the root and its children are replayed")

    def test_a_replayed_child_placed_twice_is_still_one_prototype(self) -> None:
        self.build()
        self.write("root.py", ROOT.format(hole=1.5))
        report = self.build()
        self.assertEqual(_counts(report), (1, 3))
        self.assertEqual(report["named"], 1, "only the newly cut plate: the replayed child's part is the run's own")
        structure = document.load(self.folder / "XBF/root.xbf").structure()
        by_path = {i["path"]: i["prototype"] for i in structure["instances"]}
        self.assertEqual(by_path["root/left"], by_path["root/two"])
        self.assertNotEqual(by_path["root/left"], by_path["root/plate"])

    def test_the_report_and_the_stats_count_bodies_run_and_skipped(self) -> None:
        before = memo.stats()
        self.assertEqual(_counts(self.build()), (4, 0))
        self.assertEqual(_counts(self.build()), (0, 4))
        after = memo.stats()
        self.assertEqual((after["bodies_run"] - before["bodies_run"], after["bodies_skipped"] - before["bodies_skipped"]),
                         (4, 4))


class OrdinalTest(BodiesCase):
    def test_a_caller_s_calls_are_keyed_alike_whether_its_child_ran_or_was_replayed(self) -> None:
        # The root makes the same box before and after calling its children: a replayed
        # child makes no call, so the root's ordinals -- and what it hits -- are the same.
        self.build()
        self.write("root.py", ROOT.format(hole=1.5))
        replayed = self.build()["memo"]
        memo.clear()
        self.write("root.py", ROOT.format(hole=1.0))
        os.environ["CAD_ENGINE_BODIES"] = "0"
        self.build()
        self.write("root.py", ROOT.format(hole=1.5))
        ran = self.build()["memo"]
        self.assertEqual(_counts({"memo": ran}), (4, 0))
        self.assertEqual(replayed["misses"], ran["misses"], "the root missed the same calls")
        root_calls = replayed["hits"] + replayed["misses"]
        self.assertLess(replayed["misses"], root_calls, "its unchanged calls hit")


DIMENSIONS = '''
"""Dimensions the parts share."""
import build123d as bd

WIDTH = 10.0
HEIGHT = {height}
SPARE = 1.0


def plate(width):
    """A plate."""
    return bd.Box(width, 8, {thickness})


def {spare}():
    return SPARE
'''

HELPERS = """
import build123d as bd
from dimensions import plate


def holed(width):
    return plate(width) - bd.Cylinder(1, 10)
"""

BRACKET = """
from cad._engine import model
from dimensions import WIDTH
from helpers import holed


@model("XBF/bracket.xbf")
def bracket():
    return holed(WIDTH)
"""

SPACER = """
import build123d as bd
from cad._engine import model
import dimensions


@model("XBF/spacer.xbf")
def spacer():
    return bd.Box(dimensions.HEIGHT, 2, 2)
"""

PROBE = """
import build123d as bd
from cad._engine import model
import dimensions

WHICH = "HEI" + "GHT"


@model("XBF/probe.xbf")
def probe():
    return bd.Box(getattr(dimensions, WHICH), 3, 3)
"""

ASSEMBLY = """
import build123d as bd
from cad._engine import model
from bracket import bracket
from spacer import spacer


@model("XBF/assembly.xbf")
def assembly():
    return bd.Compound(children=[bracket().shape, spacer().shape.moved(bd.Location((30, 0, 0)))], label="assembly")
"""


class SymbolsCase(BodiesCase):
    """A body is keyed by the symbols its code reaches: ``bracket`` reaches ``holed`` and,
    through it, ``plate`` and ``WIDTH``; ``spacer`` reads ``HEIGHT`` off the module;
    ``probe`` reads a name it computes, so its module falls back to its bytes."""

    def setUp(self) -> None:
        super().setUp()
        self.dimensions(height=4.0)
        self.write("helpers.py", HELPERS)
        self.write("bracket.py", BRACKET)
        self.write("spacer.py", SPACER)
        self.write("probe.py", PROBE)
        self.write("assembly.py", ASSEMBLY)

    def dimensions(self, height: float = 4.0, thickness: float = 3.0, spare: str = "spare") -> None:
        self.write("dimensions.py", DIMENSIONS.format(height=height, thickness=thickness, spare=spare))

    def assemble(self) -> tuple[int, int]:
        report = engine_build.build(self.folder / "assembly.py", ["assembly"], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return _counts(report)

    def probe(self) -> dict:
        report = engine_build.build(self.folder / "probe.py", ["probe"], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report


class SymbolsTest(SymbolsCase):
    def test_a_constant_edit_runs_the_bodies_that_read_it_and_replays_the_rest(self) -> None:
        self.assertEqual(self.assemble(), (3, 0))
        self.dimensions(height=5.0)
        self.assertEqual(self.assemble(), (2, 1), "spacer reads HEIGHT and the assembly holds it; bracket replayed")

    def test_an_edit_to_a_function_runs_every_body_that_reaches_it(self) -> None:
        self.assemble()
        self.dimensions(thickness=3.5)
        # bracket calls holed, which calls plate: two steps away, still its code.
        self.assertEqual(self.assemble(), (2, 1), "bracket and the assembly ran; spacer replayed")

    def test_comments_blank_lines_and_docstrings_run_nothing(self) -> None:
        self.assemble()
        text = (self.folder / "dimensions.py").read_text(encoding="utf-8")
        text = text.replace('"""Dimensions the parts share."""', '"""What the parts share."""\n\n# in millimetres')
        text = text.replace('    """A plate."""', '    """A plate,\n    drilled by its callers."""\n    # flat')
        self.write("dimensions.py", text)
        self.write("helpers.py", "# helpers\n\n\n" + HELPERS.replace("def holed(width):", 'def holed(width):\n    """Holed."""'))
        self.write("assembly.py", ASSEMBLY.replace("@model", "\n# the top\n@model"))
        self.assertEqual(self.assemble(), (0, 3))

    def test_a_document_type_a_body_reads_keeps_its_module_s_docstring_out_of_its_key(self) -> None:
        reader = '"""Reads a file."""\nimport build123d as bd\nfrom cad import step, xbf\n\n\n' + (
            '@xbf("XBF/reader.xbf")\ndef reader():\n    assert callable(step.read)\n    return bd.Box(2, 2, 2)\n')
        self.write("reader.py", reader)
        engine_build.build(self.folder / "reader.py", ["reader"], cwd=self.folder)
        self.write("reader.py", reader.replace("Reads a file.", "Reads a file, and says so."))
        report = engine_build.build(self.folder / "reader.py", ["reader"], cwd=self.folder)[-1]
        self.assertEqual((_counts(report), report["retention"]["fallbacks"]), ((0, 1), {}))

    def test_a_computed_getattr_falls_back_to_its_module_s_bytes(self) -> None:
        self.probe()
        self.assertEqual(_counts(self.probe()), (0, 1))
        self.dimensions(spare="extra")  # nothing the probe names, but its module's bytes
        report = self.probe()
        self.assertEqual(_counts(report), (1, 0))
        reasons = report["retention"]["fallbacks"]["probe.py::probe"]
        self.assertTrue(any("getattr with a computed name" in reason for reason in reasons), reasons)
        # The assembly's bodies read nothing they cannot follow.
        self.assemble()
        self.dimensions(height=4.0, spare="other")
        self.assertEqual(self.assemble(), (0, 3))

    def test_renaming_runs_the_users_of_what_was_renamed_and_nothing_else(self) -> None:
        self.assemble()
        self.dimensions(spare="renamed")
        self.assertEqual(self.assemble(), (0, 3), "nothing reaches the renamed function")
        self.write("dimensions.py", DIMENSIONS.format(height=4.0, thickness=3.0, spare="renamed")
                   .replace("def plate(", "def slab("))
        self.write("helpers.py", HELPERS.replace("plate", "slab"))
        self.assertEqual(self.assemble(), (2, 1), "bracket reaches it and the assembly holds bracket")


DISPATCH = """
import contextlib
import functools


@functools.singledispatch
def width(value):
    return 1.0


@width.register
def _(value: int):
    return {width}


@contextlib.contextmanager
def held():
    yield {held}


class Gauge:
    @functools.singledispatchmethod
    def depth(self, value):
        return 1.0

    @depth.register
    def _(self, value: int):
        return {depth}

    @functools.singledispatchmethod
    @classmethod
    def rated(cls, value):
        return 1.0

    @rated.register
    @classmethod
    def _(cls, value: int):
        return {rated}

    @rated.register
    @classmethod
    def _(cls, value: str):
        return 1.0
"""

ELSEWHERE = """
from dispatch import Gauge, width


@width.register
def _(value: float):
    return {width}


@Gauge.depth.register
def _(self, value: float):
    return {depth}
"""

DISPATCHED = """
import build123d as bd
from cad._engine import model
from dispatch import Gauge, held, width

import elsewhere  # what a float runs


@model("XBF/by_int.xbf")
def by_int():
    return bd.Box(width(1), 1, 1)


@model("XBF/by_float.xbf")
def by_float():
    return bd.Box(width(1.0), 1, 1)


@model("XBF/managed.xbf")
def managed():
    with held() as size:
        return bd.Box(size, 1, 1)


@model("XBF/gauged.xbf")
def gauged():
    return bd.Box(Gauge().depth(1), 1, 1)


@model("XBF/gauged_float.xbf")
def gauged_float():
    return bd.Box(Gauge().depth(1.0), 1, 1)


@model("XBF/rated.xbf")
def rated():
    return bd.Box(Gauge.rated(1), 1, 1)
"""


class WrapperTest(BodiesCase):
    """A library's function that wraps one of the model's -- a ``contextlib.contextmanager``'s, a
    ``functools.singledispatch`` dispatcher's -- counts by what it wraps, and a dispatcher made of the model's
    function, a method's (``functools.singledispatchmethod``) among them, by every function it holds, wherever it
    was registered: an edit of any of them runs the bodies that reach it."""

    def setUp(self) -> None:
        super().setUp()
        self.dispatch()
        self.elsewhere()
        self.write("dispatched.py", DISPATCHED)
        self.fallbacks: dict = {}

    def dispatch(self, width: float = 3.0, held: float = 2.0, depth: float = 4.0, rated: float = 7.0) -> None:
        self.write("dispatch.py", DISPATCH.format(width=width, held=held, depth=depth, rated=rated))

    def elsewhere(self, width: float = 5.0, depth: float = 6.0) -> None:
        self.write("elsewhere.py", ELSEWHERE.format(width=width, depth=depth))

    def built(self, name: str) -> tuple[tuple[int, int], float]:
        report = engine_build.build(self.folder / "dispatched.py", [name], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        self.fallbacks.update(report["retention"]["fallbacks"])
        return _counts(report), round(report["facts"]["bounds"][0], 3)

    def test_a_function_a_dispatcher_runs_counts_wherever_it_was_registered(self) -> None:
        self.assertEqual((self.built("by_int"), self.built("by_float")), (((1, 0), 3.0), ((1, 0), 5.0)))
        self.assertEqual((self.built("by_int"), self.built("by_float")), (((0, 1), 3.0), ((0, 1), 5.0)))
        self.dispatch(width=3.5)
        self.assertEqual(self.built("by_int"), ((1, 0), 3.5))
        self.elsewhere(width=5.5)
        self.assertEqual(self.built("by_float"), ((1, 0), 5.5))
        self.assertEqual(self.fallbacks, {}, "each is followed: no module counts by its bytes")

    def test_a_context_manager_counts_by_its_function(self) -> None:
        self.assertEqual(self.built("managed"), ((1, 0), 2.0))
        self.assertEqual(self.built("managed"), ((0, 1), 2.0))
        self.dispatch(held=2.5)
        self.assertEqual(self.built("managed"), ((1, 0), 2.5))
        self.assertEqual(self.fallbacks, {})

    def test_a_method_that_dispatches_counts_by_every_function_it_holds(self) -> None:
        self.assertEqual((self.built("gauged"), self.built("gauged_float")), (((1, 0), 4.0), ((1, 0), 6.0)))
        self.assertEqual((self.built("gauged"), self.built("gauged_float")), (((0, 1), 4.0), ((0, 1), 6.0)))
        self.dispatch(depth=4.5)
        self.assertEqual(self.built("gauged"), ((1, 0), 4.5))
        self.elsewhere(depth=6.5)
        self.assertEqual(self.built("gauged_float"), ((1, 0), 6.5))
        self.assertEqual(self.fallbacks, {}, "the method's dispatcher is followed, not its module by its bytes")

    def test_a_class_method_that_dispatches_counts_by_a_function_no_name_holds_any_more(self) -> None:
        self.assertEqual(self.built("rated"), ((1, 0), 7.0))
        self.assertEqual(self.built("rated"), ((0, 1), 7.0))
        self.dispatch(rated=7.5)
        self.assertEqual(self.built("rated"), ((1, 0), 7.5), "the class's `_` is the function registered last")
        self.assertEqual(self.fallbacks, {})


READER = """
import json
import os
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).parent
GAP = {gap}


def config():
    try:
        with open(HERE / "data.json", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return {{"width": 2}}


@model("XBF/reader.xbf")
def reader():
    return bd.Box(config()["width"], 1, 1)


@model("XBF/holder.xbf")
def holder():
    return bd.Compound(children=[reader().shape, bd.Pos(GAP, 0, 0) * bd.Box(1, 1, 1)])


@model("XBF/writer.xbf")
def writer():
    with open(HERE / "note.txt", "w", encoding="utf-8") as handle:
        handle.write("built")
    return bd.Box(1, 1, 1)


@model("XBF/piped.xbf")
def piped():
    handle = os.open(HERE / "pipe", os.O_RDONLY | os.O_NONBLOCK)
    try:
        data = os.read(handle, 16)
    finally:
        os.close(handle)
    return bd.Box(float(data or 4), 1, 1)
"""


RAW = """
import build123d as bd
from build123d.topology.shape_core import downcast
from nanocct.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from nanocct.gp import gp_Ax2, gp_Dir, gp_Pnt
from cad._engine import model


@model("XBF/raw.xbf")
def raw():
    peg = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 2.0, 5.0).Shape()
    return bd.Compound(children=[bd.Solid(downcast(peg)), bd.Box(3, 3, 3)])
"""


class UncachedTest(BodiesCase):
    def test_the_report_names_each_call_that_ran_uncached_and_the_remedy(self) -> None:
        # A shape OCCT made past the memo's list has no key, so the build123d call given it runs
        # uncached and the body is never retained: the build says which call, how often, and why.
        self.write("raw.py", RAW)
        report = engine_build.build(self.folder / "raw.py", ["raw"], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        self.assertGreater(report["memo"]["uncached"], 0)
        reasons = report["retention"]["fallbacks"]["raw.py::raw"]
        self.assertTrue(any(reason.startswith("runs build123d's ") and " uncached (" in reason
                            and "make that shape with build123d's operation" in reason for reason in reasons), reasons)


# build123d's sum of sketches starts from an empty one: ``bd.Sketch() + [a, b]`` fuses with an
# empty shape as the boolean's own operand.
SUMMED = """
import build123d as bd
from cad._engine import model


@model
def summed():
    teeth = bd.Sketch() + [bd.Rot(0, 0, a) * bd.Rectangle(20, 2) for a in (0, 60, 120)]
    return bd.extrude(teeth, amount=3)
"""


class EmptyShapeTest(BodiesCase):
    def test_a_sum_that_starts_from_an_empty_sketch_is_keyed_and_replays(self) -> None:
        self.write("summed.py", SUMMED)
        statuses = []
        for _ in range(2):
            report = engine_build.build(self.folder / "summed.py", ["summed"], cwd=self.folder)[-1]
            self.assertTrue(report["ok"], report)
            self.assertEqual((report["memo"]["uncached"], report["retention"]["fallbacks"]), (0, {}))
            statuses.append(report["bodies"]["summed.py::summed"])
        self.assertEqual(statuses, ["run", "replayed"])


# build123d's sheet metal: every operation sews its reference shell past build123d's own sewing helper,
# and its unfold returns the flat pattern with a face map of records holding the bend lines.
SHEET = """
import build123d as bd
from cad._engine import model


@model
def sheet():
    with bd.BuildSheet(thickness=2, bend_radius=2, k_factor=0.42) as folded:
        with bd.BuildSketch():
            bd.Rectangle(60, 40)
        with bd.Locations((10, 0)):
            bd.Circle(3, mode=bd.Mode.SUBTRACT)
        bd.flange(folded.rims().sort_by(bd.Axis.X)[-1], length=25, angle=90)
        bd.flange(folded.rims().sort_by(bd.Axis.X)[0], length=15, angle=-60)
        bd.hem(folded.rims().filter_by(bd.Axis.X).sort_by(bd.Axis.Y)[-1], bd.HemType.OPEN, width=8, opening=2)
    part = bd.thicken(folded.sheet, sheet_parameters=folded.sheet_parameters)
    flat, face_map = bd.unfold(folded.sheet, folded.sheet_parameters, align=bd.Align.MIN)
    lines = [face_map[face].bend_line for face in flat.faces() if face_map[face].is_bend]
    cut = flat.clean()
    cut.label = "CUT"
    return bd.Compound(children=[part, bd.Pos(0, 0, -50) * cut, bd.Compound(lines, label="BEND")])
"""


# What rolls a strip of the blank onto a bend's cylinder (a jog, a bend, a flange set back from its edge), a
# relief cut in a face's development and written back onto its surface, a solid taken back to its sheet, and a
# curved face offset within its surface.
FOLDS = """
import build123d as bd
from cad._engine import model


@model
def folds():
    with bd.BuildSheet(thickness=1, bend_radius=1, k_factor=0.42) as folded:
        with bd.BuildSketch():
            bd.Rectangle(60, 40)
        bd.flange(folded.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[-1], length=20)
        bd.flange(folded.rims().filter_by(bd.Axis.X).sort_by(bd.Axis.Y)[-1], length=20,
                  position=bd.BendPosition.CENTER)
        base = folded.flats().sort_by(bd.Axis.Z)[0]
        bd.corner_relief(base.vertices().sort_by(lambda v: v.X + v.Y)[-1], bd.ReliefType.ROUND, radius=3)
        bd.jog(folded.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[0], offset=5, length=10)
    part = bd.thicken(folded.sheet, sheet_parameters=folded.sheet_parameters)
    halves = bd.Shell([bd.Pos(-15, 0) * bd.Rectangle(30, 40).face(), bd.Pos(15, 0) * bd.Rectangle(30, 40).face()])
    bent = bd.bend(halves.faces().sort_by(bd.Axis.X)[0].fold_lines()[0], angle=90,
                   sheet_parameters=folded.sheet_parameters)
    sheet, _, _ = bd.sheet_shells(part)
    rim = bd.offset(bd.Cylinder(10, 20).faces().filter_by(bd.GeomType.CYLINDER)[0], -1)
    return bd.Compound(children=[part, bd.Pos(0, 0, 50) * bent, bd.Pos(0, 0, 100) * sheet, bd.Pos(0, 0, 150) * rim])
"""


class SheetMetalTest(BodiesCase):
    def assert_keyed_and_replayed(self, name: str, source: str) -> None:
        self.write(f"{name}.py", source)
        statuses = []
        for _ in range(2):
            report = engine_build.build(self.folder / f"{name}.py", [name], cwd=self.folder)[-1]
            self.assertTrue(report["ok"], report)
            self.assertEqual((report["memo"]["uncached"], report["retention"]["fallbacks"]), (0, {}))
            statuses.append(report["bodies"][f"{name}.py::{name}"])
        self.assertEqual(statuses, ["run", "replayed"])

    def test_a_sheet_its_solid_and_its_flat_pattern_are_keyed_and_replay(self) -> None:
        self.assert_keyed_and_replayed("sheet", SHEET)

    def test_a_jog_a_bend_a_relief_a_sheet_taken_back_and_a_curved_offset_are_keyed_and_replay(self) -> None:
        self.assert_keyed_and_replayed("folds", FOLDS)


class ReadTracingTest(unittest.TestCase):
    """A file a body reads itself is one of its inputs, by its bytes (``_audited``,
    ``_ReadInput``): the body is replayed while they stay and runs when they change or the
    file goes; a file opened for writing is no input; a pipe keeps the body running."""

    def setUp(self) -> None:
        memo.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-reads-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "reader.py"
        self.data = self.folder / "data.json"

    def put(self, path: Path, text: str) -> None:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            os.utime(path, ns=(time.time_ns(), time.time_ns()))

    def build(self, width: int | None, gap: int = 10, model: str = "holder") -> dict:
        self.put(self.script, textwrap.dedent(READER.format(gap=gap)))
        if width is None:
            self.data.unlink(missing_ok=True)
        else:
            self.put(self.data, json.dumps({"width": width}))
        report = engine_build.build(self.script, [model], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report

    def width(self, model: str = "holder") -> float:
        from nanocct.Bnd import Bnd_Box
        from nanocct.BRepBndLib import BRepBndLib

        bounds = Bnd_Box()
        BRepBndLib.Add_s(document.load(self.folder / f"XBF/{model}.xbf").prototypes[0].shape, bounds)
        return bounds.CornerMax().X() - bounds.CornerMin().X()

    def test_a_body_that_loads_a_file_replays_on_a_no_op(self) -> None:
        first = self.build(3)
        self.assertEqual(first["retention"]["reads"], {"reader.py::reader": [str(self.folder / "data.json")]})
        self.assertEqual(first["retention"]["fallbacks"], {})
        again = self.build(3)
        self.assertEqual(_counts(again), (0, 2), "a no-op replays the holder and the reader")
        self.assertEqual(again["retention"]["reads"], {"reader.py::reader": [str(self.folder / "data.json")]})

    def test_it_runs_when_the_file_s_bytes_change(self) -> None:
        self.build(3)
        changed = self.build(5)
        self.assertEqual(_counts(changed), (2, 0), "the reader runs, and its holder")
        self.assertAlmostEqual(self.width(), 5.0, places=3)
        self.assertEqual(_counts(self.build(5)), (0, 2))
        # The holder's code and the file change together: the holder runs, and the reader's
        # check reads the new file inside it -- the engine's read, not the holder's.
        self.assertEqual(_counts(self.build(7, gap=12)), (2, 0))
        self.assertEqual(_counts(self.build(7, gap=12)), (0, 2))
        self.assertAlmostEqual(self.width(), 7.0, places=3)

    def test_a_file_touched_with_the_same_bytes_replays(self) -> None:
        self.build(3)
        os.utime(self.data, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
        self.assertEqual(_counts(self.build(3)), (0, 2), "the same bytes under a new mtime")

    def test_it_runs_when_the_bytes_change_under_the_same_size_and_times(self) -> None:
        # Two saves of one length inside one tick of a coarse filesystem clock, or a copy that keeps its times.
        self.build(3)
        before = self.data.stat()
        self.data.write_text(json.dumps({"width": 5}), encoding="utf-8")
        os.utime(self.data, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = self.data.stat()
        self.assertEqual((after.st_size, after.st_mtime_ns), (before.st_size, before.st_mtime_ns))
        report = engine_build.build(self.script, ["holder"], cwd=self.folder)[-1]
        self.assertEqual(_counts(report), (2, 0), "the file is its bytes, whatever its stat says")
        self.assertAlmostEqual(self.width(), 5.0, places=3)

    def test_a_file_read_through_the_engine_is_its_bytes_whatever_its_stat(self) -> None:
        self.data.write_bytes(b"one state")
        before = self.data.stat()
        first = memo._file_key(self.data)
        self.data.write_bytes(b"two state")
        os.utime(self.data, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertNotEqual(memo._file_key(self.data), first)

    def test_it_runs_when_the_file_is_deleted_and_when_it_comes_back(self) -> None:
        self.build(3)
        gone = self.build(None)
        self.assertEqual(_counts(gone), (2, 0))
        self.assertAlmostEqual(self.width(), 2.0, places=3)
        self.assertEqual(_counts(self.build(None)), (0, 2), "still missing: replayed")
        self.assertEqual(_counts(self.build(6)), (2, 0), "the file came back")
        self.assertAlmostEqual(self.width(), 6.0, places=3)

    def test_a_file_opened_for_writing_changes_nothing(self) -> None:
        first = self.build(3, model="writer")
        self.assertEqual(first["retention"]["reads"], {})
        self.assertEqual(first["retention"]["fallbacks"], {})
        self.assertEqual(_counts(self.build(3, model="writer")), (0, 1))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no named pipes on this platform")
    def test_a_pipe_read_always_runs_and_is_reported(self) -> None:
        os.mkfifo(self.folder / "pipe")
        self.build(3, model="piped")
        again = self.build(3, model="piped")
        self.assertEqual(_counts(again), (1, 0))
        self.assertEqual(again["retention"]["reads"], {})
        self.assertEqual(again["retention"]["fallbacks"],
                         {"reader.py::piped": [f"reads {self.folder / 'pipe'}, not a regular file: it runs on every "
                                               "build"]})


LISTER = """
import importlib
import importlib.metadata
import json
import os
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).parent
# Shapes the load made of the files it listed: a value the key takes by no canonical form.
MADE = [bd.Pos(0, 3 * i, 0) * bd.Box(json.loads(p.read_text())["w"], 1, 1)
        for i, p in enumerate(sorted((HERE / "made").glob("*.json")))]


def widths(folder):
    return [json.loads((folder / name).read_text())["w"] for name in sorted(os.listdir(folder))]


@model("XBF/globbed.xbf")
def globbed():
    return bd.Box(sum(json.loads(p.read_text())["w"] for p in sorted((HERE / "parts").glob("*.json"))), 1, 1)


@model("XBF/listed.xbf")
def listed():
    return bd.Box(sum(widths(HERE / "parts")), 1, 1)


@model("XBF/holder.xbf")
def holder():  # lists nothing itself: the body it calls does
    return bd.Compound(children=[globbed().shape, bd.Pos(40, 0, 0) * bd.Box(1, 1, 1)])


@model("XBF/kinds.xbf")
def kinds():  # the files among what it lists: a name that names a folder is none
    return bd.Box(1 + sum(entry.is_file() for entry in os.scandir(HERE / "kinds")), 1, 1)


@model("XBF/made.xbf")
def made():
    return bd.Compound(children=MADE)


@model("XBF/importing.xbf")
def importing():  # what is installed, and a module by its name: the import system lists folders, the body does not
    importlib.invalidate_caches()
    installed = {found.name for found in importlib.metadata.distributions()}
    return bd.Box(importlib.import_module("late").W + ("build123d" in installed), 1, 1)
"""


class ListingTest(unittest.TestCase):
    """A folder a body lists itself (``glob``, ``os.listdir``, ``os.scandir``) is one of its inputs, by what a listing
    of it shows (``_listing_heard``, ``_ListInput``): a file added, removed or renamed in it, or a name that came to
    name a folder, runs the body, and every body that holds it; so does one the script's load listed where the body is
    held to what the load read. The import system's listing, finding a module, is none."""

    def setUp(self) -> None:
        memo.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-lists-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "lister.py"
        self.script.write_text(textwrap.dedent(LISTER), encoding="utf-8")
        for folder in ("parts", "kinds/sub", "made"):
            (self.folder / folder).mkdir(parents=True)
        self.put("parts/a.json", 1)
        self.put("parts/b.json", 2)
        self.put("kinds/a.json", 1)
        self.put("made/a.json", 3)
        (self.folder / "late.py").write_text("W = 2\n", encoding="utf-8")

    def put(self, name: str, width: float) -> None:
        (self.folder / name).write_text(json.dumps({"w": width}), encoding="utf-8")

    def build(self, model: str) -> dict:
        report = engine_build.build(self.script, [model], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report

    def width(self, model: str) -> float:
        from nanocct.Bnd import Bnd_Box
        from nanocct.BRepBndLib import BRepBndLib

        bounds = Bnd_Box()
        BRepBndLib.Add_s(document.load(self.folder / f"XBF/{model}.xbf").prototypes[0].shape, bounds)
        return bounds.CornerMax().X() - bounds.CornerMin().X()

    def test_a_file_added_removed_or_renamed_in_a_folder_a_body_lists_runs_it(self) -> None:
        for model in ("globbed", "listed"):
            with self.subTest(model=model):
                self.put("parts/a.json", 1)
                self.put("parts/b.json", 2)
                for name in ("c.json", "d.json"):
                    (self.folder / "parts" / name).unlink(missing_ok=True)
                self.build(model)
                self.assertEqual(_counts(self.build(model)), (0, 1), "nothing changed: replayed")
                self.put("parts/c.json", 4)
                self.assertEqual(_counts(self.build(model)), (1, 0), "a file added")
                self.assertAlmostEqual(self.width(model), 7.0, places=3)
                self.assertEqual(_counts(self.build(model)), (0, 1))
                (self.folder / "parts/a.json").unlink()
                self.assertEqual(_counts(self.build(model)), (1, 0), "a file removed")
                self.assertAlmostEqual(self.width(model), 6.0, places=3)
                (self.folder / "parts/c.json").rename(self.folder / "parts/d.json")
                self.assertEqual(_counts(self.build(model)), (1, 0), "a file renamed")
                self.assertEqual(_counts(self.build(model)), (0, 1))

    def test_a_body_holding_one_that_lists_a_folder_runs_with_it(self) -> None:
        self.build("holder")
        self.assertEqual(_counts(self.build("holder")), (0, 2))
        self.put("parts/c.json", 4)
        self.assertEqual(_counts(self.build("holder")), (2, 0), "the lister runs, and its holder")
        self.assertEqual(_counts(self.build("holder")), (0, 2))

    def test_a_name_that_comes_to_name_a_folder_runs_the_body(self) -> None:
        self.build("kinds")
        self.assertAlmostEqual(self.width("kinds"), 2.0, places=3)
        self.assertEqual(_counts(self.build("kinds")), (0, 1))
        (self.folder / "kinds/sub").rmdir()
        (self.folder / "kinds/sub").write_text("", encoding="utf-8")  # the same names: one is a file now
        self.assertEqual(_counts(self.build("kinds")), (1, 0))
        self.assertAlmostEqual(self.width("kinds"), 3.0, places=3)

    def test_a_folder_the_load_listed_holds_a_body_made_of_what_it_listed(self) -> None:
        self.build("made")
        self.assertEqual(_counts(self.build("made")), (0, 1))
        self.put("made/b.json", 5)
        report = self.build("made")
        self.assertEqual(_counts(report), (1, 0), "the load made another shape of the file added")
        self.assertAlmostEqual(report["facts"]["bounds"][0], 5.0, places=3)
        self.assertEqual(_counts(self.build("made")), (0, 1))

    def test_the_import_system_s_listing_is_no_input(self) -> None:
        report = self.build("importing")
        self.assertNotIn(["list", str(self.folder)], [row[:2] for row in report["closure"]["inputs"]],
                         "the script's folder, on the module search path, was listed to find what it asked")
        self.assertIn(["list", str(self.folder / "made")], [row[:2] for row in report["closure"]["inputs"]],
                      "a folder the load listed is held, the load's own listing")


PROGRAMS = """
import multiprocessing
import os
import socket
import subprocess
import sys
from pathlib import Path

import build123d as bd
from cad._engine import model, read_step

HERE = Path(__file__).parent
ASK = [sys.executable, "-c", "import json, sys; print(json.load(open(sys.argv[1]))['w'])", str(HERE / "cfg.json")]


@model("XBF/ran.xbf")
def ran():  # what the program read, as it said it
    return bd.Box(float(subprocess.run(ASK, capture_output=True, text=True, check=True).stdout), 1, 1)


@model("XBF/holder.xbf")
def holder():  # starts nothing itself: the body it calls does
    return bd.Compound(children=[ran().shape, bd.Pos(40, 0, 0) * bd.Box(1, 1, 1)])


@model("XBF/system.xbf")
def system():
    return bd.Box(3 + os.system("exit 0"), 1, 1)


@model("XBF/spawned.xbf")
def spawned():  # a pool's process, started by its executable
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        return bd.Box(pool.apply(abs, (-3,)), 1, 1)


@model("XBF/served.xbf")
def served():  # a pool's process, forked by the fork server it asks: started once, connected to on every build
    with multiprocessing.get_context("forkserver").Pool(1) as pool:
        return bd.Box(pool.apply(abs, (-3,)), 1, 1)


@model("XBF/stocked.xbf")
def stocked():  # parsed in the engine's own reader process: keyed by the file
    return read_step(HERE / "stock.step")


@model("XBF/paired.xbf")
def paired():  # a socket pair as Python makes one where the system has none (Windows): connected within the process
    first, second = socket._fallback_socketpair()
    with first, second:
        first.sendall(b"abc")
        return bd.Box(len(second.recv(3)), 1, 1)


@model("XBF/connected.xbf")
def connected():  # a server connected to: another process, for all the body can tell
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()[:2]):
            return bd.Box(3, 1, 1)
"""

LOADED = """
import subprocess
import sys
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).parent
SAID = float(subprocess.run([sys.executable, "-c", "import json, sys; print(json.load(open(sys.argv[1]))['w'])",
                             str(HERE / "cfg.json")], capture_output=True, text=True, check=True).stdout)
MADE = bd.Box(SAID, 1, 1)  # a value the key takes by no canonical form


@model("XBF/made.xbf")
def made():
    return bd.Compound(children=[MADE])


@model("XBF/valued.xbf")
def valued():  # a number: keyed by what it is
    return bd.Box(SAID, 1, 1)
"""

_GIVEN = ": what another process gives it is in no file its key holds, so it runs on every build"


class ProgramTest(unittest.TestCase):
    """A body that starts a program, or connects to another process, takes in what no file it reads holds -- what the
    program read, what it said (``_start_heard``): it is neither retained nor keyed, runs on every build, and the
    report says why; so does a body that holds it, and one held to a load that started a program. A number the load
    took from a program is keyed by what it is, and the engine's own reader process is no program of the model's."""

    def setUp(self) -> None:
        memo.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-programs-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "programs.py").write_text(textwrap.dedent(PROGRAMS), encoding="utf-8")
        (self.folder / "loaded.py").write_text(textwrap.dedent(LOADED), encoding="utf-8")
        bd.export_step(bd.Box(3, 1, 1), str(self.folder / "stock.step"))
        self.put(3)

    def put(self, width: float) -> None:
        (self.folder / "cfg.json").write_text(json.dumps({"w": width}), encoding="utf-8")

    def build(self, model: str, script: str = "programs.py") -> dict:
        report = engine_build.build(self.folder / script, [model], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report

    def always_runs(self, model: str, script: str = "programs.py") -> list[str]:
        """``model`` built twice, nothing changed between, running both times: what the second said of the
        processes it started."""
        self.build(model, script)
        again = self.build(model, script)
        self.assertEqual(_counts(again), (1, 0), f"{model} runs again")
        self.assertIsNone(again["closure"]["key"])
        said = [reason for reason in again["retention"]["fallbacks"].get(f"{script}::{model}", [])
                if reason.endswith(_GIVEN)]
        self.assertTrue(said, again["retention"]["fallbacks"])
        return said

    def test_a_body_that_starts_a_program_runs_on_every_build_and_says_which(self) -> None:
        program = os.path.basename(sys.executable)
        self.assertEqual(self.always_runs("ran"), [f"starts {program}{_GIVEN}"])
        self.assertEqual(self.always_runs("system"), [f"starts exit{_GIVEN}"])
        self.always_runs("spawned")
        self.put(5)
        report = self.build("ran")
        self.assertEqual(_counts(report), (1, 0))
        self.assertAlmostEqual(report["facts"]["bounds"][0], 5.0, places=3)

    def test_a_program_subprocess_starts_on_windows_is_said_once_and_by_its_name(self) -> None:
        # Windows' own event of a start follows ``subprocess``'s, which named the program: it is not said again.
        namespace = {"__name__": "subprocess", "heard": memo._popened}
        exec("def start():\n    return heard()\n", namespace)
        self.assertTrue(namespace["start"]())
        self.assertFalse(memo._popened(), "any other caller's is said by that event")
        # Its command line is no text on the Pythons released so far: the application alone names the program.
        tool = os.path.join("tools", "mesher.exe")
        self.assertEqual(memo._start_said("_winapi.CreateProcess", (tool, "\x01", None)), "starts mesher.exe")
        self.assertEqual(memo._start_said("_winapi.CreateProcess", (None, "\x01", None)), "starts a program")

    @unittest.skipUnless("forkserver" in multiprocessing.get_all_start_methods(), "no fork server on this platform")
    def test_a_body_that_asks_a_fork_server_for_a_process_runs_on_every_build(self) -> None:
        self.build("served")  # the fork server starts
        said = self.always_runs("served")  # and is only connected to
        self.assertTrue(any(reason.startswith("connects to ") for reason in said), said)

    def test_a_socket_pair_is_no_other_process_and_a_server_connected_to_is(self) -> None:
        first = self.build("paired")
        self.assertEqual(first["retention"]["fallbacks"].get("programs.py::paired"), None)
        self.assertEqual(_counts(self.build("paired")), (0, 1), "replayed: the pair's connect is within the process")
        self.assertTrue(all(reason.startswith("connects to 127.0.0.1:") for reason in self.always_runs("connected")))

    def test_a_body_holding_one_that_starts_a_program_runs_with_it(self) -> None:
        self.build("holder")
        self.assertEqual(_counts(self.build("holder")), (2, 0), "the starter runs, and its holder")

    def test_a_body_held_to_a_load_that_started_a_program_runs_on_every_build(self) -> None:
        self.assertEqual(self.always_runs("made", "loaded.py"),
                         [f"is held to its script's load, which starts {os.path.basename(sys.executable)}{_GIVEN}"])
        self.put(5)
        report = self.build("made", "loaded.py")
        self.assertAlmostEqual(report["facts"]["bounds"][0], 5.0, places=3)
        self.build("valued", "loaded.py")
        self.assertEqual(_counts(self.build("valued", "loaded.py")), (0, 1), "a number is keyed by what it is")
        self.put(6)
        report = self.build("valued", "loaded.py")
        self.assertEqual(_counts(report), (1, 0))
        self.assertAlmostEqual(report["facts"]["bounds"][0], 6.0, places=3)

    def test_the_engine_s_own_reader_process_is_no_program_of_the_model_s(self) -> None:
        first = self.build("stocked")
        self.assertEqual(first["retention"]["fallbacks"].get("programs.py::stocked"), None)
        self.assertEqual(_counts(self.build("stocked")), (0, 1), "replayed: the reader's process is the engine's")


THREADS = """
import _thread
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build123d as bd
from cad._engine import model, read_step

HERE = Path(__file__).parent


def width():
    return json.loads((HERE / "cfg.json").read_text())["w"]


@model("XBF/pooled.xbf")
def pooled():  # read on a pool's thread
    with ThreadPoolExecutor(2) as pool:
        return bd.Box(list(pool.map(lambda _: width(), [0]))[0], 1, 1)


@model("XBF/threaded.xbf")
def threaded():  # read on a thread a thread of its own started
    got = []

    def outer():
        inner = threading.Thread(target=lambda: got.append(width()))
        inner.start()
        inner.join()

    thread = threading.Thread(target=outer)
    thread.start()
    thread.join()
    return bd.Box(got[0], 1, 1)


@model("XBF/raw.xbf")
def raw():  # a thread past threading, which no name finds again
    got, done = [], threading.Event()
    _thread.start_new_thread(lambda: (got.append(3), done.set()), ())
    done.wait()
    return bd.Box(got[0], 1, 1)


@model("XBF/holder.xbf")
def holder():  # reads nothing itself: the body it calls does
    return bd.Compound(children=[pooled().shape, bd.Pos(40, 0, 0) * bd.Box(1, 1, 1)])


@model("XBF/listed.xbf")
def listed():  # a library's function handed to a pool
    with ThreadPoolExecutor(1) as pool:
        return bd.Box(len(pool.submit(os.listdir, HERE / "parts").result()), 1, 1)


@model("XBF/stocked.xbf")
def stocked():  # the engine's reader, which runs plain on a pool's thread
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(read_step, HERE / "stock.step").result()


@model("XBF/computed.xbf")
def computed():  # a pool that only computes
    with ThreadPoolExecutor(2) as pool:
        return bd.Box(sum(pool.map(abs, [-1, -2])), 1, 1)


@model("XBF/waited.xbf")
def waited():  # reads nothing, however long another thread reads beside it
    time.sleep(0.3)
    return bd.Box(3, 1, 1)
"""

THREADED_LOAD = """
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).parent
with ThreadPoolExecutor(1) as POOL:
    SAID = float(POOL.submit(lambda: json.loads((HERE / "cfg.json").read_text())["w"]).result())
MADE = bd.Box(SAID, 1, 1)  # a value the key takes by no canonical form


@model("XBF/made.xbf")
def made():
    return bd.Compound(children=[MADE])


@model("XBF/valued.xbf")
def valued():  # a number: keyed by what it is
    return bd.Box(SAID, 1, 1)
"""

_PAST_GIVEN = ": no key holds what another thread takes in, so it runs on every build"
_THREAD_GIVEN = " on another thread" + _PAST_GIVEN

# A library whose module keeps its pools: a worker keeps a library's modules from one build to the next, so a thread
# one build started is there for the next one's work.
KEEPS = """
import json
from concurrent.futures import ThreadPoolExecutor

LAZY = None
POOL = ThreadPoolExecutor(1)


def read_json(path):  # on a pool made at the first call, and kept
    global LAZY
    if LAZY is None:
        LAZY = ThreadPoolExecutor(1)

    def load():
        with open(path) as handle:
            return json.load(handle)

    return LAZY.submit(load).result()


def run(function):  # a caller's own function, on the pool made as the module loaded
    return POOL.submit(function).result()


def read_on_pool(path):  # on that pool too
    def load():
        with open(path) as handle:
            return json.load(handle)

    return POOL.submit(load).result()
"""

KEPT = """
import json
from pathlib import Path

import build123d as bd
from cad._engine import model

import keeps

HERE = Path(__file__).parent


def width():
    return json.loads((HERE / "cfg.json").read_text())["w"]


@model("XBF/kept.xbf")
def kept():  # read on a library's pool, whose thread the first build started
    return bd.Box(keeps.read_json(HERE / "cfg.json")["w"], 1, 1)


@model("XBF/handed.xbf")
def handed():  # its own function, run on a library's pool no model code started
    return bd.Box(keeps.run(width), 1, 1)


@model("XBF/between.xbf")
def between():  # read on a library's pool whose thread the program started between its builds
    return bd.Box(keeps.read_on_pool(HERE / "cfg.json")["w"], 1, 1)
"""


def _as_the_engine(source: str) -> dict:
    """``source`` run as the engine's own code (compiled as one of its files): what it defines, and the threads it
    starts, are the engine's, as a worker's own are."""
    names: dict = {"__name__": "cad._engine.build"}
    exec(compile(textwrap.dedent(source), engine_build.__file__, "exec"), names)
    return names


class ThreadTest(unittest.TestCase):
    """A body whose code starts a thread that reads a file, lists a folder or reads through a reader takes in what no
    body's key can hold (``_thread_took``): the engine cannot tell whose result it went to. It is neither retained nor
    keyed, runs on every build, and the report says why; so does a body that holds it, and one held to a load whose
    thread read. A number the load's thread read is keyed by what it is, a pool that only computes keeps the key, and
    a thread the model's code did not start -- the engine's own -- is none of its bodies'."""

    def setUp(self) -> None:
        memo.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-threads-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "threads.py").write_text(textwrap.dedent(THREADS), encoding="utf-8")
        (self.folder / "loaded.py").write_text(textwrap.dedent(THREADED_LOAD), encoding="utf-8")
        (self.folder / "parts").mkdir()
        (self.folder / "parts" / "a.txt").write_text("a", encoding="utf-8")
        bd.export_step(bd.Box(3, 1, 1), str(self.folder / "stock.step"))
        self.put(3)

    def library(self) -> None:
        """``KEPT``'s script, and ``KEEPS`` as an installed library it imports (a module in a ``site-packages``
        folder on the module search path), which outlives each build as it would in a worker."""
        from cad._engine.kernel import trace

        site = self.folder / "lib" / "site-packages"
        site.mkdir(parents=True)
        (site / "keeps.py").write_text(textwrap.dedent(KEEPS), encoding="utf-8")
        (self.folder / "kept.py").write_text(textwrap.dedent(KEPT), encoding="utf-8")
        path = mock.patch.object(sys, "path", [str(site), *sys.path])
        path.start()
        self.addCleanup(path.stop)
        trace._library_roots.cache_clear()
        self.addCleanup(trace._library_roots.cache_clear)
        self.addCleanup(sys.modules.pop, "keeps", None)

    def put(self, width: float) -> None:
        (self.folder / "cfg.json").write_text(json.dumps({"w": width}), encoding="utf-8")

    def build(self, model: str, script: str = "threads.py") -> dict:
        report = engine_build.build(self.folder / script, [model], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report

    def always_runs(self, model: str, script: str = "threads.py", given: str = _THREAD_GIVEN) -> list[str]:
        """``model`` built twice, nothing changed between, running both times: what the second said its threads
        took in."""
        self.build(model, script)
        again = self.build(model, script)
        self.assertEqual(_counts(again), (1, 0), f"{model} runs again")
        self.assertIsNone(again["closure"]["key"])
        return [reason for reason in again["retention"]["fallbacks"].get(f"{script}::{model}", [])
                if reason.endswith(given)]

    def test_a_body_that_reads_on_a_thread_it_started_runs_on_every_build_and_says_what(self) -> None:
        self.assertEqual(self.always_runs("pooled"), [f"reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])
        self.assertEqual(self.always_runs("threaded"), [f"reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])
        self.assertEqual(self.always_runs("listed"), [f"lists {self.folder / 'parts'}{_THREAD_GIVEN}"])
        self.assertEqual(self.always_runs("stocked"), [f"reads {self.folder / 'stock.step'}{_THREAD_GIVEN}"])
        self.assertEqual(self.always_runs("raw", given=_PAST_GIVEN), [f"starts a thread past threading{_PAST_GIVEN}"])
        self.put(5)
        report = self.build("pooled")
        self.assertEqual(_counts(report), (1, 0))
        self.assertAlmostEqual(report["facts"]["bounds"][0], 5.0, places=3)

    def test_a_body_holding_one_that_reads_on_a_thread_runs_with_it(self) -> None:
        self.build("holder")
        self.assertEqual(_counts(self.build("holder")), (2, 0), "the reader runs, and its holder")

    def test_a_body_held_to_a_load_whose_thread_read_runs_on_every_build(self) -> None:
        self.assertEqual(self.always_runs("made", "loaded.py"),
                         [f"is held to its script's load, which reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])
        self.put(5)
        self.assertAlmostEqual(self.build("made", "loaded.py")["facts"]["bounds"][0], 5.0, places=3)
        self.build("valued", "loaded.py")
        self.assertEqual(_counts(self.build("valued", "loaded.py")), (0, 1), "a number is keyed by what it is")
        self.put(6)
        report = self.build("valued", "loaded.py")
        self.assertEqual(_counts(report), (1, 0))
        self.assertAlmostEqual(report["facts"]["bounds"][0], 6.0, places=3)

    def test_a_pool_that_only_computes_keeps_the_body_s_key(self) -> None:
        first = self.build("computed")
        self.assertEqual(first["retention"]["fallbacks"].get("threads.py::computed"), None)
        self.assertEqual(_counts(self.build("computed")), (0, 1), "replayed")

    def test_a_pool_a_library_keeps_reads_for_each_build_that_hands_it_work(self) -> None:
        # The pool's thread was started by the first build, and is the model's in every build after.
        self.library()
        self.assertEqual(self.always_runs("kept", "kept.py"), [f"reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])
        for width in (5, 6):
            self.put(width)
            report = self.build("kept", "kept.py")
            self.assertEqual(_counts(report), (1, 0))
            self.assertIsNone(report["closure"]["key"])
            self.assertAlmostEqual(report["facts"]["bounds"][0], width, places=3)

    def test_a_body_s_own_function_on_a_thread_no_model_code_started_is_the_body_s(self) -> None:
        self.library()
        import keeps

        self.addCleanup(keeps.POOL.shutdown)
        _as_the_engine("def warm(pool):\n    pool.submit(int).result()\n")["warm"](keeps.POOL)  # its thread
        self.assertEqual(self.always_runs("handed", "kept.py"), [f"reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])
        self.put(5)
        self.assertAlmostEqual(self.build("handed", "kept.py")["facts"]["bounds"][0], 5.0, places=3)

    def test_a_thread_a_program_started_while_nothing_built_is_the_model_s(self) -> None:
        self.library()
        import keeps

        self.addCleanup(keeps.POOL.shutdown)
        keeps.POOL.submit(int).result()  # first-party code, as a program's own is, between its builds
        self.assertEqual(self.always_runs("between", "kept.py"), [f"reads {self.folder / 'cfg.json'}{_THREAD_GIVEN}"])

    def test_a_thread_works_for_the_run_it_was_started_in_and_those_nested_in_it_while_it_builds(self) -> None:
        import weakref

        with memo.run() as outer:
            lent = weakref.ref(outer)
            with memo.run() as inner:
                self.assertEqual(memo._working_for(lent), [outer, inner])
            self.assertEqual(memo._working_for(lent), [outer])
            with memo.run() as later:
                self.assertEqual(memo._working_for(weakref.ref(inner)), [outer, later], "a run done: what builds")
        self.assertEqual(memo._working_for(lent), [], "nothing builds")

    def test_a_thread_the_model_did_not_start_is_none_of_its_bodies(self) -> None:
        import threading

        stop, reads = threading.Event(), []
        # The engine's threads, and any other, read as they will while a body runs.
        reader = _as_the_engine("""
            import threading
            import time


            def reading(path, stop, reads):
                def read():
                    while not stop.is_set():
                        reads.append(path.read_bytes())
                        time.sleep(0.001)

                thread = threading.Thread(target=read, daemon=True)
                thread.start()
                return thread
        """)["reading"](self.folder / "cfg.json", stop, reads)
        try:
            first = self.build("waited")
            again = self.build("waited")
        finally:
            stop.set()
            reader.join()
        self.assertGreater(len(reads), 10)
        self.assertEqual(first["retention"]["fallbacks"].get("threads.py::waited"), None)
        self.assertEqual(_counts(again), (0, 1), "replayed: no thread of the model's read")


FANNED = """
import os
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).parent
GAP = {gap}


def size():
    return len((HERE / "data.bin").read_bytes())


@model("XBF/one.xbf")
def one():
    return bd.Box(size(), 1, 1)


@model("XBF/two.xbf")
def two():
    return bd.Box(1, size(), 1)


@model("XBF/three.xbf")
def three():
    return bd.Box(1, 1, size())


@model("XBF/fan.xbf")
def fan():
    return bd.Compound(children=[one().shape, bd.Pos(GAP, 0, 0) * two().shape, bd.Pos(0, GAP, 0) * three().shape])


@model("XBF/rewriter.xbf")
def rewriter():
    data = HERE / "data.bin"
    before = data.stat()
    found = data.read_bytes()
    data.write_bytes(found[::-1])
    os.utime(data, ns=(before.st_atime_ns, before.st_mtime_ns))
    return bd.Box(len(found), 1, 1)
"""


class DigestOnceTest(unittest.TestCase):
    """A file is hashed at most once a build (``memo._digest``): every check of it in the build -- each body's at its
    open and its return, a replay's, its callers' -- answers that digest while the file is what it was when hashed and
    nothing in the process opened it to write; and a body's checks hold each file once."""

    def setUp(self) -> None:
        memo.clear()
        self.addCleanup(memo.clear)
        _replays_unchanged(self)
        self.folder = Path(tempfile.mkdtemp(prefix="engine-digests-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "fanned.py"
        self.data = self.folder / "data.bin"
        self.data.write_bytes(b"abc")
        past = time.time_ns() - 60 * 10**9
        os.utime(self.data, ns=(past, past))
        # A file changed within the grain of its hash is hashed on every ask: these files are not.
        grain = mock.patch.object(memo, "_GRAIN_NS", 0)
        grain.start()
        self.addCleanup(grain.stop)

    def build(self, gap: int = 10, model: str = "fan") -> tuple[dict, int]:
        text = textwrap.dedent(FANNED.format(gap=gap))
        if not self.script.exists() or self.script.read_text(encoding="utf-8") != text:
            self.script.write_text(text, encoding="utf-8")
        with mock.patch.object(memo, "_read_digest", wraps=memo._read_digest) as hashed:
            report = engine_build.build(self.script, [model], cwd=self.folder)[-1]
        self.assertTrue(report["ok"], report)
        return report, sum(1 for call in hashed.call_args_list if os.path.abspath(call.args[0]) == str(self.data))

    def test_a_file_three_bodies_read_is_hashed_once_a_build(self) -> None:
        report, hashed = self.build()
        self.assertEqual((_counts(report), hashed), ((4, 0), 1), "each body's open and return, one hash")
        report, hashed = self.build(gap=12)
        self.assertEqual((_counts(report), hashed), ((1, 3), 1), "three replays' checks, one hash")
        report, hashed = self.build(gap=12)
        self.assertEqual((_counts(report), hashed), ((0, 4), 1), "the root's checks, its callees' among them")

    def test_a_body_s_checks_hold_each_file_once(self) -> None:
        self.build()
        (record,) = [record for name, record in memo._BODIES.items() if name.endswith("::fan")]
        held = [memo.recipe(check) for check, _ in record.log.checks]
        self.assertEqual(held.count(("read", str(self.data))), 1, held)

    def test_a_file_changed_while_its_body_runs_keeps_it_from_being_retained(self) -> None:
        # The body rewrites the file it read, its size and time as they were, on a file system that would show
        # nothing else of it either: the write is heard, and its check at the return hashes the file again.
        with mock.patch.object(memo, "_identity", return_value=("unchanged",)):
            report, _ = self.build(model="rewriter")
        self.assertEqual(_counts(report), (1, 0))
        self.assertEqual([name for name in memo._BODIES if name.endswith("::rewriter")], [], "not retained")

    def test_a_digest_stands_while_the_file_is_what_it_was_and_within_its_build(self) -> None:
        name = str(self.data)
        handle = open(self.data, "r+b")  # noqa: SIM115 - opened before the build, so the build hears no open of it
        self.addCleanup(handle.close)
        with mock.patch.object(memo, "_read_digest", wraps=memo._read_digest) as hashed:
            with memo.run():
                first = memo._digest(name)
                self.assertEqual((memo._digest(name), hashed.call_count), (first, 1))
                with memo.run():
                    self.assertEqual((memo._digest(name), hashed.call_count), (first, 1), "a run inside the build")
                # Rewritten through that handle: its times move, and it is hashed again.
                handle.write(b"xyz")
                handle.close()
                self.assertNotEqual(memo._digest(name), first)
                self.assertEqual(hashed.call_count, 2)
            with memo.run():
                memo._digest(name)
            self.assertEqual(hashed.call_count, 3, "a new build hashes it again")
            memo._digest(name)
            self.assertEqual(hashed.call_count, 4, "and no build keeps what is hashed outside one")

    def test_a_file_opened_to_write_is_hashed_at_every_ask_of_the_build(self) -> None:
        # On a file system that would show nothing of the writes: the opens are heard.
        name = str(self.data)
        with mock.patch.object(memo, "_read_digest", wraps=memo._read_digest) as hashed, \
                mock.patch.object(memo, "_identity", return_value=("unchanged",)):
            with memo.run():
                first = memo._digest(name)
                with open(name, "rb"):
                    pass
                self.assertEqual((memo._digest(name), hashed.call_count), (first, 1), "a read leaves its digest")
                self.data.write_bytes(b"xyz")
                self.assertNotEqual(memo._digest(name), first)
                memo._digest(name)
                self.assertEqual(hashed.call_count, 3, "a handle open to write may write it with nothing heard")
            with memo.run():
                memo._digest(name)
                memo._digest(name)
                descriptor = os.open(name, os.O_WRONLY)
                os.close(descriptor)
                memo._digest(name)
            self.assertEqual(hashed.call_count, 5, "an os.open to write, heard by its flags")

    def test_a_file_changed_within_the_grain_of_its_hash_is_hashed_on_every_ask(self) -> None:
        self.data.write_bytes(b"xyz")
        name = str(self.data)
        with mock.patch.object(memo, "_GRAIN_NS", 2 * 10**9), \
                mock.patch.object(memo, "_read_digest", wraps=memo._read_digest) as hashed, memo.run():
            memo._digest(name)
            memo._digest(name)
        self.assertEqual(hashed.call_count, 2)


if __name__ == "__main__":
    unittest.main()
