"""cad's own update outside a person's ask: the hourly check any ``cad`` process starts (``update_check``), the lock
every ``cad`` command holds while it runs and the update's switch takes (``in_use``), and the viewer's pages in view,
which the switch waits on (``auto_update_helper.quiet``).

Real processes, real locks and a real viewer's event sockets, each in folders of the test's own; every step awaits
what it asserts (a line a process says, a lock taken, a count the viewer reports), and nothing sleeps for a time.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.event_socket import Socket
from tests.python.support.paths import SOURCE_PATH, add_sources

SRC = add_sources()

from cad._update import newest as updates  # noqa: E402
from cad._update import auto as auto_update, updater as helper, in_use, check as update_check  # noqa: E402

# How long any one awaited condition may take before the test fails.
PATIENCE = 60.0

# A command's hold, as ``cad._cli`` takes it: it says ``waiting`` where the switch holds the lock, then
# ``held`` (or ``none``), and lets go as it ends, at a line on its stdin.
HOLDER = """import sys
from cad._update import in_use
held = in_use.hold(waiting=lambda: print("waiting", flush=True))
print("held" if held else "none", flush=True)
sys.stdin.readline()
"""

# A real ``cad`` command line (``cad._cli.main``), its work stood in by one that says ``running`` and ends at a
# line on its stdin. It says ``start <pid>`` first, each time it starts: a command run again by ``exec`` says it twice,
# with one pid; and ``waiting`` where its hold waits for the switch. ``sys.argv[1:]`` is the command line, read as
# ``cad`` reads its own (``main()``).
COMMAND = """import os, sys
print("start", os.getpid(), flush=True)
import cad._cli as cli
from cad._update import in_use

hold = in_use.hold

def said(*, waiting=None, seconds=None):
    def told():
        print("waiting", flush=True)
        if waiting is not None:
            waiting()
    return hold(waiting=told, seconds=seconds)

in_use.hold = said

def work(*_arguments):
    print("running", flush=True)
    sys.stdin.readline()
    return 0

cli._command = work
sys.exit(cli.main())
"""


class Process:
    """A Python process of the test's own (``code``, the sources on its path), read line by line on stdout."""

    def __init__(self, code: str, env: dict[str, str], *argv: str) -> None:
        self.process = subprocess.Popen([sys.executable, "-c", code, *argv], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                        env={**env, "PYTHONPATH": SOURCE_PATH})
        self.lines: list[str] = []

    def said(self, wanted: str) -> list[str]:
        """The lines up to the first that starts with ``wanted``, awaited: a process that ends first fails."""
        while True:
            line = self.process.stdout.readline()
            if not line:
                self.process.wait(PATIENCE)
                raise AssertionError(f"it ended before saying {wanted!r}: {self.lines}\n{self.process.stderr.read()}")
            self.lines.append(line.rstrip("\n"))
            if line.startswith(wanted):
                return self.lines

    def end(self) -> tuple[int, str]:
        """A line on its stdin, which ends it; its exit code and stderr, awaited."""
        _out, err = self.process.communicate("\n", timeout=PATIENCE)
        return self.process.returncode, err

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.communicate(timeout=PATIENCE)


