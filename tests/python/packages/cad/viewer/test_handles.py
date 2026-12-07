"""A model call returns its document's handle -- never a bare shape, never a report -- and
``xbf(shape, name=...)`` makes a document of a shape a program holds.

A handle has the document's id and page; its ``shape`` is transferred into the caller, the kernel
loaded, on first access and never before; ``handle.export(...)`` is ``export(handle, ...)``. Inside a
body a child's call returns its handle too, whose ``shape`` is the result in the worker, which the
caller composes. A shape handed over is held, cached and served as a drained document is, its page
and its export work, its record says a program the engine did not run showed it (no command builds
it again), ``name=`` names it, and the animations passed with it are baked into its GLB. Through a
real daemon in private engine, state and cache folders."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

from tests.python.support.ids import model_id  # noqa: E402

PARTS = """
import build123d as bd
from cad import xbf


@xbf
def peg():
    return bd.Cylinder(2, 10)


@xbf("XBF/base.xbf")
def base():
    first, second = peg(), peg()
    # A child's call is its handle, inside the body too: its id, no page yet, its result here.
    assert type(first).__name__ == "Document" and first.id == peg.id and first.url is None, first
    return bd.Compound(children=[bd.Box(20, 20, 3), first.shape.moved(bd.Pos(5, 0, 6)),
                                 second.shape.moved(bd.Pos(-5, 0, 6))], label="base")
"""

CALLER = """
import json
import sys

import cad
import parts

handle = parts.base()
before = "OCP" in sys.modules
shape = handle.shape
handle.export("out/a.step")
cad.export(handle, "out/b.step")
print("RESULT " + json.dumps({
    "type": type(handle).__name__, "id": handle.id, "url": handle.url, "name": handle.name,
    "kernel_before": before, "kernel_after": "OCP" in sys.modules, "volume": shape.volume,
    "labels": sorted(child.label for child in shape.children), "again": handle.shape is shape}))
"""

# Eight models with no file of their own, each body noting its run (an append: an output, which no
# key hears), exported by their functions and one by its handle, and drawn by a function.
EIGHT = """
import pathlib

import build123d as bd
from cad import xbf

RUNS = pathlib.Path(__file__).with_name("runs.txt")


def _box(name, size):
    with RUNS.open("a", encoding="utf-8") as runs:
        runs.write(name + "\\n")
    box = bd.Box(size, size, size)
    box.label = name
    return box
""" + "".join(f"""

@xbf
def m{at}():
    return _box("m{at}", {at + 1})
""" for at in range(8))

EXPORTER = """
import json

import cad
import eight

MODELS = [getattr(eight, f"m{at}") for at in range(8)]
for found in MODELS:
    cad.export(found, f"out/{found.name}.step")
eight.m0().export("out/handle.step")
cad.snapshot(eight.m1, "out/m1.png", width=64, height=48)
print("RESULT " + json.dumps({"ok": True}))
"""

HANDED = """
import json

import build123d as bd
from cad import xbf
from cad.build123d import animation

lid = bd.Box(10, 10, 2)
lid.label = "lid"
crate = bd.Compound(children=[bd.Box(10, 10, 10), lid.moved(bd.Pos(0, 0, 6))], label="crate")
lift = animation(crate, "lift", duration=2).translation("lid", by=(0, 0, 10), end=2)
handle = xbf(crate, name="crate", animations=[lift])
handle.export("crate.glb", "crate.step")
tag = xbf(bd.Box(1, 1, 1), name="tag")
xbf(bd.Box(2, 2, 2), name="spare/pin")  # its .xbf is <name>.xbf joined to the script's folder, whatever the name
xbf(bd.Box(1, 1, 3), "pegs/peg-v1.xbf", name="peg")  # a path given second: there, relative to the script
from cad import step

