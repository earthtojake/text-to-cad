"""What decides a document's structure's bytes (``mesh_format.structured_by``), held: fixture documents made in a folder
of their own -- a saved ``.xbf`` of an assembly with colours and materials (``fixtures/xbf9_materials.xbf``), the STEP
libcad exports of it and the ``.xbf`` libcad writes of that STEP -- read by the native library, are the structures
whose digests are recorded under the numbers that name them (``fixtures/structure_digests.json``). A structure is kept
and read by those numbers alone, whatever release or build of the library made it (a local viewer's pages, a script's
worker, the hosted service's pieces), so a change to libcad's structure of the same file's bytes that moves none of
them fails here until ``mesh_format.STRUCTURE`` is moved. The documents are made by libcad alone, never by cad's
engine, whose files record its own sources' digest (a structure holds it): only libcad moves them. Two builds of the library make the
same bytes (``packages/libcad/tools/compare.py``, which ``scripts/test/test-libcad.sh`` runs on the library and the
core built on cad's engine's OCCT).

Recorded again, for this platform, by ``python -m tests.python.packages.cad.engine.test_structure_digests --record``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cad._libcad

from cad._engine import mesh_format

DIGESTS = Path(__file__).resolve().parent / "fixtures" / "structure_digests.json"
#: Two boxes of a material and a cylinder of another, one box painted, in a nested assembly, as a release saved them.
SAVED = Path(__file__).resolve().parent / "fixtures" / "xbf9_materials.xbf"
RECORD = "python -m tests.python.packages.cad.engine.test_structure_digests --record"


def this_platform() -> str:
    return f"{sys.platform}-{platform.machine().lower()}"


def digest(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def structures() -> dict[str, dict[str, str]]:
    """Each fixture document, by its file's name: the digest of its file's bytes and of the structure the native
    library makes of them. The saved ``.xbf``, the STEP libcad exports of it, and the ``.xbf`` it writes of that STEP,
    each written in a folder of its own and read back from there."""
    folder = Path(tempfile.mkdtemp(prefix="structure-digests-")).resolve()
    try:
        shutil.copy(SAVED, folder / "materials.xbf")
        with cad._libcad.open((folder / "materials.xbf").read_bytes(), format="xbf", stem="materials") as doc:
            (folder / "materials.step").write_bytes(doc.export("step"))
        with cad._libcad.open((folder / "materials.step").read_bytes(), format="step", stem="materials") as doc:
            (folder / "stepped.xbf").write_bytes(doc.xbf())
        found: dict[str, dict[str, str]] = {}
        for path in sorted(folder.iterdir()):
            data = path.read_bytes()
            with cad._libcad.open(data, format=path.suffix[1:], stem=path.stem) as doc:
                found[path.name] = {"file": digest(data), "structure": digest(doc.structure())}
        return found
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def record() -> None:
    """This platform's digests, under the numbers that decide a structure's bytes, written down."""
    held = json.loads(DIGESTS.read_text(encoding="utf-8")) if DIGESTS.is_file() else {}
    held[this_platform()] = {"structuredBy": mesh_format.structured_by(), "documents": structures()}
    DIGESTS.write_text(json.dumps(held, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"recorded {this_platform()}'s structure digests in {DIGESTS}")


class StructureDigests(unittest.TestCase):
    def test_the_structures_are_the_bytes_the_numbers_that_name_them_were_recorded_with(self) -> None:
        self.assertEqual(cad._libcad.occt_version(), mesh_format.OCCT,
                         f"mesh_format.OCCT names the OCCT release libcad reads on: set it to "
                         f"{cad._libcad.occt_version()}, and record the digests again ({RECORD})")
        recorded = json.loads(DIGESTS.read_text(encoding="utf-8")).get(this_platform())
        if recorded is None:
            self.skipTest(f"no structure digests are recorded for {this_platform()} ({RECORD})")
        now = mesh_format.structured_by()
        self.assertEqual(recorded["structuredBy"], now,
                         f"the numbers that decide a structure's bytes are {now}, the digests were recorded under "
                         f"{recorded['structuredBy']}: record them again ({RECORD})")
        found = structures()
        self.assertEqual(sorted(found), sorted(recorded["documents"]),
                         f"the fixture documents are not the ones recorded: record the digests again ({RECORD})")
        for name, was in recorded["documents"].items():
            with self.subTest(name):
                if found[name]["structure"] == was["structure"]:
                    continue
                self.assertEqual(found[name]["file"], was["file"],
                                 f"{name}'s bytes changed (the saved fixture, or libcad's STEP or .xbf writer), and "
                                 f"its structure with them: where that is the file's change, not the structure's, "
                                 f"record the digests again ({RECORD})")
                self.fail(f"libcad makes another structure of {name}'s bytes under the same numbers {now}: move "
                          f"mesh_format.STRUCTURE, so no page or reader reads a structure kept before as its own, then "
                          f"record the digests again ({RECORD})")

    def test_each_number_that_decides_a_structure_names_another(self) -> None:
        one = mesh_format.structured_by()
        for name, value in (("STRUCTURE", mesh_format.STRUCTURE + 1), ("OCCT", "9.9.9"), ("TESSELLATION", "0.5-20")):
            with self.subTest(name), mock.patch.object(mesh_format, name, value):
                self.assertNotEqual(mesh_format.structured_by(), one)
        # Not the mesher's numbers: a structure is read on where only a mesh's bytes change.
        with mock.patch.object(mesh_format, "MESHING", mesh_format.MESHING + 1), \
                mock.patch.object(mesh_format, "VERSION", mesh_format.VERSION + 1):
            self.assertEqual(mesh_format.structured_by(), one)


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        record()
    else:
        unittest.main()
