"""``cad export part.gsl DST`` and ``cad snapshot part.gsl OUT.png``: a GSL model's kept mesh (``cad.gsl._kept``),
taken as it is where it is the model's as the file is now, else made first by the model's check, and nothing
written where the check fails or omega-core has no build for the platform.

The kept mesh here is a GLB written by hand (``test_mesh_exports.glb``) and the check a stand-in, so no omega-core
is needed: the omega job runs the real one (``tests/python/packages/omega``)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_sources

add_sources()

import cad  # noqa: E402
import cad._cli as cli  # noqa: E402
from cad._cli import document_types  # noqa: E402
from cad.gsl import _kept  # noqa: E402
from cad.results import CheckFinding, CheckResult  # noqa: E402

from tests.python.packages.cad.cli.test_mesh_exports import glb  # noqa: E402

MODEL = "@scene(60)\nreturn boxCentered([0, 0, 0], [10, 10, 10]);\n"


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as exited:
            code = exited.code
    return code, out.getvalue(), err.getvalue()


def _no_check(*_args, **_kwargs):
    raise AssertionError("no check runs: the kept mesh is the model's as it is")


class GslExports(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patched in (mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.folder / "cache")}),
                        mock.patch("cad._envs.integration_env.carries", return_value=False)):
            patched.start()
            self.addCleanup(patched.stop)
        self.model = self.folder / "part.gsl"
        self.model.write_text(MODEL, encoding="utf-8")
        self.mesh = glb(self.folder / "made.glb")

    def keep(self) -> None:
        """The model checked and passed: its mesh and record kept, as ``cad.omega._check`` keeps them."""
        data = self.model.read_bytes()
        _kept.keep(self.model, {"source": _kept.digest(data), "imports": _kept.imports(self.model, data),
                                "release": cad.__version__, "verdict": "ok", "findings": [],
                                "meshOf": _kept.digest(data)}, self.mesh)

    def checked(self, ok: bool):
        """A stand-in for the check run in the omega integration's environment: it keeps the mesh where it passes."""

        def check(_python, positional, _keywords):
            self.assertEqual([self.model.resolve()], [Path(value) for value in positional])
            if ok:
                self.keep()
                return CheckResult(ok=True, path=self.model, findings=(), summary="")
            return CheckResult(ok=False, path=self.model, summary="", findings=(
                CheckFinding("error", "cut_off", "the mesh reaches the @scene box"),))

        return check

    def test_the_kept_mesh_is_exported_to_each_mesh_kind_and_the_glb_is_its_own_bytes(self) -> None:
        self.keep()
        with mock.patch.object(document_types, "_gsl_environment", side_effect=_no_check):
            for name in ("part.stl", "part.3mf", "part.glb"):
                with self.subTest(name=name):
                    code, out, err = _run(["export", str(self.model), str(self.folder / name)])
                    self.assertEqual(0, code, err)
                    self.assertRegex(out, rf"^wrote .*{name} \(")
                    self.assertGreater((self.folder / name).stat().st_size, 0)
            self.assertEqual(self.mesh.read_bytes(), (self.folder / "part.glb").read_bytes())
            code, out, _ = _run(["export", str(self.model), str(self.folder / "part.glb")])
            self.assertEqual(0, code)
            self.assertIn("it holds these bytes already", out)
            code, out, _ = _run(["export", str(self.model), str(self.folder / "again.stl"), "--json"])
        self.assertEqual(0, code)
        said = json.loads(out)
        self.assertEqual((True, str(self.model.resolve()), "stl"), (said["ok"], said["source"], said["files"][0]["kind"]))

    def test_a_model_changed_since_is_checked_first_and_a_model_never_checked_too(self) -> None:
        self.keep()
        self.model.write_text(MODEL.replace("10, 10, 10", "12, 10, 10"), encoding="utf-8")
        with mock.patch.object(document_types, "_gsl_environment", return_value="python"), \
                mock.patch.object(document_types, "_gsl_elsewhere", side_effect=self.checked(True)) as check:
            code, _, err = _run(["export", str(self.model), str(self.folder / "part.stl")])
        self.assertEqual((0, 1), (code, check.call_count), err)
        self.assertIn("cad export: checking part.gsl: no mesh of it as it is now is kept", err)
        self.assertEqual("current", _kept.state(self.model)[0])

    def test_a_model_that_fails_its_check_writes_nothing(self) -> None:
        with mock.patch.object(document_types, "_gsl_environment", return_value="python"), \
                mock.patch.object(document_types, "_gsl_elsewhere", side_effect=self.checked(False)):
            code, _, err = _run(["export", str(self.model), str(self.folder / "part.stl")])
            self.assertEqual(1, code)
            self.assertTrue(err.endswith("cad export: part.gsl fails its check, so nothing is written: cut_off: the mesh "
                                         "reaches the @scene box; cad inspect part.gsl says every finding\n"), err)
            code, out, _ = _run(["snapshot", str(self.model), str(self.folder / "part.png"), "--json"])
        self.assertEqual(1, code)
        self.assertEqual(("failed", False), (json.loads(out)["reason"], json.loads(out)["ok"]))
        self.assertEqual([], sorted(path.name for path in self.folder.glob("part.*") if path.suffix != ".gsl"))

    def test_a_platform_omega_core_has_no_build_for_is_refused_by_name_before_anything_is_made(self) -> None:
        with mock.patch("cad._envs.extras._system", return_value="win32"), \
                mock.patch("cad._envs.extras._make", side_effect=AssertionError("nothing is made")):
            code, _, err = _run(["export", str(self.model), str(self.folder / "part.stl")])
        self.assertEqual(1, code)
        self.assertTrue(err.endswith("cad export: cad's omega integration has no build for Windows x86-64: it runs on "
                                     "macOS arm64, macOS x86-64, Linux x86-64 and Linux arm64\n"), err)
        self.assertFalse((self.folder / "part.stl").exists())

    def test_a_snapshot_draws_the_kept_mesh_named_for_the_model(self) -> None:
        from cad._engine import api

        self.keep()
        drawn: list[tuple[str, bytes]] = []

        def snapshot(source, out, **_options):
            drawn.append((Path(source).name, Path(source).read_bytes()))
            Path(out).write_bytes(b"png")
            return mock.Mock(report={"output": str(out), "width": 1600, "height": 1200, "displayMode": "solid",
                                     "preview": False, "timings": {"totalMs": 10}})

        with mock.patch.object(document_types, "_gsl_environment", side_effect=_no_check), \
                mock.patch.object(api, "snapshot", side_effect=snapshot):
            code, out, err = _run(["snapshot", str(self.model), str(self.folder / "part.png")])
        self.assertEqual(0, code, err)
        self.assertEqual([("part.glb", self.mesh.read_bytes())], drawn)
        self.assertIn("(1600x1200, solid)", out)


    def test_the_library_s_export_of_a_model_is_the_command_s(self) -> None:
        self.keep()
        with mock.patch.object(document_types, "_gsl_environment", side_effect=_no_check):
            [row] = cad.export(self.model, self.folder / "part.stl")
            [again] = cad.export(str(self.model), str(self.folder / "part.glb"))
            with self.assertRaises(ValueError) as refused:
                cad.export(self.model, self.folder / "part.step")
        self.assertEqual(("stl", "glb"), (row.kind, again.kind))
        self.assertEqual(self.mesh.read_bytes(), (self.folder / "part.glb").read_bytes())
        self.assertEqual("part.gsl is a mesh: its export is a .glb, an .stl or a .3mf", str(refused.exception))
        with self.assertRaises(TypeError):
            cad.export(self.model, self.folder / "fine.stl", tolerance=0.01)

if __name__ == "__main__":
    unittest.main()
