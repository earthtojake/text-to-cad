"""``cad export FILE.gsl`` and the one mesh behind it: a GSL model meshed on request, judged as ``cad inspect
FILE.gsl`` judges one, and kept.

A model is asked about through its field (``cad run gsl eval``, ``cad run gsl render``) and meshed only when a
file is wanted. ``mesh`` is that step: omega's ``gsl eval`` meshes the model with the values given into a GLB, the
mesh is held to the field before anyone is handed it, and a mesh that passed is kept by what made it, so the same
model with the same values is never meshed twice.

What reads a GLB and names a mesh's key is numpy and the standard library, tested everywhere. What runs ``gsl``
needs omega-core's (``CAD_GSL`` names another than the extra's): those tests skip, by name, where the ``gsl``
found does not. Every model is written by the test into a temporary folder.
"""

from __future__ import annotations

import importlib.util
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HAS_OMEGA = importlib.util.find_spec("omega_core") is not None

BALL = "@scene(40)\n@range(2.0, 15.0)\nr = 8.0;\nball = length(p) - r;\nreturn ball;\n"


def _gsl_meshes() -> bool:
    """Whether the ``gsl`` cad would run answers ``eval``'s ``mesh``: asked once, of a model it must refuse."""
    if not HAS_OMEGA:
        return False
    try:
        import omega_core

        from cad.omega._program import find_gsl

        with omega_core.Session(program=str(find_gsl())) as session:
            try:
                session.request({"op": "mesh", "code": "return 1.0;"})
            except omega_core.EvalError as error:
                return "names out" in str(error)
    except Exception:  # noqa: BLE001 - no gsl to ask is no gsl that meshes
        return False
    return False


MESHES = _gsl_meshes()
NEEDS_MESH = "needs omega-core's gsl (cad[omega]: macOS and Linux)"


TWO = ("@scene(60)\n@range(2.0, 10.0)\nr = 6.0;\nhousing = length(p - [-12.0, 0.0, 0.0]) - r;\n"
       "pin = length(p - [12.0, 0.0, 0.0]) - 4.0;\nreturn housing, transform.translate(pin, [0.0, 0.0, 3.0]);\n")


def glb_json(path: Path) -> dict:
    """The JSON chunk of a binary glTF."""
    data = path.read_bytes()
    return json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])


def write_glb(path: Path, bodies: list[tuple[np.ndarray, np.ndarray]]) -> Path:
    """A binary glTF of ``bodies``, each ``(positions (n, 3), triangles (t, 3))``, a mesh and a node apiece."""
    blob = b""
    views, accessors, meshes, nodes = [], [], [], []
    for index, (positions, triangles) in enumerate(bodies):
        for data, kind, component in ((np.asarray(positions, "<f4"), "VEC3", 5126),
                                      (np.asarray(triangles, "<u4").reshape(-1), "SCALAR", 5125)):
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": data.nbytes})
            accessors.append({"bufferView": len(views) - 1, "componentType": component, "type": kind,
                              "count": int(len(data))})
            blob += data.tobytes()
        meshes.append({"primitives": [{"attributes": {"POSITION": 2 * index}, "indices": 2 * index + 1}]})
        nodes.append({"mesh": index, "name": f"body{index}"})
    document = json.dumps({"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(blob)}], "bufferViews": views,
                           "accessors": accessors, "meshes": meshes, "nodes": nodes,
                           "scenes": [{"nodes": list(range(len(nodes)))}], "scene": 0}).encode()
    document += b" " * (-len(document) % 4)
    blob += b"\0" * (-len(blob) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(document) + len(blob))
                     + struct.pack("<I4s", len(document), b"JSON") + document
                     + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return path


TETRA_POINTS = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.float64)
TETRA_FACES = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])


