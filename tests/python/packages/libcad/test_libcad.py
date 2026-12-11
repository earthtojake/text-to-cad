"""cad._libcad, as cad's wheel installs it, against its native library: every call, refusals, threads; and a
DXF's drawing (``Drawings``), on DXF texts the tests write here, ASCII and binary.

Run by scripts/test/test-libcad.sh with the installed wheel's on the path, and on every platform's wheel by
.github/workflows/wheels.yml. The fixtures are built here, in a folder
of their own, by this checkout's engine (two of the core's fixture models, each as .xbf and as STEP), or, where
CAD_OCCT_FIXTURES names a folder, read from it (MODEL.xbf and MODEL.step, as packages/libcad/tools/fixtures.sh
writes them): a platform with no engine of its own tests its wheel on Linux's (.github/workflows/wheels.yml).
"""
from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cad._libcad
from tests.python.support.documents import kernel_bytes

REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "packages" / "libcad" / "tools" / "fixtures"
MODELS = ("solid", "fixture")
THREADS = 8


def answers(doc: cad._libcad.Document) -> list[bytes]:
    """Everything a document answers, in one order: its structure, each part's every answer, its exports."""
    structure = doc.structure()
    out = [structure]
    for part in range(len(json.loads(structure)["prototypes"])):
        out += [doc.shape_bytes(part), doc.mesh(part), doc.unmeshed(part), doc.elements(part), doc.measure(part),
                doc.fact(part, "face", 1), doc.fact(part, "edge", 1), doc.fact(part, "vertex", 1)]
    out += [doc.export(format) for format in ("step", "stl", "3mf", "glb")]
    return out


