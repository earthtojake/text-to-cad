"""cad's own update where systemd runs the server: the worker asks systemd whether the service it runs in runs the
server (``updater.supervisor``); where it does, it leaves that service's control group for a scope of its own before
it stops anything (``updater.leave``), upgrades first (``WorkerTest`` in ``test_auto_update.py``) and awaits the
supervisor's start of the new release (``updater.restarted``); where it cannot leave, the server of the new release
settles the attempt it was ended in (``auto.settle``). Where systemd does not run the server, nothing changes.

No systemd is needed: the control groups, ``systemctl`` and ``systemd-run`` are stood in for, so these run on every
system. The one real process, a worker's lock held, is awaited by what it says, never by a time slept."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

import cad  # noqa: E402
from cad._cli import update as update_command  # noqa: E402
from cad._update import auto as auto_update, updater as helper  # noqa: E402

SERVICE = "/user.slice/user-1000.slice/user@1000.service/app.slice/cad.service"
SCOPE = "/user.slice/user-1000.slice/user@1000.service/app.slice/run-r1d2e3.scope"
SESSION = "/user.slice/user-1000.slice/session-3.scope"
# A worker's lock, held by a process of its own until a line on its stdin: it says ``held`` once it holds it.
HOLDER = """import sys
from pathlib import Path
from cad._state import file_lock
with file_lock.attempt(Path(sys.argv[1])) as taken:
    print("held" if taken else "refused", flush=True)
    sys.stdin.readline()
