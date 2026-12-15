"""The library's engine stands alone: it imports nothing of the packages but itself, the document type
registry (``cad.registry``, with the producers it gathers: which producer makes a model's files of what
its body returned) and the table of earlier spellings (``cad._compat.aliases``), and a build loads nothing of them beyond what importing the library itself loads but libcad (``cad._libcad``), which keys its parts and saves its ``.xbf``. The engine's modules the server runs
-- the daemon, the registry, the live models' book, the document cache and the verbs as commands --
are the server's (``cad._cli.engine_verbs``, ``test_core_imports``), which takes its application and
telemetry from its own composition root."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests.python.support.paths import LIBRARY, SOURCE_PATH

ENGINE = LIBRARY / "src" / "cad" / "_engine"
# The packages' import names: cad (its earlier name, an alias of it, among them) and the forwarders earlier
# releases run.
OURS = {"cad", "cadgen", "cad_server"}
# Law 3: what the engine imports besides itself and the standard library. Pillow is the renderer's
# rasteriser (a dependency of the library's kernel already). OCCT draws every snapshot, of every kind,
# so no module drives a browser.
LIBRARIES = {"nanocct", "build123d", "bd_materials", "threejs_materials", "numpy", "PIL"}
# By module, what one imports beyond those: ezdxf, build123d's own DXF library, which the DXF
# export writes and checks a drawing with (the viewer's DXF pane draws in the page, by libcad's module); and
# libcad, a required dependency, whose library the server's pools read kernel files and a still's DXF through
# (``serve.py``'s jobs, in those processes alone), a file's still is read, meshed and drawn by in software, and a
# part's element table made of its shape bytes alone (``render/stills.py``, ``render/core.py``), a verb's default STEP, STL, 3MF and GLB are written by (``api.py``), and
# a mesh file is written as another by (``export/__init__.py``), a 3MF is zipped by, whichever writes it
# (``export/threemf.py``), a build's parts are keyed and its ``.xbf`` saved by (``document.py``), and a version a
# build wrote is handed to its file's reader in the parts' canonical form, meshed and opened for its structure by
# (``giving.py``) and taken at that reader's door by (``reading.py``).
BESIDES = {"export/dxf.py": {"ezdxf"}, "serve.py": {"cad._libcad"}, "render/stills.py": {"cad._libcad"},
           "render/core.py": {"cad._libcad"}, "api.py": {"cad._libcad"}, "export/__init__.py": {"cad._libcad"},
           "export/threemf.py": {"cad._libcad"}, "document.py": {"cad._libcad"}, "giving.py": {"cad._libcad"},
           "reading.py": {"cad._libcad"}}


def library_files() -> list[Path]:
    return sorted(ENGINE.rglob("*.py"))


# The library's modules the engine reads beside itself: the registry and the producers it gathers, the table of
# the library's earlier spellings (the standard library alone), which the engine's own (``cad._engine.xbf``) answer
# through, as every module's do, and the table of the variables' earlier spellings (``cad._compat.env``, the
# standard library alone), which the engine reads each variable by.
REGISTRY = {"cad.registry", "cad.build123d", "cad.build123d._producers", "cad.kicad", "cad.kicad._producers",
            "cad._compat.aliases", "cad._compat", "cad._compat.env", "cad._state", "cad._state.places"}  # and its folders (places), the engine's before


def ours_beyond_the_engine(name: str) -> bool:
    """Whether the module ``name`` is the packages' own and not the library's engine or its registry."""
    return name.split(".")[0] in OURS and name not in REGISTRY and not (
        name == "cad._engine" or name.startswith("cad._engine."))


class StandaloneTest(unittest.TestCase):
    def test_every_engine_module_imports_only_the_engine_of_the_packages(self) -> None:
        offenders = []
        files = library_files()
        self.assertGreater(len(files), 10)
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        offenders.append(f"{path.name}: a relative import")
                        continue
                    names = [node.module or ""]
                    if node.module in OURS:
                        names = [f"{node.module}.{alias.name}" for alias in node.names]
                for name in names:
                    if ours_beyond_the_engine(name) and name not in BESIDES.get(path.relative_to(ENGINE).as_posix(), ()):
                        offenders.append(f"{path.relative_to(ENGINE)}: {name}")
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                        "import_module", "__import__"):
                    for argument in node.args[:1]:
                        if isinstance(argument, ast.Constant) and ours_beyond_the_engine(str(argument.value)):
                            offenders.append(f"{path.relative_to(ENGINE)}: {argument.value}")
        self.assertEqual(offenders, [])

    def test_every_engine_module_imports_only_the_standard_library_and_the_engine_s_libraries(self) -> None:
        offenders = []
        for path in library_files():
            name = path.relative_to(ENGINE).as_posix()
            allowed = set(sys.stdlib_module_names) | LIBRARIES | {"cad"} | BESIDES.get(name, set())
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    roots = [node.module.split(".")[0]]
                else:
                    continue
                offenders += [f"{name}: {root}" for root in roots if root not in allowed]
        self.assertEqual(offenders, [])

    def test_a_build_loads_no_module_of_the_packages_but_the_engine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "part.py"
            script.write_text(textwrap.dedent("""
                import build123d as bd
                from cad._engine import model, step, stl

                @model("XBF/part.xbf")
                @step("part.step")
                @stl("part.stl")
                def part():
                    return bd.Box(1, 2, 3) - bd.Cylinder(0.3, 5)
            """), encoding="utf-8")
            code = textwrap.dedent(f"""
                import json, sys
                import cad
                ours = {sorted(OURS)!r}
                baseline = {{name for name in sys.modules if name.split(".")[0] in ours}}
                from pathlib import Path
                from cad._engine.build import build
                from cad._engine import document, serve, mesh
                reports = build(Path({str(script)!r}))
                document.load(Path({folder!r}) / "XBF/part.xbf").structure()
                loaded = {{name for name in sys.modules if name.split(".")[0] in ours}} - baseline
                print(json.dumps({{"ok": reports[0]["ok"], "extra": sorted(loaded)}}))
            """)
            env = {**os.environ, "PYTHONPATH": SOURCE_PATH}
            done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=folder)
            self.assertEqual(done.returncode, 0, done.stderr)
            answer = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertTrue(answer["ok"])
            self.assertEqual([name for name in answer["extra"] if ours_beyond_the_engine(name)], ["cad._libcad"])


if __name__ == "__main__":
    unittest.main()
