"""A script's worker over its door (``cad._engine.worker --serve``, ``cad._engine.workers``), against a real worker
process: a build and its relayed prints, no read answered (a ``read`` is an unknown request), ``cad run``'s prestart where the worker answers already, one line of builds in the order asked, a preview and a ``parameters``
question answered while a build runs, a run that waits its turn for a worker that does not greet while it is at work and gives up one that is idle, ``retire``, a build that crosses its worker's going, the exit of an idle worker nobody watches, a worker's memory as its
own (idle workers stay whatever they hold together; near its memory ceiling after its build one goes), the memory
ceiling (held from outside by each worker's watchdog, inside one call of the kernel too), the pages freed handed back
after the writer only while idle, a crash, the line a build with no worker says, and a build
of another environment refused. Every test's record is a folder of its own,
and its teardown retires every worker there and fails on any left."""

from __future__ import annotations

import io
import os
import re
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

# A model whose body makes one native call that keeps the interpreter for as long as it lasts, as one call of the
# kernel does: it reads a byte from the test's gate (a loopback port, named in the file beside it) through a library
# called with the interpreter held, so nothing else of its worker's Python runs -- its door's thread among it -- until
# the test sends the byte. With no gate file it makes no such call.
HELD = """\
    import ctypes
    import os
    import socket
    from pathlib import Path

    import build123d as bd
    from cad import xbf

    GATE = Path(__file__).with_name("gate")
    WIDTH = {width}


    @xbf
    def held():
        if GATE.exists():
            with socket.create_connection(("127.0.0.1", int(GATE.read_text())), timeout=60) as gate:
                gate.settimeout(None)
                if os.name == "nt":
                    read = ctypes.PyDLL("ws2_32").recv
                    read.argtypes = [ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
                else:
                    read = ctypes.PyDLL(None).recv
                    read.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
                print("in the call", flush=True)
                read(gate.fileno(), ctypes.create_string_buffer(1), 1, 0)
        return bd.Box(WIDTH, 2, 3)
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

# Memory that runs away inside native calls that keep the interpreter, as one call of the kernel that runs away does:
# the pages of a block of the size named beside the script (``grows``, in MB) written by one call, then a wait at the
# test's gate (a loopback port, named beside it) in another, so no thread of its worker's Python runs from the moment
# it is at the gate. Past the ceiling in the model's body (``RUNAWAY``), or in the translation of its STEP once its
# ``.xbf`` is written (``RUNAWAY_STEP``).
RUN_AWAY = """\
    import ctypes
    import os
    import socket
    from pathlib import Path

    import build123d as bd
    from cad._engine import model, step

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
        return 0
"""

RUNAWAY = RUN_AWAY + """\


    @model("runaway.xbf")
    def runaway():
        run_away()
        return bd.Box(1, 2, 3)
