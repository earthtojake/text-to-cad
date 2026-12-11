"""Exports: a document translated to STEP, GLB, STL, 3MF and xbf by one writer
(``export.translate``), whether a decorator declares the file or ``cad export`` asks
for it. The STEP reads back through the engine's own reader with its names, colours,
materials and instance tree; the meshes are parsed and counted; a posed model's STEP is the
same bytes in every process; a build keeps a file its document did not change, writes only
the files its flags select, and code built from text writes the files its flags name; a robot
description's export takes its zero state and says what it holds."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import tempfile
import textwrap
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

import numpy as np

from cad._engine import api, document, export, mesh
from bd_materials import metals
from cad._engine import build as engine_build
from cad._engine.export import ExportRefused, Source, translate
from nanocct.NCollection import (
    NCollection_IndexedMap,
    NCollection_Sequence,
)
from nanocct.TopTools import TopTools_ShapeMapHasher
from nanocct.TopoDS import TopoDS_Shape

BOARD = """
import build123d as bd
from cad.build123d import mechanism_state
from cad._engine import glb, paint, step, stl, threemf, model
from bd_materials import metals


@model("XBF/peg.xbf")
def peg():
    peg = bd.Cylinder(2, 10)
    peg.color = bd.Color(0.9, 0.2, 0.1)
    return peg


