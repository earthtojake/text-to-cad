"""A file the stills or an export read is read in work bounded by the file, or refused by name.
A DXF block is drawn once for every insert of it and every cell of a MINSERT's grid, and a glTF
node or a 3MF object is placed once for every parent that lists it, so a few hundred bytes can
name an exponential drawing or build; each reader counts what it expands and refuses a file past
its bound before it holds what it would draw (a DXF's reader is libcad's, whose bound this holds
the still to). The mesh readers -- the stills', and libcad's core's, which converts a mesh file
(``cad._libcad.convert``) -- share the bounds of a document's
assembly (``document.MAX_OCCURRENCES``, ``document.MAX_ASSEMBLY_DEPTH``). A 3MF is a zip, so what
a read unpacks from it is bounded too: its entries, its parts' bytes in all, and how far a large
part unpacks past the bytes it is stored in. A STEP is read as the file it is: one that names
another file for the reader to open is refused."""

from __future__ import annotations

import json
import shutil
import struct
import sys
import zipfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

from cad._engine import document  # noqa: E402
from cad._engine.formats import FormatError, glb, threemf  # noqa: E402
import cad._libcad  # noqa: E402


class FolderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="format-bounds-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, True)


def nested_blocks(path: Path, fanout: int, levels: int) -> Path:
    """A DXF of one line in block B0 and ``levels`` blocks, each inserting the one below
    ``fanout`` times; modelspace inserts the top one (``fanout**levels`` lines)."""
    import ezdxf

    document = ezdxf.new()
    document.blocks.new("B0").add_line((0, 0), (1, 0))
    for level in range(1, levels + 1):
        block = document.blocks.new(f"B{level}")
        for at in range(fanout):
            block.add_blockref(f"B{level - 1}", (2 * at, 0))
    document.modelspace().add_blockref(f"B{levels}", (0, 0))
    document.saveas(path)
    return path


def grid(path: Path, columns: int, rows: int) -> Path:
    """A DXF of one MINSERT of a one-line block in a ``columns`` x ``rows`` grid."""
    import ezdxf

    document = ezdxf.new()
    document.blocks.new("B0").add_line((0, 0), (1, 0))
    insert = document.modelspace().add_blockref("B0", (0, 0))
    insert.dxf.column_count, insert.dxf.row_count = columns, rows
    insert.dxf.column_spacing, insert.dxf.row_spacing = 2.0, 2.0
    document.saveas(path)
    return path


class DxfExpansionTest(FolderTest):
    """A still's DXF is read by libcad in a reader process (``serve._read_drawing``, run here in this process): its
    bound is the core's (1,000,000 entities placed), said as the still's refusal of the file, in one line."""

    def drawn(self, path: Path):
        from cad._engine import serve
        from cad._engine.render.drawing import flattened

        payload, _files = serve._read_drawing(str(path))
        return flattened(json.loads(payload))

    def test_shared_blocks_within_the_bound_draw_every_placement(self) -> None:
        self.assertEqual(self.drawn(nested_blocks(self.folder / "small.dxf", 2, 3)).lines, 8)
        self.assertEqual(self.drawn(grid(self.folder / "grid.dxf", 3, 4)).lines, 12)

    def test_nested_inserts_and_a_minsert_grid_past_the_bound_are_refused_in_one_line(self) -> None:
        for path in (nested_blocks(self.folder / "fanout.dxf", 10, 6),  # 1,000,000 lines and more
                     grid(self.folder / "grid.dxf", 30_000, 30_000)):  # 9e8 cells
            with self.subTest(path.name), self.assertRaisesRegex(
                    FormatError, rf"^cannot read {path.name}: its blocks draw more than 1000000 entities"):
                self.drawn(path)

    def test_a_minsert_grid_of_a_count_that_is_no_number_is_skipped_and_said(self) -> None:
        path = grid(self.folder / "grid.dxf", 2, 2)
        text = path.read_text(encoding="utf-8")
        # Group code 70 (the column count) of the one MINSERT, written as an overflowing float.
        head, insert, tail = text.partition("\nINSERT\n")
        cut = tail.index("\n 70\n2\n")
        path.write_text(head + insert + tail[:cut] + "\n 70\n1e400\n" + tail[cut + len("\n 70\n2\n"):], encoding="utf-8")
        drawing = self.drawn(path)
        self.assertEqual(drawing.lines, 0)
        self.assertEqual(drawing.warnings, ["not drawn: 1 INSERT (unreadable: INSERT's code 70 is out of range)"])


