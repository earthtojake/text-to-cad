"""A document of the format before (``xbf/9``, which cad 0.8.1 to 0.11 wrote) is read by the kernel as its upgrade, in
memory (``document.upgraded``): exported without its script to another ``.xbf``, a URDF, a mesh at a tolerance of its
own and a DXF, and read by a model (``xbf.read``), it is the document the same model's build writes in ``xbf/10``
today, its parts keyed by the canonical rule, and each export the bytes that build's export writes; its file is never
touched; the upgrade is recorded on it, saved by exporting it to another ``.xbf``, and read again as it is, with the
build closure it was built with. The fixtures are the bytes release 0.11.22 wrote of ``MATERIALS`` and ``PLATE``
(fixtures/README.md), which this checkout cannot write."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import textwrap
import unittest
import warnings
from pathlib import Path
from unittest import mock

import cad._libcad
from cad._engine import build as engine_build
from cad._engine import document, export, previous

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# The scripts release 0.11.22 built the fixtures of, each writing the .xbf named here (``{xbf}``).
MATERIALS = """
import build123d as bd
from bd_materials import metals, plastics

from cad import xbf


@xbf("{xbf}")
def materials():
    left = bd.Box(10, 10, 10)
    left.label, left.material = "left", metals.aluminum()
    right = bd.Pos(20, 0, 0) * bd.Box(8, 8, 8)
    right.label, right.color = "right", bd.Color(0.8, 0.2, 0.1)
    post = bd.Pos(0, 20, 0) * bd.Cylinder(3, 12)
    post.label, post.material = "post", plastics.abs_()
    inner = bd.Compound(children=[right, post], label="inner")
    return bd.Compound(children=[left, inner], label="materials")
"""

PLATE = """
import build123d as bd

from cad import xbf


@xbf("{xbf}")
def xbf9_plate():
    with bd.BuildSketch() as cut:
        bd.RectangleRounded(80, 50, 8)
        with bd.GridLocations(60, 30, 2, 2):
            bd.Circle(3, mode=bd.Mode.SUBTRACT)
    mark = bd.Pos(0, 5) * bd.Rot(0, 0, 30) * bd.Rectangle(12, 4).face()
    sheet = cut.sketch
    sheet.label, mark.label = "CUT", "ENGRAVE"
    return bd.Compound(children=[sheet, mark], label="plate")
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def drawn(structure: dict) -> dict:
    """What a document's structure says of it beside where its file is: its parts, keys among them, placements, tree."""
    return {key: structure.get(key) for key in ("name", "prototypes", "instances", "tree", "kinematics")}


class Upgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-upgrade-")).resolve()
        (cls.folder / "old").mkdir()
        (cls.folder / "new").mkdir()
        # Each model as release 0.11.22 wrote it, and as its script builds it here.
        cls.models = {}
        for fixture, script, function in (("xbf9_materials.xbf", MATERIALS, "materials"),
                                          ("xbf9_plate.xbf", PLATE, "xbf9_plate")):
            old = cls.folder / "old" / fixture
            shutil.copy(FIXTURES / fixture, old)
            source = cls.folder / "new" / f"{function}.py"
            source.write_text(textwrap.dedent(script.format(xbf=f"{function}.xbf")), encoding="utf-8")
            reports = engine_build.build(source, [function], cwd=source.parent)
            assert reports[-1]["ok"], reports
            cls.models[function] = (old, source.with_suffix(".xbf"))
        cls.digests = {old: digest(old) for old, _new in cls.models.values()}

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def exported(self, source: Path, name: str, **options) -> Path:
        target = self.folder / "out" / source.stem / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", export.ExportWarning)  # what a robot description says of its masses
            export.translate(source, None, target, **options)
        return target

    def test_an_xbf9_is_read_and_exported_without_its_script_as_its_model_builds_today(self) -> None:
        for function, exports in (("materials", (("robot.urdf", {}), ("fine.stl", {"tolerance": 0.01}))),
                                  ("xbf9_plate", (("cut.dxf", {}),))):
            old, new = self.models[function]
            with self.subTest(function):
                self.assertEqual(document.written_format(previous.scan(old)[0]), "xbf/9")
                # Every part keyed by the canonical rule, every placement and name the build's: the same document.
                self.assertEqual(json.dumps(drawn(document.Loaded(old).structure())),
                                 json.dumps(drawn(document.Loaded(new).structure())))
                for name, options in exports:
                    written, built = self.exported(old, name, **options), self.exported(new, name, **options)
                    self.assertEqual(written.read_bytes(), built.read_bytes(), name)
                    for mesh in sorted((written.parent / "meshes").glob("*")):  # a robot description's
                        self.assertEqual(mesh.read_bytes(), (built.parent / "meshes" / mesh.name).read_bytes())
                # And a model that reads it reads the same parts, in the same places.
                from cad import xbf

                def leaves(path: Path) -> list:
                    return [(leaf.label, round(leaf.area, 6), tuple(round(v, 6) for v in leaf.location.position))
                            for leaf in xbf.read(path).leaves]

                self.assertEqual(leaves(old), leaves(new))
        for old, was in self.digests.items():
            self.assertEqual(digest(old), was, f"{old.name} is never written")

    def test_the_upgrade_is_saved_by_an_export_and_read_again_as_it_is(self) -> None:
        old, new = self.models["materials"]
        up = self.exported(old, "up.xbf")
        held = document.Loaded(old)
        closure = held.closure
        # Saving the upgrade is exporting it: its file's .xbf, never written over.
        with self.assertRaisesRegex(export.ExportRefused, "^export to a different XBF path"):
            export.translate(old, None, old)
        self.assertEqual(digest(old), self.digests[old])
        # The upgrade, read again, is read as it is: in xbf/10, its keys claimed and held by either reader, with the
        # closure it was built with (which names xbf/9, so its script builds it again) and its conversion recorded.
        with mock.patch.object(document, "_upgrade", side_effect=AssertionError("upgraded again")):
            again = document.Loaded(up)
        self.assertEqual(document.written_format(again.writer), previous.FORMAT)
        self.assertEqual(again.writer, document._writer())
        self.assertEqual((again.closure, closure["engine"]["format"]), (closure, "xbf/9"))
        self.assertEqual(json.loads(document._label_text(again.doc.Main(), document.MIGRATION_GUID)),
                         {"from": "xbf/9", "to": previous.FORMAT, "writer": "cadgen.engine xbf/9 (cadgen 0.11.22)",
                          "by": document._writer()})
        with cad._libcad.open(up.read_bytes(), stem=up.stem) as read:
            keys = [prototype["key"] for prototype in json.loads(read.structure())["prototypes"]]
        self.assertEqual(keys, [prototype.key for prototype in again.prototypes])
        self.assertEqual(keys, [prototype.key for prototype in document.Loaded(new).prototypes])
        self.assertEqual(json.dumps(drawn(again.structure())), json.dumps(drawn(held.structure())))


if __name__ == "__main__":
    unittest.main()