class LockTest(unittest.TestCase):
    """The lock (``in_use``): held shared by every command as it runs, taken exclusively by the switch."""

    def setUp(self) -> None:
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(shutil.rmtree, self.engine, True)
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, True)
        given = {"CAD_RUNTIME_DIR": str(self.engine), "CAD_STATE_DIR": str(self.state / "state")}
        patch = mock.patch.dict(os.environ, given)
        patch.start()
        self.addCleanup(patch.stop)
        self.env = {key: value for key, value in os.environ.items() if key != auto_update.WORKER_ENV}

    def start(self, code: str, *argv: str, env: dict[str, str] | None = None) -> Process:
        process = Process(code, env or self.env, *argv)
        self.addCleanup(process.close)
        return process

    def switch(self) -> tuple[threading.Thread, threading.Event, threading.Event]:
        """The switch's hold taken on a thread: ``(thread, waited, held)``; it lets go once ``held`` is set."""
        waited, held = threading.Event(), threading.Event()

        def take() -> None:
            with in_use.held_off(waiting=waited.set):
                held.set()

        thread = threading.Thread(target=take, daemon=True)
        thread.start()
        return thread, waited, held

    def test_a_running_command_holds_off_the_switch_until_it_ends_and_commands_never_hold_off_each_other(self) -> None:
        first, second = self.start(HOLDER), self.start(HOLDER)
        self.assertEqual(first.said("held")[-1], "held")
        self.assertEqual(second.said("held"), ["held"], "a second command takes it beside the first, at once")
        thread, waited, held = self.switch()
        self.assertTrue(waited.wait(PATIENCE), "the switch waits")
        self.assertEqual(second.end(), (0, ""))
        self.assertFalse(held.is_set(), "one command still runs: the switch still waits")
        self.assertEqual(first.end(), (0, ""))
        self.assertTrue(held.wait(PATIENCE), "no command runs: the switch takes it")
        thread.join(PATIENCE)

    def test_a_command_that_starts_during_the_switch_waits_for_its_end_alone(self) -> None:
        with in_use.held_off(waiting=lambda: self.fail("no command runs: nothing to wait for")):
            command = self.start(HOLDER)
            self.assertEqual(command.said("waiting"), ["waiting"])
        self.assertEqual(command.said("held"), ["waiting", "held"], "the switch ended: it runs")
        self.assertEqual(command.end(), (0, ""))

    def test_a_holder_that_dies_lets_the_lock_go(self) -> None:
        command = self.start(HOLDER)
        command.said("held")
        command.process.kill()
        command.process.wait(PATIENCE)
        waited: list[bool] = []
        with in_use.held_off(waiting=lambda: waited.append(True)):
            pass
        self.assertEqual(waited, [], "the system let it go with the process: taken at once")

    def test_where_the_lock_cannot_be_had_a_command_runs_and_says_nothing(self) -> None:
        """An engine folder that is a file (as a sandbox refusing it shows): ``cad`` runs, holds nothing, says
        nothing of it; the switch is told it cannot take the lock (``OSError``), and goes on without it."""
        blocked = self.state / "blocked"
        blocked.write_text("", encoding="utf-8")
        env = {**self.env, "CAD_RUNTIME_DIR": str(blocked)}
        command = self.start(COMMAND, "status", env=env)
        self.assertEqual(command.said("running")[1:], ["running"])
        self.assertEqual(command.end(), (0, ""))
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(blocked)}):
            self.assertIsNone(in_use.hold())
            with self.assertRaises(OSError), in_use.held_off():
                pass

    def test_a_cad_command_holds_it_as_it_runs_and_the_update_and_bridge_commands_never_do(self) -> None:
        command = self.start(COMMAND, "status")
        command.said("running")
        thread, waited, held = self.switch()
        self.assertTrue(waited.wait(PATIENCE), "`cad status` runs: the switch waits")
        self.assertEqual(command.end(), (0, ""))
        self.assertTrue(held.wait(PATIENCE))
        thread.join(PATIENCE)
        for name in sorted(in_use.UNHELD):
            with self.subTest(name):
                command = self.start(COMMAND, name)
                command.said("running")
                taken: list[bool] = []
                with in_use.held_off(waiting=lambda: taken.append(False)):
                    taken.append(True)
                self.assertEqual(taken, [True], f"`cad {name}` holds nothing: the switch never waits on it")
                self.assertEqual(command.end()[0], 0)

    def test_what_the_update_runs_during_its_switch_never_waits_on_it(self) -> None:
        """The switch holds the lock while the worker checks the release it installed: ``cad --version`` (which every
        release's worker runs), any command the worker runs (``auto_update.WORKER_ENV``), and ``cad server start``
        and ``cad setup --engine-update`` (``UNHELD``: the starts earlier releases' workers and bridges run) run at
        once."""
        with in_use.held_off():
            done = subprocess.run([sys.executable, "-m", "cad._cli", "--version"], capture_output=True, text=True,
                                  timeout=PATIENCE, env={**self.env, "PYTHONPATH": SOURCE_PATH})
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertTrue(done.stdout.startswith("cad "), done.stdout)
            for argv, env in ((["status"], {**self.env, auto_update.WORKER_ENV: "1.0"}),
                              (["server", "start"], self.env), (["setup", "--engine-update"], self.env)):
                with self.subTest(argv=argv):
                    command = self.start(COMMAND, *argv, env=env)
                    self.assertEqual([line.split()[0] for line in command.said("running")], ["start", "running"])
                    self.assertEqual(command.end(), (0, ""))

    @unittest.skipIf(os.name == "nt", "Windows has no exec: a command waiting on the switch is in the environment it stops")
    def test_a_command_that_waited_for_the_switch_runs_again_whole_on_the_release_it_installed(self) -> None:
        """On macOS and Linux a command that started during the switch, and so may have read files of the release
        before, runs again from its start once the switch ends (``exec``: the same process), all of it on the release
        installed; one that never waited runs once."""
        once = self.start(COMMAND, "status")
        once.said("running")
        self.assertEqual(once.end(), (0, ""))
        self.assertEqual([line.split()[0] for line in once.lines], ["start", "running"])
        with in_use.held_off():
            command = self.start(COMMAND, "status")
            first = command.said("waiting")[0]
        lines = command.said("running")
        self.assertEqual([line.split()[0] for line in lines], ["start", "waiting", "start", "running"], lines)
        self.assertEqual(lines[2], first, "the same process, run again")
        self.assertEqual(command.end(), (0, ""))

    @unittest.skipIf(os.name == "nt", "Windows has no exec: the switch stops a command waiting with the rest")
    def test_a_command_started_with_its_standard_output_closed_runs_again_after_the_switch_all_the_same(self) -> None:
        # As some schedulers and service wrappers start a command: Python's standard output is None.
        import cad._cli as cli

        held = mock.Mock()

        def hold(*, waiting=None, seconds=None):
            if waiting is not None:
                waiting()  # the switch held the lock: this command waited for it
            return held

        with mock.patch.object(in_use, "hold", hold), mock.patch.object(sys, "stdout", None), \
                mock.patch.object(cli.os, "execv", side_effect=OSError("no exec here")) as execv:
            self.assertIs(cli._in_use("status", whole=True), held)
        execv.assert_called_once()

    def test_a_command_the_cad_app_runs_waits_for_the_switch_a_bounded_time_then_says_so(self) -> None:
        """A verb tool's command the CAD app runs (``cad._cli.main``'s ``app``) answers its agent within the minute
        an agent app gives a tool call: where the switch holds the lock past ``in_use.APP_WAIT_SECONDS``, it answers
        that cad is switching, a failure the agent acts on, and holds nothing."""
        import cad._cli as cli
        from cad._envs import base
        from cad._update import launch

        answered: list[tuple[int, str]] = []

        def command() -> None:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["status", "--json"], app=True)
            answered.append((code, out.getvalue()))

        with mock.patch.object(in_use, "APP_WAIT_SECONDS", 0.3), mock.patch.object(launch, "APP", False), \
                mock.patch.object(base, "WAIT", None), mock.patch.object(cli, "_command", return_value=0) as ran:
            with in_use.held_off():
                thread = threading.Thread(target=command, daemon=True)
                thread.start()
                thread.join(PATIENCE)
                self.assertFalse(thread.is_alive(), "it waited for the switch as long as that took")
            thread.join(PATIENCE)
        ran.assert_not_called()
        code, out = answered[0]
        self.assertEqual((code, json.loads(out)), (1, {
            "ok": False, "reason": "failed",
            "error": "cad's own update is switching this computer's cad to another release, and cad status waited "
                     "1 s for it to end: try again in a minute"}))
        # Once the switch has ended it runs, as any command does.
        with mock.patch.object(launch, "APP", False), mock.patch.object(base, "WAIT", None), \
                mock.patch.object(cli, "_command", return_value=0) as ran:
            self.assertEqual(cli.main(["status", "--json"], app=True), 0)
        ran.assert_called_once()

    @unittest.skipIf(os.name == "nt", "Windows has no exec: `cad run` holds it while its program runs")
    def test_a_program_cad_run_execs_holds_nothing_of_it(self) -> None:
        """``cad run`` replaces itself with its program on macOS and Linux (``execv``): the lock's file, opened as
        Python opens every file, is closed by the exec, so the switch never waits on the program, which runs from
        an environment of its own. (On Windows ``cad run`` holds it for its program's whole run: the generic
        command's case above.)"""
        execs = HOLDER.replace('sys.stdin.readline()\n', 'import os\nos.execv(sys.executable, [sys.executable, "-c", '
                               '"import sys; print(\'program\', flush=True); sys.stdin.readline()"])\n')
        program = self.start(execs)
        program.said("program")
        taken: list[bool] = []
        with in_use.held_off(waiting=lambda: taken.append(False)):
            taken.append(True)
        self.assertEqual(taken, [True])
        self.assertEqual(program.end(), (0, ""))