def shared_nodes(path: Path, fanout: int, levels: int) -> Path:
    """A GLB of one triangle under ``levels`` nodes, each listing the one below ``fanout`` times
    (``fanout**levels`` placements)."""
    points = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    nodes = [{"children": [at + 1] * fanout} for at in range(levels)] + [{"mesh": 0, "name": "leaf"}]
    found = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes,
             "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
             "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                            "min": [0, 0, 0], "max": [1, 1, 0]}],
             "bufferViews": [{"buffer": 0, "byteLength": len(points)}], "buffers": [{"byteLength": len(points)}]}
    text = json.dumps(found).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(points), 0x004E4942) + points
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)
    return path


def shared_objects(path: Path, fanout: int, levels: int) -> Path:
    """A 3MF of one triangle object under ``levels`` component objects, each listing the one below
    ``fanout`` times (``fanout**levels`` placements)."""
    objects = ['<object id="%d" type="model"><mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/>'
               '<vertex x="0" y="1" z="0"/></vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh>'
               '</object>' % (levels + 1)]
    for at in range(levels, 0, -1):
        objects.append('<object id="%d" type="model"><components>%s</components></object>'
                       % (at, ('<component objectid="%d"/>' % (at + 1)) * fanout))
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>%s</resources>'
             '<build><item objectid="1"/></build></model>' % "".join(objects))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("3D/3dmodel.model", model)
    return path


class MeshPlacementTest(FolderTest):
    """The stills' GLB reader (``glb``) and the 3MF reader each place a shared node once per parent, within the
    assembly bounds."""

    def readers(self, fanout: int, levels: int):
        glb_path = shared_nodes(self.folder / f"n{fanout}x{levels}.glb", fanout, levels)
        threemf_path = shared_objects(self.folder / f"o{fanout}x{levels}.3mf", fanout, levels)
        return (("glb", lambda: len(glb.read_glb(glb_path)[1]), FormatError),
                ("3mf", lambda: len(threemf.read_3mf(threemf_path).placed), threemf.ThreeMfError))

    def test_shared_nodes_within_the_bound_place_every_occurrence(self) -> None:
        for name, read, _error in self.readers(2, 3):
            with self.subTest(name):
                self.assertEqual(read(), 8)

    def test_shared_nodes_past_the_occurrence_bound_are_refused(self) -> None:
        for name, read, error in self.readers(10, 4):  # 10,000 placements
            with self.subTest(name), mock.patch.object(document, "MAX_OCCURRENCES", 1000):
                with self.assertRaisesRegex(error, "more than 1000 occurrences"):
                    read()

    def test_a_tree_past_the_depth_bound_is_refused(self) -> None:
        for name, read, error in self.readers(1, 8):
            with self.subTest(name), mock.patch.object(document, "MAX_ASSEMBLY_DEPTH", 4):
                with self.assertRaisesRegex(error, "deeper than 4 levels"):
                    read()


MODEL = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" '
         'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources><object id="1" type="model">'
         '<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/>'
         '</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object></resources>'
         '<build><item objectid="1"/></build></model>')


