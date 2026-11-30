"""What a share holds, judged as the file that would be read, and what an import writes, judged as a share of its kind
holds: ``cad share`` takes a file through a link only where the file it reaches is inside the files' root and of the
document's kind by its own name, reads what it judged once (never a pipe or a device), and sends the bytes it judged
or nothing; ``cad import`` writes only the assets of the share's kind and refuses a zip that holds anything else, a
hidden file or folder among them, a name twice as another system reads it, or more than it says. The links are made in
a temporary folder (a test that needs one is skipped where this platform makes none without a privilege: Windows
without its developer mode), and every secret is a temporary file this test writes.
"""

from __future__ import annotations

import os
import secrets
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests.python.packages.cad_server.test_share import STL, URDF, _sha, _write
from tests.python.support.paths import add_sources

add_sources()

BOARD = "(kicad_pcb (version 20241229))\n"
TABLE = ('(fp_lib_table (version 7)\n  (lib (name "lib")(type "KiCad")(uri "${KIPRJMOD}/lib.pretty")(options "")'
         '(descr ""))\n)\n')
FOOTPRINT = '(footprint "R")\n'


def _secret(path: Path) -> bytes:
    """A secret of this test's making, written at ``path``: what a share must never hold."""
    data = f"TOKEN=fabricated-{secrets.token_hex(16)}\n".encode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


