"""The three layers of the one distribution, cad, by where their code runs, and what each may import.

- **The library** (``cad`` but the server's packages in it, and ``cadgen``, its earlier name): what a model imports
  and what runs in a worker -- the model API, the kernel-side engine, the document model and the protocol
  a client speaks. It runs in the CAD kernel environment, where the server is not installed, so it
  imports no module of the server's or the CAD app's process's, not even lazily: every import a library module
  makes, at its top or in a function, is of the library.
- **The server** (``cad._cli``, ``_viewer``, ``_service``, ``_plugin``, ``_update``, ``_telemetry``, ``_share``,
  ``_account``, ``_envs``, ``_documents``, what it does of each document type, ``_compat.bridge``, ``cad.hosted``, what
  the hosted service imports of cad, and ``cad_server``, the forwarders earlier releases run and the CAD app's
  protocol): what runs in
  the daemon or a command -- the daemon, the registry, the HTTP API, the viewer's and the CAD app's servers, every
  verb, the environment makers, telemetry. It runs in the core, where the CAD kernel is not installed, so
  importing every module of it loads no kernel module, not even bound lazily (the build123d extra lives in
  the base: ``cad._envs.base``). Of the library it imports the modules that need no kernel; what cad keeps on disk
  (``cad._state``), which both read, loads no kernel either.
- **The CAD app's process** (``cad._mcp``): what an agent app starts (``cad mcp``), which serves the app itself over
  stdio: the standard library, the library's modules that need no kernel and the server's (its MCP core, its router,
  and what cad's own update knows of the uv tool ``cad``: where it is installed, whose viewer it starts), loading no
  kernel.

Inside the library, each integration's package (``cad/<integration>/``, ``cad.registry.INTEGRATIONS``)
imports only its own extra's dependencies, and each document type's (``cad/<type>/``) no third-party
library at all: the type is neutral about who produces it. Every extra the library declares, every
``cad.<name>`` namespace and every ``cad/<name>/`` package is a registered integration or document type.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.python.support.paths import LIBRARY, REPO_ROOT, SOURCE_PATH, add_sources

add_sources()

# The source tree and the top-level packages it holds.
TREES = {LIBRARY / "src": ("cad", "cadgen", "cad_server")}
# The server's packages, inside cad and beside it; the CAD app's process's.
SERVER_PACKAGES = ("cad._cli", "cad._viewer", "cad._service", "cad._plugin", "cad._update", "cad._telemetry",
                   "cad._share", "cad._account", "cad._envs", "cad._documents", "cad._compat.bridge", "cad.hosted",
                   "cad_server")
APP_PACKAGE = "cad._mcp"
# What cad keeps on disk: the library's, read by the server too, and no kernel's.
STATE_PACKAGE = "cad._state"
# The build123d extra's distributions, as their modules are named, and what build123d brings.
KERNEL = ("nanocct", "build123d", "bd_materials", "threejs_materials", "matplotlib", "shapely", "lib3mf", "scipy",
          "sklearn", "IPython")
# What a model's process and a worker import first: none of them may bring a module of the server's.
MODEL_ENTRY_POINTS = ("cadgen", "cad", "cad._engine", "cad._engine.api", "cad._engine.model", "cad._engine.build",
                      "cad._engine.worker", "cad._engine.client", "cad._engine.serve", "cad._engine.reader",
                      "cad._engine.render.service", "cad._engine.snapshot", "cad.build123d", "cad.registry",
                      "cad.step", "cad.xbf",
                      "cad.build123d._geometry", "cad.eng_drawing", "cad.urdf",
                      "cad.srdf", "cad.gsl", "cad.omega")


def module_name(source: Path, path: Path) -> str:
    parts = list(path.relative_to(source).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def modules(top: str) -> dict[str, Path]:
    """The modules of the top-level package ``top``, from the source tree that holds it."""
    source = next(source for source, tops in TREES.items() if top in tops)
    return {module_name(source, path): path for path in sorted((source / top).rglob("*.py"))
            if "_static" not in path.parts}


def of(package: str, name: str) -> bool:
    return name == package or name.startswith(package + ".")


def server(name: str) -> bool:
    return any(of(package, name) for package in SERVER_PACKAGES)


def library() -> dict[str, Path]:
    """The library's modules: cad's but the server's packages and the CAD app's, and cadgen's."""
    return {name: path for top in ("cad", "cadgen") for name, path in modules(top).items()
            if not server(name) and not of(APP_PACKAGE, name)}


def side(packages: tuple[str, ...]) -> dict[str, Path]:
    """The modules of ``packages`` (dotted), wherever their top-level package is."""
    return {name: path for top in sorted({package.partition(".")[0] for package in packages})
            for name, path in modules(top).items() if any(of(package, name) for package in packages)}


