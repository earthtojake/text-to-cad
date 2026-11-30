"""What the files route will send, and the gates every route keeps.

There is no served directory: a file is named by its absolute path, wherever it is
(``cad_server.viewer.backend``). What IS refused is a ref that is not an absolute path (400), and
anything that would leave as bytes without being a CAD file (404). Every denial
asserts BOTH the status and that the secret bytes are absent — a denial that 404s for the wrong
reason passes vacuously otherwise.

Probe files use ``.step``, never ``.txt``, where a test is about a path: ``is_served_cad_asset``
filters by EXTENSION, so a ``.txt`` probe 404s on the extension and proves nothing else.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from tests.python.support.kicad_reader import quote as kicad_quote

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app

SECRET = "TOP-SECRET-BYTES"


class AttackFixture:
    """``base/project`` behind a live server, and an engine folder no engine daemon is in: the
    engine's routes answer what they answer with none, and none is started."""

    def __init__(self):
        self.base = tempfile.mkdtemp()
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)
        self.engine = os.path.join(self.base, "engine")
        os.makedirs(self.engine)
        self._previous_engine = os.environ.get("CAD_ENGINE_DIR")
        os.environ["CAD_ENGINE_DIR"] = self.engine

        self.write("ok.step", "public step\n")
        self.write("ok.stl", "solid public\n")
        self.write("robot.urdf", '<robot name="r" xmlns:h="http://www.w3.org/1999/xhtml"><h:script>fetch("/api/v1/settings")</h:script></robot>')
        self.write("part.step.json", '{"kinematics":{}}')
        self.write("secrets.json", f'{{"token":"{SECRET}"}}')
        self.write(".env", f"TOKEN={SECRET}\n")
        self.write("id_rsa", SECRET)
        self.write("model.py", f"# {SECRET}\n")
        self.write("loose.js", f"// {SECRET}\n")
        self.write("part.anim.js", f"// {SECRET}\n")
        self.write(".dotfile.step", SECRET)
        self.write(".worktree/inside.step", "under a hidden folder\n")
        os.makedirs(os.path.join(self.root, "dir.step"))

        self.dist = os.path.join(self.base, "dist")
        os.makedirs(os.path.join(self.dist, "assets"))
        Path(self.dist, "index.html").write_text("<!doctype html><title>cad</title>", encoding="utf-8")
        Path(self.dist, "assets", "app.js").write_text("export const x = 1;\n", encoding="utf-8")

        self.app = create_cad_app(host="127.0.0.1", port=0, dist_dir=self.dist, start=self.root)
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.app.port = self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def write(self, rel: str, text: str) -> str:
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Bytes, not text mode: served bodies are asserted byte-exact, and
        # text mode would write \r\n on Windows.
        Path(path).write_bytes(text.encode("utf-8"))
        return path

    def path(self, rel: str) -> str:
        return os.path.join(self.root, rel)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        if self._previous_engine is None:
            os.environ.pop("CAD_ENGINE_DIR", None)
        else:
            os.environ["CAD_ENGINE_DIR"] = self._previous_engine
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, method, target, *, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
            headers = {"Host": f"127.0.0.1:{self.port}", **(headers or {})}
            for name, value in headers.items():
                conn.putheader(name, value)
            conn.endheaders(body)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def asset(self, file_param):
        return self.request("GET", f"/api/v1/local/files?path={quote(str(file_param), safe='')}")


class SecurityTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = AttackFixture()

    @classmethod
    def tearDownClass(cls):
        cls.fixture.close()

    def assertDenied(self, status, body, expected):
        self.assertIn(status, expected, body[:400])
        self.assertNotIn(SECRET.encode("ascii"), body)


class ControlCases(SecurityTestCase):
    """Without these, every denial below could be passing for the wrong reason."""

    def test_a_step_serves(self):
        status, headers, body = self.fixture.asset(self.fixture.path("ok.step"))
        self.assertEqual(status, 200)
        self.assertEqual(body, b"public step\n")
        self.assertEqual(headers["content-type"], "application/step")
        self.assertEqual(headers["cache-control"], "no-store")
        # The viewer serves bytes to render, never a save-as: no route attaches.
        self.assertNotIn("content-disposition", {k.lower() for k in headers})



