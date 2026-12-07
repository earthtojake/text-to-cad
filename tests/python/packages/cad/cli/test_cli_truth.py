"""What the verbs say of what they read, on tiny models in a record folder of the test's own: a
document whose code changed since is read as its last run, with nothing
said, since when to run the code again is the agent's call; a failed run's traceback
is printed once; a STEP holds no closure because the format carries none; a part ref answers where
the part stands; and a mesh file answers what it holds, or what to do."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock
from pathlib import Path

from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

# Two models in one script, so one worker builds both: ``box``, a part placed off the origin, and
# ``bad``, which fails once the script says so. cad is imported first, so its lazy kernel binds
# ``build123d`` (an editable install has no ``.pth`` to do it sooner).
SCRIPT = """
from cad import xbf

import build123d as bd

FAIL = {fail}


@xbf
def box():
    link = bd.Pos(30, 5, 0) * bd.Rot(0, 0, 90) * bd.Box(4, 8, 2)
    link.label = "link"
    return bd.Compound(children=[link], label="box")


@xbf
def bad():
    assert not FAIL, "blade count must be positive"
    return bd.Box(1, 1, 1)


if __name__ == "__main__":
    box()
    bad()
"""


class VerbsTest(unittest.TestCase):
    """One engine and one script for the class. ``bad`` is built, opened (so the engine follows its
    builds), then fails; the script is then edited, after ``box`` was built by that run."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-cli-truth-")))
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.addClassCleanup(shutil.rmtree, engine, True)
        cls.env = viewer_service.watched({**os.environ, "PYTHONPATH": str(SRC), "CAD_RUNTIME_DIR": str(engine),
                                         "CAD_STATE_DIR": str(cls.folder / "state"),
                                         "CAD_CACHE_DIR": str(cls.folder / "cache")},
                                        cls.addClassCleanup)
        cls.addClassCleanup(cls.run_, "-m", "cad._cli.engine_verbs", "stop")
        script = cls.folder / "parts.py"
        script.write_text(textwrap.dedent(SCRIPT.format(fail=False)), encoding="utf-8")
        built = cls.run_("parts.py")
        assert built.returncode == 0, built.stderr
        # Each model named by the .xbf its run wrote, beside the script, as the run's report says it: by its absolute
        # path, though the script was given relative.
        cls.box, cls.bad = str(cls.folder / "box.xbf"), str(cls.folder / "bad.xbf")
        assert all(f"\n  {xbf} (written" in built.stdout for xbf in (cls.box, cls.bad)), built.stdout
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(engine)}):  # a page opened on it, by the viewer
            from cad._engine.client import request

            cls.views = [request({"op": "serve", "path": cls.box})["url"]]
        assert cls.run_("-m", "cad._cli.engine_verbs", "inspect", cls.bad).returncode == 0
        script.write_text(textwrap.dedent(SCRIPT.format(fail=True)), encoding="utf-8")
        cls.failed = cls.run_("parts.py")
        with script.open("a", encoding="utf-8") as handle:
            handle.write("# an edit\n")
        cls.script = script

    @classmethod
    def run_(cls, *args: str):
        return viewer_service.run([sys.executable, *args], cwd=cls.folder, env=cls.env)

    def cli(self, *args: str):
        return self.run_("-m", "cad._cli.engine_verbs", *args)

    def state_line(self, ident: str) -> str:
        """What ``cad inspect`` says the document is now, its times as ``N``."""
        line = next(line for line in self.cli("inspect", ident).stdout.splitlines() if line.startswith("state "))
        return re.sub(r"\d+", "N", line)

    def said(self, xbf: str, ref: str, words: str | None) -> None:
        """Every verb reading the model's ``xbf`` succeeds and says ``words`` (its verb's -ing form in place of
        ``{doing}``) once on stderr; nothing at all on stderr where ``words`` is None."""
        stem = Path(xbf).stem
        verbs = [("export", [str(self.folder / f"{stem}-said.glb")]), ("inspect", []), ("inspect", [ref]),
                 ("snapshot", [str(self.folder / f"{stem}-said.png"), "--width", "64", "--height", "48"])]
        for verb, args in verbs:
            done = self.cli(verb, xbf, *args)
            self.assertEqual(done.returncode, 0, done.stderr)
            if words is None:
                self.assertEqual(done.stderr, "", f"{verb} {args}")
                continue
            doing = {"export": "exporting", "snapshot": "drawing"}.get(verb, "inspecting")
            self.assertEqual(done.stderr.count(words.format(doing=doing) + "\n"), 1, f"{verb} {args}: {done.stderr}")

    def test_a_document_whose_code_changed_is_read_as_its_last_run_with_nothing_said(self) -> None:
        self.said(self.box, "box/link", None)
        self.assertEqual(self.state_line(self.box), "state       live, built Ns ago")

    def test_a_document_whose_last_run_failed_is_said_to_be_its_previous_good_build(self) -> None:
        self.said(self.bad, "bad", f"the last run of bad failed; {{doing}} its previous good build; "
                                   f"fix {self.script} and run it again")
        self.assertIn("failed", self.state_line(self.bad))

    def test_a_failed_run_prints_the_models_frames_once_then_the_line_naming_it(self) -> None:
        self.assertEqual(self.failed.returncode, 1)
        lines = self.failed.stderr.splitlines()
        self.assertEqual(lines[0], "Traceback (the model's frames):")
        # The program stopped there: the line after says so.
        self.assertEqual(lines[-3:], ["AssertionError: blade count must be positive",
                                      "failed parts.py::bad",
                                      "the run stopped at bad"])  # its last call: nothing after it goes unbuilt
        self.assertEqual(self.failed.stderr.count("Traceback"), 1, self.failed.stderr)

    def test_a_refused_pose_leaves_the_document_as_it_was(self) -> None:
        """A snapshot refused before it draws -- a pose the document cannot take -- is the
        request's refusal, never its document's build failure: status, export and inspect say
        what they said before, and nothing says the last run failed."""
        before = self.state_line(self.box)
        self.assertNotIn("failed", before)
        refused = self.cli("snapshot", self.box, str(self.folder / "posed.png"), "--pose", '{"ja": 45}')
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("no joints to pose", refused.stderr)
        self.assertEqual(self.state_line(self.box), before)
        for verb, args in (("export", [str(self.folder / "after.stl")]), ("inspect", [])):
            done = self.cli(verb, self.box, *args)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("failed", done.stderr)

    def test_a_wrote_line_names_each_path_absolute_however_it_was_given(self) -> None:
        """An absolute path outside the working folder and a relative one are each named by an absolute path, for
        export and snapshot alike."""
        elsewhere = Path(tempfile.mkdtemp(prefix="engine-wrote-"))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        small = ["--width", "64", "--height", "48"]
        verbs = [("export", str(elsewhere / "box.stl"), []), ("export", "box.stl", []),
                 ("snapshot", str(elsewhere / "box.png"), small), ("snapshot", "box.png", small)]
        for verb, out, extra in verbs:
            done = self.cli(verb, self.box, out, *extra)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(done.stdout.startswith("wrote "), f"{verb} {out}: {done.stdout}")
            named = done.stdout.removeprefix("wrote ").split(" (")[0]
            self.assertTrue(os.path.isabs(named), f"{verb} {out}: {done.stdout}")
            self.assertEqual(os.path.realpath(named), os.path.realpath(self.folder / out), f"{verb} {out}")
            if verb == "export":  # a small file's size in KB (or bytes), never "0.0 MB"
                self.assertRegex(done.stdout, r"\((\d+ B|\d+\.\d KB)\) in ", done.stdout)
            else:  # a model's picture says its display as a file's does
                self.assertRegex(done.stdout, r"\(64x48, solid\) in ", done.stdout)

    def test_the_page_link_a_run_prints_names_its_document_and_no_other_link_does(self) -> None:
        """A page's link -- the viewer's page of a document, its token in the query -- is the file it shows
        wherever a verb takes a document, a generated parser's (``dfm``) too; a link to another address, to a page of
        this server that is no document's, and one of a document it holds none of, are refused in one line, none of
        them saying the token; and the id in a page's link, given alone, names nothing."""
        from cad._engine.ids import file_id

        ident = file_id(Path(self.box))
        link = self.views[0]
        self.assertRegex(link, rf"^http://127\.0\.0\.1:\d+/p/{ident}\?token=\S+$")
        token = link.partition("token=")[2]

        def command(verb: str, *args: str):
            done = self.run_("-m", "cad._cli", verb, *args)
            self.assertNotIn(token, done.stdout + done.stderr, f"cad {verb} {args[:1]} says the token")
            return done

        out = self.folder / "linked.glb"
        done = command("export", link, str(out))
        self.assertEqual((done.returncode, out.is_file()), (0, True), done.stderr)
        done = command("inspect", link + "#box/link")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('"path": "box/link"', done.stdout)
        done = command("dfm", link, "--process", "cnc", "--json")
        self.assertEqual(json.loads(done.stdout)["path"], self.box, done.stderr)
        # A page's link of a release before /p/<id>, which the server sends on to it, names the same document.
        done = command("inspect", link.replace(f"/p/{ident}", f"/{ident}") + "#box/link")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('"path": "box/link"', done.stdout)
        port = link.split(":")[2].split("/")[0]
        other = {"another address": link.replace(f":{port}/", ":9/"),
                 "a web page": f"http://example.com/{ident}?token={token}",
                 "a page of this server that is no document's": f"http://127.0.0.1:{port}/?token={token}"}
        for what, text in other.items():
            with self.subTest(what):
                done = command("export", text, str(self.folder / "refused.glb"))
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertRegex(done.stderr, r"^cad export: http://[^?\s]+ is a web link, not a file cad export takes: it takes "
                                              r"a file \(.xbf, [^\n]*\) or a link \(a cad\.fun page, "
                                              r"https://cad\.fun/p/<id>, or a page of this computer's viewer\)\n$")
        unheld = "01234567-89ab-cdef-0123-456789abcdef"
        done = command("export", link.replace(ident, unheld), str(self.folder / "refused.glb"))
        self.assertEqual((done.returncode, done.stderr),
                         (2, f"cad export: http://127.0.0.1:{port}/p/{unheld} is a page of no file this computer "
                             "holds\n"))
        # The id alone is no file and no link: refused as any other word is, by every verb, and by the library's.
        for verb, args in (("export", [str(self.folder / "refused.glb")]), ("inspect", []),
                           ("snapshot", [str(self.folder / "refused.png")]), ("dfm", ["--process", "cnc"])):
            with self.subTest(verb=verb):
                done = command(verb, ident, *args)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
                self.assertTrue(done.stderr.startswith(f"cad {verb}: {ident} is not a file cad {verb} takes: it takes a "
                                                       "file ("), done.stderr)
                self.assertIn(") or a link", done.stderr)
        from cad._engine import api

        for verb in (lambda: api.export(ident, str(self.folder / "refused.glb")),
                     lambda: api.inspect(ident), lambda: api.snapshot(ident, str(self.folder / "refused.png"))):
            with self.assertRaises(ValueError):
                verb()

    def test_the_link_cad_viewer_prints_names_its_file_and_its_id_alone_names_nothing(self) -> None:
        """The link ``cad viewer FILE`` prints names that file wherever a document is taken, before any browser
        opened its page (a job's input among them); the id in it, given alone, is refused by ``cad fea`` and ``cad
        viewer`` as by every verb, and a ref that starts with it names another file than the document."""
        from cad._engine.ids import file_id

        other = self.folder / "other.xbf"
        shutil.copyfile(self.box, other)
        dist = self.folder / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text("<!doctype html><title>CAD</title>", encoding="utf-8")
        done = self.run_("-m", "cad._cli", "viewer", str(other), "--no-open", "--json", "--dist", str(dist))
        self.assertEqual(done.returncode, 0, done.stderr)
        link = json.loads(done.stdout)["url"]
        token = link.partition("token=")[2]
        ident = file_id(other)
        self.assertIn(f"/p/{ident}?token=", link)
        done = self.run_("-m", "cad._cli", "inspect", link, "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        out = self.folder / "job.png"
        job = json.dumps({"input": link, "outputs": [str(out)]})
        done = self.run_("-m", "cad._cli", "snapshot", "--job", job)
        self.assertEqual((done.returncode, out.is_file()), (0, True), done.stderr)
        done = self.run_("-m", "cad._cli", "snapshot", "--job", json.dumps({"input": ident, "outputs": [str(out)]}))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"{ident} is neither a document (.xbf, .step) nor a file the stills draw", done.stderr)
        self.assertIn("the cad command takes a link to one too", done.stderr)
        done = self.run_("-m", "cad._cli", "fea", ident)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertTrue(done.stderr.startswith(f"cad fea: {ident} is not a file cad fea takes: it takes a file ("),
                        done.stderr)
        done = self.run_("-m", "cad._cli", "viewer", ident, "--no-open", "--json", "--dist", str(dist))
        self.assertEqual((done.returncode, json.loads(done.stdout)),
                         (2, {"ok": False, "error": f"no such file: {ident}", "reason": "not_found"}))
        done = self.run_("-m", "cad._cli", "inspect", str(other), f"{ident}#box/link")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"the ref's file is {ident}, not {other.resolve()}", done.stderr)
        self.assertNotIn(token, done.stdout + done.stderr)

    def test_a_step_cadgen_exported_holds_no_closure_because_the_format_carries_none(self) -> None:
        self.assertEqual(self.cli("export", self.box, str(self.folder / "box.step")).returncode, 0)
        closure = self.cli("inspect", "box.step", "--query", "closure")
        self.assertEqual(closure.returncode, 1)
        self.assertEqual(closure.stderr, f"python -m cad._cli.engine_verbs inspect: {self.folder / 'box.step'} holds no build "
                                         "closure: a STEP file "
                                         "carries none, only an .xbf does; inspect the model's .xbf for its closure, or "
                                         f"name a ref in the file (cad inspect {self.folder / 'box.step'} REF)\n")
        summary = self.cli("inspect", "box.step")
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertEqual(summary.stdout.splitlines()[-1], "closure     none: a STEP file carries none, only an .xbf "
                                                          "does (a model's .xbf, inspected, has one)")

    def test_an_xbf_file_summary_shows_the_same_closure_as_the_closure_query(self) -> None:
        xbf = self.folder / "inspect-box.xbf"
        script = self.folder / "inspect-box.py"
        script.write_text(textwrap.dedent("""
            from cad import xbf
            import build123d as bd

            @xbf("inspect-box.xbf")
            def box():
                return bd.Box(4, 8, 2)

            if __name__ == "__main__":
                box()
        """), encoding="utf-8")
        built = self.run_(script.name)
        self.assertEqual(built.returncode, 0, built.stderr)

        def inspect(*options: str):
            return self.run_("-c", "from cad._cli import main; raise SystemExit(main())",
                             "inspect", str(xbf), *options)

        closure = inspect("--query", "closure", "--json")
        self.assertEqual(closure.returncode, 0, closure.stderr or closure.stdout)
        expected = json.loads(closure.stdout)
        self.assertEqual(expected["source"]["function"], "box")
        for options in (("--json",), ("--query", "structure", "--json"), ()):
            with self.subTest(options=options):
                done = inspect(*options)
                self.assertEqual(done.returncode, 0, done.stderr or done.stdout)
                if options:
                    self.assertEqual(json.loads(done.stdout)["closure"], expected)
                else:
                    self.assertIn("\nclosure\n", done.stdout)
                    # the closure, then how to build it again (``cli._rebuild``)
                    found, _end = json.JSONDecoder().raw_decode(done.stdout.split("\nclosure\n", 1)[1])
                    self.assertEqual(found, expected)

    def test_a_part_ref_answers_where_the_part_stands_and_its_world_bounds(self) -> None:
        shown = self.cli("inspect", self.box, "box/link")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        found = json.loads(shown.stdout)
        self.assertEqual(found["placement"], {"origin": [30.0, 5.0, 0.0], "x": [0.0, 1.0, 0.0], "y": [-1.0, 0.0, 0.0],
                                              "z": [0.0, 0.0, 1.0]})
        self.assertEqual(found["bounds"], {"min": [26.0, 3.0, -1.0], "max": [34.0, 7.0, 1.0], "size": [8.0, 4.0, 2.0]})