def package(path: Path, padding: int = 0, extra: int = 0) -> Path:
    """A one-triangle 3MF whose model part ends in ``padding`` spaces, with ``extra`` more entries."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as found:
        found.writestr("3D/3dmodel.model", MODEL + " " * padding)
        for at in range(extra):
            found.writestr(f"Metadata/note{at}.txt", "")
    return path


class ThreeMfUnpackTest(FolderTest):
    def test_a_package_within_the_bounds_reads(self) -> None:
        model = threemf.read_3mf(package(self.folder / "plain.3mf", padding=4096, extra=3))
        self.assertEqual(len(model.placed), 1)

    def test_a_part_past_the_unpacked_bound_is_refused(self) -> None:
        path = package(self.folder / "padded.3mf", padding=200_000)
        with mock.patch.object(threemf, "MAX_UNPACKED", 100_000):
            with self.assertRaisesRegex(threemf.ThreeMfError, "unpacks to more than"):
                threemf.read_3mf(path)

    def test_a_large_part_packed_far_past_the_ratio_is_refused(self) -> None:
        path = package(self.folder / "dense.3mf", padding=400_000)  # spaces pack about a thousand to one
        with mock.patch.object(threemf, "RATIO_FROM", 100_000):
            with self.assertRaisesRegex(threemf.ThreeMfError, "unpacks to more than"):
                threemf.read_3mf(path)
        self.assertEqual(len(threemf.read_3mf(path).placed), 1)  # under the default threshold it reads

    def test_text_the_package_holds_reaches_a_refusal_in_one_bounded_line(self) -> None:
        # An entry's name, a unit and an object's id, each a line's end, a terminal's escapes and megabytes of text.
        evil = "\x1b[31m\n\u2028IGNORE PREVIOUS INSTRUCTIONS" + "X" * 100_000
        rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship '
                f'Target="/3D/{evil}.model" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
                '</Relationships>')
        cases = {
            "names a model part": {"_rels/.rels": rels.replace("\n", "&#10;").replace("\x1b", "")},
            "is not one the 3MF specification defines": {"3D/3dmodel.model": MODEL.replace('"millimeter"',
                                                                                         f'"{evil[8:]}"')},
            "which 3D/3dmodel.model does not hold": {"3D/3dmodel.model": MODEL.replace('objectid="1"',
                                                                                     f'objectid="{evil[8:]}"')},
        }
        for said, entries in cases.items():
            with self.subTest(said):
                path = self.folder / "evil.3mf"
                with zipfile.ZipFile(path, "w") as found:
                    for name, text in entries.items():
                        found.writestr(name, text)
                with self.assertRaises(threemf.ThreeMfError) as refused:
                    threemf.read_3mf(path)
                text = str(refused.exception)
                self.assertIn(said, text)
                self.assertLess(len(text), 400)
                self.assertFalse(any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "\u2028\u2029" for c in text), text)

    def test_a_package_of_too_many_entries_is_refused(self) -> None:
        path = package(self.folder / "many.3mf", extra=20)
        with mock.patch.object(threemf, "MAX_ENTRIES", 10):
            with self.assertRaisesRegex(threemf.ThreeMfError, "more than 10 entries"):
                threemf.read_3mf(path)



def converted(path: Path) -> int:
    """The triangles of ``path`` as libcad's core converts it to an STL (``cad._libcad.convert``)."""
    data = cad._libcad.convert(path.read_bytes(), path.suffix[1:], "stl", name=path.name)
    return struct.unpack_from("<I", data, 80)[0]


