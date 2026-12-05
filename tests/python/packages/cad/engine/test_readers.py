"""A document's reader (`engine/readers.py`, `engine/reading.py`): one process per document file, in the record beside
the workers, that draws a file's stills byte for byte as the asking process draws them (`stills.draw_each`), takes a
new version of the file by meshing only its new parts, is listed and asked to go as a worker is, and is retired the
least recently used first past the readers' cap; where none can be had, the asking process draws the same stills. A
version handed at its door (``lacking``, ``parts``, ``take``) is taken as the file's, its unchanged parts given from
what it held, refused where it is not the file's or a part is not of its key, forgotten where its connection ends
first, and waited for by a read asked meanwhile where it lacks no more than half its parts, or where a live
script's worker says it hands it that reader, until it is handed, the worker no longer says so or is gone, or said so
too long ago with nothing of it come; and taken only between two reads, refused ``busy`` where a read runs on."""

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
from tests.python.packages.cad.engine.test_render_kept import TWO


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

    @unittest.skipIf(os.name == "nt", "no signal stops a process on Windows")
    def test_a_reader_that_stops_answering_is_given_up_once_said_by_status_and_ended_by_cad_stop(self) -> None:
        import signal

        from cad._cli.engine_verbs import NOT_ANSWERING, _not_answering
        from cad._engine import readers, workers

        self.put(0)
        readers.draw(self.document, self.stills()[:1])
        [stuck] = readers.listed()
        self.assertEqual(stuck[workers.MARK], workers.started(stuck["pid"]), "its record says when its process started")
        os.kill(stuck["pid"], signal.SIGSTOP)
        self.addCleanup(lambda: workers.running(stuck["pid"]) and os.kill(stuck["pid"], signal.SIGKILL))
        rows = readers.listed()
        _not_answering([], rows)
        self.assertEqual([row["state"] for row in rows], [NOT_ANSWERING], "never idle")
        # The next read waits for its greeting once, ends it, and is answered by a fresh one; the read after, at once.
        drawn = readers.draw(self.document, self.stills()[:1])
        self.assertIsNone(readers.last_reason)
        self.assertEqual(len(drawn), 1)
        self.assertFalse(workers.running(stuck["pid"]), "the reader that did not answer ended")
        [fresh] = readers.listed()
        self.assertNotEqual(fresh["pid"], stuck["pid"])
        began = time.monotonic()
        readers.draw(self.document, self.stills()[:1])
        self.assertLess(time.monotonic() - began, workers.GREETING_SECONDS, "no wait for a greeting again")
        # cad stop ends one that does not answer, and says so.
        os.kill(fresh["pid"], signal.SIGSTOP)
        self.addCleanup(lambda: workers.running(fresh["pid"]) and os.kill(fresh["pid"], signal.SIGKILL))
        [row] = readers.stop_all(grace=0.5)
        self.assertEqual((row["pid"], row["answered"], row["ended"], row["left"]), (fresh["pid"], False, "terminated",
                                                                                     False), row)
        self.assertFalse(workers.running(fresh["pid"]))
        self.assertEqual(readers.listed(), [])

    # --- a version handed at the door ----------------------------------------------------------------------------

    def handing(self, version: int) -> tuple[bytes, str | None, dict[str, bytes]]:
        """Version ``version`` as a build's worker hands it: the description libcad saved the build's file of, its
        build closure, and any bytes of each of its parts (here those its file answers), by key."""
        import json

        import cad._libcad

        from cad._engine import build as engine_build

        written = next(each for each in engine_build._WRITTEN.values()
                       if each.declared is not None and Path(each.declared).resolve() == self.versions[version].resolve())
        with cad._libcad.open(self.versions[version].read_bytes()) as doc:
            parts = {p["key"]: doc.shape_bytes(p["index"]) for p in json.loads(doc.structure())["prototypes"]}
        return written.description[0], written.record, parts

    def handed(self, version: int, reader, *, take: bool = True, lacking: list | None = None) -> dict:
        """Version ``version``, put over the document, handed to ``reader`` as a build's worker hands it: ``lacking``
        asked, then (``take``) the parts it lacks and the description sent. The answers."""
        from cad._engine.ids import stamp

        self.put(version)
        description, closure, parts = self.handing(version)
        state = stamp(self.document.stat())
        asked, _ = reader.request({"op": "lacking", "version": state, "rule": "canonical", "keys": lacking or list(parts)})
        found = {"lacking": asked, "version": state}
        if take and "done" in asked and not asked["done"].get("holds"):
            sent = [(key, parts[key]) for key in asked["done"]["lacking"]]
            found["take"], _ = reader.request(
                {"op": "take", "version": state, "closure": closure, "description": len(description),
                 "parts": [[key, len(data)] for key, data in sent]},
                payload=description + b"".join(data for _key, data in sent))
        return found

    def reader_state(self) -> dict:
        from cad._engine import readers, record

        [reader] = readers.listed()
        return record.entry(reader["key"], record.READERS).state() or {}

    def test_a_version_handed_at_its_door_is_taken_and_read_from_with_no_file_read(self) -> None:
        from cad._engine import api, readers

        def here() -> list:
            with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
                return [api.inspect(self.document, query="summary", progress=False),
                        api.inspect(self.document, "two/peg/face 1", progress=False)]

        self.put(0)
        api.inspect(self.document, query="summary", progress=False)
        self.assertEqual((self.reader_state()["filesRead"], self.reader_state()["held"]), (1, "file"))
        reader = readers.reach(self.document, start=False)
        self.addCleanup(reader.close)
        found = self.handed(1, reader)
        _description, _closure, parts = self.handing(1)
        [peg] = [key for key in parts if key in found["lacking"]["done"]["lacking"]]
        self.assertEqual(found["lacking"]["done"]["lacking"], [peg], "the part that changed alone")
        self.assertEqual(found["take"]["done"]["taken"], True, found["take"])
        self.assertEqual(found["take"]["done"]["given"], 1)
        drawn = readers.draw(self.document, self.stills())
        self.assertSameAsHere(drawn)
        self.assertEqual(drawn[0][1]["timings"]["meshed"] + drawn[0][1]["timings"]["reused"]["memory"], 2)
        self.assertEqual([api.inspect(self.document, query="summary", progress=False),
                          api.inspect(self.document, "two/peg/face 1", progress=False)], here())
        state = self.reader_state()
        self.assertEqual((state["filesRead"], state["held"], state["taken"], state["given"], state["version"]),
                         (1, "parts", 1, 1, found["version"]), "no file read since the first")
        again, _ = reader.request({"op": "lacking", "version": found["version"], "rule": "canonical",
                                   "keys": list(parts)})
        self.assertEqual(again, {"done": {"holds": True}})

    def test_a_version_taken_is_given_back_to_the_system_once_the_reader_is_idle_as_a_read_is(self) -> None:
        from cad._engine import api, readers

        from tests.python.packages.cad.engine.test_worker_channel import awaited

        self.put(0)
        api.inspect(self.document, query="summary", progress=False)
        awaited(lambda: self.reader_state()["released"], 30.0, "what the read allocated, given back")
        reader = readers.reach(self.document, start=False)
        self.addCleanup(reader.close)
        found = self.handed(1, reader)
        self.assertTrue(found["take"]["done"]["taken"], found)
        self.assertEqual((self.reader_state()["taken"], self.reader_state()["released"]), (1, False),
                         "what the version before held, to give back")
        awaited(lambda: self.reader_state()["released"], 30.0, "given back once idle")

    def test_a_version_not_the_file_s_or_a_part_of_another_key_is_refused_and_a_read_is_the_file_s(self) -> None:
        from cad._engine import api, readers

        self.put(0)
        readers.draw(self.document, self.stills()[:1])
        reader = readers.reach(self.document, start=False)
        self.addCleanup(reader.close)
        stale, _ = reader.request({"op": "lacking", "version": "0-0-0-0", "rule": "canonical", "keys": []})
        self.assertEqual(stale["code"], "stale")
        _description, _closure, parts = self.handing(1)
        found = self.handed(1, reader, take=False)
        block, peg = sorted(parts, key=lambda key: key in found["lacking"]["done"]["lacking"])
        wrong, _ = reader.request({"op": "parts", "version": found["version"], "parts": [[peg, len(parts[block])]]},
                                  payload=parts[block])
        self.assertEqual(wrong["code"], "key")
        # Handed again, then the file replaced before the take: the take is refused, and the read is of the file.
        found = self.handed(1, reader, take=False)
        description, closure, _parts = self.handing(1)
        self.put(0)
        refused, _ = reader.request({"op": "take", "version": found["version"], "closure": closure,
                                     "description": len(description), "parts": [[peg, len(parts[peg])]]},
                                    payload=description + parts[peg])
        self.assertEqual(refused["code"], "stale")
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            theirs = api.inspect(self.document, query="summary", progress=False)
        self.assertEqual(api.inspect(self.document, query="summary", progress=False), theirs)
        self.assertEqual(self.reader_state()["taken"], 0)

    def test_a_hand_off_whose_connection_ends_before_its_take_leaves_the_version_held(self) -> None:
        from cad._engine import api, readers

        self.put(0)
        api.inspect(self.document, query="summary", progress=False)
        held = self.reader_state()["version"]
        reader = readers.reach(self.document, start=False)
        self.handed(1, reader, take=False)
        reader.close()
        self.assertEqual(self.reader_state()["version"], held)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            theirs = api.inspect(self.document, query="summary", progress=False)
        self.assertEqual(api.inspect(self.document, query="summary", progress=False), theirs)
        self.assertEqual((self.reader_state()["filesRead"], self.reader_state()["taken"]), (2, 0), "the file read")

    def test_a_read_asked_while_a_version_is_handed_waits_for_it_unless_it_lacks_more_than_half(self) -> None:
        import threading

        from cad._engine import api, readers

        from tests.python.packages.cad.engine.test_worker_channel import awaited

        self.put(0)
        api.inspect(self.document, query="summary", progress=False)
        reader = readers.reach(self.document, start=False)
        self.addCleanup(reader.close)
        found = self.handed(1, reader, take=False)
        self.assertEqual(len(found["lacking"]["done"]["lacking"]), 1, "one of two parts: it waits")
        read: dict = {}
        asking = threading.Thread(target=lambda: read.update(summary=api.inspect(self.document, query="summary",
                                                                                   progress=False)))
        asking.start()
        self.addCleanup(asking.join, 60)
        awaited(lambda: self.reader_state()["state"] == "awaiting", 30.0, "the read waiting for the version handed")
        description, closure, parts = self.handing(1)
        [peg] = found["lacking"]["done"]["lacking"]
        taken, _ = reader.request({"op": "take", "version": found["version"], "closure": closure,
                                   "description": len(description), "parts": [[peg, len(parts[peg])]]},
                                  payload=description + parts[peg])
        self.assertTrue(taken["done"]["taken"], taken)
        asking.join(60)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            theirs = api.inspect(self.document, query="summary", progress=False)
        self.assertEqual(read["summary"], theirs)
        self.assertEqual((self.reader_state()["filesRead"], self.reader_state()["taken"]), (1, 1),
                         "answered of the version handed, no file read")
        # A version that lacks more than half its parts holds no read up: the read reads the file.
        self.handed(0, reader, take=False, lacking=list(parts) + ["0" * 32, "1" * 32])
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            theirs = api.inspect(self.document, query="summary", progress=False)
        self.assertEqual(api.inspect(self.document, query="summary", progress=False), theirs)
        self.assertEqual(self.reader_state()["filesRead"], 2, "the file read, the hand-off not awaited")

    def test_a_read_waits_for_the_version_a_live_worker_says_it_hands_until_handed_withdrawn_or_the_worker_goes(
            self) -> None:
        import threading

        from cad._engine import api, readers, reading, record
        from cad._engine.ids import stamp

        from tests.python.packages.cad.engine.test_worker_channel import awaited

        self.put(0)
        api.inspect(self.document, query="summary", progress=False)
        [key] = [found["key"] for found in readers.listed()]
        # A script's worker, as the record shows one: its lock held, its state saying what it hands, and to whom.
        worker = record.claim("handing-worker")
        self.addCleanup(lambda: worker is not None and worker.let_go())
        worker.write(record.RECORD, {"pid": os.getpid()})

        def says(version: str | None, reader: str = key, since: float | None = None) -> None:
            worker.write(record.STATE, {"state": "idle", "handing": {} if version is None else {
                str(self.document): {"version": version, "reader": reader,
                                     "since": time.time() if since is None else since}}})

        def asked() -> tuple[threading.Thread, dict]:
            read: dict = {}
            asking = threading.Thread(target=lambda: read.update(summary=api.inspect(self.document, query="summary",
                                                                                       progress=False)))
            asking.start()
            self.addCleanup(asking.join, 60)
            return asking, read

        def here() -> dict:
            with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
                return api.inspect(self.document, query="summary", progress=False)

        # Said a moment ago, before any frame of the hand-off came: the read waits for the hand-off to begin.
        self.put(1)
        says(stamp(self.document.stat()))
        asking, read = asked()
        awaited(lambda: self.reader_state()["state"] == "awaiting", 30.0, "the read waiting for the version said")
        reader = readers.reach(self.document, start=False)
        self.addCleanup(reader.close)
        description, closure, parts = self.handing(1)
        version = stamp(self.document.stat())
        lacking, _ = reader.request({"op": "lacking", "version": version, "rule": "canonical", "keys": list(parts)})
        sent = [(part, parts[part]) for part in lacking["done"]["lacking"]]
        taken, _ = reader.request({"op": "take", "version": version, "closure": closure,
                                   "description": len(description), "parts": [[part, len(data)] for part, data in sent]},
                                  payload=description + b"".join(data for _part, data in sent))
        self.assertTrue(taken["done"]["taken"], taken)
        asking.join(60)
        self.assertEqual(read["summary"], here())
        self.assertEqual((self.reader_state()["filesRead"], self.reader_state()["taken"]), (1, 1),
                         "answered of the version handed, no file read")
        # Said of another reader (another installation's): no read here waits for it.
        self.put(0)
        says(stamp(self.document.stat()), "0" * 16)
        self.assertEqual(api.inspect(self.document, query="summary", progress=False), here())
        self.assertEqual(self.reader_state()["filesRead"], 2)
        # The worker no longer says so (handed elsewhere, or failed): the waiting read reads the file.
        self.put(1)
        says(stamp(self.document.stat()))
        asking, read = asked()
        awaited(lambda: self.reader_state()["state"] == "awaiting", 30.0, "the read waiting again")
        says(None)
        asking.join(60)
        self.assertEqual(read["summary"], here())
        self.assertEqual(self.reader_state()["filesRead"], 3, "the file read")
        # Said longer ago than a hand-off takes to begin, nothing of it come (a worker stopped or held since it said
        # so): the read waits for none of it, and reads the file.
        self.put(0)
        says(stamp(self.document.stat()), since=time.time() - reading.PROMISE_SECONDS - 60)
        asking, read = asked()
        awaited(lambda: "summary" in read or self.reader_state()["state"] == "awaiting", 30.0, "the read")
        asking.join(60)
        self.assertEqual(read.get("summary"), here(), "answered, not waiting")
        self.assertEqual(self.reader_state()["filesRead"], 4, "the file read")
        # The worker gone while it said so: the waiting read reads the file.
        self.put(1)
        says(stamp(self.document.stat()))
        asking, read = asked()
        awaited(lambda: self.reader_state()["state"] == "awaiting", 30.0, "the read waiting once more")
        worker.let_go()
        worker = None
        asking.join(60)
        self.assertEqual(read["summary"], here())
        self.assertEqual((self.reader_state()["filesRead"], self.reader_state()["taken"]), (5, 1), "the file read")

    def test_a_version_handed_while_a_read_runs_on_is_refused_busy_and_taken_between_two_reads(
            self) -> None:
        # A read that runs on -- a check, minutes -- holds the reader's one read at a time: a version handed meanwhile
        # waits ``BUSY_SECONDS`` at most for it, and is refused ``busy`` then, so the hand-off of no file is held by it
        # (the read after reads the file). The reader here is this process's own, its read held by the test.
        from cad._engine import reading, record
        from cad._engine.ids import stamp

        held = record.claim("0123456789abcdef", record.READERS)
        self.assertIsNotNone(held)
        self.addCleanup(held.let_go)
        self.put(0)
        here = reading.Reading(held, held.entry.key, str(self.document))
        answers: list = []
        mine: dict = {}

        def asked(op: str, request: dict, payload: bytes = b"") -> dict:
            here.handed(op, {"op": op, **request}, payload, lambda message, _payload=b"": answers.append(message),
                        mine)
            return answers.pop()

        with mock.patch.object(reading, "BUSY_SECONDS", 0.2):
            # Holding nothing yet, it would read its file for the version: not while a read runs on.
            with here.serial:
                refused = asked("lacking", {"version": stamp(self.document.stat()), "rule": "canonical", "keys": []})
            self.assertEqual(refused.get("code"), "busy", refused)
            self.assertEqual(asked("lacking", {"version": stamp(self.document.stat()), "rule": "canonical", "keys": []}),
                             {"done": {"holds": True}}, "read between two reads")
            # Holding a version, it takes the next only between two reads.
            self.put(1)
            description, closure, parts = self.handing(1)
            version = stamp(self.document.stat())

            def take() -> dict:
                lacking = asked("lacking", {"version": version, "rule": "canonical", "keys": list(parts)})
                sent = [(part, parts[part]) for part in lacking["done"]["lacking"]]
                return asked("take", {"version": version, "closure": closure, "description": len(description),
                                      "parts": [[part, len(data)] for part, data in sent]},
                             description + b"".join(data for _part, data in sent))

            with here.serial:
                refused = take()
            self.assertEqual(refused.get("code"), "busy", refused)
            self.assertNotEqual(here.kept.version, version, "the version held as it was")
            taken = take()
            self.assertTrue(taken["done"]["taken"], taken)
            self.assertEqual(here.kept.version, version)

    def test_a_reader_past_its_memory_ceiling_inside_one_native_call_is_ended_from_outside_and_said(self) -> None:
        import socket
        import textwrap
        import threading

        from cad._engine import readers, record, workers
        from cad._engine.watchdog import CEILING_SECONDS, footprint_mb

        from tests.python.packages.cad.engine.test_worker_channel import alive, awaited

        self.put(0)
        # What a reader holds once started, by the measure its ceiling is judged by.
        measured = readers.reach(self.document)
        self.assertIsNotNone(measured, readers.last_reason)
        held = footprint_mb(measured.pid)
        self.assertIsNotNone(held)
        measured.close()
        readers.retire_all()
        awaited(lambda: not record.alive(kind=record.READERS), 30.0, "the measured reader gone")
        # A reader whose reads run away inside native calls that keep its interpreter (``RUNAWAY_READ``), held to a
        # ceiling 200 MB over that.
        customize = Path(tempfile.mkdtemp(prefix="customize-", dir=self.work))
        (customize / "sitecustomize.py").write_text(textwrap.dedent(RUNAWAY_READ), encoding="utf-8")
        (customize / "grows").write_text("400", encoding="utf-8")
        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listening.close)
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        listening.settimeout(60)
        (customize / "gate").write_text(str(listening.getsockname()[1]), encoding="utf-8")
        ceiling = round(held) + 200
        path = os.pathsep.join(item for item in (str(customize), os.environ.get("PYTHONPATH", "")) if item)
        with mock.patch.dict(os.environ, {"PYTHONPATH": path, "CAD_WORKER_CEILING_MB": str(ceiling)}):
            reader = readers.reach(self.document)
        self.assertIsNotNone(reader, readers.last_reason)
        self.addCleanup(reader.close)
        item = record.entry(reader.key, record.READERS)
        awaited(lambda: (item.state() or {}).get("watchdog"), 30.0, "its watchdog started")
        watched = (item.state() or {})["watchdog"]
        outcome: list = []

        def read() -> None:
            try:
                outcome.append(reader.request({"op": "inspect", "query": "summary"}))
            except workers.WorkerLost as lost:
                outcome.append(lost)

        asking = threading.Thread(target=read, daemon=True)
        asking.start()
        gate, _address = listening.accept()  # at its gate: its calls begin
        self.addCleanup(gate.close)
        began = time.monotonic()
        asking.join(30)
        if asking.is_alive():
            gate.sendall(b"1")  # its call let go, so no read stays behind the test
            asking.join(60)
            self.fail("a read past its ceiling inside one native call ran on for 30 s")
        took = time.monotonic() - began
        [lost] = outcome
        self.assertIsInstance(lost, workers.WorkerLost, lost)
        self.assertEqual(lost.reason, "over_memory")
        self.assertRegex(str(lost), rf"^the reader passed its memory ceiling during its read \(\d+ MB of {ceiling} MB, "
                                    r"CAD_WORKER_CEILING_MB\) and was stopped: reading its file needs a higher "
                                    r"ceiling$")
        self.assertLess(took, 3 * CEILING_SECONDS + 5, "within two looks of its watchdog")
        awaited(lambda: not alive(reader.pid) and not alive(watched), 15.0, "the reader and its watchdog gone")


