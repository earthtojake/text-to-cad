"""A document held in memory for reading (`engine/render/kept.py`): a version of the file meshes only the parts whose
geometry keys are new, a file in the state held reads nothing, the parts kept on disk let a fresh holder mesh nothing
it meshed before, every still drawn from it is the same bytes as a file's still drawn in the process that asks
(`stills.draw_each`), an inspection's reads mesh nothing and measure each part once by its geometry, and a version
taken from a build's description and parts (`Kept.take`) is drawn, measured and exported as the file that build wrote,
no file read, pulling and meshing only its new parts, while the file is in the state it was taken as; a holder that
keeps its document open keeps no shape bytes of its own (`Shapes`)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.snapshot import Still
from tests.python.support.documents import kernel_bytes
from tests.python.support.render_stills import SIZE, build

TWO = """
import build123d as bd
from cad._engine import model


@model("XBF/two.xbf")
def two():
    block = bd.Box(30, 20, 10)
    block.label = "block"
    peg = bd.Pos(40, 0, 0) * bd.Cylinder(RADIUS, 20)
    peg.label = "peg"
    return bd.Compound(children=[block, peg], label="two")
"""


def claimed(source: Path, target: Path, claim: str) -> Path:
    """``source``'s document saved as ``target`` with every part's key record naming ``claim``: geometries claiming
    one key, which a reader keys alike by the claim and their own keys."""
    from nanocct.Standard import Standard_GUID
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDataStd import TDataStd_AsciiString
    from nanocct.TDF import TDF_ChildIterator

    from cad._engine import document

    doc = document.read_bytes(source.read_bytes())
    found = TDF_ChildIterator(doc.Main(), True)
    while found.More():
        if document._label_text(found.Value(), document.KEY_GUID):
            TDataStd_AsciiString.Set_s(found.Value(), Standard_GUID(document.KEY_GUID), TCollection_AsciiString(claim))
        found.Next()
    target.write_bytes(kernel_bytes(doc))
    return target


class KeptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="kept-")).resolve()
        cls.versions = []
        for radius in (6, 8):
            (cls.folder / f"r{radius}").mkdir()
            built = build(cls.folder / f"r{radius}", TWO.replace("RADIUS", str(radius)), "two")
            cls.versions.append(built)
        # The first version's two parts in the other order: the same two geometries, the peg last in one, the block in
        # the other.
        (cls.folder / "swapped").mkdir()
        cls.swapped = build(cls.folder / "swapped", TWO.replace("RADIUS", "6").replace("[block, peg]", "[peg, block]"),
                            "two")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="work-", dir=self.folder))
        patch = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.work / "cache")})
        patch.start()
        self.addCleanup(patch.stop)
        self.document = self.work / "two.xbf"

    def put(self, version: int) -> None:
        """Version ``version`` of the document written over its path, as a build writes it: another file moved over."""
        staged = self.work / "staged.xbf"
        shutil.copyfile(self.versions[version], staged)
        os.replace(staged, self.document)

    def stills(self) -> list[Still]:
        return [Still(size=SIZE), Still(display={"mode": "parts"}, size=SIZE), Still(display={"mode": "wireframe"},
                camera="top", size=SIZE), Still(size=SIZE)]

    def assertSameAsAFilesStill(self, kept, stills: list[Still]) -> None:
        from cad._engine.render.stills import draw_each

        drawn, theirs = kept.draw(stills), draw_each(self.document, stills)
        for index, ((data, report), (their_data, their_report)) in enumerate(zip(drawn, theirs)):
            with self.subTest(still=index):
                self.assertEqual(data, their_data)
                self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                                 {key: value for key, value in their_report.items() if key != "timings"})

    def kept(self, **given):
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.serve import MeshCache

        return Kept(self.document, parts=Parts(self.work / "parts"), meshes=MeshCache(), **given)

    def test_a_new_version_meshes_only_its_new_parts_and_draws_as_a_file_does(self) -> None:
        self.put(0)
        kept = self.kept()
        first = kept.update()
        self.assertEqual((first["changed"], first["parts"], first["meshed"], first["reused"]),
                         (True, 2, 2, {"memory": 0, "disk": 0}))
        self.assertTrue({"readMs", "keyMs", "meshMs", "sceneMs"} <= set(first))
        self.assertSameAsAFilesStill(kept, self.stills())
        self.put(1)
        second = kept.update()
        self.assertEqual((second["meshed"], second["reused"], second["groups"]),
                         (1, {"memory": 1, "disk": 0}, {"made": 1, "kept": 1}))
        self.assertSameAsAFilesStill(kept, self.stills())
        self.assertEqual(kept.update(), {"changed": False, "parts": 2, "meshed": 0,
                                         "reused": {"memory": 2, "disk": 0}})
        self.assertSameAsAFilesStill(kept, self.stills()[:1])

    def test_a_holder_that_keeps_its_document_open_keeps_no_shape_bytes_of_its_own(self) -> None:
        from cad._engine.ids import stamp
        from cad._engine.render.kept import Shapes
        from cad._engine.render.stills import read_shapes

        self.put(0)
        kept = self.kept(open_document=True)
        self.assertEqual(kept.update()["meshed"], 2)
        first = kept.shapes
        self.assertIsInstance(first, Shapes, "each part's bytes asked of the open document, libcad's copy")
        stat = self.document.stat()
        _structure, theirs = read_shapes(self.document, self.document.read_bytes(), "", (stamp(stat), stat.st_size))
        self.assertEqual(dict(first), theirs, "the bytes the file answers")
        self.assertEqual(next(reversed(first)), next(reversed(theirs)))
        self.assertSameAsAFilesStill(kept, self.stills()[:1])
        self.put(1)
        self.assertEqual(kept.update()["meshed"], 1)
        with self.assertRaises(KeyError):
            first[next(iter(theirs))]  # the version before, let go of with its document
        self.assertIsNone(first.get(next(iter(theirs))))
        self.assertSameAsAFilesStill(kept, self.stills()[:1])

    def test_what_a_still_allocated_is_given_back_on_its_thread_and_the_next_still_is_the_same(self) -> None:
        self.put(0)
        kept = self.kept()
        kept.update()
        kept.draw(self.stills()[:1])
        drawer = kept.drawer
        self.assertIsNotNone(drawer)
        kept.draw(self.stills()[1:2])
        self.assertIs(kept.drawer, drawer, "the stills share one drawing thread until it is idle")
        kept.idle()
        self.assertIsNone(kept.drawer)
        self.assertTrue(drawer._shutdown)
        from cad._engine.render import core

        self.assertNotIn("light", core._KEPT, "the process's light is given back too")
        self.assertSameAsAFilesStill(kept, self.stills()[:2])
        [(data, _report)] = kept.draw(self.stills()[:1], release=True)
        self.assertIsNone(kept.drawer)
        from cad._engine.render.stills import draw_each

        self.assertEqual(data, draw_each(self.document, self.stills()[:1])[0][0])

    def test_a_fresh_holder_takes_the_parts_kept_on_disk(self) -> None:
        self.put(0)
        self.kept().update()
        self.put(1)
        fresh = self.kept()
        found = fresh.update()
        self.assertEqual((found["meshed"], found["reused"]), (1, {"memory": 0, "disk": 1}))
        self.assertSameAsAFilesStill(fresh, self.stills()[:2])
        again = self.kept().update()
        self.assertEqual((again["meshed"], again["reused"]), (0, {"memory": 0, "disk": 2}))

    def test_a_part_file_not_whole_or_of_another_key_is_no_mesh(self) -> None:
        from cad._engine.render.kept import Parts

        parts = Parts(self.work / "parts")
        self.assertTrue(parts.put("a-key", b"mesh bytes", {"3": "no triangles"}))
        self.assertEqual(parts.get("a-key"), (b"mesh bytes", {"3": "no triangles"}))
        self.assertIsNone(parts.get("another-key"))
        path, other = parts.path("a-key"), parts.path("other")
        other.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, other)
        self.assertIsNone(parts.get("other"))
        path.write_bytes(path.read_bytes()[:-1])
        self.assertIsNone(parts.get("a-key"))

    def test_a_key_two_files_claim_for_other_geometries_is_each_file_its_own_mesh(self) -> None:
        # Every part of each file claims one key: libcad keys a file's parts by the claim and their own geometries,
        # one key in each file, the same in both, held with the bytes of each file's last part -- the peg's in one, the
        # block's in the other. A holder of the second file, its memory its own and its disk the first's, meshes the
        # second's own part: never the first file's mesh kept under that key.
        import hashlib

        from cad._engine.render.kept import Kept, Parts
        from cad._engine.render.stills import mesh_parts
        from cad._engine.serve import MeshCache

        found = []
        for name, source in (("a.xbf", self.versions[0]), ("b.xbf", self.swapped)):
            path = claimed(source, self.work / name, "0" * 32)
            kept = Kept(path, parts=Parts(self.work / "parts"), meshes=MeshCache())
            done = kept.update()
            (key,) = set(kept.shapes)
            self.assertNotEqual(hashlib.blake2b(kept.shapes[key], digest_size=16).hexdigest(), key, "a claimed key")
            self.assertEqual((done["meshed"], done["reused"]), (1, {"memory": 0, "disk": 0}))
            own = mesh_parts(path, {key: kept.shapes[key]})[key][0]
            self.assertEqual(list(kept.meshes.items.values()), [own], "the mesh it holds is its own part's")
            found.append((key, own))
        (first_key, first), (second_key, second) = found
        self.assertEqual(first_key, second_key, "the two files' key is one")
        self.assertNotEqual(first, second, "each file's mesh its own")

    def test_a_page_s_name_for_a_mesh_finds_the_one_kept_by_its_own_geometry_and_never_a_claimed_key_s(self) -> None:
        # What a page asks the viewer's store for (``cad._viewer.derived``): a part's mesh by its geometry key and the
        # tessellation. A part keyed by its own geometry is kept by that key, so the page reads the very mesh this
        # reader made; a key a file's claims made is kept by the key and its bytes' digest, which no page names, so a
        # page is never handed another file's geometry under it.
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.serve import MeshCache
        from cad._viewer import derived

        store = derived.Store(root=self.work / "parts")
        self.put(0)
        kept = self.kept()
        kept.update()
        self.assertEqual(len(kept.shapes), 2)
        for key in kept.shapes:
            self.assertEqual(kept.kept_by[key], key, "kept by its own geometry's key")
            self.assertEqual(store.get("mesh", f"{key}@{TESSELLATION}"), kept.made[key][0])
            self.assertIsNone(store.get("mesh", f"{key}@0.5-20"), "a mesh of another tessellation is not this one")
        path = claimed(self.versions[0], self.work / "a.xbf", "0" * 32)
        other = Kept(path, parts=Parts(self.work / "parts"), meshes=MeshCache())
        other.update()
        (key,) = set(other.shapes)
        self.assertNotEqual(other.kept_by[key], key, "a claimed key is kept with its bytes' digest")
        self.assertIsNotNone(Parts(self.work / "parts").get(other.kept_by[key]))
        self.assertIsNone(store.get("mesh", f"{key}@{TESSELLATION}"))
        self.assertIsNone(store.get("mesh", f"{other.kept_by[key]}@{TESSELLATION}"),
                          "nor by the name it is kept by here: a page names a mesh by its structure's key alone")

    def test_a_file_renamed_over_as_it_is_read_is_read_once_the_rename_is_done(self) -> None:
        # Windows refuses an open of a file for the moment a build renames the new version over it: the read answers
        # that version once the rename is done, never the refusal.
        from cad._engine import atomic_replace
        from cad._engine.ids import stamp
        from tests.python.support.refusals import refused

        self.put(0)
        kept = self.kept()
        with mock.patch.object(atomic_replace, "WINDOWS", True), refused(self.document, 2) as tried:
            self.assertEqual(kept.update()["changed"], True)
        self.assertEqual(tried, [3])
        self.assertEqual(kept.version, stamp(os.stat(self.document)))

    def test_a_file_libcad_refuses_leaves_what_is_held(self) -> None:
        from cad._engine.snapshot import SnapshotRefused

        self.put(0)
        kept = self.kept()
        kept.update()
        held = kept.version
        self.document.write_bytes(b"no document")
        with self.assertRaises(SnapshotRefused):
            kept.update()
        self.assertEqual(kept.version, held)

    def test_an_inspection_meshes_nothing_and_measures_each_part_once_by_its_geometry(self) -> None:
        # What ``cad inspect`` reads: a structure that sends no part to the mesher, and each part's facts measured
        # once by its geometry key, told as they come in -- an edit measures only the parts whose key is new.
        from cad._engine.render import stills

        self.put(0)
        kept = self.kept()
        measure = mock.Mock(side_effect=stills.measure_part)
        told: list[tuple] = []
        with mock.patch.object(stills, "measure_part", measure), mock.patch.object(stills, "mesh_parts") as meshing:
            keys = [p["key"] for p in kept.inspected()["prototypes"]]
            self.assertEqual(sorted(kept.measured(counted=lambda *said: told.append(said))), sorted(keys))
            self.assertEqual(([done for done, _total, _key in told], {key for _done, _total, key in told}),
                             ([1, 2], set(keys)))
            told.clear()
            block, peg = keys
            self.assertEqual(sorted(kept.measured([peg], counted=lambda *said: told.append(said))), [peg])
            self.assertEqual(told, [(1, 1, peg)], "every part held: the whole count at once")
            self.assertEqual(measure.call_count, 2, "each part measured once, however often it is asked")
            self.put(1)  # the next build: the peg's geometry is new, the block's is not
            now = [p["key"] for p in kept.inspected()["prototypes"]]
            self.assertEqual((now[0], sorted(kept.measured())), (block, sorted(now)))
            self.assertEqual(measure.call_count, 3, "the new peg alone")
            with self.assertRaises(KeyError):
                kept.measured([block, "nope"])
            meshing.assert_not_called()

    def test_a_version_taken_from_parts_draws_measures_and_exports_as_its_file_does(self) -> None:
        # What a document's reader is handed after a build: the document libcad opens of the build's description and
        # the parts given to it, and the state of the file that build wrote. Every read of it is the read of that file,
        # with no file read; the next version pulls and meshes its new part alone; and once the file is in another
        # state, the next look reads the file.
        import cad._libcad

        from cad._engine import build as engine_build
        from cad._engine.ids import stamp
        from cad._engine.render import stills as engine_stills
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.serve import MeshCache

        def exported(found) -> list:
            return [(data, row["kind"], row["told"]) for data, row in found[0]]

        def read(kept) -> dict:
            structure = kept.inspected()
            return {"structure": structure, "measured": kept.measured(), "summary": kept.summary(),
                    "exported": exported(kept.export(targets))}

        def described(xbf: Path) -> tuple[bytes, str | None]:
            return next((written.description[0], written.record) for written in engine_build._WRITTEN.values()
                        if written.declared is not None and Path(written.declared).resolve() == xbf.resolve())

        targets = [self.work / "out" / name for name in ("two.glb", "two.stl", "two.3mf", "two.step")]
        stills = self.stills()
        taken = Kept(self.document, parts=Parts(self.work / "taken"), meshes=MeshCache(), open_document=True)
        opened = mock.Mock(side_effect=engine_stills.open_shapes)
        for version in (0, 1):
            with self.subTest(version=version):
                self.put(version)
                theirs = self.kept(open_document=True)
                peg = theirs.inspected()["prototypes"][1]["key"]
                files = {**read(theirs), "fact": theirs.fact(peg, "face", 1),
                         "stills": engine_stills.draw_each(self.document, stills)}
                # Its parts given as its reader gives them: any bytes of each, here those the file answers.
                with cad._libcad.open(self.document.read_bytes()) as doc:
                    for prototype in json.loads(doc.structure())["prototypes"]:
                        cad._libcad.part_give(doc.shape_bytes(prototype["index"]), canonical=True)
                state = stamp(self.document.stat())
                with mock.patch.object(engine_stills, "open_shapes", opened):
                    description, closure = described(self.versions[version])
                    found = taken.take(cad._libcad.open_parts(description), state, closure)
                    self.assertEqual((found["changed"], found["pulled"]), (True, 2 - version),
                                     "the part whose key is new alone is pulled")
                    self.assertEqual((taken.version, taken.state()), (state, state))
                    done = taken.update()
                    self.assertEqual((done["parts"], done["meshed"], done["reused"]),
                                     (2, 2 - version, {"memory": version, "disk": 0}), "and meshed")
                    self.assertEqual(taken.read(), {"changed": False}, "a look at it reads nothing")
                    drawn = taken.draw(stills)
                    self.assertEqual([png for png, _report in drawn], [png for png, _report in files["stills"]])
                    for (_png, report), (_their_png, their_report) in zip(drawn, files["stills"]):
                        self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                                         {key: value for key, value in their_report.items() if key != "timings"})
                    self.assertEqual(read(taken), {key: files[key] for key in ("structure", "measured", "summary",
                                                                               "exported")})
                    self.assertEqual(taken.fact(peg, "face", 1), files["fact"], "what made it, the file's record")
                opened.assert_not_called()
        # The file in another state: what was taken stands no more, and the next look reads the file.
        self.put(0)
        with mock.patch.object(engine_stills, "open_shapes", opened):
            again = taken.read()
        self.assertEqual((again["changed"], opened.call_count), (True, 1))
        self.assertEqual(taken.version, stamp(self.document.stat()))
        self.assertEqual(taken.update()["meshed"], 0, "both of its parts' meshes held")

    def test_a_step_changed_is_meshed_whole(self) -> None:
        from cad._engine.api import export

        steps = []
        for version in (0, 1):
            step = self.work / f"two-{version}.step"
            export(self.versions[version], step, daemon=False, progress=False)
            steps.append(step)
        self.document = self.work / "two.step"
        shutil.copyfile(steps[0], self.document)
        kept = self.kept()
        self.assertEqual(kept.update()["meshed"], 2)
        self.assertSameAsAFilesStill(kept, self.stills()[:1])
        staged = self.work / "staged.step"
        shutil.copyfile(steps[1], staged)
        os.replace(staged, self.document)
        self.assertEqual(kept.update()["meshed"], 2)  # a STEP's keys are its bytes'
        self.assertSameAsAFilesStill(kept, self.stills()[:1])


if __name__ == "__main__":
    unittest.main()
