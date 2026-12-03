"""What is read of a model's document is read by the script's worker that holds it (``cad._engine.documents``, the
worker's ``read`` request), against a real worker process: a still, an inspection, an element's facts and an export
at the default mesh are answered by that worker, the same bytes the asking process reads from the file, and no
reader of the file starts; a read asked while a build runs waits its turn and reads the document that build made; a
model's own code that reads another model of its script is answered inside the worker, never at its door; a process
a worker started asks no worker; and a file another process rewrote is its reader's. Every test's record is a folder of its own (``WorkerCase``)."""

from __future__ import annotations

import os
import shutil
import textwrap
import threading
import unittest
from pathlib import Path
from unittest import mock

from cad._engine.snapshot import Still
from tests.python.packages.cad.engine.test_worker_channel import WorkerCase, awaited
from tests.python.support.render_stills import SIZE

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
    import cad
    from cad import model


    @model("plate.xbf")
    def plate():
        return bd.Box(10, 20, 4)


    @model("cover.xbf")
    def cover():
        found = cad.inspect(Path(__file__).with_name("plate.xbf"), query="summary", progress=False)
        wide, deep, _high = found["summary"]["bounds"]["size"]
        return bd.Box(wide, deep, 1)
"""


class DocumentWorkerTest(WorkerCase):
    def setUp(self) -> None:
        super().setUp()
        patched = mock.patch.dict(os.environ, {"CAD_READER": ""})  # whatever the run's own environment says of it
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.no_reader_left)

    def no_reader_left(self) -> None:
        from cad._engine import readers, record

        readers.retire_all()
        awaited(lambda: not record.alive(kind=record.READERS), 30.0, "every reader gone")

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

    def reads(self, script: Path) -> int:
        """How many reads ``script``'s worker has answered, as its state says."""
        from cad._engine import record, workers

        return (record.entry(workers.key(script)).state() or {}).get("reads")

    def test_a_still_an_inspection_an_element_s_facts_and_an_export_are_its_worker_s_and_no_reader_starts(self) -> None:
        from cad._engine import api, readers, record, workers
        from cad._engine.api import occt_exports
        from cad._engine.render.stills import draw_each

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        stills = [Still(size=SIZE), Still(display={"mode": "wireframe"}, camera="top", size=SIZE)]

        def inspected() -> list:
            return [api.inspect(xbf, query="summary", progress=False), api.inspect(xbf, "plate/peg/face 1", progress=False),
                    api.inspect(xbf, "plate/block", progress=False)]

        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):  # read by this process, from the file
            here = inspected()
            self.assertEqual(readers.last_reason, "CAD_READER=0")
        self.assertEqual(self.reads(script), 0, "nothing was asked of the worker")

        drawn = readers.draw(xbf, stills)
        self.assertIsNone(readers.last_reason)
        self.assertEqual(self.reads(script), 1)
        for (data, report), (their_data, their_report) in zip(drawn, draw_each(xbf, stills)):
            self.assertEqual(data, their_data)
            self.assertEqual({key: value for key, value in report.items() if key != "timings"},
                             {key: value for key, value in their_report.items() if key != "timings"})
        self.assertEqual(drawn[0][1]["timings"]["meshed"] + sum(drawn[0][1]["timings"]["reused"].values()), 2)

        self.assertEqual(inspected(), here)
        self.assertGreater(self.reads(script), 1)
        self.assertEqual(here[0]["summary"]["bounds"]["size"], [10.0, 20.0, 12.0])
        self.assertEqual(here[1]["made_by"]["function"], "plate", "what made the face, as the file's record says it")

        targets = [self.root / "out" / name for name in ("plate.glb", "plate.stl", "plate.3mf", "plate.step")]
        before = self.reads(script)
        api.export(xbf, targets[0], progress=False)
        for target in targets[1:]:
            api.export(xbf, target, progress=False)
        self.assertEqual(self.reads(script), before + len(targets))
        self.assertEqual([target.read_bytes() for target in targets], [data for data, _row in occt_exports(xbf, targets)])

        # Its picture by the verb, as a person asks it: the worker's too.
        picture = self.root / "out" / "plate.png"
        before = self.reads(script)
        api.snapshot(xbf, picture, width=SIZE[0], height=SIZE[1], progress=False)
        self.assertTrue(picture.read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(self.reads(script), before + 1)
        self.assertEqual(readers.listed(), [], "no reader of the file was started")

        # Idle, the worker gives back what its stills allocated, and draws the next one the same.
        item = record.entry(workers.key(script))
        self.assertIs((item.state() or {}).get("released"), False)
        awaited(lambda: (item.state() or {}).get("released"), 60.0, "the stills' memory given back")
        [(data, _report)] = readers.draw(xbf, stills[:1])
        self.assertEqual((data, self.reads(script)), (drawn[0][0], before + 2))
        self.assertEqual(readers.listed(), [])

    def test_a_read_asked_while_a_build_runs_waits_its_turn_and_reads_the_document_that_build_made(self) -> None:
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
        [item] = record.entries()
        awaited(lambda: (item.state() or {}).get("queued") == 1, what="the read in line behind the build")
        self.assertEqual((item.state() or {}).get("state"), "building")
        self.assertNotIn("read", found, "it waits for the build")
        (script.parent / "gate").touch()
        building.join(60)
        reading.join(60)
        self.assertTrue(all(report["ok"] for report in found["built"]["done"]), found["built"])
        self.assertIsInstance(found.get("read"), dict, found.get("read"))
        self.assertEqual(found["read"]["bounds"]["size"], [30.0, 20.0, 4.0], "the document that build made")
        self.assertEqual((self.reads(script), readers.listed()), (1, []))

    def test_a_model_s_own_code_that_reads_another_model_of_its_script_is_answered_inside_its_worker(self) -> None:
        from cad._engine import api, readers

        script = self.built("pair", PAIR, functions=["plate"])
        self.assertEqual(self.reads(script), 0)
        done: dict = {}

        def build() -> None:
            # The cover's body inspects the plate while the worker's one line runs this very build: a read asked at
            # the worker's door would wait on the build that waits on it.
            try:
                done["report"] = api.build_script(script, functions=["cover"], progress=False)
            except BaseException as error:  # noqa: BLE001 - said by the test's own thread
                done["report"] = error

        building = threading.Thread(target=build)
        building.start()
        self.addCleanup(building.join, 60)
        awaited(lambda: "report" in done, 120.0, "the build that reads its own worker's document")
        self.assertTrue(getattr(done["report"], "ok", False), getattr(done["report"], "models", done["report"]))
        self.assertEqual(self.reads(script), 1, "answered from the document the worker holds")
        self.assertEqual(readers.listed(), [])
        cover = api.inspect(script.parent / "cover.xbf", query="summary", progress=False)["summary"]
        self.assertEqual(cover["bounds"]["size"], [10.0, 20.0, 1.0], "as wide as the plate it read")

    def test_a_process_a_worker_started_asks_no_worker_and_reads_the_file_itself(self) -> None:
        # A worker's build may be waiting on the very process that asks (a program its model runs), so that process
        # goes to no door: it reads the file, as it did.
        from cad._engine import api, readers

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        with mock.patch.dict(os.environ, {"CAD_IN_WORKER": "1"}):
            found = api.inspect(xbf, query="summary", progress=False)["summary"]
            self.assertEqual(readers.last_reason, "a reader or a worker reads in its own process")
        self.assertEqual(found["bounds"]["size"], [10.0, 20.0, 12.0])
        self.assertEqual((self.reads(script), readers.listed()), (0, []))

    def test_a_file_another_process_rewrote_is_read_by_its_reader(self) -> None:
        from cad._engine import api, readers

        script = self.built("plate", PLATE.format(x=10))
        xbf = script.parent / "plate.xbf"
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [10.0, 20.0, 12.0])
        self.assertEqual((self.reads(script), readers.listed()), (1, []))
        # Another build's bytes written over it, as git or a copy writes them: the file is the document now.
        wide = self.built("wide", PLATE.format(x=30).replace('"plate.xbf"', '"wide.xbf"'))
        shutil.copyfile(wide.parent / "wide.xbf", xbf)
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [30.0, 20.0, 12.0])
        self.assertIsNone(readers.last_reason)
        self.assertEqual([reader["path"] for reader in readers.listed()], [str(xbf)], "the file's own reader")
        # Its script's next run writes it again: its worker's from then on.
        script.write_text(textwrap.dedent(PLATE.format(x=12)), encoding="utf-8")
        self.assertTrue(api.build_script(script, progress=False).ok)
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [12.0, 20.0, 12.0])
        self.assertEqual(self.reads(script), 2)


if __name__ == "__main__":
    unittest.main()
