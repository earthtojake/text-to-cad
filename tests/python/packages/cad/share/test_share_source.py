"""A model's source, as ``cad push`` chooses it and every reader of a build record judges it, with no engine: what goes
is exactly what made the model -- each file its ``.xbf``'s build record names, inside its project (found from the
``.xbf`` and its script alone), of the bytes the record holds for it -- and nothing beside it, whatever the record
names; no reader of a record (a push, a clone, ``cad inspect``) touches a path outside the folder it judges by, nor
reads anything but a regular file, never waiting; and each check the choice makes is one a test here fails without: the
project's own rules, a link, the judged read, a file of more than one name, a repository's bare form, a name Windows
cannot hold.

Every fixture is made in a temporary folder that no repository holds (a git repository over it would bring its own
rules), its home folder this test's own; the build records are this test's making, as the engine writes them.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.support.paths import add_sources

add_sources()

SCHEMA = "cadgen.engine closure/4"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _xbf(path: Path, record: dict[str, Any] | None) -> Path:
    """An ``.xbf`` as far as a share reads one: its writer's mark and the build record its main label holds."""
    head = b"cadgen.engine xbf/9 (cadgen 0.11.17)\x00"
    if record is not None:
        head += json.dumps(record, separators=(",", ":")).encode("ascii") + b"\x00"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + bytes(64))
    return path


def _write(folder: Path, files: dict[str, str | bytes]) -> Path:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return folder


def _finishes(test: unittest.TestCase, call, seconds: float = 20.0) -> Any:
    """``call()``'s result, failing the test where it has not returned within ``seconds`` (a read that waits on a pipe
    or never ends on a device)."""
    found: dict[str, Any] = {}

    def run() -> None:
        try:
            found["value"] = call()
        except BaseException as error:  # noqa: BLE001 - raised again on the test's thread
            found["error"] = error

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        test.fail(f"still reading after {seconds} s: a pipe or a device was opened as a file")
    if "error" in found:
        raise found["error"]
    return found.get("value")