def foreign_step(path: Path, roots: int) -> None:
    """A STEP another program writes (OCCT's XCAF writer, as is): a box and a pin, named (one name not ASCII) and
    coloured, an assembly placing each by a rotation about a slanted axis, placed twice by the root, one component
    coloured its own; with ``roots`` 2, a second free part beside it."""
    from nanocct.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from nanocct.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from nanocct.Quantity import Quantity_Color, Quantity_TOC_RGB
    from nanocct.STEPCAFControl import STEPCAFControl_Writer
    from nanocct.STEPControl import STEPControl_AsIs
    from nanocct.TCollection import TCollection_ExtendedString
    from nanocct.TDataStd import TDataStd_Name
    from nanocct.TDocStd import TDocStd_Document
    from nanocct.TopLoc import TopLoc_Location
    from nanocct.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

    def placed(angle, axis, move):
        turn, shift = gp_Trsf(), gp_Trsf()
        turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*axis)), angle)
        shift.SetTranslation(gp_Vec(*move))
        return TopLoc_Location(shift.Multiplied(turn))

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    shapes, colors = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    named = lambda label, text: TDataStd_Name.Set_s(label, TCollection_ExtendedString(text, True))
    box = shapes.AddShape(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), False)
    named(box, "Bloc é")
    colors.SetColor(box, Quantity_Color(0.2, 0.4, 0.6, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
    pin = shapes.AddShape(BRepPrimAPI_MakeCylinder(4, 15).Shape(), False)
    named(pin, "pin")
    inner = shapes.NewShape()
    named(inner, "inner")
    colors.SetColor(shapes.AddComponent(inner, pin, placed(0.7, (1, 2, 3), (5, -3, 2))),
                    Quantity_Color(0.9, 0.1, 0.1, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
    shapes.AddComponent(inner, box, placed(1.1, (0, 1, 1), (40, 0, 0)))
    top = shapes.NewShape()
    named(top, "top")
    shapes.AddComponent(top, inner, placed(0.3, (1, 0, 0), (0, 50, 7)))
    shapes.AddComponent(top, inner, placed(2.0, (0, 0, 1), (-20, 0, 0)))
    shapes.AddComponent(top, box, placed(0.0, (0, 0, 1), (0, 0, 0)))
    if roots == 2:
        named(shapes.AddShape(BRepPrimAPI_MakeBox(3, 3, 3).Shape(), False), "lone")
    shapes.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(doc, STEPControl_AsIs) or writer.Write(str(path)) != 1:
        raise AssertionError(f"could not write {path}")


def resaved(data: bytes, writer: str | None = None, keys: dict | None = None) -> bytes:
    """An .xbf's document read by the kernel's own reader and saved again by it, as the engine reads and saves one;
    with ``writer`` its writer record, and with ``keys`` each part's claimed key the one ``keys`` gives for it."""
    from nanocct.Standard import Standard_GUID
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDataStd import TDataStd_AsciiString
    from nanocct.TDF import TDF_ChildIterator

    from cad._engine import document

    doc = document.read_bytes(data)
    if writer is not None:
        TDataStd_AsciiString.Set_s(doc.Main(), Standard_GUID(document.WRITER_GUID), TCollection_AsciiString(writer))
    labels = TDF_ChildIterator(doc.Main(), True)
    while keys and labels.More():
        claim = document._label_text(labels.Value(), document.KEY_GUID)
        if claim in keys:
            TDataStd_AsciiString.Set_s(labels.Value(), Standard_GUID(document.KEY_GUID), TCollection_AsciiString(keys[claim]))
        labels.Next()
    return kernel_bytes(doc)


class CadOcct(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="libcad-test-"))
        given = os.environ.get("CAD_OCCT_FIXTURES")
        if given:
            cls.files = {(model, format): (Path(given) / f"{model}.{format}").read_bytes()
                         for model in MODELS for format in ("xbf", "step")}
            return
        env = {**os.environ, "CAD_RUNTIME_DIR": str(cls.work / "cad/_engine"), "CAD_STATE_DIR": str(cls.work / "cad/state"),
               "CAD_CACHE_DIR": str(cls.work / "cad/cache"), "CAD_UPDATE_CHECK": "0"}

        def run(*args):
            done = subprocess.run([sys.executable, *args], cwd=cls.work, env=env, capture_output=True, text=True)
            if done.returncode:
                raise AssertionError(f"{' '.join(args)}: {done.stdout}{done.stderr}")

        cls.cad = lambda *args: run("-m", "cad._cli", *args)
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
            subprocess.run([sys.executable, "-m", "cad._cli", "stop"], cwd=cls.work, env=env,
                           capture_output=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def open(self, model="fixture", format="xbf"):
        return cad._libcad.open(self.files[model, format], format=format, stem=model)

    def test_it_is_built_on_the_occt_release_its_version_names(self):
        # packages/libcad/VERSION: the OCCT release every build fetches and checks, which the library reports.
        occt = (REPO / "packages" / "libcad" / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(cad._libcad.occt_version(), occt)
        self.assertEqual(cad._libcad.ABI, 4)
        self.assertIsNotNone(cad._libcad.library())

    def test_every_call_answers(self):
        for format in ("xbf", "step"):
            with self.subTest(format=format), self.open(format=format) as doc:
                structure = json.loads(doc.structure())
                self.assertEqual(len(structure["prototypes"]), 2)
                self.assertEqual(doc.mesh(0)[:4], b"XBM2")
                for answer in (doc.elements(0), doc.measure(0), doc.fact(0, "face", 1)):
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
                        with cad._libcad.open_shape(data) as part:
                            self.assertEqual(part.shape_bytes(0), data)
                            for answer in ("mesh", "unmeshed", "elements", "measure"):
                                self.assertEqual(getattr(part, answer)(0), getattr(doc, answer)(index), answer)
                            for kind in ("face", "edge", "vertex"):
                                self.assertEqual(part.fact(0, kind, 1), doc.fact(index, kind, 1), kind)
        with self.open() as doc, cad._libcad.open_shape(doc.shape_bytes(0)) as part:
            for refused in (part.structure, lambda: part.export("stl"), lambda: part.export("step")):
                with self.assertRaisesRegex(cad._libcad.Refused, "shape bytes alone"):
                    refused()
            with self.assertRaisesRegex(cad._libcad.Refused, "has no part 1"):
                part.mesh(1)
            with self.assertRaisesRegex(cad._libcad.Refused, "the part has no face 100000"):
                part.fact(0, "face", 100000)
        with self.assertRaisesRegex(cad._libcad.Refused, "no data"):
            cad._libcad.open_shape(b"")

    def test_a_part_s_mesh_given_is_what_its_exports_write_and_a_buffer_that_does_not_hold_together_is_refused(self):
        # A host that meshed a document's parts before (each part's shape bytes alone, on threads) gives them: the
        # exports are the bytes the document writes meshing them itself, and they are written from what was given.
        for format in ("xbf", "step"):
            with self.subTest(format=format), self.open(format=format) as doc:
                kinds = ("stl", "3mf", "glb")
                own = [doc.export(kind) for kind in kinds]
                count = len(json.loads(doc.structure())["prototypes"])
                meshes = []
                for index in range(count):
                    with cad._libcad.open_shape(doc.shape_bytes(index)) as part:
                        meshes.append((part.mesh(0), part.unmeshed(0).decode()))
                with self.open(format=format) as given:
                    for index, (mesh, unmeshed) in enumerate(meshes):
                        given.give_mesh(index, mesh, unmeshed)
                    self.assertEqual([given.export(kind) for kind in kinds], own)
                    self.assertEqual(given.mesh(0), meshes[0][0])
                with self.open(format=format) as other:
                    other.give_mesh(0, meshes[1][0])  # another part's mesh: what is written is what was given
                    self.assertNotEqual(other.export("stl"), own[0])
        with self.open() as doc:
            mesh = doc.mesh(0)
            header = list(struct.unpack_from("<20I", mesh))
            past = bytearray(mesh)
            struct.pack_into("<I", past, header[10], header[2])  # the first index: one past the nodes
            for refused, said in ((b"not a mesh", "not a mesh buffer"), (mesh[:header[11]], "cut short"),
                                  (bytes(past), "past its nodes")):
                with self.subTest(said=said), self.assertRaisesRegex(cad._libcad.Refused, said):
                    doc.give_mesh(0, refused)
            with self.assertRaisesRegex(cad._libcad.Refused, "ordinal"):
                doc.give_mesh(0, mesh, '{"face": "no"}')
            self.assertEqual(doc.mesh(0), mesh, "a refused mesh leaves the part's own")

    def shapes(self, model="fixture"):
        """Every part's shape bytes of a fixture: shapes to give, whatever key each is kept by."""
        with self.open(model) as doc:
            return [doc.shape_bytes(part) for part in range(len(json.loads(doc.structure())["prototypes"]))]

    def test_a_part_given_is_kept_by_its_key_until_no_list_names_it(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        cad._libcad.parts_keep([])
        shapes = self.shapes() + self.shapes("solid")
        keys = [cad._libcad.part_give(shape) for shape in shapes]
        for key in keys:
            self.assertRegex(key, "^[0-9a-f]{32}$")
        self.assertEqual(len(set(keys)), len(set(shapes)), "a key a geometry")
        self.assertEqual([cad._libcad.part_give(shape) for shape in shapes], keys, "given again, kept by the same key")
        other = "0123456789abcdef" * 2
        self.assertEqual(cad._libcad.parts_lacking(keys), [])
        self.assertEqual(cad._libcad.parts_lacking([other, keys[0], other[::-1]]), [other, other[::-1]])
        self.assertEqual(cad._libcad.parts_lacking([]), [])
        # Every part the list does not name is let go, and no other: a key named that was never given is no part.
        self.assertEqual(cad._libcad.parts_keep([keys[0], other]), len(set(keys)) - 1)
        self.assertEqual(cad._libcad.parts_lacking(keys), [key for key in keys if key != keys[0]])
        self.assertEqual(cad._libcad.parts_keep([keys[0]]), 0)
        self.assertEqual(cad._libcad.parts_keep([]), 1)
        self.assertEqual(cad._libcad.parts_lacking(keys), keys)
        self.assertEqual(cad._libcad.part_give(shapes[0]), keys[0], "given after it was let go: the same key")

    def test_what_is_no_part_or_no_key_is_refused_in_one_line_and_lets_nothing_go(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        key = cad._libcad.part_give(self.shapes("solid")[0])
        for data in (b"", b"no shape at all", self.files["solid", "xbf"]):
            with self.subTest(data=data[:16]), self.assertRaises(cad._libcad.Refused) as refused:
                cad._libcad.part_give(data)
            self.assertNotIn("\n", str(refused.exception))
        for keys in (["0123"], [key.upper()], [key[:-1] + "g"], [b"0" * 32], key):
            with self.subTest(keys=keys):
                with self.assertRaises(ValueError):
                    cad._libcad.parts_lacking(keys)
                with self.assertRaises(ValueError):
                    cad._libcad.parts_keep(keys)
        # The library's own refusal, of text the package would not hand it: said in one line, and nothing is let go.
        lib, size = cad._libcad._core(), ctypes.c_uint32()
        for text in (b"0123", key.upper().encode(), (key[:-1] + "g").encode()):
            with self.subTest(text=text):
                self.assertIsNone(lib.cad_parts_lacking(text, len(text), ctypes.byref(size)))
                self.assertEqual(lib.cad_last_error(), b"the keys are not 32 hexadecimal characters each, end to end")
                self.assertEqual(lib.cad_parts_keep(text, len(text)), 0)
        self.assertEqual(cad._libcad.parts_lacking([key]), [])

    def test_threads_giving_the_same_parts_at_once_keep_one_of_each(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        cad._libcad.parts_keep([])
        shapes = self.shapes() + self.shapes("solid")
        alone = [cad._libcad.part_give(shape) for shape in shapes]
        cad._libcad.parts_keep([])
        got, failed = {}, []

        def run(i):
            try:
                keys = [cad._libcad.part_give(shape) for shape in (shapes if i % 2 else shapes[::-1])]
                got[i] = (keys if i % 2 else keys[::-1], cad._libcad.parts_lacking(alone))
            except Exception as error:  # noqa: BLE001 - reported below
                failed.append(repr(error))

        threads = [threading.Thread(target=run, args=(i,)) for i in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(got, {i: (alone, []) for i in range(THREADS)})
        self.assertEqual(cad._libcad.parts_keep([]), len(set(alone)), "one part a key, however many gave it")

    def described(self, keys, datums=(), chains=None):
        """A description written by hand: each key a part, and an assembly placing each once, by ``chains`` (one a
        part: its datums and their powers) where given."""
        order = [{"part": key, "key": None, "name": f"part{at}", "color": None, "material": None, "declarations": None,
                  "faces": {"names": [], "colors": [], "materials": []}, "edges": [], "vertices": []}
                 for at, key in enumerate(keys)]
        order.append({"assembly": "top", "components": [
            {"of": at, "at": chains[at] if chains else [], "name": f"placed{at}", "color": None}
            for at in range(len(keys))]})
        return {"description": 1, "stem": "", "writer": "cadgen.engine xbf/9 (cadgen 0.0.0)", "closure": None,
                "animations": None, "parameters": None, "materials": [], "datums": [list(datum) for datum in datums],
                "order": order, "root": len(keys), "mechanism": None}

    def test_a_document_opens_from_a_description_and_the_parts_given(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        shapes = self.shapes()
        keys = [cad._libcad.part_give(shape) for shape in shapes]
        # Numbers no short decimal says, a translation each: what the description says is what places the part.
        moves = [(0.1 + at, 1 / 3, -2e-7 * math.pi) for at in range(len(keys))]
        datums = [(1.0, 0.0, 0.0, x, 0.0, 1.0, 0.0, y, 0.0, 0.0, 1.0, z) for x, y, z in moves]
        description = self.described(keys, datums, [[[at, 1]] for at in range(len(keys))])
        with cad._libcad.open_parts(description) as doc:
            structure = json.loads(doc.structure())
            self.assertEqual((structure["name"], [p["name"] for p in structure["prototypes"]]),
                             ("top", [f"part{at}" for at in range(len(keys))]))
            self.assertEqual([p["key"] for p in structure["prototypes"]], keys)
            for at, key in enumerate(keys):
                self.assertEqual(hashlib.blake2b(doc.shape_bytes(at), digest_size=16).hexdigest(), key,
                                 "a part's key is the digest of the shape bytes its document answers")
            self.assertEqual([tuple(instance["matrix"][12:15]) for instance in structure["instances"]], moves)
            everything = answers(doc)
            with self.assertRaisesRegex(cad._libcad.Refused, "not written again"):
                doc.xbf()
        # The same parts placed twice over and back: a datum to a power, and its inverse.
        again = self.described(keys, datums, [[[at, 2], [at, -1]] for at in range(len(keys))])
        with cad._libcad.open_parts(json.dumps(again)) as doc:
            self.assertEqual([tuple(i["matrix"][12:15]) for i in json.loads(doc.structure())["instances"]],
                             [(2 * x - x, 2 * y - y, 2 * z - z) for x, y, z in moves])
        # From threads at once, each a document of its own over the same parts: what one thread was answered.
        got, failed = {}, []

        def run(i):
            try:
                with cad._libcad.open_parts(description) as doc:
                    got[i] = answers(doc)
            except Exception as error:  # noqa: BLE001 - reported below
                failed.append(repr(error))

        threads = [threading.Thread(target=run, args=(i,)) for i in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(got, {i: everything for i in range(THREADS)})

    def test_a_description_that_does_not_read_is_refused_in_one_line(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        cad._libcad.parts_keep([])
        key = cad._libcad.part_give(self.shapes("solid")[0])
        good = self.described([key])
        other = "0123456789abcdef" * 2

        def changed(**fields):
            return {**good, **fields}

        cases = {
            "is no JSON": b"no description at all",
            "is no JSON object": "[1]",
            "is of another version": changed(description=2),
            "names no writer record": changed(writer=None),
            "holds a datum that is not twelve numbers": changed(datums=[[1.0] * 11]),
            "names a root it does not hold": changed(root=7),
            "places a prototype before it holds it": changed(order=[good["order"][1], good["order"][0]]),
            "places by a datum it does not hold": changed(order=[good["order"][0], {"assembly": "top", "components": [
                {"of": 0, "at": [[0, 1]], "name": "placed", "color": None}]}]),
            "holds a colour that is not four numbers": changed(order=[{**good["order"][0], "color": [1, 0, 0]},
                                                                      good["order"][1]]),
            "the description's mechanism names no \"links\"": changed(mechanism={"name": "moving"}),
            "the description's mechanism names a ground link it does not hold": changed(mechanism={
                "name": "moving", "ground": 3, "links": [{"name": "base", "members": [[0]]}], "pairs": [],
                "as_built": [], "configurations": [], "motions": [], "couplings": []}),
            "holds a mechanism of an occurrence it does not place": changed(mechanism={
                "name": "moving", "ground": 0, "links": [{"name": "base", "members": [[5]]}], "pairs": [],
                "as_built": [], "configurations": [], "motions": [], "couplings": []}),
            f"names 1 part not given: {other}$": changed(order=[{**good["order"][0], "part": other}, good["order"][1]]),
        }
        for said, description in cases.items():
            with self.subTest(said=said), self.assertRaisesRegex(cad._libcad.Refused, said) as refused:
                cad._libcad.open_parts(description)
            self.assertNotIn("\n", str(refused.exception))
        with cad._libcad.open_parts(good) as doc:  # a refusal leaves the parts as they were
            self.assertTrue(doc.mesh(0))

    def nested(self, key, levels, each=1):
        """A description of one part under ``levels`` assemblies, each placing the one before it ``each`` times."""
        good = self.described([key])
        order = [good["order"][0]] + [{"assembly": f"level{at}", "components": [
            {"of": at, "at": [], "name": f"placed{n}", "color": None} for n in range(each)]} for at in range(levels)]
        return {**good, "order": order, "root": levels}

    def test_a_description_past_the_walk_s_bounds_is_refused_before_its_document_is_made(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        key = cad._libcad.part_give(self.shapes("solid")[0])
        # As deep as a document is walked (document.MAX_ASSEMBLY_DEPTH) opens; a level more, or a hundred thousand,
        # is refused in the walk's words, where the kernel's own update of each assembly's shape would nest as deep.
        with cad._libcad.open_parts(self.nested(key, 64)) as doc:
            self.assertEqual(len(json.loads(doc.structure())["instances"]), 1)
        for levels in (65, 100_000):
            with self.subTest(levels=levels), self.assertRaisesRegex(cad._libcad.Refused, "^the assembly is too deep$"):
                cad._libcad.open_parts(self.nested(key, levels))
        # Twenty levels of two each name a million occurrences in a few kilobytes (document.MAX_OCCURRENCES).
        with cad._libcad.open_parts(self.nested(key, 16, each=2)) as doc:
            self.assertEqual(len(json.loads(doc.structure())["instances"]), 2 ** 16)
        with self.assertRaisesRegex(cad._libcad.Refused, "^the assembly names too many occurrences$"):
            cad._libcad.open_parts(self.nested(key, 20, each=2))

    def test_the_parts_a_description_lacks_are_found_in_time_that_grows_with_their_number(self):
        def refused(keys):
            good = self.described(keys)
            text = json.dumps({**good, "order": good["order"][:-1] + [{"assembly": "top", "components": []}]}).encode()
            best = math.inf
            for _ in range(3):
                started = time.perf_counter()
                with self.assertRaisesRegex(cad._libcad.Refused, f"names {len(set(keys))} parts? not given"):
                    cad._libcad.open_parts(text)
                best = min(best, time.perf_counter() - started)
            return best

        # 40000 parts lacking, or one part named 40000 times: a description of the same size, read the same way, and
        # refused in about the same time. A search of the keys found so far for each would take tens of times as long.
        # Descriptions of different sizes are no measure of it: a platform's allocator alone can take three times the
        # time per part at 80000 parts that it takes at 20000, where the reader's own work per part is the same.
        count = 40_000
        lacking, once = refused([f"{at:032x}" for at in range(count)]), refused([f"{count:032x}"] * count)
        self.assertLess(lacking, 3 * once,
                        f"{lacking:.3f} s for {count} parts lacking, {once:.3f} s for one named {count} times")

    def located(self, shape, rows):
        """A part's shape bytes with one more location in their table, ``rows``, which their root is placed by."""
        found = re.search(rb"Locations (\d+)\n", shape)
        count, end = int(found.group(1)), shape.index(b"Curve2ds ", found.end())
        self.assertEqual(shape[-4:], struct.pack("<i", 0), "the root of a part's bytes is at the identity")
        return (shape[:found.start()] + b"Locations %d\n" % (count + 1) + shape[found.end():end] + b"\x01" +
                struct.pack("<12d", *rows) + shape[end:-4] + struct.pack("<i", count + 1))

    def test_a_part_given_with_its_root_placed_is_the_part_at_the_identity(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        cad._libcad.parts_keep([])
        shape = self.shapes("solid")[0]
        key = cad._libcad.part_give(shape)
        with cad._libcad.open_parts(self.described([key])) as doc:
            alone = answers(doc)
        cad._libcad.parts_keep([])
        # The same part, its root moved 100 mm and turned a quarter: its bytes and its key are the part's at the
        # identity, and so is the part a document places by its components alone.
        moved = self.located(shape, (0.0, -1.0, 0.0, 100.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0))
        self.assertEqual(cad._libcad.part_give(moved), key)
        with cad._libcad.open_parts(self.described([key])) as doc:
            self.assertEqual(json.loads(doc.structure())["instances"][0]["matrix"],
                             [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0])
            self.assertEqual(answers(doc), alone)

    def test_the_shapes_made_again_for_one_key_named_often_are_kept_within_a_bound_and_none_of_a_refused_open(self):
        try:
            libc = ctypes.CDLL(None)
            libc.mallinfo2.restype = type("mallinfo2", (ctypes.Structure,), {"_fields_": [
                (name, ctypes.c_size_t) for name in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks",
                                                     "fsmblks", "uordblks", "fordblks", "keepcost")]})
        except (OSError, AttributeError, TypeError):
            self.skipTest("the bytes this process holds allocated are read from glibc (mallinfo2), which is not here")

        def held():
            gc.collect()
            found = libc.mallinfo2()
            return found.uordblks + found.hblkhd

        def named(times, **changes):
            good = self.described([key] * times)
            return json.dumps({**good, **changes}).encode()

        self.addCleanup(cad._libcad.parts_keep, [])
        cad._libcad.parts_keep([])
        key = cad._libcad.part_give(self.shapes("solid")[0])
        once, thrice, often, unread = named(1), named(3), named(60), named(60, root=999)
        cad._libcad.open_parts(once).close()
        before = held()
        cad._libcad.open_parts(thrice).close()
        copy = (held() - before) / 2  # two shapes made again, kept for the next document
        self.assertGreater(copy, 4096)
        before = held()
        with self.assertRaisesRegex(cad._libcad.Refused, "names a root it does not hold"):
            cad._libcad.open_parts(unread)
        self.assertLess(held() - before, copy, "a refused open keeps none of the 57 shapes it made again")
        cad._libcad.open_parts(often).close()
        self.assertLess(held() - before, 7 * copy, "eight are kept of the 59 a document made, two of them already")

    def test_a_document_opens_while_a_part_it_names_twice_is_meshed(self):
        self.needs_cad()
        import io

        from nanocct.BinTools import BinTools, BinTools_FormatVersion_VERSION_4
        from nanocct.BRep import BRep_Builder
        from nanocct.BRepPrimAPI import BRepPrimAPI_MakeTorus
        from nanocct.gp import gp_Ax2, gp_Dir, gp_Pnt
        from nanocct.TopoDS import TopoDS_Compound

        # A part that takes seconds to mesh: fifteen hundred tori.
        compound, builder, written = TopoDS_Compound(), BRep_Builder(), io.BytesIO()
        builder.MakeCompound(compound)
        for at in range(1500):
            builder.Add(compound, BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(30.0 * at, 0, 0), gp_Dir(0, 0, 1)), 10.0, 3.0).Shape())
        BinTools.Write_s(compound, written, False, False, BinTools_FormatVersion_VERSION_4)
        self.addCleanup(cad._libcad.parts_keep, [])
        key = cad._libcad.part_give(written.getvalue())
        with cad._libcad.open_parts(self.described([key])) as doc:
            meshing = threading.Thread(target=doc.mesh, args=(0,))
            meshing.start()
            time.sleep(0.1)  # the mesh is under way, in the part's geometry
            # A second part of the geometry is its shape made again, which waits for no call that is in the geometry:
            # the document opens, and the mesh is still being made.
            with cad._libcad.open_parts(self.described([key, key])) as twice:
                still = meshing.is_alive()
                self.assertEqual(len(json.loads(twice.structure())["prototypes"]), 2)
            meshing.join()
        self.assertTrue(still, "the open returned before the mesh it would have waited for")

    def reread(self, shape: bytes, times: int) -> list[bytes]:
        """``shape`` after each of ``times`` more reads by the kernel: given as a part read once, and written again
        as its document answers it."""
        self.addCleanup(cad._libcad.parts_keep, [])
        found = []
        for _ in range(times):
            with cad._libcad.open_parts(self.described([cad._libcad.part_give(shape)])) as doc:
                shape = doc.shape_bytes(0)
            found.append(shape)
        return found

    def canonical_description(self, keys, datums=(), chains=None):
        return {**self.described(keys, datums, chains), "writer": "cadgen.engine xbf/10 (cadgen 0.0.0)"}

    def test_a_part_s_canonical_key_holds_whatever_read_its_bytes_and_however_often(self):
        self.addCleanup(cad._libcad.parts_keep, [], canonical=True)
        cad._libcad.parts_keep([], canonical=True)
        for shape in self.shapes() + self.shapes("solid") + self.turned():
            with self.subTest(shape=hashlib.blake2b(shape, digest_size=4).hexdigest()):
                key = cad._libcad.part_give(shape, canonical=True)
                self.assertRegex(key, "^[0-9a-f]{32}$")
                with cad._libcad.open_parts(self.canonical_description([key])) as doc:
                    held = doc.shape_bytes(0)
                    self.assertEqual(json.loads(doc.structure())["prototypes"][0]["key"], key)
                # The part's bytes: the canonical form of themselves, which the key is the digest of.
                self.assertEqual(hashlib.blake2b(held, digest_size=16).hexdigest(), key)
                self.assertEqual(cad._libcad.canonical(held), held)
                # Those bytes read ten times more by the kernel, whatever each read moves of their last bits: the
                # same part. (The rule holds for bytes the library made canonical; bytes it never kept hold a number
                # within a read's reach of a grid edge at a chance of about one in ten thousand, and are not held
                # to more here.)
                reads = self.reread(held, 10)
                for read in (held, *reads):
                    self.assertEqual(cad._libcad.part_give(read, canonical=True), key)
                # And from nothing kept: the key is the bytes', not what the library held.
                self.assertEqual(cad._libcad.parts_keep([], canonical=True), 1)
                self.assertEqual(cad._libcad.part_give(reads[-1], canonical=True), key)
                cad._libcad.parts_keep([], canonical=True)

    def turned(self) -> list[bytes]:
        """Parts the kernel wrote with turned solids and placements in them (the canonical form's vectors hold
        three): bytes a read makes again, last bits apart."""
        said = json.loads((Path(__file__).parent / "fixtures" / "canonical.json").read_text(encoding="utf-8"))
        found = [bytes.fromhex(vector["bytes"]) for vector in said["vectors"]
                 if vector["name"].startswith("a part the kernel wrote")]
        self.assertEqual(len(found), 3)
        return found

    def test_the_parts_of_each_rule_are_kept_apart(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        self.addCleanup(cad._libcad.parts_keep, [], canonical=True)
        cad._libcad.parts_keep([])
        cad._libcad.parts_keep([], canonical=True)
        shapes = self.shapes()
        once = [cad._libcad.part_give(shape) for shape in shapes]
        self.assertEqual(cad._libcad.parts_lacking(once, canonical=True), once, "given under one rule, not the other")
        canonical = [cad._libcad.part_give(shape, canonical=True) for shape in shapes]
        self.assertEqual(cad._libcad.parts_lacking(canonical, canonical=True), [])
        # A description's parts are those of the rule its writer record says.
        with self.assertRaisesRegex(cad._libcad.Refused, "^the description names 1 part not given: "):
            cad._libcad.open_parts(self.canonical_description(["0123456789abcdef" * 2]))
        for keys, described in ((once, self.described), (canonical, self.canonical_description)):
            with cad._libcad.open_parts(described(keys)) as doc:
                self.assertEqual([part["key"] for part in json.loads(doc.structure())["prototypes"]], keys)
        # Each rule's parts are let go by its own list.
        self.assertEqual(cad._libcad.parts_keep([], canonical=True), len(set(canonical)))
        self.assertEqual(cad._libcad.parts_lacking(once), [])
        self.assertEqual(cad._libcad.parts_keep([]), len(set(once)))
        lib, size = cad._libcad._core(), ctypes.c_uint32()
        self.assertIsNone(lib.cad_parts_lacking_canonical(b"0123", 4, ctypes.byref(size)))
        self.assertEqual(lib.cad_last_error(), b"the keys are not 32 hexadecimal characters each, end to end")
        for data in (b"", b"no shape at all", self.files["solid", "xbf"]):
            with self.subTest(data=data[:16]), self.assertRaises(cad._libcad.Refused) as refused:
                cad._libcad.part_give(data, canonical=True)
            self.assertNotIn("\n", str(refused.exception))

    def test_a_canonical_document_places_by_the_canonical_placement_of_each_datum(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        self.addCleanup(cad._libcad.parts_keep, [], canonical=True)
        shape = self.shapes()[0]
        once, canonical = cad._libcad.part_give(shape), cad._libcad.part_give(shape, canonical=True)
        # A rotation a reader makes again, and the same a last bit off in each number: two files' reads of one datum.
        c, s = math.cos(0.7), math.sin(0.7)
        datum = (c, -s, 0.0, 1.5, s, c, 0.0, -2.0, 0.0, 0.0, 1.0, 0.25)
        off = tuple(math.nextafter(v, 2.0) if abs(v) not in (0.0, 1.0) and at % 4 != 3 else v for at, v in enumerate(datum))
        self.assertNotEqual(datum, off)

        def placed(described, key, numbers):
            with cad._libcad.open_parts(described([key], [numbers], [[[0, 1]]])) as doc:
                return json.loads(doc.structure())["instances"][0]["matrix"]

        self.assertNotEqual(placed(self.described, once, datum), placed(self.described, once, off))
        matrix = placed(self.canonical_description, canonical, datum)
        self.assertEqual(matrix, placed(self.canonical_description, canonical, off))
        self.assertEqual(matrix[12:15], [1.5, -2.0, 0.25], "a placement's move stays as it is")
        for got, want in zip(matrix[:11], (c, s, 0.0, 0.0, -s, c, 0.0, 0.0, 0.0, 0.0, 1.0)):
            self.assertAlmostEqual(got, want, delta=1e-11)
        # A frame of 0 and 1 and -1 is its own canonical placement.
        quarter = (0.0, -1.0, 0.0, 3.0, 1.0, 0.0, 0.0, 4.0, 0.0, 0.0, 1.0, 5.0)
        self.assertEqual(placed(self.canonical_description, canonical, quarter), placed(self.described, once, quarter))

    def test_a_file_of_the_canonical_format_reads_by_the_canonical_rule(self):
        self.needs_cad()
        self.addCleanup(cad._libcad.parts_keep, [], canonical=True)
        for model in MODELS:
            with self.subTest(model=model):
                data = self.files[model, "xbf"]
                with self.open(model) as doc:
                    read = json.loads(doc.structure())
                # The same document as the kernel saves it, in the canonical format, claiming the keys of its own file:
                # each part's canonical key as that file holds its shape, put in place of its claim, letter for letter.
                canonical = resaved(data, "cadgen.engine xbf/10 (cadgen 0.0.0)")
                with cad._libcad.open(canonical, stem=model) as doc:
                    forms = [doc.shape_bytes(at) for at in range(len(read["prototypes"]))]
                keys = {part["key"]: hashlib.blake2b(form, digest_size=16).hexdigest()
                        for part, form in zip(read["prototypes"], forms)}
                for claim, key in keys.items():
                    self.assertTrue(claim.encode() in canonical)
                    canonical = canonical.replace(claim.encode(), key.encode())
                with cad._libcad.open(canonical, stem=model) as doc:
                    structure = json.loads(doc.structure())
                    self.assertEqual([part["key"] for part in structure["prototypes"]],
                                     [keys[part["key"]] for part in read["prototypes"]], "every claimed key is the part's")
                    for at, part in enumerate(structure["prototypes"]):
                        held = doc.shape_bytes(at)
                        self.assertEqual(hashlib.blake2b(held, digest_size=16).hexdigest(), part["key"])
                        with cad._libcad.open_shape(held) as alone:
                            self.assertEqual(alone.mesh(0), doc.mesh(at))
                            self.assertEqual(alone.measure(0), doc.measure(at))
                    everything = answers(doc)
                # Its parts saved by the library, the file read and saved once more by the kernel: the same document,
                # to the last byte of every answer, its STEP among them, where the file's own rule would move the keys
                # of its turned parts. (A file the library saved holds each part as its canonical bytes read; one the
                # kernel saved of a maker's bytes does not, and is not held to more than its claims.)
                for part, form in zip(read["prototypes"], forms):
                    self.assertEqual(cad._libcad.part_give(form, canonical=True), keys[part["key"]])
                with cad._libcad.open_parts(self.canonical_description(sorted(set(keys.values())))) as made:
                    saved = made.xbf()
                with cad._libcad.open(saved, stem=model) as doc:
                    settled = answers(doc)
                with cad._libcad.open(resaved(saved), stem=model) as doc:
                    self.assertEqual(answers(doc), settled)
                # The claims of this rule in the format of the other are no part's key: each is refused its claim.
                with cad._libcad.open(resaved(data, "cadgen.engine xbf/9 (cadgen 0.0.0)"), stem=model) as doc:
                    refused = [part["key"] for part in json.loads(doc.structure())["prototypes"]]
                    self.assertFalse(set(refused) & (set(keys) | set(keys.values())))

    def test_a_canonical_document_of_parts_is_saved_as_an_xbf_that_reads_back_as_it(self):
        self.addCleanup(cad._libcad.parts_keep, [])
        self.addCleanup(cad._libcad.parts_keep, [], canonical=True)
        cad._libcad.parts_keep([], canonical=True)
        shapes = self.shapes() + self.turned()
        keys = [cad._libcad.part_give(shape, canonical=True) for shape in shapes]
        # Placed by a rotation, by a move no short decimal says, and by chains of the two, one to a power.
        c, s = math.cos(0.7), math.sin(0.7)
        datums = [(c, -s, 0.0, 1.5, s, c, 0.0, -2.0, 0.0, 0.0, 1.0, 0.25),
                  (1.0, 0.0, 0.0, 0.1, 0.0, 1.0, 0.0, 1 / 3, 0.0, 0.0, 1.0, -2e-7 * math.pi)]
        chains = [[[[0, 1]], [[1, 1]], [[0, 2], [1, -1]], [[1, 1], [0, 1], [1, 1]], []][at % 5] for at in range(len(keys))]
        description = self.canonical_description(keys, datums, chains)
        for entry, key in zip(description["order"], keys):
            entry["key"] = key
        with cad._libcad.open_parts(description) as doc:
            saved = doc.xbf()
            everything = answers(doc)
            self.assertEqual(doc.xbf(), saved, "the same bytes, whatever was asked of the document before")
            self.assertEqual(doc.xbf("9.9.9"), saved, "its writer record is the description's, whatever release is said")
        self.assertIn(b"cadgen.engine xbf/10 (cadgen 0.0.0)", saved)
        with cad._libcad.open(saved) as doc:
            self.assertEqual([part["key"] for part in json.loads(doc.structure())["prototypes"]], keys,
                             "every key the file claims is the key of its part")
            self.assertEqual(answers(doc), everything)
            held = [doc.shape_bytes(at) for at in range(len(keys))]
            with self.assertRaisesRegex(cad._libcad.Refused, r"^the document is an \.xbf already"):
                doc.xbf()
        # The file is the description's and the parts': written again from the parts the file gives back, by a library
        # that kept none of them, it is the same bytes.
        self.assertEqual(cad._libcad.parts_keep([], canonical=True), len(set(keys)))
        self.assertEqual([cad._libcad.part_give(shape, canonical=True) for shape in held], keys)
        with cad._libcad.open_parts(description) as doc:
            self.assertEqual(doc.xbf(), saved)
        # A document of parts of the other rule is not written, as the file it answers for is not.
        once = [cad._libcad.part_give(shape) for shape in shapes]
        with cad._libcad.open_parts(self.described(once, datums, chains)) as doc:
            with self.assertRaisesRegex(cad._libcad.Refused, r"^the document is an \.xbf already: .* not written again$"):
                doc.xbf()

    def test_a_stem_is_given_and_a_named_root_keeps_its_name(self):
        for format in ("xbf", "step"):
            with self.subTest(format=format), cad._libcad.open(self.files["solid", format], format, stem="pièce") as doc:
                self.assertEqual(json.loads(doc.structure())["name"], "bracket")

    def needs_cad(self) -> None:
        """Skips where the package is tested alone, on the fixtures it was given: no cad is installed beside it."""
        if os.environ.get("CAD_OCCT_FIXTURES"):
            self.skipTest("the fixtures were given: no cad here writes an .xbf of a STEP")

    def cad_xbf(self, step: Path) -> bytes:
        """The .xbf `cad export STEP OUT.xbf` writes of ``step``, by this checkout's cad."""
        self.needs_cad()
        out = step.with_name(f"{step.stem}-cad.xbf")
        type(self).cad("export", str(step), str(out))
        return out.read_bytes()

    def test_a_step_s_xbf_is_the_bytes_cad_export_writes(self):
        self.needs_cad()
        from cad._engine.previous import version

        for model in MODELS:
            with self.subTest(model=model), self.open(model, "step") as doc:
                self.assertEqual(doc.xbf(version()), self.cad_xbf(self.work / f"{model}.step"))

    def test_a_foreign_step_s_xbf_reads_back_as_cad_export_s_does(self):
        """A STEP cad did not write, of nested assemblies placed by rotations, named and coloured, and of two roots: its
        .xbf is cad's in meaning. Its placements are the file's own, where cad's Python works each out again from its
        parent's inverse: they differ from its in the last bits only."""
        self.needs_cad()
        from cad._engine import document
        from cad._engine.previous import version

        for roots in (1, 2):
            step = self.work / f"foreign-{roots}.step"
            foreign_step(step, roots)
            written = self.cad_xbf(step)
            with self.subTest(roots=roots), cad._libcad.open(step.read_bytes(), "step", stem=step.stem) as doc:
                made = doc.xbf(version())
                read = json.loads(doc.structure())
            (self.work / "core.xbf").write_bytes(made)
            (self.work / "cad.xbf").write_bytes(written)
            core, ours = (document.Loaded(self.work / name).structure() for name in ("core.xbf", "cad.xbf"))
            for structure in (core, ours):
                for held in ("path", "version"):
                    structure.pop(held, None)
            core_matrices, cad_matrices = ([instance.pop("matrix") for instance in each["instances"]] for each in (core, ours))
            self.assertEqual(core, ours)
            self.assertEqual(len(core_matrices), len(cad_matrices))
            for mine, theirs in zip(core_matrices, cad_matrices):
                self.assertLess(max(abs(a - b) for a, b in zip(mine, theirs)), 1e-12)
            with cad._libcad.open(made, "xbf", stem=step.stem) as again:
                self.assertEqual([p["name"] for p in json.loads(again.structure())["prototypes"]],
                                 [p["name"] for p in read["prototypes"]])

    def test_an_xbf_is_its_own_file_and_a_release_is_one(self):
        with self.open("solid", "xbf") as doc, self.assertRaisesRegex(cad._libcad.Refused, r"^the document is an \.xbf already"):
            doc.xbf()
        with self.open("solid", "step") as doc:
            with self.assertRaisesRegex(cad._libcad.Refused, "is not a release"):
                doc.xbf("0.12 beta")
            self.assertIn(b"cadgen.engine xbf/10 (cadgen 0+unknown)", doc.xbf())

    def test_what_the_core_refuses_is_refused_in_one_line(self):
        xbf = self.files["fixture", "xbf"]
        cases = {
            "cut short": lambda: cad._libcad.open(xbf[: len(xbf) // 2]),
            "another file": lambda: cad._libcad.open(b"no document at all"),
            # A STEP the reader refuses, said why: cut short, no STEP at all, or damaged within.
            "^cannot read the STEP: it is cut short: no END-ISO-10303-21 ends it$": lambda: cad._libcad.open(
                b"ISO-10303-21;\nHEADER;\n", format="step"),
            "^cannot read the STEP: it has no ISO-10303-21 header, so it is no STEP$": lambda: cad._libcad.open(
                b"hello", format="step"),
            "^cannot read the STEP: the STEP reader refused it: it is damaged within$": lambda: cad._libcad.open(
                b"ISO-10303-21;\nHEADER;\nFOO\nEND-ISO-10303-21;\n", format="step"),
            # A document cad wrote in another format, as cad 0.8.0 saved it.
            "it was written in xbf/8 by cadgen 0.8.0, and this cad reads xbf/10 alone: ": lambda: cad._libcad.open(
                (REPO / "tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf").read_bytes()),
        }
        for said, call in cases.items():
            with self.subTest(said=said), self.assertRaisesRegex(cad._libcad.Refused, said) as refused:
                call()
            self.assertNotIn("\n", str(refused.exception))
        # The same file, its writer record's release made a terminal's escapes, a line's ends or words (bytes of the
        # same length, so the record's size is as written): said to be unreadable, never quoted.
        earlier = (REPO / "tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf").read_bytes()
        for release in (b"\x1b[31m", b"\n\n\n\n\n", b"a b c"):
            with self.subTest(release=release), self.assertRaises(cad._libcad.Refused) as refused:
                cad._libcad.open(earlier.replace(b"(cadgen 0.8.0)", b"(cadgen " + release + b")"))
            # Up to the remedy's command, which the engine's refusal names and its own test holds.
            self.assertRegex(str(refused.exception), "^cannot read the xbf: it was written in xbf/8 by an unnamed release "
                             r"\(an unreadable writer record\), and this cad reads xbf/10 alone: run its model's script "
                             r"again to write it in xbf/10, or convert the file with cad 0\.11 \([^\x00-\x1f]+\)$")
        with self.open() as doc:
            with self.assertRaisesRegex(cad._libcad.Refused, "has no part 9"):
                doc.mesh(9)
            with self.assertRaises(cad._libcad.Refused):
                doc.fact(0, "face", 100000)
            with self.assertRaises(ValueError):
                doc.fact(0, "solid", 1)
            with self.assertRaises(ValueError):
                doc.export("dxf")
            self.assertTrue(doc.structure())  # a refusal leaves the document as it was
        with self.assertRaisesRegex(cad._libcad.Refused, "closed"):
            doc.structure()
        with self.assertRaises(ValueError):
            cad._libcad.open(xbf, format="iges")

    def test_a_refusal_s_line_outlives_a_collection_and_the_calls_after_it(self):
        # The error a caller reads belongs to the call that failed: a collection that closes a document (Python's
        # finalizer, cad_close, on this very thread), or a call that succeeds, between the failure and cad_last_error
        # leaves it as it was.
        lib = cad._libcad._core()
        lost = self.open()
        cycle = [lost]
        cycle.append(cycle)  # freed by a collection alone, so its finalizer runs inside gc.collect()
        del lost
        with self.open() as kept:
            handle = lib.cad_open_xbf(b"no document at all", 18, None, 0)
            self.assertEqual(handle, 0)
            said = lib.cad_last_error()
            del cycle
            self.assertGreater(gc.collect(), 0)
            kept.structure()
            self.assertEqual(lib.cad_last_error(), said)
        self.assertEqual(lib.cad_last_error(), said)
        self.assertIn(b"another file", said)
        # And the package's own refusal says it: read with the call, whatever runs before it is raised.
        with self.assertRaisesRegex(cad._libcad.Refused, "another file"):
            cad._libcad.open(b"no document at all")

    def test_a_damaged_file_the_core_refuses_is_refused_not_crashed(self):
        # What the core refuses before OCCT reads a byte (refuse_unwhole): an .xbf cut short anywhere in its document,
        # or not one. A file damaged inside its data is OCCT's to read, and can end the process natively (README.md,
        # "Damaged files"). A build's file ends with its seal (``previous.sealed``), past the document: one cut there
        # holds its document whole, which the core reads, and is no sealed document to the engine, which builds again.
        from cad._engine import previous

        for model in MODELS:
            xbf = self.files[model, "xbf"]
            whole = len(xbf) - previous.SEALED if previous.unsealed(xbf) is None else len(xbf)
            for size in (3, 11, 20, 27, 100, whole // 3, whole // 2, whole - 1):
                with self.subTest(model=model, size=size), self.assertRaisesRegex(cad._libcad.Refused, "cut short"):
                    cad._libcad.open(xbf[:size])
            if whole < len(xbf):
                with self.subTest(model=model, seal="cut"), cad._libcad.open(xbf[:-1]) as doc:
                    self.assertTrue(doc.structure())
                    self.assertIsNotNone(previous.unsealed(xbf[:-1]))
            damaged = bytearray(xbf)
            damaged[0] ^= 0xFF
            with self.assertRaisesRegex(cad._libcad.Refused, "another file"):
                cad._libcad.open(bytes(damaged))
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

    def test_reads_answer_the_same_under_a_decimal_comma_locale(self):
        # A host process may set a locale whose decimal point is a comma (setlocale's LC_NUMERIC moves strtod's and
        # printf's): every document and drawing answers what it answers in the C locale, byte for byte (the core's
        # numbers are the C locale's, src/base/numbers.hpp). In a process of its own, since the locale is the process's.
        # Skipped where no such locale can be set: none installed, and none made (Linux's localedef, into a folder of
        # its own, LOCPATH naming it).
        folder = self.work / "locale"
        folder.mkdir(exist_ok=True)
        names = []
        for (model, format), data in self.files.items():
            (folder / f"{model}.{format}").write_bytes(data)
            names.append(f"{model}.{format}")
        (folder / "drawing.dxf").write_bytes(dxf(entities=[line("1", (0.125, 0), (1.5, 2.75)), [
            (0, "TEXT"), (5, "2"), (8, "0"), (10, 0.5), (20, 0.25), (30, 0), (40, 2.5), (1, "1,5 or 1.5"), (50, 12.5)]]))
        names.append("drawing.dxf")
        child = textwrap.dedent("""
            import faulthandler, hashlib, json, locale, sys
            from pathlib import Path
            faulthandler.enable()  # a crash, and a call that never returns, say where they were
            faulthandler.dump_traceback_later(120, exit=True)
            import cad._libcad
            sys.path.insert(0, sys.argv[1])
            from test_libcad import answers

            def everything():
                found = {}
                for name in sys.argv[4:]:
                    data, format = (Path(sys.argv[2]) / name).read_bytes(), name.rsplit(".", 1)[1]
                    with cad._libcad.open(data, format=format, stem=name.split(".")[0]) as doc:
                        found[name] = hashlib.sha256(b"".join([doc.drawing()] if format == "dxf" else answers(doc))).hexdigest()
                return found

            before = everything()
            try:
                chosen = locale.setlocale(locale.LC_ALL, sys.argv[3])
            except locale.Error:
                print(json.dumps({"locale": None}))
                raise SystemExit
            point = locale.localeconv()["decimal_point"]
            print(json.dumps({"locale": chosen, "point": point, "before": before, "after": everything()}), flush=True)
            # Past here faulthandler no longer watches: a child that ends no further hangs in its exit.
            print("the child's reads are done; it exits", file=sys.stderr, flush=True)
        """)
        candidates = ["de_DE.UTF-8", "de_DE.utf8", "fr_FR.UTF-8", "de_DE", "de-DE", "German_Germany.1252"]
        env = dict(os.environ)
        made = self.work / "locales"
        if sys.platform.startswith("linux") and shutil.which("localedef"):
            made.mkdir(exist_ok=True)
            subprocess.run(["localedef", "-i", "de_DE", "-f", "UTF-8", str(made / "de_DE.UTF-8")], capture_output=True)
            if (made / "de_DE.UTF-8").is_dir():
                env["LOCPATH"] = str(made)
                candidates.insert(0, "de_DE.UTF-8")
        for name in candidates:
            try:
                run = subprocess.run([sys.executable, "-c", child, str(Path(__file__).parent), str(folder), name,
                                      *names], capture_output=True, text=True, env=env, timeout=300)
            except subprocess.TimeoutExpired as error:  # what it said before it was ended: how far it got
                said = [_text(error.stdout), _text(error.stderr)]
                self.fail(f"{name}: the child did not end in 300 s; it said:\n{said[0]}{said[1]}")
            self.assertEqual(run.returncode, 0, f"{name}: {run.stdout}{run.stderr}")
            found = json.loads(run.stdout.strip().splitlines()[-1])
            if found["locale"] and found["point"] == ",":
                break
        else:
            self.skipTest(f"no decimal-comma locale can be set here (tried {', '.join(candidates)})")
        self.assertEqual(found["after"], found["before"], found["locale"])

    def test_a_zip_holds_its_texts_as_written_and_refuses_no_entry(self):
        import io
        import zipfile

        texts = [("[Content_Types].xml", "<Types/>"), ("3D/3dmodel.model", "<model>é" + "<v/>" * 500 + "</model>")]
        packed = cad._libcad.zip(texts)
        with zipfile.ZipFile(io.BytesIO(packed)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual([(entry.filename, entry.date_time, entry.compress_type) for entry in archive.infolist()],
                             [(name, (1980, 1, 1, 0, 0, 0), zipfile.ZIP_DEFLATED) for name, _text in texts])
            self.assertEqual([archive.read(name).decode("utf-8") for name, _text in texts], [text for _name, text in texts])
        self.assertEqual(cad._libcad.zip(texts), packed)
        with self.assertRaisesRegex(cad._libcad.Refused, "1 to 65535 entries"):
            cad._libcad.zip([])

    def test_a_document_and_a_drawing_each_refuse_what_the_other_answers(self):
        with self.open() as doc, self.assertRaisesRegex(cad._libcad.Refused, "not a drawing"):
            doc.drawing()
        with cad._libcad.open(dxf(entities=[line("1", (0, 0), (1, 0))]), format="dxf") as drawing:
            for call in (drawing.structure, lambda: drawing.mesh(0), lambda: drawing.export("stl")):
                with self.assertRaisesRegex(cad._libcad.Refused, "DXF drawing .* answers cad_drawing alone"):
                    call()

    def test_threads_on_one_document_take_turns(self):
        with self.open() as doc:
            alone = answers(doc)
            results, threads = [], [threading.Thread(target=lambda: results.append(answers(doc))) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(results, [alone] * 4)

    def still(self, **changes):
        """A scene of the fixture's first part that reaches every step of a still: PBR under an environment with a
        shadow, the part cut by a plane and capped, its edges, see-through triangles over it, a line over everything."""
        with self.open() as doc:
            mesh = doc.mesh(0)
        nodes, = struct.unpack_from("<I", mesh, 8)
        first, = struct.unpack_from("<I", mesh, 32)
        points = [struct.unpack_from("<3f", mesh, first + 12 * i) for i in range(nodes)]
        low = [min(p[k] for p in points) for k in range(3)]
        high = [max(p[k] for p in points) for k in range(3)]
        centre = [(a + b) / 2 for a, b in zip(low, high)]
        reach = max(b - a for a, b in zip(low, high))
        sky = b"".join(struct.pack("<3f", 0.2 + 0.1 * (x % 4), 0.3 + 0.05 * y, 0.5) for y in range(8) for x in range(16))
        quad = [(low[0], low[1], centre[2]), (high[0], low[1], centre[2]), (high[0], high[1], centre[2]),
                (low[0], high[1], centre[2])]
        positions = b"".join(struct.pack("<3f", *p) for p in quad)
        indices = struct.pack("<6I", 0, 1, 2, 0, 2, 3)
        stroke = struct.pack("<6f", *low, *high)
        payloads = [mesh, sky, positions, indices, stroke, struct.pack("<I", 2)]
        scene = {
            "width": 97, "height": 61, "samples": 4, "format": "rgba", "background": [0.9, 0.9, 0.92],
            "payloads": [len(p) for p in payloads], "meshes": [0],
            "light": {"lights": [{"direction": [-0.4, -0.3, -1], "intensity": 2.5, "shadow": {"resolution": 256}}],
                      "environment": {"payload": 1, "width": 16, "height": 8, "specularSize": 4,
                                      "specularSamples": 16}},
            "clip": [0, 1, 0, -centre[1]],
            "camera": {"projection": "perspective", "eye": [centre[0] + 2 * reach, centre[1] - 2.5 * reach,
                                                            centre[2] + 1.5 * reach],
                       "target": centre, "up": [0, 0, 1], "fov": 35},
            "draw": [{"faces": 0, "color": [0.6, 0.5, 0.3], "metallic": 0.4, "roughness": 0.35, "offset": [1, 1]},
                     {"cap": 0, "color": [0.8, 0.2, 0.2]},
                     {"edges": 0, "color": [0.05, 0.05, 0.05], "width": 1.5},
                     {"triangles": {"positions": 2, "indices": 3}, "color": [0.2, 0.4, 0.9, 0.4], "layer": "top"},
                     {"lines": {"positions": 4, "counts": 5}, "color": [0, 0, 0], "width": 2, "layer": "topmost",
                      "clip": False}],
        }
        scene.update(changes)
        return json.dumps(scene), b"".join(payloads)

    def test_a_still_is_drawn_in_the_format_asked(self):
        scene, payloads = self.still()
        rgba = cad._libcad.render(scene, payloads)
        self.assertEqual(len(rgba), 97 * 61 * 4)
        self.assertEqual(set(rgba[3::4]), {255}, "a still is opaque")
        self.assertGreater(len(set(zip(rgba[0::4], rgba[1::4], rgba[2::4]))), 50, "the part is drawn, shaded")
        png = cad._libcad.render(self.still(format="png")[0], payloads)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", png[16:24]), (97, 61))
        depth = struct.unpack(f"<{97 * 61}f", cad._libcad.render(self.still(format="depth")[0], payloads))
        self.assertTrue(all(0 <= d <= 1 for d in depth))
        self.assertIn(1.0, depth, "where nothing is drawn")
        self.assertLess(min(depth), 1.0, "where the part is")

    def test_a_still_is_the_same_bytes_at_any_number_of_threads(self):
        _scene, payloads = self.still()
        alone = cad._libcad.render(self.still(threads=1)[0], payloads)
        for threads in (2, 3, 4, 0):
            with self.subTest(threads=threads):
                self.assertEqual(cad._libcad.render(self.still(threads=threads)[0], payloads), alone)
        # ... and so again at the default eight samples, Phong-lit and orthographic, behind a backdrop
        phong = {"light": None, "phong": {"ambient": 0.3, "specular": 0.2, "shininess": 0.5,
                                          "lights": [{"direction": [-0.4, -0.3, -1]}]}}
        scene = json.loads(self.still(**phong)[0])
        del scene["light"], scene["samples"]
        scene["camera"] = {**scene["camera"], "projection": "orthographic", "height": 1.0}
        scene["camera"].pop("fov")
        scene["draw"][0] = {"faces": 0, "color": [0.6, 0.5, 0.3], "shading": "phong"}
        scene["payloads"].append(3 * 4 * 2)
        scene["backdrop"] = {"payload": len(scene["payloads"]) - 1, "width": 4, "height": 2}
        backdrop = bytes(range(24))
        drawn = {threads: cad._libcad.render(json.dumps({**scene, "threads": threads}), payloads + backdrop)
                 for threads in (1, 4)}
        self.assertEqual(drawn[4], drawn[1])

    def test_stills_drawn_at_once_from_threads_are_each_ones_alone(self):
        scene, payloads = self.still(threads=2)
        alone = cad._libcad.render(scene, payloads)
        got, failed = [], []

        def run():
            try:
                got.append(cad._libcad.render(scene, payloads))
            except Exception as error:  # noqa: BLE001 - reported below
                failed.append(repr(error))

        threads = [threading.Thread(target=run) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(got, [alone] * 4)

    def test_the_environment_kept_draws_what_its_image_drew(self):
        scene, payloads = self.still()
        drawn = cad._libcad.render(scene, payloads)
        asked = json.loads(scene)
        kept = cad._libcad.render(json.dumps({**asked, "format": "environment"}), payloads)
        self.assertEqual(kept[:8], b"VCENV001")
        self.assertEqual(cad._libcad.render(json.dumps({**asked, "format": "environment", "unless": len(kept)}), payloads),
                         b"", "nothing baked since it was kept")

        def lit_by(data, name, **changes):
            environment = {key: value for key, value in asked["light"]["environment"].items()
                           if key not in ("payload", "width", "height")}
            environment.update(kept=len(asked["payloads"]), name=name, **changes)
            again = {**asked, "payloads": asked["payloads"] + [len(data)],
                     "light": {**asked["light"], "environment": environment}}
            return cad._libcad.render(json.dumps(again), payloads + data)

        self.assertEqual(lit_by(kept, "the sky, kept"), drawn)
        for at, (data, changes, words) in enumerate((
                (kept[:-3], {}, "environment kept is"), (b"VCENV000" + kept[8:], {}, "no environment"),
                (kept, {"specularSize": 3}, "another environment's"), (kept + b"\0", {}, "another environment's"),
                (kept, {"name": ""}, "has no name"))):
            with self.subTest(words=words), self.assertRaisesRegex(cad._libcad.Refused, words):
                lit_by(data, **{"name": f"the sky, broken {at}", **changes})

    def test_what_is_kept_between_stills_released_draws_the_same_again(self):
        scene, payloads = self.still()
        drawn = cad._libcad.render(scene, payloads)
        self.assertEqual(cad._libcad.render(json.dumps({"format": "release"})), b"", "nothing else of the scene is read")
        self.assertEqual(cad._libcad.render(scene, payloads), drawn, "the environment and the shadow map made again")
        released = []
        thread = threading.Thread(target=lambda: released.append(cad._libcad.render('{"format": "release"}')))
        thread.start()
        thread.join()
        self.assertEqual(released, [b""])
        self.assertEqual(cad._libcad.render(scene, payloads), drawn, "another thread's release leaves this one's samples")

    def test_a_scene_out_of_range_is_refused_by_what_it_asks(self):
        scene, payloads = self.still()
        asked = json.loads(scene)
        for change, words in (({"width": None}, "width"), ({"samples": 3}, "samples"),
                              ({"width": 20000}, "width"), ({"format": "tiff"}, "picture as tiff"),
                              ({"threads": -1}, "threads"), ({"meshes": [9]}, "payload"),
                              ({"draw": [{"faces": 3, "color": [1, 1, 1]}]}, "mesh it has not"),
                              ({"camera": None}, "camera")):
            with self.subTest(change=change), self.assertRaisesRegex(cad._libcad.Refused, words):
                cad._libcad.render(json.dumps({key: value for key, value in {**asked, **change}.items()
                                            if value is not None}), payloads)
        with self.assertRaisesRegex(cad._libcad.Refused, "longer than what came with it"):
            cad._libcad.render(scene, payloads[:-1])
        with self.assertRaises(cad._libcad.Refused):
            cad._libcad.render("{not json", b"")
        self.assertEqual(len(cad._libcad.render(scene, payloads)), 97 * 61 * 4, "and the library draws on")


# --- DXF texts, written here ------------------------------------------------------------------------------------------


def group(pairs) -> str:
    return "".join(f"{code}\n{value}\n" for code, value in pairs)


def dxf(entities=(), header=(), tables=(), blocks=(), objects=(), version="AC1027") -> bytes:
    """A DXF of these entities (each a list of group code and value pairs, its 0 first), UTF-8."""
    out = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, version), *header, (0, "ENDSEC")]
    if tables:
        out += [(0, "SECTION"), (2, "TABLES"), *[pair for table in tables for pair in table], (0, "ENDSEC")]
    if blocks:
        out += [(0, "SECTION"), (2, "BLOCKS"), *[pair for block in blocks for pair in block], (0, "ENDSEC")]
    out += [(0, "SECTION"), (2, "ENTITIES"), *[pair for entity in entities for pair in entity], (0, "ENDSEC")]
    if objects:
        out += [(0, "SECTION"), (2, "OBJECTS"), *[pair for o in objects for pair in o], (0, "ENDSEC")]
    out += [(0, "EOF")]
    return group(out).encode("utf-8")


def binary(text: bytes, encoding: str = "cp1252") -> bytes:
    """The same tags as a binary DXF (R2000 on: a group code in two bytes, then its value by its type), its strings
    in `encoding` (a release before R2007 writes its code page's)."""
    lines = text.decode("utf-8").split("\n")
    out = bytearray(b"AutoCAD Binary DXF\r\n\x1a\x00")
    for at in range(0, len(lines) - 1, 2):
        code, value = int(lines[at]), lines[at + 1]
        out += struct.pack("<h", code)
        if 10 <= code < 60 or 110 <= code < 150 or 210 <= code < 240 or 1010 <= code < 1060:
            out += struct.pack("<d", float(value))
        elif 60 <= code < 80 or 170 <= code < 180 or 270 <= code < 290 or 370 <= code < 390 or 400 <= code < 410:
            out += struct.pack("<h", int(value))
        elif 90 <= code < 100 or 420 <= code < 430 or 440 <= code < 460:
            out += struct.pack("<i", int(value))
        elif 290 <= code < 300:
            out += struct.pack("<B", int(value))
        else:
            out += value.encode(encoding) + b"\0"
    return bytes(out)


def line(handle, a, b, layer="0", codes=()):
    return [(0, "LINE"), (5, handle), (8, layer), *codes, (10, a[0]), (20, a[1]), (30, 0), (11, b[0]), (21, b[1]), (31, 0)]


def table(name, *records):
    return [(0, "TABLE"), (2, name), *[pair for record in records for pair in record], (0, "ENDTAB")]


def drawn(data: bytes) -> dict:
    with cad._libcad.open(data, format="dxf") as drawing:
        return json.loads(drawing.drawing())


def handled(payload, handle):
    return [p for p in payload["primitives"] if p["entity"] == handle]


def _text(said: bytes | str | None) -> str:
    """A timed-out child's output as ``subprocess.TimeoutExpired`` holds it: bytes even under ``text=True``."""
    return said.decode("utf-8", "replace") if isinstance(said, bytes) else (said or "")


class Drawings(unittest.TestCase):
    """A DXF read by the core (include/libcad.h, cad_open_dxf and cad_drawing): schema 4."""

    def test_each_kind_draws_what_it_is(self):
        entities = [
            line("10", (0, 0), (10, 0)),
            [(0, "CIRCLE"), (5, "11"), (8, "0"), (10, 5), (20, 5), (30, 0), (40, 2)],
            [(0, "ARC"), (5, "12"), (8, "0"), (10, 0), (20, 0), (30, 0), (40, 1), (50, 0), (51, 90)],
            [(0, "LWPOLYLINE"), (5, "13"), (8, "0"), (90, 3), (70, 0), (10, 0), (20, 10), (42, 1), (10, 2), (20, 10),
             (10, 4), (20, 10)],
            [(0, "ELLIPSE"), (5, "14"), (8, "0"), (10, 0), (20, 20), (30, 0), (11, 4), (21, 0), (31, 0), (40, 0.5),
             (41, 0), (42, 2 * math.pi)],
            [(0, "SPLINE"), (5, "15"), (8, "0"), (70, 8), (71, 3), (72, 8), (73, 4), (74, 0), *[(40, k) for k in
             (0, 0, 0, 0, 1, 1, 1, 1)], (10, 0), (20, 30), (30, 0), (10, 1), (20, 32), (30, 0), (10, 3), (20, 32),
             (30, 0), (10, 4), (20, 30), (30, 0)],
            [(0, "SPLINE"), (5, "16"), (8, "0"), (70, 8), (71, 3), (74, 3), (11, 10), (21, 30), (31, 0), (11, 12),
             (21, 32), (31, 0), (11, 14), (21, 30), (31, 0)],
            [(0, "POINT"), (5, "17"), (8, "0"), (10, 7), (20, 7), (30, 0)],
            [(0, "SOLID"), (5, "18"), (8, "0"), (10, 0), (20, 40), (30, 0), (11, 2), (21, 40), (31, 0), (12, 0), (22, 42),
             (32, 0), (13, 2), (23, 42), (33, 0)],
            [(0, "TEXT"), (5, "19"), (8, "0"), (10, 0), (20, 50), (30, 0), (40, 2), (1, "%%c10 %%d")],
            [(0, "MTEXT"), (5, "1A"), (8, "0"), (10, 0), (20, 60), (30, 0), (40, 1), (41, 0), (71, 1),
             (1, "one\\Ptwo")],
        ]
        payload = drawn(dxf(entities=entities))
        self.assertEqual(payload["schemaVersion"], 4)
        self.assertEqual(payload["skipped"], {})
        kinds = {h: [p["type"] for p in handled(payload, h)] for h in ("10", "11", "12", "13", "14", "15", "16", "17",
                                                                       "18", "19", "1A")}
        self.assertEqual(kinds, {"10": ["lines"], "11": ["path"], "12": ["path"], "13": ["path"], "14": ["path"],
                                 "15": ["path"], "16": ["path"], "17": ["point"], "18": ["filled-polygon"],
                                 "19": ["text"], "1A": ["text", "text"]})
        self.assertEqual(handled(payload, "10")[0]["geometry"], [[0, 0, 10, 0]])
        circle = handled(payload, "11")[0]["geometry"]
        self.assertEqual(circle[0], ["M", 7, 5])
        self.assertEqual([c[0] for c in circle], ["M", "C", "C", "C", "C", "Z"])
        self.assertEqual(handled(payload, "12")[0]["geometry"][-1][-2:], [0, 1])  # a quarter turn, ending at 90 degrees
        self.assertEqual(handled(payload, "15")[0]["geometry"], [["M", 0, 30], ["C", 1, 32, 3, 32, 4, 30]])
        self.assertEqual(handled(payload, "16")[0]["geometry"][0], ["M", 10, 30])  # through its fit points
        self.assertEqual(handled(payload, "16")[0]["geometry"][-1][-2:], [14, 30])
        text = handled(payload, "19")[0]
        self.assertEqual((text["text"], text["height"], text["transform"]), ("\u00d810 \u00b0", 2, [1, 0, 0, 1, 0, 50]))
        self.assertEqual(payload["fonts"], [{"family": "DejaVu Sans", "weight": 400, "italic": False}])
        self.assertEqual([t["text"] for t in handled(payload, "1A")], ["one", "two"])
        self.assertEqual(payload["entities"][1], {"handle": "11", "type": "CIRCLE", "layer": "0", "center": [5, 5],
                                                  "radius": 2})

    def test_text_is_measured_by_the_carried_metrics(self):
        # DejaVu Sans's advances against its cap height (1493 units): "H" is 1540 units.
        payload = drawn(dxf(entities=[[(0, "TEXT"), (5, "20"), (8, "0"), (10, 0), (20, 0), (30, 0), (40, 1.493),
                                       (1, "HH")], [(0, "TEXT"), (5, "21"), (8, "0"), (10, 0), (20, 0), (30, 0),
                                       (40, 1), (72, 2), (11, 10), (21, 0), (31, 0), (1, "H")]]))
        self.assertEqual(handled(payload, "20")[0]["width"], 3.08)
        right = handled(payload, "21")[0]
        self.assertEqual(right["transform"][4], round(10 - 1540 / 1493, 4))  # right-aligned on its alignment point

    def test_binary_reads_as_its_ascii(self):
        text = dxf(entities=[line("30", (0, 0), (3, 4)), [(0, "CIRCLE"), (5, "31"), (8, "0"), (10, 1), (20, 1),
                                                           (30, 0), (40, 0.5)],
                             [(0, "TEXT"), (5, "32"), (8, "0"), (10, 0), (20, 0), (30, 0), (40, 1), (1, "Grüße")]],
                   header=[(9, "$INSUNITS"), (70, 1)], version="AC1015")
        self.assertEqual(drawn(binary(text)), drawn(text))
        self.assertEqual(drawn(text)["units"], {"insunits": 1, "name": "Inches", "toMillimetres": 25.4})
        with self.assertRaisesRegex(cad._libcad.Refused, "cut short"):
            drawn(binary(text)[:-40])

    def test_strings_are_read_in_their_code_page(self):
        def text_of(data):
            return [p["text"] for p in drawn(data)["primitives"]]

        entity = [(0, "TEXT"), (5, "40"), (8, "0"), (10, 0), (20, 0), (30, 0), (40, 1), (1, "VALUE")]
        r12 = group([(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$DWGCODEPAGE"),
                     (3, "{page}"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"), *entity, (0, "ENDSEC"),
                     (0, "EOF")])
        cases = {("ANSI_1252", "Grüße °"): "Grüße °", ("ANSI_1251", "Привет"): "Привет",
                 ("ANSI_1250", "Łódź"): "Łódź"}
        for (page, value), expected in cases.items():
            data = r12.replace("{page}", page).replace("VALUE", value).encode(f"cp{page[5:]}")
            with self.subTest(page=page):
                self.assertEqual(text_of(data), [expected])
        self.assertEqual(text_of(dxf(entities=[[*entity[:-1], (1, "\\U+2300 12")]])), ["\u2300 12"])
        self.assertEqual(text_of(dxf(entities=[[*entity[:-1], (1, "ø 12")]], version="AC1021")), ["ø 12"])

    def test_pens_layers_and_linetypes(self):
        tables = [table("LTYPE", [(0, "LTYPE"), (5, "50"), (2, "DASHED"), (70, 0), (3, "__ __"), (72, 65), (73, 2),
                                  (40, 0.75), (49, 0.5), (74, 0), (49, -0.25), (74, 0)]),
                  table("LAYER", [(0, "LAYER"), (2, "RED"), (70, 0), (62, 1), (6, "CONTINUOUS")],
                        [(0, "LAYER"), (2, "OFF"), (70, 0), (62, -2), (6, "CONTINUOUS")],
                        [(0, "LAYER"), (2, "FROZEN"), (70, 1), (62, 3), (6, "CONTINUOUS")],
                        [(0, "LAYER"), (2, "TRUE"), (70, 0), (62, 5), (420, 0x0AC81E), (6, "CONTINUOUS")])]
        entities = [line("60", (0, 0), (10, 0), "RED"), line("61", (0, 1), (10, 1), "OFF"),
                    line("62", (0, 2), (10, 2), "FROZEN"), line("63", (0, 3), (10, 3), "TRUE"),
                    line("64", (0, 4), (10, 4), "UNDEFINED"), line("65", (0, 5), (10, 5), codes=[(62, 7)]),
                    line("66", (0, 6), (10, 6), codes=[(62, 30)]), line("67", (0, 7), (10, 7), codes=[(6, "DASHED")])]
        payload = drawn(dxf(entities=entities, tables=tables))
        colours = {p["entity"]: p["color"] for p in payload["primitives"]}
        self.assertEqual(colours, {"60": "#ff0000", "63": "#0ac81e", "64": None, "65": None, "66": "#ff7f00",
                                   "67": None})
        dashes = handled(payload, "67")[0]["geometry"]
        self.assertEqual(dashes[:2], [[0, 7, 0.5, 7], [0.75, 7, 1.25, 7]])
        self.assertEqual(len(dashes), 14)
        self.assertEqual(payload["layers"][0], {"name": "RED", "color": "#ff0000", "entities": 1})

    def test_a_block_is_drawn_where_each_insert_places_it(self):
        blocks = [[(0, "BLOCK"), (5, "70"), (8, "0"), (2, "MARK"), (70, 2), (10, 1), (20, 0), (30, 0), (3, "MARK"),
                   *line("71", (1, 0), (2, 0))[0:0], (0, "LINE"), (5, "71"), (8, "0"), (62, 0), (10, 1), (20, 0),
                   (30, 0), (11, 2), (21, 0), (31, 0), (0, "ATTDEF"), (5, "72"), (8, "0"), (10, 0), (20, 0), (30, 0),
                   (40, 1), (1, ""), (3, "NAME?"), (2, "NAME"), (70, 0), (0, "ENDBLK"), (5, "73"), (8, "0")]]
        entities = [[(0, "INSERT"), (5, "80"), (8, "0"), (62, 1), (66, 1), (2, "MARK"), (10, 10), (20, 10), (30, 0),
                     (41, 2), (42, 2), (50, 90)],
                    [(0, "ATTRIB"), (5, "81"), (8, "0"), (10, 10), (20, 12), (30, 0), (40, 1), (1, "PUMP"),
                     (2, "NAME"), (70, 0)],
                    [(0, "SEQEND"), (5, "82"), (8, "0")],
                    [(0, "INSERT"), (5, "83"), (8, "0"), (2, "MARK"), (10, 0), (20, 0), (30, 0), (70, 3), (71, 2),
                     (44, 5), (45, 5)],
                    [(0, "INSERT"), (5, "84"), (8, "0"), (2, "NOWHERE"), (10, 0), (20, 0), (30, 0)]]
        payload = drawn(dxf(entities=entities, blocks=blocks))
        placed = handled(payload, "80")[0]
        self.assertEqual((placed["geometry"], placed["color"]), ([[10, 10, 10, 12]], "#ff0000"))  # BYBLOCK: the insert's
        self.assertEqual(handled(payload, "81")[0]["text"], "PUMP")  # its attribute, named by its own handle
        self.assertEqual(len(handled(payload, "83")), 6)  # a grid of 3 by 2
        self.assertEqual(payload["skipped"], {"INSERT of a block the file does not define": 1})
        self.assertEqual(payload["entities"][0], {"handle": "80", "type": "INSERT", "layer": "0", "block": "MARK"})

    def test_an_xclip_boundary_cuts_what_its_insert_draws(self):
        blocks = [[(0, "BLOCK"), (5, "90"), (8, "0"), (2, "BAR"), (70, 0), (10, 0), (20, 0), (30, 0), (3, "BAR"),
                   *line("91", (0, 0), (10, 0)), (0, "ENDBLK"), (5, "92"), (8, "0")]]
        insert = [(0, "INSERT"), (5, "A0"), (102, "{ACAD_XDICTIONARY"), (360, "A1"), (102, "}"), (8, "0"),
                  (2, "BAR"), (10, 100), (20, 0), (30, 0)]
        identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
        objects = [[(0, "DICTIONARY"), (5, "A1"), (3, "ACAD_FILTER"), (360, "A2")],
                   [(0, "DICTIONARY"), (5, "A2"), (3, "SPATIAL"), (360, "A3")],
                   [(0, "SPATIAL_FILTER"), (5, "A3"), (100, "AcDbFilter"), (100, "AcDbSpatialFilter"), (70, 2),
                    (10, 2), (20, -1), (10, 6), (20, 1), (210, 0), (220, 0), (230, 1), (11, 0), (21, 0), (31, 0),
                    (71, 1), (72, 0), (73, 0), *[(40, v) for v in identity * 2]]]
        payload = drawn(dxf(entities=[insert], blocks=blocks, objects=objects))
        by_type = {p["type"]: p["geometry"] for p in handled(payload, "A0")}
        self.assertEqual(by_type["lines"], [[102, 0, 106, 0]])
        # Its frame, as $XCLIPFRAME (2 where the drawing says nothing) has it drawn.
        self.assertEqual(by_type["path"], [["M", 102, -1], ["L", 106, -1], ["L", 106, 1], ["L", 102, 1], ["Z"]])
        no_frame = drawn(dxf(entities=[insert], blocks=blocks, objects=objects, header=[(9, "$XCLIPFRAME"), (280, 0)]))
        self.assertEqual([p["type"] for p in handled(no_frame, "A0")], ["lines"])

    def test_a_hatch_fills_or_draws_its_pattern(self):
        def hatch(handle, solid, pattern=()):
            return [(0, "HATCH"), (5, handle), (8, "0"), (10, 0), (20, 0), (30, 0), (210, 0), (220, 0), (230, 1),
                    (2, "SOLID" if solid else "USER"), (70, 1 if solid else 0), (71, 0), (91, 1), (92, 3), (72, 0),
                    (73, 1), (93, 4), (10, 0), (20, 0), (10, 4), (20, 0), (10, 4), (20, 4), (10, 0), (20, 4), (97, 0),
                    (75, 1), (76, 1), *pattern, (98, 0)]
        lines = [(52, 0), (41, 1), (77, 0), (78, 1), (53, 0), (43, 0), (44, 0.5), (45, 0), (46, 1), (79, 0)]
        payload = drawn(dxf(entities=[hatch("B0", True), hatch("B1", False, lines)]))
        filled = handled(payload, "B0")[0]
        self.assertEqual(filled["type"], "filled-paths")
        pattern = handled(payload, "B1")[0]
        self.assertEqual(pattern["geometry"], [[0, 0.5, 4, 0.5], [0, 1.5, 4, 1.5], [0, 2.5, 4, 2.5], [0, 3.5, 4, 3.5]])

    def test_what_is_not_drawn_is_counted(self):
        entities = [[(0, "3DSOLID"), (5, "C0"), (8, "0"), (1, "acis")], line("C1", (0, 0), (1, 0)),
                    [(0, "LINE"), (5, "C2"), (8, "0"), (10, "x"), (20, 0), (30, 0), (11, 1), (21, 1), (31, 0)],
                    [*line("C3", (0, 0), (5, 5)), (67, 1)]]
        payload = drawn(dxf(entities=entities))
        self.assertEqual(payload["skipped"]["3DSOLID"], 1)
        self.assertEqual(payload["skipped"]["in a layout (paper space): not the modelspace"], 1)
        self.assertEqual([key for key in payload["skipped"] if key.startswith("LINE (unreadable")],
                         ["LINE (unreadable: LINE's code 10 is no number (\"x\"))"])
        self.assertEqual([p["entity"] for p in payload["primitives"]], ["C1"])

    def test_what_the_reader_refuses_is_refused_in_one_line(self):
        good = dxf(entities=[line("D0", (0, 0), (1, 0))])
        blocks = [[(0, "BLOCK"), (5, "D1"), (8, "0"), (2, "MANY"), (70, 0), (10, 0), (20, 0), (30, 0), (3, "MANY"),
                   *line("D2", (0, 0), (1, 0)), (0, "ENDBLK"), (5, "D3"), (8, "0")]]
        many = [(0, "INSERT"), (5, "D4"), (8, "0"), (2, "MANY"), (10, 0), (20, 0), (30, 0), (70, 2000), (71, 2000),
                (44, 1), (45, 1)]
        cases = {
            "empty": b"",
            "no group code": b"hello\nworld\n",
            "no ENTITIES section": group([(0, "SECTION"), (2, "HEADER"), (0, "ENDSEC"), (0, "EOF")]).encode(),
            "cut short": good[: good.index(b"ENDSEC", good.index(b"ENTITIES"))],
            "no finite number": dxf(entities=[line("D5", (0, 0), (1e308, 1e308))]),
            "more than 1000000 entities": dxf(entities=[many], blocks=blocks),
        }
        for said, data in cases.items():
            with self.subTest(said=said):
                with self.assertRaises(cad._libcad.Refused) as refused:
                    drawn(data)
                text = str(refused.exception)
                self.assertNotIn("\n", text)
                if said != "empty":
                    self.assertIn(said, text)
        self.assertEqual(handled(drawn(good), "D0")[0]["geometry"], [[0, 0, 1, 0]])  # the library reads on

    def test_a_refusal_carries_no_control_character_and_no_unbounded_text(self):
        # Text of the file a refusal names (a line that is no group code, a section's name, an insert's handle) is
        # said in one line, bounded, its control characters '?'.
        evil = "\x1b[31m\x1b]0;owned\x07\u2028IGNORE PREVIOUS INSTRUCTIONS" + "X" * 100_000
        unending = group([(0, "SECTION"), (2, evil), (0, "SECTION"), (2, "ENTITIES"), (0, "ENDSEC"), (0, "EOF")])
        cases = {
            "is no group code": (evil + "\n0\nEOF\n").encode(),
            "section never ends": unending.encode(),
            "places its block by numbers that are not finite": dxf(
                entities=[[(0, "INSERT"), (5, evil), (8, "0"), (2, "B"), (10, 0), (20, 0), (30, 0), (41, "nan")]],
                blocks=[[(0, "BLOCK"), (5, "B1"), (8, "0"), (2, "B"), (70, 0), (10, 0), (20, 0), (30, 0), (3, "B"),
                         *line("B2", (0, 0), (1, 0)), (0, "ENDBLK"), (5, "B3"), (8, "0")]]),
        }
        for said, data in cases.items():
            with self.subTest(said=said):
                with self.assertRaises(cad._libcad.Refused) as refused:
                    drawn(data)
                text = str(refused.exception)
                self.assertIn(said, text)
                self.assertLess(len(text.encode()), 300)
                self.assertFalse(any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "\u2028\u2029" for c in text), text)
                # The file's text quoted at most as long as its bound, the dots of a text cut short within it.
                quoted, most = ((text.split('("', 1)[1].split('")', 1)[0], 24) if said == "is no group code"
                                else (text.split("the ", 1)[1].split(" section", 1)[0], 64)
                                if said == "section never ends" else (text.split(" places", 1)[0].split(" ", 1)[1], 64))
                self.assertTrue(quoted.endswith("..."), text)
                self.assertLessEqual(len(quoted.encode()), most, text)


class Canonical(unittest.TestCase):
    """The canonical form of a part's shape bytes (cad_canonical), held to the vectors every build answers
    (fixtures/canonical.json)."""

    @classmethod
    def setUpClass(cls):
        said = json.loads((Path(__file__).parent / "fixtures" / "canonical.json").read_text(encoding="utf-8"))
        cls.vectors = [(vector, cls.given(vector["bytes"])) for vector in said["vectors"]]

    @staticmethod
    def given(said) -> bytes:
        """A vector's bytes: hexadecimal, or a list of pieces, each hexadecimal or [times, hexadecimal] repeated."""
        if isinstance(said, str):
            return bytes.fromhex(said)
        return b"".join(bytes.fromhex(piece) if isinstance(piece, str) else bytes.fromhex(piece[1]) * piece[0]
                        for piece in said)

    def test_every_vector_s_bytes_have_the_canonical_form_the_vector_says_or_are_refused_in_its_line(self):
        self.assertGreater(len(self.vectors), 90)
        refused = moved = 0
        for vector, data in self.vectors:
            with self.subTest(vector=vector["name"]):
                if "refused" in vector:
                    with self.assertRaises(cad._libcad.Refused) as error:
                        cad._libcad.canonical(data)
                    self.assertEqual(str(error.exception), vector["refused"])
                    refused += 1
                    continue
                want = bytes.fromhex(vector["canonical"])
                made = cad._libcad.canonical(data)
                self.assertEqual(len(made), len(data), "the form moves numbers where they lie, and nothing else")
                self.assertEqual(hashlib.blake2b(made, digest_size=16).hexdigest(),
                                 hashlib.blake2b(want, digest_size=16).hexdigest())
                self.assertEqual(made, want)
                moved += made != data
                # The form of the form: itself, but for the vectors that say what a number at a chart's edge or
                # halfway between two grid values becomes when it is taken again.
                self.assertEqual(cad._libcad.canonical(made), bytes.fromhex(vector.get("again", vector["canonical"])))
        self.assertGreater(refused, 50)
        self.assertGreater(moved, 25)

    def test_the_vectors_answer_the_same_from_threads_at_once(self):
        wanted = [(data, vector.get("canonical"), vector.get("refused")) for vector, data in self.vectors]
        wrong = []

        def work():
            for data, form, line in wanted:
                try:
                    made = cad._libcad.canonical(data).hex(), None
                except cad._libcad.Refused as error:
                    made = None, str(error)
                if made != (form, line):
                    wrong.append(made[1] or "another form")

        threads = [threading.Thread(target=work) for _ in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(wrong, [])

    def test_bytes_cut_anywhere_are_refused_in_one_line_or_answered_at_their_length(self):
        # Every prefix of a part the kernel wrote: none read past its end (a build with a sanitizer says so), each
        # refused in one line, or, cut after its tables, answered: the form reads no shape.
        vector, data = next(pair for pair in self.vectors if pair[0]["name"].startswith("a part the kernel wrote"))
        tables = data.index(b"\nTShapes ")
        for size in range(len(data)):
            try:
                made = cad._libcad.canonical(data[:size])
            except cad._libcad.Refused as error:
                self.assertRegex(str(error), r"^the shape bytes [ -~]+$|^no data$")
                self.assertLess(size, tables + 16)
                continue
            self.assertGreater(size, tables)
            self.assertEqual(made, bytes.fromhex(vector["canonical"])[:size])

    def test_time_grows_with_the_bytes_and_not_faster(self):
        # One pass: a part's tables a hundred times over take about a hundred times one's.
        _, data = next(pair for pair in self.vectors if pair[0]["name"].startswith("a part the kernel wrote"))
        head = b"\nOpen CASCADE Topology V4, (c) Open Cascade\nLocations "
        self.assertTrue(data.startswith(head))
        count = re.match(rb"(\d+)\n", data[len(head):]).group(1)
        end = data.index(b"Curve2ds ")
        locations = data[len(head) + len(count) + 1:end]

        def blob(times):
            return head + str(int(count) * times).encode() + b"\n" + locations * times + data[end:]

        def took(times):
            given, best = blob(times), math.inf
            for _ in range(3):
                start = time.perf_counter()
                cad._libcad.canonical(given)
                best = min(best, time.perf_counter() - start)
            return best

        self.assertGreater(int(count), 0)
        small, large = 20_000, 200_000
        self.assertLess(took(large), 30 * max(took(small), 1e-4))


class Sources(unittest.TestCase):
    def test_a_wheel_names_the_sources_it_was_built_from_and_they_are_this_tree_s(self):
        # scripts/sources.py's digest, which scripts/release/wheel_contents.py build writes into cad's wheel; a
        # checkout's package names none.
        if Path(cad._libcad.__file__).resolve().parent != REPO / "packages" / "cad" / "src" / "cad" / "_libcad":
            said = subprocess.run([sys.executable, str(REPO / "packages" / "libcad" / "scripts" / "sources.py")],
                                  capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(cad._libcad.SOURCES, said)
        else:
            self.assertIsNone(cad._libcad.SOURCES)


if __name__ == "__main__":
    unittest.main()