"""


class SupervisorTest(unittest.TestCase):
    """``supervisor``: systemd asked, once, whether the service whose control group the worker runs in runs the server
    that answers -- its main process that server or one it runs under --, and how it starts a stopped one again."""

    def setUp(self) -> None:
        self.asked: list[list[str]] = []
        self.shown = (0, "Restart=always\nRestartUSec=100ms\nMainPID=77\n")  # in systemd's order, not the asked

    def ask(self, command, timeout):
        self.asked.append(command)
        return self.shown

    def supervisor(self, path=SERVICE, server=77, lineage=(77, 50, 1)):
        return helper.supervisor(look=lambda: path, ask=self.ask, pid=lambda: server, lineage=lambda pid: list(lineage))

    def test_a_service_whose_main_process_is_the_server_or_runs_it_supervises_it(self):
        self.assertEqual(self.supervisor(), {"unit": "cad.service", "restart": "always", "delay": 0.1})
        self.assertEqual(self.asked, [["systemctl", "--user", "show", "cad.service", "-p", "MainPID", "-p", "Restart",
                                       "-p", "RestartUSec"]])
        self.shown = (0, "MainPID=50\nRestart=on-failure\nRestartUSec=1min 30s\n")  # a wrapper shell's
        self.assertEqual(self.supervisor(), {"unit": "cad.service", "restart": "on-failure", "delay": 90.0})
        self.asked.clear()
        self.supervisor(path="/system.slice/cad.service")
        self.assertEqual(self.asked[0][:3], ["systemctl", "show", "cad.service"], "a system service: the system's")

    def test_a_server_started_inside_some_other_service_is_not_supervised(self):
        """A terminal multiplexer's, an editor's, a CI runner's service: stopping the server ends nothing else."""
        self.shown = (0, "MainPID=999\nRestart=no\nRestartUSec=100ms\n")
        self.assertIsNone(self.supervisor())
        self.shown = (0, "MainPID=0\nRestart=no\nRestartUSec=100ms\n")  # no main process
        self.assertIsNone(self.supervisor())

    def test_where_systemd_cannot_be_asked_it_is_taken_as_supervised(self):
        self.shown = (1, "Failed to connect to bus: No medium found\n")
        self.assertEqual(self.supervisor(), {"unit": "cad.service", "restart": None, "delay": None,
                                             "why": "Failed to connect to bus: No medium found"})
        self.shown = (None, "FileNotFoundError: [Errno 2] No such file or directory: 'systemctl'")
        self.assertEqual(self.supervisor()["why"], self.shown[1])

    def test_out_of_a_service_off_linux_or_with_no_server_systemd_is_not_asked(self):
        for path in (SCOPE, SESSION, "/", None):
            with self.subTest(group=path):
                self.assertIsNone(self.supervisor(path=path))
        self.assertIsNone(self.supervisor(server=None), "no server answers: none to stop")
        self.assertEqual(self.asked, [])
        self.assertIsNone(helper.group(linux=False))

    def test_the_group_the_lineage_and_the_delay_are_read_as_linux_and_systemd_write_them(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        for text, found in ((f"0::{SERVICE}\n", SERVICE),
                            (f"12:cpu,cpuacct:/x\n1:name=systemd:{SERVICE}\n", SERVICE),  # before the unified one
                            ("0::/\n", "/")):
            (folder / "7").write_text(text, encoding="utf-8")
            self.assertEqual(helper.group(7, linux=True, listed=str(folder / "{pid}")), found)
        self.assertIsNone(helper.group(8, linux=True, listed=str(folder / "{pid}")), "no such process")
        for path, unit in ((SERVICE, "cad.service"), (SERVICE + "/", "cad.service"), (SCOPE, None), (SESSION, None),
                           ("/", None), (None, None)):
            self.assertEqual(helper.service(path), unit)
        for pid, text in ((77, "77 (python3) S 50 77 77 0"), (50, "50 (sh -c (a) b) S 1 50 50 0"),
                          (1, "1 (systemd) S 0 1 1 0")):
            (folder / f"stat-{pid}").write_text(text, encoding="utf-8")
        self.assertEqual(helper.parents(77, listed=str(folder / "stat-{pid}")), [77, 50, 1])
        self.assertEqual(helper.parents(78, listed=str(folder / "stat-{pid}")), [78], "gone")
        for text, seconds in (("100ms", 0.1), ("5s", 5.0), ("1min 30s", 90.0), ("infinity", None), ("", None)):
            self.assertEqual(helper.span(text), seconds)


class Copy:
    """``systemd-run``'s process as ``leave`` sees it: its pid, and how it ends (``code``: None while it runs)."""

    def __init__(self, code=None):
        self.pid, self.code, self.killed = 4242, code, False

    def poll(self):
        return self.code

    def kill(self):
        self.killed, self.code = True, -9

    def wait(self):
        return self.code


class LeaveTest(unittest.TestCase):
    """``leave``: the worker starts its copy in a scope and ends once that copy runs out of the service's group;
    where the scope cannot be made, why."""

    def setUp(self) -> None:
        self.told = {"record": "auto-update.json", "at": 5.0, "from": "0.1.0", "target": "0.2.0",
                     "supervised": {"unit": "cad.service", "restart": "always", "delay": 0.1}}
        self.started: list[list[str]] = []
        self.looks = 0

    def start(self, copy, words=b""):
        def started(command, *, stdin, stdout, stderr):
            self.started.append(command)
            stderr.write(words)
            stderr.flush()
            return copy
        return started

    def look(self, groups):
        """The control groups seen: this process's always ``SERVICE``; the copy's, one of ``groups`` a look, the
        last for good."""
        def looked(pid="self"):
            if pid == "self":
                return SERVICE
            self.looks += 1
            return groups[min(self.looks, len(groups)) - 1]
        return looked

    def test_the_worker_starts_itself_again_in_a_scope_and_ends_once_it_runs_there(self):
        copy = Copy()
        found = helper.leave(self.told, start=self.start(copy), look=self.look([SERVICE, SERVICE, SCOPE]),
                             sleep=lambda _seconds: None)
        self.assertIsNone(found)
        [command] = self.started
        self.assertEqual(command[:-1], ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--",
                                        sys.executable, "-P", "-m", auto_update.HELPER])
        self.assertEqual(json.loads(command[-1]), {**self.told, "left": "cad.service"}, "told as it was, and left")
        self.assertEqual((self.looks, copy.killed), (3, False), "looked at until it moved, and left running")
        # A copy that ran to its end before it was seen moved ended 0: systemd-run's own failures are not 0.
        self.looks = 0
        self.assertIsNone(helper.leave(self.told, start=self.start(Copy(code=0)), look=self.look([SERVICE]),
                                       sleep=lambda _seconds: None))

    def test_where_the_scope_cannot_be_made_it_says_why_and_stays(self):
        def missing(command, **_options):
            raise FileNotFoundError(2, "No such file or directory", "systemd-run")

        self.assertEqual(helper.leave(self.told, start=missing, look=self.look([SERVICE])),
                         "FileNotFoundError: [Errno 2] No such file or directory: 'systemd-run'")
        # As from a system service: no session bus or runtime folder of the person's to reach their manager by.
        refused = Copy(code=1)
        self.assertEqual(helper.leave(self.told, start=self.start(refused, b"Failed to connect to bus: No medium found\n"),
                                      look=self.look([SERVICE]), sleep=lambda _seconds: None),
                         "systemd-run exited 1: Failed to connect to bus: No medium found")
        hung = Copy()
        self.assertEqual(helper.leave(self.told, start=self.start(hung), look=self.look([SERVICE]), seconds=0),
                         "systemd-run started no scope within 0 s")
        self.assertTrue(hung.killed, "ended: this process is the worker")


