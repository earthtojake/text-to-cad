"""cad requires cad-occt, pinned to the one release its tree holds: what the server reads of a kernel file is cad-occt's
on every install, so the pin is a required dependency, never an extra's, and it is exactly packages/cad-occt/VERSION
(a cad that names another would install a reader it was not tested with). In development it comes from the tree:
cad-occt is a workspace member, its source the workspace."""
from __future__ import annotations

import importlib.util
import re
import tomllib
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

CAD = tomllib.loads((REPO_ROOT / "packages/cad/pyproject.toml").read_text(encoding="utf-8"))
ROOT = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = (REPO_ROOT / "packages/cad-occt/VERSION").read_text(encoding="utf-8").strip()


def named(requirement: str) -> str:
    return re.split(r"[\s\[<>=!~;]", requirement, maxsplit=1)[0].lower().replace("_", "-")


class CadRequiresCadOcct(unittest.TestCase):
    def test_cad_pins_cad_occt_to_its_version(self):
        pins = [requirement for requirement in CAD["project"]["dependencies"] if named(requirement) == "cad-occt"]
        self.assertEqual(pins, [f"cad-occt=={VERSION}"])

    def test_no_extra_names_it_again(self):
        for extra, requirements in CAD["project"].get("optional-dependencies", {}).items():
            with self.subTest(extra=extra):
                self.assertNotIn("cad-occt", [named(requirement) for requirement in requirements])

    def test_development_installs_it_from_the_tree(self):
        self.assertIn("packages/cad-occt", ROOT["tool"]["uv"]["workspace"]["members"])
        self.assertEqual(ROOT["tool"]["uv"]["sources"]["cad-occt"], {"workspace": True})
        lock = (REPO_ROOT / "uv.lock").read_text(encoding="utf-8")
        self.assertIn('[[package]]\nname = "cad-occt"\nsource = { editable = "packages/cad-occt" }', lock)


class ItsSourcesArePinnedByCommit(unittest.TestCase):
    """OCCT and zlib go into every published binary: each is pinned by commit in scripts/occt-config.sh, cloned by
    scripts/fetch.sh, and every build script refuses a checkout at another commit."""

    SCRIPTS = REPO_ROOT / "packages/cad-occt/scripts"

    def test_each_source_is_pinned_by_a_full_commit(self):
        config = (self.SCRIPTS / "occt-config.sh").read_text(encoding="utf-8")
        for name in ("OCCT_COMMIT", "ZLIB_COMMIT"):
            with self.subTest(name=name):
                self.assertRegex(config, rf"(?m)^{name}=[0-9a-f]{{40}}$")
        self.assertRegex(config, r"(?m)^ZLIB_TAG=v[\d.]+$")

    def test_every_build_checks_the_commit_it_was_given(self):
        for script, needs in (("occt.sh", "OCCT_COMMIT"), ("occt-native.sh", "OCCT_COMMIT"), ("library.sh", "ZLIB_COMMIT"),
                              ("core.sh", "ZLIB_COMMIT"), ("fetch.sh", "check_commit")):
            with self.subTest(script=script):
                self.assertIn("check_commit", (self.SCRIPTS / script).read_text(encoding="utf-8"))
                self.assertIn(needs, (self.SCRIPTS / script).read_text(encoding="utf-8"))

    def test_no_workflow_or_action_clones_them_but_by_fetch_sh(self):
        for path in sorted([*(REPO_ROOT / ".github/workflows").glob("*.yml"), *(REPO_ROOT / ".github/actions").glob("*/action.yml")]):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"git clone[^\n]*(Open-Cascade-SAS/OCCT|madler/zlib)")


class AVersionNamesItsSources(unittest.TestCase):
    """Every cad-occt wheel carries the digest of the sources it was built from (scripts/sources.py), so a version on
    PyPI is held to the tree: by the wheel workflow (a change under a version PyPI holds fails) and by Publish
    Release's gate (a release pins a cad-occt built from its own tree's sources). Both ask PyPI; here, the wiring."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("cad_occt_sources", REPO_ROOT / "packages/cad-occt/scripts/sources.py")
        self.sources = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.sources)

    def test_the_digest_covers_the_sources_and_reads_a_windows_checkout_alike(self):
        files = self.sources.files()
        for folder in ("src/", "include/", "scripts/", "python/cad_occt/", "licenses/"):
            self.assertTrue(any(name.startswith(folder) for name in files), folder)
        self.assertNotIn("VERSION", files)
        with temporary_directory(prefix="cad-occt-sources-") as temp:
            copy = Path(temp) / "cad-occt"
            for name in files:
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                data = (REPO_ROOT / "packages/cad-occt" / name).read_bytes()
                (copy / name).write_bytes(data.replace(b"\n", b"\r\n") if name.endswith((".sh", ".py", ".h")) else data)
            self.assertEqual(self.sources.digest(copy), self.sources.digest())
            (copy / "src" / "viewcore.cpp").write_bytes(b"// another core\n")
            self.assertNotEqual(self.sources.digest(copy), self.sources.digest())

    def test_every_wheel_carries_it_and_both_checks_ask_pypi(self):
        package = REPO_ROOT / "packages/cad-occt"
        self.assertIn('scripts/sources.py" >"$PACKAGE/SOURCES"', (package / "scripts/wheel.sh").read_text(encoding="utf-8"))
        self.assertIn("SOURCES", tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))
                      ["tool"]["setuptools"]["package-data"]["cad_occt"])
        wheels = (REPO_ROOT / ".github/workflows/cad-occt.yml").read_text(encoding="utf-8")
        self.assertIn("run: python3 packages/cad-occt/scripts/sources.py --pypi --tags any", wheels)
        publish = (REPO_ROOT / ".github/workflows/release-publish.yml").read_text(encoding="utf-8")
        held = re.search(r"sources\.py --pypi --require\s+--tags (\S+)", publish)
        platforms = re.search(r"platforms = \(([^)]*)\)", publish)
        self.assertTrue(held and platforms)
        self.assertEqual(held[1].split(","), re.findall(r'"([\w.]+)"', platforms[1]))


if __name__ == "__main__":
    unittest.main()
