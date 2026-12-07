"""What `from cad import ...` offers, and what it costs.

Two properties that are easy to break together. Every name in ``__all__`` must actually
resolve -- the lazy ``__getattr__`` dispatches on hand-written name sets, so adding a name
to ``__all__`` and forgetting the branch advertises an AttributeError. And importing the
package must stay cheap: the whole point of the lazy dispatch is that `import cad`
does not pay for OCP, which costs seconds and is useless to a caller who only wanted
`__version__`.
"""

import subprocess
import sys
import unittest

import cad
import cad._engine.model

HEAVY = ("OCP", "build123d")

# The engine's own surface (``cad._engine``), which the library's namespaces are made of.
ENGINE = ("model", "xbf", "step", "glb", "stl", "threemf", "dxf", "memo", "paint",
          "read_step", "read_xbf", "read_mesh")
# The root: the version, the deprecation's class, and the document types as the library spells them (``xbf``:
# a model the engine holds, or the ``.xbf`` it is saved as).
TYPES = ("xbf", "step", "stl", "glb", "threemf", "dxf", "urdf", "srdf", "kicad_pcb", "kicad_sch")
# The verbs: what is done to a document, one to one with the command's (``cad export``), and a shape's save.
VERBS = ("export", "inspect", "snapshot", "dfm", "fea", "save")
ROOT = ("__version__", "CadDeprecationWarning", *VERBS, *TYPES)
# The build123d integration's names: our helpers that take build123d's objects.
NAMESPACES = {
    "cad.build123d": ("mechanism_state", "configuration_sequence", "gear_pair", "rack_and_pinion_pair", "screw_pair",
                      "posed", "animation", "memo", "paint", "GeometryError", "GeometryIssue", "ClosestPoints",
                      "MassProperties", "closest_points", "overlap_volume", "is_sound", "topology_errors",
                      "boundary_edges", "self_intersections", "mass_properties", "cnc",
                      "sheet_metal", "molding", "printing", "frame", "leaves", "body", "limits", "mass",
                      "point_mass", "free", "link", "materials"),
}
# The namespaces' public submodules, offered with their names and imported on first use.
SUBMODULES = {"cad.build123d": ("materials",)}


