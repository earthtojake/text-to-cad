"""Projects: a folder a person opened as one, its entry in the library, the walks that find a file of it by its id,
and the routes that open and forget one (``POST /api/projects``, ``DELETE /api/projects/<id>``) and read them (the home's
read, ``GET /api/home``; a document's read says the project it is in)."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from urllib.parse import quote

from cad._engine.ids import derived_id, file_id
from cad._state.library import Library, Notes
from cad._viewer import open_in as apps
from cad._viewer import handler as handler_module
from cad._viewer import projects as projects_module
from cad._viewer import walker as walker_module
from cad._viewer.projects import Projects, Refused
from tests.python.support.router import router
from cad._viewer.walker import scan, walk

STL = b"solid t\nendsolid t\n"


def slashed(path) -> str:
    return str(path).replace(os.sep, "/")


class ProjectsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))  # as the projects spell it (ids.canonical)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.state = self.tmp / "state"
        self.library = Library(self.state, self.tmp / "cache")
        self.notes = Notes(self.tmp / "cache")
        self.projects = Projects(self.library)
        self.work = self.tmp / "work"
        for name in ("heart_tag.stl", "STEP/heart_tag.step", "STEP/old/gift.step", "src/heart_tag.py", "notes.txt",
                     ".git/x.step", "node_modules/y.stl", "build/z.stl", ".hidden.stl", "lib/inner/part.stl"):
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_bytes(STL)

    def test_a_folder_opened_is_one_entry_and_opened_again_is_that_one(self) -> None:
        record, made = self.projects.add(str(self.work))
        self.assertTrue(made)
        self.assertEqual((record["id"], record["root"]), (derived_id(self.work), str(self.work)))
        self.assertEqual(list(self.library.read()["projects"]), [record["id"]])
        again, made = self.projects.add(str(self.work))
        self.assertFalse(made)
        self.assertEqual((again["id"], again["created"]), (record["id"], record["created"]))
        self.assertGreaterEqual(again["opened"], record["opened"])
        # Nothing is written to the folder.
        self.assertFalse(any(path.name.endswith(".json") or path.name == "cad.toml" for path in self.work.rglob("*")))

    def test_a_folder_inside_a_project_is_that_project_and_one_around_it_is_its_own(self) -> None:
        record, _ = self.projects.add(str(self.work))
        inner, made = self.projects.add(str(self.work / "STEP" / "old"))
        self.assertFalse(made, "projects do not nest by accident")
        self.assertEqual(inner["id"], record["id"])
        outer, made = self.projects.add(str(self.tmp))
        self.assertTrue(made)
        self.assertEqual(len(self.projects.list()), 2)
        # A document belongs to the nearest project above it.
        self.assertEqual(self.projects.of(str(self.work / "STEP" / "heart_tag.step"))["id"], record["id"])
        self.assertEqual(self.projects.of(str(self.tmp / "loose.stl"))["id"], outer["id"])
        self.assertIsNone(self.projects.of(str(self.state.parent.parent / "elsewhere.stl")))
        self.assertIsNone(self.projects.of(None))
        # A sibling whose name starts with the project's is not in it.
        self.assertIsNone(self.projects.of(str(self.work) + "-old/a.stl", [record]))

    def test_the_home_folder_a_folder_above_it_and_a_disks_root_are_no_project(self) -> None:
        home = self.tmp / "home" / "sam"
        home.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            for folder in (home, home.parent, Path(os.path.abspath(os.sep))):
                with self.subTest(folder=folder), self.assertRaises(Refused) as refused:
                    self.projects.add(str(folder))
                self.assertIn("one project", refused.exception.hint)
            (home / "cad").mkdir()
            self.assertTrue(self.projects.add(str(home / "cad"))[1], "a folder inside the home folder is one")
        with self.assertRaises(FileNotFoundError):
            self.projects.add(str(self.work / "heart_tag.stl"))
        for path in ("work", "~/work", None, ""):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.projects.add(path)

    def test_removing_a_project_forgets_its_entry_alone(self) -> None:
        record, _ = self.projects.add(str(self.work))
        self.assertTrue(self.projects.remove(record["id"]))
        self.assertEqual(self.projects.list(), [])
        self.assertTrue((self.work / "heart_tag.stl").is_file(), "nothing on disk changes")
        self.assertFalse(self.projects.remove(record["id"]))
        self.assertFalse(self.projects.remove("not an id"))

    def test_the_walk_lists_cad_files_by_folder_past_hidden_and_build_folders(self) -> None:
        found, truncated = walk(str(self.work))
        self.assertEqual(found, [slashed(self.work / name) for name in (
            "heart_tag.stl", "lib/inner/part.stl", "STEP/heart_tag.step", "STEP/old/gift.step")])
        self.assertFalse(truncated)

    def test_the_walk_stops_at_its_bounds_and_says_so(self) -> None:
        # Breadth first: a walk cut short keeps the shallower files.
        self.assertEqual(walk(str(self.work), limit=2), ([slashed(self.work / "heart_tag.stl"),
                                                         slashed(self.work / "STEP/heart_tag.step")], True))
        self.assertEqual(walk(str(self.work), depth=0), ([slashed(self.work / "heart_tag.stl")], True))
        ticks = iter([0.0, 0.0, 5.0, 5.0, 5.0, 5.0])
        self.assertEqual(walk(str(self.work), seconds=1.0, clock=lambda: next(ticks)),
                         ([slashed(self.work / "heart_tag.stl")], True))

    def test_one_folder_of_many_entries_is_read_against_the_clock(self) -> None:
        for index in range(8):
            (self.work / f"note_{index}.txt").write_bytes(b"")
        ticks = iter([0.0, 0.0, 5.0])  # the walk's start, the folder's, then late as the folder is read
        with mock.patch.object(walker_module, "WALK_CLOCK_ENTRIES", 2):
            found, truncated = walk(str(self.work), seconds=1.0, clock=lambda: next(ticks))
        self.assertTrue(truncated, "a folder too large to read in time ends the walk, which says so")
        self.assertLessEqual(set(found), {slashed(self.work / "heart_tag.stl")})

    def test_folders_are_in_order_a_name_at_a_time(self) -> None:
        for name in ("a b/x.stl", "a/b/y.stl", "a-1/z.stl"):
            (self.tmp / "order" / name).parent.mkdir(parents=True)
            (self.tmp / "order" / name).write_bytes(STL)
        self.assertEqual(walk(str(self.tmp / "order"))[0],
                         [slashed(self.tmp / "order" / name) for name in ("a/b/y.stl", "a b/x.stl", "a-1/z.stl")])

    def test_a_link_back_into_a_folder_is_walked_once(self) -> None:
        try:
            os.symlink(self.work, self.work / "lib" / "again", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this platform makes no symbolic link here")
        self.assertEqual(walk(str(self.work))[0], [slashed(self.work / name) for name in (
            "heart_tag.stl", "lib/inner/part.stl", "STEP/heart_tag.step", "STEP/old/gift.step")])

    def test_a_file_is_found_by_its_id_in_a_projects_folder_by_one_walk_kept_a_moment(self) -> None:
        self.projects.add(str(self.work))
        tag = self.work / "STEP" / "heart_tag.step"
        self.assertEqual(self.projects.seek(file_id(tag)), slashed(tag))
        self.assertIsNone(self.projects.seek(file_id(self.work / "notes.txt")), "a walk finds CAD files alone")
        added = self.work / "new.stl"
        added.write_bytes(STL)
        self.assertIsNone(self.projects.seek(file_id(added)), "the walk of a moment ago answers again")
        with mock.patch.object(projects_module, "WALK_KEPT_SECONDS", 0.0):
            self.assertEqual(self.projects.seek(file_id(added)), slashed(added))

    def test_seekers_at_once_cost_one_walk(self) -> None:
        self.projects.add(str(self.work))
        entered, release, walks = threading.Event(), threading.Event(), []

        def slow(folder, **options):
            walks.append(folder)
            entered.set()
            release.wait(10)
            return walk(folder, **options)

        with mock.patch.object(projects_module, "walk", slow):
            seekers = [threading.Thread(target=self.projects.seek, args=(file_id(self.work / "heart_tag.stl"),))
                       for _ in range(4)]
            for seeker in seekers:
                seeker.start()
            self.assertTrue(entered.wait(10))
            release.set()
            for seeker in seekers:
                seeker.join(10)
        self.assertEqual(len(walks), 1, "the seekers that arrived while it was walked took its answer")

    def test_a_listing_reads_so_many_entries_for_so_long_and_says_when_that_was_not_all(self) -> None:
        whole = scan(str(self.work))
        self.assertEqual((len(whole[0]) + len(whole[1]), whole[2]), (7, False))
        folders, files, truncated = scan(str(self.work), entries=3)
        self.assertEqual((truncated, len(folders) + len(files) <= 3), (True, True), "a folder of more entries than it reads")
        # Its time up as the folder is read: what was read by then; and up as its files are named: those named by then.
        # The clock at its start, then past its time at every look after: the folder is read in the system's order,
        # so a file may be read before the time is up, and naming it looks at the clock once more.
        ticks = iter([0.0])
        with mock.patch.object(walker_module, "WALK_CLOCK_ENTRIES", 2):
            folders, files, truncated = scan(str(self.work), seconds=1.0, clock=lambda: next(ticks, 5.0))
        self.assertEqual((truncated, len(folders) + len(files) <= 1), (True, True))
        ticks = iter([0.0, 5.0])
        self.assertEqual(scan(str(self.work), seconds=1.0, clock=lambda: next(ticks)), (whole[0], [], True))

class ProjectRoutesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = self.tmp / "work"
        (self.work / "STL").mkdir(parents=True)
        (self.work / "STL" / "tag.stl").write_bytes(STL)
        self.loose = self.tmp / "loose.stl"
        self.loose.write_bytes(STL)
        state = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp / "state"), "CAD_CACHE_DIR": str(self.tmp / "cache")})
        state.start()
        self.addCleanup(state.stop)
        self.app = router()
        server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method: str, path: str, body=None, *, guard=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            headers = {"x-cad-viewer": "1"} if guard else {}
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
        finally:
            connection.close()

    def project(self, folder: Path) -> str:
        """``folder`` opened as a project: its id."""
        status, opened = self.request("POST", "/api/projects", {"path": str(folder)})
        self.assertIn(status, (200, 201), opened)
        return opened["project"]["id"]

    def rows(self, place: str) -> dict:
        """The rows of a place of the home, by name."""
        status, read = self.request("GET", f"/api/home?place={quote(place, safe='')}")
        self.assertEqual(status, 200, read)
        return {row["name"]: row for row in read["rows"]}

    def read(self, ident: str | None = None, *, path: Path | None = None) -> dict:
        """A document's read, by its id or its path."""
        status, read = self.request("GET", f"/api/documents/{ident}" if ident else
                                    f"/api/documents?path={quote(slashed(path), safe='')}")
        self.assertEqual(status, 200, read)
        return read

    def test_a_folder_that_is_no_project_says_why_and_what_to_open(self) -> None:
        status, refused = self.request("POST", "/api/projects", {"path": os.path.abspath(os.sep)})
        self.assertEqual(status, 400)
        self.assertEqual(refused["hint"], "open the folder of one project, inside your home folder")
        self.assertEqual(self.request("POST", "/api/projects", {"path": str(self.tmp / "missing")})[0], 404)
        self.assertEqual(self.request("POST", "/api/projects", {"path": "work"})[0], 400)
        self.assertEqual(self.request("POST", "/api/projects", {"folder": str(self.work)})[0], 400)
        self.assertEqual(self.request("POST", "/api/projects", {"path": str(self.work)}, guard=False)[0], 403,
                         "a page from another site opens none")
        self.assertEqual(self.request("DELETE", "/api/projects", guard=True)[0], 405)
        self.assertEqual(self.request("PUT", f"/api/projects/{derived_id(self.work)}", {})[0], 405)
        self.assertEqual(self.request("DELETE", f"/api/projects/{derived_id(self.work)}")[0], 404)

    def test_a_document_deleted_is_its_file_deleted_and_a_project_is_only_un_listed(self) -> None:
        ident = self.project(self.work)
        tag = self.work / "STL" / "tag.stl"
        listed = self.rows(f"project/{ident}/STL")["tag.stl"]["id"]
        # A change like any other: a page of another site deletes nothing.
        self.assertEqual(self.request("DELETE", f"/api/documents/{listed}", guard=False)[0], 403)
        self.assertTrue(tag.exists())
        # A file a project's folder holds is one the home lists: deleted from the disk, and its folder stays.
        self.assertEqual(self.request("DELETE", f"/api/documents/{listed}"), (200, {"id": listed, "gone": True}))
        self.assertEqual((tag.exists(), tag.parent.is_dir()), (False, True))
        self.assertEqual(self.rows(f"project/{ident}/STL"), {})
        self.assertEqual(self.request("GET", f"/api/documents/{listed}")[0], 404)
        self.assertEqual(self.request("DELETE", f"/api/documents/{listed}")[0], 404)
        # A file read by its path alone is none the home lists: not deleted from here.
        loose = self.read(path=self.loose)["id"]
        status, refused = self.request("DELETE", f"/api/documents/{loose}")
        self.assertEqual((status, refused["code"], self.loose.exists()), (403, "not_listed", True))
        # Opened, the library knows it: deleted, with what cad kept of it.
        self.assertEqual(self.request("POST", "/api/home", {"action": "opened", "id": loose})[0], 200)
        self.assertIn("loose.stl", self.rows("recents"))
        self.assertEqual(self.request("DELETE", f"/api/documents/{loose}")[0], 200)
        self.assertFalse(self.loose.exists())
        self.assertNotIn("loose.stl", self.rows("recents"))
        self.assertNotIn(loose, self.app.library.read()["files"])
        # A project is no document, and removing it un-lists it: nothing in its folder changes.
        (self.work / "STL" / "kept.stl").write_bytes(STL)
        self.assertEqual(self.request("DELETE", f"/api/documents/{ident}")[0], 404)
        self.assertEqual(self.request("DELETE", f"/api/projects/{ident}")[0], 200)
        self.assertTrue((self.work / "STL" / "kept.stl").exists())

    def test_a_file_reached_through_a_linked_folder_inside_a_project_is_that_projects(self) -> None:
        shared = self.tmp / "shared"
        shared.mkdir()
        (shared / "bolt.stl").write_bytes(STL)
        try:
            os.symlink(shared, self.work / "vendor", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symbolic links here")
        reached = self.work / "vendor" / "bolt.stl"
        ident = self.project(self.work)
        self.assertEqual([(name, row["folder"]) for name, row in self.rows(f"project/{ident}").items()],
                         [("STL", True), ("vendor", True)])
        listed = lambda: self.rows(f"project/{ident}/vendor")  # noqa: E731
        # Listed through the link: where it was reached, the project's, as a file stored in the folder is.
        self.assertEqual((listed()["bolt.stl"]["path"], listed()["bolt.stl"]["project"]),
                         (slashed(reached), {"id": ident, "path": "vendor/bolt.stl"}))
        # Its page, by its id (as the home opens a row) and by the path it was reached by, says the project too.
        bolt = listed()["bolt.stl"]["id"]
        self.assertEqual(self.read(bolt)["local"]["project"],
                         {"id": ident, "name": "work", "root": slashed(self.work), "folder": "vendor"})
        self.assertEqual(self.read(path=reached)["local"]["project"]["id"], ident)
        # Opened by the page: its entry keeps the path it was reached by, and its Recents row says the project.
        self.assertEqual(self.request("POST", "/api/home", {"action": "opened", "id": bolt})[0], 200)
        self.assertEqual(Library(self.tmp / "state").read()["files"][bolt]["reached"], str(reached))
        self.assertEqual(self.rows("recents")["bolt.stl"]["project"]["id"], ident)
        # Opened, it is still one row of the folder's, its entry's, where it was reached.
        self.assertEqual([(row["path"], row["opened"] is not None) for row in listed().values()], [(slashed(reached), True)])
        # Named where it is, outside the folder, it is still the file the project reaches: the project's.
        self.assertEqual(self.read(path=shared / "bolt.stl")["local"]["project"]["id"], ident)
        # Its link gone, it is where it is: standalone.
        os.unlink(self.work / "vendor")
        self.assertIsNone(self.read(bolt)["local"]["project"])

    def test_a_listed_file_that_is_no_document_is_offered_to_the_apps_its_extension_allows(self) -> None:
        check, tool, drawing = self.work / "check.py", self.work / "tool.exe", self.work / "sheet.pdf"
        for path in (check, tool, drawing):
            path.write_bytes(b"x")
        ident = self.project(self.work)
        found = {apps.DEFAULT: "/usr/bin/xdg-open", "vscode": "/A/Visual Studio Code.app", "freecad": "/A/FreeCAD.app"}
        opener = mock.Mock()
        for patch in (mock.patch.object(apps.DETECTED, "found", side_effect=lambda: dict(found)),
                      mock.patch.object(apps, "open_file", opener)):
            patch.start()
            self.addCleanup(patch.stop)
        # Not until a folder's listing answered it: an id names nothing the server was not shown.
        self.assertEqual(self.request("GET", f"/api/local/open-in?id={file_id(check)}")[0], 404)
        rows = {name: row for name, row in self.rows(f"project/{ident}").items() if not row["folder"]}
        self.assertEqual({name: row["kind"] for name, row in rows.items()}, {"check.py": None, "sheet.pdf": None, "tool.exe": None})
        targets = lambda name: self.request("GET", f"/api/local/open-in?id={rows[name]['id']}")[1]  # noqa: E731
        self.assertEqual(targets("check.py"), {"targets": [
            {"target": "source", "kind": "code", "name": "check.py", "present": True,
             "apps": [{"id": "vscode", "name": "Visual Studio Code"}], "default": False}], "fileManager": apps.file_manager()})
        self.assertEqual(targets("sheet.pdf")["targets"], [{"target": "source", "kind": "pdf", "name": "sheet.pdf",
                                                            "present": True, "apps": []}])
        self.assertEqual(targets("tool.exe")["targets"], [{"target": "source", "kind": "file", "name": "tool.exe",
                                                           "present": True, "apps": [], "default": False}])
        open_ = lambda name, app: self.request("POST", "/api/local/open", {  # noqa: E731
            "id": rows[name]["id"], "target": "source", "app": app})
        self.assertEqual(open_("check.py", "vscode")[0], 204)
        opener.assert_called_once_with(str(check), found["vscode"], app_id="vscode")
        self.assertEqual(open_("sheet.pdf", "default")[0], 204)
        opener.assert_called_with(str(drawing), None, app_id="default")
        # Whatever the request says: no handler for code, nothing for a file no list names.
        for name, app in (("check.py", "default"), ("tool.exe", "default"), ("tool.exe", "vscode"), ("sheet.pdf", "freecad")):
            with self.subTest(name=name, app=app):
                status, refused = open_(name, app)
                self.assertEqual((status, set(refused)), (400, {"error", "hint"}))
        self.assertEqual(opener.call_count, 2)
        # It is no document: no read, and the home keeps nothing of it.
        status, refused = self.request("GET", f"/api/documents/{rows['check.py']['id']}")
        self.assertEqual((status, refused["error"]), (404, f"no document {rows['check.py']['id']} is here"))
        for action in ("opened", "star"):
            self.assertEqual(self.request("POST", "/api/home", {"action": action, "id": rows["check.py"]["id"]})[0], 404)

    def test_projects_are_listed_latest_activity_first(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        listed = lambda: [project["name"] for project in  # noqa: E731
                          self.request("GET", "/api/home?place=projects")[1]["projects"]]
        self.app.library.clock = lambda: 1_100_000_000.0
        self.project(self.work)
        self.app.library.clock = lambda: 1_200_000_000.0
        self.project(other)
        self.assertEqual(listed(), ["other", "work"])
        self.app.library.clock = lambda: 1_300_000_000.0  # a file of it opened by a page, now
        self.request("POST", "/api/home", {"action": "opened", "id": file_id(self.work / "STL" / "tag.stl")})
        self.assertEqual(listed(), ["work", "other"])


if __name__ == "__main__":
    unittest.main()