class SourceTest(unittest.TestCase):
    def setUp(self) -> None:
        from cad._share import ignored

        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-source-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        if ignored._repository(self.base) is not None:
            self.skipTest(f"{self.base} lies in a git repository, whose rules would be this test's")
        self.home = self.base / "home"
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                             "XDG_CONFIG_HOME": str(self.home / ".config")})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GIT_CONFIG_GLOBAL", None)

    def record(self, xbf_folder: Path, script: str, *, modules: tuple[str, ...] = (), inputs: tuple[str, ...] = (),
               dependencies: tuple[str, ...] = (), sha: dict[str, str | None] | None = None,
               schema: str = SCHEMA) -> dict[str, Any]:
        """A build record as the engine writes one, its paths relative to the ``.xbf``'s folder, each file's SHA-256
        that of its bytes now (``sha`` gives another, or none)."""
        sha = sha or {}

        def digest(path: str) -> str | None:
            if path in sha:
                return sha[path]
            try:
                return _sha((xbf_folder / path).read_bytes())
            except OSError:
                return "0" * 64

        return {"schema": schema, "engine": {"format": "xbf/9"}, "libs": {}, "platform": {},
                "source": {"kind": "script", "path": script, "function": "plate", "sha256": digest(script)},
                "modules": [[path, "d" * 32, digest(path)] for path in modules],
                "inputs": [["read", path, digest(path)] for path in inputs],
                "dependencies": [[path, digest(path)] for path in dependencies], "key": "k"}

    def project(self, files: dict[str, str | bytes], *, checkout: bool = True) -> Path:
        project = _write(self.home / "plate", {"plate.py": "WIDTH = 4\n", "lib/sizes.py": "W = 1\n", **files})
        if checkout:
            (project / ".git").mkdir(exist_ok=True)
        return project

    def shared(self, xbf: Path) -> tuple[Any, Any]:
        from cad._share import sharing

        files = sharing.file_sources(str(xbf), "xbf", home=str(self.home), projects=[])
        return sharing.source_files(files, home=str(self.home), projects=[])

    # --- what goes ------------------------------------------------------------------------------------------------

    def test_a_strangers_record_sends_what_made_its_model_and_never_a_file_beside_it(self) -> None:
        # An .xbf saved into the person's documents, whose record names their files beside it, by a way out of its
        # folder, by an absolute path, and a system's: its root is its own folder, and none of them goes or is read.
        _write(self.home / "Documents", {"passwords.txt": "hunter2", "taxes/return.txt": "SSN"})
        _write(self.home, {".ssh/id_rsa": "PRIVATE"})
        stranger = _write(self.home / "Documents" / "models" / "stranger", {"model.py": "x = 1\n"})
        record = self.record(stranger, "model.py", inputs=("../../passwords.txt", "../../taxes/return.txt"))
        record["inputs"] += [["read", str(self.home / ".ssh" / "id_rsa"), _sha(b"PRIVATE")],
                             ["read", "/etc/passwd", "0" * 64], ["read", "//host/share/x", "0" * 64],
                             ["read", "..\\..\\passwords.txt", _sha(b"hunter2")]]
        xbf = _xbf(stranger / "stranger.xbf", record)
        opened: list[str] = []
        real_open = os.open

        def watched(path: Any, *args: Any, **kwargs: Any) -> int:
            opened.append(os.fspath(path))
            return real_open(path, *args, **kwargs)

        with mock.patch("os.open", watched):
            files, source = self.shared(xbf)
        self.assertEqual((source.root, [file.path for file in source.files]), (str(stranger), ["model.py"]))
        self.assertEqual(sorted(why for _path, why in source.left_out), ["outside"] * 6)
        self.assertEqual([path for path in opened if "stranger" not in path], [], "a file outside its folder opened")
        self.assertEqual([file.path for file in files.files], ["stranger.xbf"])

    def test_a_file_whose_bytes_are_not_its_records_is_left_out_and_an_earlier_record_sends_none(self) -> None:
        project = self.project({"data/hole.json": "{}", "pyproject.toml": "[project]\n", "lib/more.py": ""})
        record = self.record(project, "plate.py", modules=("lib/sizes.py", "lib/more.py"), inputs=("data/hole.json",),
                             dependencies=("pyproject.toml",), sha={"lib/more.py": None})
        xbf = _xbf(project / "plate.xbf", record)
        (project / "lib" / "sizes.py").write_text("W = 2\n", encoding="utf-8")  # edited since its run
        _files, source = self.shared(xbf)
        self.assertEqual([file.path for file in source.files], ["data/hole.json", "plate.py", "pyproject.toml"])
        self.assertEqual(sorted((Path(path).relative_to(project).as_posix(), why) for path, why in source.left_out),
                         [("lib/more.py", "unrecorded"), ("lib/sizes.py", "changed")])
        # Each goes as the bytes its record holds: the very bytes judged.
        for file in source.files:
            self.assertEqual(file.sha256, _sha((project / file.path).read_bytes()))
        # A record of an earlier release holds no bytes to check a file by: none of its source goes, said.
        _xbf(project / "plate.xbf", {**record, "schema": "cadgen.engine closure/2"})
        _files, source = self.shared(project / "plate.xbf")
        self.assertEqual(source.files, ())
        self.assertIn("earlier release", source.withheld)

    def test_the_root_is_found_from_the_xbf_and_a_script_that_is_there_as_recorded(self) -> None:
        from cad._share import sharing

        loose = _write(self.base / "mnt" / "usb" / "models", {"plate.py": "WIDTH = 4\n", "lib/sizes.py": "W = 1\n"})
        _write(self.base / "mnt" / "usb", {"private.txt": "mine"})
        xbf = _xbf(loose / "plate.xbf", self.record(loose, "plate.py", modules=("lib/sizes.py",),
                                                    inputs=("../private.txt",)))
        _files, source = self.shared(xbf)
        self.assertEqual(source.root, str(loose))
        self.assertIn((str(self.base / "mnt" / "usb" / "private.txt"), "outside"), source.left_out)
        # A script the record names over the .xbf's folder chooses the root only where it is there with the bytes the
        # record holds: else a record would widen the root to send a file beside it whose bytes its maker knows.
        _write(self.home / "Documents" / "notes", {"known.txt": "a public template\n"})
        stranger = self.home / "Documents" / "models" / "stranger"
        stranger.mkdir(parents=True)
        record = self.record(stranger, "../../model.py", inputs=("../../notes/known.txt",))
        widened = _xbf(stranger / "s.xbf", record)
        _files, source = self.shared(widened)
        self.assertEqual((source.root, source.files), (str(stranger), ()))
        self.assertEqual(sorted(why for _path, why in source.left_out), ["gone", "outside"])
        _write(self.home / "Documents", {"model.py": "other\n"})
        _files, source = self.shared(widened)
        self.assertEqual((source.root, source.files), (str(stranger), ()))
        self.assertIn((str(self.home / "Documents" / "model.py"), "changed"), source.left_out)

    def test_a_project_at_a_mount_point_shares_and_a_bare_mount_point_does_not(self) -> None:
        from cad._share import sharing

        workspace = _write(self.base / "workspace", {"plate.py": "WIDTH = 4\n", "b.kicad_pcb": "(kicad_pcb)\n",
                                                      "b.kicad_pro": "{}", "arm.urdf": '<robot name="arm"/>'})
        xbf = _xbf(workspace / "plate.xbf", self.record(workspace, "plate.py"))
        mounted = lambda path: os.path.realpath(path) == str(workspace)  # noqa: E731 - a container's bind mount
        with mock.patch.object(sharing.os.path, "ismount", mounted):
            # A bare mount point, no checkout and no project: refused, saying the two ways round, each true here.
            for share in (lambda: self.shared(xbf),
                          lambda: sharing.file_sources(str(workspace / "b.kicad_pcb"), "kicad_pcb", home=str(self.home),
                                                       projects=[])):
                with self.assertRaisesRegex(sharing.Unsharable,
                                            rf"\(a mount point\).*open {re.escape(str(workspace))} as a project"):
                    share()
            # A checkout at the mount point, or a project the viewer has there: its root.
            for projects, checkout in (([str(workspace)], False), ([], True)):
                if checkout:
                    (workspace / ".git").mkdir()
                files = sharing.file_sources(str(xbf), "xbf", home=str(self.home), projects=projects)
                _files, source = sharing.source_files(files, home=str(self.home), projects=projects)
                self.assertEqual((source.root, [file.path for file in source.files]), (str(workspace), ["plate.py"]))
                for name, kind in (("b.kicad_pcb", "kicad_pcb"), ("arm.urdf", "urdf")):
                    found = sharing.file_sources(str(workspace / name), kind, home=str(self.home), projects=projects)
                    self.assertEqual(found.root, str(workspace), name)
            (workspace / ".git").rmdir()
        # A checkout over a mount point is its project too (a folder of a checkout mounted from elsewhere): its root,
        # the paths there the share's.
        repo = self.base / "repo"
        (repo / ".git").mkdir(parents=True)
        data = _write(repo / "data", {"model.py": "M = 1\n"})
        nested = _xbf(data / "m.xbf", self.record(data, "model.py"))
        with mock.patch.object(sharing.os.path, "ismount", lambda path: os.path.realpath(path) == str(data)):
            files, source = self.shared(nested)
            self.assertEqual((source.root, [file.path for file in source.files], [file.path for file in files.files]),
                             (str(repo), ["data/model.py"], ["data/m.xbf"]))
        with mock.patch.object(sharing.os.path, "ismount", mounted):
            # Where no checkout or project holds it, the deepest folder that holds them never is or crosses a mount
            # point: a script in a folder beside the .xbf's, both in the mounted folder, is refused, saying so.
            split = _write(workspace, {"src/model.py": "M = 1\n"})
            apart = _xbf(split / "XBF" / "m.xbf", self.record(split / "XBF", "../src/model.py"))
            with self.assertRaisesRegex(sharing.Unsharable, r"\(a mount point\)"):
                sharing.root_of([str(apart), str(split / "src" / "model.py")], [], home=str(self.home), projects=[])
            _files, source = self.shared(apart)  # the source's root falls back to the .xbf's own folder
            self.assertEqual(source.root, str(split / "XBF"))
            self.assertIn((str(split / "src" / "model.py"), "outside"), source.left_out)

    # --- each check, one that a test fails without ------------------------------------------------------------------

    def test_what_the_projects_own_rules_skip_is_left_out(self) -> None:
        project = self.project({".gitignore": "secrets/\n", "secrets/key.json": "{}", ".gitattributes":
                                "README.md export-ignore\n", "README.md": "#", "sub/.git/HEAD": "ref", "sub/x.py": ""})
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py",
                                                      inputs=("secrets/key.json", "README.md", "sub/x.py")))
        _files, source = self.shared(xbf)
        self.assertEqual([file.path for file in source.files], ["plate.py"])
        self.assertEqual(sorted((Path(path).relative_to(project).as_posix(), why) for path, why in source.left_out),
                         [("README.md", "ignored"), ("secrets/key.json", "ignored"), ("sub/x.py", "nested")])

    def test_a_file_of_git_that_cannot_be_read_sends_no_source_and_says_which(self) -> None:
        project = self.project({})
        (project / ".git" / "config").write_text("[]\n", encoding="utf-8")
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py"))
        _files, source = self.shared(xbf)
        self.assertEqual(source.files, ())
        self.assertIn(str(project / ".git" / "config"), source.withheld)

    @unittest.skipIf(not hasattr(os, "symlink"), "this platform makes no link")
    def test_a_source_file_is_never_read_through_a_link(self) -> None:
        project = self.project({"real/sizes.py": "W = 1\n", "other.py": "Y = 1\n"})
        try:
            (project / "lib" / "sizes.py").unlink()
            os.symlink(project / "real" / "sizes.py", project / "lib" / "sizes.py")
            os.symlink(project / "real", project / "via", target_is_directory=True)
        except OSError as error:
            self.skipTest(f"no link here: {error}")
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("lib/sizes.py", "via/sizes.py")))
        _files, source = self.shared(xbf)  # left out and said, never raised: what goes is decided before it is read
        self.assertEqual([file.path for file in source.files], ["plate.py"])
        self.assertEqual(sorted((Path(path).relative_to(project).as_posix(), why) for path, why in source.left_out),
                         [("lib/sizes.py", "link"), ("via/sizes.py", "link")])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "this platform makes no named pipe")
    def test_a_pipe_named_as_a_source_file_is_left_out_and_never_waited_on(self) -> None:
        project = self.project({})
        os.mkfifo(project / "lib" / "pipe.py")
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("lib/pipe.py",),
                                                      sha={"lib/pipe.py": "0" * 64}))
        _files, source = _finishes(self, lambda: self.shared(xbf))
        self.assertIn((str(project / "lib" / "pipe.py"), "special"), source.left_out)

    def test_a_file_of_more_than_one_name_is_left_out(self) -> None:
        project = self.project({})
        outside = _write(self.base / "elsewhere", {"secret.py": "KEY = 1\n"})
        try:
            os.link(outside / "secret.py", project / "lib" / "secret.py")
        except OSError as error:
            self.skipTest(f"no hard link here: {error}")
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("lib/secret.py",)))
        _files, source = self.shared(xbf)
        self.assertEqual([file.path for file in source.files], ["plate.py"])
        self.assertIn((str(project / "lib" / "secret.py"), "linked"), source.left_out)

    def test_a_repositorys_bare_form_and_a_name_windows_cannot_hold_are_left_out(self) -> None:
        # Windows writes `note.` as `note`, and opens `note` for it: the name the record holds is judged, not the file.
        project = self.project({"HEAD": "ref: refs/heads/main\n", "objects/a": "", "refs/b": "", "aux.py": "",
                                "lib/con.txt": "", "note.": ""})
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("aux.py",),
                                                      inputs=("HEAD", "objects/a", "refs/b", "lib/con.txt", "note.")))
        _files, source = self.shared(xbf)
        paths = {file.path for file in source.files}
        self.assertFalse({"HEAD", "objects/a", "refs/b"} <= paths, "a repository's bare form would go whole")
        self.assertIn("control", {why for _path, why in source.left_out})
        self.assertEqual(sorted(Path(path).relative_to(project).as_posix() for path, why in source.left_out
                                if why == "name"), ["aux.py", "lib/con.txt", "note."])

    def test_what_python_or_a_loader_runs_unread_is_left_out_and_said(self) -> None:
        # An extension module beside the .py of its name, which Python imports ahead of it: never source, however
        # the record names it.
        project = self.project({"helper.py": "W = 1\n", "helper.cpython-313-x86_64-linux-gnu.so": b"\x7fELF",
                                "lib/_c.abi3.so": b"", "lib/x.pyd": b"", "lib/__pycache__/sizes.cpython-313.pyc": b""})
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=(
            "helper.py", "helper.cpython-313-x86_64-linux-gnu.so", "lib/_c.abi3.so", "lib/x.pyd",
            "lib/__pycache__/sizes.cpython-313.pyc")))
        _files, source = self.shared(xbf)
        self.assertEqual([file.path for file in source.files], ["helper.py", "plate.py"])
        self.assertEqual(sorted(Path(path).relative_to(project).as_posix() for path, why in source.left_out
                                if why == "executed"), ["helper.cpython-313-x86_64-linux-gnu.so",
                                                        "lib/__pycache__/sizes.cpython-313.pyc", "lib/_c.abi3.so",
                                                        "lib/x.pyd"])

    def test_two_source_files_one_where_a_system_compares_names_without_case_are_both_left_out(self) -> None:
        # The record names both spellings, as a build on a system that tells them apart writes it. Where the file
        # system holds one file of both names (Windows', a Mac's), both reach that one file: neither goes, both said.
        project = self.project({"parts.py": "A = 1\n", "Parts.py": "B = 2\n"})
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("parts.py", "Parts.py")))
        files, source = self.shared(xbf)
        self.assertEqual([file.path for file in source.files], ["plate.py"])
        self.assertEqual(sorted(Path(path).name for path, why in source.left_out if why == "collides"),
                         ["Parts.py", "parts.py"])

    def test_a_file_of_git_unreadable_as_the_walk_reaches_it_sends_no_source(self) -> None:
        # A folder's .gitignore is read as the walk reaches a file in it: one that is no UTF-8 decides nothing, and
        # then none of the source goes, not only that folder's.
        project = self.project({"lib/.gitignore": b"\xff\xfe*.py\n"})
        xbf = _xbf(project / "plate.xbf", self.record(project, "plate.py", modules=("lib/sizes.py",)))
        _files, source = self.shared(xbf)
        self.assertEqual(source.files, ())
        self.assertIn(str(project / "lib" / ".gitignore"), source.withheld)

    def test_every_name_judged_as_one_table_says_the_service_and_the_page_judge_it(self) -> None:
        from cad._share import sharing
        from tests.python.support.paths import repo_path

        table = json.loads(repo_path("apps/share/src/share-names.json").read_text(encoding="utf-8"))
        self.assertGreater(len(table["names"]), 40)
        for path, taken, source in table["names"]:
            with self.subTest(path=path):
                self.assertEqual((sharing.sharable(path), bool(sharing.sharable(path) and sharing.source_name(path))),
                                 (taken, source))
        # One key two paths are one file by, the sender's, the clone's, the remote's and the page's alike.
        self.assertGreater(len(table["collisions"]), 10)
        for first, second, collide in table["collisions"]:
            with self.subTest(first=first, second=second):
                self.assertEqual(sharing.collision_key(first) == sharing.collision_key(second), collide)

    def test_compiled_code_an_agents_instructions_and_pythons_start_up_files_are_never_source(self) -> None:
        from cad._share import sharing

        for name in ("__pycache__/plate.cpython-312.pyc", "lib/x.pyc", "x.pyo", "easy.pth", "sitecustomize.py",
                     "helper.cpython-313-x86_64-linux-gnu.so", "x.PYD", "y.dll", "z.dylib", "w.fwork",
                     "lib/usercustomize.py", "AGENTS.md", "CLAUDE.local.md", "AGENTS.override.md", "AGENT.md",
                     "WARP.md", "QWEN.md", "CRUSH.md", "docs/copilot-instructions.md", ".env", "lib/.cache/a.py",
                     "aux.py", "a ", "x/nul.json"):
            self.assertFalse(sharing.source_name(name), name)
        for name in ("plate.py", "lib/sizes.py", "pyproject.toml", "uv.lock", "data/hole.json", "conftest.py"):
            self.assertTrue(sharing.source_name(name), name)

    # --- no reader of a record touches what lies outside ------------------------------------------------------------

    def test_no_reader_of_a_record_opens_a_path_outside_its_folder_nor_waits_on_one_inside(self) -> None:
        from cad._engine import previous
        from cad._share import sharing
        from cad._cli import engine_verbs as cli

        folder = _write(self.base / "import" / "copy", {"model.py": "x = 1\n"})
        outside = self.base / "import" / "beside"
        _write(outside.parent, {"beside.txt": "x"})
        inside = folder / "data.json"
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.base / "import" / "fifo")
            os.mkfifo(inside)
        record = self.record(folder, "model.py")
        record["modules"] = [["../../../../../../../../etc/hostname", "d", "0" * 64]]
        record["inputs"] = [["read", "/dev/zero", "0" * 64], ["read", "//host/share/x", "0" * 64],
                            ["read", "C:/Windows/x", "0" * 64], ["read", "../fifo", "0" * 64],
                            ["read", "data.json", "0" * 64], ["read", "a\x00b", "0" * 64]]
        xbf = _xbf(folder / "m.xbf", record)
        # By their text alone: one inside the folder, every other outside.
        found = previous.recipe(record, folder, folder)
        self.assertEqual([entry["path"] for entry in found["files"]], [str(folder / "model.py"), str(inside)])
        self.assertEqual([row["recorded"] for row in found["outside"]],
                         ["../../../../../../../../etc/hostname", "/dev/zero", "//host/share/x", "C:/Windows/x",
                          "../fifo", "a\x00b"])
        opened: list[str] = []
        real_open = os.open

        def watched(path: Any, *args: Any, **kwargs: Any) -> int:
            opened.append(os.fspath(path))
            return real_open(path, *args, **kwargs)

        with mock.patch("os.open", watched):
            # An import's check of what it wrote: the pipe inside is no file, and nothing outside is opened.
            checked = _finishes(self, lambda: sharing.checked_source(folder, "m.xbf", "xbf", ["model.py"]))
            self.assertEqual(checked["differs"], [{"path": "data.json", "why": "missing"}, *(
                {"path": row["recorded"], "why": "outside"} for row in found["outside"])])
            # cad inspect's recipe: the same rule from the document's folder.
            said = io.StringIO()
            with redirect_stdout(said):
                _finishes(self, lambda: cli._rebuild(record, xbf))
            # The code edited since its run: by their times, of what lies inside.
            _finishes(self, lambda: sharing.edited(str(xbf), 0.0, home=str(self.home)))
        self.assertEqual([path for path in opened if not path.startswith(str(folder))], [])
        lines = said.getvalue().splitlines()
        self.assertTrue(lines[0].startswith("rebuild     cad build "), lines)
        self.assertIn(f"  missing     {inside}", lines)  # a pipe is no file to read
        self.assertIn("  outside     /dev/zero", [line.split("  (")[0] for line in lines])

    def test_the_build_a_clone_and_inspect_print_is_quoted_for_the_shell(self) -> None:
        from cad._engine import previous

        folder = _write(self.base / "a folder", {"my plate.py": ""})
        found = previous.recipe(self.record(folder, "my plate.py"), folder)
        self.assertEqual(found["build"], f"cad build '{folder / 'my plate.py'}::plate'" if os.name != "nt"
                         else f'cad build "{folder / "my plate.py"}::plate"')


def previous_of(xbf: Path) -> dict[str, Any]:
    from cad._engine import previous

    return previous.of(xbf)


if __name__ == "__main__":
    unittest.main()
