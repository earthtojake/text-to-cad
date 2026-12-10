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
from unittest import mock

from tests.python.support.paths import REPO_ROOT, SOURCE_PATH, add_sources

add_sources()

from cad import _documents  # noqa: E402
from cad._documents import (BACKEND, PAGE, PICTURE_SIZE, Made, Refused, Source, Table, Type, kept,  # noqa: E402
                            local_options, of)
from cad.registry import ALIASES, DOCUMENT_TYPES, KEPT, DocumentTypeEntry  # noqa: E402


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

        for entry in DOCUMENT_TYPES.values():
            self.assertEqual(sharing.noun(entry.id), entry.noun)
        self.assertEqual(sharing.noun("pdf"), "a document")
        self.assertIn("which is no file of a KiCad board", str(sharing.Foreign("make.py", "kicad_pcb")))

    def test_a_family_s_type_that_does_more_is_a_class_of_its_own(self) -> None:
        # Never a test of the type's id inside a method: the registry names the class.
        named = {entry.id: entry.implementation.partition(":")[2] for entry in DOCUMENT_TYPES.values()}
        self.assertEqual(named, {"xbf": "Model", "step": "Kernel", "stl": "Stl", "glb": "Glb",
                                 "threemf": "MeshFile", "dxf": "Drawing", "urdf": "Urdf", "srdf": "Srdf",
                                 "kicad_pcb": "Board", "kicad_sch": "Schematic", "gsl": "Gsl"})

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
        self.assertEqual(self.plain.pieces_made(), ())
        with self.assertRaisesRegex(NotImplementedError, "nothing is made of a stl for a page"):
            self.plain.make(source, "draw", ask, print)
        self.assertFalse(self.plain.later(source, None, "mesh", "a@b"))
        self.assertIsNone(self.plain.kept("mesh", "a@b", None, {}))
        self.assertEqual(list(self.plain.pieces(source, "v", Made(None, {}), "draw", None)), [])
        self.assertIsNone(self.plain.pictured())
        self.assertIsNone(self.plain.picture(source, ask))
        self.assertIsNone(self.plain.count(b'{"instances": [1, 2]}'))
        self.assertEqual(self.plain.exports(), ())
        self.assertFalse(self.plain.own("stl"))
        with self.assertRaisesRegex(ValueError, "exported as nothing"):
            self.plain.export(source, "glb", ask)
        self.assertIsNone(self.plain.parameters(source, None))
        self.assertEqual(self.plain.apps(), ())

    def test_a_share_of_it_is_its_own_file_and_it_has_no_source(self) -> None:
        found = self.plain.closure(str(self.path))
        self.assertEqual(([file.path for file in found.files], found.kind, found.shared, found.left_out),
                         (["part.stl"], "stl", "part.stl", ()))
        self.assertFalse(self.plain.sourced())
        self.assertEqual(self.plain.source(found), (found, None))
        self.assertEqual(self.plain.assets(), frozenset({".stl"}))
        self.assertTrue(self.plain.asset("meshes/Part.STL"))
        for name in ("part.py", ".hidden/part.stl", "meshes/.part.stl", "a//part.stl", "part.stl:stream", "stl"):
            self.assertFalse(self.plain.asset(name), name)
        self.assertEqual(self.plain.local_options("inspect"), {})


