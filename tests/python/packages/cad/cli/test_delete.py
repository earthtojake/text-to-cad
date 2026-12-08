"""``cad delete PATH [--json]`` (``cad._cli.delete``): what this computer keeps of a file, or of a project, forgotten,
and nothing of the person's deleted.

A file the home lists leaves Recents and Starred with its entry of the library, the ids its builds said and the
cache's folder of it, and its bytes are as they were; a project's own folder is forgotten as a project, its files in
Recents as before; anything else names nothing this computer knows and is refused in one line (exit 2), a link by
name. The viewer that runs forgets it for the command; where none answers, or one that does not know the request, the
command does, and starts none."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

add_sources()

from cad._cli import delete, list_  # noqa: E402
from cad._engine import client, record  # noqa: E402
from cad._engine.ids import file_id  # noqa: E402
from cad._state.folder import file_version  # noqa: E402
from cad._viewer import home  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
ROW_KEYS = ["id", "kind", "name", "path", "project", "folder", "gone", "version", "size", "updated", "opened",
            "starred", "picture", "parts"]


def run(*argv: str, command=delete) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = command.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def slashed(path) -> str:
    """A path as a row spells it: ``/`` between its names on every system."""
    return str(path).replace(os.sep, "/")


def listed(place: str = "recents") -> list[str]:
    """The names ``cad list`` lists of ``place``."""
    return [row["name"] for row in json.loads(run(place, "--json", command=list_)[1])["rows"]]


class DeleteCase(unittest.TestCase):
    """A home of this test's own: a project (``work``) and a file in none, each opened by a page."""

    def home(self) -> None:
        self.work = self.root / "work"
        self.arm, self.gear = self.file("work/parts/arm.stl"), self.file("work/parts/gear.step")
        self.plate = self.file("loose/plate.stl")
        self.state = home.State()
        self.project = self.state.projects.add(str(self.work))[0]
        for path in (self.arm, self.gear, self.plate):
            self.state.library.opened(path)

    def file(self, name: str, data: bytes = b"solid t\nendsolid t\n") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def files(self) -> dict[str, str]:
        """Every file of the person's, by its path: what it holds."""
        return {str(path.relative_to(self.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for folder in (self.root / "work", self.root / "loose") for path in sorted(folder.rglob("*"))
                if path.is_file()}

    def entries(self) -> dict:
        return home.State().library.read()["files"]


class WithNoViewer(DeleteCase):
    def setUp(self) -> None:
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="delete-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "engine").mkdir(mode=0o700)
        environment = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.root / "engine"),
                                                   "CAD_STATE_DIR": str(self.root / "state"),
                                                   "CAD_CACHE_DIR": str(self.root / "cache")})
        environment.start()
        self.addCleanup(environment.stop)
        self.home()

    def test_a_file_is_forgotten_whole_and_is_itself_untouched(self) -> None:
        self.state.library.pin(self.plate, True)
        self.state.notes.count(self.plate, 2)
        self.state.notes.picture(self.plate, PNG)
        ident = file_id(self.plate)
        kept = self.root / "cache" / "documents" / ident
        (kept / "checks").mkdir()
        (kept / "checks" / "kept.json").write_text("{}", encoding="utf-8")
        before = self.files()
        self.assertEqual((listed()[0], listed("starred")), ("plate.stl", ["plate.stl"]))
        self.assertEqual(run(str(self.plate)), (
            0, f"forgot {slashed(self.plate)}: off Recents and Starred, what the cache kept of it dropped; the file "
               "itself is untouched\n", ""))
        self.assertEqual((sorted(listed()), listed("starred")), (["arm.stl", "gear.step"], []))
        self.assertNotIn(ident, self.entries())
        self.assertFalse(kept.exists(), "the cache's folder of it went, its picture and its kept checks with it")
        self.assertEqual(self.files(), before, "no file of the person's changed")
        # No viewer was asked for more than whether one runs, and none was started.
        self.assertEqual(os.listdir(self.root / "engine"), [])
        # Forgotten already: nothing is kept of it, and it says so; opened again, it is known again.
        words = f"this computer keeps nothing of {self.plate}: `cad list` lists what it knows"
        self.assertEqual(run(str(self.plate)), (2, "", f"cad delete: {words}\n"))
        self.assertEqual(json.loads(run(str(self.plate), "--json")[1]),
                         {"ok": False, "error": words, "reason": "not_found"})
        home.State().library.opened(self.plate)
        self.assertIn("plate.stl", listed())

    def test_json_says_what_was_forgotten_with_the_row_the_home_listed(self) -> None:
        row = next(row for row in home.read(home.State(), "recents").answer["rows"] if row["name"] == "arm.stl")
        code, out, err = run(str(self.arm), "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), {"ok": True, "forgot": "file", "row": row, "cache": False})
        self.assertEqual(list(row), ROW_KEYS)
        self.assertEqual(row["project"], {"id": self.project["id"], "path": "parts/arm.stl"})

    def test_a_file_in_a_project_is_listed_by_its_folder_still_and_a_path_from_here_names_it(self) -> None:
        here = os.getcwd()
        os.chdir(self.work)
        try:
            code, out, err = run(os.path.join("parts", "arm.stl"))
        finally:
            os.chdir(here)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"forgot {slashed(self.arm)}: off Recents, its project's folder lists it still; the "
                              "file itself is untouched\n")
        self.assertNotIn("arm.stl", listed())
        self.assertIn("arm.stl", listed(str(self.work / "parts")))
        self.assertEqual(json.loads(run(str(self.work), "--json", command=list_)[1])["recent"][0]["name"], "gear.step")

    def test_a_file_that_is_gone_is_forgotten_too(self) -> None:
        self.state.library.pin(self.plate, True)
        self.plate.unlink()
        self.assertEqual(run(str(self.plate)), (0, f"forgot {slashed(self.plate)}: off Recents and Starred; no file "
                                                   "is there now\n", ""))
        self.assertEqual(listed("starred"), [])

    def test_a_built_model_forgotten_is_listed_again_only_once_a_run_writes_it_again(self) -> None:
        cube = self.file("work/cube.xbf", b"a model")
        ident = file_id(cube)
        record.ids_append(ident, str(cube), 4, file_version(cube))
        self.assertIn("cube.xbf", listed())
        self.assertEqual(run(str(cube))[0], 0)
        self.assertEqual((record.ids_lookup(ident), cube.read_bytes()), (None, b"a model"))
        self.assertNotIn("cube.xbf", listed(), "no read knows it again from what its build said")
        record.ids_append(ident, str(cube), 4, file_version(cube))
        self.assertIn("cube.xbf", listed(), "the next run's model is known as any is")
        # One built since the last read is known first, and forgotten as any is.
        other = self.file("work/other.xbf", b"another")
        record.ids_append(file_id(other), str(other))
        self.assertEqual(run(str(other))[0], 0)
        self.assertNotIn("other.xbf", listed())

    def test_what_the_library_kept_of_a_push_and_of_a_clone_goes_with_the_entry_and_is_said(self) -> None:
        ident = "0a1b2c3d-0000-4000-8000-00000000000a"
        remote = {"https://cad.example": {"id": ident, "name": "plate.stl", "version": "5" * 64}}
        origin = {"link": f"https://cad.example/p/{ident}"}

        def keep(data: dict) -> None:
            data["files"][file_id(self.plate)].update(remote=remote, origin=origin)

        self.state.library.update(keep)
        code, out, _err = run(str(self.plate), "--json")
        said = json.loads(out)
        self.assertEqual((code, said["remote"], said["origin"]), (0, remote, origin))
        self.state.library.opened(self.plate)
        self.state.library.update(keep)
        self.assertEqual(run(str(self.plate))[1], (
            f"forgot {slashed(self.plate)}: off Recents, this computer's record of its push to https://cad.example "
            f"too (the document there stays: `cad delete https://cad.example/p/{ident}` deletes it, and until then a "
            "push of the file under the same name is its next version), where it was cloned from too; the file "
            "itself is untouched\n"))
        # A record a build before this protocol kept holds no id of a document's: no link is said of it.
        self.state.library.opened(self.plate)
        remote["https://cad.example"] = {"id": "abcdefghijklmnopqrstuv", "name": "plate.stl", "revision": 2}
        self.state.library.update(keep)
        self.assertIn("its push to https://cad.example too (the document there stays), where it was cloned from too",
                      run(str(self.plate))[1])

    def test_a_projects_own_folder_is_forgotten_as_a_project_and_nothing_in_it_changes(self) -> None:
        before = self.files()
        public = home.listed_projects(self.state.library, self.state.projects)[0]
        self.assertEqual(run(str(self.work)), (
            0, f"forgot the project work ({slashed(self.work)}): nothing in its folder changed, and its files stay in "
               "Recents\n", ""))
        self.assertEqual(home.State().projects.list(), [])
        self.assertEqual(sorted(listed()), ["arm.stl", "gear.step", "plate.stl"])
        self.assertEqual(self.files(), before)
        self.assertEqual(run(str(self.work), command=list_)[0], 2, "no project's folder now")
        self.state.projects.add(str(self.work))
        self.assertEqual(json.loads(run(str(self.work), "--json")[1]),
                         {"ok": True, "forgot": "project", "project": {**public, "created": mock.ANY,
                                                                      "opened": mock.ANY}})

    def test_what_names_nothing_known_is_refused_in_one_line(self) -> None:
        parts, never, unopened = self.work / "parts", self.root / "never.step", self.file("work/unopened.stl")
        before, entries = self.files(), self.entries()
        for named, reason, words in (
                (str(parts), "not_found", f"{parts} is a folder that is no project's own: cad delete forgets a file "
                                          "the home lists or a project (`cad list projects`)"),
                (str(never), "not_found", f"this computer keeps nothing of {never}: `cad list` lists what it knows "
                                          "(and no file is there)"),
                (str(unopened), "not_found", f"this computer keeps nothing of {unopened}: `cad list` lists what it "
                                             "knows"),
                ("https://cad.example/p/abcdefghijklmnopqrstuv", "invalid_argument",
                 "https://cad.example/p/abcdefghijklmnopqrstuv is no document's link (<origin>/p/<id>) and no path: "
                 "cad delete forgets a file or a project of this computer by its path, and deletes a document of "
                 "your account's by its link")):
            with self.subTest(named=named):
                self.assertEqual(run(named), (2, "", f"cad delete: {words}\n"))
                code, out, err = run(named, "--json")
                self.assertEqual((code, err, json.loads(out)), (2, "", {"ok": False, "error": words, "reason": reason}))
        # --yes is the yes to deleting an account's document, by its link: a path asks nothing, and takes none.
        code, out, err = run(str(self.plate), "--yes", "--json")
        self.assertEqual((code, err, json.loads(out)["reason"]), (2, "", "usage"))
        self.assertEqual((self.files(), self.entries(), home.State().projects.get(self.project["id"]) is not None),
                         (before, entries, True), "nothing was forgotten and nothing changed")

    def test_the_viewer_that_runs_is_asked_and_the_command_forgets_only_where_none_can(self) -> None:
        path = str(self.plate)
        asked = {"op": "forget", "path": path}
        row = {"path": path, "starred": False, "project": None, "gone": False}
        # One that answers forgot it: the command says what it answered, and forgets nothing itself.
        answered = {"ok": True, "forgotten": {"forgot": "file", "row": row, "cache": True}}
        with mock.patch.object(client, "request", return_value=answered) as request, \
                mock.patch.object(home, "forget", side_effect=AssertionError("the viewer forgot it")):
            self.assertEqual(run(path), (0, f"forgot {path}: off Recents, what the cache kept of it dropped; the file "
                                            "itself is untouched\n", ""))
        request.assert_called_once_with(asked, start=False, timeout=delete.VIEWER_SECONDS)
        with mock.patch.object(client, "request", return_value={"ok": True, "forgotten": None}), \
                mock.patch.object(home, "forget", side_effect=AssertionError("the viewer looked")):
            self.assertEqual(run(path)[0], 2, "the viewer knew nothing of it")
        # One that could not says why, and the command fails in its words.
        refused = {"failed": "could not forget it: Read-only file system"}
        with mock.patch.object(client, "request", return_value=refused):
            self.assertEqual(run(path), (1, "", f"cad delete: could not forget {path}: could not forget it: Read-only "
                                                "file system\n"))
        self.assertIn(file_id(self.plate), self.entries())
        # None that this shell reaches, one that never answers, one of a release before the request: forgotten here.
        for viewer in ({"return_value": None}, {"side_effect": client.Unanswered("the cad viewer did not answer")},
                       {"side_effect": ConnectionRefusedError()},
                       {"return_value": {"failed": "unknown request 'forget'"}}):
            with self.subTest(viewer=viewer):
                home.State().library.opened(self.plate)
                with mock.patch.object(client, "request", **viewer):
                    self.assertEqual(run(path)[0], 0)
                self.assertNotIn(file_id(self.plate), self.entries())
        # Where this process cannot write the library either, it fails and says so (exit 1).
        home.State().library.opened(self.plate)
        with mock.patch.object(home, "forget", side_effect=PermissionError(13, "Permission denied")):
            code, out, err = run(path, "--json")
        self.assertEqual((code, err, json.loads(out)), (1, "", {
            "ok": False, "error": f"could not forget {path}: Permission denied", "reason": "failed"}))

    def test_the_viewers_answer_names_an_absolute_path_and_tells_its_pages_at_once(self) -> None:
        watcher = mock.Mock()
        self.assertEqual(home.answer({"op": "forget", "path": "plate.stl"}, watcher),
                         {"failed": "what is forgotten is named by its absolute path"})
        self.assertEqual(home.answer({"op": "forget"}, watcher)["failed"],
                         "what is forgotten is named by its absolute path")
        self.assertEqual(home.answer({"op": "forget", "path": str(self.root / "never.step")}, watcher),
                         {"ok": True, "forgotten": None})
        watcher.refresh_home.assert_not_called()
        answer = home.answer({"op": "forget", "path": str(self.plate)}, watcher)
        self.assertEqual((answer["ok"], answer["forgotten"]["forgot"], answer["forgotten"]["row"]["name"]),
                         (True, "file", "plate.stl"))
        watcher.refresh_home.assert_called_once_with()
        self.assertEqual(home.answer({"op": "forget", "path": str(self.work)})["forgotten"]["forgot"], "project")
        with mock.patch.object(home, "forget", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(home.answer({"op": "forget", "path": str(self.arm)}, watcher),
                             {"failed": "could not forget it: Permission denied"})


class WithAViewerRunning(DeleteCase):
    """The viewer that runs in this class's own folders forgets for the command."""

    @classmethod
    def setUpClass(cls) -> None:
        viewer_service.isolate(cls.addClassCleanup)  # CAD_RUNTIME_DIR, CAD_STATE_DIR and CAD_CACHE_DIR of its own

    def setUp(self) -> None:
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="delete-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home()

    def test_the_viewer_forgets_a_file_and_a_project_for_the_command(self) -> None:
        self.assertIsNotNone(client.request({"op": "pid"}, start=False), "a viewer runs here")
        self.state.notes.count(self.plate, 2)
        before = self.files()
        with mock.patch.object(home, "forget", side_effect=AssertionError("the viewer forgets it")):
            self.assertEqual(run(str(self.plate)), (
                0, f"forgot {slashed(self.plate)}: off Recents, what the cache kept of it dropped; the file itself is "
                   "untouched\n", ""))
            self.assertEqual(run(str(self.plate))[0], 2)
            self.assertEqual(run(str(self.work))[1], f"forgot the project work ({slashed(self.work)}): nothing in its "
                                                     "folder changed, and its files stay in Recents\n")
        self.assertEqual(sorted(listed()), ["arm.stl", "gear.step"])
        self.assertEqual((home.State().projects.list(), self.files()), ([], before))
        self.assertFalse((Path(os.environ["CAD_CACHE_DIR"]) / "documents" / file_id(self.plate)).exists())


if __name__ == "__main__":
    unittest.main()