class CheckTest(unittest.TestCase):
    """The hourly check's start (``update_check.begin``), by the one rule every ``cad`` process follows."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.tmp / "state"
        self.state.mkdir()
        # A release's install, so the check is on: no CI, no development build, not turned off.
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(shutil.rmtree, self.engine, True)
        given = {"CAD_STATE_DIR": str(self.state), "CAD_RUNTIME_DIR": str(self.engine),
                 "CAD_INSTALLATION_VERSION": "0.1.0", "CI": "", "CAD_UPDATE_CHECK": ""}
        patch = mock.patch.dict(os.environ, given)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(auto_update.WORKER_ENV, None)
        self.started: list[list[str]] = []

    def checked(self, at: float | None) -> None:
        """The last check, an hour or more ago or not (``at``: when; None, never)."""
        (self.state / updates.FILE).write_text(json.dumps({} if at is None else {"checked": at}), encoding="utf-8")

    def begin(self, sandboxed: bool = False) -> bool:
        with mock.patch("cad._engine.client._sandboxed", return_value=sandboxed):
            return update_check.begin(start=self.started.append)

    def test_an_hour_old_check_starts_one_and_a_second_within_the_hour_starts_none(self) -> None:
        self.checked(time.time() - updates.CHECK_SECONDS - 1)
        self.assertTrue(self.begin())
        self.assertEqual(self.started, [[sys.executable, "-P", "-m", update_check.MODULE]])
        self.assertFalse(self.begin(), "within the hour")
        self.assertEqual(len(self.started), 1)
        self.checked(None)
        self.assertTrue(self.begin(), "never checked: due")
        self.checked(time.time() - 60)
        self.assertFalse(self.begin(), "a minute old")

    def test_inside_a_sandbox_nothing_is_started_nor_said_nor_written(self) -> None:
        self.checked(None)
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            self.assertFalse(self.begin(sandboxed=True))
        self.assertEqual((self.started, err.getvalue(), out.getvalue()), ([], "", ""))
        self.assertEqual(json.loads((self.state / updates.FILE).read_text(encoding="utf-8")), {}, "the hour untaken")
        self.assertTrue(self.begin(), "outside it, the next process starts it")

    def test_a_process_of_the_update_s_own_starts_none(self) -> None:
        self.checked(None)
        with mock.patch.dict(os.environ, {auto_update.WORKER_ENV: "1.0"}):
            self.assertFalse(self.begin())
        self.assertEqual(self.started, [])

    def test_two_processes_at_one_moment_start_one(self) -> None:
        """Eight real processes, held at a line on stdin, then let go at once: one takes the hour."""
        self.checked(time.time() - updates.CHECK_SECONDS - 1)
        code = """import sys
