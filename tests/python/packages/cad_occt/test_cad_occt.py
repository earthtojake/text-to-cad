"""cad_occt, the package as a wheel installs it, against its native library: every call, refusals, threads.

Run by scripts/test/test-cad-occt.sh with the installed wheel on the path. The fixtures are built here, in a folder
of their own, by this checkout's engine (two of the core's fixture models, each as .xbf and as STEP), or, where
CAD_OCCT_FIXTURES names a folder, read from it (MODEL.xbf and MODEL.step, as packages/cad-occt/tools/fixtures.sh
writes them): a platform with no engine of its own tests its wheel on Linux's (.github/workflows/cad-occt.yml).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import cad_occt

REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "packages" / "cad-occt" / "tools" / "fixtures"
MODELS = ("solid", "fixture")
THREADS = 8


def answers(doc: cad_occt.Document) -> list[bytes]:
    """Everything a document answers, in one order: its structure, each part's every answer, its exports."""
    structure = doc.structure()
    out = [structure]
    for part in range(len(json.loads(structure)["prototypes"])):
        out += [doc.shape_bytes(part), doc.mesh(part), doc.unmeshed(part), doc.elements(part), doc.groups(part),
                doc.measure(part), doc.fact(part, "face", 1), doc.fact(part, "edge", 1), doc.fact(part, "vertex", 1)]
    out += [doc.export(format) for format in ("step", "stl", "3mf", "glb")]
    return out


