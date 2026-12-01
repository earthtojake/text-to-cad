"""The home's one read per place (``GET /api/home``), its one row, its changes (``POST /api/home``, the projects opened
and forgotten) and each place's revision on the event stream (``cad_server.viewer.home``, ``watcher.py``), against a
live engine's application of this test's own and real files in a folder of its own.

Every place answers one shape, every list one row; a place's revision in its read is the one its ``home`` event
carries, moves on every change to what the place shows and on no other; a change made through the engine reaches
every stream at once. Nothing waits on a fixed time: each step awaits what it asserts.
"""

from __future__ import annotations

import base64
import http.client
import ntpath
import os
import posixpath
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad.engine.ids import file_id, stamp
from cad_server.viewer import home as home_module
from cad_server.viewer import walker as walker_module
from cad_server.viewer import watcher as watcher_module
from tests.python.support.event_stream import PATIENCE, EngineFixture

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(32)).decode("ascii")
# A file of every document kind, by the extension that names it, and one that is no document.
KINDS = {"arm.srdf": "srdf", "arm.urdf": "urdf", "board.kicad_pcb": "kicad_pcb", "drawing.dxf": "dxf",
         "mesh.3mf": "3mf", "mesh.glb": "glb", "mesh.stl": "stl", "model.xbf": "xbf", "notes.txt": None,
         "part.step": "step", "part.stp": "step", "sheet.kicad_sch": "kicad_sch"}
ROW_KEYS = ["id", "kind", "name", "path", "project", "folder", "gone", "version", "size", "updated", "opened", "starred",
            "picture", "parts"]


def slashed(path) -> str:
    return str(path).replace(os.sep, "/")


class HomeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = EngineFixture()
        self.addCleanup(self.fixture.close)
        self.work = self.fixture.base / "work"
        (self.work / "sub").mkdir(parents=True)
        (self.work / ".git").mkdir()
        (self.work / ".env").write_text("SECRET=1", encoding="utf-8")
        for name in KINDS:
            (self.work / name).write_bytes(name.encode("utf-8"))
        (self.work / "sub" / "inner.step").write_bytes(b"ISO-10303-21;")
        status, opened = self.fixture.request("POST", "/api/projects", {"path": str(self.work)})
        self.assertEqual(status, 201, opened)
        self.project = opened["project"]

    def read(self, place: str, q: str | None = None, status: int = 200) -> dict:
        target = f"/api/home?place={quote(place, safe='')}" + (f"&q={quote(q)}" if q is not None else "")
        got, answer = self.fixture.request("GET", target)
        self.assertEqual(got, status, answer)
        return answer

    def change(self, action: str, path: Path, status: int = 200, **extra) -> dict:
        got, answer = self.fixture.request("POST", "/api/home", {"action": action, "id": file_id(path), **extra})
        self.assertEqual(got, status, answer)
        return answer

    @property
    def folder(self) -> str:
        return f"project/{self.project['id']}"

    def row(self, answer: dict, name: str) -> dict:
        [found] = [row for row in answer["rows"] if row["name"] == name]
        return found


