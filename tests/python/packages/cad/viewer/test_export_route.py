"""What a page downloads of a document, through ``GET /api/documents/<id>/export`` (``cad._viewer.exporting``),
against a live server of this test's own: each format the bytes ``cad export`` writes of the file's version the page
holds -- made by the document's reader, else a process that reads the file once, and of an ``.xbf``'s ``xbf`` and a
STEP's ``step`` the file itself --, kept and read again (a range at a time through the CAD app's tunnel: ``test_server``'s ``TunnelExportTest``); asked with the viewer's header alone; and
a format the kind has not, a version the file is no longer in and a file its reader refuses each refused in the
answer every route gives.
"""

from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tests.python.packages.cad.viewer.test_derived_route import FIXTURES, Served


class ExportRouteTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.served = Served()
        self.addCleanup(self.served.close)

    def document(self, path: Path) -> tuple[str, str]:
        """The document of the file at ``path``, read by its path: its id and its file's version."""
        status, _headers, body = self.served.request("GET", f"/api/documents?path={quote(str(path))}", guard=False)
        self.assertEqual(status, 200, body[:300])
        found = json.loads(body)
        return found["id"], found["files"][0]["version"]

    def plate(self, name: str = "plate.xbf") -> Path:
        path = self.served.base / name
        shutil.copyfile(FIXTURES / "xbf9_plate.xbf", path)
        return path

    def export(self, ident: str, format: str, version: str, guard: bool = True):  # noqa: A002
        return self.served.request("GET", f"/api/documents/{ident}/export?format={quote(format)}&version={quote(version)}",
                                   guard=guard)

    def written(self, ident: str, format: str, version: str) -> bytes:  # noqa: A002
        status, headers, body = self.export(ident, format, version)
        self.assertEqual(status, 200, body[:300])
        self.assertEqual(headers["x-cad-version"], version)
        self.assertTrue(headers["content-disposition"].startswith("attachment; filename="), headers)
        return body

    def check_a_kernel_document(self) -> None:
        import cad._libcad

        path = self.plate()
        ident, version = self.document(path)
        with cad._libcad.open(path.read_bytes(), "xbf", path.stem) as document:
            expected = {format: document.export(named) for format, named in
                        (("step", "step"), ("stl", "stl"), ("threemf", "3mf"), ("glb", "glb"))}
        for format, data in expected.items():
            with self.subTest(format):
                self.assertEqual(self.written(ident, format, version), data, f"{format}: as cad export writes it")
        _status, headers, _body = self.export(ident, "stl", version)
        self.assertEqual(headers["content-disposition"], "attachment; filename=\"plate.stl\"; "
                                                         "filename*=UTF-8''plate.stl")
        # Each is sent as the media type of the type it is written as, and named by that type's suffix: the
        # registry's, the one table of them.
        sent = {format: self.export(ident, format, version)[1] for format in (*expected, "xbf")}
        self.assertEqual({format: headers["content-type"] for format, headers in sent.items()},
                         {"step": "model/step", "stl": "model/stl", "threemf": "model/3mf", "glb": "model/gltf-binary",
                          "xbf": "application/octet-stream"})
        self.assertEqual({format: headers["content-disposition"].split('"')[1] for format, headers in sent.items()},
                         {"step": "plate.step", "stl": "plate.stl", "threemf": "plate.3mf", "glb": "plate.glb",
                          "xbf": "plate.xbf"})
        # An .xbf's own: its file, as it is.
        self.assertEqual(self.written(ident, "xbf", version), path.read_bytes())
        kept = sorted(each.name for each in (self.served.cache / "documents" / ident / "exports").iterdir())
        self.assertEqual(kept, sorted(f"{format}-{version}{suffix}" for format, suffix in
                                      (("step", ".step"), ("stl", ".stl"), ("threemf", ".3mf"), ("glb", ".glb"))))

    def test_an_xbf_s_exports_are_its_reader_s_and_kept(self) -> None:
        from cad._engine import readers

        self.addCleanup(readers.stop_all, 5.0)
        with mock.patch.dict(os.environ, {"CAD_READER": "1"}):
            self.check_a_kernel_document()
            listed = [each for each in readers.listed() if each.get("path", "").endswith("plate.xbf")]
            self.assertTrue(listed, readers.listed())

    def test_an_xbf_s_exports_are_made_where_no_reader_can_be_had(self) -> None:
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            self.check_a_kernel_document()

    def test_a_kept_export_is_read_again_and_made_once(self) -> None:
        from cad._viewer import exporting

        path = self.plate()
        ident, version = self.document(path)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            whole = self.written(ident, "glb", version)
        with mock.patch.object(exporting, "_made", side_effect=AssertionError("made again")):
            self.assertEqual(self.written(ident, "glb", version), whole)

    def test_forgetting_the_file_drops_its_kept_exports_and_the_next_asking_writes_them_again(self) -> None:
        # `cad delete` forgets what the cache keeps by the file's id, its folder whole, the kept downloads with it.
        from cad._viewer import exporting, home

        path = self.plate()
        ident, version = self.document(path)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            whole = self.written(ident, "glb", version)
            kept = self.served.cache / "documents" / ident / "exports"
            self.assertTrue(kept.is_dir())
            before = path.read_bytes()
            self.served.app.library.opened(path)  # as the page that showed it said (`POST /api/home`'s `opened`)
            said = home.forget(self.served.app, path)
            self.assertEqual((said or {}).get("forgot"), "file", said)
            self.assertFalse(kept.exists(), "the kept downloads went with the file's folder")
            self.assertEqual(path.read_bytes(), before, "the file itself is untouched")
            made = []
            real = exporting._made
            with mock.patch.object(exporting, "_made", side_effect=lambda *a, **k: made.append(a) or real(*a, **k)):
                self.assertEqual(self.written(ident, "glb", version), whole)
            self.assertEqual(len(made), 1, "written again at the next asking")

    def test_a_step_s_xbf_is_libcad_s_and_its_step_its_file(self) -> None:
        import cad
        import cad._libcad

        with cad._libcad.open((FIXTURES / "xbf9_plate.xbf").read_bytes(), "xbf", "plate") as document:
            step = document.export("step")
        path = self.served.base / "plate.step"
        path.write_bytes(step)
        ident, version = self.document(path)
        with cad._libcad.open(step, "step", "plate") as document:
            expected = document.xbf(cad.__version__)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            self.assertEqual(self.written(ident, "xbf", version), expected,
                             "the .xbf cad export plate.step plate.xbf writes")
        self.assertEqual(self.written(ident, "step", version), step)
        # Its own file is sent as a STEP written of an .xbf is, by the registry's type: IANA's model/step.
        self.assertEqual({format: self.export(ident, format, version)[1]["content-type"] for format in ("step", "xbf")},
                         {"step": "model/step", "xbf": "application/octet-stream"})

    def test_a_mesh_file_is_exported_as_the_other_mesh_kinds(self) -> None:
        import cad._libcad

        with cad._libcad.open((FIXTURES / "xbf9_plate.xbf").read_bytes(), "xbf", "plate") as document:
            stl = document.export("stl")
        path = self.served.base / "plate.stl"
        path.write_bytes(stl)
        ident, version = self.document(path)
        for format, named in (("glb", "glb"), ("threemf", "3mf")):
            with self.subTest(format):
                self.assertEqual(self.written(ident, format, version),
                                 cad._libcad.convert(stl, "stl", named, name="plate.stl"))
        status, _headers, body = self.export(ident, "stl", version)
        self.assertEqual(status, 400, body[:300])
        self.assertEqual(set(json.loads(body)), {"error", "hint"})

    def test_an_export_is_refused_in_the_answer_every_route_gives(self) -> None:
        path = self.plate()
        ident, version = self.document(path)
        # The viewer's header, as a change asks it: a page of another site has nothing written.
        status, _headers, body = self.export(ident, "stl", version, guard=False)
        self.assertEqual(status, 403, body[:300])
        self.assertEqual(set(json.loads(body)), {"error", "hint"})
        for format in ("dxf", "", "../x"):
            status, _headers, body = self.export(ident, format, version)
            self.assertEqual(status, 400, (format, body[:300]))
        status, headers, body = self.served.request("POST", f"/api/documents/{ident}/export?format=stl&version={version}")
        self.assertEqual(status, 405, body[:300])
        self.assertEqual(headers["allow"], "GET, HEAD")
        # Of a version the file is no longer in, or none a file is ever in: a 409 naming the one it is in now.
        for asked in ("1-2-3-4", "../../../../x", version.replace("-", "/")):
            status, _headers, body = self.export(ident, "stl", asked)
            self.assertEqual(status, 409, (asked, body[:300]))
            said = json.loads(body)
            self.assertEqual((said["code"], said["version"]), ("moved", version))
        status, _headers, body = self.export(ident, "xbf", "1-2-3-4")
        self.assertEqual(status, 409, body[:300])
        self.assertFalse((self.served.cache / "documents" / ident / "exports").exists(), "nothing written")
        # A later version: its own export, and the earlier one's let go.
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            first = self.written(ident, "stl", version)
            os.utime(path, ns=(1, 2))
            later = self.document(path)[1]
            self.assertNotEqual(later, version)
            self.assertEqual(self.written(ident, "stl", later), first)
        kept = [each.name for each in (self.served.cache / "documents" / ident / "exports").iterdir()]
        self.assertEqual(kept, [f"stl-{later}.stl"])
        # A file its reader cannot read: a 422 in its words.
        old = self.served.base / "old.xbf"
        shutil.copyfile(FIXTURES / "xbf8_materials.xbf", old)
        ident, version = self.document(old)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            status, _headers, body = self.export(ident, "stl", version)
        self.assertEqual(status, 422, body[:300])
        said = json.loads(body)
        self.assertEqual(set(said), {"error", "hint"})
        self.assertIn("xbf", said["error"])


class NamedTest(unittest.TestCase):
    def test_a_download_s_name_reaches_its_header_as_no_more_than_a_name(self) -> None:
        from cad._viewer import exporting

        self.assertEqual(exporting.disposition("plate.stl"), "attachment; filename=\"plate.stl\"; "
                                                             "filename*=UTF-8''plate.stl")
        # A quote, a semicolon, a line's end and letters past ASCII: the quoted string holds none that ends it, and
        # the encoded name none that a header reads as anything but a name.
        hostile = 'a"; x=1\r\nSet-Cookie: y=2\\é部.step'
        said = exporting.disposition(hostile)
        quoted, _, encoded = said.partition("; filename*=UTF-8''")
        self.assertEqual(quoted, 'attachment; filename="a_; x=1__Set-Cookie: y=2___.step"')
        self.assertEqual(encoded, "a%22%3B%20x%3D1__Set-Cookie%3A%20y%3D2%5C%C3%A9%E9%83%A8.step")
        self.assertTrue(said.isascii() and said.isprintable(), said)
        self.assertEqual(quoted.count('"'), 2)
        self.assertNotRegex(encoded, r"[^A-Za-z0-9%._~-]")


if __name__ == "__main__":
    unittest.main()
