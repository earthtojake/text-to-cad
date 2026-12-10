"""The hosted service's function package (scripts/deploy/hosted_aws.py's ``package``) and its stack's template
(apps/hosted/template.yaml): the package answers every route, and its event socket a watch and a change, with
nothing beside it, and the template's tables are the ones the service's storage, sign-in and event socket read."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

from tests.python.hosted.aws_fakes import TABLES
from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"
TEMPLATE = REPO_ROOT / "apps" / "hosted" / "template.yaml"
FAKES = Path(__file__).resolve().parent

# Run in a process of its own with the package and the stand-ins alone on its path (no site-packages: -S).
SERVE = """
import json, sys, sysconfig
sys.path[:0] = sys.argv[1:3]
from aws_fakes import FakeDynamoDB, FakeHttp, FakeS3, FakeSockets
from cad_fun.app import Facts, HostedApp
from cad_fun.auth.routes import Auth
from cad_fun.auth.settings import Settings
from cad_fun.auth.store import AuthTables
from cad_fun.event_socket import Connections, EventSocket
from cad_fun.function import answer
from cad_fun.publisher import Publisher
from cad_fun.storage import Store, Tables
from cad_fun.views import Views
tables = Tables("a", "d", "f", "t")
dynamodb = FakeDynamoDB({"accounts": "a", "documents": "d", "feed": "f", "tokens": "t", "identities": "i",
                         "sessions": "s", "codes": "c", "oauth": "o", "connections": "n", "views": "w"})
s3 = FakeS3()
store = Store(s3, dynamodb, "b", tables)
auth = Auth(dynamodb=dynamodb, tables=tables, auth=AuthTables("i", "s", "c", "o"), store=store,
            settings=lambda: Settings(), mailer=None, http=FakeHttp())
from cad_fun.auth.accounts import Identity
alice = auth.accounts.sign_in(Identity("email", "alice@example.com", "alice@example.com", ""))
secret = auth.tokens.make(alice, {"name": "test"})["token"]
record = store.commit(alice, [("arm.step", store.put_blob(alice, b"ISO-10303-21;"))],
                      parameters=[{"name": "w", "value": 1, "kind": "int", "min": None, "max": None, "step": None,
                                   "unit": None}])
s3.put_object(Bucket="b", Key="site/index.html", Body=b"<html><head></head></html>")
from cad import __version__
app = HostedApp(store, auth, Facts("i", "d", __version__), auth=auth, views=Views(dynamodb, "w"))
def call(method, path, query="", body="", content_type="application/x-www-form-urlencoded", whole=False):
    answered = answer(app, {"rawPath": path, "rawQueryString": query, "body": body,
                            "requestContext": {"http": {"method": method, "sourceIp": "192.0.2.1"}},
                            "headers": {"authorization": f"Bearer {secret}", "x-cad-viewer": "1", "host": "h",
                                        "content-type": content_type}})
    return answered if whole else answered["statusCode"]
ident = record["id"]
statuses = [call("GET", "/api/server"), call("GET", "/api/home", "place=recents"), call("GET", f"/api/documents/{ident}"),
            call("GET", f"/api/documents/{ident}/file", "name=arm.step"), call("GET", f"/api/documents/{ident}/thumbnail"),
            call("POST", f"/api/documents/{ident}/preview", body='{"values": {}, "page": "p"}'), call("GET", "/api/events"), call("GET", f"/p/{ident}"),
            call("GET", "/.well-known/oauth-authorization-server"), call("GET", "/signin"),
            call("POST", "/oauth/device", body="client_id=cad-cli&scope=cad%3Aread"), call("GET", "/v1/account"),
            call("GET", "/api/settings"), call("POST", "/api/uploads", body=json.dumps({"files": [
                {"sha256": record["files"][0]["version"], "size": record["files"][0]["size"]}]})),
            call("POST", "/api/documents", body=json.dumps({"name": "parts/arm.step", "kind": "step", "files": [
                {"name": "arm.step", "sha256": record["files"][0]["version"]}]})),
            call("POST", f"/api/documents/{ident}/share", body=json.dumps({"shared": True})),
            call("POST", "/api/home", body=json.dumps({"action": "star", "id": ident}))]
