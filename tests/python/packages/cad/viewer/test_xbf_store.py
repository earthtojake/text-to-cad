"""A model's store is its ``.xbf``: a build adds the file to the library, and writes no record and no copy of
the document anywhere; a restarted engine answers every verb of a model from its ``.xbf`` -- page, export, snapshot,
inspect -- with nothing run, and finds an id's file from the library or a project's folder alone; an unchanged run
after a restart is taken from the file's own key, whoever wrote the file last under its seal, and one that does not
read, or is not the bytes its seal names, is built and written again; a function with a file decorator alone writes that file alone, is no document, and says each run that a restart builds it again. On a
class engine of the file's own (``store_fixtures.StoreCase``), with an engine, a state and a cache folder of its own
(``CAD_RUNTIME_DIR``, ``CAD_STATE_DIR``, ``CAD_CACHE_DIR``)."""

from __future__ import annotations

import json
import os
import sys
import shutil
import textwrap
import unittest
import urllib.error
import urllib.request

from tests.python.support import viewer_service, store_fixtures
from tests.python.support.store_fixtures import get

from cad._engine import previous
from cad._engine.ids import derived_id, file_id

# A function declaring a STEP and no xbf, whose body says on stderr that it ran.
STEPPED = """
import sys
import build123d as bd
from cad._engine import step


@step("plate.step")
def plate():
    print("the body ran", file=sys.stderr)
    return bd.Box({width}, 3, 1)


if __name__ == "__main__":
    plate()
"""


