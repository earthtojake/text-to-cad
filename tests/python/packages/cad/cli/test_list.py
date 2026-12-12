"""``cad list [PLACE] [-q WORDS] [--json]`` (``cad._cli.list_``): what the viewer's home shows of this computer, read by
the home's own read from the files it is read from, by a process that serves no page.

With no viewer running it lists each place -- Recents, Starred, the projects, a project's folder by its path or by the
home's name for it -- one row a line, the place said first; ``--json`` is the read's own JSON; it starts no viewer,
and knows the models the runs built since. A place that is none, a folder in no project and a search of the projects
are refused in one line (exit 2). With a viewer running, each place's ``--json`` is what that viewer's
``GET /api/home`` answers."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tests.python.support.paths import add_sources

add_sources()

from cad._cli import list_  # noqa: E402
from cad._engine import record  # noqa: E402
from cad._engine.ids import file_id  # noqa: E402
from cad._state.folder import file_version  # noqa: E402
from cad._viewer import home  # noqa: E402
from tests.python.support.event_socket import EngineFixture  # noqa: E402

ANSWER_KEYS = ["place", "q", "rows", "recent", "projects", "truncated", "revision"]


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = list_.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def slashed(path) -> str:
    """A path as a row spells it: ``/`` between its names on every system."""
    return str(path).replace(os.sep, "/")


def when(path: Path) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))


class ListCase(unittest.TestCase):
    """A home of this test's own, and no viewer: a project (``work``) with a folder below it, and a file in none."""

    def setUp(self) -> None:
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="list-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "engine").mkdir(mode=0o700)
        environment = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.root / "engine"),
                                                   "CAD_STATE_DIR": str(self.root / "state"),
                                                   "CAD_CACHE_DIR": str(self.root / "cache")})
        environment.start()
        self.addCleanup(environment.stop)
        self.work = self.root / "work"
        self.bracket, self.notes = self.file("work/bracket.stl"), self.file("work/notes.txt")
        self.arm, self.gear = self.file("work/parts/arm.stl"), self.file("work/parts/gear.step")
        self.plate = self.file("loose/plate.stl")
        self.state = home.State()
        self.project = self.state.projects.add(str(self.work))[0]

    def file(self, name: str, data: bytes = b"solid t\nendsolid t\n") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def opened(self, *paths: Path) -> None:
        """Each of ``paths`` opened by a page, a second after the one before."""
        for path in paths:
            self.state.library.clock = lambda at=self.state.library.clock() + 1: at
            self.state.library.opened(path)

    def read(self, place: str, words: str = "") -> dict:
        return home.read(home.State(), place, words).answer