class RootExports(unittest.TestCase):
    def test_every_advertised_name_resolves(self):
        unresolvable = [name for name in cad.__all__ if not hasattr(cad, name)]
        self.assertEqual([], unresolvable, "in __all__ but not handled by __getattr__")

    def test_the_root_is_exactly_its_declared_names(self):
        """A model imports ``xbf`` and the document types from ``cad`` itself: each type one object,
        its decorator, its reader and its operations (``cad._internal.document_type``)."""
        import cad._engine
        from cad._internal.document_type import DocumentType
        from cad._engine import api

        self.assertEqual(sorted(ROOT), sorted(cad.__all__))
        self.assertEqual(sorted(cad._engine.__all__), sorted(ENGINE))
        # ``xbf`` is a type held by the engine: its decorator is the engine's model, its operations a model's.
        self.assertEqual(cad.xbf.__call__.__doc__.split(":")[0],
                         '``@xbf``, ``@xbf(name=...)`` or ``@xbf("XBF/arm.xbf")``')
        for name in ("Material", "materials"):
            self.assertFalse(hasattr(cad._engine, name), f"materials come from bd_materials: {name}")
        for name in TYPES:
            with self.subTest(name=name):
                self.assertIsInstance(getattr(cad, name), DocumentType)
        self.assertIs(cad.step.read, cad._engine.model.read_step)
        self.assertIs(cad.xbf.read, cad._engine.read_xbf)
        self.assertIs(cad.stl.read, cad._engine.read_mesh)
        self.assertIs(cad.urdf.validate, cad.urdf.__dict__["validate"])
        # An operation's docstring ends with its verb's, without the indentation Python strips by itself only from 3.13.
        import inspect

        self.assertTrue(cad.xbf.export.__doc__.endswith(inspect.cleandoc(api.export.__doc__)))

    def test_a_types_operations_take_its_own_sources_alone(self):
        """A source of another type is refused by name before anything runs (law 23): a file of another type, and
        any file given to ``cad.xbf`` but the one a model is saved as; a bare id is a word that names no file."""
        ident = "0b4c5f1e-1a2b-4c3d-8e9f-0123456789ab"
        anyone = "the verbs (cad.export, cad.inspect, ...) take a file of any type"
        for call, said in (
                (lambda: cad.xbf.export("arm.step", "arm.glb"), f"arm.step is a step, not a xbf: {anyone}"),
                (lambda: cad.xbf.inspect("arm"), "cad.xbf takes a model's handle or the .xbf file a model is saved as, "
                                                 "not 'arm'"),
                (lambda: cad.step.export("share/arm.xbf", "arm.glb"), f"share/arm.xbf is a xbf, not a step: {anyone}"),
                (lambda: cad.step.export(ident, "arm.glb"), f"{ident} is no document: an export reads an .xbf, a "
                                                            ".step or a mesh (.glb, .stl, .3mf)"),
                (lambda: cad.stl.export("part.glb", "part.3mf"), f"part.glb is a glb, not a stl: {anyone}")):
            with self.subTest(said=said):
                with self.assertRaises(ValueError) as refused:
                    call()
                self.assertEqual(str(refused.exception), said)

    def test_a_verb_takes_no_bare_id_and_says_a_link_by_where_it_points_never_its_token(self):
        """A bare id is no source of a verb's; a link is the command's to read (``cad inspect LINK``), so a verb
        refuses one by name, with none of its query: a page's link carries the viewer's token."""
        from cad._engine import api

        ident = "0b4c5f1e-1a2b-4c3d-8e9f-0123456789ab"
        with self.assertRaisesRegex(ValueError, f"^cad.inspect takes a model's handle, or a .* file, not '{ident}'$"):
            cad.inspect(ident)
        page = f"http://127.0.0.1:3245/p/{ident}"
        link = f"{page}?token=secret"
        for name, call in (("cad.inspect", lambda: cad.inspect(link)), ("cad.export", lambda: cad.export(link, "a.glb")),
                           ("cad.snapshot", lambda: cad.snapshot(link, "a.png")), ("cad.dfm", lambda: cad.dfm(link)),
                           ("cad.fea", lambda: cad.fea(link)), ("cad.step.export", lambda: cad.step.export(link, "a.glb")),
                           ("api.export", lambda: api.export(link, "a.glb")), ("api.inspect", lambda: api.inspect(link)),
                           ("api.snapshot", lambda: api.snapshot(link, "a.png")),
                           ("a job's input", lambda: cad.snapshot(job={"input": link, "outputs": ["a.png"]}))):
            with self.subTest(name), self.assertRaises(ValueError) as refused:
                call()
            self.assertIn(page, str(refused.exception))
            self.assertNotIn("secret", str(refused.exception))
            self.assertRegex(str(refused.exception), r"(`cad \w+`|the cad command) reads a link\)?$")

    def test_cad_model_is_a_model_held_or_saved_and_its_operations_run_on_the_file_as_the_file_s(self):
        """``cad.xbf``'s operations take the ``.xbf`` a model is saved as, as ``cad inspect arm.xbf`` does: the source
        says which of the two it is, and the operation is the model's either way -- the engine's verb given the
        path, a check asked of the engine as a model's, its source the file."""
        from unittest import mock

        from cad._internal.document_type import refuse_other
        from cad._engine import api

        ident = "0b4c5f1e-1a2b-4c3d-8e9f-0123456789ab"
        self.assertEqual([refuse_other("xbf", source) for source in ("share/arm.xbf", "ARM.XBF", None)],
                         ["xbf", "xbf", "xbf"])
        with self.assertRaisesRegex(ValueError, f"the .xbf file a model is saved as, not '{ident}'$"):
            refuse_other("xbf", ident)
        for name, rest in (("export", ("arm.glb",)), ("inspect", ()), ("snapshot", ("arm.png",))):
            with self.subTest(operation=name), mock.patch.object(api, name, return_value="done") as verb:
                # An operation binds the engine's verb when it is made: a fresh one here (``verbs._make``).
                from cad._internal.verbs import _make

                self.assertEqual(_make("xbf", name)("share/arm.xbf", *rest), "done")
                verb.assert_called_once_with("share/arm.xbf", *rest)
        with mock.patch.object(api, "check", return_value={"unmeasured": {"message": "gone", "code": "stopped"}}) as check:
            cad.inspect("share/arm.xbf", interference=True)
        self.assertEqual([(call.args[0], call.args[1]["type"]) for call in check.call_args_list],
                         [("share/arm.xbf", "xbf")])

    def test_model_read_reads_the_file_a_model_is_saved_as_and_refuses_any_other_by_name(self):
        """``xbf.read`` is the engine's one reader of an ``.xbf`` (``cad._engine.read_xbf``), the kernel's
        memo and all; a file of another kind is refused with the reader that takes it."""
        self.assertIs(cad.xbf.read, cad._engine.read_xbf)
        self.assertIn("read", dir(cad.xbf))
        for path, said in (("vendor/motor.step", "xbf.read reads an .xbf, not motor.step: read a STEP with step.read"),
                           ("scan.STL", "xbf.read reads an .xbf, not scan.STL: read an STL with stl.read"),
                           ("notes.txt", "xbf.read reads an .xbf, not notes.txt")):
            with self.subTest(path=path):
                with self.assertRaises(ValueError) as refused:
                    cad.xbf.read(path)
                self.assertEqual(str(refused.exception), said)
        with self.assertRaises(ValueError) as refused:
            cad.stl.read("vendor/motor.xbf")
        self.assertEqual(str(refused.exception), "stl.read reads an .stl, not motor.xbf: read a model saved as a file "
                                                 "with xbf.read")

    def test_what_the_root_says_of_its_types_is_what_it_has(self):
        """Every type is in the root's docstring and in the imports type checkers read, and no type that
        has a decorator says it has none."""
        import ast
        import inspect

        from cad.registry import DOCUMENT_TYPES

        tree = ast.parse(inspect.getsource(cad))
        checked = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.If)
                   and getattr(node.test, "id", "") == "_TYPE_CHECKING" for child in node.body
                   if isinstance(child, ast.ImportFrom) for alias in child.names}
        for name in TYPES:
            with self.subTest(name=name):
                self.assertIn(name, checked, "a type type checkers do not see")
                self.assertIn(f"``{name}``", cad.__doc__)
                if DOCUMENT_TYPES[name].decorator:
                    self.assertNotIn("no decorator", " ".join(getattr(cad, name).__doc__.split()))

    def test_snapshot_is_one_verb_of_two_input_shapes(self):
        """One picture (``source``, ``out``) or every picture a job names (``job``, ``source`` in place of its
        input); no ``snapshot_job``, and any other call refused as Python refuses one."""
        import inspect

        from cad._engine import api

        parameters = inspect.signature(api.snapshot).parameters
        self.assertEqual(list(parameters)[:3], ["source", "out", "job"])
        self.assertEqual(parameters["job"].kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertFalse(hasattr(api, "snapshot_job"))
        self.assertNotIn("snapshot_job", api.__all__)
        for call in (lambda: api.snapshot(), lambda: api.snapshot("a.xbf"),
                     lambda: api.snapshot("a.xbf", "a.png", job={"jobs": []})):
            with self.subTest(call=call), self.assertRaises(TypeError):
                call()

    def test_each_namespace_is_exactly_its_declared_names(self):
        import importlib

        from cad.build123d import _dfm_check, _geometry, _leaves
        from cad._engine import declarations, mechanism, model

        defined = {"mechanism_state": model, "configuration_sequence": model, "animation": model, "memo": model,
                   "paint": model, "gear_pair": mechanism, "rack_and_pinion_pair": mechanism,
                   "screw_pair": mechanism, "posed": mechanism, "frame": declarations, "leaves": _leaves,
                   "body": declarations, "limits": declarations, "mass": declarations, "point_mass": declarations,
                   "free": declarations, "link": declarations,
                   **{name: _geometry for name in _geometry.__all__},
                   **{name: _dfm_check for name in ("cnc", "sheet_metal", "molding", "printing")}}
        for namespace, names in NAMESPACES.items():
            module = importlib.import_module(namespace)
            self.assertEqual(sorted(names), sorted(module.__all__))
            for name in names:
                with self.subTest(name=f"{namespace}.{name}"):
                    if name in SUBMODULES.get(namespace, ()):
                        self.assertIs(getattr(module, name), importlib.import_module(f"{namespace}.{name}"))
                    else:
                        self.assertIs(getattr(module, name), getattr(defined[name], name))
                    # A name is a type's, an integration's or a verb's, never two (law 26): ``cad.dfm`` checks a live
                    # shape too, and ``cad.build123d.dfm`` is its earlier spelling.
                    self.assertNotIn(name, cad.__all__, f"{name} is {namespace}'s, not the root's")

    def test_the_blender_namespace_loads_no_bpy_and_a_script_without_it_is_told_the_extra(self):
        """``cad.blender`` is its declared names, loaded on first use: importing it imports no bpy. Where bpy is
        absent -- any Python but the one Blender is built for, an environment made without the extra -- a name of
        it says which extra brings it, in the one line every integration's missing module is said in."""
        import importlib.util

        code = ("import sys, cad.blender\n"
                "print(cad.blender.__all__, 'bpy' in sys.modules, [n for n in dir(cad.blender) if n[0] != '_'])\n")
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.stdout.strip(), "['Clip', 'Model', 'load'] False ['Clip', 'Model', 'load']", proc.stderr)
        import cad.blender

        with self.assertRaises(AttributeError):
            cad.blender.cube
        self.assertNotIn("blender", cad.__all__, "an integration's namespace, not a name of the root")
        if importlib.util.find_spec("bpy") is None:
            with self.assertRaises(ModuleNotFoundError) as caught:
                from cad.blender import load  # noqa: F401
            self.assertEqual((str(caught.exception), caught.exception.name),
                             ("bpy comes with cad's blender integration: add `cad[blender]` to the script's header", "bpy"))

    def test_model_declares_a_function_or_hands_a_shape_over_and_a_decorator_takes_its_path(self):
        """``model`` writes to disk as a model, a decorator or a function of the same arguments: on a function
        (``@model``, ``@model(name=)``, ``@model('….xbf')``: the ``.xbf`` each run saves it as), or given a shape first
        (``model(shape, name=, animations=)``, and ``model(shape, '….xbf', name=)`` with a path). The function, the
        shape or the path first, an optional path second, ``out=`` by keyword: a path given first is the path, else the
        one given second, else ``out=``. A file decorator takes the same, and its name, and a mesh's tolerance. No
        ``id=``: an id is derived; no ``store=``: every document is kept alike; no ``shape=``."""
        import inspect

        positional, keyword = inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.KEYWORD_ONLY
        for declare in (cad._engine.model.model, cad.xbf.__call__):
            parameters = inspect.signature(declare).parameters
            self.assertEqual([(name, p.kind) for name, p in parameters.items() if name != "self"], [
                ("target", positional), ("file", positional), ("out", keyword), ("name", keyword),
                ("animations", keyword)])
            self.assertEqual(declare("a.xbf").__name__, "apply", "a path first: the decorator of that path")
            # A shape handed over takes its .xbf's path second, checked as every one is.
            with self.assertRaisesRegex(ValueError, r"xbf\(shape, '….xbf', name=...\): the file must end in "
                                                    r"\.xbf, not 'arm\.step'"):
                declare(object(), "arm.step", name="arm")
        for kind in ("step", "glb", "stl", "threemf", "dxf"):
            with self.subTest(kind=kind):
                tolerant = ["tolerance", "angle"] if kind in ("glb", "stl", "threemf") else []
                self.assertEqual(list(inspect.signature(getattr(cad._engine, kind)).parameters),
                                 ["target", "file", "out", "name", *tolerant])
                # The type's decorator passes a GLB's, an STL's or a 3MF's mesh tolerance and angle to the engine's;
                # any other type's engine decorator refuses them, as Python refuses an unknown keyword.
                self.assertEqual([name for name in inspect.signature(getattr(cad, kind).__call__).parameters
                                  if name != "self"], ["target", "file", "out", "name", "tolerance", "angle"])

    def test_a_types_decorator_takes_its_path_by_position_or_by_out_as_0_10s_did(self):
        """``@step(out="...")`` is the engine README's own spelling: the type's decorator takes ``out`` either
        way and ``name=`` by keyword, exactly the 0.10 decorator's signature; with no path its default."""
        from cad import step, xbf

        def arm():
            return None

        def plate():
            return None

        built = xbf("XBF/arm.xbf")(step(out="arm.step", name="arm_named")(arm))
        self.assertEqual(sorted(output.kind for output in built.outputs), ["step", "xbf"])
        self.assertEqual("plate", step("plate.step")(plate).name)
        # A file decorator writes its own file alone: @step alone writes plate.step and no .xbf.
        self.assertEqual([path.name for _kind, path in step()(plate).targets()], ["plate.step"])
        with self.assertRaises(TypeError):
            step(path="a.step")
        # A file of a shape is named by its path, else name=: with neither, nothing names it. (These are the earlier
        # spellings of cad.export and cad.save, which say so: ``test_verbs``.)
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", cad.CadDeprecationWarning)
            with self.assertRaisesRegex(TypeError, r"cad\.export\(shape, 'part\.step'\): a file of a shape takes its path"):
                step(object())
            # A shape saved as a model is named the same way: its path, else name=, and its name from its path.
            with self.assertRaisesRegex(TypeError, r"cad\.save\(shape, 'part\.xbf'\): a shape saved takes its path"):
                xbf(object())
            with self.assertRaisesRegex(TypeError, r"a shape saved or exported is a build123d shape, not object"):
                xbf(object(), "crate.xbf")  # past the name: the path named it

    def test_a_name_the_root_never_had_is_pythons_own_error(self):
        # No backwards compatibility: a retired name is no name, and says nothing about history.
        # ``build`` among them: a model builds by a decorated function's call, never cad.build (law 11).
        for name in ("Material", "materials", "build", "read_scene", "AssemblyHelper", "label_shape", "revolute", "compound_from_instances",
                     "mechanism_state", "animation", "select", "report", "track", "serve", "status", "stop",
                     "daemon", "server", "srgb", "srgb_to_linear", "linear_to_srgb", "validate", "check"):
            with self.subTest(name=name), self.assertRaises(AttributeError) as caught:
                getattr(cad, name)
            self.assertEqual(str(caught.exception), f"module 'cad' has no attribute {name!r}")

    def test_importing_cadgen_does_not_import_the_cad_stack(self):
        """Run in a subprocess: this one almost certainly has OCP loaded already."""
        code = (
            "import sys, cadgen, cad.build123d, cad.step, cad.urdf, cad.registry;"
            f"print('HEAVY:' + ','.join(m for m in {HEAVY!r} if m in sys.modules))"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        marked = [ln for ln in proc.stdout.splitlines() if ln.startswith("HEAVY:")]
        self.assertEqual(["HEAVY:"], marked, "importing cadgen pulled in the CAD stack")

    def test_model_body_helpers_do_not_import_the_cad_stack(self):
        """`from cad.build123d import closest_points` sits in a model's MODULE BODY, so the module behind it
        must defer the kernel -- its `import build123d` bound lazily (`_internal/lazy_kernel.py`)
        -- or every such model pays the ~2.5s import in the process that only asks the daemon to
        build it. `_flatten`, which earlier spellings still import from, defers it the same way."""
        code = (
            "import sys, cad.build123d._geometry, cad.build123d._flatten;"
            "from cad.build123d import closest_points;"
            "from cad._internal.lazy_kernel import loaded;"
            f"print('HEAVY:' + ','.join(m for m in {HEAVY!r} if loaded(m)))"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        marked = [ln for ln in proc.stdout.splitlines() if ln.startswith("HEAVY:")]
        self.assertEqual(["HEAVY:"], marked, "a helper's module imported the kernel at module scope")


if __name__ == "__main__":
    unittest.main()