class RestartedTest(unittest.TestCase):
    """``restarted``: a worker that left awaits the supervisor's start of the release installed, where the service's
    policy makes one, and joins it; bounded by the unit's delay and a margin."""

    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.log = helper.Log(str(folder / "auto-update.log"))
        self.path = folder / "auto-update.log"
        self.told = {"left": "cad.service", "supervised": {"unit": "cad.service", "restart": "always", "delay": 0}}
        self.slept = 0

    def sleep(self, _seconds):
        self.slept += 1

    def looks(self, *servers):
        found = list(servers)
        return lambda: found.pop(0) if len(found) > 1 else found[0]

    def test_the_wait_ends_on_the_supervisor_s_server_of_the_release_installed(self):
        helper.restarted(self.told, "0.2.0", self.log, sleep=self.sleep,
                         look=self.looks(None, ("0.1.0", None), None, ("0.2.0", "/env")))
        self.assertEqual(self.slept, 3, "a server of the release before is none of the supervisor's next")
        self.assertIn("cad.service started cad 0.2.0's server again after", self.path.read_text(encoding="utf-8"))

    def test_where_none_comes_the_wait_ends_on_its_bound(self):
        helper.restarted(self.told, "0.2.0", self.log, sleep=self.sleep, look=self.looks(None), seconds=0)
        self.assertIn("no server of cad 0.2.0 answered within", self.path.read_text(encoding="utf-8"))

    def test_none_awaited_where_the_policy_starts_none_or_the_worker_did_not_leave(self):
        for told in ({**self.told, "supervised": {**self.told["supervised"], "restart": restart}}
                     for restart in ("no", "on-failure", "on-abnormal")):
            helper.restarted(told, "0.2.0", self.log, look=lambda: self.fail("looked"))
        helper.restarted({**self.told, "left": None, "stayed": "cad.service (no bus)"}, "0.2.0", self.log,
                         look=lambda: self.fail("looked"))
        helper.restarted({}, "0.2.0", self.log, look=lambda: self.fail("looked"))
        unknown = {**self.told, "supervised": {"unit": "cad.service", "restart": None, "delay": None, "why": "no bus"}}
        helper.restarted(unknown, "0.2.0", self.log, sleep=self.sleep, look=self.looks(("0.2.0", None)))
        self.assertIn("server again after", self.path.read_text(encoding="utf-8"), "unknown: awaited")


