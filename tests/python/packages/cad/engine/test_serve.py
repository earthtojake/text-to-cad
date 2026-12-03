"""Serving a document to the engine's own reads: its structure, one plain buffer per part in the wire format (a
snapshot's), the same buffer whichever way it is meshed, a document read again after another process
rebuilt it, a model's declared xbf served as a file following its bytes alone, and the cap on
the buffers held; an inspection's read, which meshes nothing; each part's facts, measured once by
its key, in batches, on the pool's queue for facts; and a page's watch of one, with nothing read."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from cad._engine import build as engine_build
from cad._engine import mesh, serve
from cad._engine.ids import stamp
from cad._engine.serve import Server

MODEL = """
import build123d as bd
from cad._engine import model

SIZE = {size}


@model("XBF/post.xbf")
def post():
    return bd.fillet((bd.Box(SIZE, 4, 10) - bd.Cylinder(1, 20)).edges().filter_by(bd.Axis.Z), 0.5)


@model("XBF/rack.xbf")
def rack():
    left = post().shape
    right = post().shape.moved(bd.Location((20, 0, 0)))
    right.label = "right"
    return bd.Compound(children=[left, right, bd.Pos(10, 0, -6) * bd.Box(30, 6, 2)], label="rack")
"""


class ServeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-serve-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "rack.py"
        self.write(4)

    def write(self, size: int) -> None:
        self.script.write_text(textwrap.dedent(MODEL.format(size=size)), encoding="utf-8")
        os.utime(self.script, ns=(time.time_ns(), time.time_ns()))
        reports = engine_build.build(self.script, ["rack"], cwd=self.folder)
        self.assertTrue(reports[-1]["ok"], reports)

    def test_a_part_is_one_plain_buffer_with_face_and_edge_ranges(self) -> None:
        # What a still draws: each part's mesh, as the document's reader makes it (``Kept.update``).
        from cad._engine.render.kept import Kept

        kept = Kept(self.folder / "XBF/rack.xbf", meshes=serve.MeshCache())
        kept.update()
        structure = kept.structure
        self.assertEqual([i["path"] for i in structure["instances"]], ["rack/post", "rack/right", "rack/part2"])
        self.assertEqual(len(structure["prototypes"]), 2, "the post placed twice is one prototype")
        post = structure["prototypes"][structure["instances"][0]["prototype"]]
        data = kept.meshes.get(post["key"])
        self.assertEqual(data[:4], b"XBM2")
        part = mesh.Mesh.from_bytes(data)
        self.assertEqual(part.positions.dtype, np.float32)
        self.assertEqual(part.indices.dtype, np.uint32)
        # The face table tiles the index buffer, in order, every index a vertex.
        self.assertEqual(int(part.faces[:, 2].sum()), len(part.indices))
        self.assertTrue(np.array_equal(part.faces[1:, 1], np.cumsum(part.faces[:-1, 2])))
        self.assertLess(int(part.indices.max()), len(part.positions))
        # Ordinals are the ones the element names are kept by.
        self.assertEqual({str(o) for o in part.faces[:, 0]}, set(post["faceNames"]))
        self.assertEqual(int(part.edges[:, 2].sum()), len(part.edge_points))
        self.assertTrue(len(part.edges))

    def test_a_document_known_by_its_id_is_read_by_no_one(self) -> None:
        fresh = Server()
        self.addCleanup(fresh.stop)
        ident = fresh.add(self.folder / "XBF/rack.xbf")
        self.assertEqual(Path(fresh.file_of(ident)), (self.folder / "XBF/rack.xbf").resolve())
        fresh.watch(ident, page=True)  # a page's stream names it
        self.assertEqual(fresh.served, {}, "known by its id, read by no one")


SHELF = """
import build123d as bd
from cad._engine import paint, step, model

SIZE = {size}


@model("XBF/shelf.xbf")
@step("shelf.step")
def shelf():
    post = bd.fillet(bd.Box(SIZE, 4, 10).edges().filter_by(bd.Axis.Z), 0.5)
    post.label = "post"
    left = post.moved(bd.Location((0, 0, 0)))
    right = post.moved(bd.Location((20, 0, 0)))
    right.label = "right"
    right.color = bd.Color(0.8, 0.1, 0.1)
    board = bd.Pos(10, 0, -6) * bd.Box(30, 6, 2)
    board = paint(board, board.faces().sort_by(bd.Axis.Z)[-1], "#1a33e6")
    board.label = "board"
    board.color = bd.Color(0.3, 0.6, 0.2)
    unnamed = bd.Pos(0, 10, 0) * bd.Sphere(2)
    repainted = board.moved(bd.Location((0, 0, -4)))
    repainted.label = "repainted"
    repainted.color = bd.Color(0.9, 0.9, 0.1)
    tier = bd.Compound(children=[board, repainted, unnamed], label="tier")
    return bd.Compound(children=[left, right, tier], label="shelf")
