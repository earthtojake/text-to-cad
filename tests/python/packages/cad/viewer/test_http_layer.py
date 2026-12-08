"""Black-box HTTP against a real launched server.

Several of these are RAW SOCKET tests rather than urllib ones. That is not
fussiness: the contract pins the ABSENCE of headers (no ``Server``, no
``Access-Control-*``, no ``content-type`` on the bare responses) and the
framing of consecutive requests on one connection, and neither is visible to a
status-code assertion.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import cad
from cad._engine.ids import stamp
from cad._viewer.picker import FilePicker, PickerFailed
from cad._viewer import handler as handler_module
from cad._viewer import reveal
from cad._viewer.http_app import host_is_allowed, hostname_only
from tests.python.support.router import router


class ServerFixture:
    """A CadApp on an ephemeral loopback port, started in ``root`` (a folder of the fixture's own),
    torn down on exit."""

    def __init__(self, *, host="127.0.0.1", with_dist=True):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "models")
        os.makedirs(self.root)
        self.dist = ""
        if with_dist:
            self.dist = os.path.join(self.tmp.name, "dist")
            os.makedirs(os.path.join(self.dist, "assets"))
            Path(self.dist, "index.html").write_text("<!doctype html><title>cad</title>", encoding="utf-8")
            # Bytes, not text mode: the body is asserted byte-exact, and text
            # mode would write \r\n on Windows.
            Path(self.dist, "assets", "app.js").write_bytes(b"export const x = 1;\n")
            Path(self.dist, "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
            Path(self.dist, "weird.xyz").write_text("unknown extension", encoding="utf-8")
        self.app = router(host=host, dist_dir=self.dist, start=self.root)
        self.server = handler_module.serve(self.app, host, 0)
        self.port = self.server.server_address[1]
        self.app.port = self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    # --- clients -----------------------------------------------------------

    def request(self, method, path, *, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            payload = response.read()
            return response.status, dict(response.getheaders()), payload
        finally:
            conn.close()

    def raw(self, request_bytes, *, reads=1):
        """Send raw bytes on one connection and read ``reads`` responses."""
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        try:
            sock.sendall(request_bytes)
            chunks = []
            sock.settimeout(3)
            while True:
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    break
                if not chunk:
                    break
                chunks.append(chunk)
                if reads and b"".join(chunks).count(b"HTTP/1.") >= reads:
                    # Give the peer a beat to flush the rest of the last body.
                    sock.settimeout(0.3)
            return b"".join(chunks)
        finally:
            sock.close()


class HttpLayerTestCase(unittest.TestCase):
    with_dist = True
    bind_host = "127.0.0.1"

    @classmethod
    def setUpClass(cls):
        cls.fixture = ServerFixture(host=cls.bind_host, with_dist=cls.with_dist)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.close()


class HostGate(HttpLayerTestCase):
    def test_loopback_names_pass(self):
        for value in ("127.0.0.1:1", "localhost", "LOCALHOST", "[::1]:3245", "[::1]", " localhost "):
            with self.subTest(host=value):
                status, _, _ = self.fixture.request("GET", "/api/server", headers={"Host": value})
                self.assertEqual(status, 200)

    def test_non_local_name_is_refused_with_the_exact_message(self):
        status, headers, body = self.fixture.request(
            "GET", "/api/server", headers={"Host": "attacker.example"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(
            body.decode("utf-8"),
            '{"error":"Host header \'attacker.example\' is not a local name; '
            'refusing (DNS-rebinding defense)","hint":"open this page at 127.0.0.1 or localhost"}',
        )
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assertEqual(headers["cache-control"], "no-store")

    def test_the_view_core_is_a_file_of_the_page_its_module_named_by_its_content_sent_immutable(self):
        module = b"\x00asm\x01\x00\x00\x00"
        name = f"libcad.{hashlib.sha256(module).hexdigest()[:16]}.wasm"
        folder = Path(self.fixture.dist, "libcad")
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(module)
        (folder / "manifest.json").write_text(json.dumps({"module": {"wasm": name}}), encoding="utf-8")
        (folder / "NOTICE.txt").write_text("Open CASCADE Technology\n", encoding="utf-8")
        status, headers, body = self.fixture.request("GET", f"/libcad/{name}")
        self.assertEqual((status, body), (200, module))
        self.assertEqual(headers["content-type"], "application/wasm")
        self.assertEqual(headers["cache-control"], "public, max-age=31536000, immutable")
        self.assertNotIn("content-encoding", headers)
        status, headers, body = self.fixture.request("GET", "/libcad/manifest.json")
        self.assertEqual((status, json.loads(body)["module"]["wasm"]), (200, name))
        for path in ("/libcad/manifest.json", "/libcad/NOTICE.txt", "/assets/app.js"):
            _, plain, _ = self.fixture.request("GET", path)
            self.assertEqual(plain["cache-control"], "no-store", path)
        # HEAD: the headers alone.
        status, headers, body = self.fixture.request("HEAD", f"/libcad/{name}")
        self.assertEqual((status, headers["content-length"], body), (200, str(len(module)), b""))
        # A module the build does not hold is a 404, never the page.
        status, _, _ = self.fixture.request("GET", "/libcad/libcad.0123456789abcdef.wasm")
        self.assertEqual(status, 404)

    def test_the_sanitised_name_is_interpolated_not_the_raw_header(self):
        _, _, body = self.fixture.request("GET", "/api/server", headers={"Host": "EVIL.example:8443"})
        self.assertIn(b"'evil.example'", body)

    def test_the_gate_covers_every_route(self):
        for path in ("/", "/assets/app.js", "/app", "/api/documents", "/api/look/environment", "/api/nope", "/api/v1/server"):
            with self.subTest(path=path):
                status, _, _ = self.fixture.request("GET", path, headers={"Host": "attacker.example"})
                self.assertEqual(status, 403)

    def test_head_is_gated_too(self):
        status, _, _ = self.fixture.request("HEAD", "/api/server", headers={"Host": "attacker.example"})
        self.assertEqual(status, 403)

    def test_unit_cases(self):
        self.assertEqual(hostname_only("[::1]:3245"), "::1")
        self.assertEqual(hostname_only("127.0.0.1:80:80"), "127.0.0.1:80")
        self.assertEqual(hostname_only("127.0.0.1:abc"), "127.0.0.1:abc")
        self.assertEqual(hostname_only("localhost:"), "localhost:")
        self.assertEqual(hostname_only("[bad"), "[bad")
        self.assertTrue(host_is_allowed("", "127.0.0.1"))
        self.assertFalse(host_is_allowed("::1", "127.0.0.1"))
        self.assertFalse(host_is_allowed("127.0.0.1.evil.example", "127.0.0.1"))
        self.assertFalse(host_is_allowed("0.0.0.0", "127.0.0.1"))
        # Port is never compared.
        self.assertTrue(host_is_allowed("localhost:12345", "127.0.0.1"))


class NonLoopbackBindDisablesTheGate(unittest.TestCase):
    def test_binding_a_non_loopback_host_allows_everything(self):
        # Not launched: hostIsAllowed's first branch is a pure function and
        # binding 0.0.0.0 in a test would expose a port to the network.
        self.assertTrue(host_is_allowed("attacker.example", "0.0.0.0"))
        self.assertTrue(host_is_allowed("anything", "192.168.1.5"))
        self.assertTrue(host_is_allowed("anything", "::"))



class LoopbackBindKeepsTheGate(unittest.TestCase):
    def test_any_loopback_address_bound_keeps_the_gate_and_is_reached_by_its_own_address(self):
        # All of 127/8 is loopback: a viewer bound to 127.0.0.2 is as open to a name rebound to it as one on
        # 127.0.0.1, and its page is reached at its own address.
        self.assertFalse(host_is_allowed("attacker.example", "127.0.0.2"))
        self.assertFalse(host_is_allowed("attacker.example:8000", "[::1]"))
        self.assertTrue(host_is_allowed("127.0.0.2:8000", "127.0.0.2"))
        self.assertTrue(host_is_allowed("localhost:8000", "127.0.0.2"))
        self.assertTrue(host_is_allowed("[::1]:8000", "::1"))
        self.assertFalse(host_is_allowed("127.0.0.2.evil.example", "127.0.0.2"))

def _ipv6_loopback():
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except (OSError, AttributeError):
        return False
    return True


@unittest.skipUnless(_ipv6_loopback(), "no IPv6 loopback here")
class AnIPv6LoopbackBind(unittest.TestCase):
    def test_it_is_served_on_ipv6_bare_or_in_brackets_and_keeps_the_gate(self):
        # A bound host has no port after it: ``::1``'s last group is not one, and its bind is loopback's.
        for bound in ("::1", "[::1]"):
            with self.subTest(bound=bound):
                server = handler_module.serve(router(host=bound), bound, 0)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    self.assertEqual((server.address_family, server.server_address[0]), (socket.AF_INET6, "::1"))
                    for host, status in (("[::1]:3245", 200), ("localhost", 200), ("attacker.example", 403)):
                        conn = http.client.HTTPConnection("::1", server.server_address[1], timeout=10)
                        try:
                            conn.request("GET", "/api/server", headers={"Host": host})
                            response = conn.getresponse()
                            response.read()
                            self.assertEqual(response.status, status, host)
                        finally:
                            conn.close()
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)


class BindAsksNoReverseDns(unittest.TestCase):
    def test_the_bind_never_names_the_host_by_reverse_dns(self):
        # http.server's own bind calls socket.getfqdn, which waits 35 s on a Mac
        # whose resolver does not answer: every launch's URL line waited on it.
        with mock.patch("socket.getfqdn", side_effect=AssertionError("a reverse DNS lookup at bind")):
            server = handler_module.CadHTTPServer(("127.0.0.1", 0), handler_module.make_handler_class(None), None)
        server.server_close()


class PostGuard(HttpLayerTestCase):
    def test_missing_header_is_refused_with_the_exact_message(self):
        status, _, body = self.fixture.request("POST", "/api/home")
        self.assertEqual(status, 403)
        self.assertEqual(
            body.decode("utf-8"),
            '{"error":"missing x-cad-viewer header (cross-site POST blocked)",'
            '"hint":"send \'x-cad-viewer: 1\'"}',
        )

    def test_every_method_that_changes_something_is_guarded(self):
        for method, path in (("PUT", "/api/settings"), ("PATCH", "/api/home"),
                             ("DELETE", "/api/projects/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab")):
            with self.subTest(method=method):
                status, _, body = self.fixture.request(method, path)
                self.assertEqual(status, 403)
                self.assertIn(f"cross-site {method} blocked", json.loads(body)["error"])

    def test_an_empty_value_is_falsy_and_refused(self):
        status, _, _ = self.fixture.request("POST", "/api/home", headers={"x-cad-viewer": ""})
        self.assertEqual(status, 403)

    def test_the_gate_runs_before_dispatch_so_unknown_routes_are_covered(self):
        status, _, _ = self.fixture.request("POST", "/anything/at/all")
        self.assertEqual(status, 403)

    def test_host_gate_wins_over_the_header_gate(self):
        status, _, body = self.fixture.request(
            "POST", "/api/home", headers={"Host": "attacker.example", "x-cad-viewer": "1"}
        )
        self.assertEqual(status, 403)
        self.assertIn(b"DNS-rebinding", body)

    def test_reads_are_unaffected(self):
        status, _, _ = self.fixture.request("GET", "/api/server")
        self.assertEqual(status, 200)


class ServerInfo(HttpLayerTestCase):
    def test_payload(self):
        status, headers, body = self.fixture.request("GET", "/api/server")
        self.assertEqual(status, 200)
        info = json.loads(body)
        self.assertIn("identityToken", info)
        self.assertIn(info["platform"], ("darwin", "win32", "linux"))
        # No folder of this computer: a page names a file by its absolute path, never from a folder of the server's.
        self.assertNotIn("start", info)
        self.assertNotIn("home", info)
        capabilities = info["capabilities"]
        self.assertIsInstance(capabilities["pick"], bool)
        # One chooser of a file or a folder (a Mac's), where the computer has a chooser: Import is then one button.
        self.assertEqual(capabilities["pickAny"], capabilities["pick"] and sys.platform == "darwin")
        # Whether it has a file manager Reveal can open: the page offers Reveal only where it does.
        self.assertEqual(capabilities["reveal"], reveal.available())
        # The release the engine runs: a page that reconnects to another reloads into it.
        self.assertEqual(info["release"], cad.__version__)
        self.assertEqual(list(info), ["instance", "identityToken", "release", "update", "notices", "platform",
                                      "capabilities"])
        self.assertEqual(list(capabilities), ["pick", "pickAny", "reveal", "link", "activity", "account", "projects",
                                              "openIn"])
        # A computer's documents are its files, in its projects, each opened in an app of its own.
        self.assertEqual((capabilities["account"], capabilities["projects"], capabilities["openIn"]), (False, True, True))
        self.assertEqual(headers["cache-control"], "no-store")
        # This start of the engine: a page that sees another one reloads. One per process, so it is
        # the same at every ask.
        self.assertRegex(info["instance"], r"^[0-9a-f]{16}$")
        self.assertEqual(json.loads(self.fixture.request("GET", "/api/server")[2])["instance"], info["instance"])
        # And what a page of an earlier release reads at its own address: the same three facts, no more.
        status, _, body = self.fixture.request("GET", "/api/v1/server")
        self.assertEqual((status, json.loads(body)), (200, {key: info[key] for key in ("release", "instance", "identityToken")}))

    def test_json_is_compact_and_not_ascii_escaped(self):
        _, _, body = self.fixture.request("GET", "/api/server")
        self.assertNotIn(b", ", body)
        self.assertNotIn(b'": ', body)

    @unittest.skipIf(os.name == "nt", "Windows refuses to delete a process's working folder")
    def test_a_viewer_started_in_a_deleted_folder_resolves_links_from_home(self):
        gone = tempfile.mkdtemp()
        held = os.getcwd()
        os.chdir(gone)
        try:
            os.rmdir(gone)
            app = router()
        finally:
            os.chdir(held)
        self.assertEqual(app.start, os.path.expanduser("~").replace(os.sep, "/"))

    def test_the_file_param_the_client_sends_is_ignored(self):
        status, _, _ = self.fixture.request("GET", "/api/server?file=/anything.step")
        self.assertEqual(status, 200)


class OneWritePerSmallAnswer(HttpLayerTestCase):
    def test_a_small_answer_is_its_headers_and_body_in_one_write_and_a_large_one_streams(self):
        # Two writes would leave the body behind the headers until the client acknowledged them: about 40 ms an
        # answer on a kept connection, where the client delays its acknowledgement.
        import socketserver

        writes = []
        real = socketserver._SocketWriter.write

        def counted(writer, data):
            writes.append(bytes(data))
            return real(writer, data)

        with mock.patch.object(socketserver._SocketWriter, "write", counted):
            status, _, body = self.fixture.request("GET", "/api/server")
        self.assertEqual(status, 200)
        self.assertEqual(len(writes), 1, [len(each) for each in writes])
        self.assertTrue(writes[0].startswith(b"HTTP/1.1 200") and writes[0].endswith(body))

        from cad._viewer.response import STREAM_CHUNK_BYTES, Response

        class Handler:  # what a socket's handler writes, by call
            def __init__(self):
                self.calls = []
                self.wfile = self

            def send_response_only(self, status, message=None):
                self.calls.append(("status", status))

            def send_header(self, name, value):
                pass

            def date_time_string(self):
                return "now"

            def end_headers(self):
                self.calls.append(("headers",))

            def end_headers_with(self, body):
                self.calls.append(("headers and body", len(body)))

            def write(self, data):
                self.calls.append(("body", len(data)))

        small, large = Handler(), Handler()
        Response(small).send_bytes(200, b"x" * STREAM_CHUNK_BYTES)
        Response(large).send_bytes(200, b"x" * (STREAM_CHUNK_BYTES + 1))
        self.assertEqual(small.calls, [("status", 200), ("headers and body", STREAM_CHUNK_BYTES)])
        self.assertEqual(large.calls, [("status", 200), ("headers",), ("body", STREAM_CHUNK_BYTES + 1)])
        head = Handler()
        Response(head, head_only=True).send_json(200, {"a": 1})
        self.assertEqual(head.calls, [("status", 200), ("headers",)], "a HEAD sends no body")


class Pick(HttpLayerTestCase):
    """The home's Import: the desktop's chooser, held for the page (and never opened by a test)."""

    def pick(self, payload=None, **behaviour):
        with mock.patch.object(FilePicker, "choose", **behaviour) as choose:
            status, _, body = self.fixture.request("POST", "/api/local/pick", headers={"x-cad-viewer": "1"},
                                                   body=None if payload is None else json.dumps(payload).encode())
        self.asked = choose.call_args
        return status, json.loads(body)

    def test_a_folder_is_chosen_where_the_page_says_and_anything_else_says_why(self):
        folder = os.path.join(self.fixture.root, "arm")
        os.makedirs(folder)
        self.assertEqual(self.pick({"folder": True, "start": self.fixture.root}, return_value=folder),
                         (200, {"path": folder.replace(os.sep, "/")}))
        self.assertEqual(self.asked, mock.call(folder=True, start=self.fixture.root, either=False))
        # A folder gone since the page named it: the chooser starts where it would.
        self.pick({"folder": True, "start": os.path.join(self.fixture.root, "gone")}, return_value=None)
        self.assertEqual(self.asked, mock.call(folder=True, start=None, either=False))
        part = os.path.join(self.fixture.root, "part.step")
        Path(part).write_bytes(b"x")
        status, answer = self.pick({"folder": True}, return_value=part)
        self.assertEqual((status, answer["error"]), (400, f"{part} is not a folder"))
        for payload in ({"folder": "yes"}, {"folder": True, "start": "relative"}, {"file": True}, []):
            with self.subTest(payload=payload):
                self.assertEqual(self.pick(payload, return_value=None)[0], 400)
        status, answer = self.pick({"folder": True}, side_effect=PickerFailed("no chooser here"))
        self.assertEqual((status, answer["hint"]), (500, "open it with `cad viewer <folder>` instead"))

    def test_each_desktops_chooser_is_asked_for_a_folder_where_it_starts(self):
        from cad._viewer import picker

        start = os.path.join(self.fixture.root, "it's ok; $(no)")
        found = {"zenity": "/usr/bin/zenity", "kdialog": None, "powershell.exe": "C:/ps.exe", "pwsh.exe": None}
        with mock.patch.object(picker.executables, "find", side_effect=found.get), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            with mock.patch.object(picker.sys, "platform", "darwin"):
                argv, _, structured = picker._command(True, start)
                self.assertEqual((argv[-2:], structured), (["folder", start], True))
                self.assertEqual(picker._command()[0][-2:], ["file", ""])
            with mock.patch.object(picker.sys, "platform", "linux"):
                argv, _, structured = picker._command(True, start)
                self.assertEqual((argv[1:], structured), (["--file-selection", "--title=Import folder", "--directory",
                                                           f"--filename={os.path.join(start, '')}"], False))
                found.update(zenity=None, kdialog="/usr/bin/kdialog")
                self.assertEqual(picker._command(True, start)[0][1:], ["--title", "Import folder", "--getexistingdirectory", start])
            with mock.patch.object(picker.sys, "platform", "win32"):
                script = picker._command(True, start)[0][-1]
                # The folder rides as base64: no character of it is PowerShell's to read.
                self.assertNotIn(start, script)
                self.assertIn(base64.b64encode(start.encode("utf-8")).decode("ascii"), script)
                self.assertIn("FolderBrowserDialog", script)

    def test_a_cad_file_is_its_path_and_anything_else_says_why(self):
        chosen = os.path.join(self.fixture.root, "part.step")
        self.assertEqual(self.pick(return_value=chosen), (200, {"path": chosen.replace(os.sep, "/")}))
        self.assertEqual(self.pick(return_value=None), (200, {"cancelled": True}))
        status, answer = self.pick(return_value=os.path.join(self.fixture.root, "notes.txt"))
        self.assertEqual(status, 400)
        self.assertIn("notes.txt is not one", answer["error"])
        status, answer = self.pick(side_effect=PickerFailed("no chooser here"))
        self.assertEqual((status, answer["error"]), (500, "no chooser here"))
        self.assertEqual(self.fixture.request("POST", "/api/local/pick")[0], 403, "a page from another site cannot open it")

    def test_one_chooser_of_either_answers_a_folder_or_a_cad_file_and_says_which_where_the_desktop_has_one(self):
        folder = os.path.join(self.fixture.root, "gearbox")
        os.makedirs(folder)
        part = os.path.join(self.fixture.root, "gear.step")
        Path(part).write_bytes(b"x")
        with mock.patch("cad._viewer.picker.takes_either", return_value=True):
            self.assertEqual(self.pick({"any": True}, return_value=folder), (200, {"path": folder.replace(os.sep, "/"), "folder": True}))
            self.assertEqual(self.asked, mock.call(folder=False, start=None, either=True))
            self.assertEqual(self.pick({"any": True}, return_value=part), (200, {"path": part.replace(os.sep, "/"), "folder": False}))
            self.assertEqual(self.pick({"any": True}, return_value=None), (200, {"cancelled": True}))
            # A file is checked as the file chooser's answer is: a kind CAD opens.
            status, answer = self.pick({"any": True}, return_value=os.path.join(self.fixture.root, "notes.txt"))
            self.assertEqual((status, answer["hint"]), (400, "choose a CAD file, or a folder"))
            self.assertIn("notes.txt is not one", answer["error"])
            status, answer = self.pick({"any": True}, side_effect=PickerFailed("no chooser here"))
            self.assertEqual((status, answer["hint"]), (500, "open it with `cad viewer <file>` or `cad viewer <folder>` instead"))
            # Either, or a folder: never both; and a flag is a flag.
            for payload in ({"any": True, "folder": True}, {"any": "yes"}, {"any": 1}):
                with self.subTest(payload=payload):
                    self.assertEqual(self.pick(payload, return_value=part)[0], 400)
            # The other two forms are as they were.
            self.assertEqual(self.pick({}, return_value=part), (200, {"path": part.replace(os.sep, "/")}))
            self.assertEqual(self.pick({"folder": True, "any": False}, return_value=folder), (200, {"path": folder.replace(os.sep, "/")}))
            self.assertEqual(self.asked, mock.call(folder=True, start=None, either=False))
        # Where the desktop's choosers take one or the other (Windows', Linux's), there is no chooser of either: said,
        # and none is opened.
        with mock.patch("cad._viewer.picker.takes_either", return_value=False):
            status, answer = self.pick({"any": True}, return_value=part)
            self.assertEqual((status, answer["error"]), (400, "This computer's chooser takes a file or a folder, not either in one."))
            self.assertIsNone(self.asked)

    def test_only_a_macs_chooser_takes_either_and_the_others_refuse_to_be_asked(self):
        from cad._viewer import picker

        found = {"zenity": "/usr/bin/zenity", "kdialog": None, "powershell.exe": "C:/ps.exe", "pwsh.exe": None}
        with mock.patch.object(picker.executables, "find", side_effect=found.get), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            with mock.patch.object(picker.sys, "platform", "darwin"):
                self.assertTrue(picker.takes_either())
                argv, _, structured = picker._command(either=True)
                self.assertEqual((argv[-2:], structured), (["either", ""], True))
                # One open panel that takes a file or a folder, titled Import.
                self.assertIn("mode === 'either' ? 'Import'", argv[-3])
                self.assertIn("panel.canChooseDirectories = mode !== 'file';", argv[-3])
                self.assertIn("panel.canChooseFiles = mode !== 'folder';", argv[-3])
            for platform in ("linux", "win32"):
                with self.subTest(platform=platform), mock.patch.object(picker.sys, "platform", platform):
                    self.assertFalse(picker.takes_either())
                    with self.assertRaises(PickerFailed):
                        picker._command(either=True)

    def test_a_second_open_while_one_is_up_says_so(self):
        opened, release, answers = threading.Event(), threading.Event(), []

        def run(argv, **_):
            opened.set()
            release.wait(10)
            return subprocess.CompletedProcess(argv, 1, b"", b"")  # the person cancelled

        with mock.patch("cad._viewer.picker._command", return_value=(["chooser"], {}, False)), \
                mock.patch("cad._viewer.picker.subprocess.run", side_effect=run):
            first = threading.Thread(target=lambda: answers.append(
                self.fixture.request("POST", "/api/local/pick", headers={"x-cad-viewer": "1"})[0]))
            first.start()
            self.assertTrue(opened.wait(10))
            second = self.fixture.request("POST", "/api/local/pick", headers={"x-cad-viewer": "1"})
            release.set()
            first.join(10)
        self.assertEqual((second[0], json.loads(second[2])["error"]), (500, "A file chooser is already open."))
        self.assertEqual(answers, [200])


class StaticDistAndSpa(HttpLayerTestCase):
    def test_root_serves_index_html(self):
        status, headers, body = self.fixture.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
        self.assertIn(b"<!doctype html>", body)

    def test_unknown_path_falls_back_to_the_spa_at_the_root_only(self):
        status, _, body = self.fixture.request("GET", "/some-page")
        self.assertEqual(status, 200)
        self.assertIn(b"<!doctype html>", body)
        # Below the root the page's relative scripts (./assets/) name a folder that is not there: a blank page.
        # It is a 404 that says so instead, but at a document's page, /p/<id>.
        for path in ("/Users/someone/models", "/documents/model/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab",
                     "/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab/extra", "/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab/",
                     "/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab/", "/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab/extra",
                     "/p/", "/p/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"):
            with self.subTest(path=path):
                status, headers, body = self.fixture.request("GET", path)
                self.assertEqual((status, headers["content-type"]), (404, "text/plain; charset=utf-8"))
                self.assertEqual(body, b"Not found: the viewer's pages are / and /p/<document id>")

    def test_a_documents_page_is_the_page_at_p_id_its_relative_assets_read_from_the_root(self):
        _, _, index = self.fixture.request("GET", "/")
        for method in ("GET", "HEAD"):
            with self.subTest(method=method):
                status, headers, body = self.fixture.request(method, "/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab")
                self.assertEqual((status, headers["content-type"]), (200, "text/html; charset=utf-8"))
                self.assertEqual(headers["content-security-policy"], "frame-ancestors 'self'")
                self.assertEqual(headers["cache-control"], "no-store")
                # A folder deep, the page's ./assets/ would be /p/assets/: its head's base makes them the root's.
                self.assertEqual(body, b"" if method == "HEAD" else index.replace(
                    b"<!doctype html>", b'<!doctype html><base href="/">', 1))
        # In a build's page, the base is the first thing in its head, before any URL it names.
        built = b'<!doctype html><html><HEAD lang="en"><script src="./assets/index.js"></script></HEAD></html>'
        index_html = os.path.join(self.fixture.dist, "index.html")
        with open(index_html, "rb") as kept:
            original = kept.read()
        try:
            Path(index_html).write_bytes(built)
            body = self.fixture.request("GET", "/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab")[2]
        finally:
            Path(index_html).write_bytes(original)
        self.assertEqual(body, built.replace(b'<HEAD lang="en">', b'<HEAD lang="en"><base href="/">'))

    def test_a_documents_page_of_a_release_before_p_id_is_sent_on_to_it_with_its_query(self):
        """A tab left open across an update reloads at the page's earlier address, ``/<id>``, and a link kept from an
        earlier release opens it: each is sent on to ``/p/<id>``, its query (the page's link) kept, and the browser
        keeps its fragment. Never kept by the browser: a later release may answer there otherwise."""
        ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        for query, location in (("", f"/p/{ident}"), ("?token=1.mac&debug=1", f"/p/{ident}?token=1.mac&debug=1")):
            with self.subTest(query=query):
                status, headers, body = self.fixture.request("GET", f"/{ident}{query}")
                self.assertEqual((status, headers["location"], headers["cache-control"], body),
                                 (302, location, "no-store", b""))
        # A path of one segment that is no document's id is the home, as before.
        self.assertEqual(self.fixture.request("GET", f"/{ident.upper()}")[0], 200)

    def test_existing_asset_is_served_with_its_type(self):
        status, headers, body = self.fixture.request("GET", "/assets/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/javascript; charset=utf-8")
        self.assertEqual(body, b"export const x = 1;\n")

    def test_a_missing_hashed_asset_is_404_not_html(self):
        # If this fell back to index.html the browser's module loader would
        # report a syntax error instead of a status anyone can read.
        status, headers, body = self.fixture.request("GET", "/assets/missing.js")
        self.assertEqual(status, 404)
        self.assertEqual(headers["content-type"], "text/plain; charset=utf-8")
        self.assertEqual(body, b"Not found")

    def test_fonts_and_their_notices_are_typed(self):
        from cad._viewer.content_types import content_type_for_static_asset
        self.assertEqual(content_type_for_static_asset("assets/fonts/a.woff2"), "font/woff2")
        self.assertEqual(content_type_for_static_asset("assets/fonts/a.ttf"), "font/ttf")
        self.assertEqual(content_type_for_static_asset("assets/licenses/NOTICE.txt"), "text/plain; charset=utf-8")

    def test_unknown_extension_gets_no_content_type_at_all(self):
        status, headers, _ = self.fixture.request("GET", "/weird.xyz")
        self.assertEqual(status, 200)
        self.assertNotIn("content-type", {k.lower() for k in headers})

    def test_malformed_percent_escape_is_400_with_no_content_type(self):
        status, headers, body = self.fixture.request("GET", "/assets/%zz.js")
        self.assertEqual(status, 400)
        self.assertEqual(body, b"Bad request")
        self.assertNotIn("content-type", {k.lower() for k in headers})

    def test_overlong_utf8_and_lone_surrogate_also_400(self):
        for target in ("/assets/%C0%AF.js", "/assets/%ED%A0%80.js"):
            with self.subTest(target=target):
                status, _, _ = self.fixture.request("GET", target)
                self.assertEqual(status, 400)

    def test_encoded_traversal_out_of_dist_is_403_with_no_content_type(self):
        status, headers, body = self.fixture.request("GET", "/assets/%2e%2e%2f%2e%2e%2fetc%2fpasswd")
        self.assertEqual(status, 403)
        self.assertEqual(body, b"Forbidden")
        self.assertNotIn("content-type", {k.lower() for k in headers})

    def test_unknown_api_route_is_404_json_never_the_spa(self):
        for path in ("/api/v1/nope", "/api/v1/documents", "/api/v2/server", "/api/doc/x", "/api", "/api/nope",
                     "/api/documents/x/y/z/w"):
            with self.subTest(path=path):
                status, headers, body = self.fixture.request("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                answer = json.loads(body)
                self.assertEqual(set(answer), {"error", "hint"})
        self.assertEqual(json.loads(self.fixture.request("GET", "/api/v1/nope")[2]),
                         {"error": "no route /api/v1/nope",
                          "hint": "the viewer's routes are /api/documents, /api/derived, /api/events, /api/home, "
                                  "/api/projects, /api/server, /api/settings, /api/local and /api/look/environment"})

    def test_every_route_the_404_names_is_answered(self):
        # The hint and the routes stay one list: each it names is a route (PATCH, which no route takes, is a 405
        # naming its methods, never "no route"); /api/local by one of its routes.
        from cad._viewer.http_app import API_ROUTES

        for route in API_ROUTES:
            probe = route + "/reveal" if route == "/api/local" else route
            with self.subTest(route=route):
                status, headers, body = self.fixture.request("PATCH", probe, headers={"x-cad-viewer": "1"})
                self.assertEqual(status, 405, body)
                self.assertNotIn("PATCH", {name.lower(): value for name, value in headers.items()}["allow"])

    def test_a_null_byte_in_the_path_does_not_500(self):
        status, _, body = self.fixture.request("GET", "/index.html%00.js")
        self.assertEqual(status, 200)
        self.assertIn(b"<!doctype html>", body)

    def test_authority_form_targets_route_on_the_path_only(self):
        raw = self.fixture.raw(
            b"GET //evil.example/api/server HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        )
        self.assertIn(b"200 OK", raw.split(b"\r\n")[0])
        self.assertIn(b'"instance":', raw)


class NoDistConfigured(unittest.TestCase):
    def test_every_page_path_is_404_when_no_client_is_built(self):
        fixture = ServerFixture(with_dist=False)
        try:
            status, _, body = fixture.request("GET", "/")
            self.assertEqual(status, 404)
            # A `cad viewer` link leads here: the page says what is missing, and how to get it.
            self.assertEqual(body, b"The viewer client is not built; build apps/web or install the cad wheel")
            status, _, _ = fixture.request("GET", "/api/server")
            self.assertEqual(status, 200)
        finally:
            fixture.close()


class Streaming(unittest.TestCase):
    def test_atomic_replacement_before_open_uses_the_open_file_length(self):
        from cad._viewer.response import Response
        from cad._mcp.tunnel import ViewerTunnel
        from cad._viewer.http_app import Caller
        import base64

        fixture = ServerFixture()
        original = Response.stream_file
        model = Path(fixture.root, "part.stl")
        model.write_bytes(b"original contents")
        ident = json.loads(fixture.request("GET", f"/api/documents?path={quote(str(model), safe='')}")[2])["id"]
        url = f"/api/documents/{ident}/file?name=part.stl"
        try:
            for payload in (b"small", b"larger replacement" * 8):
                for via_tunnel in (False, True):
                    with self.subTest(length=len(payload), tunnel=via_tunnel):
                        model.write_bytes(b"original contents")
                        served = threading.Event()

                        def replace(response, path, stat_result, *args, **options):
                            pending = Path(path).with_suffix(".pending")
                            pending.write_bytes(payload)
                            os.replace(pending, path)
                            try:
                                return original(response, path, stat_result, *args, **options)
                            finally:
                                served.set()

                        with mock.patch.object(Response, "stream_file", replace):
                            if via_tunnel:
                                reply = ViewerTunnel(lambda: fixture.app, Caller(analytics=fixture.app.analytics, start=fixture.app.start)).serve(method="GET", url=url, headers={}, body=b"")
                                status, headers, body = reply["status"], reply["headers"], base64.b64decode(reply["body"])
                            else:
                                conn = http.client.HTTPConnection("127.0.0.1", fixture.port, timeout=1)
                                try:
                                    conn.request("GET", url)
                                    reply = conn.getresponse()
                                    status, headers, body = reply.status, dict(reply.getheaders()), reply.read()
                                finally:
                                    conn.close()
                                # The body can arrive before the server's thread closes the file it streamed, and
                                # the next subtest replaces that file, which Windows refuses while a handle holds it.
                                self.assertTrue(served.wait(5), "the server finished streaming the file")
                        self.assertEqual((status, int(headers["content-length"]), body), (200, len(payload), payload))
        finally:
            fixture.close()

    def test_atomic_replacement_after_headers_keeps_the_open_inode_and_etag(self):
        from cad._viewer.response import Response
        from cad._mcp.tunnel import ViewerTunnel
        from cad._viewer.http_app import Caller
        import base64

        fixture = ServerFixture()
        model = Path(fixture.root, "part.stl")
        payload = b"original contents"
        model.write_bytes(payload)
        with open(model, "rb") as handle:  # as the server takes it (on Windows a path's change time can be another)
            stat = os.fstat(handle.fileno())
        ident = json.loads(fixture.request("GET", f"/api/documents?path={quote(str(model), safe='')}")[2])["id"]
        original = Response._begin

        def replace(response, status, headers):
            original(response, status, headers)
            pending = model.with_suffix(".pending")
            pending.write_bytes(b"replacement contents")
            try:
                os.replace(pending, model)
            except PermissionError:
                # Windows refuses to replace a file a handle holds open (cadgen's own
                # atomic_replace waits that out); the open stream keeps the original
                # bytes on either platform, which is what this pins.
                if os.name != "nt":
                    raise

        try:
            with mock.patch.object(Response, "_begin", replace):
                reply = ViewerTunnel(lambda: fixture.app, Caller(analytics=fixture.app.analytics, start=fixture.app.start)).serve(method="GET", url=f"/api/documents/{ident}/file?name=part.stl", headers={"range": "bytes=1-4"}, body=b"")
                status, headers, body = reply["status"], reply["headers"], base64.b64decode(reply["body"])
            self.assertEqual((status, body), (206, payload[1:5]))
            self.assertEqual(headers["etag"], f'"{stamp(stat)}"')
        finally:
            fixture.close()

    def test_on_windows_the_file_is_let_go_while_the_page_takes_each_part_and_one_renamed_over_ends_the_body(self):
        # On Windows a rename over a file any process holds open is refused (os.replace: MoveFileEx without POSIX
        # semantics), so a page taking a file slowly -- a download paused -- would hold a build's write onto it
        # past the wait its writer gives. There each part is read and the file let go before the page takes it, and
        # a build's write between two parts ends the body short: never one body of two files. Elsewhere the one
        # open file is read to its end, whatever is renamed over its name.
        from cad._viewer import response as response_module
        from cad._viewer.response import Captured, Response

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name, "part.xbf")
        original = os.urandom(3 * response_module.STREAM_CHUNK_BYTES + 5)
        opened = []

        def tracked(*args, **options):
            opened.append(open(*args, **options))
            return opened[-1]

        for windows in (True, False):
            with self.subTest(windows=windows):
                path.write_bytes(original)
                opened.clear()
                held = []

                class Page(io.BytesIO):
                    def write(self, data):
                        held.append(any(not handle.closed for handle in opened))
                        if len(held) == 2:  # a build's write onto the file, as the page takes its second part
                            Path(folder.name, "staged").write_bytes(b"rebuilt")
                            try:
                                os.replace(Path(folder.name, "staged"), path)
                            except PermissionError:
                                if os.name != "nt" or not held[-1]:
                                    raise  # refused on Windows alone, and only while the file is held
                        return super().write(data)

                page = Captured()
                page.wfile = Page()
                with mock.patch.object(response_module, "WINDOWS", windows, create=True), \
                        mock.patch.object(response_module, "open", tracked, create=True):
                    Response(page).stream_file(str(path), os.stat(path))
                self.assertEqual(int(page.headers["content-length"]), len(original))
                if windows:
                    self.assertEqual(held, [False, False])
                    self.assertEqual(page.wfile.getvalue(), original[:2 * response_module.STREAM_CHUNK_BYTES])
                    self.assertTrue(page.close_connection, "cut short, so the body cannot pass for whole")
                else:
                    self.assertEqual(held, [True] * 4)
                    self.assertEqual(page.wfile.getvalue(), original)
                    self.assertFalse(page.close_connection)
                self.assertTrue(all(handle.closed for handle in opened))

    def test_a_large_file_streams_with_an_accurate_content_length(self):
        fixture = ServerFixture()
        try:
            payload = os.urandom(3 * 1024 * 1024)
            Path(fixture.dist, "assets", "big.bin").write_bytes(payload)
            status, headers, body = fixture.request("GET", "/assets/big.bin")
            self.assertEqual(status, 200)
            self.assertEqual(int(headers["content-length"]), len(payload))
            self.assertEqual(body, payload)
        finally:
            fixture.close()

    def test_head_returns_the_same_headers_and_no_body(self):
        fixture = ServerFixture()
        try:
            _, get_headers, get_body = fixture.request("GET", "/assets/app.js")
            status, head_headers, head_body = fixture.request("HEAD", "/assets/app.js")
            self.assertEqual(status, 200)
            self.assertEqual(head_body, b"")
            self.assertEqual(head_headers["content-length"], get_headers["content-length"])
            self.assertEqual(head_headers["content-type"], get_headers["content-type"])
            self.assertNotEqual(get_body, b"")
        finally:
            fixture.close()


class MethodHandling(HttpLayerTestCase):
    def test_unsupported_methods_answer_405_rather_than_hanging(self):
        # The one deliberate behaviour change in the port: the Node server
        # dropped handle()'s false return and these stalled until Node's 300s
        # requestTimeout. A method no route takes is refused before any route runs.
        for method in ("OPTIONS", "TRACE"):
            with self.subTest(method=method):
                status, headers, body = self.fixture.request(method, "/api/server")
                self.assertEqual(status, 405)
                self.assertEqual(body, b"")
                self.assertEqual(headers["content-length"], "0")
                self.assertNotIn("content-type", {k.lower() for k in headers})

    def test_a_route_asked_with_another_method_answers_405_naming_its_own(self):
        for method, path, allowed in (("GET", "/api/local/pick", "POST"), ("GET", "/api/local/reveal", "POST"),
                                      ("POST", "/api/server", "GET, HEAD"), ("PUT", "/api/server", "GET, HEAD"),
                                      ("POST", "/api/v1/server", "GET, HEAD"),
                                      ("DELETE", "/api/settings", "GET, PUT, HEAD"),
                                      ("PUT", "/api/home", "GET, POST, HEAD"),
                                      ("POST", "/app", "GET, HEAD")):
            with self.subTest(method=method, path=path):
                status, headers, body = self.fixture.request(method, path, headers={"x-cad-viewer": "1"})
                self.assertEqual(status, 405)
                self.assertEqual(headers["allow"], allowed)
                self.assertEqual(json.loads(body), {"error": f"{method} is not allowed on {path}",
                                                    "hint": "use " + " or ".join(allowed.removesuffix(", HEAD").split(", "))})

    def test_unknown_post_route_is_json_404(self):
        for path in ("/api/export", "/nope"):
            with self.subTest(path=path):
                status, headers, body = self.fixture.request("POST", path, headers={"x-cad-viewer": "1"})
                self.assertEqual(status, 404)
                self.assertEqual(json.loads(body)["error"], f"no route {path}" if path == "/api/export" else "no route POST /nope")
                self.assertNotIn("allow", headers)
                self.assertIn("application/json", headers["content-type"])


class HeaderContract(HttpLayerTestCase):
    """Raw-socket assertions about headers that are ABSENT."""

    def _raw_headers(self, request_line_and_headers):
        raw = self.fixture.raw(request_line_and_headers)
        head = raw.split(b"\r\n\r\n", 1)[0]
        lines = head.split(b"\r\n")
        status = lines[0]
        names = {line.split(b":", 1)[0].strip().lower() for line in lines[1:] if b":" in line}
        return status, names, head

    def test_no_server_header_anywhere(self):
        for target in (b"/", b"/api/server", b"/assets/missing.js", b"/api/nope", b"/nope"):
            with self.subTest(target=target):
                _, names, head = self._raw_headers(
                    b"GET " + target + b" HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
                )
                self.assertNotIn(b"server", names, head)

    def test_date_is_present_everywhere(self):
        for target in (b"/", b"/api/server", b"/api/nope"):
            with self.subTest(target=target):
                _, names, head = self._raw_headers(
                    b"GET " + target + b" HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
                )
                self.assertIn(b"date", names, head)

    def test_no_route_ever_emits_text_html_except_the_spa(self):
        # BaseHTTPRequestHandler's default send_error emits a 361-byte
        # text/html body with a header set that appears nowhere else.
        probes = [
            b"GET /api/nope HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            b"GET /assets/missing.js HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            b"OPTIONS / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            b"BOGUS / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            b"GET / HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n",
            b"\r\n\r\n",
        ]
        for request_bytes in probes:
            with self.subTest(request=request_bytes[:40]):
                raw = self.fixture.raw(request_bytes)
                self.assertNotIn(b"text/html", raw.lower(), raw[:400])
                self.assertNotIn(b"<!DOCTYPE HTML", raw)

    def test_an_http_0_9_request_still_gets_a_framed_response(self):
        # The stdlib suppresses the status line entirely for HTTP/0.9, so a
        # bare "GET /" would otherwise come back as a naked body. This request
        # legitimately reaches the SPA, so text/html is the right answer here.
        raw = self.fixture.raw(b"GET /\r\n\r\n")
        self.assertTrue(raw.startswith(b"HTTP/1."), raw[:120])
        self.assertIn(b"content-type: text/html; charset=utf-8", raw)

    def test_an_unknown_method_answers_405_with_a_bare_header_set(self):
        status, names, head = self._raw_headers(b"BOGUS / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        self.assertIn(b"405", status)
        self.assertEqual(names, {b"date", b"allow", b"content-length"}, head)

    def test_a_bad_http_version_answers_bare_and_closes(self):
        status, names, head = self._raw_headers(b"GET / HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n")
        self.assertIn(b"HTTP/1.", status)
        self.assertEqual(names, {b"date", b"content-length"}, head)


class KeepAlive(HttpLayerTestCase):
    """The highest-risk framing detail in the port.

    A POST answered without its body read (one to a route that is not there)
    leaves the body unread.
    Node discards them harmlessly; an HTTP/1.1 handler that leaves
    content-length bytes in the buffer mis-parses the NEXT request on that
    connection. It never shows up in single-request tests — only as intermittent
    garbage under the client's parallel component fetches.
    """

    def test_an_undrained_post_body_does_not_desync_the_next_request(self):
        raw = self.fixture.raw(
            b"POST /api/nope?file=/x.step HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nx-cad-viewer: 1\r\nContent-Length: 5\r\n\r\nHELLO"
            b"GET /api/server HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            reads=2,
        )
        self.assertNotIn(b"Unsupported method", raw)
        self.assertNotIn(b"HELLOGET", raw)
        self.assertEqual(raw.count(b"HTTP/1.1 "), 2, raw[:600])
        self.assertIn(b'"instance":', raw)

    def test_a_head_does_not_ship_a_body_and_desync_the_next_request(self):
        raw = self.fixture.raw(
            b"HEAD /assets/app.js HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
            b"GET /api/server HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            reads=2,
        )
        self.assertNotIn(b"export const x", raw)
        self.assertEqual(raw.count(b"HTTP/1.1 "), 2, raw[:600])
        self.assertIn(b'"instance":', raw)

    def test_two_plain_gets_share_one_connection(self):
        raw = self.fixture.raw(
            b"GET /api/server HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
            b"GET /assets/app.js HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            reads=2,
        )
        self.assertEqual(raw.count(b"HTTP/1.1 "), 2, raw[:400])
        self.assertIn(b"export const x = 1;", raw)


class RequestBodies(HttpLayerTestCase):
    def test_a_body_cap_precedes_the_body_read_and_closes_the_connection(self):
        from cad._viewer.http_app import _LIBRARY_BODY_LIMIT

        for method, path, limit in (("PUT", "/api/settings", 4096),
                                    ("POST", "/api/home", _LIBRARY_BODY_LIMIT)):
            with self.subTest(path=path):
                raw = self.fixture.raw(
                    f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                    f"x-cad-viewer: 1\r\nContent-Length: {limit + 1}\r\n\r\n".encode()
                )
                self.assertIn(b"413", raw.split(b"\r\n")[0])
                self.assertIn(b"connection: close", raw.lower())

    def test_a_refused_body_is_read_before_the_close_so_its_answer_arrives(self):
        # A socket closed with bytes unread is reset, and the reset takes the 413 with it: on
        # Windows even for a small body, anywhere for one the client is still writing.
        body = b"x" * (1 << 20)
        sock = socket.create_connection(("127.0.0.1", self.fixture.port), timeout=10)
        received = b""
        try:
            sock.sendall(b"POST /api/local/reveal HTTP/1.1\r\nHost: 127.0.0.1\r\nx-cad-viewer: 1\r\n"
                         + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            while chunk := sock.recv(65536):
                received += chunk
        finally:
            sock.close()
        self.assertTrue(received.startswith(b"HTTP/1.1 413"), received[:200])

    def test_a_chunked_body_is_refused_deliberately(self):
        # The stdlib decodes no chunked framing at all: a body it cannot frame is
        # refused before any route reads a mangled one.
        raw = self.fixture.raw(
            b"POST /api/home HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nx-cad-viewer: 1\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nHELLO\r\n0\r\n\r\n"
        )
        self.assertIn(b"400", raw.split(b"\r\n")[0])
        self.assertIn(b"chunked", raw)

    def test_an_over_cap_content_length_is_answered_before_the_close(self):
        # Node's req.destroy() races the 400 and the client usually never sees
        # it. Answer first, then close.
        oversize = handler_module.MAX_REQUEST_BODY_BYTES + 1
        raw = self.fixture.raw(
            b"POST /api/home HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"x-cad-viewer: 1\r\nContent-Length: " + str(oversize).encode() + b"\r\n\r\n"
        )
        self.assertIn(b"400", raw.split(b"\r\n")[0])
        self.assertIn(b"request body too large", raw)


if __name__ == "__main__":
    unittest.main()
