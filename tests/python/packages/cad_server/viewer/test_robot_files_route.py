"""A robot's files as its page reads them, against a live server (``cad_server.viewer.robot_files``): ``GET
<api>/project`` lists them, ``GET <api>/source?name=`` sends one, and the document's version route answers the version
they are together, so a page that resolves a robot itself resolves it again when a mesh file or its URDF changes.

What it may read is what a share of the robot holds (``sharing.file_sources``) and nothing else: the description, an
SRDF's URDF and the mesh files a visual names, each by its path under the robot's project, a ROS package's by its
folder there and a file an absolute reference names by its path there too. A mesh named as an STL that is a link out
of the project (to a STEP, a key, an STL), a file of another kind, one a path leaves the project for: each is left out
and said why, never listed or sent, each denial asserting both the status and that the secret bytes are absent. The
robot's own reads are the page's: no route of the server resolves one.

The fixtures are written here, into a fresh temporary folder; nothing reads the sample corpus.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app

ARM_URDF = """<?xml version="1.0"?>
<robot name="arm">
  <link name="base"><visual><geometry><box size="0.4 0.4 0.1"/></geometry></visual></link>
  <link name="head"><visual><geometry><mesh filename="MESH"/></geometry></visual></link>
  <joint name="nod" type="revolute"><parent link="base"/><child link="head"/><origin xyz="0 0 0.2"/><axis xyz="0 1 0"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""
ARM_SRDF = "<robot name='arm'><group name='g'><link name='head'/></group></robot>"
SECRET = b"TOP-SECRET-BYTES"
STL = b"solid head\nendsolid head\n"


