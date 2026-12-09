"""The document types' implementations (``cad._documents``): every type's registry entry names a class of the one
interface, ``of`` finds it by the type's id, an alias of it or the kind the API names it by, one object a type, and
``cad.<type>._type`` is that object; the package imports every family's module, and with them no viewer, no kernel
and no numpy; and a type that says nothing answers as one file nothing is made of."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from pkgutil import resolve_name

from tests.python.support.paths import REPO_ROOT, SOURCE_PATH, add_sources

add_sources()

from cad import _documents  # noqa: E402
from cad._documents import BACKEND, PAGE, PICTURE_SIZE, Refused, Source, Type, of  # noqa: E402
from cad.registry import ALIASES, DOCUMENT_TYPES, DocumentTypeEntry  # noqa: E402


class EveryTypeHasAnImplementation(unittest.TestCase):
    def test_each_entry_names_a_class_of_the_interface(self) -> None:
        for entry in DOCUMENT_TYPES.values():
            with self.subTest(type=entry.id):
                found = resolve_name(entry.implementation)
                self.assertTrue(issubclass(found, Type), entry.implementation)
                self.assertTrue(entry.implementation.startswith("cad._documents."), "the commands' side's package")
                self.assertIs(type(of(entry.id)), found)
                self.assertIs(of(entry.id).entry, entry)

    def test_a_type_is_one_object_by_every_name_it_has(self) -> None:
        import cad

        for entry in DOCUMENT_TYPES.values():
            with self.subTest(type=entry.id):
                self.assertIs(of(entry.wire), of(entry.id))
                self.assertIs(getattr(cad, entry.id)._type, of(entry.id))
        for alias, named in ALIASES.items():
            self.assertIs(of(alias), of(named))

    def test_what_names_no_type_is_refused(self) -> None:
        for kind in ("pdf", "", None, 3):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "is no kind of document"):
                of(kind)

    def test_an_entry_names_its_implementation_and_its_noun(self) -> None:
        given = ("part", "Part", "a part", (".part",), "application/octet-stream", "mesh", ("triangles",), ())
        with self.assertRaisesRegex(ValueError, "module:Class"):
            DocumentTypeEntry(*given, noun="a part")
        with self.assertRaisesRegex(ValueError, "module:Class"):
            DocumentTypeEntry(*given, implementation="cad._documents.mesh", noun="a part")
        with self.assertRaisesRegex(ValueError, "noun"):
            DocumentTypeEntry(*given, implementation="cad._documents.mesh:MeshFile")

    def test_a_type_s_noun_is_what_a_share_s_lines_call_it(self) -> None:
        from cad._share import sharing

        self.assertEqual({entry.id: entry.noun for entry in DOCUMENT_TYPES.values()}, sharing.KIND_WORDS)

    def test_the_package_imports_every_family_and_nothing_heavy(self) -> None:
        # A program that carries what it imports (the hosted service's function) carries every implementation, and
        # a type's methods import what they run only as they run.
        code = ("import json, sys\nimport cad._documents\n"
                "print(json.dumps(sorted(name for name in sys.modules if name.partition('.')[0] in "
                "('cad', 'numpy', 'OCP', 'build123d'))))\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO_ROOT,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.assertEqual(done.returncode, 0, done.stderr)
        loaded = json.loads(done.stdout.strip().splitlines()[-1])
        for entry in DOCUMENT_TYPES.values():
            self.assertIn(entry.implementation.partition(":")[0], loaded)
        self.assertEqual([name for name in loaded if name.partition(".")[0] != "cad"
                          or name.startswith(("cad._viewer", "cad._cli", "cad._share", "cad._mcp"))], [])


class ATypeThatSaysNothing(unittest.TestCase):
    """``Type``'s own answers: a type that is one file nothing is made of."""

    def setUp(self) -> None:
        self.plain = Type(DOCUMENT_TYPES["stl"])
        folder = tempfile.TemporaryDirectory(prefix="cad-documents-")
        self.addCleanup(folder.cleanup)
        self.path = Path(os.path.realpath(folder.name)) / "part.stl"
        self.path.write_bytes(b"solid")
        (self.path.parent / "beside.bin").write_bytes(b"\0")

    def test_its_files_are_its_own_file(self) -> None:
        found = self.plain.files(str(self.path))
        self.assertEqual([(name, path) for name, path, _version in found.files], [("part.stl", str(self.path))])
        self.assertEqual((found.facts, found.looked), ({}, (str(self.path),)))
        self.assertEqual(found.version, _documents.base.together(found.files))
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.plain.files(str(self.path))

    def test_nothing_is_made_drawn_or_exported_of_it(self) -> None:
        source = Source(self.path)

        def ask(*_asked):  # pragma: no cover - never asked
            raise AssertionError("nothing asks a reader of it")

        self.assertEqual(self.plain.artifacts(), ())
        self.assertIsNone(self.plain.pictured())
        self.assertIsNone(self.plain.picture(source, ask))
        self.assertIsNone(self.plain.count(b'{"instances": [1, 2]}'))
        self.assertEqual(self.plain.exports(), ())
        self.assertFalse(self.plain.own("stl"))
        with self.assertRaisesRegex(ValueError, "exported as nothing"):
            self.plain.export(source, "glb", ask)
        self.assertIsNone(self.plain.closure(str(self.path)))
        self.assertIsNone(self.plain.source(str(self.path)))
        self.assertFalse(self.plain.asset("part.stl"))
        self.assertIsNone(self.plain.parameters(source, None))
        self.assertEqual(self.plain.apps(), ())
        self.assertIsNone(self.plain.remote_options("export"))


