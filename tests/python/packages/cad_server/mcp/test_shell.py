"""The CAD app as a host keeps it (``cad_server.mcp.ui``): the resource is the shell, addressed by the
engine's release and its build, and the app it loads is the engine's own (``GET /app``),
read through the call a card's host carries back (``cad_http``) as any viewer route is."""

from __future__ import annotations

import base64
import gzip
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad_server  # noqa: E402
from cad_server.mcp import ui  # noqa: E402
from cad_server.mcp.tunnel import ViewerTunnel  # noqa: E402


class ShellTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory(prefix="cad-shell-")
        self.addCleanup(scratch.cleanup)
        self.page = Path(scratch.name)
        (self.page / ui.SHELL).write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        (self.page / ui.APP).write_bytes(b"export const app = 1;\n")  # bytes: Windows writes no \r
        patched = mock.patch.dict(os.environ, {"CAD_MCP_APP_DIR": str(self.page)})
        patched.start()
        self.addCleanup(patched.stop)

    def test_the_resource_is_the_shell_named_by_the_engine_s_release(self) -> None:
        page = ui.AppPage(self.page)
        self.assertRegex(page.uri, r"^ui://cad/" + re.escape(cad_server.__version__) + r"/[0-9a-f]{16}/app\.html$")
        self.assertEqual(page.html(), "<!doctype html><title>CAD</title>")
        self.assertTrue(page.owns("ui://cad/0.0.1/0123456789abcdef/app.html"), "any build's shell reads as this one")

    def test_the_engine_serves_its_app_to_the_shell_through_the_card_s_call(self) -> None:
        answer = ViewerTunnel().serve(method="GET", url="http://cad.invalid/app", headers={}, body=b"")
        self.assertEqual(answer["status"], 200, answer)
        self.assertTrue(answer["headers"]["content-type"].startswith("text/javascript"))
        self.assertEqual(base64.b64decode(answer["body"]), b"export const app = 1;\n")
        # A new build is read again; none at all is said.
        (self.page / ui.APP).write_bytes(b"export const app = 2;\n")
        os.utime(self.page / ui.APP, ns=(1, 1))
        self.assertEqual(ui.app_code(), b"export const app = 2;\n")
        (self.page / ui.APP).unlink()
        missing = ViewerTunnel().serve(method="GET", url="http://cad.invalid/app", headers={}, body=b"")
        self.assertEqual(missing["status"], 404)


    def test_the_view_core_reaches_the_card_through_its_call_a_range_at_a_time(self) -> None:
        # The viewer's build, with its view core beside the page: a module longer than one reply carries.
        build = Path(self.page) / "viewer"
        (build / "cad-occt").mkdir(parents=True)
        (build / "index.html").write_text("<!doctype html>", encoding="utf-8")
        module = bytes(range(256)) * (5 * 1024 * 1024 // 256 + 3)  # repetitive: it compresses, as a module does
        (build / "cad-occt" / "cad-occt.wasm").write_bytes(module)
        (build / "cad-occt" / "manifest.json").write_bytes(b'{"wasm":"cad-occt.wasm"}')
        with mock.patch.dict(os.environ, {"CAD_VIEWER_DIST": str(build)}):
            tunnel = ViewerTunnel()
            manifest = tunnel.serve(method="GET", url="http://cad.invalid/cad-occt/manifest.json", headers={}, body=b"")
            self.assertEqual(manifest["status"], 200, manifest)
            self.assertEqual(base64.b64decode(manifest["body"]), b'{"wasm":"cad-occt.wasm"}')
            # The page asks for every GET a range at a time (its tunnel's 4 MiB), and puts the parts together.
            parts, offset, etag = [], 0, None
            while offset < len(module):
                last = min(len(module), offset + tunnel_max()) - 1
                part = tunnel.serve(method="GET", url="http://cad.invalid/cad-occt/cad-occt.wasm",
                                    headers={"Range": f"bytes={offset}-{last}"}, body=b"")
                self.assertEqual(part["status"], 206, part["headers"])
                self.assertEqual(part["headers"]["content-type"], "application/wasm")
                self.assertEqual(part["headers"]["content-range"], f"bytes {offset}-{last}/{len(module)}")
                etag = etag or part["headers"]["etag"]
                self.assertEqual(part["headers"]["etag"], etag, "every part of one file")
                body = base64.b64decode(part["body"])
                parts.append(gzip.decompress(body) if part.get("encoding") == "gzip" else body)
                self.assertEqual(part.get("encoding"), "gzip", "a module travels gzipped")
                self.assertLess(len(body), (last - offset + 1) // 2)
                offset = last + 1
            self.assertEqual(len(parts), 2)
            self.assertEqual(b"".join(parts), module)
            for name in ("missing.wasm", "../index.html", "sub/cad-occt.wasm", ".hidden"):
                refused = tunnel.serve(method="GET", url=f"http://cad.invalid/cad-occt/{name}", headers={}, body=b"")
                self.assertEqual(refused["status"], 404, name)
            self.assertEqual(tunnel.serve(method="POST", url="http://cad.invalid/cad-occt/cad-occt.wasm", headers={}, body=b"")["status"], 405)


def tunnel_max() -> int:
    from cad_server.mcp.tunnel import MAX_REPLY_BYTES

    return MAX_REPLY_BYTES


if __name__ == "__main__":
    unittest.main()
