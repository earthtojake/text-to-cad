"""What names the folder a kept mesh is in (``stills._reader``, ``mesh_format.meshed_by``): only what decides the mesh's
bytes, so every install of cad on a computer whose library meshes the same bytes -- another release, another Python,
its files linked or copied -- keeps its meshes in one folder, and a change to any of those numbers keeps them in
another; a checkout's library built again is another reader. And the numbers hold: the core's fixture parts, meshed
by the native library, are the bytes whose digests are recorded under the numbers that name them
(``fixtures/mesh_digests.json``), so a change to the mesher's bytes that moves no number fails here until
``mesh_format.MESHING`` is moved.

Recorded again, for this platform, by ``python -m tests.python.packages.cad.engine.test_mesh_folders --record``.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cad._libcad

from cad._engine import mesh_format
from cad._engine.render import stills
from cad._engine.render.kept import Parts
from tests.python.support.paths import REPO_ROOT

DIGESTS = Path(__file__).resolve().parent / "fixtures" / "mesh_digests.json"
#: The core's fixture models whose parts are meshed: a curved, filleted solid with a cone; a plate with holes and a knob.
FIXTURES = REPO_ROOT / "packages" / "libcad" / "tools" / "fixtures"
MODELS = ("solid", "fixture")
RECORD = "python -m tests.python.packages.cad.engine.test_mesh_folders --record"


def this_platform() -> str:
    return f"{sys.platform}-{platform.machine().lower()}"


def digest(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def meshed() -> dict[str, dict[str, str]]:
    """Each fixture part, by its model and name: the digest of the canonical form of its shape bytes (what it is meshed
    from, the same bytes whatever the kernel that built it did to a last bit), and of the mesh the native library makes
    of them and the faces it left without triangles, as a part's kept file holds the two."""
    from cad._engine import build as engine_build

    folder = Path(tempfile.mkdtemp(prefix="mesh-digests-")).resolve()
    places = {name: str(folder / "cad" / place) for name, place in (
        ("CAD_RUNTIME_DIR", "runtime"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache"))}
    try:
        for script in FIXTURES.glob("*.py"):
            shutil.copy(script, folder)
        found: dict[str, dict[str, str]] = {}
        for model in MODELS:
            with mock.patch.dict(os.environ, {**places, "CAD_UPDATE_CHECK": "0"}):
                reports = engine_build.build(folder / f"{model}.py", None, cwd=folder)
            assert all(report["ok"] for report in reports), reports
            document = folder / f"{model}.xbf"
            with cad._libcad.open(document.read_bytes(), format="xbf", stem=model) as doc:
                parts = {f"{model}/{part['name']}": cad._libcad.canonical(doc.shape_bytes(part["index"]))
                         for part in json.loads(doc.structure())["prototypes"]}
            for name, (mesh, unmeshed) in stills.mesh_parts(document, parts).items():
                said = json.dumps(unmeshed, sort_keys=True).encode("utf-8")
                found[name] = {"shape": digest(parts[name]), "mesh": digest(mesh + b"\0" + said)}
        return found
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def record() -> None:
    """This platform's digests, under the numbers that name the folder its meshes are kept in, written down."""
    held = json.loads(DIGESTS.read_text(encoding="utf-8")) if DIGESTS.is_file() else {}
    held[this_platform()] = {"meshedBy": mesh_format.meshed_by("native"), "parts": meshed()}
    DIGESTS.write_text(json.dumps(held, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"recorded {this_platform()}'s mesh digests in {DIGESTS}")


class Folders(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="mesh-folders-")).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)

    def library(self, name: str, when: int) -> Path:
        """A library file of its own, its time ``when``: the one an install linked, or one it copied."""
        path = self.work / name / "libcad.so"
        path.parent.mkdir()
        path.write_bytes(b"\x7fELF the same library")
        os.utime(path, ns=(when, when))
        return path

    def named(self, sources: str | None, library: Path) -> str:
        """The folder a process of an install keeps its meshes in, its wheel's sources' digest ``sources`` (None: a
        checkout) and its library ``library``."""
        with mock.patch.object(cad._libcad, "SOURCES", sources), \
                mock.patch.object(cad._libcad, "library", return_value=library):
            return Parts(self.work / "parts").reader

    def test_every_install_that_meshes_the_same_bytes_keeps_its_meshes_in_one_folder(self) -> None:
        linked, copied = self.library("linked", 10**18), self.library("copied", 2 * 10**18)
        one = self.named("a" * 64, linked)
        # Another release (the core's sources moved, the mesher did not), its library copied rather than linked.
        self.assertEqual(self.named("b" * 64, copied), one)
        # Each number that decides a mesh's bytes names another folder.
        for name, value in (("MESHING", mesh_format.MESHING + 1), ("VERSION", mesh_format.VERSION + 1),
                            ("OCCT", "9.9.9"), ("TESSELLATION", "0.5-20")):
            with self.subTest(name), mock.patch.object(mesh_format, name, value):
                self.assertNotEqual(self.named("a" * 64, linked), one)
        # A checkout carries no sources' digest: its library built again (another time) is another reader.
        self.assertNotEqual(self.named(None, linked), self.named(None, copied))
        self.assertNotEqual(self.named(None, linked), one)

    def test_the_native_meshes_are_the_bytes_the_numbers_that_name_their_folder_were_recorded_with(self) -> None:
        self.assertEqual(cad._libcad.occt_version(), mesh_format.OCCT,
                         "mesh_format.OCCT names the OCCT release libcad meshes on, which names the folders its meshes "
                         f"are kept in: set it to {cad._libcad.occt_version()}, and record the digests again ({RECORD})")
        recorded = json.loads(DIGESTS.read_text(encoding="utf-8")).get(this_platform())
        if recorded is None:
            self.skipTest(f"no mesh digests are recorded for {this_platform()} ({RECORD})")
        now = mesh_format.meshed_by("native")
        self.assertEqual(recorded["meshedBy"], now,
                         f"the numbers that name the native meshes' folder are {now}, the digests were recorded under "
                         f"{recorded['meshedBy']}: record them again ({RECORD})")
        found = meshed()
        self.assertEqual(sorted(found), sorted(recorded["parts"]),
                         f"the fixture parts are not the ones recorded: record the digests again ({RECORD})")
        for name, was in recorded["parts"].items():
            with self.subTest(name):
                self.assertEqual(found[name]["shape"], was["shape"],
                                 f"{name}'s shape bytes changed (the fixture or the kernel that builds it, not the "
                                 f"mesher): record the digests again ({RECORD})")
                self.assertEqual(found[name]["mesh"], was["mesh"],
                                 f"libcad's native mesher makes other bytes of {name}'s shape bytes under the same "
                                 f"numbers {now}: move mesh_format.MESHING, so no install reads back a mesh the mesher "
                                 f"before kept, then record the digests again ({RECORD})")


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        record()
    else:
        unittest.main()