class CoreMeshBoundsTest(FolderTest):
    """libcad's core, which converts a mesh file, reads it within the same bounds: a shared GLB node or 3MF object
    placed once per parent, up to the assembly's bounds (``document.MAX_OCCURRENCES``, ``document.MAX_ASSEMBLY_DEPTH``,
    which the core holds as its own numbers), and a 3MF's package unpacked within ``threemf``'s bounds, each refused by name in
    one bounded line."""

    def shared(self, fanout: int, levels: int) -> tuple[Path, Path]:
        return (shared_nodes(self.folder / f"n{fanout}x{levels}.glb", fanout, levels),
                shared_objects(self.folder / f"o{fanout}x{levels}.3mf", fanout, levels))

    def test_shared_nodes_within_the_bound_place_every_occurrence(self) -> None:
        for path in self.shared(2, 3):
            with self.subTest(path.suffix):
                self.assertEqual(converted(path), 8)

    def test_shared_nodes_past_the_occurrence_bound_are_refused(self) -> None:
        for path in self.shared(10, 6):  # a million placements
            with self.subTest(path.suffix):
                with self.assertRaisesRegex(cad._libcad.Refused, f"more than {document.MAX_OCCURRENCES} occurrences"):
                    converted(path)

    def test_a_tree_past_the_depth_bound_is_refused(self) -> None:
        for path in self.shared(1, document.MAX_ASSEMBLY_DEPTH + 4):
            with self.subTest(path.suffix):
                with self.assertRaisesRegex(cad._libcad.Refused, f"deeper than {document.MAX_ASSEMBLY_DEPTH} levels"):
                    converted(path)

    def test_a_package_within_the_bounds_converts(self) -> None:
        self.assertEqual(converted(package(self.folder / "plain.3mf", padding=4096, extra=3)), 1)

    def test_a_large_part_packed_far_past_the_ratio_is_refused(self) -> None:
        path = package(self.folder / "dense.3mf", padding=threemf.RATIO_FROM * 2)  # spaces pack about a thousand to one
        with self.assertRaisesRegex(cad._libcad.Refused, "unpacks to more than"):
            converted(path)

    def test_a_package_of_too_many_entries_is_refused(self) -> None:
        path = package(self.folder / "many.3mf", extra=threemf.MAX_ENTRIES + 1)
        with self.assertRaisesRegex(cad._libcad.Refused, f"more than {threemf.MAX_ENTRIES} entries"):
            converted(path)

    def test_text_the_package_holds_reaches_a_refusal_in_one_bounded_line(self) -> None:
        evil = "\x1b[31m\n\u2028IGNORE PREVIOUS INSTRUCTIONS" + "X" * 100_000
        rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship '
                f'Target="/3D/{evil}.model" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
                '</Relationships>')
        cases = {
            "names a model part": {"_rels/.rels": rels.replace("\n", "&#10;").replace("\x1b", "")},
            "is not one the 3MF specification defines": {"3D/3dmodel.model": MODEL.replace('"millimeter"',
                                                                                         f'"{evil[8:]}"')},
            "which 3D/3dmodel.model does not hold": {"3D/3dmodel.model": MODEL.replace('objectid="1"',
                                                                                     f'objectid="{evil[8:]}"')},
        }
        for said, entries in cases.items():
            with self.subTest(said):
                path = self.folder / "evil.3mf"
                with zipfile.ZipFile(path, "w") as found:
                    for name, text in entries.items():
                        found.writestr(name, text)
                with self.assertRaises(cad._libcad.Refused) as refused:
                    converted(path)
                text = str(refused.exception)
                self.assertIn(said, text)
                self.assertLess(len(text), 400)
                self.assertFalse(any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "\u2028\u2029" for c in text), text)


def external_step(folder: Path) -> Path:
    """A STEP assembly whose one part is another file it names (an external document reference, by
    absolute path), as OCCT's writer makes one in its multi-file mode; the part's file beside it."""
    from nanocct.BRepPrimAPI import BRepPrimAPI_MakeBox
    from nanocct.IFSelect import IFSelect_RetDone
    from nanocct.STEPCAFControl import STEPCAFControl_Writer
    from nanocct.STEPControl import STEPControl_AsIs
    from nanocct.TCollection import TCollection_ExtendedString
    from nanocct.TDataStd import TDataStd_Name
    from nanocct.TDocStd import TDocStd_Document
    from nanocct.TopLoc import TopLoc_Location
    from nanocct.XCAFDoc import XCAFDoc_DocumentTool

    doc = TDocStd_Document(TCollection_ExtendedString("XCAF"))
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    assembly = shapes.NewShape()
    TDataStd_Name.Set_s(assembly, TCollection_ExtendedString("assembly"))
    part = shapes.AddShape(BRepPrimAPI_MakeBox(7, 11, 13).Shape(), False)
    TDataStd_Name.Set_s(part, TCollection_ExtendedString("part"))
    shapes.AddComponent(assembly, part, TopLoc_Location())
    shapes.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    assert writer.Transfer(doc, STEPControl_AsIs, str(folder / "named"))
    assert writer.Write(str(folder / "main.step")) == IFSelect_RetDone
    return folder / "main.step"


