"""cad requires cad-occt, pinned to the one release its tree holds: what the server reads of a kernel file is cad-occt's
on every install, so the pin is a required dependency, never an extra's, and it is exactly packages/cad-occt/VERSION
(a cad that names another would install a reader it was not tested with). In development it comes from the tree:
cad-occt is a workspace member, its source the workspace."""
from __future__ import annotations

import re
import tomllib
import unittest

from tests.python.support.paths import REPO_ROOT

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


if __name__ == "__main__":
    unittest.main()
