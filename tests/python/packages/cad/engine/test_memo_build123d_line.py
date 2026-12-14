"""The kernel memo patches build123d's internals by name and by position, as one build123d line has them: a
build123d of another line, installed beside cad by hand past its pin, is refused before anything is patched,
in one line naming it and the command that puts the pinned one back -- never a KeyError from deep in the
patching. And the line the memo is written for is the one ``cad[build123d]`` pins: a range of it, or, until it is
released, build123d's main at one commit, which says the version after the last release (``0.14.1.devN``)."""

from __future__ import annotations

import re
import tomllib
import unittest
from unittest import mock

import build123d

from cad._engine.build import BuildError
from cad._engine.kernel import memo
from tests.python.support.paths import LIBRARY


class Build123dLineTest(unittest.TestCase):
    def test_another_line_is_refused_in_one_line_naming_the_fix(self) -> None:
        major, minor = memo.BUILD123D
        with mock.patch.object(build123d, "__version__", f"{major}.{minor + 1}.0"), \
                mock.patch.object(memo, "_installed", False), \
                mock.patch.object(memo, "_patch", side_effect=AssertionError("patched")):
            with self.assertRaises(memo.UnsupportedBuild123d) as said:
                memo.install()
        message = str(said.exception)
        self.assertIsInstance(said.exception, BuildError, "a build that cannot run: its worker answers the line alone")
        self.assertNotIn("\n", message)
        self.assertIn(f"build123d {major}.{minor + 1}.0 is installed", message)
        self.assertIn(f'"build123d>={major}.{minor},<{major}.{minor + 1}"', message)
        for found in (f"{major}.{minor}.0", f"{major}.{minor}.2.dev3", f"{major}.{minor - 1}.1.dev94+gfce780c8c", ""):
            with self.subTest(found=found):
                # Its own line, main ahead of the line before (the line not yet released), or one that says none.
                memo._supported(mock.Mock(__version__=found))
        for found in (f"{major}.{minor - 1}.0", f"{major}.{minor - 1}.0.dev3", f"{major}.{minor - 1}.2"):
            with self.subTest(found=found), self.assertRaises(memo.UnsupportedBuild123d):
                memo._supported(mock.Mock(__version__=found))  # the line before's releases and their builds

    def test_the_line_is_the_one_cad_s_build123d_extra_pins(self) -> None:
        project = tomllib.loads((LIBRARY / "pyproject.toml").read_text(encoding="utf-8"))
        [pin] = [each for each in project["project"]["optional-dependencies"]["build123d"]
                 if re.match(r"build123d\b", each)]
        major, minor = memo.BUILD123D
        if "@" in pin:
            # Until the line is on PyPI: build123d's main at one commit, the one this environment installed.
            self.assertRegex(pin.replace(" ", ""), r"^build123d@git\+https://github\.com/gumyr/build123d\.git@[0-9a-f]{40}$")
            memo._supported(build123d)
            self.assertIn(f"+g{pin[-40:][:9]}", build123d.__version__, "the commit pinned is the one installed")
        else:
            self.assertEqual(pin.replace(" ", ""), f"build123d>={major}.{minor}.0,<{major}.{minor + 1}")


if __name__ == "__main__":
    unittest.main()
