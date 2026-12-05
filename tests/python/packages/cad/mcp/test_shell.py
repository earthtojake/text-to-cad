"""The CAD app as a host keeps it (``cad._mcp.ui``): the resource is the shell, addressed by its
build alone, and the app it loads is the engine's own (``GET /app``),
read through the call a card's host carries back (``cad_http``) as any viewer route is."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad  # noqa: E402
from cad._mcp import ui  # noqa: E402
from cad._mcp.tunnel import ViewerTunnel  # noqa: E402
from tests.python.support.mcp_session import caller, router  # noqa: E402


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
        self.app = app = router(self.page / "state")
        self.tunnel = lambda: ViewerTunnel(lambda: app, caller(self.page / "state"))

    def test_the_resource_is_the_shell_named_by_its_build_alone(self) -> None:
        page = ui.AppPage(self.page)
        build = hashlib.sha256(b"<!doctype html><title>CAD</title>").hexdigest()[:16]
        self.assertEqual(page.uri, f"ui://cad/{build}/app.html")
        self.assertNotIn(cad.__version__, page.uri)
        self.assertEqual(page.html(), "<!doctype html><title>CAD</title>")
        self.assertTrue(page.owns("ui://cad/0123456789abcdef/app.html"), "any build's shell reads as this one")
        self.assertTrue(page.owns("ui://cad/0.12.0/0123456789abcdef/app.html"), "so does the earlier form, with a release")
        self.assertFalse(page.owns("ui://other/app.html"))

    def test_the_engine_serves_its_app_to_the_shell_through_the_card_s_call(self) -> None:
        answer = self.tunnel().serve(method="GET", url="http://cad.invalid/app", headers={}, body=b"")
        self.assertEqual(answer["status"], 200, answer)
        self.assertTrue(answer["headers"]["content-type"].startswith("text/javascript"))
        self.assertEqual(base64.b64decode(answer["body"]), b"export const app = 1;\n")
        # A new build is read again; none at all is said.
        (self.page / ui.APP).write_bytes(b"export const app = 2;\n")
        os.utime(self.page / ui.APP, ns=(1, 1))
        self.assertEqual(ui.app_code(), b"export const app = 2;\n")
        (self.page / ui.APP).unlink()
        missing = self.tunnel().serve(method="GET", url="http://cad.invalid/app", headers={}, body=b"")
        self.assertEqual(missing["status"], 404)


    def test_the_view_core_reaches_the_card_through_its_call_a_range_at_a_time(self) -> None:
        # The view core of the viewer's build (its ``libcad/``), its module longer than one reply carries.
        module = bytes(range(256)) * (5 * 1024 * 1024 // 256 + 3)  # repetitive: it compresses, as a module does
        build = Path(self.page) / "viewer"
        folder = build / "libcad"
        folder.mkdir(parents=True)
        (build / "index.html").write_text("<!doctype html>", encoding="utf-8")
        name = f"libcad.{hashlib.sha256(module).hexdigest()[:16]}.wasm"
        (folder / name).write_bytes(module)
        (folder / "manifest.json").write_text(json.dumps({"module": {"wasm": name, "sha256": hashlib.sha256(module).hexdigest(),
                                                                     "bytes": len(module)}}), encoding="utf-8")
        for text in ("NOTICE.txt", "LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"):
            (folder / text).write_text(f"{text}\n", encoding="utf-8")
        # The router's own files of the viewer's build, which it serves the web viewer's page and the card alike.
        self.app.dist_dir = os.path.abspath(build)
        tunnel = self.tunnel()
        manifest = tunnel.serve(method="GET", url="http://cad.invalid/libcad/manifest.json",
                                headers={"Range": f"bytes=0-{tunnel_max() - 1}"}, body=b"")
        self.assertEqual(manifest["status"], 200, manifest)
        self.assertEqual(json.loads(base64.b64decode(manifest["body"]))["module"],
                         {"wasm": name, "sha256": hashlib.sha256(module).hexdigest(), "bytes": len(module)})
        # The page asks for every GET a range at a time (its tunnel's 4 MiB), and puts the parts together.
        parts, offset, etag = [], 0, None
        while offset < len(module):
            last = min(len(module), offset + tunnel_max()) - 1
            part = tunnel.serve(method="GET", url=f"http://cad.invalid/libcad/{name}",
                                headers={"Range": f"bytes={offset}-{last}"}, body=b"")
            self.assertEqual(part["status"], 206, part["headers"])
            self.assertEqual(part["headers"]["content-type"], "application/wasm")
            self.assertEqual(part["headers"]["cache-control"], "public, max-age=31536000, immutable",
                             "named by its content, as the web viewer is sent it")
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
        for text in ("NOTICE.txt", "LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"):
            answer = tunnel.serve(method="GET", url=f"http://cad.invalid/libcad/{text}", headers={}, body=b"")
            self.assertEqual((answer["status"], base64.b64decode(answer["body"])),
                             (200, (folder / text).read_bytes()), text)
        for refused in ("libcad.wasm", "missing.wasm", "../index.html", "sub/libcad.wasm", ".hidden"):
            answer = tunnel.serve(method="GET", url=f"http://cad.invalid/libcad/{refused}", headers={}, body=b"")
            self.assertEqual(answer["status"], 404, refused)
        self.assertEqual(tunnel.serve(method="POST", url=f"http://cad.invalid/libcad/{name}", headers={}, body=b"")["status"], 405)

    def test_without_a_module_the_card_s_view_core_is_not_found(self) -> None:
        build = Path(self.page) / "bare"
        build.mkdir()
        (build / "index.html").write_text("<!doctype html>", encoding="utf-8")
        self.app.dist_dir = os.path.abspath(build)
        answer = self.tunnel().serve(method="GET", url="http://cad.invalid/libcad/manifest.json", headers={}, body=b"")
        self.assertEqual(answer["status"], 404)


def tunnel_max() -> int:
    from cad._mcp.tunnel import MAX_REPLY_BYTES

    return MAX_REPLY_BYTES


if __name__ == "__main__":
    unittest.main()
