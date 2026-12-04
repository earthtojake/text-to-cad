"""A script's worker over its door (``cad._engine.worker --serve``, ``cad._engine.workers``), against a real worker
process: a build and its relayed prints, no read answered (a ``read`` is an unknown request), ``cad run``'s prestart where the worker answers already, one line of builds in the order asked, a preview and a ``parameters``
question answered while a build runs, ``retire``, the exit of an idle worker nobody watches, the memory rule a worker
asks after its build (alone over the cap it stays warm, near its memory ceiling it goes), the memory ceiling, the
pages freed handed back after the writer only while idle, a crash, the line a build with no worker says, and a build
of another environment refused. Every test's record is a folder of its own,
and its teardown retires every worker there and fails on any left."""

from __future__ import annotations

import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

BOX = """\
    import build123d as bd
    from cad import xbf


    @xbf
    def {name}():
        print("hello from {name}", flush=True)
        return bd.Box(10, 20, 30)


    if __name__ == "__main__":
        {name}()
        {name}()
"""

# A model that waits at its gate (a file beside it), so a test holds a build under way as long as it needs.
GATED = """\
    import os
    import time
    from pathlib import Path

    import build123d as bd
    from cad import xbf

    GATE = Path(__file__).with_name("gate")


    @xbf
    def gated():
        print("at the gate", flush=True)
        given = time.monotonic() + 120
        while not GATE.exists() and time.monotonic() < given:
            time.sleep(0.02)
        return bd.Box(1, 2, 3)
"""

CRASH = """\
    import os

    import build123d as bd
    from cad import xbf


    @xbf
    def crash():
        print("about to go", flush=True)
        os._exit(3)
"""


def awaited(condition, seconds: float = 60.0, what: str = "the condition") -> None:
    """``condition`` awaited, ``seconds`` at most."""
    pause = threading.Event()
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what}: not within {seconds:g} s")
        pause.wait(0.05)


def alive(pid: int | None) -> bool:
    """Whether process ``pid`` runs: on Windows by its own termination signal, where ``os.kill(pid, 0)`` would end
    it (``TerminateProcess``) and an exited one this process holds a handle to still answers."""
    from tests.python.support.viewer_service import _alive

    return isinstance(pid, int) and _alive(pid)


def no_reader_left(seconds: float = 30.0) -> None:
    """Every reader in the record asked to retire until none is left: one a run started behind its answer may still be
    starting, its door not open yet, when a test ends, and it holds its lock in the engine folder until it goes (which
    Windows does not remove while it is open). One that stays is killed and fails."""
    from cad._engine import readers, record

    def gone() -> bool:
        readers.retire_all()
        return not record.alive(kind=record.READERS)

    try:
        awaited(gone, seconds, "every reader gone")
    except AssertionError:
        left = record.alive(kind=record.READERS)
        for seen in left:
            pid = (seen.entry.record() or {}).get("pid")
            if alive(pid):
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
        raise AssertionError(f"readers left behind: {[seen.entry.key for seen in left]}") from None


class WorkerCase(unittest.TestCase):
    """A record folder and a scripts folder of the test's own; its workers and readers retired at its end, none left."""

    def setUp(self) -> None:
        # Its real name: Windows' temporary folder may be named in its short form (RUNNER~1), and cad names every
        # path it records by its one spelling (``ids.canonical``).
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-worker-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.record = self.root / "record"
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        patched = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.record),
                                               "CAD_STATE_DIR": str(self.root / "state"),
                                               "CAD_CACHE_DIR": str(self.root / "cache")})
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.none_left)
        from cad._engine import api, workers

        workers.last_reason = None
        api._ALONE["pid"] = None  # a test's own build alone says its line

    def none_left(self) -> None:
        """Every worker in the record asked to retire and awaited gone, then every reader (``no_reader_left``): a worker
        hands each document it wrote to its file's reader behind its run's answer. One that stays is killed and fails."""
        from cad._engine import record, workers

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.record)}):
            workers.retire_all()
            try:
                awaited(lambda: not record.sweep() and not record.entries(), 30.0, "every worker gone")
            except AssertionError:
                left = record.entries()
                for item in left:
                    pid = (item.record() or {}).get("pid")
                    if alive(pid):
                        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
                self.fail(f"workers left behind: {[item.key for item in left]}")
            no_reader_left()

    def script(self, name: str, text: str | None = None) -> Path:
        folder = self.scripts / name
        folder.mkdir()
        path = folder / f"{name}.py"
        path.write_text(textwrap.dedent(text if text is not None else BOX.format(name=name)), encoding="utf-8")
        return path

    def order(self, worker, script: Path, **more) -> dict:
        return {"op": "build", "key": worker.key, "script": str(script), "cwd": str(script.parent), **more}

    def reached(self, script: Path, **env: str):
        from cad._engine import workers

        with mock.patch.dict(os.environ, env):
            worker = workers.reach(script)
        self.assertIsNotNone(worker, workers.last_reason)
        self.addCleanup(worker.close)
        return worker


