"""The viewer's backend and the CAD app's server are leaves of the server.

Outside `cad/_viewer/`'s HTTP application, the API it answers as every service of it does (`cad/_service/`),
`cad/_mcp/` and what starts them (`cad/_cli/viewer.py`, and the CAD app's
stdio side, `cad/_mcp/stdio/`, which the CLI registry names by string), no module of the server's imports either (the library imports nothing of the
server's at all: test_core_imports) -- except the injected `cad/_viewer/host.py` composition root, the name earlier
releases start the viewer service by (`cad_server/_internal/engine_daemon.py`, a forwarder to it), and `cad/hosted.py`,
the module the hosted service imports, which names the viewer's own code and the command's catalogue of verbs that
the service shares with them. A document type's implementation (`cad/_documents/`) is held as the rest of the server
is, but for the one module of the viewer's each of two runs, where that code is: a robot's files and a KiCad
project's (`TYPES`).
"""
from __future__ import annotations

import ast
import unittest

from tests.python.support.paths import REPO_ROOT

SRC = REPO_ROOT / "packages/cad/src"
# The server's code: the command's, the viewer's and the CAD app's, and what they run on.
SERVER = ("cad/_cli", "cad/_viewer", "cad/_service", "cad/_mcp", "cad/_plugin", "cad/_update", "cad/_telemetry",
          "cad/_share", "cad/_envs", "cad/_state", "cad/_documents", "cad/_compat/bridge", "cad_server")
SHELLS = {"cad/_cli/viewer.py"}
# What starts the viewer service by the name earlier releases know: its forwarder.
STARTS = {"cad_server/_internal/engine_daemon.py"}
# What a document type's implementation runs of the viewer's, by the module that runs it: the listing of a robot's
# files and of a KiCad project's, each the viewer's module of that name.
TYPES = {"cad/_documents/robot.py": {"cad._viewer.robot_files"}, "cad/_documents/kicad.py": {"cad._viewer.kicad_project"}}


def inside(relative: str) -> bool:
    return relative.startswith(("cad/_viewer/", "cad/_service/", "cad/_mcp/")) or relative in SHELLS


# What the viewer's folder holds beside its HTTP application, which the commands and the server reach: the viewer
# service's process and what it reads of live workers, the composition root, opening a file in another program,
# where its built pages are, a document's page's address (which a command reads a page's link by), what's new, and
# the home's read of a place and its forgetting (``home``: the library's, the notes' and the folders' alone, with no
# application, which ``cad list`` and ``cad delete`` run as the page's routes do).
BESIDE = {"service", "live", "host", "open_in", "open_in_blender", "picker", "assets", "pages", "whats_new", "home"}


def leaf(name: str) -> bool:
    if name.startswith("cad._viewer."):
        return name.split(".")[2] not in BESIDE
    # The CAD app's server; not its stdio side, which the command starts as the viewer's command starts the viewer.
    return name == "cad._mcp" or name.startswith("cad._mcp.") and name.split(".")[2] != "stdio"


def references(path, relative: str) -> list[str]:
    """Every module the file imports, and every string naming a viewer or MCP module."""
    package = relative.split("/")[:-1]
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            found += [module] + [f"{module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and leaf(node.value.split()[0] if node.value.split() else ""):
            found.append(node.value.split()[0])
    return found


class ViewerAndMcpAreLeaves(unittest.TestCase):
    def test_nothing_outside_them_imports_them(self):
        offenders = []
        files = sorted(path for folder in SERVER for path in (SRC / folder).rglob("*.py"))
        self.assertGreater(len(files), 100, "the server's code is where this looks")
        for path in files:
            relative = path.relative_to(SRC).as_posix()
            if inside(relative) or relative in STARTS:
                continue
            offenders += [f"{relative} -> {name}" for name in references(path, relative)
                          if leaf(name) and name not in TYPES.get(relative, ())]
        self.assertEqual(offenders, [], "only the application composition root may import viewer/MCP leaves")


if __name__ == "__main__":
    unittest.main()