PNG = b"\x89PNG\r\n\x1a\n and the rest of a picture"


class WhatIsMadeOfAFileTheEngineReads(unittest.TestCase):
    """A picture and an export, each asked of the file's reader through what the backend gives (``Ask``)."""

    def setUp(self) -> None:
        self.asked: list[tuple[Path, dict]] = []
        self.answer: tuple[dict, bytes] | None = ({"done": {"lengths": [len(PNG)]}}, PNG + b"what follows it")

    def ask(self, path: Path, request: dict, _told) -> tuple[dict, bytes] | None:
        self.asked.append((path, request))
        return self.answer

    def test_the_backend_s_picture_is_one_still_of_the_file(self) -> None:
        from cad._engine.snapshot import Still

        for type_id in ("xbf", "step", "stl", "glb", "threemf", "dxf", "urdf", "srdf"):
            with self.subTest(type=type_id):
                path = Path(f"part{DOCUMENT_TYPES[type_id].suffix}")
                self.assertEqual(of(type_id).pictured(), BACKEND)
                self.assertEqual(of(type_id).picture(Source(path), self.ask), PNG)
                # The home card's size, the model on nothing and a drawing on its paper.
                still = Still(size=PICTURE_SIZE, transparent=type_id != "dxf").as_json()
                self.assertEqual(self.asked[-1], (path, {"op": "snapshot", "stills": [still]}))

    def test_a_picture_that_was_not_drawn_is_none(self) -> None:
        for answer in (None, ({"failed": "it could not be read", "code": "refused"}, b""),
                       ({"done": {"lengths": []}}, b""), ({"done": {"lengths": [4]}}, b"JFIF")):
            with self.subTest(answer=answer):
                self.answer = answer
                self.assertIsNone(of("step").picture(Source(Path("part.step")), self.ask))

    def test_a_page_s_picture_and_no_picture_ask_no_reader(self) -> None:
        for type_id, by in (("kicad_pcb", PAGE), ("kicad_sch", PAGE), ("gsl", None)):
            with self.subTest(type=type_id):
                self.assertEqual(of(type_id).pictured(), by)
                self.assertIsNone(of(type_id).picture(Source(Path("part")), self.ask))
        self.assertEqual(self.asked, [])

    def test_a_kernel_document_s_parts_are_counted_from_its_structure(self) -> None:
        structure = json.dumps({"instances": [{}, {}, {}]}).encode()
        for type_id in DOCUMENT_TYPES:
            with self.subTest(type=type_id):
                self.assertEqual(of(type_id).count(structure), 3 if type_id in ("xbf", "step") else None)
        for said in (None, b"", b"not JSON", b"[]", b'{"instances": 3}'):
            with self.subTest(structure=said):
                self.assertIsNone(of("xbf").count(said))

    def test_an_export_is_the_reader_s_writing_of_the_file(self) -> None:
        data = b"the bytes cad export writes"
        self.answer = ({"done": {"rows": [{"length": len(data)}]}}, data)
        path = Path("parts") / "plate.step"
        self.assertEqual(of("step").export(Source(path), "threemf", self.ask), data)
        self.assertEqual(self.asked, [(path, {"op": "export", "destinations": ["plate.3mf"]})])
        self.assertEqual(of("stl").export(Source(Path("plate.stl")), "glb", self.ask), data)
        self.assertEqual(self.asked[-1][1], {"op": "export", "destinations": ["plate.glb"]})

    def test_an_export_its_reader_refuses_or_fails_says_so(self) -> None:
        source = Source(Path("plate.step"))
        self.answer = ({"failed": "the file holds no shape", "code": "refused"}, b"")
        with self.assertRaises(Refused) as refused:
            of("step").export(source, "glb", self.ask)
        self.assertEqual((refused.exception.error, refused.exception.hint),
                         ("the file holds no shape", "fix the file, or export it with cad export to see why"))
        for answer, said in ((({"failed": "it went", "code": "error"}, b""), "the document's reader failed:\nit went"),
                             (({"done": {"rows": []}}, b""), "the document's reader answered no export"),
                             (({"done": {"rows": [{"length": 9}]}}, b"short"), "the document's reader answered no export"),
                             (None, "the document's reader failed:\nno reader could read the document")):
            with self.subTest(answer=answer):
                self.answer = answer
                with self.assertRaises(RuntimeError) as failed:
                    of("step").export(source, "glb", self.ask)
                self.assertEqual(str(failed.exception), said)

    def test_only_what_a_type_is_exported_as_is_written(self) -> None:
        for type_id, format in (("step", "dxf"), ("step", "step"), ("xbf", "xbf"), ("stl", "stl"), ("stl", "step"),
                                ("dxf", "step"), ("urdf", "glb"), ("kicad_pcb", "step"), ("gsl", "stl")):
            with self.subTest(type=type_id, format=format), self.assertRaises(ValueError):
                of(type_id).export(Source(Path("part")), format, self.ask)
        self.assertEqual(self.asked, [])

    def test_the_viewer_s_refusal_is_the_type_s(self) -> None:
        from cad._viewer import exporting

        self.assertIs(exporting.Refused, Refused)


if __name__ == "__main__":
    unittest.main()