class BuildTest(WorkerCase):
    def test_a_build_goes_to_the_script_s_worker_which_relays_its_prints_keeps_its_documents_and_reads_none(
            self) -> None:
        from cad._engine import api, record

        script = self.script("box")
        said: list[str] = []
        first = api.build_script(script, log=said.append, progress=False)
        self.assertTrue(first.ok, first.models)
        self.assertIs(first.fresh, True)
        self.assertIn("hello from box", said)
        again = api.build_script(script, log=said.append, progress=False)
        self.assertIs(again.fresh, False, "the second build is the same worker's")
        [item] = record.entries()
        state = item.state() or {}
        self.assertEqual(state.get("state"), "idle")
        self.assertTrue(state.get("kernelLoaded"))
        self.assertEqual([row["name"] for row in state["documents"].values()], ["box"])
        found = item.record() or {}
        self.assertEqual((found.get("script"), found.get("key")), (str(script), item.key))
        self.assertTrue((script.parent / "box.xbf").is_file())
        self.assertIn("hello from box", (item.folder / "stderr.log").read_text(encoding="utf-8"))
        # It builds and reads nothing: a read of the document it holds is no request of its, and its state counts none.
        [ident] = state["documents"]
        worker = self.reached(script)
        asked, _ = worker.request({"op": "read", "document": ident, "read": {"op": "inspect"}})
        self.assertEqual(asked, {"failed": "unknown request 'read'"})
        self.assertFalse({"reads", "released"} & set(item.state() or {}), item.state())

    def test_a_build_of_another_environment_is_refused(self) -> None:
        script = self.script("other")
        worker = self.reached(script)
        answer, _ = worker.request({**self.order(worker, script), "key": "0" * 16})
        self.assertEqual(answer.get("code"), "other_env", answer)

    def test_builds_run_one_at_a_time_in_the_order_asked_and_a_preview_or_a_question_is_answered_meanwhile(self) -> None:
        from cad._engine import record

        script = self.script("gated", GATED)
        first, second, asker = self.reached(script), self.reached(script), self.reached(script)
        at_gate = threading.Event()
        finished: list[str] = []
        answers: dict[str, dict] = {}

        def run(name: str, worker, on_log) -> None:
            answers[name], _ = worker.request(self.order(worker, script), on_log)
            finished.append(name)

        one = threading.Thread(target=run, args=("first", first,
                                                 lambda frame: frame.get("log") == "at the gate" and at_gate.set()))
        one.start()
        self.addCleanup(one.join, 60)
        awaited(at_gate.is_set, what="the first build at its gate")
        two = threading.Thread(target=run, args=("second", second, lambda _frame: None))
        two.start()
        self.addCleanup(two.join, 60)
        [item] = record.entries()
        awaited(lambda: (item.state() or {}).get("queued") == 1, what="the second build in line")
        state, _ = asker.request({"op": "state"})
        self.assertEqual(state["done"]["state"], "building")
        refused, _ = asker.request({"op": "preview", "document": "whatever", "values": {"w": 2}})
        self.assertEqual(refused.get("code"), "busy", refused)
        asked, _ = asker.request({"op": "parameters", "document": "whatever"})
        self.assertEqual(asked, {"done": None})
        self.assertEqual(finished, [])
        (script.parent / "gate").touch()
        one.join(60)
        two.join(60)
        self.assertEqual(finished, ["first", "second"])
        self.assertTrue(all(report["ok"] for report in answers["first"]["done"]), answers)
        self.assertEqual([answers["first"]["worker"]["fresh"], answers["second"]["worker"]["fresh"]], [True, False])

    def test_retire_is_answered_and_the_worker_goes_leaving_nothing(self) -> None:
        from cad._engine import record

        script = self.script("retired")
        worker = self.reached(script)
        pid = worker.pid
        self.assertTrue(alive(pid))
        self.assertEqual(worker.request({"op": "retire"})[0], {"done": {}})
        awaited(lambda: not record.entries() and not alive(pid), what="the retired worker gone")


    def test_a_start_that_meets_a_worker_on_its_way_out_waits_for_it_and_answers(self) -> None:
        from cad._engine import record, workers

        script = self.script("again")
        leaving = record.claim(workers.key(script))  # the script's last worker: retiring, its door closed already
        leaving.write(record.RECORD, {"format": "cad worker/1", "pid": os.getpid(), "script": str(script)})
        leaving.write(record.STATE, {"state": "retiring"})
        gone = threading.Timer(1.5, leaving.let_go)
        gone.start()
        self.addCleanup(gone.join)
        worker = self.reached(script)
        self.assertNotEqual(worker.pid, os.getpid(), "the one started, once the entry was free")
        self.assertIn("done", worker.request(self.order(worker, script))[0])


