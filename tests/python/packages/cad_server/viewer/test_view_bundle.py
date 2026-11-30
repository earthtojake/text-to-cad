"""A file's view bundle, what ``cad share`` uploads as a share's view (``api.bundle``, the share's step, which no
export is), written by an engine of this test's own and held to the answers that engine gives a page over HTTP: every
file the manifest lists is there with its size and digest, each is the live answer byte for byte (but where a robot's
meshes are), a bundle written again after an edit rewrites only the files whose bytes changed, a writing that fails
leaves the folder as it was, and no file of a bundle names a folder of the computer it was made on. An STL, a DXF, a
URDF, a KiCad board (its plot alone, in 2D, whatever STEPs its 3D models table finds) and a KiCad schematic (each sheet
a page, the hierarchy's index once, which its reader puts back) each have one; an export takes no ``.view``
destination. A model, an ``.xbf`` and a STEP have none: their page reads the file itself, so the engine's step of
their share names the document and writes nothing.

The models are written into a fresh temporary folder and built there, the board and the schematic are the KiCad
suite's test files (``tests/python/support``), with a STEP the model's run wrote for a 3D model of the board's project
and one of a 3D library's; nothing reads the sample corpus. No KiCad runs: the board is drawn as saved, as it is
where its refill is off.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from urllib.parse import quote

from tests.python.support import engine_daemon
from tests.python.support.kicad_board import write_board
from tests.python.support.kicad_schematic import write_schematic
from tests.python.support.paths import add_sources

SRC = add_sources()  # the packages' sources, as PYTHONPATH names them

# The peg turns in the plate: a mechanism. The two rims are of one function, so named alike, and of two
# geometries; the boss and the lug are of one geometry, so one part's key, and named apart.
MODEL = """
import build123d as bd
from cad import xbf, step
from bd_materials import metals


def rim(width):
    made = bd.Box(width, 4, 2)
    made.label = "rim"
    return made


def boss():
    made = bd.Box(3, 3, 3)
    made.label = "boss"
    return made


def lug():
    made = bd.Box(3, 3, 3)
    made.label = "boss"
    return made


@xbf("XBF/pair.xbf")
@step("pair.step")
def pair():
    plate = bd.Box(10, 6, 4) - bd.Cylinder(1, 10)
    plate.label, plate.color = "plate", bd.Color(0.8, 0.1, 0.1)
    peg = bd.Pos(8, 0, 4) * bd.Cylinder(1, 6)
    peg.label, peg.material = "peg", metals.aluminum()
    turn = bd.Axis((8, 0, 4), (0, 0, 1))
    bd.RevoluteJoint("turn", plate, axis=turn, angular_range=(-90, 90))
    bd.RigidJoint("turn", peg, bd.Plane(origin=turn.position, z_dir=turn.direction).location)
    plate.joints["turn"].connect_to(peg.joints["turn"], angle=0)
    return bd.Compound(children=[plate, peg, bd.Pos(0, 10, 0) * rim(4), bd.Pos(10, 10, 0) * rim(6),
                                 bd.Pos(0, 20, 0) * boss(), bd.Pos(10, 20, 0) * lug()], label="pair")


if __name__ == "__main__":
    pair()
"""

# A robot of one box cad meshes and one mesh file two links draw; NAME is a visual's name.
ROBOT = """<?xml version="1.0"?>
<robot name="arm">
  <link name="base"><visual name="NAME"><geometry><box size="0.4 0.4 0.1"/></geometry></visual></link>
  <link name="head"><visual><geometry><mesh filename="meshes/head.stl" scale="0.001 0.001 0.001"/></geometry></visual></link>
  <link name="hat"><visual><geometry><mesh filename="meshes/head.stl" scale="0.001 0.001 0.001"/></geometry></visual></link>
  <joint name="nod" type="revolute"><parent link="base"/><child link="head"/><origin xyz="0 0 0.2"/><axis xyz="0 1 0"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
  <joint name="top" type="fixed"><parent link="head"/><child link="hat"/><origin xyz="0 0 0.2"/></joint>