class Reading(unittest.TestCase):
    def test_a_glb_s_bodies_are_read_as_one_array_of_triangles(self) -> None:
        from cad.omega._check import measure
        from cad.omega._mesh import read_glb

        with tempfile.TemporaryDirectory() as folder:
            path = write_glb(Path(folder) / "two.glb", [(TETRA_POINTS, TETRA_FACES), (TETRA_POINTS + 5, TETRA_FACES)])
            triangles = read_glb(path)
        self.assertEqual((8, 3, 3), triangles.shape)
        measured = measure(triangles)
        self.assertEqual((0, 0), (measured["open_edges"], measured["non_manifold_edges"]))
        self.assertAlmostEqual(2 / 6, measured["volume_mm3"])
        self.assertEqual([6.0, 6.0, 6.0], measured["bbox_max"])

    def test_a_file_that_is_no_glb_is_refused(self) -> None:
        from cad.omega._mesh import read_glb

        with tempfile.TemporaryDirectory() as folder:
            junk = Path(folder) / "j.glb"
            junk.write_bytes(b"not a mesh at all")
            with self.assertRaisesRegex(ValueError, "not a GLB"):
                read_glb(junk)


class Values(unittest.TestCase):
    def test_each_define_is_a_name_and_a_number_and_becomes_a_statement(self) -> None:
        from cad.omega._mesh import statements

        self.assertEqual("", statements(()))
        self.assertEqual("r = 6.5;\nwall = 2;\n", statements(("r=6.5", " wall = 2 ")))
        self.assertEqual("t = -1e-3;\n", statements(("t=-1e-3",)))

    def test_a_define_that_is_no_name_and_number_is_refused_by_name(self) -> None:
        from cad.omega._mesh import statements

        for bad in ("r", "=3", "r=", "r=wide", "2r=3", "r=1; return 0", "r=nan", "r=inf"):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "name=number"):
                statements((bad,))


class Key(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.model = self.folder / "part.gsl"
        self.model.write_text('@scene(40)\nimportMesh 0 "scan.stl";\nreturn bvhSdf(0);\n', encoding="utf-8")

    def key(self, **changed) -> str:
        from cad.omega._mesh import key, made_of

        given = {"defs": "", "depth": None, "gsl": "gsl 0.2.0"} | changed
        return key(made_of(self.model)[0], given["defs"], given["depth"], given["gsl"])

    def test_the_same_model_values_depth_and_gsl_have_one_key(self) -> None:
        self.assertEqual(self.key(), self.key())
        self.assertRegex(self.key(), r"^[0-9a-f]{64}$")

    def test_the_values_the_depth_and_the_gsl_each_change_it(self) -> None:
        keys = {self.key(), self.key(defs="r = 6;\n"), self.key(depth=7), self.key(gsl="gsl 0.2.1")}
        self.assertEqual(4, len(keys))

    def test_an_edit_of_the_model_or_of_a_file_it_reads_changes_it(self) -> None:
        before = self.key()
        (self.folder / "scan.stl").write_bytes(b"one")
        with_file = self.key()
        (self.folder / "scan.stl").write_bytes(b"two")
        edited_file = self.key()
        self.model.write_text(self.model.read_text(encoding="utf-8") + "// a note\n", encoding="utf-8")
        self.assertEqual(4, len({before, with_file, edited_file, self.key()}))

    def test_every_asset_and_each_file_of_a_package_beside_it_are_read(self) -> None:
        from cad.omega._mesh import reads

        text = ('import "lib/shapes";\nimport s2 "lib/more";\n@scene(40)\nimportMesh 0 "scan.stl";\n'
                'b = importStep("body.step");\nimportWarp(0, "solved.json");\nreturn bvhSdf(0);\n')
        (self.folder / "lib" / "shapes").mkdir(parents=True)
        (self.folder / "lib" / "shapes" / "ball.gsl").write_text("fn ball(q) { return length(q) - 5; }\n",
                                                                encoding="utf-8")
        found = {path.relative_to(self.folder).as_posix() for path in reads(self.model, text)}
        self.assertEqual({"scan.stl", "body.step", "solved.json", "lib/shapes", "lib/shapes/ball.gsl", "lib/more"},
                         found)
        self.model.write_text(text, encoding="utf-8")
        before = self.key()
        (self.folder / "lib" / "shapes" / "ball.gsl").write_text("fn ball(q) { return length(q) - 6; }\n",
                                                                encoding="utf-8")
        self.assertNotEqual(before, self.key())

    def test_where_the_model_is_does_not_change_it(self) -> None:
        other = self.folder / "elsewhere"
        other.mkdir()
        moved = other / "renamed.gsl"
        moved.write_bytes(self.model.read_bytes())
        from cad.omega._mesh import key, made_of

        self.assertEqual(self.key(), key(made_of(moved)[0], "", None, "gsl 0.2.0"))


class Names(unittest.TestCase):
    def test_a_body_is_named_by_its_return_or_the_first_name_it_reads(self) -> None:
        from cad.omega._mesh import body_names

        names = {"gear1", "gear2", "angle", "pin"}
        self.assertEqual(["gear1", "gear2", "body 3", "pin", "pin 2"], body_names(
            ["gear1", "transform.translate(transform.rotateZ(gear2, angle), [30, 0, 0])", "sphere(4)", "pin",
             "transform.translate(pin, [0, 0, 3])"], names))

    def test_a_glb_s_nodes_and_meshes_are_named_again_and_its_triangles_kept(self) -> None:
        from cad.omega._mesh import _renamed, read_glb

        with tempfile.TemporaryDirectory() as folder:
            glb = write_glb(Path(folder) / "two.glb", [(np.eye(3), [[0, 1, 2]]), (np.eye(3) * 2, [[0, 1, 2]])])
            before = read_glb(glb)
            names = {node.get("name"): f"renamed {index}" for index, node in enumerate(glb_json(glb)["nodes"])}
            _renamed(glb, names)
            self.assertEqual(sorted(names.values()), sorted(node["name"] for node in glb_json(glb)["nodes"]))
            np.testing.assert_array_equal(before, read_glb(glb))
            self.assertEqual(glb.stat().st_size, struct.unpack_from("<I", glb.read_bytes(), 8)[0])


class Bound(unittest.TestCase):
    def test_the_entries_used_last_are_kept_and_the_rest_removed(self) -> None:
        from cad.omega._mesh import bound

        with tempfile.TemporaryDirectory() as folder:
            entries = []
            for at, name in enumerate(("c", "a", "d", "b")):
                entry = Path(folder) / name
                entry.write_bytes(b"")
                os.utime(entry, ns=(at * 10**9, at * 10**9))
                entries.append(entry)
            removed = []
            bound(entries + [Path(folder) / "gone"], 2, lambda old: (removed.append(old.name), old.unlink()))
            self.assertEqual(removed, ["a", "c", "gone"], "one that is gone is passed over")
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["b", "d"])