class WhatARemoteTakes(unittest.TestCase):
    """The closure, the assets, the source and the options of this computer's, each its type's to say; which types
    a backend keeps, the registry's one table."""

    def test_only_a_model_has_a_source(self) -> None:
        from cad._share import sharing

        for entry in DOCUMENT_TYPES.values():
            with self.subTest(type=entry.id):
                self.assertEqual(of(entry.id).sourced(), entry.held)
                self.assertEqual(sharing.sourced(entry.id), entry.id == "xbf")
        self.assertFalse(sharing.sourced("pdf"))

    def test_sharing_asks_the_type(self) -> None:
        from cad._share import sharing

        with tempfile.TemporaryDirectory(prefix="cad-documents-") as folder:
            path = Path(os.path.realpath(folder)) / "plate.step"
            path.write_bytes(b"ISO-10303-21;")
            taken = mock.Mock(return_value="its closure")
            with mock.patch.object(type(of("step")), "closure", taken):
                self.assertEqual(sharing.file_sources(str(path), "step", projects=["/p"]), "its closure")
            taken.assert_called_once_with(str(path), home=None, projects=["/p"])
            found = sharing.file_sources(str(path), "step")
            self.assertEqual(sharing.source_files(found), (found, None))
            with self.assertRaisesRegex(sharing.Unsharable, "no document type"):
                sharing.file_sources(str(path), "pdf")
        gathered = mock.Mock(return_value=("files", "source"))
        with mock.patch("cad._share.sharing.model_source", gathered):
            self.assertEqual(of("xbf").source("closure", home="/h", projects=None), ("files", "source"))
        gathered.assert_called_once_with("closure", home="/h", projects=None)
        for kind, name, held in (("kicad_pcb", "fp-lib-table", True), ("kicad_sch", "fp-lib-table", False),
                                 ("srdf", "arm.urdf", True), ("urdf", "arm.srdf", False),
                                 ("gsl", "warp.hodge", True), ("glb", "part.bin", False), ("3mf", "part.3mf", True),
                                 ("pdf", "part.pdf", False)):
            with self.subTest(kind=kind, name=name):
                self.assertIs(sharing.asset(kind, name), held)

    def test_a_robot_s_and_a_kicad_file_s_closures_are_gathered_by_their_own_code(self) -> None:
        for kind, function in (("urdf", "robot_sources"), ("srdf", "robot_sources"),
                               ("kicad_pcb", "kicad_sources"), ("kicad_sch", "kicad_sources")):
            with self.subTest(kind=kind), mock.patch(f"cad._share.sharing.{function}") as gathered:
                of(kind).closure("/work/it", home=None, projects=["/work"])
                gathered.assert_called_once_with("/work/it", kind, home=None, projects=["/work"])

    def test_the_types_a_backend_keeps_are_the_registry_s_row(self) -> None:
        self.assertEqual([each.entry.id for each in kept("hosted")], list(KEPT["hosted"]))
        self.assertEqual([each.entry.id for each in kept("local")], list(DOCUMENT_TYPES))
        with self.assertRaisesRegex(ValueError, "is no backend"):
            kept("cloud")

    def test_the_options_a_remote_takes_none_of(self) -> None:
        stays = "a GSL model's own, and a GSL model stays on this computer"
        self.assertEqual(local_options("inspect"), {
            "--strict": "a DXF's own check", "--packages": "folders of this computer's",
            "--urdf": "a file of this computer's", "--mesh": "a GSL model's STL of this computer's",
            "--define": stays, "--depth": stays})
        self.assertEqual(local_options("snapshot"), {"--define": stays, "--depth": stays})
        self.assertEqual(local_options("export"), {flag: stays for flag in ("--define", "--depth", "--strict",
                                                                            "--verbose")})
        self.assertEqual(local_options("dfm"), {"--printer": "a printer's settings file of this computer's"})
        self.assertEqual(local_options("build"), {})
        # A backend that keeps every type takes every option but the ones that name something of another computer's.
        self.assertEqual(set(local_options("inspect", "local")), {"--packages", "--urdf", "--mesh"})
        self.assertEqual(local_options("export", "local"), {})

    def test_a_table_is_made_as_it_is_read(self) -> None:
        made: list[str] = []
        table = Table(("a", "b"), lambda key: made.append(key) or key.upper())
        self.assertEqual((list(table), len(table), made), (["a", "b"], 2, []))
        self.assertEqual((table["a"], table["a"], table.get("c"), made), ("A", "A", None, ["a"]))
        self.assertEqual(dict(table), {"a": "A", "b": "B"})


