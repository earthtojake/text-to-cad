"""``cad run`` runs a program with its own folder LAST on the module search path (the library's
``cad._internal.program``), and the engine's worker seats a model's folder so (``cad.engine.model.seat``):
a project's ``cad.py`` beside a model never stands in for the library, while the model's own modules
still import by their names. A model script that would be imported under the library's name is refused,
saying so, rather than replacing the library in the worker. A model that only reads a STEP, never importing
build123d itself, builds in either spelling of the read (the scan reads the reader's integration from the
registry and an alias's from its table), and the 0.10 spelling says it is deprecated once a run, by the name the
person ran. A run starts the viewer service where none runs, detached and never waited for: the run neither waits
on it nor fails for it, and says nothing where it cannot start."""

from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests.python.support import viewer_service
from tests.python.support.store_fixtures import await_
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

# What a project's own module named as the library does when it is imported: says so, and fails.
SHADOW = "raise SystemExit('the project imported its own cad.py')\n"
MODEL = """
import build123d as bd
from cad import step

import parts


@step("box.step")
def box():
    return bd.Box(parts.SIZE, 1, 1)


if __name__ == "__main__":
    box()
"""
# A model that reads a STEP and imports nothing of build123d: 0.11's spelling, and 0.10's, an alias of it.
READS = {
    "new.py": "from pathlib import Path\nfrom cad import xbf, step\n\n\n@xbf\ndef holder():\n"
              "    return step.read(Path(__file__).parent / 'part.step')\n\n\nif __name__ == '__main__':\n    holder()\n",
    "old.py": "from pathlib import Path\nfrom cad import xbf, read_step\n\n\n@xbf\ndef holder2():\n"
              "    return read_step(Path(__file__).parent / 'part.step')\n\n\nif __name__ == '__main__':\n    holder2()\n",
    "earlier.py": "from pathlib import Path\nfrom cadgen import xbf, step\n\n\n@xbf\ndef holder3():\n"
                  "    return step.read(Path(__file__).parent / 'part.step')\n\n\nif __name__ == '__main__':\n    holder3()\n",
}


class ProjectFolderLastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-last-")))
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        cls.addClassCleanup(shutil.rmtree, engine, True)
        cls.env = viewer_service.watched({**os.environ, "PYTHONPATH": SRC, "CAD_ENGINE_DIR": str(engine),
                                         "CAD_STATE_DIR": str(cls.folder / "state"),
                                         "CAD_CACHE_DIR": str(cls.folder / "cache"),
                                         "CAD_ENGINE_MESH": "inline"},
                                        cls.addClassCleanup)
        cls.addClassCleanup(viewer_service.run, [sys.executable, "-m", "cad_server.engine", "stop"], env=cls.env)
        cls.project = cls.folder / "project"
        cls.project.mkdir()
        (cls.project / "cad.py").write_text(SHADOW, encoding="utf-8")
        (cls.project / "parts.py").write_text("SIZE = 3\n", encoding="utf-8")
        (cls.project / "model.py").write_text(textwrap.dedent(MODEL), encoding="utf-8")
        (cls.project / "where.py").write_text("import cad, parts\nprint('LIBRARY ' + cad.__file__)\n", encoding="utf-8")

    @classmethod
    def run_(cls, *args: str):
        return viewer_service.run([sys.executable, "-m", "cad_server.cli", "run", *args], cwd=cls.project, env=cls.env)

    def test_a_model_beside_a_cad_py_builds_on_the_library_and_imports_its_own_modules(self) -> None:
        done = self.run_("model.py")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("its own cad.py", done.stdout + done.stderr)
        self.assertTrue((self.project / "box.step").is_file(), done.stdout + done.stderr)

    def test_a_module_and_code_run_with_the_working_folder_last(self) -> None:
        for args in (["-m", "where"], ["-c", "import runpy; runpy.run_path('where.py')"]):
            with self.subTest(args=args[0]):
                done = self.run_(*args)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                library = Path(done.stdout.split("LIBRARY ", 1)[1].strip()).resolve()
                self.assertNotEqual(library.parent, self.project)
                self.assertEqual(library.name, "__init__.py")

    def test_a_model_that_only_reads_a_step_builds_and_an_alias_says_so_once(self) -> None:
        reads = self.folder / "reads"
        reads.mkdir()
        made = viewer_service.run([sys.executable, "-c", "import build123d as bd; bd.export_step(bd.Box(2, 3, 4), "
                                  "'part.step')"], cwd=reads, env=self.env)
        self.assertEqual(made.returncode, 0, made.stderr)
        for name, text in READS.items():
            (reads / name).write_text(text, encoding="utf-8")
        for name, said in (("new.py", []),
                           ("old.py", ["old.py:2: CadDeprecationWarning: cad.read_step is deprecated; use cad.step.read"]),
                           ("earlier.py", ["earlier.py:2: CadDeprecationWarning: cadgen is deprecated; use cad"])):
            with self.subTest(script=name):
                done = viewer_service.run([sys.executable, "-m", "cad_server.cli", "run", name], cwd=reads, env=self.env)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("parts 1", done.stdout, done.stderr)
                self.assertEqual([line for line in done.stderr.splitlines() if "CadDeprecationWarning" in line], said,
                                 "the program's own process says it, by the name it was run by; its worker does not")

    def test_a_model_script_named_as_the_library_is_refused(self) -> None:
        named = self.folder / "named"
        named.mkdir()
        (named / "cad.py").write_text(textwrap.dedent(MODEL.replace("import parts\n", "").replace("parts.SIZE", "2")),
                                      encoding="utf-8")
        done = viewer_service.run([sys.executable, "-m", "cad_server.cli", "run", "cad.py"], cwd=named, env=self.env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("under the library's own name 'cad'", done.stdout + done.stderr)


# Put first on PYTHONPATH: the process a run starts the viewer by (``cad_server.cli.run._viewer``) writes its pid and
# hangs before starting it; every other process goes on to the journal's own start-up.
HANG = """import os, sys, time
if "client.start()" in " ".join(getattr(sys, "orig_argv", sys.argv)):
    with open(os.environ["HANG_PID"], "w") as handle:
        handle.write(str(os.getpid()))
    time.sleep(600)
exec(compile(open({journal!r}).read(), {journal!r}, "exec"))
"""


class RunStartsTheViewerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-viewer-")))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        self.addCleanup(shutil.rmtree, self.engine, True)
        self.addCleanup(viewer_service._stop_engine, str(self.engine))
        self.env = viewer_service.watched({**os.environ, "PYTHONPATH": SRC, "CAD_ENGINE_DIR": str(self.engine),
                                           "CAD_STATE_DIR": str(self.folder / "state"),
                                           "CAD_CACHE_DIR": str(self.folder / "cache")},
                                          self.addCleanup, started=False)

    def cad(self, *args: str, env: dict[str, str] | None = None):
        return viewer_service.run([sys.executable, "-m", "cad_server.cli", *args], cwd=self.folder,
                                  env=env or self.env, timeout=120)

    def viewer(self) -> dict | None:
        done = self.cad("status", "--json")
        return json.loads(done.stdout)["viewer"] if done.returncode == 0 else None

    def test_a_run_starts_the_viewer_where_none_runs(self) -> None:
        self.assertIsNone(self.viewer())
        done = self.cad("run", "-c", "print('ran')")
        self.assertEqual((done.returncode, done.stdout), (0, "ran\n"), done.stderr)
        self.assertEqual([line for line in done.stderr.splitlines() if "making the environment" not in line], [])
        await_(self.viewer, "the viewer a run started")

    def test_a_run_does_not_wait_on_the_viewer_it_starts(self) -> None:
        hang = self.folder / "hang"
        hang.mkdir()
        journal = viewer_service.SITE / "sitecustomize.py"
        (hang / "sitecustomize.py").write_text(HANG.format(journal=str(journal)), encoding="utf-8")
        pid = self.folder / "hang.pid"
        env = {**self.env, "PYTHONPATH": os.pathsep.join((str(hang), self.env["PYTHONPATH"])), "HANG_PID": str(pid)}
        done = self.cad("run", "-c", "print('ran')", env=env)
        self.assertEqual((done.returncode, done.stdout), (0, "ran\n"), done.stderr)
        self.assertEqual([line for line in done.stderr.splitlines() if "making the environment" not in line], [])
        starter = int(await_(lambda: pid.is_file() and pid.read_text(encoding="utf-8"), "the viewer's start, hung"))
        self.addCleanup(os.kill, starter, signal.SIGKILL if os.name != "nt" else signal.SIGTERM)
        self.assertIsNone(self.viewer(), "the run ended while its viewer's start had not")

    def test_a_run_where_no_viewer_can_start_says_nothing_and_succeeds(self) -> None:
        env = {**self.env, "CAD_ENGINE_DIR": viewer_service.unwritable(self.folder)}
        done = self.cad("run", "-c", "print('ran')", env=env)
        self.assertEqual((done.returncode, done.stdout), (0, "ran\n"), done.stderr)
        self.assertEqual([line for line in done.stderr.splitlines() if "making the environment" not in line], [])


if __name__ == "__main__":
    unittest.main()
