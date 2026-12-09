"""The hosted service's tasks (apps/hosted/service/cad_fun/tasks.py) as its URL offers them: what starts one,
who may, what it reads as while it waits, runs and ends, and each refusal. No function runs a task here: a test
leaves under the task's prefix what its function would (``TaskService.took``, ``left``), and the service settles it."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.python.hosted.aws_fakes import ClientError
from tests.python.hosted.aws_service import BUCKET, ORIGIN, payload
from tests.python.hosted.aws_tasks import GUARD, PNG, TASKS, TaskService
from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

from cad._mcp import catalog
from cad_fun import tasks as tasks_module
from cad_fun import verbs
from cad_fun.work import read as reading
from cad_fun.storage import SWEEP_GRACE, blob_key
from cad_fun.tasks import (ACCOUNT_BUILDS, ACCOUNT_TASKS, HOUR_SECONDS, KINDS, MAX_WAIT, QUEUE_SECONDS, SECONDS,
                           kept_file_key, kept_result_key, temporary_key)

SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"
TEMPLATE = REPO_ROOT / "apps" / "hosted" / "template.yaml"
FAKES = Path(__file__).resolve().parent

# The API's package alone (no site-packages: -S) starts a task of each kind: the command's catalogue is in it.
SERVE = """
import json, sys, sysconfig
sys.path[:0] = sys.argv[1:3]
from aws_fakes import FakeDynamoDB, FakeHttp, FakeS3
from cad_fun.app import Facts, HostedApp
from cad_fun.auth.accounts import Identity
from cad_fun.auth.routes import Auth
from cad_fun.auth.settings import Settings
from cad_fun.auth.store import AuthTables
from cad_fun.function import answer
from cad_fun.storage import Store, Tables
from cad_fun.tasks import Functions, Tasks
tables = Tables("a", "d", "f", "t")
dynamodb = FakeDynamoDB({"accounts": "a", "documents": "d", "feed": "f", "tokens": "t", "identities": "i",
                         "sessions": "s", "codes": "c", "oauth": "o"})
dynamodb.schemas["k"], dynamodb.items["k"] = {"key": ("account", "sk")}, {}
s3 = FakeS3()
s3.generate_presigned_post = lambda **asked: {"url": "https://b.s3.example/", "fields": {"key": asked["Key"]}}
store = Store(s3, dynamodb, "b", tables)
auth = Auth(dynamodb=dynamodb, tables=tables, auth=AuthTables("i", "s", "c", "o"), store=store,
            settings=lambda: Settings(), mailer=None, http=FakeHttp())
alice = auth.accounts.sign_in(Identity("email", "alice@example.com", "alice@example.com", ""))
secret = auth.tokens.make(alice, {"name": "test"})["token"]
record = store.commit(alice, [("arm.xbf", store.put_blob(alice, b"an xbf"))], location="arm.xbf")
app = HostedApp(store, auth, Facts("i", "d", "0"), auth=auth)
asked = []
app.tasks = Tasks(store, "k", Functions("build", "read"), lambda *invocation: asked.append(invocation[0]))
def call(method, path, body=None):
    return answer(app, {"rawPath": path, "rawQueryString": "", "body": json.dumps(body) if body else "",
                        "requestContext": {"http": {"method": method, "sourceIp": "192.0.2.1"}},
                        "headers": {"authorization": f"Bearer {secret}", "x-cad-viewer": "1", "host": "h"}})["statusCode"]
statuses = [call("POST", "/api/tasks", {"kind": "build", "name": "arm.py", "code": "x = 1"}),
            call("POST", "/api/tasks", {"kind": "inspect", "source": "arm.xbf", "query": "summary"}),
            call("POST", "/api/tasks", {"kind": "snapshot", "source": record["id"]}),
            call("POST", "/api/tasks", {"kind": "export", "source": record["id"], "format": "step"}),
            call("POST", "/api/tasks", {"kind": "dfm", "source": record["id"]}),
            call("POST", "/api/tasks", {"kind": "export", "source": record["id"], "format": "nope"}),
            call("GET", "/api/tasks/00000000-0000-4000-8000-000000000000")]
stdlib = (sysconfig.get_paths()["stdlib"], sysconfig.get_paths()["platstdlib"])
outside = sorted(m.__file__ for m in list(sys.modules.values()) if getattr(m, "__file__", None)
                 and not m.__file__.startswith((*sys.argv[1:3], *stdlib)))