class MeshTest(unittest.TestCase):
    """``inspect`` of a mesh file, which needs no engine: a GLB's own facts, read from its JSON once it reads whole; an
    STL's, and a ref into any mesh, refused in words that say what to do."""

    def test_a_glb_tells_its_nodes_meshes_and_animations_and_an_stl_what_to_do(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="cli-truth-mesh-"))
        self.addCleanup(shutil.rmtree, folder, True)
        document = json.dumps({"asset": {"version": "2.0"}, "nodes": [{"mesh": 0}, {"children": [0]}],
                               "meshes": [{"primitives": []}],
                               "accessors": [{"count": 2, "componentType": 5126, "type": "SCALAR", "min": [0.0],
                                              "max": [2.5]}],
                               "animations": [{"name": "spin", "samplers": [{"input": 0, "output": 0}],
                                               "channels": []}]}).encode()
        document += b" " * (-len(document) % 4)
        (folder / "rotor.glb").write_bytes(struct.pack("<III", 0x46546C67, 2, 20 + len(document))
                                           + struct.pack("<II", len(document), 0x4E4F534A) + document)
        (folder / "rotor.stl").write_text("solid rotor\nendsolid rotor\n", encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(SRC)}

        def inspect(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, "-m", "cad._cli.engine_verbs", "inspect", *args], cwd=folder, env=env,
                                  capture_output=True, text=True, timeout=120)

        here = Path(os.path.realpath(folder))  # each file named by its absolute path, given relative
        shown = inspect("rotor.glb")
        self.assertEqual((shown.returncode, shown.stdout.splitlines()), (0, [
            f"{here / 'rotor.glb'}  a mesh (GLB)", "nodes       2", "meshes      1", "animations", "  spin  2.5 s",
            "closure     none: a mesh carries none, only an .xbf does"]))
        refused = inspect("rotor.stl")
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(refused.stderr, f"python -m cad._cli.engine_verbs inspect: {here / 'rotor.stl'} is a mesh: it has no "
                                         "B-rep for a "
                                         "ref to name and no build closure (only an .xbf carries one); inspect reads "
                                         f"nothing more of it: `cad viewer {here / 'rotor.stl'}` shows it, and the document it "
                                         "was exported from, inspected, tells the rest\n")
        self.assertIn(f"`cad inspect {here / 'rotor.glb'}` alone tells its nodes, meshes and animations",
                      inspect("rotor.glb", "rotor").stderr)
        # A GLB cut short -- its accessor reads more than its buffer holds -- is refused as the snapshot and the
        # export refuse it: one verdict per file.
        short = json.dumps({"asset": {"version": "2.0"}, "nodes": [{"mesh": 0}], "meshes": [{"primitives": [
                                {"attributes": {"POSITION": 0}}]}], "buffers": [{"byteLength": 36}],
                            "bufferViews": [{"buffer": 0, "byteLength": 36}],
                            "accessors": [{"bufferView": 0, "count": 3, "componentType": 5126, "type": "VEC3"}]}).encode()
        short += b" " * (-len(short) % 4)
        binary = b"\0" * 12  # 12 of the 36 bytes its buffer view says
        (folder / "short.glb").write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(short) + len(binary))
                                           + struct.pack("<II", len(short), 0x4E4F534A) + short
                                           + struct.pack("<II", len(binary), 0x004E4942) + binary)
        cut = inspect("short.glb")
        self.assertEqual((cut.returncode, cut.stdout), (2, ""), cut.stderr)
        self.assertIn("buffer view 0 does not hold the 3 elements an accessor reads", cut.stderr)
        # A compressed GLB, whose numbers the snapshot and the export do not read, is told from its JSON all the same.
        packed = json.loads(short)
        packed["extensionsUsed"] = ["KHR_draco_mesh_compression"]
        packed = json.dumps(packed).encode()
        packed += b" " * (-len(packed) % 4)
        whole = b"\0" * 36
        (folder / "packed.glb").write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(packed) + len(whole))
                                            + struct.pack("<II", len(packed), 0x4E4F534A) + packed
                                            + struct.pack("<II", len(whole), 0x004E4942) + whole)
        told = inspect("packed.glb")
        self.assertEqual(told.returncode, 0, told.stderr)
        self.assertRegex(told.stdout, r"meshes +1\n")


if __name__ == "__main__":
    unittest.main()
