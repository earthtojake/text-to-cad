"""CAD work a command runs on the remote: ``cad build --remote``, and ``cad inspect``, ``cad snapshot``, ``cad
export`` and ``cad dfm`` given a document's link (``cad._cli.remote``, ``cad._share.tasks``), against the hosted
service's own code in this process (``remote_service``: its tasks, and the CAD functions' side run by their own
handler with a command that stands in for ``cad`` there, so no kernel is needed).

The rule it holds the commands to: a path is on this computer, a document's link is on the remote. A build asked for
there sends one module's text and nothing else of its folder, waits for its task, and says what a build here says and
then the document it committed; an interrupt cancels the task and says what became of it; a module that imports its
own folder's files is refused before anything is sent, and a package the remote lacks is its refusal, said with what
it holds. A verb on a link runs there with the command's own options, sent as the catalogue's arguments, and answers
the command's own JSON and words; what it writes is written here, read from the task's short link with no credential
of the account's; its exit status is the command's there. What the remote refuses before any task (no sign-in, a scope
the credential lacks, the account's limit, a document being built, a remote with no CAD functions) is the command's
failure, in words that say what to do; a read of a task refused for asking too often is asked again, and one
answered sooner than it asked is not asked again at once. ``cad fea`` and ``cad push`` take no link, and ``cad viewer LINK`` is the
link, opened in the browser. Once, with the kernel (Linux, where this checkout has it), a verb on a link answers what
the same command answers for the file.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.hosted.aws_fakes import ClientError
from tests.python.hosted.aws_tasks import PNG, STEP
from tests.python.packages.cad import remote_service
from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

import cad._cli as cli  # noqa: E402
from cad._share import tasks  # noqa: E402

POSIX = os.name != "nt"
WHY = "the stand-in for the remote's CAD functions is a command of a POSIX shell"
NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
GUARDED = "x-cad-viewer"
# A module of one model, as a person writes one: nothing of its folder imported.
ARM = "from cad import xbf\n\n\n@xbf\ndef arm():\n    ...\n"


def run(*argv: str) -> tuple[int, str, str]:
    """A command line as ``cad`` runs it: its exit status, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exited:
            code = exited.code
    return code, out.getvalue(), err.getvalue()


@unittest.skipUnless(POSIX, WHY)
class _Remote(unittest.TestCase):
    """A remote of this file's own, each test an account of its own signed in by ``CAD_TOKEN``, and a folder of this
    computer's for its files."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.remote = remote_service.start(cls.addClassCleanup)
        cls.accounts = 0

    def setUp(self) -> None:
        type(self).accounts += 1
        self.account, self.token = self.remote.account(f"{type(self).__name__.lower()}{self.accounts}")
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="remote-work-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.given = {**NO_PROXY, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": self.token, "CAD_TELEMETRY": "0",
                      "CAD_UPDATE_CHECK": "0", "CAD_STATE_DIR": str(self.base / "state"),
                      "CAD_CACHE_DIR": str(self.base / "cache"), "CAD_RUNTIME_DIR": str(self.base / "engine")}
        patch = mock.patch.dict(os.environ, self.given)
        patch.start()
        self.addCleanup(patch.stop)
        self.host = self.remote.url.split("//", 1)[1]
        self.parts = self.base / "robot" / "parts"
        self.parts.mkdir(parents=True)
        self.remote.release()
        self.remote.service.invoked.clear()
        self.remote.service.refusing = None
        self.remote.clear()
        self.addCleanup(self.settle)

    def settle(self) -> None:
        """Nothing of this test's left for the next: no task waiting for a function, none held."""
        self.remote.service.invoked.clear()
        self.remote.service.refusing = None
        self.remote.release()

    def script(self, name: str = "arm.py", code: str = ARM) -> Path:
        path = self.parts / name
        path.write_text(code, encoding="utf-8")
        return path

    def document(self, name: str = "bracket") -> str:
        """A document of the account's, built there: its link."""
        script = self.script(f"{name}.py", ARM.replace("arm", name))
        code, out, err = run("build", "--remote", str(script), "--json")
        self.assertEqual(code, 0, out + err)
        self.remote.clear()
        return json.loads(out)["document"]["link"]

    def asked(self, method: str = "POST") -> list[tuple[str, dict[str, str]]]:
        """The tasks' requests of ``method`` the remote saw: each path with its query, and its headers."""
        return [(path, headers) for seen, path, headers in self.remote.seen
                if seen == method and path.startswith("/api/tasks")]

    def bodies(self) -> list[dict[str, Any]]:
        """What each task was started with."""
        return [json.loads(body) for method, path, body in self.remote.sent
                if method == "POST" and path == "/api/tasks"]

    def started(self, verb: str | None = None) -> list[list[str]]:
        """The command line of each run the remote's functions started, after its ``-m <module>``; ``verb``'s alone."""
        return [start["argv"] for start in self.remote.starts() if verb is None or start["argv"][0] == verb]

    def interrupted(self, before: Any = None) -> Any:
        """The command's first wait for its task interrupted, as Ctrl-C interrupts it, after ``before(task id)``."""
        read, calls = tasks.Tasks.read, []

        def once(client: Any, ident: str, *, wait: int = tasks.MAX_WAIT) -> dict[str, Any]:
            if not calls:
                calls.append(ident)
                if before is not None:
                    before(ident)
                raise KeyboardInterrupt
            return read(client, ident, wait=wait)

        return mock.patch.object(tasks.Tasks, "read", once)