class HandedOn(unittest.TestCase):
    """What the cad command does with a checked mesh, gsl stood in for: an STL or a 3MF is the engine's conversion of
    the GLB, made here; a model meshed in ``cad[omega]``'s environment is meshed there and converted here; a still is
    the engine's snapshot of the GLB, named for the model."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.model = self.folder / "ball.gsl"
        self.model.write_text(BALL, encoding="utf-8")

    def passed(self, glb: Path):
        from cad.results import CheckResult

        write_glb(glb, [(TETRA_POINTS, TETRA_FACES)])
        return CheckResult(ok=True, path=self.model, summary=f"OK {self.model}: 4 triangles, 0.17 mm3",
                           measurements={"glb": str(glb), "triangles": 4})

    def test_an_stl_or_a_3mf_is_the_engine_s_conversion_of_the_mesh_that_passed_and_a_failed_one_is_nothing(self) -> None:
        from cad._engine import api
        from cad.gsl._check import export
        from cad.omega import _mesh
        from cad.results import CheckFinding, CheckResult

        kept = self.folder / "kept.glb"
        for suffix in (".stl", ".3mf"):
            out = self.folder / f"ball{suffix}"
            with mock.patch.object(_mesh, "mesh", return_value=self.passed(kept)) as made, \
                    mock.patch.object(api, "export") as converted:
                result = export(self.model, out, depth=6)
            self.assertTrue(result.ok, result.findings)
            self.assertEqual(made.call_args.args[:2], (self.model, None))
            converted.assert_called_once_with(str(kept), out, progress=False)
            self.assertEqual(result.measurements["written"], [str(out)])
            self.assertRegex(result.summary, rf"^OK .*ball\.gsl -> .*ball\{suffix}: 4 triangles")
        failed = CheckResult(ok=False, path=self.model, findings=(CheckFinding("error", "cut_off", "cut off"),))
        with mock.patch.object(_mesh, "mesh", return_value=failed), mock.patch.object(api, "export") as converted:
            self.assertIs(export(self.model, self.folder / "big.stl"), failed)
        converted.assert_not_called()

    def test_cad_export_meshes_in_omega_s_environment_and_converts_here(self) -> None:
        import contextlib
        import io

        from cad._cli import document_types
        from cad._engine import api
        from cad._envs import integration_env

        asked = []

        def call(python, document_type, operation, args, kwargs):
            asked.append((python, document_type, operation, args, kwargs))
            result = self.passed(Path(args[1]))
            return {"ok": True, "path": args[0], "findings": [], "summary": result.summary,
                    "measurements": result.measurements}

        drawn = []
        out = self.folder / "ball.3mf"
        said = io.StringIO()
        with mock.patch.object(integration_env, "carries", return_value=False), \
                mock.patch.object(integration_env, "environment", return_value="/omega/bin/python"), \
                mock.patch.object(integration_env, "call", side_effect=call), \
                mock.patch.object(api, "export", side_effect=lambda glb, dst, **_: drawn.append(
                    (Path(glb).name, Path(glb).read_bytes()[:4], dst))), \
                contextlib.redirect_stdout(said):
            status = document_types.OPERATIONS[("gsl", "export")](
                [str(self.model), str(out), "--define", "r=6", "--depth", "6", "--json"], "cad export")
        self.assertEqual(status, 0, said.getvalue())
        [(python, document_type, operation, args, kwargs)] = asked
        self.assertEqual((python, document_type, operation), ("/omega/bin/python", "gsl", "export"))
        self.assertEqual((args[0], Path(args[1]).name), (str(self.model.resolve()), "ball.glb"))
        self.assertEqual((list(kwargs["define"]), kwargs["depth"]), (["r=6"], 6))
        self.assertEqual(drawn, [("ball.glb", b"glTF", out)])
        self.assertEqual(json.loads(said.getvalue())["measurements"]["written"], [str(out)])

    def test_cad_snapshot_draws_the_mesh_its_export_wrote_as_a_glb_named_for_the_model(self) -> None:
        from cad._cli import document_types
        from cad._cli import engine_verbs

        made, drawn = [], []

        def exported(operation, positional, keywords, prog):
            made.append((operation, Path(positional[0]), Path(positional[1]).name, keywords))
            return self.passed(Path(positional[1]))

        def answered(_runner, args, _prog) -> int:
            drawn.append((Path(args.document).name, Path(args.document).read_bytes()[:4], args.out, args.display))
            return 0

        with mock.patch.object(document_types, "_omega_result", side_effect=exported), \
                mock.patch.object(engine_verbs, "answered", side_effect=answered):
            status = document_types.OPERATIONS[("gsl", "snapshot")](
                [str(self.model), str(self.folder / "ball.png"), "--define", "r=6", "--depth", "6",
                 "--display", "xray"], "cad snapshot")
        self.assertEqual(status, 0)
        self.assertEqual(made, [("export", self.model.resolve(), "ball.glb", {"define": ("r=6",), "depth": 6})])
        self.assertEqual(drawn, [("ball.glb", b"glTF", str(self.folder / "ball.png"), "xray")])


@unittest.skipUnless(MESHES, NEEDS_MESH)
class Mesh(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        cache = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.folder / "cache")})
        cache.start()
        self.addCleanup(cache.stop)

    def model(self, name: str, text: str) -> Path:
        path = self.folder / f"{name}.gsl"
        path.write_text(text, encoding="utf-8")
        return path

    def codes(self, result) -> set[str]:
        return {finding.code for finding in result.findings if finding.severity == "error"}

    def test_a_sound_part_is_written_as_a_glb_whose_volume_is_the_field_s(self) -> None:
        from cad.omega._mesh import mesh
        from cad.omega._check import measure
        from cad.omega._mesh import read_glb

        out = self.folder / "made" / "ball.glb"
        result = mesh(self.model("ball", BALL), out, depth=6)
        self.assertTrue(result.ok, result.findings)
        self.assertRegex(result.summary, r"^OK .*ball\.gsl -> .*ball\.glb: \d+ triangles, .* mm3, .* in @scene\(40\)$")
        self.assertEqual(str(out), result.measurements["glb"])
        self.assertFalse(result.measurements["cached"])
        self.assertEqual(6, result.measurements["depth"])
        self.assertAlmostEqual(4 / 3 * np.pi * 8 ** 3, result.measurements["volume_mm3"], delta=20.0)
        low, high = result.measurements["field_volume_mm3"]
        self.assertLessEqual(low * 0.98, result.measurements["volume_mm3"])
        self.assertLessEqual(result.measurements["volume_mm3"], high * 1.02)
        written = measure(read_glb(out))
        self.assertEqual(result.measurements["triangles"], written["triangles"])
        self.assertEqual((0, 0), (written["open_edges"], written["non_manifold_edges"]))

    def test_an_edit_while_meshing_and_its_undo_each_export_the_right_mesh(self) -> None:
        from cad.omega import _mesh

        model = self.model("ball", BALL)
        meshed = _mesh._meshed

        def saved(*args):
            if model.read_text(encoding="utf-8") == BALL:
                model.write_text(BALL.replace("8.0", "10.0"), encoding="utf-8")
            return meshed(*args)

        with mock.patch.object(_mesh, "_meshed", side_effect=saved) as making:
            changed = _mesh.mesh(model, depth=6)
        self.assertTrue(changed.ok, changed.findings)
        self.assertEqual(making.call_count, 2)
        self.assertAlmostEqual(changed.measurements["volume_mm3"], 4 / 3 * np.pi * 10**3, delta=35.0)

        self.model("ball", BALL)
        original = _mesh.mesh(model, depth=6)
        self.assertTrue(original.ok, original.findings)
        self.assertFalse(original.measurements["cached"])
        self.assertAlmostEqual(original.measurements["volume_mm3"], 4 / 3 * np.pi * 8**3, delta=20.0)

    def test_a_value_given_moves_the_part_and_the_volume_it_is_held_to(self) -> None:
        from cad.omega._mesh import mesh

        result = mesh(self.model("ball", BALL), self.folder / "big.glb", define=("r=12",), depth=6)
        self.assertTrue(result.ok, result.findings)
        self.assertEqual("r = 12;\n", result.measurements["defs"])
        self.assertAlmostEqual(4 / 3 * np.pi * 12 ** 3, result.measurements["volume_mm3"], delta=60.0)
        low, high = result.measurements["field_volume_mm3"]
        self.assertLess(low, 4 / 3 * np.pi * 12 ** 3)
        self.assertGreater(high, 4 / 3 * np.pi * 12 ** 3)

    def test_a_mesh_that_cannot_be_written_whole_leaves_nothing_where_it_was_asked_for(self) -> None:
        import shutil

        from cad.omega._mesh import mesh

        model, out = self.model("ball", BALL), self.folder / "made" / "ball.glb"

        def halfway(source, target, *args, **kwargs):
            Path(target).write_bytes(Path(source).read_bytes()[:100])
            raise OSError("the disk is full")

        with mock.patch.object(shutil, "copyfile", side_effect=halfway), self.assertRaises(OSError):
            mesh(model, out, depth=6)
        self.assertEqual(list(out.parent.iterdir()), [])
        self.assertTrue(mesh(model, out, depth=6).ok)
        self.assertEqual([path.name for path in out.parent.iterdir()], ["ball.glb"])

    def test_an_export_writes_the_format_its_suffix_names_and_refuses_one_it_does_not_write(self) -> None:
        from cad.gsl._check import export
        from cad.omega._mesh import read_glb

        out = self.folder / "made" / "ball.glb"
        result = export(self.model("ball", BALL), out, depth=6)
        self.assertTrue(result.ok, result.findings)
        self.assertRegex(result.summary, r"^OK .*ball\.gsl -> .*ball\.glb: ")
        self.assertEqual(len(read_glb(out)), result.measurements["triangles"])
        refused = export(self.model("ball", BALL), self.folder / "ball.obj", depth=6)
        self.assertFalse(refused.ok)
        self.assertIn(".glb, .stl, .3mf", " ".join(finding.message for finding in refused.findings))
        self.assertFalse((self.folder / "ball.obj").exists())

    def test_validate_judges_the_mesh_export_writes_a_body_for_each_return_named_short(self) -> None:
        from cad.gsl._check import export, validate
        from cad.omega import _mesh

        model = self.model("two", TWO)
        judged = validate(model, depth=6)
        self.assertTrue(judged.ok, judged.findings)
        self.assertRegex(judged.summary, r"^OK .*two\.gsl: \d+ triangles")
        self.assertEqual(["housing", "pin"], [body["name"] for body in judged.measurements["bodies"]])
        with mock.patch.object(_mesh, "_meshed", side_effect=AssertionError("meshed again")):
            written = export(model, self.folder / "two.glb", depth=6)
        self.assertTrue(written.measurements["cached"], "export writes the very mesh validate judged")
        self.assertEqual(["omega", "housing", "pin"], [node.get("name") for node in glb_json(self.folder / "two.glb")["nodes"]])

    def test_a_snapshot_draws_the_checked_mesh_as_a_glb_named_for_the_model_and_a_failed_one_nothing(self) -> None:
        import contextlib
        import io

        from cad._cli import document_types
        from cad._cli import engine_verbs as engine_cli

        drawn = []

        def answered(_runner, args, _prog) -> int:
            drawn.append((Path(args.document).name, Path(args.document).read_bytes()[:4], args.out, args.display))
            return 0

        model = self.model("ball", BALL)
        with mock.patch.object(engine_cli, "answered", answered):
            self.assertEqual(0, document_types.OPERATIONS[("gsl", "snapshot")](
                [str(model), str(self.folder / "ball.png"), "--depth", "6", "--define", "r=6", "--display", "xray"],
                "cad snapshot"))
            said = io.StringIO()
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                status = document_types.OPERATIONS[("gsl", "snapshot")](
                    [str(model), str(self.folder / "big.png"), "--depth", "6", "--define", "r=25"], "cad snapshot")
        self.assertEqual([("ball.glb", b"glTF", str(self.folder / "ball.png"), "xray")], drawn)
        self.assertNotEqual(0, status)
        self.assertIn("cut_off", said.getvalue())
        self.assertFalse((self.folder / "big.png").exists())

    def test_the_same_model_and_values_are_meshed_once(self) -> None:
        from cad.omega._mesh import mesh
        from cad.omega import _mesh

        model = self.model("ball", BALL)
        first = mesh(model, self.folder / "a.glb", depth=6)
        with mock.patch.object(_mesh, "_meshed", side_effect=AssertionError("meshed again")):
            again = mesh(model, self.folder / "b.glb", depth=6)
        self.assertTrue(again.ok, again.findings)
        self.assertTrue(again.measurements["cached"])
        self.assertEqual((self.folder / "a.glb").read_bytes(), (self.folder / "b.glb").read_bytes())
        self.assertEqual(first.measurements["volume_mm3"], again.measurements["volume_mm3"])
        # Another value, another depth and an edit are each another mesh.
        for changed in ({"define": ("r=9",)}, {"depth": 5}):
            self.assertFalse(mesh(model, **({"depth": 6} | changed)).measurements["cached"], changed)
        model.write_text(BALL.replace("r = 8.0", "r = 7.0"), encoding="utf-8")
        self.assertFalse(mesh(model, depth=6).measurements["cached"])

    def test_with_no_file_named_the_mesh_is_where_it_is_kept(self) -> None:
        from cad.omega._mesh import mesh

        result = mesh(self.model("ball", BALL), depth=6)
        self.assertTrue(result.ok, result.findings)
        kept = Path(result.measurements["glb"])
        self.assertTrue(kept.is_file())
        self.assertEqual(self.folder / "cache" / "omega", kept.parent)

    def test_a_part_that_leaves_its_scene_is_refused_and_nothing_is_written_or_kept(self) -> None:
        from cad.omega._mesh import mesh

        out = self.folder / "cut.glb"
        model = self.model("ball", "@scene(40)\nr = 8.0;\nball = length(p) - r;\nreturn ball;\n")
        result = mesh(model, out, define=("r=25",), depth=6)
        self.assertFalse(result.ok)
        self.assertIn("cut_off", self.codes(result))
        self.assertFalse(out.exists())
        self.assertEqual([], list((self.folder / "cache" / "omega").glob("*.glb")))
        # A refusal is not remembered as a mesh: asked again, it is judged again.
        self.assertFalse(mesh(model, out, define=("r=25",), depth=6).ok)

    def test_a_value_outside_a_name_s_range_is_not_gsl_s_to_refuse_and_the_mesh_it_makes_is_judged(self) -> None:
        from cad.omega._mesh import mesh

        # `@range` is the slider's form: gsl refused a value by `.min` and `.max` alone, which omega-core 0.2.0 removed.
        result = mesh(self.model("ball", BALL), define=("r=25",), depth=6)
        self.assertFalse(result.ok)
        self.assertNotIn("compile_failed", self.codes(result))
        self.assertIn("cut_off", self.codes(result))

    def test_a_model_without_scene_and_a_value_that_is_no_number_are_refused_before_gsl_runs(self) -> None:
        from cad.omega._mesh import mesh
        from cad.omega import _mesh

        with mock.patch.object(_mesh, "_meshed", side_effect=AssertionError("gsl ran")):
            bare = mesh(self.model("bare", "return sphere(8);\n"))
            self.assertEqual({"no_scene"}, self.codes(bare))
            bad = mesh(self.model("ball", BALL), define=("r=wide",))
            self.assertEqual({"bad_define"}, self.codes(bad))

    def test_a_value_for_a_name_the_model_does_not_declare_is_refused_with_the_names_it_does(self) -> None:
        from cad.omega._mesh import mesh
        from cad.omega import _mesh

        with mock.patch.object(_mesh, "_meshed", side_effect=AssertionError("gsl meshed")):
            result = mesh(self.model("ball", BALL), define=("q=3",))
        self.assertEqual({"unknown_define"}, self.codes(result))
        message = " ".join(finding.message for finding in result.findings)
        self.assertIn("declares no q", message)
        self.assertIn("ball, r", message)

    def test_a_model_gsl_refuses_is_said_in_gsl_s_words(self) -> None:
        from cad.omega._mesh import mesh

        result = mesh(self.model("broken", "@scene(40)\nreturn nothing_named_this(p);\n"))
        self.assertFalse(result.ok)
        self.assertEqual({"compile_failed"}, self.codes(result))
        self.assertIn("nothing_named_this", " ".join(finding.message for finding in result.findings))

    def test_a_gsl_that_stops_before_it_answers_is_said_as_such_and_not_as_the_model_s_fault(self) -> None:
        import omega_core

        from cad.omega import _mesh

        stopped = omega_core.EvalError("gsl eval stopped: fatal error: runtime: cannot allocate memory")
        with mock.patch.object(_mesh, "_meshed", side_effect=stopped):
            result = _mesh.mesh(self.model("ball", BALL))
        self.assertFalse(result.ok)
        self.assertEqual({"mesher_stopped"}, self.codes(result))
        (finding,) = [finding for finding in result.findings if finding.code == "mesher_stopped"]
        self.assertIn("ran out of memory", finding.message)
        self.assertIn("cannot allocate memory", finding.message)
        self.assertIn("--depth below", finding.hint)

    def test_every_hint_names_cad_s_own_options_and_a_seam_says_how_to_mend_it(self) -> None:
        from cad.omega._check import Bracket, _judge, _judge_volume
        from cad._internal.findings import FindingsReport

        findings = FindingsReport()
        _judge(findings, {"triangles": 0}, 20.0, "part.gsl")
        _judge(findings, {"triangles": 8, "open_edges": 2, "non_manifold_edges": 3, "degenerate_triangles": 0,
                          "volume_mm3": 10.0, "bbox_min": [-1, -1, -1], "bbox_max": [1, 1, 1]}, 20.0, "part.gsl")
        _judge_volume(findings, {"volume_mm3": 5.0}, Bracket(9.0, 11.0, True, None), "part.gsl")
        _judge_volume(findings, {"volume_mm3": 10.0}, Bracket(8.0, 12.0, False, "time"), "part.gsl")
        hints = {finding.code: finding.hint for finding in findings.all_findings()}
        self.assertEqual({"empty_mesh", "open_edges", "non_manifold", "volume_mismatch", "volume_unproven"},
                         set(hints))
        for code, hint in hints.items():
            self.assertIn("--depth", hint, code)
            self.assertNotIn("subdivision", hint, code)
            self.assertNotIn("cad run gsl", hint, code)
        self.assertIn("round blend", hints["open_edges"])
        self.assertIn("round blend", hints["non_manifold"])
        self.assertIn("cad snapshot", hints["volume_unproven"])


if __name__ == "__main__":
    unittest.main()
