"""A document held in memory for reading (`engine/render/kept.py`): a version of the file meshes only the parts whose
geometry keys are new, a file in the state held reads nothing, the parts kept on disk let a fresh holder mesh nothing
it meshed before, every still drawn from it is the same bytes as a file's still drawn in the process that asks
(`stills.draw_each`), an inspection's reads mesh nothing and measure each part once by its geometry, and a document
given from memory (`Kept.take`) is drawn, measured and exported as the file its bytes are written to, no file read.
And the pieces written of a document held open for the pages that open it (`engine/render/pieces.py`): its
structure and each part's groups, the bytes libcad reads of it, by the names a page asks the viewer service's store
for, nothing meshed; a version after it costs its structure and the groups of its new parts alone; a write told to
stop leaves the rest for the next; and none is written of a file that has moved on since it was read."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.snapshot import Still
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
    from OCP.Standard import Standard_GUID
    from OCP.TCollection import TCollection_AsciiString
    from OCP.TDataStd import TDataStd_AsciiString
    from OCP.TDF import TDF_ChildIterator

    from cad._engine import document

    doc = document.read_bytes(source.read_bytes())
    found = TDF_ChildIterator(doc.Main(), True)
    while found.More():
        if document._label_text(found.Value(), document.KEY_GUID):
            TDataStd_AsciiString.Set_s(found.Value(), Standard_GUID(document.KEY_GUID), TCollection_AsciiString(claim))
        found.Next()
    target.write_bytes(document.to_bytes(doc))
    return target


def read_by_libcad(source: Path, stem: str = "two") -> tuple[bytes, dict[str, bytes]]:
    """The structure libcad reads of the ``.xbf`` at ``source``, under the name ``stem``, and each part's groups by
    its key: what a page's own module derives of it."""
    import json

    import cad._libcad

    with cad._libcad.open(source.read_bytes(), format="xbf", stem=stem) as document:
        structure = document.structure()
        return structure, {each["key"]: document.groups(each["index"]) for each in json.loads(structure)["prototypes"]}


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

        store = derived.Store("ab" * 32, root=self.work / "parts")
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

    def test_a_document_s_pieces_are_its_structure_and_each_new_part_s_groups_by_the_names_a_page_asks(self) -> None:
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.pieces import Pieces
        from cad._viewer import derived

        store = derived.Store("ab" * 32, root=self.work / "parts")  # what the viewer service answers a page
        kept = self.kept(open_document=True)  # as a file's reader holds it
        pieces = Pieces(kept)
        nothing = {"structure": False, "groups": 0, "whole": True}
        structure, groups = read_by_libcad(self.versions[0])
        self.assertEqual(len(groups), 2)

        def files() -> dict[Path, int]:
            return {path: path.stat().st_mtime_ns for path in (self.work / "parts").rglob("*.part")}

        # Nothing read, nothing is due; a version read, its pieces are, and nothing is meshed for them.
        self.assertFalse(pieces.due())
        self.assertEqual(pieces.write(), nothing)
        self.put(0)
        kept.read()
        first = kept.version
        self.assertTrue(pieces.due())
        self.assertEqual(pieces.write(), {"structure": True, "groups": 2, "whole": True})
        self.assertFalse(pieces.due())
        self.assertIsNone(kept.made, "nothing is meshed for a piece")
        self.assertEqual(store.get("structure", f"xbf:{first}:two"), structure)
        self.assertEqual({key: store.get("groups", key) for key in groups}, groups)
        self.assertEqual([store.get("mesh", f"{key}@{TESSELLATION}") for key in groups], [None, None], "no mesh is written")
        self.assertEqual({path.parent.parent.name for path in files()}, {kept.parts.reader}, "kept in the reader's own folder")
        had = files()
        self.assertEqual(len(had), 3)
        # The same version again, looked at or not: nothing is written.
        self.assertEqual(pieces.write(), nothing)
        kept.read()
        self.assertEqual(pieces.write(), nothing)
        self.assertEqual(files(), had)

        # The next version, its peg another: its structure, the last one's gone, and the peg's groups alone.
        other, other_groups = read_by_libcad(self.versions[1])
        new = set(other_groups) - set(groups)
        self.assertEqual(len(new), 1, "the block is the same part in both")
        self.put(1)
        self.assertFalse(pieces.due(), "not before it is read")
        kept.read()
        second = kept.version
        self.assertEqual(pieces.write(), {"structure": True, "groups": 1, "whole": True})
        self.assertEqual(store.get("structure", f"xbf:{second}:two"), other)
        self.assertIsNone(store.get("structure", f"xbf:{first}:two"), "a document has one structure here")
        self.assertEqual({key: store.get("groups", key) for key in other_groups}, other_groups)
        now = files()
        self.assertEqual(len(now), 4)
        self.assertEqual({path: at for path, at in now.items() if path in had},
                         {path: at for path, at in had.items() if path in now}, "no piece kept before was written again")

        # Another process (a reader started later) finds the groups kept and makes none: its structure alone.
        later = self.kept(open_document=True)
        later.read()
        self.assertEqual(Pieces(later).write(), {"structure": True, "groups": 0, "whole": True})

        # A page's own piece is read where no reader wrote one, and a reader's ahead of it.
        store.put("structure", "xbf:7-8-9:two", b"a page's")
        self.assertEqual(store.get("structure", "xbf:7-8-9:two"), b"a page's")
        store.put("structure", f"xbf:{second}:two", b"a page's")
        self.assertEqual(store.get("structure", f"xbf:{second}:two"), other)
        # And no name a page gives a mesh finds a piece of another kind.
        self.assertIsNone(store.get("mesh", f"structure/xbf:{second}:two@{TESSELLATION}"))

    def test_a_write_of_pieces_told_to_stop_leaves_the_rest_for_the_next(self) -> None:
        from cad._engine.render.pieces import Pieces
        from cad._viewer import derived

        store = derived.Store("ab" * 32, root=self.work / "parts")
        self.put(0)
        kept = self.kept(open_document=True)
        kept.read()
        pieces = Pieces(kept)
        structure, groups = read_by_libcad(self.versions[0])
        asked = []

        def after_one() -> bool:
            asked.append(len(asked))
            return len(asked) == 1

        # Asked before each part: it goes on once, sees to one part, and stops before the next.
        self.assertEqual(pieces.write(after_one), {"structure": True, "groups": 1, "whole": False})
        self.assertEqual(asked, [0, 1])
        self.assertTrue(pieces.due(), "the rest is still to write")
        self.assertEqual(store.get("structure", f"xbf:{kept.version}:two"), structure)
        self.assertEqual([key for key in groups if store.get("groups", key) is not None], [next(iter(groups))],
                         "the first part's alone")
        self.assertEqual(pieces.write(), {"structure": False, "groups": 1, "whole": True})
        self.assertFalse(pieces.due())
        self.assertEqual({key: store.get("groups", key) for key in groups}, groups)

    def test_no_piece_is_written_of_a_file_that_has_moved_on_or_a_document_not_left_open(self) -> None:
        from cad._engine.render.pieces import Pieces

        nothing = {"structure": False, "groups": 0, "whole": True}
        # The file another version since it was read: a piece named by the state read is one no page asks for.
        self.put(0)
        kept = self.kept(open_document=True)
        kept.read()
        self.put(1)
        pieces = Pieces(kept)
        self.assertTrue(pieces.due())
        self.assertEqual(pieces.write(), nothing)
        self.assertFalse(pieces.due(), "seen to: not tried again until another version is read")
        # Read as it is now, that version's are written.
        kept.read()
        self.assertEqual(pieces.write(), {"structure": True, "groups": 2, "whole": True})
        # A document closed once read (a command's own holder) has none to ask.
        closed = self.kept()
        closed.read()
        self.assertEqual(Pieces(closed).write(), nothing)
        self.assertEqual(len(list((self.work / "parts").rglob("*.part"))), 3)

    def test_a_key_a_file_s_claims_made_has_no_groups_a_page_could_ask_for(self) -> None:
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.render.pieces import Pieces
        from cad._engine.serve import MeshCache
        from cad._viewer import derived

        path = claimed(self.versions[0], self.work / "a.xbf", "0" * 32)
        store = derived.Store("ab" * 32, root=self.work / "parts")
        kept = Kept(path, parts=Parts(self.work / "parts"), meshes=MeshCache(), open_document=True)
        kept.read()
        self.assertEqual(Pieces(kept).write(), {"structure": True, "groups": 0, "whole": True})
        self.assertIsNotNone(store.get("structure", f"xbf:{kept.version}:a"))
        self.assertEqual(len(list((self.work / "parts").rglob("*.part"))), 1, "its structure alone")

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

    def test_a_document_taken_from_memory_draws_measures_and_exports_as_its_file_does(self) -> None:
        # What the process that made a document gives its holder: the bytes an ``.xbf`` holds of it, and the state
        # they are held as. Every read of it is the read of the file those bytes are written to, with no file there
        # to open; and the next one taken meshes its new part alone.
        from cad._engine.ids import stamp
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.render.stills import draw_each
        from cad._engine.serve import MeshCache

        def exported(found) -> list:
            return [(data, row["kind"], row["told"]) for data, row in found[0]]

        def read(kept) -> dict:
            structure = kept.inspected()
            return {"structure": structure, "measured": kept.measured(), "summary": kept.summary(),
                    "exported": exported(kept.export(targets))}

        targets = [self.work / "out" / name for name in ("two.glb", "two.stl", "two.3mf", "two.step")]
        stills = self.stills()
        taken = Kept(self.document, parts=Parts(self.work / "taken"), meshes=MeshCache(), open_document=True)
        files, given = [], []
        for version in (0, 1):
            self.put(version)
            given.append((self.document.read_bytes(), stamp(self.document.stat())))
            theirs = self.kept(open_document=True)
            peg = theirs.inspected()["prototypes"][1]["key"]
            files.append({**read(theirs), "fact": theirs.fact(peg, "face", 1), "peg": peg,
                          "stills": draw_each(self.document, stills)})
        os.remove(self.document)  # nothing to open: what is read from now on is what was given
        for version, (data, state) in enumerate(given):
            with self.subTest(version=version):
                self.assertEqual(taken.take(data, state)["changed"], True)
                self.assertEqual((taken.version, taken.state()), (state, state))
                found = taken.update()
                self.assertEqual((found["parts"], found["meshed"], found["reused"]),
                                 (2, 2 - version, {"memory": version, "disk": 0}), "the part whose key is new alone")
                self.assertEqual(taken.read(), {"changed": False}, "a look at it reads nothing")
                drawn = taken.draw(stills)
                self.assertEqual([png for png, _report in drawn], [png for png, _report in files[version]["stills"]])
                for (_png, report), (_their_png, their_report) in zip(drawn, files[version]["stills"]):
                    self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                                     {key: value for key, value in their_report.items() if key != "timings"})
                self.assertEqual(read(taken), {key: files[version][key] for key in ("structure", "measured",
                                                                                   "summary", "exported")})
        self.assertEqual(taken.take(*given[1]), {"changed": False, "readMs": mock.ANY}, "the bytes it holds")
        # What made an element is the file's record to say, of a document given from memory too.
        self.put(1)
        self.assertEqual(taken.fact(files[1]["peg"], "face", 1), files[1]["fact"])
        self.assertEqual(taken.version, given[1][1], "the file there again changes nothing of what was given")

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
