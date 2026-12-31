"""The omega integration: ``cad gsl validate`` judges the mesh omega-core's ``gsl`` writes against the model's field,
``cad gsl skill`` and ``cad gsl eval`` are ``gsl skill`` and ``gsl eval`` as they are, and ``cad run gsl`` is ``gsl``
as it is.

The measurements are numpy alone and tested everywhere. What runs ``gsl`` needs the omega-core wheel, which
the development environment installs on macOS and Linux (it has no Windows build): those tests skip, by name, where it is
absent. Every model is written by the test into a temporary folder.
"""

from __future__ import annotations

import importlib.util
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from cad.omega._check import Bracket, _judge_volume, measure, read_stl

HAS_OMEGA = importlib.util.find_spec("omega_core") is not None
NEEDS_OMEGA = "needs omega-core (cad[omega]: macOS and Linux)"

# A unit tetrahedron, its faces wound outward.
TETRA = np.array([[[0, 0, 0], [0, 1, 0], [1, 0, 0]],
                  [[0, 0, 0], [1, 0, 0], [0, 0, 1]],
                  [[0, 0, 0], [0, 0, 1], [0, 1, 0]],
                  [[1, 0, 0], [0, 1, 0], [0, 0, 1]]], dtype=np.float64)


def write_stl(path: Path, triangles) -> Path:
    """A binary STL of ``triangles`` (normals zero, as many writers leave them)."""
    with path.open("wb") as out:
        out.write(b"\0" * 80 + struct.pack("<I", len(triangles)))
        for triangle in triangles:
            out.write(struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", *np.asarray(triangle).ravel()) + b"\0\0")
    return path


class Measurements(unittest.TestCase):
    def test_a_closed_tetrahedron_has_no_open_edge_and_its_volume(self) -> None:
        measured = measure(TETRA)
        self.assertEqual((4, 0, 0, 0), (measured["triangles"], measured["open_edges"], measured["non_manifold_edges"],
                                        measured["degenerate_triangles"]))
        self.assertAlmostEqual(1 / 6, measured["volume_mm3"])
        self.assertEqual(([0.0, 0.0, 0.0], [1.0, 1.0, 1.0]), (measured["bbox_min"], measured["bbox_max"]))

    def test_a_missing_face_opens_three_edges_and_a_flipped_mesh_encloses_a_negative_volume(self) -> None:
        self.assertEqual(3, measure(TETRA[:3])["open_edges"])
        self.assertAlmostEqual(-1 / 6, measure(TETRA[:, ::-1])["volume_mm3"])

    def test_an_edge_of_three_triangles_and_a_triangle_of_no_area_are_counted(self) -> None:
        fin = np.array([[[0, 0, 0], [1, 0, 0], [0.5, -1, 0.5]]], dtype=np.float64)  # a third face on edge 0-1
        sliver = np.array([[[0, 0, 0], [1, 1, 1], [2, 2, 2]]], dtype=np.float64)
        measured = measure(np.concatenate([TETRA, fin, sliver]))
        self.assertEqual(1, measured["non_manifold_edges"])
        self.assertEqual(1, measured["degenerate_triangles"])

    def test_no_triangles_measure_as_empty(self) -> None:
        self.assertEqual(0, measure(np.zeros((0, 3, 3)))["triangles"])

    def test_binary_and_ascii_stls_read_the_same_and_anything_else_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            binary = write_stl(Path(folder) / "t.stl", TETRA)
            ascii_ = Path(folder) / "a.stl"
            ascii_.write_text("solid t\n" + "".join(
                "facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in tri)
                + "endloop\nendfacet\n" for tri in TETRA) + "endsolid t\n", encoding="utf-8")
            np.testing.assert_allclose(read_stl(binary), TETRA)
            np.testing.assert_allclose(read_stl(ascii_), TETRA)
            junk = Path(folder) / "j.stl"
            junk.write_bytes(b"not a mesh")
            with self.assertRaisesRegex(ValueError, "not an STL"):
                read_stl(junk)

    def test_a_volume_the_evaluator_did_not_narrow_proves_nothing_finer_than_its_bracket(self) -> None:
        from cad._internal.findings import FindingsReport

        def judged(volume: float, proved: Bracket) -> tuple[set[tuple[str, str]], dict]:
            findings, measurements = FindingsReport(), {"volume_mm3": volume}
            _judge_volume(findings, measurements, proved, "part.gsl")
            return {(finding.severity, finding.code) for finding in [*findings.errors, *findings.warnings]}, measurements

        # Narrow and holding the mesh: nothing to say.
        self.assertEqual(set(), judged(100.0, Bracket(99.5, 100.5, True, None))[0])
        # A lattice's bracket after the evaluator's ten seconds: +-7%, not converged. The mesh inside it is not passed
        # as checked to 1%.
        found, measurements = judged(100.0, Bracket(93.0, 107.0, False, "time"))
        self.assertEqual({("warning", "volume_unproven")}, found)
        self.assertEqual(("time", [93.0, 107.0]), (measurements["field_volume_unproven"],
                                                    measurements["field_volume_mm3"]))
        # Stopped on its time, but already +-0.68% about its middle: that proves the 1%, so nothing is said.
        self.assertEqual(set(), judged(19400.0, Bracket(19258.2, 19523.4, False, "time"))[0])
        # Just wider than 1% either side: said, with the numbers it was judged by.
        findings = FindingsReport()
        _judge_volume(findings, {"volume_mm3": 100.0}, Bracket(98.9, 101.1, False, "time"), "part.gsl")
        self.assertIn("+-1.1% about 100 mm3", findings.warnings[0].message)
        self.assertIn("wider than the +-1%", findings.warnings[0].message)
        # An imported mesh's vdbSdf: bounded from above alone.
        self.assertEqual({("warning", "volume_unproven")}, judged(100.0, Bracket(0.0, 140.0, True, None))[0])
        # Outside even a wide bracket the mesh is wrong: the bracket always holds.
        self.assertEqual({("error", "volume_mismatch")}, judged(80.0, Bracket(93.0, 107.0, False, "time"))[0])


class Command(unittest.TestCase):
    def test_the_integration_declares_gsl_and_cad_run_gsl_reaches_its_command(self) -> None:
        from cad._internal.integrations import INTEGRATIONS as REGISTERED, for_command
        from cad.registry import INTEGRATIONS

        omega = INTEGRATIONS["omega"]
        self.assertEqual((omega.commands, omega.probe.override), (("gsl",), "CAD_GSL"))
        self.assertIn("omega-core", omega.distributions)
        self.assertEqual((for_command("gsl"), for_command("gsl.exe")), ("omega", "omega"))
        self.assertEqual(REGISTERED["omega"].runner, "cad.omega._command")

    def test_a_gsl_that_is_not_there_is_one_missing_tool_result_naming_the_extra(self) -> None:
        import contextlib
        import io
        import os
        from unittest import mock

        from cad.omega._command import main

        err = io.StringIO()
        with mock.patch.dict(os.environ, {"CAD_GSL": os.path.join(tempfile.gettempdir(), "no-such-gsl")}), \
                contextlib.redirect_stderr(err):
            self.assertEqual(2, main(["gsl", "--version"]))
        self.assertIn("cad[omega]", err.getvalue())


class PassedOn(unittest.TestCase):
    """``cad gsl skill`` and ``cad gsl eval``: gsl's own command lines, every word passed on, its exit code the
    command's, run where ``cad gsl validate`` runs (this environment where it holds omega-core, else ``cad[omega]``'s)."""

    def run_command(self, operation: str, argv: list[str], *, carried: bool = True, python: str = "/env/python",
                    status: int = 0, failed: Exception | None = None) -> tuple[int, list[list[str]], str]:
        """The operation run in this process with the program it starts stood in for: its exit status, the
        command lines it started and what it said on stderr."""
        import contextlib
        import io
        import subprocess

        from cad_server._internal import integration_env
        from cad_server.cli.document_types import OPERATIONS

        started: list[list[str]] = []

        def popen(command, *args, **kwargs):
            started.append(list(command))
            return mock.Mock(wait=mock.Mock(return_value=status))

        err = io.StringIO()
        made = mock.Mock(side_effect=failed) if failed is not None else mock.Mock(return_value=python)
        with mock.patch.object(integration_env, "carries", return_value=carried), \
                mock.patch.object(integration_env, "environment", made), \
                mock.patch.object(subprocess, "Popen", popen), contextlib.redirect_stderr(err):
            code = OPERATIONS[("gsl", operation)](argv, f"cad gsl {operation}")
        return code, started, err.getvalue()

    def test_skill_and_eval_are_gsl_s_own_command_lines_and_no_function_of_the_type(self) -> None:
        import cad.gsl
        from cad.registry import DOCUMENT_TYPES
        from cad_server.cli.document_types import build_parser

        entry = DOCUMENT_TYPES["gsl"]
        self.assertEqual(("gsl skill", "gsl eval"), (entry.operation("skill").command, entry.operation("eval").command))
        self.assertEqual(("export", "snapshot", "validate"), entry.function_names)
        for name in ("skill", "eval"):
            with self.subTest(operation=name), self.assertRaisesRegex(AttributeError, "it has export, snapshot, validate$"):
                getattr(cad.gsl, name)
        # Every word is gsl's: none is read as an option of cad's, --help included.
        for words in (["--grep", "blend"], ["--help"], ["-I", "lib", "ask.json"], []):
            with self.subTest(words=words):
                self.assertEqual(words, build_parser("gsl", "skill").parse_args(words).arguments)

    def test_every_word_goes_to_gsl_as_given_and_its_exit_code_is_the_command_s(self) -> None:
        import sys

        code, started, err = self.run_command("skill", ["--grep", "blend radius"], status=1)
        self.assertEqual((1, ""), (code, err))
        self.assertEqual([[sys.executable, "-P", "-m", "cad.omega._command", "--prog", "cad gsl skill", "gsl", "skill",
                           "--grep", "blend radius"]], started)
        code, started, _ = self.run_command("eval", ["--help"])
        self.assertEqual(0, code)
        self.assertEqual(["gsl", "eval", "--help"], started[0][-3:])

    def test_where_this_environment_lacks_omega_core_gsl_runs_in_cad_omega_s(self) -> None:
        code, started, _ = self.run_command("eval", ["ask.json"], carried=False, status=2)
        self.assertEqual(2, code)
        self.assertEqual(["/env/python", "-P", "-m", "cad.omega._command", "--prog", "cad gsl eval", "gsl", "eval",
                          "ask.json"], started[0])

    def test_an_environment_that_cannot_be_made_is_said_as_validate_says_it(self) -> None:
        from cad_server._internal import integration_env

        words = "cad's omega integration has no build for Windows x86-64"
        code, started, err = self.run_command("skill", [], carried=False,
                                              failed=integration_env.Failed(words))
        self.assertEqual((1, []), (code, started))
        self.assertEqual(f"cad gsl skill: {words}\n", err)

    @unittest.skipIf(os.name == "nt", "a stand-in gsl is a script with a #! line")
    def test_the_runner_hands_on_gsl_s_output_and_exit_code(self) -> None:
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "gsl"
            fake.write_text(f"#!{sys.executable}\nimport sys\n"
                            "if sys.argv[1:] == ['--version']:\n    print('gsl 0.2.0'); sys.exit(0)\n"
                            "print(' | '.join(sys.argv[1:])); sys.exit(3)\n", encoding="utf-8")
            fake.chmod(0o755)
            done = subprocess.run([sys.executable, "-P", "-m", "cad.omega._command", "--prog", "cad gsl skill", "gsl",
                                   "skill", "--grep", "blend radius"], capture_output=True, text=True,
                                  env={**os.environ, "CAD_GSL": str(fake)}, check=False)
        self.assertEqual((3, "skill | --grep | blend radius\n", ""), (done.returncode, done.stdout, done.stderr))

    def test_a_gsl_that_is_not_there_is_said_by_the_command_naming_the_extra(self) -> None:
        import contextlib
        import io

        from cad.omega._command import main

        err = io.StringIO()
        with mock.patch.dict(os.environ, {"CAD_GSL": os.path.join(tempfile.gettempdir(), "no-such-gsl")}), \
                contextlib.redirect_stderr(err):
            self.assertEqual(2, main(["--prog", "cad gsl skill", "gsl", "skill"]))
        self.assertTrue(err.getvalue().startswith("cad gsl skill: "), err.getvalue())
        self.assertIn("cad[omega]", err.getvalue())


@unittest.skipUnless(HAS_OMEGA, NEEDS_OMEGA)
class Check(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        # validate keeps the mesh it judged, in a cache of the test's own.
        cache = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.folder / "cache")})
        cache.start()
        self.addCleanup(cache.stop)

    def model(self, name: str, text: str) -> Path:
        path = self.folder / f"{name}.gsl"
        path.write_text(text, encoding="utf-8")
        return path

    def codes(self, result) -> set[str]:
        return {finding.code for finding in result.findings if finding.severity == "error"}

    def test_a_sound_part_passes_with_its_volume_within_the_field_s(self) -> None:
        from cad.gsl import validate as check

        result = check(self.model("ball", "@scene(24)\n// a ball\nball = sphere(8);\nreturn ball;\n"))
        self.assertTrue(result.ok, result.findings)
        self.assertRegex(result.summary, r"^OK .*ball\.gsl: \d+ triangles, .* mm3, .* in @scene\(24\)$")
        low, high = result.measurements["field_volume_mm3"]
        self.assertLessEqual(low * 0.98, result.measurements["volume_mm3"])
        self.assertLessEqual(result.measurements["volume_mm3"], high * 1.02)
        self.assertAlmostEqual(4 / 3 * np.pi * 8 ** 3, result.measurements["volume_mm3"], delta=2.0)

    def test_a_model_without_scene_is_refused_before_gsl_guesses_a_box(self) -> None:
        from cad.gsl import validate as check

        result = check(self.model("bare", "return sphere(8);\n"))
        self.assertFalse(result.ok)
        self.assertEqual({"no_scene"}, self.codes(result))

    def test_a_model_gsl_refuses_is_said_in_gsl_s_words(self) -> None:
        from cad.gsl import validate as check

        result = check(self.model("broken", "@scene(24)\nreturn sphere(8\n"))
        self.assertEqual({"compile_failed"}, self.codes(result))
        self.assertIn("unexpected token", next(f.message for f in result.findings if f.code == "compile_failed"))

    def test_a_part_larger_than_its_scene_is_cut_off(self) -> None:
        from cad.gsl import validate as check

        result = check(self.model("big", "@scene(20)\nreturn sphere(15);\n"))
        self.assertIn("cut_off", self.codes(result))

    def test_a_given_mesh_is_judged_inside_out_empty_or_open(self) -> None:
        from cad.gsl import validate as check

        model = self.model("tetra", "@scene(4)\nreturn sphere(1);\n")
        self.assertIn("inside_out", self.codes(check(model, mesh=write_stl(self.folder / "f.stl", TETRA[:, ::-1]))))
        self.assertEqual({"empty_mesh"}, self.codes(check(model, mesh=write_stl(self.folder / "e.stl", TETRA[:0]))))
        self.assertIn("open_edges", self.codes(check(model, mesh=write_stl(self.folder / "o.stl", TETRA[:3]))))

    def test_a_mesh_that_lost_a_wall_thinner_than_its_cells_is_refused(self) -> None:
        """A 0.3 mm shell meshed coarse: gsl exits 0 and its mesh keeps a sliver of the wall, or none of it."""
        import subprocess

        import omega_core

        from cad.gsl import validate as check

        model = self.model("shell", "@scene(40)\nreturn max(sphere(15), -sphere(14.7));\n")
        coarse = self.folder / "coarse.stl"
        done = subprocess.run([str(omega_core.executable()), "compile", "-t", "stl", "--subdivision", "5", "--no-meta",
                               "-o", str(coarse), str(model)], capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)
        result = check(model, mesh=coarse)
        self.assertFalse(result.ok)
        self.assertTrue(self.codes(result) & {"volume_mismatch", "inside_out", "open_edges", "empty_mesh"},
                        result.findings)

    def test_a_file_that_is_no_gsl_model_is_refused(self) -> None:
        from cad.gsl import validate as check

        other = self.folder / "part.txt"
        other.write_text("x", encoding="utf-8")
        self.assertFalse(check(other).ok)

    def test_cad_run_gsl_runs_the_wheel_s_gsl_as_it_is(self) -> None:
        import contextlib
        import io

        from cad.omega._command import main

        self.assertEqual(0, main(["gsl", "--version"]))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(0, main(["gsl", "compile", str(self.folder / "missing.gsl")]))

    def test_cad_gsl_skill_and_eval_are_the_wheel_s_gsl_skill_and_eval(self) -> None:
        import json
        import subprocess
        import sys

        def cad_gsl(*argv: str, stdin: str | None = None) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, "-m", "cad_server.cli.gsl", *argv], capture_output=True, text=True,
                                  input=stdin, cwd=self.folder, check=False, timeout=120)

        found = cad_gsl("skill", "--grep", "differenceRound")
        self.assertEqual(0, found.returncode, found.stderr)
        self.assertIn("differenceRound", found.stdout)
        self.assertEqual(1, cad_gsl("skill", "--grep", "no-function-says-this").returncode)
        self.assertIn("certify", cad_gsl("eval", "--help").stdout + cad_gsl("eval", "--help").stderr)
        self.model("ball", "@scene(24)\nball = sphere(8);\nreturn ball;\n")
        asked = cad_gsl("eval", "-", stdin=json.dumps({"op": "bounds", "source": "ball.gsl", "expr": "ball"}))
        self.assertEqual(0, asked.returncode, asked.stderr)
        answer = json.loads(asked.stdout)
        self.assertTrue(answer["proven"], answer)
        self.assertAlmostEqual(8.0, answer["bboxMax"][0], delta=0.1)


if __name__ == "__main__":
    unittest.main()
