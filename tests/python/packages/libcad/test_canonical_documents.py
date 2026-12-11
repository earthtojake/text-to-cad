"""A build's document under the canonical rule for a part's key (packages/libcad/README.md, "Two rules for a part's
key"), on models this checkout's engine builds here: the core's fixture models that hold a part alone, materials and
painted faces, a mechanism with states and a motion, and a part far from the origin, and one written here of what a
key could move by (solids of every elementary surface turned about slanted axes, parts of one geometry kept apart,
placements that are chains of datums). Run by scripts/test/test-libcad.sh beside test_libcad.py, on the library
cad's wheel installed.

``Saved``: the ``.xbf`` libcad writes of a document it opened from the build's parts, held label for label to the file
the build saved (libcad's, of the description with no document opened: ``xbf_parts``), and read by the engine as
the structure it makes of the build's tree; and that file of the description, its model's document kept and patched
from one description to the next.

``Generations``: the build's parts given, the document opened from them and saved, the file opened and every part's
bytes given again as the file holds them, the document opened from those and saved, three times over: every key holds
and every answer is the same bytes, from parts and from the file, in every generation. The same of the file the
kernel's own reader read and saved again, as the engine reads and saves a document; and of a part's canonical bytes
the kernel read ten times more before they were given again.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

import cad._libcad
from cad._engine import build as engine_build
from cad._engine import document
from tests.python.support.canonical import differences
from tests.python.support.documents import kernel_bytes
from nanocct.NCollection import NCollection_IndexedMap
from nanocct.TopTools import TopTools_ShapeMapHasher

REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "packages" / "libcad" / "tools" / "fixtures"
MODELS = ("solid", "fixture", "hinge", "hinged_box_showcase", "far")

TURNED = """
import build123d as bd
from bd_materials import metals
from cad import xbf


@xbf("turned.xbf")
def turned():
    lump = (bd.Rot(0, 0, 33) * bd.Box(4, 3, 2) + bd.Rot(17, 29, 41) * bd.Cylinder(1, 3)
            + bd.Pos(3, 0, 0) * bd.Rot(5, 11, 23) * bd.Cone(1.5, 0.5, 2) + bd.Pos(-3, 1, 0) * bd.Sphere(1.2))
    kids = []
    for n, color in enumerate([(0.8, 0.1, 0.1), (0.1, 0.8, 0.1)]):
        painted = bd.Pos(10 * n, 0.1 * n, 0) * bd.Rot(13 * n, 7, 3) * lump
        painted.label, painted.color = f"lump{n}", bd.Color(*color)
        kids.append(painted)
    made = bd.Pos(0, -20, 0) * lump
    made.label, made.material = "made", metals.brass()
    kids.append(made)
    ring = bd.Pos(0, 0, 9) * bd.Rot(31, 7, 59) * bd.Torus(5, 0.7)
    ring.label = "ring"
    kids.append(ring)
    inner = bd.Compound(children=kids, label="inner")
    where = bd.Location((0.1, 0.2, 0.3), (1, 2, 3), 37.5)
    other = bd.Location((3, 0.7, 0.9), (0, 1, 1), 11.25)
    outer = bd.Compound(children=[inner.moved(where), inner.moved(where).moved(where),
                                  inner.moved(where).moved(other).moved(where), bd.Rot(90, 0, 0) * inner],
                        label="outer")
    return bd.Compound(children=[bd.Pos(1e-7, 1 / 3, 2 / 3) * bd.Rot(0.1, 0.2, 0.3) * outer, outer.moved(where), outer],
                       label="turned")
