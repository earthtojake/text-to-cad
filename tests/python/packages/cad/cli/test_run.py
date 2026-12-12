"""``cad run`` runs a program with its own folder LAST on the module search path (the library's
``cad._internal.program``), and the engine's worker seats a model's folder so (``cad._engine.model.seat``):
a project's ``cad.py`` beside a model never stands in for the library, while the model's own modules
still import by their names. A model script that would be imported under the library's name is refused,
saying so, rather than replacing the library in the worker; one named as a module of Python's or of an installed
package (``json.py``, ``build123d.py``) builds in its worker as it runs in its program, that module the
library's for every import, and its next run takes its model. A model that only reads a STEP, never importing
build123d itself, builds in either spelling of the read (the scan reads the reader's integration from the
registry and an alias's from its table), and the 0.10 spelling says it is deprecated once a run, by the name the
person ran. A run starts the viewer service where none runs, detached and never waited for: the run neither waits
on it nor fails for it, and says nothing where it cannot start."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

from tests.python.support import viewer_service
from tests.python.support.store_fixtures import await_
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

from cad._engine.ids import canonical  # noqa: E402 - found once the sources are added
from cad._engine.worker import KERNEL_NOTICE  # noqa: E402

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
# A model script named as a module of Python's or of the kernel, which it imports and reads: each name, and
# what its body reads of that module, 3 where the module is the library's.
NAMED_MODEL = """
import STEM

import build123d as bd
from cad import xbf


@xbf
def part():
    return bd.Box(10, 20, HEIGHT)


if __name__ == "__main__":
    part()