class OneReadPerPlace(HomeTestCase):
    def test_a_projects_folder_is_its_subfolders_then_its_files_each_one_row(self) -> None:
        answer = self.read(self.folder)
        self.assertEqual(list(answer), ["place", "rows", "projects", "truncated", "revision"])
        self.assertEqual((answer["place"], answer["truncated"], answer["projects"]), (self.folder, False, [self.project]))
        self.assertEqual([row["name"] for row in answer["rows"]], ["sub", *sorted(KINDS, key=str.casefold)],
                         "its folders first, then its files, each in natural order; nothing hidden")
        sub = answer["rows"][0]
        self.assertEqual(sub, {"id": file_id(self.work / "sub"), "kind": None, "name": "sub", "path": slashed(self.work / "sub"),
                               "project": {"id": self.project["id"], "path": "sub"}, "folder": True, "gone": False,
                               "version": None, "size": None, "updated": None, "opened": None, "starred": False,
                               "picture": None, "parts": None})
        for name, kind in KINDS.items():
            with self.subTest(name=name):
                path = self.work / name
                found = path.stat()
                row = self.row(answer, name)
                self.assertEqual(list(row), ROW_KEYS)
                self.assertEqual(row, {"id": file_id(path), "kind": kind, "name": name, "path": slashed(path),
                                       "project": {"id": self.project["id"], "path": name}, "folder": False, "gone": False,
                                       "version": stamp(found), "size": found.st_size, "updated": found.st_mtime,
                                       "opened": None, "starred": False, "picture": None, "parts": None})
                if kind is not None:
                    # A row's id opens its document, whose own file is at the row's version.
                    status, read = self.fixture.request("GET", f"/api/documents/{row['id']}")
                    self.assertEqual((status, read["kind"], read["files"][0]["version"]), (200, kind, row["version"]))
        inner = self.read(f"{self.folder}/sub")
        self.assertEqual([(row["name"], row["project"]["path"]) for row in inner["rows"]], [("inner.step", "sub/inner.step")])
        self.assertNotEqual(inner["revision"], answer["revision"])

    def test_recents_starred_and_the_projects_are_places_too(self) -> None:
        for place in ("recents", "starred", "projects"):
            with self.subTest(place=place):
                answer = self.read(place)
                self.assertEqual((answer["rows"], answer["projects"], answer["truncated"]), ([], [self.project], False))
        part, mesh = self.work / "part.step", self.work / "mesh.stl"
        opened = self.change("opened", part)["row"]
        self.assertIsNotNone(opened["opened"])
        self.change("star", mesh)
        recents = self.read("recents")
        self.assertEqual([row["name"] for row in recents["rows"]], ["mesh.stl", "part.step"], "starred first, then by activity")
        self.assertEqual(self.row(recents, "part.step"), opened)
        self.assertEqual([row["name"] for row in self.read("starred")["rows"]], ["mesh.stl"])
        self.assertTrue(self.row(self.read(self.folder), "mesh.stl")["starred"], "a folder's row says what the library keeps")
        self.assertEqual(self.read("projects")["rows"], [])

    def test_what_names_no_place_is_refused(self) -> None:
        for target, status in (("/api/home", 400), ("/api/home?place=elsewhere", 400), ("/api/home?place=project/x", 400),
                               (f"/api/home?place={self.folder}/..", 400), (f"/api/home?place={self.folder}//sub", 400),
                               ("/api/home?place=projects&q=work", 400),
                               (f"/api/home?place=project/{file_id(self.work / 'none')}", 404),
                               (f"/api/home?place={self.folder}/none", 404)):
            with self.subTest(target=target):
                got, answer = self.fixture.request("GET", target)
                self.assertEqual((got, set(answer)), (status, {"error", "hint"}))
        self.assertEqual(self.fixture.request("PUT", "/api/home", {})[0], 405)

    def test_a_project_whose_folder_is_gone_lists_nothing_and_says_so(self) -> None:
        shutil.rmtree(self.work)
        answer = self.read(f"{self.folder}/sub")
        self.assertEqual((answer["rows"], answer["projects"][0]["missing"]), ([], True))

    def test_a_folder_too_full_lists_its_first_entries_and_says_so(self) -> None:
        with mock.patch.object(walker_module, "LIST_LIMIT", 4):
            answer = self.read(self.folder)
        self.assertEqual(([row["name"] for row in answer["rows"]], answer["truncated"]),
                         (["sub", "arm.srdf", "arm.urdf", "board.kicad_pcb"], True))


class TheServer(HomeTestCase):
    def test_it_says_who_it_is_and_what_it_does_for_who_asks_as_data(self) -> None:
        status, server = self.fixture.request("GET", "/api/server")
        self.assertEqual((status, list(server)), (200, ["app", "instance", "identityToken", "release", "update", "notices",
                                                        "platform", "home", "start", "capabilities", "kinds"]))
        capabilities = server["capabilities"]
        self.assertEqual(list(capabilities), ["pick", "pickAny", "reveal", "link", "openInBrowser", "activity"])
        self.assertTrue(all(type(value) is bool for value in capabilities.values()))
        self.assertEqual((capabilities["openInBrowser"], capabilities["link"], capabilities["activity"]), (False, False, False),
                         "the browser page is a browser; this engine's application gives no link and counts no use")
        stream = self.fixture.events()
        self.addCleanup(stream.close)
        name, engine = stream.next()
        self.assertEqual((name, engine), ("engine", {key: server[key] for key in engine}), "what its stream says of it")


