"""cad's own update where a supervisor runs the server: a systemd service ends every process of its control group with
its main one, so the worker leaves that group for a scope of its own before it stops anything (``updater.leave``);
where it cannot, it says so and upgrades first (``WorkerTest`` in ``test_auto_update.py``), and the server of the new
release settles the attempt it was ended in (``auto.settle``).

No systemd is needed: the control groups and ``systemd-run`` are stood in for, so these run on every system. The one
real process, a worker's lock held, is awaited by what it says, never by a time slept."""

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
    """``leave``: in a service's control group the worker starts its copy in a scope and ends once that copy runs out
    of the group; elsewhere, and in the copy, nothing; where the scope cannot be made, why."""

    def setUp(self) -> None:
        self.told = {"record": "auto-update.json", "at": 5.0, "from": "0.1.0", "target": "0.2.0"}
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

    def test_in_a_service_s_group_the_worker_starts_itself_again_in_a_scope_and_ends_once_it_runs_there(self):
        copy = Copy()
        found = helper.leave(self.told, start=self.start(copy), look=self.look([SERVICE, SERVICE, SCOPE]),
                             sleep=lambda _seconds: None)
        self.assertEqual(found, ("cad.service", None))
        [command] = self.started
        self.assertEqual(command[:-1], ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--",
                                        sys.executable, "-P", "-m", auto_update.HELPER])
        self.assertEqual(json.loads(command[-1]), {**self.told, "left": "cad.service"}, "told as it was, and left")
        self.assertEqual((self.looks, copy.killed), (3, False), "looked at until it moved, and left running")
        # A copy that ran to its end before it was seen moved ended 0: systemd-run's own failures are not 0.
        self.looks = 0
        self.assertEqual(helper.leave(self.told, start=self.start(Copy(code=0)), look=self.look([SERVICE]),
                                      sleep=lambda _seconds: None), ("cad.service", None))

    def test_out_of_a_service_s_group_or_off_linux_or_in_the_copy_it_stays_where_it_is(self):
        for mine in (SCOPE, SESSION, "/", None):
            with self.subTest(group=mine):
                self.assertEqual(helper.leave(self.told, start=self.start(Copy()), look=lambda pid="self": mine),
                                 (None, None))
        self.assertEqual(helper.leave({**self.told, "left": "cad.service"}, start=self.start(Copy()),
                                      look=self.look([SCOPE])), (None, None), "the copy never leaves again")
        self.assertEqual(self.started, [])
        self.assertIsNone(helper.group(linux=False))

    def test_where_the_scope_cannot_be_made_it_says_why_and_stays(self):
        def missing(command, **_options):
            raise FileNotFoundError(2, "No such file or directory", "systemd-run")

        self.assertEqual(helper.leave(self.told, start=missing, look=self.look([SERVICE])),
                         ("cad.service", "FileNotFoundError: [Errno 2] No such file or directory: 'systemd-run'"))
        # As from a system service: no session bus or runtime folder of the person's to reach their manager by.
        refused = Copy(code=1)
        self.assertEqual(helper.leave(self.told, start=self.start(refused, b"Failed to connect to bus: No medium found\n"),
                                      look=self.look([SERVICE]), sleep=lambda _seconds: None),
                         ("cad.service", "systemd-run exited 1: Failed to connect to bus: No medium found"))
        hung = Copy()
        self.assertEqual(helper.leave(self.told, start=self.start(hung), look=self.look([SERVICE]), seconds=0),
                         ("cad.service", "systemd-run started no scope within 0 s"))
        self.assertTrue(hung.killed, "ended: this process is the worker")

    def test_the_group_is_read_as_linux_lists_it(self):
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


class Worker(unittest.TestCase):
    """The worker's own first step (``updater.main``): out of the service's group, or staying in it and saying so."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.record = self.tmp / auto_update.RECORD
        self.kept = {"release": "0.2.0", "from": "0.1.0", "at": 5.0, "beat": 5.0, "outcome": "underway",
                     "phase": "waiting"}
        self.record.write_text(json.dumps(self.kept), encoding="utf-8")
        self.told = {"record": str(self.record), "log": None, "from": "0.1.0", "at": 5.0, "target": "0.2.0"}
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)

    def test_where_its_copy_runs_out_of_the_group_this_process_ends_having_touched_nothing(self):
        with mock.patch.object(helper, "leave", return_value=("cad.service", None)), \
                mock.patch.object(helper, "update", side_effect=AssertionError("the copy's to do")):
            helper.main(self.told)
        self.assertEqual(json.loads(self.record.read_text(encoding="utf-8")), self.kept)
        self.assertFalse(auto_update.alive_lock(5.0, self.tmp).exists(), "the attempt's lock is the copy's to hold")

    def test_the_copy_and_a_worker_that_stayed_say_so_in_the_record(self):
        seen = []

        def update(told, mark):
            seen.append((told.get("left"), told.get("stayed"), helper._record(told).get("left"),
                         helper._record(told).get("stayed")))
            return {"release": "0.2.0", "at": 5.0, "outcome": "installed"}

        with mock.patch.object(helper, "group", return_value=SERVICE), mock.patch.object(helper, "update", update), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no copy of the copy")):
            helper.main({**self.told, "left": "cad.service"})
        self.record.write_text(json.dumps(self.kept), encoding="utf-8")
        with mock.patch.object(helper, "leave", return_value=("cad.service", "systemd-run exited 1: no bus")), \
                mock.patch.object(helper, "update", update):
            helper.main(self.told)
        self.assertEqual(seen, [("cad.service", None, "cad.service", None),
                                (None, "cad.service (systemd-run exited 1: no bus)", None,
                                 "cad.service (systemd-run exited 1: no bus)")])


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