"""

# The models built, once for the module: by name, the tree the build saved and the bytes of the .xbf it saved it as.
BUILT: dict[str, tuple] = {}
_FOLDER: Path | None = None


def setUpModule() -> None:
    global _FOLDER
    _FOLDER = Path(tempfile.mkdtemp(prefix="libcad-canonical-")).resolve()
    for script in FIXTURES.glob("*.py"):
        shutil.copy(script, _FOLDER / script.name)
    (_FOLDER / "turned.py").write_text(textwrap.dedent(TURNED), encoding="utf-8")
    for name in (*MODELS, "turned"):
        reports = engine_build.build(_FOLDER / f"{name}.py", None, cwd=_FOLDER)
        assert reports and all(report.get("ok") for report in reports), reports
        path = _FOLDER / f"{name}.xbf"
        BUILT[name] = (document.saved(path), path.read_bytes())


def tearDownModule() -> None:
    BUILT.clear()
    cad._libcad.parts_keep([], canonical=True)
    shutil.rmtree(_FOLDER, ignore_errors=True)


def described(tree, stem: str) -> tuple[dict, dict[str, str], dict[str, bytes]]:
    """What the engine says of ``tree`` (``document.describe``), which libcad opens under the canonical rule: the
    description, its writer record the canonical format's and each part named and claimed by its canonical key; those
    keys, each by itself; and each part's bytes as the build wrote them, by its key. Every part is given, and keyed
    by libcad as the description names it."""
    description, givers = document.describe(tree, stem)
    assert re.search(r"xbf/10 ", description["writer"]), description["writer"]
    written = {key: give() for key, give in givers.items()}
    for key, data in written.items():
        assert cad._libcad.part_give(data, canonical=True) == key, "a part is named by the key libcad gives it"
    return description, {key: key for key in written}, written


def answers(doc) -> dict[str, bytes]:
    """Everything a document answers, by what was asked: its structure, each part's shape bytes, mesh, unmeshed faces,
    table, measures and the facts of the first and last element of each kind, and its exports."""
    found = {"structure": doc.structure()}
    for part in range(len(json.loads(found["structure"])["prototypes"])):
        for name in ("shape_bytes", "mesh", "unmeshed", "elements", "measure"):
            found[f"part {part} {name}"] = getattr(doc, name)(part)
        table = json.loads(found[f"part {part} elements"])
        for kind in ("face", "edge", "vertex"):
            for ordinal in sorted({1, len(table[f"{kind}s" if kind != "vertex" else "vertices"])} - {0}):
                found[f"part {part} {kind} {ordinal}"] = doc.fact(part, kind, ordinal)
    for format in ("stl", "3mf", "glb", "step"):
        found[format] = doc.export(format)
    return found


def labels(doc) -> list:
    """Every label under a kernel document's own, parents first."""
    from nanocct.TDF import TDF_ChildIterator

    found, children = [], TDF_ChildIterator(doc.Main(), True)
    while children.More():
        found.append(children.Value())
        children.Next()
    return found


def without_shapes(data: bytes, writer: str | None = None, keys: dict[str, str] | None = None) -> bytes:
    """An .xbf's document as the kernel saves it with no shape and no placement on any label: everything else the file
    holds, byte for byte. With ``writer``, under that writer record; with ``keys``, each part's claimed key the one
    ``keys`` gives for it."""
    from nanocct.Standard import Standard_GUID
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDataStd import TDataStd_AsciiString
    from nanocct.TNaming import TNaming_NamedShape
    from nanocct.XCAFDoc import XCAFDoc_Location

    doc = document.read_bytes(data)
    if writer is not None:
        TDataStd_AsciiString.Set_s(doc.Main(), Standard_GUID(document.WRITER_GUID), TCollection_AsciiString(writer))
    for label in labels(doc):
        claim = document._label_text(label, document.KEY_GUID)
        if keys and claim in keys:
            TDataStd_AsciiString.Set_s(label, Standard_GUID(document.KEY_GUID), TCollection_AsciiString(keys[claim]))
        label.ForgetAttribute(TNaming_NamedShape.GetID_s())
        label.ForgetAttribute(XCAFDoc_Location.GetID_s())
    return kernel_bytes(doc)


def shapes_of(data: bytes) -> tuple[list, list]:
    """What each label of an .xbf's document holds for a shape, labels in order: its entry, the shape's kind, how many
    sub-shapes it has, and where it lies among the sub-shapes of its parent label's shape (an element's label; 0 for
    any other); and, beside them, the numbers of each one's placement."""
    from nanocct.TCollection import TCollection_AsciiString
    from nanocct.TDF import TDF_Tool
    from nanocct.TopExp import TopExp
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.XCAFDoc import XCAFDoc_ShapeTool
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher

    def mapped(shape):
        found = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
        TopExp.MapShapes_s(shape, found)
        return found

    held, placed = [], []
    doc = document.read_bytes(data)  # held while its labels are read
    above: tuple = (None, None)  # the last parent label's entry and its shape's sub-shapes: a part's elements follow it
    for label in labels(doc):
        shape, parent, entry, over = TopoDS_Shape(), TopoDS_Shape(), TCollection_AsciiString(), TCollection_AsciiString()
        if not XCAFDoc_ShapeTool.GetShape_s(label, shape):
            continue
        TDF_Tool.Entry_s(label, entry)
        within = 0
        if XCAFDoc_ShapeTool.GetShape_s(label.Father(), parent):
            TDF_Tool.Entry_s(label.Father(), over)
            if above[0] != over.ToCString():
                above = (over.ToCString(), mapped(parent))
            within = above[1].FindIndex(shape)
        held.append((entry.ToCString(), shape.ShapeType().name, mapped(shape).Extent(), within))
        turned = shape.Location().Transformation()
        placed.append([turned.Value(row, column) for row in (1, 2, 3) for column in (1, 2, 3, 4)])
    return held, placed