from unittest import mock
from cad._update import check as update_check
print("ready", flush=True)
sys.stdin.readline()
with mock.patch("cad._engine.client._sandboxed", return_value=False):
    print("started" if update_check.begin(start=lambda command: None) else "none", flush=True)
"""
        processes = [Process(code, dict(os.environ)) for _ in range(8)]
        for process in processes:
            self.addCleanup(process.close)
            process.said("ready")
        for process in processes:
            process.process.stdin.write("\n")
            process.process.stdin.flush()
        said = sorted(process.said("")[-1] for process in processes)
        self.assertEqual(said, ["none"] * 7 + ["started"])

    def test_every_cad_command_but_help_and_the_update_s_own_starts_it_and_never_waits_on_it(self) -> None:
        from cad import _cli as cli

        for argv, wanted in ((["status"], 1), (["status", "--help"], 0), (["update"], 0), (["mcp"], 0),
                             (["setup"], 0)):
            with self.subTest(argv=argv), mock.patch.object(cli, "_command", return_value=0), \
                    mock.patch.object(update_check, "begin", return_value=True) as begin:
                self.assertEqual(cli.main(argv), 0)
            self.assertEqual(begin.call_count, wanted)

    def test_a_command_the_cad_app_runs_starts_none(self) -> None:
        """A verb tool's command the CAD app runs (``cad._cli.main``'s ``app``) asks no feed and claims no hour: the
        app's release is the one its agent app's server line pins. It waits on another process making the base a
        bounded time (``base.WAIT``), and says what to do in the app's words (``launch.APP``)."""
        from cad import _cli as cli
        from cad._envs import base
        from cad._update import launch

        self.checked(None)
        with mock.patch.object(cli, "_command", return_value=0), mock.patch.object(cli, "_in_use", return_value=None), \
                mock.patch.object(update_check, "begin", return_value=True) as begin, \
                mock.patch.object(launch, "APP", False), mock.patch.object(base, "WAIT", None):
            self.assertEqual(cli.main(["build", "/work/arm.py::arm", "--json"]), 0)
            self.assertEqual((begin.call_count, launch.APP, base.WAIT), (1, False, None), "a person's command")
            self.assertEqual(cli.main(["build", "/work/arm.py::arm", "--json"], app=True), 0)
            self.assertEqual((begin.call_count, launch.APP, base.WAIT), (1, True, base.APP_WAIT_SECONDS))

    def test_the_check_reads_the_feed_and_begins_the_update_where_one_is_due(self) -> None:
        found = {"release": "0.2.0"}
        with mock.patch.object(updates, "feed") as feed, mock.patch.object(auto_update, "due", return_value="0.2.0"), \
                mock.patch.object(auto_update, "trigger", return_value=found) as trigger:
            self.assertEqual(update_check.main(), 0)
        feed.assert_called_once_with(force=True)
        trigger.assert_called_once_with("0.2.0")
        with mock.patch.object(updates, "feed"), mock.patch.object(auto_update, "due", return_value=None), \
                mock.patch.object(auto_update, "trigger") as trigger:
            self.assertEqual(update_check.main(), 0, "automatic updates off, or nothing newer: the feed alone")
        trigger.assert_not_called()
        with mock.patch.object(updates, "feed", side_effect=RuntimeError("offline")):
            self.assertEqual(update_check.main(), 0, "never fails: the next hour's tries again")

    def test_its_process_starts_detached_and_ends_by_itself(self) -> None:
        """``_start`` as a real process: the check's own module, run where PyPI and the notices answer nothing
        (an address of the test's own that refuses), ends by itself, 0, and keeps the hour it took."""
        self.checked(None)
        env = {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_PYPI_URL": "http://127.0.0.1:9/pypi",
               "CAD_API_URL": "http://127.0.0.1:9"}
        done = subprocess.run([sys.executable, "-P", "-m", update_check.MODULE], env=env, capture_output=True,
                              text=True, timeout=PATIENCE)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertIsNotNone(updates.asked(path=self.state / updates.FILE), "the hour's attempt spent")