class Worker(unittest.TestCase):
    """The worker's own first step (``updater.main``): systemd asked; out of the service's group, or staying in it and
    saying so; and where systemd does not run the server, nothing new at all."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.record = self.tmp / auto_update.RECORD
        self.kept = {"release": "0.2.0", "from": "0.1.0", "at": 5.0, "beat": 5.0, "outcome": "underway",
                     "phase": "waiting"}
        self.record.write_text(json.dumps(self.kept), encoding="utf-8")
        self.told = {"record": str(self.record), "log": None, "from": "0.1.0", "at": 5.0, "target": "0.2.0"}
        self.supervised = {"unit": "cad.service", "restart": "always", "delay": 0.1}
        self.seen: list[tuple] = []
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)

    def update(self, told, mark):
        found = helper._record(told)
        self.seen.append(({name: told[name] for name in helper.SUPERVISED if name in told},
                          {name: found[name] for name in helper.SUPERVISED if name in found}))
        return {"release": "0.2.0", "at": 5.0, "outcome": "installed"}

    def test_where_systemd_does_not_run_the_server_nothing_is_new(self):
        with mock.patch.object(helper, "supervisor", return_value=None), \
                mock.patch.object(helper, "leave", side_effect=AssertionError("never left")), \
                mock.patch.object(helper, "update", self.update):
            helper.main(self.told)
        self.assertEqual(self.seen, [({}, {})])

    def test_where_its_copy_runs_out_of_the_group_this_process_ends_having_touched_nothing(self):
        with mock.patch.object(helper, "supervisor", return_value=self.supervised), \
                mock.patch.object(helper, "leave", return_value=None) as leave, \
                mock.patch.object(helper, "update", side_effect=AssertionError("the copy's to do")):
            helper.main(self.told)
        self.assertEqual(leave.call_args.args[0], {**self.told, "supervised": self.supervised})
        self.assertEqual(json.loads(self.record.read_text(encoding="utf-8")), self.kept)
        self.assertFalse(auto_update.alive_lock(5.0, self.tmp).exists(), "the attempt's lock is the copy's to hold")

    def test_the_copy_and_a_worker_that_stayed_say_so_in_the_record(self):
        with mock.patch.object(helper, "supervisor", side_effect=AssertionError("the copy was told")), \
                mock.patch.object(helper, "leave", side_effect=AssertionError("no copy of the copy")), \
                mock.patch.object(helper, "update", self.update):
            helper.main({**self.told, "supervised": self.supervised, "left": "cad.service"})
        self.record.write_text(json.dumps(self.kept), encoding="utf-8")
        with mock.patch.object(helper, "supervisor", return_value=self.supervised), \
                mock.patch.object(helper, "leave", return_value="systemd-run exited 1: no bus"), \
                mock.patch.object(helper, "update", self.update):
            helper.main(self.told)
        left = {"supervised": self.supervised, "left": "cad.service"}
        stayed = {"supervised": self.supervised, "stayed": "cad.service (systemd-run exited 1: no bus)"}
        self.assertEqual(self.seen, [(left, left), (stayed, stayed)])


class SettleTest(unittest.TestCase):
    """``auto.settle``: the server of the release an attempt was for, as it starts, keeps that attempt ``installed``
    where its worker ended before it said so -- never where the worker lives, nor where the release is not there."""

    def setUp(self) -> None:
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, ignore_errors=True)
        self.installed = "0.2.0"
        for patch in (mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.state)}),
                      mock.patch.object(cad, "__version__", "0.2.0"),
                      mock.patch.object(auto_update, "installed", side_effect=lambda prefix=None: self.installed)):
            patch.start()
            self.addCleanup(patch.stop)
        self.kept = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 5.0, "beat": 6.0, "tries": 1,
                     "outcome": "underway", "phase": "switching", "asked": True,
                     "stayed": "cad.service (systemd-run exited 1: no bus)"}
        auto_update._keep(self.state / auto_update.RECORD, self.kept)
        self.lock = auto_update.alive_lock(5.0, self.state)
        self.lock.touch()  # left by a worker that was ended: there, and held by none

    def test_an_attempt_whose_worker_was_ended_after_it_installed_the_release_is_installed(self):
        self.assertTrue(auto_update.settle())
        found = auto_update.last()
        self.assertEqual({name: found[name] for name in ("outcome", "release", "from", "asked", "stayed")},
                         {"outcome": "installed", "release": "0.2.0", "from": "0.1.0", "asked": True,
                          "stayed": self.kept["stayed"]})
        self.assertNotIn("phase", found)
        self.assertEqual(found["detail"], "cad 0.2.0 runs, upgraded in place by uv; the worker ended before it said "
                                          "so, and the server of cad 0.2.0 found it installed")
        self.assertIn(": installed; cad 0.2.0 runs", (self.state / auto_update.LOG).read_text(encoding="utf-8"))
        self.assertFalse(auto_update.settle(), "once")
        # The `cad update` that waits on it ends at once, and well.
        out = io.StringIO()
        with redirect_stdout(out):
            code = update_command.wait(lambda: ("0.2.0", auto_update.last(), None, True), "0.1.0", 5.0,
                                       said=lambda words: self.fail(words), sleep=lambda _seconds: self.fail("waited"))
        self.assertEqual((code, out.getvalue().strip()), (0, "cad 0.1.0 updated to 0.2.0"))

    def test_an_attempt_whose_worker_only_replaced_the_server_is_current(self):
        auto_update._keep(self.state / auto_update.RECORD, {**self.kept, "current": True})
        self.assertTrue(auto_update.settle())
        found = auto_update.last()
        self.assertEqual((found["outcome"], found["detail"]),
                         ("current", "cad 0.2.0 is installed; the worker ended before it said so, and the server of "
                                     "cad 0.2.0 found it installed"))
        self.assertNotIn("current", found)

    def test_never_while_its_worker_lives(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(self.lock)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait, 60)
        self.addCleanup(holder.stdin.close)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        self.assertFalse(auto_update.settle())
        self.assertEqual(auto_update.last(), self.kept)
        holder.stdin.close()
        holder.wait(60)
        self.assertTrue(auto_update.settle(), "the worker gone, it is settled")

    def test_never_where_the_release_is_not_there_or_the_attempt_is_not_one_it_settles(self):
        for change, kept in ((lambda: setattr(self, "installed", "0.1.0"), self.kept),  # uv did not install it
                             (lambda: self.lock.unlink(), self.kept),  # a worker that held no lock: its beat tells
                             (None, {**self.kept, "phase": "waiting"}),  # it never began to switch
                             (None, {**self.kept, "phase": "repairing"}),
                             (None, {**self.kept, "release": "0.3.0"}),  # for another release than this one
                             (None, {**self.kept, "release": "latest"}),
                             (None, {**self.kept, "outcome": "failed"})):  # it said how it ended
            with self.subTest(kept=kept):
                self.installed = "0.2.0"
                self.lock.touch()
                auto_update._keep(self.state / auto_update.RECORD, kept)
                if change is not None:
                    change()
                self.assertFalse(auto_update.settle())
                self.assertEqual(auto_update.last(), kept)


if __name__ == "__main__":
    unittest.main()