class XbfStoreTest(store_fixtures.StoreCase):
    def assert_was(self, said: str, path) -> None:
        """``said``, the path a 404 gives for a file that is gone, is ``path``: by its name and its folder, which
        is still there, as a system may spell one folder two ways."""
        self.assertEqual(os.path.basename(said), os.path.basename(str(path)))
        self.assertTrue(os.path.samefile(os.path.dirname(said), os.path.dirname(str(path))), said)

    def assert_taken(self, name: str = "cube") -> None:
        """A run of ``<name>.py`` a fresh worker took from its ``.xbf``: no body ran."""
        done = self.run_script(name)
        # Its stderr says why where the run had no worker (``cad: built in this process, with no worker (...)``).
        self.assertIn(f"took {name}.py::{name} cold in", done.stdout, done.stderr)
        self.assertIn("its .xbf holds the model's key, 1 body loaded, nothing ran", done.stdout, done.stderr)
        self.assertNotIn("the body ran", done.stderr)

    def version(self, ident: str) -> str:
        """The version a page reads of document ``ident`` (its read's)."""
        served = self.ask({"op": "http"})
        status, read = get(f"{served['url']}/api/documents/{ident}", served["token"])
        self.assertEqual(status, 200, read)
        return read["version"]

    def state_of(self, ident: str) -> str | None:
        """What document ``ident`` is now, read from the workers' record (``engine.live``): None where its file is
        not there, whatever holds it; else ``live`` where a live worker holds it, else ``file``."""
        from unittest import mock

        from cad._viewer.live import LiveModels

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):
            live = LiveModels()
            found = live.file_of(ident)
            if found is None or not os.path.isfile(found):
                return None
            return "live" if live.holds(ident) else "file"

    def listed(self) -> None:
        """The viewer's Recents read, as a page's home reads it: what the runs built is listed from then on."""
        served = self.ask({"op": "http"})
        status, read = get(f"{served['url']}/api/home?place=recents", served["token"])
        self.assertEqual(status, 200, read)

    def test_a_build_adds_its_xbf_to_the_library_and_writes_no_record_and_no_copy(self) -> None:
        ident = self.write("cube")
        self.assertEqual(ident, file_id(self.xbf("cube")), "a model's id is its .xbf's")
        done = self.run_script("cube")
        self.assertIn(f"\n  {self.xbf('cube')} (written", done.stdout)
        self.assertNotIn("id: ", done.stdout)
        self.listed()
        entry = self.entry(ident)
        self.assertEqual((set(entry), entry["path"]), ({"path", "created"}, str(self.xbf("cube"))))
        self.run_script("cube")
        self.listed()
        self.assertEqual(self.entry(ident), entry, "known once: a later run writes nothing")
        self.assertFalse((self.state / "documents").exists(), "no record of a document")
        self.assertEqual(self.copies(), [], "the store is the file: no copy in the cache folder")
        compiled = [path for path in (self.cache / "pycache").glob("*/**/build123d/__init__.*.pyc")  # the prefix mirrors its path
                    if path.parent.parent.name != "cad"]  # build123d's own, not the library's integration of it
        self.assertEqual(len(compiled), 1, "the worker's libraries' bytecode, in the engine's folder")
        self.assertEqual(list(self.project.rglob("*.pyc")), [], "none beside the model")
        self.assertNotIn("cache", self.ask({"op": "status"}), "no document cache to say")

    def test_a_restart_answers_every_verb_from_the_xbf_and_an_unchanged_run_is_taken_from_it(self) -> None:
        ident = self.said()
        cube = str(self.xbf("cube"))
        self.assertIn("the body ran", self.run_script("cube").stderr)
        live = {kind: self.folder / f"live.{kind}" for kind in ("xbf", "glb")}
        self.assertEqual(self.cli("export", cube, *map(str, live.values())).returncode, 0)
        self.assertEqual(self.cli("stop").returncode, 0)

        self.start()  # the engine afresh: no worker holds it, its .xbf is the document
        inspected = self.cli("inspect", cube, "--json")
        self.assertEqual(inspected.returncode, 0, inspected.stderr)
        self.assertEqual(json.loads(inspected.stdout)["closure"]["source"]["function"], "cube")
        self.assertEqual(json.loads(inspected.stdout)["summary"]["state"],
                         {"state": "file", "path": str(self.xbf("cube"))})
        cold = {kind: self.folder / f"cold.{kind}" for kind in ("xbf", "glb")}
        exported = self.cli("export", cube, *map(str, cold.values()))
        self.assertEqual(exported.returncode, 0, exported.stderr)
        for kind in cold:
            self.assertEqual(cold[kind].read_bytes(), live[kind].read_bytes(), f"the {kind} is the live export's")
        snapped = self.cli("snapshot", cube, str(self.folder / "cold.png"))
        self.assertEqual(snapped.returncode, 0, snapped.stderr)
        self.assertGreater((self.folder / "cold.png").stat().st_size, 0)
        self.ask({"op": "serve", "path": ident})  # a page opened on it: the verbs read the file and serve nothing
        status, structure = self.page(ident)
        self.assertEqual(status, 200, structure)
        self.assertEqual(structure["closure"]["source"]["function"], "cube")
        self.assertEqual(self.state_of(ident), "file")
        # An unchanged run is taken from the file's own key, and writes nothing.
        before = (self.xbf("cube").read_bytes(), self.xbf("cube").stat().st_mtime_ns, self.entry(ident))
        self.assert_taken()
        self.assertEqual((self.xbf("cube").read_bytes(), self.xbf("cube").stat().st_mtime_ns, self.entry(ident)), before)
        self.assertEqual(self.copies(), [])

    def test_an_xbf_that_does_not_read_is_built_again_and_one_whose_key_holds_is_taken(self) -> None:
        ident = self.said()
        self.run_script("cube")
        built = self.xbf("cube").read_bytes()
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        # Broken in place: its head shows the model's key, but its bytes no longer read as the document; the run
        # builds it, and writes it whole.
        broken = bytearray(built)
        broken[-1024:] = bytes(1024)
        self.xbf("cube").write_bytes(bytes(broken))
        self.assertIn("the body ran", self.run_script("cube").stderr)
        self.assertEqual(self.xbf("cube").read_bytes(), built, "written again from the build")
        # Bytes added by hand after its seal: the file is no longer the bytes it names, and the run builds it.
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        with self.xbf("cube").open("ab") as edited:
            edited.write(b"by hand")
        self.assertIn("the body ran", self.run_script("cube").stderr)
        self.assertEqual(self.xbf("cube").read_bytes(), built, "written again from the build")
        # Written by another hand under its own seal, its key the model's still: the file is the model, taken, and left
        # as it is.
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        other = previous.sealed(built[:-previous.SEALED] + b"by hand")
        self.xbf("cube").write_bytes(other)
        self.assert_taken()
        self.assertEqual(self.xbf("cube").read_bytes(), other)
        # Gone: its id names nothing, and its run writes it again.
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        self.xbf("cube").unlink()
        self.assertIsNone(self.state_of(ident))
        self.assertIn("the body ran", self.run_script("cube").stderr)
        self.assertTrue(self.xbf("cube").is_file())

    def test_an_id_answers_after_a_restart_from_the_library_or_a_project_folder_alone(self) -> None:
        # Folders of its own: this test's project is the only one, and its Recents hold what it built.
        self.use(self.folder / "state", self.folder / "cache")
        self.start()
        built = self.said()
        self.run_script("cube")
        work = self.folder / "work" / "parts"
        work.mkdir(parents=True)
        dropped = work / "dropped.xbf"
        shutil.copyfile(self.xbf("cube"), dropped)  # a file another program drops in a project: nobody opens it
        launched = viewer_service.run([sys.executable, "-m", "cad._viewer", "--json", "--api-only",
                                      str(work.parent)], cwd=self.project, env=self.env)
        self.assertEqual(launched.returncode, 0, launched.stderr)
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()

        def read(ident: str) -> tuple[int, dict]:
            served = self.ask({"op": "http"})
            return get(f"{served['url']}/api/documents/{ident}", served["token"])

        # A project's file nobody opened: its folder knows it, for a verb before anything is served as for a page.
        # A model outside every project: the library knows its .xbf.
        # A verb reads the file it is given.
        dropped_id = file_id(self.folder / "work" / "parts" / "dropped.xbf")
        self.assertEqual(self.cli("inspect", str(self.xbf("cube"))).returncode, 0)
        status, found = read(built)
        self.assertEqual((status, found["local"]["path"], found["local"]["project"]), (200, self.xbf("cube").as_posix(), None))
        status, found = read(dropped_id)
        self.assertEqual((status, found["local"]["path"], found["local"]["project"]["folder"]), (200, dropped.as_posix(), "parts"))
        self.assertEqual(self.entry(dropped_id), None, "found, with no entry made for it")
        self.assertFalse((self.state / "documents").exists(), "and no record of either")
        # An unchanged run after the restart is taken from its file by its key.
        self.assert_taken()
        # A file that is gone names nothing: a 404, with no state and no command.
        dropped.unlink()
        status, gone = read(file_id(dropped))
        self.assert_was(gone.pop("path"), dropped)  # the file it was, for the page to say
        self.assertEqual((status, gone), (404, {
            "error": f"no document {file_id(dropped)} is here",
            "hint": "open the file from where it is now, or run the model's script again"}))
        refused = self.cli("inspect", str(dropped))
        self.assertEqual((refused.returncode, f"no document {dropped}" in refused.stderr), (2, True))
        self.assertEqual(read(derived_id(self.project / "cube.py", "cube"))[0], 404,
                         "an id of an earlier release's formula names nothing")

    def test_a_live_model_whose_xbf_is_gone_names_nothing_until_its_script_runs_again(self) -> None:
        ident = self.write("cube")
        self.run_script("cube")
        self.assertEqual(self.state_of(ident), "live")
        served = self.ask({"op": "http"})

        def answer(method: str, route: str, body: dict | None = None) -> tuple[int, dict]:
            request = urllib.request.Request(f"{served['url']}{route}", method=method,
                                             data=json.dumps(body).encode() if body is not None else None,
                                             headers={"Authorization": "Bearer " + served["token"],
                                                      "x-cad-viewer": "1", "content-type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read())

        missing = f"no document {self.xbf('cube')}"
        # Its worker holds its build still; its file is gone, so it is gone, to a page as to every verb.
        self.xbf("cube").unlink()
        status, gone = answer("GET", f"/api/documents/{ident}")
        self.assert_was(gone.pop("path"), self.xbf("cube"))
        self.assertEqual((status, gone), (404, {
            "error": f"no document {ident} is here",
            "hint": "open the file from where it is now, or run the model's script again"}))
        self.assertEqual(self.page(ident)[0], 404)
        status, gone = answer("POST", "/api/home", {"action": "opened", "id": ident})
        self.assert_was(gone.pop("path"), self.xbf("cube"))
        self.assertEqual((status, gone), (404, {"error": f"no document {ident} is here",
                                                "hint": "open the file from where it is now, or run the model's "
                                                        "script again"}))
        refused = self.cli("inspect", str(self.xbf("cube")))
        self.assertEqual((refused.returncode, missing in refused.stderr), (2, True))
        self.assertIsNone(self.state_of(ident))
        # Its script's next run writes the file again, and the document is back.
        self.run_script("cube")
        self.assertTrue(self.xbf("cube").is_file())
        self.assertEqual(self.state_of(ident), "live")
        self.assertEqual(answer("GET", f"/api/documents/{ident}")[0], 200)
        self.assertEqual(self.page(ident)[0], 200)
        self.assertEqual(answer("POST", "/api/home", {"action": "opened", "id": ident})[0], 200)
        self.assertEqual(self.cli("inspect", str(self.xbf("cube"))).returncode, 0)

    def test_a_live_model_whose_xbf_another_process_rewrote_is_that_file_until_its_script_runs_again(self) -> None:
        ident = self.write("cube")
        self.run_script("cube")
        self.write("wide", width=7.0)
        self.run_script("wide")
        version = self.version(ident)

        def inspected(*options: str, source: str = str(self.xbf("cube"))) -> dict:
            done = self.cli("inspect", source, *options, "--json")
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)

        def answered() -> tuple[str, list, list]:
            """Its state and size by its path, and the size of what an export of it writes."""
            summary = inspected()["summary"]
            done = self.cli("export", str(self.xbf("cube")), "exported.step")
            self.assertEqual(done.returncode, 0, done.stderr)
            exported = inspected(source=str(self.project / "exported.step"))["summary"]
            return summary["state"]["state"], summary["bounds"]["size"], exported["bounds"]["size"]

        self.assertEqual(answered(), ("live", [3.0, 2.0, 1.0], [3.0, 2.0, 1.0]))
        # Another model's .xbf copied over it in place, as git, a sync folder or cp writes it: the file is the
        # document at once, for every verb and for a page on it, which follows to the file.
        shutil.copyfile(self.xbf("wide"), self.xbf("cube"))
        self.assertNotEqual(self.version(ident), version)
        self.assertEqual(answered(), ("file", [7.0, 2.0, 1.0], [7.0, 2.0, 1.0]))
        self.assertEqual(self.state_of(ident), "file")
        self.assertEqual(self.page(ident)[1]["prototypes"][0]["key"], inspected("wide/face 1")["key"])
        # Its script's next run writes the file again, and holds it.
        self.run_script("cube")
        self.assertEqual(answered(), ("live", [3.0, 2.0, 1.0], [3.0, 2.0, 1.0]))

    def test_an_xbf_that_is_no_document_cad_wrote_is_refused_in_one_line_by_every_verb(self) -> None:
        self.write("cube")
        self.run_script("cube")
        whole = self.xbf("cube").read_bytes()
        for name, data, why in (("garbage", b"garbage", "another file"), ("cut", whole[:len(whole) // 2], "cut short")):
            path = self.project / f"{name}.xbf"
            path.write_bytes(data)
            said = f"{path} is no .xbf cad wrote: it is {why}"
            for verb, *rest in (("inspect",), ("export", "out.step"), ("snapshot", "out.png")):
                with self.subTest(name=name, verb=verb):
                    refused = self.cli(verb, str(path), *rest)
                    lines = refused.stderr.strip().splitlines()
                    self.assertEqual((refused.returncode, len(lines), lines[-1].endswith(f" {verb}: {said}")),
                                     (2, 1, True), refused.stderr)
            refused = self.cli("export", str(path), "out.step", "--json")
            self.assertEqual((refused.returncode, json.loads(refused.stdout)),
                             (2, {"ok": False, "error": said, "reason": "invalid_argument"}))
            self.assertEqual(self.cli("inspect", str(self.xbf("cube"))).returncode, 0, "the engine reads on")

    def test_two_unchanged_runs_leave_one_version_and_the_page_idle(self) -> None:
        # A document is what its last run made: nothing ran, nothing changed, so a page has nothing to fetch.
        ident = self.said()
        self.assertIn("the body ran", self.run_script("cube").stderr)
        first = self.run_script("cube")
        self.assertIn("nothing ran", first.stdout)
        version = self.version(ident)
        second = self.run_script("cube")
        self.assertIn("nothing ran", second.stdout)
        self.assertEqual(self.version(ident), version, "nothing written: a watching page hears nothing")
        self.said(width=5.0)
        edited = self.run_script("cube")
        self.assertIn("the body ran", edited.stderr)
        self.assertNotEqual(self.version(ident), version, "an edit is a new version")

    def test_failed_revisions_before_a_restart_leave_the_xbf_to_take(self) -> None:
        self.said()
        self.run_script("cube")
        for broken in ("    return bd.Box(WIDTH, 2, 1", "    assert WIDTH < 0, 'too wide'\n    return bd.Box(WIDTH, 2, 1)",
                       "    return bd.fillet(bd.Box(WIDTH, 2, 1).edges(), radius=50)"):
            self.said(broken)
            failed = viewer_service.run([sys.executable, "cube.py"], cwd=self.project, env=self.env)
            self.assertNotEqual(failed.returncode, 0, broken)
        self.said()
        self.run_script("cube")
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        self.assert_taken()

    def test_a_step_alone_writes_its_file_alone_says_so_and_builds_again_after_a_restart(self) -> None:
        (self.project / "plate.py").write_text(textwrap.dedent(STEPPED.format(width=4)), encoding="utf-8")
        declared = self.project / "plate.step"
        warning = ("warning: plate saves no .xbf (no @xbf): once its worker is gone, its next run builds it again "
                   "from scratch; add @xbf to save it")
        done = self.run_script("plate")
        self.assertIn("the body ran", done.stderr)
        self.assertIn(warning, done.stdout)
        ident = file_id(declared)
        self.assertIn(f"\n  {declared} (written", done.stdout)
        self.assertEqual(sorted(path.name for path in self.project.iterdir()), ["plate.py", "plate.step"], "no .xbf")
        self.assertIsNone(self.entry(ident), "no document: nothing of it in the library")
        # Warm: taken from the worker's memory, nothing ran, and said again.
        warm = self.run_script("plate")
        self.assertIn("took plate.py::plate warm in", warm.stdout)
        self.assertIn(warning, warm.stdout)
        # After a restart, built from nothing: no .xbf to take it from.
        self.assertEqual(self.cli("stop").returncode, 0)
        self.start()
        cold = self.run_script("plate")
        self.assertIn("the body ran", cold.stderr)
        self.assertIn(warning, cold.stdout)
        # With @xbf, no warning.
        self.write("cube")
        self.assertNotIn("warning:", self.run_script("cube").stdout)


if __name__ == "__main__":
    unittest.main()
