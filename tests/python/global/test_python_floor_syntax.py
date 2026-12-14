"""Every source of the distributions parses on the OLDEST Python their wheels say they support.

This shipped once. A module used syntax newer than the floor; CI ran a newer Python, so every test passed, and
the wheel installed on the floor and died with a SyntaxError at import. Nothing behavioural catches this, because
the interpreter running the suite is the one that accepts the syntax. So it is policy-checked here:
``ast.parse(..., feature_version=...)`` asks the CURRENT interpreter to parse with the floor's grammar. (The
f-string grammar is not versioned, but the floor is 3.12, which has PEP 701's f-strings already.)

The suites run on the floor too, so the tests and the runners in ``scripts/test`` are held to it as well.

The floor is read from the library's own ``requires-python``, which the alias distributions declare alike (held
here too), so raising the declared minimum automatically relaxes this check -- the two can never disagree.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
import unittest
from pathlib import Path

from tests.python.support.paths import LIBRARY, PROJECTS, REPO_ROOT, SOURCES

# Every pyproject.toml a distribution is built from: the three packages' and the alias's.
PYPROJECTS = (*(project / "pyproject.toml" for project in PROJECTS),
              *sorted((REPO_ROOT / "packages" / "aliases").glob("*/pyproject.toml")))

# ast.parse only honours feature_version back to 3.7, and only forward to the
# running interpreter. A floor outside that window is not a failure of the
# sources, so the test says so rather than pretending to have checked.
_OLDEST_SUPPORTED_FEATURE_VERSION = (3, 7)


def _requires_python(pyproject: Path) -> str:
    return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["requires-python"]


def _declared_floor() -> tuple[int, int]:
    """The (major, minor) of the library's declared ``requires-python``."""
    requires = _requires_python(LIBRARY / "pyproject.toml")
    match = re.search(r">=\s*(\d+)\.(\d+)", requires)
    if not match:
        raise AssertionError(
            f"the library's requires-python ({requires!r}) has no '>=<major>.<minor>' floor; "
            "this check needs one to know which grammar to parse against",
        )
    return int(match.group(1)), int(match.group(2))


def _sources() -> list[Path]:
    return sorted(
        path for source in SOURCES for path in source.rglob("*.py")
        if "__pycache__" not in path.parts
    )


# The suites run on the floor too (scripts/test/test-floor.sh), with their support and the runners in
# scripts/test, so those parse on it as well.
TEST_TREES = (REPO_ROOT / "tests", REPO_ROOT / "scripts" / "test")


def _test_sources() -> list[Path]:
    return sorted(
        path for tree in TEST_TREES for path in tree.rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _offenders(sources: list[Path], floor: tuple[int, int]) -> list[str]:
    """Each line of ``sources`` the ``floor``'s grammar refuses."""
    offenders = []
    for path in sources:
        source = path.read_text(encoding="utf-8")
        try:
            ast.parse(source, filename=str(path), feature_version=floor)
        except SyntaxError as error:
            offenders.append(f"{path.relative_to(REPO_ROOT)}:{error.lineno}: {error.msg}")
    return offenders


def _parseable_floor(case: unittest.TestCase) -> tuple[int, int]:
    """The declared floor, or the test skipped where this interpreter cannot parse against it."""
    floor = _declared_floor()
    if floor < _OLDEST_SUPPORTED_FEATURE_VERSION or floor > sys.version_info[:2]:
        case.skipTest(f"cannot parse against {floor[0]}.{floor[1]} from "
                      f"{sys.version_info.major}.{sys.version_info.minor}")
    return floor


class EveryPackageParsesOnItsDeclaredFloor(unittest.TestCase):
    def test_every_distribution_declares_the_one_floor(self) -> None:
        library = _requires_python(LIBRARY / "pyproject.toml")
        self.assertTrue(PYPROJECTS)
        self.assertEqual({str(path.relative_to(REPO_ROOT)): _requires_python(path) for path in PYPROJECTS},
                         {str(path.relative_to(REPO_ROOT)): library for path in PYPROJECTS},
                         "one release is one product: every distribution of it runs on the library's Python floor")

    def test_every_module_parses_with_the_declared_minimum_grammar(self) -> None:
        floor = _parseable_floor(self)
        sources = _sources()
        self.assertTrue(sources, f"no sources found under {SOURCES}")
        offenders = _offenders(sources, floor)
        self.assertEqual(
            [],
            offenders,
            f"the packages declare requires-python >= {floor[0]}.{floor[1]}, so every module "
            f"must parse under that grammar; these do not:\n  " + "\n  ".join(offenders),
        )

    def test_every_test_parses_with_the_declared_minimum_grammar(self) -> None:
        floor = _parseable_floor(self)
        sources = _test_sources()
        self.assertTrue(sources, f"no tests found under {TEST_TREES}")
        offenders = _offenders(sources, floor)
        self.assertEqual(
            [],
            offenders,
            f"the suites run on Python {floor[0]}.{floor[1]}, the packages' floor (test-floor.sh), so every "
            f"test and runner must parse under that grammar; these do not:\n  " + "\n  ".join(offenders),
        )


if __name__ == "__main__":
    unittest.main()