class CadOcct(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="cad-occt-test-"))
        given = os.environ.get("CAD_OCCT_FIXTURES")
        if given:
            cls.files = {(model, format): (Path(given) / f"{model}.{format}").read_bytes()
                         for model in MODELS for format in ("xbf", "step")}
            return
        env = {**os.environ, "CAD_ENGINE_DIR": str(cls.work / "cad/engine"), "CAD_STATE_DIR": str(cls.work / "cad/state"),
               "CAD_CACHE_DIR": str(cls.work / "cad/cache"), "CAD_UPDATE_CHECK": "0"}

        def run(*args):
            done = subprocess.run([sys.executable, *args], cwd=cls.work, env=env, capture_output=True, text=True)
            if done.returncode:
                raise AssertionError(f"{' '.join(args)}: {done.stdout}{done.stderr}")

        cls.cad = lambda *args: run("-m", "cad_server.cli", *args)
        for name in os.listdir(FIXTURES):
            shutil.copy(FIXTURES / name, cls.work / name)
        cls.files = {}
        try:
            cls.cad("server", "start")
            for model in MODELS:
                run(f"{model}.py")
                cls.cad("export", f"{model}.xbf", f"{model}.step")
                cls.files[model, "xbf"] = (cls.work / f"{model}.xbf").read_bytes()
                cls.files[model, "step"] = (cls.work / f"{model}.step").read_bytes()
        finally:
            subprocess.run([sys.executable, "-m", "cad_server.cli", "server", "stop"], cwd=cls.work, env=env,
                           capture_output=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def open(self, model="fixture", format="xbf"):
        return cad_occt.open(self.files[model, format], format=format, stem=model)

    def test_its_versions_are_occts(self):
        self.assertRegex(cad_occt.__version__, r"^\d+\.\d+\.\d+\.\d+$")
        self.assertEqual(cad_occt.OCCT_VERSION, cad_occt.__version__.rsplit(".", 1)[0])
        self.assertEqual(cad_occt.ABI, 4)
        self.assertIsNotNone(cad_occt.library())

    def test_the_modules_are_the_manifests(self):
        folder = cad_occt.modules()
        listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["modules"]
        self.assertEqual([module["wasm"] for module in listed], ["cad-occt.wasm"])
        for module in listed:
            data = (folder / module["wasm"]).read_bytes()
            self.assertEqual(data[:4], b"\0asm")
            self.assertEqual((hashlib.sha256(data).hexdigest(), len(data)), (module["sha256"], module["bytes"]))
        for text in ("LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"):
            self.assertTrue((folder / text).is_file())

    def test_every_call_answers(self):
        for format in ("xbf", "step"):
            with self.subTest(format=format), self.open(format=format) as doc:
                structure = json.loads(doc.structure())
                self.assertEqual(len(structure["prototypes"]), 2)
                self.assertEqual(doc.mesh(0)[:4], b"XBM2")
                for answer in (doc.elements(0), doc.groups(0), doc.measure(0), doc.fact(0, "face", 1)):
                    json.loads(answer)
                self.assertEqual(json.loads(doc.unmeshed(0)), {}, "every face of a fixture's part meshes")
                self.assertTrue(doc.shape_bytes(0))
                self.assertTrue(doc.export("step").startswith(b"ISO-10303-21;"))
                stl = doc.export("stl")
                self.assertEqual(len(stl), 84 + 50 * int.from_bytes(stl[80:84], "little"))
                self.assertEqual(doc.export("3mf")[:2], b"PK")
                self.assertEqual(doc.export("glb")[:4], b"glTF")

    def test_a_part_s_shape_bytes_open_by_themselves_and_answer_as_its_document_does(self):
        for model in MODELS:
            for format in ("xbf", "step"):
                with self.subTest(model=model, format=format), self.open(model, format) as doc:
                    for index in range(len(json.loads(doc.structure())["prototypes"])):
                        data = doc.shape_bytes(index)
                        with cad_occt.open_shape(data) as part:
                            self.assertEqual(part.shape_bytes(0), data)
                            for answer in ("mesh", "unmeshed", "elements", "groups", "measure"):
                                self.assertEqual(getattr(part, answer)(0), getattr(doc, answer)(index), answer)
                            for kind in ("face", "edge", "vertex"):
                                self.assertEqual(part.fact(0, kind, 1), doc.fact(index, kind, 1), kind)
        with self.open() as doc, cad_occt.open_shape(doc.shape_bytes(0)) as part:
            for refused in (part.structure, lambda: part.export("stl"), lambda: part.export("step")):
                with self.assertRaisesRegex(cad_occt.Refused, "shape bytes alone"):
                    refused()
            with self.assertRaisesRegex(cad_occt.Refused, "has no part 1"):
                part.mesh(1)
            with self.assertRaisesRegex(cad_occt.Refused, "the part has no face 100000"):
                part.fact(0, "face", 100000)
        with self.assertRaisesRegex(cad_occt.Refused, "no data"):
            cad_occt.open_shape(b"")

    def test_a_stem_is_given_and_a_named_root_keeps_its_name(self):
        for format in ("xbf", "step"):
            with self.subTest(format=format), cad_occt.open(self.files["solid", format], format, stem="pièce") as doc:
                self.assertEqual(json.loads(doc.structure())["name"], "bracket")

    def test_what_the_core_refuses_is_refused_in_one_line(self):
        xbf = self.files["fixture", "xbf"]
        cases = {
            "cut short": lambda: cad_occt.open(xbf[: len(xbf) // 2]),
            "another file": lambda: cad_occt.open(b"no document at all"),
            "the reader refused it": lambda: cad_occt.open(b"ISO-10303-21;\nHEADER;\n", format="step"),
            # A document cad wrote in another format, as cad 0.8.0 saved it.
            "it was written in xbf/8 by cadgen 0.8.0, and this cad reads xbf/9 alone: ": lambda: cad_occt.open(
                (REPO / "tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf").read_bytes()),
        }
        for said, call in cases.items():
            with self.subTest(said=said), self.assertRaisesRegex(cad_occt.Refused, said) as refused:
                call()
            self.assertNotIn("\n", str(refused.exception))
        with self.open() as doc:
            with self.assertRaisesRegex(cad_occt.Refused, "has no part 9"):
                doc.mesh(9)
            with self.assertRaises(cad_occt.Refused):
                doc.fact(0, "face", 100000)
            with self.assertRaises(ValueError):
                doc.fact(0, "solid", 1)
            with self.assertRaises(ValueError):
                doc.export("dxf")
            self.assertTrue(doc.structure())  # a refusal leaves the document as it was
        with self.assertRaisesRegex(cad_occt.Refused, "closed"):
            doc.structure()
        with self.assertRaises(ValueError):
            cad_occt.open(xbf, format="iges")

    def test_a_damaged_file_the_core_refuses_is_refused_not_crashed(self):
        # What the core refuses before OCCT reads a byte (refuse_unwhole): an .xbf cut short anywhere, or not one. A
        # file damaged inside its data is OCCT's to read, and can end the process natively (README.md, "Damaged files").
        for model in MODELS:
            xbf = self.files[model, "xbf"]
            for size in (3, 11, 20, 27, 100, len(xbf) // 3, len(xbf) // 2, len(xbf) - 1):
                with self.subTest(model=model, size=size), self.assertRaisesRegex(cad_occt.Refused, "cut short"):
                    cad_occt.open(xbf[:size])
            damaged = bytearray(xbf)
            damaged[0] ^= 0xFF
            with self.assertRaisesRegex(cad_occt.Refused, "another file"):
                cad_occt.open(bytes(damaged))
        with self.open() as doc:  # and the library reads on
            self.assertTrue(doc.structure())

    def test_threads_answer_what_one_thread_does(self):
        cases = [(model, format) for model in MODELS for format in ("xbf", "step")]
        alone = {}
        for model, format in cases:
            with self.open(model, format) as doc:
                alone[model, format] = answers(doc)
        got, failed = {}, []

        def run(i):
            case = cases[i % len(cases)]
            try:
                with self.open(*case) as doc:
                    got[i] = (case, answers(doc))
            except Exception as error:  # noqa: BLE001 - reported below
                failed.append(f"{case}: {error!r}")

        threads = [threading.Thread(target=run, args=(i,)) for i in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(len(got), THREADS)
        for case, result in got.values():
            self.assertEqual(result, alone[case], case)

    def test_threads_on_one_document_take_turns(self):
        with self.open() as doc:
            alone = answers(doc)
            results, threads = [], [threading.Thread(target=lambda: results.append(answers(doc))) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(results, [alone] * 4)


if __name__ == "__main__":
    unittest.main()