class BuildTest(_Remote):
    def test_a_build_sends_the_module_waits_and_says_the_build_and_the_document_it_committed(self) -> None:
        script = self.script()
        (self.parts / "notes.py").write_text("NOT = 'sent'\n", encoding="utf-8")  # a file of its folder: not asked for
        before = len(self.remote.starts())
        code, out, err = run("build", "--remote", str(script))
        self.assertEqual(code, 0, out + err)
        (document,) = self.remote.documents(self.account)
        link = f"{self.remote.url}/p/{document['id']}"
        lines = out.splitlines()
        # What a build here prints (what the module printed, its run line, the files under it), then the document
        # and its link.
        self.assertEqual(lines[0], "the module printed this")
        self.assertRegex(lines[1], r"^built arm cold in 0\.12s")
        self.assertEqual(lines[2:], [
            "  parts/arm.xbf (kept, 0 B)", "  parts/arm.step (kept, 0 B)",
            f"Built on {self.host} as parts/arm.xbf (a new document).",
            "  left out: parts/arm.step (13 B): a build commits its model's document alone",
            f"Link: {link}"])
        self.assertRegex(err, rf"^cad build: building parts/arm\.py on {self.host} \(task [0-9a-f-]{{36}}\); Ctrl-C "
                              r"cancels it\n$")
        # One module: its text, under its path below its project's folder, as cad push names a file.
        self.assertEqual(self.bodies(), [{"kind": "build", "name": "parts/arm.py", "code": ARM}])
        (start,) = self.remote.starts()[before:]
        self.assertEqual((start["module"], start["argv"], start["found"]),
                         ("cad._internal.program", ["--build", "--json", "parts/arm.py"], ["parts/arm.py"]))
        # Started with no wait, so its id is held before anything is waited for; then waited for, the API's longest.
        ((path, headers),) = self.asked("POST")
        self.assertEqual((path, headers[GUARDED], headers["authorization"]),
                         ("/api/tasks?wait=0", "1", f"Bearer {self.token}"))
        self.assertTrue(all(path.endswith(f"?wait={tasks.MAX_WAIT}") for path, _headers in self.asked("GET")))
        self.assertEqual(self.remote.read(document["id"], self.token)["location"], "parts/arm.xbf")

        # Again: the document's next version; --json is the build's report, with the task and the document beside it.
        self.remote.service.clock.now += 10
        script.write_text(ARM + "# WARM\n", encoding="utf-8")
        code, out, err = run("build", "--remote", f"{script}::arm", "--json")
        self.assertEqual(code, 0, out + err)
        said = json.loads(out)  # the one object on stdout: what the module printed is said beside it
        self.assertEqual(err.splitlines()[1:], ["the module printed this"])
        self.assertEqual((said["ok"], said["model"], said["fresh"], said["warm"], said["remote"]),
                         (True, "arm", False, True, self.remote.url))
        self.assertEqual(said["document"], {"id": document["id"], "kind": "xbf", "name": "arm.xbf",
                                            "location": "parts/arm.xbf", "version": said["document"]["version"],
                                            "new": False, "link": link})
        self.assertEqual(said["left_out"], [{"name": "parts/arm.step", "bytes": 13}])
        self.assertEqual(self.bodies()[-1]["model"], "arm")
        self.assertRegex(said["task"], r"^[0-9a-f-]{36}$")
        code, out, _err = run("build", "--remote", str(script))
        self.assertIn(f"Built on {self.host} as parts/arm.xbf (its next version).", out)

    def test_name_is_the_modules_name_in_the_account(self) -> None:
        script = self.script()
        code, out, err = run("build", "--remote", str(script), "--name", "arms/left.py", "--json")
        self.assertEqual(code, 0, out + err)
        self.assertEqual((self.bodies()[0]["name"], json.loads(out)["document"]["location"]),
                         ("arms/left.py", "arms/left.xbf"))
        code, out, _err = run("build", "--remote", str(script), "--name", "arms/left.xbf", "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "invalid_argument"))
        # Without --remote there is no account to name it in.
        code, out, _err = run("build", str(script), "--name", "arms/left.py", "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "usage"))
        self.assertEqual(len(self.bodies()), 1)

    def test_what_is_no_build_for_the_remote_is_refused_before_anything_is_sent(self) -> None:
        script = self.script()
        for words, reason, said in (
                (("--with", "numpy"), "usage", f"--remote builds in {self.host}'s own environment, with the packages "
                                               "it holds and no other: --with makes one on this computer"),
                (("--python", "3.12", "--no-project"), "usage", "--python, --no-project make one on this computer. "
                                                                "Leave them out"),
        ):
            with self.subTest(words=words):
                code, out, _err = run("build", "--remote", str(script), *words, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"]), (2, reason))
                self.assertIn(said, found["error"])
        for target, reason in ((str(self.parts / "none.py"), "not_found"), (str(self.base), "not_found"),
                               (f"{self.remote.url}/p/1024a2f2-2b65-4151-8299-282973f2a9fc", "wrong_type")):
            with self.subTest(target=target):
                code, out, _err = run("build", "--remote", target, "--json")
                self.assertEqual((code, json.loads(out)["reason"]), (2, reason))
        (self.parts / "arm.step").write_bytes(STEP)
        code, out, _err = run("build", "--remote", str(self.parts / "arm.step"), "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "wrong_type"))
        self.assertEqual(self.remote.seen, [])

    def test_a_module_that_imports_its_own_folders_files_is_told_what_a_remote_build_takes(self) -> None:
        (self.parts / "sizes.py").write_text("WIDTH = 40\n", encoding="utf-8")
        (self.parts / "lib").mkdir()
        (self.parts / "lib" / "holes.py").write_text("RADIUS = 3\n", encoding="utf-8")
        script = self.script(code="import json\nfrom sizes import WIDTH\nimport lib.holes\n"
                                  "try:\n    import sizes_fast\nexcept ImportError:\n    sizes_fast = None\n" + ARM)
        code, out, err = run("build", "--remote", str(script))
        self.assertEqual((code, out), (2, ""))
        local = f"cad build {script}"
        self.assertEqual(err, f"cad build: {script} imports lib (lib/), sizes (sizes.py), of its own folder: a build "
                              f"on {self.host} takes one module, and no other file goes with it. Build it on this "
                              f"computer (`{local}`) and push the file it writes (`cad push`)\n")
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["missing"], found["next"]),
                         (2, "invalid_argument", ["lib", "sizes"], [local]))
        self.assertEqual(self.remote.seen, [])  # nothing was sent: the remote never saw the module

    def test_a_package_the_remote_does_not_hold_is_its_refusal_said_with_what_it_holds(self) -> None:
        script = self.script(code="import a_package_no_image_holds\n" + ARM)
        before = len(self.remote.starts())
        code, out, err = run("build", "--remote", str(script))
        local = f"cad build {script}"
        self.assertEqual((code, out), (2, ""))
        self.assertIn(f"cad build: parts/arm.py imports a_package_no_image_holds, which a build on {self.host} does "
                      "not have: it has cad, the standard library and ", err)
        self.assertIn(f"and one module, with no other file of its folder. Build it on this computer (`{local}`) and "
                      "push the file it writes (`cad push`)", err)
        self.assertEqual(len(self.remote.starts()), before)  # refused before Python was started there
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["missing"], found["next"], found["detail"]["reason"]),
                         (2, "invalid_argument", ["a_package_no_image_holds"], [local], "missing_package"))
        self.assertTrue(found["packages"] and all(" " in each for each in found["packages"]))  # "name version"
        self.assertEqual(self.remote.documents(self.account), [])
        # One met only as the module runs: Python's own words there, then the same account of what a build has.
        late = self.script("late.py", ARM + "# ABSENT\n")
        code, out, err = run("build", "--remote", str(late))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("ModuleNotFoundError: No module named 'absent_at_run_time'", err)
        self.assertIn(f"parts/late.py imports absent_at_run_time, which a build on {self.host} does not have", err)

    def test_a_module_of_several_models_and_one_that_fails_say_what_a_build_here_says(self) -> None:
        several = self.script("several.py", ARM + "# SEVERAL\n")
        code, out, err = run("build", "--remote", str(several))
        self.assertEqual((code, out.splitlines()), (2, [f"{several}::first", f"{several}::second"]))
        self.assertIn(f"{several} declares 2 models: name one, cad build --remote {several}::MODEL\n", err)
        code, out, _err = run("build", "--remote", str(several), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["models"]),
                         (2, "usage", [f"{several}::first", f"{several}::second"]))
        failing = self.script("bad.py", ARM + "raise ValueError\n")
        # A model that fails: what the module printed where it printed it, then the model's frames and the line
        # that names what failed, as a build here says them, and nothing of the command's after it.
        code, out, err = run("build", "--remote", str(failing))
        self.assertEqual((code, out), (1, "the model printed this before it failed\n"))
        self.assertEqual(err.splitlines()[-2:], ["ValueError: Box width must be positive", "failed bad"])
        self.assertNotIn('{"ok"', out + err)  # the run's own JSON is the command's to read, never shown
        # --json: the build's own failure document, as a build here prints it, with the task beside it.
        code, out, err = run("build", "--remote", str(failing), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["ok"], found["reason"], found["model"], found["remote"]),
                         (1, False, "failed", "bad", self.remote.url))
        self.assertIn("ValueError: Box width must be positive", found["error"])
        self.assertRegex(found["task"], r"^[0-9a-f-]{36}$")
        self.assertIn("the model printed this before it failed\n", err)
        self.assertEqual(self.remote.documents(self.account), [])

    def test_a_build_keeps_the_scripts_own_document_and_another_only_where_the_command_names_it(self) -> None:
        script = self.script("cover.py", ARM.replace("arm", "cover") + "# OUT=lid.xbf\n")
        again = f"cad build --remote {script} --out parts/lid.xbf"
        code, out, err = run("build", "--remote", str(script))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.splitlines()[-1], (
            f"cad build: parts/cover.py built parts/lid.xbf on {self.host}, and it was not kept: a build there keeps "
            "the document named as its script (parts/cover.xbf) or as the model the command names (FILE.py::MODEL), "
            "and another only where the command names it. If parts/lid.xbf is the document to make, run it again "
            f"with --out: `{again}`"))
        self.assertNotIn('"out"', err)  # the remote's word for its request's field is no word of the command's
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["out"], found["next"]), (1, "failed", "parts/lid.xbf", [again]))
        self.assertEqual(self.remote.documents(self.account), [])
        # Named, it is the document the build makes; the module's name in the account goes with it.
        code, out, err = run("build", "--remote", str(script), "--out", "parts/lid.xbf", "--json")
        self.assertEqual((code, json.loads(out)["document"]["location"]), (0, "parts/lid.xbf"), out + err)
        self.assertEqual(self.bodies()[-1]["out"], "parts/lid.xbf")
        code, out, _err = run("build", "--remote", str(script), "--name", "lids/cover.py", "--json")
        self.assertEqual(json.loads(out)["next"], [f"cad build --remote {script} --name lids/cover.py --out "
                                                   "lids/lid.xbf"])
        # A name that is no document's is refused here, and one the remote refuses in the command's own word.
        sent = len(self.bodies())
        for name in ("parts/lid.py", "/parts/lid.xbf", "parts/../lid.xbf", "lid"):
            with self.subTest(out=name):
                code, out, _err = run("build", "--remote", str(script), "--out", name, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"]), (2, "invalid_argument"))
                self.assertTrue(found["error"].startswith(f"--out {name}: the document the build makes"))
        self.assertEqual(len(self.bodies()), sent)
        code, out, _err = run("build", "--remote", str(script), "--out", "parts/notes.txt", "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"]), (2, "invalid_argument"))
        self.assertIn("--out names a document the build makes", found["error"])
        self.assertNotIn('"out"', found["error"])
        # A build on this computer writes the files its model declares: it takes no such name.
        code, _out, err = run("build", str(script), "--out", "parts/lid.xbf")
        self.assertEqual(code, 2)
        self.assertIn("--out is the document a build makes in the account, for a build there (--remote)", err)


