"""``cad delete PATH [--yes] [--json]`` (``cad._cli.delete``): a file the home lists deleted from this computer's
disk, asked first, with what cad keeps of it; a project un-listed, and nothing in its folder changed.

A file the home lists is removed where it really is -- the one file, a model's ``.xbf`` alone -- and leaves Recents
and Starred with its entry of the library, the ids its builds said and the cache's folder of it, once the person has
said yes: the plan names the real path that goes, and where nobody can be asked nothing is done without ``--yes``. A
file that is gone already is forgotten; a project's own folder is un-listed, its files in Recents as before, and no
file of it touched; anything else names nothing the home lists and is refused in one line (exit 2), nothing
deleted. The viewer that runs does it for the command; where none answers, or one that does not know the request,
the command does, and starts none."""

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

    def test_a_file_is_deleted_from_the_disk_with_what_cad_keeps_of_it_and_no_other_file(self) -> None:
        self.state.library.pin(self.plate, True)
        self.state.notes.count(self.plate, 2)
        self.state.notes.picture(self.plate, PNG)
        ident = file_id(self.plate)
        kept = self.root / "cache" / "documents" / ident
        (kept / "checks").mkdir()
        (kept / "checks" / "kept.json").write_text("{}", encoding="utf-8")
        before = self.files()
        self.assertEqual((listed()[0], listed("starred")), ("plate.stl", ["plate.stl"]))
        self.assertEqual(run(str(self.plate), "--yes"), (
            0, f"deleted {slashed(self.plate)}: the file is removed from this computer's disk, and off Recents and "
               "Starred, what the cache kept of it dropped\n", ""))
        self.assertFalse(self.plate.exists(), "the file is gone from the disk")
        self.assertEqual((sorted(listed()), listed("starred")), (["arm.stl", "gear.step"], []))
        self.assertNotIn(ident, self.entries())
        self.assertFalse(kept.exists(), "the cache's folder of it went, its picture and its kept checks with it")
        del before[os.path.join("loose", "plate.stl")]
        self.assertEqual(self.files(), before, "no other file of the person's changed")
        # No viewer was asked for more than whether one runs, and none was started.
        self.assertEqual(os.listdir(self.root / "engine"), [])
        # Deleted already: the home lists nothing of it, and it says so.
        words = (f"{self.plate} is not a file the home lists, so it was not deleted: `cad list` lists what it does "
                 "(and no file is there)")
        self.assertEqual(run(str(self.plate), "--yes"), (2, "", f"cad delete: {words}\n"))
        self.assertEqual(json.loads(run(str(self.plate), "--json")[1]),
                         {"ok": False, "error": words, "reason": "not_found"})

    def test_it_asks_first_naming_the_real_path_and_does_nothing_without_a_yes(self) -> None:
        path, before, entries = slashed(self.plate), self.files(), self.entries()
        retry = f"cad delete {self.plate} --yes"
        # Where nobody can be asked (a pipe, an agent, --json): nothing, and the command with --yes named.
        code, out, err = run(str(self.plate))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"cad delete: deleting {path} from this computer's disk, which cannot be undone, needs "
                              "a yes, and no one can be asked here (no terminal, or --json): nothing was changed; "
                              f"`{retry}` says yes\n")
        said = json.loads(run(str(self.plate), "--json")[1])
        self.assertEqual((said["reason"], said["userActionRequired"], said["next"]),
                         ("confirmation_required", True, [f"{retry[:-6]} --json --yes"]))
        self.assertEqual((self.files(), self.entries()), (before, entries), "nothing was deleted or forgotten")
        # Where a person can be: the plan, the real path first, then the question; anything but yes changes nothing.
        from cad._cli import consent

        for answer, code in (("\n", 1), ("n\n", 1), ("yes\n", 0)):
            with self.subTest(answer=answer), mock.patch.object(consent, "interactive", return_value=True), \
                    mock.patch("sys.stdin", io.StringIO(answer)):
                got, out, err = run(str(self.plate))
            self.assertEqual(got, code)
            self.assertTrue(err.startswith(
                f"{path} will be removed from this computer's disk. It is not moved to the trash, and this cannot "
                "be undone.\nWhat cad keeps of it goes with it: its place in the home, its picture and its kept "
                f"checks.\nDelete {path}? This cannot be undone (y/N) "), err)
            self.assertEqual(self.plate.exists(), code != 0)
        self.assertEqual(out, f"deleted {path}: the file is removed from this computer's disk, and off Recents\n")

    def test_json_says_what_was_deleted_with_the_row_the_home_listed(self) -> None:
        row = next(row for row in home.read(home.State(), "recents").answer["rows"] if row["name"] == "arm.stl")
        code, out, err = run(str(self.arm), "--yes", "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), {"ok": True, "deleted": "file", "path": slashed(self.arm), "row": row,
                                           "cache": False})
        self.assertEqual(list(row), ROW_KEYS)
        self.assertEqual(row["project"], {"id": self.project["id"], "path": "parts/arm.stl"})

    def test_a_file_in_a_project_leaves_its_folder_too_and_a_path_from_here_names_it(self) -> None:
        here = os.getcwd()
        os.chdir(self.work)
        try:
            code, out, err = run(os.path.join("parts", "arm.stl"), "--yes")
        finally:
            os.chdir(here)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"deleted {slashed(self.arm)}: the file is removed from this computer's disk, and off "
                              "Recents\n")
        self.assertNotIn("arm.stl", listed())
        self.assertEqual(listed(str(self.work / "parts")), ["gear.step"], "its folder lists what the disk has")
        # One a project's folder holds that no page opened is the home's to list, and so to delete.
        unopened = self.file("work/unopened.stl")
        self.assertEqual(run(str(unopened), "--yes")[0], 0)
        self.assertFalse(unopened.exists())

    def test_a_file_reached_through_a_linked_folder_is_deleted_where_it_is_and_the_plan_says_so(self) -> None:
        real = self.file("elsewhere/kept/bolt.stl")
        try:
            os.symlink(real.parent, self.work / "linked", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this system makes no links")
        through = self.work / "linked" / "bolt.stl"
        from cad._cli import consent

        with mock.patch.object(consent, "interactive", return_value=True), mock.patch("sys.stdin", io.StringIO("y\n")):
            code, out, err = run(str(through))
        self.assertEqual((code, out), (0, f"deleted {slashed(real)}: the file is removed from this computer's disk, "
                                          "and off Recents\n"))
        self.assertEqual(err.splitlines()[:2], [
            f"{slashed(real)} will be removed from this computer's disk. It is not moved to the trash, and this "
            "cannot be undone.",
            f"{slashed(through)} is that file, reached through a link: the file itself is what goes."])
        self.assertIn(f"Delete {slashed(real)}? This cannot be undone (y/N) ", err)
        self.assertEqual((real.exists(), real.parent.is_dir(), (self.work / "linked").is_symlink()),
                         (False, True, True), "the file went; the folder and the link to it stay")

    def test_a_file_that_is_gone_is_forgotten_and_nothing_is_asked(self) -> None:
        self.state.library.pin(self.plate, True)
        self.plate.unlink()
        self.assertEqual(run(str(self.plate)), (0, f"forgot {slashed(self.plate)}: no file was there to delete; off "
                                                   "Recents and Starred\n", ""))
        self.assertEqual(listed("starred"), [])

    def test_a_built_model_is_its_xbf_alone_and_is_listed_again_once_a_run_writes_it_again(self) -> None:
        script = self.file("work/cube.py", b"# the model's script\n")
        cube = self.file("work/cube.xbf", b"a model")
        ident = file_id(cube)
        record.ids_append(ident, str(cube), 4, file_version(cube))
        self.assertIn("cube.xbf", listed())
        from cad._cli import consent

        with mock.patch.object(consent, "interactive", return_value=True), mock.patch("sys.stdin", io.StringIO("y\n")):
            code, out, err = run(str(cube))
        self.assertEqual(code, 0)
        self.assertIn("It is a model's file alone: a script that built it stays, and running it writes the model "
                      "again.\n", err)
        self.assertEqual(out, f"deleted {slashed(cube)}: the file is removed from this computer's disk, and off "
                              "Recents, what the cache kept of it dropped, a script that built it stays, and "
                              "running it writes the model again\n")
        self.assertEqual((record.ids_lookup(ident), cube.exists(), script.read_bytes()),
                         (None, False, b"# the model's script\n"))
        self.assertNotIn("cube.xbf", listed(), "no read knows it again from what its build said")
        cube.write_bytes(b"a model")
        record.ids_append(ident, str(cube), 4, file_version(cube))
        self.assertIn("cube.xbf", listed(), "the next run's model is known as any is")
        # One built since the last read is known first, and deleted as any is.
        other = self.file("loose/other.xbf", b"another")
        record.ids_append(file_id(other), str(other))
        self.assertEqual(run(str(other), "--yes")[0], 0)
        self.assertEqual((other.exists(), "other.xbf" in listed()), (False, False))

    def test_what_the_library_kept_of_a_push_and_of_a_clone_goes_with_the_entry_and_is_said(self) -> None:
        ident = "0a1b2c3d-0000-4000-8000-00000000000a"
        remote = {"https://cad.example": {"id": ident, "name": "plate.stl", "version": "5" * 64}}
        origin = {"link": f"https://cad.example/p/{ident}"}

        def keep(data: dict) -> None:
            data["files"][file_id(self.plate)].update(remote=remote, origin=origin)

        data = self.plate.read_bytes()
        self.state.library.update(keep)
        code, out, _err = run(str(self.plate), "--yes", "--json")
        said = json.loads(out)
        self.assertEqual((code, said["remote"], said["origin"]), (0, remote, origin))
        self.plate.write_bytes(data)
        self.state.library.opened(self.plate)
        self.state.library.update(keep)
        from cad._cli import consent

        with mock.patch.object(consent, "interactive", return_value=True), mock.patch("sys.stdin", io.StringIO("y\n")):
            code, out, err = run(str(self.plate))
        self.assertIn(f"The document it was pushed as stays (https://cad.example/p/{ident}): `cad delete "
                      f"https://cad.example/p/{ident}` deletes that.\n", err)
        self.assertEqual(out, (
            f"deleted {slashed(self.plate)}: the file is removed from this computer's disk, and off Recents, this "
            "computer's record of its push to https://cad.example too (the document there stays: `cad delete "
            f"https://cad.example/p/{ident}` deletes it), where it was cloned from too\n"))
        # A record a build before this protocol kept holds no id of a document's: no link is said of it.
        self.plate.write_bytes(data)
        self.state.library.opened(self.plate)
        remote["https://cad.example"] = {"id": "abcdefghijklmnopqrstuv", "name": "plate.stl", "revision": 2}
        self.state.library.update(keep)
        self.assertIn("its push to https://cad.example too (the document there stays), where it was cloned from too",
                      run(str(self.plate), "--yes")[1])

    def test_a_projects_own_folder_is_un_listed_never_deleted_and_nothing_is_asked(self) -> None:
        before = self.files()
        public = home.listed_projects(self.state.library, self.state.projects)[0]
        self.assertEqual(run(str(self.work)), (
            0, f"un-listed the project work ({slashed(self.work)}): a project's folder is never deleted, nothing in "
               "it changed, and its files stay in Recents\n", ""))
        self.assertEqual(home.State().projects.list(), [])
        self.assertEqual(sorted(listed()), ["arm.stl", "gear.step", "plate.stl"])
        self.assertEqual(self.files(), before)
        self.assertEqual(run(str(self.work), command=list_)[0], 2, "no project's folder now")
        self.state.projects.add(str(self.work))
        self.assertEqual(json.loads(run(str(self.work), "--yes", "--json")[1]),
                         {"ok": True, "forgot": "project", "project": {**public, "created": mock.ANY,
                                                                      "opened": mock.ANY}})
        self.assertEqual(self.files(), before, "a yes deletes no folder either")

    def test_what_the_home_lists_nothing_of_is_refused_in_one_line_and_not_deleted(self) -> None:
        parts, never, loose = self.work / "parts", self.root / "never.step", self.file("loose/unopened.stl")
        before, entries = self.files(), self.entries()
        for named, reason, words in (
                (str(parts), "not_found", f"{parts} is a folder that is no project's own, and cad delete deletes no "
                                          "folder: it deletes a file the home lists, and un-lists a project (`cad "
                                          "list projects`)"),
                (str(never), "not_found", f"{never} is not a file the home lists, so it was not deleted: `cad list` "
                                          "lists what it does (and no file is there)"),
                (str(loose), "not_found", f"{loose} is not a file the home lists, so it was not deleted: `cad list` "
                                          "lists what it does; delete the file where it is"),
                ("https://cad.example/p/abcdefghijklmnopqrstuv", "invalid_argument",
                 "https://cad.example/p/abcdefghijklmnopqrstuv is no document's link (<origin>/p/<id>) and no path: "
                 "cad delete deletes a file the home lists by its path, un-lists a project by its folder, and "
                 "deletes a document of your account's by its link")):
            with self.subTest(named=named):
                self.assertEqual(run(named, "--yes"), (2, "", f"cad delete: {words}\n"))
                code, out, err = run(named, "--yes", "--json")
                self.assertEqual((code, err, json.loads(out)), (2, "", {"ok": False, "error": words, "reason": reason}))
        self.assertEqual((self.files(), self.entries(), home.State().projects.get(self.project["id"]) is not None),
                         (before, entries, True), "nothing was deleted, forgotten or changed")

    def test_a_file_that_cannot_be_removed_stays_known_and_the_failure_says_why(self) -> None:
        entries = self.entries()
        with mock.patch.object(os, "remove", side_effect=PermissionError(13, "Permission denied")):
            code, out, err = run(str(self.plate), "--yes", "--json")
        self.assertEqual((code, err, json.loads(out)), (1, "", {
            "ok": False, "error": f"could not delete {slashed(self.plate)}: Permission denied; nothing of it was "
                                  "forgotten", "reason": "failed"}))
        self.assertEqual((self.plate.exists(), self.entries()), (True, entries))

    def test_the_viewer_that_runs_is_asked_and_the_command_deletes_only_where_none_can(self) -> None:
        path = str(self.plate)
        row = {"path": slashed(path), "starred": False, "project": None, "gone": False, "kind": "stl"}
        looked = {"ok": True, "named": {"what": "file", "path": slashed(path), "there": True, "row": row}}
        done = {"ok": True, "removed": {"deleted": "file", "path": slashed(path), "row": row, "cache": True}}
        # One that answers says what it is and deletes it: the command says what it answered, and does nothing itself.
        with mock.patch.object(client, "request", side_effect=[looked, done]) as request, \
                mock.patch.object(home, "remove", side_effect=AssertionError("the viewer deletes it")), \
                mock.patch.object(home, "named", side_effect=AssertionError("the viewer looks")):
            self.assertEqual(run(path, "--yes"), (
                0, f"deleted {slashed(path)}: the file is removed from this computer's disk, and off Recents, what "
                   "the cache kept of it dropped\n", ""))
        self.assertEqual(request.call_args_list, [
            mock.call({"op": "delete", "path": path, "look": True}, start=False, timeout=delete.VIEWER_SECONDS),
            mock.call({"op": "delete", "path": path}, start=False, timeout=delete.VIEWER_SECONDS)])
        self.assertTrue(self.plate.exists(), "this process removed nothing")
        # Without a yes the viewer is asked what it is, and never to delete it.
        with mock.patch.object(client, "request", side_effect=[looked]) as request:
            self.assertEqual(run(path)[0], 2)
        self.assertEqual(request.call_count, 1)
        with mock.patch.object(client, "request", return_value={"ok": True, "named": None}), \
                mock.patch.object(home, "named", side_effect=AssertionError("the viewer looked")):
            self.assertEqual(run(path, "--yes")[0], 2, "the viewer's home lists nothing of it")
        # One that could not says why, and the command fails in its words.
        refused = {"failed": "could not delete it: Read-only file system"}
        with mock.patch.object(client, "request", side_effect=[looked, refused]):
            self.assertEqual(run(path, "--yes"), (
                1, "", f"cad delete: could not delete {slashed(path)}: could not delete it: Read-only file system; "
                       "nothing of it was forgotten\n"))
        self.assertIn(file_id(self.plate), self.entries())
        # None that this shell reaches, one that never answers, one of a release before the request: done here.
        data = self.plate.read_bytes()
        for viewer in ({"return_value": None}, {"side_effect": client.Unanswered("the cad viewer did not answer")},
                       {"side_effect": ConnectionRefusedError()},
                       {"return_value": {"failed": "unknown request 'delete'"}}):
            with self.subTest(viewer=viewer):
                self.plate.write_bytes(data)
                home.State().library.opened(self.plate)
                with mock.patch.object(client, "request", **viewer):
                    self.assertEqual(run(path, "--yes")[0], 0)
                self.assertEqual((self.plate.exists(), file_id(self.plate) in self.entries()), (False, False))

    def test_the_viewers_answer_names_an_absolute_path_and_tells_its_pages_at_once(self) -> None:
        watcher = mock.Mock()
        self.assertEqual(home.answer({"op": "delete", "path": "plate.stl"}, watcher),
                         {"failed": "what is deleted is named by its absolute path"})
        self.assertEqual(home.answer({"op": "delete"}, watcher)["failed"],
                         "what is deleted is named by its absolute path")
        self.assertEqual(home.answer({"op": "delete", "path": str(self.root / "never.step")}, watcher),
                         {"ok": True, "removed": None})
        # A look says what it is and changes nothing, so nothing is told.
        looked = home.answer({"op": "delete", "path": str(self.plate), "look": True}, watcher)
        self.assertEqual((looked["ok"], looked["named"]["what"], looked["named"]["path"], looked["named"]["there"],
                          looked["named"]["row"]["name"]), (True, "file", slashed(self.plate), True, "plate.stl"))
        self.assertEqual(home.answer({"op": "delete", "path": str(self.work), "look": True})["named"]["what"],
                         "project")
        self.assertTrue(self.plate.exists())
        watcher.refresh_home.assert_not_called()
        answer = home.answer({"op": "delete", "path": str(self.plate)}, watcher)
        self.assertEqual((answer["ok"], answer["removed"]["deleted"], answer["removed"]["path"],
                          answer["removed"]["row"]["name"], self.plate.exists()),
                         (True, "file", slashed(self.plate), "plate.stl", False))
        watcher.refresh_home.assert_called_once_with()
        self.assertEqual(home.answer({"op": "delete", "path": str(self.work)})["removed"]["forgot"], "project")
        self.assertTrue(self.gear.exists(), "a project is un-listed, and no file of it deleted")
        with mock.patch.object(os, "remove", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(home.answer({"op": "delete", "path": str(self.arm)}, watcher),
                             {"failed": "could not delete it: Permission denied"})
        # What a release before this asks is answered as it was: forgotten, and no file touched.
        self.assertEqual(home.answer({"op": "forget", "path": "arm.stl"}, watcher),
                         {"failed": "what is forgotten is named by its absolute path"})
        answer = home.answer({"op": "forget", "path": str(self.arm)}, watcher)
        self.assertEqual((answer["forgotten"]["forgot"], self.arm.exists()), ("file", True))


class WithAViewerRunning(DeleteCase):
    """The viewer that runs in this class's own folders deletes for the command."""

    @classmethod
    def setUpClass(cls) -> None:
        viewer_service.isolate(cls.addClassCleanup)  # CAD_RUNTIME_DIR, CAD_STATE_DIR and CAD_CACHE_DIR of its own

    def setUp(self) -> None:
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="delete-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home()

    def test_the_viewer_deletes_a_file_and_un_lists_a_project_for_the_command(self) -> None:
        self.assertIsNotNone(client.request({"op": "pid"}, start=False), "a viewer runs here")
        self.state.notes.count(self.plate, 2)
        before = self.files()
        with mock.patch.object(home, "remove", side_effect=AssertionError("the viewer deletes it")), \
                mock.patch.object(home, "named", side_effect=AssertionError("the viewer looks")):
            self.assertEqual(run(str(self.plate))[0], 2, "nothing without a yes")
            self.assertEqual(self.files(), before)
            self.assertEqual(run(str(self.plate), "--yes"), (
                0, f"deleted {slashed(self.plate)}: the file is removed from this computer's disk, and off Recents, "
                   "what the cache kept of it dropped\n", ""))
            self.assertEqual(run(str(self.plate), "--yes")[0], 2)
            self.assertEqual(run(str(self.work))[1], f"un-listed the project work ({slashed(self.work)}): a "
                                                     "project's folder is never deleted, nothing in it changed, and "
                                                     "its files stay in Recents\n")
        self.assertEqual(sorted(listed()), ["arm.stl", "gear.step"])
        del before[os.path.join("loose", "plate.stl")]
        self.assertEqual((home.State().projects.list(), self.files()), ([], before))
        self.assertFalse((Path(os.environ["CAD_CACHE_DIR"]) / "documents" / file_id(self.plate)).exists())


if __name__ == "__main__":
    unittest.main()