class RawFilesAreNeverPages(SecurityTestCase):
    def test_a_project_file_opened_as_a_page_runs_nothing(self):
        # A robot description's XML can carry an XHTML <script>: opened straight in the browser, a
        # project's file is a sandboxed document with no script and an origin of its own.
        sandbox = ("nosniff", "default-src 'none'; sandbox")
        status, headers, _ = self.fixture.asset(self.fixture.path("robot.urdf"))
        self.assertEqual((status, headers["content-type"]), (200, "application/xml; charset=utf-8"))
        self.assertEqual((headers["x-content-type-options"], headers["content-security-policy"]), sandbox)
        # The viewer's own page is the app, never sandboxed: framed by its own origin alone.
        status, headers, _ = self.fixture.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual({name.lower(): value for name, value in headers.items()}["content-security-policy"],
                         "frame-ancestors 'self'")


class FilesByAbsolutePath(SecurityTestCase):
    def test_a_file_is_served_wherever_it_is_when_named_by_its_absolute_path(self):
        # A hidden FOLDER on the way is no reason to refuse a file that is named; dot segments
        # collapse before anything is read.
        status, _, body = self.fixture.asset(self.fixture.path(".worktree/inside.step"))
        self.assertEqual((status, body), (200, b"under a hidden folder\n"))
        status, _, body = self.fixture.asset(self.fixture.root + "/.worktree/../ok.step")
        self.assertEqual((status, body), (200, b"public step\n"))

    def test_a_ref_that_is_not_an_absolute_path_is_a_400(self):
        refs = ["ok.step", "../project/ok.step", "\\\\server\\share\\x.step", "//server/share/x.step" if os.name == "nt" else "C:\\x.step"]
        for ref in refs:
            with self.subTest(ref=ref):
                status, _, body = self.fixture.asset(ref)
                self.assertDenied(status, body, {400})
        for target in ("/api/v1/local/files", "/api/v1/local/files?path=", "/api/v1/local/files?v=1"):
            with self.subTest(target=target):
                self.assertEqual(self.fixture.request("GET", target)[0], 400)

    def test_a_null_byte_is_a_400_with_the_exact_message(self):
        status, _, body = self.fixture.request("GET", "/api/v1/local/files?path=%2Froot%2Fok.step%00.png")
        self.assertEqual(status, 400)
        self.assertEqual(body, b'{"error":"File path contains an invalid null byte","hint":"fix the request as the error says"}')

    def test_repeated_file_params_take_the_first(self):
        good = quote(self.fixture.path("ok.step"), safe="")
        bad = quote(self.fixture.path(".dotfile.step"), safe="")
        status, _, body = self.fixture.request("GET", f"/api/v1/local/files?path={good}&path={bad}")
        self.assertEqual((status, body), (200, b"public step\n"))
        status, _, body = self.fixture.request("GET", f"/api/v1/local/files?path=&v=1&path={bad}")
        self.assertDenied(status, body, {400})

    def test_an_enormous_path_does_not_500(self):
        # Absolute in this platform's spelling (a drive on Windows), so it reaches the file check.
        status, _, _ = self.fixture.asset(os.path.join(os.path.abspath(os.sep), "a" * 5000 + ".step"))
        self.assertEqual(status, 404)

    def test_crlf_in_a_filename_cannot_inject_a_header(self):
        name = "a\r\nX-Evil: 1.step"
        if os.name != "nt":
            # The benign sibling is incidental; on NTFS its ':' would silently
            # create an alternate data stream instead of this file.
            self.fixture.write(name.replace("\r\n", "_"), "x")
        status, headers, _ = self.fixture.asset(self.fixture.path(name))
        self.assertIn(status, {400, 404})
        self.assertNotIn("x-evil", {k.lower() for k in headers})