</robot>
"""


class ViewBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="view-bundle-")))
        cls.state = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_ENGINE_MESH", "CAD_KICAD_3DMODELS")}
        # The daemon this test starts is its own: its own engine folder, one part meshed at a time, and a 3D library
        # of its own, where the board's resistor's model is found (``models3d``).
        library = cls.base / "3dmodels"
        os.environ.update({"CAD_ENGINE_DIR": str(cls.state), "CAD_ENGINE_MESH": "inline",
                           "CAD_KICAD_3DMODELS": str(library)})
        cls.env = engine_daemon.watched({**os.environ, "PYTHONPATH": str(SRC)}, cls.addClassCleanup)
        (cls.base / "models.py").write_text(textwrap.dedent(MODEL), encoding="utf-8")
        cls.run_script("models.py")
        from cad.engine import api
        from cad.engine.client import request
        from cad.engine.ids import file_id

        cls.model = file_id(cls.base / "XBF" / "pair.xbf")  # a model's id is its .xbf's
        cls.out = cls.base / "out"
        api.export(cls.base / "XBF" / "pair.xbf", cls.out / "pair.stl")
        import ezdxf

        drawing = ezdxf.new("R2010", setup=True)
        drawing.modelspace().add_lwpolyline([(0, 0), (40, 0), (40, 20), (0, 20)], close=True, dxfattribs={"layer": "CUT"})
        drawing.saveas(cls.base / "plate.dxf")
        (cls.base / "robot" / "meshes").mkdir(parents=True)
        shutil.copyfile(cls.out / "pair.stl", cls.base / "robot" / "meshes" / "head.stl")
        (cls.base / "robot" / "arm.urdf").write_text(ROBOT.replace("NAME", "plinth"), encoding="utf-8")
        # A board whose LED stands on a model of its project's (``${KIPRJMOD}/models/led.step``) and its resistor on
        # one of the 3D library's; and a schematic of two sheets.
        (cls.base / "board").mkdir()
        board = write_board(cls.base / "board")
        for model in (cls.base / "board" / "models" / "led.step",
                      library / "Resistor_SMD.3dshapes" / "R_0603_1608Metric.step"):
            model.parent.mkdir(parents=True)
            shutil.copyfile(cls.base / "pair.step", model)
        schematic = write_schematic(cls.base / "divider")
        launched = request({"op": "viewer", "api_only": True, "start": str(cls.base)})
        assert launched and "failed" not in launched, launched
        cls.port, cls.token = launched["port"], launched["token"]
        # One bundle of each source, written once for every test that reads one: a model by its .xbf, which a live
        # worker holds.
        cls.sources = {"model": cls.base / "XBF" / "pair.xbf", "step": cls.base / "pair.step",
                       "stl": cls.out / "pair.stl", "dxf": cls.base / "plate.dxf",
                       "urdf": cls.base / "robot" / "arm.urdf", "board": board, "schematic": schematic}
        cls.rows = {name: api.bundle(source, cls.out / name) for name, source in cls.sources.items()
                    if name not in ("model", "step")}

    @classmethod
    def tearDownClass(cls) -> None:
        subprocess.run([sys.executable, "-m", "cad_server.engine", "stop"], env={**os.environ, "PYTHONPATH": str(SRC)},
                       capture_output=True, timeout=120)
        deadline = time.monotonic() + 20
        while any(cls.state.glob("*.door")) and time.monotonic() < deadline:
            time.sleep(0.05)
        for name, value in cls.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(cls.base, ignore_errors=True)
        shutil.rmtree(cls.state, ignore_errors=True)

    # --- helpers ---------------------------------------------------------------------------

    @classmethod
    def run_script(cls, name: str) -> None:
        """A script run as a person runs one: through this test's own engine."""
        done = engine_daemon.run([sys.executable, name], cwd=cls.base, env=cls.env)
        assert done.returncode == 0, done.stdout + done.stderr

    def live(self, target: str, method: str = "GET", body: dict | None = None) -> bytes:
        """The engine's answer to a page's request, over HTTP: ``target`` as a page spells it, its query's
        escapes its own."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            connection.request(method, target, body=None if body is None else json.dumps(body).encode(),
                               headers={"Authorization": "Bearer " + self.token, "x-cad-viewer": "1"})
            response = connection.getresponse()
            data = response.read()
            self.assertIn(response.status, (200, 201), (target, data))
            return data
        finally:
            connection.close()

    def api(self, name: str) -> str:
        """Where a page reads the source ``name``: its document opened as a page opens it."""
        opening = {"path": str(self.sources[name])}
        deadline = time.monotonic() + 300
        while True:
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
            try:
                connection.request("POST", "/api/v1/documents", body=json.dumps(opening).encode(),
                                   headers={"Authorization": "Bearer " + self.token, "x-cad-viewer": "1"})
                response = connection.getresponse()
                answer = json.loads(response.read())
            finally:
                connection.close()
            if response.status != 202:
                self.assertEqual(response.status, 201, answer)
                return answer["api"]
            self.assertLess(time.monotonic(), deadline, "the engine never finished reading the document")

    def manifest(self, folder: Path) -> dict:
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))

    def files(self, folder: Path) -> set[str]:
        return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}

    @staticmethod
    def segment(name: str) -> str:
        """A key as the layout spells a path segment (**View bundle**)."""
        return "".join(char if char.isascii() and (char.isalnum() or char in "._-") else f"~{ord(char):02X}"
                       for char in name)

    # --- the tests -------------------------------------------------------------------------

    def test_a_bundle_holds_every_file_its_manifest_lists(self) -> None:
        for name, row in self.rows.items():
            with self.subTest(source=name):
                folder = self.out / name
                manifest = self.manifest(folder)
                self.assertEqual((manifest["format"], manifest["made"]["tool"]), ("view-bundle/1", "cad"))
                self.assertEqual(self.files(folder), {*manifest["files"], "manifest.json"})
                for path, entry in manifest["files"].items():
                    data = (folder / path).read_bytes()
                    self.assertEqual((entry["bytes"], entry["sha256"]), (len(data), hashlib.sha256(data).hexdigest()), path)
                    self.assertTrue(entry["type"], path)
                # What the writing answers is the folder and what it holds.
                self.assertEqual((Path(row["path"]), row["removed"]), (folder, []))
                self.assertEqual((row["document"], row["files"]), (manifest["document"], len(manifest["files"]) + 1))
                self.assertEqual(set(row["written"]), self.files(folder))
        from cad.engine.ids import file_id

        files = ("stl", "dxf", "urdf")
        self.assertEqual([self.manifest(self.out / name)["document"] for name in files],
                         [{"id": file_id(self.sources[name]), "kind": name, "name": self.sources[name].name,
                           "version": json.loads(self.live(f"/api/v1/documents/{file_id(self.sources[name])}"))["version"]}
                          for name in files])
        # A mesh file's bundle is the file, which its page parses; a drawing's, its drawing; a robot's, its
        # structure, the one primitive cad meshed for it and the one mesh file its links draw, each once.
        self.assertEqual(self.files(self.out / "stl"), {"manifest.json", "source.stl"})
        self.assertEqual(self.files(self.out / "dxf"), {"manifest.json", "drawing.json"})
        mesh = hashlib.sha256((self.base / "robot" / "meshes" / "head.stl").read_bytes()).hexdigest()
        robot = self.files(self.out / "urdf")
        self.assertLessEqual({"manifest.json", "structure.json", f"meshes/{mesh}.stl"}, robot)
        self.assertEqual([len(robot), len([path for path in robot if path.startswith("parts/") and path.endswith(".glb")])],
                         [4, 1])

    def test_each_bundled_answer_is_the_live_answer(self) -> None:
        source = self.live(self.api("stl") + "/source")
        self.assertEqual((self.out / "stl" / "source.stl").read_bytes(), source)
        self.assertEqual(source, self.sources["stl"].read_bytes())
        drawing = self.live(self.api("dxf") + "/drawing")
        self.assertEqual(json.loads(drawing)["schemaVersion"] > 0, True, drawing[:200])
        self.assertEqual((self.out / "dxf" / "drawing.json").read_bytes(), drawing)

    def test_a_kernel_document_has_no_bundle_and_its_share_s_view_is_its_xbf(self) -> None:
        from cad.engine import api
        from cad.engine.export import ExportRefused
        from cad.engine.ids import file_id
        from cad_server.viewer.bundle import write

        # A model's (by its .xbf, which a live worker holds) and a STEP's: the document as its page names it, and
        # nothing written -- its page reads the file, which its share holds.
        for name in ("model", "step"):
            with self.subTest(source=name):
                folder = self.out / f"kernel-{name}"
                done = api.bundle(self.sources[name], folder)
                envelope = json.loads(self.live(f"/api/v1/documents/{file_id(self.sources[name])}"))
                self.assertEqual(done["document"], {"id": envelope["id"], "kind": envelope["kind"],
                                                    "name": envelope["name"], "version": envelope["version"]})
                self.assertFalse(folder.exists(), "no bundle, no folder")
                self.assertEqual(self.live(self.api(name) + "/source"), self.sources[name].read_bytes())
                # Nor does the bundle writer make one of it, before it reads anything.
                with self.assertRaisesRegex(ExportRefused, "its page reads the document's .xbf itself"):
                    write(None, str(self.sources[name]), folder, release="0")
                self.assertFalse(folder.exists())
        # An .xbf that is no document cad wrote is refused as a read of it refuses it, before anything is shared.
        junk = self.base / "junk.xbf"
        junk.write_bytes(b"not a document")
        with self.assertRaisesRegex(ValueError, "is no .xbf cad wrote"):
            api.bundle(junk, self.out / "junk-view")

    def test_a_boards_bundle_is_its_plot_alone(self) -> None:
        folder, api = self.out / "board", self.api("board")
        # The board's plot, the live answer byte for byte: no KiCad here, so the board as saved, which the plot says.
        plot = self.live(api + "/plot")
        self.assertEqual((folder / "plot.json").read_bytes(), plot)
        self.assertEqual((json.loads(plot)["kind"], json.loads(plot)["pours"]["refilled"]), ("board", False))
        # And nothing else: the engine's page stands the LED on its project's STEP and the resistor on the 3D library's,
        # as the models table finds them, but a share shows a board in 2D (its 3D is a GLB of its own).
        table = json.loads(self.live(api + "/models"))["models"]
        self.assertEqual(sorted(row["file"] for row in table.values() if "document" in row),
                         ["R_0603_1608Metric.step", "led.step"])
        self.assertEqual(self.files(folder), {"manifest.json", "plot.json"})
        # Written again unchanged, nothing is written.
        from cad.engine import api as engine

        again = engine.bundle(self.sources["board"], folder)
        self.assertEqual((again["written"], again["removed"]), ([], []))

    def test_a_schematics_bundle_is_each_sheet_a_page_and_the_hierarchys_index_once(self) -> None:
        folder, api = self.out / "schematic", self.api("schematic")
        index = json.loads(self.live(api + "/plot?sheet=%2F"))["schematic"]
        sheets = [sheet["path"] for sheet in index["sheets"]]
        self.assertEqual(sheets, ["/", "/Load/"])
        self.assertEqual(self.files(folder), {"manifest.json", "schematic.json",
                                              *(f"sheets/{self.segment(sheet)}.json" for sheet in sheets)})
        self.assertEqual(json.loads((folder / "schematic.json").read_bytes()), index)
        for sheet in sheets:
            with self.subTest(sheet=sheet):
                # Each sheet's page as a page reads it after the first, without the index, byte for byte; read with
                # the index, as a page reads its first sheet, the same page with the index put back.
                page = (folder / "sheets" / f"{self.segment(sheet)}.json").read_bytes()
                self.assertEqual(page, self.live(f"{api}/plot?sheet={quote(sheet, safe='')}&index=0"))
                self.assertEqual(json.loads(self.live(f"{api}/plot?sheet={quote(sheet, safe='')}")),
                                 {**json.loads(page), "schematic": index})

    def test_a_robots_bundle_holds_its_meshes_and_names_them_where_it_holds_them(self) -> None:
        folder, api = self.out / "urdf", self.api("urdf")
        structure = json.loads(self.live(api + "/structure"))
        meshes = self.base / "robot" / "meshes"
        self.assertEqual(len(structure["visuals"]), 3)
        # Each mesh a page reads -- a primitive by its digest, a link's file by its path on this computer -- is
        # in the bundle byte for byte, named by its content.
        for visual in structure["visuals"]:
            url = visual["mesh"]["url"]
            data = self.live(url)
            if url.startswith(api + "/parts/"):
                held = f"parts/{url.rsplit('/', 1)[1]}.glb"
                self.assertEqual(visual["mesh"]["format"], "glb")
            else:
                self.assertTrue(url.startswith("/api/v1/local/files?path="), url)
                self.assertEqual(data, (meshes / "head.stl").read_bytes())
                held = f"meshes/{hashlib.sha256(data).hexdigest()}.stl"
            self.assertEqual((folder / held).read_bytes(), data)
            visual["mesh"]["url"] = held
        # The structure is the answer but for where each mesh is: its URL is its path in the bundle, and the
        # path a link's facts give its file is the file's name alone.
        for link in structure["links"]:
            for fact in link["visuals"]:
                if "path" in fact:
                    self.assertEqual(Path(fact["path"]), meshes / "head.stl")
                    fact["path"] = "head.stl"
        self.assertEqual((folder / "structure.json").read_bytes(), json.dumps(structure, separators=(",", ":")).encode())

    def test_a_bundle_written_again_after_an_edit_rewrites_only_what_changed(self) -> None:
        from cad.engine import api

        robot, folder = self.base / "edited" / "arm.urdf", self.out / "edited"
        (robot.parent / "meshes").mkdir(parents=True)
        shutil.copyfile(self.base / "robot" / "meshes" / "head.stl", robot.parent / "meshes" / "head.stl")
        robot.write_text(ROBOT.replace("NAME", "plinth"), encoding="utf-8")
        first = api.bundle(robot, folder)
        before = self.manifest(folder)
        stamps = {path: (folder / path).stat().st_mtime_ns for path in self.files(folder)}

        # Written again with nothing changed: nothing is written.
        again = api.bundle(robot, folder)
        self.assertEqual((again["written"], again["removed"]), ([], []))
        self.assertEqual(again["bytes"], first["bytes"])

        # The head's mesh file edited, the box left alone: its mesh, named by its bytes, is a new file.
        exported = self.base / "edited" / "finer.stl"
        api.export(self.base / "XBF" / "pair.xbf", exported, tolerance=0.05)
        shutil.copyfile(exported, robot.parent / "meshes" / "head.stl")
        edited = api.bundle(robot, folder)
        after = self.manifest(folder)
        kept = {path for path in after["files"] if path in before["files"] and after["files"][path] == before["files"][path]}
        added = set(after["files"]) - set(before["files"])
        gone = set(before["files"]) - set(after["files"])
        self.assertEqual(({path.split("/")[0] for path in added}, {path.split("/")[0] for path in gone}),
                         ({"meshes"}, {"meshes"}))
        self.assertEqual(set(edited["removed"]), gone)
        self.assertTrue({path for path in kept if path.startswith("parts/")}, "the box cad meshed is the same file")
        # Written: the new mesh, and the structure and manifest that name it. Nothing else.
        self.assertEqual(set(edited["written"]), added | {"manifest.json", "structure.json"})
        for path in kept:
            self.assertEqual((folder / path).stat().st_mtime_ns, stamps[path], f"{path} was written again")
        self.assertEqual(self.files(folder), {*after["files"], "manifest.json"})

    def test_a_writing_that_fails_leaves_the_folder_as_it_was(self) -> None:
        from cad.engine import api
        from cad.engine.api import EngineError

        # A robot of its own, bundled; then a visual of it named by the folder it is in, which no bundle holds.
        source, folder = self.base / "robot" / "named.urdf", self.out / "named"
        source.write_text(ROBOT.replace("NAME", "plinth"), encoding="utf-8")
        api.bundle(source, folder)
        before = {path: ((folder / path).read_bytes(), (folder / path).stat().st_mtime_ns) for path in self.files(folder)}
        source.write_text(ROBOT.replace("NAME", (self.base / "robot" / "plinth").as_posix()), encoding="utf-8")
        for target in (folder, self.out / "unmade"):
            with self.subTest(folder=target.name):
                with self.assertRaises(EngineError) as failed:
                    api.bundle(source, target)
                self.assertIn("would name a folder of this computer", str(failed.exception))
        # The earlier bundle is byte for byte what it was, no folder was made for the new one, and nothing
        # the writing gathered is left beside them.
        self.assertEqual({path: ((folder / path).read_bytes(), (folder / path).stat().st_mtime_ns)
                          for path in self.files(folder)}, before)
        self.assertFalse((self.out / "unmade").exists())
        self.assertEqual([path.name for path in self.out.iterdir() if path.name.endswith(".tmp")], [])

    def test_a_robots_mesh_is_the_one_its_share_holds_and_one_its_files_leave_out_is_left_out_of_it_too(self) -> None:
        from cad.engine import api
        from cad_server import sharing

        # A mesh named as an STL that is a link out of the robot's project -- to a STEP, a key, an STL -- or to a file
        # of another kind inside it, and one named by a path that leaves the project: the share's files leave each
        # out (``sharing.file_sources``), so its view does too, and holds none of its bytes; its structure names it
        # by a path the bundle holds no file at, which a page fails to read as it fails a missing mesh. A link to a
        # mesh file inside the folder is the mesh it reaches. Each a robot of its own, which the engine reads once.
        key = self.base / "id_ed25519"
        key.write_bytes(b"a key of this test's making\n")
        mesh = self.base / "robot" / "meshes" / "head.stl"
        cases = [(self.base / "pair.step", "meshes/head.stl"), (key, "meshes/head.stl"), (mesh, "meshes/head.stl"),
                 ("../tools/make.py", "meshes/head.stl"), (None, mesh.as_posix()), (None, "../robot/meshes/head.stl"),
                 ("../real/head.stl", "meshes/head.stl")]
        for number, (target, named) in enumerate(cases):
            with self.subTest(target=str(target), named=named):
                robot, folder = self.base / f"linked{number}", self.out / f"linked{number}"
                (robot / "meshes").mkdir(parents=True)
                (robot / ".git").mkdir()  # a checkout's root: the robot's project, the files' root
                (robot / "tools").mkdir()
                (robot / "tools" / "make.py").write_text("print('code')\n", encoding="utf-8")
                (robot / "real").mkdir()
                shutil.copyfile(mesh, robot / "real" / "head.stl")
                (robot / "arm.urdf").write_text(ROBOT.replace("NAME", "plinth").replace("meshes/head.stl", named),
                                                encoding="utf-8")
                if target is not None:
                    try:
                        os.symlink(target, robot / "meshes" / "head.stl")
                    except (OSError, NotImplementedError) as error:  # Windows without the privilege or developer mode
                        self.skipTest(f"this platform makes no symbolic link here ({error})")
                sources = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
                api.bundle(robot / "arm.urdf", folder)
                held = self.files(folder) - {"manifest.json", "structure.json"}
                structure = json.loads((folder / "structure.json").read_text(encoding="utf-8"))
                urls = {visual["mesh"]["url"] for visual in structure["visuals"]}
                if target == "../real/head.stl":  # a link to a mesh file inside the folder is the mesh it reaches
                    self.assertEqual(held, self.files(self.out / "urdf") - {"manifest.json", "structure.json"})
                    self.assertIn("meshes/head.stl", [file.path for file in sources.files])
                    continue
                self.assertNotIn("meshes/head.stl", [file.path for file in sources.files])
                self.assertTrue(sources.left_out)
                self.assertEqual([path for path in held if path.startswith("meshes/")], [])
                self.assertIn("meshes/left-out-1.stl", urls)
                self.assertNotIn("meshes/left-out-1.stl", self.manifest(folder)["files"])
                facts = [fact for link in structure["links"] for fact in link["visuals"] if "path" in fact]
                self.assertEqual({fact["path"] for fact in facts}, {"head.stl"})
                for path in held:
                    data = (folder / path).read_bytes()
                    for secret in (key.read_bytes(), (self.base / "pair.step").read_bytes(), b"print('code')"):
                        self.assertNotIn(secret, data)

    def test_a_bundle_holds_the_picture_a_page_kept(self) -> None:
        from cad.engine import api
        from cad.engine.ids import file_id

        source = self.base / "pictured.dxf"
        shutil.copyfile(self.sources["dxf"], source)
        picture = b"\x89PNG\r\n\x1a\n a page's picture of it"
        for change in ({"action": "open"}, {"action": "thumbnail", "png": base64.b64encode(picture).decode()}):
            self.live("/api/v1/documents", "PATCH", {**change, "path": str(source)})
        api.bundle(source, self.out / "pictured")
        self.assertEqual(self.live(f"/api/v1/documents/{file_id(source)}/thumbnail"), picture)
        self.assertEqual((self.out / "pictured" / "thumbnail.png").read_bytes(), picture)
        self.assertEqual(self.manifest(self.out / "pictured")["files"]["thumbnail.png"]["type"], "image/png")

    def test_a_bundle_names_no_folder_of_this_computer(self) -> None:
        home = os.path.expanduser("~")
        places = {str(self.base), self.base.as_posix(), str(self.state), os.environ.get("CAD_STATE_DIR") or str(self.base)}
        if len(Path(home).parts) > 1:
            places.add(home)
        needles = {spelled.encode() for place in places for spelled in (place, json.dumps(place)[1:-1])}
        for name in self.rows:
            folder = self.out / name
            for path in sorted(self.files(folder)):
                data = (folder / path).read_bytes()
                for needle in needles:
                    self.assertNotIn(needle, data, f"{name}/{path} names {needle!r}")
        # The live answers do name them, where the bundle's do not: a robot's links where their mesh files are.
        self.assertIn(json.dumps(str(self.base / "robot" / "meshes" / "head.stl")).encode(),
                      self.live(self.api("urdf") + "/structure"))

    def test_what_is_no_bundle_is_refused_before_anything_is_written_and_no_export_writes_one(self) -> None:
        from cad import xbf
        from cad.engine import api
        from cad.engine.export import ExportRefused

        source = self.sources["dxf"]
        junk = self.out / "junk"
        junk.mkdir()
        (junk / "notes.txt").write_text("mine", encoding="utf-8")
        (self.base / "notes.txt").write_text("mine", encoding="utf-8")
        cases = {
            "holds other files and no manifest.json": lambda: api.bundle(source, junk),
            "is no CAD file": lambda: api.bundle(self.base / "notes.txt", self.out / "notes"),
            "no document": lambda: api.bundle(self.base / "gone.stl", self.out / "gone"),
        }
        for words, writing in cases.items():
            with self.subTest(refusal=words):
                with self.assertRaises(ExportRefused) as refused:
                    writing()
                self.assertIn(words, str(refused.exception))
        self.assertEqual(self.files(junk), {"notes.txt"})
        self.assertFalse((self.out / "notes").exists() or (self.out / "gone").exists())
        # A view bundle is no export: a .view destination is refused as any other unknown suffix, by the library
        # and by the command, and nothing is written.
        with self.assertRaisesRegex(ExportRefused, r"^pair\.view: an export is one of "):
            xbf.export(self.sources["model"], self.out / "pair.view")
        done = engine_daemon.run([sys.executable, "-m", "cad_server.cli", "export", str(self.sources["model"]),
                                  str(self.out / "said.view"), "--json"], env=self.env)
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("said.view: an export is one of ", json.loads(done.stdout)["error"])
        self.assertFalse((self.out / "pair.view").exists() or (self.out / "said.view").exists())


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); the class still names its own engine folder.
    engine_daemon.isolate(unittest.addModuleCleanup, started=False)


if __name__ == "__main__":
    unittest.main()
