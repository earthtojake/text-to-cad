"""Mesh to mesh in libcad's core (``cad._libcad.convert``): every pair of an STL, a 3MF and a GLB, held byte for byte
to what cad's Python wrote of the same file (``packages/libcad/bench/meshes.py``, the reference: the readers and
the document a conversion was written from before the core took it over, and cad's own STL, 3MF and GLB writers).

The fixtures are libcad's (``packages/libcad/tools/mesh_fixtures.py``): binary and ASCII STLs, a grid past the
triangles a crease is computed for, 3MFs of named, coloured, repeated, inch-sized and triangle-painted parts with display
properties and rotated components, and GLBs of named meshes in two materials, of normals and a textured material, and
of a rotated, scaled node tree with a strip and an animation. A GLB's textures and animations are carried by neither.
A file the reference refuses, the core refuses in the same words; a 3MF whose zip entries are named with backslashes
it reads as the reference does."""

from __future__ import annotations

import importlib.util
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import cad._libcad

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "packages" / "libcad" / "bench"))
import meshes as reference  # noqa: E402 - cad's Python conversion, the reference the core is held to

_SPEC = importlib.util.spec_from_file_location("mesh_fixtures", REPO / "packages" / "libcad" / "tools" / "mesh_fixtures.py")
fixtures = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fixtures)  # the fixtures, and the builders of the files refused here

KINDS = {".stl": "stl", ".3mf": "3mf", ".glb": "glb"}


class ConversionTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="mesh-conversion-")).resolve()
        cls.fixtures = fixtures.write(cls.folder / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def written(self, source: Path, to: str) -> tuple[bytes, bytes]:
        """The reference's file and the core's, of ``source`` as ``to``."""
        out = self.folder / f"{source.stem}-{source.suffix[1:]}.{to}"
        reference.convert(source, out)
        return out.read_bytes(), cad._libcad.convert(source.read_bytes(), KINDS[source.suffix], to, name=source.name)


class EveryPairIsTheReferences(ConversionTestCase):
    def test_every_fixture_as_each_other_kind_is_the_references_bytes(self) -> None:
        for source in self.fixtures:
            for to in ("stl", "3mf", "glb"):
                if to == KINDS[source.suffix]:
                    continue
                with self.subTest(source=source.name, to=to):
                    expected, got = self.written(source, to)
                    self.assertEqual(len(got), len(expected))
                    self.assertTrue(got == expected, "the core's bytes differ from the reference's")

    def test_a_glbs_texture_and_animation_are_not_carried_by_either(self) -> None:
        for source in self.fixtures:
            if source.suffix == ".glb":
                for to in ("stl", "3mf"):
                    expected, _got = self.written(source, to)
                    self.assertNotIn(b"PNG", expected)
                    self.assertNotIn(b"wave", expected)


class RefusalsAreTheReferences(ConversionTestCase):
    def refusal(self, path: Path, to: str) -> tuple[str, str]:
        try:
            reference.convert(path, self.folder / f"out.{to}")
            expected = ""
        except Exception as error:  # noqa: BLE001 - the reference's refusal, whatever its type
            expected = str(error)
        with self.assertRaises(cad._libcad.Refused) as caught:
            cad._libcad.convert(path.read_bytes(), KINDS[path.suffix], to, name=path.name)
        return expected, str(caught.exception)

    def test_each_refusal_is_said_as_the_reference_says_it(self) -> None:
        made = self.folder / "refused"
        made.mkdir(exist_ok=True)
        cases = [(self.fixtures[0], "stl"), (self.fixtures[3], "3mf"), (self.fixtures[6], "glb"),
                 (fixtures.parts_3mf(made / "cubits.3mf", "cubit"), "stl"),
                 (fixtures.package(made / "empty.3mf", fixtures.HEAD.format(unit="millimeter") + "<resources/><build/></model>"),
                  "glb")]
        short = made / "short.stl"
        short.write_bytes(b"\0" * 40)
        cases.append((short, "glb"))
        notzip = made / "notzip.3mf"
        notzip.write_bytes(b"not a zip at all")
        cases.append((notzip, "stl"))
        squeezed = made / "squeezed.glb"
        fixtures.glb_file(squeezed, {"asset": {"version": "2.0"}, "extensionsUsed": ["KHR_draco_mesh_compression"]}, b"")
        cases.append((squeezed, "stl"))
        nothing = made / "nothing.glb"
        fixtures.glb_file(nothing, {"asset": {"version": "2.0"}, "scenes": [{"nodes": []}]}, b"")
        cases.append((nothing, "stl"))
        for path, to in cases:
            with self.subTest(source=path.name, to=to):
                expected, got = self.refusal(path, to)
                self.assertEqual(got, expected)

    def test_a_zip64_end_or_entry_that_does_not_hold_is_refused_as_the_reference_refuses_it(self) -> None:
        made = self.folder / "zip64"
        made.mkdir(exist_ok=True)
        whole = fixtures.parts_3mf(made / "whole.3mf", zip64="directory").read_bytes()
        record, locator = len(whole) - 22 - 20 - 56, len(whole) - 22 - 20  # no comment: the end is the last 22 bytes
        entry = whole.rindex(b"3D/3dmodel.model") - 46  # the model's central directory entry: its name's last mention

        def changed(name: str, at: int, value: bytes) -> Path:
            path = made / name
            path.write_bytes(whole[:at] + value + whole[at + len(value):])
            return path

        cases = {
            # the record's directory offset one past where the directory is
            changed("offset.3mf", record + 48, (int.from_bytes(whole[record + 48:record + 56], "little") + 1).to_bytes(8, "little")):
                "Corrupt zip64 end of central directory record",
            changed("record.3mf", record, b"PK\x06\x00"): "Zip64 end of central directory record not found",
            changed("locator.3mf", locator + 8, (1 << 40).to_bytes(8, "little")): "Corrupt zip64 end of central directory locator",
            changed("disks.3mf", locator + 16, (2).to_bytes(4, "little")): "zipfiles that span multiple disks are not supported",
            # the model's ZIP64 field cut to its two sizes: its local header's offset is not there
            changed("field.3mf", entry + 46 + len("3D/3dmodel.model") + 2, (16).to_bytes(2, "little")):
                "Corrupt zip64 extra field. Header offset not found.",
        }
        for path, says in cases.items():
            for to in ("stl", "glb"):
                with self.subTest(source=path.name, to=to):
                    expected, got = self.refusal(path, to)
                    self.assertEqual(got, expected)
                    self.assertEqual(got, f"{path.name} is not a 3MF package: {says}")
                    self.assertNotIn("\n", got)

    def test_an_stl_cut_short_mislabelled_or_not_finite_is_refused_and_one_with_bytes_after_its_facets_is_read(self) -> None:
        # A binary STL that does not hold the facets its header counts, a GLB named .stl and an ASCII STL of nan and
        # inf are refused, by both, before anything is written; a binary STL whose header opens with "solid", with
        # bytes after its facets, is read as the whole one is.
        made = self.folder / "stls"
        made.mkdir(exist_ok=True)
        whole = fixtures.binary_stl(made / "whole.stl").read_bytes()
        cut = made / "cut.stl"
        cut.write_bytes(whole[:84 + 50 * 5 + 7])
        glb = made / "glb.stl"
        glb.write_bytes(next(path for path in self.fixtures if path.suffix == ".glb").read_bytes())
        nan = made / "nan.stl"
        nan.write_text("solid bad\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex nan 0 0\nvertex 0 inf 0\n"
                       "endloop\nendfacet\nendsolid bad\n", encoding="ascii")
        infinite = made / "infinite.stl"
        infinite.write_bytes(whole[:84 + 12] + bytes.fromhex("0000807f") + whole[84 + 16:])
        count = int.from_bytes(glb.read_bytes()[80:84], "little")
        says = {cut: "cut.stl is not a whole STL: its header counts 12 facets of 50 bytes, and 257 bytes follow it",
                glb: f"glb.stl is not a whole STL: its header counts {count} facets of 50 bytes, and "
                     f"{glb.stat().st_size - 84} bytes follow it",
                nan: "nan.stl: a vertex is not a finite number (nan)",
                infinite: "infinite.stl: a vertex is not a finite number (inf)"}
        for path, said in says.items():
            for to in ("3mf", "glb"):
                with self.subTest(source=path.name, to=to):
                    expected, got = self.refusal(path, to)
                    self.assertEqual((got, expected), (said, said))
        solid, same = made / "solid.stl", made / "same" / "solid.stl"
        solid.write_bytes(b"solid cube".ljust(80, b" ") + whole[80:] + b"\0" * 9)
        same.parent.mkdir(exist_ok=True)
        same.write_bytes(whole)  # the whole STL by the same name: what the one with bytes after it is read as
        for to in ("3mf", "glb"):
            with self.subTest(source=solid.name, to=to):
                expected, got = self.written(solid, to)
                self.assertTrue(got == expected and got == self.written(same, to)[1])


class BackslashedEntries(ConversionTestCase):
    """A package zipped by hand on Windows names its entries with backslashes (``3D\\3dmodel.model``): each is read by
    the forward-slash name it stands for, as the engine's reader reads it, and an entry named both ways by its
    forward-slash name."""

    @staticmethod
    def rezipped(path: Path, entries: list[tuple[str, bytes]]) -> Path:
        """A package of ``entries`` (each its name and bytes), each named exactly so: zipfile turns a backslash in a
        name it is given into a forward slash on Windows, but not in a ``ZipInfo``'s name set after it is made."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as package:
            for name, data in entries:
                info = zipfile.ZipInfo()
                info.filename, info.compress_type = name, zipfile.ZIP_DEFLATED
                package.writestr(info, data)
        return path

    def test_a_package_named_with_backslashes_is_read_as_its_forward_slash_twin(self) -> None:
        made = self.folder / "backslashed"
        (made / "twin").mkdir(parents=True)
        twin = fixtures.parts_3mf(made / "twin" / "parts.3mf")
        with zipfile.ZipFile(twin) as package:
            entries = [(info.filename.replace("/", "\\"), package.read(info)) for info in package.infolist()]
        backslashed = self.rezipped(made / "parts.3mf", entries)
        self.assertIn(b"3D\\3dmodel.model", backslashed.read_bytes())
        for to in ("stl", "glb"):
            with self.subTest(to=to):
                expected, got = self.written(backslashed, to)
                self.assertTrue(got == expected, "the core's bytes differ from the reference's")
                self.assertTrue(got == self.written(twin, to)[1], "the twin's bytes differ")

    def test_an_entry_named_both_ways_is_read_by_its_forward_slash_name(self) -> None:
        # The entry named with backslashes holds a model of no triangles, which the core would refuse were it read.
        # Held to the forward-slash package alone: on Windows zipfile reads both entries by one name, the later.
        made = self.folder / "both"
        (made / "twin").mkdir(parents=True)
        twin = fixtures.parts_3mf(made / "twin" / "parts.3mf")
        model = "3D/3dmodel.model"
        with zipfile.ZipFile(twin) as package:
            types, whole = package.read("[Content_Types].xml"), package.read(model)
        nothing = (fixtures.HEAD.format(unit="millimeter") + "<resources/><build/></model>").encode()
        for order in ("backslash first", "forward first"):
            with self.subTest(order=order):
                forward, backslash = (model, whole), (model.replace("/", "\\"), nothing)
                both = self.rezipped(made / order.replace(" ", "-") / "parts.3mf", [
                    ("[Content_Types].xml", types),
                    *((backslash, forward) if order == "backslash first" else (forward, backslash))])
                for to in ("stl", "glb"):
                    got = cad._libcad.convert(both.read_bytes(), "3mf", to, name=both.name)
                    self.assertTrue(got == self.written(twin, to)[1], "the core read the backslashed entry")

if __name__ == "__main__":
    unittest.main()