# The event socket: a handshake, a watch, and the document's next version said by the publisher.
sockets = FakeSockets()
connections = Connections(dynamodb, "n")
socket = EventSocket(app, connections, sockets)
def route(key, **more):
    return socket.route({"requestContext": {"routeKey": key, "connectionId": "one"}, **more})
statuses.append(route("$connect", headers={"Authorization": f"Bearer {secret}", "Host": "h"})["statusCode"])
sockets.open.add("one")
watched = json.loads(route("$default", body=json.dumps({"watch": {"documents": [ident], "places": ["recents"]}}))["body"])
dynamodb.stream("f")
store.commit(alice, [("arm.step", store.put_blob(alice, b"ISO-10303-21; 2"))], document=ident)
Publisher(app, connections, sockets).publish(dynamodb.stream("f"))
said = [[each["event"] for each in batch["events"]] for batch in (watched, *map(json.loads, sockets.sent["one"]))]
# The MCP server: its tools, a push, and the verb tools' catalogue as the package carries it.
def rpc(method, params):
    sent = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    return json.loads(call("POST", "/mcp", body=sent, content_type="application/json", whole=True)["body"])["result"]
tools = [each["name"] for each in rpc("tools/list", {})["tools"]]
pushed = rpc("tools/call", {"name": "cad_push", "arguments": {"name": "m.step", "text": "ISO-10303-21;"}})
# With the tasks (a stack with the CAD functions), the CAD tools too: the command's catalogue, read as it is carried.
from cad_fun import verbs
from cad_fun.tasks import Functions, Tasks
app = HostedApp(store, auth, Facts("i", "d", __version__), auth=auth, views=Views(dynamodb, "w"),
                work=Tasks(store, "k", Functions("build", "read"), lambda *sent: None))
worked = [each["name"] for each in rpc("tools/list", {})["tools"]]
verbs = [each["name"] for each in verbs.listed()]
stdlib = (sysconfig.get_paths()["stdlib"], sysconfig.get_paths()["platstdlib"])
outside = sorted(m.__file__ for m in list(sys.modules.values()) if getattr(m, "__file__", None)
                 and not m.__file__.startswith((*sys.argv[1:3], *stdlib)))
print(json.dumps({"statuses": statuses, "said": said, "release": __version__, "outside": outside,
                  "numpy": "numpy" in sys.modules, "tools": tools, "pushed": pushed["structuredContent"]["location"],
                  "verbs": verbs, "worked": worked}))
