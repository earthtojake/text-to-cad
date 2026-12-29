"""What the implicits skill writes in GSL is what the installed ``gsl`` compiles.

An agent copies the reference's examples and builds on them. omega-core is a pre-1.0 toolchain whose language moves
between releases (0.2.0 removed the ``map`` package for ``domain`` and the slider properties for ``@range``), so a
page written by hand goes on teaching a call the next release refuses, and nothing says so until an agent trips on it.
So: every ``gsl`` block of the implicits skill's pages (``skills/implicits/**/*.md``) is compiled by the ``gsl`` of the
``omega`` extra, and a block it refuses fails here, naming the page, the block and gsl's words. The library itself is not copied into the page: an
agent reads it with ``cad gsl skill``, which is the installed ``gsl``'s own ``gsl skill``.

The test skips, by name, where omega-core is not installed (it has no Windows wheel): CI runs it in the job that
installs the development environment, omega-core with it (``select_checks.HEAVY_POLICY``). Nothing but the pages is
read.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import repo_path

SKILL = Path(repo_path("skills/implicits"))
HAS_OMEGA = importlib.util.find_spec("omega_core") is not None

#: A fenced block tagged ``gsl``: its source, and the line of the page it starts on.
BLOCK = re.compile(r"^```gsl\n(.*?)^```", re.S | re.M)


def _blocks(text: str) -> list[tuple[int, str]]:
    return [(text[:found.start()].count("\n") + 1, found.group(1)) for found in BLOCK.finditer(text)]


def _pages() -> list[tuple[str, int, str]]:
    """Every ``gsl`` block of the skill's pages: the page (relative to the skill), its line and its source."""
    return [(page.relative_to(SKILL).as_posix(), line, source) for page in sorted(SKILL.rglob("*.md"))
            for line, source in _blocks(page.read_text(encoding="utf-8"))]


@unittest.skipUnless(HAS_OMEGA, "omega-core is not installed: the omega extra has no wheel for this platform")
class ReferenceCompilesTests(unittest.TestCase):
    def test_the_skill_has_gsl_blocks_to_compile(self) -> None:
        # A collector that finds nothing passes having compiled none.
        self.assertTrue(_pages(), f"no gsl block found under {SKILL}")

    def test_every_gsl_block_of_the_skill_compiles_with_the_installed_gsl(self) -> None:
        import omega_core

        gsl = str(omega_core.executable())
        with tempfile.TemporaryDirectory() as folder:
            for index, (page, line, source) in enumerate(_pages()):
                with self.subTest(block=f"{page}:{line}"):
                    path = Path(folder) / f"block_{index}.gsl"
                    path.write_text(source, encoding="utf-8")
                    # What the page tells an agent to run after every edit: silent when the model parses and links.
                    done = subprocess.run([gsl, "compile", "-t", "ast", "--no-meta", "-o", "-", str(path)],
                                          capture_output=True, text=True, timeout=120, check=False)
                    self.assertEqual(0, done.returncode,
                                     f"the gsl block at {page}:{line} does not compile: {done.stderr.strip()}")


if __name__ == "__main__":
    unittest.main()
