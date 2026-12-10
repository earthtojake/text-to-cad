"""The library's public surface, name by name: what writes a model, and nothing that is done to a file.

The library is for writing models and the ``cad`` command is the one home of every operation on a file (law 20).
This file is the list: the root's names, each document type's, each integration's and a model's handle's. A name
added to the library is added here, and one that is an operation on a file has no place in it: it is the
command's. Every name the library had for a file answers in one line that names the command (``REMOVED``), and
that list is here too.
"""

from __future__ import annotations

import importlib
import unittest
from pathlib import Path

import cad
from cad._engine.api import Document
from cad._internal.document_type import _NEW as NEW_IN_012
from cad.registry import DOCUMENT_TYPES, INTEGRATIONS

# ``import cad``.
ROOT = ("__version__", "CadDeprecationWarning", "save", "export",
        "xbf", "step", "stl", "glb", "threemf", "dxf", "urdf", "srdf", "kicad_pcb", "kicad_sch", "gsl")

# Each document type: whether it is a decorator (a type a model makes; an authored file's has none), and the names
# it has beside it.
TYPES = {
    "xbf": (True, ("read", "param")),
    "step": (True, ("read",)),
    "stl": (True, ("read",)),
    "glb": (True, ()),
    "threemf": (True, ()),
    "dxf": (True, ()),
    "urdf": (False, ()),
    "srdf": (False, ()),
    "kicad_pcb": (False, ("edit",)),
    "kicad_sch": (False, ("edit",)),
    "gsl": (False, ()),
}

# Each integration's namespace (``cad.registry.INTEGRATIONS``) and the library's two other public modules: the names
# its ``__all__`` declares, none for one whose code only the command runs.
MODULES = {
    "cad.build123d": ("mechanism_state", "configuration_sequence", "gear_pair", "rack_and_pinion_pair", "screw_pair",
                      "posed", "animation", "memo", "paint", "GeometryError", "GeometryIssue", "ClosestPoints",
                      "MassProperties", "closest_points", "overlap_volume", "is_sound", "topology_errors",
                      "boundary_edges", "self_intersections", "mass_properties", "frame", "body", "limits", "mass",
                      "point_mass", "free", "link", "materials"),
    "cad.kicad": (),
    "cad.trimesh": ("printing", "orientations"),
    "cad.mujoco": ("spec", "fit", "save", "collisions", "decompose", "parts"),
    "cad.coacd": (),
    "cad.netgen": (),
    "cad.calculix": (),
    "cad.blender": ("load", "Model", "Clip"),
    "cad.omega": (),
    "cad.orcaslicer": (),
    "cad.eng_drawing": ("eng_drawing", "Sheet", "View", "SHEET_SIZES"),
    "cad.results": (),
}

# A model's handle, what its call returns: its document's id and name, the build's report of it and where it ran,
# the built shape, the files written, and the one verb the library has for it. ``inside`` makes a child's handle
# within the build that runs it (the engine's).
HANDLE = ("id", "name", "ok", "shape", "files", "export", "report", "script", "cwd", "inside")

# The names the library had for a file and has no more, by the module that answers each.
REMOVED = {
    "cad": ("inspect", "snapshot", "dfm", "fea"),
    "cad.build123d": ("dfm", "cnc", "sheet_metal", "molding", "printing", "leaves"),
    "cad.kicad": ("drc", "erc", "route", "Routed"),
    "cad.mujoco": ("check",),
    "cad.dxf": ("check",),
    "cad.kicad_pcb": ("read", "inside", "inspect", "snapshot"),
    "cad.kicad_sch": ("read", "inspect", "snapshot"),
}

# What is done to a file, under any name the library ever gave it: no public name of the library's is one.
OPERATIONS = {"inspect", "snapshot", "dfm", "fea", "check", "validate", "interference", "ranges", "solve", "drc", "erc",
              "thumbnails"}


