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
from cad._documents import Source, Type, of  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
