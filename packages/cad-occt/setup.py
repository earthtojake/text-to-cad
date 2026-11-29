"""The wheel's layout and tag. Where the package holds a native library, the wheel is platlib (Root-Is-Purelib:
false, the library at its root) and tagged py3-none-<platform>: it has no Python extension, so any Python 3 loads it,
on that platform alone, the platform's tag being scripts/wheel.sh's (CAD_OCCT_PLATFORM: a manylinux tag, say), else
this machine's. Where it holds the page's modules alone, it is py3-none-any."""
import os
import sysconfig
from pathlib import Path

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel

NATIVE = ("libcad_occt.so", "libcad_occt.dylib", "cad_occt.dll")
BINARY = any((Path(__file__).resolve().parent / "python" / "cad_occt" / name).is_file() for name in NATIVE)


class Package(Distribution):
    def has_ext_modules(self):
        return BINARY


class Wheel(bdist_wheel):
    def get_tag(self):
        if not BINARY:
            return "py3", "none", "any"
        platform = os.environ.get("CAD_OCCT_PLATFORM") or self.plat_name or sysconfig.get_platform()
        return "py3", "none", platform.replace("-", "_").replace(".", "_")


setup(distclass=Package, cmdclass={"bdist_wheel": Wheel})
