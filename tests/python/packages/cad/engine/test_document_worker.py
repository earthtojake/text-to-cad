"""What is read of a model's document is read by its file's reader (``cad._engine.readers``) while the script's
worker that built it lives, against a real worker process: a run starts the reader of each file it wrote where there
is room, under the readers' cap and retiring none, and hands it each next version it writes, which it reads no file
for; behind its answer it writes each new part's mesh and the document's structure where a page reads them, the
reader drawing from those meshes; a still, an inspection, an element's facts and an export at the default mesh are answered by that reader, the
same bytes the asking process reads from the file, and the worker's state never says it reads; a read asked while a
build is under way is answered before that build ends, of the file on disk, and the next of the version that build
handed on; a read asked as a run is answered waits for the version it hands, which its state said first; a model's own code that reads another model of its script is answered in the build's own process, from
the file; a process a worker started reads the file itself; and a file another process rewrote, or the script's next
run wrote again, is its reader's as the file is. Every test's record is a folder of its own (``WorkerCase``)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.snapshot import Still
from tests.python.packages.cad.engine.test_worker_channel import WorkerCase, awaited
from tests.python.support.paths import add_sources
from tests.python.support.render_stills import SIZE

SRC = add_sources()

PLATE = """\
    import build123d as bd
    from cad import model


    @model("plate.xbf")
    def plate():
        block = bd.Box({x}, 20, 4)
        block.label = "block"
        peg = bd.Pos(0, 0, 6) * bd.Cylinder(3, 8)
        peg.label = "peg"
        return bd.Compound(children=[block, peg], label="plate")
"""

# The plate again, another width, its build held at a gate (a file beside it) as long as a test needs.
GATED = """\
    import time
    from pathlib import Path

    import build123d as bd
    from cad import model

    GATE = Path(__file__).with_name("gate")


    @model("plate.xbf")
    def plate():
        print("at the gate", flush=True)
        given = time.monotonic() + 120
        while not GATE.exists() and time.monotonic() < given:
            time.sleep(0.02)
        return bd.Box({x}, 20, 4)
"""

# A model whose body reads another model of its script, by that model's file: a cover as wide as the plate.
PAIR = """\
    from pathlib import Path

    import build123d as bd
    from cad import model
    from cad._engine import api


    @model("plate.xbf")
    def plate():
        return bd.Box(10, 20, 4)


    @model("cover.xbf")
    def cover():
        found = api.inspect(Path(__file__).with_name("plate.xbf"), query="summary", progress=False)
        wide, deep, _high = found["summary"]["bounds"]["size"]
        return bd.Box(wide, deep, 1)