class ARowThatIsGone(HomeTestCase):
    def test_a_starred_file_that_is_gone_is_listed_gone_and_as_it_is_once_back(self) -> None:
        path = self.work / "part.step"
        self.change("star", path)
        path.unlink()
        [gone] = self.read("starred")["rows"]
        self.assertEqual({key: gone[key] for key in ("name", "kind", "gone", "version", "size", "updated", "starred")},
                         {"name": "part.step", "kind": "step", "gone": True, "version": None, "size": None, "updated": None,
                          "starred": True})
        self.assertEqual(self.read("recents")["rows"], [gone])
        self.change("star", path, status=404)  # a file that is gone is starred no more ...
        self.assertFalse(self.change("unstar", path)["row"]["starred"])  # ... but is unstarred
        self.assertEqual(self.read("starred")["rows"], [])
        path.write_bytes(b"ISO-10303-21;")
        self.change("star", path)
        [back] = self.read("starred")["rows"]
        self.assertEqual((back["gone"], back["version"]), (False, stamp(path.stat())))


class ASearch(HomeTestCase):
    def test_a_search_is_of_a_places_documents_and_answers_no_revision(self) -> None:
        (self.work / "sub" / "deep").mkdir()
        (self.work / "sub" / "deep" / "part bracket.stl").write_bytes(b"solid t\nendsolid t\n")
        (self.work / "node_modules").mkdir()
        (self.work / "node_modules" / "part.stl").write_bytes(b"solid t\nendsolid t\n")
        found = self.read(self.folder, "PART  deep")
        self.assertEqual((found["q"], found["revision"], found["truncated"]), ("PART deep", None, False))
        self.assertEqual([(row["name"], row["project"]["path"]) for row in found["rows"]],
                         [("part bracket.stl", "sub/deep/part bracket.stl")], "flat, every file below, by its path")
        self.assertEqual([row["name"] for row in self.read(f"{self.folder}/sub", "step")["rows"]], ["inner.step"])
        self.assertEqual(self.read(self.folder, "stl")["rows"][0]["name"], "mesh.stl", "never in a build or hidden folder")
        self.assertEqual(self.read(self.folder, "   ")["revision"], self.read(self.folder)["revision"], "a blank one is no search")
        self.change("opened", self.work / "part.step")
        self.change("opened", self.work / "mesh.stl")
        self.assertEqual([row["name"] for row in self.read("recents", "MESH")["rows"]], ["mesh.stl"])
        self.assertEqual([row["name"] for row in self.read("recents", "work part")["rows"]], ["part.step"],
                         "every word, in its name or its path")


