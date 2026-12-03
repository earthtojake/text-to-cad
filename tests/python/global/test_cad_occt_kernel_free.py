"""cad-occt's kernel-free code includes no OCCT header: every source and header under ``packages/cad-occt/src/mesh/``
(the mesh writers, the mesh form a file is read into, its STL, 3MF and GLB readers) includes, directly or through a
header of the core's it includes, no OCCT header -- one of OCCT's own names (``*.hxx``, ``*.lxx``, ``*.gxx``) -- so a
mesh file is converted with nothing of the kernel in it, and what is kernel-free stays one folder anyone can read as
such."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "packages" / "cad-occt" / "src"
KERNEL_FREE = SOURCE / "mesh"
INCLUDE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.MULTILINE)
OCCT = re.compile(r"\.(hxx|lxx|gxx)$")


def includes(path: Path) -> list[tuple[str, str]]:
    """Each include of ``path``: its kind (``<`` or ``"``) and the name it gives."""
    return INCLUDE.findall(path.read_text(encoding="utf-8"))


def reached(path: Path, chain: tuple[str, ...] = (), seen: set[Path] | None = None) -> list[str]:
    """Each OCCT header ``path`` includes, directly or through a header of the core's, as the chain that reaches it."""
    seen = set() if seen is None else seen
    if path in seen:
        return []
    seen.add(path)
    found = []
    for kind, name in includes(path):
        here = (*chain, path.relative_to(SOURCE).as_posix())
        if OCCT.search(name):
            found.append(" -> ".join((*here, name)))
            continue
        if kind == '"':
            target = (path.parent / name).resolve()
            if target.is_file() and (SOURCE in target.parents or target.parent == SOURCE.parent / "include"):
                found += reached(target, here, seen)
    return found


class KernelFreeTest(unittest.TestCase):
    def test_the_kernel_free_folder_holds_the_mesh_code(self) -> None:
        names = {path.name for path in KERNEL_FREE.iterdir()}
        for name in ("scene.hpp", "writers.cpp", "file.hpp", "file.cpp", "read_stl.cpp", "read_3mf.cpp", "read_glb.cpp"):
            self.assertIn(name, names)

    def test_nothing_under_it_includes_an_occt_header(self) -> None:
        found = [chain for path in sorted(KERNEL_FREE.rglob("*")) if path.suffix in (".cpp", ".hpp", ".h")
                 for chain in reached(path)]
        self.assertEqual(found, [], "an OCCT header reached from src/mesh/")

    def test_the_check_finds_one_that_does(self) -> None:
        # The check itself: an OCCT include two headers away is found.
        found = reached(SOURCE / "core.hpp")
        self.assertTrue(any(OCCT.search(chain) for chain in found), "core.hpp includes OCCT, and the check must see it")


if __name__ == "__main__":
    unittest.main()
