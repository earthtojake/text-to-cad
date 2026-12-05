"""A script's worker over its door (``cad._engine.worker --serve``, ``cad._engine.workers``), against a real worker
process: a build and its relayed prints, no read answered (a ``read`` is an unknown request), ``cad run``'s prestart where the worker answers already, one line of builds in the order asked, a preview and a ``parameters``
question answered while a build runs, ``retire``, the exit of an idle worker nobody watches, a worker's memory as its
own (idle workers stay whatever they hold together; near its memory ceiling after its build one goes), the memory
ceiling, the pages freed handed back after the writer only while idle, a crash, the line a build with no worker says, and a build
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

# A model whose body never ends: only its worker's end stops it.
ENDLESS = """\
    import time

    import build123d as bd
    from cad import xbf


    @xbf
    def endless():
        print("in the loop", flush=True)
        while True:
            time.sleep(0.02)
        return bd.Box(1, 1, 1)
"""

# A model whose body exits, as a script may.
EXITS = """\
    import sys

    import build123d as bd
    from cad import xbf


    @xbf
    def exits():
        print("leaving", flush=True)
        sys.exit({code})
        return bd.Box(1, 1, 1)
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

# A model that starts processes of its own, which linger, then waits at its gate: ``{child}`` is how it starts them
# and answers their process ids.
CHILD = """\
    import multiprocessing
    import os
    import subprocess
    import sys
    import time
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path

    import build123d as bd
    from cad import xbf

    HERE = Path(__file__).parent


    def forked():
        child = os.fork()
        if child == 0:
            time.sleep(600)
            os._exit(0)
        return [child]


    def pooled():
        # Two of them: each holds the other's end of the pool's pipes, so neither ends when the worker does.
        global POOL
        POOL = ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("fork"))
        list(POOL.map(abs, range(8)))
        return [each.pid for each in multiprocessing.active_children()]


    def started():
        return [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=False).pid]


    @xbf
    def child():
        (HERE / "child").write_text(" ".join(map(str, {child}())), encoding="utf-8")
        print("started", flush=True)
        given = time.monotonic() + 120
        while not (HERE / "gate").exists() and time.monotonic() < given:
            time.sleep(0.02)
        return bd.Box(1, 2, 3)
"""

# A model whose forked child leaves through the worker's own code, with no ``os._exit``, and which waits for it to
# end.
RETURNS = """\
    import os
    import time

    import build123d as bd
    from cad import xbf


    @xbf
    def returns():
        child = os.fork()
        if child == 0:
            raise SystemExit(0)
        given = time.monotonic() + 60
        while os.waitpid(child, os.WNOHANG) == (0, 0):
            if time.monotonic() > given:
                raise RuntimeError("the forked child lived on")
            time.sleep(0.02)
        return bd.Box(1, 2, 3)
"""

# A model that computes in a process pool started by spawn: each of its processes imports the script again.
SPAWNS = """\
    import multiprocessing

    import build123d as bd
    from cad import xbf


    def double(number):
        return number * 2


    @xbf
    def spawns():
        with multiprocessing.get_context("spawn").Pool(1) as pool:
            sizes = pool.map(double, [1, 2, 3])
        print("sizes", sizes, flush=True)
        return bd.Box(*sizes)
"""