class TheChanges(HomeTestCase):
    def test_each_change_answers_the_documents_row_as_it_is_now(self) -> None:
        path = self.work / "model.xbf"
        version = stamp(path.stat())
        self.assertTrue(self.change("star", path)["row"]["starred"])
        self.assertFalse(self.change("unstar", path)["row"]["starred"])
        self.assertEqual(self.change("count", path, parts=3, version=version)["row"]["parts"], 3)
        self.assertEqual(self.change("count", path, parts=9, version="0-0-0-0")["row"]["parts"], 3,
                         "a count of other bytes than the file's now is kept of none")
        self.assertIsNone(self.change("picture", path, png=PNG, version="0-0-0-0")["row"]["picture"])
        pictured = self.change("picture", path, png=PNG, version=f'"{version}"')["row"]  # its etag, quoted, as well
        self.assertIsNotNone(pictured["picture"])
        connection = http.client.HTTPConnection("127.0.0.1", self.fixture.port, timeout=PATIENCE)
        self.addCleanup(connection.close)
        connection.request("GET", f"/api/documents/{pictured['id']}/thumbnail?v={pictured['picture']}")
        response = connection.getresponse()
        self.assertEqual((response.status, response.read()), (200, base64.b64decode(PNG)))
        opened = self.change("opened", path)["row"]
        self.assertIsNotNone(opened["opened"])
        self.assertEqual([row["name"] for row in self.read("recents")["rows"]], ["model.xbf"])
        removed = self.change("remove", path)["row"]
        self.assertEqual((removed["opened"], removed["starred"], self.read("recents")["rows"]), (None, False, []))
        self.assertTrue(path.is_file(), "nothing on the home removes a file")

    def test_a_change_it_cannot_make_is_refused(self) -> None:
        path = self.work / "part.step"
        for body, status in (({"action": "pin", "id": file_id(path)}, 400), ({"action": "star"}, 400),
                             ({"action": "star", "id": slashed(path)}, 400),
                             ({"action": "star", "id": file_id(path), "png": PNG}, 400),
                             ({"action": "count", "id": file_id(path), "parts": 1}, 400),
                             ({"action": "count", "id": file_id(path), "parts": -1, "version": "v"}, 400),
                             ({"action": "picture", "id": file_id(path), "png": "not a png", "version": "v"}, 400),
                             ({"action": "star", "id": file_id(self.work / "none.step")}, 404),
                             ({"action": "opened", "id": file_id(self.work / "notes.txt")}, 404)):
            with self.subTest(body=body):
                got, answer = self.fixture.request("POST", "/api/home", body)
                self.assertEqual((got, set(answer) - {"path"}), (status, {"error", "hint"}))

    def test_the_projects_are_opened_and_forgotten_here_and_read_by_the_home(self) -> None:
        other = self.fixture.base / "other"
        other.mkdir()
        status, opened = self.fixture.request("POST", "/api/projects", {"path": str(other)})
        self.assertEqual((status, opened["made"], set(opened["project"])),
                         (201, True, {"id", "name", "root", "created", "opened", "missing"}))
        self.assertEqual([project["name"] for project in self.read("projects")["projects"]], ["other", "work"])
        status, again = self.fixture.request("POST", "/api/projects", {"path": str(self.work / "sub")})
        self.assertEqual((status, again["made"], again["project"]["id"]), (200, False, self.project["id"]),
                         "a folder in a project is that project, opened again")
        self.assertEqual(self.read("projects")["projects"][0], again["project"], "the latest opened first")
        status, left = self.fixture.request("DELETE", f"/api/projects/{opened['project']['id']}")
        self.assertEqual((status, left), (200, {"projects": self.read("projects")["projects"]}))
        self.assertEqual(self.fixture.request("GET", "/api/projects")[0], 405, "read by the home's read")
        self.assertEqual(self.fixture.request("GET", f"/api/projects/{self.project['id']}")[0], 405)