"""


class SecondWriterTest(WorkerCase):
    """A build's document is handed on to its file's reader, and listed as its worker's, only as the version of the
    file the build moved into place. Between that and the end of its request (as long as the model's exports take)
    another process may write the file -- the script run in a process of its own, a copy, a checkout --, of the very
    size the build's was: that file is the document, read by its reader. The build here is this process's own, which
    decides as a worker's does (``giving.rows``, ``previewing.Book``)."""

    def test_a_file_another_process_wrote_before_the_hand_off_is_not_handed_on_as_the_build_s_version(self) -> None:
        import copy

        from cad._engine import build, document, documents, giving
        from cad._engine.ids import stamp
        from cad._engine.previewing import Book

        script = self.script("plate", PLATE.format(x=10))
        xbf = script.with_name("plate.xbf")

        def built() -> list:
            with mock.patch.dict(os.environ, {"CAD_READER": ""}):
                reports = build.build(script, None, cwd=script.parent)
            self.assertTrue(all(report["ok"] for report in reports), reports)
            return reports

        def listed(reports: list) -> dict:
            """The document as the worker's state lists it once the build's request ends."""
            book = Book()
            book.built(copy.deepcopy(reports), {})
            [row] = book.documents().values()
            return row

        def handed(reports: list) -> list:
            with mock.patch.dict(os.environ, {"CAD_READER": ""}):
                return giving.rows(reports, document.fresh())

        reports = built()
        saved = xbf.read_bytes()
        # The file as the build left it: handed on as the file's own version, and its worker's document.
        [row] = handed(reports)
        self.assertEqual((row.path, row.version), (str(xbf.resolve()), stamp(xbf.stat())))
        self.assertEqual(listed(reports)["version"], stamp(xbf.stat()))
        self.assertTrue(documents.written(listed(reports)))
        # Another writer's file of the same size moved over the name before the request ends.
        other = bytearray(saved)
        other[len(other) // 2] ^= 0xFF
        beside = xbf.with_name("plate.other")
        beside.write_bytes(bytes(other))
        os.replace(beside, xbf)
        self.assertEqual(xbf.stat().st_size, len(saved))
        self.assertEqual(handed(reports), [], "the file is another writer's: its reader reads it")
        row = listed(reports)
        self.assertIsNone(row["version"])
        self.assertFalse(documents.written(row), "the document the worker holds is not the file's")
        # The script's next run writes the file again: its version is handed on, the document its worker's.
        script.write_text(textwrap.dedent(PLATE.format(x=12)), encoding="utf-8")
        reports = built()
        [row] = handed(reports)
        self.assertEqual(row.version, stamp(xbf.stat()))
        self.assertEqual(listed(reports)["version"], stamp(xbf.stat()))
        # That very file rewritten where it lies, later, its size kept: another writer's too.
        found = xbf.stat()
        with open(xbf, "r+b") as file:
            file.seek(found.st_size // 2)
            middle = file.read(1)
            file.seek(found.st_size // 2)
            file.write(bytes([middle[0] ^ 0xFF]))
        os.utime(xbf, ns=(found.st_atime_ns, found.st_mtime_ns + 1_000_000_000))  # a later write's time
        self.assertEqual((xbf.stat().st_ino, xbf.stat().st_size), (found.st_ino, found.st_size))
        self.assertEqual(handed(reports), [])
        self.assertIsNone(listed(reports)["version"])


class HandOffThreadsTest(unittest.TestCase):
    """Each file's versions are handed on by a thread of that file's own (``giving.Giver``): one whose reader holds
    its hand-off -- a reader in a long read, one that does not answer -- holds no other file's, and per file only the
    newest version waits."""

    def test_no_file_s_hand_off_waits_on_another_file_s_reader(self) -> None:
        import queue

        from cad._engine import giving

        held = threading.Event()  # a.xbf's reader, holding its hand-off until set
        self.addCleanup(held.set)
        holding = threading.Event()  # a.xbf's first hand-off is with its reader
        asked: list = []

        def hand(row: giving.Row) -> str:
            asked.append((Path(row.path).name, row.version))
            if row.path.endswith("a.xbf"):
                holding.set()
                held.wait(60)
            return "taken"

        told: "queue.Queue[tuple[str, str, str]]" = queue.Queue()
        giver = giving.Giver(lambda row, outcome: told.put((Path(row.path).name, row.version, outcome)),
                             idle=lambda: False)
        self.addCleanup(giver.stop)

        def row(name: str, version: str) -> giving.Row:
            return giving.Row(str(Path(tempfile.gettempdir()) / name), version, b"", [], None)

        with mock.patch.object(giving, "hand", hand), mock.patch.object(giving, "write", lambda *_a, **_k: {}):
            giver.give([row("a.xbf", "1"), row("b.xbf", "1")])
            self.assertEqual(told.get(timeout=30), ("b.xbf", "1", "taken"), "b's, with a's held")
            giver.give([row("b.xbf", "2")])
            self.assertEqual(told.get(timeout=30), ("b.xbf", "2", "taken"))
            # a's thread may not have taken its first row yet (a slow machine): a newer one given before it has
            # would replace that row, which is the rule, not what this test is about.
            self.assertTrue(holding.wait(30), "a's first version is with its reader")
            giver.give([row("a.xbf", "2")])
            giver.give([row("a.xbf", "3")])
            held.set()
            self.assertEqual([told.get(timeout=30), told.get(timeout=30)], [("a.xbf", "1", "taken"),
                                                                            ("a.xbf", "3", "taken")],
                             "a's newest version after the one held, the version between never handed")
        self.assertNotIn(("a.xbf", "2"), asked)

    def test_a_hand_off_to_a_reader_that_stops_answering_is_dropped_once_it_has_heard_nothing_for_a_while(
            self) -> None:
        """A reader that took the connection and says nothing, or answers and then takes nothing more of what it is
        sent: the hand-off ends once it has heard or sent nothing for ``ANSWER_SECONDS``, its connection closed, and
        the version is not handed (``no answer``), so neither its thread nor a profiled build waits on it longer."""
        import time

        from cad._engine import door, frames, giving, record, workers

        folder = Path(tempfile.mkdtemp(prefix="silent-"))
        self.addCleanup(shutil.rmtree, folder, True)
        stop = threading.Event()
        self.addCleanup(stop.set)
        ended: list[bool] = []

        def serve(reader, writer) -> None:
            if case == "answers once":
                frames.read(reader)
                frames.write(writer, {"done": {"lacking": ["k1"]}})
            stop.wait(60)

        opened = door.open_at(folder, serve)
        self.addCleanup(opened.close)

        def dialled(_entry) -> workers.Worker:
            connection = door.dial_at(folder)
            self.assertIsNotNone(connection)
            return workers.Worker(record.entry("silent", record.READERS), connection)

        # The description far past what a pipe holds, so a reader that takes none of it holds the write.
        row = giving.Row(str(folder / "silent.xbf"), "1", b"x" * (4 << 20), ["k1"], None, {"k1": b"part"})
        for case in ("never answers", "answers once"):
            with self.subTest(case=case), mock.patch.object(giving, "ANSWER_SECONDS", 1.0), \
                    mock.patch.object(workers, "_dial", dialled), mock.patch("cad._libcad.canonical", bytes):
                began = time.monotonic()
                outcome = giving.hand(row)
                waited = time.monotonic() - began
                ended.append(outcome == "no answer")
                self.assertEqual(outcome, "no answer")
                self.assertGreaterEqual(waited, 1.0)
                self.assertLess(waited, 15.0, "dropped once it heard nothing for ANSWER_SECONDS")
        self.assertEqual(ended, [True, True])


def readers_draw(xbf: Path) -> dict:
    """A still of ``xbf`` by its reader: what its update did (meshed, reused)."""
    from cad._engine import readers

    [(_data, report)] = readers.draw(xbf, [Still(size=SIZE)])
    return report["timings"]


class DocumentWorkerTest(WorkerCase):
    def setUp(self) -> None:
        super().setUp()
        patched = mock.patch.dict(os.environ, {"CAD_READER": ""})  # whatever the run's own environment says of it
        patched.start()
        self.addCleanup(patched.stop)

    def built(self, name: str, text: str, **more) -> Path:
        from cad._engine import api

        script = self.scripts / name / f"{name}.py"
        if script.is_file():
            script.write_text(textwrap.dedent(text), encoding="utf-8")
        else:
            script = self.script(name, text)
        report = api.build_script(script, progress=False, **more)
        self.assertTrue(report.ok, report.models)
        self.assertIsNotNone(report.fresh, "built in the script's worker")
        return script

    def handed(self, script: Path, xbf: Path) -> str:
        """What came of the newest version of ``xbf`` ``script``'s worker handed on, once it is that file's state."""
        from cad._engine import record, workers
        from cad._engine.ids import stamp

        item = record.entry(workers.key(script))
        path = str(xbf.resolve())
        awaited(lambda: ((item.state() or {}).get("handed") or {}).get(path, {}).get("version") == stamp(xbf.stat()),
                60.0, "the version handed on")
        return (item.state() or {})["handed"][path]["outcome"]

    def pieces(self, script: Path, xbf: Path) -> dict:
        """What ``script``'s worker wrote for a page of the newest version of ``xbf``, once it is that file's state."""
        from cad._engine import record, workers
        from cad._engine.ids import stamp

        item = record.entry(workers.key(script))
        path = str(xbf.resolve())
        awaited(lambda: ((item.state() or {}).get("pieces") or {}).get(path, {}).get("version") == stamp(xbf.stat()),
                60.0, "what a page reads of the version, written")
        return (item.state() or {})["pieces"][path]

    def requests(self, xbf: Path) -> int:
        """How many requests the reader of ``xbf`` has answered, as its state says (0 with no reader)."""
        from cad._engine import readers

        return sum(reader["requests"] or 0 for reader in readers.listed() if reader["path"] == str(xbf))

    def test_a_still_an_inspection_an_element_s_facts_and_an_export_are_its_file_s_reader_s_while_its_worker_lives(
            self) -> None:
        from cad._engine import api, readers, record, workers
        from cad._engine.api import occt_exports
        from cad._engine.render.stills import draw_each

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        self.assertEqual(self.handed(script, xbf), "read", "its reader started behind the run, reading the file")
        self.assertEqual([reader["path"] for reader in readers.listed()], [str(xbf)], "the file's own reader")
        item = record.entry(workers.key(script))
        stills = [Still(size=SIZE), Still(display={"mode": "wireframe"}, camera="top", size=SIZE)]
        # Every state the worker writes while it is read of, watched as it is written.
        seen: set = set()
        watching = threading.Event()

        def watch() -> None:
            while not watching.is_set():
                state = item.state() or {}
                seen.add((state.get("state"), state.get("builds"), "reads" in state or "released" in state))
                watching.wait(0.005)

        watcher = threading.Thread(target=watch)
        watcher.start()
        self.addCleanup(watcher.join, 10)
        self.addCleanup(watching.set)

        def inspected() -> list:
            return [api.inspect(xbf, query="summary", progress=False), api.inspect(xbf, "plate/peg/face 1", progress=False),
                    api.inspect(xbf, "plate/block", progress=False)]

        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):  # read by this process, from the file
            here = inspected()
            self.assertEqual(readers.last_reason, "CAD_READER=0")
        self.assertEqual(self.requests(xbf), 0, "nothing was asked of the reader")

        drawn = readers.draw(xbf, stills)
        self.assertIsNone(readers.last_reason)
        self.assertEqual(self.requests(xbf), 1)
        for (data, report), (their_data, their_report) in zip(drawn, draw_each(xbf, stills)):
            self.assertEqual(data, their_data)
            self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                             {key: value for key, value in their_report.items() if key != "timings"})
        self.assertEqual(drawn[0][1]["timings"]["meshed"] + sum(drawn[0][1]["timings"]["reused"].values()), 2)

        before = self.requests(xbf)
        self.assertEqual(inspected(), here)
        self.assertGreater(self.requests(xbf), before)
        self.assertEqual(here[0]["summary"]["bounds"]["size"], [10.0, 20.0, 12.0])
        self.assertEqual(here[1]["made_by"]["function"], "plate", "what made the face, as the file's record says it")

        targets = [self.root / "out" / name for name in ("plate.glb", "plate.stl", "plate.3mf", "plate.step")]
        before = self.requests(xbf)
        api.export(xbf, targets[0], progress=False)
        for target in targets[1:]:
            api.export(xbf, target, progress=False)
        self.assertEqual(self.requests(xbf), before + len(targets))
        self.assertEqual([target.read_bytes() for target in targets], [data for data, _row in occt_exports(xbf, targets)])

        # Its picture by the verb, as a person asks it: the reader's too.
        picture = self.root / "out" / "plate.png"
        before = self.requests(xbf)
        api.snapshot(xbf, picture, width=SIZE[0], height=SIZE[1], progress=False)
        self.assertTrue(picture.read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(self.requests(xbf), before + 1)

        # The worker built once and read nothing: it lives, idle, and its state never said it reads.
        watching.set()
        watcher.join(10)
        self.assertEqual(seen, {("idle", 1, False)})
        self.assertEqual([reader["path"] for reader in readers.listed()], [str(xbf)], "one reader, the file's")

    def reader_state(self, xbf: Path) -> dict:
        from cad._engine import readers, record

        return record.entry(readers.key(xbf), record.READERS).state() or {}

    def test_a_run_starts_its_file_s_reader_and_hands_it_the_next_version_it_writes_which_reads_no_file_for_it(
            self) -> None:
        from cad._engine import api
        from cad._engine.ids import stamp

        script = self.built("plate", PLATE.format(x=10))
        xbf = (script.parent / "plate.xbf").resolve()
        self.assertEqual(self.handed(script, xbf), "read", "a reader started behind the run, which read the file")
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [10.0, 20.0, 12.0])
        self.assertEqual(self.reader_state(xbf)["filesRead"], 1, "the first version, read from its file")
        self.built("plate", PLATE.format(x=12))
        self.assertEqual(self.handed(script, xbf), "taken")
        state = self.reader_state(xbf)
        self.assertEqual((state["version"], state["held"], state["taken"], state["given"]),
                         (stamp(xbf.stat()), "parts", 1, 1), "the block changed, the peg given from what it held")
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [12.0, 20.0, 12.0])
        drawn = api.snapshot(xbf, self.root / "out" / "plate.png", width=SIZE[0], height=SIZE[1], progress=False)
        self.assertTrue((self.root / "out" / "plate.png").read_bytes().startswith(b"\x89PNG"), drawn)
        self.assertEqual(self.reader_state(xbf)["filesRead"], 1, "no file read for the version handed")

    def test_a_read_asked_as_a_run_is_answered_waits_for_the_version_it_hands_and_reads_no_file(self) -> None:
        from cad._engine import api, readers, record, workers
        from cad._engine.ids import stamp

        script = self.built("plate", PLATE.format(x=10))
        xbf = (script.parent / "plate.xbf").resolve()
        self.assertEqual(self.handed(script, xbf), "read")
        item = record.entry(workers.key(script))
        self.built("plate", PLATE.format(x=12))
        # The state the answer followed said what the worker hands, and to which reader, until it was handed.
        state = item.state() or {}
        self.assertIn("handing", state)
        said = state["handing"].get(str(xbf)) or (state.get("handed") or {}).get(str(xbf)) or {}
        self.assertEqual(said.get("version"), stamp(xbf.stat()), state)
        self.assertIn(said.get("reader", readers.key(xbf)), {readers.key(xbf)})
        # A read at once is answered of the version handed: no file read for it, however soon it is asked.
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [12.0, 20.0, 12.0])
        reader = self.reader_state(xbf)
        self.assertEqual((reader["filesRead"], reader["taken"]), (1, 1), "the version handed, no file read")
        self.assertEqual(self.handed(script, xbf), "taken")
        awaited(lambda: not (item.state() or {}).get("handing"), 30.0, "nothing said to be coming once handed")

    def test_behind_its_answer_a_run_writes_its_new_parts_meshes_and_the_page_s_structure_which_a_reader_reads(
            self) -> None:
        import cad._libcad
        from cad._engine import api
        from cad._engine.giving import structure_name
        from cad._engine.ids import stamp
        from cad._engine.render.kept import Parts
        from cad._engine.render.stills import mesh_parts

        script = self.built("plate", PLATE.format(x=10))
        xbf = (script.parent / "plate.xbf").resolve()
        first = self.pieces(script, xbf)
        name = structure_name(xbf, stamp(xbf.stat()))
        self.assertEqual((first["meshed"], first["structure"], first["whole"]), (2, name, True), "the block and the peg")
        parts = Parts()
        with cad._libcad.open(xbf.read_bytes(), "xbf", xbf.stem) as document:
            self.assertEqual(parts.get(name), (document.structure(), {}), "the structure a page reads of the file")
            shapes = {document.shape_bytes(index): None for index in range(2)}
        # Each mesh the bytes a reader makes of the file's own part.
        for key, made in mesh_parts(xbf, {cad._libcad.part_give(shape, canonical=True): shape for shape in shapes}).items():
            self.assertEqual(parts.get(key), made)
        # What a server that keeps a page's pieces makes of the file's own bytes, by the names a page asks for them by,
        # is what the viewer's store answers a page of what the worker wrote: the same pieces, the same bytes.
        from cad._engine.giving import page_pieces
        from cad._viewer.derived import Store

        made = list(page_pieces(xbf, stamp(xbf.stat())))
        self.assertEqual([kind for kind, _ident, _data in made], ["structure", "mesh", "mesh"])
        store = Store()
        for kind, ident, data in made:
            self.assertEqual(store.get(kind, ident), data, ident)
        held = {ident for kind, ident, _data in made if kind == "mesh"}
        self.assertEqual({ident for kind, ident, data in page_pieces(xbf, "v", held) if data is None}, held)
        # Said by a process of its own (``cad._internal.pieces``), under the file's SHA-256: the held ids and the file's
        # bytes on its input, each piece's line and its one gzip member on its output, and the members of all of them,
        # joined, one deflate stream of all of them.
        import gzip
        import hashlib
        import io
        import zlib

        from cad._internal import pieces

        data = xbf.read_bytes()
        version = hashlib.sha256(data).hexdigest()
        [first_mesh, *_] = sorted(held)
        ran = subprocess.run([sys.executable, "-P", "-m", "cad._internal.pieces", xbf.name],
                             input=json.dumps([first_mesh]).encode() + b"\n" + data,
                             env={**os.environ, "PYTHONPATH": str(SRC)}, capture_output=True, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr)

        def heard(stream: bytes) -> list[tuple[dict, bytes]]:
            said, at = [], 0
            while at < len(stream):
                end = stream.index(b"\n", at)
                line = json.loads(stream[at:end])
                said.append((line, stream[end + 1:end + 1 + line.get("stored", 0)]))
                at = end + 1 + line.get("stored", 0)
            return said

        said = heard(ran.stdout)
        self.assertEqual(said[-1], ({"complete": True}, b""))
        # The first line names what its meshes and its structure are kept by, as the local viewer's are.
        from cad._engine.render.kept import reader_folder
        from cad._engine.render.stills import _reader, _structurer

        self.assertEqual(said.pop(0), ({"mesher": reader_folder(_reader()), "structurer": reader_folder(_structurer())},
                                       b""))
        expected = {ident: piece for _kind, ident, piece in page_pieces(xbf, version)}
        joined = b""
        for line, member in said[:-1]:
            if line.get("held"):
                self.assertEqual((line["kind"], line["id"]), ("mesh", first_mesh))
                continue
            self.assertEqual(gzip.decompress(member), expected[line["id"]])
            self.assertEqual((line["bytes"], line["sha256"], line["stored"]),
                             (len(expected[line["id"]]), hashlib.sha256(expected[line["id"]]).hexdigest(), len(member)))
            self.assertTrue(member[:-8].endswith(pieces.JOINED_END))
            joined += member[len(pieces.HEADER):-10]
        self.assertEqual([line["id"] for line, _member in said[:-1]], list(expected))
        self.assertEqual(zlib.decompress(joined + b"\x03\x00", -15),
                         b"".join(piece for ident, piece in expected.items() if ident != first_mesh))
        # Past its most bytes it stops, and says so.
        over = io.BytesIO()
        self.assertFalse(pieces.collect(xbf.name, data, frozenset(), 10, over))
        self.assertEqual(heard(over.getvalue())[-1], ({"complete": False, "over": True}, b""))
        # A still meshes none of them: they are read from the disk.
        drawn = readers_draw(xbf)
        self.assertEqual((drawn["meshed"], drawn["reused"]["disk"]), (0, 2))
        self.built("plate", PLATE.format(x=12))
        second = self.pieces(script, xbf)
        self.assertEqual((second["meshed"], second["structure"]), (1, structure_name(xbf, stamp(xbf.stat()))),
                         "the block alone is new")
        self.assertIsNone(parts.get(name), "the structure of the version before, removed")
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [12.0, 20.0, 12.0])

    def test_at_the_readers_cap_a_run_starts_no_reader_and_retires_none(self) -> None:
        from cad._engine import api, readers

        with mock.patch.dict(os.environ, {"CAD_ENGINE_READERS": "1"}):  # the workers' own environment
            plate = self.built("plate", PLATE.format(x=10))
            plate_xbf = plate.parent / "plate.xbf"
            self.assertEqual(self.handed(plate, plate_xbf), "read")
            wide = self.built("wide", PLATE.format(x=30).replace('"plate.xbf"', '"wide.xbf"'))
            wide_xbf = wide.parent / "wide.xbf"
            self.assertEqual(self.handed(wide, wide_xbf), "no room")
            self.assertEqual([(reader["path"], reader["state"]) for reader in readers.listed()],
                             [(str(plate_xbf), "idle")], "the plate's reader, never asked to make way")
            # A read of the wide plate starts its reader as a read does, the idle one retiring for it.
            self.assertEqual(api.inspect(wide_xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                             [30.0, 20.0, 12.0])
            self.assertIsNone(readers.last_reason)

    def test_a_read_asked_while_a_build_is_under_way_is_answered_before_it_ends_of_the_file_on_disk(self) -> None:
        from cad._engine import api, readers, record

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        script.write_text(textwrap.dedent(GATED.format(x=30)), encoding="utf-8")
        worker = self.reached(script)
        at_gate = threading.Event()
        found: dict = {}

        def build() -> None:
            found["built"], _ = worker.request(self.order(worker, script),
                                               lambda frame: frame.get("log") == "at the gate" and at_gate.set())

        def read() -> None:
            try:
                found["read"] = api.inspect(xbf, query="summary", progress=False)["summary"]
            except BaseException as error:  # noqa: BLE001 - said by the test's own thread
                found["read"] = error

        building = threading.Thread(target=build)
        building.start()
        self.addCleanup(building.join, 60)
        self.addCleanup((script.parent / "gate").touch)
        awaited(at_gate.is_set, what="the build at its gate")
        reading = threading.Thread(target=read)
        reading.start()
        self.addCleanup(reading.join, 60)
        awaited(lambda: "read" in found, 60.0, "the read, with the build still at its gate")
        [item] = record.entries()
        self.assertEqual((item.state() or {}).get("state"), "building", "the build has not ended")
        self.assertIsInstance(found["read"], dict, found["read"])
        self.assertEqual(found["read"]["bounds"]["size"], [10.0, 20.0, 12.0], "the version on disk")
        self.assertEqual([reader["path"] for reader in readers.listed()], [str(xbf)])
        (script.parent / "gate").touch()
        building.join(60)
        self.assertTrue(all(report["ok"] for report in found["built"]["done"]), found["built"])
        # The build wrote its file and handed it on: the next read is of that version, read from no file.
        from cad._engine.ids import stamp

        awaited(lambda: (item.state() or {}).get("handed", {}).get(str(xbf.resolve()), {}).get("version")
                == stamp(xbf.stat()), 60.0, "the version handed on")
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [30.0, 20.0, 4.0])
        state = self.reader_state(xbf)
        self.assertEqual((state["filesRead"], state["taken"]), (1, 1))

    def test_a_model_s_own_code_that_reads_another_model_of_its_script_is_answered_in_the_build_s_process(
            self) -> None:
        from cad._engine import api, readers, record, workers

        script = self.built("pair", PAIR, functions=["plate"])
        done: dict = {}

        def build() -> None:
            # The cover's body inspects the plate while the worker's one line runs this very build: it reads the
            # plate's file in that process, asking no other.
            try:
                done["report"] = api.build_script(script, functions=["cover"], progress=False)
            except BaseException as error:  # noqa: BLE001 - said by the test's own thread
                done["report"] = error

        building = threading.Thread(target=build)
        building.start()
        self.addCleanup(building.join, 60)
        awaited(lambda: "report" in done, 120.0, "the build that reads another model's file")
        self.assertTrue(getattr(done["report"], "ok", False), getattr(done["report"], "models", done["report"]))
        plate = (script.parent / "plate.xbf").resolve()
        self.assertEqual(self.handed(script, plate), "read", "the plate's reader, started behind its own run")
        self.assertEqual(self.requests(plate), 0, "asked nothing of the plate the build read")
        state = record.entry(workers.key(script)).state() or {}
        self.assertEqual((state.get("builds"), {"reads", "released"} & set(state)), (2, set()), "it built, read none")
        cover = api.inspect(script.parent / "cover.xbf", query="summary", progress=False)["summary"]
        self.assertEqual(cover["bounds"]["size"], [10.0, 20.0, 1.0], "as wide as the plate it read")

    def test_a_process_a_worker_started_asks_no_reader_and_reads_the_file_itself(self) -> None:
        # A worker's build may be waiting on the very process that asks (a program its model runs), so that process
        # goes to no door: it reads the file.
        from cad._engine import api, readers

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        with mock.patch.dict(os.environ, {"CAD_IN_WORKER": "1"}):
            found = api.inspect(xbf, query="summary", progress=False)["summary"]
            self.assertEqual(readers.last_reason, "a reader or a worker reads in its own process")
        self.assertEqual(found["bounds"]["size"], [10.0, 20.0, 12.0])
        self.assertEqual(self.requests(xbf), 0, "the reader the run started was asked nothing")

    def test_a_file_another_process_rewrote_is_read_by_its_reader_as_the_file_is(self) -> None:
        from cad._engine import api, readers

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [10.0, 20.0, 12.0])
        [reader] = [found for found in readers.listed() if found["path"] == str(xbf)]
        # Another build's bytes written over it, as git or a copy writes them: the file is the document now.
        wide = self.built("wide", PLATE.format(x=30).replace('"plate.xbf"', '"wide.xbf"'))
        shutil.copyfile(wide.parent / "wide.xbf", xbf)
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [30.0, 20.0, 12.0])
        self.assertIsNone(readers.last_reason)
        # Its script's next run writes it again: the same reader reads the file that run left.
        script.write_text(textwrap.dedent(PLATE.format(x=12)), encoding="utf-8")
        self.assertTrue(api.build_script(script, progress=False).ok)
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [12.0, 20.0, 12.0])
        self.assertEqual([found["key"] for found in readers.listed() if found["path"] == str(xbf)], [reader["key"]],
                         "the same reader")


if __name__ == "__main__":
    unittest.main()
