"""A document of the format before (``xbf/9``, which cad 0.8.1 to 0.11 wrote) is read by the kernel as its upgrade
(``document.upgraded``), which its first read writes over its file (``document.opened``): exported without its script
to another ``.xbf``, a URDF, a mesh at a tolerance of its own and a DXF, and read by a model (``xbf.read``), it is the
document the same model's build writes in ``xbf/10`` today, its parts keyed by the canonical rule, and each export the
bytes that build's export writes. The file rewritten holds this engine's writer record, the build closure it was built
with and the conversion recorded, and its next read converts nothing; a file that cannot be written (read-only,
changed since it was read, bytes read without a file) is left as it is and upgraded in memory. The fixtures are the
bytes release 0.11.22 wrote of ``MATERIALS`` and ``PLATE`` (fixtures/README.md), which this checkout cannot write:
each test reads a copy of them in a folder of its own, and the tracked files are never written."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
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


# Each model's fixture, as release 0.11.22 wrote it.
FIXTURE = {"materials": "xbf9_materials.xbf", "xbf9_plate": "xbf9_plate.xbf"}


class Upgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-upgrade-")).resolve()
        (cls.folder / "new").mkdir()
        # The tracked fixtures' bytes, which no test writes: each reads a copy of its own (``copied``).
        cls.tracked = {name: digest(FIXTURES / name) for name in FIXTURE.values()}
        # Each model as its script builds it here.
        cls.built = {}
        for function, script in (("materials", MATERIALS), ("xbf9_plate", PLATE)):
            source = cls.folder / "new" / f"{function}.py"
            source.write_text(textwrap.dedent(script.format(xbf=f"{function}.xbf")), encoding="utf-8")
            reports = engine_build.build(source, [function], cwd=source.parent)
            assert reports[-1]["ok"], reports
            cls.built[function] = source.with_suffix(".xbf")
        cls.copies = 0

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def tearDown(self) -> None:
        for name, was in self.tracked.items():
            self.assertEqual(digest(FIXTURES / name), was, f"the tracked {name} is never written")

    def copied(self, function: str) -> Path:
        """A copy of ``function``'s fixture, in a folder of its own: the file a test's reads convert."""
        type(self).copies += 1
        folder = self.folder / f"old{self.copies}"
        folder.mkdir()
        old = folder / FIXTURE[function]
        shutil.copy(FIXTURES / FIXTURE[function], old)
        return old

    def read(self, path: Path) -> tuple[document.Loaded, str]:
        """``path`` read by the kernel, and what the read said on standard error."""
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            loaded = document.Loaded(path)
        return loaded, said.getvalue()

    def exported(self, source: Path, name: str, **options) -> Path:
        target = source.parent / "out" / source.stem / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", export.ExportWarning)  # what a robot description says of its masses
            export.translate(source, None, target, **options)
        return target

    def test_an_xbf9_is_read_and_exported_without_its_script_as_its_model_builds_today(self) -> None:
        for function, exports in (("materials", (("robot.urdf", {}), ("fine.stl", {"tolerance": 0.01}))),
                                  ("xbf9_plate", (("cut.dxf", {}),))):
            old, new = self.copied(function), self.built[function]
            with self.subTest(function):
                self.assertEqual(document.written_format(previous.scan(old)[0]), "xbf/9")
                # Every part keyed by the canonical rule, every placement and name the build's: the same document.
                # The first read converts it, and writes it over its file: every export after reads that file.
                loaded, said = self.read(old)
                self.assertEqual(json.dumps(drawn(loaded.structure())),
                                 json.dumps(drawn(document.Loaded(new).structure())))
                self.assertEqual(said, f"cad: converted {old.name} from xbf/9 to xbf/10 in place\n")
                self.assertEqual(document.written_format(previous.scan(old)[0]), previous.FORMAT)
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
                # And so does a model's read of a copy of it not read before, which converts it.
                fresh = self.copied(function)
                said = io.StringIO()
                with contextlib.redirect_stderr(said):
                    self.assertEqual(leaves(fresh), leaves(new))
                self.assertEqual(said.getvalue(), f"cad: converted {fresh.name} from xbf/9 to xbf/10 in place\n")
                self.assertEqual(document.written_format(previous.scan(fresh)[0]), previous.FORMAT)
        for name, was in self.tracked.items():
            self.assertEqual(digest(FIXTURES / name), was, f"the tracked {name} is never written")

    def test_the_upgrade_is_saved_by_an_export_and_read_again_as_it_is(self) -> None:
        old, new = self.copied("materials"), self.built["materials"]
        with contextlib.redirect_stderr(io.StringIO()):  # its read converts it, and says so
            up = self.exported(old, "up.xbf")
        held = document.Loaded(old)
        closure = held.closure
        # Its upgrade is saved by exporting it as well as by its read: an export to its own .xbf is refused, and the
        # file is the one its read wrote.
        was = digest(old)
        with self.assertRaisesRegex(export.ExportRefused, "^export to a different XBF path"):
            export.translate(old, None, old)
        self.assertEqual(digest(old), was)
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

    def test_the_first_read_writes_the_upgrade_over_its_file_and_the_next_converts_nothing(self) -> None:
        old, new = self.copied("materials"), self.built["materials"]
        closure = previous.scan(old)[1]
        os.chmod(old, 0o640)
        before = old.stat()
        loaded, said = self.read(old)
        self.assertEqual(said, "cad: converted xbf9_materials.xbf from xbf/9 to xbf/10 in place\n")
        # The file is the upgrade, written whole in place: this engine's writer record, the build closure it was built
        # with (which names xbf/9, so its script builds it once again), the conversion recorded; its mode kept.
        from cad._engine.ids import stamp

        now = old.stat()
        self.assertEqual(loaded.converted, (stamp(before), before.st_size))
        self.assertEqual(loaded.version, (stamp(now), now.st_size))
        self.assertEqual(stat.S_IMODE(now.st_mode), 0o640)
        self.assertEqual(previous.scan(old), (document._writer(), closure))
        self.assertEqual(json.loads(closure)["engine"]["format"], "xbf/9")
        self.assertEqual(sorted(path.name for path in old.parent.iterdir()), [old.name], "no staging left beside it")
        # Read again, it converts nothing and says nothing: a plain xbf/10, the same document.
        with mock.patch.object(document, "_upgrade", side_effect=AssertionError("converted again")):
            again, said = self.read(old)
        self.assertEqual(said, "")
        self.assertIsNone(again.converted)
        self.assertEqual(document.written_format(again.writer), previous.FORMAT)
        self.assertEqual(json.loads(document._label_text(again.doc.Main(), document.MIGRATION_GUID)),
                         {"from": "xbf/9", "to": previous.FORMAT, "writer": "cadgen.engine xbf/9 (cadgen 0.11.22)",
                          "by": document._writer()})
        self.assertEqual(again.closure, json.loads(closure))
        self.assertEqual(json.dumps(drawn(again.structure())), json.dumps(drawn(document.Loaded(new).structure())))
        self.assertEqual(json.dumps(drawn(again.structure())), json.dumps(drawn(loaded.structure())))
        with cad._libcad.open(old.read_bytes(), stem=old.stem) as read:
            keys = [prototype["key"] for prototype in json.loads(read.structure())["prototypes"]]
        self.assertEqual(keys, [prototype.key for prototype in again.prototypes])

    def test_a_page_s_export_of_the_revision_it_showed_holds_through_its_conversion(self) -> None:
        from cad._engine.export.viewer import check
        from cad._engine.ids import stamp

        old = self.copied("materials")
        shown = stamp(old.stat())  # the revision a page showed: the file in xbf/9
        with contextlib.redirect_stderr(io.StringIO()):
            source = export.Source.read(old)  # its read converts it
        self.assertEqual(document.written_format(previous.scan(old)[0]), previous.FORMAT)
        check(source, {"version": shown})
        check(source, {"version": stamp(old.stat())})  # and the revision a page shows once it reads the file again
        old.write_bytes(old.read_bytes())  # a write after: neither revision is the file
        for version in (shown, source.loaded.version[0]):
            with self.assertRaisesRegex(export.ExportRefused, "^The source changed"):
                check(source, {"version": version})

    def test_a_file_that_cannot_be_written_is_left_as_it_is_and_read_converted_on_each_read(self) -> None:
        new = self.built["materials"]
        want = json.dumps(drawn(document.Loaded(new).structure()))
        # Read-only: read, converted in memory, on each read.
        old = self.copied("materials")
        was = digest(old)
        os.chmod(old, 0o444)
        try:
            for _read in range(2):
                with mock.patch.object(document, "_upgrade", wraps=document._upgrade) as upgrade:
                    loaded, said = self.read(old)
                self.assertEqual(upgrade.call_count, 1)
                self.assertEqual((said, loaded.converted), ("", None))
                self.assertEqual(json.dumps(drawn(loaded.structure())), want)
                self.assertEqual(digest(old), was)
                self.assertEqual(stat.S_IMODE(old.stat().st_mode), 0o444)
        finally:
            os.chmod(old, 0o644)
        # Its bytes read without its file (a document handed over as bytes): no file is there to write.
        source = engine_build.held_source(old.read_bytes(), "xbf9_materials")
        self.assertEqual(json.dumps(drawn(source.structure)), want)
        self.assertEqual(digest(old), was)
        self.assertEqual(sorted(path.name for path in old.parent.iterdir()), [old.name])

    def test_a_file_changed_between_its_read_and_its_write_is_not_written_over(self) -> None:
        old = self.copied("materials")
        changed = (FIXTURES / FIXTURE["xbf9_plate"]).read_bytes()
        upgrade = document._upgrade

        def meanwhile(*args):  # another program writes the file while its upgrade is made
            done = upgrade(*args)
            old.write_bytes(changed)
            return done

        with mock.patch.object(document, "_upgrade", side_effect=meanwhile):
            loaded, said = self.read(old)
        self.assertEqual((said, loaded.converted), ("", None))
        self.assertEqual(old.read_bytes(), changed, "what was written meanwhile is kept")
        self.assertEqual(sorted(path.name for path in old.parent.iterdir()), [old.name])
        self.assertEqual(json.dumps(drawn(loaded.structure())),
                         json.dumps(drawn(document.Loaded(self.built["materials"]).structure())))


if __name__ == "__main__":
    unittest.main()