# A reader's reads past its ceiling inside native calls that keep the interpreter, as one that runs away in native code
# does: in the reader alone (a ``sitecustomize`` on its ``PYTHONPATH``), each read writes the pages of a block of the
# size named beside it (``grows``, in MB) with one call, then waits at the test's gate (a loopback port, named beside
# it) in another.
RUNAWAY_READ = """\
    import sys

    if "cad._engine.reading" in sys.orig_argv:
        import ctypes
        import os
        import socket
        from pathlib import Path

        from cad._engine import holding

        HERE = Path(__file__).parent

        def run_away(*_args, **_kwargs):
            grows = int((HERE / "grows").read_text()) * 2**20
            with socket.create_connection(("127.0.0.1", int((HERE / "gate").read_text())), timeout=60) as gate:
                gate.settimeout(None)
                if os.name == "nt":
                    own, read = ctypes.PyDLL("msvcrt"), ctypes.PyDLL("ws2_32").recv
                    read.argtypes = [ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
                else:
                    own = ctypes.PyDLL(None)
                    read = own.recv
                    read.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
                own.memset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
                block = (ctypes.c_char * grows)()
                own.memset(block, 1, grows)
                read(gate.fileno(), ctypes.create_string_buffer(1), 1, 0)
            return {"failed": "let go"}, b""

        holding.Holding.answer = run_away
"""


