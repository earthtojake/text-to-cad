"""A document's reader (`engine/readers.py`, `engine/reading.py`): one process per document file, in the record beside
the workers, that draws a file's stills byte for byte as the asking process draws them (`stills.draw_each`), takes a
new version of the file by meshing only its new parts, is listed and asked to go as a worker is, and is retired the
least recently used first past the readers' cap; where none can be had, the asking process draws the same stills.
Idle after it read a new version of an `.xbf`, it writes the pieces a page reads of it (`engine/render/pieces.py`):
its structure and each new part's groups, by the names a page asks the viewer service's store for, as no use of it;
of a STEP it writes none."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.snapshot import Still
from tests.python.support.render_stills import SIZE, build
from tests.python.packages.cad.engine.test_render_kept import TWO, read_by_libcad


class ReadersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="readers-")).resolve()
        cls.versions = []
        for radius in (6, 8):
            (cls.folder / f"r{radius}").mkdir()
            cls.versions.append(build(cls.folder / f"r{radius}", TWO.replace("RADIUS", str(radius)), "two"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="work-", dir=self.folder))
        engine = Path(tempfile.mkdtemp(prefix="re-", dir="/tmp" if os.name != "nt" else None))
        patch = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.work / "cache"), "CAD_RUNTIME_DIR": str(engine),
                                             "CAD_STATE_DIR": str(self.work / "state"),
                                             "CAD_READER": "", "CAD_ENGINE_READERS": ""})
        patch.start()
        self.addCleanup(shutil.rmtree, engine, True)
        self.addCleanup(patch.stop)
        self.addCleanup(self.stop)
        self.document = self.work / "two.xbf"

    def stop(self) -> None:
        from cad._engine import readers, record

        readers.retire_all()
        deadline = time.monotonic() + 20
        while record.alive(kind=record.READERS) and time.monotonic() < deadline:
            time.sleep(0.05)

    def put(self, version: int, document: Path | None = None) -> None:
        document = document or self.document
        staged = document.with_name("staged.xbf")
        shutil.copyfile(self.versions[version], staged)
        os.replace(staged, document)

    def stills(self) -> list[Still]:
        return [Still(size=SIZE), Still(display={"mode": "wireframe"}, camera="top", size=SIZE)]

    def assertSameAsHere(self, drawn, document: Path | None = None) -> None:
        from cad._engine.render.stills import draw_each

        theirs = draw_each(document or self.document, self.stills())
        for index, ((data, report), (their_data, their_report)) in enumerate(zip(drawn, theirs)):
            with self.subTest(still=index):
                self.assertEqual(data, their_data)
                self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                                 {key: value for key, value in their_report.items() if key != "timings"})

    def test_a_reader_draws_as_the_asking_process_does_and_takes_a_new_version_by_its_new_parts(self) -> None:
        from cad._engine import readers

        self.put(0)
        drawn = readers.draw(self.document, self.stills())
        self.assertIsNone(readers.last_reason)
        [reader] = readers.listed()
        self.assertEqual((reader["path"], reader["parts"]), (str(self.document), 2))
        self.assertSameAsHere(drawn)
        self.put(1)
        drawn = readers.draw(self.document, self.stills())
        self.assertEqual(drawn[0][1]["timings"]["meshed"], 1, "the part whose key is new alone")
        self.assertEqual(drawn[0][1]["timings"]["reused"], {"memory": 1, "disk": 0})
        self.assertSameAsHere(drawn)
        [again] = readers.listed()
        self.assertEqual(again["pid"], reader["pid"], "the same reader")
        self.assertEqual(again["requests"], 2)

    def test_a_reader_inspects_as_the_asking_process_does_each_version_of_its_file(self) -> None:
        from cad._engine import api, readers

        def inspected() -> list:
            summary = api.inspect(self.document, query="summary", progress=False)
            ref = api.inspect(self.document, "two/peg/face 1", progress=False)
            return [summary, ref]

        def here() -> list:
            with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
                return inspected()

        pids, areas = set(), []
        for version in (0, 1):
            self.put(version)
            found = inspected()
            self.assertIsNone(readers.last_reason)
            [reader] = readers.listed()
            pids.add(reader["pid"])
            areas.append(found[1]["area"])
            self.assertEqual(found, here())
        self.assertEqual(len(pids), 1, "the one reader, across the file's versions")
        self.assertNotEqual(areas[0], areas[1], "each version's peg")

    def test_a_reader_exports_the_bytes_the_asking_process_writes_from_the_meshes_it_holds(self) -> None:
        # The asking process's export meshes every part again (libcad's exporter); the reader writes a mesh file from
        # the meshes it holds, the new parts alone meshed, and a STEP meshes nothing: the same bytes.
        from cad._engine import readers
        from cad._engine.api import occt_exports

        targets = [self.work / "two.glb", self.work / "two.stl", self.work / "two.3mf", self.work / "two.step"]
        meshed = []
        for version in (0, 1):
            self.put(version)
            theirs = occt_exports(self.document, targets)
            for _round in range(2):  # the second, the same export of the file unchanged: kept
                found = readers.export(self.document, targets)
                self.assertIsNone(readers.last_reason)
                self.assertEqual([data for data, _row in found], [data for data, _row in theirs])
                self.assertEqual([(row["kind"], row["told"]) for _data, row in found],
                                 [(row["kind"], row["told"]) for _data, row in theirs])
                self.assertNotIn("mesh", found[-1][1], "a STEP meshes nothing")
            meshed.append(found[0][1]["mesh"])
        self.assertEqual(meshed, [{"meshed": 2, "reused": {"memory": 0, "disk": 0}},
                                  {"meshed": 1, "reused": {"memory": 1, "disk": 0}}], "the new part alone")
        self.put(0)
        readers.draw(self.document, self.stills()[:1])  # a still meshes the version first
        [(_data, row)] = readers.export(self.document, targets[:1])
        self.assertEqual(row["mesh"], {"meshed": 0, "reused": {"memory": 2, "disk": 0}}, "the still's meshes")
        self.assertEqual(len(readers.listed()), 1)

    def pieced(self, document: Path) -> str:
        """The state of ``document``'s file, once its reader has seen to the pieces of the version in that state:
        awaited, as the reader writes them when idle."""
        from cad._engine import record
        from cad._engine.ids import stamp

        version = stamp(document.stat())
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            states = [seen.state for seen in record.alive(kind=record.READERS)
                      if (seen.entry.record() or {}).get("path") == str(document)]
            if states and states[0].get("pieces") == version:
                return version
            time.sleep(0.05)
        self.fail(f"the reader of {document.name} did not see to the pieces of {version}: {states}")

    def test_idle_after_it_read_a_new_version_a_reader_writes_its_structure_and_each_new_part_s_groups(self) -> None:
        from cad._engine import api, readers
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts
        from cad._viewer import derived

        store = derived.Store("ab" * 32)  # what the viewer service answers a page that asks, of this cache folder
        reader = Parts()

        def files() -> dict[Path, int]:
            return {path: path.stat().st_mtime_ns for path in reader.folder.rglob("*.part")}

        self.put(0)
        structure, groups = read_by_libcad(self.document)
        readers.draw(self.document, self.stills())  # its reader holds the document from here
        [first] = readers.listed()
        version = self.pieced(self.document)
        # By the names a page asks for them by: its structure by the file's state and stem, each part's groups by
        # its geometry key; the bytes libcad reads of it. And the meshes its still made, as before.
        self.assertEqual(store.get("structure", f"xbf:{version}:two"), structure)
        self.assertEqual({key: store.get("groups", key) for key in groups}, groups)
        self.assertEqual(len(groups), 2)
        self.assertTrue(all(store.get("mesh", f"{key}@{TESSELLATION}") for key in groups))
        had = files()
        self.assertEqual(len(had), 5, "two meshes, the structure, two parts' groups")
        # It was no use of the reader: the one request, used when that was answered.
        [now] = readers.listed()
        self.assertEqual((now["pid"], now["requests"], now["state"]), (first["pid"], 1, "idle"))

        # The next version, read by its reader: its structure in the last one's place, and the groups of the part
        # that is new alone; no piece kept before is written again.
        self.put(1)
        other, other_groups = read_by_libcad(self.document)
        (new,) = set(other_groups) - set(groups)
        api.inspect(self.document, query="summary", progress=False)  # read, nothing meshed
        self.assertIsNone(readers.last_reason)
        after = self.pieced(self.document)
        self.assertNotEqual(after, version)
        self.assertEqual(store.get("structure", f"xbf:{after}:two"), other)
        self.assertIsNone(store.get("structure", f"xbf:{version}:two"), "a document has one structure here")
        self.assertEqual(store.get("groups", new), other_groups[new])
        left = files()
        self.assertEqual(len(left), 6, "the structure in the last one's place and the new peg's groups; nothing meshed")
        self.assertEqual({path: at for path, at in left.items() if path in had},
                         {path: at for path, at in had.items() if path in left}, "no piece kept before was written again")
        [last] = readers.listed()
        self.assertEqual((last["pid"], last["requests"]), (first["pid"], 2))

    def test_a_reader_writes_no_piece_of_a_step(self) -> None:
        from cad._engine import readers
        from cad._engine.api import occt_exports
        from cad._engine.render.kept import Parts

        self.put(0)
        step = self.work / "two.step"
        [(data, _row)] = occt_exports(self.document, [step])
        step.write_bytes(data)
        readers.draw(step, self.stills()[:1])
        self.assertIsNone(readers.last_reason)
        self.pieced(step)  # seen to: nothing of it is a page's to read
        kept = sorted(Parts().folder.rglob("*.part"))
        self.assertEqual(len(kept), 2, "its two parts' meshes alone")

    def test_where_no_reader_is_had_the_asking_process_draws_the_same(self) -> None:
        from cad._engine import readers

        self.put(0)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            drawn = readers.draw(self.document, self.stills())
        self.assertEqual(readers.last_reason, "CAD_READER=0")
        self.assertEqual(readers.listed(), [])
        self.assertSameAsHere(drawn)

    def test_a_summary_is_one_request_its_reader_keeps_for_the_version_and_says_what_the_asking_process_says(
            self) -> None:
        import subprocess
        import sys

        from cad._engine import readers

        self.put(0)

        def said(*flags: str, reader: str = "") -> str:
            done = subprocess.run([sys.executable, "-m", "cad._cli", "inspect", str(self.document), *flags],
                                  env={**os.environ, "CAD_READER": reader, "CAD_UPDATE_CHECK": "0"},
                                  capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout

        for flags in ((), ("--json",)):
            with self.subTest(flags=flags):
                before = sum(each["requests"] for each in readers.listed())
                self.assertEqual(said(*flags), said(*flags, reader="0"))
                self.assertEqual(sum(each["requests"] for each in readers.listed()) - before, 1, "one request")

    def test_a_file_the_reader_refuses_is_refused_in_its_words(self) -> None:
        from cad._engine import readers
        from cad._engine.snapshot import SnapshotRefused

        self.document.write_bytes(b"no document")
        with self.assertRaises(SnapshotRefused) as refused:
            readers.draw(self.document, self.stills())
        self.assertIn("two.xbf", str(refused.exception))
        self.assertEqual(len(readers.listed()), 1, "the reader stays, for the file's next version")

    def test_past_the_cap_the_least_recently_used_reader_goes(self) -> None:
        from cad._engine import readers

        other = self.work / "other.xbf"
        self.put(0)
        self.put(1, other)
        with mock.patch.dict(os.environ, {"CAD_ENGINE_READERS": "1"}):
            readers.draw(self.document, self.stills()[:1])
            [first] = readers.listed()
            readers.draw(other, self.stills()[:1])
            deadline = time.monotonic() + 20
            while len(readers.listed()) > 1 and time.monotonic() < deadline:
                time.sleep(0.05)
        [left] = readers.listed()
        self.assertEqual(left["path"], str(other))
        self.assertNotEqual(left["pid"], first["pid"])

    def test_retired_a_reader_leaves_nothing_in_the_record(self) -> None:
        from cad._state import places
        from cad._engine import readers

        self.put(0)
        readers.draw(self.document, self.stills()[:1])
        self.assertEqual(len(readers.retire_all()), 1)
        self.stop()
        self.assertEqual(readers.listed(), [])

        def left() -> list[str]:
            return [path.name for path in places.readers_dir().iterdir() if path.is_dir()]

        deadline = time.monotonic() + 20  # its folder goes as its record does, file by file, then the lock
        while left() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(left(), [])


if __name__ == "__main__":
    unittest.main()