class PrestartTest(WorkerCase):
    def test_cad_run_s_prestart_starts_none_where_the_script_s_worker_in_that_python_answers(self) -> None:
        from cad._engine import workers

        script = self.script("warm")
        worker = self.reached(script)
        self.assertEqual(workers.key(script, sys.executable, sys.prefix), worker.key)
        with mock.patch("cad._engine.workers.subprocess.Popen") as started:
            workers.prestart(script, sys.executable, prefix=sys.prefix)
        started.assert_not_called()
        cold = self.script("cold")
        with mock.patch("cad._engine.workers.subprocess.Popen") as started:
            workers.prestart(cold, sys.executable, prefix=sys.prefix)
        started.assert_called_once()


class LeaveTest(WorkerCase):
    def test_an_idle_worker_nobody_watches_exits_and_a_watched_one_stays(self) -> None:
        from cad._engine import record, worker as serving

        self.assertEqual(serving.IDLE_SECONDS, 20 * 60.0)
        with mock.patch.dict(os.environ, {serving.IDLE_VARIABLE: "7"}):
            self.assertEqual(serving.idle_seconds(), 7.0)
        with mock.patch.dict(os.environ, {serving.IDLE_VARIABLE: "soon"}):
            self.assertEqual(serving.idle_seconds(), serving.IDLE_SECONDS)
        script = self.script("idle")
        worker = self.reached(script, **{serving.IDLE_VARIABLE: "1"})
        worker.close()
        [item] = record.entries()
        lease = record.Lease(item.folder, "test")
        lease.renew()
        awaited(lambda: (item.state() or {}).get("kernelLoaded"), what="the kernel loaded")
        # Watched: past its idle time, through two looks around, it stays.
        stamped = (item.state() or {}).get("lastUsed")
        awaited(lambda: time.time() - stamped > 1 + 2 * serving.TEND_SECONDS, what="two looks around")
        self.assertTrue(alive(worker.pid))
        self.assertEqual([each.key for each in record.entries()], [item.key])
        lease.drop()
        awaited(lambda: not record.entries() and not alive(worker.pid), what="the idle worker gone")

    def test_a_worker_alone_over_the_memory_cap_stays_after_its_build_and_builds_warm_again(self) -> None:
        from cad._engine import record, worker as serving

        script = self.script("lone")
        worker = self.reached(script, CAD_WORKER_RSS_MB="1")
        first, _ = worker.request(self.order(worker, script))
        [item] = record.entries()
        stamped = (item.state() or {}).get("lastUsed")
        awaited(lambda: time.time() - stamped > 1 + 2 * serving.TEND_SECONDS, what="two looks around")
        second, _ = worker.request(self.order(worker, script))
        for answer in (first, second):
            self.assertTrue(all(report["ok"] and "retired" not in report for report in answer["done"]), answer)
        self.assertEqual([first["worker"]["fresh"], second["worker"]["fresh"]], [True, False])
        self.assertTrue(alive(worker.pid))
        self.assertEqual([each.key for each in record.entries()], [item.key])

    def test_a_worker_alone_near_its_memory_ceiling_after_its_build_goes_and_says_so(self) -> None:
        from cad._engine import record, workers

        measured = self.script("measured")
        worker = self.reached(measured)
        worker.request(self.order(worker, measured))
        [item] = record.entries()
        held = float((item.state() or {})["rssMb"])
        worker.request({"op": "retire"})
        awaited(lambda: not alive(worker.pid), what="the measuring worker gone")
        record.sweep()
        # A worker of the same model alone, its ceiling a fifth over what that one held: its build stays within it,
        # and leaves it holding more than three quarters of it.
        script = self.script("near")
        near = self.reached(script, CAD_WORKER_CEILING_MB=str(round(held * 1.2)))
        answer, _ = near.request(self.order(near, script))
        self.assertTrue(answer["done"] and all(report["ok"] for report in answer["done"]), answer)
        for report in answer["done"]:
            self.assertIn("memory ceiling (CAD_WORKER_CEILING_MB)", report.get("retired", ""), report)
        awaited(lambda: not alive(near.pid), what="the worker near its ceiling gone")
        record.sweep()
        self.assertEqual(record.entries(), [])
        workers.last_reason = None

    def test_a_build_past_the_memory_ceiling_stops_the_worker_and_says_so(self) -> None:
        from cad._engine import record, workers

        script = self.script("gated", GATED)
        worker = self.reached(script, CAD_WORKER_CEILING_MB="1")
        with self.assertRaises(workers.WorkerLost) as lost:
            worker.request(self.order(worker, script))
        self.assertEqual(lost.exception.reason, "over_memory")
        self.assertIn("memory ceiling", str(lost.exception))
        awaited(lambda: not alive(worker.pid), what="the worker past its ceiling gone")
        record.sweep()

    def test_a_worker_that_crashes_under_a_build_is_said_with_its_last_lines(self) -> None:
        from cad._engine import api, record

        script = self.script("crash", CRASH)
        with self.assertRaises(api.EngineError) as lost:
            api.build_script(script, progress=False)
        self.assertEqual(lost.exception.reason, "exited")
        self.assertIn("about to go", str(lost.exception))
        record.sweep()