class PagesTest(unittest.TestCase):
    """The viewer's pages in view, which the switch waits on: the browser pages' event sockets open on a real viewer
    service (a page closes its socket while it is hidden, ``@cad/core``'s ``createEventSocket``)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.given = viewer_service.isolate(cls.addClassCleanup)
        from cad._engine import client

        cls.http = client.request({"op": "http"})

    def page(self) -> Socket:
        page = Socket(self.http["port"], headers={"Authorization": f"Bearer {self.http['token']}"})
        self.addCleanup(page.close)
        page.watch(homes=["recents"])
        self.assertEqual(page.next()[0], "engine")
        return page

    def until(self, count: int) -> int:
        """``helper.visible()``, awaited until it is ``count`` (the viewer notices a closed socket within a look)."""
        deadline = time.monotonic() + PATIENCE
        seen = helper.visible()
        while seen != count and time.monotonic() < deadline:
            threading.Event().wait(0.05)
            seen = helper.visible()
        return seen

    def test_an_open_page_is_in_view_and_a_closed_or_dropped_one_is_not(self) -> None:
        self.assertEqual(self.until(0), 0)
        first, second = self.page(), self.page()
        self.assertEqual(self.until(2), 2)
        first.close()
        self.assertEqual(self.until(1), 1, "a page hidden or closed closes its socket")
        second.close()
        self.assertEqual(self.until(0), 0)
        # A page whose connection drops, its process gone with no goodbye: counted closed.
        code = """import socket, sys