# How ``workers.end`` says it ended a worker that was still there: asked to end and gone within the grace period,
# but on Windows, where a process is only ever ended at once (``TerminateProcess``).
ENDED = "killed" if os.name == "nt" else "terminated"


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
    starting, its door not open yet, when a test ends, and it holds its lock in the runtime folder until it goes, and its
    folder's log until its process has ended (which Windows does not remove while it is open). One that stays is killed
    and fails."""
    from cad._engine import readers, record

    def gone() -> bool:
        readers.retire_all()
        if record.alive(kind=record.READERS):
            return False
        # One that let go of its lock may still be ending, its folder's log open until its process is gone (Windows
        # removes no open file): gone once the sweep could remove its folder.
        record.sweep(kind=record.READERS)
        return not record.entries(kind=record.READERS)

    try:
        awaited(gone, seconds, "every reader gone")
    except AssertionError:
        left = record.alive(kind=record.READERS)
        for seen in left:
            pid = (seen.entry.record() or {}).get("pid")
            if alive(pid):
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
        raise AssertionError(f"readers left behind: {[seen.entry.key for seen in left]}, folders left: "
                             f"{[item.key for item in record.entries(kind=record.READERS)]}") from None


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

    @unittest.skipIf(os.name == "nt", "a link needs a privilege on Windows")
    def test_a_worker_reached_by_a_link_records_its_script_by_the_one_spelling_its_key_is_made_of(self) -> None:
        from cad._engine import record

        script = self.script("linked")
        link = self.scripts / "link.py"
        link.symlink_to(script)
        self.reached(link)
        [item] = record.entries()
        self.assertEqual((item.record() or {}).get("script"), str(script))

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


class StopTest(WorkerCase):
    """``cad stop``'s end of the workers (``workers.stop_all``): asked to retire, given the grace period, and ended
    with their group where still there; and what a run that meets a worker still in a build says."""

    def building(self, script: Path, *, said: str) -> tuple:
        """A build of ``script`` asked of its worker on a thread of its own, awaited until its model prints ``said``:
        the worker, the thread, and where its answer (or loss) lands."""
        worker = self.reached(script)
        heard, answers = threading.Event(), []

        def ask() -> None:
            from cad._engine import workers

            try:
                answers.append(worker.request(self.order(worker, script),
                                              lambda frame: frame.get("log") == said and heard.set())[0])
            except workers.WorkerLost as lost:
                answers.append(lost)

        thread = threading.Thread(target=ask)
        thread.start()
        self.addCleanup(thread.join, 60)
        awaited(heard.is_set, what=f"the model saying {said!r}")
        return worker, thread, answers

    def test_a_build_that_never_ends_is_ended_with_its_worker_after_the_grace_period_and_said(self) -> None:
        from cad._engine import record, workers

        script = self.script("endless", ENDLESS)
        worker, thread, answers = self.building(script, said="in the loop")
        began = time.monotonic()
        [row] = workers.stop_all(grace=1.0)
        self.assertGreaterEqual(time.monotonic() - began, 1.0, "the grace period given first")
        self.assertEqual({name: row[name] for name in ("pid", "state", "answered", "ended", "left")},
                         {"pid": worker.pid, "state": "building", "answered": True, "ended": ENDED,
                          "left": False}, row)
        self.assertFalse(alive(worker.pid))
        self.assertEqual(record.entries(), [], "its entry swept")
        thread.join(60)
        self.assertIsInstance(answers[0], workers.WorkerLost, "the build's caller hears its worker went")
        from cad._cli.engine_verbs import stop_line

        self.assertEqual(stop_line("worker", row), f"ended the worker of endless.py (pid {worker.pid}) by force, which "
                                                   f"was still building {workers.STOP_GRACE_SECONDS:g} s after it was "
                                                   f"asked to stop: {ENDED}")

    def test_a_build_that_finishes_within_the_grace_period_is_answered_and_its_worker_goes_by_itself(self) -> None:
        from cad._engine import workers

        script = self.script("gated", GATED)
        worker, thread, answers = self.building(script, said="at the gate")
        opened = threading.Timer(0.5, (script.parent / "gate").touch)
        opened.start()
        self.addCleanup(opened.join)
        [row] = workers.stop_all(grace=60.0)
        self.assertEqual((row["answered"], row["ended"], row["left"]), (True, None, False), row)
        thread.join(60)
        self.assertTrue(all(report["ok"] for report in answers[0]["done"]), answers)
        awaited(lambda: not alive(worker.pid), what="the worker gone by itself")

    @unittest.skipIf(os.name == "nt", "a console's Ctrl-C is no signal a test sends one process on Windows")
    def test_an_interrupted_run_exits_130_saying_in_one_line_where_its_build_goes_on_and_how_to_end_it(self) -> None:
        from cad._engine import record, workers

        script = self.script("endless", ENDLESS)
        script.write_text(script.read_text(encoding="utf-8") + "\n\nendless()\n", encoding="utf-8")
        program = subprocess.Popen([sys.executable, "-P", "-m", "cad._internal.program", str(script)],
                                   cwd=script.parent, env={**os.environ, "PYTHONPATH": SOURCE_PATH},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: program.poll() is None and program.kill())

        def looping() -> bool:
            found = record.entries()
            log = found[0].folder / record.STDERR if found else None
            return log is not None and "in the loop" in log.read_text(encoding="utf-8", errors="replace")

        awaited(looping, 120, "the model in its loop")
        [item] = record.entries()
        pid = (item.record() or {}).get("pid")
        program.send_signal(signal.SIGINT)
        _out, said = program.communicate(timeout=60)
        self.assertEqual(program.returncode, 130, said)
        self.assertNotIn("Traceback", said)
        self.assertEqual([line for line in said.splitlines() if line.startswith("cad: ")],
                         [f"cad: interrupted; the build of endless.py goes on in its worker (pid {pid}): "
                          "`cad stop` ends it"])
        self.assertEqual((item.state() or {}).get("state"), "building", "it goes on")
        [row] = workers.stop_all(grace=0.0)
        self.assertEqual(row["ended"], ENDED)

    def test_a_run_that_meets_its_worker_still_in_a_build_says_so_and_how_to_end_it(self) -> None:
        from cad._engine import record, workers

        script = self.script("endless", ENDLESS)
        worker, _thread, _answers = self.building(script, said="in the loop")
        busy = workers.busy_with(script, worker.entry)
        self.assertRegex(busy or "", rf"^endless\.py's worker \(pid {worker.pid}\) is still in a build it began \d+ s "
                                     r"ago and finishes it before it takes another; `cad stop` ends it$")
        # Asked to retire, its door closed: a run builds without it at once, and says why.
        self.assertTrue(workers.retire(worker.entry))

        def closed() -> bool:
            found = workers._dial(worker.entry)
            if found is not None:
                found.close()
            return found is None

        awaited(closed, what="its door closed")
        began = time.monotonic()
        self.assertIsNone(workers.reach(script))
        self.assertLess(time.monotonic() - began, workers.START_SECONDS, "no start waited for")
        self.assertRegex(workers.last_reason or "", r"still in a build .* and is retiring; `cad stop` ends it$")
        [row] = workers.stop_all(grace=0.0)
        self.assertEqual(row["ended"], ENDED, row)
        self.assertEqual(record.entries(), [])
        workers.last_reason = None


class ChildrenTest(WorkerCase):
    """A model that starts processes of its own: none of them holds what says the worker lives (its entry's lock, its
    door, the run's connection: ``cad._engine.forked``), so a worker that dies with one left behind is lost to its
    run at once and dead in the record, and what it left of its process group is ended as its entry is swept; and a
    pool of processes works under a worker."""

    building = StopTest.building

    def killed_with_a_child_left(self, how: str, *, stopped: bool = True) -> None:
        from cad._engine import record, workers

        script = self.script("child", CHILD.replace("{child}", how))
        worker, thread, answers = self.building(script, said="started")
        children = [int(each) for each in (script.parent / "child").read_text(encoding="utf-8").split()]
        kill = getattr(signal, "SIGKILL", signal.SIGTERM)  # Windows: TerminateProcess
        self.addCleanup(lambda: [os.kill(child, kill) for child in children if alive(child)])
        self.assertFalse(worker.gone())
        os.kill(worker.pid, kill)
        thread.join(60)
        self.assertFalse(thread.is_alive(), "the run still waits on a worker that is gone")
        self.assertIsInstance(answers[0], workers.WorkerLost, answers)
        awaited(worker.gone, what="its process gone")  # its pipes end a moment before the system says it is
        awaited(lambda: not record.lives(worker.entry), what="its entry dead")
        self.assertEqual([alive(child) for child in children], [True] * len(children),
                         "its children live on: they held nothing of the worker's")
        if stopped:
            self.assertEqual(workers.stop_all(grace=0.0), [], "nothing in the record to stop")
        else:
            self.assertEqual(record.sweep(), [worker.entry.key], "any command's sweep")
        if hasattr(os, "killpg"):  # they are of the group it led, which nothing leads now; Windows knows no group
            awaited(lambda: not any(workers.running(child) for child in children),
                    what="what the dead worker left of its group ended")
            self.assertEqual(record.entries(), [])

    @unittest.skipUnless(hasattr(os, "fork"), "a process is copied by fork on POSIX alone")
    def test_a_worker_killed_with_a_forked_child_left_is_lost_to_its_run_at_once_and_dead_in_the_record(self) -> None:
        self.killed_with_a_child_left("forked")

    @unittest.skipUnless(hasattr(os, "fork"), "a process is copied by fork on POSIX alone")
    def test_a_worker_killed_with_a_pool_started_by_fork_left_is_lost_to_its_run_at_once_and_dead_in_the_record(
            self) -> None:
        self.killed_with_a_child_left("pooled")

    def test_a_worker_killed_with_a_process_it_started_left_is_lost_to_its_run_at_once_and_dead_in_the_record(
            self) -> None:
        self.killed_with_a_child_left("started")

    def test_what_a_killed_worker_left_running_is_ended_by_the_sweep_that_removes_its_entry(self) -> None:
        self.killed_with_a_child_left("started", stopped=False)

    @unittest.skipUnless(hasattr(os, "fork"), "a process is copied by fork on POSIX alone")
    def test_a_forked_child_that_comes_back_to_the_worker_s_code_ends_there_and_the_worker_serves_on(self) -> None:
        from cad._engine import record

        script = self.script("returns", RETURNS)
        worker = self.reached(script)
        answer, _ = worker.request(self.order(worker, script))
        self.assertTrue(all(report["ok"] for report in answer.get("done") or [{"ok": False}]), answer)
        [item] = record.entries()
        awaited(lambda: (item.state() or {}).get("state") == "idle", what="the worker idle")
        self.assertEqual((item.state() or {}).get("builds"), 1, "the child wrote nothing of the worker's state")
        again, _ = worker.request(self.order(worker, script))
        self.assertIs(again["worker"]["fresh"], False, again)

    def test_a_model_s_pool_of_processes_started_by_spawn_works_under_a_worker(self) -> None:
        from cad._engine import api

        script = self.script("spawns", SPAWNS)
        said: list[str] = []
        built = api.build_script(script, log=said.append, progress=False)
        self.assertTrue(built.ok, built.models)
        self.assertIs(built.fresh, True, "built by the script's worker")
        self.assertIn("sizes [2, 4, 6]", said)

    def test_cad_stop_fails_and_says_which_member_it_could_not_end(self) -> None:
        import argparse
        import contextlib
        import json

        from cad._cli import engine_verbs

        row = {"key": "k" * 16, "pid": 4242, "name": "/models/arm.py", "state": "idle", "answered": False,
               "ended": None, "left": True}
        line = "could not end the worker of arm.py (pid 4242), which did not answer"
        for as_json in (False, True):
            said = io.StringIO()
            with mock.patch("cad._engine.workers.stop_all", return_value=[dict(row)]), \
                    mock.patch("cad._engine.readers.stop_all", return_value=[]), contextlib.redirect_stdout(said):
                status = engine_verbs._stop(argparse.Namespace(workers=True, json=as_json), "cad stop")
            self.assertEqual(status, 1, said.getvalue())
            if as_json:
                answer = json.loads(said.getvalue())
                self.assertEqual((answer["ok"], answer["error"], answer["reason"], [each["key"] for each in answer["left"]]),
                                 (False, line, "failed", ["k" * 16]))
            else:
                self.assertEqual(said.getvalue().splitlines(), [line])

# A process that starts another in its own process group, says its id and waits: a member and what it started.
LEADER = """\
import subprocess, sys, time
print(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdout=subprocess.DEVNULL).pid,
      flush=True)