"""

RUNAWAY_STEP = RUN_AWAY + """\


    @model("runaway.xbf")
    @step(out="runaway.step")
    def runaway():
        from cad._engine import export

        export.translate = run_away  # its STEP's translation is the call that runs away
        return bd.Box(1, 2, 3)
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
    """Whether process ``pid`` runs, judged as ``cad stop`` judges it (``workers.running``): a worker this test
    started and that was killed is a zombie until this process collects it, and a zombie still answers a signal; on
    Windows by its own termination signal, where ``os.kill(pid, 0)`` would end it (``TerminateProcess``) and an
    exited one this process holds a handle to still answers."""
    from cad._engine import workers

    return isinstance(pid, int) and pid > 0 and workers.running(pid)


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

    def test_a_build_that_crosses_its_worker_s_going_is_refused_as_retiring_never_lost(self) -> None:
        from cad._engine import record, workers

        script = self.script("crossing")
        # Two runs greeted while the worker serves, their builds not asked yet; then it is asked to go.
        early, late = self.reached(script), self.reached(script)
        pid = early.pid
        self.assertTrue(workers.retire(early.entry))
        # A build that lands as it goes -- its door closed, its line done, its exit a moment away -- is refused as a
        # worker that goes refuses one: the caller asks the script's next worker (``api._in_worker``).
        answer, _ = early.request(self.order(early, script))
        self.assertEqual(answer, {"failed": "the worker is retiring", "code": "retiring"})
        # And one that lands once it is gone reads what the worker told its connection as it left.
        awaited(lambda: not alive(pid) and not record.entries(), what="the retired worker gone")
        answer, _ = late.request(self.order(late, script))
        self.assertEqual(answer, {"failed": "the worker is retiring", "code": "retiring"})

    def test_a_worker_that_dies_before_it_says_anything_of_a_build_is_lost_not_retiring(self) -> None:
        from cad._engine import workers

        script = self.script("dies")
        worker = self.reached(script)
        os.kill(worker.pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
        awaited(lambda: not alive(worker.pid), what="the worker killed")
        with self.assertRaises(workers.WorkerLost) as lost:
            worker.request(self.order(worker, script))
        self.assertEqual(lost.exception.reason, "exited")
        from cad._engine import record

        record.sweep()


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

        self.assertEqual(stop_line("worker", row), f"ended the worker of {script} (pid {worker.pid}) by force, which "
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
                         [f"cad: interrupted; the build of {script} goes on in its worker (pid {pid}): "
                          "`cad stop` ends it"])
        self.assertEqual((item.state() or {}).get("state"), "building", "it goes on")
        [row] = workers.stop_all(grace=0.0)
        self.assertEqual(row["ended"], ENDED)

    def test_a_run_that_meets_its_worker_still_in_a_build_says_so_and_how_to_end_it(self) -> None:
        from cad._engine import record, workers

        script = self.script("endless", ENDLESS)
        worker, _thread, _answers = self.building(script, said="in the loop")
        busy = workers.busy_with(script, worker.entry)
        self.assertRegex(busy or "", rf"^{re.escape(str(script))}'s worker \(pid {worker.pid}\) is still in a build it began \d+ s "
                                     r"ago and finishes it before it takes another; `cad stop` ends it$")
        # Asked to retire, its door closed, its build not over: a run waits for it to go, saying so once, and builds
        # nothing beside it -- an older build still under way would write its files over the run's.
        self.assertTrue(workers.retire(worker.entry))

        def closed() -> bool:
            found = workers._dial(worker.entry)
            if found is not None:
                found.close()
            return found is None

        awaited(closed, what="its door closed")
        said: list[str] = []
        reached: list = []
        with mock.patch.object(workers, "spawn", side_effect=AssertionError("no worker starts beside one at work")):
            run = threading.Thread(target=lambda: reached.append(workers.reach(script, say=said.append)))
            run.start()
            self.addCleanup(run.join, 60)
            awaited(lambda: said, what="the run saying what it waits for")
            self.assertRegex(said[0], rf"^{re.escape(str(script))}'s worker \(pid {worker.pid}\) is still in a build it began \d+ s "
                                      r"ago and is retiring: a fresh one builds once it has gone; `cad stop` ends it$")
            self.assertTrue(run.is_alive(), "it waits its turn")
            self.assertEqual(reached, [])
            self.assertEqual((worker.entry.state() or {}).get("state"), "retiring")
        [row] = workers.stop_all(grace=0.0)
        self.assertEqual(row["ended"], ENDED, row)
        run.join(60)
        self.assertEqual(len(said), 1, said)
        [fresh] = reached
        self.assertIsNotNone(fresh, workers.last_reason)
        self.addCleanup(fresh.close)
        self.assertNotEqual(fresh.pid, worker.pid, "a fresh one, once the one that went had gone")
        self.assertEqual([item.key for item in record.entries()], [worker.key])


class TurnTest(WorkerCase):
    """A run that meets its script's worker alive and not greeting (``workers.reach``): at work, it waits its turn and
    starts nothing beside it; idle, the worker is given up once and a fresh one builds."""

    def gate(self, script: Path):
        """A gate the model ``HELD`` waits at inside one native call: the listening socket, its port named beside the
        script."""
        import socket

        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listening.close)
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        listening.settimeout(120)
        (script.parent / "gate").write_text(str(listening.getsockname()[1]), encoding="utf-8")
        return listening

    def test_a_run_that_meets_its_worker_inside_one_call_of_the_kernel_waits_its_turn_and_nothing_builds_beside_it(
            self) -> None:
        from cad._engine import api, record, workers

        script = self.script("held", HELD.format(width=10))
        listening = self.gate(script)
        first = self.reached(script)
        answers: list = []
        one = threading.Thread(target=lambda: answers.append(first.request(self.order(first, script))[0]))
        one.start()
        self.addCleanup(one.join, 60)
        held, _address = listening.accept()  # the model is at its gate: in the call, or a moment from it
        self.addCleanup(held.close)
        # The model is edited while its build is under way, and run again: the worker lives, says it builds, and
        # greets nobody. The run says so once, waits, and starts no worker and no build of its own.
        (script.parent / "gate").unlink()
        script.write_text(textwrap.dedent(HELD.format(width=11)), encoding="utf-8")
        said, built = io.StringIO(), []

        def lines() -> list[str]:
            return [line for line in said.getvalue().splitlines() if line.startswith("cad: ")]

        with mock.patch.object(workers, "GREETING_SECONDS", 0.5), redirect_stderr(said), \
                mock.patch.object(workers, "spawn", side_effect=AssertionError("no worker starts beside one at work")):
            two = threading.Thread(target=lambda: built.append(api.build_script(script, progress=False)))
            two.start()
            self.addCleanup(two.join, 60)
            awaited(lines, what="the run saying what it waits for")
            self.assertTrue(one.is_alive() and two.is_alive(), "it waits its turn")
            self.assertEqual(len(record.entries()), 1)
            held.sendall(b"1")  # the call returns
            two.join(120)
        one.join(60)
        self.assertEqual(len(lines()), 1, said.getvalue())
        self.assertRegex(lines()[0], rf"^cad: {re.escape(str(script))}'s worker \(pid {first.pid}\) is still in a build it began \d+ s "
                                     r"ago and finishes it before it takes another; `cad stop` ends it$")
        self.assertNotIn("built in this process", said.getvalue())
        self.assertTrue(all(report["ok"] for report in answers[0]["done"]), answers)
        [report] = built[0].models
        self.assertTrue(report["ok"], report)
        self.assertIs(built[0].fresh, False, "the same worker's, next in its line")
        # The run's build is the last to write the document: the older one was over before it began.
        self.assertEqual(report["delta"]["bounds"]["now"], [11.0, 2.0, 3.0])
        self.assertEqual(answers[0]["done"][0]["delta"]["bounds"]["now"], [10.0, 2.0, 3.0])
        self.assertTrue(report["files"][report["source"]["xbf"]]["written"])

    @unittest.skipIf(os.name == "nt", "no signal stops a process on Windows")
    def test_a_stopped_worker_at_work_is_waited_for_and_an_idle_one_is_given_up_once_and_said(self) -> None:
        from cad._engine import api, record, workers

        script = self.script("gated", GATED)
        worker = self.reached(script)
        at_gate, answers = threading.Event(), []
        one = threading.Thread(target=lambda: answers.append(worker.request(
            self.order(worker, script), lambda frame: frame.get("log") == "at the gate" and at_gate.set())[0]))
        one.start()
        self.addCleanup(one.join, 60)
        awaited(at_gate.is_set, what="the build at its gate")
        os.kill(worker.pid, signal.SIGSTOP)
        self.addCleanup(lambda: workers.running(worker.pid) and os.kill(worker.pid, signal.SIGKILL))
        said: list[str] = []
        reached: list = []
        with mock.patch.object(workers, "GREETING_SECONDS", 0.5), \
                mock.patch.object(workers, "spawn", side_effect=AssertionError("no worker starts beside one at work")):
            run = threading.Thread(target=lambda: reached.append(workers.reach(script, say=said.append)))
            run.start()
            self.addCleanup(run.join, 60)
            awaited(lambda: said, what="the run saying what it waits for")
            self.assertIn("is still in a build it began", said[0])
            self.assertTrue(run.is_alive(), "at work: waited for, however long it does not greet")
            os.kill(worker.pid, signal.SIGCONT)
            run.join(60)
        [again] = reached
        self.assertEqual((again.pid, len(said)), (worker.pid, 1), "the same worker, once it greets")
        again.close()
        (script.parent / "gate").touch()
        one.join(60)
        self.assertTrue(all(report["ok"] for report in answers[0]["done"]), answers)
        # Idle, and done with the record: what it does behind its answer (the count given back, its document handed
        # on) takes the record's lock for a moment, and a process stopped while it holds that is another matter.
        awaited(lambda: (worker.entry.state() or {}).get("state") == "idle" and (worker.entry.state() or {}).get("handed"),
                what="the worker idle, its document handed on")
        # Idle and stopped: the run that meets it waits for its greeting once, ends it and says so, and a fresh
        # worker builds; the run after meets that one, with nothing to say.
        os.kill(worker.pid, signal.SIGSTOP)
        told = io.StringIO()
        with mock.patch.object(workers, "GREETING_SECONDS", 0.5), redirect_stderr(told):
            built = api.build_script(script, progress=False)
        self.assertTrue(built.ok, built.models)
        self.assertIs(built.fresh, True)
        self.assertEqual([line for line in told.getvalue().splitlines() if line.startswith("cad: ")],
                         [f"cad: {script}'s worker (pid {worker.pid}) was idle and did not answer within 0.5 s: it was "
                          "ended, and a fresh one builds"])
        self.assertFalse(workers.running(worker.pid), "the worker that did not answer ended")
        [item] = record.entries()
        self.assertNotEqual((item.record() or {}).get("pid"), worker.pid)
        told = io.StringIO()
        with redirect_stderr(told):
            again = api.build_script(script, progress=False)
        self.assertIs(again.fresh, False, "the fresh worker's")
        self.assertEqual(told.getvalue(), "")

    def test_a_start_s_wait_for_a_door_that_does_not_greet_ends_at_the_seconds_it_says(self) -> None:
        import socket

        from cad._engine import door, record, workers

        # An entry this process holds, whose door takes a connection and greets nobody.
        held = record.claim("d" * 16)
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"format": "cad worker/1", "pid": os.getpid()})
        held.write(record.STATE, {"state": "idle"})
        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listening.close)
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        (held.entry.folder / door.PORT).write_text(f"{listening.getsockname()[1]} {'0' * 32}\n", encoding="utf-8")
        process = mock.Mock()
        process.poll.return_value = None
        with mock.patch.object(door, "LOOPBACK", True), mock.patch.object(workers, "START_SECONDS", 1.0):
            began = time.monotonic()
            self.assertIsNone(workers.awaited(held.entry, process))
            waited = time.monotonic() - began
        self.assertEqual(workers.last_reason, "the worker did not answer within 1 s")
        self.assertGreaterEqual(waited, 1.0)
        self.assertLess(waited, workers.GREETING_SECONDS, "not one greeting's wait past the seconds said")
        workers.last_reason = None

    def test_a_start_that_lost_its_entry_to_one_that_then_died_is_not_waited_for_any_longer(self) -> None:
        from cad._engine import record, workers

        # Another start took the entry, wrote what it is and died before it answered: its lock is free.
        held = record.claim("e" * 16)
        held.write(record.RECORD, {"format": "cad worker/1", "pid": os.getpid()})
        held.handle.close()
        self.addCleanup(shutil.rmtree, held.entry.folder, True)
        lost = mock.Mock()
        lost.poll.return_value = 0  # this run's own start: it found the entry taken, and exited 0
        with mock.patch.object(workers, "START_SECONDS", 600.0):
            self.assertIsNone(workers.awaited(held.entry, lost))  # at once: none of the 600 s
        self.assertEqual(workers.last_reason, "the worker another start began went before it answered")
        # One that still starts there (its lock held) is waited for, the seconds said.
        again = record.claim("f" * 16)
        self.addCleanup(again.let_go)
        with mock.patch.object(workers, "START_SECONDS", 0.6):
            self.assertIsNone(workers.awaited(again.entry, lost))
        self.assertEqual(workers.last_reason, "the worker did not answer within 0.6 s")
        workers.last_reason = None

    def test_a_start_that_exits_before_it_answers_says_its_status_and_on_windows_what_stops_one_silently(self) -> None:
        from cad._engine import record, workers

        for platform, words, said in (
                ("linux", "", "the worker exited (5) as it started"),
                ("linux", "no module", "the worker exited (5) as it started: no module"),
                ("win32", "no module", "the worker exited (5) as it started: no module"),
                ("win32", "", "the worker exited (5) as it started, and said nothing: security software that stops new "
                              f"programs does this; allow {sys.executable} in it")):
            with self.subTest(platform=platform, words=words):
                held = record.claim("a" * 16)
                self.addCleanup(shutil.rmtree, held.entry.folder, True)
                held.handle.close()
                (held.entry.folder / record.STDERR).unlink(missing_ok=True)
                with open(held.entry.folder / record.STDERR, "ab") as log:  # as ``spawn`` hands it its output
                    gone = subprocess.Popen([sys.executable, "-c", f"import os, sys; sys.stderr.write({words!r}); "
                                             "sys.stderr.flush(); os._exit(5)"], stdout=log, stderr=log)
                gone.wait()
                with mock.patch.object(workers.sys, "platform", platform):
                    self.assertIsNone(workers.awaited(held.entry, gone))
                self.assertEqual(workers.last_reason, said)
        # A process Windows stopped or faulted ends with a 32-bit status, said as one.
        faulted = mock.Mock(args=["C:\\env\\Scripts\\python.exe", "-P"])
        faulted.poll.return_value = 0xC0000005
        with mock.patch.object(workers.sys, "platform", "win32"):
            self.assertIsNone(workers.awaited(record.entry("b" * 16), faulted))
        self.assertEqual(workers.last_reason, "the worker exited (0xC0000005) as it started, and said nothing: security "
                                              "software that stops new programs does this; allow "
                                              "C:\\env\\Scripts\\python.exe in it")
        workers.last_reason = None

    def started_as(self, state: dict, held: list, pid: int, port: int | None = None):
        """A start that stands for the worker a run starts (``workers._start``): it takes the entry in this process,
        writes what it is (``pid``) and ``state`` and, with ``port``, a door that takes a hello and greets nobody; the
        process it gives back has not exited."""
        from cad._engine import door, record

        def start(script: Path, item):
            claimed = record.claim(item.key)
            held.append(claimed)
            self.addCleanup(claimed.let_go)
            claimed.write(record.RECORD, {"format": "cad worker/1", "pid": pid, "script": str(script)})
            claimed.write(record.STATE, state)
            if port is not None:
                (item.folder / door.PORT).write_text(f"{port} {'0' * 32}\n", encoding="utf-8")
            process = mock.Mock()
            process.poll.return_value = None
            return process

        return start

    def test_a_worker_a_run_started_that_still_loads_its_kernel_past_its_seconds_is_waited_for_the_seconds_said(
            self) -> None:
        from cad._engine import door, record, workers

        script = self.script("slow")
        held: list = []
        said: list[str] = []
        reached: list = []
        with mock.patch.object(workers, "_start", side_effect=self.started_as(
                {"state": "starting", "busySince": None}, held, os.getpid())) as start, \
                mock.patch.object(workers, "START_SECONDS", 1.0), mock.patch.object(workers, "GREETING_SECONDS", 0.5):
            began = time.monotonic()
            run = threading.Thread(target=lambda: reached.append(workers.reach(script, say=said.append)))
            run.start()
            self.addCleanup(run.join, 60)
            # It did not answer within the start's seconds and still starts: waited for, said once, nothing built.
            awaited(lambda: said, what="the run saying what it waits for")
            self.assertGreaterEqual(time.monotonic() - began, 1.0)
            self.assertTrue(run.is_alive(), "it waits for the worker it started")
            self.assertEqual(said, [f"{script}'s worker (pid {os.getpid()}) is starting and has not answered for 1 s: "
                                    "it is waited for; `cad stop` ends it"])
            # Its door opens and its kernel is in: the run is greeted by it, the one start it made.
            [claimed] = held
            opened = door.open_at(claimed.entry.folder, lambda reader, _writer: reader.read())
            self.addCleanup(opened.close)
            claimed.write(record.STATE, {"state": "idle", "busySince": None})
            run.join(60)
        [worker] = reached
        self.assertIsNotNone(worker, workers.last_reason)
        worker.close()
        self.assertEqual(worker.pid, os.getpid())
        start.assert_called_once()
        self.assertEqual(len(said), 1, said)
        self.assertIsNone(workers.last_reason)

    def test_a_worker_a_run_started_that_does_not_answer_and_is_not_at_work_is_given_up_at_the_seconds_said(
            self) -> None:
        import socket

        from cad._engine import door, readers, workers

        # It takes the entry and says it is idle, and its door takes a hello and greets nobody: once the start's
        # seconds are over, the run builds in its own process, with no second wait at that door and nothing ended.
        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listening.close)
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        script = self.script("mute")
        held: list = []
        with mock.patch.object(workers, "_start", side_effect=self.started_as(
                {"state": "idle", "busySince": None}, held, os.getpid(), listening.getsockname()[1])), \
                mock.patch.object(readers, "given_up", side_effect=AssertionError("nothing ended")), \
                mock.patch.object(door, "LOOPBACK", True), mock.patch.object(workers, "START_SECONDS", 1.0), \
                mock.patch.object(workers, "GREETING_SECONDS", 3.0):
            began = time.monotonic()
            self.assertIsNone(workers.reach(script, say=lambda text: self.fail(text)))
            waited = time.monotonic() - began
        self.assertEqual(workers.last_reason, "the worker did not answer within 1 s")
        self.assertGreaterEqual(waited, 1.0)
        self.assertLess(waited, 1.0 + 0.9 * 3.0, "no greeting's wait past the seconds said")
        workers.last_reason = None

    def test_a_worker_that_comes_off_its_work_as_a_hello_waits_is_dialled_again_before_it_is_given_up(self) -> None:
        from cad._engine import readers, workers

        script = self.script("turned")
        dials: list[float] = []

        def dial(_item, timeout=None):  # its door takes the hello, and nothing greets
            dials.append(timeout)
            time.sleep(timeout)

        # At work as the first hello waits; idle once it has not greeted it, and as the next waits; then gone.
        looks = iter([(True, "building", False), (True, None, False), (True, None, False), (False, None, False)])
        said: list[str] = []
        with mock.patch.object(workers, "_dial", side_effect=dial), \
                mock.patch.object(workers, "_look", side_effect=lambda _item: next(looks)), \
                mock.patch.object(readers, "given_up", return_value=True) as given_up, \
                mock.patch.object(workers, "_start", side_effect=OSError("refused")), \
                mock.patch.object(workers, "GREETING_SECONDS", 0.05), mock.patch.object(workers, "TURN_SECONDS", 0.1):
            self.assertIsNone(workers.reach(script, say=said.append))
        self.assertEqual(dials, [0.1, 0.05, 0.05], "a hello at its turn, then one while it is idle, and one after")
        given_up.assert_called_once()
        self.assertEqual(said, [f"{script}'s worker (pid None) was idle and did not answer within 0.05 s: it was "
                                "ended, and a fresh one builds"])
        self.assertEqual(workers.last_reason, "no worker could start: refused")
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
        line = "could not end the worker of /models/arm.py (pid 4242), which did not answer"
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
        self.assertEqual(said, f"could not end the worker of {self.scripts / 'arm.py'} (pid {other.pid}), which did not answer: its "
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

    def test_cad_run_s_prestart_asks_the_entry_s_lock_never_the_door_of_a_worker_that_may_not_greet(self) -> None:
        from cad._engine import record, workers

        # A worker that lives (this process holds its entry) and would greet nobody: no dial, so no wait, and none
        # started; one on its way out is no reason to start none.
        script = self.script("held")
        held = record.claim(workers.key(script, sys.executable, sys.prefix))
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"format": "cad worker/1", "pid": os.getpid(), "script": str(script)})
        held.write(record.STATE, {"state": "building", "busySince": time.time()})
        with mock.patch("cad._engine.workers.subprocess.Popen") as started, \
                mock.patch.object(workers, "_dial", side_effect=AssertionError("no dial")):
            workers.prestart(script, sys.executable, prefix=sys.prefix)
            started.assert_not_called()
            self.assertEqual(workers.main(["--start", str(script)]), 0)
            started.assert_not_called()
            held.write(record.STATE, {"state": "retiring"})
            workers.prestart(script, sys.executable, prefix=sys.prefix)
            started.assert_called_once()

    def test_cad_run_s_prestart_starts_none_for_a_script_its_python_cannot_compile(self) -> None:
        from cad._engine import workers

        # Its program stops at Python's SyntaxError before it asks a build: a worker started for it would only hold a
        # place under the cap until its idle time is up.
        broken = self.script("broken", "from cad import model\n\nprint((\n")
        with mock.patch.object(workers, "_start") as started:
            self.assertEqual(workers.main(["--start", str(broken)]), 0)
            started.assert_not_called()
            self.assertEqual(workers.main(["--start", str(self.script("whole"))]), 0)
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

    def test_an_idle_member_whose_leases_all_read_old_waits_for_one_to_be_renewed_before_it_goes(self) -> None:
        # After the computer sleeps, a holder is paused or the wall clock steps forward, every lease reads old at the
        # member's first look, before its holder's next renewal: it goes only where none is renewed within
        # ``LEASE_GRACE_SECONDS`` of its own clock from that look, and at once where no lease is left.
        from cad._engine import record, worker as serving

        class Member:
            """An idle member as ``goes`` reads one, last used an hour ago, in a folder of its own."""

            def __init__(self, folder: Path) -> None:
                self.folder, self.key, self.ceiling, self.busy, self.idle = folder, folder.name, None, False, 60.0
                self.held = mock.Mock()
                self.held.entry = record.Entry(folder.name, folder)
                self.lock, self.retiring = threading.Lock(), threading.Event()
                self.state = {"state": "idle", "lastUsed": time.time() - 3600, "rssMb": None}

            def set(self, **fields) -> None:
                self.state.update(fields)

            def snapshot(self) -> dict:
                return dict(self.state)

        folder = self.root / ("e" * 16)
        folder.mkdir()
        (folder / record.RECORD).write_text("{}", encoding="utf-8")
        self.assertTrue(serving.goes(Member(folder)), "no lease: nobody watches")
        lease = record.Lease(folder, "page-1")
        lease.renew()
        member = Member(folder)
        self.assertFalse(serving.goes(member), "watched")
        old = time.time() - record.LEASE_SECONDS - 1
        os.utime(lease.path, (old, old))
        self.assertFalse(serving.goes(member), "its lease reads old: its holder may not have renewed it yet")
        member.stale_since -= serving.LEASE_GRACE_SECONDS - 5
        self.assertFalse(serving.goes(member), "within the grace")
        lease.renew()
        self.assertFalse(serving.goes(member), "renewed: watched")
        os.utime(lease.path, (old, old))
        self.assertFalse(serving.goes(member), "old again: the grace counts from this look")
        member.stale_since -= serving.LEASE_GRACE_SECONDS
        self.assertTrue(serving.goes(member), "none renewed within the grace: nobody watches")
        member = Member(folder)
        self.assertFalse(serving.goes(member))
        lease.drop()
        self.assertTrue(serving.goes(member), "its last lease dropped: at once")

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
        # It decided to go before it answered, and said so in the record before its door closed: no run is greeted
        # by it once its answer is read, and a start waits for its entry.
        self.assertIsNone(workers._dial(near.entry), "its door closed before its answer")
        # The run's next build, asked at once, meets it going: built all the same, by the fresh worker that takes
        # its place (or here), never by the one that said it goes and never an error.
        from cad._engine import api

        with redirect_stderr(io.StringIO()):
            built = api.build_script(script, progress=False)
        self.assertTrue(built.ok, built.models)
        self.assertIsNot(built.fresh, False)
        awaited(lambda: not alive(near.pid), what="the worker near its ceiling gone")
        workers.retire_all()
        awaited(lambda: not record.sweep() and not record.entries(), what="the worker that took its place gone")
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