class Server:
    """A server of this test's own over ``base``, and no engine: its own engine folder, state and cache."""

    def __init__(self) -> None:
        # Resolved: a path the server names is the real one, which on macOS is /private/var where mkdtemp said /var.
        self.base = Path(os.path.realpath(tempfile.mkdtemp()))
        self._saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_ENGINE_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = str(self.base / folder)
        self.app = create_cad_app(host="127.0.0.1", port=0, dist_dir="")
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.app.port = self.port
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

    def request(self, target: str, method: str = "GET", body: bytes | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            headers = {"x-cad-viewer": "1", "content-type": "application/json"} if body is not None else {}
            conn.request(method, target, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read()
        finally:
            conn.close()

    def open(self, path) -> tuple[int, dict]:
        """``POST /api/v1/documents``: ``(status, answer)``."""
        status, _headers, body = self.request("/api/v1/documents", "POST", json.dumps({"path": str(path)}).encode())
        return status, json.loads(body)

    def api(self, path) -> str:
        status, opened = self.open(path)
        assert status == 201, opened
        return opened["api"]

    def listing(self, path) -> dict:
        status, _headers, body = self.request(f"{self.api(path)}/project")
        assert status == 200, body
        return json.loads(body)

    def source(self, path, name: str):
        return self.request(f"{self.api(path)}/source?name={quote(name, safe='')}")


def robot(folder: Path, mesh: str = "meshes/head.stl", name: str = "arm.urdf") -> Path:
    """A robot in ``folder`` (a checkout's root, the robot's project) whose head is the mesh ``mesh`` names."""
    (folder / ".git").mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(ARM_URDF.replace("MESH", mesh).encode("utf-8"))
    return folder / name


class RobotFilesTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = Server()
        cls.base = cls.server.base

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.close()


class ItListsAndSendsTheRobotsFiles(RobotFilesTestCase):
    def test_the_description_and_the_meshes_it_names_each_by_its_path_in_the_project(self) -> None:
        folder = self.base / "arm"
        (folder / "meshes").mkdir(parents=True)
        (folder / "meshes" / "head.stl").write_bytes(STL)
        (folder / "notes.txt").write_bytes(SECRET)
        urdf = robot(folder)
        listed = self.server.listing(urdf)
        self.assertEqual(listed["document"], "arm.urdf")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["arm.urdf", "meshes/head.stl"])
        stat = os.stat(folder / "meshes" / "head.stl")
        self.assertEqual(listed["files"][1], {"name": "meshes/head.stl", "version": f"{stat.st_mtime_ns}-{stat.st_size}",
                                              "bytes": stat.st_size})
        self.assertEqual((listed["urdf"], listed["packages"], listed["references"], listed["unsent"]), (None, {}, {}, []))
        status, headers, body = self.server.source(urdf, "meshes/head.stl")
        self.assertEqual((status, body), (200, STL))
        self.assertEqual(headers["x-cad-version"], f"{stat.st_mtime_ns}-{stat.st_size}")
        # A description is data, never a page: opened in the browser, its XML runs no script as the viewer.
        status, headers, _body = self.server.source(urdf, "arm.urdf")
        self.assertEqual((status, headers["x-content-type-options"]), (200, "nosniff"))
        self.assertIn("sandbox", headers["content-security-policy"])
        # A name the listing does not hold is sent by no other route either: the path opened is the listing's own.
        for name in ("notes.txt", "../arm/notes.txt", str(folder / "notes.txt"), "meshes/../notes.txt", ""):
            with self.subTest(name=name):
                status, _headers, body = self.server.source(urdf, name)
                self.assertEqual(status, 404, body)
                self.assertNotIn(SECRET, body)
        # The robot's reads are the page's: the server resolves none.
        for gone in ("structure", "parts/" + "0" * 64):
            with self.subTest(route=gone):
                status, _headers, body = self.server.request(f"{self.server.api(urdf)}/{gone}")
                self.assertEqual(status, 404)
                self.assertIn("project, source", json.loads(body)["hint"])

    def test_an_srdf_lists_its_urdf_and_one_that_pairs_with_none_the_urdfs_beside_it(self) -> None:
        folder = self.base / "planned"
        (folder / "meshes").mkdir(parents=True)
        (folder / "meshes" / "head.stl").write_bytes(STL)
        robot(folder)
        (folder / "arm.srdf").write_bytes(ARM_SRDF.encode("utf-8"))
        listed = self.server.listing(folder / "arm.srdf")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["arm.srdf", "arm.urdf", "meshes/head.stl"])
        self.assertEqual(listed["urdf"], "arm.urdf")
        # An SRDF no URDF pairs with: the .urdf files beside it, so its page says which robot each is.
        (folder / "lonely.srdf").write_bytes(b"<robot name='nobody'><group name='g'><link name='l'/></group></robot>")
        listed = self.server.listing(folder / "lonely.srdf")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["lonely.srdf", "arm.urdf"])
        self.assertIsNone(listed["urdf"])

    def test_a_package_mesh_names_its_package_folder_and_an_absolute_one_its_file(self) -> None:
        project = self.base / "ros"
        package = project / "src" / "arm-description-main"
        (package / "urdf").mkdir(parents=True)
        (package / "meshes").mkdir()
        (package / "meshes" / "head.stl").write_bytes(STL)
        (package / "package.xml").write_bytes(b"<package><name>arm_description</name></package>")
        urdf = robot(project, "package://arm_description/meshes/head.stl", "src/arm-description-main/urdf/arm.urdf")
        listed = self.server.listing(urdf)
        self.assertEqual([entry["name"] for entry in listed["files"]], ["arm.urdf", "../meshes/head.stl"])
        self.assertEqual(listed["packages"], {"arm_description": ".."})
        absolute = str(package / "meshes" / "head.stl")
        urdf.write_bytes(ARM_URDF.replace("MESH", absolute).encode("utf-8"))
        listed = self.server.listing(urdf)
        self.assertEqual(listed["references"], {absolute: "../meshes/head.stl"})
        self.assertEqual([entry["name"] for entry in listed["files"]], ["arm.urdf", "../meshes/head.stl"])

    def test_a_mesh_outside_the_robots_project_is_listed_and_sent_as_the_engine_reads_it(self) -> None:
        # What a share would leave out is the share's to leave out: this computer's page reads every mesh the engine
        # reads -- by an absolute path, by a path out of the robot's project, in a ROS package over it (an install's)
        # -- each by its path from the description's folder. A file a reference names that is no CAD file is named
        # (``unsent``) and never sent, nor is any name the listing does not hold.
        install = self.base / "install" / "share" / "arm_meshes"
        (install / "meshes").mkdir(parents=True)
        (install / "package.xml").write_bytes(b"<package><name>arm_meshes</name></package>")
        (install / "meshes" / "tip.stl").write_bytes(STL + b"tip")
        outside = self.base / "elsewhere"
        outside.mkdir()
        (outside / "head.stl").write_bytes(STL + b"head")
        project = install / "description"
        (project / "tools").mkdir(parents=True)
        (project / "tools" / "make.py").write_bytes(b"print('code')\n" + SECRET)
        links = "".join(f'<link name="l{index}"><visual><geometry><mesh filename="{mesh}"/></geometry></visual></link>'
                        for index, mesh in enumerate((str(outside / "head.stl"), "../../../../elsewhere/head.stl",
                                                      "package://arm_meshes/meshes/tip.stl", "tools/make.py")))
        (project / ".git").mkdir()  # the robot's project, which a share's files stay inside
        urdf = project / "arm.urdf"
        urdf.write_bytes(f'<robot name="arm">{links}</robot>'.encode("utf-8"))
        listed = self.server.listing(urdf)
        self.assertEqual([entry["name"] for entry in listed["files"]],
                         ["arm.urdf", "../../../../elsewhere/head.stl", "../meshes/tip.stl"])
        self.assertEqual((listed["packages"], listed["references"], listed["unsent"]),
                         ({"arm_meshes": ".."}, {str(outside / "head.stl"): "../../../../elsewhere/head.stl"}, ["tools/make.py"]))
        self.assertEqual(self.server.source(urdf, "../../../../elsewhere/head.stl")[2], STL + b"head")
        self.assertEqual(self.server.source(urdf, "../meshes/tip.stl")[2], STL + b"tip")
        for name in ("tools/make.py", "../package.xml", str(outside / "head.stl")):
            status, _headers, body = self.server.source(urdf, name)
            self.assertEqual(status, 404, body)
            self.assertNotIn(SECRET, body)
        # A share of it holds none of them: its files stay inside its project.
        from cad_server import sharing

        sources = sharing.file_sources(str(urdf), "urdf", projects=[])
        self.assertEqual([file.path for file in sources.files], ["arm.urdf"])
        self.assertEqual(sorted(why for _path, why in sources.left_out), ["kind", "outside", "outside"])

    def test_a_glbs_buffers_and_images_beside_it_are_listed_and_nothing_out_of_its_folder(self) -> None:
        folder = self.base / "glb"
        (folder / "meshes" / "textures").mkdir(parents=True)
        (folder / "meshes" / "hand.bin").write_bytes(b"\x00" * 8)
        (folder / "meshes" / "textures" / "skin.png").write_bytes(b"\x89PNG")
        (folder / "secret.bin").write_bytes(SECRET)
        (folder / "meshes" / "notes.txt").write_bytes(SECRET)
        document = {"asset": {"version": "2.0"}, "buffers": [{"uri": "hand.bin", "byteLength": 8}, {"uri": "../secret.bin"},
                                                             {"uri": "data:application/octet-stream;base64,AAAA"}],
                    "images": [{"uri": "textures/skin.png"}, {"uri": "notes.txt"}]}
        text = json.dumps(document).encode("utf-8")
        text += b" " * (-len(text) % 4)
        (folder / "meshes" / "hand.glb").write_bytes(b"glTF" + (2).to_bytes(4, "little") + (20 + len(text)).to_bytes(4, "little")
                                                     + len(text).to_bytes(4, "little") + b"JSON" + text)
        urdf = robot(folder, "meshes/hand.glb")
        listed = self.server.listing(urdf)
        self.assertEqual([entry["name"] for entry in listed["files"]],
                         ["arm.urdf", "meshes/hand.bin", "meshes/hand.glb", "meshes/textures/skin.png"])
        self.assertEqual(self.server.source(urdf, "meshes/hand.bin")[2], b"\x00" * 8)
        for name in ("secret.bin", "meshes/notes.txt", "../secret.bin"):
            status, _headers, body = self.server.source(urdf, name)
            self.assertEqual(status, 404, body)
            self.assertNotIn(SECRET, body)

    def test_a_robot_directly_in_the_home_folder_is_read_from_its_own_folder(self) -> None:
        # No share holds a robot in the home folder itself; this computer's page reads it all the same.
        home = self.base / "home"
        (home / "meshes").mkdir(parents=True)
        (home / "meshes" / "head.stl").write_bytes(STL)
        urdf = robot(home)
        (home / ".git").rmdir()
        from unittest import mock

        from cad_server import sharing

        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            self.assertEqual(os.path.realpath(os.path.expanduser("~")), os.path.realpath(home))
            listed = self.server.listing(urdf)
            with self.assertRaisesRegex(sharing.Unsharable, "home folder"):
                sharing.file_sources(str(urdf), "urdf", projects=[])
        self.assertEqual([entry["name"] for entry in listed["files"]], ["arm.urdf", "meshes/head.stl"])
        self.assertEqual(self.server.source(urdf, "meshes/head.stl")[2], STL)

    def test_the_version_together_moves_when_a_mesh_changes_and_a_wait_answers_it(self) -> None:
        folder = self.base / "live"
        (folder / "meshes").mkdir(parents=True)
        (folder / "meshes" / "head.stl").write_bytes(STL)
        urdf = robot(folder)
        status, opened = self.server.open(urdf)
        self.assertEqual(status, 201, opened)
        first = self.server.listing(urdf)["version"]
        status, _headers, body = self.server.request(f"/api/v1/documents/{opened['id']}/version?after={first}&wait=0")
        self.assertEqual((status, json.loads(body)["version"]), (200, first))
        # The mesh written again, with other bytes: the version together is another, which a wait answers at once.
        (folder / "meshes" / "head.stl").write_bytes(STL + b"\n")
        deadline = time.monotonic() + 10
        while self.server.listing(urdf)["version"] == first and time.monotonic() < deadline:
            time.sleep(0.05)
        moved = self.server.listing(urdf)["version"]
        self.assertNotEqual(moved, first)
        status, _headers, body = self.server.request(f"/api/v1/documents/{opened['id']}/version?after={first}&wait=5")
        self.assertEqual((status, json.loads(body)), (200, {"version": moved, "building": None, "failed": None,
                                                           "progress": None, "parameters": None}))