"""


class DeclaredFileTest(unittest.TestCase):
    """A model's declared xbf served as a file: the structure made from the build's tree is the
    file's, and one a page watches while the model's run rewrites it is read again from the file at its own
    version, with nothing of the model consulted."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-declared-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "shelf.py"
        self.path = self.folder / "XBF/shelf.xbf"

    def build(self, size: int) -> list:
        self.script.write_text(textwrap.dedent(SHELF.format(size=size)), encoding="utf-8")
        os.utime(self.script, ns=(time.time_ns(), time.time_ns()))
        reports = engine_build.build(self.script, ["shelf"], cwd=self.folder)
        self.assertTrue(reports[-1]["ok"], reports)
        return reports

    def test_the_structure_made_from_the_tree_is_the_files(self) -> None:
        from cad._engine import document

        self.build(4)
        made = document.tree_structure(document.saved(self.path), self.path)
        read = document.Loaded(self.path).structure()
        self.assertEqual(json.loads(json.dumps(made)), json.loads(json.dumps(read)))
        self.assertTrue(any(p["faceColors"] for p in read["prototypes"]), "a painted face is in it")
        self.assertTrue(any(i["color"] for i in read["instances"]), "an instance's own colour is in it")

    def test_a_declared_xbf_read_as_a_file_follows_its_bytes_and_consults_no_model(self) -> None:

        from cad._engine import document
        from cad._engine.render.kept import Kept

        self.build(4)
        kept = Kept(self.path, meshes=serve.MeshCache())  # the file as its reader holds it
        kept.update()
        before = kept.structure
        consulted = AssertionError("a model was consulted")
        with mock.patch.object(engine_build, "held", side_effect=consulted), \
                mock.patch.object(document, "saved", side_effect=consulted):
            self.build(6)
            self.assertTrue(kept.update()["changed"])
            self.assertEqual(kept.version, stamp(self.path.stat()), "what the reader reads of it is the file's own version")
            read = document.Loaded(self.path)
            self.assertEqual(json.loads(json.dumps(kept.read_structure)),
                             json.loads(json.dumps({**read.structure(), "closure": read.closure})),
                             "the file's structure, and the build closure its head holds")
            self.assertEqual(kept.read(), {"changed": False}, "the file, unchanged since, is not read again")
            after = kept.structure
            same = {p["key"] for p in before["prototypes"]} & {p["key"] for p in after["prototypes"]}
            self.assertTrue(same, "the parts the edit left alone keep their keys")
            self.assertTrue(all(kept.meshes.get(key) is not None for key in same), "and their tessellations")


