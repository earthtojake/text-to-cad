"""A document read and its files sent under ``/api``, for every kind, against a live server of this test's own over an
engine's server of its own (``cad._viewer.document_files``, ``http_app.CadApp.read_document``).

``GET /api/documents/<id>`` and ``GET /api/documents?path=`` answer one shape for every type: its id, kind, name, the
version of its files together and each file by name, size and version (its own first), a robot's facts and what
this computer knows of it. ``GET /api/documents/<id>/file?name=`` sends one listed file with its
version in ``x-cad-version`` and an ``etag`` naming its bytes; a name the listing does not hold is a 404 and its bytes
are never sent. Nothing else answers at ``/api/v1`` but the hand-over to an earlier release's open page.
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

from tests.python.support.kicad_board import write_board
from tests.python.support.kicad_schematic import write_schematic

from cad._viewer import handler as handler_module
from tests.python.support.router import router
from cad._documents import of as document_type
from cad._engine.ids import stamp

SECRET = b"TOP-SECRET-BYTES"
URDF = """<?xml version="1.0"?>
<robot name="arm">
  <link name="base"><visual><geometry><box size="0.4 0.4 0.1"/></geometry></visual></link>
  <link name="head"><visual><geometry><mesh filename="meshes/head.stl"/></geometry></visual></link>
  <joint name="nod" type="revolute"><parent link="base"/><child link="head"/><axis xyz="0 1 0"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""
STL = b"solid head\nendsolid head\n"


def glb(folder: Path, name: str, document: dict) -> Path:
    """A GLB of only its JSON chunk, naming its buffers and images as ``document`` says."""
    text = json.dumps(document).encode("utf-8")
    text += b" " * (-len(text) % 4)
    path = folder / name
    path.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (20 + len(text)).to_bytes(4, "little")
                     + len(text).to_bytes(4, "little") + b"JSON" + text)
    return path


