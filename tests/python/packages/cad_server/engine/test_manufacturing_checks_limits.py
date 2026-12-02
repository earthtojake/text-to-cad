"""Where the engine measures no manufacturing check, and a check that does not complete. A library of
another release than the engine's, or of other code or measuring libraries, is answered at once with
nothing measured, and measures a file itself and a model as before (exported, read back), as one that
reaches no engine does a file, saying so. A check that does not complete says why in one word
(``api.EngineError.reason``): its process lost, over a check's limits, the engine stopped; a request that
is no check is refused in one line. And the pool of checks processes, and what a checks process holds of
what it read. On an engine, a state and a cache folder of this file's own."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from tests.python.support import engine_daemon
from tests.python.support.manufacturing_fixtures import (Checking, _counts, _until)


def setUpModule() -> None:
    engine_daemon.isolate(unittest.addModuleCleanup)


class ReleaseTest(unittest.TestCase):
    """A library of another release than the engine's is answered at once with nothing measured, and measures a
    file itself and a model as before (exported, read back), as one that reaches no engine does a file, saying
    so; the pool of checks processes; and what a checks process holds of what it read."""

    def test_another_releases_check_is_answered_at_once_and_measures_nothing(self) -> None:
        import build123d as bd

        import cad
        from cad.engine import api

        folder = Path(tempfile.mkdtemp(prefix="engine-dfm-other-"))
        self.addCleanup(shutil.rmtree, folder, True)
        step = folder / "box.step"
        bd.export_step(bd.Box(20, 20, 15), str(step))
        cad.step.dfm(step, process="cnc")
        before = _counts()
        check = {"type": "step", "process": "cnc", "candidates": False,
                 "resolved": cad._internal.manufacturing.options("step", "cnc", {}), "token": "t"}
        done = api._ask({"op": "export", "source": {"path": str(step)}, "destinations": [], "caller": "0.0.1",
                         "check": check})["done"]
        self.assertNotIn("checked", done)
        self.assertEqual(_counts()["measured"], before["measured"])

    def test_the_pool_runs_a_check_per_slot_and_one_past_it_waits_saying_so(self) -> None:
        from cad_server.engine.checks import Pool, Withdrawn

        live: list[Any] = []
        room = {"cap": None}
        supervisor = SimpleNamespace(processes=lambda _service: list(live), pressed=lambda: False,
                                     memory=lambda: room["cap"], resident=lambda: 900.0)
        pool = Pool(supervisor, 2)
        self.assertEqual((pool.take("file:a"), pool.take("file:b")), ("checks", "checks-2"))
        said: list[str] = []
        third = Checking(lambda: pool.take("file:c", waiting=said.append))
        third.start()
        _until(self, lambda: said, "the third says it waits")
        self.assertIn("waiting for another manufacturing check", said[0])
        self.assertIn("the 2 checks processes are all busy", said[0])
        self.assertTrue(third.is_alive())
        pool.give("checks")
        self.assertEqual(third.result(self), "checks")
        self.assertEqual(len(said), 1, "said once")
        pool.give("checks")
        pool.give("checks-2")
        live.extend(SimpleNamespace(key=key, pid=1, rss=400.0, retired=False, alive=lambda: True)
                    for key in ("checks", "checks-2"))
        self.assertEqual(pool.take("file:b"), "checks-2", "the slot that last read it")
        pool.give("checks-2")
        del live[1]
        room["cap"] = 1000.0  # no room for another of 400 MB beside 900
        self.assertEqual(pool.take("file:a"), "checks")
        before = len(said)
        with self.assertRaises(Withdrawn):  # given up once it has said what it waits for
            pool.take("file:b", gave_up=lambda: len(said) > before, waiting=said.append)
        self.assertIn("the engine's memory has no room for another checks process", said[-1])

    def test_a_waiter_the_memory_has_no_room_for_reaps_as_one_past_a_full_pool_does(self) -> None:
        """A slot free but no room for another checks process: the waiter asks its ``reap`` as it waits, as it
        does with every slot busy; a waiter deferring to another asks nothing."""
        from cad_server.engine.checks import Pool, Withdrawn

        pool = Pool(SimpleNamespace(processes=lambda _service: [], pressed=lambda: False, memory=lambda: 1000.0,
                                    resident=lambda: 900.0, standby=lambda _service: SimpleNamespace(rss=400.0)), 2)
        self.assertEqual(pool.take("file:a"), "checks")
        reaped: list[str] = []
        with self.assertRaises(Withdrawn):
            pool.take("file:b", gave_up=lambda: bool(reaped), reap=lambda: reaped.append("b"))
        self.assertEqual(reaped, ["b"], "no room beside the one measuring: an abandoned one's process is wanted")
        reaped.clear()
        with self.assertRaises(Withdrawn):
            calls = iter((False, True))
            pool.take("file:c", gave_up=lambda: next(calls), reap=lambda: reaped.append("c"), defer=lambda: True)
        self.assertEqual(reaped, [], "deferring, it reaps nothing")

    def test_the_pool_counts_a_process_it_has_not_heard_from_and_those_starting(self) -> None:
        """No checks process has said its memory: the last one's, else the standby's, else the smallest worker's
        stands for it, and each slot being started counts, so a burst of checks never starts past the cap."""
        from cad_server.engine.checks import Pool, Withdrawn

        live: list[Any] = []
        workers: list[Any] = []
        spare = {"rss": None}
        supervisor = SimpleNamespace(processes=lambda service: list(live if service == "checks" else workers),
                                     pressed=lambda: False, memory=lambda: 1000.0, resident=lambda: 500.0,
                                     standby=lambda _service: SimpleNamespace(rss=spare["rss"]))
        pool = Pool(supervisor, 3)
        self.assertEqual(pool.size_of({}), 0.0, "nothing said: no floor")
        workers.append(SimpleNamespace(rss=300.0, alive=lambda: True, retired=False))
        self.assertEqual(pool.size_of({}), 300.0, "the smallest worker's")
        spare["rss"] = 200.0
        self.assertEqual(pool.size_of({}), 200.0, "the standby's: a kernel loaded, nothing built")
        self.assertEqual(pool.take("file:a"), "checks", "one of 200 MB beside 500")
        self.assertEqual(pool.take("file:b"), "checks-2", "two being started, 900 of 1000")
        said: list[str] = []
        with self.assertRaises(Withdrawn):  # a third would be 1100: it waits, and gives up once it has said so
            pool.take("file:c", gave_up=lambda: bool(said), waiting=said.append)
        self.assertIn("no room for another checks process", said[0])
        live.append(SimpleNamespace(key="checks", pid=1, rss=450.0, retired=False, alive=lambda: True))
        pool.size_of({"checks": live[0]})
        live.clear()
        self.assertEqual(pool.size_of({}), 450.0, "the last one's, after it is gone")

    def test_the_pool_is_half_the_cores_and_its_setting_held_to_them(self) -> None:
        from cad_server.engine import checks

        for cores, given, size, said in ((16, "", 4, False), (2, "", 1, False), (1, "", 1, False), (8, "3", 3, False),
                                         (8, "0", 1, True), (8, "64", 8, True), (8, "many", 4, True)):
            with self.subTest(cores=cores, given=given), mock.patch.object(os, "cpu_count", return_value=cores), \
                    mock.patch.dict(os.environ, {"CAD_ENGINE_CHECKS": given}):
                found, line = checks.pool_size()
                self.assertEqual((found, line is not None), (size, said))

    def test_a_file_is_one_key_by_any_of_its_names(self) -> None:
        from cad_server.engine.checks_runner import file_key as _file_key
        from cad_server.engine.models import durable, revision

        folder = Path(tempfile.mkdtemp(prefix="engine-dfm-names-"))
        self.addCleanup(shutil.rmtree, folder, True)
        first = folder / "Part.step"
        first.write_bytes(b"x")
        other = folder / "link.step"
        os.link(first, other)
        self.assertEqual(_file_key(str(first)), _file_key(str(other)), "a hard link")
        if (folder / "part.step").exists():  # a file system that folds case: the other spelling is the file
            self.assertEqual(_file_key(str(folder / "part.step")), _file_key(str(first)))
        self.assertNotEqual(_file_key(str(first)), _file_key(str(folder / "elsewhere.step")))
        self.assertTrue(durable(revision({"closure": {"key": "ab12"}})))
        self.assertFalse(durable(revision({})) or durable(None) or durable(""))

    def test_what_a_checks_process_read_is_bounded_by_bytes_and_shed_over_the_cap(self) -> None:
        from cad.engine import contract, worker

        memo = {name: (name, None, size) for name, size in (("a", 10), ("b", worker.KEPT_BYTES - 5), ("c", 10))}
        worker._bounded(memo, 4, lambda row: row[2])
        self.assertEqual(list(memo), ["c"], "held to its bytes, the least recently used going first")
        worker._FILES["x"] = ("d", None, 1)
        worker._DOCUMENTS["y"] = ("v", None, 1)
        with mock.patch.object(worker, "resident_mb", return_value=5000.0):
            worker.resident_after_check(1000.0)
        self.assertEqual((worker._FILES, worker._DOCUMENTS), ({}, {}), "dropped where the process is over its cap")
        # A caller of other code is measured nothing, before anything is read; and a file rewritten while it was
        # read is measured nothing either, and says so.
        check = {"type": "step", "process": "cnc", "resolved": {}, "token": "t", "measures": contract.measuring()}
        unlike = {**check, "measures": {**contract.measuring(), "code": "other"}}
        self.assertNotIn("checked", worker._check({"source": {"path": "/nowhere/part.step"}, "check": unlike}))
        with mock.patch.object(worker, "_file", return_value=(object(), None, True)):
            torn = worker._check({"source": {"path": "/nowhere/part.step"}, "check": check})["checked"]
        self.assertEqual((torn["changed"], "measured" in torn), (True, False))

    def test_status_says_each_check_running_and_whether_its_caller_waits(self) -> None:
        from cad_server.engine.cli import status_text

        text = status_text({"pid": 1, "workers": [], "cap": 4, "checks": {"running": [
            {"type": "step", "process": "printing", "file": "/p/box.step", "state": "measuring", "where": "checks-2",
             "seconds": 21.0, "attached": False, "waiting": False},
            {"type": "model", "process": "cnc", "document": "abc", "state": "waiting", "where": None,
             "seconds": 3.0, "attached": True, "waiting": True}]}})
        self.assertIn("check    printing of box.step in checks-2 · 21s · its caller gone", text)
        self.assertIn("check    cnc of abc waiting for its process · 3s", text)

if __name__ == "__main__":
    unittest.main()
