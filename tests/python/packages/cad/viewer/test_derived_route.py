"""What a page draws of a kernel document, read through ``/api/derived`` (``cad._viewer.derived``), against a live
server of this test's own: a piece is read by its name and kind where the document's reader keeps it, in one answer
with the ones not held, asked as every server of a page's pieces is asked (``GET``) and answered as
``derived-wire.json`` holds every one to; a mesh by the name a page gives it, at the reader's tessellation alone, and a
structure a script's worker or a reader wrote; nothing is written through it; a kind that is none is refused; and, of
a read that names its document, what the store lacks is made by the document's reader (``making``).
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad._viewer import derived
from cad._viewer import handler as handler_module
from tests.python.support.paths import repo_path
from tests.python.support.router import router

MODULE = "ab" * 32


def pieces(body: bytes, count: int) -> list:
    """An answer's pieces, in order: each its bytes, None where none is held, ``derived.LATER`` where it says so."""
    found, at = [], 0
    for _ in range(count):
        (length,) = struct.unpack_from("<I", body, at)
        at += 4
        if length == derived.NONE:
            found.append(None)
        elif length == derived.LATER:
            found.append(derived.LATER)
        else:
            found.append(body[at:at + length])
            at += length
    assert at == len(body), (at, len(body))
    return found


