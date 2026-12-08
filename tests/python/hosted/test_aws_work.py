"""The hosted service's CAD functions (apps/hosted/aws/service/cad_fun/work): a task started through the API, run as
its function's invocation runs it, and read back through the API. The command a run starts is a stand-in that
answers as ``cad`` does (``aws_tasks.stub_python``), so what is held here is the handlers' own: what they place, how
they start and stop a run, what they leave under the task's prefix and what the service makes of it. Where this
checkout has the kernel, one build and one inspect run the real command (``RealTest``)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.python.hosted.aws_service import BUCKET, ORIGIN, payload
from tests.python.hosted.aws_tasks import GUARD, PNG, STEP, Context, TaskService, starts, stub_python
from tests.python.support.paths import REPO_ROOT, SOURCE_PATH
from tests.python.support.tmp_root import temporary_directory

from cad import _libcad
from cad_fun import tasks as tasks_module
from cad_fun.work import build as building
from cad_fun.work import read as reading
from cad_fun.work import warm as warming
from cad_fun.work.function import RESERVE, handle
from cad_fun.work.runs import MARK, Scratch

LINUX = sys.platform.startswith("linux")
WHY = "the CAD functions run on Linux: a run's processes are found by /proc"
MODULE = "import json\n\nfrom cad import xbf\n\n\n@xbf\ndef arm():\n    ...\n"
BRACKET = """\
import build123d as bd
from cad import xbf


@xbf
def bracket():
    body = bd.Box(40, 20, 6) - bd.Cylinder(4, 6)
    body.label = "bracket"
    return body
"""


def script():
    """The deploy script, as a module."""
    spec = importlib.util.spec_from_file_location("hosted_aws", REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gone(pid: int, seconds: float = 5.0) -> bool:
    """Whether the process ``pid`` has ended, within ``seconds``."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        try:
            status = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        except OSError:
            return True
        if status[status.rfind(")") + 2:][:1] == "Z":
            return True
        time.sleep(0.05)
    return False