class TheRevision(HomeTestCase):
    """A place's revision: its read's is its ``home`` event's, and it moves on every change to what the place shows."""

    PLACES = ("recents", "starred", "projects")

    def setUp(self) -> None:
        super().setUp()
        self.places = [*self.PLACES, self.folder, f"{self.folder}/sub"]
        self.stream = self.fixture.events(homes=self.places)
        self.addCleanup(self.stream.close)
        self.said: dict[str, str] = {}
        first = [self.stream.next() for _ in range(len(self.places) + 2)]
        self.assertEqual([name for name, _data in first], ["engine", *["home"] * len(self.places), "settings"])
        for _name, data in first[1:-1]:
            self.said[data["place"]] = data["revision"]
            self.assertEqual(data["revision"], self.read(data["place"])["revision"], data["place"])

    def moved(self, *places: str) -> None:
        """Await a ``home`` event of each of ``places``: each says the revision its read answers now, another one."""
        waiting = set(places)
        while waiting:
            _name, data = self.stream.until(lambda name, data: name == "home" and data["place"] in waiting)
            if data["revision"] == self.read(data["place"])["revision"]:
                self.assertNotEqual(data["revision"], self.said[data["place"]], data["place"])
                self.said[data["place"]] = data["revision"]
                waiting.discard(data["place"])

    def still(self, *places: str) -> None:
        """Each of ``places`` read again by the watcher since now, its revision not moved: no event of it was said."""
        watcher = self.fixture.app.watcher
        sequences = {place: watcher.latest[("home", place)][0] for place in places}
        since = time.monotonic()
        watcher.refresh_home()
        self.fixture.settled(lambda: all(watcher.places[place].seen >= since for place in places))
        self.assertEqual({place: watcher.latest[("home", place)][0] for place in places}, sequences)
        for place in places:
            self.assertEqual(self.read(place)["revision"], self.said[place], place)

    def test_each_change_to_what_a_place_shows_moves_it_and_no_other_change_does(self) -> None:
        part = self.work / "part.step"
        # Opened on a page: Recents lists it, and the folder's row says when.
        self.change("opened", part)
        self.moved("recents", self.folder)
        self.still("starred", "projects", f"{self.folder}/sub")
        # Starred.
        self.change("star", part)
        self.moved("recents", "starred", self.folder)
        # A file another program drops in a folder, one it deletes, one it writes: that folder's alone.
        (self.work / "new.stl").write_bytes(b"solid t\nendsolid t\n")
        self.moved(self.folder)
        (self.work / "sub" / "inner.step").unlink()
        self.moved(f"{self.folder}/sub")
        self.still(self.folder)
        (self.work / "sub" / "deeper").mkdir()
        self.moved(f"{self.folder}/sub")
        (self.work / "sub" / "deeper" / "x.stl").write_bytes(b"solid t\nendsolid t\n")
        self.still(self.folder, f"{self.folder}/sub")
        with part.open("ab") as written:  # in place: the folder's entries are as they were
            written.write(b" saved again")
        self.moved("recents", "starred", self.folder)
        # Outside every place: a file elsewhere, an unrelated file opened.
        loose = self.fixture.base / "loose.stl"
        loose.write_bytes(b"solid t\nendsolid t\n")
        self.still(*self.places)
        self.assertEqual(self.fixture.request("GET", f"/api/documents?path={quote(str(loose))}")[0], 200)  # its page
        self.change("opened", loose)
        self.moved("recents")
        self.still("starred", "projects", self.folder, f"{self.folder}/sub")
        # A count the engine keeps of a file, as a build keeps one: its rows.
        self.fixture.app.notes.count(str(part), 7)
        self.moved("recents", "starred", self.folder)
        # The project's folder renamed: the project is missing, in every place's projects.
        self.work.rename(self.fixture.base / "renamed")
        self.moved(*self.places)
        self.assertTrue(self.read("projects")["projects"][0]["missing"])

    def test_a_change_made_through_the_engine_reaches_every_stream_at_once(self) -> None:
        # The watcher states nothing from now on: what it says, it says because it was told.
        with mock.patch.object(watcher_module, "LOOK", 3600.0):
            self.fixture.app.watcher.poke()
            self.change("star", self.work / "part.step")
            self.moved("recents", "starred", self.folder)
            other = self.fixture.base / "other"
            other.mkdir()
            ident = self.fixture.request("POST", "/api/projects", {"path": str(other)})[1]["project"]["id"]
            self.moved(*self.places)
            self.assertEqual(self.fixture.request("DELETE", f"/api/projects/{ident}")[0], 200)
            self.moved(*self.places)
            self.fixture.request("DELETE", f"/api/projects/{self.project['id']}")
            _name, data = self.stream.until(lambda name, data: name == "home" and data["place"] == self.folder)
            self.assertIsNone(data["revision"], "a place that names nothing now")