def records(data: bytes) -> tuple[str | None, list[str]]:
    """An .xbf's writer record, and the key each part's label of its document claims, labels in order."""
    doc = document.read_bytes(data)
    return (document._label_text(doc.Main(), document.WRITER_GUID),
            [claim for label in labels(doc) if (claim := document._label_text(label, document.KEY_GUID))])


class Saved(unittest.TestCase):
    """A document libcad opened from a build's parts, saved by it as an ``.xbf``."""

    def setUp(self) -> None:
        cad._libcad.parts_keep([], canonical=True)

    def test_the_fixtures_hold_what_they_are_for(self) -> None:
        description, keys, written = described(BUILT["turned"][0], "turned")
        parts = [entry for entry in description["order"] if "part" in entry]
        self.assertEqual((len(parts), len(keys)), (3, 2), "two parts of one geometry, a shape and its copy, and a ring")
        self.assertEqual(len({entry["key"] for entry in parts[:2]}), 1, "one key claimed by the two")
        self.assertEqual(len({entry["part"] for entry in parts[:2]}), 1, "and one part named, which libcad keeps apart")
        chains = [component["at"] for entry in description["order"] if "assembly" in entry
                  for component in entry["components"]]
        self.assertTrue(any(power == 2 for chain in chains for _datum, power in chain), "a datum twice over")
        self.assertTrue(any(len(chain) == 3 and chain[0][0] == chain[2][0] for chain in chains))
        for name in ("hinge", "hinged_box_showcase"):
            self.assertIsNotNone(described(BUILT[name][0], name)[0]["mechanism"])
        for name in MODELS:
            recorded = [entry["provenance"] for entry in described(BUILT[name][0], name)[0]["order"] if "part" in entry]
            self.assertTrue(recorded and all(recorded), "the build's record of what made each part's elements")
        for name, (tree, _engine) in BUILT.items():
            # No key of the read-once rule is a canonical key: each rule names a part its own way.
            _description, keys, written = described(tree, name)
            self.assertFalse(set(keys) & {cad._libcad.part_give(data) for data in written.values()}, name)

    def test_a_document_of_parts_is_saved_as_the_xbf_the_build_saved(self) -> None:
        for name, (tree, engine) in BUILT.items():
            with self.subTest(name):
                description, keys, _written = described(tree, name)
                with cad._libcad.open_parts(description) as doc:
                    saved = doc.xbf()
                    made = answers(doc)
                    self.assertEqual(doc.xbf(), saved, "the same bytes, whatever was asked of the document before")
                    self.assertEqual(doc.xbf("9.9.9"), saved, "its writer record is the description's")
                # Everything the engine's file holds but its shapes and placements, byte for byte: every label and
                # what is on it (names, colours, materials, element names, declarations, what made each part, the
                # mechanism, the parameters, the animations, the closure), under the canonical format's writer
                # record and each part's canonical key.
                parts = [entry for entry in description["order"] if "part" in entry]
                self.assertEqual(records(saved), (description["writer"], [entry["key"] for entry in parts]))
                self.assertRegex(description["writer"], r"^cadgen\.engine xbf/10 \(cadgen [0-9A-Za-z.+-]+\)$")
                self.assertEqual(without_shapes(saved), without_shapes(engine, description["writer"], keys))
                # Read by the engine, it is the document of the build's tree: the structure the engine makes of the
                # tree in memory is the one it reads from the file, every number to the canonical form's reach.
                file = _FOLDER / f"{name}.saved.xbf"
                file.write_bytes(saved)
                found, tree_made = document.Loaded(file).structure(), document.tree_structure(tree, file)
                for asked in (found, tree_made):
                    asked.pop("path", None), asked.pop("version", None)
                found, tree_made = (json.loads(json.dumps(asked, sort_keys=True)) for asked in (found, tree_made))
                self.assertEqual(differences(found, tree_made), [])
                # The shapes: the same labels hold the same kinds of shape, of as many sub-shapes, each element's
                # label the same element of its part, placed where the engine's file places it.
                ours, theirs = shapes_of(saved), shapes_of(engine)
                self.assertEqual(ours[0], theirs[0])
                for mine, its in zip(ours[1], theirs[1]):
                    for got, want in zip(mine, its):
                        self.assertAlmostEqual(got, want, delta=1e-9 * max(1.0, abs(want)))
                # And it reads back as the document it was saved from, every claimed key the key of its part.
                with cad._libcad.open(saved, stem=name) as doc:
                    read = answers(doc)
                    self.assertEqual(list(read), list(made))
                    for asked in made:
                        self.assertEqual(read[asked], made[asked], f"{name}: {asked}")
                    structure = json.loads(read["structure"])
                    for at, (entry, part) in enumerate(zip(parts, structure["prototypes"])):
                        self.assertEqual(hashlib.blake2b(read[f"part {at} shape_bytes"], digest_size=16).hexdigest(),
                                         entry["part"], "a part's bytes are the bytes it was given by")
                        if all(other["part"] == entry["key"] for other in parts if other["key"] == entry["key"]):
                            self.assertEqual(part["key"], entry["key"], "a key every part claiming it makes is kept")
                    with self.assertRaisesRegex(cad._libcad.Refused, r"^the document is an \.xbf already"):
                        doc.xbf()

    def test_a_file_of_parts_is_the_file_of_the_document_opened_of_them(self) -> None:
        for name, (tree, _engine) in BUILT.items():
            with self.subTest(name):
                description = described(tree, name)[0]
                with cad._libcad.open_parts(description) as doc:
                    saved = doc.xbf()
                self.assertEqual(cad._libcad.xbf_parts(description), saved)
                self.assertEqual(cad._libcad.xbf_parts(description), saved, "and again, of the model's kept document")
        cad._libcad.parts_keep([], canonical=True)
        description = described(BUILT["fixture"][0], "fixture")[0]
        cad._libcad.parts_keep([], canonical=True)
        with self.assertRaisesRegex(cad._libcad.Refused, r"^the description names \d+ parts? not given: "):
            cad._libcad.xbf_parts(description)

    def test_a_model_s_kept_document_patched_to_each_next_description_saves_the_file_of_that_one(self) -> None:
        # Each description one change past the last, the way a model's builds follow each other: what each saves of
        # its model's kept document is the file a document opened of it alone saves.
        for name, (tree, _engine) in BUILT.items():
            with self.subTest(name):
                first = described(tree, name)[0]
                parts = [at for at, entry in enumerate(first["order"]) if "part" in entry]
                assemblies = [at for at, entry in enumerate(first["order"]) if "assembly" in entry]
                steps = []
                now = json.loads(json.dumps(first))

                def step(said: str, change) -> None:
                    change(now)
                    steps.append((said, json.loads(json.dumps(now))))

                step("the same", lambda d: None)
                step("a part renamed", lambda d: d["order"][parts[-1]].update(name=d["order"][parts[-1]]["name"] + "x"))
                step("what made a part's elements", lambda d: d["order"][parts[0]].update(provenance=None))
                if len(parts) > 1:
                    step("a part of another's geometry", lambda d: d["order"][parts[-1]].update(part=d["order"][parts[0]]["part"]))
                    step("and its own again", lambda d: d["order"][parts[-1]].update(part=first["order"][parts[-1]]["part"]))
                if assemblies and first["order"][assemblies[-1]]["components"]:
                    def moved(d):
                        d["datums"].append([1, 0, 0, 2.5, 0, 1, 0, -1.25, 0, 0, 1, 0.5])
                        component = d["order"][assemblies[-1]]["components"][0]
                        component["at"] = [[len(d["datums"]) - 1, 1], *component["at"]]
                    step("a component moved", moved)
                def named(d):
                    faces = d["order"][parts[0]].setdefault("faces", {})
                    faces["names"] = ["named", *(faces.get("names") or [None])[1:]]
                step("a face named", named)
                step("a part painted a colour no other part is", lambda d: d["order"][parts[0]].update(color=[0.25, 0.5, 0.75, 1.0]))
                # A colour within the kernel's colour tolerance of one the document holds is that colour's label: one
                # label for the two, the first's, and the second's alone once the first is gone.
                step("a face painted a colour within tolerance of its part's",
                     lambda d: d["order"][parts[0]]["faces"].update(colors=[[1, [0.25003, 0.50002, 0.75, 1.0]]]))
                step("and its part's colour gone", lambda d: d["order"][parts[0]].update(color=None))
                if first["materials"]:
                    def material(d):
                        # A material no part had, listed first: every one is numbered anew, the parts' records alike.
                        record = json.loads(d["materials"][0])
                        record["material"]["name"] = f"{record['material']['name']} anew"
                        d["materials"].insert(0, json.dumps(record, sort_keys=True, separators=(",", ":")))
                        for entry in d["order"]:
                            if entry.get("material") is not None:
                                entry["material"] += 1
                            for row in (entry.get("faces") or {}).get("materials") or []:
                                row[1] += 1
                        d["order"][parts[-1]]["material"] = 0
                    step("a part of a material no other part is, listed first", material)
                    step("no material on that part", lambda d: d["order"][parts[-1]].update(material=None))
                step("its writer another release's", lambda d: d.update(writer=d["writer"].replace("(cadgen ", "(cadgen 0.")))
                if first.get("closure") is not None:
                    step("another closure", lambda d: d.update(closure=d["closure"] + "\n"))
                if first.get("mechanism") is not None:
                    step("no mechanism", lambda d: d.update(mechanism=None))
                    step("the mechanism again", lambda d: d.update(mechanism=first["mechanism"]))
                step("the first", lambda d: (d.clear(), d.update(json.loads(json.dumps(first)))))
                for said, description in steps:
                    with cad._libcad.open_parts(description) as doc:
                        whole = doc.xbf()
                    self.assertEqual(cad._libcad.xbf_parts(description), whole, f"{name}: {said}")

    def test_a_file_s_document_writes_one_step_however_often_asked_and_keeps_its_materials(self) -> None:
        # The kernel's STEP writer asks the document for tools, and makes the ones it lacks; what it made is cleared
        # after, what the document held (its materials among them) is not: the second and third STEP are the first,
        # and what is asked after them carries the materials it did before.
        for name in ("fixture", "turned"):
            tree, engine = BUILT[name]
            with cad._libcad.open_parts(described(tree, name)[0]) as made:
                saved = made.xbf()
            for which, data in (("the engine's file", engine), ("the library's file", saved)):
                with self.subTest(name=name, file=which):
                    with cad._libcad.open(data, stem=name) as fresh:
                        structure, glb = fresh.structure(), fresh.export("glb")
                    self.assertTrue(any(part["material"] for part in json.loads(structure)["prototypes"]))
                    with cad._libcad.open(data, stem=name) as doc:
                        first = doc.export("step")
                        self.assertEqual(doc.export("step"), first)
                        self.assertEqual(doc.export("step"), first)
                        self.assertEqual(doc.structure(), structure)
                        self.assertEqual(doc.export("glb"), glb)

    def test_a_document_of_parts_of_the_other_rule_is_not_written(self) -> None:
        self.addCleanup(cad._libcad.parts_keep, [])
        tree, engine = BUILT["fixture"]
        # The engine's description, its parts named by their keys under the read-once rule, as its writer record says.
        description, givers = document.describe(tree, "fixture")
        keys = {key: cad._libcad.part_give(give()) for key, give in givers.items()}
        description["writer"] = re.sub(r"xbf/[0-9]+", "xbf/9", description["writer"])
        for entry in description["order"]:
            if "part" in entry:
                entry["part"], entry["key"] = keys[entry["part"]], keys.get(entry["key"], entry["key"])
        refusals = []
        with cad._libcad.open(engine, stem="fixture") as read, cad._libcad.open_parts(description) as made:
            for doc in (read, made):
                with self.assertRaises(cad._libcad.Refused) as refused:
                    doc.xbf()
                refusals.append(str(refused.exception))
        self.assertEqual(refusals[0], refusals[1])
        self.assertRegex(refusals[0], r"^the document is an \.xbf already: .* not written again$")
        with self.assertRaisesRegex(cad._libcad.Refused, r"^the description's parts are keyed by the read-once rule: "):
            cad._libcad.xbf_parts(description)