class AfterBuildTest(unittest.TestCase):
    """The rule a worker asks once its build is answered (``worker.sheds``), itself idle and just used: near its memory
    ceiling it goes, alone or not; otherwise the workers' memory rule decides."""

    def test_a_worker_goes_after_its_build_only_where_the_rule_puts_it_in_its_order(self) -> None:
        from cad._engine.record import Entry, Seen
        from cad._engine.worker import retirement, sheds

        mine = Entry("mine", Path("mine"))

        def seen(key: str, state: str = "idle", rss: float = 100, watched: bool = False) -> Seen:
            return Seen(Entry(key, Path(key)), {"state": state, "rssMb": rss, "lastUsed": 1.0}, watched)

        table = [
            # (the record's workers, this one's memory after its build, cap, pressure, whether it goes)
            ([], 5000, 1000, False, False),                                      # alone: the last worker stays
            ([seen("mine", state="building", rss=9000)], 5000, 1000, True, False),  # its own build's state not read
            ([seen("old", rss=600)], 900, 1000, False, False),                   # the older one goes, enough
            ([seen("old", rss=50)], 5000, 1000, False, False),                   # both idle: the last stays
            ([seen("busy", state="previewing", rss=600)], 900, 1000, False, True),  # its memory for a preview running
            ([seen("busy", state="previewing", rss=600)], 300, 1000, False, False),  # under the cap together
            ([seen("busy", state="previewing", rss=600)], 300, 1000, True, True),  # half of it under pressure
            ([seen("kept", rss=600, watched=True)], 900, 1000, False, True),     # unwatched before watched
            ([seen("ending", state="building", rss=600)], 900, 1000, False, False),  # seen idle: the older, first
            ([seen("ending", state="building", rss=600, watched=True)], 900, 1000, False, True),  # watched: after
            ([seen("going", state="retiring", rss=900)], 900, 1000, False, False),  # a retiring one counts nothing
            ([seen("busy", state="previewing", rss=600)], None, 1000, False, False),  # its memory unknown
            ([seen("busy", state="previewing", rss=600)], 900, None, False, False),  # no cap
        ]
        for others, resident, cap, pressure, expected in table:
            with self.subTest(others=[each.entry.key for each in others], resident=resident, cap=cap):
                self.assertIs(sheds(mine, resident, cap, pressure, False, others), expected)
        reports = [{"ok": True}]
        self.assertFalse(retirement(reports, 5000, 1000, None, lambda _resident: False))
        self.assertEqual(reports, [{"ok": True}])
        self.assertTrue(retirement(reports, 900, 1000, None, lambda resident: resident == 900))
        self.assertEqual(reports[0]["retired"], "the workers held more than their 1000 MB cap together "
                                                "(CAD_WORKER_RSS_MB), this one 900 MB after the build, and it was the "
                                                "one to go: the next build starts a fresh one")

    def test_a_worker_near_its_ceiling_after_its_build_goes_even_alone(self) -> None:
        from cad._engine.record import Entry
        from cad._engine.worker import CEILING_SHARE, retirement, sheds

        self.assertEqual(CEILING_SHARE, 0.75, "the next build has a quarter of the ceiling to grow in")
        mine = Entry("mine", Path("mine"))
        table = [
            # (this one's memory after its build, cap, ceiling, whether it goes), alone
            (3500, 4000, 8000, False),   # a 166 MB document's worker on a 16 GB machine: it stays warm
            (3500, 1000, 8000, False),   # over the cap alone: the last worker stays
            (6000, 1000, 8000, False),   # three quarters exactly: a quarter left
            (6100, 1000, 8000, True),    # past three quarters: the next build might pass the ceiling
            (6100, None, 8000, True),    # with no cap too
            (9000, 1000, None, False),   # no ceiling, no such rule
            (None, 1000, 8000, False),   # its memory unknown
        ]
        for resident, cap, ceiling, expected in table:
            with self.subTest(resident=resident, cap=cap, ceiling=ceiling):
                self.assertIs(sheds(mine, resident, cap, False, False, [], ceiling), expected)
        reports = [{"ok": True}, {"ok": True}]
        self.assertTrue(retirement(reports, 6100, 1000, 8000, lambda _resident: True))
        said = ("this worker held 6100 MB after the build, more than three quarters of its 8000 MB memory ceiling "
                "(CAD_WORKER_CEILING_MB), which the next build could pass: the next build starts a fresh one")
        self.assertEqual([report["retired"] for report in reports], [said, said])

    def test_of_two_workers_whose_builds_end_together_at_most_one_goes(self) -> None:
        from cad._engine.record import Entry, Seen
        from cad._engine.worker import sheds

        first, second = Entry("first", Path("first")), Entry("second", Path("second"))

        def building(entry: Entry, watched: bool = False) -> Seen:
            return Seen(entry, {"state": "building", "rssMb": 600, "lastUsed": time.time() - 5}, watched)

        # Each over the cap only beside the other, each reading the record while the other still says it builds.
        for watched in ((False, False), (True, False), (False, True)):
            with self.subTest(watched=watched):
                goes = [sheds(first, 600, 1000, False, watched[0], [building(second, watched[1])]),
                        sheds(second, 600, 1000, False, watched[1], [building(first, watched[0])])]
                self.assertLessEqual(sum(goes), 1, "never the last worker")