class Served:
    """A server of this test's own, over its own cache."""

    def __init__(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp()))
        self._saved = {name: os.environ.get(name) for name in ("CAD_RUNTIME_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_RUNTIME_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = str(self.base / folder)
        self.cache = self.base / "cache"
        self.dist = self.base / "dist"
        self.dist.mkdir(parents=True)
        (self.dist / "index.html").write_text("<!doctype html>", encoding="utf-8")
        self.app = router(start=str(self.base), dist_dir=str(self.dist))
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

    def request(self, method: str, target: str, body: bytes | None = None, guard: bool = True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            headers = {"Host": f"127.0.0.1:{self.port}", **({"x-cad-viewer": "1"} if guard else {})}
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read()
        finally:
            connection.close()

    def read(self, kind, idents, producer: str | None = None):
        """A read as a page asks it: ``GET`` with the names in the query."""
        names = "".join(f"&id={quote(ident, safe='')}" for ident in idents) if isinstance(idents, list) else ""
        named = f"producer={quote(producer)}&" if producer else ""
        return self.request("GET", f"/api/derived?{named}kind={quote(kind)}{names}", guard=False)

    def held(self, kind: str, idents: list[str]) -> list:
        status, headers, body = self.read(kind, idents)
        assert status == 200, (status, body[:300])
        assert headers["content-type"] == "application/octet-stream", headers
        return pieces(body, len(idents))


def keep(kind: str, ident: str, data: bytes) -> bool:
    """Piece ``ident`` of ``kind`` kept where the reader keeps it, as a reader or a script's worker keeps it: a mesh by
    its part's key, a structure by ``giving.kept_structure``."""
    from cad._engine.giving import kept_structure
    from cad._engine.render.kept import Parts

    return Parts().put(kept_structure(ident) if kind == "structure" else ident.rpartition("@")[0], data, {})


class DerivedRouteTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.served = Served()
        self.addCleanup(self.served.close)

    def test_a_mesh_the_reader_kept_is_read_by_the_page_s_name_at_its_tessellation_alone(self) -> None:
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts

        reader = Parts()
        key = "0123456789abcdef0123456789abcdef"
        self.assertTrue(reader.put(key, b"the reader's mesh", {"3": "unmeshed"}))
        # A key a file's claims made of several geometries is kept by the key and its bytes' digest: no page's name.
        self.assertTrue(reader.put(f"{key[::-1]}~{'9' * 32}", b"a claimed key's mesh", {}))
        self.assertEqual(self.served.held("mesh", [f"{key}@{TESSELLATION}", f"{key}@0.5-20", f"{key[::-1]}@{TESSELLATION}", key,
                                                   f"{key[::-1]}~{'9' * 32}@{TESSELLATION}"]),
                         [b"the reader's mesh", None, None, None, None])
        # In the order asked, and a name of another kind is none of this one's.
        self.assertEqual(self.served.held("structure", [f"{key}@{TESSELLATION}"]), [None])
        self.assertEqual(self.served.held("mesh", []), [])
        # What the job that made a document's meshes says a claimed key's mesh is kept by finds it.
        store = derived.Store()
        self.assertEqual(store.get("mesh", f"{key[::-1]}@{TESSELLATION}", {key[::-1]: f"{key[::-1]}~{'9' * 32}"}),
                         b"a claimed key's mesh")

    def test_a_structure_a_script_s_worker_or_a_reader_wrote_is_read_by_the_page_s_name(self) -> None:
        from cad._engine.giving import structure_name
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts

        reader = Parts()
        name = structure_name("/models/arm.xbf", "1-2-3")
        self.assertRegex(name, r"^structure/[0-9a-f]{16}/xbf:1-2-3:arm$",
                         "the name a page asks for it by, as a piece, under what decides its bytes")
        self.assertEqual(structure_name("/models/motor.stp", "4-5"), name.replace("xbf:1-2-3:arm", "step:4-5:motor"),
                         "a STEP's by its format")
        self.assertTrue(reader.put(name, b'{"worker":1}', {}))
        self.assertEqual(self.served.held("structure", ["xbf:1-2-3:arm", "xbf:1-2-4:arm"]), [b'{"worker":1}', None])
        # A release whose library makes other structures, its meshes alike (another structure number; in a checkout,
        # another build of its library), reads none of it.
        from cad._engine import mesh_format
        from cad._engine.render import stills

        with mock.patch.object(mesh_format, "STRUCTURE", mesh_format.STRUCTURE + 1):
            self.assertEqual(self.served.held("structure", ["xbf:1-2-3:arm"]), [None])
        if not stills._wheel():
            with mock.patch.object(stills, "_library", return_value=["another build"]):
                self.assertEqual(self.served.held("structure", ["xbf:1-2-3:arm"]), [None])
        # Never as a mesh: a name with a ``/`` is no part's key.
        self.assertEqual(self.served.held("mesh", [f"{name}@{TESSELLATION}"]), [None])

    def test_a_file_not_whole_is_no_piece(self) -> None:
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts

        keep("mesh", f"k1@{TESSELLATION}", b"0123456789" * 50)
        path = Parts().path("k1")
        path.write_bytes(path.read_bytes()[:-7])
        self.assertEqual(self.served.held("mesh", [f"k1@{TESSELLATION}"]), [None])

    def test_a_long_answer_leaves_the_pieces_after_for_the_next_read(self) -> None:
        from cad._engine.mesh_format import TESSELLATION

        for at in range(4):
            keep("mesh", f"k{at}@{TESSELLATION}", bytes([at]) * 1000)
        with mock.patch.object(derived, "ANSWER_BYTES", 1500):
            found = self.served.held("mesh", [f"k{at}@{TESSELLATION}" for at in range(4)] + [f"none@{TESSELLATION}"])
        self.assertEqual(found, [bytes([0]) * 1000, derived.LATER, derived.LATER, derived.LATER, derived.LATER])
        # Its first piece is answered, whatever its length.
        with mock.patch.object(derived, "ANSWER_BYTES", 10):
            found = self.served.held("mesh", [f"none@{TESSELLATION}", f"k3@{TESSELLATION}", f"k2@{TESSELLATION}"])
        self.assertEqual(found, [None, bytes([3]) * 1000, derived.LATER])

    def test_any_page_reads_them_and_nothing_is_written_through_the_route(self) -> None:
        from cad._engine.mesh_format import TESSELLATION

        keep("mesh", f"k1@{TESSELLATION}", b"a mesh")
        # Whatever module a page names (another release's left open, none): the pieces are the library's.
        for producer in (None, MODULE, "cd" * 32):
            status, _headers, body = self.served.read("mesh", [f"k1@{TESSELLATION}"], producer)
            self.assertEqual((status, pieces(body, 1)), (200, [b"a mesh"]))
        target = f"/api/derived?kind=mesh&id=k1%40{TESSELLATION}"
        for method in ("PUT", "POST", "DELETE"):
            with self.subTest(method):
                status, headers, _body = self.served.request(method, target, b"another mesh")
                self.assertEqual(status, 405)
                self.assertEqual(headers["allow"], "GET, HEAD")
        self.assertEqual(self.served.held("mesh", [f"k1@{TESSELLATION}"]), [b"a mesh"])

    def test_what_names_no_piece_is_refused(self) -> None:
        self.assertEqual(self.served.read("picture", ["k1"])[0], 400)
        self.assertEqual(self.served.read("fact", ["k1/face/3"])[0], 400, "a page's facts are no piece of this store")
        self.assertEqual(self.served.read("mesh", ["k"] * (derived.IDS + 1))[0], 400)
        self.assertEqual(self.served.read("mesh", [""])[0], 400)
        self.assertEqual(self.served.read("mesh", ["k" * (derived.ID_LENGTH + 1)])[0], 400)
        status, _headers, body = self.served.read("mesh", [""])
        self.assertEqual(set(json.loads(body)), {"error", "hint"})

    def test_the_names_the_worker_and_a_reader_keep_pieces_by_are_the_page_s(self) -> None:
        from cad._engine.giving import mesh_id, structure_id

        wire = json.loads(repo_path("packages/core/src/lib/xbf/derived-wire.json").read_text(encoding="utf-8"))
        for entry in wire["names"]["structure"]:
            self.assertEqual(structure_id(entry["file"], entry["version"]), entry["id"])
        for entry in wire["names"]["mesh"]:
            self.assertEqual(mesh_id(entry["key"], entry["tessellation"]), entry["id"])

    def test_every_read_is_answered_as_the_wire_every_server_of_pieces_keeps_says(self) -> None:
        # The table a page's client and the hosted service's pieces are held to too (``derived-wire.json``): what it
        # says is held kept where the reader keeps it, then each read asked of it as a page asks it.
        wire = json.loads(repo_path("packages/core/src/lib/xbf/derived-wire.json").read_text(encoding="utf-8"))
        self.assertEqual((wire["limits"]["ids"], wire["limits"]["id_length"]), (derived.IDS, derived.ID_LENGTH))
        for kind, pieces_held in wire["held"].items():
            for ident, data in pieces_held.items():
                self.assertTrue(keep(kind, ident, bytes.fromhex(data)))
        for read in wire["reads"]:
            if "kept_by" in read or "producer" in read:
                # Pieces made by another structurer or mesher, and a page of another module: the hosted service's
                # pieces' to answer (they are kept beside a page's module there), and its tests read them. Here every
                # piece is the one library's, kept by what decides its bytes, whatever page reads it.
                continue
            idents = read.get("ids") or [f"n{at}" for at in range(read.get("many", 0))]
            with self.subTest(read["about"]), \
                    mock.patch.object(derived, "ANSWER_BYTES", read.get("answer_bytes", derived.ANSWER_BYTES)):
                status, _headers, body = self.served.read(read["kind"], idents, wire["producer"])
                self.assertEqual(status, read["status"], body[:200])
                if status == 200:
                    self.assertEqual(body.hex(), read["answer"])


FIXTURES = Path(__file__).resolve().parents[1] / "engine" / "fixtures"


class MadeOnAMissTestCase(unittest.TestCase):
    """A read that names its document and the version of its file the page holds: what the store lacks is made by
    the document's reader (``making``), each piece ``LATER`` until it is, then answered as any piece the store holds."""

    def setUp(self) -> None:
        self.served = Served()
        self.addCleanup(self.served.close)

    def document(self, fixture: str, name: str) -> tuple[Path, str, str]:
        """``fixture`` copied into the served folder as ``name``: its path, its document's id and its file's version."""
        path = self.served.base / name
        shutil.copyfile(FIXTURES / fixture, path)
        status, _headers, body = self.served.request("GET", f"/api/documents?path={quote(str(path))}", guard=False)
        self.assertEqual(status, 200, body[:300])
        found = json.loads(body)
        return path, found["id"], found["files"][0]["version"]

    def ask(self, kind: str, idents: list[str], ident: str, version: str):
        names = "".join(f"&id={quote(each, safe='')}" for each in idents)
        return self.served.request("GET", f"/api/derived?producer={MODULE}&kind={kind}{names}&doc={quote(ident)}"
                                          f"&version={quote(version)}", guard=False)

    def made(self, kind: str, idents: list[str], ident: str, version: str, seconds: float = 120.0) -> list:
        """The pieces, asked again while any is ``LATER``, as a page asks."""
        import time

        until = time.monotonic() + seconds
        while True:
            status, _headers, body = self.ask(kind, idents, ident, version)
            self.assertEqual(status, 200, body[:300])
            found = pieces(body, len(idents))
            if derived.LATER not in found:
                return found
            self.assertLess(time.monotonic(), until, f"still being made: {found}")

    def expected(self, path: Path) -> tuple[bytes, dict[str, bytes], dict[str, bytes]]:
        """What libcad makes of the file: its structure, and each part's mesh and whole element table by its key."""
        import cad._libcad

        with cad._libcad.open(path.read_bytes(), "xbf", path.stem) as document:
            structure = document.structure()
            meshes, tables = {}, {}
            for prototype in json.loads(structure)["prototypes"]:
                meshes.setdefault(prototype["key"], document.mesh(prototype["index"]))
                tables.setdefault(prototype["key"], document.elements(prototype["index"]))
        return structure, meshes, tables

    def check_made(self) -> None:
        from cad._engine.mesh_format import TESSELLATION

        path, ident, version = self.document("xbf9_plate.xbf", "plate.xbf")
        structure, meshes, tables = self.expected(path)
        named = f"xbf:{version}:plate"
        self.assertEqual(self.made("structure", [named], ident, version), [structure])
        # The home's count of its part occurrences, read from the structure made for the page, by its file's version.
        self.assertEqual(self.served.app.notes.read(ident, version).get("parts"), len(json.loads(structure)["instances"]))
        names = [f"{key}@{TESSELLATION}" for key in meshes]
        self.assertEqual(self.made("mesh", names + [f"{'0' * 32}@{TESSELLATION}"], ident, version),
                         list(meshes.values()) + [None], "a part the version does not hold is none")
        # Kept: a read that names no document finds them in the store, as it finds a worker's.
        self.assertEqual(self.served.held("structure", [named]), [structure])
        self.assertEqual(self.served.held("mesh", names), list(meshes.values()))
        # A part's element table, made when it is first asked for (a page's first pick in the part), and kept.
        self.assertEqual(self.made("elements", names + [f"{'0' * 32}@{TESSELLATION}"], ident, version),
                         list(tables.values()) + [None], "a part the version does not hold is none")
        self.assertEqual(self.served.held("elements", names), list(tables.values()))
        face = json.loads(tables[next(iter(tables))])["faces"]["1"]
        self.assertEqual({key: face[key] for key in ("kind", "ordinal")}, {"kind": "face", "ordinal": 1})
        maker = self.served.app.pieces.maker
        started = maker.started
        # A name that is not the version's structure, or a version the file is no longer in: none, and nothing made.
        self.assertEqual(self.made("structure", ["xbf:1-2-3-4:plate", f"xbf:{version}:other"], ident, version),
                         [None, None])
        self.assertEqual(self.made("structure", ["xbf:1-2-3-4:plate"], ident, "1-2-3-4"), [None])
        self.assertEqual(maker.started, started)

    def test_what_the_store_lacks_is_made_where_no_reader_can_be_had_and_answered(self) -> None:
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            self.check_made()

    def test_what_the_store_lacks_is_made_by_the_document_s_reader_and_answered(self) -> None:
        from cad._engine import readers

        self.addCleanup(readers.stop_all, 5.0)
        with mock.patch.dict(os.environ, {"CAD_READER": "1"}):
            self.check_made()
            listed = [each for each in readers.listed() if each.get("path", "").endswith("plate.xbf")]
            self.assertTrue(listed, readers.listed())

    def test_every_part_s_element_table_is_made_by_one_asking_for_a_service_that_keeps_them_all(self) -> None:
        # A service that answers a page from what it kept asks for every table at once (``"elements": true``), where
        # a computer's viewer asks for the part a pick is in: one process reads the file once and keeps them all.
        from cad._engine.mesh_format import TESSELLATION
        from cad._viewer import making

        path, _ident, version = self.document("xbf9_plate.xbf", "plate.xbf")
        _structure, meshes, tables = self.expected(path)
        names = [f"{key}@{TESSELLATION}" for key in meshes]
        self.assertGreater(len(names), 1)
        self.assertEqual(self.served.held("elements", names), [None] * len(names))
        answer, _data = making.once(path, {"op": "pieces", "version": version, "elements": True}, lambda _frame: None)
        self.assertEqual(answer.get("code"), None, answer)
        self.assertEqual(self.served.held("elements", names), list(tables.values()))

    def test_a_file_written_again_is_made_at_its_new_version_and_the_one_before_is_none(self) -> None:
        # A page told its document changed (its event socket's `document` event) reads the read again and asks for the
        # pieces of the version the file is in now: they are made of that file, and the version before answers
        # nothing, so no piece of it is drawn for the new one.
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            path, ident, before = self.document("xbf9_plate.xbf", "plate.xbf")
            first = self.expected(path)[0]
            self.assertEqual(self.made("structure", [f"xbf:{before}:plate"], ident, before), [first])
            shutil.copyfile(FIXTURES / "xbf9_materials.xbf", path)
            status, _headers, body = self.served.request("GET", f"/api/documents/{ident}", guard=False)
            self.assertEqual(status, 200, body[:300])
            now = json.loads(body)["files"][0]["version"]
            self.assertNotEqual(now, before)
            second = self.expected(path)[0]
            self.assertNotEqual(second, first)
            self.assertEqual(self.made("structure", [f"xbf:{now}:plate"], ident, now), [second])
            self.assertEqual(self.made("structure", [f"xbf:{before}:plate"], ident, now), [first],
                             "the version before is still the store's, by its own name alone")
            self.assertEqual(self.made("structure", [f"xbf:{now}:plate"], ident, before), [second])
            started = self.served.app.pieces.maker.started
            self.assertEqual(self.made("structure", [f"xbf:{before}:other"], ident, before), [None],
                             "a version the file is no longer in makes nothing")
            self.assertEqual(self.served.app.pieces.maker.started, started)

    def test_a_preview_is_made_of_the_file_it_is_written_to_and_goes_with_it(self) -> None:
        # A parameter preview, as the viewer holds one (``live.Previews``): written to a file of its own, named as its
        # document's, and read, drawn and downloaded as any document is, by its own id; let go, nothing of it is
        # read or kept any more but the meshes of its parts, which are kept by their geometry.
        from cad._viewer.live import Previews

        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            path, ident, _version = self.document("xbf9_plate.xbf", "plate.xbf")
            previews = Previews(self.served.app.server)
            held = f"{ident}~preview-{'0123456789abcdef'}"
            version = previews._hold(ident, "page-1", held, (FIXTURES / "xbf9_materials.xbf").read_bytes())
            written = Path(self.served.app.server.preview_file(held))
            self.assertEqual((written.name, written.is_relative_to(self.served.cache / "previews")), ("plate.xbf", True))
            status, _headers, body = self.served.request("GET", f"/api/documents/{quote(held)}", guard=False)
            self.assertEqual(status, 200, body[:300])
            read = json.loads(body)
            self.assertEqual((read["id"], read["kind"], read["name"], [each["version"] for each in read["files"]]),
                             (held, "xbf", "plate.xbf", [version]))
            status, headers, body = self.served.request("GET", f"/api/documents/{quote(held)}/file?name=plate.xbf",
                                                        guard=False)
            self.assertEqual((status, headers["x-cad-version"], body), (200, version, written.read_bytes()))
            structure = self.expected(written)[0]
            named = f"xbf:{version}:plate"
            self.assertEqual(self.made("structure", [named], held, version), [structure])
            status, headers, body = self.served.request("GET", f"/api/documents/{quote(held)}/export?format=stl"
                                                               f"&version={quote(version)}")
            self.assertEqual((status, headers["x-cad-version"]), (200, version), body[:300])
            self.assertTrue(list((written.parent / "exports").iterdir()), "kept beside the preview's file")
            previews.drop(ident)
            for route in ("", "/file?name=plate.xbf", f"/export?format=stl&version={quote(version)}"):
                self.assertEqual(self.served.request("GET", f"/api/documents/{quote(held)}{route}")[0], 404, route)
            self.assertEqual(self.ask("structure", [named], held, version)[0], 404)
            self.assertEqual(self.served.held("structure", [named]), [None], "its structure removed from the store")
            self.assertFalse(written.parent.exists(), "its file and its downloads went with it")
            [own] = (self.served.cache / "previews").iterdir()
            self.assertEqual(list(own.iterdir()), [], "and the page's folder with its last")

    def test_a_dxf_s_drawing_is_drawn_by_a_process_of_its_own_and_answered(self) -> None:
        import ezdxf

        import cad._libcad
        from cad._engine.mesh_format import TESSELLATION

        path = self.served.base / "plan.dxf"
        drawing = ezdxf.new()
        drawing.modelspace().add_lwpolyline([(-10, -6), (10, -6), (10, 6), (-10, 6)], close=True,
                                            dxfattribs={"layer": "OUTLINE"})
        drawing.saveas(path)
        status, _headers, body = self.served.request("GET", f"/api/documents?path={quote(str(path))}", guard=False)
        self.assertEqual(status, 200, body[:300])
        read = json.loads(body)
        ident, version = read["id"], read["files"][0]["version"]
        with cad._libcad.open(path.read_bytes(), format="dxf") as document:
            expected = document.drawing()
        named = f"dxf:{version}:plan"
        self.assertEqual(self.made("drawing", [named, f"dxf:{version}:other"], ident, version), [expected, None])
        self.assertEqual(self.served.held("drawing", [named]), [expected], "kept")
        self.assertEqual(json.loads(expected)["schemaVersion"], 4)
        # Nothing else is a DXF's: no structure, no mesh, and nothing made for them.
        maker = self.served.app.pieces.maker
        started = maker.started
        self.assertEqual(self.made("structure", [f"xbf:{version}:plan"], ident, version), [None])
        self.assertEqual(self.made("mesh", [f"{'0' * 32}@{TESSELLATION}"], ident, version), [None])
        self.assertEqual(maker.started, started)
        # One libcad does not read as a DXF is a 422 saying so.
        broken = self.served.base / "broken.dxf"
        broken.write_bytes(b"0\nSECTION\n2\nENTITIES\n0\nLINE\n10\nnot a number\n")
        status, _headers, body = self.served.request("GET", f"/api/documents?path={quote(str(broken))}", guard=False)
        read = json.loads(body)
        import time

        until = time.monotonic() + 120
        while True:
            status, _headers, body = self.ask("drawing", [f"dxf:{read['files'][0]['version']}:broken"], read["id"],
                                              read["files"][0]["version"])
            if status != 200:
                break
            self.assertEqual(pieces(body, 1), [derived.LATER], "a drawing libcad refuses is never answered as none")
            self.assertLess(time.monotonic(), until)
        self.assertEqual(status, 422, body[:300])

    def test_a_document_its_reader_cannot_read_is_a_422_saying_why(self) -> None:
        import time

        _path, ident, version = self.document("xbf8_materials.xbf", "old.xbf")
        until = time.monotonic() + 120
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            while True:
                status, _headers, body = self.ask("structure", [f"xbf:{version}:old"], ident, version)
                if status != 200:
                    break
                self.assertEqual(pieces(body, 1), [derived.LATER])
                self.assertLess(time.monotonic(), until)
        self.assertEqual(status, 422, body[:300])
        said = json.loads(body)
        self.assertEqual(set(said), {"error", "hint"})
        self.assertIn("xbf", said["error"])

    def test_a_page_asking_for_many_pieces_starts_one_job_and_jobs_are_bounded(self) -> None:
        from cad._viewer import making

        let_go = threading.Event()
        asked: list[str] = []
        running = [0, 0]  # now, most at once
        lock = threading.Lock()

        def asking(path, request, told):
            with lock:
                asked.append(path.name)
                running[0] += 1
                running[1] = max(running)
            told({"keys": [f"{n:032x}" for n in range(500)], "claimed": {}})
            let_go.wait(10)
            with lock:
                running[0] -= 1
            return {"done": {"version": request["version"], "keys": [f"{n:032x}" for n in range(500)],
                             "claimed": {}}}, b""

        maker = making.Maker(asking, jobs=2)
        files = [self.served.base / f"part{n}.xbf" for n in range(5)]
        for path in files:
            path.write_bytes(b"x")
        one = making.Asked(maker, files[0], "v", "v")
        self.assertTrue(all(one.later("mesh", f"{n:032x}@0.25-28.5") for n in range(500)))
        self.assertEqual(maker.started, 1)
        for path in files[1:]:
            self.assertTrue(making.Asked(maker, path, "v", "v").later("structure", f"xbf:v:{path.stem}"))
        self.assertLessEqual(maker.running, 2)
        let_go.set()
        import time

        until = time.monotonic() + 10
        while any(made.under_way for made in maker.made.values()):
            self.assertLess(time.monotonic(), until)
            maker.wait(time.monotonic() + 0.1)
        self.assertEqual(sorted(asked), sorted(path.name for path in files))
        self.assertEqual(running[1], 2)
        # Made, a key the version does not hold is none.
        self.assertFalse(making.Asked(maker, files[0], "v", "v").later("mesh", f"{'f' * 32}@0.25-28.5"))

    def test_a_part_s_element_table_is_made_at_its_first_asking_with_the_others_asked_meanwhile(self) -> None:
        from cad._viewer import making

        held = threading.Event()
        let_go = threading.Event()
        asked: list[list[str]] = []
        keys = [f"{n:032x}" for n in range(4)]

        def asking(path, request, told):
            if "elements" not in request:
                return {"done": {"version": request["version"], "keys": keys, "claimed": {}}}, b""
            asked.append(request["elements"])
            if len(asked) == 1:
                held.set()
                let_go.wait(10)
            return {"done": {"version": request["version"], "keys": keys, "claimed": {}}}, b""

        maker = making.Maker(asking, jobs=2)
        path = self.served.base / "arm.xbf"
        path.write_bytes(b"x")
        first = making.Asked(maker, path, "v", "v")
        import time

        until = time.monotonic() + 10
        while first.made is None or first.made.keys is None:  # the version's parts known first
            first.later("structure", "xbf:v:arm")
            self.assertLess(time.monotonic(), until)
            maker.wait(time.monotonic() + 0.1)
        self.assertTrue(first.later("elements", f"{keys[0]}@0.25-28.5"))
        self.assertTrue(held.wait(10))
        # Asked while the first is being made: all asked of the reader together, next.
        for key in keys[1:]:
            self.assertTrue(making.Asked(maker, path, "v", "v").later("elements", f"{key}@0.25-28.5"))
        self.assertTrue(making.Asked(maker, path, "v", "v").later("elements", f"{keys[0]}@0.25-28.5"),
                        "being made: later")
        self.assertFalse(making.Asked(maker, path, "v", "v").later("elements", f"{'f' * 32}@0.25-28.5"),
                         "a part the version does not hold is none, and asks nothing")
        let_go.set()
        while maker.tables[(str(path), "v")].under_way:
            self.assertLess(time.monotonic(), until)
            maker.wait(time.monotonic() + 0.1)
        self.assertEqual(asked, [[keys[0]], keys[1:]])
        # Made, and gone from the store since (a cache pruned): made once more, then none.
        self.assertTrue(making.Asked(maker, path, "v", "v").later("elements", f"{keys[0]}@0.25-28.5"))
        while maker.tables[(str(path), "v")].under_way:
            self.assertLess(time.monotonic(), until)
            maker.wait(time.monotonic() + 0.1)
        self.assertFalse(making.Asked(maker, path, "v", "v").later("elements", f"{keys[0]}@0.25-28.5"))
        self.assertEqual(asked[-1], [keys[0]])


# A tetrahedron, as a mesh file a page shows.
TETRAHEDRON = b"""solid t
facet normal 0 0 -1
outer loop
vertex 0 0 0
vertex 10 0 0
vertex 0 10 0
endloop
endfacet
facet normal 0 -1 0
outer loop
vertex 0 0 0
vertex 0 0 10
vertex 10 0 0
endloop
endfacet
facet normal -1 0 0
outer loop
vertex 0 0 0
vertex 0 10 0
vertex 0 0 10
endloop
endfacet
facet normal 1 1 1
outer loop
vertex 10 0 0
vertex 0 0 10
vertex 0 10 0
endloop
endfacet
endsolid t
"""


def png_size(png: bytes) -> tuple[int, int]:
    """A PNG's width and height, from its header."""
    assert png.startswith(b"\x89PNG"), png[:8]
    return struct.unpack(">II", png[16:24])


class PicturedTestCase(unittest.TestCase):
    """The home's picture of a document a page shows, drawn by the engine (``pictures``): once a version, kept while
    the file is that version, never by a page."""

    def test_a_picture_is_asked_once_a_version_and_kept_only_of_the_bytes_drawn(self) -> None:
        from cad._viewer.pictures import Pictures

        base = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, base, True)
        path = base / "part.stl"
        path.write_bytes(TETRAHEDRON)
        kept, told, drawn = [], [], []
        done = threading.Event()

        class Notes:
            def read(self, _ident, _version):
                return {"pictured": 1.0} if kept else {}

            def picture(self, at, png, version):
                kept.append((at, png, version))

        def drawing(at, kind):
            drawn.append((at, kind))
            if len(drawn) == 2:
                path.write_bytes(TETRAHEDRON + b"\n")  # written again while it is drawn: kept of none
            done.set()
            return b"\x89PNG picture"

        from cad._state.folder import file_version

        pictures = Pictures(Notes(), lambda: told.append(1), drawing, settle=0)
        version = file_version(path)
        self.assertFalse(pictures.want("id", str(base / "board.kicad_pcb"), "kicad_pcb", version), "the stills draw none")
        self.assertTrue(pictures.want("id", str(path), "stl", version))
        self.assertFalse(pictures.want("id", str(path), "stl", version), "once a version")
        self.assertTrue(done.wait(30))
        for _ in range(100):
            if kept:
                break
            threading.Event().wait(0.05)
        self.assertEqual((kept, told), ([(str(path), b"\x89PNG picture", version)], [1]))
        # The note holds one of that version now; another version is asked, and drawn, but not kept: it changed.
        kept.clear()
        path.write_bytes(TETRAHEDRON + b"solid")
        done.clear()
        self.assertTrue(pictures.want("id", str(path), "stl", file_version(path)))
        self.assertTrue(done.wait(30))
        threading.Event().wait(0.3)
        self.assertEqual((kept, len(told), len(drawn)), ([], 1, 2))

    def test_the_engine_draws_a_mesh_file_and_a_kernel_document_the_size_of_a_card(self) -> None:
        from cad._viewer import pictures

        served = Served()
        self.addCleanup(served.close)
        mesh = served.base / "part.stl"
        mesh.write_bytes(TETRAHEDRON)
        plate = served.base / "plate.xbf"
        shutil.copyfile(FIXTURES / "xbf9_plate.xbf", plate)
        with mock.patch.dict(os.environ, {"CAD_READER": "0"}):
            for path, kind in ((mesh, "stl"), (plate, "xbf")):
                with self.subTest(kind=kind):
                    png = pictures.draw(path, kind)
                    self.assertIsNotNone(png)
                    self.assertEqual(png_size(png), pictures.SIZE)

    def test_a_page_that_shows_a_file_has_its_picture_drawn_and_served_and_takes_none(self) -> None:
        from cad._viewer.pictures import Pictures
        import time

        served = Served()
        self.addCleanup(served.close)
        app = served.app
        app.draws_pictures = True
        drawn = []

        def drawing(path, kind):
            drawn.append((Path(path).name, kind))
            return b"\x89PNG\r\n\x1a\n" + bytes(32)

        app._pictures = Pictures(app.notes, app.watcher.refresh_home, drawing, settle=0)
        mesh = served.base / "part.stl"
        mesh.write_bytes(TETRAHEDRON)
        status, _headers, body = served.request("GET", f"/api/documents?path={quote(str(mesh))}", guard=False)
        read = json.loads(body)
        self.assertEqual(served.request("GET", f"/api/documents/{read['id']}/thumbnail", guard=False)[0], 404)
        status, _headers, _body = served.request("GET", f"/api/documents/{read['id']}/file?name=part.stl", guard=False)
        self.assertEqual(status, 200)
        until = time.monotonic() + 30
        while True:
            status, headers, png = served.request("GET", f"/api/documents/{read['id']}/thumbnail", guard=False)
            if status == 200 or time.monotonic() > until:
                break
            time.sleep(0.05)
        self.assertEqual((status, headers["content-type"], png[:4]), (200, "image/png", b"\x89PNG"))
        # Opened, read again: the version is pictured already. A page's own picture or count is no change of the home.
        self.assertEqual(served.request("POST", "/api/home", json.dumps({"action": "opened", "id": read["id"]}).encode())[0], 200)
        served.request("GET", f"/api/documents/{read['id']}/file?name=part.stl", guard=False)
        time.sleep(0.3)
        self.assertEqual(drawn, [("part.stl", "stl")])
        for body in ({"action": "picture", "id": read["id"], "png": "iVBORw0KGgo=", "version": read["files"][0]["version"]},
                     {"action": "count", "id": read["id"], "parts": 3, "version": read["files"][0]["version"]}):
            with self.subTest(action=body["action"]):
                self.assertEqual(served.request("POST", "/api/home", json.dumps(body).encode())[0], 400)


class NothingOutlivesTheViewerTestCase(unittest.TestCase):
    """The viewer stopping (``making.halt``, at its ``Service.shutdown``): a process of its own reading a file once is
    ended, and nothing is started for it from then on, neither such a process nor a reader."""

    def test_a_process_reading_once_is_ended_and_none_is_started_after(self) -> None:
        import subprocess
        import sys
        import threading

        from cad._engine import readers
        from cad._viewer import making

        with mock.patch.object(making, "_halted", threading.Event()), mock.patch.object(making, "_running", set()):
            running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
            self.addCleanup(running.kill)
            making._running.add(running)
            making.halt()
            self.assertIsNotNone(running.wait(timeout=30), "ended with the viewer")
            with mock.patch.object(readers, "ask", side_effect=AssertionError("no reader is asked")), \
                    mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process is started")):
                for path in (Path("plate.xbf"), Path("plan.dxf")):
                    answer, data = making.ask(path, {"op": "pieces"}, lambda _frame: None)
                    self.assertEqual((answer["code"], data), ("error", b""))
                    self.assertIn("stopping", answer["failed"])
                    self.assertEqual(making.once(path, {"op": "pieces"}, lambda _frame: None)[0]["code"], "error")


if __name__ == "__main__":
    unittest.main()
