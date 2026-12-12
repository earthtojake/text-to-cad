"""The home's one read per place (``GET /api/home``), its one row, its changes (``POST /api/home``, the projects opened
and forgotten, a file or a project forgotten for a command) and each place's revision on the event socket
(``cad._viewer.home``, ``watcher.py``), against a live engine's application of this test's own and real files in a
folder of its own.

Every place answers one shape, every list one row; a place's revision in its read is the one its ``home`` event
carries, moves on every change to what the place shows and on no other; a change made through the engine reaches
every socket at once. Nothing waits on a fixed time: each step awaits what it asserts.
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

from cad._engine.ids import file_id, stamp
from cad._state import library as library_module
from cad._viewer import document_files
from cad._viewer import home as home_module
from cad._viewer import walker as walker_module
from cad._viewer import watcher as watcher_module
from tests.python.support.event_socket import PATIENCE, EngineFixture

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(32)).decode("ascii")
# A file of every document kind, by the extension that names it, and one that is no document.
KINDS = {"arm.srdf": "srdf", "arm.urdf": "urdf", "board.kicad_pcb": "kicad_pcb", "drawing.dxf": "dxf",
         "mesh.3mf": "3mf", "mesh.glb": "glb", "mesh.stl": "stl", "model.xbf": "xbf", "notes.txt": None,
         "part.step": "step", "part.stp": "step", "sheet.kicad_sch": "kicad_sch"}
ANSWER_KEYS = ["place", "q", "rows", "recent", "projects", "truncated", "revision"]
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

    def looks(self, count: int = 2) -> None:
        """Await ``count`` more of the watcher's looks at every path it holds, begun from now on: after two, what it
        holds of each is as the disk is, and nothing is left for it to find but what changes next."""
        watcher = self.fixture.app.watcher
        for _ in range(count):
            since = time.monotonic()
            self.fixture.looked(lambda: watcher.looked_at > since)

    def picture(self, row: dict) -> bytes:
        """The picture kept of ``row``'s file, read as its card reads it."""
        connection = http.client.HTTPConnection("127.0.0.1", self.fixture.port, timeout=PATIENCE)
        self.addCleanup(connection.close)
        connection.request("GET", f"/api/documents/{row['id']}/thumbnail?v={row['picture']}")
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        return response.read()