print(json.dumps({"statuses": statuses, "asked": asked, "outside": outside, "numpy": "numpy" in sys.modules}))
"""

CODE = "from cad import xbf\n\n\n@xbf\ndef arm():\n    ...\n"
BUILD = {"kind": "build", "name": "robots/arm.py", "code": CODE, "model": "arm"}
XBF = b"an xbf's bytes"


class StartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = TaskService()
        self.alice = self.service.account("alice")
        self.token = self.service.token(self.alice)
        self.reader = self.service.token(self.alice, ["cad:read"])
        self.document = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")

    def test_a_build_is_queued_its_function_asked_and_its_code_kept(self) -> None:
        answered = self.service.post(self.token, BUILD)
        self.assertEqual(answered["statusCode"], 202)
        started = payload(answered)
        self.assertEqual(started, {"id": "00000000-0000-4000-8000-000000000001", "state": "queued"})
        # The function is asked as the account, its tenant, with the task and what it is given to work with: the
        # module by a link, one form that writes under the task's own prefix, the task's marks. No text of the
        # code, and nothing that reads or writes anything else.
        [(function, tenant, sent)] = self.service.invoked
        self.assertEqual((function, tenant), ("f-build", self.alice))
        self.assertEqual({key: sent[key] for key in ("account", "task", "kind", "request")},
                         {"account": self.alice, "task": started["id"], "kind": "build",
                          "request": {"name": "robots/arm.py", "model": "arm"}})
        self.assertEqual(set(sent), {"account", "task", "kind", "request", "created", "key", "files", "upload", "marks",
                                     "seconds"})
        self.assertEqual(sent["seconds"], SECONDS["build"])  # its function's whole time: the hour's is unspent
        self.assertEqual([each["name"] for each in sent["files"]], ["robots/arm.py"])
        self.assertEqual(self.service.s3.fetch(sent["files"][0]["url"])[0], CODE.encode())
        self.assertEqual(sent["upload"]["prefix"], f"tmp/tasks/{self.alice}/{started['id']}/")
        self.assertEqual(set(sent["marks"]), {"started", "cancel"})
        self.assertNotIn(CODE, json.dumps(sent))
        task = self.service.read(self.token, started["id"])
        self.assertEqual({key: task[key] for key in ("id", "kind", "state", "started", "ended", "timings")},
                         {"id": started["id"], "kind": "build", "state": "queued", "started": None, "ended": None,
                          "timings": None})
        self.assertNotIn("result", task)
        # The code is the account's bytes, by its digest: what the function reads and the document will carry.
        held = self.service.tasks.table.get(account=self.alice, sk=f"task:{started['id']}")
        request = json.loads(held["request"])
        self.assertEqual({key: request[key] for key in ("name", "model")}, {"name": "robots/arm.py", "model": "arm"})
        self.assertEqual(self.service.s3.objects[(BUCKET, blob_key(self.alice, request["code"]))]["Body"], CODE.encode())
        self.assertNotIn(CODE, json.dumps(held))
        # The invocation's own word is kept as its digest: its end is believed by it (``settled``).
        self.assertEqual(held["key"], hashlib.sha256(sent["key"].encode()).hexdigest())
        self.assertNotIn(sent["key"], json.dumps(held))
        self.assertEqual(held["expires"], int(held["created"]) + tasks_module.TASK_SECONDS)

    def test_each_verb_is_a_task_of_the_read_function_with_the_catalogues_arguments(self) -> None:
        # The command's verbs that its catalogue offers hosted, and no list of ours.
        self.assertEqual(set(KINDS) - {"build"}, set(verbs.VERBS))
        self.assertEqual(set(verbs.VERBS), {entry["name"].removeprefix("cad_") for entry in catalog.listed("hosted")})
        asked = {"inspect": {"query": "summary"}, "snapshot": {"camera": "iso", "width": 640},
                 "export": {"format": "step"}, "dfm": {"process": "cnc"}}
        for verb, arguments in asked.items():
            with self.subTest(verb=verb):
                ident = self.service.started(self.reader, {"kind": verb, "source": self.document["id"], **arguments})
                function, tenant, sent = self.service.invoked.pop()
                self.assertEqual((function, tenant, sent["task"], sent["kind"], sent["request"]),
                                 ("f-read", self.alice, ident, verb, {"arguments": arguments}))
                self.assertEqual([each["name"] for each in sent["files"]], ["bracket.xbf"])  # the document's
                self.assertEqual(self.service.s3.fetch(sent["files"][0]["url"])[0], XBF)
                held = self.service.tasks.table.get(account=self.alice, sk=f"task:{ident}")
                self.assertEqual(json.loads(held["request"]),
                                 {"kind": verb, "document": self.document["id"], "account": self.alice,
                                  "version": self.document["version"], "arguments": arguments, "dst": None})
                self.assertEqual((held["scope"], held["function"]), ("cad:read", "read"))
                self.service.left(self.alice, ident, "done", result={"json": {}})

    def test_a_source_is_the_accounts_document_by_its_id_its_link_or_its_name(self) -> None:
        ident = self.document["id"]
        for source in (ident, f"{ORIGIN}/p/{ident}", "parts/bracket.xbf"):
            with self.subTest(source=source):
                started = self.service.started(self.reader, {"kind": "inspect", "source": source})
                held = self.service.tasks.table.get(account=self.alice, sk=f"task:{started}")
                self.assertEqual(json.loads(held["request"])["document"], ident)
                self.service.left(self.alice, started, "done", result={"json": {}})
        self.service.invoked.clear()
        bob = self.service.account("bob")
        theirs = self.service.document(bob, {"secret.xbf": XBF}, location="secret.xbf")
        for source in (theirs["id"], f"{ORIGIN}/p/{theirs['id']}", "secret.xbf", "bracket.xbf",
                       "00000000-0000-4000-8000-00000000dead"):
            with self.subTest(source=source):
                answered = self.service.post(self.reader, {"kind": "inspect", "source": source})
                self.assertEqual(answered["statusCode"], 404, answered["body"])
                self.assertEqual(set(payload(answered)), {"error", "hint"})
        answered = self.service.post(self.reader, {"kind": "inspect", "source": f"https://elsewhere.example/p/{ident}"})
        self.assertEqual(answered["statusCode"], 400, answered["body"])  # no link of this service's
        self.assertEqual(self.service.invoked, [])

    def test_a_share_is_read_by_its_link_and_another_accounts_bytes_are_what_its_task_is_given(self) -> None:
        bob = self.service.account("bob")
        theirs = self.service.document(bob, {"gear.xbf": XBF + b" of bob's"}, location="gear.xbf", shared=True)
        link = f"{ORIGIN}/p/{theirs['id']}"
        ident = self.service.started(self.reader, {"kind": "inspect", "source": link})
        _function, tenant, sent = self.service.invoked.pop()
        self.assertEqual(tenant, self.alice)  # the asker's task, in the asker's instance
        self.assertEqual(self.service.s3.fetch(sent["files"][0]["url"])[0], XBF + b" of bob's")
        held = json.loads(self.service.tasks.table.get(account=self.alice, sk=f"task:{ident}")["request"])
        self.assertEqual((held["document"], held["account"]), (theirs["id"], bob))
        self.service.left(self.alice, ident, "done", result={"json": {}})
        # Its name in the other account names nothing here, and a share that is no longer one is not read.
        self.assertEqual(self.service.post(self.reader, {"kind": "inspect", "source": "gear.xbf"})["statusCode"], 404)
        self.service.store.change(bob, theirs["id"], {"shared": False}, ["recents"])
        self.assertEqual(self.service.post(self.reader, {"kind": "inspect", "source": link})["statusCode"], 404)

    def test_what_is_not_a_task_is_refused_in_words_before_anything_starts(self) -> None:
        refused = [
            (b"not json", '"kind"'),
            ({"kind": "render"}, '"kind"'),
            ({"kind": "build", "name": "arm.txt", "code": CODE}, ".py"),
            ({"kind": "build", "name": "../arm.py", "code": CODE}, "arm.py"),
            ({"kind": "build", "name": ".hidden/arm.py", "code": CODE}, "hidden"),
            ({"kind": "build", "name": "arm.py"}, "code"),
            ({"kind": "build", "name": "arm.py", "code": "x" * (tasks_module.MAX_CODE + 1)}, "code"),
            ({"kind": "build", "name": "arm.py", "code": CODE, "model": "arm()"}, "model"),
            ({"kind": "build", "name": "arm.py", "code": CODE, "packages": ["numpy"]}, "packages"),
            ({"kind": "inspect"}, "source"),
            ({"kind": "inspect", "source": self.document["id"], "nope": 1}, "unknown nope"),
            ({"kind": "inspect", "source": self.document["id"], "query": 3}, "query"),
            ({"kind": "export", "source": self.document["id"]}, "missing format"),
            ({"kind": "export", "source": self.document["id"], "format": "urdf"}, "format is one of"),
            ({"kind": "snapshot", "source": self.document["id"], "job": "-"}, "standard input"),
            ({"kind": "snapshot", "source": self.document["id"], "out": "/tmp/x"}, "unknown out"),
            ({"kind": "inspect", "source": self.document["id"], "dst": "parts/out.step"}, "only an export"),
            ({"kind": "export", "source": self.document["id"], "format": "step", "dst": "parts/out.glb"}, "dst"),
        ]
        for body, said in refused:
            with self.subTest(body=body if isinstance(body, bytes) else {**body, "code": "..."}):
                answered = self.service.post(self.token, body)
                self.assertEqual(answered["statusCode"], 400, answered["body"])
                self.assertIn(said, payload(answered)["error"])
        for wait in ("-1", "21", "soon"):
            answered = self.service.post(self.token, BUILD, query={"wait": wait})
            self.assertEqual(answered["statusCode"], 400)
            self.assertIn(str(MAX_WAIT), payload(answered)["error"])
        self.assertEqual((self.service.invoked, self.service.dynamodb.items[TASKS]), ([], {}))

    def test_a_verbs_line_is_the_catalogues_with_where_it_writes(self) -> None:
        self.assertEqual(verbs.words("inspect", {"query": "summary", "ref": "#f1"}, "parts/b.xbf"),
                         ["inspect", "parts/b.xbf", "#f1", "--query=summary", "--json"])
        self.assertEqual(verbs.words("snapshot", {"camera": "iso"}, "parts/b.xbf"),
                         ["snapshot", "parts/b.xbf", ".out/b.png", "--camera=iso", "--json"])
        self.assertEqual(verbs.words("snapshot", {"job": "{}"}, "parts/b.xbf"),
                         ["snapshot", "parts/b.xbf", "--job={}", "--out=.out/", "--json"])
        self.assertEqual(verbs.words("export", {"format": "step", "tolerance": 0.1}, "parts/b.xbf"),
                         ["export", "parts/b.xbf", ".out/b.step", "--as=step", "--tolerance=0.1", "--json"])
        for verb in verbs.VERBS:  # each line is the catalogue's own, but for the file it writes
            arguments = {"format": "glb"} if verb == "export" else {}
            line = verbs.words(verb, arguments, "b.xbf")
            own = catalog.command_line(f"cad_{verb}", {**arguments, "source": "b.xbf"}, "hosted")
            self.assertEqual([word for word in line if not word.startswith(".out/")], own)

    def test_a_file_named_as_an_option_is_read_as_the_file_it_is(self) -> None:
        # A document's file may be named as an option is, and a share's file is named by another account.
        self.assertEqual(verbs.words("export", {"format": "step"}, "--out=x/-b.xbf"),
                         ["export", "./--out=x/-b.xbf", ".out/-b.step", "--as=step", "--json"])
        self.assertEqual(verbs.words("snapshot", {}, "-b.xbf")[:3], ["snapshot", "./-b.xbf", ".out/-b.png"])
        self.assertEqual(reading.KINDS["pieces"]("python", {"arguments": {}}, "--help")[3:], ["./--help", "{}"])
        with self.assertRaises(catalog.Refused):  # the catalogue's own line takes no such word where a file goes
            catalog.command_line("cad_inspect", {"source": "--query=x.step"}, "hosted")
        # The command itself, asked so: each verb looks for the file, and reads no option in its name.
        with temporary_directory(prefix="dash-") as folder:
            for verb in verbs.VERBS:
                with self.subTest(verb=verb):
                    line = verbs.words(verb, {"format": "glb"} if verb == "export" else {}, "--query=faces.step")
                    ran = subprocess.run([sys.executable, "-P", "-m", "cad._cli", *line], cwd=folder, text=True,
                                         capture_output=True, timeout=120,
                                         env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(REPO_ROOT / "packages/cad/src")})
                    said = json.loads(ran.stdout.strip().splitlines()[-1])
                    self.assertEqual((said["reason"], "--query=faces.step" in said["error"]), ("not_found", True),
                                     (ran.stdout, ran.stderr))

    def test_who_may_start_read_and_cancel(self) -> None:
        export = {"kind": "export", "source": self.document["id"], "format": "step"}
        answered = self.service.post(None, BUILD)
        self.assertEqual((answered["statusCode"], answered["headers"]["www-authenticate"]), (401, "Bearer"))
        self.assertEqual(self.service.call("GET", "/api/tasks/00000000-0000-4000-8000-000000000001")["statusCode"], 401)
        # A credential that only reads: every verb, but a build and what writes a document.
        for body in (BUILD, {**export, "dst": "exports/bracket.step"}):
            answered = self.service.post(self.reader, body)
            self.assertEqual(answered["statusCode"], 403)
            self.assertIn("cad:build", payload(answered)["error"])
        self.assertEqual(self.service.post(self.reader, export)["statusCode"], 202)
        built = self.service.started(self.token, BUILD)
        self.assertEqual(self.service.read(self.reader, built)["state"], "queued")  # reading it needs cad:read alone
        answered = self.service.call("DELETE", f"/api/tasks/{built}", token=self.reader, headers=GUARD)
        self.assertEqual(answered["statusCode"], 403)  # what started it stops it
        # A change without the viewer's header is refused before any route, as every changing request is.
        self.assertEqual(self.service.call("POST", "/api/tasks", token=self.token, body=b"{}")["statusCode"], 403)
        answered = self.service.call("PUT", "/api/tasks", token=self.token, headers=GUARD)
        self.assertEqual((answered["statusCode"], answered["headers"]["allow"]), (405, "POST"))
        answered = self.service.call("POST", f"/api/tasks/{built}", token=self.token, headers=GUARD)
        self.assertEqual((answered["statusCode"], answered["headers"]["allow"]), (405, "GET, DELETE, HEAD"))
        self.assertEqual(self.service.call("GET", f"/api/tasks/{built}/more", token=self.token)["statusCode"], 404)

    def test_a_task_is_its_accounts_and_a_404_to_any_other(self) -> None:
        built = self.service.started(self.token, BUILD)
        bob = self.service.token(self.service.account("bob"))
        missing = self.service.call("GET", "/api/tasks/00000000-0000-4000-8000-00000000dead", token=bob)
        theirs = self.service.call("GET", f"/api/tasks/{built}", token=bob)
        self.assertEqual((theirs["statusCode"], missing["statusCode"]), (404, 404))
        self.assertEqual(payload(theirs)["error"].replace(built, "X"),
                         payload(missing)["error"].replace("00000000-0000-4000-8000-00000000dead", "X"))
        self.assertEqual(self.service.call("DELETE", f"/api/tasks/{built}", token=bob, headers=GUARD)["statusCode"], 404)
        self.assertEqual(self.service.call("GET", "/api/tasks/not-an-id", token=self.token)["statusCode"], 404)
        self.assertEqual(self.service.read(self.token, built)["state"], "queued")


class LifeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = TaskService()
        self.alice = self.service.account("alice")
        self.token = self.service.token(self.alice)
        self.tasks = self.service.tasks

    def test_a_task_runs_and_ends_with_its_result_its_files_as_links(self) -> None:
        document = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")
        ident = self.service.started(self.token, {"kind": "snapshot", "source": document["id"]})
        self.assertTrue(self.service.took(self.alice, ident))
        self.assertFalse(self.service.took(self.alice, ident))  # delivered twice: taken once
        running = self.service.read(self.token, ident)  # read while it runs: its mark says it was taken
        self.assertEqual((running["state"], running["ended"]), ("running", None))
        self.assertGreater(running["started"], running["created"])
        # What the function left is the account's own word: a file is what the bucket holds under the task's
        # prefix (its size the bucket's), and a document it only claims is no document.
        self.service.clock.now += 2
        self.service.left(self.alice, ident, "done", settle=False, timings={"queued": 0.2, "work": 1.5, "x" * 40: 1,
                                                                             "words": "none"},
                          files={"bracket.png": PNG}, result={
                              "json": {"ok": True}, "files": [{"name": "bracket.png", "bytes": 1, "key": "accounts/x"}],
                              "document": {"id": document["id"], "name": "parts/bracket.xbf"}})
        done = self.service.read(self.token, ident)  # read once it answered: settled as it is read
        self.assertEqual((done["state"], set(done["timings"])), ("done", {"queued", "work", "settle"}))
        self.assertEqual(done["started"], done["created"] + 0.2)
        self.assertGreater(done["ended"], done["started"])
        [file] = done["result"]["files"]
        self.assertEqual({key: file[key] for key in ("name", "bytes")}, {"name": "bracket.png", "bytes": len(PNG)})
        self.assertNotIn("key", file)  # where the bucket keeps it is not said: the link reads it
        self.assertEqual(self.service.s3.fetch(file["url"]), (PNG, "image/png"))
        self.assertIn(f"tmp/tasks/{self.alice}/{ident}/out/bracket.png", file["url"])
        self.assertNotIn("document", done["result"])
        self.service.left(self.alice, ident, "failed", error={"reason": "failed"})  # ended once
        self.assertEqual(self.service.read(self.token, ident)["state"], "done")

    def test_a_build_is_committed_by_the_service_from_what_its_function_left(self) -> None:
        ident = self.service.started(self.token, BUILD)
        self.service.left(self.alice, ident, "done", files={"robots/arm.xbf": XBF}, result={
            "built": {"name": "robots/arm.xbf", "bytes": 3}, "warm": True, "stderr": "said",
            "stdout": "..." + "p" * 20_000 + "\n",
            "report": {"ok": True, "parameters": "none"}, "left_out": [{"name": "robots/arm.step", "bytes": 13}, 7]})
        done = self.service.read(self.token, ident)
        self.assertEqual(done["state"], "done", done)
        result = done["result"]
        document = result["document"]
        self.assertEqual({key: document[key] for key in ("kind", "name", "location", "new", "link")},
                         {"kind": "xbf", "name": "arm.xbf", "location": "robots/arm.xbf", "new": True,
                          "link": f"{ORIGIN}/p/{document['id']}"})
        self.assertEqual({key: result[key] for key in ("report", "warm", "left_out", "stderr")},
                         {"report": {"ok": True, "parameters": "none"}, "warm": True, "stderr": "said",
                          "left_out": [{"name": "robots/arm.step", "bytes": 13}]})
        # What the module printed, its end where it is long, and said cut where it was.
        self.assertEqual(result["stdout"], "..." + "p" * 19_999 + "\n")
        # The document, committed as POST /api/documents commits one: the account's name of it, its file as the
        # bucket took it, by its SHA-256, and the module's code the API kept, its source.
        held = self.service.store.document(document["id"])
        self.assertEqual(held["location"], "robots/arm.xbf")
        self.assertEqual(self.service.store.claimed(self.alice, "robots/arm.xbf"), document["id"])
        self.assertEqual([(file["name"], file["version"]) for file in held["files"]],
                         [("arm.xbf", hashlib.sha256(XBF).hexdigest())])
        self.assertEqual([(file["name"], file["version"]) for file in held["source"]],
                         [("arm.py", hashlib.sha256(CODE.encode()).hexdigest())])
        # Its change is in the account's feed, which the event socket's publisher reads: a watcher hears it.
        self.assertEqual([(change["document"], change["version"]) for change in self.service.store.changes(self.alice, 0)],
                         [(document["id"], document["version"])])
        self.assertEqual(self.service.s3.objects[(BUCKET, blob_key(self.alice, held["files"][0]["version"]))]["Body"],
                         XBF)
        # The next build of the module is that document's next version, also where S3 kept no checksum for a
        # small file (the service works it out).
        again = self.service.started(self.token, BUILD)
        self.service.left(self.alice, again, "done", settle=False, files={"robots/arm.xbf": XBF + b"2"},
                          result={"built": {"name": "robots/arm.xbf"}})
        del self.service.s3.objects[(BUCKET, temporary_key(self.alice, again, "out/robots/arm.xbf"))]["Checksum"]
        second = self.service.read(self.token, again)["result"]["document"]
        self.assertEqual((second["id"], second["new"]), (document["id"], False))
        self.assertNotEqual(second["version"], document["version"])

    def test_what_a_function_left_is_checked_before_anything_is_kept(self) -> None:
        document = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")
        before = self.service.store.documents(self.alice, 10)
        unread = [
            (BUILD, {"result": {"built": {"name": "../../other/blobs/x.xbf"}}}, {}),          # no name of a file
            (BUILD, {"result": {"built": {"name": "robots/arm.txt"}}}, {"robots/arm.txt": b"t"}),  # no document
            (BUILD, {"result": {"built": {"name": "robots/arm.py"}}}, {"robots/arm.py": b"t"}),    # the module itself
            (BUILD, {"result": {"built": {"name": "robots/arm.xbf"}}}, {}),                    # named, never written
            (BUILD, {"result": "done"}, {}),
            ({"kind": "inspect", "source": document["id"]}, {"result": {"files": [{"name": "/etc/passwd"}]}}, {}),
            ({"kind": "inspect", "source": document["id"]}, {"result": {"files": [{"name": "a.png"}]}}, {}),
        ]
        for body, answer, files in unread:
            with self.subTest(answer=answer):
                ident = self.service.started(self.token, body)
                self.service.left(self.alice, ident, "done", files=files, **answer)
                task = self.service.read(self.token, ident)
                self.assertEqual((task["state"], task["error"]["reason"]), ("failed", "internal_error"), task)
        for label, data in (("no JSON", b"{"), ("no state", b'{"state": "running"}'), ("a list", b"[]")):
            with self.subTest(label=label):
                ident = self.service.started(self.token, BUILD)
                self.service._leave(temporary_key(self.alice, ident, "result.json"), data)
                self.assertEqual(self.service.read(self.token, ident)["error"]["reason"], "internal_error")
        # More than a task answers, or a document larger than one is kept: refused, saying so.
        ident = self.service.started(self.token, {"kind": "inspect", "source": document["id"]})
        many = {f"{n}.png": b"p" for n in range(tasks_module.MAX_FILES + 1)}
        self.service.left(self.alice, ident, "done", files=many, result={"files": [{"name": name} for name in many]})
        self.assertEqual(self.service.read(self.token, ident)["error"]["reason"], "too_large")
        ident = self.service.started(self.token, BUILD)
        with mock.patch.object(tasks_module, "MAX_DOCUMENT", 4):
            self.service.built(self.alice, ident)
        self.assertEqual(self.service.read(self.token, ident)["error"]["reason"], "too_large")
        # An error too long for the record is trimmed to its reason and its words.
        ident = self.service.started(self.token, BUILD)
        self.service.left(self.alice, ident, "failed", error={"reason": "failed", "message": "ValueError: no",
                                                              "stderr": "x" * (tasks_module.INLINE_RESULT + 1)})
        self.assertEqual(self.service.read(self.token, ident)["error"],
                         {"reason": "failed", "message": "ValueError: no", "trimmed": True})
        self.assertEqual(self.service.store.documents(self.alice, 10), before)  # nothing was committed

    def test_an_invocations_end_settles_its_task_and_is_believed_by_the_tasks_own_word(self) -> None:
        ident = self.service.started(self.token, BUILD)
        other = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})
        [(_f, _a, sent), (_g, _b, sent_other)] = self.service.invoked
        # A record that does not carry the task's word settles nothing: not a forged one, not another task's.
        self.service.left(self.alice, ident, "done", settle=False, files={"robots/arm.xbf": XBF},
                          result={"built": {"name": "robots/arm.xbf"}})
        for forged in ({**sent, "key": "guessed"}, {**sent, "key": sent_other["key"]}, {**sent, "task": "nope"},
                       {"account": self.alice, "task": ident}, {}):
            self.assertEqual(self.service.ended(forged, {"ran": True})["settled"], False)
        held = self.tasks.table.get(account=self.alice, sk=f"task:{ident}")
        self.assertEqual(held["state"], "queued")
        # The invocation's own end settles it, with nobody reading the task; a second delivery changes nothing.
        self.assertEqual(self.service.ended(sent, {"ran": True}), {"settled": True, "state": "done"})
        self.assertEqual(self.tasks.table.get(account=self.alice, sk=f"task:{ident}")["state"], "done")
        self.assertEqual(self.service.ended(sent, {"ran": True}), {"settled": True, "state": "done"})
        self.assertEqual(len(self.service.store.documents(self.alice, 10)[0]), 1)
        # One that ended by itself and left no answer was not the one that ran it: the task is as it was. One
        # that failed, or was never delivered, says the task is lost, at once.
        self.assertEqual(self.service.ended(sent_other, {"ran": False}), {"settled": True, "state": "queued"})
        self.assertTrue(self.service.took(self.alice, other))
        failed = self.service.ended(sent_other, {"errorType": "Sandbox.Timedout", "errorMessage": "arn:aws:..."},
                                    condition="RetriesExhausted")
        self.assertEqual(failed, {"settled": True, "state": "failed"})
        lost = self.service.read(self.token, other)
        self.assertEqual((lost["error"]["reason"], lost["error"]["how"]), ("lost", "Sandbox.Timedout"))
        self.assertNotIn("arn:", json.dumps(lost))
        late = self.service.started(self.token, {**BUILD, "name": "robots/hand.py"})
        self.service.ended(self.service.invoked[-1][2], None, condition="EventAgeExceeded")
        self.assertEqual(self.service.read(self.token, late)["error"]["reason"], "not_started")

    def test_one_settles_a_task_at_a_time_and_a_settling_that_failed_is_taken_again(self) -> None:
        ident = self.service.started(self.token, BUILD)
        self.service.left(self.alice, ident, "done", settle=False, files={"robots/arm.xbf": XBF},
                          result={"built": {"name": "robots/arm.xbf"}})
        commit, commits = self.service.store.commit, []

        def meanwhile(*args, **options):  # another read of the task while this one settles it
            commits.append(self.tasks.settle(self.alice, ident)["state"])
            return commit(*args, **options)

        with mock.patch.object(self.service.store, "commit", meanwhile):
            self.assertEqual(self.service.read(self.token, ident)["state"], "done")
        self.assertEqual(commits, ["queued"])  # the other left it alone
        self.assertEqual(len(self.service.store.documents(self.alice, 10)[0]), 1)
        # A settling the bucket or a table failed lets go of the task: the next read settles it.
        again = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})
        self.service.built(self.alice, again, "robots/leg.xbf", settle=False)
        with mock.patch.object(self.service.store, "commit", side_effect=RuntimeError("a table is away")):
            with self.assertRaises(RuntimeError):
                self.tasks.settle(self.alice, again)
        self.assertEqual(self.service.read(self.token, again)["state"], "done")

    def test_a_long_result_is_kept_in_the_bucket_and_read_the_same(self) -> None:
        ident = self.service.started(self.token, BUILD)
        report = {"said": "x" * (tasks_module.INLINE_RESULT + 1)}
        self.service.built(self.alice, ident, settle=False)
        self.service.left(self.alice, ident, "done", result={"built": {"name": "robots/arm.xbf"}, "report": report})
        held = self.tasks.table.get(account=self.alice, sk=f"task:{ident}")
        self.assertEqual((held.get("result"), held["result_key"]), (None, kept_result_key(self.alice, ident)))
        self.assertEqual(self.service.read(self.token, ident)["result"]["report"], report)

    def _form(self, body: dict = BUILD) -> tuple[str, dict]:
        """A task started with ``body``: its id, and the form its invocation carries -- which a build's code, run as
        the function's user, holds for as long as the form lasts, past the task's own end."""
        ident = self.service.started(self.token, body)
        form = json.loads(json.dumps(self.service.invoked.pop()[2]["upload"]))
        return ident, form

    def _put(self, form: dict, name: str, data: bytes) -> None:
        """One POST of a task's form, as S3 holds it to its conditions."""
        self.service.carry.put(form, name, data, FAKES)

    def test_no_link_is_signed_for_a_key_a_stored_result_names(self) -> None:
        # Bob's document is private. Alice knows his account's id and the file's SHA-256, and may not read it.
        bob, secret = self.service.account("bob"), b"bob's private model: never shared with anyone"
        document = self.service.document(bob, {"secret.step": secret}, location="secret.step")
        theirs = blob_key(bob, hashlib.sha256(secret).hexdigest())
        self.assertEqual(self.service.call("GET", f"/api/documents/{document['id']}/file", token=self.token,
                                           query={"name": "secret.step"})["statusCode"], 404)
        # Her build's code answers a result too long for an item, which the service keeps in the bucket...
        ident, form = self._form()
        self._put(form, "out/robots/arm.xbf", XBF)
        report = {"pad": "x" * (tasks_module.INLINE_RESULT + 1)}
        self._put(form, "result.json", json.dumps({"state": "done", "result": {
            "built": {"name": "robots/arm.xbf"}, "report": report}}).encode())
        self.assertEqual(self.service.read(self.token, ident)["state"], "done")
        # ...where the task's form, good past the task's end, cannot write: beside the task's prefix, not under it.
        kept = kept_result_key(self.alice, ident)
        self.assertFalse(kept.startswith(form["prefix"]))
        self.assertTrue(kept.startswith(f"tmp/tasks/{self.alice}/"))  # what an account's deletion lists
        with self.assertRaises(OSError):
            self._put({**form, "prefix": kept[:-len("x.json")]}, "x.json", b"{}")
        # What she writes under the prefix, at the name the result once had, is read by no one.
        forged = json.dumps({"files": [{"name": "x.bin", "key": theirs}], "report": "forged"}).encode()
        self._put(form, "kept-result.json", forged)
        self.assertEqual(self.service.read(self.token, ident)["result"]["report"], report)
        # And were the kept result itself hers to write, a key it names is still not what is signed: a file's link
        # is made from the task's own account, its id and the file's name, and a name that is no file's is no link.
        self.service.s3.put_object(Bucket=BUCKET, Key=kept, Body=json.dumps({"files": [
            {"name": "x.bin", "key": theirs}, {"name": f"../../../../{theirs}", "key": theirs},
            {"name": "/" + theirs}, "x", {"key": theirs}]}).encode())
        [file] = self.service.read(self.token, ident)["result"]["files"]
        self.assertEqual(set(file), {"name", "bytes", "url"})
        self.assertIn(f"tmp/tasks/{self.alice}/{ident}/out/x.bin", file["url"])
        self.assertNotIn(bob, file["url"])
        with self.assertRaises(ClientError):  # it reads what her own task wrote under that name: here, nothing
            self.service.s3.fetch(file["url"])

    def test_the_bytes_kept_are_the_bytes_named_whatever_the_form_writes_meanwhile(self) -> None:
        good, other = b"the bytes whose digest is read", b"the bytes written as they are copied"
        answer = json.dumps({"state": "done", "result": {"built": {"name": "robots/arm.xbf"}}}).encode()
        copy = self.service.s3.copy_object

        def names_its_bytes(account: str) -> None:
            for (_bucket, key), held in self.service.s3.objects.items():
                if key.startswith(f"accounts/{account}/blobs/"):
                    self.assertEqual(key.rpartition("/")[2], hashlib.sha256(held["Body"]).hexdigest())

        # The form writes the file again after its size was read and before it is copied: nothing of it is kept.
        ident, form = self._form()
        self._put(form, "out/robots/arm.xbf", good)
        self._put(form, "result.json", answer)

        def raced(**asked):
            if asked["CopySource"]["Key"].startswith(form["prefix"]):
                self._put(form, "out/robots/arm.xbf", other)
            return copy(**asked)

        with mock.patch.object(self.service.s3, "copy_object", raced):
            failed = self.service.read(self.token, ident)
        self.assertEqual((failed["state"], failed["error"]["reason"]), ("failed", "failed"), failed)
        self.assertIn("written again", failed["error"]["message"])
        self.assertEqual(self.service.store.documents(self.alice, 10)[0], [])
        names_its_bytes(self.alice)
        # Written again between the two copies (or, by two files of one MD5, under the first): what is kept is the
        # service's own copy, named by the SHA-256 S3 says of that copy, which no form writes.
        ident, form = self._form()
        self._put(form, "out/robots/arm.xbf", good)
        self._put(form, "result.json", answer)

        def late(**asked):
            done = copy(**asked)
            if asked["CopySource"]["Key"].startswith(form["prefix"]):
                self._put(form, "out/robots/arm.xbf", other)
            return done

        with mock.patch.object(self.service.s3, "copy_object", late):
            done = self.service.read(self.token, ident)
        self.assertEqual(done["state"], "done", done)
        held = self.service.store.document(done["result"]["document"]["id"])
        self.assertEqual(held["files"][0]["version"], hashlib.sha256(good).hexdigest())
        names_its_bytes(self.alice)
        self.assertFalse(kept_file_key(self.alice, ident, "robots/arm.xbf").startswith(form["prefix"]))

    def test_a_build_commits_its_modules_own_document_or_the_one_its_request_names(self) -> None:
        # Alice shares parts/bracket.xbf, and builds robots/arm.py: code she was handed. What it answers it built
        # is its own word, and the document a build replaces is the request's to say.
        bracket = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")
        for name in ("parts/bracket.xbf", "robots/other.xbf", "arm.xbf", "robots/deep/arm.xbf"):
            with self.subTest(name=name):
                ident = self.service.started(self.token, BUILD)
                self.service.built(self.alice, ident, name)
                refused = self.service.read(self.token, ident)
                self.assertEqual((refused["state"], refused["error"]["reason"]), ("failed", "failed"), refused)
                self.assertIn(f"robots/arm.py built {name}", refused["error"]["message"])
                self.assertIn(f'"out": "{name}"', refused["error"]["hint"])
        self.assertEqual(self.service.store.document(bracket["id"])["files"][0]["version"],
                         hashlib.sha256(XBF).hexdigest())
        self.assertEqual(len(self.service.store.documents(self.alice, 10)[0]), 1)
        # Beside the module, named as the module or as the model the request names, of any kind a document is.
        for body, name in ((BUILD, "robots/arm.step"), ({**BUILD, "model": "gripper"}, "robots/gripper.xbf"),
                           ({**BUILD, "model": "gripper"}, "robots/arm.xbf"),
                           ({"kind": "build", "name": "top.py", "code": CODE}, "top.xbf")):
            with self.subTest(name=name):
                ident = self.service.started(self.token, body)
                self.service.built(self.alice, ident, name)
                self.assertEqual(self.service.read(self.token, ident)["result"]["document"]["location"], name)
        # Any other is one the request itself names.
        ident = self.service.started(self.token, {**BUILD, "out": "parts/bracket.xbf"})
        self.service.built(self.alice, ident, "parts/bracket.xbf")
        done = self.service.read(self.token, ident)
        self.assertEqual((done["state"], done["result"]["document"]["id"]), ("done", bracket["id"]), done)
        ident = self.service.started(self.token, {**BUILD, "out": "parts/bracket.xbf"})
        self.service.built(self.alice, ident, "parts/plate.xbf")  # and no other than the one it named
        self.assertEqual(self.service.read(self.token, ident)["error"]["reason"], "failed")
        for out in ("../x.xbf", "parts/notes.txt", "robots/arm.py", 7, ""):
            with self.subTest(out=out):
                refused = self.service.post(self.token, {**BUILD, "out": out})
                self.assertEqual(refused["statusCode"], 400, refused)

    def test_a_build_past_the_accounts_budget_commits_nothing_and_says_the_budget(self) -> None:
        # A task's commit is a commit: held to what the account's documents may hold together (Store.commit).
        store, made = self.service.store, b"an xbf a build made"
        store.account_bytes = len(made) + len(BUILD["code"].encode()) - 1
        ident = self.service.started(self.token, BUILD)
        self.service.built(self.alice, ident)
        refused = self.service.read(self.token, ident)
        self.assertEqual((refused["state"], refused["error"]["reason"]), ("failed", "too_large"), refused)
        self.assertIn("the account's documents hold", refused["error"]["message"])
        self.assertIn("this commit needs", refused["error"]["message"])
        self.assertEqual(store.documents(self.alice, 10)[0], [])
        self.assertEqual(int(store._account(self.alice).get("stored") or 0), 0)
        # With room for it, the build's document and its source are what the account then holds.
        store.account_bytes += 1
        ident = self.service.started(self.token, BUILD)
        self.service.built(self.alice, ident)
        self.assertEqual(self.service.read(self.token, ident)["state"], "done")
        self.assertEqual(int(store._account(self.alice).get("stored") or 0), store.account_bytes)

    def test_a_failure_is_read_with_its_reason(self) -> None:
        ident = self.service.started(self.token, BUILD)
        error = {"reason": "failed", "message": "ValueError: Box width must be positive", "stderr": "Traceback ..."}
        self.service.left(self.alice, ident, "failed", error=error)
        failed = self.service.read(self.token, ident)
        self.assertEqual((failed["state"], failed["error"]), ("failed", error))
        self.assertNotIn("result", failed)

    def test_one_build_at_a_time_for_a_document(self) -> None:
        first = self.service.started(self.token, BUILD)
        answered = self.service.post(self.token, {**BUILD, "code": CODE + "# changed\n"})
        self.assertEqual(answered["statusCode"], 409)
        self.assertEqual(payload(answered)["task"], first)
        self.assertIn("robots/arm.py is being built", payload(answered)["error"])
        other = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})  # another document's is its own
        self.service.left(self.alice, first, "failed", error={"reason": "failed"})
        again = self.service.started(self.token, BUILD)  # ended, however it ended: the next may start
        self.assertNotIn(again, (first, other))
        # A build whose function never answered holds its document until its deadline, no longer.
        self.service.clock.now += QUEUE_SECONDS + SECONDS["build"] + 120
        self.assertEqual(self.service.post(self.token, BUILD)["statusCode"], 202)
        self.assertEqual(self.service.read(self.token, again)["error"]["reason"], "not_started")

    def test_an_account_runs_so_many_at_once(self) -> None:
        document = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")
        inspect = {"kind": "inspect", "source": document["id"]}
        builds = [self.service.started(self.token, {**BUILD, "name": f"part{n}.py"}) for n in range(ACCOUNT_BUILDS)]
        answered = self.service.post(self.token, {**BUILD, "name": "one-more.py"})
        self.assertEqual((answered["statusCode"], answered["headers"]["retry-after"]), (429, "10"))
        self.assertIn(f"{ACCOUNT_BUILDS} builds", payload(answered)["error"])
        self.assertEqual(sorted(payload(answered)["running"]), sorted(builds))
        reads = [self.service.started(self.token, inspect) for _ in range(ACCOUNT_TASKS - ACCOUNT_BUILDS)]
        answered = self.service.post(self.token, inspect)
        self.assertEqual(answered["statusCode"], 429)
        self.assertIn(f"{ACCOUNT_TASKS} tasks", payload(answered)["error"])
        bob = self.service.token(self.service.account("bob"))  # another account's count is its own
        self.assertEqual(self.service.post(bob, {**BUILD, "name": "theirs.py"})["statusCode"], 202)
        self.service.left(self.alice, reads[0], "done", result={"json": {}})
        self.assertEqual(self.service.post(self.token, inspect)["statusCode"], 202)

    def _spent(self, function: str, account: str | None = None) -> int:
        """What the account's tasks of ``function`` are counted to have run in the clock's hour."""
        held = self.tasks.table.get(account=account or self.alice,
                                    sk=f"spent:{function}:{int(self.service.clock() // 3600)}")
        return int(held["seconds"]) if held else 0

    def test_an_hour_has_no_budget_unless_a_deployment_gives_it_one(self) -> None:
        self.assertEqual(HOUR_SECONDS, {"build": None, "read": None})
        clock = self.service.clock
        self.service.store.committed = None
        # Whatever the account's tasks ran this hour, the next is given its function's whole time, and none is
        # refused for the hour: what ran is counted all the same, for a budget a deployment gives later.
        for name in ("robots/arm.py", "robots/leg.py", "robots/hand.py"):
            ident = self.service.started(self.token, {**BUILD, "name": name})
            self.assertEqual(self.service.invoked.pop()[2]["seconds"], SECONDS["build"])
            clock.now += 800
            self.service.built(self.alice, ident, name.replace(".py", ".xbf"))
        self.assertAlmostEqual(self._spent("build"), 2400, delta=6)
        self.assertEqual(self.service.post(self.token, {**BUILD, "name": "robots/foot.py"})["statusCode"], 202)

    def test_an_accounts_tasks_have_so_many_seconds_of_each_function_in_an_hour(self) -> None:
        budget = mock.patch.dict(HOUR_SECONDS, {"build": 1200, "read": 1800})  # a deployment that gives an hour one
        budget.start()
        self.addCleanup(budget.stop)
        build, read = HOUR_SECONDS["build"], HOUR_SECONDS["read"]
        document = self.service.document(self.alice, {"bracket.xbf": XBF}, location="parts/bracket.xbf")
        inspect = {"kind": "inspect", "source": document["id"]}
        clock = self.service.clock
        self.assertLess(clock() % 3600, 1)  # the hour begins (the clock is a millisecond on at each read)
        self.service.store.committed = None  # no page's pieces are made of what is built here: they are reads too
        near = lambda found, wanted: self.assertAlmostEqual(found, wanted, delta=2)  # noqa: E731
        # A task that ends is counted from when it was started to when the service read its end, by the service's
        # own clock: what the function says of its time is its account's word.
        first = self.service.started(self.token, BUILD)
        self.assertEqual(self.service.invoked.pop()[2]["seconds"], SECONDS["build"])
        clock.now += 400
        self.service.built(self.alice, first, timings={"queued": 399.5, "work": 0.5})
        near(self._spent("build"), 400)
        self.assertEqual(self._spent("read"), 0)
        # The next is given what is left of the hour, where that is less than its function's time...
        second = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})
        near(self.service.invoked.pop()[2]["seconds"], build - 400)
        clock.now += 700
        # ...which counts what runs now for as long as it has run: 400 ended, 700 running.
        third = self.service.started(self.token, {**BUILD, "name": "robots/hand.py"})
        given = self.service.invoked.pop()[2]["seconds"]
        near(given, build - 1100)
        # With less left than a task is started for, the next is refused until the hour ends.
        clock.now += 95
        self.service.built(self.alice, second, "robots/leg.xbf")
        near(self._spent("build"), 400 + 795)
        refused = self.service.post(self.token, {**BUILD, "name": "robots/foot.py"})
        self.assertEqual(refused["statusCode"], 429, refused)
        near(int(refused["headers"]["retry-after"]), 3600 - 1195)
        self.assertIn(f"this account's builds have run {build} seconds this hour", payload(refused)["error"])
        self.assertEqual(self.tasks.table.get(account=self.alice, sk="lock:robots/foot.py"), None)  # and holds nothing
        # Its reads have their own seconds, and another account its own.
        self.assertEqual(self.service.post(self.token, inspect)["statusCode"], 202)
        self.assertEqual(self.service.invoked.pop()[2]["seconds"], SECONDS["read"])
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.service.post(bob, BUILD)["statusCode"], 202)
        self.service.invoked.pop()
        # One that ran past what it was given was killed by its function, and says what it had; it is counted for
        # what it was given, however late its end is read.
        clock.now += 600
        self.service.left(self.alice, third, "failed", error={
            "reason": "timeout", "message": "the build ran past its time, and was killed"})
        failed = self.service.read(self.token, third)["error"]
        self.assertEqual(failed["reason"], "timeout")
        self.assertIn(f"it had the {given} seconds this account's builds had left of the hour's {build}",
                      failed["message"])
        near(self._spent("build"), 400 + 795 + given)
        # A task no function took counts nothing: canceled where it waits, or never started.
        waiting = self.service.started(self.token, inspect)
        clock.now += 30
        self.service.call("DELETE", f"/api/tasks/{waiting}", token=self.token, headers=GUARD)
        clock.now += tasks_module.QUEUE_SECONDS + SECONDS["read"] + 120  # the first inspect: no function took it
        self.assertEqual(self.service.read(self.token, waiting)["state"], "canceled")
        self.assertEqual(self._spent("read"), 0)
        # The next hour is another: its seconds are whole again, but for what still runs.
        clock.now = (clock() // 3600 + 1) * 3600
        self.assertEqual(self._spent("build"), 0)
        self.assertEqual(self.service.post(self.token, {**BUILD, "name": "robots/foot.py"})["statusCode"], 202)
        self.assertEqual(self.service.invoked.pop()[2]["seconds"], SECONDS["build"])
        self.assertEqual(read, HOUR_SECONDS["read"])

    def test_a_task_whose_answer_is_read_before_its_invocation_ends_is_asked_to_stop(self) -> None:
        # A build's code holds its task's form, and can write the task's answer itself while it runs on: the task
        # ends as it says, is counted for the seconds the service saw, and what it started is stopped -- so what
        # no longer counts among what the account runs does not run.
        ident, form = self._form()
        self.assertTrue(self.service.took(self.alice, ident))
        self.service.clock.now += 3
        self._put(form, "out/robots/arm.xbf", XBF)
        self._put(form, "result.json", json.dumps({"state": "done", "result": {"built": {"name": "robots/arm.xbf"}},
                                                    "timings": {"queued": 0, "work": 0}}).encode())
        self.assertFalse(self.service.stopping(self.alice, ident))
        self.assertEqual(self.service.read(self.token, ident)["state"], "done")
        self.assertTrue(self.service.stopping(self.alice, ident))
        self.assertIn(self._spent("build"), (3, 4))
        # One settled by its invocation's own end, as Lambda says it, has nothing left to stop.
        ident = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})
        sent = self.service.invoked.pop()[2]
        self.service.built(self.alice, ident, "robots/leg.xbf", settle=False)
        self.assertEqual(self.service.ended(sent, {"ran": True, "state": "done"})["state"], "done")
        self.assertFalse(self.service.stopping(self.alice, ident))
        # An invocation delivered twice ran nothing: its end is not the task's function's.
        ident = self.service.started(self.token, {**BUILD, "name": "robots/hand.py"})
        sent = self.service.invoked.pop()[2]
        self.service.built(self.alice, ident, "robots/hand.xbf", settle=False)
        self.assertEqual(self.service.ended(sent, {"ran": False})["state"], "done")
        self.assertTrue(self.service.stopping(self.alice, ident))

    def test_a_waiting_task_is_canceled_at_once_and_a_running_one_asked_to_stop(self) -> None:
        waiting = self.service.started(self.token, BUILD)
        answered = self.service.call("DELETE", f"/api/tasks/{waiting}", token=self.token, headers=GUARD)
        self.assertEqual((answered["statusCode"], payload(answered)), (202, {"id": waiting, "state": "canceled"}))
        self.assertFalse(self.service.took(self.alice, waiting))  # its function, starting late, runs nothing
        self.assertEqual(self.service.read(self.token, waiting)["error"]["reason"], "canceled")
        running = self.service.started(self.token, BUILD)  # the canceled build holds its document no longer
        self.assertTrue(self.service.took(self.alice, running))
        self.assertFalse(self.service.stopping(self.alice, running))
        answered = self.service.call("DELETE", f"/api/tasks/{running}", token=self.token, headers=GUARD)
        self.assertEqual((answered["statusCode"], payload(answered)),
                         (202, {"id": running, "state": "running", "cancel": True}))
        self.assertTrue(self.service.stopping(self.alice, running))  # the mark its function reads
        self.assertEqual(self.service.read(self.token, running)["cancel"], True)
        self.service.left(self.alice, running, "canceled", error={"reason": "canceled",
                                                                  "message": "the build was canceled"})
        self.assertEqual(self.service.read(self.token, running)["state"], "canceled")
        answered = self.service.call("DELETE", f"/api/tasks/{running}", token=self.token, headers=GUARD)
        self.assertEqual(answered["statusCode"], 409)
        self.assertIn("has ended (canceled)", payload(answered)["error"])

    def test_a_wait_holds_the_answer_until_the_task_ends_or_the_wait_runs_out(self) -> None:
        before = self.service.clock.now
        answered = self.service.post(self.token, BUILD, query={"wait": "5"})  # nothing ends it: the wait runs out
        self.assertEqual((answered["statusCode"], payload(answered)["state"]), (202, "queued"))
        self.assertTrue(5 <= self.service.clock.now - before < 6)
        first = payload(answered)["id"]
        self.assertTrue(self.service.took(self.alice, first))
        began = self.service.clock.now

        def ends() -> None:  # its function, three seconds on
            held = self.tasks.table.get(account=self.alice, sk=f"task:{first}")
            if self.service.clock.now - began > 3 and held["state"] == "running":
                self.service.built(self.alice, first, settle=False)

        self.service.sleeping.append(ends)
        read = self.service.read(self.token, first, query={"wait": "20"})
        self.assertEqual((read["state"], read["result"]["report"]), ("done", {"ok": True}))
        self.assertTrue(3 <= self.service.clock.now - began < 4)
        self.service.sleeping.clear()
        self.service.invoked.clear()

        def runs() -> None:  # a function that takes each task asked of it and ends it
            while self.service.invoked:
                _function, account, sent = self.service.invoked.pop()
                self.service.took(account, sent["task"])
                self.service.built(account, sent["task"], "leg.xbf", settle=False)

        # A task that ends within its start's wait is answered whole, in the one round trip.
        self.service.sleeping.append(runs)
        answered = self.service.post(self.token, {**BUILD, "name": "leg.py"}, query={"wait": "20"})
        self.assertEqual(answered["statusCode"], 200)
        whole = payload(answered)
        self.assertEqual((whole["kind"], whole["state"], whole["result"]["report"]), ("build", "done", {"ok": True}))
        self.assertEqual(whole["result"]["document"]["name"], "leg.xbf")

    def test_a_task_no_function_ended_is_read_as_failed_past_its_deadline(self) -> None:
        waiting = self.service.started(self.token, BUILD)
        running = self.service.started(self.token, {**BUILD, "name": "leg.py"})
        self.assertTrue(self.service.took(self.alice, running))
        self.service.clock.now += QUEUE_SECONDS + SECONDS["build"] + 30
        self.assertEqual(self.service.read(self.token, waiting)["state"], "queued")
        self.service.clock.now += 60
        lost = self.service.read(self.token, running)
        self.assertEqual((lost["state"], lost["error"]["reason"]), ("failed", "lost"))
        unstarted = self.service.read(self.token, waiting)
        self.assertEqual((unstarted["state"], unstarted["error"]["reason"]), ("failed", "not_started"))
        self.assertEqual(self.service.post(self.token, BUILD)["statusCode"], 202)  # and holds nothing

    def test_a_function_that_cannot_be_asked_fails_the_task_and_holds_nothing(self) -> None:
        self.service.refusing = RuntimeError("arn:aws:lambda:us-east-2:000000000000:function:f-build is throttled")
        answered = self.service.post(self.token, BUILD)
        self.assertEqual((answered["statusCode"], answered["headers"]["retry-after"]), (503, "5"))
        self.assertNotIn("arn:", answered["body"])
        [task] = [each for key, each in self.service.dynamodb.items[TASKS].items() if "task:" in key[1]]
        self.assertEqual(task["state"], {"S": "failed"})
        # A deployment with no CAD functions says so, as it says of every family it does not offer.
        self.service.refusing = ClientError("ResourceNotFoundException", "Function not found: arn:aws:lambda:...")
        answered = self.service.post(self.token, BUILD)
        self.assertEqual(answered["statusCode"], 501)
        self.assertNotIn("arn:", answered["body"])
        self.service.refusing = None
        self.assertEqual(self.service.post(self.token, BUILD)["statusCode"], 202)