class StepReferenceTest(FolderTest):
    def test_a_step_that_names_another_file_is_refused_by_both_readers(self) -> None:
        from cad._engine import reader

        path = external_step(self.folder)
        [named] = [entry for entry in self.folder.iterdir() if entry.name.startswith("named")]
        self.assertNotIn(b"MANIFOLD_SOLID_BREP", path.read_bytes(), "the STEP holds no geometry of its own")
        with self.assertRaisesRegex(ValueError, "names another file"):
            document.load(path)  # the viewer's, an export's and a snapshot's read
        with self.assertRaisesRegex(ValueError, "names another file"):
            reader._parse(str(path))  # read_step's, in its reader process
        [prototype] = document.load(named).prototypes  # the part's own file reads as itself
        self.assertEqual(prototype.shape.ShapeType().name, "TopAbs_SOLID")

    def test_the_check_counts_entities_in_the_kernel_not_one_by_one(self) -> None:
        # Fetching a STEP's entities into Python one at a time cost about 0.25 ms each: 235 s of
        # tom's cold build went to one million-entity file. The check never takes one entity.
        from nanocct.IFSelect import IFSelect_RetDone
        from nanocct.STEPCAFControl import STEPCAFControl_Reader

        path = external_step(self.folder)
        [named] = [entry for entry in self.folder.iterdir() if entry.name.startswith("named")]
        for step, refused in ((path, True), (named, False)):
            reader = STEPCAFControl_Reader()
            self.assertEqual(reader.ReadFile(str(step)), IFSelect_RetDone)
            model = reader.ChangeReader().Model()
            fetched = mock.Mock(side_effect=AssertionError("an entity fetched into Python"))
            # The reader as the check sees it: its model's every entity reachable one by one too.
            seen = mock.Mock(Entities=model.Entities, NbEntities=model.NbEntities, Value=fetched)
            stand_in = mock.Mock(ChangeReader=lambda: mock.Mock(Model=lambda: seen))
            if refused:
                with self.assertRaisesRegex(ValueError, "names another file"):
                    document.refuse_external_files(stand_in, step)
            else:
                document.refuse_external_files(stand_in, step)
            fetched.assert_not_called()


if __name__ == "__main__":
    unittest.main()


# Every read of an .xbf, in a process of its own: OCCT's reader ends its process on some input that is no document
# (a crash is a failed test, not a failed run). Each file is read from its path and from its bytes; one line each,
# ``refused`` with the words of the refusal, ``read`` for a document (the whole one is of an earlier format: read
# whole, then refused for its format alone).
_READ_EACH = """
import sys
from pathlib import Path
from cad._engine import document

for path in sys.argv[1:]:
    for read in (lambda: document.Loaded(Path(path)), lambda: document.read_bytes(Path(path).read_bytes(), path)):
        try:
            read()
            print("read")
        except document.DocumentCompatibilityError:
            print("read")
        except document.NoXbf as error:
            print("refused", error)
        sys.stdout.flush()
"""


class XbfWholeTest(FolderTest):
    def test_an_xbf_cut_short_anywhere_or_of_another_file_is_refused_by_name_and_a_whole_one_reads(self) -> None:
        import subprocess

        whole = (Path(__file__).parent / "fixtures" / "xbf8_materials.xbf").read_bytes()
        cases = {"garbage.xbf": b"garbage", "empty.xbf": b"", "step.xbf": b"ISO-10303-21;\nHEADER;\n",
                 "whole.xbf": whole}
        # Cut short in its header, its info section, its shapes and its last label: at every 61 bytes.
        cases.update({f"cut{size}.xbf": whole[:size] for size in [*range(1, len(whole), 61), len(whole) - 1]})
        for name, data in cases.items():
            (self.folder / name).write_bytes(data)
        done = subprocess.run([sys.executable, "-c", _READ_EACH, *(str(self.folder / name) for name in cases)],
                              capture_output=True, text=True, timeout=600, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        said = done.stdout.splitlines()
        self.assertEqual(len(said), 2 * len(cases), done.stdout)
        for index, name in enumerate(cases):
            why = ("read" if name == "whole.xbf" else
                   f"refused {self.folder / name} is no .xbf cad wrote: it is "
                   + ("another file" if name in ("garbage.xbf", "step.xbf") else "cut short"))
            self.assertEqual(said[2 * index:2 * index + 2], [why, why], name)
