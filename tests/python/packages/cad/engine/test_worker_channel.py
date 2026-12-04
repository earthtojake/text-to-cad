"""A script's worker over its door (``cad._engine.worker --serve``, ``cad._engine.workers``), against a real worker
process: a build and its relayed prints, no read answered (a ``read`` is an unknown request), ``cad run``'s prestart where the worker answers already, one line of builds in the order asked, a preview and a ``parameters``
question answered while a build runs, ``retire``, the exit of an idle worker nobody watches, the memory ceiling, a crash, the line a
build with no worker says, and a build of another environment refused. Every test's record is a folder of its own,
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


class WorkerCase(unittest.TestCase):
    """A record folder and a scripts folder of the test's own; its workers retired at its end, none left."""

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
        """Every worker in the record asked to retire and awaited gone; one that stays is killed and fails."""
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