class ScriptTest(unittest.TestCase):
    """A build asked again without its text, and what an account's deletion takes with it."""

    def setUp(self) -> None:
        self.service = TaskService()
        self.alice = self.service.account("alice")
        self.token = self.service.token(self.alice)

    def test_a_build_without_its_code_runs_the_text_the_name_was_last_built_from(self) -> None:
        never = self.service.post(self.token, {"kind": "build", "name": "robots/arm.py"})
        self.assertEqual(never["statusCode"], 400)
        self.assertIn("send it", json.dumps(payload(never)))
        first = self.service.started(self.token, BUILD)
        self.service.built(self.alice, first)
        again = self.service.started(self.token, {"kind": "build", "name": "robots/arm.py", "model": "arm"})
        sent = self.service.invoked[-1][2]
        self.assertEqual(self.service.s3.fetch(sent["files"][0]["url"])[0], CODE.encode())
        self.assertEqual(sent["request"], {"name": "robots/arm.py", "model": "arm"})
        self.service.built(self.alice, again)
        # A name is one account's: another's has no text of it.
        bob = self.service.token(self.service.account("bob"))
        self.assertEqual(self.service.post(bob, {"kind": "build", "name": "robots/arm.py"})["statusCode"], 400)
        # The text sent anew is the one the next such build runs.
        newer = self.service.started(self.token, {**BUILD, "code": CODE + "# changed\n"})
        self.service.built(self.alice, newer)
        self.service.started(self.token, {"kind": "build", "name": "robots/arm.py"})
        self.assertEqual(self.service.s3.fetch(self.service.invoked[-1][2]["files"][0]["url"])[0],
                         (CODE + "# changed\n").encode())

    def test_an_account_being_deleted_starts_nothing_and_its_deletion_takes_its_tasks(self) -> None:
        done = self.service.started(self.token, BUILD)
        self.service.built(self.alice, done)
        running = self.service.started(self.token, {**BUILD, "name": "robots/leg.py"})
        self.assertTrue(self.service.took(self.alice, running))
        self.service.document(self.alice, {"hand.xbf": b"an xbf"}, location="robots/hand.xbf")
        waiting = self.service.started(self.token, {"kind": "inspect", "source": "robots/hand.xbf"})
        settling = self.service.started(self.token, {"kind": "build", "name": "robots/foot.py", "code": CODE})
        self.assertTrue(self.service.took(self.alice, settling))
        bob = self.service.account("bob")
        other = self.service.started(self.service.token(bob), BUILD)
        prefix = f"tmp/tasks/{self.alice}/"
        self.assertTrue([key for _bucket, key in self.service.s3.objects if key.startswith(prefix)])
        self.service.auth.accounts.begin_deletion(self.alice)
        # From the mark: no task is started, read or canceled (no credential of the account is taken), by the API
        # or by a tool, and one that ends meanwhile commits nothing.
        self.assertEqual(self.service.post(self.token, BUILD)["statusCode"], 401)
        self.assertEqual(self.service.call("GET", f"/api/tasks/{done}", token=self.token)["statusCode"], 401)
        asked = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cad_build", "arguments": {"name": "robots/arm.py"}}}).encode()
        self.assertEqual(self.service.call("POST", "/mcp", token=self.token, body=asked,
                                           headers={"content-type": "application/json"})["statusCode"], 401)
        ended = self.service.built(self.alice, settling, "robots/foot.xbf")
        self.assertEqual((ended["state"], "being deleted" in ended["error"]), ("failed", True))
        self.assertIsNone(self.service.store.claimed(self.alice, "robots/foot.xbf"))
        # The deletion: each task still going asked to stop, then nothing of its tasks in the table (not a task, a
        # running count, a build's lock, a script's text or an hour's seconds), and under its prefix only the marks
        # that stop them (a task a read settled was marked so then).
        self.assertEqual(self.service.sweeper.run({"delete": self.alice}, self.service.clock() + 300),
                         {self.alice: "settling"})
        self.assertEqual([key for key in self.service.dynamodb.items[TASKS] if self.alice in repr(key)], [])
        making = [sent["task"] for _function, _account, sent in self.service.making]  # of the model a build left
        self.assertEqual(len(making), 3)  # what its page draws, its element tables, its picture
        self.assertEqual(sorted(key for _bucket, key in self.service.s3.objects if key.startswith(prefix)),
                         sorted(temporary_key(self.alice, each, tasks_module.CANCEL)
                                for each in (done, running, waiting, settling, *making)))
        self.assertTrue(self.service.stopping(self.alice, running))
        self.assertFalse(self.service.took(self.alice, waiting))  # one that had not begun never does
        # An invocation that ends afterwards settles nothing: there is no task to believe it by.
        self.assertEqual(self.service.ended({"account": self.alice, "task": running, "key": "k"}, {"ran": True}),
                         {"settled": False, "why": "the record is not this task's"})
        # Another account's are as they were.
        self.assertEqual(self.service.tasks.get(bob, other)["state"], "queued")
        # Once nothing begun before the mark can write any more, the marks go with the account's last trace.
        self.service.clock.now += SWEEP_GRACE + 1
        self.assertEqual(self.service.scheduled()[self.alice], "done")
        self.assertEqual([key for _bucket, key in self.service.s3.objects if self.alice in key], [])