class WithNoViewer(ListCase):
    def test_recents_is_the_default_place_a_row_a_line_the_starred_first(self) -> None:
        self.assertEqual(run(), (0, "Recents: no files\n", ""))
        self.opened(self.plate, self.arm)
        self.state.library.pin(self.plate, True)
        code, out, err = run()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), [
            "Recents: 2 files",
            f"*  plate.stl  stl  {when(self.plate)}  {slashed(self.plate)}",
            f"   arm.stl    stl  {when(self.arm)}  {slashed(self.arm)}"])
        self.assertEqual(run("recents"), (code, out, err), "named, the same place")
        self.assertEqual(run("starred"), (0, "Starred: 1 file\n"
                                             f"*  plate.stl  stl  {when(self.plate)}  {slashed(self.plate)}\n", ""))
        # A starred file that is gone is listed gone, as the home lists it.
        self.plate.unlink()
        self.assertEqual(run("starred")[1].splitlines()[1], f"*  plate.stl  stl  gone  {slashed(self.plate)}")

    def test_json_is_the_homes_read_of_the_place_unchanged(self) -> None:
        self.opened(self.plate, self.arm)
        self.state.library.pin(self.arm, True)
        folder = f"project/{self.project['id']}"
        for argv, place, words in (((), "recents", ""), (("starred",), "starred", ""), (("projects",), "projects", ""),
                                   ((str(self.work),), folder, ""), ((folder + "/parts",), folder + "/parts", ""),
                                   (("recents", "-q", "ARM"), "recents", "ARM"),
                                   ((str(self.work), "--search", "gear"), folder, "gear")):
            with self.subTest(argv=argv):
                code, out, err = run(*argv, "--json")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, json.dumps(self.read(place, words), ensure_ascii=False,
                                                 separators=(",", ":")) + "\n")
                self.assertEqual(list(json.loads(out)), ANSWER_KEYS)
        self.assertEqual([row["name"] for row in json.loads(run("-q", "ARM", "--json")[1])["rows"]], ["arm.stl"])

    def test_the_projects_are_a_line_each_and_a_projects_folder_is_named_by_its_path(self) -> None:
        self.opened(self.arm)
        opened = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.state.projects.get(self.project["id"])["opened"]))
        work, parts = slashed(self.work), self.work / "parts"
        self.assertEqual(run("projects"), (0, f"Projects: 1\n   work  project  {opened}  {work}\n", ""))
        self.assertEqual(run(str(self.work))[1].splitlines(), [
            f"{work}: 1 folder, 2 files",
            f"   parts/       folder  -                 {slashed(parts)}",
            f"   bracket.stl  stl     {when(self.bracket)}  {slashed(self.bracket)}",
            f"   notes.txt    -       {when(self.notes)}  {slashed(self.notes)}",
            "recent below it: 1 file",
            f"   arm.stl  stl  {when(self.arm)}  {slashed(self.arm)}"])
        below = [f"{slashed(parts)}: 2 files", f"   arm.stl    stl   {when(self.arm)}  {slashed(self.arm)}",
                 f"   gear.step  step  {when(self.gear)}  {slashed(self.gear)}"]
        self.assertEqual(run(str(parts))[1].splitlines(), below)
        self.assertEqual(run(f"project/{self.project['id']}/parts")[1].splitlines(), below, "by the home's name for it")
        here = os.getcwd()
        os.chdir(self.work)
        try:
            self.assertEqual(run("parts")[1].splitlines(), below, "by a path from where the command runs")
        finally:
            os.chdir(here)
        self.assertEqual(run(str(self.work), "-q", "gear")[1].splitlines(), [
            f'{work} matching "gear": 1 file', f"   gear.step  step  {when(self.gear)}  {slashed(self.gear)}"])
        # One of the home's three names is the place, never a folder of that name.
        (self.work / "starred").mkdir()
        self.assertEqual(run("starred")[1], "Starred: no files\n")
        self.assertEqual(run(str(self.work / "starred"))[1], f"{work}/starred: no files\n")
        # A project whose folder is gone lists nothing and says so.
        shutil.rmtree(self.work)
        self.assertEqual(run(str(self.work))[1], f"{work} (its folder is gone): no files\n")
        self.assertIn(f"missing  {work}", run("projects")[1])

    def test_a_place_that_holds_more_than_it_lists_says_so(self) -> None:
        self.opened(self.plate, self.arm, self.bracket)
        with mock.patch.object(home, "LIMIT", 2):
            lines = run()[1].splitlines()
            narrowed = run("-q", "stl")[1].splitlines()
        self.assertEqual((lines[0], len(lines)), ("Recents: 2 files", 4))
        self.assertEqual(lines[-1], "and more: the place holds more than it lists; -q WORDS narrows it")
        self.assertEqual(narrowed[-1], "and more: the place holds more than it lists")

    def test_a_model_a_run_built_is_listed_with_no_viewer_ever_started(self) -> None:
        cube = self.file("work/cube.xbf", b"a model")
        record.ids_append(file_id(cube), str(cube), 4, file_version(cube))
        answer = json.loads(run("--json")[1])
        self.assertEqual([(row["name"], row["kind"], row["parts"]) for row in answer["rows"]], [("cube.xbf", "xbf", 4)])
        self.assertEqual(run()[1].splitlines(), ["Recents: 1 file", f"   cube.xbf  xbf  {when(cube)}  {slashed(cube)}"])
        # No viewer was asked and none was started: the engine's folder holds what the build said, and no door.
        self.assertEqual(sorted(os.listdir(self.root / "engine")), sorted([record.IDS, record.IDS_LOCK]))

    def test_what_names_no_place_is_refused_in_one_line(self) -> None:
        loose = self.plate.parent
        for argv, reason, words in (
                (("nowhere",), "not_found", "nowhere is no place of the home and no folder: cad list takes recents, "
                                            "starred, projects or a project's folder"),
                ((str(loose),), "not_found", f"{loose} is in no project: `cad viewer {loose}` opens it as one, and "
                                             "`cad list projects` lists the projects"),
                (("project/11111111-1111-5111-8111-111111111111",), "not_found",
                 "no project 11111111-1111-5111-8111-111111111111: `cad list projects` lists the projects"),
                ((f"project/{self.project['id']}/nowhere",), "not_found",
                 "no folder nowhere in work: `cad list projects` lists the projects"),
                (("projects", "-q", "arm"), "invalid_argument",
                 "a search is of a place's documents: recents, starred or a project's folder")):
            with self.subTest(argv=argv):
                self.assertEqual(run(*argv), (2, "", f"cad list: {words}\n"))
                code, out, err = run(*argv, "--json")
                self.assertEqual((code, err, json.loads(out)), (2, "", {"ok": False, "error": words, "reason": reason}))


class WithAViewerRunning(unittest.TestCase):
    def test_each_places_json_is_what_the_viewers_own_read_answers(self) -> None:
        fixture = EngineFixture()
        self.addCleanup(fixture.close)
        work = fixture.base / "work"
        (work / "sub").mkdir(parents=True)
        for name in ("mesh.stl", "part.step", "sub/inner.step", "notes.txt"):
            (work / name).write_bytes(name.encode("utf-8"))
        loose, _read = fixture.document("loose.stl", b"solid t\nendsolid t\n")
        project = fixture.request("POST", "/api/projects", {"path": str(work)})[1]["project"]
        self.assertEqual(fixture.request("POST", "/api/home", {"action": "star", "id": file_id(loose)})[0], 200)
        fixture.app.library.pin(work / "sub" / "inner.step", True)  # starred, as its star on a page keeps it
        folder = f"project/{project['id']}"
        for argv, place, words in (((), "recents", None), (("starred",), "starred", None),
                                   (("projects",), "projects", None), ((str(work),), folder, None),
                                   ((str(work / "sub"),), folder + "/sub", None),
                                   ((str(work), "-q", "inner"), folder, "inner")):
            with self.subTest(argv=argv):
                target = f"/api/home?place={quote(place, safe='')}" + (f"&q={quote(words)}" if words else "")
                status, served = fixture.request("GET", target)
                self.assertEqual(status, 200, served)
                code, out, err = run(*argv, "--json")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(json.loads(out), served)
        self.assertEqual(sorted(row["name"] for row in json.loads(run("--json")[1])["rows"]),
                         ["inner.step", "loose.stl"])


if __name__ == "__main__":
    unittest.main()
