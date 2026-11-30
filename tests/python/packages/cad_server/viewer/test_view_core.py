"""The page's view core as the server serves it (``cad_server.viewer.view_core``): cad-occt's module, by the name its
digest gives it, its page-side manifest and the texts that go with it; found again when the module is built again;
refused in one line where cad-occt holds none to serve."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad_occt  # noqa: E402
from cad_server.viewer import view_core  # noqa: E402
from cad_server.viewer.response import Captured, Response  # noqa: E402
from tests.python.support.view_core import TEXTS, modules_folder, served_from  # noqa: E402


def asked(name: str, *, immutable: bool = True, byte_range: str | None = None):
    handler = Captured()
    view_core.answer(Response(handler, byte_range=byte_range), name, immutable=immutable)
    return handler.status, handler.headers, handler.wfile.getvalue()


class ViewCore(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory(prefix="cad-view-core-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def serve(self, folder: Path) -> None:
        for patch in served_from(folder):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_page_s_manifest_names_cad_occt_s_module_by_its_digest_with_its_texts(self) -> None:
        module = b"\0asm\1\0\0\0 the module"
        self.serve(modules_folder(self.scratch / "modules", module))
        digest = hashlib.sha256(module).hexdigest()
        status, headers, body = asked("manifest.json")
        self.assertEqual((status, headers["cache-control"], headers["content-type"]),
                         (200, "no-store", "application/json; charset=utf-8"))
        # The bytes the viewer's own build writes for the same module (JSON.stringify's), which the page reads.
        self.assertEqual(body, json.dumps({"module": {"wasm": f"cad-occt.{digest[:16]}.wasm", "sha256": digest,
                                                      "bytes": len(module)}, "notice": "NOTICE.txt",
                                           "licences": ["LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"]},
                                          separators=(",", ":")).encode())
        status, headers, body = asked(f"cad-occt.{digest[:16]}.wasm")
        self.assertEqual((status, body), (200, module))
        self.assertEqual((headers["content-type"], headers["cache-control"]),
                         ("application/wasm", "public, max-age=31536000, immutable"))
        self.assertNotIn("content-encoding", headers)
        self.assertEqual(asked(f"cad-occt.{digest[:16]}.wasm", immutable=False)[1]["cache-control"], "no-store")
        for text in TEXTS:
            status, headers, body = asked(text)
            self.assertEqual((status, headers["content-type"], headers["cache-control"], body),
                             (200, "text/plain; charset=utf-8", "no-store", f"the text of {text}\n".encode()))
        # Its file's name, any other name, and a path out of the folder are none of the page's files.
        for name in ("cad-occt.wasm", "cad-occt.0123456789abcdef.wasm", "../manifest.json", "sub/NOTICE.txt", ""):
            status, _, body = asked(name)
            self.assertEqual(status, 404, name)
            self.assertIn(b"the view core's files are manifest.json", body)

    def test_a_range_is_the_part_of_the_file_it_asks_for(self) -> None:
        module = bytes(range(256)) * 64
        self.serve(modules_folder(self.scratch / "modules", module))
        name = f"cad-occt.{hashlib.sha256(module).hexdigest()[:16]}.wasm"
        status, headers, body = asked(name, byte_range="bytes=100-4195", immutable=False)
        self.assertEqual((status, headers["content-range"], body), (206, f"bytes 100-4195/{len(module)}", module[100:4196]))
        self.assertIn("etag", headers)

    def test_a_module_built_again_is_served_by_its_new_name(self) -> None:
        folder = modules_folder(self.scratch / "modules", b"\0asm first")
        self.serve(folder)
        first = json.loads(asked("manifest.json")[2])["module"]["wasm"]
        modules_folder(folder, b"\0asm built again")
        os.utime(folder / "cad-occt.wasm", ns=(1, 1))
        again = json.loads(asked("manifest.json")[2])["module"]
        self.assertNotEqual(again["wasm"], first)
        self.assertEqual(again["sha256"], hashlib.sha256(b"\0asm built again").hexdigest())
        self.assertEqual(asked(again["wasm"])[2], b"\0asm built again")
        self.assertEqual(asked(first)[0], 404)

    def test_no_module_refuses_every_request_in_cad_occt_s_one_line(self) -> None:
        line = "cad-occt's page module is not built in /tree: its scripts/core.sh builds it into dist/"
        with mock.patch.object(cad_occt, "modules", side_effect=cad_occt.Refused(line)), \
                mock.patch.object(view_core, "_held", None):
            for name in ("manifest.json", "cad-occt.0123456789abcdef.wasm", "NOTICE.txt"):
                status, headers, body = asked(name)
                self.assertEqual((status, headers["content-type"], body.decode()),
                                 (404, "text/plain; charset=utf-8", line), name)

    def test_a_module_without_its_texts_or_its_manifest_is_not_served(self) -> None:
        for broken, said in ((lambda folder: (folder / "NOTICE.txt").unlink(), "NOTICE.txt"),
                             (lambda folder: (folder / "manifest.json").write_text("{}", encoding="utf-8"), "manifest.json listing"),
                             (lambda folder: (folder / "cad-occt.wasm").write_bytes(b"\0asm other"), "that its manifest")):
            with self.subTest(said=said):
                folder = modules_folder(self.scratch / said.split()[0], b"\0asm the module")
                broken(folder)
                with served_from(folder)[0], served_from(folder)[1]:
                    status, _, body = asked("manifest.json")
                self.assertEqual(status, 404)
                self.assertIn(said, body.decode())
                self.assertIn("install cad again", body.decode())
                self.assertNotIn("\n", body.decode())


if __name__ == "__main__":
    unittest.main()