class TheWatchersBound(HomeTestCase):
    def test_a_big_folder_costs_a_bounded_number_of_stats_a_look_and_each_file_is_stated_in_turn(self) -> None:
        big = self.work / "big"
        big.mkdir()
        files = [big / f"part{index:02}.stl" for index in range(12)]
        for path in files:
            path.write_bytes(b"solid t\nendsolid t\n")
        place = f"{self.folder}/big"
        looks: list[set[str]] = []
        seen = threading.Condition()
        real = watcher_module.Watcher._looking

        def looking(watcher, held, documents, places, facts, states):
            if states is not None:
                with seen:
                    looks.append(set(states))
                    seen.notify_all()
            return real(watcher, held, documents, places, facts, states)

        rows = {os.path.normpath(str(path)) for path in files}
        with mock.patch.object(watcher_module, "HOME_LOOKS", 4), \
                mock.patch.object(watcher_module.Watcher, "_looking", looking):
            stream = self.fixture.events(homes=[place])
            self.addCleanup(stream.close)
            _name, first = stream.until(lambda name, data: name == "home")
            with seen:
                start = len(looks)
                self.assertTrue(seen.wait_for(lambda: len(looks) >= start + 6, PATIENCE))
                taken = looks[start:start + 6]
            self.assertTrue(all(len(states & rows) <= 4 for states in taken), "at most HOME_LOOKS of its files a look")
            self.assertEqual(set().union(*taken[:3]) & rows, rows, "every file in turn")
            # A file written in place, its folder's entries as they were: seen in its turn.
            with files[-1].open("ab") as written:
                written.write(b"\n")
            _name, moved = stream.until(lambda name, data: name == "home" and data["revision"] != first["revision"])
            self.assertEqual(moved["revision"], self.read(place)["revision"])

    def test_a_folder_changed_within_its_times_grain_is_read_again_until_the_grain_has_passed(self) -> None:
        now = time.time_ns()
        self.assertTrue(watcher_module._racy(f"folder-{now - 10**9}", now))
        self.assertFalse(watcher_module._racy(f"folder-{now - 3 * 10**9}", now))
        self.assertFalse(watcher_module._racy(f"folder-{now + 10**9}", now), "a time ahead of this clock's is not")
        self.assertFalse(watcher_module._racy(stamp((self.work / "part.step").stat()), now), "a file's state is not")
        self.assertFalse(watcher_module._racy(None, now))

    def test_the_window_takes_each_row_in_turn(self) -> None:
        known = watcher_module._Place("p", None)
        known.rows = tuple(str(index) for index in range(10))
        with mock.patch.object(watcher_module, "HOME_LOOKS", 4):
            windows = [known.window() for _ in range(4)]
            self.assertEqual(windows, [("0", "1", "2", "3"), ("4", "5", "6", "7"), ("8", "9", "0", "1"), ("2", "3", "4", "5")])
            known.rows = known.rows[:3]
            self.assertEqual(known.window(), ("0", "1", "2"))


class PlatformNeutralRows(unittest.TestCase):
    """A row spells its path with ``/`` on every system, and says where it is in its project by its root's case rule."""

    FOUND = os.stat(__file__)

    def test_a_windows_path_is_spelled_with_slashes_its_drive_kept_and_found_in_its_project_whatever_its_case(self) -> None:
        project = {"id": "p", "root": "c:\\work"}
        row = home_module.row("C:\\Work\\Parts\\Bracket.STEP", "i", self.FOUND, project=project, paths=ntpath)
        self.assertEqual((row["path"], row["name"], row["kind"], row["project"]),
                         ("C:/Work/Parts/Bracket.STEP", "Bracket.STEP", "step", {"id": "p", "path": "Parts/Bracket.STEP"}))
        folder = home_module.row("C:\\Work\\Parts", "f", None, project=project, folder=True, paths=ntpath)
        self.assertEqual((folder["path"], folder["project"]["path"]), ("C:/Work/Parts", "Parts"))

    def test_a_backslash_in_a_posix_name_is_part_of_the_name(self) -> None:
        row = home_module.row("/work/a\\b.step", "i", self.FOUND, project={"id": "p", "root": "/work"}, paths=posixpath)
        self.assertEqual((row["path"], row["name"], row["project"]["path"]), ("/work/a\\b.step", "a\\b.step", "a\\b.step"))

    def test_this_systems_rows_are_spelled_with_slashes(self) -> None:
        fixture = EngineFixture()
        self.addCleanup(fixture.close)
        work = fixture.base / "Work Folder"
        (work / "Sub").mkdir(parents=True)
        (work / "Sub" / "Part.STEP").write_bytes(b"ISO-10303-21;")
        project = fixture.request("POST", "/api/projects", {"path": str(work)})[1]["project"]
        place = quote(f"project/{project['id']}/Sub", safe="")
        status, answer = fixture.request("GET", f"/api/home?place={place}")
        [row] = answer["rows"]
        self.assertEqual((status, row["path"], row["project"]["path"], row["kind"]),
                         (200, slashed(work / "Sub" / "Part.STEP"), "Sub/Part.STEP", "step"))


if __name__ == "__main__":
    unittest.main()