class GiveBackTest(unittest.TestCase):
    """What a worker's allocator freed, handed back once it has written what a page reads of a version
    (``Serving.wrote``): only where no build or preview runs or waits, a trim holding the allocator a build would wait
    on; with one under way, at the idle point after it."""

    def test_the_pages_freed_are_handed_back_after_the_writer_only_while_the_worker_is_idle(self) -> None:
        from types import SimpleNamespace

        from cad._engine import serve
        from cad._engine.worker import Serving

        row = SimpleNamespace(path="/a.xbf", version="v1")
        for idle in (True, False):
            with self.subTest(idle=idle):
                said: list[dict] = []
                worker = SimpleNamespace(lock=threading.Lock(), state={}, set=lambda **values: said.append(values),
                                         idle_now=lambda: idle)
                with mock.patch.object(serve, "_give_back") as given:
                    Serving.wrote(worker, row, {"meshed": 2})
                self.assertEqual(said, [{"pieces": {"/a.xbf": {"version": "v1", "meshed": 2}}}])
                self.assertEqual(given.call_count, 1 if idle else 0)


class AloneTest(WorkerCase):
    def run_program(self, script: Path, **env: str) -> subprocess.CompletedProcess:
        given = {**os.environ, "PYTHONPATH": SOURCE_PATH, **env}
        return subprocess.run([sys.executable, str(script)], cwd=script.parent, env=given, capture_output=True,
                              text=True, timeout=300)

    def test_with_no_worker_a_program_builds_in_its_own_process_and_says_why_once(self) -> None:
        script = self.script("alone")
        ran = self.run_program(script, CAD_WORKER="0")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        lines = [line for line in ran.stderr.splitlines() if line.startswith("cad: built in this process")]
        self.assertEqual(lines, ["cad: built in this process, with no worker (CAD_WORKER=0): each run loads the "
                                 "script again"])
        self.assertEqual(ran.stdout.count("hello from alone"), 1, ran.stdout)  # the second call is taken warm
        from cad._engine import record

        self.assertEqual(record.entries(), [])

    def test_a_refusing_record_folder_builds_here_and_never_errs_about_a_server(self) -> None:
        from cad._engine import api

        blocked = self.root / "a-file"
        blocked.write_text("", encoding="utf-8")
        script = self.script("refused")
        said = io.StringIO()
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(blocked / "record")}), redirect_stderr(said):
            built = api.build_script(script, progress=False)
        self.assertTrue(built.ok, built.models)
        self.assertIsNone(built.fresh)
        self.assertIn("with no worker (the record folder", said.getvalue())
        self.assertNotIn("server", said.getvalue())


if __name__ == "__main__":
    unittest.main()