"""


def _script():
    spec = importlib.util.spec_from_file_location("hosted_aws", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.script = _script()
        cls.folder = temporary_directory(prefix="cad-hosted-package-")
        cls.out = Path(cls.folder.name)
        cls.zip, cls.digest = cls.script.package(cls.out, python=sys.executable)
        cls.tree = cls.out / "tree"
        with zipfile.ZipFile(cls.zip) as archive:
            archive.extractall(cls.tree)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.folder.cleanup()

    def test_the_package_is_the_service_and_the_cad_it_imports_alone(self) -> None:
        names = set(zipfile.ZipFile(self.zip).namelist())
        self.assertLessEqual({"cad_fun/function.py", "cad_fun/event_socket.py", "cad_fun/events.py",
                              "cad_fun/publisher.py", "cad_fun/documents.py", "cad_fun/preferences.py",
                              "cad/_share/sharing.py", "cad/_viewer/http_app.py", "cad/_viewer/response.py",
                              "cad/_engine/parameters.py", "cad_fun/mcp.py", "cad_fun/views.py", "cad_fun/tunnel.py",
                              "cad_fun/tasks.py", "cad_fun/verbs.py", "cad_fun/tools.py", "cad/_mcp/catalog.py",
                              "cad/_mcp/protocol.py", "cad_fun/sweeper.py"}, names)
        # Not the kernel's side, the page, or the CAD functions' own code (the command's parsers are there: a task's
        # arguments and the MCP server's verb tools are read off them, cad_fun/verbs.py), and no copy of the
        # catalogue beside them.
        self.assertFalse([name for name in names if name.startswith(("cad/_libcad", "cad/_static", "cad_fun/work"))
                          or name.endswith(".json")])
        self.assertTrue(any(name.endswith(".pyc") for name in names))  # compiled: a start reads no source
        # Small, so an instance starts quickly: the service and the cad it imports, about 2 MiB compressed.
        self.assertLess(self.zip.stat().st_size, 3 * 2**20)
        again, digest = self.script.package(self.out / "again", python=sys.executable)
        self.assertEqual(digest, self.digest)  # its bytes are its contents'

    def test_the_package_answers_every_route_with_nothing_beside_it(self) -> None:
        served = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", SERVE, str(self.tree), str(FAKES)],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(served.returncode, 0, served.stderr)
        answered = json.loads(served.stdout)
        self.assertEqual(answered["statuses"], [200, 200, 200, 307, 404, 409, 426, 200, 200, 200, 200, 200,
                                                200, 200, 201, 200, 200, 200])
        self.assertEqual(answered["said"], [["engine", "document", "home"], ["document", "home"]])
        self.assertEqual(answered["outside"], [])
        self.assertFalse(answered["numpy"])
        self.assertEqual(answered["release"], self.script._version())
        self.assertEqual(answered["tools"], ["cad_open", "cad_show", "cad_list", "cad_push", "cad_clone", "cad_delete",
                                             "cad_resume", "cad_sync", "cad_http"])
        self.assertEqual(answered["pushed"], "m.step")
        self.assertEqual(answered["verbs"], ["cad_inspect", "cad_snapshot", "cad_export", "cad_dfm"])
        self.assertEqual(answered["worked"], ["cad_open", "cad_show", "cad_build", *answered["verbs"], "cad_wait",
                                              "cad_list", "cad_push", "cad_clone", "cad_delete", "cad_resume", "cad_sync",
                                              "cad_http"])


class TemplateTest(unittest.TestCase):
    def test_the_templates_tables_are_the_ones_the_storage_reads(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")
        for name, logical in (("accounts", "Accounts"), ("documents", "Documents"), ("feed", "Feed"),
                              ("tokens", "Tokens"), ("identities", "Identities"), ("sessions", "Sessions"),
                              ("codes", "Codes"), ("oauth", "OAuth"), ("connections", "Connections"),
                              ("views", "Views"), ("moderation", "Moderation")):
            with self.subTest(table=name):
                section = re.search(rf"\n  {logical}:.*?\n  (?=\S)", template, re.S).group(0)
                hash_key, range_key = TABLES[name]["key"]
                self.assertRegex(section, rf"\n      KeySchema:(\s*- )?\s*\[?\{{AttributeName: {hash_key}, KeyType: HASH\}}")
                if range_key:
                    self.assertIn(f"{{AttributeName: {range_key}, KeyType: RANGE}}", section.split("GlobalSecondary")[0])
                for index, (index_hash, index_range) in TABLES[name].get("indexes", {}).items():
                    self.assertIn(f"IndexName: {index}", section)
                    self.assertIn(f"{{AttributeName: {index_hash}, KeyType: HASH}}", section.split(f"IndexName: {index}")[1])
                    if index_range:
                        self.assertIn(f"{{AttributeName: {index_range}, KeyType: RANGE}}",
                                      section.split(f"IndexName: {index}")[1])
                if TABLES[name].get("stream"):  # the stream its publisher reads
                    self.assertIn(f"StreamSpecification: {{StreamViewType: {TABLES[name]['stream']}}}", section)
        self.assertIn(f"Runtime: python{self.runtime()}", template)
        for entry in ("cad_fun.function.handler", "cad_fun.event_socket.handler", "cad_fun.publisher.handler",
                      "cad_fun.sweeper.handler"):
            self.assertIn(f"Handler: {entry}", template)
            self.assertIn(entry.rsplit(".", 1)[0], self.script().ENTRIES)  # its package carries what it imports

    def test_the_template_is_sent_without_what_only_a_reader_needs(self) -> None:
        """``compact``: comments and blank lines gone, a block scalar's lines as they were; and ``first``, the
        template cut to its bucket, small enough for CloudFormation to take with the request (a new stage has no
        bucket yet to send its template through)."""
        script = self.script()
        sent = script.compact('''# a template
Resources:

  Site:  # the site
    Type: AWS::CloudFront::Function  # one function
    Properties:
      Name: !Sub "cad-fun-${Stage} # not a comment"
      Comment: 'it''s # not one either'
      Url: http://example.com/#fragment
      FunctionCode: |
        // a comment of the code's own

        var mark = '#';  # kept
      Description: >-
        Two lines,

        folded.
      After: true  # gone
''')
        self.assertEqual(sent, '''Resources:
  Site:
    Type: AWS::CloudFront::Function
    Properties:
      Name: !Sub "cad-fun-${Stage} # not a comment"
      Comment: 'it''s # not one either'
      Url: http://example.com/#fragment
      FunctionCode: |
        // a comment of the code's own

        var mark = '#';  # kept
      Description: >-
        Two lines,

        folded.
      After: true
''')
        template = TEMPLATE.read_text(encoding="utf-8")
        compact = script.compact(template)
        self.assertEqual(script.compact(compact), compact)
        self.assertIn("        function handler(event) {", compact)  # a function's code, as it is
        self.assertLess(len(compact.encode("utf-8")), 2**20)  # what CloudFormation takes from a bucket
        # A new stage's stack is first its bucket alone, which a request carries whatever the template grows to:
        # the template's own words for it, with the parameters and conditions as they are.
        first = script.first(compact)
        self.assertLess(len(first.encode("utf-8")), script.TEMPLATE_BYTES // 4)
        self.assertEqual(re.findall(r"^  (\w+):$", first.split("\nResources:\n")[1], re.M), ["Bucket", "Bucket"])
        self.assertEqual(re.findall(r"Type: (AWS::\S+)", first.split("\nResources:\n")[1]), ["AWS::S3::Bucket"])
        bucket = re.search(r"\n  Bucket:\n.*?\n(?=  \S)", compact.split("\nResources:\n")[1], re.S).group(0)
        self.assertIn(bucket, first)
        self.assertTrue(first.endswith("Outputs:\n  Bucket:\n    Value: !Ref Bucket\n"))
        for section in ("Parameters", "Conditions"):
            whole = re.search(rf"^{section}:\n(?:  .*\n)+", compact, re.M).group(0)
            self.assertIn(whole, first)
        self.assertNotIn("\n\n  ", compact.split("FunctionCode")[0])
        # Every line that is the template's own is there, in its order.
        code = [line.rstrip() for line in template.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        kept = iter(compact.splitlines())
        for line in code:
            self.assertTrue(any(line.startswith(each) and (line == each or line[len(each):].lstrip().startswith("#"))
                                for each in kept), line)

    def test_the_api_reads_the_documents_a_sync_watches_together(self) -> None:
        """The API's sync (cad_sync) reads the documents a view watches by BatchGetItem, as the event socket does:
        each function's role allows it on the documents."""
        template = TEMPLATE.read_text(encoding="utf-8")
        for role in ("ApiRole", "EventsRole"):
            with self.subTest(role=role):
                section = re.search(rf"\n  {role}:.*?\n  (?=\S)", template, re.S).group(0)
                self.assertRegex(section, r"Action: dynamodb:BatchGetItem[^\n]*\n\s*Resource: !GetAtt Documents\.Arn")

    def runtime(self) -> str:
        return self.script().RUNTIME

    @staticmethod
    def script():
        return _script()


if __name__ == "__main__":
    unittest.main()