@model("XBF/board.xbf")
@step("board.step")
@glb("board.glb")
@stl("board.stl")
@threemf("board.3mf")
def board():
    plate = bd.Pos(0, -20, 0) * bd.Box(30, 10, 2)
    plate = paint(plate, plate.faces().sort_by(bd.Axis.Z)[-1], "#ff0000")
    plate = paint(plate, plate.faces().sort_by(bd.Axis.Z)[0], metals.mild_steel(metals.MildSteel.G1018_COLD_DRAWN))
    plate.material = metals.aluminum()
    plate.color = bd.Color(0.2, 0.3, 0.9)
    plate.label = "plate"
    pegs = [peg().shape.moved(bd.Location((x, 0, 0))) for x in (-10, 0, 10)]
    for index, placed in enumerate(pegs):
        placed.label = f"peg{{index}}"
    rack = bd.Compound(children=pegs, label="rack").moved(bd.Location((0, 0, {lift})))
    base = bd.Box(10, 10, 2)
    base.label = "base"
    lid = bd.Box(10, 10, 1, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    lid.label = "lid"
    bd.RevoluteJoint("flap", base, axis=bd.Axis((5, 0, 1), (0, 1, 0)), angular_range=(0, 90))
    bd.RigidJoint("mount", lid, bd.Location())
    base.joints["flap"].attach(lid.joints["mount"], angle=0)
    hinge = bd.Compound(children=[base, lid], label="hinge")
    mechanism_state(hinge, "open", flap=60)
    return bd.Compound(children=[plate, rack, hinge], label="board")
"""


# Six parts, each its own colour, a painted face and a material, and three instances of a
# seventh: a colour presentation per styled shape, which OCCT's writer keeps in a map.
KIT = """
import build123d as bd
from cad._engine import paint, model
from bd_materials import metals


@model("XBF/kit.xbf")
def kit():
    looks = [(0.9, 0.2, 0.1), (0.1, 0.8, 0.2), (0.2, 0.3, 0.9), (0.7, 0.7, 0.1), (0.5, 0.1, 0.6), (0.1, 0.5, 0.5)]
    parts = []
    for index, rgb in enumerate(looks):
        part = bd.Pos(index * 20, 0, 0) * bd.Box(10, 10, 4 + index)
        part = paint(part, part.faces().sort_by(bd.Axis.Z)[-1], bd.Color(rgb[2], rgb[0], rgb[1]))
        part.material = (metals.aluminum(), metals.mild_steel(metals.MildSteel.G1018_COLD_DRAWN))[index % 2]
        part.color = bd.Color(*rgb)
        part.label = f"part{index}"
        parts.append(part)
    peg = bd.Cylinder(2, 10)
    peg.color = bd.Color(0.3, 0.6, 0.6)
    pegs = [peg.moved(bd.Location((x, 30, 0))) for x in (0, 10, 20)]
    for index, placed in enumerate(pegs):
        placed.label = f"peg{index}"
    return bd.Compound(children=[*parts, bd.Compound(children=pegs, label="rack")], label="kit")
"""
# A STEP written in a process of its own: its colour presentations' order is the map's there.
EXPORT = """
import sys
from pathlib import Path
from cad._engine.export import translate
translate(Path(sys.argv[1]), None, Path(sys.argv[2]))
"""
# Three hinges of one base and one lid, each placed apart, each lid on a joint of its own: a
# sub-assembly repeated, posed three ways by a model of its own.
HINGES = """
import build123d as bd
from cad.build123d import mechanism_state, posed
from cad._engine import model

PLATE = bd.Box(10, 10, 2)
PLATE.color = bd.Color(0.2, 0.3, 0.9)
LEAF = bd.Box(10, 10, 1, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
LEAF.color = bd.Color(0.9, 0.2, 0.1)


def hinge(index):
    base = PLATE.moved(bd.Location((index * 20, 0, 0)))
    base.label = "base"
    lid = LEAF.moved(bd.Location())
    lid.label = "lid"
    bd.RevoluteJoint(f"flap{index}", base, axis=bd.Axis((index * 20 + 5, 0, 1), (0, 1, 0)), angular_range=(0, 90))
    bd.RigidJoint("mount", lid, bd.Location())
    base.joints[f"flap{index}"].attach(lid.joints["mount"], angle=0)
    return bd.Compound(children=[base, lid], label="hinge")


@model("XBF/hinges.xbf")
def hinges():
    row = bd.Compound(children=[hinge(0), hinge(1), hinge(2)], label="hinges")
    mechanism_state(row, "open", flap0=30, flap1=60, flap2=90)
    return row


@model("XBF/hinges_open.xbf")
def hinges_open():
    return posed(hinges().shape, "open")
"""

# Twelve rows of nine links, each turned its own way and named at a length of its own, and a
# plate whose name is longer than a line: 121 assembly occurrences, numbered past 100 by a process
# that wrote a STEP before, in records the writer breaks where their text puts the breaks (the
# plate's inside its name); placements a document's read moves by a last bit. ``{noop}`` changes
# the body and not what it makes.
ROWS = """
import build123d as bd
from cad._engine import step, model


@model("XBF/rows.xbf")
@step("rows.step")
def rows():
    noop = {noop}  # noqa: F841
    rows = []
    for at in range(12):
        links = []
        for index in range(9):
            link = bd.Box(4, 4, 2 + index % 3).moved(bd.Location((index * 7, 0, 0), (17 * index, 31 + at, 7 * index)))
            link.color = bd.Color(0.1 + index / 10, 0.5, 0.9 - at / 15)
            link.label = "link-" + "x" * (index * 4 + at % 4)
            links.append(link)
        rows.append(bd.Compound(children=links, label="row" + str(at)).moved(bd.Location((0, at * 9, 0))))
    plate = bd.Pos(0, -10, 0) * bd.Box(60, 4, 1)
    plate.color = bd.Color(0.8, 0.8, 0.2)
    plate.label = PLATE
    return bd.Compound(children=[*rows, plate], label="rows")


PLATE = "a plate whose name runs past the end of a line,   " * 3 + "end"
"""


def _glb_json(path: Path) -> dict:
    data = path.read_bytes()
    length, kind = struct.unpack_from("<I4s", data, 12)
    assert kind == b"JSON"
    return json.loads(data[20:20 + length])


def _facts(loaded: document.Loaded, prototype: document.Prototype) -> dict[str, dict]:
    """Each named element of a part by where it is (a face's centroid, an edge's midpoint, a
    vertex's point, rounded): names compared by geometry, not by the reader's ordinals."""
    from nanocct.BRep import BRep_Tool
    from nanocct.BRepAdaptor import BRepAdaptor_Curve
    from nanocct.BRepGProp import BRepGProp
    from nanocct.GProp import GProp_GProps
    from nanocct.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    import nanocct.TopoDS as TopoDS
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape

    def where(kind: int, shape) -> tuple:
        if kind == TopAbs_FACE:
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(shape, props)
            point = props.CentreOfMass()
        elif kind == TopAbs_EDGE:
            curve = BRepAdaptor_Curve(TopoDS.Edge(shape))
            point = curve.Value((curve.FirstParameter() + curve.LastParameter()) / 2)
        else:
            point = BRep_Tool.Pnt_s(TopoDS.Vertex(shape))
        return tuple(round(value, 4) for value in (point.X(), point.Y(), point.Z()))

    found = {}
    for kind, names, label in ((TopAbs_FACE, prototype.face_names, "faces"),
                               (TopAbs_EDGE, prototype.edge_names, "edges"),
                               (TopAbs_VERTEX, prototype.vertex_names, "vertices")):
        mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(prototype.shape, kind, mapped)
        found[label] = {where(kind, mapped.FindKey(ordinal)): name for ordinal, name in names.items()}
    return found


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-exports-")).resolve()
        cls.script = cls.folder / "board.py"
        cls.script.write_text(textwrap.dedent(BOARD.format(lift=6)), encoding="utf-8")
        reports = engine_build.build(cls.script, ["board"], cwd=cls.folder)
        assert reports[-1]["ok"], reports
        cls.report = reports[-1]
        cls.xbf = cls.folder / "XBF/board.xbf"
        cls.loaded = document.Loaded(cls.xbf)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_the_build_writes_the_xbf_first_then_every_declared_file(self) -> None:
        self.assertEqual(list(self.report["files"]), [str(self.xbf)] + [str(self.folder / name) for name in (
            "board.step", "board.glb", "board.stl", "board.3mf")])
        self.assertTrue(all(row["written"] for row in self.report["files"].values()))

    def test_a_step_reads_back_with_its_names_colours_materials_and_tree(self) -> None:
        step = document.Loaded(self.folder / "board.step")
        built, read = self.loaded.structure(), step.structure()

        def names(node: dict) -> list:
            return [node["name"], [names(child) for child in node.get("children", [])]]

        self.assertEqual(names(read["tree"]), names(built["tree"]), "the instance tree and every name")
        self.assertEqual([i["path"] for i in read["instances"]], [i["path"] for i in built["instances"]])
        for one, two in zip(read["instances"], built["instances"]):
            np.testing.assert_allclose(one["matrix"], two["matrix"], atol=1e-9)
        self.assertEqual([i["prototype"] for i in read["instances"]], [i["prototype"] for i in built["instances"]],
                         "a part placed three times is one product placed three times")
        ours = {p.name: p for p in self.loaded.prototypes}
        theirs = {p.name: p for p in step.prototypes}
        self.assertEqual(set(theirs), set(ours))
        for name, prototype in ours.items():
            other = theirs[name]
            self.assertEqual(other.color, prototype.color, name)
            # Every face, edge and vertex keeps its element name, on the same element.
            self.assertEqual(_facts(step, other), _facts(self.loaded, prototype), name)
            self.assertTrue(prototype.face_names and prototype.edge_names, name)
        plate, read_plate = ours["plate"], theirs["plate"]
        self.assertEqual((read_plate.material.name, read_plate.material.material.density),
                         (plate.material.name, plate.material.material.density), "a material's name and density")
        # A painted colour is a face's colour in the STEP as in the xbf.
        red = [rgba for rgba in plate.face_colors.values() if rgba == (1.0, 0.0, 0.0, 1.0)]
        self.assertEqual(red, [rgba for rgba in read_plate.face_colors.values() if rgba == (1.0, 0.0, 0.0, 1.0)])
        # The standard STEP rendering style retains an approximate metallic/roughness look
        # on each styled part and face; advanced PBR and mechanism data stay outside this mapping.
        self.assertAlmostEqual(read_plate.material.pbr.values.metalness, plate.material.pbr.values.metalness, places=4)
        self.assertAlmostEqual(read_plate.material.pbr.values.roughness, plate.material.pbr.values.roughness, places=4)
        self.assertEqual(set(read_plate.face_materials), set(plate.face_materials))
        [ordinal] = plate.face_materials
        self.assertAlmostEqual(read_plate.face_materials[ordinal].pbr.values.metalness,
                               plate.face_materials[ordinal].pbr.values.metalness, places=4)
        self.assertIn("kinematics", built)
        self.assertNotIn("kinematics", read)

    def test_glb_holds_a_mesh_per_part_a_node_per_placement_and_paints_apart(self) -> None:
        gltf = _glb_json(self.folder / "board.glb")
        placed = [node for node in gltf["nodes"] if "mesh" in node]
        self.assertEqual(sorted(node["name"] for node in placed),
                         ["hinge/base", "hinge/lid", "plate", "rack/peg0", "rack/peg1", "rack/peg2"])
        self.assertEqual(len(gltf["meshes"]), 4, "the peg placed three times is one mesh")
        plate = next(entry for entry in gltf["meshes"] if entry["name"] == "plate")
        looks = [gltf["materials"][primitive["material"]] for primitive in plate["primitives"]]
        self.assertEqual(len(looks), 3, "the part's own look, a painted colour and a painted material")
        # Each named by its look, the physical material it is a look of beside it (``extras.cad.material``).
        by_name = {look.get("name"): look for look in looks}
        self.assertEqual(by_name[metals.aluminum().pbr.name]['pbrMetallicRoughness']['metallicFactor'], 1.0)
        self.assertEqual(by_name[metals.aluminum().pbr.name]["extras"]["cad"]["material"], metals.aluminum().name)
        steel = metals.mild_steel(metals.MildSteel.G1018_COLD_DRAWN)
        self.assertEqual(by_name[steel.pbr.name]["extras"]["cad"]["material"], steel.name)
        self.assertIn([1.0, 0.0, 0.0, 1.0], [look["pbrMetallicRoughness"]["baseColorFactor"] for look in looks])
        # The tree as nodes: the rack lifted 6 mm, its pegs placed along it in its frame.
        rack = next(node for node in gltf["nodes"] if node["name"] == "rack")
        self.assertNotIn("mesh", rack)
        self.assertEqual(rack["matrix"][12:15], [0.0, 0.0, 6.0])
        peg = next(node for node in placed if node["name"] == "rack/peg0")
        self.assertIn(gltf["nodes"].index(peg), rack["children"])
        self.assertEqual(peg["matrix"][12:15], [-10.0, 0.0, 0.0])
        self.assertEqual({gltf["accessors"][primitive["indices"]]["componentType"] for entry in gltf["meshes"]
                          for primitive in entry["primitives"]}, {5123}, "a small mesh is indexed in 16 bits")
        # The root shows the document's Z-up millimetres in glTF's Y-up metres.
        root = gltf["nodes"][gltf["scenes"][0]["nodes"][0]]
        self.assertEqual(root["scale"], [0.001, 0.001, 0.001])
        np.testing.assert_allclose(root["rotation"], [-0.5 ** 0.5, 0, 0, 0.5 ** 0.5])

    def test_3mf_holds_an_object_per_part_an_item_per_placement_and_its_looks(self) -> None:
        with zipfile.ZipFile(self.folder / "board.3mf") as archive:
            model = ElementTree.fromstring(archive.read("3D/3dmodel.model"))
        core = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
        extension = "{http://schemas.microsoft.com/3dmanufacturing/material/2015/02}"
        objects = model.findall(f"{core}resources/{core}object")
        self.assertEqual(sorted(entry.get("name") for entry in objects), ["base", "lid", "peg0", "plate"])
        self.assertEqual(len(model.findall(f"{core}build/{core}item")), 6)
        bases = model.findall(f"{core}resources/{core}basematerials/{core}base")
        metallic = model.findall(f"{core}resources/{extension}pbmetallicdisplayproperties/{extension}pbmetallic")
        self.assertEqual(len(metallic), len(bases), "one display property per base material")
        self.assertIn(metals.aluminum().name, [base.get('name') for base in bases])
        plate = next(entry for entry in objects if entry.get("name") == "plate")
        painted = [t for t in plate.iter(f"{core}triangle") if t.get("p1") is not None]
        self.assertEqual(len(painted), 4, "the two painted faces' triangles name their own looks")

    def test_a_3mf_is_the_same_bytes_whatever_the_clock(self) -> None:
        # zipfile stamps an entry with ``time.localtime()``: two clocks a day apart.
        written = []
        for seconds in (1_700_000_000, 1_700_086_403):
            out = self.folder / f"clock-{seconds}.3mf"
            with mock.patch("time.localtime", return_value=time.gmtime(seconds)):
                translate(self.xbf, None, out)
            written.append(out.read_bytes())
        self.assertEqual(written[0], written[1])
        with zipfile.ZipFile(self.folder / "clock-1700000000.3mf") as archive:
            self.assertEqual({entry.date_time for entry in archive.infolist()}, {export.ZIP_DATE})

    def test_stl_holds_every_placed_triangle(self) -> None:
        data = (self.folder / "board.stl").read_bytes()
        count = struct.unpack_from("<I", data, 80)[0]
        from cad._engine.export.mesh import meshes

        view = Source.read(self.xbf).view()
        held = meshes(view)
        self.assertEqual(count, sum(held[placed.prototype].triangles for placed in view.placements))
        self.assertEqual(len(data), 84 + 50 * count)

    def test_what_is_no_document_is_refused_by_name_and_an_xbf_of_an_xbf_is_its_copy(self) -> None:
        # An xbf written from another is a copy of its document, as cp makes one: its build closure with it.
        translate(self.xbf, None, self.folder / "again.xbf")
        closure = document.Loaded(self.xbf).closure
        self.assertTrue(closure)
        self.assertEqual(document.Loaded(self.folder / "again.xbf").closure, closure)
        with self.assertRaisesRegex(ExportRefused, "is a mesh"):
            translate(self.folder / "board.glb", None, self.folder / "back.step")
        with self.assertRaisesRegex(ExportRefused, "an export is one of"):
            translate(self.xbf, None, self.folder / "board.obj")

    def test_the_export_verb_answers_in_json_and_a_failure_is_its_envelope(self) -> None:
        import contextlib
        import io

        from cad._cli import engine_verbs as cli

        def run(*argv: str) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = cli.main(list(argv))
            return status, out.getvalue(), err.getvalue()

        status, out, err = run("export", str(self.xbf), str(self.folder / "json.stl"), "--json")
        self.assertEqual(status, 0, err)
        found = json.loads(out)
        self.assertEqual((found["ok"], found["source"], [(row["path"], row["kind"]) for row in found["files"]]),
                         (True, str(self.xbf), [(str(self.folder / "json.stl"), "stl")]))
        self.assertEqual(found["files"][0]["bytes"], (self.folder / "json.stl").stat().st_size)
        # Refused: under --json, its envelope on stdout; else its words on stderr; exit 2 either way.
        status, out, err = run("export", str(self.xbf), str(self.folder / "board.obj"), "--json")
        self.assertEqual((status, json.loads(out)["ok"], json.loads(out)["reason"], err),
                         (2, False, "invalid_argument", ""))
        self.assertIn("an export is one of", json.loads(out)["error"])
        status, out, err = run("export", str(self.xbf), str(self.folder / "board.obj"))
        self.assertEqual((status, out), (2, ""))
        self.assertIn("an export is one of", err)
        # An STL's own tolerance reaches the engine and the file says it; a STEP takes none.
        status, out, err = run("export", str(self.xbf), str(self.folder / "fine.stl"), "--tolerance", "0.01", "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual((self.folder / "fine.stl").read_bytes()[:80].rstrip(), b"board (meshed within 0.01 mm)")
        status, out, err = run("export", str(self.xbf), str(self.folder / "fine.step"), "--tolerance", "0.01")
        self.assertEqual((status, out), (2, ""))
        self.assertIn("export the STEP without one", err)

    def test_a_step_becomes_an_xbf(self) -> None:
        out = self.folder / "from-step.xbf"
        translate(self.folder / "board.step", None, out)
        loaded = document.Loaded(out)
        self.assertEqual(sorted(p.name for p in loaded.prototypes), sorted(p.name for p in self.loaded.prototypes))
        self.assertTrue(all(len(p.key) == 32 for p in loaded.prototypes), "keyed by geometry, as a build keys a part")
        plate = next(p for p in loaded.prototypes if p.name == "plate")
        self.assertEqual(sorted(plate.face_names.values()),
                         sorted(next(p for p in self.loaded.prototypes if p.name == "plate").face_names.values()))

    def test_every_mesh_comes_from_the_one_cache(self) -> None:
        from cad._engine.serve import MESHES

        keys = {p.key for p in self.loaded.prototypes}
        self.assertTrue(keys <= set(MESHES.keys()), "the build's exports left their meshes in the process's cache")
        import cad._libcad

        with mock.patch.object(mesh, "mesh_shape", side_effect=AssertionError("meshed again")), \
                mock.patch.object(cad._libcad, "open_shape", side_effect=AssertionError("meshed again")):
            translate(self.xbf, None, self.folder / "again.stl")
            translate(self.xbf, None, self.folder / "again.3mf")


# A two-joint arm whose base is free, its zero taken at its home state.
TWO = """
import build123d as bd
from bd_materials import metals
from cad.build123d import free, mechanism_state
from cad._engine import model


@model("XBF/two.xbf")
def two():
    plate = bd.Box(100, 60, 20)
    plate.label = "plate"
    upper = bd.Box(120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    upper.label = "upper"
    fore = bd.Box(80, 16, 8, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    fore.label = "fore"
    for part in (plate, upper, fore):
        part.material = metals.aluminum()
    bd.RevoluteJoint("shoulder", plate, axis=bd.Axis((40, 0, 20), (0, 1, 0)), angular_range=(-10, 120))
    bd.RigidJoint("shoulder", upper, bd.Location())
    plate.joints["shoulder"].attach(upper.joints["shoulder"], angle=0)
    bd.RevoluteJoint("elbow", upper, axis=bd.Axis((120, 0, 10), (0, 1, 0)), angular_range=(-90, 90))
    bd.RigidJoint("elbow", fore, bd.Location())
    upper.joints["elbow"].attach(fore.joints["elbow"], angle=0)
    root = free(bd.Compound(children=[plate, upper, fore], label="two"))
    mechanism_state(root, "home", shoulder=30, elbow=45)
    return mechanism_state(root, "up", shoulder=90)
"""


class HeldTest(unittest.TestCase):
    def test_a_held_document_prints_no_bytes_and_compares_none_of_what_was_read_of_them(self) -> None:
        data = b"xbf bytes " * 100_000
        held = export.Held(data, "plate", path=Path("plate.xbf"))
        said = repr(held)
        self.assertEqual(said, f"Held(name='plate', origin=None, path={Path('plate.xbf')!r})")
        read = export.Held(data, "plate", path=Path("plate.xbf"))
        read._opened, read._source = object(), object()
        self.assertEqual(repr(read), said)
        self.assertEqual(read, held, "what was read of the bytes is no part of the document")
        self.assertNotEqual(export.Held(b"other bytes", "plate", path=Path("plate.xbf")), held)


class LeftUnmeshedTest(unittest.TestCase):
    def test_faces_left_without_triangles_are_said_in_a_whole_sentence_at_any_tolerance(self) -> None:
        from types import SimpleNamespace

        said = [export.left_unmeshed("part.stl", 1, "rim", 0.01, 5.0),
                export.left_unmeshed("part.stl", 2, "rim", None, None)]
        self.assertEqual(said, [
            "part.stl: 1 face of rim left without triangles meshing to within 0.01 mm and 5 degrees",
            "part.stl: 2 faces of rim left without triangles meshing at the viewer's tolerance"])
        # A file libcad wrote at the viewer's tolerance says it so (``told_meshed``).
        document = SimpleNamespace(unmeshed=lambda index: '{"3": "no triangles", "7": "no triangles"}')
        told: list[str] = []
        export.told_meshed(document, {"prototypes": [{"index": 0, "name": "rim"}]}, Path("part.stl"), False,
                           told.append)
        self.assertEqual(told, [said[1]])


class RobotExportTest(unittest.TestCase):
    """``cad export`` of a robot description: ``--zero`` reaches the engine, and what the file holds is said
    after its line, on stderr, and under ``--json`` as the row's ``robot``."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-robot-exports-")).resolve()
        (cls.folder / "two.py").write_text(textwrap.dedent(TWO), encoding="utf-8")
        reports = engine_build.build(cls.folder / "two.py", ["two"], cwd=cls.folder)
        assert reports[-1]["ok"], reports
        cls.xbf = cls.folder / "XBF/two.xbf"

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        import contextlib
        import io

        from cad._cli import engine_verbs as cli

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = cli.main(list(argv))
        return status, out.getvalue(), err.getvalue()

    def test_a_robot_export_takes_its_zero_and_says_what_it_holds(self) -> None:
        robot = self.folder / "robot" / "two.xml"
        status, out, err = self.run_cli("export", str(self.xbf), str(robot), "--zero", "home", "--json")
        self.assertEqual(status, 0, err)
        [row] = json.loads(out)["files"]
        self.assertEqual({key: row["robot"][key] for key in ("kind", "links", "joints", "base", "zero", "poses")},
                         {"kind": "mjcf", "links": ["plate", "upper", "fore"], "joints": {"revolute": ["shoulder", "elbow"]},
                          "base": "free", "zero": "home", "poses": ["home", "up"]})
        self.assertIn(f"wrote {robot.parent / 'scene.xml'}: a floor and a light around the robot, yours to edit (an "
                      "export never writes over it)", row["robot"]["notes"])
        self.assertIn('range="-0.698131701 1.57079633"', robot.read_text(encoding="utf-8"))
        self.assertTrue((robot.parent / "scene.xml").is_file())
        # Without --json: the file's line on stdout, then what it holds on stderr, terse; a STEP says none.
        status, out, err = self.run_cli("export", str(self.xbf), str(self.folder / "two.urdf"), str(self.folder / "two.step"))
        self.assertEqual(status, 0, err)
        self.assertEqual([line.split(" ")[0] for line in out.splitlines()], ["wrote", "wrote"])
        said = [line for line in err.splitlines() if line.startswith("  ")]
        self.assertEqual(said, ["  robot two: 3 links (plate, upper, fore) on a free base; 2 joints: 2 revolute "
                                "(shoulder, elbow); 0.4164 kg",
                                "    each part collides as its mesh; states home, up not written (a URDF holds none; an "
                                "MJCF has them as keys)"])
        # A zero poses a robot description alone, and a state the document does not have is refused by name.
        status, out, err = self.run_cli("export", str(self.xbf), str(self.folder / "two.stl"), "--zero", "home")
        self.assertEqual((status, out), (2, ""))
        self.assertIn("two.stl: a zero state poses a robot description (.xml, .urdf); export the STL without one", err)
        status, out, err = self.run_cli("export", str(self.xbf), str(self.folder / "rest.xml"), "--zero", "rest")
        self.assertNotEqual(status, 0)
        self.assertIn("no mechanism state 'rest': the states are 'home', 'up'", err)

class BuildFilesTest(unittest.TestCase):
    """What a build writes: what its decorators declare (law 10), and nothing else."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-files-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def files(self) -> set[str]:
        return {path.relative_to(self.folder).as_posix() for path in self.folder.rglob("*") if path.is_file()}

    def write(self, name: str, text: str) -> Path:
        script = self.folder / name
        script.write_text(textwrap.dedent(text), encoding="utf-8")
        os.utime(script, ns=(time.time_ns(), time.time_ns()))
        return script

    def test_an_unchanged_document_keeps_its_files(self) -> None:
        script = self.write("board.py", BOARD.format(lift=6))
        engine_build.build(script, ["board"], cwd=self.folder)
        stats = {path: os.stat(self.folder / path).st_mtime_ns for path in self.files() if path != "board.py"}
        [report] = engine_build.build(script, ["board"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        self.assertFalse(any(row["written"] for row in report["files"].values()), report["files"])
        self.assertEqual({path: os.stat(self.folder / path).st_mtime_ns for path in stats}, stats)
        # A file removed is written again, and only it.
        (self.folder / "board.stl").unlink()
        [report] = engine_build.build(script, ["board"], cwd=self.folder)
        self.assertEqual([Path(path).name for path, row in report["files"].items() if row["written"]], ["board.stl"])

    @unittest.skipIf(os.name == "nt", "a folder's mode 0555 does not make it read-only on Windows")
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root writes into a read-only folder")
    def test_a_read_only_folder_takes_its_unchanged_files_and_refuses_a_change_in_one_line(self) -> None:
        text = """
            import build123d as bd
            from cad._engine import step, model


            @model("out/plate.xbf")
            @step("out/plate.step")
            def plate():
                return bd.Box(4, 5, {height})
        """
        script = self.write("plate.py", text.format(height=6))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        out = self.folder / "out"
        stats = {path: path.stat().st_mtime_ns for path in out.iterdir()}
        out.chmod(0o555)
        self.addCleanup(out.chmod, 0o755)
        engine_build._WRITTEN.clear()  # a fresh process: the files are compared, not remembered
        engine_build._PARTS.clear()
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        self.assertFalse(any(row["written"] for row in report["files"].values()), report["files"])
        source = engine_build.held(script, "plate")  # what ``cad export`` translates
        self.assertEqual(translate(source, None, out / "plate.step"), (out / "plate.step").stat().st_size)
        self.assertEqual({path: path.stat().st_mtime_ns for path in out.iterdir()}, stats)
        refusal = f"its folder {out} is read-only (mode 0555)"
        with self.assertRaises(PermissionError) as raised:
            translate(source, None, out / "plate.glb")
        self.assertEqual(str(raised.exception), f"{out / 'plate.glb'} is new and cannot be written: {refusal}")
        self.write("plate.py", text.format(height=7))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertFalse(report["ok"])
        self.assertIn(f"plate.xbf changed and cannot be written: {refusal}", report["error"])
        self.assertEqual({path: path.stat().st_mtime_ns for path in out.iterdir()}, stats)

    @unittest.skipIf(os.name == "nt", "a folder's mode 0555 does not make it read-only on Windows")
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root writes into a read-only folder")
    def test_a_declared_file_a_read_only_folder_refuses_fails_the_build_before_any_file_of_its_model_lands(self) -> None:
        text = """
            import build123d as bd
            from cad._engine import step, stl, model


            @model("plate.xbf")
            @step("ro/plate.step")
            @stl("plate.stl")
            def plate():
                return bd.Box(4, 5, {height})
        """
        script = self.write("plate.py", text.format(height=6))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        ro = self.folder / "ro"
        declared = [self.folder / "plate.xbf", ro / "plate.step", self.folder / "plate.stl"]
        stats = {path: path.stat().st_mtime_ns for path in declared}
        ro.chmod(0o555)
        self.addCleanup(ro.chmod, 0o755)
        engine_build._WRITTEN.clear()  # a fresh process: the files are compared, not remembered
        engine_build._PARTS.clear()
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        self.assertFalse(any(row["written"] for row in report["files"].values()), report["files"])
        self.write("plate.py", text.format(height=7))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"],
                         f"{ro / 'plate.step'} changed and cannot be written: its folder {ro} is read-only (mode 0555)")
        self.assertEqual({path: path.stat().st_mtime_ns for path in declared}, stats, "every file as it was")
        ro.chmod(0o755)  # once the folder takes it, the next run writes every file
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        self.assertTrue(all(row["written"] for row in report["files"].values()), report["files"])

    def test_a_declared_file_that_fails_as_it_is_written_lets_the_model_s_other_files_land_then_fails(self) -> None:
        text = """
            import build123d as bd
            from cad._engine import step, stl, model


            @model("plate.xbf")
            @step("plate.step")
            @stl("plate.stl")
            def plate():
                return bd.Box(4, 5, {height})
        """
        script = self.write("plate.py", text.format(height=6))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        import hashlib

        def digest() -> str:
            return hashlib.sha256((self.folder / "plate.stl").read_bytes()).hexdigest()

        before = digest()
        real = export.translate

        def failing(document, kind, path, *args, **kwargs):
            if kind == "step":
                raise RuntimeError("the STEP writer failed")
            return real(document, kind, path, *args, **kwargs)

        self.write("plate.py", text.format(height=7))
        with mock.patch.object(export, "translate", side_effect=failing):
            [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "RuntimeError: the STEP writer failed")
        self.assertNotEqual(digest(), before, "the STL after it lands all the same")

    def test_a_path_no_file_can_be_written_at_is_refused_in_one_line_before_anything_is_written(self) -> None:
        # An export's, a snapshot's and a model's declared file alike: a file where a folder must be, a folder that
        # takes no new folder, and a read-only folder a new file is put in, each refused by name, nothing written.
        import errno

        from cad._engine import atomic_replace, snapshot
        from cad._engine.atomic_replace import FolderRefused

        script = self.write("plate.py", """
            import build123d as bd
            from cad._engine import model, stl


            @model("plate.xbf")
            @stl("{stl}")
            def plate():
                return bd.Box(4, 5, 6)
        """.replace("{stl}", "plate.stl"))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        xbf = self.folder / "plate.xbf"
        (self.folder / "afile").write_text("not a folder", encoding="utf-8")
        before = self.files()
        under = self.folder / "afile" / "a.stl"
        said = f"cannot write {under}: {self.folder / 'afile'} is a file, not a folder"
        with self.assertRaises(ExportRefused) as refused:
            api.export(xbf, under, daemon=False, progress=False)
        self.assertEqual(str(refused.exception), said)
        with self.assertRaises(snapshot.SnapshotRefused) as refused:
            api.snapshot(xbf, self.folder / "afile" / "a.png", daemon=False)
        self.assertEqual(str(refused.exception), said.replace("a.stl", "a.png"))
        with mock.patch.object(atomic_replace.os, "access", return_value=False):
            with self.assertRaises(ExportRefused) as refused:
                api.export(xbf, self.folder / "new" / "a.stl", daemon=False, progress=False)
        self.assertRegex(str(refused.exception),
                         rf"^cannot write {re.escape(str(self.folder / 'new' / 'a.stl'))}: the folder "
                         rf"{re.escape(str(self.folder))} is not writable by this user \(mode \d{{4}}\)$")
        # A folder that refuses the staging folder, as a read-only one does: a new file there is refused as an input
        # (``FolderRefused``, a ValueError: the command's one line), never a crash.
        refusing = mock.patch.object(atomic_replace, "_stage", side_effect=PermissionError(errno.EACCES, "denied"))
        with refusing, self.assertRaises(FolderRefused) as refused:
            api.export(xbf, self.folder / "b.glb", daemon=False, progress=False)
        self.assertIsInstance(refused.exception, ValueError)
        self.assertEqual(str(refused.exception), atomic_replace.refused_folder(self.folder / "b.glb"))
        # A picture there alike: the request's one line naming the folder, never the staging folder's error: before
        # anything draws where the folder's mode says so, and where only the write finds it, as that write refuses.
        with mock.patch.object(atomic_replace.os, "access", return_value=False), \
                self.assertRaises(snapshot.SnapshotRefused) as refused:
            api.snapshot(xbf, self.folder / "b.png", daemon=False)
        self.assertEqual(str(refused.exception), atomic_replace.refused_folder(self.folder / "b.png"))
        with refusing, self.assertRaises(snapshot.SnapshotRefused) as refused:
            api.snapshot(xbf, self.folder / "b.png", daemon=False)
        self.assertEqual(str(refused.exception), atomic_replace.refused_folder(self.folder / "b.png"))
        # A write the system refuses only as it writes (a full disk) is no input's fault: the failure of the write
        # (an OSError, no ValueError), in one line naming the destination and the system's reason, nothing written.
        full = mock.patch.object(atomic_replace, "_stage", side_effect=OSError(errno.ENOSPC, "No space left on device"))
        for name in ("b.glb", "b.step", "b.stl"):
            with full, self.assertRaises(atomic_replace.WriteFailed) as failed:
                api.export(xbf, self.folder / name, daemon=False, progress=False)
            self.assertNotIsInstance(failed.exception, ValueError)
            self.assertEqual(str(failed.exception), f"cannot write {self.folder / name}: No space left on device")
        self.assertEqual(self.files(), before)
        # A model whose declared file cannot be written fails in that one line, before its .xbf is written.
        xbf.unlink()
        with full:
            [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertEqual((report["ok"], report["error"]),
                         (False, f"cannot write {self.folder / 'plate.xbf'}: No space left on device"))
        self.write("plate.py", script.read_text(encoding="utf-8").replace('"plate.stl"', '"afile/plate.stl"'))
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], f"cannot write {self.folder / 'afile' / 'plate.stl'}: "
                                          f"{self.folder / 'afile'} is a file, not a folder")
        self.assertFalse(xbf.exists())

    def test_a_verb_given_a_declared_file_reads_the_file_and_consults_no_model(self) -> None:
        """A declared file is an export of its model, never a tie to it: ``cad export
        <declared>.xbf out.step`` reads the file as a file document, though the worker that built the
        model holds its document -- the same STEP, no model consulted."""
        from cad._engine import worker

        script = self.write("plate.py", """
            import build123d as bd
            from cad._engine import model


            @model("out/plate.xbf")
            def plate():
                return bd.Box(4, 5, 6)
        """)
        [report] = engine_build.build(script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        declared = self.folder / "out" / "plate.xbf"
        said: list[str] = []
        with mock.patch.object(engine_build, "held", side_effect=AssertionError("a model was consulted")):
            done = worker._export({"source": {"path": str(declared)}, "destinations": [str(self.folder / "file.step")]},
                                  said.append)
        self.assertEqual([Path(row["path"]).name for row in done["files"]], ["file.step"])
        self.assertTrue(any(line.startswith(f"read {declared} in ") for line in said), said)
        translate(engine_build.held(script, "plate"), None, self.folder / "model.step")
        self.assertEqual((self.folder / "file.step").read_bytes(), (self.folder / "model.step").read_bytes())

    def test_a_derived_decorator_alone_writes_its_own_file_alone(self) -> None:
        script = self.write("solo.py", """
            import build123d as bd
            from cad._engine import step


            @step("solo.step")
            def solo():
                return bd.Box(1, 2, 3)
        """)
        [report] = engine_build.build(script, None, cwd=self.folder)
        self.assertTrue(report["ok"], report)
        # A file decorator writes its own file and nothing else: @step alone, its STEP, no .xbf.
        self.assertEqual(self.files(), {"solo.py", "solo.step"})
        self.assertEqual([(Path(path).name, row["kind"], row["written"]) for path, row in report["files"].items()],
                         [("solo.step", "step", True)])

    def test_a_decorator_takes_out_alone_and_a_file_shows_the_joints_pose(self) -> None:
        import cad._engine
        from cad._engine import model
        from cad._engine.model import glb, step

        with self.assertRaisesRegex(TypeError, "unexpected keyword argument.*material"):
            step("a.step", material="steel")
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument.*pose"):
            step("a.step", pose="open")
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument.*out2"):
            model("a.xbf", out2="b.xbf")
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument.*animate"):
            glb("a.glb", animate={"flap": (0, 90)})
        self.assertFalse(hasattr(model, "snapshot"), "a picture is the snapshot verb's, never a declaration")
        self.assertNotIn("snapshot", cad._engine.__all__)
        # As built is where the joints connect the parts: lid at 30 degrees in every file.
        script = self.write("hinged.py", BOARD.format(lift=6).replace("attach(lid.joints[\"mount\"], angle=0)",
                                                                      "attach(lid.joints[\"mount\"], angle=30)"))
        [report] = engine_build.build(script, ["board"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        built = document.Loaded(self.folder / "XBF/board.xbf").structure()
        self.assertEqual(built["kinematics"]["asBuilt"], {"flap": 30.0})
        self.assertIn("open", built["kinematics"]["configurations"], "a configuration names a preset")

        def lid(structure: dict) -> list[float]:
            return [round(v, 6) for v in next(i for i in structure["instances"] if i["path"].endswith("/lid"))["matrix"]]

        self.assertEqual(lid(document.Loaded(self.folder / "board.step").structure()), lid(built),
                         "the STEP shows the lid where its joint put it, not at a configuration")

    def test_an_export_of_a_model_builds_it_then_writes(self) -> None:
        import importlib.util

        script = self.write("board.py", BOARD.format(lift=6))
        out = self.folder / "made/board.stl"
        # A script is never a source, whatever names it: refused as any file that is no document.
        for named in (script, f"{script}::board"):
            with self.assertRaisesRegex(ExportRefused, "is no document"):
                api.export(named, out, daemon=False)
        self.assertFalse(out.exists())
        spec = importlib.util.spec_from_file_location("board_script", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        written = api.export(module.board, out, self.folder / "made/rack.3mf", daemon=False)
        self.assertEqual([row.path for row in written], [out, self.folder / "made/rack.3mf"])
        self.assertTrue(out.is_file())
        self.assertIn("XBF/board.xbf", self.files(), "the model's document was built")
        self.assertIn("board.step", self.files(), "a model that runs writes every file it declares")


class StepTest(unittest.TestCase):
    """A STEP's colours and names read as the file means them."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-step-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def write(self, result, name: str) -> Path:
        from cad._engine.export.step import write_document

        path = self.folder / f"{name}.step"
        tree = result if isinstance(result, document.Tree) else document.collect(result, name)
        write_document(document.read_bytes(document.saved_bytes(tree, name)), path)
        return path

    def test_a_single_part_is_one_product_with_no_usage_occurrence(self) -> None:
        import build123d as bd
        import cad._libcad

        # libcad writes the STEP of every document it reads (``export._by_libcad``), from the document's xbf; this
        # module's writer only where it does not: the part is one product in both.
        def by_libcad() -> str:
            data = document.saved_bytes(document.collect(bd.Box(4, 4, 4), "spline"), "spline")
            with cad._libcad.open(data, format="xbf", stem="spline") as opened:
                return opened.export("step").decode("ascii")

        written = {"kernel": lambda: self.write(bd.Box(4, 4, 4), "spline").read_text(encoding="ascii")}
        if not cad._libcad.unavailable():
            written["libcad"] = by_libcad
        for writer, text in written.items():
            with self.subTest(writer=writer):
                text = text()
                self.assertEqual(text.count("PRODUCT('spline'"), 1)
                self.assertNotIn("PRODUCT('part1'", text)
                self.assertNotIn("NEXT_ASSEMBLY_USAGE_OCCURRENCE", text)

    def test_a_colour_written_to_step_reads_back_as_written(self) -> None:
        import build123d as bd

        part = bd.Box(4, 4, 4)
        part.label = "grey"
        part.color = bd.Color(0.58, 0.62, 0.66)
        read = document.read_step_shape(self.write(bd.Compound(children=[part], label="one"), "one"))
        found = read if read.label == "grey" else next(node for node in read.children if node.label == "grey")
        for got, want in zip(tuple(found.color), (0.58, 0.62, 0.66, 1.0)):
            self.assertAlmostEqual(got, want, delta=1e-6)

    def test_standard_material_styles_are_bound_to_parts_and_faces(self) -> None:
        from dataclasses import replace
        import build123d as bd
        from bd_materials import FinishedMaterial
        from cad._engine import paint

        physical = replace(metals.aluminum().material, name="identical name")
        smooth = FinishedMaterial(physical, pbr=metals.aluminum().pbr.override(roughness=0.1))
        rough = FinishedMaterial(physical, pbr=metals.aluminum().pbr.override(roughness=0.7))
        red = bd.Box(8, 8, 8)
        red.color, red.material, red.label = bd.Color(0.8, 0.1, 0.2), smooth, "same"
        red = paint(red, red.faces()[0], rough)
        blue = bd.Pos(12, 0, 0) * bd.Box(8, 8, 8)
        blue.color, blue.material, blue.label = bd.Color(0.1, 0.2, 0.8), rough, "same"
        path = self.write(bd.Compound(children=[red, blue], label="kit"), "kit")
        text = path.read_text(encoding="utf-8")
        self.assertIn("SURFACE_STYLE_REFLECTANCE_AMBIENT_DIFFUSE_SPECULAR", text)
        self.assertNotIn("= ?();", text)
        loaded = document.Loaded(path)
        parts = [p for p in loaded.prototypes if p.material is not None]
        self.assertEqual(len(parts), 2)
        self.assertEqual(sorted(round(p.material.pbr.values.roughness, 4) for p in parts), [0.1, 0.7])
        self.assertTrue(all(p.material.pbr.values.metalness > .98 for p in parts))
        painted = next(p for p in parts if p.face_materials)
        self.assertEqual(len(painted.face_materials), 1)
        self.assertAlmostEqual(next(iter(painted.face_materials.values())).pbr.values.roughness, 0.7, places=4)

    def test_detached_step_styles_are_pruned_without_removing_shared_records(self) -> None:
        from cad._engine.export.step import _prune_unused_styles

        source = (b"DATA;\n#1 = ADVANCED_FACE('',(),#2,.T.);\n"
                  b"#10 = MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(#11),#2);\n"
                  b"#11 = STYLED_ITEM('',(#12),#1);\n"
                  b"#12 = PRESENTATION_STYLE_ASSIGNMENT((#13));\n"
                  b"#13 = SURFACE_STYLE_USAGE(.BOTH.,#14);\n"
                  b"#14 = SURFACE_SIDE_STYLE('',(#15));\n"
                  b"#15 = SURFACE_STYLE_FILL_AREA(#16);\n"
                  b"#16 = COLOUR_RGB('',.2,.3,.4);\n"
                  b"#20 = PRESENTATION_STYLE_ASSIGNMENT((#21));\n"
                  b"#21 = SURFACE_STYLE_USAGE(.BOTH.,#22);\n"
                  b"#22 = SURFACE_SIDE_STYLE('',(#15));\nENDSEC;")
        result = _prune_unused_styles(source)
        self.assertIn(b"#1 = ADVANCED_FACE", result)
        self.assertIn(b"#12 = PRESENTATION_STYLE_ASSIGNMENT", result)
        self.assertIn(b"#15 = SURFACE_STYLE_FILL_AREA", result)
        self.assertIn(b"#16 = COLOUR_RGB", result)
        self.assertNotIn(b"#20 =", result)
        self.assertNotIn(b"#21 =", result)
        self.assertNotIn(b"#22 =", result)

    def test_invalid_standard_reflectance_keeps_foreign_colour(self) -> None:
        import re
        import build123d as bd

        part = bd.Box(3, 3, 3)
        part.material = metals.aluminum()
        part.color = bd.Color(.2, .4, .6)
        path = self.write(part, "foreign")
        text = path.read_text(encoding="utf-8")
        edited, count = re.subn(
            r"(SURFACE_STYLE_REFLECTANCE_AMBIENT_DIFFUSE_SPECULAR\(\s*)[^,]+",
            r"\g<1>-1.0", text)
        self.assertGreater(count, 0)
        path.write_text(edited, encoding="utf-8")
        prototype = document.Loaded(path).prototypes[0]
        self.assertAlmostEqual(prototype.color[0], part.color.wrapped.GetRGB().Red(), places=5)
        self.assertEqual(prototype.material.pbr.values.metalness, 0.0)

    def test_compound_solids_keep_distinct_standard_appearances(self) -> None:
        from dataclasses import replace
        import build123d as bd
        from bd_materials import FinishedMaterial
        from nanocct.Quantity import Quantity_Color, Quantity_ColorRGBA, Quantity_TOC_RGB
        from nanocct.TCollection import TCollection_AsciiString, TCollection_HAsciiString
        from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_VisMaterial
        from cad._engine.export.step import write_document

        physical = replace(metals.aluminum().material, name="compound metal")
        smooth = FinishedMaterial(physical, pbr=metals.aluminum().pbr.override(roughness=.1))
        rough = FinishedMaterial(physical, pbr=metals.aluminum().pbr.override(roughness=.7))
        first, second = bd.Box(2, 2, 2), bd.Pos(5, 0, 0) * bd.Box(2, 2, 2)
        # Another program's document: one product, a compound of two solids, each solid's label given its own look
        # and the product a physical material and a look, by XCAF's own tools.
        source = document._new_document()
        tool = XCAFDoc_DocumentTool.ShapeTool_s(source.Main())
        product = tool.AddShape(bd.Compound(children=[first, second]).wrapped, False)
        physical_tool = XCAFDoc_DocumentTool.MaterialTool_s(source.Main())
        visual_tool = XCAFDoc_DocumentTool.VisMaterialTool_s(source.Main())
        named = physical_tool.AddMaterial(
            TCollection_HAsciiString(physical.name), TCollection_HAsciiString(""), physical.density / 1000.0,
            TCollection_HAsciiString("density"), TCollection_HAsciiString("MASS_DENSITY_MEASURE"))

        def look(material):
            made = XCAFDoc_VisMaterial()
            pbr = made.ConvertToPbrMaterial()
            pbr.BaseColor = Quantity_ColorRGBA(Quantity_Color(.2, .3, .4, Quantity_TOC_RGB), 1.)
            pbr.Metallic, pbr.Roughness = material.pbr.values.metalness, material.pbr.values.roughness
            pbr.IsDefined = True
            made.SetPbrMaterial(pbr)
            return visual_tool.AddMaterial(made, TCollection_AsciiString(material.name))

        physical_tool.SetMaterial(product, named)
        visual_tool.SetShapeMaterial(product, look(smooth))
        for shape, given in ((first, smooth), (second, rough)):
            visual_tool.SetShapeMaterial(tool.AddSubShape(product, shape.wrapped), look(given))
        path = self.folder / "compound.step"
        write_document(source, path)
        prototype = document.Loaded(path).prototypes[0]
        roughness = [round(prototype.face_materials.get(i, prototype.material).pbr.values.roughness, 4)
                     for i in range(1, 13)]
        self.assertEqual(sorted(roughness), [.1] * 6 + [.7] * 6)

    def test_solid_appearance_promotion_keeps_product_physics(self) -> None:
        import build123d as bd
        from bd_materials import FinishedMaterial
        from nanocct.TopAbs import TopAbs_FACE
        from nanocct.TopExp import TopExp
        from nanocct.NCollection import NCollection_IndexedMap
        from nanocct.TopTools import TopTools_ShapeMapHasher
        from nanocct.TopoDS import TopoDS_Shape

        source = metals.aluminum()
        appearance = FinishedMaterial(source.material, pbr=source.pbr.override(roughness=.7))
        first, second = bd.Box(2, 2, 2), bd.Pos(5, 0, 0) * bd.Box(2, 2, 2)
        compound = bd.Compound(children=[first, second])
        faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(compound.wrapped, TopAbs_FACE, faces)
        face_materials = {}
        held = [(first.wrapped, appearance), (second.wrapped, appearance)]
        promoted = document._held_materials(faces, held, source, face_materials)
        self.assertEqual(promoted.material, source.material)
        self.assertAlmostEqual(promoted.pbr.values.roughness, .7)
        self.assertEqual(face_materials, {})
        face_materials = {}
        held[1] = (second.wrapped, source)
        promoted = document._held_materials(faces, held, source, face_materials)
        self.assertEqual(promoted.material, source.material)
        self.assertEqual(len(face_materials), 6)
        self.assertTrue(all(value.pbr.values.roughness == .7 for value in face_materials.values()))

    def test_a_placeholder_occurrence_name_is_its_product_s_and_escapes_read_as_text(self) -> None:
        import build123d as bd

        board = bd.Box(4, 4, 1)
        board.label = "Board"
        boss = bd.Pos(10, 0, 0) * bd.Cylinder(1, 2)
        boss.label = "凸台-拉伸4"
        tree = document.collect(bd.Compound(children=[board, boss], label="hat"), "hat")
        tree.root.components[0].name = "=>[0:1:1:2]"  # as OCCT names an occurrence its file left unnamed
        step = self.write(tree, "hat")
        self.assertIn("=>[0:1:1:2]", step.read_text(encoding="utf-8"))
        self.assertEqual([i.path[-1] for i in document.Loaded(step).instances], ["Board", "凸台-拉伸4"])
        self.assertEqual([child.label for child in document.read_step_shape(step).children], ["Board", "凸台-拉伸4"])
        text = step.read_text(encoding="utf-8")
        for escaped in (r"\X2\51F853F0\X0\-\X2\62C94F38\X0\4", r"\\X2\\51F853F0\\X0\\-\\X2\\62C94F38\\X0\\4"):
            path = self.folder / "escaped.step"
            path.write_text(text.replace("凸台-拉伸4", escaped), encoding="utf-8")
            self.assertEqual(document.Loaded(path).instances[-1].path[-1], "凸台-拉伸4", escaped)
            self.assertEqual(document.Loaded(path).prototypes[-1].name, "凸台-拉伸4", escaped)
        self.assertEqual(document.step_name("caf\\X\\E9 \\X4\\0001F600\\X0\\"), "café 😀")


    def test_a_step_is_the_same_bytes_in_every_process_and_on_every_day(self) -> None:
        import subprocess
        import sys

        from cad._engine.export.step import WRITTEN_STAMP

        (self.folder / "kit.py").write_text(textwrap.dedent(KIT), encoding="utf-8")
        (report,) = engine_build.build(self.folder / "kit.py", ["kit"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        written = []
        # Twenty-six hours apart: the two processes' local dates always differ.
        for zone in ("Etc/GMT+12", "Etc/GMT-14"):
            out = self.folder / f"kit-{zone.replace('/', '-')}.step"
            done = subprocess.run([sys.executable, "-c", EXPORT, str(self.folder / "XBF/kit.xbf"), str(out)],
                                  env={**os.environ, "TZ": zone}, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            written.append(out)
        first, second = (path.read_bytes() for path in written)
        self.assertEqual(first, second)
        self.assertIn(f"'{WRITTEN_STAMP}'".encode(), first[:1024])
        self.assertEqual(first.count(b"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION"), 7)
        # Reordered, every presentation still styles its own shape: the xbf's looks read back.
        looks = {p.name: (p.color, p.material and p.material.name) for p in document.Loaded(written[0]).prototypes}
        built = {p.name: (p.color, p.material and p.material.name)
                 for p in document.Loaded(self.folder / "XBF/kit.xbf").prototypes}
        self.assertEqual(sorted(looks), [*(f"part{i}" for i in range(6)), "peg0"])
        self.assertEqual(looks, built)

    def test_the_presentations_are_settled_in_the_file_whatever_order_the_writer_left(self) -> None:
        # Two writes of one document whose presentations came out in either order, numbered
        # either way: the file's tail is renumbered where it stands, and what is quoted is text.
        from cad._engine.export.step import _settle

        head = ("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#1 = SHAPE_REPRESENTATION('',(#2,#3),#4);\n"
                "#2 = MANIFOLD_SOLID_BREP('a',#9);\n#3 = MANIFOLD_SOLID_BREP('b',#9);\n#4 = ( REPRESENTATION_CONTEXT\n"
                "('Context #1','3D') );\n")
        red = ["MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(\n    #{si}),#4);",
               "STYLED_ITEM('color',(#{psa}),#2);", "PRESENTATION_STYLE_ASSIGNMENT((#{rgb}));", "COLOUR_RGB('red #1',1.,0.,0.);"]
        blue = [line.replace("#2);", "#3);").replace("red #1", "blue").replace("1.,0.,0.", "0.,0.,1.") for line in red]

        def written(first: list[str], second: list[str], at: int) -> Path:
            lines = []
            for block in (first, second):
                numbers = dict(zip(("mdgpr", "si", "psa", "rgb"), range(at, at + 4)))
                lines += [f"#{numbers['mdgpr'] + offset} = " + text.format(**numbers)
                          for offset, text in enumerate(block)]
                at += 4
            path = self.folder / f"tail-{len(list(self.folder.iterdir()))}.step"
            path.write_bytes((head + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n").encode())
            return path

        one, other = written(red, blue, 5), written(blue, red, 5)
        self.assertNotEqual(one.read_bytes(), other.read_bytes())
        for path in (one, other):
            _settle(path)
        self.assertEqual(one.read_bytes(), other.read_bytes())
        text = one.read_text(encoding="ascii")
        self.assertEqual(text[:len(head)], head)
        # Red styles #2, which the shapes number first: its presentation comes first, its colour
        # follows it, and the quoted '#1' is the colour's name still.
        # Each record renumbered is on one line: the writer broke it where its old numbers fell.
        self.assertIn("#5 = MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(#6),#4);\n", text)
        self.assertIn("#6 = STYLED_ITEM('color',(#7),#2);", text)
        self.assertIn("#8 = COLOUR_RGB('red #1',1.,0.,0.);", text)
        self.assertIn("#10 = STYLED_ITEM('color',(#11),#3);", text)

    def test_a_posed_step_of_repeated_sub_assemblies_is_the_same_bytes_in_every_process(self) -> None:
        import subprocess
        import sys

        from cad._engine import mechanism

        (self.folder / "hinges.py").write_text(textwrap.dedent(HINGES), encoding="utf-8")
        (report,) = engine_build.build(self.folder / "hinges.py", ["hinges_open"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        xbf = self.folder / "XBF/hinges.xbf"
        written = []
        for seed in ("1", "2"):
            out = self.folder / f"open-{seed}.step"
            done = subprocess.run([sys.executable, "-c", EXPORT, str(self.folder / "XBF/hinges_open.xbf"), str(out)],
                                  env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            written.append(out)
        first, second = (path.read_bytes() for path in written)
        self.assertEqual(first, second)
        # Each hinge's lid stands where the sampler poses the hinges' own, read back from the file.
        structure = document.Loaded(xbf).structure()
        values, _named = mechanism.resolve(structure["kinematics"], "open")
        posed = mechanism.posed_instances(structure, values)
        read = document.Loaded(written[0])
        lids = [at for at, instance in enumerate(structure["instances"]) if instance["path"].endswith("lid")]
        found = [instance.matrix for instance in read.instances if instance.path[-1] == "lid"]
        self.assertEqual(len(lids), 3)
        self.assertEqual(len(found), 3)
        for at, matrix in zip(lids, found):
            np.testing.assert_allclose(matrix, posed[at], atol=1e-6)


def _arms():
    """One ring placed alike under two arms of other names, once more apart in each, the right
    arm's ring coloured its own way; and a body of two solids, coloured, under both arms."""
    import copy

    import build123d as bd

    ring = bd.Cylinder(5, 2) - bd.Cylinder(3, 2)
    ring.color = bd.Color(0.1, 0.7, 0.2)
    body = bd.Compound([bd.Box(4, 4, 4), bd.Pos(10, 0, 0) * bd.Box(4, 4, 4)])
    body.color = bd.Color(0.8, 0.3, 0.1)

    def arm(side: str, y: float) -> "bd.Compound":
        held = copy.copy(ring)
        held.label = f"{side}_ring"
        if side == "right":
            held.color = bd.Color(0.2, 0.2, 0.9)
        top = copy.copy(ring).moved(bd.Location((0, 0, 5)))
        top.label = f"{side}_ring_top"
        carried = copy.copy(body)
        carried.label = f"{side}_body"
        return bd.Compound(children=[held, top, carried], label=f"arm_{side}").moved(bd.Location((0, y, 0)))

    return bd.Compound(children=[arm("left", 0), arm("right", 30)], label="robot")


def _usages(doc) -> dict[tuple, dict]:
    """Each occurrence of an XCAF document by its path of component places: its name (its
    usage's, else its product's), its product's name, its usage's own colour, a part's colour
    (its label's, else the one colour its solids are given: what the XCAF reader makes of a STEP
    styling each solid) and a part's placement."""
    from nanocct.TDF import TDF_Label
    from nanocct.NCollection import NCollection_Sequence
    from nanocct.TopAbs import TopAbs_FACE
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

    def part_color(label) -> tuple | None:
        own = document._label_color(label)
        if own is not None:
            return own
        faces = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(XCAFDoc_ShapeTool.GetShape_s(label), TopAbs_FACE, faces)
        given, subs = {}, NCollection_Sequence[TDF_Label]()
        XCAFDoc_ShapeTool.GetSubShapes_s(label, subs)
        for at in range(1, subs.Length() + 1):
            held, rgba = XCAFDoc_ShapeTool.GetShape_s(subs.Value(at)), document._label_color(subs.Value(at))
            if rgba is not None and held.ShapeType() != TopAbs_FACE:
                inner = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
                TopExp.MapShapes_s(held, TopAbs_FACE, inner)
                given.update((faces.FindIndex(inner.FindKey(k)), rgba) for k in range(1, inner.Extent() + 1))
        return given[1] if len(given) == faces.Extent() and len(set(given.values())) == 1 else None

    found: dict[tuple, dict] = {}

    def visit(label, usage, location, path) -> None:
        name = (document._label_name(usage) if usage is not None else "") or document._label_name(label)
        own = document._label_color(usage) if usage is not None else None
        if XCAFDoc_ShapeTool.IsAssembly_s(label):
            found[path] = {"name": name, "product": document._label_name(label), "own": own}
            components = NCollection_Sequence[TDF_Label]()
            XCAFDoc_ShapeTool.GetComponents_s(label, components, False)
            for at in range(1, components.Length() + 1):
                component, referred = components.Value(at), TDF_Label()
                XCAFDoc_ShapeTool.GetReferredShape_s(component, referred)
                visit(referred, component, location.Multiplied(XCAFDoc_ShapeTool.GetLocation_s(component)),
                      path + (at - 1,))
            return
        shape = XCAFDoc_ShapeTool.GetShape_s(label)
        found[path] = {"name": name, "product": document._label_name(label), "own": own,
                       "color": part_color(label), "matrix": document._matrix(location.Multiplied(shape.Location()))}

    free = NCollection_Sequence[TDF_Label]()
    XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).GetFreeShapes(free)
    visit(free.Value(1), None, document._identity(), ())
    return found


class StepUsagesTest(unittest.TestCase):
    """A prototype used under two parents of other names keeps one product name and each usage
    its own NEXT_ASSEMBLY_USAGE_OCCURRENCE name, placement and instance colour; a coloured part of
    several solids keeps its colour. Read back through the engine's readers and OCCT's XCAF reader
    alone, a third party's read."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-step-usages-")).resolve()
        cls.xbf, cls.step = cls.folder / "arms.xbf", cls.folder / "arms.step"
        cls.xbf.write_bytes(document.saved_bytes(document.collect(_arms(), "robot"), "arms"))
        cls.held = document.load(cls.xbf)
        cls.placements = cls.components()
        translate(cls.xbf, None, cls.step)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def third_party(self) -> dict[tuple, dict]:
        from nanocct.IFSelect import IFSelect_RetDone
        from nanocct.STEPCAFControl import STEPCAFControl_Reader

        doc = document._new_document()
        reader = STEPCAFControl_Reader()
        reader.SetNameMode(True)
        reader.SetColorMode(True)
        self.assertEqual(reader.ReadFile(str(self.step)), IFSelect_RetDone)
        self.assertTrue(reader.Transfer(doc))
        return _usages(doc)

    def assert_colour(self, got: tuple | None, want: tuple | None, what: str) -> None:
        self.assertEqual(got is None, want is None, what)
        for one, two in zip(got or (), want or ()):
            self.assertAlmostEqual(one, two, delta=1e-5, msg=what)

    def test_each_usage_reads_back_with_its_name_placement_and_colour_through_occt_s_reader(self) -> None:
        built, read = _usages(self.held.doc), self.third_party()
        self.assertEqual(list(read), list(built))
        self.assertEqual([built[(side, 0)]["name"] for side in (0, 1)], ["left_ring", "right_ring"])
        self.assertEqual({built[(side, 0)]["product"] for side in (0, 1)}, {"left_ring"}, "one prototype")
        self.assertIsNotNone(built[(1, 0)]["own"], "the right arm's ring is coloured its own way")
        for path, want in built.items():
            got = read[path]
            self.assertEqual((got["name"], got["product"]), (want["name"], want["product"]), path)
            self.assert_colour(got["own"], want["own"], f"{path}'s usage colour")
            if "matrix" in want:
                self.assert_colour(got["color"], want["color"], f"{path}'s part colour")
                np.testing.assert_allclose(got["matrix"], want["matrix"], atol=1e-9, err_msg=str(path))
        import re

        text = self.step.read_text(encoding="ascii")
        self.assertEqual(text.count("PRODUCT('left_ring'"), 1, "one product, used four times")
        self.assertEqual(sorted(re.findall(r"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('\d+','([^']*)'", text)), sorted(
            ["arm_left", "arm_right", *(f"{side}_{part}" for side in ("left", "right")
                                        for part in ("ring", "ring_top", "body"))]), "a usage, a name")

    def test_the_engine_s_readers_read_each_usage_s_name_and_a_part_of_solids_its_colour(self) -> None:
        built, read = document.Loaded(self.xbf), document.Loaded(self.step)
        self.assertEqual([i.path for i in read.instances], [i.path for i in built.instances])
        self.assertEqual([i.path[-1] for i in read.instances],
                         ["left_ring", "left_ring_top", "left_body", "right_ring", "right_ring_top", "right_body"])
        self.assertEqual([p.name for p in read.prototypes], [p.name for p in built.prototypes])
        for mine, theirs in zip(read.prototypes, built.prototypes):
            self.assert_colour(mine.color, theirs.color, mine.name)
            self.assertEqual(mine.face_colors, {}, mine.name)
        for mine, theirs in zip(read.instances, built.instances):
            np.testing.assert_allclose(mine.matrix, theirs.matrix, atol=1e-9)
        imported = document.read_step_shape(self.step)
        leaves = {(arm.label, leaf.label): tuple(leaf.color) for arm in imported.children for leaf in arm.children}
        self.assertEqual(sorted(leaves), sorted(
            (f"arm_{side}", f"{side}_{part}") for side in ("left", "right") for part in ("ring", "ring_top", "body")))
        for (_arm, label), rgba in leaves.items():
            want = (0.2, 0.2, 0.9) if label == "right_ring" else (0.8, 0.3, 0.1) if label.endswith("body") else (
                0.1, 0.7, 0.2)
            for got, value in zip(rgba, want):
                self.assertAlmostEqual(got, value, delta=1e-3, msg=label)

    @classmethod
    def components(cls) -> list:
        """Each component of the held document with its placement, the datum it holds."""
        from nanocct.NCollection import NCollection_Sequence
        from nanocct.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

        labels, found = NCollection_Sequence[TDF_Label](), []
        XCAFDoc_DocumentTool.ShapeTool_s(cls.held.doc.Main()).GetShapes(labels)
        for at in range(1, labels.Length() + 1):
            components = NCollection_Sequence[TDF_Label]()
            XCAFDoc_ShapeTool.GetComponents_s(labels.Value(at), components, False)
            found += [(document._entry(component), XCAFDoc_ShapeTool.GetLocation_s(component))
                      for component in (components.Value(place) for place in range(1, components.Length() + 1))]
        return found

    def test_the_held_document_is_as_it_was_and_writes_the_same_bytes_again(self) -> None:
        # Each usage was placed apart from its others for the writer, and set back after: the same
        # datum on every component (a placement is told from another by its datum).
        after = self.components()
        self.assertEqual([entry for entry, _ in after], [entry for entry, _ in self.placements])
        self.assertTrue(all(mine.IsEqual(theirs) for (_, mine), (_, theirs) in zip(after, self.placements)))
        self.assertTrue(self.placements[3][1].IsEqual(self.placements[0][1]),
                        "the arms' rings are one placement to the kernel")
        again = self.folder / "again.step"
        translate(self.xbf, None, again)
        self.assertEqual(again.read_bytes(), self.step.read_bytes())


class StepBytesTest(unittest.TestCase):
    """A STEP is a function of its document: a build's, a warm worker's and a fresh process's
    from the xbf read cold are the same bytes, and a model run again to the same document keeps
    its file. Each record the file's settling renumbers is on one line, and reads as written."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-step-bytes-")).resolve()
        cls.script = cls.folder / "rows.py"
        cls.write(1)
        (report,) = engine_build.build(cls.script, ["rows"], cwd=cls.folder)
        assert report["ok"], report
        cls.step, cls.xbf = cls.folder / "rows.step", cls.folder / "XBF/rows.xbf"
        cls.built = cls.step.read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    @classmethod
    def write(cls, noop: int) -> None:
        cls.script.write_text(textwrap.dedent(ROWS.replace("{noop}", str(noop))), encoding="utf-8")
        os.utime(cls.script, ns=(time.time_ns(), time.time_ns()))

    def fresh(self, name: str) -> bytes:
        import subprocess
        import sys

        out = self.folder / name
        done = subprocess.run([sys.executable, "-c", EXPORT, str(self.xbf), str(out)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return out.read_bytes()

    def test_a_warm_worker_s_step_and_a_fresh_process_s_are_the_same_bytes(self) -> None:
        import re

        here = []
        for at in range(3):
            translate(self.xbf, None, self.folder / f"here-{at}.step")
            here.append((self.folder / f"here-{at}.step").read_bytes())
        self.assertEqual(here[0], here[1])
        self.assertEqual(here[0], here[2])
        self.assertEqual(here[0], self.fresh("fresh.step"))
        records = re.findall(rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('(\d+)'[^;]*;\n", here[0])
        self.assertEqual(records, [b"%d" % number for number in range(1, 122)])
        self.assertEqual(here[0].count(b"NEXT_ASSEMBLY_USAGE_OCCURRENCE"), 121, "every occurrence on one line")

    def test_a_build_s_step_is_its_xbf_s_read_cold_in_another_process(self) -> None:
        self.assertEqual(self.fresh("cold.step"), self.built)
        # So exporting the xbf over the build's STEP keeps the file (``cad export``: unchanged).
        stamp = self.step.stat().st_mtime_ns
        translate(self.xbf, None, self.step)
        self.assertEqual(self.step.stat().st_mtime_ns, stamp)

    def test_a_model_run_again_to_the_same_document_keeps_its_step(self) -> None:
        stamp = self.step.stat().st_mtime_ns
        try:
            self.write(2)
            (report,) = engine_build.build(self.script, ["rows"], cwd=self.folder)
        finally:
            self.write(1)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["memo"]["bodies_run"], 1, "the body ran: its document was made again")
        self.assertFalse(report["files"][str(self.step)]["written"], report["files"])
        self.assertEqual(self.step.read_bytes(), self.built)
        self.assertEqual(self.step.stat().st_mtime_ns, stamp)

    def test_records_on_one_line_read_back_with_their_solids_names_and_colours(self) -> None:
        import build123d as bd

        read, built = document.Loaded(self.step), document.Loaded(self.xbf)
        self.assertEqual([(p.name, p.color) for p in read.prototypes], [(p.name, p.color) for p in built.prototypes])
        self.assertEqual([i.path for i in read.instances], [i.path for i in built.instances])
        for mine, theirs in zip(read.instances, built.instances):
            np.testing.assert_allclose(mine.matrix, theirs.matrix, atol=1e-9)
        plate = "a plate whose name runs past the end of a line,   " * 3 + "end"
        self.assertEqual(read.instances[-1].path[-1], plate, "a name broken inside its string reads whole")
        shape = bd.import_step(self.step)
        self.assertEqual(len(shape.solids()), 109)
        labels = {leaf.label for leaf in shape.leaves}
        self.assertIn(plate, labels, "build123d reads the name whole, as it was written")
        (leaf,) = [leaf for leaf in shape.leaves if leaf.label == plate]
        for got, want in zip(tuple(leaf.color), (0.8, 0.8, 0.2, 1.0)):
            self.assertAlmostEqual(got, want, delta=1e-6)
        self.assertIn("link-" + "x" * 35, labels)


if __name__ == "__main__":
    unittest.main()