class PackageTest(unittest.TestCase):
    def test_the_apis_package_starts_every_kind_of_task_with_nothing_beside_it(self) -> None:
        spec = importlib.util.spec_from_file_location("hosted_aws", SCRIPT)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        with temporary_directory(prefix="cad-hosted-tasks-") as folder:
            package, _digest = script.package(Path(folder), python=sys.executable)
            names = set(zipfile.ZipFile(package).namelist())
            self.assertLessEqual({"cad_fun/tasks.py", "cad_fun/verbs.py", "cad/_mcp/catalog.py"}, names)
            # The functions that run a task are the image's, not the API's: its package holds none of their code.
            self.assertFalse([name for name in names if name.startswith("cad_fun/work/")])
            with zipfile.ZipFile(package) as archive:
                archive.extractall(Path(folder, "tree"))
            served = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", SERVE, str(Path(folder, "tree")),
                                     str(FAKES)], capture_output=True, text=True, timeout=120)
        self.assertEqual(served.returncode, 0, served.stderr)
        answered = json.loads(served.stdout)
        self.assertEqual(answered["statuses"], [202, 202, 202, 202, 202, 400, 404])
        self.assertEqual(answered["asked"], ["build", "read", "read", "read", "read"])
        self.assertEqual((answered["outside"], answered["numpy"]), ([], False))


class TemplateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def resource(self, logical: str) -> str:
        return re.search(rf"\n  {logical}:.*?\n(?=  \S|\S)", self.template, re.S).group(0)

    def test_the_stack_names_what_the_api_works_out_from_its_own_name(self) -> None:
        names = {"Api": "cad-fun-${Stage}-api", "Build": "cad-fun-${Stage}-build", "Read": "cad-fun-${Stage}-read",
                 "Finish": "cad-fun-${Stage}-finish"}
        for logical, name in names.items():
            self.assertIn(f"FunctionName: !Sub {name}\n", self.resource(logical))
        tasks = self.resource("Tasks")
        self.assertIn("TableName: !Sub cad-fun-${Stage}-tasks\n", tasks)
        self.assertRegex(tasks, r"\{AttributeName: account, KeyType: HASH\}\s+- \{AttributeName: sk, KeyType: RANGE\}")
        self.assertIn("TimeToLiveSpecification: {AttributeName: expires, Enabled: true}", tasks)
        self.assertIn("BillingMode: PAY_PER_REQUEST", tasks)

    def test_each_function_has_the_time_its_tasks_are_given_and_one_tenant_an_instance(self) -> None:
        for logical, memory in (("Build", 10240), ("Read", 4096)):
            with self.subTest(function=logical):
                function = self.resource(logical)
                self.assertIn(f"Timeout: {SECONDS[logical.lower()]}\n", function)
                self.assertIn(f"MemorySize: {memory}\n", function)
                self.assertIn("TenancyConfig: {TenantIsolationMode: PER_TENANT}", function)
                self.assertIn(f"ImageConfig: {{Command: [cad_fun.work.function.{logical.lower()}]}}", function)
                self.assertIn("SubnetIds: [!Ref WorkSubnetA, !Ref WorkSubnetB]", function)
                invocations = self.resource(f"{logical}Invocations")
                self.assertIn("MaximumRetryAttempts: 0\n", invocations)
                self.assertIn(f"MaximumEventAgeInSeconds: {QUEUE_SECONDS}\n", invocations)
                # However an invocation ends, the service is told, and settles its task.
                self.assertIn("OnSuccess: {Destination: !GetAtt Finish.Arn}", invocations)
                self.assertIn("OnFailure: {Destination: !GetAtt Finish.Arn}", invocations)
                self.assertNotIn("Environment", function)  # nothing of the stack's is named to it

    def test_a_cad_function_holds_nothing_of_the_services(self) -> None:
        # Its role is its own log's, and no more: neither function writes the other's.
        for logical in ("Build", "Read"):
            role = self.resource(f"{logical}Role")
            self.assertEqual(re.findall(r"Action: (.+)\s+Resource: (.+)", role),
                             [("[logs:CreateLogStream, logs:PutLogEvents]", f"!GetAtt {logical}Log.Arn")])
            self.assertIn(f"Role: !GetAtt {logical}Role.Arn\n", self.resource(logical))
            self.assertIn("DependsOn: [WorkPolicy,", self.resource(logical))
        # What Lambda does with a function's role outside it: its interfaces, in this stack's subnets with its
        # security group, and its invocations' ends. Nothing of an account's or the service's is in it, and the
        # credentials a function holds are refused every part of it.
        policy = self.resource("WorkPolicy")
        self.assertIn("Roles: [!Ref BuildRole, !Ref ReadRole]", policy)
        self.assertEqual(sorted(set(re.findall(r"\b(s3|dynamodb|ssm|ses|iam|kms|logs):", policy))), [])
        statements = re.split(r"\n          - Effect: ", policy)[1:]
        self.assertEqual([each.split()[0] for each in statements], ["Allow", "Allow", "Allow", "Deny", "Allow"])
        created, changed, described, denied, ends = statements
        self.assertIn("Action: ec2:CreateNetworkInterface\n", created)
        self.assertEqual(re.findall(r":(network-interface|subnet|security-group)/(\S+)\"", created),
                         [("network-interface", "*"), ("subnet", "${WorkSubnetA}"), ("subnet", "${WorkSubnetB}"),
                          ("security-group", "${WorkGroup.GroupId}")])
        # An interface deleted is held to the account and the region, no closer: Lambda makes no function whose role
        # names less or conditions it.
        self.assertEqual(re.findall(r"Action: (.+)\s+Resource: !Sub (.+)\s*$", changed), [
            ("[ec2:DeleteNetworkInterface, ec2:AssignPrivateIpAddresses, ec2:UnassignPrivateIpAddresses]",
             '"arn:${AWS::Partition}:ec2:${AWS::Region}:${AWS::AccountId}:*/*"')])
        self.assertEqual(re.findall(r"Action: (.+)\s+Resource: (.+)", described),
                         [("[ec2:DescribeNetworkInterfaces, ec2:DescribeSubnets]", '"*"')])  # all EC2 describes by
        self.assertIn('Action: ["ec2:*", "lambda:*"]', denied)
        self.assertIn('"lambda:SourceFunctionArn": !Sub "arn:${AWS::Partition}:lambda:${AWS::Region}:'
                      '${AWS::AccountId}:function:cad-fun-${Stage}-*"', denied)
        self.assertEqual(re.findall(r"Action: (lambda:\w+)\s+Resource: (.+)", ends),
                         [("lambda:InvokeFunction", "!GetAtt Finish.Arn")])
        self.assertEqual(policy.count('Resource: "*"'), 2)  # the describes, and the refusal
        # The API is told the functions only where the stack has them, and may clear a task's prefix.
        api = self.resource("Api")
        self.assertIn('BUILD_FUNCTION: !If [HasWork, !Sub "cad-fun-${Stage}-build", ""]', api)
        self.assertIn('READ_FUNCTION: !If [HasWork, !Sub "cad-fun-${Stage}-read", ""]', api)
        self.assertIn("TASKS_TABLE: !Ref Tasks", api)
        self.assertIn('Action: [s3:GetObject, s3:PutObject, s3:DeleteObject]\n            Resource: !Sub '
                      '"${Bucket.Arn}/tmp/tasks/*"', self.resource("TasksPolicy"))
        # Its one way out carries a task's links: the accounts' bytes read, a task's prefix read and written.
        endpoint = self.resource("WorkBucketEndpoint")
        self.assertEqual(re.findall(r"Action: (\S+)\s+Resource: (.+)", endpoint), [
            ("s3:GetObject", '[!Sub "${Bucket.Arn}/accounts/*/blobs/*", !Sub "${Bucket.Arn}/tmp/tasks/*"]'),
            ("s3:PutObject", '!Sub "${Bucket.Arn}/tmp/tasks/*"')])
        finish = self.resource("Finish")
        self.assertIn("Handler: cad_fun.tasks.finished\n", finish)
        self.assertNotIn("VpcConfig", finish)
        # The two sides name a task's files alike.
        from cad_fun.work import carry

        self.assertEqual((carry.OUT, carry.RESULT, carry.STARTED, carry.CANCEL, carry.MAX_UPLOAD),
                         (tasks_module.OUT, tasks_module.RESULT, tasks_module.STARTED, tasks_module.CANCEL,
                          tasks_module.MAX_UPLOAD))

    def test_the_functions_network_has_no_way_out_and_nothing_that_is_paid_by_the_hour(self) -> None:
        kinds = set(re.findall(r"Type: (AWS::[A-Za-z0-9:]+)", self.template))
        self.assertFalse(kinds & {"AWS::EC2::NatGateway", "AWS::EC2::InternetGateway", "AWS::EC2::EIP",
                                  "AWS::EC2::Route", "AWS::EC2::VPCGatewayAttachment", "AWS::EC2::Instance"})
        endpoints = re.findall(r"VpcEndpointType: (\w+)", self.template)
        self.assertEqual(endpoints, ["Gateway"])  # S3's, which costs nothing
        self.assertNotIn("ProvisionedConcurrency", self.template)


if __name__ == "__main__":
    unittest.main()
