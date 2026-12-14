"""The document type registry is the one table every layer reads.

The library's `cad.registry` is the source; the JavaScript side is generated from it
(`packages/core/src/lib/documentTypes.generated.js`), as the reference grammars share a parity
fixture, so a type one side learns and the other forgets fails here rather than in a page. The
table holds itself to the definitions: lowercase Python ids, one type per extension, operations
from the fixed set, and exactly one producer per value per type.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from tests.python.support.paths import add_repo_path, repo_path

add_repo_path("packages/cad/src")

from cad import registry  # noqa: E402

GENERATED = repo_path("packages", "core", "src", "lib", "documentTypes.generated.js")
DOCS = repo_path("apps", "docs", "src", "lib", "docs", "registry.generated.json")


class TheTableIsTheSource(unittest.TestCase):
    def test_the_javascript_is_generated_from_the_registry(self) -> None:
        self.assertEqual(registry.as_js(), GENERATED.read_text(encoding="utf-8"),
                         "regenerate: scripts/generated/regenerate.py")

    def test_the_docs_site_reads_the_registry(self) -> None:
        # The documentation site's pages of the types and the integrations are this table's own words.
        self.assertEqual(registry.as_docs_json(), DOCS.read_text(encoding="utf-8"),
                         "regenerate: scripts/generated/regenerate.py")

    def test_every_type_is_well_formed(self) -> None:
        seen: dict[str, str] = {}
        for entry in registry.DOCUMENT_TYPES.values():
            with self.subTest(type=entry.id):
                self.assertTrue(entry.id.isidentifier() and entry.id == entry.id.lower())
                self.assertIn(entry.view, registry.VIEWS)
                self.assertTrue(entry.operations, "a type implements at least one operation")
                for operation in entry.operations:
                    self.assertIn(operation.name, registry.OPERATIONS)
                    self.assertTrue(operation.integration is None or operation.integration in registry.INTEGRATIONS)
                for extension in entry.extensions:
                    self.assertTrue(extension.startswith(".") and extension == extension.lower())
                    self.assertNotIn(extension, seen, f"{extension} is {seen.get(extension)}'s already")
                    seen[extension] = entry.id
        self.assertEqual("step", registry.by_extension(".STP").id)
        self.assertEqual("threemf", registry.type_of("/a/part.3mf").id)
        self.assertEqual("3mf", registry.DOCUMENT_TYPES["threemf"].wire)
        self.assertIsNone(registry.type_of("model.py"))

    def test_each_type_s_media_type_is_the_one_registered_for_its_format(self) -> None:
        # IANA's registry of media types (https://www.iana.org/assignments/media-types/) lists one for a STEP
        # (model/step: application/step is not in it), an STL, a 3MF, a binary glTF and a DXF (image/vnd.dxf:
        # application/dxf is not in it); an .xbf, which has none, is bytes, and the formats that are XML or text with
        # no type of their own are sent as that. A file of a type is sent as this wherever it is sent: a document's own
        # file, and an export written as the type.
        self.assertEqual({entry.id: entry.mime for entry in registry.DOCUMENT_TYPES.values()}, {
            "xbf": "application/octet-stream", "step": "model/step", "stl": "model/stl", "glb": "model/gltf-binary",
            "threemf": "model/3mf", "dxf": "image/vnd.dxf",
            "urdf": "application/xml; charset=utf-8", "srdf": "application/xml; charset=utf-8",
            "kicad_pcb": "text/plain; charset=utf-8", "kicad_sch": "text/plain; charset=utf-8",
            "gsl": "text/plain; charset=utf-8"})

    def test_xbf_is_one_type_whose_file_is_its_xbf_and_model_an_alias_of_it(self) -> None:
        # One type: a model held by the engine, or saved as its .xbf, which names it. ``model``, the earlier id of
        # the document, is looked up as xbf everywhere a type is found by its id, and no listing shows it.
        xbf = registry.DOCUMENT_TYPES["xbf"]
        self.assertEqual((xbf.extensions, xbf.suffix, xbf.held, xbf.wire), ((".xbf",), ".xbf", True, "xbf"))
        self.assertIs(registry.DOCUMENT_TYPES["model"], xbf)
        self.assertIs(registry.by_extension(".XBF"), xbf)
        self.assertIs(registry.type_of("share/arm.xbf"), xbf)
        self.assertEqual(dict(registry.ALIASES), {"model": "xbf"})
        self.assertEqual((registry.resolve("model"), registry.resolve("step")), ("xbf", "step"))
        self.assertIn("model", registry.DOCUMENT_TYPES)
        self.assertNotIn("model", list(registry.DOCUMENT_TYPES))
        self.assertNotIn("model", [entry.id for entry in registry.DOCUMENT_TYPES.values()])
        self.assertEqual(len(registry.DOCUMENT_TYPES), len(list(registry.DOCUMENT_TYPES.items())))
        self.assertEqual(["xbf"], [entry.id for entry in registry.DOCUMENT_TYPES.values() if entry.held])
        self.assertEqual(registry.producers_for("model"), registry.producers_for("xbf"))
        self.assertEqual(registry.help_text("model"), registry.help_text("xbf"))
        self.assertEqual({"model": "xbf"}, registry.as_data()["aliases"])

    def test_a_manufacturing_check_says_what_it_measures_of_its_type_s_file(self) -> None:
        checks = {entry.id: entry.operation("dfm") for entry in registry.DOCUMENT_TYPES.values()}
        self.assertEqual({type_id: check.measured for type_id, check in checks.items() if check is not None},
                         {"xbf": "brep", "step": "brep", "stl": "mesh", "glb": "mesh", "threemf": "mesh", "dxf": "cut"})
        # The check reads it there: it lists no types of its own.
        from cad._internal import manufacturing

        self.assertEqual((manufacturing.BREP_TYPES, manufacturing.CUT_TYPES), (("xbf", "step"), ("dxf",)))
        self.assertEqual([entry.id for entry in registry.DOCUMENT_TYPES.values()
                          if manufacturing._keeps_process(entry.id)], ["xbf"])  # noqa: SLF001 - the rule, held

    def test_which_backend_keeps_which_type_is_one_table(self) -> None:
        self.assertEqual(registry.BACKENDS, ("local", "hosted"))
        self.assertEqual(dict(registry.KEPT), {"local": tuple(registry.DOCUMENT_TYPES),
                                               "hosted": ("xbf", "step", "stl", "threemf", "glb", "dxf")})
        for entry in registry.DOCUMENT_TYPES.values():
            self.assertTrue(registry.keeps("local", entry.id))
            self.assertEqual(registry.keeps("hosted", entry.id), entry.id in registry.KEPT["hosted"])
        self.assertTrue(registry.keeps("hosted", "model"))  # an alias is the type it names
        self.assertFalse(registry.keeps("hosted", "pdf"))
        with self.assertRaisesRegex(ValueError, "is no backend"):
            registry.keeps("cloud", "step")
        # The page and the documentation read it as data.
        kept = {backend: list(ids) for backend, ids in registry.KEPT.items()}
        self.assertEqual((registry.as_data()["kept"], registry.as_docs()["kept"]), (kept, kept))

    def test_every_integration_is_well_formed(self) -> None:
        for integration in registry.INTEGRATIONS.values():
            with self.subTest(integration=integration.name):
                self.assertIn(integration.process, registry.PROCESS_KINDS)
                if integration.probe is not None:
                    self.assertTrue(integration.probe.minimum and integration.probe.install_hint)
                if integration.extra is None:
                    # A program the person installs, which ships no package, and our code for it the standard
                    # library alone: found by its probe where our code runs it.
                    self.assertFalse(integration.modules or integration.distributions or integration.commands)
                    self.assertFalse(integration.python or integration.platforms or integration.homes,
                                     "what a tool decides of its environment is its extra's environment's")
                else:
                    self.assertTrue(integration.modules and integration.distributions)
                self.assertRegex(integration.python or "3.13", r"^3\.\d+$", "a Python line, as uv is asked for one")
                self.assertTrue(set(integration.platforms) <= set(registry.PLATFORMS))
        self.assertEqual(("build123d", "kicad"), registry.integrations_of(["build123d.topology", "kicode", "os"]))
        # An integration has operations of its own on its tool's own files: a MuJoCo model's, which is no document type
        # and which mujoco checks; a KiCad board's and schematic's, document types whose own checks are KiCad's, by its
        # name (drc, erc); and OrcaSlicer's G-code, no document type either, which orcaslicer writes thumbnails into.
        # A name is a type's or an integration's, and an operation lives in one place: a type has none an integration
        # has. A GSL model is a type, shown as a field, whose operations are its own, and omega is the tool behind
        # them, with none of its own.
        self.assertEqual({"kicad": (("drc", "erc"), (".kicad_pcb", ".kicad_sch")),
                          "mujoco": (("check",), (".xml", ".mjcf")), "orcaslicer": (("thumbnails",), (".gcode",))},
                         {name: (found.operation_names, found.files)
                          for name, found in registry.INTEGRATIONS.items() if found.operations})
        self.assertEqual({"drc": (".kicad_pcb",), "erc": (".kicad_sch",)},
                         {name: registry.INTEGRATIONS["kicad"].files_of(name) for name in ("drc", "erc")})
        self.assertEqual(("check", "drc", "erc", "thumbnails"), registry.INTEGRATION_OPERATIONS)
        self.assertEqual(("check", "drc", "erc", "thumbnails"), registry.FILE_OPERATIONS)
        self.assertFalse(set(registry.INTEGRATIONS) & set(registry.DOCUMENT_TYPES))
        self.assertFalse(set(registry.VERBS) & (set(registry.INTEGRATIONS) | set(registry.DOCUMENT_TYPES)),
                         "a name is a type's, an integration's or a verb's, never two (law 26)")
        for found in registry.INTEGRATIONS.values():
            self.assertEqual(bool(set(found.operation_names) & set(registry.FILE_OPERATIONS)), bool(found.files))
            if found.name != "kicad":  # KiCad's checks are of document types' files, by its own name
                self.assertFalse([suffix for suffix in found.files if registry.by_extension(suffix)],
                                 "a suffix that is a document type's is not an integration's too")
            for operation in found.operations:
                self.assertEqual(found.name, operation.integration)
        operations = {name for entry in registry.DOCUMENT_TYPES.values() for name in entry.operation_names}
        self.assertFalse(operations & set(registry.INTEGRATION_OPERATIONS), "an operation lives in one place")
        self.assertNotIn("mjcf", registry.DOCUMENT_TYPES, "an MJCF is written and checked, never shown: no type")
        self.assertIsNone(registry.type_of("robot.xml"))
        self.assertIn("operations (on .xml, .mjcf):\n  check  ", registry.integration_help("mujoco"))
        self.assertIn("operations: none of its own", registry.integration_help("trimesh"))
        self.assertIn("extra: none (a program the person installs)\noperations (on .gcode):\n  thumbnails  ",
                      registry.integration_help("orcaslicer"))
        with self.assertRaisesRegex(ValueError, "'validate' is not an integration's operation"):
            registry.Integration("tool", "a tool", "tool", "in-process",
                                 operations=(registry.Operation("validate", "check it"),), files=(".tool",))
        with self.assertRaisesRegex(ValueError, "operations on a file take its tool's own files"):
            registry.Integration("tool", "a tool", "tool", "in-process",
                                 operations=(registry.Operation("check", "check it"),))
        # A KiCad board and schematic are edited in place (``<type>.edit``), by the kicad integration; no other
        # type is.
        self.assertEqual({"kicad_pcb": "kicad", "kicad_sch": "kicad"},
                         {entry.id: entry.edit.integration for entry in registry.DOCUMENT_TYPES.values() if entry.edit})
        for kind in ("kicad_pcb", "kicad_sch"):
            self.assertFalse(registry.DOCUMENT_TYPES[kind].decorator, "an edit, no producer: the type has no decorator")
        # What cad run reads of the integrations is the registry's view, not a table of its own.
        from cad._internal import integrations

        self.assertEqual(sorted(integrations.INTEGRATIONS), sorted(i.extra for i in registry.INTEGRATIONS.values() if i.extra))
        # A use of an edit needs its integration in the caller's process; a name the type no longer has, none.
        self.assertEqual("kicad", integrations.for_name("cad.kicad_pcb.edit"))
        self.assertEqual("kicad", integrations.for_name("cad.kicad_sch.edit"))
        self.assertIsNone(integrations.for_name("cad.kicad_pcb.read"))
        self.assertFalse(any(registry.DOCUMENT_TYPES[kind].reader for kind in ("kicad_pcb", "kicad_sch")),
                         "cad reads no board or schematic of its own since 0.12: KiPy reads one inside its edit")
        # A stress study is the calculix integration's, ccx from its extra (the cad-ccx package), which cad run runs as
        # a command of its own; its environment holds the kernel, which reads the B-rep, and netgen, which meshes it.
        self.assertEqual(("solve",), tuple(name for name in registry.DOCUMENT_TYPES["step"].operation_names
                                           if registry.DOCUMENT_TYPES["step"].operation(name).integration == "calculix"))
        self.assertEqual("calculix", integrations.for_command("ccx"))
        # What is done to a file is the cad command's, which runs each operation where its integration is: no name
        # of the library's needs an operation's integration, nor does a name the library has no more.
        self.assertEqual((None, None, None, None, None),
                         tuple(integrations.for_name(name) for name in (
                             "cad.export", "cad.save", "cad.fea", "cad.step.solve", "cad.xbf.ranges")))
        self.assertEqual((("kicad",), ("build123d",), ()),
                         (integrations.needs("cad.kicad_pcb.edit"), integrations.needs("cad.step.read"),
                          integrations.needs("cad.step.dfm")))
        self.assertEqual({"xbf", "step"},
                         {entry.id for entry in registry.DOCUMENT_TYPES.values() if "ranges" in entry.operation_names})
        self.assertEqual("cad.calculix._command", integrations.INTEGRATIONS["calculix"].runner)
        self.assertEqual(("build123d", "netgen"), registry.INTEGRATIONS["calculix"].alongside)
        for integration in registry.INTEGRATIONS.values():
            self.assertTrue(set(integration.alongside) <= set(registry.INTEGRATIONS) - {integration.name})
        self.assertEqual(registry.INTEGRATIONS["build123d"].modules, integrations.INTEGRATIONS["build123d"].modules)
        self.assertIsNone(integrations.for_distribution("pillow"), "a package an extra installs is not the integration")
        # Blender's bpy is an extra like any other, cad[blender]: what only bpy decides is the one Python it is built
        # for, its platforms and the folders its settings are read from. A program's import of bpy, or of cad's own
        # namespace for it, finds the integration, and one run without it is told the extra in the one line all are.
        blender = registry.INTEGRATIONS["blender"]
        self.assertEqual((blender.extra, blender.process, blender.python), ("blender", "in-process", "3.13"))
        self.assertEqual(("macOS arm64", "Linux x86-64", "Windows x86-64", "Windows arm64"), blender.platforms)
        self.assertTrue(blender.homes and all(name.startswith("BLENDER_USER_") for name in blender.homes))
        self.assertEqual(["blender"], [name for name, found in registry.INTEGRATIONS.items() if found.python])
        self.assertEqual(("blender", "blender", "blender"),
                         (integrations.for_module("bpy.ops"), integrations.for_distribution("bpy"),
                          integrations.for_name("cad.blender.load")))
        self.assertIsNone(integrations.for_command("bpy"))
        self.assertEqual(integrations.missing(ModuleNotFoundError("no bpy", name="bpy")),
                         "bpy comes with cad's blender integration: add `cad[blender]` to the script's header")
        self.assertEqual(["macOS x86-64", "Linux arm64", "Windows x86-64", "macOS arm64"],
                         [registry.platform_of(*given) for given in (("darwin", "x86_64"), ("linux", "aarch64"),
                                                                     ("win32", "AMD64"), ("darwin", "arm64"))])

    def test_each_verb_runs_the_operation_a_type_has_for_it(self) -> None:
        self.assertEqual({"export": ("export",), "inspect": ("inspect", "validate"), "snapshot": ("snapshot",),
                          "dfm": ("dfm",), "fea": ("solve",)}, dict(registry.VERBS))
        self.assertEqual({"interference": "interference", "ranges": "ranges"}, dict(registry.MODES))
        self.assertEqual("validate", registry.operation_for("inspect", "urdf"))
        self.assertIsNone(registry.operation_for("inspect", "kicad_pcb"))  # nor a snapshot: KiCad's own, since 0.12
        self.assertEqual("solve", registry.operation_for("fea", "step"))
        self.assertEqual("interference", registry.operation_for("inspect", "xbf", "interference"))
        self.assertIsNone(registry.operation_for("inspect", "glb", "ranges"))
        self.assertIsNone(registry.operation_for("dfm", "kicad_pcb"))
        self.assertEqual(("xbf", "step"), registry.types_for("fea"))
        self.assertEqual(("xbf", "step", "stl", "glb", "threemf", "dxf"), registry.types_for("dfm"))
    def test_a_decorator_has_exactly_one_producer_per_value(self) -> None:
        class Shape:  # a build123d Shape, by its ancestry's names alone
            __module__ = "build123d.topology"

        class Box(Shape):
            pass

        for entry in registry.DOCUMENT_TYPES.values():
            with self.subTest(type=entry.id):
                producers = registry.producers_for(entry.id)
                self.assertEqual(entry.decorator, bool(producers))
                for producer in producers:
                    self.assertTrue(set(producer.provides) <= set(entry.content), "a producer provides the type's content")
                    self.assertIn(producer.integration, registry.INTEGRATIONS)
                if any(producer.integration == "build123d" for producer in producers):
                    self.assertEqual("build123d", registry.producer_for(entry.id, Box()).integration)

    def test_an_unsupported_return_names_what_the_type_takes_and_the_integration(self) -> None:
        class Frame:
            __module__ = "pandas.core.frame"

        with self.assertRaises(TypeError) as caught:
            registry.producer_for("step", Frame(), where="model m.py::m")
        said = str(caught.exception)
        self.assertIn("model m.py::m returned Frame", said)
        self.assertIn("a build123d Shape", said)
        self.assertIn("no pandas integration", said)

    def test_each_types_help_is_worked_out_from_the_table(self) -> None:
        said = registry.help_text("step")
        self.assertIn("(.step, .stp)", said)
        self.assertIn("carries: geometry", said)
        self.assertIn('@step("out.step")', said)
        self.assertIn("written by: no producer", registry.help_text("urdf"))
        # A board and a schematic are written by their edits (``python -m cad.registry kicad_pcb``, ``... kicad_sch``).
        self.assertIn('with kicad_pcb.edit("board.kicad_pcb") as board: the open board', registry.help_text("kicad_pcb"))
        self.assertIn('with kicad_sch.edit("schematic.kicad_sch") as schematic: the open schematic',
                      registry.help_text("kicad_sch"))

    def test_the_registry_imports_no_kernel(self) -> None:
        code = ("import sys; import cad.registry as r; r.help_text('step'); "
                "print(sorted(m for m in sys.modules if m.split('.')[0] in ('nanocct', 'build123d', 'numpy')))")
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(repo_path("packages", "cad", "src"))}, timeout=120)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("[]", proc.stdout.strip())


if __name__ == "__main__":
    unittest.main()
