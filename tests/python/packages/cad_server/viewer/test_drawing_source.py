"""A DXF document as its page reads it: its file's bytes (``GET /api/v1/documents/dxf/<id>/source``) and their version,
which the page draws itself by the view core, as it reads a kernel document's file. The server derives nothing of a
drawing: no ``drawing`` route answers (a 404 naming the routes a DXF has), and serving one loads no CAD kernel and no
DXF library in the server's process.

The fixture writes its own drawings into a fresh temporary folder; every refusal asserts both the status and that the
secret bytes never appear in the body.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

from cad.engine.ids import file_id  # noqa: E402
from cad_server.viewer import handler as handler_module  # noqa: E402
from cad_server.viewer.http_app import create_cad_app  # noqa: E402

SECRET = "TOP-SECRET-BYTES"
# A closed outline on layer CUT, in a DXF's own words: its page draws it.
PLATE = "0\nSECTION\n2\nENTITIES\n0\nLINE\n5\n2F\n8\nCUT\n10\n0\n20\n0\n11\n40\n21\n20\n0\nENDSEC\n0\nEOF\n"


class DrawingSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="viewer-dxf-")))
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        (cls.base / "plate.dxf").write_text(PLATE, encoding="ascii")
        (cls.base / ".worktree").mkdir()
        (cls.base / ".worktree" / "private.dxf").write_text(PLATE, encoding="ascii")
        (cls.base / "part.step").write_text(f"ISO-10303-21; {SECRET}\n", encoding="utf-8")
        (cls.base / "passwd").write_text(SECRET, encoding="utf-8")
        cls.app = create_cad_app(host="127.0.0.1", port=0, dist_dir="")
        cls.server = handler_module.serve(cls.app, "127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.app.port = cls.port
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def ask(self, method: str, target: str, payload=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, target, body=None if payload is None else json.dumps(payload).encode(),
                               headers={"x-cad-viewer": "1"})
            response = connection.getresponse()
            return response.status, {name.lower(): value for name, value in response.getheaders()}, response.read()
        finally:
            connection.close()

    def opened(self, path) -> dict:
        status, _, body = self.ask("POST", "/api/v1/documents", {"path": str(path)})
        self.assertEqual(status, 201, body[:400])
        return json.loads(body)

    def assertDenied(self, status, body, expected) -> None:
        self.assertIn(status, expected, body[:400])
        self.assertNotIn(SECRET.encode("ascii"), body)

    def test_its_source_is_the_file_itself_naming_the_version_its_bytes_are(self) -> None:
        for path in (self.base / "plate.dxf", self.base / ".worktree" / "private.dxf"):
            with self.subTest(file=path.name):
                opened = self.opened(path)
                self.assertEqual([opened["kind"], opened["api"], opened["name"]],
                                 ["dxf", f"/api/v1/documents/dxf/{opened['id']}", path.stem])
                status, headers, body = self.ask("GET", f"{opened['api']}/source")
                self.assertEqual(status, 200)
                self.assertEqual(body, path.read_bytes())
                found = os.stat(path)
                self.assertEqual(headers["x-cad-version"], f"{found.st_mtime_ns}-{found.st_size}")
                self.assertTrue(headers.get("etag"), "its etag names the bytes, which a ranged read is joined by")
                self.assertNotIn("content-disposition", headers)

    def test_no_route_draws_it_on_the_server(self) -> None:
        api = self.opened(self.base / "plate.dxf")["api"]
        for method in ("GET", "POST"):
            status, _, body = self.ask(method, f"{api}/drawing")
            self.assertEqual(status, 404, body[:400])
            self.assertEqual(json.loads(body)["hint"], "a dxf's routes are source (the drawing's file, which its page draws)")
        status, _, body = self.ask("POST", f"{api}/source")
        self.assertEqual(status, 405, body[:400])

    def test_what_is_no_drawing_is_refused_saying_what(self) -> None:
        for ref in ("plate.dxf", "../plate.dxf"):
            status, _, body = self.ask("POST", "/api/v1/documents", {"path": ref})
            self.assertEqual(status, 400, body[:400])
            self.assertIn(b"absolute path", body)
        status, _, body = self.ask("POST", "/api/v1/documents", {"path": str(self.base / "passwd")})
        self.assertDenied(status, body, {400})
        self.assertIn(b".dxf", body)
        status, _, body = self.ask("POST", "/api/v1/documents", {"path": str(self.base / "absent.dxf")})
        self.assertEqual(status, 404, body[:400])
        status, _, body = self.ask("POST", "/api/v1/documents", {"path": str(self.base / "plate\x00.dxf")})
        self.assertDenied(status, body, {400})
        # A STEP is no drawing: its id under the drawing's kind is a 404 naming its own.
        step = str(self.base / "part.step")
        self.assertEqual(self.ask("GET", f"/api/v1/documents?path={quote(step, safe='')}")[0], 200)
        status, _, body = self.ask("GET", f"/api/v1/documents/dxf/{file_id(step)}/source")
        self.assertDenied(status, body, {404})
        self.assertEqual(json.loads(body)["error"], f"{file_id(step)} is a step")

    def test_the_engine_names_its_versions_as_it_changes_and_loads_no_reader_for_it(self) -> None:
        # The installation's own server: its page waits on the drawing's version as it waits on a kernel document's.
        code = r"""
import http.client, json, os, sys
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
        headers = {name.lower(): value for name, value in response.getheaders()}
        connection.close()
        return response.status, headers, data
    path = sys.argv[1]
    status, _, data = ask('/api/v1/documents', json.dumps({'path': path}).encode())
    assert status == 201, data
    opened = json.loads(data)
    status, headers, data = ask(opened['api'] + '/source')
    assert status == 200 and data == open(path, 'rb').read(), (status, data[:200])
    version = json.loads(ask('/api/v1/documents/' + opened['id'] + '/version?wait=0')[2])['version']
    assert headers['x-cad-version'] == version, (headers, version)
    with open(path, 'a') as handle:
        handle.write('\n')
    later = json.loads(ask('/api/v1/documents/' + opened['id'] + '/version?after=' + quote(version) + '&wait=5')[2])
    assert later['version'] != version, later
    assert ask(opened['api'] + '/drawing')[0] == 404
    loaded = sorted(name for name in sys.modules if name.split('.')[0] in ('OCP', 'build123d', 'ezdxf'))
    assert not loaded, loaded
finally:
    server.stop()
"""
        copy = self.base / "rewritten.dxf"
        copy.write_text(PLATE, encoding="ascii")
        done = subprocess.run([sys.executable, "-c", code, str(copy)], capture_output=True, text=True, timeout=180,
                              env={**os.environ, "PYTHONPATH": SRC})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