class OneReadPerPlace(HomeTestCase):
    def test_a_projects_folder_is_its_subfolders_then_its_files_each_one_row(self) -> None:
        answer = self.read(self.folder)
        self.assertEqual(list(answer), ANSWER_KEYS)
        self.assertEqual((answer["place"], answer["q"], answer["recent"], answer["truncated"], answer["projects"]),
                         (self.folder, None, [], False, [self.project]))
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
                self.assertEqual(list(answer), ANSWER_KEYS, "one shape for every place")
                self.assertEqual((answer["q"], answer["rows"], answer["recent"], answer["projects"], answer["truncated"]),
                                 (None, [], [], [self.project], False))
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
                               (f"/api/home?place={self.folder}/", 400),
                               (f"/api/home?place={self.folder}/..", 400), (f"/api/home?place={self.folder}//sub", 400),
                               ("/api/home?place=projects&q=work", 400),
                               (f"/api/home?place=project/{file_id(self.work / 'none')}", 404),
                               (f"/api/home?place={self.folder}/none", 404)):
            with self.subTest(target=target):
                got, answer = self.fixture.request("GET", target)
                self.assertEqual((got, set(answer)), (status, {"error", "hint"}))
        self.assertEqual(self.fixture.request("PUT", "/api/home", {})[0], 405)

    def test_a_place_has_one_name_on_the_read_and_on_the_socket(self) -> None:
        status, refused = self.fixture.request("GET", f"/api/home?place={self.folder}/")
        self.assertEqual(status, 400)
        self.assertIn("recents, starred, projects or project/<id>", refused["error"], "it names the places there are")
        events = self.fixture.events(homes=[f"{self.folder}/"])
        self.addCleanup(events.close)
        _name, said = events.until(lambda name, data: name == "refused")
        self.assertEqual((said["kind"], said["name"]), ("place", f"{self.folder}/"), "the socket refuses it by name")
        refused = self.fixture.app.events_since([], [f"{self.folder}/", self.folder], [], None)
        self.assertEqual([(entry["kind"], entry["name"]) for entry in refused["refused"]], [("place", f"{self.folder}/")])
        self.assertEqual([event["data"]["place"] for event in refused["events"] if event["event"] == "home"], [self.folder])

    def test_a_projects_top_folder_leads_with_its_librarys_files_below_it(self) -> None:
        deep = self.work / "sub" / "deep"
        deep.mkdir()
        (deep / "bolt.stl").write_bytes(b"solid t\nendsolid t\n")
        elsewhere = self.fixture.base / "loose.stl"
        elsewhere.write_bytes(b"solid t\nendsolid t\n")
        self.assertEqual(self.fixture.request("GET", f"/api/documents?path={quote(str(elsewhere))}")[0], 200)
        # Opened in turn: one in the top folder (which the folder lists), two below it, one in no project.
        for path in (self.work / "part.step", self.work / "sub" / "inner.step", deep / "bolt.stl", elsewhere):
            self.change("opened", path)
        top = self.read(self.folder)
        self.assertEqual([(row["name"], row["project"]["path"]) for row in top["recent"]],
                         [("bolt.stl", "sub/deep/bolt.stl"), ("inner.step", "sub/inner.step")], "the newest activity first")
        self.assertEqual(top["recent"][1], self.row(self.read(f"{self.folder}/sub"), "inner.step"), "the one row")
        self.assertEqual((self.read(f"{self.folder}/sub")["recent"], self.read("recents")["recent"],
                          self.read(self.folder, "step")["recent"]), ([], [], []), "its top folder's alone, and no search's")
        # Bounded as Recents is, within this project: the newest of them, and it says there were more.
        with mock.patch.object(home_module, "LIMIT", 1):
            cut = self.read(self.folder)
        self.assertEqual(([row["name"] for row in cut["recent"]], cut["truncated"]), (["bolt.stl"], True))
        # One that is gone is listed gone, as Recents lists it, where the library still keeps it (a starred one).
        self.change("star", deep / "bolt.stl")
        (deep / "bolt.stl").unlink()
        self.assertEqual([(row["name"], row["gone"]) for row in self.read(self.folder)["recent"]],
                         [("bolt.stl", True), ("inner.step", False)])

    def test_a_project_whose_folder_is_gone_lists_nothing_and_says_so(self) -> None:
        shutil.rmtree(self.work)
        answer = self.read(f"{self.folder}/sub")
        self.assertEqual((answer["rows"], answer["projects"][0]["missing"]), ([], True))

    def test_a_folder_too_full_lists_its_first_entries_and_says_so(self) -> None:
        with mock.patch.object(walker_module, "LIST_LIMIT", 4):
            answer = self.read(self.folder)
        self.assertEqual(([row["name"] for row in answer["rows"]], answer["truncated"]),
                         (["sub", "arm.srdf", "arm.urdf", "board.kicad_pcb"], True))

    def test_a_folder_too_slow_to_read_lists_what_it_had_in_time_and_says_so(self) -> None:
        with mock.patch.object(walker_module, "SCAN_ENTRIES", 5):
            answer = self.read(self.folder)
        self.assertTrue(answer["truncated"], "more entries than a listing reads")
        self.assertLessEqual(len(answer["rows"]), 5)
        with mock.patch.object(walker_module, "SCAN_SECONDS", -1.0):  # its time is up as it starts
            answer = self.read(self.folder)
        self.assertEqual((answer["rows"], answer["truncated"]), ([], True))