time.sleep(600)
"""


class IdentityTest(WorkerCase):
    """A recorded process is its id and when it started (``workers.started``): an id alone, which the system gives
    to another process once its own is gone, is never signalled, measured or waited for."""

    def bystander(self, program: str = "import time; time.sleep(600)", **how) -> subprocess.Popen:
        """A process that is none of cad's, in a session of its own where the system has them: what an id recorded
        long ago may name now."""
        if os.name != "nt":
            how["start_new_session"] = True
        process = subprocess.Popen([sys.executable, "-c", program], stdin=subprocess.DEVNULL, **how)

        def ended() -> None:
            if process.poll() is None:
                process.kill()
            process.wait(60)
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()

        self.addCleanup(ended)
        return process

    def recorded(self, key: str, made: dict, kind: str | None = None):
        """A live entry this process holds, its record ``made``, which answers at no door."""
        from cad._engine import record

        held = record.claim(key, kind or record.WORKERS)
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"format": "cad worker/1", "script": str(self.scripts / "arm.py"), **made})
        held.write(record.STATE, {"state": "idle", "lastUsed": time.time()})
        return held

    def test_a_process_is_its_id_and_its_start_and_another_start_is_another_process(self) -> None:
        from cad._engine import workers

        mine = workers.started(os.getpid())
        self.assertIsInstance(mine, int, "the system says when a process started")
        self.assertEqual(workers.started(os.getpid()), mine, "one mark for its whole life")
        self.assertEqual(workers.own(), {"pid": os.getpid(), workers.MARK: mine})
        self.assertEqual(workers.identity(workers.own()), (os.getpid(), mine))
        self.assertEqual(workers.identity({"pid": 7}), (7, None), "an earlier build's record says no start")
        self.assertEqual(workers.identity({"pid": True, workers.MARK: "9"}), (None, None))
        other = self.bystander()
        mark = workers.started(other.pid)
        self.assertIsInstance(mark, int)
        self.assertIs(workers.runs(other.pid, mark), True)
        self.assertIs(workers.runs(other.pid, mark + 1), False, "that id is another process's now")
        self.assertIsNone(workers.runs(other.pid, None), "nothing says which process the id was")
        other.kill()
        awaited(lambda: workers.runs(other.pid, mark) is False, what="the killed process gone")  # not collected yet
        other.wait(60)
        self.assertIs(workers.runs(other.pid, mark), False)

    def test_a_worker_s_record_says_when_its_process_started(self) -> None:
        from cad._engine import workers

        worker = self.reached(self.script("box"))
        made = worker.entry.record()
        self.assertEqual((made["pid"], made[workers.MARK]), (worker.pid, workers.started(worker.pid)))
        self.assertEqual(worker.mark, made[workers.MARK])
        self.assertFalse(worker.gone())

    def test_no_process_is_ended_by_an_id_whose_start_is_not_the_recorded_one(self) -> None:
        from cad._engine import workers

        other = self.bystander()
        mark = workers.started(other.pid)
        self.assertIsNone(workers.end(other.pid, mark + 1, seconds=1.0), "another process has that id now")
        self.assertIsNone(workers.end(other.pid, None, seconds=1.0), "no start recorded: no process known")
        self.assertIsNone(other.poll(), "nothing was signalled")
        self.assertEqual(workers.end(other.pid, mark), ENDED, "the recorded process itself")
        other.wait(60)

    def test_an_id_that_is_no_process_s_own_is_never_signalled_whatever_a_record_says(self) -> None:
        from cad._engine import workers

        mine = workers.started(os.getpid())
        # To a signal 0 is the caller's whole process group, a negative id a group or every process, and 1 the
        # system's first process: a record that says one names no member.
        for pid in (0, 1, -1, -os.getpid()):
            self.assertEqual(workers.identity({"pid": pid, workers.MARK: mine}), (None, mine), pid)
            self.assertIsNone(workers.end(pid, mine, seconds=0.2), pid)
            self.assertEqual(workers.left_of(pid, mine), [], pid)
        self.assertIsNone(workers.runs(0, mine))
        self.assertIsNone(workers.end(os.getpid(), mine, seconds=0.2), "the caller itself is no member to end")
        self.recorded("e" * 16, {"pid": 0, workers.MARK: mine})
        [row] = workers.stop_all(grace=0.0)  # were 0 signalled, this process would be ended with its group
        self.assertEqual((row["pid"], row["ended"], row["left"], row["why"]), (None, None, True, "unknown"), row)

    def test_cad_stop_signals_no_process_by_an_id_alone_and_says_what_it_left_and_why(self) -> None:
        from cad._cli.engine_verbs import stop_line
        from cad._engine import record, workers

        other = self.bystander()
        mark = workers.started(other.pid)
        # A record an earlier build wrote: its process's id, and no start.
        self.recorded("a" * 16, {"pid": other.pid})
        # One whose id the system has given to another process since.
        self.recorded("b" * 16, {"pid": other.pid, workers.MARK: mark + 1})
        rows = {row["key"]: row for row in workers.stop_all(grace=0.0)}
        self.assertIsNone(other.poll(), "the process that has the id now is none of cad's: not signalled")
        self.assertEqual({key: (row["answered"], row["ended"], row["left"], row["why"]) for key, row in rows.items()},
                         {"a" * 16: (False, None, True, "unknown"), "b" * 16: (False, None, True, "gone")})
        self.assertEqual(len(record.entries()), 2, "both still held")
        said = stop_line("worker", rows["a" * 16])
        self.assertEqual(said, f"could not end the worker of arm.py (pid {other.pid}), which did not answer: its "
                               f"record does not say when its process started, so nothing says process {other.pid} "
                               "is still it, and cad signals no process by its number alone; look at process "
                               f"{other.pid} and end it yourself if it is cad's")
        self.assertRegex(stop_line("worker", rows["b" * 16]), rf"\(pid {other.pid}\), which did not answer: process "
                                                               rf"{other.pid} is gone, and a process it started")

    def test_a_member_that_is_gone_is_not_said_left_though_its_key_s_entry_is_held_again(self) -> None:
        from cad._engine import record, workers

        # Two members that do not answer. As each is ended its entry stays held: one is taken by a successor (a run
        # started as the stop went on, its record another process's), the other's folder is emptied and cannot be
        # removed (it reads as an entry about to start). Neither is the member that was stopped.
        first, second = self.bystander(), self.bystander()
        taken = self.recorded("a" * 16, {"pid": first.pid, workers.MARK: workers.started(first.pid)})
        emptied = self.recorded("b" * 16, {"pid": second.pid, workers.MARK: workers.started(second.pid)})
        real = workers.end

        def end(pid: int, mark: int | None, seconds: float | None = None) -> str | None:
            how = real(pid, mark, seconds)
            if pid == first.pid:
                taken.write(record.RECORD, {"format": "cad worker/1", **workers.own()})
            else:
                (emptied.entry.folder / record.RECORD).unlink()
            return how

        began = time.monotonic()
        with mock.patch.object(workers, "end", end):
            rows = {row["key"]: row for row in workers.stop_all(grace=0.0)}
        self.assertLess(time.monotonic() - began, 3 * workers.END_SECONDS, "no wait for an entry that is not theirs")
        first.wait(60), second.wait(60)
        self.assertEqual({key: (row["pid"], row["ended"], row["left"], row.get("why")) for key, row in rows.items()},
                         {"a" * 16: (first.pid, ENDED, False, None), "b" * 16: (second.pid, ENDED, False, None)})

    def test_a_reader_that_does_not_answer_is_not_ended_by_an_id_another_process_has(self) -> None:
        from cad._engine import door, readers, record, workers

        other = self.bystander()
        mark = workers.started(other.pid)
        for key, made in (("c" * 16, {"pid": other.pid}), ("d" * 16, {"pid": other.pid, workers.MARK: mark + 1})):
            held = self.recorded(key, made, record.READERS)
            (held.entry.folder / (door.PORT if door.LOOPBACK else door.DOOR)).write_text("", encoding="utf-8")
            self.assertFalse(readers.given_up(held.entry), made)
        self.assertIsNone(other.poll(), "nothing was signalled")

    def test_cad_status_measures_no_process_but_the_one_the_record_names(self) -> None:
        from cad._cli.engine_verbs import PROCESS_GONE, _measured
        from cad._engine import worker, workers

        other = self.bystander()
        mark = workers.started(other.pid)
        named = {"pid": other.pid, workers.MARK: mark, "state": "idle", "rssMb": 1}
        reused = {"pid": other.pid, workers.MARK: mark + 1, "state": "idle", "rssMb": 2}
        unknown = {"pid": other.pid, "state": "idle", "rssMb": 3}
        with mock.patch.object(worker, "footprint_mb", return_value=900.0) as read:
            _measured([named, reused], [unknown])
        self.assertEqual([each.args for each in read.call_args_list], [(other.pid,)])
        self.assertEqual((named["rssMb"], named["state"]), (900, "idle"))
        self.assertEqual((reused["rssMb"], reused["state"]), (2, PROCESS_GONE), "another process's memory is not its")
        self.assertEqual((unknown["rssMb"], unknown["state"]), (3, "idle"), "what its state said, and no more")

    @unittest.skipUnless(hasattr(os, "killpg"), "a member leads a process group on POSIX alone")
    def test_what_a_dead_member_left_of_its_group_is_ended_and_nothing_that_started_before_it(self) -> None:
        from cad._engine import workers

        leader = self.bystander(LEADER, stdout=subprocess.PIPE)
        child = int(leader.stdout.readline())
        self.addCleanup(lambda: workers.running(child) and os.kill(child, signal.SIGKILL))
        mark, born = workers.started(leader.pid), workers.started(child)
        self.assertEqual(workers.left_of(leader.pid, mark), [], "its leader runs: ending it ends its group")
        self.assertIsNone(workers.end_left(leader.pid, mark, 1.0))
        leader.kill()
        leader.wait(60)
        self.assertEqual(workers.left_of(leader.pid, mark), [child])
        self.assertEqual(workers.left_of(leader.pid, born + 1), [], "it started before that: none of a later one's")
        self.assertEqual(workers.left_of(leader.pid, None), [], "no start recorded: no group known")
        self.assertIsNone(workers.end_left(leader.pid, born + 1, 1.0))
        self.assertIsNone(workers.end_left(leader.pid, None, 1.0))
        self.assertTrue(workers.running(child), "nothing was signalled")
        self.assertEqual(workers.end_left(leader.pid, mark), "terminated")
        self.assertFalse(workers.running(child))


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

    def test_idle_workers_stay_warm_whatever_the_workers_hold_together(self) -> None:
        from cad._engine import record, worker as serving

        # Beside them a member that says it holds ten terabytes, idle and used last: no total of the workers' memory
        # is a reason for either of the two to go.
        held = record.claim("f" * 16)
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"format": "cad worker/1", "pid": os.getpid()})
        held.write(record.STATE, {"state": "idle", "rssMb": 10_000_000, "lastUsed": time.time() + 3600})
        scripts = [self.script("one"), self.script("two")]
        workers = [self.reached(script, CAD_WORKERS="8") for script in scripts]  # the count no reason either
        first = [worker.request(self.order(worker, script))[0] for worker, script in zip(workers, scripts)]
        items = [each for each in record.entries() if each.key != held.entry.key]
        self.assertEqual(len(items), 2)
        stamped = max(float((item.state() or {}).get("lastUsed") or 0) for item in items)
        awaited(lambda: time.time() - stamped > 1 + 2 * serving.TEND_SECONDS, what="two looks around")
        self.assertTrue(all(alive(worker.pid) for worker in workers))
        second = [worker.request(self.order(worker, script))[0] for worker, script in zip(workers, scripts)]
        for answer in (*first, *second):
            self.assertTrue(all(report["ok"] and "retired" not in report for report in answer["done"]), answer)
        self.assertEqual([answer["worker"]["fresh"] for answer in (*first, *second)], [True, True, False, False])
        self.assertEqual(sorted(each.key for each in record.entries()),
                         sorted([held.entry.key, *(item.key for item in items)]))

    def test_past_the_cap_while_every_worker_builds_the_count_is_given_back_once_one_is_idle(self) -> None:
        from cad._engine import record

        gated = self.script("gated", GATED)
        first = self.reached(gated, CAD_WORKERS="1")
        at_gate, answers = threading.Event(), []
        one = threading.Thread(target=lambda: answers.append(first.request(
            self.order(first, gated), lambda frame: frame.get("log") == "at the gate" and at_gate.set())[0]))
        one.start()
        self.addCleanup(one.join, 60)
        awaited(at_gate.is_set, what="the first build at its gate")
        box = self.script("box")
        second = self.reached(box, CAD_WORKERS="1")  # every worker at the cap busy: the cap exceeded
        self.assertEqual(len(record.entries()), 2)
        with mock.patch.dict(os.environ, {"CAD_WORKERS": "1"}):
            answer, _ = second.request(self.order(second, box))
        self.assertTrue(all(report["ok"] for report in answer["done"]), answer)
        # Idle again, over the cap, and the least recently used idle one: it goes; the busy one stays.
        awaited(lambda: not alive(second.pid), what="the worker over the cap gone once idle")
        self.assertTrue(alive(first.pid))
        (gated.parent / "gate").touch()
        one.join(60)
        self.assertTrue(all(report["ok"] for report in answers[0]["done"]), answers)
        self.assertTrue(alive(first.pid), "back at the cap: it stays")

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

    def test_a_build_past_the_memory_ceiling_stops_the_worker_and_says_so_once(self) -> None:
        from cad._engine import record, workers

        script = self.script("gated", GATED)
        worker = self.reached(script, CAD_WORKER_CEILING_MB="1")
        heard: list[dict] = []
        with self.assertRaises(workers.WorkerLost) as lost:
            worker.request(self.order(worker, script), heard.append)
        self.assertEqual(lost.exception.reason, "over_memory")
        self.assertRegex(str(lost.exception), r"^the worker passed its memory ceiling during the build \(\d+ MB of 1 MB, "
                                              r"CAD_WORKER_CEILING_MB\) and was stopped: the ceiling is below what a "
                                              r"worker holds before it builds anything \(about \d+ MB\): raise "
                                              r"CAD_WORKER_CEILING_MB$")
        self.assertFalse([frame for frame in heard if "memory ceiling" in str(frame.get("log"))], "said once")
        self.assertEqual(workers.over_memory({"used": 9000, "ceiling": 8000, "before": 400}),
                         "the worker passed its memory ceiling during the build (9000 MB of 8000 MB, "
                         "CAD_WORKER_CEILING_MB) and was stopped: the model needs less memory, or a higher ceiling")
        awaited(lambda: not alive(worker.pid), what="the worker past its ceiling gone")
        record.sweep()

    def test_a_ceiling_below_a_worker_with_its_kernel_loaded_is_named_as_what_to_raise(self) -> None:
        # A fresh worker's first build begins while its kernel still loads: a ceiling below what the worker holds once
        # the kernel is in is the ceiling's fault, though the worker held less as the build began.
        from cad._engine import record, workers

        measured = self.script("measured")
        worker = self.reached(measured)
        worker.request(self.order(worker, measured))
        [item] = record.entries()
        held = float((item.state() or {})["rssMb"])
        worker.request({"op": "retire"})
        awaited(lambda: not alive(worker.pid), what="the measuring worker gone")
        record.sweep()
        script = self.script("gated", GATED)
        fresh = self.reached(script, CAD_WORKER_CEILING_MB=str(round(held * 0.8)))
        with self.assertRaises(workers.WorkerLost) as lost:
            fresh.request(self.order(fresh, script))
        self.assertEqual(lost.exception.reason, "over_memory")
        self.assertIn("the ceiling is below what a worker holds before it builds anything", str(lost.exception))
        awaited(lambda: not alive(fresh.pid), what="the worker past its ceiling gone")
        record.sweep()

    def test_a_model_that_exits_ends_the_run_with_its_status_as_with_no_worker_and_its_worker_stays(self) -> None:
        from cad._engine import api, record

        for code, status in (("3", 3), ("'bye'", "bye"), ("None", None)):
            with self.subTest(code=code):
                script = self.script(f"exits{code.strip(chr(39))}", EXITS.format(code=code))
                with self.assertRaises(SystemExit) as worked:
                    api.build_script(script, progress=False)
                self.assertEqual(worked.exception.code, status)
                with mock.patch.dict(os.environ, {"CAD_WORKER": "0"}), self.assertRaises(SystemExit) as alone:
                    api.build_script(script, progress=False)
                self.assertEqual(alone.exception.code, status, "the same with no worker")
        entries = record.entries()
        self.assertEqual(len(entries), 3)
        for item in entries:
            self.assertEqual((item.state() or {}).get("state"), "idle", "each worker stays, as after an exception")
            self.assertTrue(alive((item.record() or {}).get("pid")))

    def test_a_worker_that_crashes_under_a_build_is_said_with_its_last_lines(self) -> None:
        from cad._engine import api, record

        script = self.script("crash", CRASH)
        with self.assertRaises(api.EngineError) as lost:
            api.build_script(script, progress=False)
        self.assertEqual(lost.exception.reason, "exited")
        self.assertIn("about to go", str(lost.exception))
        record.sweep()


class AfterBuildTest(unittest.TestCase):
    """The rule a member asks of its own memory, and of no other's: once its build is answered (``worker.retirement``)
    or idle (``worker.goes``), near its memory ceiling it goes, alone or not; under it, it stays."""

    def test_a_worker_near_its_ceiling_after_its_build_goes_and_says_so(self) -> None:
        from cad._engine.worker import CEILING_SHARE, retirement

        self.assertEqual(CEILING_SHARE, 0.75, "the next build has a quarter of the ceiling to grow in")
        table = [
            # (this one's memory after its build, ceiling, whether it goes)
            (3500, 8000, False),   # a 166 MB document's worker on a 16 GB machine: it stays warm
            (6000, 8000, False),   # three quarters exactly: a quarter left
            (6100, 8000, True),    # past three quarters: the next build might pass the ceiling
            (9000, None, False),   # no ceiling, no such rule
            (None, 8000, False),   # its memory unknown
        ]
        for resident, ceiling, expected in table:
            with self.subTest(resident=resident, ceiling=ceiling):
                reports = [{"ok": True}, {"ok": True}]
                self.assertIs(retirement(reports, resident, ceiling), expected)
                if not expected:
                    self.assertEqual(reports, [{"ok": True}, {"ok": True}])
        reports = [{"ok": True}, {"ok": True}]
        self.assertTrue(retirement(reports, 6100, 8000))
        said = ("this worker held 6100 MB after the build, more than three quarters of its 8000 MB memory ceiling "
                "(CAD_WORKER_CEILING_MB), which the next build could pass: the next build starts a fresh one")
        self.assertEqual([report["retired"] for report in reports], [said, said])

    def test_an_idle_member_goes_near_its_own_ceiling_and_never_while_it_works(self) -> None:
        from cad._engine import record
        from cad._engine.worker import footprint_mb, goes

        class Member:
            """A member as ``goes`` reads one, in a folder of its own with its record written."""

            def __init__(self, folder: Path, ceiling: float | None, busy: bool = False, taking: bool = False) -> None:
                self.folder, self.ceiling, self.busy, self.taking = folder, ceiling, busy, taking
                self.held = mock.Mock()
                self.held.entry.watched.return_value = False
                self.key, self.idle = folder.name, 3600.0
                self.lock, self.retiring = threading.Lock(), threading.Event()
                self.state = {"state": "idle", "lastUsed": time.time(), "rssMb": None}

            def set(self, **fields) -> None:
                self.state.update(fields)

            def snapshot(self) -> dict:
                return dict(self.state)

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / record.RECORD).write_text("{}", encoding="utf-8")
            held = footprint_mb(os.getpid())
            self.assertIsNotNone(held)
            small, large = held / 2, held * 100
            self.assertTrue(goes(Member(Path(folder), small)), "past three quarters of its ceiling, idle")
            self.assertFalse(goes(Member(Path(folder), large)), "under it: it stays")
            self.assertFalse(goes(Member(Path(folder), None)), "no ceiling, no such rule")
            self.assertFalse(goes(Member(Path(folder), small, busy=True)), "never while it reads or builds")
            self.assertFalse(goes(Member(Path(folder), small, taking=True)), "nor while it takes a version")
            member = Member(Path(folder), large)
            goes(member)
            self.assertIsInstance(member.state["rssMb"], int, "its memory written to its state")

    def test_the_ceiling_is_judged_by_one_measure_during_after_and_between_builds_and_status_shows_it(self) -> None:
        # Two measures that differ, as Windows' working set and private commit do: every judgment against the ceiling,
        # and the memory a state and ``cad status`` show, is the one the watch during a build stops at.
        from cad._cli.engine_verbs import _measured
        from cad._engine import record, worker
        from cad._engine.worker import goes, resident_after_build

        class Member:
            def __init__(self, folder: Path) -> None:
                self.folder, self.ceiling, self.busy, self.taking = folder, 1000.0, False, False
                self.held = mock.Mock()
                self.held.entry.watched.return_value = False
                self.key, self.idle = folder.name, 3600.0
                self.lock, self.retiring = threading.Lock(), threading.Event()
                self.state = {"state": "idle", "lastUsed": time.time(), "rssMb": None}

            def set(self, **fields) -> None:
                self.state.update(fields)

            def snapshot(self) -> dict:
                return dict(self.state)

        with mock.patch.object(worker, "resident_of", return_value=10.0), \
                mock.patch.object(worker, "footprint_mb", return_value=900.0), \
                tempfile.TemporaryDirectory() as folder:
            self.assertEqual(resident_after_build(1000.0), 900.0, "after a build")
            (Path(folder) / record.RECORD).write_text("{}", encoding="utf-8")
            member = Member(Path(folder))
            self.assertTrue(goes(member), "between builds")
            self.assertEqual(member.state["rssMb"], 900, "its state")
            from cad._engine.workers import own

            rows = [{**own(), "rssMb": 10}]
            _measured(rows)
            self.assertEqual(rows[0]["rssMb"], 900, "cad status")

    def test_a_stop_the_moment_the_kernel_is_in_blames_a_ceiling_below_what_the_loaded_worker_holds(self) -> None:
        # A fresh worker's first build begins as its kernel loads, holding little yet (``before``). The watch can stop it
        # the moment the load ends, before the build goes on: what the worker held once the kernel was in is measured
        # before then, so the stop names the ceiling, not the model, however soon it comes.
        from types import SimpleNamespace

        from cad._engine import worker, workers
        from cad._engine.worker import Serving

        at_ready: list = []

        class Ready(threading.Event):
            def set(self) -> None:
                at_ready.append(member.loaded)
                super().set()

        member = SimpleNamespace(kernel_ready=Ready(), before=200, loaded=None, lock=threading.Lock(),
                                 state={"state": "starting"}, set=lambda **fields: None)
        self.assertEqual(Serving.held_before(member, 443.0), 443, "passed while the kernel loads: what it holds then")
        with mock.patch.object(worker, "_has_kernel", return_value=False), \
                mock.patch.object(worker, "footprint_mb", return_value=449.0):
            Serving.load(member)
        self.assertEqual(at_ready, [449], "measured before a build waiting for the kernel can go on")
        before = Serving.held_before(member, 443.0)
        self.assertEqual(before, 449)
        self.assertIn("the ceiling is below what a worker holds before it builds anything (about 449 MB)",
                      workers.over_memory({"used": 443, "ceiling": 359, "before": before}))
        self.assertEqual(Serving.held_before(SimpleNamespace(kernel_ready=member.kernel_ready, before=None, loaded=None),
                                             443.0), None, "nothing measured: nothing said of it")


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

    def test_a_record_folder_that_is_a_file_is_said_to_be_no_folder_by_a_run_and_by_status(self) -> None:
        from cad._cli.engine_verbs import status_text
        from cad._engine import api, workers

        blocked = self.root / "a-file"
        blocked.write_text("", encoding="utf-8")
        script = self.script("refused")
        said = io.StringIO()
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(blocked)}), redirect_stderr(said):
            built = api.build_script(script, progress=False)
            refused = workers.record_refusal()
        self.assertTrue(built.ok, built.models)
        self.assertIn(f"with no worker (the record folder {blocked} cannot be used: it is not a folder; "
                      "CAD_RUNTIME_DIR moves it)", said.getvalue())
        self.assertEqual(status_text(None, [], 4, refused=refused).splitlines()[1:3],
                         ["workers   0 of 4", f"  no worker can start, so each run builds in its own process ({refused})"])


# A member of the record that answers at no door: it holds its entry, its record naming its process, and sleeps.
MEMBER = """\
import sys, time
from cad._engine import record, workers
held = record.claim(sys.argv[1])
held.write(record.RECORD, {"format": "cad worker/1", "script": sys.argv[2], **workers.own()})
held.write(record.STATE, {"state": "idle", "lastUsed": time.time()})
print("held", flush=True)
time.sleep(600)
"""
# A process that takes the record's lock as every cad process does for a moment, and is stopped there (a Ctrl-Z, a
# debugger): here it holds it until its input ends.
HOLDER = """\
import sys
from cad._engine import record
with record._registry():
    print("holding", flush=True)
    sys.stdin.read()