step(crate, "loose/crate.step")  # that one file of the shape, now: no .xbf, no document
print("RESULT " + json.dumps({"id": handle.id, "url": handle.url, "same": handle.shape is crate, "tag": tag.id}))
"""


HINGE = """
import build123d as bd
from cad import xbf
from cad.build123d import mechanism_state, posed


@xbf
def hinge():
    base = bd.Box(100, 60, 20, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    arm = bd.Pos(40, 0, 20) * bd.Box(120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    base.label, arm.label = "base", "arm"
    elbow = bd.Axis((40, 0, 20), (0, -1, 0))
    bd.RevoluteJoint("elbow", base, axis=elbow, angular_range=(-10, 120))
    bd.RigidJoint("elbow", arm, bd.Plane(origin=elbow.position, z_dir=elbow.direction).location)
    base.joints["elbow"].attach(arm.joints["elbow"], angle=0)
    assembly = bd.Compound(children=[base, arm], label="hinge")
    return mechanism_state(assembly, "open", elbow=90)


@xbf
def hinge_open():
    return posed(hinge().shape, "open")
"""

POSER = """
import json

from cad.build123d import posed
from hinge import hinge, hinge_open


def arm(shape):
    box = next(part for part in shape.leaves if part.label == "arm").bounding_box()
    return [round(value, 6) for value in (*box.min, *box.max)]


handle = hinge()
try:
    posed(handle.shape, "open")
    refused = None
except ValueError as error:
    refused = str(error)
print("RESULT " + json.dumps({"built": arm(handle.shape), "posed": arm(posed(handle, "open")),
                              "valued": arm(posed(handle, {"elbow": 90})), "in_body": arm(hinge_open().shape),
                              "refused": refused}))
"""


# A child whose sub-assemblies stand turned and moved, and two readers of its ``.shape``: a body
# (``inside``, which notes what it read) and the program itself.
NESTED = """
import json
import pathlib

import build123d as bd
from cad import xbf


def tree(node, path=()):
    location = node.location.wrapped.Transformation()
    box = node.bounding_box()
    rows = [{"path": list(path), "kind": node.wrapped.ShapeType().name, "label": node.label,
             "location": [round(location.Value(row, column), 6) + 0.0 for row in (1, 2, 3) for column in (1, 2, 3, 4)],
             "box": [round(value, 6) + 0.0 for value in (*box.min, *box.max)]}]
    for at, child in enumerate(node.children or ()):
        rows += tree(child, path + (at,))
    return rows


@xbf
def arm():
    base = bd.Box(40, 40, 10).located(bd.Location((0, 0, 5)))
    servo = bd.Box(20, 10, 8).located(bd.Location((10, 0, 0)))
    screw = bd.Cylinder(1.5, 6).located(bd.Location((1, 2, 3), (0, 30, 0)))
    base.label, servo.label, screw.label = "base", "servo", "screw"
    clamp = bd.Compound(children=[screw], label="clamp").located(bd.Location((0, 5, 0), (90, 0, 0)))
    elbow = bd.Compound(children=[servo, clamp], label="elbow").located(bd.Location((100, 0, 0), (0, 0, 180)))
    return bd.Compound(children=[base, elbow], label="arm")


@xbf
def inside():
    shape = arm().shape
    pathlib.Path(__file__).with_name("inside.json").write_text(json.dumps(tree(shape)), encoding="utf-8")
    return shape


if __name__ == "__main__":
    inside()
    print("RESULT " + json.dumps({"inside": json.loads(pathlib.Path(__file__).with_name("inside.json").read_text()),
                                  "caller": tree(arm().shape)}))
"""


def _served(url: str, ident: str) -> dict:
    """The document a page serves (the structure it reads in its bytes: its read, then its file), with the token its
    URL carries."""
    from tests.python.support.store_fixtures import shown

    from urllib.parse import urlsplit

    page, _, query = url.partition("?")
    base = "{0.scheme}://{0.netloc}".format(urlsplit(page))
    token = dict(part.split("=", 1) for part in query.split("&") if "=" in part).get("token", "")
    status, found = shown(base, ident, token)
    assert status == 200, found
    return found


def _glb_json(path: Path) -> dict:
    data = path.read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + length])


class HandleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="handles-")))
        cls.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.state, cls.cache = cls.folder / "state", cls.folder / "cache"
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        cls.addClassCleanup(shutil.rmtree, cls.engine, True)
        cls.env = viewer_service.watched({**os.environ, "PYTHONPATH": str(SRC), "CAD_RUNTIME_DIR": str(cls.engine),
                                         "CAD_STATE_DIR": str(cls.state), "CAD_CACHE_DIR": str(cls.cache)},
                                        cls.addClassCleanup)
        cls.addClassCleanup(cls.cli, "stop")

    @classmethod
    def cli(cls, *args: str):
        return viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", *args], cwd=cls.folder, env=cls.env)

    def restart(self) -> None:
        """The class's engine stopped, and started again (``cad server start``'s): its documents from its cache."""
        self.assertEqual(self.cli("stop").returncode, 0)
        viewer_service.start(self.env)

    def project(self, name: str, files: dict[str, str]) -> Path:
        folder = self.folder / name
        folder.mkdir()
        for file, text in files.items():
            (folder / file).write_text(textwrap.dedent(text), encoding="utf-8")
        return folder

    def run_python(self, *args: str, cwd: Path, input: str | None = None) -> dict:
        done = viewer_service.run([sys.executable, *args], cwd=cwd, env=self.env, input=input)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.rsplit("RESULT ", 1)[1])

    def ask(self, message: dict) -> dict:
        from cad._engine.client import request

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):
            return request(message, start=False) or {}

    def serve(self, ident: str) -> str:
        """The page the viewer serves document ``ident`` at, asked at its door as ``cad viewer`` asks."""
        viewer_service.start(self.env)
        answer = self.ask({"op": "serve", "path": ident})
        self.assertTrue(answer.get("ok"), answer)
        return answer["url"]

    def test_a_call_returns_a_handle_whose_shape_loads_on_first_access_and_a_child_s_composes(self) -> None:
        project = self.project("parts", {"parts.py": PARTS, "caller.py": CALLER})
        found = self.run_python("caller.py", cwd=project)
        ident = model_id(project / "parts.py", "base", xbf="XBF/base.xbf")
        self.assertEqual((found["type"], found["id"], found["name"]), ("Document", ident, "base"))
        self.assertIsNone(found["url"], "a build reports its document's id and files, and no page")
        self.assertEqual((found["kernel_before"], found["kernel_after"]), (False, True),
                         "the shape is transferred, and the kernel loaded, on its first access alone")
        self.assertAlmostEqual(found["volume"], 20 * 20 * 3 + 2 * 3.141592653589793 * 2 ** 2 * 10, places=3)
        self.assertEqual(found["labels"], ["part1", "peg", "peg"], "the built shape, the children's results placed")
        self.assertTrue(found["again"], "transferred once")
        self.assertEqual((project / "out/a.step").read_bytes(), (project / "out/b.step").read_bytes(),
                         "handle.export is export(handle)")
        # The viewer finds it by the id its build recorded.
        self.assertEqual(_served(self.serve(ident), ident)["name"], "base", "its page serves it")

    def test_a_model_exported_by_its_function_is_built_as_its_call_is_never_cold(self) -> None:
        """``export(model, path)`` is the model's call, then its handle's export: eight in one program
        run once, replay in the next run, and after a restart are taken from their .xbf files --
        no body runs again -- and write what the handle form writes, byte for byte. (A document taken
        from its .xbf writes its STEP as read back, a signed zero apart from the live build's: the
        handle form's the same.)"""
        project = self.project("eight", {"eight.py": EIGHT, "exporter.py": EXPORTER})
        runs = project / "runs.txt"
        self.run_python("exporter.py", cwd=project)
        self.assertEqual(sorted(runs.read_text(encoding="utf-8").split()), sorted(f"m{at}" for at in range(8)),
                         "each body ran once, the handle's call and the snapshot's reusing the first")
        first = {path.name: path.read_bytes() for path in (project / "out").glob("*.step")}
        self.assertEqual(first["m0.step"], first["handle.step"], "the function form writes the handle form's bytes")
        self.run_python("exporter.py", cwd=project)
        self.assertEqual(len(runs.read_text(encoding="utf-8").split()), 8, "a second program's run replays")
        self.restart()
        self.run_python("exporter.py", cwd=project)
        self.assertEqual(len(runs.read_text(encoding="utf-8").split()), 8, "after a restart: taken from each .xbf")
        self.assertEqual((project / "out/m0.step").read_bytes(), (project / "out/handle.step").read_bytes(),
                         "taken from its .xbf too, the function form writes the handle form's bytes")

    def test_a_shape_handed_over_is_its_xbf_served_exported_and_never_rebuilt(self) -> None:
        from cad._engine.ids import file_id

        project = self.project("handed", {"hand.py": HANDED})
        found = self.run_python("hand.py", cwd=project)
        ident = file_id(project / "crate.xbf")
        self.assertEqual((found["id"], found["tag"], found["same"]), (ident, file_id(project / "tag.xbf"), True),
                         "a shape's id is its .xbf's")
        # The viewer finds it by the id its save recorded.
        self.assertEqual(_served(self.serve(ident), ident)["name"], "crate", "its page serves it")
        self.assertEqual([clip["name"] for clip in _glb_json(project / "crate.glb").get("animations") or []],
                         ["lift"], "the animations passed are baked into its GLB")
        self.assertTrue((project / "crate.step").is_file())
        # A model always writes its .xbf: handed over from a script, <name>.xbf beside it, its document.
        from cad._engine import document

        self.assertEqual(sorted(path.name for path in project.glob("*.xbf")), ["crate.xbf", "tag.xbf"])
        self.assertEqual(document.Loaded(project / "crate.xbf").structure()["name"], "crate")
        self.assertTrue((project / "spare" / "pin.xbf").is_file())
        self.assertEqual(((project / "pegs" / "peg-v1.xbf").is_file(), (project / "peg.xbf").exists()), (True, False))
        # step(shape, path) writes that file of it alone, as @step's run writes it: the crate's two parts, no .xbf.
        self.assertEqual(sorted(path.name for path in (project / "loose").iterdir()), ["crate.step"])
        self.assertEqual(sorted(document.Loaded(project / "loose" / "crate.step").structure()["name"]
                                for _ in (0,)), ["crate"])
        # Its .xbf is a file the library knows, as a model's a run built: one row, with its parts' occurrences, counted
        # from the structure handed over (said with its id): the crate and its lid; the tag is one part.
        from types import SimpleNamespace

        from cad._state.library import Library, Notes
        from cad._viewer.home import read
        from cad._viewer.projects import Projects

        library = Library(self.state, self.cache)
        home = SimpleNamespace(library=library, notes=Notes(self.cache), projects=Projects(library))
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):  # where its save said its id
            rows = {row["id"]: row for row in read(home, "recents").answer["rows"]}
        self.assertEqual((rows[ident]["path"], rows[ident]["name"], rows[ident]["kind"], rows[ident]["parts"],
                          rows[found["tag"]]["parts"]), ((project / "crate.xbf").as_posix(), "crate.xbf", "xbf", 2, 1))
        # From a REPL: its .xbf in the working folder.
        repl = self.run_python("-", cwd=project, input="import json, build123d as bd\nfrom cad import xbf\n"
                               "h = xbf(bd.Box(2, 2, 2), name='scratch')\nxbf(bd.Box(1, 1, 1), 'kept/kept.xbf', name='kept')\n"
                               "print('RESULT ' + json.dumps(h.id))\n")
        self.assertEqual(repl, file_id(project / "scratch.xbf"))
        self.assertEqual(sorted(path.name for path in project.glob("*.xbf")), ["crate.xbf", "scratch.xbf", "tag.xbf"],
                         "from a REPL, which has no script, <name>.xbf in its working folder: no document without its file")
        self.assertTrue((project / "kept" / "kept.xbf").is_file(), "and where a path is given, relative to that folder")
        # Exported by its .xbf, as any document; after a restart, the same; its bare id names nothing.
        crate = str(project / "crate.xbf")
        self.assertEqual(self.cli("export", crate, str(project / "again.stl")).returncode, 0)
        self.restart()
        self.assertEqual(self.cli("export", crate, str(project / "restarted.stl")).returncode, 0)
        self.assertEqual(self.cli("export", ident, str(project / "bare.stl")).returncode, 2)
        # With its .xbf gone, it names nothing.
        self.assertEqual(self.cli("stop").returncode, 0)
        (project / "crate.xbf").unlink()
        viewer_service.start(self.env)
        refused = self.cli("export", crate, str(project / "gone.stl"))
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn(f"no document {crate}", refused.stderr)

    def test_a_handle_is_posed_where_the_engine_holds_its_mechanism(self) -> None:
        # From a plain script, the handle is posed (its .shape carries no joints, and says what to pass
        # instead); in a body, the child's shape is posed as it always was.
        project = self.project("hinge", {"hinge.py": HINGE, "poser.py": POSER})
        found = self.run_python("poser.py", cwd=project)
        self.assertEqual(found["built"], [40, -10, 20, 160, 10, 30])
        # A quarter turn about -Y through (40, 0, 20) stands the arm up: its tip at z 140.
        self.assertEqual(found["posed"], [30, -10, 20, 40, 10, 140])
        self.assertEqual(found["valued"], found["posed"])
        self.assertEqual(found["in_body"], found["posed"])
        self.assertEqual(found["refused"], "posed() was given hinge's .shape, which carries its parts and not its "
                                           "joints: pass the handle the model call returns, posed(hinge(), 'open')")

    def test_a_child_s_shape_is_one_tree_in_the_body_and_in_the_caller(self) -> None:
        # Read in the calling process, a child's sub-assemblies keep the placements the body gave
        # them, and each part is the shape the body made, where the body put it: every node's
        # kind (a solid, not the compound the document wraps it in), label, placement and box are
        # the body's.
        project = self.project("nested", {"nested.py": NESTED})
        found = self.run_python("nested.py", cwd=project)
        self.assertEqual([row["path"] for row in found["caller"]], [[], [0], [1], [1, 0], [1, 1], [1, 1, 0]])
        elbow = next(row for row in found["caller"] if row["label"] == "elbow")
        self.assertEqual(elbow["location"][3], 100.0, "the elbow stands where the body put it, turned")
        self.maxDiff = None
        self.assertEqual(found["caller"], found["inside"])
        # After a restart the document is its .xbf, read as it is: the same tree.
        self.restart()
        self.assertEqual(self.run_python("nested.py", cwd=project)["caller"], found["inside"])

    def test_a_relative_pythonpath_names_a_folder_of_the_caller_s_working_folder(self) -> None:
        # ``PYTHONPATH=src python src/sub/model.py`` finds ``src/dims.py`` as Python does: from the
        # folder the command ran in, never from the script's own folder, where the engine builds it.
        project = self.project("relative", {})
        (project / "src" / "sub").mkdir(parents=True)
        (project / "src" / "dims.py").write_text("WIDTH = 7\n", encoding="utf-8")
        (project / "src" / "sub" / "model.py").write_text(textwrap.dedent("""
            import json

            import build123d as bd
            from cad import xbf

            from dims import WIDTH


            @xbf
            def plate():
                return bd.Box(WIDTH, 2, 1)


            if __name__ == "__main__":
                print("RESULT " + json.dumps(round(plate().shape.bounding_box().size.X, 6)))
        """), encoding="utf-8")
        env = {**self.env, "PYTHONPATH": os.pathsep.join(("src", str(SRC)))}
        done = viewer_service.run([sys.executable, "src/sub/model.py"], cwd=project, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout.rsplit("RESULT ", 1)[1]), 7.0)

    def test_a_run_says_each_model_in_one_block_and_each_declared_file_under_its_model_alone(self) -> None:
        project = self.project("blocks", {"blocks.py": """
            import build123d as bd
            from cad import step, xbf


            @xbf
            @step
            def bracket():
                return bd.Box(40, 20, 6)


            @xbf
            def plate():
                return bd.Box(60, 60, 3)


            @xbf
            def stack():
                return bd.Compound(children=[plate().shape, bracket().shape.moved(bd.Pos(0, 0, 10))], label="stack")


            if __name__ == "__main__":
                bracket()
                plate()
                stack()
        """})
        for said, state in (("built", "written"), ("took", "kept")):
            done = viewer_service.run([sys.executable, "blocks.py"], cwd=project, env=self.env)
            self.assertEqual(done.returncode, 0, done.stderr)
            # Nothing beside the report names a file: a line said as a file landed came before its model's own
            # line, under the model before, and said again what the report says.
            self.assertNotRegex(done.stderr, r"(?m)^\s*(wrote|kept) ", done.stderr)
            blocks = [block.splitlines() for block in done.stdout.replace("\ntook ", "\nbuilt ").split("\nbuilt ")]
            self.assertEqual([block[0].removeprefix("built ").removeprefix("took ").split()[0] for block in blocks],
                             ["blocks.py::bracket", "blocks.py::plate", "blocks.py::stack"], done.stdout)
            self.assertTrue(all(line.startswith("  ") for block in blocks for line in block[1:]), done.stdout)
            files = [[line.strip().split(" (")[0] + " " + line.split("(")[1].split(",")[0]
                      for line in block if line.startswith("  ") and line.rstrip().endswith("B)")] for block in blocks]
            # Each by its absolute path, though the script was run by a relative one.
            if said == "built":
                self.assertEqual(files[:2], [[f"{project / 'bracket.xbf'} written", f"{project / 'bracket.step'} written"],
                                             [f"{project / 'plate.xbf'} written"]], done.stdout)
            self.assertEqual([file.split()[0] for file in files[0]],
                             [str(project / name) for name in ("bracket.xbf", "bracket.step")], done.stdout)
            # The assembly's own file, then, where its body ran, each child's under the child's name.
            self.assertEqual([file.split()[0] for file in files[2]],
                             [str(project / name) for name in (("stack.xbf", "plate.xbf", "bracket.xbf", "bracket.step")
                                                               if said == "built" else ("stack.xbf",))], done.stdout)

    def test_an_export_a_program_makes_says_each_file_it_wrote_as_the_export_verb_does(self) -> None:
        project = self.project("exports", {"parts.py": PARTS, "exports.py": """
            import cad
            import parts

            handle = parts.base()
            handle.export("out/a.step", "out/a.stl")
            cad.export(handle, "out/a.step")
        """})
        done = viewer_service.run([sys.executable, "exports.py"], cwd=project, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = [line for line in done.stdout.splitlines() if line.startswith(("wrote ", "unchanged "))]
        # Each by its absolute path, though the program named it relative.
        out = project / "out"
        self.assertEqual([line.split(" (")[0] for line in said],
                         [f"wrote {out / 'a.step'}", f"wrote {out / 'a.stl'}", f"unchanged {out / 'a.step'}"], done.stdout)
        self.assertRegex(said[0], rf"^wrote {re.escape(str(out / 'a.step'))} \(\d+(\.\d)? [KM]?B\) in \d+\.\d\ds$")


if __name__ == "__main__":
    unittest.main()