class TheServer(HomeTestCase):
    def test_it_says_who_it_is_and_the_features_it_has_for_who_asks_as_data(self) -> None:
        status, server = self.fixture.request("GET", "/api/server")
        self.assertEqual((status, list(server)), (200, ["instance", "identityToken", "release", "update", "notices",
                                                        "platform", "features"]))
        features = server["features"]
        # What a computer's service has, each said by its being named: no account's documents, no tasks, and here
        # no previews (no viewer service's engine) and no use counted (no recorder); feedback, for whoever it admits.
        self.assertEqual(list(features), ["computer", "openIn", "projects", "update", "feedback"])
        self.assertEqual(list(features["computer"]), ["pick", "pickAny", "reveal", "link"])
        self.assertTrue(all(type(value) is bool for value in features["computer"].values()))
        self.assertFalse(features["computer"]["link"], "this engine's application gives no link")
        self.assertEqual([features[name] for name in ("openIn", "projects", "update")], [{}, {}, {}])
        events = self.fixture.events()
        self.addCleanup(events.close)
        name, engine = events.next()
        self.assertEqual((name, engine), ("engine", {key: server[key] for key in engine}), "what its socket says of it")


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
        blank = self.read(self.folder, "   ")
        self.assertEqual((blank["q"], blank["revision"]), (None, self.read(self.folder)["revision"]), "a blank one is no search")
        self.assertEqual(list(found), ANSWER_KEYS, "one shape, a search or none")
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
        # The engine's count and picture of the file (``pictures.py``, as it serves a page the document), each of the
        # file's version now: its row says them, a picture by a token its address carries.
        notes = self.fixture.app.notes
        notes.count(str(path), 9, "0-0-0-0")
        notes.picture(str(path), base64.b64decode(PNG), "0-0-0-0")
        self.assertEqual([self.change("star", path)["row"][key] for key in ("parts", "picture")], [None, None],
                         "a count and a picture of other bytes than the file's now are none of it")
        notes.count(str(path), 3, version)
        notes.picture(str(path), base64.b64decode(PNG), version)
        pictured = self.change("unstar", path)["row"]
        self.assertEqual(pictured["parts"], 3)
        self.assertEqual(self.picture(pictured), base64.b64decode(PNG))
        # The same picture again is no news; another one is kept.
        written = library_module.notes_written()
        notes.picture(str(path), base64.b64decode(PNG), version)
        self.assertEqual((self.change("unstar", path)["row"], library_module.notes_written()), (pictured, written))
        other = base64.b64decode(PNG) + b"another"
        notes.picture(str(path), other, version)
        again = self.change("unstar", path)["row"]
        self.assertEqual((self.picture(again), library_module.notes_written()), (other, written + 1))
        opened = self.change("opened", path)["row"]
        self.assertIsNotNone(opened["opened"])
        self.assertEqual([row["name"] for row in self.read("recents")["rows"]], ["model.xbf"])
        self.change("remove", path, status=400)  # no change of the home forgets a file, nor removes one
        self.assertEqual([row["name"] for row in self.read("recents")["rows"]], ["model.xbf"])
        self.assertTrue(path.is_file())

    def test_a_board_s_and_a_schematic_s_picture_are_the_page_s_and_a_model_s_is_the_engine_s(self) -> None:
        # One maker per kind: the page's own reader draws a board and a schematic, so the page pictures them.
        for name in ("board.kicad_pcb", "sheet.kicad_sch"):
            with self.subTest(name=name):
                path = self.work / name
                version = stamp(path.stat())
                self.assertIsNone(self.change("picture", path, png=PNG, version="0-0-0-0")["row"]["picture"],
                                  "a picture of other bytes than the file's now is kept of none")
                pictured = self.change("picture", path, png=PNG, version=f'"{version}"')["row"]  # its etag, quoted
                self.assertEqual(self.picture(pictured), base64.b64decode(PNG))
                # The same picture again, as a page sends one each time it shows the file, is no news.
                written = library_module.notes_written()
                self.assertEqual(self.change("picture", path, png=PNG, version=version)["row"], pictured)
                self.assertEqual(library_module.notes_written(), written)
        # The engine draws every kind it reads itself, and refuses the page's picture of one, saying so.
        for name in ("model.xbf", "part.step", "mesh.stl", "drawing.dxf", "arm.urdf"):
            with self.subTest(name=name):
                path = self.work / name
                got, answer = self.fixture.request("POST", "/api/home", {
                    "action": "picture", "id": file_id(path), "png": PNG, "version": stamp(path.stat())})
                self.assertEqual(got, 400)
                self.assertIn("the viewer draws the picture of a", answer["error"])
                self.assertIn("board or a schematic", answer["hint"])
                self.assertIsNone(self.change("unstar", path)["row"]["picture"])

    def test_a_change_it_cannot_make_is_refused(self) -> None:
        path = self.work / "part.step"
        for body, status in (({"action": "pin", "id": file_id(path)}, 400), ({"action": "star"}, 400),
                             ({"action": "star", "id": slashed(path)}, 400),
                             ({"action": "star", "id": file_id(path), "png": PNG}, 400),
                             # A page counts nothing, and pictures a model of none: the engine does both.
                             ({"action": "count", "id": file_id(path), "parts": 1, "version": "v"}, 400),
                             ({"action": "picture", "id": file_id(path), "png": PNG, "version": "v"}, 400),
                             ({"action": "picture", "id": file_id(self.work / "board.kicad_pcb"), "png": "not a png",
                               "version": "v"}, 400),
                             ({"action": "picture", "id": file_id(self.work / "board.kicad_pcb"), "png": PNG}, 400),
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
        self.events = self.fixture.events(homes=self.places)
        self.addCleanup(self.events.close)
        self.said: dict[str, str] = {}
        first = [self.events.next() for _ in range(len(self.places) + 2)]
        self.assertEqual([name for name, _data in first], ["engine", *["home"] * len(self.places), "settings"])
        for _name, data in first[1:-1]:
            self.said[data["place"]] = data["revision"]
            self.assertEqual(data["revision"], self.read(data["place"])["revision"], data["place"])

    def moved(self, *places: str) -> None:
        """Await a ``home`` event of each of ``places``: each says the revision its read answers now, another one."""
        waiting = set(places)
        while waiting:
            _name, data = self.events.until(lambda name, data: name == "home" and data["place"] in waiting)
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
        self.fixture.looked(lambda: all(watcher.places[place].seen >= since for place in places))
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
        below = self.work / "sub" / "deeper" / "x.stl"
        below.write_bytes(b"solid t\nendsolid t\n")
        self.still(self.folder, f"{self.folder}/sub")
        # A file below the project's top folder opened, then written: what its top folder leads with, and Recents.
        self.change("opened", below)
        self.moved("recents", self.folder)
        self.still("starred", "projects", f"{self.folder}/sub")
        with below.open("ab") as written:
            written.write(b"\n")
        self.moved("recents", self.folder)
        self.still(f"{self.folder}/sub")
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
        # A count the engine keeps of a file, as a build keeps one: its rows. No file's state moves for it, and no
        # folder is read again for having changed a moment ago: the watcher counts the notes written.
        with mock.patch.object(watcher_module, "RACY_NS", 0):
            self.looks()
            self.fixture.app.notes.count(str(part), 7)
            self.moved("recents", "starred", self.folder)
        # The project's folder renamed: the project is missing, in every place's projects.
        self.work.rename(self.fixture.base / "renamed")
        self.moved(*self.places)
        self.assertTrue(self.read("projects")["projects"][0]["missing"])

    def test_a_change_made_through_the_engine_reaches_every_socket_at_once(self) -> None:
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
            _name, data = self.events.until(lambda name, data: name == "home" and data["place"] == self.folder)
            self.assertIsNone(data["revision"], "a place that names nothing now")

    def test_what_a_command_has_the_viewer_delete_leaves_every_place_at_once(self) -> None:
        part = self.work / "part.step"
        self.change("star", part)
        self.moved("recents", "starred", self.folder)
        watcher = self.fixture.app.watcher
        # The watcher states nothing from now on: what it says, it says because the answer told it.
        with mock.patch.object(watcher_module, "LOOK", 3600.0):
            watcher.poke()
            looked = home_module.answer({"op": "delete", "path": str(part), "look": True}, watcher)
            self.assertEqual((looked["ok"], looked["named"]["what"], part.read_bytes()), (True, "file", b"part.step"),
                             "a look changes nothing")
            answer = home_module.answer({"op": "delete", "path": str(part)}, watcher)  # the viewer's, to ``cad delete``
            self.assertEqual((answer["ok"], answer["removed"]["deleted"], answer["removed"]["row"]["starred"]),
                             (True, "file", True))
            self.moved("recents", "starred", self.folder)
            self.assertEqual((self.read("recents")["rows"], self.read("starred")["rows"]), ([], []))
            self.assertNotIn("part.step", [row["name"] for row in self.read(self.folder)["rows"]])
            self.assertFalse(part.exists(), "the file is deleted")
            # Its project, by its own folder: un-listed, nothing in it changed. Every place says its projects again,
            # and its folder names nothing.
            kept = sorted(each.name for each in self.work.iterdir())
            self.assertEqual(home_module.answer({"op": "delete", "path": str(self.work)}, watcher)["removed"],
                             {"forgot": "project", "project": mock.ANY})
            self.assertEqual(sorted(each.name for each in self.work.iterdir()), kept)
            _name, data = self.events.until(lambda name, data: name == "home" and data["place"] == self.folder)
            self.assertIsNone(data["revision"], "a place that names nothing now")
            self.assertEqual(self.read("projects")["projects"], [])

    def test_what_a_command_forgot_with_no_viewer_to_ask_is_heard_at_the_watchers_next_look(self) -> None:
        part = self.work / "part.step"
        self.change("opened", part)
        self.moved("recents", self.folder)
        # Another process's write of the library, as ``cad delete``'s is where no viewer answers it.
        self.assertEqual(home_module.forget(home_module.State(), part)["forgot"], "file")
        self.moved("recents", self.folder)
        self.assertEqual(self.read("recents")["rows"], [])
        self.assertIsNone(home_module.forget(home_module.State(), part), "nothing is kept of it now")
        self.assertIsNone(home_module.forget(home_module.State(), self.work / "sub"), "a folder inside a project")

    def test_a_folders_path_names_its_place(self) -> None:
        state = home_module.State()
        self.assertEqual(home_module.place_of(state, self.work), self.folder)
        self.assertEqual(home_module.place_of(state, self.work / "sub"), f"{self.folder}/sub")
        self.assertEqual(home_module.place_of(state, self.work / "gone" / "deeper"), f"{self.folder}/gone/deeper")
        self.assertIsNone(home_module.place_of(state, self.fixture.base))
        self.assertEqual(home_module.read(state, self.folder).answer, self.read(self.folder),
                         "read with no application, a place is what the application answers")


class WhatAPlaceIsLookedAtBy(HomeTestCase):
    def reads(self):
        """``home.read`` as the watcher calls it, counted by place: the counts, and the patch to hold."""
        counts: dict[str, int] = {}
        real = watcher_module.read

        def read(app, place, words=""):
            counts[place] = counts.get(place, 0) + 1
            return real(app, place, words)

        return counts, mock.patch.object(watcher_module, "read", read)

    def test_a_file_past_the_cut_that_changes_rises_into_the_list_and_moves_the_revision(self) -> None:
        paths = [self.work / name for name in ("mesh.stl", "part.step", "drawing.dxf")]
        for at, path in enumerate(paths):
            os.utime(path, (1000 + at, 1000 + at))
            self.change("star", path)
        with mock.patch.object(home_module, "LIMIT", 2):
            for place in ("recents", "starred"):
                with self.subTest(place=place):
                    events = self.fixture.events(homes=[place])
                    self.addCleanup(events.close)
                    _name, first = events.until(lambda name, data: name == "home")
                    before = self.read(place)
                    self.assertEqual(([row["name"] for row in before["rows"]], before["truncated"], first["revision"]),
                                     (["drawing.dxf", "part.step"], True, before["revision"]))
                    self.looks()  # nothing is left for the watcher to find but what changes next
                    paths[0].write_bytes(f"written for {place}".encode())  # past the cut, and the newest now
                    _name, moved = events.until(lambda name, data: name == "home" and data["revision"] != first["revision"])
                    after = self.read(place)
                    self.assertEqual(([row["name"] for row in after["rows"]], moved["revision"]),
                                     (["mesh.stl", "drawing.dxf"], after["revision"]))
                    os.utime(paths[0], (1000, 1000))
                    events.until(lambda name, data: name == "home" and data["revision"] == before["revision"])

    def test_an_entry_in_another_projects_top_folder_reads_no_place_again_and_a_project_gone_reads_each(self) -> None:
        other = self.fixture.base / "other"
        other.mkdir()
        ident = self.fixture.request("POST", "/api/projects", {"path": str(other)})[1]["project"]["id"]
        places = ["recents", "projects", f"{self.folder}/sub", f"project/{ident}"]
        counts, counting = self.reads()
        with mock.patch.object(watcher_module, "RACY_NS", 0), counting:
            events = self.fixture.events(homes=places)
            self.addCleanup(events.close)
            said = dict(self.socket_first(events, places))
            self.looks()
            counts.clear()
            for at in range(3):  # an editor's files of a moment, in the other project's top folder
                (other / f"moment{at}.tmp").write_bytes(b"x")
                self.looks(1)
                (other / f"moment{at}.tmp").unlink()
                self.looks(1)
            self.assertEqual({place: counts.get(place, 0) for place in places[:3]}, dict.fromkeys(places[:3], 0),
                             "its own place alone was read again")
            self.assertGreater(counts[f"project/{ident}"], 0)
            # Its folder gone: it is missing in every place's projects.
            other.rmdir()
            waiting = set(places)
            while waiting:
                _name, data = events.until(lambda name, data: name == "home" and data["place"] in waiting)
                self.assertNotEqual(data["revision"], said[data["place"]])
                waiting.discard(data["place"])
            self.assertTrue(self.read("projects")["projects"][0]["missing"])

    def socket_first(self, events, places):
        """A socket's first ``home`` events, ``(place, revision)`` each."""
        found = []
        while len(found) < len(places):
            _name, data = events.until(lambda name, data: name == "home")
            found.append((data["place"], data["revision"]))
        return found

    def test_a_place_whose_read_fails_is_read_again_until_it_reads(self) -> None:
        # The place does not read until the test lets it: the socket says it as not read, and the watcher reads it
        # again at its looks, each failing, until it reads. Nothing here waits on which read a first event comes
        # from: the socket's first events are the state as it is when the socket reads them, and a read that
        # succeeded by then (the watcher's thread reads a failed place again every look) would be what it says.
        real, reads = watcher_module.read, threading.Condition()
        failing, failed = True, []

        def read(app, place, words=""):
            with reads:
                if failing:
                    failed.append(place)
                    reads.notify_all()
                    raise OSError("the library does not read")
            return real(app, place, words)

        with mock.patch.object(watcher_module, "read", read):
            events = self.fixture.events(homes=["recents"])
            self.addCleanup(events.close)
            _name, first = events.until(lambda name, data: name == "home")
            self.assertEqual(first, {"place": "recents", "revision": None}, "it did not read")
            with reads:
                # Read again while it fails: by the watcher's looks, past the socket's own first one.
                self.assertTrue(reads.wait_for(lambda: len(failed) >= 3, PATIENCE), failed)
                failing = False
            _name, read_again = events.until(lambda name, data: name == "home")
        self.assertEqual(set(failed), {"recents"})
        self.assertEqual(read_again["revision"], self.read("recents")["revision"], "read again, it reads")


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

        def looking(watcher, held, documents, places, facts, states, roots):
            if states is not None:
                with seen:
                    looks.append(set(states))
                    seen.notify_all()
            return real(watcher, held, documents, places, facts, states, roots)

        rows = {os.path.normpath(str(path)) for path in files}
        with mock.patch.object(watcher_module, "HOME_LOOKS", 4), \
                mock.patch.object(watcher_module.Watcher, "_looking", looking):
            events = self.fixture.events(homes=[place])
            self.addCleanup(events.close)
            _name, first = events.until(lambda name, data: name == "home")
            with seen:
                start = len(looks)
                self.assertTrue(seen.wait_for(lambda: len(looks) >= start + 6, PATIENCE))
                taken = looks[start:start + 6]
            self.assertTrue(all(len(states & rows) <= 4 for states in taken), "at most HOME_LOOKS of its files a look")
            self.assertEqual(set().union(*taken[:3]) & rows, rows, "every file in turn")
            # A file written in place, its folder's entries as they were: seen in its turn.
            with files[-1].open("ab") as written:
                written.write(b"\n")
            _name, moved = events.until(lambda name, data: name == "home" and data["revision"] != first["revision"])
            self.assertEqual(moved["revision"], self.read(place)["revision"])

    def test_a_folder_changed_within_its_times_grain_is_read_again_until_the_grain_has_passed(self) -> None:
        now = time.time_ns()
        folder = document_files.look(str(self.work))
        self.assertEqual(document_files.folder_time(folder), self.work.stat().st_mtime_ns)
        token = folder.split("-", 2)[2]
        self.assertTrue(watcher_module._racy(f"folder-{now - 10**9}-{token}", now))
        self.assertTrue(watcher_module._racy(f"folder-{now - 25 * 10**8}-{token}", now), "a two-second grain and a look")
        self.assertFalse(watcher_module._racy(f"folder-{now - 4 * 10**9}-{token}", now))
        self.assertFalse(watcher_module._racy(f"folder-{now + 10**9}-{token}", now), "a time ahead of this clock's is not")
        self.assertFalse(watcher_module._racy(stamp((self.work / "part.step").stat()), now), "a file's state is not")
        self.assertFalse(watcher_module._racy(None, now))

    def test_an_entry_added_within_the_grain_of_its_folders_time_is_seen_all_the_same(self) -> None:
        place = f"{self.folder}/sub"
        events = self.fixture.events(homes=[place])
        self.addCleanup(events.close)
        _name, first = events.until(lambda name, data: name == "home")
        watcher, folder = self.fixture.app.watcher, os.path.normpath(str(self.work / "sub"))
        real = watcher_module.look
        os.utime(folder)  # changed now ...
        frozen = real(folder)

        def look(path):  # ... and its state no other from here on, as within its time's grain
            return frozen if path == folder else real(path)

        with mock.patch.object(watcher_module, "look", look):
            self.fixture.looked(lambda: watcher.stamps.get(folder) == frozen)
            (self.work / "sub" / "late.stl").write_bytes(b"solid t\nendsolid t\n")
            _name, moved = events.until(lambda name, data: name == "home" and data["revision"] != first["revision"])
        self.assertEqual(moved["revision"], self.read(place)["revision"])
        self.assertIn("late.stl", [row["name"] for row in self.read(place)["rows"]])

    def test_a_folder_put_in_the_place_of_another_with_its_time_is_another_state(self) -> None:
        one, other = self.work / "one", self.work / "other"
        one.mkdir()
        other.mkdir()
        os.utime(other, ns=(one.stat().st_atime_ns, one.stat().st_mtime_ns))
        self.assertEqual(one.stat().st_mtime_ns, other.stat().st_mtime_ns)
        self.assertNotEqual(document_files.look(str(one)), document_files.look(str(other)))
        self.assertEqual(document_files.look(str(one)), document_files.look(str(one)))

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