class OnlyCadBytesLeave(SecurityTestCase):
    def test_configs_secrets_scripts_and_hidden_files_are_never_streamed(self):
        for name in ("secrets.json", ".env", "id_rsa", "model.py", "loose.js", "part.anim.js", ".dotfile.step"):
            with self.subTest(name=name):
                status, _, body = self.fixture.asset(self.fixture.path(name))
                self.assertDenied(status, body, {404})
        # A system file, by its absolute path on this platform: not a CAD file, so never sent.
        system_file = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "win.ini") if os.name == "nt" else "/etc/passwd"
        status, _, _ = self.fixture.asset(system_file)
        self.assertEqual(status, 404)

    def test_a_404_names_the_path_and_why(self):
        # The page shows this sentence as the reason a model did not load (a robot's missing link
        # mesh, #611): a bare "Not found" named nothing to fix.
        missing = self.fixture.path("meshes/upper_arm.stl")
        status, _, body = self.fixture.asset(missing)
        self.assertEqual((status, json.loads(body)["error"]), (404, f"No file at {os.path.normpath(missing)}"))
        refused = self.fixture.path("meshes/upper_arm.dae")
        status, _, body = self.fixture.asset(refused)
        self.assertEqual(status, 404)
        self.assertTrue(json.loads(body)["error"].startswith(f"{refused} is not a file the viewer sends"), body)

    def test_a_directory_with_a_served_extension_is_404(self):
        status, _, body = self.fixture.asset(self.fixture.path("dir.step"))
        self.assertDenied(status, body, {404})

    def test_no_json_leaves_not_even_one_named_as_a_step_s(self):
        for name in ("part.step.json", "secrets.json"):
            with self.subTest(name=name):
                status, _, body = self.fixture.asset(self.fixture.path(name))
                self.assertDenied(status, body, {404})


class ABoardsModelsReadNothingOutsideItsFolders(SecurityTestCase):
    """A board's 3D models table (``GET .../kicad_pcb/<id>/models``) answers only STEPs inside the board's folder
    and KiCad's 3D library: a board naming any other file is told it is missing, gets no document id, and so no
    route serves that file. A STEP it does find is a document like any other, whose structure names its file."""

    def test_a_hostile_board_cannot_aim_the_table_outside(self):
        outside = os.path.join(self.fixture.base, "outside.step")
        Path(outside).write_text(SECRET, encoding="utf-8")
        link = self.fixture.path("models/link.step")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            pass
        # Each name is written as KiCad writes a string (a backslash and a quote escaped): the Windows path
        # and a share's backslashes, and the quotes, are read back as the names, on every platform.
        names = ["/etc/passwd", "../../outside.step", "${KIPRJMOD}/../outside.step", outside, "${KIPRJMOD}/models/link.step",
                 "${KIPRJMOD}/secrets.json", "${KIPRJMOD}/.env", 'C:\\Users\\x\\"evil".step', "\\\\server\\share\\x41.step"]
        board = self.fixture.write("hostile.kicad_pcb", "(kicad_pcb (version 20240108) (footprint \"x\" (at 0 0) "
                                   + " ".join(f"(model {kicad_quote(name)})" for name in names) + "))")
        opened = json.dumps({"path": board}).encode()
        status, _, body = self.fixture.request("POST", "/api/v1/documents", body=opened, headers={
            "x-cad-viewer": "1", "content-type": "application/json", "content-length": str(len(opened))})
        self.assertEqual(status, 201, body[:400])
        api = json.loads(body)["api"]
        status, _, body = self.fixture.request("GET", f"{api}/models")
        self.assertEqual(status, 200, body[:400])
        table = json.loads(body)["models"]
        self.assertEqual(sorted(table), sorted(names))
        for name, answer in table.items():
            self.assertIn("missing", answer, name)
            self.assertNotIn("document", answer, name)
        self.assertNotIn(SECRET.encode("ascii"), body)
        # The names are the board's own words, answered as keys; no answer carries a path the server found.
        # (As JSON writes the folder: a Windows path's backslashes are doubled there.)
        self.assertNotIn(json.dumps(self.fixture.base)[1:-1], json.dumps(list(table.values())))


