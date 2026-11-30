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
        self.assertEqual((listed["urdf"], listed["packages"], listed["references"], listed["leftOut"]), (None, {}, {}, []))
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
        self.assertEqual([entry["name"] for entry in listed["files"]],
                         ["src/arm-description-main/urdf/arm.urdf", "src/arm-description-main/meshes/head.stl"])
        self.assertEqual(listed["packages"], {"arm_description": "src/arm-description-main"})
        absolute = (package / "meshes" / "head.stl").as_posix()
        urdf.write_bytes(ARM_URDF.replace("MESH", absolute).encode("utf-8"))
        listed = self.server.listing(urdf)
        self.assertEqual(listed["references"], {absolute: "src/arm-description-main/meshes/head.stl"})
        self.assertIn("src/arm-description-main/meshes/head.stl", [entry["name"] for entry in listed["files"]])

    def test_a_mesh_a_share_leaves_out_is_left_out_and_said_and_never_sent(self) -> None:
        # A mesh named as an STL that is a link out of the robot's project -- to a STEP, a key, an STL -- or to a file
        # of another kind inside it, and one named by a path that leaves the project: a share's files leave each out
        # (``sharing.file_sources``), so its page's do too, and say why. A link to a mesh file inside the project is
        # the mesh it reaches, by the name the description gives it.
        outside = self.base / "outside"
        outside.mkdir()
        key, step, stl = outside / "id_ed25519", outside / "part.step", outside / "head.stl"
        key.write_bytes(SECRET)
        step.write_bytes(b"ISO-10303-21;\n" + SECRET)
        stl.write_bytes(STL + SECRET)
        cases = [(step, "meshes/head.stl", "link"), (key, "meshes/head.stl", "link"), (stl, "meshes/head.stl", "link"),
                 ("../tools/make.py", "meshes/head.stl", "link"), (None, "../../outside/head.stl", "outside"),
                 ("../real/head.stl", "meshes/head.stl", None)]
        for number, (target, named, why) in enumerate(cases):
            with self.subTest(target=str(target), named=named):
                folder = self.base / "linked" / f"arm{number}"
                (folder / "meshes").mkdir(parents=True)
                (folder / "tools").mkdir()
                (folder / "tools" / "make.py").write_bytes(b"print('code')\n" + SECRET)
                (folder / "real").mkdir()
                (folder / "real" / "head.stl").write_bytes(STL)
                urdf = robot(folder, named)
                if target is not None:
                    try:
                        # This platform's separator, as git makes a link: Windows follows none written with "/".
                        os.symlink(os.path.normpath(target), folder / "meshes" / "head.stl")
                    except (OSError, NotImplementedError) as error:  # Windows without the privilege or developer mode
                        self.skipTest(f"this platform makes no symbolic link here ({error})")
                listed = self.server.listing(urdf)
                names = [entry["name"] for entry in listed["files"]]
                if why is None:
                    self.assertEqual(names, ["arm.urdf", "meshes/head.stl"])
                    self.assertEqual(self.server.source(urdf, "meshes/head.stl")[2], STL)
                    continue
                self.assertEqual(names, ["arm.urdf"])
                (left,) = listed["leftOut"]
                self.assertEqual((left["reason"], left["name"]), (why, Path(os.path.relpath(
                    os.path.normpath(folder / named), folder)).as_posix()))
                self.assertTrue(left["said"].startswith("left out, "), left)
                for name in (left["name"], "meshes/head.stl", "tools/make.py"):
                    status, _headers, body = self.server.source(urdf, name)
                    self.assertEqual(status, 404, body)
                    self.assertNotIn(SECRET, body)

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