class CancelTest(_Remote):
    def test_an_interrupt_cancels_the_task_and_says_what_became_of_it(self) -> None:
        script = self.script()
        self.remote.hold()  # no function starts it: it waits
        with self.interrupted():
            code, out, err = run("build", "--remote", str(script))
        ((path, headers),) = self.asked("DELETE")
        ident = path.rsplit("/", 1)[1]
        self.assertEqual((code, out, headers[GUARDED]), (130, "", "1"))
        self.assertEqual(err.splitlines()[-1], f"cad build: canceled: the build of parts/arm.py on {self.host} was "
                                               f"stopped before it began (task {ident})")
        self.assertEqual(self.remote.service.read(self.token, ident)["state"], "canceled")
        self.assertEqual(tasks._WAITING, [])  # noqa: SLF001 - nothing left for a process's end to cancel

        # One a function runs already is asked to stop: what it started is killed there, and nothing is committed.
        self.remote.clear()
        with self.interrupted(lambda ident: self.assertTrue(self.remote.service.took(self.account, ident))):
            code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        ((path, _headers),) = self.asked("DELETE")
        self.assertEqual((code, found["ok"], found["reason"], found["state"], found["task"], found["remote"]),
                         (130, False, "canceled", "running", path.rsplit("/", 1)[1], self.remote.url))
        self.assertIn(f"{self.host} was asked to stop the build of parts/arm.py", found["error"])
        self.assertTrue(self.remote.service.stopping(self.account, found["task"]))
        self.assertEqual(self.remote.documents(self.account), [])

    def test_a_task_that_ended_before_the_cancel_reached_it_is_said_as_it_ended(self) -> None:
        script = self.script()
        with self.interrupted(lambda _ident: self.remote._meanwhile()):  # noqa: SLF001 - its function ran it meanwhile
            code, out, err = run("build", "--remote", str(script))
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"Built on {self.host} as parts/arm.xbf (a new document).", out)
        self.assertIn(f"cad build: the build of parts/arm.py had ended on {self.host} before the cancel reached it", err)
        self.assertEqual(len(self.asked("DELETE")), 1)

    def test_a_verb_on_a_link_is_canceled_the_same(self) -> None:
        link = self.document()
        self.remote.hold()
        with self.interrupted():
            code, out, err = run("inspect", link)
        self.assertEqual((code, out, len(self.asked("DELETE"))), (130, "", 1))
        self.assertIn(f"cad inspect: canceled: cad inspect of {link} on {self.host} was stopped before it began", err)

    def test_ctrl_c_at_a_terminal_cancels_the_build_there(self) -> None:
        """The command itself, in a process of its own, sent the signal a terminal sends: the task is canceled on the
        remote, and the command exits as an interrupted one does."""
        script = self.script()
        self.remote.hold()
        process = subprocess.Popen([sys.executable, "-m", "cad._cli", "build", "--remote", str(script)],
                                   env={**os.environ, "PYTHONPATH": SOURCE_PATH}, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.kill)
        first = process.stderr.readline()  # said once the task has its id: what Ctrl-C now cancels
        self.assertIn("Ctrl-C cancels it", first)
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=60)
        self.assertEqual((process.returncode, out), (130, ""), err)
        self.assertIn("was stopped before it began", err)
        ((path, _headers),) = self.asked("DELETE")
        self.assertEqual(self.remote.service.read(self.token, path.rsplit("/", 1)[1])["state"], "canceled")

    def test_a_process_ended_from_outside_cancels_what_it_waits_for(self) -> None:
        """``tasks.abandon``, what an agent app's stopped tool call runs in the command before it is killed."""
        script = self.script()
        self.remote.hold()
        waiting, done = threading.Event(), threading.Event()
        read = tasks.Tasks.read

        def held(client: Any, ident: str, *, wait: int = tasks.MAX_WAIT) -> dict[str, Any]:
            waiting.set()
            done.wait(30)
            return read(client, ident, wait=0)

        ended: list[int] = []
        with mock.patch.object(tasks.Tasks, "read", held), mock.patch.object(tasks, "PAUSE", 0.0):
            thread = threading.Thread(target=lambda: ended.append(run("build", "--remote", str(script), "--json")[0]),
                                      daemon=True)
            thread.start()
            self.assertTrue(waiting.wait(30))
            tasks.abandon()
            done.set()
            thread.join(30)
        self.assertFalse(thread.is_alive())
        ((path, headers),) = self.asked("DELETE")
        self.assertEqual(headers[GUARDED], "1")
        self.assertEqual(self.remote.service.read(self.token, path.rsplit("/", 1)[1])["state"], "canceled")
        self.assertEqual(ended, [1])  # the command, had it lived, says the task was canceled from elsewhere


