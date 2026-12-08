"""What a page derived, kept on disk through ``/api/derived`` (``cad._viewer.derived``), against a live server of this
test's own: a piece put is read back by its name and kind in one answer with the ones not held, asked as every
server of a page's pieces is asked (``GET``), and answered as ``derived-wire.json`` holds every one to (the ``POST``
of the release before alike); it is kept in the
pages' own folders of the cache and never where the command line's reader keeps its meshes, a wheel's pages' meshes in
the one every install that meshes alike shares; a mesh that reader kept is
read by the name a page gives it, at the reader's tessellation alone, and a page's put never replaces it, and so is a
structure a script's worker wrote there; a page of
another module, a kind that is none and a put a cross-site form could send are refused; and the store opens nothing:
it is files under the cache folder.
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

from cad._engine.render.kept import page_reader
from cad._viewer import derived
from cad._viewer import handler as handler_module
from tests.python.support.paths import repo_path
from tests.python.support.router import router

MODULE = "ab" * 32
OTHER = "cd" * 32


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
    """A server of this test's own, serving pages of module ``MODULE`` from a build of its own, over its own cache."""

    def __init__(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp()))
        self._saved = {name: os.environ.get(name) for name in ("CAD_RUNTIME_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_RUNTIME_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = str(self.base / folder)
        self.cache = self.base / "cache"
        self.dist = self.base / "dist"
        (self.dist / "libcad").mkdir(parents=True)
        (self.dist / "index.html").write_text("<!doctype html>", encoding="utf-8")
        self.serve(MODULE)
        self.app = router(start=str(self.base), dist_dir=str(self.dist))
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def serve(self, module: str | None) -> None:
        """The build's manifest names ``module`` (none: no manifest)."""
        manifest = self.dist / "libcad" / "manifest.json"
        if module is None:
            manifest.unlink()
        else:
            manifest.write_text(json.dumps({"module": {"wasm": "libcad.wasm", "sha256": module, "bytes": 1}}), encoding="utf-8")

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

    def put(self, kind: str, ident: str, data: bytes, module: str = MODULE, guard: bool = True):
        return self.request("PUT", f"/api/derived?producer={module}&kind={quote(kind)}&id={quote(ident, safe='')}", data, guard)

    def read(self, kind, idents, module: str = MODULE):
        """A read as a page asks it: ``GET`` with the names in the query."""
        names = "".join(f"&id={quote(ident, safe='')}" for ident in idents) if isinstance(idents, list) else ""
        return self.request("GET", f"/api/derived?producer={quote(module)}&kind={quote(kind)}{names}", guard=False)

    def posted(self, kind, idents, module: str = MODULE):
        """A read as a page of the release before asks it: ``POST`` with the names in its body."""
        return self.request("POST", "/api/derived", json.dumps({"producer": module, "kind": kind, "ids": idents}).encode())

    def held(self, kind: str, idents: list[str]) -> list:
        status, headers, body = self.read(kind, idents)
        assert status == 200, (status, body[:300])
        assert headers["content-type"] == "application/octet-stream", headers
        return pieces(body, len(idents))

    def files(self) -> dict[str, list[str]]:
        """The cache's part files, by the reader's folder they are in."""
        found: dict[str, list[str]] = {}
        for path in sorted((self.cache / "parts").rglob("*.part")):
            found.setdefault(path.relative_to(self.cache / "parts").parts[0], []).append(path.name)
        return found


class DerivedRouteTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.served = Served()
        self.addCleanup(self.served.close)

    def test_a_piece_put_is_read_back_by_its_name_and_kind_beside_the_ones_not_held(self) -> None:
        mesh = bytes(range(256)) * 40
        self.assertEqual(self.served.put("mesh", "k1@0.25-28.5", mesh)[2], b'{"kept":true}')
        self.assertEqual(json.loads(self.served.put("structure", "xbf:arm:1-2-3", b'{"prototypes":[]}')[2]), {"kept": True})
        self.assertEqual(self.served.put("fact", "k1/face/3", b'{"area":2}')[0], 200)
        # In the order asked, each its own bytes, and a name of another kind is none of this one's.
        self.assertEqual(self.served.held("mesh", ["nope@0.25-28.5", "k1@0.25-28.5", "xbf:arm:1-2-3", "k1"]),
                         [None, mesh, None, None])
        self.assertEqual(self.served.held("structure", ["xbf:arm:1-2-3"]), [b'{"prototypes":[]}'])
        self.assertEqual(self.served.held("fact", ["k1/face/3", "k1/face/4"]), [b'{"area":2}', None])
        self.assertEqual(self.served.held("mesh", []), [])
        # Put again, a piece is the bytes put last.
        self.served.put("fact", "k1/face/3", b'{"area":3}')
        self.assertEqual(self.served.held("fact", ["k1/face/3"]), [b'{"area":3}'])

    def test_a_page_s_pieces_are_kept_in_its_own_reader_s_folder_which_no_command_reads(self) -> None:
        from cad._engine.render.kept import Parts

        self.served.put("mesh", "k1@0.25-28.5", b"page mesh")
        self.served.put("structure", "xbf:arm:1-2-3", b"{}")
        self.assertEqual(list(self.served.files()), [page_reader(MODULE)])
        self.assertEqual(len(self.served.files()[page_reader(MODULE)]), 2)
        # The command line's reader keeps its meshes in another folder, and finds none of the page's there.
        reader = Parts()
        self.assertNotEqual(reader.reader, page_reader(MODULE))
        self.assertIsNone(reader.get("k1"))
        self.assertIsNone(reader.get("mesh/k1@0.25-28.5"))
        # Another module's pages keep theirs in another folder again.
        self.assertNotEqual(page_reader(OTHER), page_reader(MODULE))

    def test_the_meshes_and_structures_of_a_wheel_s_pages_are_kept_where_every_install_that_makes_alike_keeps_them(
            self) -> None:
        # An install from a wheel (its sources' digest) serving the module the wheel carries keeps its pages' meshes and
        # structures in the folders named by what decides their bytes (``kept.page_meshes``, ``kept.page_structures``),
        # which another release's install serving another module names alike and reads; an element's facts stay the
        # module's own. A module the wheel does not carry (a build a viewer was pointed at), a checkout's, and
        # another mesher's or structure's numbers keep theirs apart.
        import cad._libcad
        from cad._engine import mesh_format
        from cad._viewer import assets

        wheel = self.served.base / "wheel"
        (wheel / "viewer" / "libcad").mkdir(parents=True)

        def carries(module: str) -> None:
            (wheel / "viewer" / "libcad" / "manifest.json").write_text(
                json.dumps({"module": {"wasm": "libcad.wasm", "sha256": module, "bytes": 1}}), encoding="utf-8")

        carries(MODULE)
        with mock.patch.object(cad._libcad, "SOURCES", "a" * 64), \
                mock.patch.object(assets, "runtime_root", return_value=wheel):
            shared = derived.Store(MODULE).meshes.reader
            structures = derived.Store(MODULE).structures.reader
            self.assertEqual(self.served.put("mesh", "k1@0.25-28.5", b"page mesh")[2], b'{"kept":true}')
            self.served.put("structure", "xbf:arm:1-2-3", b"{}")
            self.served.put("fact", "k1/face/3", b"{}")
            self.assertEqual({folder: len(names) for folder, names in self.served.files().items()},
                             {shared: 1, structures: 1, page_reader(MODULE): 1})
            with mock.patch.object(mesh_format, "MESHING", mesh_format.MESHING + 1):
                self.assertNotEqual(derived.Store(MODULE).meshes.reader, shared)
                self.assertEqual(derived.Store(MODULE).structures.reader, structures)
            with mock.patch.object(mesh_format, "STRUCTURE", mesh_format.STRUCTURE + 1):
                self.assertNotEqual(derived.Store(MODULE).structures.reader, structures)
                self.assertEqual(derived.Store(MODULE).meshes.reader, shared)
            self.assertEqual((derived.Store(OTHER).meshes.reader, derived.Store(OTHER).structures.reader),
                             (page_reader(OTHER), page_reader(OTHER)), "a module the wheel does not carry")
            carries(OTHER)  # another release, whose wheel carries another module
            with mock.patch.object(cad._libcad, "SOURCES", "b" * 64):
                theirs = derived.Store(OTHER)
                self.assertEqual((theirs.meshes.reader, theirs.structures.reader), (shared, structures))
                self.assertEqual(theirs.get("mesh", "k1@0.25-28.5"), b"page mesh")
                self.assertEqual(theirs.get("structure", "xbf:arm:1-2-3"), b"{}", "a structure of the same number")
                self.assertIsNone(theirs.get("fact", "k1/face/3"), "another module's facts are its own")
        self.assertEqual((derived.Store(OTHER).meshes.reader, derived.Store(OTHER).structures.reader),
                         (page_reader(OTHER), page_reader(OTHER)), "a checkout's")

    def test_a_mesh_the_command_line_kept_is_read_by_the_page_s_name_and_never_written_over(self) -> None:
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts

        reader = Parts()
        key = "0123456789abcdef0123456789abcdef"
        self.assertTrue(reader.put(key, b"the reader's mesh", {"3": "unmeshed"}))
        # A key a file's claims made of several geometries is kept by the key and its bytes' digest: no page's name.
        self.assertTrue(reader.put(f"{key[::-1]}~{'9' * 32}", b"a claimed key's mesh", {}))
        self.assertEqual(self.served.held("mesh", [f"{key}@{TESSELLATION}", f"{key}@0.5-20", f"{key[::-1]}@{TESSELLATION}", key]),
                         [b"the reader's mesh", None, None, None])
        # A page's own mesh of that part is kept in the page's folder: the reader's file is as it was, and is the one read.
        before = reader.path(key).read_bytes()
        self.served.put("mesh", f"{key}@{TESSELLATION}", b"the page's mesh")
        self.assertEqual(reader.path(key).read_bytes(), before)
        self.assertEqual(reader.get(key), (b"the reader's mesh", {"3": "unmeshed"}))
        self.assertEqual(self.served.held("mesh", [f"{key}@{TESSELLATION}"]), [b"the reader's mesh"])
        # With the reader's gone (pruned), the page's own is what is held.
        reader.path(key).unlink()
        self.assertEqual(self.served.held("mesh", [f"{key}@{TESSELLATION}"]), [b"the page's mesh"])

    def test_a_structure_a_script_s_worker_wrote_is_read_by_the_page_s_name_and_never_written_over(self) -> None:
        from cad._engine.giving import structure_name
        from cad._engine.mesh_format import TESSELLATION
        from cad._engine.render.kept import Parts

        reader = Parts()
        name = structure_name("/models/arm.xbf", "1-2-3")
        self.assertRegex(name, r"^structure/[0-9a-f]{16}/xbf:1-2-3:arm$",
                         "the name a page asks for it by, as a piece, under what decides its bytes")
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
        self.served.put("structure", "xbf:1-2-3:arm", b'{"page":1}')
        self.assertEqual(reader.get(name), (b'{"worker":1}', {}), "the worker's, as it wrote it")
        self.assertEqual(self.served.held("structure", ["xbf:1-2-3:arm"]), [b'{"worker":1}'])
        reader.drop(name)
        self.assertEqual(self.served.held("structure", ["xbf:1-2-3:arm"]), [b'{"page":1}'], "with it gone, the page's own")

    def test_a_file_not_whole_is_no_piece(self) -> None:
        self.served.put("mesh", "k1@0.25-28.5", b"0123456789" * 50)
        (name,) = self.served.files()[page_reader(MODULE)]
        (path,) = (self.served.cache / "parts").rglob(name)
        path.write_bytes(path.read_bytes()[:-7])
        self.assertEqual(self.served.held("mesh", ["k1@0.25-28.5"]), [None])

    def test_a_long_answer_leaves_the_pieces_after_for_the_next_read(self) -> None:
        for at in range(4):
            self.served.put("mesh", f"k{at}@t", bytes([at]) * 1000)
        with mock.patch.object(derived, "ANSWER_BYTES", 1500):
            found = self.served.held("mesh", [f"k{at}@t" for at in range(4)] + ["none@t"])
        self.assertEqual(found, [bytes([0]) * 1000, derived.LATER, derived.LATER, derived.LATER, derived.LATER])
        # Its first piece is answered, whatever its length.
        with mock.patch.object(derived, "ANSWER_BYTES", 10):
            found = self.served.held("mesh", ["none@t", "k3@t", "k2@t"])
        self.assertEqual(found, [None, bytes([3]) * 1000, derived.LATER])

    def test_a_page_of_another_module_is_refused_and_reads_nothing_this_one_kept(self) -> None:
        self.served.put("fact", "k1/face/3", b"{}")
        status, _headers, body = self.served.read("fact", ["k1/face/3"], module=OTHER)
        self.assertEqual(status, 409)
        self.assertEqual(set(json.loads(body)), {"error", "hint"})
        self.assertEqual(self.served.put("fact", "k1/face/3", b"[]", module=OTHER)[0], 409)
        self.assertEqual(self.served.held("fact", ["k1/face/3"]), [b"{}"])
        # A viewer that serves no module keeps none's pieces.
        self.served.serve(None)
        self.assertEqual(self.served.read("fact", ["k1/face/3"])[0], 409)
        self.assertEqual(self.served.put("fact", "k1/face/3", b"[]")[0], 409)

    def test_what_names_no_piece_is_refused(self) -> None:
        for kind, ident in (("picture", "k1"), ("mesh", ""), ("mesh", "k" * (derived.ID_LENGTH + 1))):
            with self.subTest(kind=kind, ident=ident[:8]):
                self.assertEqual(self.served.put(kind, ident, b"x")[0], 400)
        self.assertEqual(self.served.read("picture", ["k1"])[0], 400)
        self.assertEqual(self.served.read("mesh", ["k"] * (derived.IDS + 1))[0], 400)
        self.assertEqual(self.served.read("mesh", [""])[0], 400)
        self.assertEqual(self.served.posted("mesh", "k1")[0], 400)
        self.assertEqual(self.served.posted("mesh", ["k"] * (derived.IDS + 1))[0], 400)
        self.assertEqual(self.served.request("POST", "/api/derived", b"[]")[0], 400)
        self.assertEqual(self.served.files(), {})

    def test_a_put_a_cross_site_form_could_send_and_one_over_its_kind_s_size_are_refused_unread(self) -> None:
        self.assertEqual(self.served.put("fact", "k1/face/3", b"{}", guard=False)[0], 403)
        self.assertEqual(self.served.request("POST", "/api/derived", b"{}", guard=False)[0], 403)
        self.assertEqual(self.served.put("fact", "k1/face/3", b" " * (derived.KINDS["fact"] + 1))[0], 413)
        self.assertEqual(self.served.files(), {})
        self.assertEqual(self.served.request("DELETE", "/api/derived")[0], 405)

    def test_the_names_the_worker_and_a_build_s_pieces_are_kept_by_are_the_page_s(self) -> None:
        from cad._engine.giving import mesh_id, structure_id

        wire = json.loads(repo_path("packages/core/src/lib/xbf/derived-wire.json").read_text(encoding="utf-8"))
        named = [entry for entry in wire["names"]["structure"] if entry["format"] == "xbf"]
        self.assertTrue(named)
        for entry in named:
            self.assertEqual(structure_id(entry["file"], entry["version"]), entry["id"])
        for entry in wire["names"]["mesh"]:
            self.assertEqual(mesh_id(entry["key"], entry["tessellation"]), entry["id"])

    def test_every_read_is_answered_as_the_wire_every_server_of_pieces_keeps_says(self) -> None:
        # The table a page's client and the hosted service's pieces are held to too (``derived-wire.json``): what it
        # says is held put, then each read asked of it as a page asks it, and as a page of the release before did.
        wire = json.loads(repo_path("packages/core/src/lib/xbf/derived-wire.json").read_text(encoding="utf-8"))
        self.assertEqual((wire["limits"]["ids"], wire["limits"]["id_length"]), (derived.IDS, derived.ID_LENGTH))
        self.served.serve(wire["producer"])
        for kind, pieces_held in wire["held"].items():
            for ident, data in pieces_held.items():
                self.assertEqual(self.served.put(kind, ident, bytes.fromhex(data), module=wire["producer"])[0], 200)
        for read in wire["reads"]:
            if "kept_by" in read:
                # Pieces made by another structurer or mesher: a server that keeps none so need not answer them, as the
                # table says, and this one keeps none so (a put is the page's own, and every page of a wheel makes
                # alike: the wheel's test above). These five rows are the hosted service's pieces' to answer, and its
                # tests read them; here they are not asked.
                continue
            idents = read.get("ids") or [f"n{at}" for at in range(read.get("many", 0))]
            producer = read.get("producer", wire["producer"])
            with self.subTest(read["about"]), \
                    mock.patch.object(derived, "ANSWER_BYTES", read.get("answer_bytes", derived.ANSWER_BYTES)):
                for status, _headers, body in (self.served.read(read["kind"], idents, module=producer),
                                               self.served.posted(read["kind"], idents, module=producer)):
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

    def expected(self, path: Path) -> tuple[bytes, dict[str, bytes]]:
        """What libcad makes of the file: its structure, and each part's mesh by its key."""
        import cad._libcad

        with cad._libcad.open(path.read_bytes(), "xbf", path.stem) as document:
            structure = document.structure()
            meshes = {}
            for prototype in json.loads(structure)["prototypes"]:
                meshes.setdefault(prototype["key"], document.mesh(prototype["index"]))
        return structure, meshes

    def check_made(self) -> None:
        from cad._engine.mesh_format import TESSELLATION

        path, ident, version = self.document("xbf9_plate.xbf", "plate.xbf")
        structure, meshes = self.expected(path)
        named = f"xbf:{version}:plate"
        self.assertEqual(self.made("structure", [named], ident, version), [structure])
        names = [f"{key}@{TESSELLATION}" for key in meshes]
        self.assertEqual(self.made("mesh", names + [f"{'0' * 32}@{TESSELLATION}"], ident, version),
                         list(meshes.values()) + [None], "a part the version does not hold is none")
        # Kept: a read that names no document finds them in the store, as it finds a worker's.
        self.assertEqual(self.served.held("structure", [named]), [structure])
        self.assertEqual(self.served.held("mesh", names), list(meshes.values()))
        maker = self.served.app._maker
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
            started = self.served.app._maker.started
            self.assertEqual(self.made("structure", [f"xbf:{before}:other"], ident, before), [None],
                             "a version the file is no longer in makes nothing")
            self.assertEqual(self.served.app._maker.started, started)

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


if __name__ == "__main__":
    unittest.main()