class MalformedPercentEncoding(SecurityTestCase):
    def test_a_malformed_escape_does_not_take_the_server_down(self):
        status, _, _ = self.fixture.request("GET", "/api/v1/local/files?path=%zz")
        self.assertIn(status, {400, 404})
        status, _, _ = self.fixture.request("GET", "/api/v1/server")
        self.assertEqual(status, 200, "the server still answers afterwards")

    def test_the_routing_table(self):
        cases = [
            # (target, expected status, expected body fragment)
            # Below the root no page is served: its relative scripts would name a folder that is not there.
            ("/api/../etc/passwd", 404, b"Not found: the viewer's pages are"),
            ("/api/%2e%2e/etc/passwd", 404, b"Not found: the viewer's pages are"),
            ("/api/v1/%2e%2e/etc/passwd", 404, b'"error":"no route /api/etc/passwd"'),
            ("/__tess_cache/../escape.tess", 200, b"<!doctype html>"),
            ("/api", 404, b'"error":"no route /api"'),
            ("/api/v1/", 404, b'"error":"no route /api/v1/"'),
            ("/api/v1//server", 404, b'"error":"no route /api/v1//server"'),
            ("/API/v1/server", 404, b"Not found: the viewer's pages are"),
        ]
        for target, status, fragment in cases:
            with self.subTest(target=target):
                got_status, _, body = self.fixture.request("GET", target)
                self.assertEqual(got_status, status)
                self.assertIn(fragment, body)

    def test_a_backslash_routes_as_a_separator(self):
        ref = quote(self.fixture.path("ok.step"), safe="")
        status, _, body = self.fixture.request("GET", f"/api\\v1\\local\\files?path={ref}")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"public step\n")


class TheTwoGatesCoverTheDataRoutes(SecurityTestCase):
    def targets(self):
        ref = quote(self.fixture.path("ok.step"), safe="")
        return [
            f"/api/v1/documents?path={ref}",
            f"/api/v1/local/files?path={ref}",
            f"/api/v1/local/folder?path={quote(self.fixture.root, safe='')}",
            "/api/v1/projects",
            "/api/v1/documents",
            "/api/v1/look",
            "/app",
        ]

    def test_a_hostile_host_is_refused_on_every_data_route(self):
        for target in self.targets():
            with self.subTest(target=target):
                conn = http.client.HTTPConnection("127.0.0.1", self.fixture.port, timeout=10)
                try:
                    conn.request("GET", target, headers={"Host": "attacker.example"})
                    response = conn.getresponse()
                    body = response.read()
                finally:
                    conn.close()
                self.assertEqual(response.status, 403)
                self.assertIn(b"DNS-rebinding", body)

    def test_no_access_control_header_on_any_route_method_or_status(self):
        # Their absence is what keeps another site from reading any of it: a refused host, a guarded
        # POST and a preflight included.
        asked = [("GET", target, {}) for target in ["/", "/assets/app.js", "/assets/missing.js", "/api/v1/server", "/api/v1/nope",
                                                     "/api/v1/local/files?path=/etc/passwd", "/api/v1/local/files?path=relative.step",
                                                     *self.targets()]]
        asked += [("GET", "/api/v1/server", {"Host": "evil.example"}), ("POST", "/api/v1/documents", {}),
                  ("PUT", "/api/v1/settings", {}), ("OPTIONS", "/", {})]
        for method, target, headers in asked:
            with self.subTest(method=method, target=target, headers=headers):
                _, answered, _ = self.fixture.request(method, target, headers=headers)
                self.assertEqual([k for k in answered if k.lower().startswith("access-control-")], [])


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); each test still names its own engine folder.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
