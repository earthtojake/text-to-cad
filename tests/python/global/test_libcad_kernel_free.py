"""libcad's code outside its kernel's folder includes no OCCT header: every source and header under
``packages/libcad/src/`` but ``src/occt/`` (the mesh files' readers and writers in ``mesh/``, a DXF's reading and drawing
in ``dxf/``, the software renderer in ``render/``, and what they share in ``base/``), and the C ABI's header, includes,
directly or through a header of libcad's it includes, no OCCT header -- one of OCCT's own names (``*.hxx``, ``*.lxx``,
``*.gxx``). So a mesh file is converted and a drawing drawn with nothing of the kernel in them, and what is kernel-free
is told by its path: a second kernel is a second folder beside ``occt/``."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "packages" / "libcad"
SOURCE = PACKAGE / "src"
KERNEL = SOURCE / "occt"
INCLUDE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.MULTILINE)
OCCT = re.compile(r"\.(hxx|lxx|gxx)$")
CODE = (".cpp", ".hpp", ".h", ".inc")


def includes(path: Path) -> list[tuple[str, str]]:
    """Each include of ``path``: its kind (``<`` or ``"``) and the name it gives."""
    return INCLUDE.findall(path.read_text(encoding="utf-8"))


def reached(path: Path, chain: tuple[str, ...] = (), seen: set[Path] | None = None) -> list[str]:
    """Each OCCT header ``path`` includes, directly or through a header of libcad's, as the chain that reaches it."""
    seen = set() if seen is None else seen
    if path in seen:
        return []
    seen.add(path)
    found = []
    for kind, name in includes(path):
        here = (*chain, path.relative_to(PACKAGE).as_posix())
        if OCCT.search(name):
            found.append(" -> ".join((*here, name)))
            continue
        if kind == '"':
            target = (path.parent / name).resolve()
            if target.is_file() and PACKAGE in target.parents:
                found += reached(target, here, seen)
    return found


def kernel_free() -> list[Path]:
    return sorted(path for path in [*SOURCE.rglob("*"), *(PACKAGE / "include").rglob("*")]
                  if path.suffix in CODE and KERNEL not in path.parents)


class KernelFreeTest(unittest.TestCase):
    def test_the_kernel_free_folders_hold_the_kernel_free_code(self) -> None:
        folders = {path.parent.relative_to(SOURCE).as_posix() for path in kernel_free() if SOURCE in path.parents}
        self.assertEqual(folders, {"base", "dxf", "mesh", "render"})
        names = {path.name for path in (SOURCE / "mesh").iterdir()}
        for name in ("scene.hpp", "writers.cpp", "file.hpp", "file.cpp", "read_stl.cpp", "read_3mf.cpp", "read_glb.cpp"):
            self.assertIn(name, names)

    def test_nothing_outside_the_kernel_s_folder_includes_an_occt_header(self) -> None:
        found = [chain for path in kernel_free() for chain in reached(path)]
        self.assertEqual(found, [], "an OCCT header reached from outside src/occt/")

    def test_the_check_finds_one_that_does(self) -> None:
        # The check itself: an OCCT include two headers away is found.
        found = reached(KERNEL / "core.hpp")
        self.assertTrue(any(OCCT.search(chain) for chain in found), "core.hpp includes OCCT, and the check must see it")


if __name__ == "__main__":
    unittest.main()
