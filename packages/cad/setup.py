"""cad builds from pyproject.toml; this adds two files to the wheel's root, and makes the wheel a platform's.

``cad.pth`` is what cad does as an interpreter starts, in the environment it is installed into: ``import
build123d`` is made lazy (``cad/_internal/lazy_kernel.py``). The interpreter runs a ``.pth``
file's import line at start only from a site-packages directory, so the file must sit at the wheel's
root, which an installer unpacks into site-packages. setuptools' ``data-files`` cannot put it there -- a wheel's
data scheme installs under the environment's prefix -- so ``build_py`` copies it beside the
packages, as setuptools ships its own ``distutils-precedence.pth``. ``MANIFEST.in`` carries it
into an sdist. An editable install (a checkout's development environment) gets it too: its wheel holds what is
installed at ``install_lib``, the wheel's root, and nothing of ``build_lib``, so ``build_py`` copies it there as well.

``cad.start`` is the same, for Python 3.15 and later, which run a ``.start`` file's entry points as they start and
ignore the import lines of the ``.pth`` file of the same name (PEP 829; from 3.18 they ignore every ``.pth`` file's
import lines). It goes where ``cad.pth`` goes.

The wheel carries libcad, the C++ core every kernel file is read with, as data of its loader ``cad._libcad``: the
native library of one platform, the page's WebAssembly modules with their manifest, OCCT's licence texts and the
digest of the core's sources. They are built in ``packages/libcad`` and laid into a staging copy's
``src/cad/_libcad/`` before the build (``scripts/release/wheel_contents.py build``), never into the source tree. So
the wheel is platlib (Root-Is-Purelib: false) and tagged ``py3-none-<platform>``: it has no Python extension, so any
Python 3 loads it, on that platform alone, the platform being ``bdist_wheel --plat-name`` (a manylinux tag, say),
else this machine's. A wheel built without a library is refused, in one line: a cad that reads no file is no release.
An editable install carries none of it, and its loader reads the checkout's ``packages/libcad/dist``.
"""

from __future__ import annotations

import os
import sysconfig
from pathlib import Path

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py

PTH = "cad.pth"
START = "cad.start"
CORE = Path(__file__).resolve().parent / "src" / "cad" / "_libcad"
NATIVE = ("libcad.so", "libcad.dylib", "libcad.dll")
LIBRARIES = [name for name in NATIVE if (CORE / name).is_file()]


class build_py_with_pth(build_py):  # noqa: N801 - setuptools' command naming
    def run(self) -> None:
        super().run()
        for name in (PTH, START):
            source = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
            self.copy_file(source, os.path.join(self.build_lib, name), preserve_mode=False)
            if getattr(self, "editable_mode", False):
                root = self.get_finalized_command("install").install_lib
                self.copy_file(source, os.path.join(root, name), preserve_mode=False)

    def get_outputs(self, include_bytecode: bool = True) -> list[str]:
        return [*super().get_outputs(include_bytecode), *(os.path.join(self.build_lib, name) for name in (PTH, START))]


class Package(Distribution):
    def has_ext_modules(self) -> bool:
        return bool(LIBRARIES)


class Wheel(bdist_wheel):
    def run(self) -> None:
        if len(LIBRARIES) != 1 or not (CORE / "modules" / "manifest.json").is_file():
            raise SystemExit(
                "cad's wheel carries libcad's native library and the page's modules, and this source holds "
                f"{', '.join(LIBRARIES) or 'no library'} and {'a' if (CORE / 'modules').is_dir() else 'no'} modules' "
                "folder in src/cad/_libcad: build the wheel with scripts/release/wheel_contents.py build, from a "
                "checkout whose packages/libcad/dist holds them (packages/libcad/README.md)")
        super().run()

    def get_tag(self) -> tuple[str, str, str]:
        if not LIBRARIES:
            return "py3", "none", "any"
        platform = self.plat_name or sysconfig.get_platform()
        return "py3", "none", platform.replace("-", "_").replace(".", "_")


setup(distclass=Package, cmdclass={"build_py": build_py_with_pth, "bdist_wheel": Wheel})
