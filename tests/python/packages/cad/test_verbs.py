"""The library's two verbs on what a program holds (``cad.export``, ``cad.save``), the file types' callable forms
(``xbf(shape, path)``, ``step(shape, path)``), which answer as those verbs do and say once that they are deprecated,
and the functions the library had for a file (``cad.inspect``, ``cad.dfm``, ``cad.step.export``, ``cad.kicad.drc``,
...), each of which answers in one line that names the ``cad`` command that does it.

Nothing here builds or needs the CAD kernel: the engine's verbs and the writers are stood in for where a call
would reach them.
"""

from __future__ import annotations

import re
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import cad
from cad._compat import aliases
from cad._internal import verbs
from cad._internal.refused import ArgumentRefused
from cad._engine import api


def _handle() -> api.Document:
    """The handle a model's call returns, of a document no test reads."""
    return api.Document("arm", Path("arm.py"), {"ok": True, "id": "arm"}, Path.cwd())


class Said:
    """What the deprecations said meanwhile: each warning's message and the file it named."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.case = case

    def __enter__(self) -> list[warnings.WarningMessage]:
        aliases._WARNED.clear()  # each name is said once a process: once more in each test
        self._catcher = warnings.catch_warnings(record=True)
        self.caught = self._catcher.__enter__()
        warnings.simplefilter("always")
        return self.caught

    def __exit__(self, *exc: object) -> None:
        self._catcher.__exit__(*exc)


def _deprecations(caught: list[warnings.WarningMessage]) -> list[str]:
    return [str(found.message) for found in caught if issubclass(found.category, cad.CadDeprecationWarning)]


_FILE = "what is done to a file is the cad command's"


class TheVerbs(unittest.TestCase):
    def test_the_root_holds_the_two_verbs_on_what_a_program_holds(self) -> None:
        for name in ("export", "save"):
            with self.subTest(name=name):
                self.assertIn(name, cad.__all__)
                self.assertIs(getattr(cad, name), getattr(verbs, name))

    def test_a_file_is_refused_in_one_line_that_names_the_command(self) -> None:
        with mock.patch.object(api, "export", side_effect=AssertionError("ran")):
            for source in ("arm.step", Path("arm.xbf"), "board.kicad_pcb"):
                with self.subTest(source=source), self.assertRaises(TypeError) as refused:
                    cad.export(source, "arm.glb")
                self.assertEqual("cad.export writes a shape or the handle a model's call returns, not a file "
                                 f"({source}): {_FILE}, `cad export SRC DST`", str(refused.exception))


class WhatTheLibraryHadForAFile(unittest.TestCase):
    """Each function the library had for a file is gone (0.12) and says so in one line that names the command: an
    ``ImportError``, by attribute and by import alike."""

    def said(self, owner: str, name: str) -> str:
        with self.assertRaises(ImportError) as by_import:
            exec(f"from {owner} import {name}", {})  # noqa: S102 - the import a script spells
        with self.assertRaises(ImportError) as by_attribute:
            exec(f"import {owner}\n{owner}.{name}", {})  # noqa: S102 - the attribute a script spells
        self.assertEqual(str(by_import.exception), str(by_attribute.exception))
        self.assertEqual(f"{owner}.{name}", by_import.exception.name)
        return str(by_import.exception)

    def test_the_root_s_verbs_on_a_file(self) -> None:
        for name, command in (("inspect", "cad inspect FILE"), ("snapshot", "cad snapshot SRC OUT.png"),
                              ("dfm", "cad dfm FILE"), ("fea", "cad fea FILE")):
            with self.subTest(name=name):
                self.assertNotIn(name, cad.__all__)
                self.assertEqual(f"cad.{name} is no longer part of cad (removed in 0.12): {_FILE}, `{command}` "
                                 "(--json answers its result as data)", self.said("cad", name))

    def test_each_type_s_operations(self) -> None:
        from cad._internal.document_type import _NEW as NEW_IN_012
        from cad.registry import DOCUMENT_TYPES

        commands = {"export": "cad export SRC DST", "snapshot": "cad snapshot SRC OUT.png",
                    "inspect": "cad inspect FILE", "dfm": "cad dfm FILE", "validate": "cad inspect FILE",
                    "interference": "cad inspect FILE --interference", "ranges": "cad inspect FILE --ranges",
                    "solve": "cad fea FILE", "drc": "cad kicad drc BOARD", "erc": "cad kicad erc SCHEMATIC"}
        # What a type had as a function until 0.12; an operation new in the command (a DXF's checks) never was one.
        cases = [(entry.id, name) for entry in DOCUMENT_TYPES.values() for name in entry.operation_names
                 if name not in NEW_IN_012.get(entry.id, ())]
        cases += [("kicad_pcb", "drc"), ("kicad_sch", "erc")]
        self.assertGreater(len(cases), 30)
        for document_type, name in cases:
            with self.subTest(name=f"cad.{document_type}.{name}"):
                said = self.said(f"cad.{document_type}", name)
                self.assertTrue(said.startswith(f"cad.{document_type}.{name} is no longer part of cad (removed in "
                                                f"0.12): {_FILE}, `{commands[name]}` (--json answers its result as "
                                                "data)"), said)
                self.assertEqual(said.endswith("; cad.export writes a shape or a model's handle a program holds"),
                                 name == "export", said)
                self.assertNotIn(name, dir(getattr(cad, document_type)))

    def test_the_integrations_checks_and_the_dxf_s(self) -> None:
        for owner, name, command in (("cad.kicad", "drc", "cad kicad drc BOARD"),
                                     ("cad.kicad", "erc", "cad kicad erc SCHEMATIC"),
                                     ("cad.mujoco", "check", "cad mujoco check FILE"),
                                     ("cad.dxf", "check", "cad inspect plate.dxf")):
            with self.subTest(name=f"{owner}.{name}"):
                self.assertEqual(f"{owner}.{name} is no longer part of cad (removed in 0.12): {_FILE}, `{command}` "
                                 "(--json answers its result as data)", self.said(owner, name))

    def test_the_manufacturing_checks_of_a_live_shape(self) -> None:
        import cad.build123d

        for name, process in (("dfm", ""), ("cnc", " --process cnc"), ("sheet_metal", " --process sheet"),
                              ("molding", " --process molding"), ("printing", " --process printing")):
            with self.subTest(name=name):
                self.assertNotIn(name, cad.build123d.__all__)
                self.assertEqual(f"cad.build123d.{name} is no longer part of cad (removed in 0.12): the manufacturing "
                                 "check is the cad command's, of a file: write the shape (cad.export(shape, "
                                 f"'part.step')) and run `cad dfm part.step{process}` (--json answers its result as "
                                 "data)", self.said("cad.build123d", name))

    def test_a_handle_draws_nothing_and_has_no_url(self) -> None:
        handle = _handle()
        self.assertFalse(hasattr(handle, "snapshot") or hasattr(handle, "url"))

class TheEarlierSpellings(unittest.TestCase):
    """What cad drew and read of a KiCad file, and the runner of an operation in another environment."""

    def test_what_cad_drew_and_read_of_a_kicad_file_says_in_one_line_what_does_it_now(self) -> None:
        # Gone in 0.12 with no release of warnings: what each did is no longer in cad to do (the migration guide).
        board = "a board is read through KiPy inside its edit (with kicad_pcb.edit(path) as board:)"
        schematic = "a schematic is read through KiPy inside its edit (with kicad_sch.edit(path) as schematic:)"
        removed = {"kicad_pcb": {"snapshot": "KiCad's own plot of a board is cad run kicad-cli pcb export png ...",
                                 "inspect": "KiCad's own summary of a board is cad run kicad-cli pcb export stats ..., "
                                            f"and {board}",
                                 "read": f"{board}: board.get_footprints(), board.get_nets(), board.get_tracks(), ...",
                                 "inside": board},
                   "kicad_sch": {"snapshot": "KiCad's own plot of a schematic is cad run kicad-cli sch export png ...",
                                 "inspect": schematic, "read": f"{schematic}: schematic.get_symbols(), ..."}}
        for document_type, names in removed.items():
            module = getattr(cad, document_type)
            self.assertEqual(sorted(names), sorted(module.REMOVED))
            self.assertEqual(["edit"], module.__all__)
            self.assertNotIn("read", dir(module))
            for name, instead in names.items():
                named = (f"cad.{document_type}.{name}, the even-odd test of kicad_pcb.read's shapes," if name == "inside"
                         else f"cad.{document_type}.{name}")
                said = f"{named} is no longer part of cad (removed in 0.12): {instead}"
                with self.subTest(f"from cad.{document_type} import {name}"), self.assertRaises(ImportError) as caught:
                    exec(f"from cad.{document_type} import {name}", {})  # noqa: S102 - the import a script spells
                self.assertEqual(said, str(caught.exception))
                with self.subTest(f"cad.{document_type}.{name}"), self.assertRaises(ImportError) as caught:
                    getattr(module, name)
                self.assertEqual(said, str(caught.exception))
                self.assertNotIn(name, module.__all__)
        with self.assertRaises(AttributeError):
            cad.kicad_pcb.no_such_name  # noqa: B018 - any other name is the type's own refusal

    def test_the_runner_of_an_operation_in_another_environment_says_nothing(self) -> None:
        """The command runs an operation in an integration's environment by ``python -m cad._internal.operation``,
        which is ``__main__`` there, no module of the library's by its name: it runs the type's operation, never the
        alias, so nothing is said to the person who typed the command."""
        import json
        import os
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as folder:
            robot = Path(folder) / "robot.urdf"
            robot.write_text('<robot name="r"><link name="base"/></robot>', encoding="utf-8")
            request = json.dumps({"type": "urdf", "operation": "validate", "args": [str(robot)], "kwargs": {}})
            done = subprocess.run([sys.executable, "-W", "always", "-m", "cad._internal.operation"], input=request,
                                  text=True, capture_output=True, check=True, timeout=120,
                                  env={**os.environ, "PYTHONPATH": os.pathsep.join(path for path in sys.path if path)})
        self.assertTrue(json.loads(done.stdout.strip().splitlines()[-1])["result"]["ok"], done.stdout)
        self.assertNotIn("deprecated", done.stderr)


class TheDestination(unittest.TestCase):
    """``cad.export(handle, dst, as_=None)``: what is written is what ``dst`` says, a file by its suffix, and ``as_``
    names the kind only where ``dst`` cannot, agreeing with it where ``dst`` says it. Each refusal comes before
    anything runs, naming what fits."""

    def test_a_document_s_export_is_one_file_and_as_agrees_with_its_suffix(self) -> None:
        arm = _handle()
        with mock.patch.object(api, "export", return_value=["written"]) as export:
            self.assertEqual(["written"], cad.export(arm, "arm.step", as_="step"))
            self.assertEqual(["written"], cad.export(arm, "arm.3mf", "3mf"))
            self.assertEqual(["written"], cad.export(arm, "arm.xml", as_="mjcf"))
            self.assertEqual(["written"], cad.export(arm, "copy.xbf", tolerance=0.1))
        self.assertEqual([(call.args, call.kwargs) for call in export.call_args_list],
                         [((arm, "arm.step"), {}), ((arm, "arm.3mf"), {}), ((arm, "arm.xml"), {}),
                          ((arm, "copy.xbf"), {"tolerance": 0.1})])
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(api, "export", side_effect=AssertionError("ran")):
            for dst, as_, said in (
                    ("out/", None, "out/ is a folder, and the export is one file: name the file"),
                    (folder, None, f"{folder} is a folder, and the export is one file"),
                    ("arm.step", "glb", "arm.step's suffix says STEP, and as_=glb says GLB: they must agree"),
                    ("arm.urdf", "mjcf", "arm.urdf's suffix says URDF, and as_=mjcf says MJCF: they must agree"),
                    ("arm.step", "gerbers", "as_=gerbers: the export is one of step, glb, stl, 3mf, dxf, xbf, mjcf, "
                                            "urdf")):
                with self.subTest(dst=dst, as_=as_), self.assertRaisesRegex(ArgumentRefused, re.escape(said)):
                    cad.export(arm, dst, as_=as_)
            with self.assertRaisesRegex(TypeError, "cad.export writes to one destination: call it once for each"):
                cad.export(arm, ["arm.step", "arm.glb"])


class AShape(unittest.TestCase):
    """A shape a program holds: saved as a model's ``.xbf`` (``cad.save``), exported to any other file
    (``cad.export``); the file types' callable forms are their earlier spellings."""

    SHAPE = object()  # a stand-in: the writers that take it are stood in for too

    def test_save_hands_a_shape_over_as_its_xbf_and_refuses_any_other_file(self) -> None:
        with mock.patch.object(api, "hand_over", return_value="handle") as hand_over:
            self.assertEqual("handle", cad.save(self.SHAPE, "part.xbf"))
        (shape, name), options = hand_over.call_args
        self.assertEqual((shape, name, options["out"]), (self.SHAPE, None, "part.xbf"))
        self.assertEqual(Path(__file__).name, Path(options["frame"].f_code.co_filename).name, "the caller's script")
        for call, said in ((lambda: cad.save(self.SHAPE), "give the model's .xbf"),
                           (lambda: cad.save(self.SHAPE, "part.step"), r"cad.export\(shape, 'part.step'\)"),
                           (lambda: cad.save("part.xbf", "copy.xbf"), "a model's document is its .xbf already")):
            with self.subTest(said=said), self.assertRaisesRegex((TypeError, ValueError), said):
                call()

    def test_export_writes_a_shape_s_other_files_and_names_save_for_its_xbf(self) -> None:
        with mock.patch.object(api, "write_shape", return_value=Path("part.step")) as write:
            self.assertEqual(Path("part.step"), cad.export(self.SHAPE, "part.step"))
            cad.export(self.SHAPE, "part.stl", tolerance=0.02)
        self.assertEqual(write.call_args_list[0].args[:4], (self.SHAPE, "step", "part.step", None))
        self.assertEqual(write.call_args_list[1].args[5:], (0.02, None))
        with self.assertRaisesRegex(ValueError, r"cad.save\(shape, 'part.xbf'\)"):
            cad.export(self.SHAPE, "part.xbf")
        with self.assertRaisesRegex(TypeError, "give where to write it"):
            cad.export(self.SHAPE)
        with self.assertRaisesRegex(TypeError, "takes no tolerance or angle"):
            cad.export(self.SHAPE, "part.step", tolerance=0.02)
        # One file, named: as_ agrees with its suffix, and a folder is no file -- each refused before it is written.
        with mock.patch.object(api, "write_shape", return_value=Path("part.3mf")) as write:
            self.assertEqual(Path("part.3mf"), cad.export(self.SHAPE, "part.3mf", as_="3mf"))
        self.assertEqual(write.call_args.args[:3], (self.SHAPE, "threemf", "part.3mf"))
        with mock.patch.object(api, "write_shape", side_effect=AssertionError("written")):
            for dst, as_, said in (("part.step", "glb", "part.step's suffix says STEP, and as_=glb says GLB: they must "
                                                        "agree"),
                                   ("parts/", None, "parts/ is a folder, and the export is one file: name the file")):
                with self.subTest(dst=dst), self.assertRaisesRegex(ArgumentRefused, re.escape(said)):
                    cad.export(self.SHAPE, dst, as_=as_)

    def test_the_callable_forms_still_work_and_name_save_and_export(self) -> None:
        with mock.patch.object(api, "hand_over", return_value="handle"), \
                mock.patch.object(api, "write_shape", return_value=Path("plate.step")), Said(self) as caught:
            self.assertEqual("handle", cad.xbf(self.SHAPE, "plate.xbf"))
            self.assertEqual("handle", cad.xbf(self.SHAPE, name="plate"))
            self.assertEqual(Path("plate.step"), cad.step(self.SHAPE, "plate.step"))
        self.assertEqual(["cad.xbf(shape, ...) is deprecated; use cad.save(shape, 'part.xbf')",
                          "cad.step(shape, ...) is deprecated; use cad.export(shape, 'part.step')"],
                         _deprecations(caught))

    def test_the_decorators_and_the_readers_say_nothing(self) -> None:
        with Said(self) as caught:
            def arm():
                return None

            cad.xbf(arm)
            cad.xbf("XBF/arm.xbf")
            cad.step("STEP/arm.step")
            cad.step()
            self.assertTrue(callable(cad.xbf.read) and callable(cad.step.read))
        self.assertEqual([], _deprecations(caught))


if __name__ == "__main__":
    unittest.main()