class Server:
    """A server of this test's own over ``base``: its own engine folder, state and cache."""

    def __init__(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp()))
        self._saved = {name: os.environ.get(name) for name in ("CAD_RUNTIME_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_RUNTIME_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = str(self.base / folder)
        self.root = self.base / "project"
        self.root.mkdir()
        self.app = router(start=str(self.root))
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, method: str, target: str, body: bytes | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            headers = {"Host": f"127.0.0.1:{self.port}"}
            if body is not None:
                headers.update({"x-cad-viewer": "1", "content-type": "application/json"})
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read()
        finally:
            connection.close()

    def json(self, target: str) -> dict:
        status, _headers, body = self.request("GET", target)
        assert status == 200, (target, status, body[:400])
        return json.loads(body)

    def read(self, path: Path) -> dict:
        """The document at ``path`` read by its path, then by its id: the same answer."""
        by_path = self.json(f"/api/documents?path={quote(str(path))}")
        assert self.json(f"/api/documents/{by_path['id']}") == by_path
        return by_path

    def file(self, ident: str, name: str):
        return self.request("GET", f"/api/documents/{ident}/file?name={quote(name)}")


class DocumentRoutesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.server = Server()
        self.addCleanup(self.server.close)
        self.root = self.server.root

    def assert_sends(self, read: dict, path_of) -> None:
        """Every listed file is sent by its name, its bytes and its version as listed."""
        for entry in read["files"]:
            status, headers, body = self.server.file(read["id"], entry["name"])
            self.assertEqual((status, body), (200, Path(path_of(entry["name"])).read_bytes()), entry["name"])
            self.assertEqual((headers["x-cad-version"], len(body)), (entry["version"], entry["size"]))
            self.assertEqual(headers["x-content-type-options"], "nosniff")
            self.assertTrue(headers["etag"].startswith('"'))


class AFileDocument(DocumentRoutesTestCase):
    def test_each_single_file_kind_is_one_file_its_version_its_state(self) -> None:
        for name, kind, data in (("part.xbf", "xbf", b"XBF"), ("part.step", "step", b"ISO-10303-21;"),
                                 ("plan.dxf", "dxf", b"0\nEOF\n"), ("head.stl", "stl", STL),
                                 ("print.3mf", "3mf", b"PK\x03\x04")):
            with self.subTest(kind=kind):
                path = self.root / name
                path.write_bytes(data)
                read = self.server.read(path)
                found = os.stat(path)
                self.assertEqual({key: read[key] for key in ("kind", "name")}, {"kind": kind, "name": name})
                self.assertEqual(read["files"], [{"name": name, "size": len(data),
                                                  "version": stamp(found)}])
                # And what its type says a page may ask of it: its pieces, of its file's version, and its exports.
                type_ = document_type(kind)
                asked = {key for key, said in (("artifacts", type_.pieces_made()), ("exports", type_.exports()))
                         if said}
                self.assertEqual(set(read), {"id", "kind", "name", "version", "files", "local", *asked})
                if "artifacts" in asked:
                    self.assertEqual(read["artifacts"], {"kinds": list(type_.pieces_made()),
                                                         "version": stamp(found)})
                self.assertEqual(read["local"], {"path": path.as_posix(), "project": None})
                self.assert_sends(read, lambda listed: self.root / listed)

    def test_a_files_version_is_one_token_whichever_way_its_state_is_asked(self) -> None:
        """By its name and from a handle open on it (the served file's), by every reader the product has: one token for
        one file left alone, on every system. A file whose change time is not its creation time any more (written
        again, its time set) is the one Windows would name two ways if the token held a change time there."""
        from cad._state.folder import file_version
        from cad._viewer.document_files import file_stamp

        path = self.root / "part.step"
        path.write_bytes(b"ISO-10303-21;")
        with open(path, "r+b") as handle:
            handle.seek(0, os.SEEK_END)
            handle.write(b"\n")
        os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        read = self.server.read(path)
        with open(path, "rb") as handle:
            opened = stamp(os.fstat(handle.fileno()))
        status, headers, _body = self.server.file(read["id"], "part.step")
        self.assertEqual(status, 200)
        tokens = {"os.stat": stamp(os.stat(path)), "Path.stat": stamp(path.stat()), "os.fstat": opened,
                  "state.file_version": file_version(path), "document_files.file_stamp": file_stamp(str(path)),
                  "the read's version": read["files"][0]["version"], "its x-cad-version": headers["x-cad-version"],
                  "its etag": headers["etag"].strip('"')}
        self.assertEqual(len(set(tokens.values())), 1, tokens)

    def test_the_version_moves_with_the_file_and_a_gone_file_is_a_404_naming_it(self) -> None:
        path = self.root / "part.step"
        path.write_bytes(b"ISO-10303-21;")
        before = self.server.read(path)
        path.write_bytes(b"ISO-10303-21; changed")
        after = self.server.json(f"/api/documents/{before['id']}")
        self.assertNotEqual(after["version"], before["version"])
        path.unlink()
        status, _headers, body = self.server.request("GET", f"/api/documents/{before['id']}")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["path"], path.as_posix())
        self.assertEqual(self.server.file(before["id"], "part.step")[0], 404)

    def test_a_glb_lists_its_buffers_and_images_beside_it_and_nothing_out_of_its_folder(self) -> None:
        (self.root / "textures").mkdir()
        (self.root / "hand.bin").write_bytes(b"\x00" * 8)
        (self.root / "textures" / "skin.png").write_bytes(b"\x89PNG")
        secret = self.server.base / "secret.bin"
        secret.write_bytes(SECRET)
        (self.root / "notes.txt").write_bytes(SECRET)
        path = glb(self.root, "hand.glb", {"asset": {"version": "2.0"},
                                           "buffers": [{"uri": "hand.bin"}, {"uri": "../secret.bin"}],
                                           "images": [{"uri": "textures/skin.png"}, {"uri": "notes.txt"}]})
        read = self.server.read(path)
        self.assertEqual([entry["name"] for entry in read["files"]], ["hand.glb", "hand.bin", "textures/skin.png"])
        self.assert_sends(read, lambda listed: self.root / listed)
        for name in ("../secret.bin", "notes.txt", "secret.bin", str(secret)):
            status, _headers, body = self.server.file(read["id"], name)
            self.assertEqual(status, 404, name)
            self.assertNotIn(SECRET, body)

    def test_a_glbs_side_file_linked_out_of_its_folder_is_neither_listed_nor_sent(self) -> None:
        outside = self.server.base / "outside"
        (outside / "deep").mkdir(parents=True)
        (outside / "secret.png").write_bytes(SECRET)
        (outside / "deep" / "secret.bin").write_bytes(SECRET)
        (self.root / "own.png").write_bytes(b"\x89PNG")
        try:
            os.symlink(outside / "secret.png", self.root / "tex.png")
            os.symlink(outside / "deep", self.root / "linked", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this account cannot make a symbolic link here")
        path = glb(self.root, "hand.glb", {"asset": {"version": "2.0"}, "buffers": [{"uri": "linked/secret.bin"}],
                                           "images": [{"uri": "tex.png"}, {"uri": "own.png"}]})
        read = self.server.read(path)
        self.assertEqual([entry["name"] for entry in read["files"]], ["hand.glb", "own.png"])
        for name in ("tex.png", "linked/secret.bin"):
            status, _headers, body = self.server.file(read["id"], name)
            self.assertEqual(status, 404, name)
            self.assertNotIn(SECRET, body)

    def test_a_glb_uri_with_a_backslash_or_a_colon_names_no_file(self) -> None:
        from cad._viewer.document_files import glb_beside

        # Windows would read each as a path of its own: a share (``\\host\share``), a drive, a folder, a stream.
        uris = ["%5C%5Chost%5Cshare%5Cx.png", "%5Cx.png", "C%3A%5Cx.png", "sub%5Cx.png", "x%3Astream.png", "ok.png"]
        (self.root / "ok.png").write_bytes(b"\x89PNG")
        if os.sep == "/":  # a name a POSIX folder can hold, which no URI spells
            (self.root / "sub\\x.png").write_bytes(SECRET)
        path = glb(self.root, "hand.glb", {"asset": {"version": "2.0"}, "images": [{"uri": uri} for uri in uris]})
        self.assertEqual(glb_beside(str(path)), [str(self.root / "ok.png")])
        self.assertEqual([entry["name"] for entry in self.server.read(path)["files"]], ["hand.glb", "ok.png"])

    def test_a_glb_whose_json_is_not_gltfs_shape_is_read_alone_and_said_to_be_there(self) -> None:
        # Untrusted input: a GLB written by someone else names no file beside it where its JSON is not what glTF says,
        # and is read alone, by its path and by its id, and its page's stream says it is there.
        from cad._viewer import watcher
        from cad._viewer.document_files import glb_beside

        (self.root / "ok.png").write_bytes(b"\x89PNG")
        odd = {"int-buffers": {"buffers": 5}, "string-images": {"images": "ok.png"},
               "nul-uri": {"buffers": [{"uri": "a%00.bin"}], "images": [{"uri": "ok.png"}]},
               "no-url": {"buffers": [{"uri": "//[x"}], "images": [{"uri": "ok.png"}]}}
        for name, document in odd.items():
            with self.subTest(name=name):
                path = glb(self.root, f"{name}.glb", {"asset": {"version": "2.0"}, **document})
                names = [f"{name}.glb", *(["ok.png"] if "images" in document and name != "string-images" else [])]
                self.assertEqual(glb_beside(str(path)), [str(self.root / listed) for listed in names[1:]])
                read = self.server.read(path)
                self.assertEqual([entry["name"] for entry in read["files"]], names)
                said, _looked = watcher._listed(read["id"], str(path), "glb")
                self.assertEqual(([entry["name"] for entry in said["files"]], said.get("gone")), (names, None))

    def test_what_is_no_cad_file_or_no_file_is_refused_and_a_name_must_be_given(self) -> None:
        (self.root / "notes.txt").write_bytes(SECRET)
        status, _headers, body = self.server.request("GET", f"/api/documents?path={quote(str(self.root / 'notes.txt'))}")
        self.assertEqual(status, 400)
        self.assertNotIn(SECRET, body)
        self.assertEqual(self.server.request("GET", f"/api/documents?path={quote(str(self.root / 'none.step'))}")[0], 404)
        self.assertEqual(self.server.request("GET", "/api/documents/not-an-id")[0], 404)
        status, _headers, body = self.server.request("GET", "/api/documents")
        self.assertEqual((status, set(json.loads(body))), (400, {"error", "hint"}), "a read names its document")
        path = self.root / "part.step"
        path.write_bytes(b"ISO-10303-21;")
        ident = self.server.read(path)["id"]
        self.assertEqual(self.server.request("GET", f"/api/documents/{ident}/file")[0], 400)
        self.assertEqual(self.server.request("GET", f"/api/documents/{ident}/nothing")[0], 404)
        # A preview's id names nothing where no engine built one.
        self.assertEqual(self.server.request("GET", f"/api/documents/{ident}~preview-0123456789abcdef")[0], 404)

    def test_a_file_in_a_project_says_its_project_and_folder(self) -> None:
        (self.root / "parts").mkdir()
        path = self.root / "parts" / "part.step"
        path.write_bytes(b"ISO-10303-21;")
        status, _headers, body = self.server.request("POST", "/api/projects", json.dumps({"path": str(self.root)}).encode())
        self.assertEqual(status, 201, body)
        project = json.loads(body)["project"]
        self.assertEqual(self.server.read(path)["local"]["project"],
                         {"id": project["id"], "name": project["name"], "root": project["root"], "folder": "parts"})


class AKicadDocument(DocumentRoutesTestCase):
    def test_a_board_is_its_projects_files_and_nothing_beside_them(self) -> None:
        board = write_board(self.root)
        (self.root / "blinky.kicad_pro").write_text('{"net_settings": {}}', encoding="utf-8")
        read = self.server.read(board)
        self.assertEqual((read["kind"], [entry["name"] for entry in read["files"]]),
                         ("kicad_pcb", ["blinky.kicad_pcb", "blinky.kicad_pro"]))
        self.assertNotIn("facts", read)
        self.assert_sends(read, lambda listed: self.root / listed)

    def test_a_schematic_is_every_sheet_of_its_hierarchy(self) -> None:
        root = write_schematic(self.root)
        read = self.server.read(root)
        self.assertEqual(read["kind"], "kicad_sch")
        self.assertEqual(read["files"][0]["name"], root.name)
        self.assertGreater(len(read["files"]), 1)
        self.assert_sends(read, lambda listed: self.root / listed)


class ARobot(DocumentRoutesTestCase):
    def test_a_robot_is_its_files_and_the_facts_its_page_finds_them_by(self) -> None:
        (self.root / "meshes").mkdir()
        (self.root / "meshes" / "head.stl").write_bytes(STL)
        urdf = self.root / "arm.urdf"
        urdf.write_text(URDF, encoding="utf-8")
        srdf = self.root / "arm.srdf"
        srdf.write_text("<robot name='arm'><group name='g'><link name='head'/></group></robot>", encoding="utf-8")
        read = self.server.read(urdf)
        self.assertEqual((read["kind"], [entry["name"] for entry in read["files"]]), ("urdf", ["arm.urdf", "meshes/head.stl"]))
        self.assertEqual(read["facts"], {"urdf": None, "packages": {}, "references": {}, "unsent": []})
        self.assert_sends(read, lambda listed: self.root / listed)
        planned = self.server.read(srdf)
        self.assertEqual((planned["kind"], [entry["name"] for entry in planned["files"]]),
                         ("srdf", ["arm.srdf", "arm.urdf", "meshes/head.stl"]))
        self.assertEqual(planned["facts"]["urdf"], "arm.urdf")


class OneApi(DocumentRoutesTestCase):
    def test_the_api_has_no_number_and_v1_answers_the_hand_over_alone(self) -> None:
        # An earlier release's open page asks GET /api/v1/server to reload into this one: who this engine is, no more.
        self.assertEqual(sorted(self.server.json("/api/v1/server")), ["identityToken", "instance", "release"])
        self.assertEqual(self.server.request("POST", "/api/v1/server", b"{}")[0], 405)
        for route in ("settings", "exports", "documents", "projects", "local/open-in", "look/environment", "nope"):
            with self.subTest(route=route):
                self.assertEqual(self.server.request("GET", f"/api/v1/{route}")[0], 404)
        for route in ("settings", "look/environment"):
            self.assertEqual(self.server.request("GET", f"/api/{route}")[0], 200, route)
        self.assertEqual(self.server.request("GET", "/api/exports")[0], 404, "an export is a document's route, no job")
        # The projects are read by the home's read (``GET /api/home``): opened and forgotten there alone.
        self.assertEqual(self.server.request("GET", "/api/projects")[0], 405)
        path = self.root / "part.step"
        path.write_bytes(b"ISO-10303-21;")
        ident = self.server.read(path)["id"]
        self.assertEqual(self.server.json(f"/api/local/open-in?id={ident}")["targets"][0]["target"], "source")
        # No address names a kind.
        self.assertEqual(self.server.request("GET", f"/api/documents/step/{ident}/source")[0], 404)


if __name__ == "__main__":
    unittest.main()
