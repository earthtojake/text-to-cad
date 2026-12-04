"""A retired name is spelled only where it is history or a contract with an earlier release.

Each row names one retired spelling and the few paths still allowed to spell it: the forwarders earlier releases run
(``packages/cad/src/cad_server/``), the alias finders (``cad/_compat/``, ``src/cadgen/``), the published aliases
(``packages/aliases/``), the migration guides, and what the version feed and the telemetry receiver read
(``apps/api/``). Current code, tests and documents use the current name, so a reader of the tree tells the current
design from its history by where a name stands. An entry ending in ``/`` allows a folder, any other a file; ``""``
allows every path, for a row whose move has not happened yet.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

#: name -> (its pattern, the paths allowed to spell it).
RETIRED: dict[str, tuple[str, tuple[str, ...]]] = {
    "cadgen in scripts, selectors and test names": (r"cadgen-runtime|--select[ =]cadgen|test_cadgen_python_floor", ()),
    "cad_server": (r"(?<![\w])cad_server(?![\w])", ("apps/api/", "docs/migrations/", "packages/cad/src/cad_server/", ".github/workflows/release-publish.yml", "packages/cad/pyproject.toml", "packages/cad/src/cad/_cli/document_types.py", "packages/cad/src/cad/_compat/aliases.py", "packages/cad/src/cad/_compat/bridge/installations.py", "packages/cad/src/cad/_compat/bridge/setup.py", "packages/cad/src/cad/_engine/client.py", "packages/cad/src/cad/_plugin/apps.py", "packages/cad/src/cad/_telemetry/recorder.py", "packages/cad/src/cad/_update/auto.py", "packages/cad/src/cad/_update/updater.py", "packages/cad/src/cad/_viewer/service.py", "scripts/github-workflows/select_checks.py", "scripts/release/check-wheel-contents.sh", "scripts/release/pypi_release.py", "scripts/test/real-install.py", "scripts/test/rehearse-update.py", "scripts/test/test-installed.sh", "tests/python/global/test_cad_calls_itself_cad.py", "tests/python/global/test_ci_workspace_selection.py", "tests/python/global/test_host_neutral_packages.py", "tests/python/global/test_python_test_runner_isolation.py", "tests/python/global/test_release_gate.py", "tests/python/global/test_robot_modules_stdlib_pure.py", "tests/python/global/test_skill_requirements.py", "tests/python/global/test_viewer_and_mcp_boundary.py", "tests/python/packages/cad/cli/test_public_surface.py", "tests/python/packages/cad/compat/test_forwarders.py", "tests/python/packages/cad/compat/test_installations.py", "tests/python/packages/cad/compat/test_setup.py", "tests/python/packages/cad/engine/test_standalone.py", "tests/python/packages/cad/mcp/stdio/test_install.py", "tests/python/packages/cad/telemetry/test_install_counted.py", "tests/python/packages/cad/test_core_imports.py", "tests/python/packages/cad/test_internal_launches.py", "tests/python/packages/cad/update/test_auto_update.py", "tests/python/packages/cad/update/test_update_handshake.py", "tests/python/packages/cad/update/test_updates.py", "tests/python/packages/cad/update/update_handshake.json", "tests/python/packages/cad/viewer/test_missing_runtime_assets.py", "tests/python/packages/cad/viewer/test_module_boundaries.py", "tests/python/support/engine_journal/sitecustomize.py", "tests/python/support/machine.py", "AGENTS.md", "docs/contributing/releases.md", "docs/design/architecture.md", "docs/design/viewer-service.md", "packages/README.md", "scripts/README.md")),
    "cad_mcp": (r"(?<![\w])cad_mcp(?![\w])", (".github/workflows/release-publish.yml", "packages/cad/src/cad/_plugin/apps.py", "scripts/release/check-wheel-contents.sh", "scripts/test/test-installed.sh", "tests/python/global/test_release_gate.py")),
    "cad.engine": (r"(?<![\w.])(?<!packages/)cad[./]engine(?![\w])", ("apps/api/", "docs/migrations/", "models/", "skills/", "packages/cad/src/cad/_compat/aliases.py", "tests/python/packages/cad/test_aliases.py", "tests/python/packages/cad/test_engine_spelling.py", "scripts/test/rehearse-update.py")),
    "cad_occt": (r"(?<![\w])cad_occt(?![\w])", ()),
    "cad-occt": (r"(?<![\w-])cad-occt(?![\w])", ()),
    "viewcore": (r"(?<![\w])(?:viewcore|viewCore|view_core)(?:Assets)?(?:\.test)?\.(?:m?js|h|cpp|py)", ()),
    "vc_ and VC_": (r"(?<![\w])(?:vc_[a-z]|VC_[A-Z])", ()),
    "_runtime": (r"(?<![\w])_runtime(?![\w])", ()),
    # Split, so that no test that reads this file takes it for one that names an engine's folder.
    "CAD_ENGINE_ folder": (r"(?<![\w])CAD_ENGINE_" r"DIR(?![\w])", ("docs/migrations/", "models/", "packages/cad/src/cad/_compat/env.py", "tests/python/packages/cad/compat/test_env.py", "scripts/test/rehearse-update.py", "scripts/test/real-install.py", "scripts/test/real_computer.py")),
    "CAD_ENGINE_PORT": (r"(?<![\w])CAD_ENGINE_(?:DEFAULT_)?PORT(?![\w])", ("docs/migrations/", "models/", "packages/cad/src/cad/_compat/env.py", "tests/python/packages/cad/compat/test_env.py", "scripts/test/rehearse-update.py", "scripts/test/real-install.py", "scripts/test/real_computer.py", "packages/cad/src/cad/_viewer/service.py", "packages/cad/src/cad/_cli/engine_verbs.py")),
    "CAD_ENGINE_WORKER*": (r"(?<![\w])CAD_ENGINE_WORKER(?:S|_RSS_MB|_CEILING_MB)?(?![\w])", ("docs/migrations/", "models/", "packages/cad/src/cad/_compat/env.py", "tests/python/packages/cad/compat/test_env.py", "scripts/test/rehearse-update.py", "scripts/test/real-install.py", "scripts/test/real_computer.py", "skills/")),
    # The workers' memory held together: read by nothing since 0.12, each worker held to its own ceiling alone.
    "CAD_WORKER_RSS_MB": (r"(?<![\w])CAD_WORKER_RSS_MB(?![\w])", ("docs/migrations/",)),
    "CAD_ENGINE_CHECK_*": (r"(?<![\w])CAD_ENGINE_CHECK_(?:SECONDS|RSS_MB)(?![\w])", ("docs/migrations/", "models/", "packages/cad/src/cad/_compat/env.py", "tests/python/packages/cad/compat/test_env.py", "scripts/test/rehearse-update.py", "scripts/test/real-install.py", "scripts/test/real_computer.py")),
    "CAD_VIEWCORE and CAD_OCCT_*": (r"(?<![\w])CAD_(?:VIEWCORE|OCCT_\w+)(?![\w])", ("",)),
}

BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".hdr", ".wasm", ".glb", ".stl", ".3mf", ".step", ".stp", ".xbf",
          ".zip", ".woff", ".woff2", ".ttf", ".otf", ".pdf", ".gz", ".bin", ".webp", ".mp4", ".brep", ".dxf"}


def _allowed(path: str, allowed: tuple[str, ...]) -> bool:
    return any(entry == "" or path == entry or (entry.endswith("/") and path.startswith(entry)) for entry in allowed)


def _texts() -> dict[str, str]:
    """Every tracked text file but this one, which spells each name in its table."""
    listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, text=True, check=True)
    texts = {}
    for name in listed.stdout.split("\0"):
        path = REPO / name
        if not name or Path(name).suffix.lower() in BINARY or not path.is_file() or path == Path(__file__).resolve():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue
        texts[name] = data.decode("utf-8", errors="replace")
    return texts


class RetiredNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.texts = _texts()

    def test_no_retired_name_outside_its_allowed_paths(self) -> None:
        self.assertGreater(len(self.texts), 1000, "the sweep read almost no file")
        for name, (pattern, allowed) in RETIRED.items():
            found = re.compile(pattern)
            with self.subTest(name=name):
                spelled = sorted(path for path, text in self.texts.items()
                                 if not _allowed(path, allowed) and found.search(text))
                self.assertEqual(spelled, [], f"{name} is retired: use the current name")

    def test_each_allowed_path_is_there(self) -> None:
        # An entry whose path moved or went away allows nothing, and hides that the table is stale.
        for name, (_, allowed) in RETIRED.items():
            for entry in allowed:
                if entry == "":
                    continue
                with self.subTest(name=name, entry=entry):
                    self.assertTrue((REPO / entry).exists(), "an allowed path that is not there")

    def test_the_patterns_find_the_names(self) -> None:
        samples = {"cadgen in scripts, selectors and test names": "scripts/bundle/cadgen-runtime.sh",
                   "cad_server": "import cad_server.cli", "cad_mcp": "cad_mcp.shim", "cad.engine": "cad.engine.places",
                   "cad_occt": "import cad_occt", "cad-occt": "packages/cad-occt", "viewcore": "viewcore.h",
                   "vc_ and VC_": "vc_open", "_runtime": "cad_server/_runtime/", "CAD_ENGINE_ folder": "CAD_ENGINE_" "DIR=x",
                   "CAD_ENGINE_PORT": "CAD_ENGINE_PORT", "CAD_ENGINE_WORKER*": "CAD_ENGINE_WORKERS",
                   "CAD_WORKER_RSS_MB": "CAD_WORKER_RSS_MB=0", "CAD_ENGINE_CHECK_*": "CAD_ENGINE_CHECK_SECONDS",
                   "CAD_VIEWCORE and CAD_OCCT_*": "CAD_OCCT_PLATFORM"}
        self.assertEqual(set(samples), set(RETIRED))
        for name, sample in samples.items():
            with self.subTest(name=name):
                self.assertRegex(sample, RETIRED[name][0])
        self.assertNotRegex("cad._engine.places", RETIRED["cad.engine"][0])
        self.assertNotRegex("CAD_ENGINE_MEMO", RETIRED["CAD_ENGINE_WORKER*"][0])
        self.assertNotRegex("CAD_WORKER_CEILING_MB", RETIRED["CAD_WORKER_RSS_MB"][0])
        self.assertNotRegex("snapshot_runtime.sh", RETIRED["_runtime"][0])


if __name__ == "__main__":
    unittest.main()
