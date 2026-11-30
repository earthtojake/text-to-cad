"""``cad.kicad_pcb`` and what a KiCad project's own files name import the standard library and each other alone.

The server lists a board's or a schematic's project files for its page, shares them and answers a board's 3D models
in its own process, where the CAD kernel and kicode are not installed: which STEP a board's 3D model is
(``cad.kicad._models3d``) and what a project's own files name (``cad.kicad._files``) are the standard library's alone,
and so is ``cad.kicad_pcb``, which hands its DRC, exports and edit to the kicad integration only when they run
(``_check``, ``_export``, ``_session``: kicode's names, imported where kicad-cli runs). Static, over the AST, so a lazy
or function-local import counts too.
"""

from __future__ import annotations

import ast
import sys
import unittest

from tests.python.support.paths import LIBRARY

SOURCE = LIBRARY / "src" / "cad"
#: The kicad integration's modules of the standard library alone, which the server imports.
INTEGRATION = ("cad.kicad._models3d", "cad.kicad._files")
FAMILY = [SOURCE / "kicad_pcb" / "__init__.py", *(SOURCE / "kicad" / f"{name.rpartition('.')[2]}.py" for name in INTEGRATION)]


def imported(path) -> set[str]:
    package = ".".join(("cad", *path.parent.relative_to(SOURCE).parts))
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(f"{package}.{node.module}" if node.level and node.module else package if node.level
                      else node.module or "")
    return found


class KicadFilesAreStdlibPure(unittest.TestCase):
    def test_the_family_imports_the_standard_library_and_itself_alone(self) -> None:
        self.assertTrue(all(path.is_file() for path in FAMILY), FAMILY)
        offenders = sorted(f"{path.relative_to(SOURCE)}: {name}" for path in FAMILY for name in imported(path)
                           if name != "__future__" and name.partition(".")[0] not in sys.stdlib_module_names
                           and name not in INTEGRATION
                           and name not in ("cad._internal.document_type",  # cad.kicad_pcb is a DocumentType
                                            "cad.registry",  # what its removed names say does it now
                                            "cad.results", "cad.kicad._check", "cad.kicad._export", "cad.kicad._session"))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
