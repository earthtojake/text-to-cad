"""The CAD app as a host keeps it (``cad._mcp.ui``): the resource is the shell, addressed by its
build alone, and the app it loads is the engine's own (``GET /app``),
read through the call a card's host carries back (``cad_http``) as any viewer route is."""

from __future__ import annotations

import base64
import hashlib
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


    def test_the_card_reaches_no_file_of_the_viewer_s_build_through_its_call(self) -> None:
        # The viewer's build is the web page's: the card reads its API and its own module (``/app``), never a file
        # beside the web page, whatever the build holds.
        build = Path(self.page) / "viewer"
        (build / "assets").mkdir(parents=True)
        (build / "index.html").write_text("<!doctype html>", encoding="utf-8")
        (build / "assets" / "app.js").write_text("export {};\n", encoding="utf-8")
        self.app.dist_dir = os.path.abspath(build)
        tunnel = self.tunnel()
        for path in ("/assets/app.js", "/index.html", "/libcad/manifest.json"):
            answer = tunnel.serve(method="GET", url=f"http://cad.invalid{path}", headers={}, body=b"")
            self.assertEqual(answer["status"], 404, path)


def tunnel_max() -> int:
    from cad._mcp.tunnel import MAX_REPLY_BYTES

    return MAX_REPLY_BYTES


if __name__ == "__main__":
    unittest.main()