class Stubbed(unittest.TestCase):
    """A service, an account and a scratch folder whose runs start the stand-in command."""

    def setUp(self) -> None:
        folder = temporary_directory(prefix="work-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "stub").mkdir()
        self.python, self.log = stub_python(root / "stub")
        self.scratch = Scratch(root / "scratch", extra={"STUB_LOG": str(self.log)})
        self.addCleanup(self.scratch.kill)
        self.service = TaskService()
        self.alice = self.service.account("alice")
        self.token = self.service.token(self.alice)

    def build(self, code: str, name: str = "robots/arm.py", model: str | None = "arm", **options) -> dict:
        """A build started and run: its task as the API reads it."""
        ident = self.service.started(self.token, {"kind": "build", "name": name, "code": code, "model": model})
        ran = self.service.run(self.scratch, self.python, **options)
        self.assertEqual(ran["ran"], True, ran)
        return self.service.read(self.token, ident)

    def verb(self, body: dict, **options) -> dict:
        ident = self.service.started(self.token, body)
        self.assertEqual(self.service.run(self.scratch, self.python, **options)["ran"], True)
        return self.service.read(self.token, ident)


@unittest.skipUnless(LINUX, WHY)
class BuildTest(Stubbed):
    def test_a_build_commits_the_models_document_with_its_source_and_records_its_report(self) -> None:
        with mock.patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": "the-roles-secret", "AWS_SESSION_TOKEN": "its-token"}):
            task = self.build(MODULE)
        self.assertEqual(task["state"], "done", task)
        result = task["result"]
        document = result["document"]
        self.assertEqual({key: document[key] for key in ("kind", "name", "location", "new")},
                         {"kind": "xbf", "name": "arm.xbf", "location": "robots/arm.xbf", "new": True})
        self.assertEqual(document["link"], f"{ORIGIN}/p/{document['id']}")
        # The report is the command's own, its files by their names in the account, never this machine's paths.
        report = result["report"]
        self.assertEqual((report["ok"], report["model"], report["wall"], report["fresh"]), (True, "arm", 0.12, True))
        self.assertEqual(report["source"], {"script": "robots/arm.py", "name": "arm", "xbf": "robots/arm.xbf"})
        self.assertEqual(sorted(report["files"]), ["robots/arm.step", "robots/arm.xbf"])
        self.assertNotIn(str(self.scratch.work), json.dumps(task))
        self.assertEqual(result["warm"], False)
        # What the module printed is the build's stdout, as cad build shows it on a computer, less the command's
        # own JSON lines, which are the report.
        self.assertEqual(result["stdout"], "the module printed this\n")
        self.assertEqual(result["stderr"], "")
        # A file the model derives beside its document is named, and not kept; what is no document is neither.
        self.assertEqual(result["left_out"], [{"name": "robots/arm.step", "bytes": 13}])
        self.assertEqual(set(task["timings"]), {"queued", "cold", "prepare", "run", "keep", "work", "settle"})
        # The document opens: the .xbf its own file, the module its source, its parameters the report's.
        opened = self.service.call("GET", f"/api/documents/{document['id']}", token=self.token)
        self.assertEqual(opened["statusCode"], 200)
        read = payload(opened)
        self.assertEqual((read["kind"], read["name"], read["version"]), ("xbf", "arm.xbf", document["version"]))
        self.assertEqual(([file["name"] for file in read["files"]], [file["name"] for file in read["source"]],
                          read["location"]), (["arm.xbf"], ["arm.py"], "robots/arm.xbf"))
        held = self.service.store.document(document["id"])
        self.assertEqual(held["parameters"], [{"name": "width", "value": 40, "kind": "float", "min": 10, "max": 80,
                                               "step": None, "unit": "mm"}])
        self.assertEqual(self.service.s3.objects[(BUCKET, f"accounts/{self.alice}/blobs/{held['files'][0]['version']}")]
                         ["Body"], b"XBF " + MODULE.encode())
        # The run: the command's own program, in the scratch folder, the module alone there.
        [start] = starts(self.log)
        self.assertEqual((start["module"], start["cwd"], start["found"]),
                         ("cad._internal.program", str(self.scratch.work), ["robots/arm.py"]))
        self.assertEqual(start["argv"][-2:], ["robots/arm.py", "arm"])
        self.assertEqual(start["argv"], building.program(self.python, "robots/arm.py", "arm")[4:])
        # Its environment is made for it: the mark, cad's folders, and nothing of the function's own.
        environ = start["environ"]
        self.assertEqual(environ[MARK], self.scratch.mark)
        self.assertEqual([name for name in environ if name.startswith("AWS_")], [])
        self.assertNotIn("the-roles-secret", json.dumps(environ))
        self.assertEqual({name: environ[name] for name in ("CAD_READER", "CAD_TELEMETRY", "CAD_UPDATE_CHECK")},
                         {"CAD_READER": "0", "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0"})
        for name in ("HOME", "TMPDIR", "CAD_STATE_DIR", "CAD_CACHE_DIR", "CAD_RUNTIME_DIR"):
            self.assertTrue(environ[name].startswith(str(self.scratch.root)), name)
            self.assertEqual(os.stat(environ[name]).st_mode & 0o077, 0, name)  # this user's alone

    def test_the_next_build_of_a_module_is_its_documents_next_version(self) -> None:
        first = self.build(MODULE)["result"]["document"]
        again = self.build(MODULE + "# WARM\n")
        second = again["result"]["document"]
        self.assertEqual((second["id"], second["new"], again["result"]["warm"]), (first["id"], False, True))
        self.assertNotEqual(second["version"], first["version"])
        rows, _more = self.service.store.documents(self.alice, 10)
        self.assertEqual([row["id"] for row in rows], [first["id"]])
        other = self.build(MODULE, name="robots/leg.py", model=None)["result"]["document"]  # another module's is its own
        self.assertEqual((other["location"], other["new"]), ("robots/leg.xbf", True))
        # Each run starts in an empty folder: what the last one placed and wrote is gone.
        self.assertEqual([start["found"] for start in starts(self.log)],
                         [["robots/arm.py"], ["robots/arm.py"], ["robots/leg.py"]])
        self.assertEqual(starts(self.log)[-1]["argv"][-1], "robots/leg.py")  # no model named: the module's one

    def test_a_failing_module_records_pythons_own_words_and_the_builds_output(self) -> None:
        task = self.build('import json\n\n\ndef arm():\n    raise ValueError("Box width must be positive")\n')
        self.assertEqual(task["state"], "failed")
        self.assertNotIn("result", task)
        error = task["error"]
        self.assertEqual((error["reason"], error["message"], error["exit"]),
                         ("failed", "ValueError: Box width must be positive", 1))
        self.assertIn('File "robots/arm.py", line 6, in arm', error["error"])
        self.assertIn("Traceback (most recent call last):", error["stderr"])
        self.assertIn("the model printed this before it failed", error["stdout"])
        self.assertNotIn(str(self.scratch.work), json.dumps(task))
        self.assertEqual(self.service.store.documents(self.alice, 10), ([], False))  # nothing was committed
        self.assertEqual(self.build(MODULE)["state"], "done")  # and its document is held no longer

    def test_a_model_the_module_does_not_give_is_refused_as_the_command_refuses_it(self) -> None:
        task = self.build("import json\n# SEVERAL\n", model=None)
        self.assertEqual((task["state"], task["error"]["reason"], task["error"]["exit"]), ("failed", "usage", 2))
        self.assertEqual(task["error"]["models"], ["robots/arm.py::first", "robots/arm.py::second"])
        self.assertIn("declares 2 models", task["error"]["message"])

    def test_a_module_that_needs_a_package_the_image_lacks_is_refused_saying_which(self) -> None:
        header = '# /// script\n# dependencies = ["cad[build123d]", "Absent_Package>=3"]\n# ///\n'
        code = (header + "import json\nimport os.path\nimport absent_module.parts\nfrom other_absent import thing\n"
                "from . import beside\ntry:\n    import optional_absent\nexcept ImportError:\n    optional_absent = None\n")
        self.assertEqual(building.wanted(code, "robots/arm.py"), ["absent-package", "absent_module", "other_absent"])
        self.assertEqual(building.wanted("import arm\nimport json\n", "robots/arm.py"), [])  # itself, by its name
        self.assertEqual(building.wanted("def broken(:\n", "arm.py"), [])  # Python says that one, when it runs
        task = self.build(code)
        self.assertEqual(task["state"], "failed")
        error = task["error"]
        self.assertEqual((error["reason"], error["missing"]),
                         ("missing_package", ["absent-package", "absent_module", "other_absent"]))
        self.assertIn("robots/arm.py asks for absent-package, absent_module, other_absent", error["message"])
        self.assertEqual(error["packages"], building.held())
        self.assertTrue(all(len(entry.split(" ")) == 2 for entry in error["packages"]), error["packages"])
        self.assertEqual(starts(self.log), [])  # refused before anything ran
        # One whose import is only met at run time fails in Python's words, and is named the same way.
        late = self.build("import json\n# ABSENT\n")["error"]
        self.assertEqual((late["reason"], late["missing"], late["message"]),
                         ("missing_package", ["absent_at_run_time"],
                          "ModuleNotFoundError: No module named 'absent_at_run_time'"))

    def test_a_cancel_mid_build_kills_everything_the_build_started(self) -> None:
        ident = self.service.started(self.token, {"kind": "build", "name": "robots/arm.py", "code": "# SLOW\n"})
        pid_file = self.log.parent / "child.pid"

        def cancels() -> None:  # the account, once the build runs and has started a process of its own
            until = time.monotonic() + 20
            while not pid_file.exists() and time.monotonic() < until:
                time.sleep(0.05)
            self.service.call("DELETE", f"/api/tasks/{ident}", token=self.token, headers=GUARD)

        other = threading.Thread(target=cancels)
        other.start()
        began = time.monotonic()
        ran = self.service.run(self.scratch, self.python)
        other.join()
        self.assertEqual(ran, {"ran": True, "state": "canceled"})
        self.assertLess(time.monotonic() - began, 15)
        task = self.service.read(self.token, ident)
        self.assertEqual((task["state"], task["error"]["reason"]), ("canceled", "canceled"))
        self.assertIn("started", task["error"]["stdout"])
        # Nothing survives: not the run, not the process it started in a session of its own (as the engine's
        # workers are), which no kill of the run's group reaches.
        self.assertEqual(self.scratch.marked(), [])
        self.assertTrue(gone(int(pid_file.read_text(encoding="utf-8"))))
        self.assertEqual(self.service.store.documents(self.alice, 10), ([], False))
        # Nor any file: the scratch is as it was before the account's first run.
        self.assertEqual([path for path in self.scratch.root.rglob("*") if path.is_file()], [])
        # The account's next build starts clean, in the same instance.
        self.assertEqual(self.build(MODULE)["state"], "done")
        self.assertEqual(starts(self.log)[-1]["found"], ["robots/arm.py"])

    def test_a_build_past_its_time_is_killed_and_says_so(self) -> None:
        task = self.build("# SLOW\n", seconds=RESERVE["build"] + 1.5)
        self.assertEqual((task["state"], task["error"]["reason"]), ("failed", "timeout"))
        self.assertEqual(self.scratch.marked(), [])
        self.assertTrue(gone(int((self.log.parent / "child.pid").read_text(encoding="utf-8"))))


    def test_a_build_given_less_than_its_functions_time_is_killed_at_what_it_was_given(self) -> None:
        # What the account's builds have left of the hour is what the build's invocation carries, and its function
        # holds the run to it as it holds it to its own time.
        with mock.patch.dict(tasks_module.HOUR_SECONDS, {"build": 2}), \
                mock.patch.object(tasks_module, "LEAST_SECONDS", 1):
            ident = self.service.started(self.token, {"kind": "build", "name": "robots/arm.py", "code": "# SLOW\n"})
            self.assertEqual(self.service.invoked[0][2]["seconds"], 2)
            began = time.monotonic()
            self.assertEqual(self.service.run(self.scratch, self.python)["ran"], True)
            self.assertLess(time.monotonic() - began, 30)
            task = self.service.read(self.token, ident)
        self.assertEqual((task["state"], task["error"]["reason"]), ("failed", "timeout"), task)
        self.assertIn("it had the 2 seconds this account's builds had left of the hour's 2", task["error"]["message"])
        self.assertTrue(gone(int((self.log.parent / "child.pid").read_text(encoding="utf-8"))))


@unittest.skipUnless(LINUX, WHY)
class ReadTest(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        self.document = self.service.document(self.alice, {"bracket.xbf": b"an xbf", "meshes/skin.stl": b"a mesh"},
                                              location="parts/bracket.xbf")

    def test_a_verb_runs_the_command_on_the_documents_files_and_answers_its_json(self) -> None:
        task = self.verb({"kind": "inspect", "source": "parts/bracket.xbf", "query": "summary", "ref": "#f1"})
        self.assertEqual(task["state"], "done", task)
        said = task["result"]["json"]
        self.assertEqual(said["argv"], ["inspect", "bracket.xbf", "#f1", "--query=summary", "--json"])
        # The document's files are placed at their names; the answer names them so, never by this machine's paths.
        self.assertEqual((said["file"], said["bytes"], said["files"]),
                         ("bracket.xbf", 6, ["bracket.xbf", "meshes/skin.stl"]))
        self.assertEqual(task["result"]["files"], [])
        self.assertEqual(set(task["timings"]), {"queued", "cold", "prepare", "run", "keep", "work", "settle"})
        [start] = starts(self.log)
        self.assertEqual((start["module"], start["cwd"]), ("cad._cli", str(self.scratch.work)))
        self.assertEqual(start["environ"]["CAD_READER"], "0")  # the document is read in the command's own process
        self.assertEqual(self.scratch.marked(), [])
        self.assertEqual(set(reading.KINDS), {"inspect", "snapshot", "export", "dfm", "pieces"})

    def test_a_snapshots_picture_is_answered_as_a_link(self) -> None:
        task = self.verb({"kind": "snapshot", "source": self.document["id"], "camera": "iso"})
        [file] = task["result"]["files"]
        self.assertEqual((file["name"], file["bytes"]), ("bracket.png", len(PNG)))
        self.assertEqual(self.service.s3.fetch(file["url"]), (PNG, "image/png"))
        self.assertIn(f"tmp/tasks/{self.alice}/{task['id']}/out/bracket.png", file["url"])
        job = self.verb({"kind": "snapshot", "source": self.document["id"], "job": "{\"outputs\": []}"})
        self.assertEqual([file["name"] for file in job["result"]["files"]], ["front.png", "top.png"])
        self.assertEqual(starts(self.log)[-1]["argv"][-2:], ["--out=.out/", "--json"])

    def test_an_export_is_a_link_or_where_a_destination_is_named_a_document(self) -> None:
        task = self.verb({"kind": "export", "source": self.document["id"], "format": "step"})
        [file] = task["result"]["files"]
        self.assertEqual(file["name"], "bracket.step")
        self.assertEqual(self.service.s3.fetch(file["url"]), (STEP, "application/step"))
        self.assertNotIn("document", task["result"])
        kept = self.verb({"kind": "export", "source": self.document["id"], "format": "step",
                          "dst": "exports/bracket.step"})
        document = kept["result"]["document"]
        self.assertEqual((kept["result"]["files"], document["name"], document["location"], document["kind"],
                          document["new"]), ([], "bracket.step", "exports/bracket.step", "step", True))
        opened = payload(self.service.call("GET", f"/api/documents/{document['id']}", token=self.token))
        self.assertEqual(([file["name"] for file in opened["files"]], opened["location"]),
                         (["bracket.step"], "exports/bracket.step"))
        again = self.verb({"kind": "export", "source": self.document["id"], "format": "step",
                           "dst": "exports/bracket.step"})["result"]["document"]
        self.assertEqual((again["id"], again["new"]), (document["id"], False))

    def test_the_commands_refusal_is_the_tasks_failure_with_its_reason(self) -> None:
        task = self.verb({"kind": "inspect", "source": self.document["id"], "ref": "#refused"})
        self.assertEqual(task["state"], "failed")
        error = task["error"]
        self.assertEqual((error["reason"], error["exit"], error["message"]),
                         ("invalid_argument", 2, "no such reference #refused"))
        self.assertIn("cad inspect: no such reference #refused", error["stderr"])
        self.assertEqual(error["json"]["ok"], False)

    def test_a_read_is_of_the_document_as_it_was_when_the_task_was_started(self) -> None:
        ident = self.service.started(self.token, {"kind": "dfm", "source": self.document["id"]})
        self.service.dynamodb.items["t-documents"].clear()  # deleted meanwhile: the task holds its files' links
        self.service.run(self.scratch, self.python)
        task = self.service.read(self.token, ident)
        self.assertEqual((task["state"], task["result"]["json"]["bytes"]), ("done", 6))

    def test_a_tasks_form_writes_under_its_own_prefix_and_no_more_than_it_may(self) -> None:
        self.service.started(self.token, {"kind": "inspect", "source": self.document["id"]})
        form = self.service.invoked[0][2]["upload"]
        held = self.scratch.fresh() / "made"
        held.write_bytes(b"made")
        carry = self.service.carry
        self.assertEqual(carry.upload(form, "out/made", held), 4)
        with self.assertRaises(OSError):  # another account's bytes, by a prefix that is not the task's
            carry.upload({**form, "prefix": f"accounts/{self.alice}/blobs/"}, "0" * 64, held)
        with self.assertRaises(OSError), mock.patch.object(building, "MAX_DOCUMENT", 0):
            held.write_bytes(b"x" * 9)
            policy = json.loads(form["fields"]["policy"])
            policy["conditions"][0][2] = 8
            carry.upload({**form, "fields": {**form["fields"], "policy": json.dumps(policy)}}, "out/made", held)


@unittest.skipUnless(LINUX, WHY)
class InvocationTest(Stubbed):
    def test_an_invocation_for_another_tenant_or_delivered_twice_runs_nothing(self) -> None:
        ident = self.service.started(self.token, {"kind": "build", "name": "arm.py", "code": MODULE})
        self.service.invoked *= 3
        self.assertEqual(self.service.run(self.scratch, self.python, tenant="someone-else")["ran"], False)
        self.assertEqual(self.service.read(self.token, ident)["state"], "queued")
        self.assertEqual(self.service.run(self.scratch, self.python)["ran"], True)
        self.assertEqual(self.service.run(self.scratch, self.python)["ran"], False)
        self.assertEqual(len(starts(self.log)), 1)
        self.assertEqual(self.service.read(self.token, ident)["state"], "done")
        logged = json.loads(self.service.logged[1])  # one line an invocation: the task, how it ended, its timings
        self.assertEqual((logged["task"], logged["state"], set(logged["timings"]) >= {"queued", "work"}),
                         (ident, "done", True))

    def test_a_failure_of_ours_ends_the_task_and_names_nothing_of_the_backend(self) -> None:
        ident = self.service.started(self.token, {"kind": "build", "name": "arm.py", "code": MODULE})

        def fails(*_asked):
            raise RuntimeError("arn:aws:iam::000000000000:role/the-functions-role may not read it")

        self.service.carry.fetch = fails
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            self.service.run(self.scratch, self.python)
        task = self.service.read(self.token, ident)
        self.assertEqual((task["state"], task["error"]["reason"]), ("failed", "internal_error"))
        self.assertNotIn("arn:", json.dumps(task))
        self.assertIn("RuntimeError", task["error"]["message"])
        self.assertIn("arn:aws:iam", logged.getvalue())  # the function's own log says what it was

    def test_a_warm_up_is_no_accounts_and_runs_under_its_own_tenant_alone(self) -> None:
        """The deploy's warm-up (``work/warm.py``): the image's own model built by the command's program, with no
        task, no link and nothing of an account's."""
        self.service.carry = None  # it reads and writes nothing of the bucket's
        asked = {"warm": True}
        self.assertEqual(handle("build", asked, Context(self.alice), scratch=self.scratch, carry=None, tenants=True,
                                python=self.python), {"ran": False, "why": "a warm-up is no account's"})
        self.assertEqual(starts(self.log), [])
        answered = handle("build", asked, Context(warming.TENANT), scratch=self.scratch, carry=None, tenants=True,
                          python=self.python, cold={"cold": True, "init": 1.5})
        self.assertEqual({key: answered[key] for key in ("warm", "built", "cold", "init")},
                         {"warm": True, "built": True, "cold": True, "init": 1.5})
        self.assertNotIn("read", answered)
        [start] = starts(self.log)
        self.assertEqual((start["module"], start["argv"], start["found"]),
                         ("cad._internal.program", ["--build", "--json", "warm.py"], ["warm.py"]))
        # The read function reads the model back too, so the command's own start is paid here as well.
        answered = handle("read", asked, Context(warming.TENANT, 300), scratch=self.scratch, carry=None, tenants=True,
                          python=self.python)
        self.assertEqual((answered["built"], answered["read"], answered["cold"]), (True, True, False))
        self.assertEqual(starts(self.log)[-1]["argv"], ["inspect", "warm.xbf", "--json"])
        # Nothing stays, and the deploy script asks as the tenant the function expects.
        self.assertEqual([path for path in self.scratch.root.rglob("*") if path.is_file()], [])
        self.assertEqual(script().WARM_TENANT, warming.TENANT)

    def test_a_task_sent_to_the_other_function_is_not_run(self) -> None:
        ident = self.service.started(self.token, {"kind": "build", "name": "arm.py", "code": MODULE})
        [(function, account, sent)] = self.service.invoked
        self.service.invoked[:] = [("f-read", account, sent)]
        with contextlib.redirect_stderr(io.StringIO()):
            self.service.run(self.scratch, self.python)
        self.assertEqual(self.service.read(self.token, ident)["error"]["reason"], "internal_error")
        self.assertEqual(starts(self.log), [])


@unittest.skipUnless(LINUX, WHY)
@unittest.skipIf(_libcad.library() is None or importlib.util.find_spec("build123d") is None,
                 "this checkout has no kernel: the native library is not built, or build123d is not installed")
class RealTest(unittest.TestCase):
    """One build and one inspect with the command itself: the kernel, the engine's worker, the real report."""

    def test_a_model_is_built_from_its_code_committed_and_inspected(self) -> None:
        folder = temporary_directory(prefix="work-")
        self.addCleanup(folder.cleanup)
        scratch = Scratch(Path(folder.name), extra={"PYTHONPATH": SOURCE_PATH})
        self.addCleanup(scratch.kill)
        service = TaskService()
        alice = service.account("alice")
        token = service.token(alice)
        ident = service.started(token, {"kind": "build", "name": "parts/bracket.py", "code": BRACKET})
        self.assertEqual(service.run(scratch, sys.executable)["ran"], True)
        task = service.read(token, ident)
        self.assertEqual(task["state"], "done", task)
        report = task["result"]["report"]
        self.assertEqual((report["ok"], report["model"], report["source"]["name"], report["source"]["xbf"]),
                         (True, "parts/bracket.py::bracket", "bracket", "parts/bracket.xbf"))
        self.assertIn("wall", report)
        document = task["result"]["document"]
        opened = payload(service.call("GET", f"/api/documents/{document['id']}", token=token))
        self.assertEqual(([file["name"] for file in opened["files"]], [file["name"] for file in opened["source"]],
                          opened["location"]), (["bracket.xbf"], ["bracket.py"], "parts/bracket.xbf"))
        self.assertGreater(opened["files"][0]["size"], 1000)
        # The worker that built it is the scratch's, marked, and is killed with it.
        self.assertEqual(report["fresh"], True)
        self.assertTrue(scratch.marked())
        ident = service.started(token, {"kind": "inspect", "source": "parts/bracket.xbf"})
        self.assertEqual(service.run(scratch, sys.executable)["ran"], True)
        task = service.read(token, ident)
        self.assertEqual(task["state"], "done", task)
        self.assertIsInstance(task["result"]["json"], dict)
        self.assertNotIn(folder.name, json.dumps(task))
        self.assertEqual(scratch.marked(), [])  # a read keeps nothing running, and ends the worker with it
        # A model that fails says so in Python's own words.
        ident = service.started(token, {"kind": "build", "name": "parts/bad.py", "code": BRACKET.replace(
            "bd.Box(40, 20, 6)", "bd.Box(0, 20, 6)").replace("def bracket", "def bad")})
        self.assertEqual(service.run(scratch, sys.executable)["ran"], True)
        failed = service.read(token, ident)
        self.assertEqual((failed["state"], failed["error"]["reason"]), ("failed", "failed"), failed)
        self.assertIn("Error", failed["error"]["message"])
        self.assertIn("parts/bad.py", failed["error"]["error"])

    def test_a_warm_up_builds_and_reads_the_model_the_image_carries(self) -> None:
        folder = temporary_directory(prefix="work-")
        self.addCleanup(folder.cleanup)
        scratch = Scratch(Path(folder.name), extra={"PYTHONPATH": SOURCE_PATH})
        self.addCleanup(scratch.kill)
        answered = handle("read", {"warm": True}, Context(warming.TENANT, 300), scratch=scratch, carry=None,
                          tenants=True)
        self.assertEqual((answered["warm"], answered["built"], answered["read"], answered["cold"]),
                         (True, True, True, False), answered)
        self.assertNotIn("stderr", answered)
        self.assertEqual(scratch.marked(), [])  # nothing of it stays: the next account's task starts clean
        self.assertEqual([path for path in scratch.root.rglob("*") if path.is_file()], [])

    def test_the_process_that_asks_for_a_build_loads_no_kernel(self) -> None:
        """The command's own program (``cad._internal.program --build``) imports the module and hands the build to
        its worker: a module that says ``import build123d as bd`` costs that process no kernel, so a warm build is
        the worker's time alone."""
        folder = temporary_directory(prefix="work-")
        self.addCleanup(folder.cleanup)
        scratch = Scratch(Path(folder.name), extra={"PYTHONPATH": SOURCE_PATH})
        self.addCleanup(scratch.kill)
        work = scratch.fresh()
        (work / "bracket.py").write_text(BRACKET, encoding="utf-8")
        self.assertEqual(building.program("python", "bracket.py", "bracket")[1:],
                         ["-P", "-m", "cad._internal.program", "--build", "--json", "bracket.py", "bracket"])
        asked = ("import sys\nfrom cad._internal import program\ncode = program.build(['--json', 'bracket.py'])\n"
                 "print('kernel:', sorted(name for name in ('OCP', 'build123d.topology', 'numpy') if name in "
                 "sys.modules), file=sys.stderr)\nraise SystemExit(code)\n")
        ran = scratch.run([sys.executable, "-P", "-c", asked], seconds=300)
        self.assertEqual(ran.exit, 0, ran.stderr)
        self.assertIn("kernel: []", ran.stderr)
        self.assertIn('"ok": true', ran.stdout)


if __name__ == "__main__":
    unittest.main()