from tests.python.support.event_socket import Socket
page = Socket(int(sys.argv[1]), headers={"Authorization": "Bearer " + sys.argv[2]})
page.watch(homes=["recents"])
print("open", page.next()[0], flush=True)
sys.stdin.readline()
"""
        page = Process(code, {**os.environ, "PYTHONPATH": SOURCE_PATH}, str(self.http["port"]), self.http["token"])
        self.addCleanup(page.close)
        self.assertEqual(page.said("open")[-1], "open engine")
        self.assertEqual(self.until(1), 1)
        page.process.kill()
        page.process.wait(PATIENCE)
        self.assertEqual(self.until(0), 0, "a dropped connection counts as closed")

    def test_the_switch_waits_while_a_page_is_in_view_and_a_person_s_ask_does_not(self) -> None:
        log = helper.Log(None)
        marks: list[tuple] = []
        record = Path(tempfile.mkdtemp()) / "auto-update.json"
        self.addCleanup(shutil.rmtree, record.parent, True)
        told = {"record": str(record), "at": 1.0, "asked": False}
        record.write_text(json.dumps({"at": 1.0, "outcome": "underway"}), encoding="utf-8")
        page = self.page()
        self.assertEqual(self.until(1), 1)
        released = threading.Event()

        def waited(_seconds: float) -> None:
            """Each look while a page is in view: the page closed at the first, as a person hiding it does."""
            if not released.is_set():
                released.set()
                page.close()
            threading.Event().wait(0.05)

        helper.pages(told, log, lambda phase=None, **more: marks.append((phase, more)), sleep=waited)
        self.assertTrue(released.is_set(), "it waited while the page was in view")
        self.assertEqual(marks, [("waiting", {"quiet": "pages"})])
        self.assertEqual(self.until(0), 0)
        self.page()
        self.assertEqual(self.until(1), 1)
        marks.clear()
        helper.pages({**told, "asked": True}, log, lambda phase=None, **more: marks.append(phase),
                     sleep=lambda _seconds: self.fail("a person's ask waits for no page"))
        record.write_text(json.dumps({"at": 1.0, "outcome": "underway", "asked": True}), encoding="utf-8")
        helper.pages(told, log, lambda phase=None, **more: marks.append(phase),
                     sleep=lambda _seconds: self.fail("an ask that joined it since waits for no page either"))
        self.assertEqual(marks, [])


class QuietTest(unittest.TestCase):
    """The switch's moment (``auto_update_helper.quiet``): no page in view, then no command, with real commands."""

    def setUp(self) -> None:
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(shutil.rmtree, self.engine, True)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patch = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)})
        patch.start()
        self.addCleanup(patch.stop)
        self.record = self.tmp / "auto-update.json"
        self.record.write_text(json.dumps({"at": 1.0, "outcome": "underway"}), encoding="utf-8")
        self.told = {"record": str(self.record), "log": str(self.tmp / "auto-update.log"), "at": 1.0}
        self.marks: list[tuple] = []

    def mark(self, phase=None, **more) -> None:
        self.marks.append((phase, sorted(more)))

    def test_it_waits_for_the_commands_running_then_holds_them_off_until_the_switch_ends(self) -> None:
        command = Process(HOLDER, dict(os.environ))
        self.addCleanup(command.close)
        command.said("held")
        log = helper.Log(self.told["log"])
        entered = threading.Event()
        leave = threading.Event()
        ready: list[bool] = []

        def switch() -> None:
            with helper.quiet(self.told, log, self.mark, look=lambda: 0) as ok:
                ready.append(ok)
                entered.set()
                leave.wait(PATIENCE)

        thread = threading.Thread(target=switch, daemon=True)
        thread.start()
        deadline = time.monotonic() + PATIENCE
        while ("waiting", ["quiet"]) not in self.marks and time.monotonic() < deadline:
            threading.Event().wait(0.02)
        self.assertIn(("waiting", ["quiet"]), self.marks, "it says it waits for the commands")
        self.assertFalse(entered.is_set())
        self.assertEqual(command.end(), (0, ""))
        self.assertTrue(entered.wait(PATIENCE))
        self.assertEqual((ready, self.marks[-1]), ([True], ("switching", ["switched"])))
        late = Process(HOLDER, dict(os.environ))
        self.addCleanup(late.close)
        self.assertEqual(late.said("waiting"), ["waiting"], "a command started during the switch waits")
        leave.set()
        thread.join(PATIENCE)
        self.assertEqual(late.said("held"), ["waiting", "held"])
        self.assertEqual(late.end(), (0, ""))
        self.assertIn("cad commands are running: the switch waits for them to end",
                      Path(self.told["log"]).read_text(encoding="utf-8"))

    def test_an_attempt_another_took_the_place_of_while_it_waited_switches_nothing(self) -> None:
        self.record.write_text(json.dumps({"at": 2.0, "outcome": "underway"}), encoding="utf-8")
        with helper.quiet(self.told, helper.Log(None), self.mark, look=lambda: 0) as ready:
            self.assertFalse(ready)
        self.assertEqual(self.marks, [], "nothing written over the other's record")

    def test_a_page_shown_as_the_lock_is_taken_lets_it_go_and_both_are_waited_for_again(self) -> None:
        looks = iter([0, 1, 0, 0])
        with helper.quiet(self.told, helper.Log(None), self.mark, look=lambda: next(looks),
                          sleep=lambda _seconds: None) as ready:
            self.assertTrue(ready)
        self.assertEqual(self.marks, [("switching", ["switched"])])
        self.assertEqual(list(looks), [], "looked again after letting it go")


def setUpModule() -> None:
    # The viewer service ``PagesTest`` starts is its own (``isolate``); no process here begins a real update.
    os.environ.pop(auto_update.WORKER_ENV, None)


if __name__ == "__main__":
    unittest.main()
