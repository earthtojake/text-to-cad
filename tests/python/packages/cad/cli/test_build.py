"""``cad build FILE.py[::MODEL]`` builds one model of a script in the environment ``cad run`` makes for it: the script
imported as a module, so its ``__main__`` block does not run, and the model named called as a program's own call
is, its report the run's lines (or one JSON object), its worker left as a run leaves it. With several models and
none named, each one's address is printed and nothing is built; a name that is none of them is refused in one line
naming them. A file whose ``__main__`` block still calls its models keeps working with ``cad run`` too."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

# Two models, and a ``__main__`` block that calls one and says it ran.
TWO = """
from pathlib import Path

import build123d as bd
from cad import xbf


@xbf
def plate():
    return bd.Box(20, 10, 2)


@xbf
def post(height: float = 5):
    if height <= 0:
        raise ValueError("a post stands up")
    return bd.Box(2, 2, height)


if __name__ == "__main__":
    Path(__file__).with_name("main-ran").write_text("yes")
    post()
"""
ONE = """
import build123d as bd
from cad import xbf


@xbf
def cube():
    return bd.Box(3, 3, 3)
"""
BROKEN = TWO.replace("def post(height: float = 5)", "def post(height: float = 0)")


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="build-")))
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.addClassCleanup(shutil.rmtree, engine, True)
        cls.env = viewer_service.watched({**os.environ, "PYTHONPATH": SRC, "CAD_RUNTIME_DIR": str(engine),
                                         "CAD_STATE_DIR": str(cls.folder / "state"),
                                         "CAD_CACHE_DIR": str(cls.folder / "cache")},
                                        cls.addClassCleanup)
        cls.addClassCleanup(viewer_service.run, [sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=cls.env)
        cls.project = cls.folder / "project"
        cls.project.mkdir()
        for name, text in (("two.py", TWO), ("one.py", ONE), ("broken.py", BROKEN)):
            (cls.project / name).write_text(textwrap.dedent(text), encoding="utf-8")
        (cls.project / "notes.txt").write_text("not a script\n", encoding="utf-8")

    @classmethod
    def cad(cls, *args: str):
        return viewer_service.run([sys.executable, "-m", "cad._cli", *args], cwd=cls.project, env=cls.env,
                                  timeout=300)

    def test_several_models_and_none_named_print_each_address_and_build_nothing(self) -> None:
        done = self.cad("build", "two.py")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertEqual(done.stdout.splitlines(), ["two.py::plate", "two.py::post"])
        self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)
        answered = self.cad("build", "two.py", "--json")
        self.assertEqual(answered.returncode, 2, answered.stdout + answered.stderr)
        found = json.loads(answered.stdout)
        self.assertEqual((found["ok"], found["reason"], found["models"]),
                         (False, "usage", ["two.py::plate", "two.py::post"]))
        self.assertFalse((self.project / "plate.xbf").exists())
        self.assertFalse((self.project / "main-ran").exists(), "the __main__ block does not run")

    def test_a_name_that_is_no_model_is_refused_in_one_line_naming_them(self) -> None:
        done = self.cad("build", "two.py::bolt")
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        self.assertEqual(done.stderr.strip().splitlines(),
                         ["cad build: two.py has no model bolt: its models are two.py::plate, two.py::post"])
        answered = json.loads(self.cad("build", "two.py::bolt", "--json").stdout)
        self.assertEqual(answered["reason"], "invalid_argument")

    def test_a_command_line_the_script_does_not_answer_is_refused_before_anything_is_made(self) -> None:
        for args, reason in ((["nothere.py"], "not_found"), (["notes.txt"], "wrong_type"),
                             (["two.py::"], "usage"), (["two.py::not a name"], "usage")):
            with self.subTest(args=args):
                done = self.cad("build", *args, "--json")
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertEqual(json.loads(done.stdout)["reason"], reason)

    def test_the_model_named_builds_as_a_run_says_it_and_the_main_block_does_not_run(self) -> None:
        done = self.cad("build", "two.py::plate")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(done.stdout.splitlines()[0], r"^(built|took) two\.py::plate ")
        self.assertIn("bounds 20 × 10 × 2 mm", done.stdout)
        self.assertTrue((self.project / "plate.xbf").is_file())
        self.assertFalse((self.project / "post.xbf").exists(), "one model a call")
        self.assertFalse((self.project / "main-ran").exists(), "the __main__ block does not run")
        # Its worker stays, as after a run.
        status = viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", "status", "--json"], env=self.env)
        self.assertEqual(status.returncode, 0, status.stderr)
        rows = [row for row in json.loads(status.stdout)["workers"] if Path(row["script"]).resolve() == self.project / "two.py"]
        self.assertEqual([row["state"] for row in rows], ["idle"], status.stdout)

    def test_one_model_needs_no_name_and_json_is_one_object(self) -> None:
        done = self.cad("build", "one.py", "--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        found = json.loads(done.stdout)
        self.assertEqual((found["ok"], found["model"]), (True, "one.py::cube"))
        self.assertIn(str(self.project / "cube.xbf"), found["files"])
        self.assertIn("wall", found)

    def test_a_model_that_fails_exits_1_with_its_frames(self) -> None:
        done = self.cad("build", "broken.py::post")
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertIn("ValueError: a post stands up", done.stderr)
        self.assertIn("failed broken.py::post", done.stderr)
        answered = self.cad("build", "broken.py::post", "--json")
        self.assertEqual(answered.returncode, 1, answered.stdout + answered.stderr)
        found = json.loads(answered.stdout)
        self.assertEqual((found["ok"], found["reason"]), (False, "failed"))
        self.assertIn("a post stands up", found["error"])

    def test_a_file_whose_main_block_calls_a_model_still_runs(self) -> None:
        folder = self.folder / "both"
        folder.mkdir()
        (folder / "two.py").write_text(textwrap.dedent(TWO), encoding="utf-8")
        ran = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "two.py"], cwd=folder, env=self.env,
                                 timeout=300)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertTrue((folder / "main-ran").is_file())
        self.assertTrue((folder / "post.xbf").is_file())
        (folder / "main-ran").unlink()
        built = viewer_service.run([sys.executable, "-m", "cad._cli", "build", "two.py::post"], cwd=folder,
                                   env=self.env, timeout=300)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        self.assertFalse((folder / "main-ran").exists())


if __name__ == "__main__":
    unittest.main()
