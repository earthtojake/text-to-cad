"""An engine document opened (``POST /api/v1/documents``) against a real launched viewer and an
engine daemon of this test's own: the page reads an ``.xbf``'s and a STEP's bytes through its kind's routes
(``/api/v1/documents/<kind>/<id>/source``), never from the engine's own vocabulary, and the engine reads nothing
for it: what the CAD app's tunnel carries too, a range at a time. The engine's own reads of a STEP (``cad
inspect``'s) parse it in a reader process of its own, its names, colours and materials, and the same STEP read
again (or touched) is not parsed again while the daemon lives. A request that names no engine document is refused in words.

The models are written into a fresh temporary folder and built there; nothing reads the sample
corpus.
"""

from __future__ import annotations

import base64
import gzip
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app
from cad_server.viewer.response import file_etag
from cad_server.viewer.scanner import catalog_entry
from cad_server.viewer.documents import EngineDocuments
from cad.engine.ids import file_id, stamp
from tests.python.support import engine_daemon
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them


def opened(path: Path) -> os.stat_result:
    """``path``'s stat as the server takes it for a file's ``etag``: of the file it opened (``os.fstat``). On Windows
    a path's stat can say another change time than its open file's."""
    with open(path, "rb") as handle:
        return os.fstat(handle.fileno())

MODEL = """
import build123d as bd
from cad.engine import step, model
from bd_materials import metals


@model("XBF/block.xbf")
def block():
    return bd.Box(10, 6, 4) - bd.Cylinder(1, 10)


@model("XBF/pair.xbf")
@step(out="pair.step")
def pair():
    plate = bd.Box(10, 6, 4) - bd.Cylinder(1, 10)
    plate.label, plate.color = "plate", bd.Color(0.8, 0.1, 0.1)
    peg = bd.Pos(8, 0, 4) * bd.Cylinder(1, 6)
    peg.label, peg.material = "peg", metals.aluminum()
    return bd.Compound(children=[plate, peg], label="pair")

if __name__ == "__main__":
    block()
    pair()
"""

# A model whose document an export writes as another .xbf, a file of its own.
TRIO = """
import build123d as bd
from cad import xbf


@xbf
def trio():
    return bd.Compound(children=[bd.Pos(20 * at, 0, 0) * bd.Box(5, 5, 5) for at in range(3)], label="trio")

if __name__ == "__main__":
    trio()
"""


# A model whose build saves it as the .xbf beside its script.
ARM = """
import build123d as bd
from cad import xbf


@xbf("arm.xbf")
def arm():
    return bd.Box(4, 4, 20)

if __name__ == "__main__":
    arm()
"""


# A model whose .xbf is its default, hub.xbf beside its script, which the person exports as another xbf too.
HUB = """
import build123d as bd
from cad import xbf


@xbf
def hub():
    return bd.Compound(children=[bd.Box(6, 6, 2), bd.Pos(0, 0, 4) * bd.Cylinder(2, 6)], label="hub")

if __name__ == "__main__":
    hub()
"""


class XbfRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="viewer-xbf-")))
        cls.state = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_ENGINE_MESH")}
        # The daemon this test starts is its own: its own socket folder, one part meshed at a time.
        os.environ.update({"CAD_ENGINE_DIR": str(cls.state), "CAD_ENGINE_MESH": "inline"})
        (cls.base / "models.py").write_text(textwrap.dedent(MODEL), encoding="utf-8")
        env = cls.env = engine_daemon.watched({**os.environ, "PYTHONPATH": str(SRC)}, cls.addClassCleanup)
        # Built as a script runs: through this test's own engine daemon.
        done = engine_daemon.run([sys.executable, "models.py"], cwd=cls.base, env=env)
        assert done.returncode == 0, done.stderr
        cls.document = cls.base / "XBF" / "block.xbf"
        cls.step = cls.base / "pair.step"
        assert cls.step.is_file(), done.stdout + done.stderr
        from cad.engine.client import request
        launched = request({"op": "viewer", "api_only": True, "start": str(cls.base)})
        assert launched and "failed" not in launched, launched
        cls.port, cls.token = launched["port"], launched["token"]

    @classmethod
    def tearDownClass(cls) -> None:
        subprocess.run([sys.executable, "-m", "cad_server.engine", "stop"], env={**os.environ, "PYTHONPATH": str(SRC)},
                       capture_output=True, timeout=120)
        deadline = time.monotonic() + 20
        while any(cls.state.glob("*.door")) and time.monotonic() < deadline:
            time.sleep(0.05)
        for name, value in cls.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(cls.base, ignore_errors=True)
        shutil.rmtree(cls.state, ignore_errors=True)

    def test_request_process_never_imports_kernel(self):
        code = r"""
import http.client, json, sys
from urllib.parse import quote
from cad_server._internal.engine_host import http_factory
from cad.engine.serve import Server
server = Server(isolated=True, mesh_mode='inline', http_factory=http_factory)
server.start()
try:
    token = server.http.app.token
    def ask(path, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', server.port, timeout=90)
        connection.request('POST' if body is not None else 'GET', path, body=body,
                           headers={'Authorization': 'Bearer '+token, 'x-cad-viewer': '1'})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data
    def get(path, body=None, status=200):
        answered, data = ask(path, body)
        assert answered == status, (path, answered, data)
        return data
    # Every document route a page reads, of an xbf and of a STEP, opened as the page opens them: its bytes (a
    # STEP's converted by a reader process) and its version; the reads a page made of the engine once are gone.
    for document_path in sys.argv[1:]:
        while True:
            status, data = ask('/api/v1/documents', json.dumps({'path': document_path}).encode())
            opened = json.loads(data)
            if status != 202:
                break
        assert status == 201, opened
        api = opened['api']
        while True:
            status, data = ask(api+'/source')
            if status != 202:
                break
        assert status == 200 and len(data) > 1000, (status, data[:200])
        version = json.loads(get('/api/v1/documents/'+opened['id']+'/version?wait=0'))['version']
        get('/api/v1/documents/'+opened['id']+'/version?after='+quote(version)+'&wait=0')
        for gone in ('/structure', '/parts/k', '/parts/k/faces/1', '/parts/k/groups', '/measure', '/kinematics'):
            get(api+gone, status=404)
        for gone in ('/mesh', '/pose'):
            get(api+gone, b'{}', status=404)
    get('/api/v1/server')
    assert not any(n == 'OCP' or n.startswith('OCP.') or n == 'build123d'
                   or n.startswith('build123d.') for n in sys.modules), sorted(sys.modules)
finally:
    server.stop()
"""
        done = subprocess.run([sys.executable, '-c', code, str(self.document), str(self.step)],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def request(self, target: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            connection.request("GET", target, headers={"Authorization": "Bearer " + self.token, **(headers or {})})
            response = connection.getresponse()
            return response.status, {name.lower(): value for name, value in response.getheaders()}, response.read()
        finally:
            connection.close()

    def get(self, target: str) -> tuple[int, dict]:
        status, _, body = self.request(target)
        return status, json.loads(body)

    def post(self, target: str, payload: dict) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            connection.request("POST", target, body=json.dumps(payload).encode(),
                               headers={"Authorization": "Bearer " + self.token, "x-cad-viewer": "1"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def answer(self, path: Path) -> tuple[int, dict]:
        """The page's open: ``POST /api/v1/documents``, asked again while the engine reads the file."""
        deadline = time.monotonic() + 300
        while True:
            status, answer = self.post("/api/v1/documents", {"path": str(path)})
            if status != 202:
                return status, answer
            self.assertEqual(answer["state"], "reading")
            self.assertLess(time.monotonic(), deadline, "the engine never finished reading the document")

    def open(self, path: Path) -> dict:
        status, answer = self.answer(path)
        self.assertEqual(status, 201, answer)
        return answer

    def held(self, path: Path) -> bool:
        status, answer = self.get(f"/api/v1/documents?path={quote(str(path), safe='')}")
        self.assertEqual(status, 200, answer)
        return answer["documents"][0]["held"]

    def test_an_xbf_is_a_model_served_by_the_engine_and_read_through_the_viewer(self) -> None:
        # The row's format is its file's; the document is a model's, opened from an .xbf: a copy of a model's, a file
        # of its own.
        self.assertEqual(catalog_entry(str(self.document))["kind"], "xbf")
        copied = self.base / "copied" / "block.xbf"
        copied.parent.mkdir(exist_ok=True)
        shutil.copyfile(self.document, copied)
        served = self.open(copied)
        self.assertEqual(served, {"id": served["id"], "kind": "xbf", "api": f"/api/v1/documents/xbf/{served['id']}",
                                  "name": "block"})
        # Its envelope says what it is and where its reads are: a model's file, which exports itself as its original.
        status, envelope = self.get(f"/api/v1/documents/{served['id']}")
        self.assertEqual((status, envelope["kind"], envelope["api"], envelope["held"]), (200, "xbf", served["api"], False),
                         "opened for a page, the engine reads nothing of it: the page reads its bytes")
        # Its bytes, the file's, named by the version its page waits on (a range is the tunnel's: over HTTP the
        # whole body answers, as RFC 9110 allows; ``test_the_cad_apps_tunnel_carries_an_engine_document``).
        status, headers, data = self.request(served["api"] + "/source")
        stat = opened(copied)
        self.assertEqual((status, data, headers["x-cad-version"], headers["etag"]),
                         (200, copied.read_bytes(), stamp(stat), file_etag(stat)))
        status, answer = self.get(f"/api/v1/documents/{served['id']}/version?wait=0")
        self.assertEqual((status, answer["version"], answer["parameters"]), (200, stamp(stat), None))
        status, part_headers, part = self.request(served["api"] + "/source", {"Range": "bytes=0-99"})
        self.assertEqual((status, part, part_headers["etag"]), (200, data, headers["etag"]))
        self.assertFalse(self.get(f"/api/v1/documents/{served['id']}")[1]["held"], "nor for its bytes, nor its version")
        self.assertEqual((envelope["source"]["type"], envelope["producers"], envelope["exports"][-1]),
                         ("file", [], "original"))
        # Its row in Recents says xbf.
        status, listed = self.get(f"/api/v1/documents?path={quote(str(copied), safe='')}")
        self.assertEqual((status, [row["kind"] for row in listed["documents"]]), (200, ["xbf"]))
        # A model's own .xbf opened by its path is the model, live while its worker holds the build: its id is the
        # file's, its source the script, its parameters the model's to set.
        own = self.open(self.document)
        self.assertEqual(own["id"], file_id(self.document))
        status, envelope = self.get(f"/api/v1/documents/{own['id']}")
        self.assertEqual((status, envelope["kind"], envelope["state"], envelope["source"]["type"],
                          envelope["source"]["path"]), (200, "xbf", "live", "script", (self.base / "models.py").as_posix()))
        # A live model's bytes are its .xbf's, named by its generation: the version its page waits on.
        status, headers, data = self.request(own["api"] + "/source")
        status_version, answer = self.get(f"/api/v1/documents/{own['id']}/version?wait=0")
        self.assertEqual((status, data, status_version, headers["x-cad-version"], headers["etag"]),
                         (200, self.document.read_bytes(), 200, answer["version"], file_etag(opened(self.document))))
        self.assertEqual(answer["version"], envelope["version"])
        self.assertNotEqual(self.post(own["api"] + "/preview", {"values": {}, "page": "p"})[0], 404)
        # Read under /api, the same model is its .xbf, whether by its id or its path: its kind and its version its
        # file's (no generation), and, because a live worker holds its build, its build, its parameters and who made it.
        status, by_id = self.get(f"/api/documents/{own['id']}")
        self.assertEqual(status, 200, by_id)
        self.assertEqual(self.get(f"/api/documents?path={quote(str(self.document), safe='')}"), (200, by_id))
        found = opened(self.document)
        self.assertEqual({key: by_id[key] for key in ("kind", "name", "files", "exports")},
                         {"kind": "xbf", "name": "block.xbf", "exports": ["step", "stl", "threemf", "glb", "dxf", "original"],
                          "files": [{"name": "block.xbf", "size": found.st_size,
                                     "version": stamp(found)}]})
        self.assertEqual((by_id["build"]["state"], by_id["parameters"]), ("idle", []))
        [producer] = by_id["local"]["producers"]
        self.assertEqual((producer["tool"], producer["script"], producer["function"], by_id["local"]["sourcePresent"]),
                         ("cad", (self.base / "models.py").as_posix(), "block", True))
        status, headers, data = self.request(f"/api/documents/{own['id']}/file?name=block.xbf")
        self.assertEqual((status, data, headers["x-cad-version"]), (200, self.document.read_bytes(), by_id["files"][0]["version"]))
        # Its copy is a file of its own: no live build, so no build, no parameters and no producer.
        status, copy = self.get(f"/api/documents?path={quote(str(copied), safe='')}")
        self.assertEqual((status, copy["kind"], copy["local"]["producers"]), (200, "xbf", []))
        self.assertFalse({"build", "parameters"} & set(copy))
        # One kind, one list of exports, whoever made the .xbf: "model" is no kind of the API.
        status, server = self.get("/api/v1/server")
        self.assertEqual((status, "model" in server["kinds"]["reads"], "xbf" in server["kinds"]["reads"],
                          server["kinds"]["exports"]["xbf"][-1], "model" in server["kinds"]["exports"]),
                         (200, False, True, "original", False))
        self.assertEqual(envelope["exports"], server["kinds"]["exports"]["xbf"])
        self.assertEqual(self.request(f"/api/v1/documents/model/{served['id']}/source")[0], 404)
        # A copied .xbf is a model's no live worker holds: a preview of its parameters is refused as any such
        # model's is; and no route writes them.
        status, refused = self.post(served["api"] + "/preview", {"values": {}, "page": "p"})
        self.assertEqual((status, refused["code"]), (409, "no_worker"))
        self.assertEqual(self.post(own["api"] + "/parameters", {"values": {}})[0], 404)
        # Its bytes and the look, under the viewer's origin: a page from it reads them as its own (the engine's
        # loopback-only answer is never relayed to it). What a page once asked the engine of a kernel document --
        # its structure, a part's mesh, its facts, groups and table, its measures, its mechanism, a pose, a mesh run
        # -- the page derives from those bytes: the engine answers none of it.
        status, headers, body = self.request(served["api"] + "/source", {"Origin": "http://example.test"})
        self.assertEqual((status, body, headers["content-type"]), (200, copied.read_bytes(), "application/octet-stream"))
        self.assertFalse([name for name in headers if name.startswith("access-control")], headers)
        for gone in ("structure", "parts/k", "parts/k/faces/1", "parts/k/groups", "parts/k/elements", "parts/k/volume",
                     "measure", "kinematics"):
            status, refused = self.get(f"{served['api']}/{gone}")
            self.assertEqual((status, refused["hint"]), (404, "a xbf's routes are source (the document's file: an .xbf's "
                                                              "or a STEP's bytes), POST preview (built from code)"))
        for gone in ("mesh", "pose"):
            self.assertEqual(self.post(f"{served['api']}/{gone}", {})[0], 404)
        # The look's environment image, where the look's record names it; the record itself is the page's own.
        from cad.engine.render.look import LOOK

        status, _, image = self.request(LOOK.json()["environment"]["url"])
        self.assertEqual((status, image[:10]), (200, b"#?RADIANCE"))
        self.assertEqual(self.get("/api/v1/look")[0], 404)
        # Under another kind, the same id is a 404 naming its own.
        status, refused = self.get(f"/api/v1/documents/step/{served['id']}/source")
        self.assertEqual((status, refused["error"]), (404, f"{served['id']} is a xbf"))
        # Asked again, the same document.
        self.assertEqual(self.open(copied), served)

    def inspected(self, ident: str) -> dict:
        """The engine's own read of document ``ident``, as `cad inspect` asks it through the door."""
        from cad.engine.client import request

        read = request({"op": "read", "route": f"/api/doc/{ident}", "fresh": True})
        self.assertEqual(read["status"], 200, read)
        return json.loads(read["body"])

    def test_a_step_is_read_by_the_engine_with_its_names_colours_and_materials(self) -> None:
        entry = catalog_entry(str(self.step))
        self.assertEqual((entry["kind"], entry["bytes"]), ("step", self.step.stat().st_size))
        served = self.open(self.step)
        # A page reads the file itself, which the engine read nothing of to open it.
        status, headers, data = self.request(served["api"] + "/source")
        stat = self.step.stat()
        self.assertEqual((status, data, headers["x-cad-version"], headers["content-type"]),
                         (200, self.step.read_bytes(), stamp(stat), "application/step"))
        structure = self.inspected(served["id"])
        by_name = {prototype["name"]: prototype for prototype in structure["prototypes"]}
        self.assertEqual(set(by_name), {"plate", "peg"})
        # The plate's Color(0.8, 0.1, 0.1), sRGB, held linear.
        self.assertEqual([round(value, 2) for value in by_name["plate"]["color"][:3]], [0.6, 0.01, 0.01])
        self.assertEqual((by_name["peg"]["material"]["material"]["name"], by_name["peg"]["material"]["material"]["density"]),
                         ("Alu_G6061_T6", 2700.0))
        self.assertEqual(sorted(instance["path"] for instance in structure["instances"]), ["pair/peg", "pair/plate"])
        # Read in a reader process, which the structure names: never the daemon itself.
        self.assertNotIn(structure["read"]["process"], (0, self.daemon_pid()))

    def test_a_document_its_file_names_none_of_is_named_as_the_open_answer_says(self) -> None:
        # Two free shapes, neither named (a writer of plain STEP, no XCAF): the engine names the document by the
        # file's stem and each root by it with its place, which the open answer's name lets the page's reader say.
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

        loose = self.base / "two loose.parts.step"
        writer = STEPControl_Writer()
        for size in (1.0, 2.0):
            writer.Transfer(BRepPrimAPI_MakeBox(size, size, size).Shape(), STEPControl_AsIs)
        self.assertEqual(writer.Write(str(loose)), IFSelect_RetDone)
        # The writer names each product after itself: named nothing instead.
        text = loose.read_text(encoding="utf-8")
        unnamed = re.sub(r"PRODUCT\('[^']*',\s*'[^']*'", "PRODUCT('',''", text)
        self.assertNotEqual(unnamed, text)
        loose.write_text(unnamed, encoding="utf-8")
        served = self.open(loose)
        self.assertEqual(served["name"], "two loose.parts")
        tree = self.inspected(served["id"])["tree"]
        self.assertEqual((tree["name"], [child["name"] for child in tree["children"]]),
                         (served["name"], [served["name"] + "1", served["name"] + "2"]))
        # Opened again by its id, a model's name is its .xbf's stem.
        self.assertEqual(self.open(self.document)["name"], self.document.stem)

    def test_a_step_opened_again_or_touched_is_not_parsed_again(self) -> None:
        copy = self.base / "again.step"
        shutil.copyfile(self.step, copy)
        self.assertFalse(self.held(copy), "the engine is asked, and asked for nothing")
        served = self.open(copy)
        self.assertFalse(self.held(copy), "opened for a page, it is read by nothing: its page reads the file")
        status, headers, data = self.request(served["api"] + "/source")
        stat = copy.stat()
        first = stamp(stat)
        self.assertEqual((status, headers["x-cad-version"], data), (200, first, copy.read_bytes()))
        read = self.inspected(served["id"])["read"]
        self.assertTrue(self.held(copy), "read by the engine's own read of it")
        # Opened again: the same document, the same read.
        self.assertEqual(self.open(copy), served)
        self.assertEqual(self.inspected(served["id"])["read"], read)
        # Touched: a new version of the same bytes, parsed by nothing -- the read is held by the bytes.
        later = time.time_ns() + 5_000_000_000
        os.utime(copy, ns=(later, later))
        deadline = time.monotonic() + 120
        while True:
            status, answer = self.get(f"/api/v1/documents/{served['id']}/version?after={quote(first, safe='')}&wait=30")
            self.assertEqual(status, 200, answer)
            if answer["version"] != first:
                break
            self.assertLess(time.monotonic(), deadline, "the engine never noticed the file was written again")
        status, headers, again = self.request(served["api"] + "/source")
        self.assertEqual((status, headers["x-cad-version"], again), (200, answer["version"], data))
        self.assertEqual(self.inspected(served["id"])["read"], read, "the same bytes are not parsed again")

    def test_a_row_says_how_many_parts_its_document_holds_once_the_engine_knows(self) -> None:
        # A model's, from its build: one part, and a pair of two.
        rows = {row["name"]: row for row in self.get("/api/v1/documents")[1]["documents"]}
        self.assertEqual((rows["block.xbf"]["parts"], rows["pair.xbf"]["parts"]), (1, 2))
        # An xbf the engine wrote -- a model's own; an export, a file of its own -- counted from the document it wrote
        # it from: never read for it, and no page has opened it.
        (self.base / "trio.py").write_text(textwrap.dedent(TRIO), encoding="utf-8")
        done = engine_daemon.run([sys.executable, "trio.py"], cwd=self.base, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        [trio] = [row["id"] for row in self.get("/api/v1/documents")[1]["documents"] if row["name"] == "trio.xbf"]
        exported = self.base / "out" / "trio.xbf"
        exported.parent.mkdir()
        done = engine_daemon.run([sys.executable, "-m", "cad_server.cli", "export", trio, str(exported)],
                                 cwd=self.base, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for folder, name, parts in ((self.base / "XBF", "pair.xbf", 2), (exported.parent, "trio.xbf", 3)):
            status, project = self.send("POST", "/api/v1/projects", {"path": str(folder)})
            self.assertEqual(status, 201, project)
            [row] = [row for row in self.get(f"/api/v1/projects/{project['project']['id']}")[1]["documents"]
                     if row["name"] == name]
            self.assertEqual((row["record"], row["parts"], row["opened"]), ("file", parts, None), folder)
        self.assertFalse(self.held(exported), "the engine never read it")
        self.assertNotIn(str(exported).replace(os.sep, "/"), [row["path"] for row in self.get("/api/v1/documents")[1]["documents"]],
                         "counted, not opened: not in Recents")
        # Any other xbf, once its page has read it and said what it counted, of the bytes it read (their x-cad-version):
        # one a page opened, its entry made before the read. The engine reads nothing to count it.
        folder = self.base / "counted"
        folder.mkdir()
        opened, pictured = folder / "opened.xbf", folder / "pictured.xbf"
        for copy in (opened, pictured):
            shutil.copyfile(self.base / "XBF" / "pair.xbf", copy)
        self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "open", "path": str(opened)})[0], 200)
        self.assertIsNone(self.row(opened)["parts"], "not read yet: no count")
        self.assertFalse(self.held(opened))
        version = self.request(self.open(opened)["api"] + "/source")[1]["x-cad-version"]
        self.assertIsNone(self.row(opened)["parts"], "opened, the engine reads nothing to count it")
        self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "count", "path": str(opened), "parts": 2,
                                                                   "version": '"1-2"'})[0], 200)
        self.assertIsNone(self.row(opened)["parts"], "a count of other bytes is no note of this file")
        for refused in ({"parts": -1, "version": version}, {"parts": "2", "version": version}, {"parts": 2}):
            status, said = self.send("PATCH", "/api/v1/documents", {"action": "count", "path": str(opened), **refused})
            self.assertEqual(status, 400, said)
        self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "count", "path": str(opened), "parts": 2,
                                                                   "version": version})[0], 200)
        self.assertEqual(self.row(opened)["parts"], 2)
        self.assertFalse(self.held(opened), "counted by its page, never read by the engine")
        # A project's file no page put in Recents, read by a page: its count is the cache's note, with no entry, and
        # so is its picture.
        status, project = self.send("POST", "/api/v1/projects", {"path": str(folder)})
        self.assertEqual(status, 201, project)
        listed = lambda: {row["name"]: row for row in self.get(f"/api/v1/projects/{project['project']['id']}")[1]["documents"]}
        self.assertIsNone(listed()["pictured.xbf"]["parts"], "no read: no count")
        version = self.request(self.open(pictured)["api"] + "/source")[1]["x-cad-version"]
        self.send("PATCH", "/api/v1/documents", {"action": "count", "path": str(pictured), "parts": 2, "version": version})
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16).decode("ascii")
        self.send("PATCH", "/api/v1/documents", {"action": "thumbnail", "path": str(pictured), "png": png})
        row = listed()["pictured.xbf"]
        self.assertEqual((row["parts"], row["opened"], row["thumbnail"] is not None, listed()["opened.xbf"]["parts"]),
                         (2, None, True, 2))
        self.assertEqual(self.request(f"/api/v1/documents/{row['id']}/thumbnail")[0], 200)
        # Removed from Recents, a file keeps its note: its folder's row has its count and its picture still.
        self.send("PATCH", "/api/v1/documents", {"action": "thumbnail", "path": str(opened), "png": png})
        self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "remove", "path": str(opened)})[0], 200)
        self.assertNotIn(str(opened), [row["path"] for row in self.get("/api/v1/documents")[1]["documents"]])
        self.assertEqual((listed()["opened.xbf"]["parts"], listed()["opened.xbf"]["thumbnail"] is not None), (2, True))
        # Written since: its count and its picture are of another version, so none until a page reads it again.
        later = time.time_ns() + 5_000_000_000
        os.utime(pictured, ns=(later, later))
        self.assertEqual((listed()["pictured.xbf"]["parts"], listed()["pictured.xbf"]["thumbnail"]), (None, None))
        self.assertEqual(self.request(f"/api/v1/documents/{row['id']}/thumbnail")[0], 404)

    def test_a_model_is_its_xbf_one_card_and_an_export_or_a_copy_is_a_card_of_its_own(self) -> None:
        folder = self.base / "cards"
        folder.mkdir()
        (folder / "arm.py").write_text(textwrap.dedent(ARM), encoding="utf-8")
        (folder / "hub.py").write_text(textwrap.dedent(HUB), encoding="utf-8")
        run = lambda *words: engine_daemon.run([sys.executable, *words], cwd=folder, env=self.env)
        for script in ("arm.py", "hub.py"):
            done = run(script)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        arm, hub, exported = folder / "arm.xbf", folder / "hub.xbf", folder / "share" / "hub-v1.xbf"
        exported.parent.mkdir()
        [ident] = [row["id"] for row in self.get("/api/v1/documents")[1]["documents"] if row["name"] == "hub.xbf"]
        self.assertEqual(ident, file_id(hub), "a model's id is its .xbf's")
        # The person's exports of a model, an .xbf and a STEP, and a copy of a model's own .xbf.
        for target in (exported, folder / "hub.step"):
            done = run("-m", "cad_server.cli", "export", ident, str(target))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        shutil.copyfile(arm, folder / "arm-copy.xbf")
        status, project = self.send("POST", "/api/v1/projects", {"path": str(folder)})
        self.assertEqual(status, 201, project)

        def listed(path: str = "") -> dict:
            """The folder's documents: its CAD files (it lists its scripts too, which are none)."""
            found = self.get(f"/api/v1/projects/{project['project']['id']}?path={path}")[1]
            return {row["name"]: row for row in found["documents"] if row["kind"] is not None}

        posix = lambda path: str(path).replace(os.sep, "/")
        self.assertEqual(sorted(listed()), ["arm-copy.xbf", "arm.xbf", "hub.step", "hub.xbf"],
                         "each model once, its .xbf its row; a copied .xbf is a file of its own")
        self.assertEqual((listed()["arm.xbf"]["id"], listed()["arm.xbf"]["path"], listed()["arm.xbf"]["parts"]),
                         (file_id(arm), posix(arm), 1))
        self.assertEqual((listed()["hub.xbf"]["kind"], listed()["hub.xbf"]["parts"]), ("xbf", 2))
        self.assertEqual((listed("share")["hub-v1.xbf"]["kind"], listed("share")["hub-v1.xbf"]["parts"]), ("xbf", 2),
                         "an exported .xbf too, in its own folder")
        # Opened on a page, a model's .xbf is the one row it has in Recents: one card there as well.
        for path in (arm, hub, exported):
            self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "open", "path": str(path)})[0], 200)
        recents = [row["path"] for row in self.get("/api/v1/documents")[1]["documents"]]
        self.assertEqual([recents.count(str(path)) for path in (arm, hub, exported)], [1, 1, 1])
        # Edited by hand: still its row, its count no longer known; the next run takes it by its key and counts
        # nothing, and a run that builds it counts it again.
        later = time.time_ns() + 5_000_000_000
        os.utime(arm, ns=(later, later))
        self.assertEqual((sorted(listed()), listed()["arm.xbf"]["parts"]),
                         (["arm-copy.xbf", "arm.xbf", "hub.step", "hub.xbf"], None))
        # Removed from the home's lists: its .xbf stays on disk, and its folder lists it as before.
        self.assertEqual(self.send("PATCH", "/api/v1/documents", {"action": "remove", "path": listed()["arm.xbf"]["id"]})[0], 200)
        self.assertNotIn(str(arm), [row["path"] for row in self.get("/api/v1/documents")[1]["documents"]])
        self.assertEqual(sorted(listed()), ["arm-copy.xbf", "arm.xbf", "hub.step", "hub.xbf"])
        self.assertTrue(arm.is_file())

    def test_the_export_route_under_api_exports_a_models_xbf_through_the_engines_worker(self) -> None:
        ident = file_id(self.document)
        status, read = self.get(f"/api/documents/{ident}")
        self.assertEqual(status, 200, read)
        epoch = self.get("/api/exports")[1]["epoch"]

        def asked(request, revision):
            return self.post(f"/api/documents/{ident}/exports", {"requestId": f"api-export-{request}-000001",
                             "epoch": epoch, "source": {"doc": ident, "revision": revision}, "format": "stl"})

        self.assertEqual(asked("stale", "0123456789abcdef")[0], 409)
        status, job = asked("shown", read["version"])
        self.assertEqual(status, 202, job)
        while job["state"] in ("queued", "running"):
            job = self.get(f"/api/exports/{job['id']}?after={job['sequence']}&wait=25")[1]
        self.assertEqual((job["state"], job["filename"]), ("ready", "block.stl"), job)
        status, headers, data = self.request(f"/api/exports/{job['id']}/file")
        self.assertEqual((status, len(data)), (200, job["bytes"]))
        self.assertGreater(len(data), 84, "a binary STL of the model's triangles")

    def row(self, path: Path) -> dict:
        """Recents' row of the file at ``path``."""
        [found] = [row for row in self.get("/api/v1/documents")[1]["documents"] if row["path"] == str(path).replace(os.sep, "/")
                   or row["path"] == str(path)]
        return found

    def send(self, method: str, target: str, payload: dict) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            connection.request(method, target, body=json.dumps(payload).encode(),
                               headers={"Authorization": "Bearer " + self.token, "x-cad-viewer": "1"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_document_routes_keep_authentication_and_do_not_relay(self):
        served = self.open(self.document)
        status, headers, _ = self.request(served["api"] + "/structure", {"Authorization": ""})
        self.assertEqual(status, 403)
        # The routes under /api take the same credential, the event stream among them, and none is cross-origin.
        for target in (f"/api/documents/{served['id']}", f"/api/documents/{served['id']}/file?name=block.xbf",
                       f"/api/events?doc={served['id']}"):
            with self.subTest(target=target):
                self.assertEqual(self.request(target, {"Authorization": ""})[0], 403)
        status, headers, _ = self.request(f"/api/documents/{served['id']}", {"Origin": "http://example.test"})
        self.assertEqual(status, 200)
        self.assertFalse([name for name in headers if name.startswith("access-control")], headers)
        # The engine's own vocabulary is never on HTTP: its API is /api.
        for target in ("/api/docs", f"/api/doc/{served['id']}", "/api/look"):
            with self.subTest(target=target):
                self.assertEqual(self.request(target)[0], 404)

    def test_the_cad_apps_tunnel_carries_an_engine_document(self) -> None:
        from cad_mcp.protocol import RequestContext
        from cad_mcp.shim import Proxy
        proxy = Proxy()
        context = RequestContext(1, {})
        # Tabs, through the development switch, whatever the client.
        with mock.patch.dict(os.environ, {'CAD_MCP_PRESENTATION': 'tabs'}):
            proxy.handle('initialize', {'protocolVersion': '2025-11-25',
                         'capabilities': {'extensions': {'io.modelcontextprotocol/ui':
                             {'mimeTypes': ['text/html;profile=mcp-app']}}}}, context)
        self.addCleanup(proxy.close)
        copy = self.base / "tunnelled.step"
        shutil.copyfile(self.step, copy)

        token = proxy.handle('tools/call', {'name': 'cad_open', 'arguments': {'source': str(copy)}}, context)['_meta']['dev.texttocad/httpToken']

        def ask(url: str, payload: dict | None = None, headers: dict | None = None):
            method = 'GET' if payload is None else 'POST'
            body = '' if payload is None else base64.b64encode(json.dumps(payload).encode()).decode()
            reply = proxy.handle('tools/call', {'name': 'cad_http', 'arguments':
                         {'method': method, 'url': f'http://cad.invalid{url}', 'body': body,
                          'headers': {'x-cad-app': token, 'x-cad-viewer': '1', **(headers or {})}}}, context)['structuredContent']
            body = base64.b64decode(reply.get("body") or "")
            return reply["status"], reply["headers"], gzip.decompress(body) if reply.get("encoding") == "gzip" else body

        def get(url: str, payload: dict | None = None):
            status, _headers, body = ask(url, payload)
            return status, body

        deadline = time.monotonic() + 300
        while True:
            status, body = get("/api/v1/documents", {"path": str(copy)})
            if status != 202:
                break
            # The tunnel holds no call long: the page is told to come back.
            self.assertEqual(json.loads(body)["state"], "reading")
            self.assertLess(time.monotonic(), deadline)
        self.assertEqual(status, 201, body)
        url = json.loads(body)["api"]
        # Its bytes, the file's, a range at a time as the page asks for them through the tunnel, every part
        # named by the version its page waits on, and by the etag of those very bytes, which the CAD app joins
        # parts by.
        stat = opened(copy)
        version, etag = stamp(stat), file_etag(stat)
        status, headers, whole = ask(url + "/source")
        self.assertEqual((status, headers["x-cad-version"], headers["etag"], whole), (200, version, etag, copy.read_bytes()))
        status, headers, first = ask(url + "/source", headers={"range": "bytes=0-999"})
        self.assertEqual((status, headers["x-cad-version"], headers["etag"], headers["content-range"], first),
                         (206, version, etag, f"bytes 0-999/{len(whole)}", whole[:1000]))
        status, headers, rest = ask(url + "/source", headers={"range": f"bytes=1000-{len(whole) - 1}", "if-range": etag})
        self.assertEqual((status, headers["etag"], first + rest), (206, etag, whole))
        # Replaced between two parts by other bytes of the same time and size (``cp -p``, ``rsync -t``): another
        # version (another inode) and other bytes, whose later part names another etag -- the CAD app's read of the
        # parts fails rather than join two files.
        other = bytearray(whole)
        other[-2] = ord("X") if other[-2] != ord("X") else ord("Y")
        replacement = copy.with_name("tunnelled.step.new")
        replacement.write_bytes(bytes(other))
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        os.replace(replacement, copy)
        status, headers, rest = ask(url + "/source", headers={"range": f"bytes=1000-{len(whole) - 1}", "if-range": etag})
        self.assertEqual((status, headers["x-cad-version"], rest), (206, stamp(opened(copy)), bytes(other[1000:])))
        self.assertNotEqual(headers["etag"], etag, "other bytes are never named as the first part's")
        self.assertEqual(headers["etag"], f'"{headers["x-cad-version"]}"', "one token: the version, quoted")
        # Rewritten in place with its time put back: the same inode, but a change time no program sets.
        named = headers["etag"]
        with open(copy, "r+b") as handle:
            handle.seek(len(whole) - 2)
            handle.write(b"Z")
        os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        status, headers, _rest = ask(url + "/source", headers={"range": "bytes=0-999"})
        self.assertNotEqual((headers["x-cad-version"], headers["etag"]), (version, named))
        self.assertEqual(get(url + "/structure")[0], 404, "a page derives its structure from those bytes")

    def test_a_request_that_names_no_engine_document_is_refused_in_words(self) -> None:
        (self.base / "part.stl").write_text("solid t\nendsolid t\n", encoding="utf-8")
        (self.base / "garbage.step").write_bytes(b"not a step file\n")
        for payload, status, words in (({}, 400, "a document opened is"),
                                       ({"path": str(self.base / "gone.xbf")}, 404, "no CAD file at")):
            with self.subTest(payload=payload):
                answered, body = self.post("/api/v1/documents", payload)
                self.assertEqual(answered, status)
                self.assertIn(words, body["error"])
        # A mesh is a document of its own kind, never the engine's: its engine reads are refused by name.
        stl = self.post("/api/v1/documents", {"path": str(self.base / "part.stl")})[1]
        status, body = self.get(f"/api/v1/documents/xbf/{stl['id']}/structure")
        self.assertEqual((status, body["error"]), (404, f"{stl['id']} is a stl"))
        # A file the engine cannot read: its page reads the bytes and says so; the engine's own read of it refuses it
        # in its words.
        from cad.engine.client import request

        garbage = self.open(self.base / "garbage.step")
        self.assertEqual(self.request(garbage["api"] + "/source")[::2], (200, b"not a step file\n"))
        read = request({"op": "read", "route": f"/api/doc/{garbage['id']}", "fresh": True})
        self.assertEqual(read["status"], 400, read)
        self.assertIn("garbage.step", json.loads(read["body"])["error"])

    def test_a_step_the_engine_may_not_read_says_so_and_is_read_once_it_may(self) -> None:
        held = self.base / "held.step"
        shutil.copyfile(self.step, held)
        held.chmod(0)
        self.addCleanup(held.chmod, 0o644)
        try:
            held.open("rb").close()
        except PermissionError:
            pass
        else:
            self.skipTest("this account reads a file whatever its mode")
        # What Windows says of a file another program holds: the person's to free, said with what to do, as its
        # page reads its bytes (the open reads nothing).
        api = self.open(held)["api"]
        status, _headers, body = self.request(api + "/source")
        body = json.loads(body)
        self.assertEqual((status, body.get("code")), (403, "unreadable"), body)
        self.assertEqual(body["error"], f"{held} cannot be read: permission denied")
        self.assertIn("another program may have it open", body["hint"])
        # Let go: read on the next read, the refusal not held against it.
        held.chmod(0o644)
        status, _headers, data = self.request(api + "/source")
        self.assertEqual((status, data), (200, held.read_bytes()))

    # --- helpers ---------------------------------------------------------------------------

    def daemon_pid(self) -> int:
        from cad.engine.client import request

        return int((request({"op": "status"}, start=False) or {}).get("pid") or 0)


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); each test still names its own engine folder.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