class WhatTheVerbsRun(unittest.TestCase):
    """Each operation's function, its runner and its parser, and a verb's forms that are a type's own: the type's
    to say, and what the commands and the library's lookup read."""

    def test_every_operation_of_every_type_has_its_function_its_runner_and_its_parser(self) -> None:
        import argparse

        from cad._cli import document_types
        from cad._internal.verbs import operation

        for entry in DOCUMENT_TYPES.values():
            for name in entry.operation_names:
                with self.subTest(type=entry.id, operation=name):
                    found, looked = of(entry.id).operation(name), operation(entry.id, name)
                    self.assertEqual((found.__module__, found.__qualname__), (looked.__module__, looked.__qualname__))
                    self.assertTrue(callable(of(entry.id).runner(name)))
                    self.assertIs(document_types.OPERATIONS[(entry.id, name)],
                                  document_types.OPERATIONS[(entry.id, name)])
                    parser = of(entry.id).parser(name, f"cad {name}")
                    self.assertIsInstance(parser, argparse.ArgumentParser)
                    self.assertEqual(parser.prog, f"cad {name}")
                    self.assertEqual(parser.format_help(),
                                     document_types.build_parser(entry.id, name).format_help())
        self.assertEqual(set(document_types.OPERATIONS), {(entry.id, name) for entry in DOCUMENT_TYPES.values()
                                                          for name in entry.operation_names})

    def test_an_operation_a_type_has_none_of_is_refused_by_name(self) -> None:
        from cad._cli import document_types
        from cad._internal.verbs import operation

        with self.assertRaisesRegex(AttributeError, "stl has no operation 'solve'"):
            operation("stl", "solve")
        with self.assertRaisesRegex(AttributeError, "kicad_pcb has no operation 'solve'"):
            of("kicad_pcb").operation("solve")
        with self.assertRaisesRegex(KeyError, "gsl has no operation 'dfm'"):
            document_types.build_parser("gsl", "dfm")
        self.assertNotIn(("gsl", "dfm"), document_types.OPERATIONS)

    def test_a_verb_s_forms_are_its_own_then_each_type_s(self) -> None:
        from cad._cli import verbs

        for verb in verbs.VERBS:
            own = [form for entry in DOCUMENT_TYPES.values() for form in of(entry.id).usage(verb)]
            said = list(verbs.USAGES[verb])
            self.assertTrue(all(form.startswith(f"cad {verb} ") for form in said), said)
            self.assertEqual(said[len(said) - len(dict.fromkeys(own)):], list(dict.fromkeys(own)))
        self.assertEqual([form.split()[2] for form in verbs.USAGES["inspect"]],
                         ["FILE", "FILE", "FILE", "PLATE.dxf", "ROBOT.urdf", "ROBOT.srdf", "MODEL.gsl"])
        self.assertEqual(of("stl").usage("inspect"), ())

    def test_only_a_kicad_file_says_what_checks_it_where_it_has_no_verb(self) -> None:
        said = {entry.id: of(entry.id).lacks("dfm") for entry in DOCUMENT_TYPES.values()}
        self.assertEqual({kind: words for kind, words in said.items() if words}, {
            "kicad_pcb": "cad dfm checks that a part can be made; KiCad's own check of it is cad kicad drc",
            "kicad_sch": "cad dfm checks that a part can be made; KiCad's own check of it is cad kicad erc"})
        self.assertIsNone(of("kicad_pcb").lacks("fea"))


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


class _Parts(dict):
    """A reader's store of what it made, as a type reads it: ``(bytes, what else it keeps of them)`` by name."""

    def get(self, name):  # noqa: A003 - the store's word
        return (self[name], None) if name in self else None


class _Store:
    """The pieces a backend's store answers, as a type lists them: by kind and the name a page asks by."""

    def __init__(self, held: dict) -> None:
        self.held, self.claims = held, []

    def get(self, kind, ident, claimed=None):  # noqa: A003 - the store's word
        self.claims.append(claimed)
        return self.held.get((kind, ident))