class ItRefuses(RobotFilesTestCase):
    def test_a_ref_this_route_will_not_take(self) -> None:
        for ref, expected in (("", "absolute path"), ("arm.urdf", "not an absolute path")):
            with self.subTest(ref=ref):
                status, answer = self.server.open(ref)
                self.assertEqual(status, 400, answer)
                self.assertIn(expected, answer["error"])
        # A mesh is no robot: its id under a robot's kind is a 404 naming its own.
        (self.base / "part.stl").write_bytes(STL)
        status, mesh = self.server.open(self.base / "part.stl")
        self.assertEqual(status, 201, mesh)
        status, _headers, body = self.server.request(f"/api/v1/documents/urdf/{mesh['id']}/project")
        self.assertEqual((status, json.loads(body)["error"]), (404, f"{mesh['id']} is a stl"))
        status, answer = self.server.open(self.base / "absent.urdf")
        self.assertEqual((status, answer["error"]), (404, f"no CAD file at {self.base / 'absent.urdf'}"))

    def test_a_description_gone_since_it_was_opened_is_a_404(self) -> None:
        folder = self.base / "gone"
        folder.mkdir()
        urdf = robot(folder)
        api = self.server.api(urdf)
        urdf.unlink()
        status, _headers, body = self.server.request(f"{api}/project")
        self.assertEqual(status, 404, body)


if __name__ == "__main__":
    unittest.main()