class Linked(unittest.TestCase):
    """A temporary folder, and links made in it where this platform makes them."""

    def setUp(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-judged-")))
        self.addCleanup(shutil.rmtree, self.base, True)

    def link(self, path: Path, target: str, *, folder: bool = False) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(target, path, target_is_directory=folder)
        except (OSError, NotImplementedError) as error:  # Windows without the privilege or its developer mode
            self.skipTest(f"this platform makes no symbolic link here ({error})")
        return path

    def board(self) -> tuple[Path, bytes]:
        """A KiCad board's checkout, its footprint library ``lib.pretty`` beside it, a script in the checkout and a
        secret outside it: the reviewer's."""
        project = _write(self.base / "repo" / "board", {"b.kicad_pcb": BOARD, "fp-lib-table": TABLE,
                                                        "tool.py": "print('code')\n",
                                                        "lib.pretty/R.kicad_mod": FOOTPRINT})
        (project / ".git").mkdir()
        return project, _secret(self.base / "repo" / "secret.env")


class ShareTest(Linked):
    """``cad share``'s files, with no engine: each judged as the file it would read."""

    def assert_holds_none_of(self, found: Any, *data: bytes) -> None:
        digests = {_sha(each) for each in data}
        self.assertFalse([file.path for file in found.files if file.sha256 in digests])

    def test_a_footprint_that_is_a_link_to_code_or_a_secret_is_left_out_and_said(self) -> None:
        from cad_server import sharing
        from cad_server.cli.share import _notes

        project, secret = self.board()
        script = self.link(project / "lib.pretty" / "a.kicad_mod", "../tool.py")
        key = self.link(project / "lib.pretty" / "b.kicad_mod", "../../secret.env")
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["b.kicad_pcb", "fp-lib-table", "lib.pretty/R.kicad_mod"])
        self.assert_holds_none_of(found, secret, b"print('code')\n")
        self.assertEqual(sorted(found.left_out), [(str(script), "link"), (str(key), "link")])
        self.assertEqual(dict(found.links), {str(script): "tool.py", str(key): None})
        self.assertIsNone(sharing.forbidden(found))
        self.assertEqual(_notes(found, [], str(project / "b.kicad_pcb"))[1:], [
            "Left out, a link to a file that is not a design file of it inside the project (a share takes a link only "
            f"to one): {script} (to tool.py), {key} (to outside the project)"])

    def test_a_library_folder_that_is_a_link_is_judged_as_the_folder_it_reaches(self) -> None:
        from cad_server import sharing

        project, secret = self.board()
        shutil.rmtree(project / "lib.pretty")
        outside = _write(self.base / "elsewhere", {"R.kicad_mod": FOOTPRINT, "id_rsa": secret})
        library = self.link(project / "lib.pretty", str(outside), folder=True)
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["b.kicad_pcb", "fp-lib-table"])
        self.assertEqual((found.left_out, dict(found.links)), (((str(library), "link"),), {str(library): None}))
        self.assert_holds_none_of(found, secret)
        # A link to a folder inside the project is the folder it reaches, its files at the link's paths, each judged.
        os.unlink(library)
        _write(project, {"vendor/real.pretty/R.kicad_mod": FOOTPRINT, "vendor/real.pretty/x.kicad_mod": secret})
        self.link(project / "lib.pretty", "vendor/real.pretty", folder=True)
        self.link(project / "vendor" / "real.pretty" / "y.kicad_mod", str(self.base / "repo" / "secret.env"))
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["b.kicad_pcb", "fp-lib-table", "lib.pretty/R.kicad_mod",
                                                               "lib.pretty/x.kicad_mod"])
        self.assertEqual(dict(found.links), {str(project / "lib.pretty" / "y.kicad_mod"): None})

    def test_a_link_to_a_design_file_inside_the_project_goes_at_its_own_path(self) -> None:
        from cad_server import sharing

        project, _secret_ = self.board()
        self.link(project / "lib.pretty" / "C.kicad_mod", "R.kicad_mod")
        # Inside the project but no design file, or one in a hidden or a version control's folder: left out.
        _write(project, {".cache/old.kicad_mod": FOOTPRINT, ".git/x.kicad_mod": FOOTPRINT})
        for name, target in (("D", "../.cache/old.kicad_mod"), ("E", "../.git/x.kicad_mod"), ("F", "../b.kicad_pcb")):
            self.link(project / "lib.pretty" / f"{name}.kicad_mod", target)
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["b.kicad_pcb", "fp-lib-table", "lib.pretty/C.kicad_mod",
                                                               "lib.pretty/F.kicad_mod", "lib.pretty/R.kicad_mod"])
        self.assertEqual(dict(found.links), {str(project / "lib.pretty" / "D.kicad_mod"): ".cache/old.kicad_mod",
                                             str(project / "lib.pretty" / "E.kicad_mod"): ".git/x.kicad_mod"})

    def test_a_robots_mesh_that_is_a_link_is_judged_as_the_file_it_reaches(self) -> None:
        from cad_server import sharing

        robot = _write(self.base / "robot", {"arm.urdf": URDF, "meshes/base.stl": STL, "tools/make.py": "print(1)\n"})
        secret = _secret(self.base / "secret.env")
        shutil.rmtree(robot / "meshes")
        meshes = robot / "meshes"
        self.link(meshes / "base.stl", "../tools/make.py")
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual([file.path for file in found.files], ["arm.urdf"])
        self.assertEqual(dict(found.links), {str(meshes / "base.stl"): "tools/make.py"})
        os.unlink(meshes / "base.stl")
        self.link(meshes / "base.stl", str(self.base / "secret.env"))
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assert_holds_none_of(found, secret)
        self.assertEqual(dict(found.links), {str(meshes / "base.stl"): None})
        # A package's mesh folder that is a link into the workspace's sources, as a symlinked install makes one: the
        # meshes it reaches inside the files' root go, at the paths the description names.
        os.unlink(meshes / "base.stl")
        _write(robot, {"src/base.stl": STL})
        meshes.rmdir()
        self.link(meshes, "src", folder=True)
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual([file.path for file in found.files], ["arm.urdf", "meshes/base.stl"])

    def test_the_file_shared_through_a_link_is_judged_by_the_file_it_reaches(self) -> None:
        from cad_server._internal.cli_errors import Failure
        from cad_server.cli.share import _target

        secret = _secret(self.base / "secret.env")
        self.assertTrue(secret)
        link = self.link(self.base / "plate.step", str(self.base / "secret.env"))
        with self.assertRaisesRegex(Failure, r"plate\.step is a link to a file that is no STEP: share the file it "
                                             r"names, by its own name"):
            _target(str(link))
        real = _write(self.base, {"real.stl": STL}) / "real.stl"
        self.link(self.base / "other.stl", str(real))
        self.assertEqual(_target(str(self.base / "other.stl")), (str(real), "stl"))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "this platform makes no named pipe")
    def test_a_pipe_or_a_device_named_as_a_design_file_is_left_out_and_never_read(self) -> None:
        from cad_server import sharing

        project, _secret_ = self.board()
        os.mkfifo(project / "lib.pretty" / "pipe.kicad_mod")
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])  # it returns
        self.assertEqual(found.left_out, ((str(project / "lib.pretty" / "pipe.kicad_mod"), "special"),))
        if os.path.exists("/dev/zero"):
            self.link(project / "lib.pretty" / "zero.kicad_mod", "/dev/zero")
            found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
            self.assertIn((str(project / "lib.pretty" / "zero.kicad_mod"), "link"), found.left_out)

    def test_what_is_sent_is_what_was_judged_or_nothing(self) -> None:
        from cad_server import sharing

        project, secret = self.board()
        found = sharing.kicad_sources(str(project / "b.kicad_pcb"), "kicad_pcb", projects=[])
        footprint = next(file for file in found.files if file.path == "lib.pretty/R.kicad_mod")
        self.assertEqual(footprint.read(), FOOTPRINT.encode())
        # Replaced after it was judged, by a link to a secret or by other bytes: refused, never the bytes it holds now.
        os.unlink(project / "lib.pretty" / "R.kicad_mod")
        self.link(project / "lib.pretty" / "R.kicad_mod", "../../secret.env")
        with self.assertRaisesRegex(sharing.Unsharable, r"^lib\.pretty/R\.kicad_mod changed while it was shared: "
                                                        r"share it again$"):
            footprint.read()
        os.unlink(project / "lib.pretty" / "R.kicad_mod")
        (project / "lib.pretty" / "R.kicad_mod").write_bytes(secret)
        with self.assertRaisesRegex(sharing.Unsharable, r"changed while it was shared"):
            footprint.read()
        if hasattr(os, "mkfifo"):
            os.unlink(project / "lib.pretty" / "R.kicad_mod")
            os.mkfifo(project / "lib.pretty" / "R.kicad_mod")
            with self.assertRaisesRegex(sharing.Unsharable, r"changed while it was shared"):
                footprint.read()  # it returns: a pipe is never opened for its bytes

    def test_what_a_share_holds_is_judged_by_every_segment_of_its_path(self) -> None:
        from cad_server import sharing

        for path in (".git/x.step", ".claude/x.step", "a/.hidden/x.step", ".x.step", "x.py", "x.STEP.py", "run.sh",
                     "x.py.", "x.step:evil", "x.ѕtep", ".envrc", "AGENTS.md", ".vscode/tasks.json"):
            self.assertFalse(sharing.asset("step", path), path)
        for path in ("x.STEP", "a/b/x.stp", "x.py.step"):  # a name of the kind's, whatever its bytes (the docs say so)
            self.assertTrue(sharing.asset("step", path), path)


if __name__ == "__main__":
    unittest.main()