class WhatIsMadeOfADocumentForAPage(unittest.TestCase):
    """The pieces a backend makes of a kernel document and of a DXF for a page: what a job asks the file's reader,
    which names are pieces of a version, where each is kept, and what a backend that packs them lists."""

    def setUp(self) -> None:
        self.asked: list[tuple[Path, dict]] = []
        self.answer: tuple[dict, bytes] | None = ({"done": {"keys": ["b", "a"], "claimed": {"a": "a~1"}}}, b"")

    def ask(self, path: Path, request: dict, _told) -> tuple[dict, bytes] | None:
        self.asked.append((path, request))
        return self.answer

    def test_only_the_types_a_page_reads_through_pieces_say_any(self) -> None:
        said = {entry.id: of(entry.id).pieces_made() for entry in DOCUMENT_TYPES.values()}
        self.assertEqual({type_id: kinds for type_id, kinds in said.items() if kinds},
                         {"xbf": ("structure", "mesh", "elements"), "step": ("structure", "mesh", "elements"),
                          "dxf": ("drawing",), "gsl": ("field", "texture")})
        self.assertEqual([type_id for type_id in said if of(type_id).whole()], ["gsl"])
        # Each names the integration its making needs on the install that makes it: none for our own code.
        from cad.registry import INTEGRATIONS

        needs = {type_id: {each.integration for each in of(type_id).artifacts()} for type_id in said
                 if of(type_id).artifacts()}
        self.assertEqual(needs, {"xbf": {None}, "step": {None}, "dxf": {None}, "gsl": {"omega"}})
        self.assertLessEqual({name for names in needs.values() for name in names if name}, set(INTEGRATIONS))
        with self.assertRaisesRegex(ValueError, "needs no integration"):
            of("xbf").unavailable("mesh", "no", "none", 1.0)

    def test_a_job_asks_the_reader_for_what_the_type_says(self) -> None:
        step, dxf = Source(Path("part.step"), "v1"), Source(Path("plate.dxf"), "v1")
        made = of("step").make(step, "draw", self.ask, print)
        self.assertEqual(self.asked[-1],
                         (step.path, {"op": "pieces", "version": "v1", "structure": True, "meshes": True}))
        self.assertEqual(made, Made(frozenset({"a", "b"}), {"a": "a~1"}))
        of("xbf").make(Source(Path("part.xbf"), "v1"), "elements", self.ask, print)
        self.assertEqual(self.asked[-1][1], {"op": "pieces", "version": "v1", "elements": True})
        of("dxf").make(dxf, "draw", self.ask, print)
        self.assertEqual(self.asked[-1], (dxf.path, {"op": "drawing", "version": "v1"}))

    def test_what_a_piece_is_to_a_read_is_its_artifact_s_to_say(self) -> None:
        # The piece a read of which says a page shows the document, the one its parts are counted from, and the
        # ones made when a page first asks for them: no backend lists kinds for any of the three.
        facts = {(type_id, each.kind): tuple(name for name in ("shows", "counted", "asked") if getattr(each, name))
                 for type_id in ("xbf", "step", "dxf", "gsl") for each in of(type_id).artifacts()}
        self.assertEqual({key: said for key, said in facts.items() if said},
                         {("xbf", "structure"): ("shows", "counted"), ("xbf", "elements"): ("asked",),
                          ("step", "structure"): ("shows", "counted"), ("step", "elements"): ("asked",),
                          ("dxf", "drawing"): ("shows",)})

    def test_a_piece_made_at_its_asking_is_asked_of_the_reader_by_its_part(self) -> None:
        from cad._engine.mesh_format import TESSELLATION

        step = Source(Path("part.step"), "v1")
        of("step").make_asked(step, "elements", [f"b@{TESSELLATION}", f"a@{TESSELLATION}", "a@another"], self.ask, print)
        self.assertEqual(self.asked[-1], (step.path, {"op": "pieces", "version": "v1", "elements": ["a", "b"]}))
        self.answer = None
        with self.assertRaises(Refused):
            of("step").make_asked(step, "elements", [f"a@{TESSELLATION}"], self.ask, print)
        with self.assertRaises(NotImplementedError):
            of("gsl").make_asked(Source(Path("ball.gsl"), "v1"), "field", ["v1"], self.ask, print)

    def test_what_decides_the_bytes_made_of_a_type_is_the_type_s_to_say(self) -> None:
        from cad import __version__
        from cad._engine.mesh_format import FACTS_VERSION, meshed_by, structured_by

        reader = (meshed_by("native"), structured_by(), FACTS_VERSION)
        said = {entry.id: of(entry.id).made_by() for entry in DOCUMENT_TYPES.values()}
        self.assertEqual({type_id: by for type_id, by in said.items() if by},
                         {**{type_id: reader for type_id in ("xbf", "step", "stl", "glb", "threemf", "urdf", "srdf")},
                          "dxf": ("drawing", __version__)})

    def test_a_job_s_end_is_what_the_reader_said(self) -> None:
        source = Source(Path("part.step"), "v1")
        self.answer = ({"done": {"stale": True}}, b"")
        self.assertTrue(of("step").make(source, "draw", self.ask, print).stale)
        self.answer = ({"failed": "libcad: no header", "code": "refused"}, b"")
        with self.assertRaises(Refused) as refused:
            of("step").make(source, "draw", self.ask, print)
        self.assertEqual((refused.exception.error, refused.exception.hint),
                         ("libcad: no header", "fix the file, or build its model again"))
        self.answer = ({"failed": "Traceback\nValueError: it broke"}, b"")
        with self.assertRaises(Refused) as refused:
            of("dxf").make(Source(Path("plate.dxf"), "v1"), "draw", self.ask, print)
        self.assertEqual((refused.exception.error, refused.exception.hint),
                         ("ValueError: it broke", "open it again, or run cad inspect on its file"))
        self.answer = None
        with self.assertRaisesRegex(Refused, "no reader could read the document"):
            of("step").make(source, "draw", self.ask, print)

    def test_which_names_are_pieces_of_a_version(self) -> None:
        from cad._engine.giving import drawing_id, structure_id
        from cad._engine.mesh_format import TESSELLATION

        step, kernel, mesh = Source(Path("part.step"), "v1"), of("step"), f"a@{TESSELLATION}"
        self.assertTrue(kernel.later(step, None, "structure", structure_id(step.path, "v1")))
        self.assertFalse(kernel.later(step, None, "structure", structure_id(step.path, "v2")))
        for kind in ("mesh", "elements"):
            with self.subTest(kind=kind):
                self.assertTrue(kernel.later(step, None, kind, mesh))
                self.assertTrue(kernel.later(step, Made(None, {}), kind, mesh))  # a job not yet told its parts
                self.assertTrue(kernel.later(step, Made(frozenset({"a"}), {}), kind, mesh))
                self.assertFalse(kernel.later(step, Made(frozenset({"b"}), {}), kind, mesh))
                for name in ("a", "a@other", f"@{TESSELLATION}", f"a~1@{TESSELLATION}", f"mesh/a@{TESSELLATION}"):
                    self.assertFalse(kernel.later(step, None, kind, name), name)
        self.assertFalse(kernel.later(step, None, "drawing", drawing_id(step.path, "v1")))
        dxf, drawing = Source(Path("plate.dxf"), "v1"), of("dxf")
        self.assertTrue(drawing.later(dxf, None, "drawing", drawing_id(dxf.path, "v1")))
        self.assertFalse(drawing.later(dxf, None, "drawing", drawing_id(dxf.path, "v2")))
        self.assertFalse(drawing.later(dxf, None, "structure", structure_id(dxf.path, "v1")))
        self.assertFalse(drawing.later(dxf, None, "mesh", mesh))

    def test_where_each_piece_is_kept(self) -> None:
        from cad._engine.giving import kept_drawing, kept_elements, kept_structure
        from cad._engine.mesh_format import TESSELLATION

        parts = _Parts({kept_structure("s"): b"S", "a": b"A", "c~1": b"C", kept_elements("a"): b"E",
                        kept_drawing("d"): b"D"})
        kernel = of("xbf")
        self.assertEqual(kernel.kept("structure", "s", None, parts), b"S")
        self.assertIsNone(kernel.kept("structure", "t", None, parts))
        self.assertEqual(kernel.kept("mesh", f"a@{TESSELLATION}", None, parts), b"A")
        self.assertEqual(kernel.kept("elements", f"a@{TESSELLATION}", None, parts), b"E")
        # A key a file's claims made of several geometries: found by what the document's job says it is kept by.
        self.assertIsNone(kernel.kept("mesh", f"c@{TESSELLATION}", None, parts))
        self.assertEqual(kernel.kept("mesh", f"c@{TESSELLATION}", Made(None, {"c": "c~1"}), parts), b"C")
        for name in ("a", "a@other", f"c~1@{TESSELLATION}", f"structure/s@{TESSELLATION}"):
            self.assertIsNone(kernel.kept("mesh", name, None, parts), name)
        self.assertEqual(of("dxf").kept("drawing", "d", None, parts), b"D")
        self.assertIsNone(of("dxf").kept("drawing", "s", None, parts))

    def test_the_store_asks_the_type_each_kind_of_piece_is_of(self) -> None:
        from cad._viewer import derived

        self.assertEqual(list(derived.KINDS), ["structure", "mesh", "elements", "drawing", "field", "texture"])
        store, parts = derived.Store(), _Parts({})
        store._own = parts  # noqa: SLF001 - this test's reader's parts
        with mock.patch.object(type(of("xbf")), "kept", return_value=b"K") as kernel, \
                mock.patch.object(type(of("dxf")), "kept", return_value=b"D") as drawing:
            self.assertEqual(store.get("mesh", "a@b", {"a": "a~1"}), b"K")
            self.assertEqual(kernel.call_args.args, ("mesh", "a@b", Made(None, {"a": "a~1"}), parts))
            self.assertEqual(store.get("drawing", "d"), b"D")
            self.assertEqual(drawing.call_args.args, ("drawing", "d", Made(None, {}), parts))
        self.assertIsNone(store.get("field", "f"))  # a GSL model's, kept by what its document's job says alone
        with self.assertRaisesRegex(ValueError, "is one of structure, mesh, elements, drawing, field, texture"):
            store.get("plot", "f")

    def test_what_a_backend_that_packs_them_lists(self) -> None:
        from cad._engine.giving import drawing_id, mesh_id, structure_id
        from cad._engine.mesh_format import TESSELLATION

        step, made = Source(Path("part.step"), "stamp"), Made(frozenset({"a", "b", "c"}), {"a": "a~1"})
        structure = json.dumps({"prototypes": [{"key": "c"}, {"key": "gone"}, {"key": "a"}]}).encode()
        names = {key: mesh_id(key, TESSELLATION) for key in "abc"}
        store = _Store({("structure", structure_id(step.path, "stamp")): structure, ("mesh", names["a"]): b"A",
                        ("mesh", names["c"]): b"C", ("elements", names["b"]): b"E"})
        # The structure by the name a page that holds the version asks by, then the parts in the order it lists
        # them, then those it does not list; one the reader keeps none of is none.
        self.assertEqual(list(of("step").pieces(step, "sha", made, "draw", store)),
                         [("structure", structure_id(step.path, "sha"), structure), ("mesh", names["c"], b"C"),
                          ("mesh", names["a"], b"A"), ("mesh", names["b"], None)])
        self.assertEqual(store.claims[1:], [made.claimed] * 3)
        self.assertEqual(list(of("xbf").pieces(step, "sha", made, "elements", store)),
                         [("elements", names["a"], None), ("elements", names["b"], b"E"),
                          ("elements", names["c"], None)])
        dxf = Source(Path("plate.dxf"), "stamp")
        store = _Store({("drawing", drawing_id(dxf.path, "stamp")): b"D"})
        self.assertEqual(list(of("dxf").pieces(dxf, "sha", Made(frozenset(), {}), "draw", store)),
                         [("drawing", drawing_id(dxf.path, "sha"), b"D")])


if __name__ == "__main__":
    unittest.main()