"""


class LockedRecordTest(WorkerCase):
    """``cad status`` and ``cad stop`` where the record's lock cannot be had -- another process holds it, or its file
    cannot be opened --: each waits for it once, a bounded time, reads the record without it and says why, and
    ``cad stop`` stops what runs all the same, and fails."""

    def started(self, program: str, *args: str, first: str) -> subprocess.Popen:
        """A process running ``program``, in a session of its own where the system has them, once it says ``first``."""
        how = {"start_new_session": True} if os.name != "nt" else {}
        child = subprocess.Popen([sys.executable, "-c", program, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env=os.environ.copy(), text=True, **how)

        def ended() -> None:
            if child.poll() is None:
                child.kill()
            child.wait(60)
            child.stdin.close()
            child.stdout.close()

        self.addCleanup(ended)
        self.assertEqual(child.stdout.readline(), first)
        return child

    def said(self, verb, **args) -> tuple[int, str]:
        """``cad status`` or ``cad stop`` (``verb``) in this process: its exit code and what it printed."""
        import argparse
        import contextlib

        printed = io.StringIO()
        with mock.patch("cad._engine.client.request", return_value=None), \
                mock.patch("cad._account.client.summary", return_value=({"signedIn": False}, None)), \
                contextlib.redirect_stdout(printed):
            code = verb(argparse.Namespace(**args), "cad")
        return code, printed.getvalue()

    def test_status_and_stop_do_without_the_record_s_lock_where_it_cannot_be_had_and_say_why(self) -> None:
        import json

        from cad._cli import engine_verbs
        from cad._engine import record, workers
        from cad._state import places

        ended = r"ended the worker of arm\.py \(pid {}\) by force, which did not answer: (terminated|killed)"
        member = self.started(MEMBER, "e" * 16, str(self.scripts / "arm.py"), first="held\n")
        holder = self.started(HOLDER, first="holding\n")
        with mock.patch.object(record, "LOCK_SECONDS", 0.5), mock.patch.object(workers, "STOP_GRACE_SECONDS", 0.2):
            code, printed = self.said(engine_verbs._status, json=True)
            answer = json.loads(printed)
            self.assertEqual(code, 0)
            self.assertEqual([(row["key"], row["pid"]) for row in answer["workers"]], [("e" * 16, member.pid)],
                             "read without it: never none")
            self.assertIn(f"is held by process {holder.pid}, which has not let it go in 0.5 s", answer["record"])
            code, printed = self.said(engine_verbs._stop, workers=True, json=False)
            lines = printed.splitlines()
            self.assertEqual(code, 1, printed)
            self.assertRegex(lines[0], ended.format(member.pid))
            self.assertIn(f"is held by process {holder.pid}", lines[-1])
            self.assertNotIn("nothing was running", lines)
            member.wait(60)
            holder.stdin.close()
            holder.wait(60)
            # The lock's file a folder: no process can take it.
            member = self.started(MEMBER, "f" * 16, str(self.scripts / "arm.py"), first="held\n")
            lock = places.engine_dir() / record.REGISTRY_LOCK
            lock.unlink()
            lock.mkdir()
            self.addCleanup(lambda: lock.is_dir() and lock.rmdir())
            code, printed = self.said(engine_verbs._status, json=True)
            answer = json.loads(printed)
            self.assertEqual([row["key"] for row in answer["workers"]], ["f" * 16])
            self.assertIn(f"{record.REGISTRY_LOCK} cannot be opened (", answer["record"])
            code, printed = self.said(engine_verbs._stop, workers=True, json=True)
            answer = json.loads(printed)
            self.assertEqual((code, answer["ok"], [row["key"] for row in answer["ended"]]), (1, False, ["f" * 16]))
            self.assertIn("cannot be opened (", answer["error"])
            member.wait(60)
            lock.rmdir()
        self.assertEqual(sorted(record.sweep()), ["e" * 16, "f" * 16], "swept once the lock is had")

    def test_a_record_file_of_any_bytes_is_a_member_named_by_its_key_and_cad_stop_stops_the_rest(self) -> None:
        import json

        from cad._cli import engine_verbs
        from cad._engine import record, workers

        broken = self.started(MEMBER, "a" * 16, str(self.scripts / "arm.py"), first="held\n")
        odd = self.started(MEMBER, "b" * 16, str(self.scripts / "leg.py"), first="held\n")
        whole = self.started(MEMBER, "c" * 16, str(self.scripts / "hip.py"), first="held\n")
        (record.entry("a" * 16).folder / record.RECORD).write_bytes(bytes(range(256)) * 4)
        (record.entry("a" * 16).folder / record.STATE).write_bytes(bytes(range(256)) * 4)
        (record.entry("b" * 16).folder / record.STATE).write_text(json.dumps(
            {"state": "building", "lastUsed": "yesterday", "busySince": -1e308, "rssMb": "big", "documents": 7,
             "handing": [1], "progress": "p", "outcome": 3}), encoding="utf-8")
        code, printed = self.said(engine_verbs._status, json=False)
        self.assertEqual(code, 0, printed)
        lines = printed.splitlines()
        self.assertIn("workers   3 of", printed)
        self.assertTrue(any(line.startswith(f"  {'a' * 16} (its record cannot be read)") for line in lines), printed)
        [leg] = [line for line in lines if line.startswith("  leg.py")]
        self.assertRegex(leg, rf"leg\.py\s+{odd.pid}\s+building\s+(-|\d+\.\d GB)\s+idle 0s$", "nothing of its own")
        with mock.patch.object(workers, "STOP_GRACE_SECONDS", 0.2):
            code, printed = self.said(engine_verbs._stop, workers=True, json=False)
        self.assertEqual(code, 1, printed)
        self.assertIn(f"could not end the worker of {'a' * 16} (pid unknown), which did not answer: its record cannot "
                      f"be read, so nothing says which process it is, and cad signals none; end the process whose "
                      f"command names {'a' * 16} yourself", printed)
        for member, name in ((odd, "leg.py"), (whole, "hip.py")):
            self.assertRegex(printed, rf"ended the worker of {name} \(pid {member.pid}\) by force")
            member.wait(60)
        self.assertIsNone(broken.poll(), "nothing says which process it is: nothing signalled")
        broken.kill()
        broken.wait(60)
        awaited(lambda: record.sweep() == ["a" * 16] or not record.entries(), what="the broken entry swept once dead")
        self.assertEqual(record.entries(), [])


if __name__ == "__main__":
    unittest.main()
