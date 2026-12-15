"""The URDF/SRDF VALIDATION family in cad must stay stdlib-pure.

These modules are deliberately extraction-ready: robot-description validation is a
text/XML problem, not a CAD-kernel problem, and keeping the family free of
nanocct/build123d/numpy is what preserves the option of breaking it back out of cad
(or running it in an environment without the heavy dependency set). A heavy import
added in passing would silently destroy that property — every suite would still
pass, because the test environment has the kernel installed.

Static check over the AST (not an import-time sys.modules probe) so an offending
import is caught even when it is lazy, conditional, or function-local. Drawing a robot
is the engine's (`cad snapshot` draws one), outside this family.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
# Where each package of the family lives: the library's and the server's source trees.
LIBRARY_SRC = REPO_ROOT / "packages" / "cad" / "src"
SERVER_SRC = REPO_ROOT / "packages" / "cad" / "src"
OURS = ("cad", "cad_server", "cadgen")

FAMILY = [
    LIBRARY_SRC / "cad" / name for name in (
        "urdf/_source.py",
        "srdf/_source.py",
        "srdf/_validation.py",
        "_internal/findings.py",
        "_internal/xml_common.py",
        # The document types the CLIs are shells over (packages/cad/README.md). They are the
        # family's front door now, so they inherit its purity rule.
        "urdf/__init__.py",
        "srdf/__init__.py",
        # Their checks, what `cad inspect` of a URDF or an SRDF runs.
        "urdf/_check.py",
        "srdf/_check.py",
        "_internal/document_type.py",
        "_compat/aliases.py",
        "registry.py",
        "_internal/validation_door.py",
        "_engine/mesh_uri.py",  # what every reader of a mesh reference resolves it with
        "_engine/urdf_source.py",  # the URDF (and SRDF) reader: the stills' and the payload's, stdlib only
        "_engine/robot_model.py",  # the one articulation the readers make
    )
]

# Heavy roots that would break extraction-readiness. The packages themselves are allowed only
# for the family's own light members (findings, xml_common, and each other).
FORBIDDEN_ROOTS = {"nanocct", "build123d", "numpy", "ocp_tessellate", "ezdxf", "playwright"}
ALLOWED_CADGEN = {
    "cad._internal.findings",
    "cad._internal.xml_common",
    "cad.urdf._source",
    "cad.srdf._source",
    "cad.srdf._validation",
    "cad._engine.urdf_source",  # the URDF reader, in the engine
    "cad._engine.robot_model",  # the articulation every reader of a robot makes
    # MuJoCo's compile (the mujoco integration's): imported in the function that compiles, never by a
    # read, and itself imports mujoco only inside that function.
    "cad.mujoco._compile",
    "cad._cli",  # shared CLI plumbing, itself lazy
    "cad.results",  # the typed line protocol: dataclasses and pathlib only
    "cad._engine.said",  # the words a run's lines are said in: json, os, re and sys only
    "cad.registry",  # the document types and integrations: stdlib only
    "cad._internal.document_type",  # cad.<type> as one object, every name loaded on first use
    "cad._engine.ids",  # what a document id is: re and os alone
    "cad._engine.addresses",  # a FILE#REF's file and ref, and a document's key: os, pathlib and cad._engine.ids alone
    # A 3D type's manufacturing check (no robot type's): its signature and options, stdlib only; trimesh
    # is imported in the function that measures.
    "cad._internal.manufacturing",
    # A B-rep type's interference check (no robot type's): its options and its result, stdlib only; the engine
    # measures it.
    "cad._internal.interference",
    # A B-rep type's stress study (no robot type's): its signature and options, stdlib only; the kernel, netgen
    # and CalculiX are imported in the function that studies.
    "cad._internal.fea.operation",
    # A mechanism's joint stops (no robot type's): its signature and options, stdlib only; the kernel and the sweep
    # (``cad._engine.ranges``, numpy) are imported in the function that sweeps.
    "cad._internal.ranges",
    "cad._compat.aliases",  # the earlier spellings: stdlib only
    # The library's two verbs and the one lookup of an operation's function (``cad inspect`` of a robot description
    # among them), stdlib only at import; each operation imported in the function that runs it.
    "cad._internal.verbs",
    # A model's parameters (no robot type's): ``cad.xbf.param``, loaded on first use, and what a Save
    # checks and writes, stdlib only.
    "cad._engine.parameters",
    "cad._internal.refused",  # an argument refused by name (the command's exit 2): one ValueError, stdlib only
    # Reached only when a decorator or an engine operation is called (``cad export part.step``,
    # ``cad snapshot robot.urdf``), never by a check: imported in the function that dispatches to it.
    "cad._engine",
    "cad._engine.api",
    "cad._engine.model",
    "cad._cli.engine_verbs",
    # The producers the registry gathers: matchers that read type names, stdlib only.
    "cad.build123d._producers",
    "cad.kicad._producers",
    "cad._cli.document_types",  # every type's commands, from the registry
    "cad._internal.validation_door",  # findings -> CheckResult, stdlib only
    "cad._cli.from_function",  # argparse over a signature, stdlib only
    # A mesh reference's scheme and local file, read the same way by the engine's stills
    # (which may import nothing of the library outside the engine): stdlib only.
    "cad._engine.mesh_uri",
    "cad._engine.bounded",  # a file's text in one bounded line, as a refusal says it: re alone
}

# What importing the family must not drag in. `cad inspect robot.urdf` runs on machines with
# none of these installed.
HEAVY_AT_IMPORT = ("nanocct", "build123d", "playwright", "numpy", "ezdxf")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            # `from cad._engine import mesh_uri` imports the submodule, not the package's surface.
            submodules = {f"{node.module}.{alias.name}" for alias in node.names}
            found.update(submodules if submodules <= ALLOWED_CADGEN else {node.module})
    return found


class RobotModulesStdlibPure(unittest.TestCase):
    def test_family_files_exist(self) -> None:
        missing = [str(path.relative_to(REPO_ROOT)) for path in FAMILY if not path.is_file()]
        self.assertEqual(missing, [], "family member moved or deleted — update FAMILY")

    def test_no_heavy_imports_anywhere_in_the_family(self) -> None:
        offenders: list[str] = []
        for path in FAMILY:
            rel = path.relative_to(REPO_ROOT).as_posix()
            for module in sorted(_imports(path)):
                root = module.split(".")[0]
                if root in FORBIDDEN_ROOTS:
                    offenders.append(f"{rel}: {module}")
                elif root in OURS and module not in ALLOWED_CADGEN:
                    offenders.append(f"{rel}: {module} (not in the allowed light set)")
        self.assertEqual(
            offenders,
            [],
            "the robot-description family must stay stdlib-pure (extraction-ready); "
            "move heavy work out or extend ALLOWED_CADGEN only for light modules",
        )


class ImportCost(unittest.TestCase):
    """Importing the family must stay free.

    Run in a subprocess: this one has the CAD stack loaded already.
    """

    def test_the_namespaces_import_without_the_heavy_stack(self) -> None:
        code = (
            "import sys, cad.urdf, cad.srdf;"
            f"print('HEAVY:' + ','.join(m for m in {HEAVY_AT_IMPORT!r} if m in sys.modules))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env={"PYTHONPATH": str(LIBRARY_SRC), "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("HEAVY:\n", proc.stdout)


if __name__ == "__main__":
    unittest.main()
