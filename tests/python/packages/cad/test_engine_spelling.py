"""``cad.engine``, the engine's earlier spelling: every module under it is the module of the same name under
``cad._engine`` (its folders' module, ``places``, is ``cad._state.places``), handed out with one warning for the
package, and ``python -m cad.engine.<x>`` still runs ``cad._engine.<x>``: scripts import it, and an earlier server
starts its reader and its worker by it in an environment that holds a later library."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from tests.python.support.paths import SOURCE_PATH

_ONE_PROCESS = """
import warnings
with warnings.catch_warnings(record=True) as said:
    warnings.simplefilter("always")
    import cad.engine
    import cad.engine.serve
    import cad.engine.places
    from cad.engine.export.dxf import validate_drawing_document
    from cad.engine import model
import cad._engine, cad._engine.serve, cad._engine.model, cad._engine.export.dxf, cad._state.places
assert cad.engine is cad._engine
assert cad.engine.serve is cad._engine.serve and cad._engine.serve.__spec__.name == "cad._engine.serve"
assert model is cad._engine.model
assert validate_drawing_document is cad._engine.export.dxf.validate_drawing_document
assert sys.modules["cad.engine.places"] is cad._state.places
print("\\n".join(str(each.message) for each in said if each.category.__name__ == "CadDeprecationWarning"))
"""


def _python(*args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PYTHONPATH": SOURCE_PATH})


class TheEngineSpelling(unittest.TestCase):
    def test_each_module_is_the_engine_s_own_and_the_package_warns_once(self) -> None:
        done = _python("-c", "import sys\n" + _ONE_PROCESS)
        self.assertEqual(0, done.returncode, done.stderr)
        said = done.stdout.splitlines()
        self.assertEqual(said, ["cad.engine is deprecated; use cad's public names (the engine is private now, as "
                                "cad._engine)", "cad.engine.places is deprecated; use cad._state.places"])

    def test_a_module_under_it_still_runs_as_a_program(self) -> None:
        done = _python("-m", "cad.engine.reader")  # the reader process: no request, so it exits at once
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("cad.engine is deprecated", done.stderr)

    def test_a_module_it_never_had_is_missing_by_its_own_name(self) -> None:
        done = _python("-c", "import cad.engine.no_such_module")
        self.assertNotEqual(0, done.returncode)
        self.assertIn("No module named 'cad.engine.no_such_module'", done.stderr)


if __name__ == "__main__":
    unittest.main()
