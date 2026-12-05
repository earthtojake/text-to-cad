"""A script's worker over its door (``cad._engine.worker --serve``, ``cad._engine.workers``), against a real worker
process: a build and its relayed prints, no read answered (a ``read`` is an unknown request), ``cad run``'s prestart where the worker answers already, one line of builds in the order asked, a preview and a ``parameters``
question answered while a build runs, a run that waits its turn for a worker that does not greet while it is at work and gives up one that is idle, ``retire``, a build that crosses its worker's going, the exit of an idle worker nobody watches, a worker's memory as its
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
            self.assertRegex(said[0], rf"^endless\.py's worker \(pid {worker.pid}\) is still in a build it began \d+ s "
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
        self.assertRegex(lines()[0], rf"^cad: held\.py's worker \(pid {first.pid}\) is still in a build it began \d+ s "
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
                         [f"cad: gated.py's worker (pid {worker.pid}) was idle and did not answer within 0.5 s: it was "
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
            self.assertEqual(said, [f"slow.py's worker (pid {os.getpid()}) is starting and has not answered for 1 s: "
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
        self.assertEqual(said, ["turned.py's worker (pid None) was idle and did not answer within 0.05 s: it was "
                                "ended, and a fresh one builds"])
        self.assertEqual(workers.last_reason, "no worker could start: refused")
        workers.last_reason = None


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
            rows = [{"pid": os.getpid(), "rssMb": 10}]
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


if __name__ == "__main__":
    unittest.main()