"""
NAMED = {"json": 'json.loads("3")', "platform": "3 if platform.python_version() else 0",
         "build123d": "build123d.Box(1, 1, 3).bounding_box().size.Z"}


class ProjectFolderLastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-last-")))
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
        (cls.project / "cad.py").write_text(SHADOW, encoding="utf-8")
        (cls.project / "parts.py").write_text("SIZE = 3\n", encoding="utf-8")
        (cls.project / "model.py").write_text(textwrap.dedent(MODEL), encoding="utf-8")
        (cls.project / "where.py").write_text("import cad, parts\nprint('LIBRARY ' + cad.__file__)\n", encoding="utf-8")

    @classmethod
    def run_(cls, *args: str):
        return viewer_service.run([sys.executable, "-m", "cad._cli", "run", *args], cwd=cls.project, env=cls.env)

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
                           ("old.py", [f"{reads / 'old.py'}:2: CadDeprecationWarning: cad.read_step is deprecated; "
                                       "use cad.step.read"]),
                           ("earlier.py", [f"{reads / 'earlier.py'}:2: CadDeprecationWarning: cadgen is deprecated; use cad"])):
            with self.subTest(script=name):
                done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", name], cwd=reads, env=self.env)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("parts 1", done.stdout, done.stderr)
                self.assertEqual([line for line in done.stderr.splitlines() if "CadDeprecationWarning" in line], said,
                                 "the program's own process says it, by its absolute path; its worker does not")

    def test_a_script_in_its_worker_reads_the_runs_arguments_and_never_the_workers_own(self) -> None:
        argued = self.folder / "argued"
        argued.mkdir()
        (argued / "flag.py").write_text(textwrap.dedent("""
            import sys

            import build123d as bd
            from cad import xbf

            THICK = "--thick" in sys.argv
            print("ARGUMENTS", sys.argv)


            @xbf
            def plate():
                return bd.Box(10, 20, 5 if THICK else 3)


            if __name__ == "__main__":
                plate()
        """), encoding="utf-8")
        for arguments, height in ((["--thick"], "5"), ([], "3"), (["--thick"], "5")):
            with self.subTest(arguments=arguments):
                done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "flag.py", *arguments],
                                          cwd=argued, env=self.env)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn(f"bounds 10 × 20 × {height} mm", done.stdout, done.stderr)
                self.assertNotIn("--serve", done.stdout + done.stderr, "the worker's own command line is not the run's")
                said = [line for line in (done.stdout + done.stderr).splitlines() if line.startswith("ARGUMENTS")]
                self.assertEqual(set(said), {f"ARGUMENTS {['flag.py', *arguments]}"}, "the worker's load and the program's")

    @unittest.skipUnless(hasattr(time, "tzset"), "a time zone is read again only where the system can be asked to")
    def test_a_script_in_its_worker_reads_the_runs_time_zone(self) -> None:
        zoned = self.folder / "zoned"
        zoned.mkdir()
        text = textwrap.dedent("""
            import time

            import build123d as bd
            from cad import xbf

            RUN = NUMBER


            @xbf
            def plate():
                return bd.Box(10, 20, 1 + time.localtime(0).tm_hour + 0 * RUN)  # the hour of the epoch in this zone


            if __name__ == "__main__":
                plate()
        """)
        # Zones of POSIX's own spelling, which need no zone database; one worker serves every run.
        for number, (zone, height) in enumerate((("UTC0", 1), ("JST-9", 10), ("UTC0", 1))):
            with self.subTest(zone=zone):
                (zoned / "zone.py").write_text(text.replace("NUMBER", str(number)), encoding="utf-8")
                done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "zone.py"], cwd=zoned,
                                          env={**self.env, "TZ": zone})
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("built zone.py::plate" + (" cold" if number == 0 else " warm"), done.stdout, done.stderr)
                self.assertIn(f"bounds 10 × 20 × {height} mm", done.stdout, done.stderr)

    def test_a_program_that_sets_a_name_of_its_file_before_it_calls_a_model_is_told_the_build_reads_the_file(self) -> None:
        swept = self.folder / "swept"
        swept.mkdir()
        (swept / "sweep.py").write_text(textwrap.dedent("""
            import build123d as bd
            from cad import xbf

            WIDTH = 10


            @xbf
            def plate():
                return bd.Box(WIDTH, 20, 3)


            if __name__ == "__main__":
                for width in (10, 20, 30):
                    WIDTH = width
                    plate()
        """), encoding="utf-8")
        done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "sweep.py"], cwd=swept, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        script = canonical(swept / "sweep.py")  # given relative, named by its absolute path
        self.assertEqual([line for line in done.stderr.splitlines() if "in this program" in line],
                         [f"cad: {script}: WIDTH is 20 in this program and 10 in the build of plate: a build loads "
                          f"{script} itself, so what the program sets after the file's own lines is not in the model"],
                         "said once a name")

    def test_a_seed_the_script_sets_is_in_the_model_and_every_builder_of_the_script_agrees(self) -> None:
        import random

        seeded = self.folder / "seeded"
        seeded.mkdir()
        script = seeded / "seed.py"
        text = textwrap.dedent("""
            import os
            import random

            import build123d as bd
            from cad import xbf

            random.seed(SEED)  # NOTE


            @xbf
            def plate():
                return bd.Box(10 + random.randint(0, 1000), 20, float(os.environ.get("PLATE_DEPTH", "3")))


            if __name__ == "__main__":
                plate()
        """)

        def write(seed: int, note: str = "") -> int:
            script.write_text(text.replace("SEED", str(seed)).replace("NOTE", note), encoding="utf-8")
            random.seed(seed)  # what plain Python makes of it
            return 10 + random.randint(0, 1000)

        def run(*, here: bool = False, depth: str | None = None) -> str:
            env = {**self.env, **({"CAD_WORKER": "0"} if here else {}), **({"PLATE_DEPTH": depth} if depth else {})}
            done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "seed.py"], cwd=seeded, env=env)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return done.stdout + done.stderr

        def bounds() -> str:
            done = viewer_service.run([sys.executable, "-m", "cad._cli", "inspect", "plate.xbf"], cwd=seeded,
                                      env=self.env)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return " ".join(next(line for line in done.stdout.splitlines() if line.startswith("bounds")).split()[1:6])

        length = write(1)
        self.assertIn(f"bounds {length} × 20 × 3 mm", run())
        self.assertIn("took seed.py::plate warm", run())
        length = write(2)  # the seed 1 ran in the worker: it gives way, the run builds, and the next a fresh worker
        said = run()
        self.assertIn(f"its worker ran top-level statements of {seeded / 'seed.py'}", said)
        self.assertEqual(bounds(), f"{length} x 20 x 3")
        self.assertIn("took seed.py::plate cold", run())
        write(2, "a comment")
        self.assertIn("took seed.py::plate warm", run())
        # A run with no worker builds the same script, here to other bytes (its body reads a variable of the
        # environment, the author's to say): the worker takes that document, and neither writes over the other's.
        self.assertIn("plate.xbf (written", run(here=True, depth="4"))
        written = (seeded / "plate.xbf").read_bytes()
        self.assertIn("took seed.py::plate warm", run())
        self.assertEqual((seeded / "plate.xbf").read_bytes(), written)
        self.assertEqual(bounds(), f"{length} x 20 x 4")
        viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=self.env)
        self.assertIn("took seed.py::plate cold", run())
        self.assertEqual((seeded / "plate.xbf").read_bytes(), written)

    def test_a_model_script_named_as_the_library_is_refused(self) -> None:
        named = self.folder / "named"
        named.mkdir()
        (named / "cad.py").write_text(textwrap.dedent(MODEL.replace("import parts\n", "").replace("parts.SIZE", "2")),
                                      encoding="utf-8")
        done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "cad.py"], cwd=named, env=self.env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("under the library's own name 'cad'", done.stdout + done.stderr)

    def test_a_script_named_as_a_module_it_imports_builds_on_that_module_and_its_next_run_takes_it(self) -> None:
        for stem, height in NAMED.items():
            with self.subTest(script=f"{stem}.py"):
                folder = self.folder / f"as-{stem}"
                folder.mkdir()
                (folder / f"{stem}.py").write_text(NAMED_MODEL.replace("STEM", stem).replace("HEIGHT", height),
                                                   encoding="utf-8")
                for said in ("built", "took"):
                    # ``-P``: the command's own module search path without the working folder, as the console
                    # script ``cad`` has it, so the command itself imports Python's module, not the script.
                    done = viewer_service.run([sys.executable, "-P", "-m", "cad._cli", "run", f"{stem}.py"],
                                              cwd=folder, env=self.env)
                    self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                    self.assertIn(f"{said} {stem}.py::part", done.stdout, done.stderr)
                    self.assertIn("bounds 10 × 20 × 3 mm", done.stdout, done.stderr)
                self.assertIn(f"took {stem}.py::part warm", done.stdout, done.stderr)

    def test_a_script_that_does_not_compile_is_said_as_python_says_it_and_nothing_is_made_for_it(self) -> None:
        # Its scan reads none of its imports: an environment made of that would be one of cad alone, never used.
        folder = self.folder / "unclosed"
        folder.mkdir()
        script = folder / "unclosed.py"
        script.write_text("import build123d as bd\nfrom cad import xbf\n\n\n@xbf\ndef part():\n"
                          "    return bd.Box(1, 2, (3)\n", encoding="utf-8")
        python = viewer_service.run([sys.executable, str(script)], cwd=folder, env=self.env)
        done = viewer_service.run([sys.executable, "-P", "-m", "cad._cli", "run", "unclosed.py"], cwd=folder,
                                  env=self.env)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", python.stderr))
        self.assertIn("SyntaxError", python.stderr)
        status = viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", "status", "--json"], env=self.env)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertNotIn(script.name, [Path(row["script"]).name for row in json.loads(status.stdout)["workers"]])

    def test_a_body_that_raises_what_is_no_exception_is_said_by_its_frames_and_its_worker_stays(self) -> None:
        # A KeyboardInterrupt the body raises itself is its error, as any other: nothing interrupted its worker.
        folder = self.folder / "interrupts"
        folder.mkdir()
        script = folder / "interrupts.py"
        script.write_text("import build123d as bd\nfrom cad import xbf\n\n\n@xbf\ndef part():\n"
                          "    raise KeyboardInterrupt()\n\n\nif __name__ == '__main__':\n    part()\n", encoding="utf-8")
        pids = []
        for _ in range(2):
            done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", script.name], cwd=folder, env=self.env)
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            lines = done.stderr.splitlines()
            # Said first where its worker is the environment's first to load the kernel: that notice, and only it.
            head = "Traceback (the model's frames):"
            at = lines.index(head) if head in lines else 0
            self.assertEqual(lines[:at], [KERNEL_NOTICE] * at, done.stderr)
            self.assertEqual(lines[at], head, done.stderr)
            self.assertTrue(lines[at + 1].startswith('  File "')
                            and lines[at + 1].endswith('interrupts.py", line 7, in part'), done.stderr)
            self.assertIn("KeyboardInterrupt", lines, done.stderr)
            self.assertNotIn("_engine", done.stderr)
            status = viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", "status", "--json"],
                                        env=self.env)
            self.assertEqual(status.returncode, 0, status.stderr)
            rows = [row for row in json.loads(status.stdout)["workers"] if Path(row["script"]).name == script.name]
            self.assertEqual([row["state"] for row in rows], ["idle"], "its worker stays")
            pids.append(rows[0]["pid"])
        self.assertEqual(pids[0], pids[1], "the same worker builds it again")


class RunIsHeadlessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-headless-")))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        self.addCleanup(shutil.rmtree, self.engine, True)
        self.addCleanup(viewer_service._stop_engine, str(self.engine))
        # The viewer's page, a stand-in: a test run builds no web client, and `cad viewer` serves one.
        page = Path(tempfile.mkdtemp(prefix="page-"))
        self.addCleanup(shutil.rmtree, page, True)
        (page / "index.html").write_text("<!doctype html><title>test page</title>", encoding="utf-8")
        self.env = viewer_service.watched({**os.environ, "PYTHONPATH": SRC, "CAD_RUNTIME_DIR": str(self.engine),
                                           "CAD_STATE_DIR": str(self.folder / "state"),
                                           "CAD_CACHE_DIR": str(self.folder / "cache"),
                                           "CAD_VIEWER_DIST": str(page)},
                                          self.addCleanup, started=False)

    def cad(self, *args: str):
        return viewer_service.run([sys.executable, "-m", "cad._cli", *args], cwd=self.folder, env=self.env,
                                  timeout=120)

    def viewer(self) -> dict | None:
        done = self.cad("status", "--json")
        return json.loads(done.stdout)["viewer"] if done.returncode == 0 else None

    def test_a_run_starts_no_viewer(self) -> None:
        self.assertIsNone(self.viewer())
        done = self.cad("run", "-c", "print('ran')")
        self.assertEqual((done.returncode, done.stdout), (0, "ran\n"), done.stderr)
        self.assertEqual([line for line in done.stderr.splitlines() if "making the environment" not in line], [])
        # A viewer a run started would be detached and slow: look until one shows or a short window has passed.
        deadline = time.monotonic() + 5
        await_(lambda: self.viewer() is not None or time.monotonic() > deadline, "a viewer, or the window's end")
        self.assertIsNone(self.viewer(), "a run starts no viewer")


    @unittest.skipUnless(hasattr(os, "fork"), "a standard output closed as the process starts is a POSIX descriptor")
    def test_a_run_started_with_its_standard_output_closed_builds_and_says_nothing_of_it(self) -> None:
        # As some schedulers and service wrappers start a command: Python's standard output is None, in the command
        # and in the program it runs, whose model calls say their reports on it.
        (self.folder / "closed.py").write_text(textwrap.dedent("""
            import build123d as bd
            import cad
            from cad import xbf


            @xbf
            def part():
                print("said where nothing reads it")
                return bd.Box(1, 2, 3)


            if __name__ == "__main__":
                part()
                cad.save(bd.Box(2, 2, 2), "saved.xbf")
            """), encoding="utf-8")
        done = viewer_service.run([sys.executable, "-m", "cad._cli", "run", "closed.py"], cwd=self.folder,
                                  env=self.env, timeout=300, preexec_fn=lambda: os.close(1))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertTrue((self.folder / "part.xbf").is_file() and (self.folder / "saved.xbf").is_file(), done.stderr)

    def test_cad_viewer_starts_the_viewer_where_none_runs_and_gives_the_model_s_page(self) -> None:
        (self.folder / "part.step").write_text("ISO-10303-21;", encoding="utf-8")
        self.assertIsNone(self.viewer())
        done = self.cad("viewer", "--json", "part.step")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        launched = json.loads(done.stdout)
        self.assertEqual(launched["action"], "started")
        self.assertEqual([document["file"] for document in launched["documents"]], [str(self.folder / "part.step")])
        self.assertTrue(launched["url"].startswith(f"{launched['apiUrl']}/p/{launched['documents'][0]['id']}"))
        self.assertEqual((self.viewer() or {}).get("pid"), launched["pid"])


    def test_cad_viewer_takes_the_xbf_a_run_printed_and_refuses_a_bare_id(self) -> None:
        (self.folder / "box.py").write_text(textwrap.dedent("""
            from cad import xbf


            @xbf
            def box():
                import build123d as bd

                return bd.Box(2, 1, 1)


            if __name__ == "__main__":
                box()
            """), encoding="utf-8")
        built = self.cad("run", "box.py")
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertIn(f"\n  {self.folder / 'box.xbf'} (written", built.stdout, "the script given relative, named absolute")
        self.assertNotIn("id: ", built.stdout)
        self.assertIsNone(self.viewer(), "the run started no viewer")
        done = self.cad("viewer", "--json", "box.xbf")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        launched = json.loads(done.stdout)
        self.assertEqual(launched["action"], "started")
        document = launched["documents"][0]
        self.assertEqual(document["file"], str(self.folder / "box.xbf"))
        self.assertTrue(document["url"].startswith(f"{launched['apiUrl']}/p/{document['id']}"))
        bare = self.cad("viewer", "--json", document["id"])
        self.assertNotEqual(bare.returncode, 0, bare.stdout + bare.stderr)
        refused = json.loads(bare.stdout)
        self.assertEqual((refused["ok"], refused["reason"], refused["error"]),
                         (False, "not_found", f"no such file: {document['id']}"))


class ProgramAsPythonTest(unittest.TestCase):
    """The program ``cad run`` runs (``cad._internal.program``) is ``python SCRIPT``: what stops it is said as Python
    says it, its own frames alone, and a script run by a link imports what Python's would (off Windows, the modules
    beside the file the link names)."""

    def setUp(self) -> None:
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="run-program-")))
        self.addCleanup(shutil.rmtree, self.folder, True)

    def ran(self, script: Path, *runner: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, *runner, str(script)], capture_output=True, text=True, encoding="utf-8",
                              cwd=self.folder, timeout=120, env={**os.environ, "PYTHONPATH": SRC})

    def test_what_stops_a_program_is_said_as_python_says_it(self) -> None:
        hooked = "import sys\n\nsys.excepthook = lambda *_: print('said by its own hook', file=sys.stderr)\nraise OSError\n"
        for name, source in (("top.py", "LIMIT = 1 / 0\n"), ("imports.py", "import no_such_module_here\n"),
                             ("syntax.py", "def q(:\n    pass\n"), ("hooked.py", hooked)):
            with self.subTest(script=name):
                script = self.folder / name
                script.write_text(source, encoding="utf-8")
                python, program = self.ran(script), self.ran(script, "-P", "-m", "cad._internal.program")
                self.assertEqual(program.returncode, 1, program.stderr)
                frames = [[line for line in done.stderr.splitlines() if line.lstrip().startswith("File ")]
                          for done in (python, program)]
                self.assertEqual(frames[1], frames[0], program.stderr)
                self.assertEqual(program.stderr.splitlines()[-1], python.stderr.splitlines()[-1])
                self.assertNotIn("runpy", program.stderr)

    def test_a_script_run_by_a_link_imports_the_modules_beside_the_file_it_names(self) -> None:
        (self.folder / "project").mkdir()
        (self.folder / "links").mkdir()
        (self.folder / "project" / "shared.py").write_text("SIZE = 3\n", encoding="utf-8")
        (self.folder / "project" / "part.py").write_text("import shared\n\nprint('SHARED', shared.SIZE)\n",
                                                         encoding="utf-8")
        link = self.folder / "links" / "link.py"
        try:
            os.symlink(self.folder / "project" / "part.py", link)
        except (OSError, NotImplementedError):
            self.skipTest("this system makes no symbolic link here")
        python, program = self.ran(link), self.ran(link, "-P", "-m", "cad._internal.program")
        self.assertEqual((program.returncode, program.stdout), (python.returncode, python.stdout), program.stderr)
        if os.name != "nt":  # Windows gives a script run by a link the link's own folder
            self.assertEqual(program.stdout, "SHARED 3\n", program.stderr)


if __name__ == "__main__":
    unittest.main()