class GivenUpTest(unittest.TestCase):
    """A reader is given up on (``readers.given_up``) only where it opened its door and did not greet there: never one
    still starting, whose door is not open yet, nor where this process may not use the door at all."""

    def setUp(self) -> None:
        engine = Path(tempfile.mkdtemp(prefix="re-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(shutil.rmtree, engine, True)
        patch = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(engine), "CAD_READER": ""})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_reader_still_starting_its_door_not_open_yet_is_not_ended(self) -> None:
        import subprocess
        import sys

        from cad._engine import readers, record

        key = "0123456789abcdef"
        # A reader as one is between writing its record and opening its door: its entry held, its record written.
        code = ("import os, sys, time\n"
                "from cad._engine import record\n"
                "held = record.claim(sys.argv[1], record.READERS)\n"
                "held.write(record.RECORD, {'pid': os.getpid(), 'key': sys.argv[1]})\n"
                "print('held', flush=True)\n"
                "time.sleep(60)\n")
        starting = subprocess.Popen([sys.executable, "-c", code, key], stdout=subprocess.PIPE, text=True,
                                    start_new_session=os.name != "nt")
        self.addCleanup(starting.wait)
        self.addCleanup(lambda: starting.poll() is None and starting.kill())
        self.assertEqual(starting.stdout.readline().strip(), "held")
        starting.stdout.close()
        item = record.entry(key, record.READERS)
        self.assertFalse(readers.given_up(item))
        self.assertIsNone(starting.poll(), "a starting reader is left to start")

    def test_a_read_this_process_may_not_make_its_door_pair_for_gives_up_on_no_reader(self) -> None:
        # ``workers`` imported first: it binds ``dial_at`` as it is imported, which must not be the patched one.
        from cad._engine import readers, workers  # noqa: F401

        with tempfile.TemporaryDirectory() as folder:
            document = Path(folder) / "a.xbf"
            document.write_bytes(b"x")
            with mock.patch("cad._engine.door.dial_at", side_effect=PermissionError("sandboxed")), \
                    mock.patch.object(readers, "given_up") as given_up, \
                    mock.patch.object(readers, "_started", return_value=None):
                readers.reach(document)
        given_up.assert_not_called()


if __name__ == "__main__":
    unittest.main()
