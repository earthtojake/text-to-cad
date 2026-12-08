"""Host neutrality, held by test: shared code never knows which app hosts it.

packages/core and packages/ui serve every app -- the web viewer and the Codex
plugin -- through injected host capabilities (packages/ui/docs/viewer-host.md).
The Python packages are shared the same way: the server's host adapter lives in cad/_mcp/,
which may depend on the rest of the server; nothing else in the library or the server may name a
host or import the adapter. The shim (cad-mcp) is the stdio transport an
agent app starts, an adapter whole: it reads which host launched it.

One more place names the agent apps, for another reason: cad/_plugin/, the table of apps
that `cad plugin install` and `cad plugin update` put the plugin in. It knows where each app keeps
its plugins, never which app hosts cad, and no code of cad's but that command reaches it
(test_cad_names_no_skill_or_plugin.py holds both).

One module outside the adapter imports it and names no host: cad/hosted.py, what the hosted service
imports of cad, which carries the adapter's catalogue of verbs to that service's own MCP server.

A host name, a host-protocol call, a host-identity flag or host sniffing in shared
code means an abstraction is missing. Fix the interface -- a capability, a
destination state or a named slot -- never this rule.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests.python.support.paths import repo_path

SHARED_JS_ROOTS = (
    repo_path("packages/core/src"),
    repo_path("packages/ui/src"),
    repo_path("packages/ui/scripts"),
)
SHARED_JS_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".css"}
SHARED_PACKAGE_MANIFESTS = (
    repo_path("packages/core/package.json"),
    repo_path("packages/ui/package.json"),
)

# The library's and the server's packages, by their source tree.
CAD_SOURCES = (repo_path("packages/cad/src"),)
CAD_PACKAGES = ("cad", "cad_server")
# The adapter: the only code of theirs allowed to know the host.
CAD_ADAPTER = ("cad/_mcp/", "cad/_viewer/host.py")
# The table of the agent apps the plugin is installed in: it names every app, and hosts none of cad.
CAD_APP_TABLE = "cad/_plugin/"
# What may import the adapter and still name no host: the hosted service's surface (its catalogue of verbs).
CAD_ADAPTER_READERS = ("cad/hosted.py",)

# Each entry: (compiled pattern, what the match means).
HOST_NAMES = (re.compile(r"\b(?:codex|chatgpt|openai|skybridge)\b", re.IGNORECASE), "names a host")
SHARED_JS_RULES = (
    HOST_NAMES,
    (re.compile(r"\bmcp\b|modelcontextprotocol", re.IGNORECASE), "names the host protocol"),
    (
        re.compile(r"\bis(?:Web|Desktop|Codex|ChatGPT|Plugin|Sidebar|Thread|Mobile|Browser|Electron|Tauri|Host|Embedded|Iframe)\b"),
        "is a host-identity flag",
    ),
    (re.compile(r"navigator\.userAgent|userAgentData"), "sniffs the host"),
    (re.compile(r"\bwindow\.(?:parent|top|opener)\b"), "sniffs the embedding frame"),
    (
        re.compile(r"""["'`](?:ui/(?:initialize|message|update-model-context|open-link|request-display-mode)|openai/)"""),
        "calls a host protocol",
    ),
)
CAD_ADAPTER_IMPORT = re.compile(
    r"^\s*(?:from\s+(?:cad\._mcp|\.+_mcp)\b|import\s+cad\._mcp\b"
    r"|from\s+(?:cad|\.+)\s+import\s+(?:[^#\n]*,\s*)?_mcp\b)",
    re.MULTILINE,
)


def _shared_js_files():
    for root in SHARED_JS_ROOTS:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix in SHARED_JS_SUFFIXES and path.is_file() and "node_modules" not in path.parts:
                yield path


def _offenses(path: Path, rules) -> list[str]:
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        for pattern, meaning in rules:
            match = pattern.search(line)
            if match:
                found.append(f"{path.relative_to(repo_path('.'))}:{number}: `{match.group(0)}` {meaning}")
    return found


def _cad_sources() -> list[tuple[Path, str]]:
    """Every source of the library and the server, with its path from its source tree."""
    return [(path, path.relative_to(source).as_posix()) for source in CAD_SOURCES for top in CAD_PACKAGES
            if (source / top).is_dir() for path in sorted((source / top).rglob("*.py"))]


def _is_adapter(relative: str) -> bool:
    return any(relative == entry or relative.startswith(entry) for entry in CAD_ADAPTER)


class SharedPackagesAreHostNeutral(unittest.TestCase):
    def test_shared_js_sources_never_name_or_detect_a_host(self) -> None:
        files = list(_shared_js_files())
        self.assertTrue(files, "no shared JS sources found; the roots moved")
        offenders = [offense for path in files for offense in _offenses(path, SHARED_JS_RULES)]
        self.assertEqual(offenders, [], "shared packages must reach hosts through injected capabilities:\n" + "\n".join(offenders))

    def test_shared_packages_depend_on_no_host_sdk(self) -> None:
        offenders = []
        for manifest in SHARED_PACKAGE_MANIFESTS:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for section in ("dependencies", "peerDependencies", "optionalDependencies", "devDependencies"):
                for name in data.get(section, {}):
                    if "modelcontextprotocol" in name or "openai" in name:
                        offenders.append(f"{manifest.name} {section}: {name}")
        self.assertEqual(offenders, [], "shared packages must not depend on a host SDK:\n" + "\n".join(offenders))


class ThePackagesKeepTheirHostAdapterApart(unittest.TestCase):
    def test_only_the_adapter_names_a_host_or_imports_it(self) -> None:
        sources = _cad_sources()
        self.assertGreater(len(sources), 100, "the library's and the server's sources are not where this looks")
        self.assertTrue(any(_is_adapter(relative) for _path, relative in sources), "the adapter moved")
        offenders = []
        self.assertTrue(any(relative.startswith(CAD_APP_TABLE) for _path, relative in sources), "the app table moved")
        for path, relative in sources:
            if "/_static/" in relative or _is_adapter(relative):
                continue
            if not relative.startswith(CAD_APP_TABLE):
                offenders.extend(_offenses(path, (HOST_NAMES,)))
            text = path.read_text(encoding="utf-8", errors="replace")
            for match in CAD_ADAPTER_IMPORT.finditer("" if relative in CAD_ADAPTER_READERS else text):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{path.relative_to(repo_path('.'))}:{line}: imports the host adapter")
        self.assertEqual(offenders, [], "code outside the host adapter (and, for an app's name, the app table) must "
                                        "stay host-neutral:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