def imports(name: str, path: Path) -> list[tuple[int, str]]:
    """Every module ``path`` imports -- at its top or in a function, and by ``importlib.import_module`` of
    a literal name -- as ``(line, module)``: a ``from X import Y`` names ``X.Y`` too, which is a module
    when ``Y`` is one."""
    package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            found += [(node.lineno, module)] + [(node.lineno, f"{module}.{alias.name}") for alias in node.names]
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "import_module" \
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            found.append((node.lineno, node.args[0].value))
    return found


def loaded(code: str) -> list[str]:
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO_ROOT,
                          env={**os.environ, "PYTHONPATH": SOURCE_PATH})
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


class SidesTest(unittest.TestCase):
    def test_each_distribution_holds_its_own_packages_alone(self) -> None:
        for source, tops in TREES.items():
            with self.subTest(source=source.relative_to(REPO_ROOT).as_posix()):
                found = sorted(path.name for path in source.iterdir()
                               if path.is_dir() and not path.name.endswith(".egg-info") and path.name != "__pycache__")
                self.assertEqual(found, sorted(tops))

    def test_the_library_imports_no_module_of_the_server_or_the_cad_app_s_process(self) -> None:
        offenders = []
        for name, path in library().items():
            for line, imported in imports(name, path):
                if server(imported) or of(APP_PACKAGE, imported):
                    offenders.append(f"{name}:{line} -> {imported}")
        self.assertEqual(offenders, [])

    def test_nothing_of_ours_imports_the_deprecated_alias(self) -> None:
        offenders = [f"{name}:{line} -> {imported}" for top in ("cad", "cad_server")
                     for name, path in modules(top).items() for line, imported in imports(name, path)
                     if of("cadgen", imported)]
        self.assertEqual(offenders, [], "it warns where it is imported: only a person's program may")

    def test_a_models_process_loads_no_module_of_the_server_or_the_cad_app_s_process(self) -> None:
        code = ("import importlib, json, sys\n"
                f"for name in {MODEL_ENTRY_POINTS!r}:\n"
                "    importlib.import_module(name)\n"
                f"packages = {(*SERVER_PACKAGES, APP_PACKAGE)!r}\n"
                "print(json.dumps(sorted(name for name in sys.modules\n"
                "                        if any(name == p or name.startswith(p + '.') for p in packages))))\n")
        self.assertEqual(loaded(code), [])

    def test_the_server_imports_no_kernel_module(self) -> None:
        server = sorted(name for name in side((*SERVER_PACKAGES, STATE_PACKAGE)) if not name.endswith("__main__"))
        self.assertGreater(len(server), 60)
        code = ("import importlib, json, sys\n"
                f"for name in {server!r}:\n"
                "    importlib.import_module(name)\n"
                f"print(json.dumps(sorted(name for name in sys.modules if name.partition('.')[0] in {KERNEL!r})))\n")
        self.assertEqual(loaded(code), [])

    def test_the_server_imports_no_integration_s_tool(self) -> None:
        # A GSL model's field is compiled by gsl in a process of its own (``cad._documents.field``), and its mesh in
        # cad[omega]'s environment where this one holds no omega-core: the server never imports the wheel.
        server = sorted(name for name in side((*SERVER_PACKAGES, STATE_PACKAGE, APP_PACKAGE))
                        if not name.endswith("__main__"))
        code = ("import importlib, json, sys\n"
                f"for name in {server!r}:\n"
                "    importlib.import_module(name)\n"
                "print(json.dumps(sorted(name for name in sys.modules if name.partition('.')[0] == 'omega_core')))\n")
        self.assertEqual(loaded(code), [])

    def test_the_cad_app_s_process_imports_the_library_and_the_server_and_no_kernel(self) -> None:
        allowed = ("cad", *SERVER_PACKAGES)
        offenders = []
        for name, path in side((APP_PACKAGE,)).items():
            for line, imported in imports(name, path):
                root = imported.partition(".")[0]
                if root != "__future__" and root not in sys.stdlib_module_names \
                        and not any(of(package, imported) for package in allowed):
                    offenders.append(f"{name}:{line} -> {imported}")
        self.assertEqual(offenders, [])
        app = sorted(name for name in side((APP_PACKAGE,)) if not name.endswith("__main__"))
        code = ("import importlib, json, sys\n"
                f"for name in {app!r}:\n"
                "    importlib.import_module(name)\n"
                f"print(json.dumps(sorted(name for name in sys.modules if name.partition('.')[0] in {KERNEL!r})))\n")
        self.assertEqual(loaded(code), [])


# Each extra's distributions, as their modules are named (``packages/cad/pyproject.toml``).
EXTRA_MODULES = {"build123d": {"build123d", "nanocct", "bd_materials", "threejs_materials", "matplotlib", "shapely", "ezdxf",
                               "PIL", "scipy"},
                 "kicad": {"kicode"},
                 "mujoco": {"mujoco"},
                 "coacd": {"coacd"},
                 "netgen": {"netgen"},
                 "calculix": {"cad_ccx"},
                 "trimesh": {"trimesh", "rtree", "scipy", "networkx", "shapely"},
                 "omega": {"omega_core"},
                 "blender": {"bpy", "mathutils"}}  # mathutils is Blender's own, in bpy's wheel