class RefusedTest(_Remote):
    def test_the_accounts_limit_is_said_with_what_runs_and_is_not_waited_out(self) -> None:
        from cad_fun.tasks import ACCOUNT_BUILDS

        script = self.script()
        self.remote.hold()
        running = [self.remote.service.started(self.token, {"kind": "build", "name": f"held{n}.py", "code": ARM})
                   for n in range(ACCOUNT_BUILDS)]
        self.remote.clear()
        code, out, err = run("build", "--remote", str(script))
        self.assertEqual((code, out), (1, ""))
        self.assertRegex(err, rf"^cad build: {self.host} did not start the build of parts/arm\.py: .*{ACCOUNT_BUILDS} "
                              r"builds.*\. Run it again in about 10 seconds, once one has ended\n$")
        self.assertEqual(len(self.asked("POST")), 1)  # asked once: refused until one of the account's tasks ends
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], sorted(found["running"]), found["retry_after"], found["status"]),
                         (1, "failed", sorted(running), 10.0, 429))

    def test_an_hours_seconds_spent_say_when_the_hour_ends_and_are_not_waited_out(self) -> None:
        from cad_fun.tasks import HOUR_SECONDS

        budget = mock.patch.dict(HOUR_SECONDS, {"build": 1200, "read": 1800})  # a deployment that gives an hour one
        budget.start()
        self.addCleanup(budget.stop)
        script = self.script()
        service = self.remote.service
        now = service.clock()
        for function in ("build", "read"):  # what the account's tasks ran this hour: all an hour has
            service.tasks.table.put({**service.tasks._spent(self.account, function, now),  # noqa: SLF001
                                     "seconds": HOUR_SECONDS[function], "expires": now + 7200})
        ends = 3600 - now % 3600
        when = f"about {round(ends / 60)} minutes" if ends >= 120 else f"about {ends:.0f} seconds"
        code, out, err = run("build", "--remote", str(script))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"cad build: {self.host} did not start the build of parts/arm.py: this account's builds "
                              f"have run {HOUR_SECONDS['build']} seconds this hour, which is what an account's "
                              f"builds have in one. Run it again when the hour ends, in {when}, or build on this "
                              "computer, where there is no such limit\n")
        self.assertEqual(len(self.asked("POST")), 1)  # asked once, and not again: the hour is not waited out
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["seconds"], found["status"], "running" in found),
                         (1, "failed", HOUR_SECONDS["build"], 429, False))
        self.assertAlmostEqual(found["retry_after"], ends, delta=1)
        # A read's seconds are its own: a verb on a link names the clone, which reads here.
        service.tasks.table.put({**service.tasks._spent(self.account, "build", now), "seconds": 0,  # noqa: SLF001
                                 "expires": now + 7200})
        link = self.document()
        code, out, err = run("inspect", link)
        self.assertEqual((code, out), (1, ""))
        self.assertIn(f"this account's reads have run {HOUR_SECONDS['read']} seconds this hour", err)
        self.assertIn(f"or read it on this computer (`cad clone {link}` writes its files here), where there is no "
                      "such limit\n", err)

    def test_asked_too_often_a_start_says_so_and_a_wait_for_a_task_that_runs_asks_again(self) -> None:
        script = self.script()
        often = remote_service.refusal(429, "too many requests from this account: wait 60 seconds",
                                       "slow down, then ask again", {"retry-after": "60"}, code="rate_limited")
        self.remote.fault("api", "POST", "/api/tasks", often)
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["retry_after"], "running" in found), (1, "failed", 60.0, False))
        self.assertTrue(found["error"].endswith("wait 60 seconds. Run it again in about 60 seconds"), found["error"])
        # Its task started, a read of it refused the same way is asked again after the wait it names: the task is
        # there still, and the command ends as the task does.
        slept: list[float] = []
        client = tasks.Tasks
        self.remote.fault("api", "GET", "/api/tasks/", often)
        with mock.patch.object(tasks, "Tasks", lambda origin: client(origin, sleep=slept.append)):
            code, out, err = run("build", "--remote", str(script), "--json")
        self.assertEqual((code, slept, json.loads(out)["ok"]), (0, [60.0], True), out + err)
        self.assertEqual(len(self.asked("GET")), 2)

    def test_a_remote_with_no_cad_functions_says_so_and_names_this_computer(self) -> None:
        link = self.document()
        self.remote.service.refusing = ClientError("ResourceNotFoundException", "Function not found: arn:aws:lambda")
        code, out, err = run("build", "--remote", str(self.script()))
        self.assertEqual((code, out), (1, ""))
        self.assertRegex(err, rf"^cad build: {self.host} runs no CAD work \(.*\): build and read on this computer\n$")
        self.assertNotIn("arn:", err)
        code, out, _err = run("inspect", link, "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["status"]), (1, "failed", 501))
        self.assertIn(f"(`cad clone {link}` writes the document's files here)", found["error"])

    def test_a_document_being_built_names_the_build_in_the_way(self) -> None:
        script = self.script()
        self.remote.hold()
        first = self.remote.service.started(self.token, {"kind": "build", "name": "parts/arm.py", "code": ARM})
        code, out, _err = run("build", "--remote", str(script), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"], found["task"], found["status"]), (1, "failed", first, 409))
        self.assertIn("parts/arm.py is being built", found["error"])
        self.assertIn("Run it again once that build has ended", found["error"])

    def test_no_sign_in_and_a_credential_without_the_scope_name_cad_login(self) -> None:
        link = self.document()
        script = self.script()
        for words in (("build", "--remote", str(script)), ("inspect", link)):
            with self.subTest(words=words), mock.patch.dict(os.environ, {"CAD_TOKEN": ""}):
                code, out, _err = run(*words, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"], found["next"]), (2, "signin_required", ["cad login"]))
        self.assertEqual(self.remote.seen, [])
        reads = self.remote.service.token(self.account, ["cad:read"])
        with mock.patch.dict(os.environ, {"CAD_TOKEN": reads}):
            code, out, _err = run("build", "--remote", str(script), "--json")
            found = json.loads(out)
            self.assertEqual((code, found["reason"], found["next"], found["status"]),
                             (2, "signin_required", ["cad login"], 403))
            self.assertIn("cad:build", found["error"])
            code, out, err = run("inspect", link, "--json")  # a read needs cad:read alone
            self.assertEqual(code, 0, out + err)

    def test_a_link_that_names_no_document_of_the_accounts_is_not_found(self) -> None:
        link = self.document()
        nobody = f"{self.remote.url}/p/1024a2f2-2b65-4151-8299-282973f2a9fc"
        code, out, _err = run("inspect", nobody, "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"]), (2, "not_found"))
        self.assertIn(f"{nobody} names no document {self.host} lets this account read", found["error"])
        _other, theirs = self.remote.account(f"other{self.accounts}")
        with mock.patch.dict(os.environ, {"CAD_TOKEN": theirs}):  # another account's, not shared: the same words
            code, out, _err = run("inspect", link, "--json")
            self.assertEqual((code, json.loads(out)["reason"]), (2, "not_found"))


class WaitTest(unittest.TestCase):
    def test_a_read_answered_sooner_than_it_asked_is_not_asked_again_at_once(self) -> None:
        """The remote holds a read for the task's end, but answers at once an account that holds all the waits it
        may: the client then pauses before it asks again, and never where the read took its time or the task
        ended."""
        slept: list[float] = []
        now = [0.0]
        found = iter([(0.0, "queued"), (0.2, "running"), (20.0, "running"), (0.0, "done")])

        def read(_client: Any, ident: str, *, wait: int = tasks.MAX_WAIT) -> dict[str, Any]:
            took, state = next(found)
            now[0] += took
            return {"id": ident, "state": state}

        client = tasks.Tasks("https://remote.example", sleep=slept.append, clock=lambda: now[0])
        with mock.patch.object(tasks.Tasks, "read", read):
            ended = client.ended({"id": "t", "state": "queued"})
        self.assertEqual((ended, [round(each, 3) for each in slept]),
                         ({"id": "t", "state": "done"}, [tasks.PAUSE, tasks.PAUSE - 0.2]))


class VerbTest(_Remote):
    """Each verb on a link: what the remote was asked, what this computer was told and what it wrote."""

    def setUp(self) -> None:
        super().setUp()
        self.link = self.document()
        self.ident = self.link.rsplit("/", 1)[1]
        self.out = self.base / "out"

    def test_inspect_answers_the_commands_own_json_and_words(self) -> None:
        code, out, err = run("inspect", self.link)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.splitlines()[:5], ["bracket", "state       file bracket.xbf", "parts       1 in bracket",
                                                "bounds      40 x 20 x 6 mm, from (-20, -10, -3)",
                                                "volume      4,800 mm^3"])
        self.assertNotIn("rebuild", out)  # the command that rebuilds it is one for the computer that holds its script
        self.assertRegex(err, rf"^cad inspect: running on {self.host} \(task [0-9a-f-]{{36}}\); Ctrl-C cancels it\n$")
        # The document by its id, whatever origin its link spells; the command there given the file and --json.
        self.assertEqual(self.bodies(), [{"kind": "inspect", "source": self.ident}])
        self.assertEqual(self.started("inspect")[-1], ["inspect", "bracket.xbf", "--json"])
        code, out, _err = run("inspect", self.link, "--json")
        found = json.loads(out)
        self.assertEqual((code, found["summary"]["volume"], found["summary"]["state"]),
                         (0, 4800.0, {"state": "file", "path": "bracket.xbf"}))
        self.assertNotIn(str(self.base), out)

        # A ref, after the link or beside it; a query; each option as the catalogue's argument of its name.
        self.remote.clear()
        for words in ((self.link, "#top"), (f"{self.link}#top",), (self.link, f"{self.link}#top")):
            with self.subTest(words=words):
                code, out, _err = run("inspect", *words, "--query", "geometry", "--json")
                self.assertEqual((code, json.loads(out)), (0, {"ref": "top", "parts": 1, "volume": 4800.0,
                                                               "query": "geometry"}))
        self.assertEqual(self.bodies(), [{"kind": "inspect", "source": self.ident, "ref": "#top",
                                          "query": "geometry"}] * 3)
        self.assertEqual(self.started("inspect")[-1], ["inspect", "bracket.xbf", "#top", "--query=geometry", "--json"])
        code, out, _err = run("inspect", f"{self.link}#top", "#side", "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "usage"))
        # The command's own refusal there is its refusal here, with its exit status.
        code, out, err = run("inspect", self.link, "#none")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err.splitlines()[-1], "cad inspect: bracket.xbf has nothing #none names")
        code, out, _err = run("inspect", self.link, "#none", "--json")
        self.assertEqual((code, json.loads(out)), (2, {"ok": False, "error": "bracket.xbf has nothing #none names",
                                                       "reason": "invalid_argument"}))

    def test_a_check_on_a_link_is_the_checks_own_lines_and_exit_status(self) -> None:
        code, out, err = run("inspect", self.link, "--interference", "--fit", "pin", "bore", "--min-volume", "0.5")
        self.assertEqual((code, out), (0, "OK bracket: no two parts share volume (1 part at 1 pose)\n"))
        self.assertIn("the interference check said this on stderr\n", err)  # what the command said beside its answer
        self.assertEqual(self.bodies()[-1], {"kind": "inspect", "source": self.ident, "interference": True,
                                             "fit": [["pin", "bore"]], "min_volume": 0.5})
        self.assertEqual(self.started("inspect")[-1][2:], ["--interference", "--fit", "pin", "bore",
                                                           "--min-volume=0.5", "--json"])
        code, out, _err = run("inspect", self.link, "--ranges")
        self.assertEqual((code, out.splitlines()[:2]), (0, ["joint  lower    upper    range",
                                                            "elbow  -90 deg  +45 deg  -90 to 45 deg"]))
        code, out, _err = run("dfm", self.link, "--process", "cnc")
        self.assertEqual((code, out), (0, "OK bracket.xbf: cnc 3-axis milling: 1 part(s), 4800 mm3\n"))
        self.assertEqual(self.bodies()[-1], {"kind": "dfm", "source": self.ident, "process": "cnc"})
        # A part that fails its check: the findings, and the check's exit status.
        code, out, _err = run("dfm", self.link, "--process", "cnc", "--material", "glass")
        self.assertEqual(code, 1)
        self.assertIn("FAILED bracket.xbf: cnc 3-axis milling: 1 blocking finding(s)", out)
        self.assertIn("cnc.wall_thin", out)
        code, out, _err = run("dfm", self.link, "--process", "cnc", "--material", "glass", "--json")
        found = json.loads(out)
        self.assertEqual((code, found["ok"], found["status"], found["findings"][0]["code"]),
                         (1, False, "failed", "cnc.wall_thin"))
        # Not checked, and a command line the check refuses: 3 and 2, as on this computer.
        code, out, err = run("dfm", self.link)
        self.assertEqual((code, out), (3, "NOT CHECKED: not_measured\n"))
        self.assertIn("cad dfm: NOT CHECKED (not_measured): the part declares no process: give --process", err)
        code, out, err = run("dfm", self.link, "--process", "cnc", "--tools", "nonsense")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cad dfm: --tools is end mill diameters in millimetres", err)

    def test_a_snapshot_is_written_where_the_command_writes_it_read_with_no_credential(self) -> None:
        picture = self.out / "bracket.png"
        code, out, err = run("snapshot", self.link, str(picture), "--camera", "front", "--width", "800")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out, f"wrote {picture} (800x1200, solid) in 0.25s\n")
        self.assertEqual(picture.read_bytes(), PNG)
        self.assertEqual(self.bodies(), [{"kind": "snapshot", "source": self.ident, "camera": "front", "width": 800}])
        # The picture's bytes came from the store's short link, at another origin: nothing of the account's went.
        reads = [(path, headers) for method, path, headers in self.remote.stored if method == "GET"]
        self.assertEqual(len(reads), 1)
        self.assertNotIn("authorization", reads[0][1])
        self.assertNotIn(self.token, json.dumps(reads))
        self.assertEqual([path.name for path in self.out.iterdir()], ["bracket.png"])  # nothing left beside it
        # A folder: the picture named after the document, with its time, and --json names it by its path here.
        code, out, _err = run("snapshot", self.link, os.path.join(str(self.out), ""), "--json")
        found = json.loads(out)
        (written,) = [path for path in self.out.iterdir() if path.name != "bracket.png"]
        self.assertEqual((code, found["output"], found["bytes"]), (0, str(written), len(PNG)))
        self.assertRegex(written.name, r"^bracket_\d{8}T\d{6}Z\.png$")
        # What names a place that is no path of this computer's, and what a remote run cannot take.
        for words, reason in (((self.link, self.link), "wrong_type"), ((self.link,), "usage"),
                              ((f"{self.link}#top", str(picture)), "usage")):
            with self.subTest(words=words):
                code, out, _err = run("snapshot", *words, "--json")
                self.assertEqual((code, json.loads(out)["reason"]), (2, reason))

    def test_a_job_of_a_links_pictures_is_drawn_there_and_written_at_its_outputs_paths(self) -> None:
        named = self.out / "front.png"
        job = {"input": self.link, "outputs": [{"label": "front", "camera": "front", "path": str(named)},
                                               {"label": "top", "camera": "top"}]}
        code, out, err = run("snapshot", "--job", json.dumps(job), "--out", str(self.out / "rest"))
        self.assertEqual(code, 0, out + err)
        loose = self.out / "rest" / "bracket-top.png"
        self.assertEqual(out.splitlines(), [f"wrote {named} (1600x1200, solid) in 0.25s",
                                            f"wrote {loose} (1600x1200, solid) in 0.25s"])
        self.assertEqual((named.read_bytes(), loose.read_bytes()), (PNG, PNG))
        # The job as the remote draws it: no path of this computer's in it, and no input but the task's source.
        (sent,) = self.bodies()
        self.assertEqual((sent["source"], json.loads(sent["job"])),
                         (self.ident, {"outputs": [{"label": "front", "camera": "front"},
                                                   {"label": "top", "camera": "top"}]}))
        # A job file is this computer's, read here; a job that names a link and a file is refused.
        packet = self.base / "job.json"
        packet.write_text(json.dumps(job), encoding="utf-8")
        code, out, err = run("snapshot", self.link, "--job", str(packet), "--out", str(self.out / "again"), "--json")
        self.assertEqual(code, 0, out + err)
        self.assertEqual([picture["output"] for picture in json.loads(out)["pictures"]],
                         [str(named), str(self.out / "again" / "bracket-top.png")])
        mixed = {"jobs": [{"input": self.link, "outputs": [{}]}, {"input": str(self.base / "x.step"), "outputs": [{}]}]}
        code, out, _err = run("snapshot", "--job", json.dumps(mixed), "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "invalid_argument"))

    def test_an_export_is_written_at_its_destination_in_the_format_it_names(self) -> None:
        target = self.out / "bracket.stp"
        code, out, err = run("export", self.link, str(target))
        self.assertEqual(code, 0, out + err)
        self.assertEqual((out, target.read_bytes()), (f"wrote {target} ({len(STEP)} B) in 0.02s\n", STEP))
        self.assertEqual(self.bodies(), [{"kind": "export", "source": self.ident, "format": "step"}])
        mesh = self.out / "bracket.mesh"
        code, out, _err = run("export", self.link, str(mesh), "--as", "stl", "--json")
        found = json.loads(out)
        self.assertEqual((code, found["files"][0]["path"], self.bodies()[-1]["format"]), (0, str(mesh), "stl"))
        self.assertTrue(mesh.is_file())
        self.assertFalse(any("authorization" in headers for method, _path, headers in self.remote.stored
                             if method == "GET"))
        # A kind the remote does not write, a destination that is no path of this computer's, and two of them.
        before = len(self.bodies())
        for words, reason, said in (
                ((str(self.out / "arm.urdf"),), "invalid_argument", f"an export on {self.host} writes a file of one of"),
                ((str(self.out / "arm.bin"), "--as", "urdf"), "invalid_argument", "--as urdf: an export on"),
                ((self.link,), "wrong_type", "`cad push` puts a file in the account"),
                ((str(target), str(mesh)), "usage", "writes one destination"),
        ):
            with self.subTest(words=words):
                code, out, _err = run("export", self.link, *words, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"]), (2, reason))
                self.assertIn(said, found["error"])
        self.assertEqual(len(self.bodies()), before)

    def test_an_option_only_this_computer_takes_is_refused_naming_the_clone(self) -> None:
        clone = f"cad clone {self.link}"
        (self.base / "printer.ini").write_text("[printer]\n", encoding="utf-8")
        for words, flag in ((("dfm", self.link, "--process", "printing", "--printer", str(self.base / "printer.ini")),
                             "--printer"),
                            (("inspect", self.link, "--packages", str(self.base)), "--packages"),
                            (("inspect", self.link, "--strict"), "--strict")):
            with self.subTest(flag=flag):
                code, out, _err = run(*words, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"], found["next"]), (2, "invalid_argument", [clone]))
                self.assertIn(f"runs on {self.host}, which takes no {flag}", found["error"])
        self.assertEqual(self.bodies(), [])

    def test_the_options_sent_are_the_catalogues_arguments_and_the_ones_refused_its_local_ones(self) -> None:
        from cad._cli import remote, verbs
        from cad._mcp import catalog
        from cad._service import support

        for verb in remote.VERBS:
            with self.subTest(verb=verb):
                entry = catalog.tool(f"cad_{verb}")
                self.assertIn("hosted", entry["servers"])
                hosted = {each["flag"]: each["name"] for each in entry["arguments"]
                          if "flag" in each and "hosted" in each["servers"]}
                here = set(support.HERE.get(verb, ()))
                local = set(remote._LOCAL.get(verb, {}))  # noqa: SLF001 - the command's own table
                self.assertEqual(here | local, set(catalog._LOCAL_ONLY[verb]))  # noqa: SLF001
                for action in verbs.build_parser(verb)._actions:  # noqa: SLF001 - argparse exposes no public view
                    flags = [flag for flag in action.option_strings if flag.startswith("--")]
                    if not flags or action.dest == "help" or "--json" in flags or set(flags) & (here | local):
                        continue
                    flag = max(flags, key=len)
                    self.assertEqual(hosted.get(flag), flag.removeprefix("--").replace("-", "_"), flag)

    def test_a_file_that_arrives_as_other_bytes_is_not_written(self) -> None:
        target = self.out / "bracket.step"
        target.parent.mkdir()
        target.write_bytes(b"what was there")
        self.remote.fault("store", "GET", "/", (200, {"content-type": "application/octet-stream"}, STEP[:-3]))
        code, out, _err = run("export", self.link, str(target), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["reason"]), (1, "failed"))
        self.assertIn("its file could not be read here", found["error"])
        self.assertEqual((target.read_bytes(), [path.name for path in self.out.iterdir()]),
                         (b"what was there", ["bracket.step"]))


class HereTest(_Remote):
    """What works on a file of this computer's takes no document's link, and says what does."""

    def test_fea_and_push_refuse_a_link_naming_the_clone_and_the_viewer_opens_it_in_the_browser(self) -> None:
        link = f"{self.remote.url}/p/1024a2f2-2b65-4151-8299-282973f2a9fc"
        for words, takes in ((("fea", link), "cad fea takes a file of this computer's, which it solves here"),
                             (("push", link), "cad push takes")):
            with self.subTest(words=words):
                code, out, _err = run(*words, "--json")
                found = json.loads(out)
                self.assertEqual((code, found["reason"], found["next"]), (2, "wrong_type", [f"cad clone {link}"]))
                self.assertIn(f"{link} is a document on {self.host}, not a file of this computer's: {takes}",
                              found["error"])
        self.assertEqual(self.remote.seen, [])
        # The viewer of a link is the link: nothing of this computer's is started or read for it.
        with mock.patch("webbrowser.open") as opened:
            code, out, err = run("viewer", link, "--no-open")
            self.assertEqual((code, out), (0, link + "\n"), err)
            code, out, _err = run("viewer", f"{link}#plate", "--json", "--no-open")
            self.assertEqual((code, json.loads(out)), (0, {"ok": True, "url": link, "documents": [
                {"url": link, "id": link.rsplit("/", 1)[1], "remote": self.remote.url}]}))
            opened.assert_not_called()
        self.assertFalse(any(path.name != "commands.lock" for path in (self.base / "engine").glob("*")))  # no viewer
        self.assertEqual(self.remote.seen, [])


@unittest.skipUnless(sys.platform.startswith("linux"), "the remote's CAD functions run on Linux")
@unittest.skipIf(importlib.util.find_spec("build123d") is None, "this checkout has no kernel")
class RealTest(_Remote):
    """Once with the command itself on the remote's side (``Remote.real``): a pushed STEP inspected by its link answers
    what the same command answers for the file, and an export of it is a STEP of the same solid."""

    def test_a_verb_on_a_link_answers_what_the_command_answers_for_the_file(self) -> None:
        from cad import _libcad

        if _libcad.library() is None:
            self.skipTest("this checkout has no kernel: the native library is not built")
        import build123d as bd

        from tests.python.support import viewer_service

        step = self.parts / "block.step"
        bd.export_step(bd.Box(10, 6, 4), str(step))
        env = {**os.environ, "PYTHONPATH": SOURCE_PATH}

        def cad(*args: str) -> Any:
            return viewer_service.run([sys.executable, "-m", "cad._cli", *args], env=env, cwd=self.parts)

        self.addCleanup(lambda: cad("viewer", "stop"))
        pushed = cad("push", "block.step", "--json")
        self.assertEqual(pushed.returncode, 0, pushed.stdout + pushed.stderr)
        link = json.loads(pushed.stdout.splitlines()[-1])["files"][0]["link"]
        self.remote.real = True
        self.addCleanup(setattr, self.remote, "real", False)
        self.addCleanup(lambda: self.remote._work and self.remote._work[0].kill())  # noqa: SLF001 - its engine there
        here = json.loads(cad("inspect", "block.step", "--json").stdout)["summary"]
        code, out, err = run("inspect", link, "--json")
        self.assertEqual(code, 0, out + err)
        there = json.loads(out)["summary"]
        self.assertEqual((there["volume"], there["bounds"], there["parts"]),
                         (here["volume"], here["bounds"], here["parts"]))
        self.assertEqual((here["volume"], there["state"]["path"]), (240.0, "block.step"))  # the file, as it is there
        text = run("inspect", link)[1]
        self.assertEqual(text.splitlines()[3:5], cad("inspect", "block.step").stdout.splitlines()[3:5])
        target = self.base / "out" / "block.stl"
        code, out, err = run("export", link, str(target))
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, rf"^wrote {target} \(\d[\d.]* ?[kKM]?B\) in ")
        self.assertGreater(target.stat().st_size, 200)


if __name__ == "__main__":
    unittest.main()
