"""The library's earlier spellings: each the SAME object as its new path, saying so once.

The table is pinned here whole (``cad._compat.aliases``): an alias added or dropped is a change to
the library's public imports, made on purpose. Each warns with ``CadDeprecationWarning``, a
``FutureWarning`` so Python shows it by default, once per name per process, naming the new path at
the line of the program that spelled the old one -- which is what the person or agent who ran a
model reads, since a model's own process imports its script before any build.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad  # noqa: E402
from cad._compat import aliases  # noqa: E402
from cad._engine.ids import canonical  # noqa: E402

NAMES = {
    "cad": {"read_step": "cad.step.read", "memo": "cad.build123d.memo", "paint": "cad.build123d.paint"},
    "cad.build123d": {"unfold": "cad.build123d._dfm_sheet.unfold"},
}
MODULES = {
    "cad.ap242": "cad.build123d", "cad.gltf": "cad.build123d",
    "cad.model": "cad.xbf", "cad.engine.places": "cad._state.places",
}
# An integration's function a verb does now: what it runs, and the verb its warning names.
VERBS = {"cad.build123d": {"dfm": ("cad.build123d._dfm_check.dfm", "cad.dfm")}}


def _new(path: str):
    module, _, name = path.rpartition(".")
    return getattr(importlib.import_module(module), name)


class TheAliases(unittest.TestCase):
    def test_the_table_is_pinned(self) -> None:
        self.assertEqual(NAMES, aliases.NAME_ALIASES)
        self.assertEqual(MODULES, aliases.MODULE_ALIASES)
        self.assertEqual(VERBS, aliases.VERB_ALIASES)
        self.assertTrue(issubclass(cad.CadDeprecationWarning, FutureWarning))

    def test_each_alias_is_the_object_its_new_path_names_and_is_in_no_all(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", cad.CadDeprecationWarning)
            for owner, names in NAMES.items():
                module = importlib.import_module(owner)
                for old, new in names.items():
                    with self.subTest(alias=f"{owner}.{old}"):
                        self.assertIs(getattr(module, old), _new(new))
                        self.assertNotIn(old, getattr(module, "__all__", ()))
            for old, new in MODULES.items():
                with self.subTest(alias=old):
                    self.assertIs(importlib.import_module(old), importlib.import_module(new))
                    self.assertEqual(new, importlib.import_module(new).__spec__.name, "the module keeps its own spec")

    def test_an_alias_warns_once_per_process_naming_the_new_path_at_the_callers_line(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "old.py"
            script.write_text("from cad import read_step\nimport cad\ncad.read_step\ncad.paint\n"
                              "from cad.ap242 import mechanism_state\n", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120)
            program = subprocess.run([sys.executable, "-P", "-m", "cad._internal.program", str(script)],
                                     capture_output=True, text=True, encoding="utf-8", timeout=120)
            named = canonical(script)  # the one spelling a run names its script by (a temporary folder's real name)
        self.assertEqual(0, proc.returncode, proc.stderr)
        for said in (proc.stderr, program.stderr):
            lines = [line for line in said.splitlines() if "CadDeprecationWarning" in line]
            self.assertEqual([f"{named}:1: CadDeprecationWarning: cad.read_step is deprecated; use cad.step.read",
                              f"{named}:4: CadDeprecationWarning: cad.paint is deprecated; use cad.build123d.paint",
                              f"{named}:5: CadDeprecationWarning: cad.ap242 is deprecated; use cad.build123d"], lines)

    def test_a_file_run_through_a_linked_folder_is_named_as_the_run_names_it(self) -> None:
        # The run's own lines name the script by its one spelling (``ids.canonical``: links resolved); the warning
        # names it so too, never by the link it was run through.
        with tempfile.TemporaryDirectory() as folder:
            real = Path(folder) / "real"
            real.mkdir()
            script = real / "old.py"
            script.write_text("import cad\ncad.read_step\n", encoding="utf-8")
            try:
                os.symlink(real, Path(folder) / "link", target_is_directory=True)
            except OSError as error:  # Windows without the right to make one
                self.skipTest(f"no symbolic link here: {error}")
            proc = subprocess.run([sys.executable, str(Path(folder) / "link" / "old.py")], capture_output=True,
                                  text=True, timeout=120)
            named = canonical(script)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([f"{named}:2: CadDeprecationWarning: cad.read_step is deprecated; use cad.step.read"],
                         [line for line in proc.stderr.splitlines() if "CadDeprecationWarning" in line])

    def test_what_another_process_said_is_not_said_again_and_a_file_run_by_a_relative_path_is_named_absolute(self) -> None:
        # A worker importing a script its program imported already ignores what that import says (cad._engine.build),
        # and each counts as said: once a run. What is said names the file by its absolute path, though it was run
        # by a path relative to the working folder.
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "arm.py"
            script.write_text("import cad, warnings\nwith warnings.catch_warnings():\n"
                              "    warnings.filterwarnings('ignore', category=FutureWarning)\n"
                              "    cad.read_step\ncad.read_step\ncad.memo\n", encoding="utf-8")
            proc = subprocess.run([sys.executable, "arm.py"], capture_output=True, text=True, timeout=120, cwd=folder)
            named = canonical(Path(folder) / "arm.py")  # the working folder as the process reads it
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([f"{named}:6: CadDeprecationWarning: cad.memo is deprecated; use cad.build123d.memo"],
                         [line for line in proc.stderr.splitlines() if "CadDeprecationWarning" in line])

    def test_a_removed_spelling_fails_as_a_name_the_library_never_had(self) -> None:
        # Spellings that warned through 0.11 and nothing of cad's used: no alias answers them, and no pointer.
        for module in ("cad.findings", "cad.xml_common", "cad.check_fonts", "cad.urdf_source", "cad.srdf_source",
                       "cad.srdf_validation", "cad.geometry", "cad.flatten"):
            with self.subTest(module=module), self.assertRaises(ModuleNotFoundError):
                importlib.import_module(module)
        for owner, name in (("cad", "read_xbf"), ("cad", "read_mesh"), ("cad.results", "ValidationResult"),
                            ("cad.results", "ValidationIssue"), *(("cad.build123d", name) for name in (
                                "flat_pattern", "planar_faces", "flatten_face", "flatten_faces", "union_faces",
                                "offset_profile")),
                            ("cad.mujoco", "compile_model"), ("cad.mujoco", "compile_findings")):
            with self.subTest(name=f"{owner}.{name}"), self.assertRaises(AttributeError):
                getattr(importlib.import_module(owner), name)
        from cad.results import CheckFinding, CheckResult

        self.assertFalse(hasattr(CheckResult, "issues") or hasattr(CheckFinding, "element"))

    def test_every_module_alias_answers_every_name_its_0_10_module_exported(self) -> None:
        # What each 0.10 module exported, beyond its private names: each resolves through its alias.
        exported = {
            "cad.ap242": ("configuration_sequence", "gear_pair", "mechanism_state", "posed", "rack_and_pinion_pair",
                          "screw_pair"),
            "cad.gltf": ("animation",),
        }
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", cad.CadDeprecationWarning)
            for old, names in exported.items():
                module = importlib.import_module(old)
                for name in names:
                    with self.subTest(name=f"{old}.{name}"):
                        self.assertTrue(hasattr(module, name))


if __name__ == "__main__":
    unittest.main()