# A platform an integration is built for (``cad.registry.PLATFORMS``' words), as its extra's marker says it.
MARKED = {"macOS arm64": "(sys_platform == 'darwin' and platform_machine == 'arm64')",
          "Linux x86-64": "(sys_platform == 'linux' and platform_machine == 'x86_64')",
          "Windows x86-64": " or sys_platform == 'win32')", "Windows arm64": " or sys_platform == 'win32')"}
# The library's required dependencies, as modules, which any of its code may import: numpy and Pillow
# (packages/cad/pyproject.toml's `dependencies`; the orcaslicer integration's thumbnails encode with Pillow).
REQUIRED = {"numpy", "PIL"}
# The library's packages that are neither an integration nor a document type: the engine and the internals.
INFRASTRUCTURE = {"_engine", "_internal", "_libcad", "_state", "_compat"}
# The server's packages inside it.
SERVERS = {"_cli", "_viewer", "_service", "_mcp", "_plugin", "_update", "_telemetry", "_share", "_account",
           "_envs", "_documents"}
# Its top-level modules: the library's registry, shared result types and @eng_drawing (open: a future pdf type), and
# the server's one, what the hosted service imports of cad (``cad.hosted``).
MODULES = {"registry", "results", "eng_drawing", "hosted"}


def third_party(path: Path, name: str) -> set[str]:
    stdlib = set(sys.stdlib_module_names)
    return {module.split(".")[0] for _line, module in imports(name, path)
            if module.split(".")[0] not in stdlib | {"cad", "cadgen", "__future__"}}


class IntegrationsTest(unittest.TestCase):
    def test_every_extra_namespace_and_package_is_registered(self) -> None:
        import tomllib

        from cad.registry import DOCUMENT_TYPES, INTEGRATIONS

        extras = tomllib.loads((LIBRARY / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
        self.assertEqual(sorted(extras), sorted(integration.extra for integration in INTEGRATIONS.values()
                                                if integration.extra))
        self.assertEqual(sorted(EXTRA_MODULES), sorted(extras))
        import re

        for integration in INTEGRATIONS.values():
            with self.subTest(integration=integration.name):
                named = {re.split(r"[\s<>=!~;\[]", requirement, maxsplit=1)[0].lower().replace("_", "-")
                         for requirement in extras.get(integration.extra or "", [])}
                self.assertEqual(named, {name.lower().replace("_", "-") for name in integration.distributions},
                                 "an integration's distributions are its extra's")
                self.assertTrue(set(integration.modules) <= EXTRA_MODULES.get(integration.extra or "", set()))
                # The one Python and the platforms the registry says its tool is built for are its extra's markers:
                # anywhere else the extra installs nothing, and a run is refused by name.
                for requirement in extras.get(integration.extra or "", []) if integration.python else ():
                    marker = requirement.partition(";")[2]
                    self.assertIn(f"python_version == '{integration.python}'", marker)
                    self.assertEqual({platform for platform, said in MARKED.items() if said in marker},
                                     set(integration.platforms))
                    self.assertEqual(marker.count("sys_platform == "), 3, "macOS, Linux and Windows, each once")
        root = LIBRARY / "src" / "cad"
        packages = {path.parent.name for path in root.glob("*/__init__.py")}
        import cad

        # A type's package is named for its id; an earlier id (``cad.xbf``) is a module alias, no package.
        spelled = set(DOCUMENT_TYPES)
        self.assertEqual(sorted(packages - INFRASTRUCTURE - SERVERS), sorted({*spelled, *INTEGRATIONS}))
        self.assertEqual(sorted(path.stem for path in root.glob("*.py") if path.stem != "__init__"), sorted(MODULES))
        self.assertEqual(sorted(cad._TYPES), sorted(spelled))
        self.assertEqual(sorted(cad._INTEGRATIONS), sorted(INTEGRATIONS))

    def test_each_integration_imports_its_own_extras_dependencies_alone(self) -> None:
        from cad.registry import INTEGRATIONS

        library = modules("cad")
        for integration in INTEGRATIONS.values():
            allowed = EXTRA_MODULES.get(integration.extra or "", set()) | REQUIRED
            for name, path in library.items():
                if of(f"cad.{integration.name}", name):
                    with self.subTest(module=name):
                        self.assertEqual(set(), third_party(path, name) - allowed)

    def test_each_document_type_imports_no_third_party_library(self) -> None:
        from cad.registry import DOCUMENT_TYPES

        library = modules("cad")
        # Each type's package, by its id.
        for document_type in sorted(DOCUMENT_TYPES):
            for name, path in library.items():
                if of(f"cad.{document_type}", name):
                    with self.subTest(module=name):
                        self.assertEqual(set(), third_party(path, name))


if __name__ == "__main__":
    unittest.main()