class LibrarySurface(unittest.TestCase):
    def test_the_root_is_its_fifteen_names(self) -> None:
        self.assertEqual(15, len(ROOT))
        self.assertEqual(sorted(ROOT), sorted(cad.__all__))
        self.assertEqual(sorted(TYPES), sorted(DOCUMENT_TYPES))
        for name in ROOT:
            with self.subTest(name=name):
                self.assertIsNotNone(getattr(cad, name))
        # ``dir(cad)`` offers those and the submodules a process has imported, nothing else.
        offered = {name for name in dir(cad) if not name.startswith("_")} - {"__version__"}
        self.assertEqual(set(), {name for name in offered - set(ROOT)
                                 if getattr(getattr(cad, name), "__name__", "") != f"cad.{name}"})

    def test_each_document_type_is_its_decorator_and_its_own_names(self) -> None:
        for name, (decorator, names) in TYPES.items():
            with self.subTest(name=f"cad.{name}"):
                document_type = getattr(cad, name)
                self.assertEqual(decorator, bool(document_type.entry.decorator))
                self.assertEqual(sorted(names), [found for found in dir(document_type) if not found.startswith("__")])
                for found in names:
                    self.assertTrue(callable(getattr(document_type, found)), found)
                # What the type says it has, asked for a name it has not.
                with self.assertRaises(AttributeError) as refused:
                    document_type.no_such_name
                has = [*([name] if decorator else []), *names]
                self.assertIn(f"it has {', '.join(has) or 'no names of its own'}, and the command",
                              str(refused.exception))
                # Every operation the registry gives the type is the command's: asked of the library, an
                # ImportError that names it where the type's package had it as a function until 0.12, and a name it
                # never had where it is new (a DXF's checks).
                for operation in document_type.entry.operation_names:
                    if operation in NEW_IN_012.get(document_type.entry.id, ()):
                        with self.assertRaises(AttributeError):
                            getattr(document_type, operation)
                        continue
                    with self.assertRaises(ImportError) as gone:
                        getattr(document_type, operation)
                    self.assertIn("what is done to a file is the cad command's, `cad ", str(gone.exception))

    def test_each_integration_s_namespace_is_its_declared_names(self) -> None:
        self.assertEqual(sorted(f"cad.{name}" for name in INTEGRATIONS),
                         sorted(set(MODULES) - {"cad.eng_drawing", "cad.results"}))
        for module_name, names in MODULES.items():
            with self.subTest(module=module_name):
                module = importlib.import_module(module_name)
                # Its ``__all__`` alone: a name loads its tool on first use, which this environment may not hold.
                self.assertEqual(sorted(names), sorted(getattr(module, "__all__", ())))

    def test_a_model_s_handle_is_its_document_and_one_verb(self) -> None:
        handle = Document("arm", Path("arm.py"), {"ok": True, "id": "arm.py#arm"}, Path("."))
        self.assertEqual(sorted(HANDLE), [name for name in dir(handle) if not name.startswith("_")])
        self.assertEqual(("arm.py#arm", "arm", True, {}), (handle.id, handle.name, handle.ok, handle.files))
        for name in ("snapshot", "inspect", "dfm", "fea", "url"):
            self.assertFalse(hasattr(handle, name), name)

    def test_no_public_name_is_an_operation_on_a_file(self) -> None:
        public = {"cad": ROOT, **{f"cad.{name}": names for name, (_, names) in TYPES.items()}, **MODULES,
                  "a handle": HANDLE}
        for owner, names in public.items():
            with self.subTest(owner=owner):
                self.assertEqual(set(), set(names) & OPERATIONS)
        # ``export`` is the one operation of the registry the library has too, of what a program holds; every other
        # one, a type's or an integration's, is listed above as the command's.
        registered = {name for entry in DOCUMENT_TYPES.values() for name in entry.operation_names}
        registered |= {name for entry in INTEGRATIONS.values() for name in entry.operation_names}
        self.assertEqual({"export"}, registered - OPERATIONS)

    def test_every_name_the_library_had_for_a_file_answers_in_one_line(self) -> None:
        for module_name, names in REMOVED.items():
            module = importlib.import_module(module_name)
            with self.subTest(module=module_name):
                self.assertEqual(sorted(names), sorted(module.REMOVED))
            for name in names:
                with self.subTest(name=f"{module_name}.{name}"), self.assertRaises(ImportError) as gone:
                    getattr(module, name)
                self.assertTrue(str(gone.exception).startswith(f"{module_name}.{name}"), str(gone.exception))
                self.assertIn("is no longer part of cad (removed in 0.12)", str(gone.exception))
                self.assertEqual(1, len(str(gone.exception).splitlines()))
        # A module with no such table had no name for a file.
        for module_name in set(MODULES) - set(REMOVED):
            with self.subTest(module=module_name):
                self.assertFalse(hasattr(importlib.import_module(module_name), "REMOVED"))


if __name__ == "__main__":
    unittest.main()
