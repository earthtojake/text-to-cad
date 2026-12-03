"""The wheel's layout and tag. What the wheel carries is data of cad's loader (``cad._libcad``), at its place in cad's
package: the native library (where the wheel is a platform's), the page's modules with their manifest, OCCT's licence
texts and the digest of the sources (SOURCES), which scripts/wheel.sh puts in a staging copy's ``python/cad/_libcad/``
before it is built. The folder is no package of its own: cad's ``cad/_libcad/__init__.py`` loads them. A checkout has
no such folder, so its editable install (a workspace member's) carries nothing, and cad's loader reads the checkout's
``dist/``.

Where the package holds a native library, the wheel is platlib (Root-Is-Purelib: false, the library in its folder) and
tagged py3-none-<platform>: it has no Python extension, so any Python 3 loads it, on that platform alone, the platform's
tag being scripts/wheel.sh's (CAD_OCCT_PLATFORM: a manylinux tag, say), else this machine's. Where it holds the page's
modules alone, it is py3-none-any."""
import os
import sysconfig
from pathlib import Path

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel

FOLDER = Path(__file__).resolve().parent / "python" / "cad" / "_libcad"
NATIVE = ("libcad.so", "libcad.dylib", "libcad.dll")
BINARY = any((FOLDER / name).is_file() for name in NATIVE)
# What the folder holds, as package data (the folder is cad's package, named here for setuptools alone).
DATA = [*NATIVE, "modules/*", "licenses/*", "SOURCES"]


class Package(Distribution):
    def has_ext_modules(self):
        return BINARY


class Wheel(bdist_wheel):
    def get_tag(self):
        if not BINARY:
            return "py3", "none", "any"
        platform = os.environ.get("CAD_OCCT_PLATFORM") or self.plat_name or sysconfig.get_platform()
        return "py3", "none", platform.replace("-", "_").replace(".", "_")


LAYOUT = {"package_dir": {"": "python"}, "packages": ["cad._libcad"], "package_data": {"cad._libcad": DATA}}
setup(distclass=Package, cmdclass={"bdist_wheel": Wheel}, **(LAYOUT if FOLDER.is_dir() else {"packages": []}))