class CeilingTest(WorkerCase):
    """The memory ceiling held from outside the worker (``watchdog``): a build past it inside one call of the kernel,
    during which no thread of the worker's own runs, is ended within two looks of its watchdog and its run told why --
    stopped while it writes a file after its ``.xbf``, which of its files it had written --, and no watchdog outlives
    its worker, however that goes."""

    measured: float | None = None  # what a worker holds once its first build is done, measured once

    def gate(self, script: Path):
        """The gate ``RUN_AWAY`` waits at inside its second call: the listening socket, its port named beside the
        script."""
        import socket

        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listening.close)
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        listening.settimeout(120)
        (script.parent / "gate").write_text(str(listening.getsockname()[1]), encoding="utf-8")
        return listening

    def loaded(self) -> float:
        """What a worker holds once its first build is done, by the measure its ceiling is judged by: a worker of its
        own built once and retired."""
        from cad._engine import record

        if CeilingTest.measured is None:
            script = self.script("measured")
            worker = self.reached(script)
            worker.request(self.order(worker, script))
            [item] = record.entries()
            CeilingTest.measured = float((item.state() or {})["rssMb"])
            worker.request({"op": "retire"})
            awaited(lambda: not alive(worker.pid), what="the measuring worker gone")
            record.sweep()
        return CeilingTest.measured

    def watchdog_of(self, worker) -> int:
        """The process of ``worker``'s watchdog, as its state names it: alive."""
        from cad._engine import record

        item = record.entry(worker.key)
        awaited(lambda: (item.state() or {}).get("watchdog"), what="its watchdog started")
        pid = (item.state() or {})["watchdog"]
        self.assertTrue(alive(pid), "its watchdog runs beside it")
        return pid

    def run_away(self, text: str) -> tuple:
        """A worker whose build grows 400 MB inside native calls, held to a ceiling 200 MB over what a worker holds
        once its first build is done: what its run reads (an answer, or ``WorkerLost``), how long after the model
        reached its gate, the ceiling, the script, the worker and its watchdog's process."""
        from cad._engine import workers

        ceiling = round(self.loaded()) + 200
        script = self.script("runaway", text)
        (script.parent / "grows").write_text("400", encoding="utf-8")
        listening = self.gate(script)
        worker = self.reached(script, CAD_WORKER_CEILING_MB=str(ceiling))
        watched = self.watchdog_of(worker)
        outcome: list = []

        def build() -> None:
            try:
                outcome.append(worker.request(self.order(worker, script)))
            except workers.WorkerLost as lost:
                outcome.append(lost)

        one = threading.Thread(target=build, daemon=True)
        one.start()
        held, _address = listening.accept()  # at its gate: its calls begin
        self.addCleanup(held.close)
        began = time.monotonic()
        one.join(30)
        if one.is_alive():
            held.sendall(b"1")  # its call let go, so no build stays behind the test
            one.join(60)
            self.fail("a build past its ceiling inside one native call ran on for 30 s")
        return outcome[0], time.monotonic() - began, ceiling, script, worker, watched

    def test_a_build_past_its_ceiling_inside_one_call_of_the_kernel_is_stopped_from_outside_and_said(self) -> None:
        from cad._engine import record, watchdog, workers

        lost, took, ceiling, _script, worker, watched = self.run_away(RUNAWAY)
        self.assertIsInstance(lost, workers.WorkerLost, lost)
        self.assertEqual(lost.reason, "over_memory")
        self.assertRegex(str(lost), rf"^the worker passed its memory ceiling during the build \(\d+ MB of {ceiling} "
                                    r"MB, CAD_WORKER_CEILING_MB\) and was stopped: the model needs less memory, or a "
                                    r"higher ceiling$")
        self.assertLess(took, 3 * watchdog.CEILING_SECONDS + 5, "within two looks of its watchdog")
        awaited(lambda: not alive(worker.pid) and not alive(watched), 15, "the worker and its watchdog gone")
        record.sweep()

    def test_a_build_stopped_while_it_writes_a_file_after_its_xbf_says_which_it_had_written(self) -> None:
        from cad._engine import record, workers

        lost, _took, ceiling, script, worker, watched = self.run_away(RUNAWAY_STEP)
        self.assertIsInstance(lost, workers.WorkerLost, lost)
        self.assertEqual(lost.reason, "over_memory")
        self.assertRegex(str(lost), rf"^the worker passed its memory ceiling while writing runaway\.step \(\d+ MB of "
                                    rf"{ceiling} MB, CAD_WORKER_CEILING_MB\) and was stopped after writing "
                                    r"runaway\.xbf: the model needs less memory, or a higher ceiling$")
        # What the run says is what the disk holds: the build's document, written whole, and no STEP.
        self.assertTrue((script.parent / "runaway.xbf").is_file())
        self.assertFalse((script.parent / "runaway.step").exists())
        awaited(lambda: not alive(worker.pid) and not alive(watched), 15, "the worker and its watchdog gone")
        record.sweep()

    def test_no_watchdog_outlives_its_worker_however_the_worker_goes(self) -> None:
        from cad._engine import record, workers

        def gone(worker, watched: int, how: str) -> None:
            awaited(lambda: not alive(worker.pid) and not alive(watched), 15, f"a {how} worker's watchdog gone")

        retired = self.reached(self.script("retired"))
        watched = self.watchdog_of(retired)
        retired.request({"op": "retire"})
        gone(retired, watched, "retired")
        stopped = self.reached(self.script("stopped"))
        watched = self.watchdog_of(stopped)
        self.assertIsNotNone(workers.end(stopped.pid, stopped.mark), "ended as `cad stop` ends one that does not go")
        gone(stopped, watched, "stopped")
        killed = self.reached(self.script("killed"))
        watched = self.watchdog_of(killed)
        os.kill(killed.pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
        gone(killed, watched, "killed")
        script = self.script("crash", CRASH)
        crashed = self.reached(script)
        watched = self.watchdog_of(crashed)
        with self.assertRaises(workers.WorkerLost):
            crashed.request(self.order(crashed, script))
        gone(crashed, watched, "crashed")
        record.sweep()

    def test_a_run_whose_worker_its_watchdog_ended_reads_why_whatever_else_the_record_says(self) -> None:
        # The watchdog's word, written before it ends the worker, is what the run reads once its connection ends: over
        # a mark to retire (``cad stop`` asked it while it built), and over a state that says nothing of it.
        from cad._engine import record, workers

        held = record.claim("e" * 16)
        self.addCleanup(held.let_go)
        held.write(record.RECORD, {"format": "cad worker/1", "pid": 4242})
        held.write(record.STATE, {"state": "building", "overMemory": False})
        (held.entry.folder / record.RETIRING).touch()
        self.assertTrue(workers.retired(held.entry, 4242), "a mark to retire alone: the retiring refusal")
        record.write_json(held.entry.folder / record.CEILING,
                          {"member": "worker", "used": 900, "ceiling": 800, "before": 400, "writing": "arm.step",
                           "written": ["arm.xbf", "arm.glb"]})
        self.assertFalse(workers.retired(held.entry, 4242))
        lost = workers.lost(held.entry)
        self.assertEqual(lost.reason, "over_memory")
        self.assertEqual(str(lost), "the worker passed its memory ceiling while writing arm.step (900 MB of 800 MB, "
                                    "CAD_WORKER_CEILING_MB) and was stopped after writing arm.xbf and arm.glb: the "
                                    "model needs less memory, or a higher ceiling")
        self.assertEqual(workers.over_memory({"member": "reader", "used": 900, "ceiling": 800}),
                         "the reader passed its memory ceiling during its read (900 MB of 800 MB, "
                         "CAD_WORKER_CEILING_MB) and was stopped: reading its file needs a higher ceiling")
        # The member dead (its lock let go, its folder left): the next to take the entry starts with none of it.
        held.handle.close()
        again = record.claim("e" * 16)
        self.addCleanup(again.let_go)
        self.assertFalse((again.entry.folder / record.CEILING).exists())


# A member of the record as far as its watchdog knows it: its watchdog started, told its build writes ``part.glb``
# after ``part.xbf``, then past its ceiling inside native calls that keep the interpreter (``RUN_AWAY``'s, a sleep
# where the gate was).
WATCHED = """\
    import ctypes
    import os
    import sys

    from cad._engine import watchdog

    folder, ceiling, grows = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]) * 2**20
    watch = watchdog.Watch(folder, ceiling, "worker")
    print(watch.start(folder), flush=True)
    watch.tell(watched=True, before=None, loaded=50, ready=True, writing="part.glb", written=["part.xbf"])
    own = ctypes.PyDLL("msvcrt") if os.name == "nt" else ctypes.PyDLL(None)
    own.memset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
    block = (ctypes.c_char * grows)()
    print("in the call", flush=True)
    own.memset(block, 1, grows)
    if os.name == "nt":
        ctypes.PyDLL("kernel32").Sleep(60000)
    else:
        own.sleep(60)
"""


class WatchdogTest(unittest.TestCase):
    """A member's watchdog by itself (``watchdog``): past the ceiling at two looks in a row, inside one native call, it
    writes why and says so before it ends the member; where none watches -- none could start, or it went -- the
    member's own thread does, and never while one does."""

    def test_a_member_past_its_ceiling_inside_one_native_call_is_ended_after_two_looks_why_written_first(self) -> None:
        import json

        from cad._engine import record, watchdog

        folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-watched-")))
        self.addCleanup(shutil.rmtree, folder, True)
        member = subprocess.Popen([sys.executable, "-c", textwrap.dedent(WATCHED), str(folder), "150", "300"],
                                  stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.addCleanup(lambda: member.poll() is None and member.kill())
        self.addCleanup(member.stdout.close)
        watched = int(member.stdout.readline())
        self.assertEqual(member.stdout.readline().strip(), "in the call")
        began = time.monotonic()
        ended = member.wait(30)
        self.assertLess(time.monotonic() - began, 3 * watchdog.CEILING_SECONDS + 3, "within two looks")
        self.assertEqual(ended, watchdog.OVER_MEMORY if os.name == "nt" else -signal.SIGKILL)
        passed = json.loads((folder / record.CEILING).read_text(encoding="utf-8"))
        self.assertGreater(passed.pop("used"), 150)
        passed.pop("at")
        self.assertEqual(passed, {"member": "worker", "ceiling": 150, "before": 50, "writing": "part.glb",
                                  "written": ["part.xbf"]})
        self.assertRegex((folder / record.STDERR).read_text(encoding="utf-8"),
                         r"^cad: the build passed the memory ceiling \(\d+ MB of 150 MB, CAD_WORKER_CEILING_MB\): the "
                         r"worker stops\n$")
        awaited(lambda: not alive(watched), 10, "its watchdog gone with it")

    def test_where_no_watchdog_watches_the_member_watches_itself_and_never_beside_one(self) -> None:
        from cad._engine import watchdog, worker

        folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-watched-")))
        self.addCleanup(shutil.rmtree, folder, True)
        huge = 2.0**40  # a watchdog of this test's own process: never past it
        self.assertIsNone(watchdog.Watch(folder, None, "worker").start(str(folder)), "no ceiling: none starts")
        refused = watchdog.Watch(folder, huge, "worker")
        with mock.patch("subprocess.Popen", side_effect=OSError("refused")):
            self.assertIsNone(refused.start(str(folder)))
        self.assertTrue(refused.absent.is_set(), "none could start: the member watches itself")
        ended = watchdog.Watch(folder, huge, "worker")
        pid = ended.start(str(folder))
        self.assertTrue(alive(pid))
        ended.end()
        self.assertFalse(alive(pid), "ended as its member goes")
        self.assertFalse(ended.absent.is_set())
        # Its own thread waits while a watchdog watches, and watches once that one is gone.
        gone = watchdog.Watch(folder, huge, "worker")
        pid = gone.start(str(folder))
        self.addCleanup(gone.end)
        stops: list[float] = []

        class Stopped(Exception):
            pass

        def stop(used: float, _ceiling: float) -> None:
            stops.append(used)
            raise Stopped

        def watching() -> None:
            try:
                worker.watch_ceiling(lambda: True, stop, 1.0, gone)
            except Stopped:
                pass

        threading.Thread(target=watching, daemon=True).start()
        time.sleep(3 * worker.CEILING_SECONDS)
        self.assertEqual(stops, [], "watched from outside: its own thread does not")
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows: TerminateProcess
        self.assertTrue(gone.absent.wait(10), "its watchdog gone while it lives")
        awaited(lambda: stops, 10, "the member's own thread watching")

    def test_a_build_is_watched_but_while_it_writes_its_xbf_and_once_its_files_are_written(self) -> None:
        # A stop there would leave the run told its build was stopped where the disk holds that build's document.
        from types import SimpleNamespace

        from cad._engine.worker import Serving

        told: list[dict] = []
        ready = threading.Event()
        ready.set()
        member = SimpleNamespace(busy=False, before=300, loaded=420, kernel_ready=ready, written=[], writing=None,
                                 files_done=False, watch=SimpleNamespace(tell=lambda **said: told.append(said)))
        member.watching = lambda ready=None: Serving.watching(member, ready)

        def said() -> tuple:
            return told[-1]["watched"], told[-1]["writing"], told[-1]["written"]

        member.busy = True
        Serving.watching(member)
        self.assertEqual(said(), (True, None, []), "its body")
        for frame, now in (({"stage": "body", "detail": "arm"}, (True, None, [])),
                           ({"stage": "write", "detail": "arm.xbf"}, (False, "arm.xbf", [])),
                           ({"stage": "write", "detail": "arm.step"}, (True, "arm.step", ["arm.xbf"])),
                           ({"stage": "body", "detail": "hand"}, (True, None, ["arm.xbf", "arm.step"])),
                           ({"stage": "write", "detail": "hand.xbf"}, (False, "hand.xbf", ["arm.xbf", "arm.step"])),
                           (None, (False, None, ["arm.xbf", "arm.step", "hand.xbf"]))):
            with self.subTest(frame=frame):
                Serving.wrote_to(member, frame)
                self.assertEqual(said(), now)
        self.assertEqual({key: told[-1][key] for key in ("before", "loaded", "ready")},
                         {"before": 300, "loaded": 420, "ready": True})
        member.busy = False
        Serving.watching(member)
        self.assertEqual(said(), (False, None, []), "idle: its next build's files from nothing")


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
        told: list = []

        class Ready(threading.Event):
            def set(self) -> None:
                at_ready.append(member.loaded)
                super().set()

        def watching(ready: bool | None = None) -> None:
            told.append((member.loaded, ready, member.kernel_ready.is_set()))

        member = SimpleNamespace(kernel_ready=Ready(), before=200, loaded=None, lock=threading.Lock(),
                                 state={"state": "starting"}, set=lambda **fields: None, watching=watching)
        self.assertEqual(Serving.held_before(member, 443.0), 443, "passed while the kernel loads: what it holds then")
        with mock.patch.object(worker, "_has_kernel", return_value=False), \
                mock.patch.object(worker, "footprint_mb", return_value=449.0):
            Serving.load(member)
        self.assertEqual(at_ready, [449], "measured before a build waiting for the kernel can go on")
        self.assertEqual(told, [(449, True, False)], "and its watchdog, which stops it from outside, told so first")
        before = Serving.held_before(member, 443.0)
        self.assertEqual(before, 449)
        self.assertIn("the ceiling is below what a worker holds before it builds anything (about 449 MB)",
                      workers.over_memory({"used": 443, "ceiling": 359, "before": before}))
        self.assertEqual(Serving.held_before(SimpleNamespace(kernel_ready=member.kernel_ready, before=None, loaded=None),
                                             443.0), None, "nothing measured: nothing said of it")


class DefaultCeilingTest(unittest.TestCase):
    """The default memory ceiling and a manufacturing check's default limit (``worker.memory_ceiling_mb``,
    ``check_memory_mb``): shares of the memory the process may use -- on Linux the least of the machine's and its
    control groups' limits, past which the system ends a process with no word --, never all of it."""

    def test_a_control_group_s_limit_is_read_from_the_process_s_own_group_up(self) -> None:
        from cad._engine import worker

        with tempfile.TemporaryDirectory() as folder:
            listed, mounted = Path(folder) / "cgroup", Path(folder) / "fs"

            def limit(path: str, text: str) -> None:
                where = mounted / path
                where.parent.mkdir(parents=True, exist_ok=True)
                where.write_text(text, encoding="ascii")

            def read() -> float | None:
                return worker._cgroup_mb(str(listed), str(mounted))

            # v2: the least of its group's and of each group above it; "max" sets none.
            listed.write_text("0::/system.slice/app.service\n", encoding="utf-8")
            limit("system.slice/app.service/memory.max", "max\n")
            self.assertIsNone(read())
            limit("system.slice/memory.max", f"{2 * 2**30}\n")
            self.assertEqual(read(), 2048.0)
            limit("system.slice/app.service/memory.max", f"{3 * 2**30}\n")
            self.assertEqual(read(), 2048.0)
            # A container's own namespace: its group is the mount's root.
            listed.write_text("0::/\n", encoding="utf-8")
            limit("memory.max", f"{2**30}\n")
            self.assertEqual(read(), 1024.0)
            # v1, its group named outside the mount (an older container's): the memory controller's root.
            listed.write_text("12:pids:/docker/abc\n4:memory:/docker/abc\n", encoding="utf-8")
            limit("memory/memory.limit_in_bytes", f"{512 * 2**20}\n")
            self.assertEqual(read(), 512.0)
            listed.unlink()
            self.assertIsNone(read(), "no group listed: none")

    def test_the_defaults_are_shares_of_the_memory_the_process_may_use_never_all_of_it(self) -> None:
        from cad._engine import worker

        unset = {"CAD_WORKER_CEILING_MB": ""}  # set, so no earlier spelling is read: the default
        table = [
            # (the machine's memory, its control group's limit, the ceiling, a check's limit), in MiB
            (16384.0, None, 8192.0, 4096.0),     # half of it, and a quarter
            (8192.0, None, 4096.0, 2048.0),
            (4096.0, None, 3072.0, 2048.0),      # the floors would be all of it, and half: three quarters, and half
            (65536.0, 2048.0, 1536.0, 1024.0),   # a 2 GB container on a 64 GB machine: shares of its 2 GB
            (65536.0, 16384.0, 8192.0, 4096.0),
            (None, None, None, None),            # neither says
        ]
        for physical, limit, ceiling, check in table:
            with self.subTest(physical=physical, limit=limit), mock.patch.dict(os.environ, unset), \
                    mock.patch.object(worker, "_physical_mb", return_value=physical), \
                    mock.patch.object(worker, "_cgroup_mb", return_value=limit):
                self.assertEqual(worker.memory_ceiling_mb(), ceiling)
                self.assertEqual(worker.check_memory_mb(), check)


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


class CollectTest(unittest.TestCase):
    """The worker collects once idle (``worker.run_line``): ``COLLECT_IDLE`` after a build, so a script's next call
    never waits on the collection its last left, and ``COLLECT_IDLE_PREVIEW`` after a preview, so a drag's next value
    never lands on one."""

    def test_a_preview_s_collection_waits_for_the_drag_to_stop_and_a_build_s_does_not(self) -> None:
        import gc
        import queue
        from types import SimpleNamespace

        from cad._engine import serve, worker

        jobs: "queue.Queue" = queue.Queue()
        events: list[tuple[str, float]] = []
        serving = SimpleNamespace(jobs=jobs, kernel_ready=threading.Event(), retiring=threading.Event(),
                                  tend=lambda: False,
                                  run=lambda job: events.append((job.request["op"], time.monotonic())))
        line = threading.Thread(target=worker.run_line, args=(serving,), daemon=True)
        with mock.patch.object(gc, "collect", side_effect=lambda: events.append(("collect", time.monotonic()))), \
                mock.patch.object(gc, "disable"), mock.patch.object(serve, "_give_back"), \
                mock.patch.object(worker, "COLLECT_IDLE", 0.2), mock.patch.object(worker, "COLLECT_IDLE_PREVIEW", 1.0):
            line.start()
            for op in ("preview", "preview"):  # a drag: values 0.4 s apart, none of them collected after
                jobs.put(SimpleNamespace(request={"op": op}))
                time.sleep(0.4)
            deadline = time.monotonic() + 30
            while not any(name == "collect" for name, _ in events) and time.monotonic() < deadline:
                time.sleep(0.02)
            jobs.put(SimpleNamespace(request={"op": "build"}))
            while sum(name == "collect" for name, _ in events) < 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            serving.retiring.set()
            jobs.put(None)
            line.join(30)
        self.assertEqual([name for name, _ in events], ["preview", "preview", "collect", "build", "collect"])
        (_, dragged), (_, collected), (_, built), (_, after) = events[1:]
        self.assertGreaterEqual(collected - dragged, 1.0, "a preview's collection waits for the drag to stop")
        self.assertGreaterEqual(after - built, 0.2)
        self.assertLess(after - built, 1.0, "a build's collection does not wait as long")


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

        ended = re.escape(f"ended the worker of {self.scripts / 'arm.py'}") + r" \(pid {}\) by force, which did not answer: (terminated|killed)"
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
        leg_script = str(self.scripts / "leg.py")  # by its absolute path
        [leg] = [line for line in lines if line.startswith(f"  {leg_script}")]
        self.assertRegex(leg, rf"{re.escape(leg_script)}\s+{odd.pid}\s+building\s+(-|\d+\.\d GB)\s+idle 0s$", "nothing of its own")
        with mock.patch.object(workers, "STOP_GRACE_SECONDS", 0.2):
            code, printed = self.said(engine_verbs._stop, workers=True, json=False)
        self.assertEqual(code, 1, printed)
        self.assertIn(f"could not end the worker of {'a' * 16} (pid unknown), which did not answer: its record cannot "
                      f"be read, so nothing says which process it is, and cad signals none; end the process whose "
                      f"command names {'a' * 16} yourself", printed)
        for member, name in ((odd, "leg.py"), (whole, "hip.py")):
            self.assertRegex(printed, rf"ended the worker of {re.escape(str(self.scripts / name))} \(pid {member.pid}\) by force")
            member.wait(60)
        self.assertIsNone(broken.poll(), "nothing says which process it is: nothing signalled")
        broken.kill()
        broken.wait(60)
        awaited(lambda: record.sweep() == ["a" * 16] or not record.entries(), what="the broken entry swept once dead")
        self.assertEqual(record.entries(), [])


if __name__ == "__main__":
    unittest.main()