class ServedStepTest(unittest.TestCase):
    """A STEP served is read in a reader process, never in the server's: its structure and each
    part's shape bytes are what the server keeps. The read is held by the file's bytes -- served
    again, touched or copied, it is not parsed again -- and a STEP rewritten while it is served is
    read again in the background, the old version served until the new one is in."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-step-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        script = self.folder / "shelf.py"
        script.write_text(textwrap.dedent(SHELF.format(size=4)), encoding="utf-8")
        reports = engine_build.build(script, ["shelf"], cwd=self.folder)
        self.assertTrue(reports[-1]["ok"], reports)
        self.step = self.folder / "shelf.step"
        self.server = Server(mesh_mode="inline")
        self.addCleanup(self.server.stop)

    def test_a_step_is_read_by_a_reader_process_and_held_by_its_bytes(self) -> None:
        from cad._engine import document

        ident = self.server.add(self.step)
        served = self.server.document(ident)
        self.assertNotIn(served.structure["read"]["process"], (0, os.getpid()))
        self.assertTrue(all(isinstance(shape, bytes) for shape in served.shapes.values()), "only shape bytes are kept")
        # The document is the engine's reading of the file: what a read in this process makes of it.
        read, kept = (json.loads(json.dumps(structure)) for structure in (document.Loaded(self.step).structure(), served.structure))
        names = lambda structure: sorted((p["name"], p["color"], (p["material"] or {}).get("name"))  # noqa: E731
                                         for p in structure["prototypes"])
        self.assertEqual(names(kept), names(read))
        self.assertEqual(kept["instances"], read["instances"])
        # Served again, from another path, or touched: the same read.
        copy = self.folder / "copy.step"
        shutil.copyfile(self.step, copy)
        self.assertEqual(self.server.add(self.step), ident)
        self.assertEqual(self.server.document(self.server.add(copy)).structure["read"], served.structure["read"])
        later = time.time_ns() + 5_000_000_000
        os.utime(self.step, ns=(later, later))
        touched = self.server.document(ident, fresh=True)
        self.assertNotEqual(touched.version, served.version)
        self.assertEqual(touched.version, stamp(self.step.stat()), "its version is the file's state")
        self.assertEqual(touched.structure["read"], served.structure["read"], "the same bytes: not parsed again")
        self.assertEqual(sorted(touched.shapes), sorted(served.shapes), "its parts' keys are the bytes'")
        # Other bytes are read again, in a reader of their own.
        self.step.write_bytes(self.step.read_bytes() + b"\n")
        rewritten = self.server.document(ident, fresh=True)
        self.assertNotEqual(rewritten.structure["read"]["process"], served.structure["read"]["process"])

    def test_a_steps_import_says_its_stages_while_it_runs_and_nothing_once_it_is_in(self) -> None:
        from cad._engine import serve
        from cad._engine.addresses import document_id

        ident = document_id(self.step)
        heard: list[dict] = []
        done = threading.Event()

        def listen() -> None:  # what a page's stream would hear of its build, as it moves
            while not done.is_set():
                frame = self.server.build_of(ident)["building"]
                if frame is not None and (not heard or heard[-1] != frame):
                    heard.append(frame)
                done.wait(0.01)

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        try:
            self.assertEqual(self.server.add(self.step), ident)
            self.server.document(ident)  # an inspection's read of it
        finally:
            done.set()
            listener.join()
        self.assertTrue(heard, "the import said where it was")
        # The engine's one progress event (``progress.py``), of kind ``import``: the read first.
        self.assertEqual([(frame["kind"], frame["stage"], frame["job"], frame["outputs"]) for frame in heard[:1]],
                         [("import", "read", "shelf.step", [])])
        self.assertTrue(heard[0]["detail"].startswith("shelf.step ("), heard[0])
        self.assertEqual((heard[0]["done"], heard[0]["total"]), (0, None))
        self.assertTrue(all(frame["stage"] in ("read", "collect") for frame in heard), heard)
        after = self.server.build_of(ident)
        self.assertEqual((after["building"], after["failed"]), (None, None), "nothing once the document is in")
        self.assertGreaterEqual(after["progress"], 2, "each stage, and the end, moved the count")
        # The reader counts the parts it collects (the counts the server turns into frames).
        counts = self.folder / "counts.json"
        read = serve._read_foreign(str(self.step), serve._digest(self.step), str(counts))
        self.assertEqual(json.loads(counts.read_text(encoding="utf-8")), {"done": len(read["shapes"]), "total": len(read["shapes"])})
        self.assertEqual(serve._import_counts(str(self.folder / "none.json")), None)

    def test_a_step_that_will_not_read_keeps_the_version_served_until_it_changes(self) -> None:
        ident = self.server.add(self.step)
        served = self.server.document(ident)
        self.step.write_text("not a step file\n", encoding="utf-8")
        self.server._reread(ident, served, serve._stat(self.step))  # as a version ask starts it
        self.assertIs(self.server.document(ident), served, "the page keeps the version it has")
        self.assertNotIn(ident, self.server.rereading, "and nothing reads the file again until it changes")

    def test_an_inspection_reads_the_rewritten_step_and_checks_the_facts_version(self) -> None:
        import build123d as bd

        from cad._engine.render.kept import Kept

        kept = Kept(self.step, meshes=serve.MeshCache())  # what the document's reader holds of it
        before = kept.inspected()
        changed = self.folder / "changed.step"
        self.assertTrue(bd.export_step(bd.Box(25, 18, 16), str(changed)))
        changed.replace(self.step)

        after = kept.inspected()
        self.assertNotEqual(after["version"], before["version"])
        with self.assertRaisesRegex(ValueError, "changed during inspection"):
            kept.measured(version=before["version"])
        (part,) = kept.measured(version=after["version"]).values()
        self.assertEqual([hi - lo for lo, hi in zip(part["box"]["min"], part["box"]["max"])], [25, 18, 16])


class ServerUrlTest(unittest.TestCase):
    def test_a_wildcard_bind_reports_a_loopback_url_and_keeps_its_bind(self) -> None:
        # `cad viewer --host 0.0.0.0` printed and opened http://0.0.0.0:<port>, which Chrome
        # refuses. A stand-in listener answers the bind: binding 0.0.0.0 in a test would expose a port.
        from types import SimpleNamespace

        binds = []

        def stand_in(server, host, port):
            binds.append(host)
            return SimpleNamespace(server_address=(host, 4242))

        for host, url in (("0.0.0.0", "http://127.0.0.1:4242"), ("127.0.0.1", "http://127.0.0.1:4242"),
                          ("::", "http://[::1]:4242"), ("::1", "http://[::1]:4242")):
            server = Server(host=host, mesh_mode="inline", http_factory=stand_in)
            self.assertEqual(server.url, url, host)
        self.assertEqual(binds, ["0.0.0.0", "127.0.0.1", "::", "::1"], "the bind is the address asked for")

    def test_a_server_of_its_own_binds_nothing(self) -> None:
        server = Server(mesh_mode="inline")
        server.start()
        self.addCleanup(server.stop)
        self.assertEqual((server.http, server.port, server.url), (None, None, None))


class NamedKeyTest(unittest.TestCase):
    """A part's key is what its geometry makes, wherever the part was read: an xbf that names
    another part's key for its own geometry is not served under that key, so a document served
    beside it keeps its own mesh and volume; a document's own keys survive its file."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-named-key-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def save(self, name: str, result, key: str | None = None) -> tuple[Path, list[str]]:
        """``result`` saved as ``name``.xbf, its parts keyed as a build keys them, or all
        named ``key``; with the keys its parts' geometry makes."""
        from cad._engine import document

        tree = document.collect(result, name)
        made = []
        for part in tree.parts:
            part.shape = document.direct(part.shape)
            made.append(document.geometry_key(part.shape))
            part.key = key or made[-1]
        path = self.folder / f"{name}.xbf"
        document.save(document.to_xcaf(tree), path, compare=False)
        return path, made

    def test_a_file_cannot_lend_its_part_another_parts_key(self) -> None:
        import build123d as bd

        from cad._engine import document

        own = bd.Box(10, 10, 10)
        spokes = bd.Compound([bd.Pos(7 * at, 0, 0) * bd.Rot(0, 0, 13 * at) * bd.Cylinder(2, 6) for at in range(4)])
        drilled = bd.Box(5, 5, 5) - bd.Rot(30, 20, 10) * bd.Cylinder(1.5, 20)
        own.label, spokes.label, drilled.label = "own", "spokes", "drilled"
        users, keys = self.save("user", bd.Compound(children=[own, spokes, drilled], label="user"))
        named, _ = self.save("named", bd.Box(40, 40, 2), key=keys[0])
        self.assertEqual([p.key for p in document.Loaded(users).prototypes], keys,
                         "a document's keys, parts placed inside them too, survive its file")
        [stranger] = document.Loaded(named).prototypes
        self.assertNotEqual(stranger.key, keys[0], "the key a file names is not taken on its word")

        # Each file held by its own reader, the meshes in one process's memory: the stranger's meshes and facts first.
        from cad._engine.render.kept import Kept

        meshes = serve.MeshCache()
        other = Kept(named, meshes=meshes)
        other.update()
        other.measured()
        mine = Kept(users, meshes=meshes)
        mine.update()
        self.assertEqual(meshes.get(keys[0]), mesh.mesh_shape(mesh.shape_bytes(own.wrapped)).to_bytes())
        self.assertAlmostEqual(mine.measured([keys[0]])[keys[0]]["volume"], 1000.0, places=6)


class MeshCacheTest(unittest.TestCase):
    def test_the_least_recently_used_buffer_goes_past_the_cap(self) -> None:
        from cad._engine.serve import MeshCache

        cache = MeshCache(cap=30)
        cache.put("a", b"x" * 10, {3: "valid"})
        cache.put("b", b"x" * 10)
        cache.put("c", b"x" * 10)
        self.assertIsNotNone(cache.get("a"))  # a is used: b is now the least recent
        cache.put("d", b"x" * 10)
        self.assertEqual(list(cache.items), ["c", "a", "d"])
        self.assertEqual(cache.size, 30)
        self.assertEqual(cache.unmeshed("a"), {3: "valid"})
        cache.put("e", b"x" * 25)
        self.assertEqual(list(cache.items), ["e"], "past the cap, the oldest go first")
        self.assertIsNone(cache.unmeshed("a"))


if __name__ == "__main__":
    unittest.main()
