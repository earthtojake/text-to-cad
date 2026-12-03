"""Mesh to mesh in cad-occt's core (``cad_occt.convert``): every pair of an STL, a 3MF and a GLB, held byte for byte
to what cad's Python wrote of the same file (``packages/cad-occt/bench/meshes.py``, the reference: the readers and
the document a conversion was written from before the core took it over, and cad's own STL, 3MF and GLB writers).

The fixtures are cad-occt's (``packages/cad-occt/tools/mesh_fixtures.py``): binary and ASCII STLs, a grid past the
triangles a crease is computed for, 3MFs of named, coloured, repeated, inch-sized and triangle-painted parts with display
properties and rotated components, and GLBs of named meshes in two materials, of normals and a textured material, and
of a rotated, scaled node tree with a strip and an animation. A GLB's textures and animations are carried by neither.
A file the reference refuses, the core refuses in the same words."""

from __future__ import annotations

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import cad_occt

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "packages" / "cad-occt" / "bench"))
import meshes as reference  # noqa: E402 - cad's Python conversion, the reference the core is held to

_SPEC = importlib.util.spec_from_file_location("mesh_fixtures", REPO / "packages" / "cad-occt" / "tools" / "mesh_fixtures.py")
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
        return out.read_bytes(), cad_occt.convert(source.read_bytes(), KINDS[source.suffix], to, name=source.name)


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
        with self.assertRaises(cad_occt.Refused) as caught:
            cad_occt.convert(path.read_bytes(), KINDS[path.suffix], to, name=path.name)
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


if __name__ == "__main__":
    unittest.main()
