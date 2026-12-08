"""cad is one distribution, and its wheel carries libcad, the C++ core every kernel file is read with: no libcad
distribution exists, nothing requires one, and each of cad's wheels is one platform's, with the native library and
OCCT's licence texts in cad/_libcad, where its loader finds them; the page's module is the page's build's alone. No wheel of
cad is built without them: a cad that reads no file is no release."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tomllib
import unittest
import zipfile
from pathlib import Path

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

CAD = tomllib.loads((REPO_ROOT / "packages/cad/pyproject.toml").read_text(encoding="utf-8"))
ROOT = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
VERSION = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
LICENCES = ("LICENSE_LGPL_21.txt", "NOTICE.txt", "OCCT_LGPL_EXCEPTION.txt")


def named(requirement: str) -> str:
    return re.split(r"[\s\[<>=!~;]", requirement, maxsplit=1)[0].lower().replace("_", "-")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NoLibcadDistribution(unittest.TestCase):
    def test_cad_requires_no_libcad_nor_does_any_extra(self):
        self.assertNotIn("libcad", [named(requirement) for requirement in CAD["project"]["dependencies"]])
        for extra, requirements in CAD["project"].get("optional-dependencies", {}).items():
            with self.subTest(extra=extra):
                self.assertNotIn("libcad", [named(requirement) for requirement in requirements])

    def test_the_core_is_no_project_and_no_workspace_member(self):
        for name in ("pyproject.toml", "setup.py", "setup.cfg"):
            self.assertFalse((REPO_ROOT / "packages/libcad" / name).exists(), name)
        self.assertEqual(ROOT["tool"]["uv"]["workspace"]["members"], ["packages/cad"])
        self.assertNotIn("libcad", ROOT["tool"]["uv"].get("sources", {}))
        lock = (REPO_ROOT / "uv.lock").read_text(encoding="utf-8")
        self.assertNotRegex(lock, r'(?m)^name = "libcad"$')

    def test_nothing_publishes_or_downloads_one(self):
        self.assertFalse((REPO_ROOT / ".github/workflows/libcad.yml").exists())
        for path in sorted([*(REPO_ROOT / ".github").rglob("*.yml"), *(REPO_ROOT / "scripts").rglob("*.sh"),
                            *(REPO_ROOT / "scripts").rglob("*.py")]):
            with self.subTest(path=path.relative_to(REPO_ROOT).as_posix()):
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"pip download[^\n]*libcad|pypi\.org/pypi/libcad|libcad==|libcad-\*\.whl")

    def test_cad_s_licence_says_what_its_wheel_carries(self):
        self.assertEqual(CAD["project"]["license"], "MIT AND LGPL-2.1-only WITH OCCT-exception-1.0")
        self.assertEqual(CAD["project"]["license-files"], ["LICENSE", "src/cad/_libcad/licenses/*.txt"])
        data = CAD["tool"]["setuptools"]["package-data"]["cad._libcad"]
        for entry in ("libcad.so", "libcad.dylib", "libcad.dll", "licenses/*", "SOURCES"):
            self.assertIn(entry, data)
        self.assertFalse([entry for entry in data if entry.startswith("modules")], "one copy of the page's module")
        self.assertFalse((REPO_ROOT / "packages/cad/src/cad/_libcad/_modules.py").exists())


class APlatformWheel(unittest.TestCase):
    """cad's wheel built as a release builds it (scripts/release/wheel_contents.py build), from a stand-in library: it is
    the platform's, carries it, the licence texts and the sources' digest and no WebAssembly module, and requires no
    libcad; and a wheel built from cad's source alone (an sdist's) is refused in one line."""

    @classmethod
    def setUpClass(cls):
        cls.contents = load("wheel_contents", REPO_ROOT / "scripts/release/wheel_contents.py")
        cls.sources = load("libcad_sources", REPO_ROOT / "packages/libcad/scripts/sources.py")

    def test_it_carries_the_library_and_the_licence_texts(self):
        with temporary_directory(prefix="cad-wheel-") as temp:
            dist = Path(temp) / "dist"
            dist.mkdir()
            library = dist / "libcad.so"
            library.write_bytes(b"\x7fELF a stand-in library")
            (dist / "libcad.wasm").write_bytes(b"\0asm a stand-in module, left over in a checkout")
            wheel = self.contents.build(Path(temp) / "out", library, "manylinux_2_28_x86_64", dist)
            self.assertEqual(wheel.name, f"cad-{VERSION}-py3-none-manylinux_2_28_x86_64.whl")
            with zipfile.ZipFile(wheel) as archive:
                names = set(archive.namelist())
                self.assertEqual(archive.read("cad/_libcad/libcad.so"), library.read_bytes())
                self.assertFalse([name for name in names if name.startswith("cad/_libcad/modules") or name.endswith(".wasm")])
                for text in LICENCES:
                    self.assertIn(f"cad/_libcad/licenses/{text}", names)
                self.assertEqual(archive.read("cad/_libcad/SOURCES").decode().strip(), self.sources.digest())
                self.assertIn("cad/_libcad/__init__.py", names)
                info = f"cad-{VERSION}.dist-info"
                self.assertIn("Root-Is-Purelib: false", archive.read(f"{info}/WHEEL").decode())
                metadata = archive.read(f"{info}/METADATA").decode().split("\n\n", 1)[0]
            self.assertNotRegex(metadata, r"(?mi)^Requires-Dist: libcad")
            self.assertIn("License-Expression: MIT AND LGPL-2.1-only WITH OCCT-exception-1.0", metadata)
            self.assertRegex(metadata, r"(?m)^License-File: .*LICENSE_LGPL_21\.txt$")

    def test_a_release_s_wheels_are_built_one_for_each_platform_s_folder(self):
        # As Publish Release builds them, by the command it runs (scripts/release/distributions.sh): each folder
        # the core job hands over holds one platform's library and its wheel's tag, and no folder holds the others'.
        handed = {"linux-x86_64": ("libcad.so", "manylinux_2_28_x86_64", b"\x7fELF a stand-in library"),
                  "windows-amd64": ("libcad.dll", "win_amd64", b"MZ a stand-in library")}
        with temporary_directory(prefix="cad-wheels-") as temp:
            cores = Path(temp) / "core"
            for target, (library, tag, data) in handed.items():
                (cores / f"cad-core-{target}").mkdir(parents=True)
                (cores / f"cad-core-{target}" / library).write_bytes(data)
                (cores / f"cad-core-{target}" / "library.json").write_text("{}", encoding="utf-8")
                (cores / f"cad-core-{target}" / "platform").write_text(tag + "\n", encoding="utf-8")
            out = Path(temp) / "dist"
            built = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/release/wheel_contents.py"), "build",
                                    str(out), "--cores", str(cores)], capture_output=True, text=True, timeout=900)
            self.assertEqual(built.returncode, 0, (built.stdout + built.stderr)[-2000:])
            wheels = {f"cad-{VERSION}-py3-none-{tag}.whl": (library, data) for library, tag, data in handed.values()}
            self.assertEqual(sorted(path.name for path in out.iterdir()), sorted(wheels))
            self.assertEqual([Path(line).name for line in built.stdout.splitlines()], sorted(wheels))
            for name, (library, data) in wheels.items():
                with self.subTest(wheel=name), zipfile.ZipFile(out / name) as archive:
                    carried = [entry for entry in archive.namelist() if entry.startswith("cad/_libcad/libcad.")]
                    self.assertEqual(carried, [f"cad/_libcad/{library}"])
                    self.assertEqual(archive.read(carried[0]), data)

    def test_a_wheel_without_the_core_is_refused_in_one_line(self):
        with temporary_directory(prefix="cad-sdist-") as temp:
            stage = Path(temp) / "cad"
            self.contents.stage_package(REPO_ROOT / "packages/cad", stage)
            built = subprocess.run(self.contents.wheel_command(stage, Path(temp) / "out"),
                                   capture_output=True, text=True, timeout=600)
            self.assertNotEqual(built.returncode, 0, built.stdout[-2000:])
            self.assertIn("cad's wheel carries libcad's native library", built.stdout + built.stderr)
            self.assertFalse(list((Path(temp) / "out").glob("*.whl")))

    def test_a_library_of_no_platform_is_refused(self):
        with temporary_directory(prefix="cad-wheel-") as temp:
            stray = Path(temp) / "libcad.a"
            stray.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "no native library of libcad's"):
                self.contents.build(Path(temp) / "out", stray, None)


class ItsSourcesArePinnedByCommit(unittest.TestCase):
    """OCCT and zlib go into every published binary: each is pinned by commit in scripts/occt-config.sh, cloned by
    scripts/fetch.sh, and every build script refuses a checkout at another commit. VERSION names OCCT's release, the
    tag the builds fetch, and nothing else."""

    SCRIPTS = REPO_ROOT / "packages/libcad/scripts"

    def test_each_source_is_pinned_by_a_full_commit(self):
        config = (self.SCRIPTS / "occt-config.sh").read_text(encoding="utf-8")
        for name in ("OCCT_COMMIT", "ZLIB_COMMIT"):
            with self.subTest(name=name):
                self.assertRegex(config, rf"(?m)^{name}=[0-9a-f]{{40}}$")
        self.assertRegex(config, r"(?m)^ZLIB_TAG=v[\d.]+$")
        self.assertRegex((REPO_ROOT / "packages/libcad/VERSION").read_text(encoding="utf-8"), r"^\d+\.\d+\.\d+\n?$")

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


class TheWheelNamesItsCoreSources(unittest.TestCase):
    """cad's wheel carries the digest of the core's sources its library and modules were built from
    (packages/libcad/scripts/sources.py, cad._libcad.SOURCES), which tells an install from a checkout."""

    def test_the_digest_covers_the_sources_and_reads_a_windows_checkout_alike(self):
        sources = load("libcad_sources", REPO_ROOT / "packages/libcad/scripts/sources.py")
        files = sources.files()
        for folder in ("src/", "include/", "scripts/", "licenses/"):
            self.assertTrue(any(name.startswith(folder) for name in files), folder)
        self.assertNotIn("VERSION", files)
        with temporary_directory(prefix="libcad-sources-") as temp:
            copy = Path(temp) / "libcad"
            for name in files:
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                data = (REPO_ROOT / "packages/libcad" / name).read_bytes()
                (copy / name).write_bytes(data.replace(b"\n", b"\r\n") if name.endswith((".sh", ".py", ".h")) else data)
            self.assertEqual(sources.digest(copy), sources.digest())
            (copy / "src" / "abi.cpp").write_bytes(b"// another core\n")
            self.assertNotEqual(sources.digest(copy), sources.digest())


if __name__ == "__main__":
    unittest.main()