class Generations(unittest.TestCase):
    """A build's document through generations of parts given, a document saved and its file read."""

    def setUp(self) -> None:
        cad._libcad.parts_keep([], canonical=True)

    def same(self, got: dict[str, bytes], want: dict[str, bytes], where: str) -> None:
        self.assertEqual(list(got), list(want), where)
        for asked in want:
            self.assertEqual(got[asked], want[asked], f"{where}: {asked}")

    def test_three_generations_hold_every_key_and_answer_the_same_bytes_from_parts_and_from_the_file(self) -> None:
        for name, (tree, _engine) in BUILT.items():
            with self.subTest(name):
                cad._libcad.parts_keep([], canonical=True)
                description, _keys, _written = described(tree, name)
                named = [entry["part"] for entry in description["order"] if "part" in entry]
                with cad._libcad.open_parts(description) as doc:
                    first, saved = answers(doc), doc.xbf()
                self.assertEqual([hashlib.blake2b(first[f"part {at} shape_bytes"], digest_size=16).hexdigest()
                                  for at in range(len(named))], named)
                for generation in (1, 2, 3):
                    # The generation's file, read: what its document of parts answered, its STEP and its meshes too.
                    with cad._libcad.open(saved, stem=name) as doc:
                        read = answers(doc)
                    self.same(read, first, f"{name}: the file of generation {generation}")
                    # Every part's bytes as the file holds them, given to a library that kept none: the same keys.
                    held = [read[f"part {at} shape_bytes"] for at in range(len(named))]
                    self.assertEqual(cad._libcad.parts_keep([], canonical=True), len(set(named)))
                    self.assertEqual([cad._libcad.part_give(data, canonical=True) for data in held], named,
                                     f"{name}: the keys of generation {generation + 1}")
                    # The next generation: the document of those parts, and its file, which is the same file.
                    with cad._libcad.open_parts(description) as doc:
                        self.same(answers(doc), first, f"{name}: the parts of generation {generation + 1}")
                        again = doc.xbf()
                    self.assertEqual(again, saved, f"{name}: the file of generation {generation + 1}")
                    saved = again

    def test_a_saved_file_the_kernel_read_and_saved_again_opens_to_every_key_it_claims(self) -> None:
        for name, (tree, _engine) in BUILT.items():
            with self.subTest(name):
                description, _keys, _written = described(tree, name)
                with cad._libcad.open_parts(description) as doc:
                    first, saved = answers(doc), doc.xbf()
                again = saved
                for times in (1, 2, 3):
                    # The kernel's own reader and writer, as the engine reads a document and saves one: whatever
                    # they move in the file's numbers, the document libcad opens of it is the same.
                    again = kernel_bytes(document.read_bytes(again))
                    self.assertEqual(records(again), records(saved), "the writer record and every claimed key kept")
                    with cad._libcad.open(again, stem=name) as doc:
                        self.same(answers(doc), first, f"{name}: read and saved by the kernel {times} times")

    def test_a_part_s_canonical_bytes_the_kernel_read_ten_times_more_are_given_by_the_same_key(self) -> None:
        # Each part given once as the build wrote it, its canonical bytes taken back from the document opened of it,
        # those read ten times more by the kernel and given again after each: the same key. (Bytes the library never
        # made canonical are not held to this: a number of them within a read's reach of a grid edge moves at a
        # chance of about one in ten thousand.)
        from cad._engine.mesh import _write, read_shape

        for name, (tree, _engine) in BUILT.items():
            description, _keys, _written = described(tree, name)
            with cad._libcad.open_parts(description) as doc:
                held = {entry["part"]: doc.shape_bytes(at) for at, entry in
                        enumerate(entry for entry in description["order"] if "part" in entry)}
            for key, data in held.items():
                with self.subTest(name=name, part=key):
                    self.assertEqual(hashlib.blake2b(data, digest_size=16).hexdigest(), key)
                    seen = data
                    for times in range(1, 11):
                        seen = _write(read_shape(seen))
                        self.assertEqual(cad._libcad.part_give(seen, canonical=True), key, f"read {times} times more")


if __name__ == "__main__":
    unittest.main()
