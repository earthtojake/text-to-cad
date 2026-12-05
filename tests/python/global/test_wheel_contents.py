from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

from tests.python.support.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location("wheel_contents", REPO_ROOT / "scripts/release/wheel_contents.py")
wheel_contents = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wheel_contents)


class WheelContentsTests(unittest.TestCase):
    def test_clean_staging_does_not_copy_previous_build_or_package_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            paths = ["src/cad/_static/viewer/new.js", "build/lib/cad/_static/viewer/old.js",
                     "src/cadgen.egg-info/SOURCES.txt", "src/cadgen/__pycache__/module.pyc"]
            for name in paths:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"asset")
            wheel_contents.stage_package(source, root / "staged")
            staged = sorted(path.relative_to(root / "staged").as_posix()
                            for path in (root / "staged").rglob("*") if path.is_file())
            self.assertEqual(staged, [paths[0]])
            self.assertTrue((source / paths[1]).exists(), "developer build scratch is not ours to remove")

    def test_runtime_requires_exact_paths_and_bytes(self):
        name = "cad/_static/viewer/current.js"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src" / name
            source.parent.mkdir(parents=True)
            source.write_bytes(b"current bytes")
            cases = [
                ([(name, b"current bytes")], None),
                ([(name, b"current bytes"), ("cad/_static/viewer/old.js", b"stale")], "extra"),
                ([], "missing"),
                ([(name, b"old bytes")], "different bytes"),
                ([(name, b"current bytes"), (name, b"current bytes")], "duplicate"),
            ]
            for entries, error in cases:
                with self.subTest(error=error):
                    wheel = root / "test.whl"
                    with warnings.catch_warnings(), zipfile.ZipFile(wheel, "w") as archive:
                        warnings.simplefilter("ignore", UserWarning)
                        archive.writestr("cad/__init__.py", b"# unrelated Python module")
                        for filename, data in entries:
                            archive.writestr(filename, data)
                    if error:
                        with self.assertRaisesRegex(ValueError, error):
                            wheel_contents.verify_runtime(wheel, root)
                    else:
                        self.assertEqual(wheel_contents.verify_runtime(wheel, root), 1)

    def test_each_platform_s_folder_names_its_one_library_and_its_wheel_s_tag(self):
        # The folders as a release's core job hands them over: each holds one of the three libraries, never all.
        handed = {"linux-x86_64": ("libcad.so", "manylinux_2_28_x86_64"),
                  "macos-arm64": ("libcad.dylib", "macosx_11_0_arm64"),
                  "windows-amd64": ("libcad.dll", "win_amd64")}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for target, (library, tag) in handed.items():
                core = root / f"cad-core-{target}"
                core.mkdir()
                (core / library).write_bytes(b"library")
                (core / "library.json").write_text("{}", encoding="utf-8")
                (core / "platform").write_text(tag + "\n", encoding="utf-8")
            (root / "another-artifact").mkdir()
            self.assertEqual(wheel_contents.cores(root),
                             [(root / f"cad-core-{target}" / library, tag)
                              for target, (library, tag) in sorted(handed.items())])

    def test_a_folder_that_names_no_single_library_or_no_tag_builds_nothing(self):
        def laid(root: Path, files: dict[str, str]) -> Path:
            core = root / "cad-core-linux-x86_64"
            core.mkdir(parents=True)
            for name, text in files.items():
                (core / name).write_text(text, encoding="utf-8")
            return root

        cases = [
            ({"platform": "manylinux_2_28_x86_64"}, "no native library"),
            ({"libcad.so": "", "libcad.dll": "", "platform": "win_amd64"}, "libcad.dll, libcad.so, not one of"),
            ({"libcad.so": ""}, "names no platform tag"),
            ({"libcad.so": "", "platform": "\n"}, "names no platform tag"),
            ({"libcad.so": "", "platform": "two words"}, "names no platform tag"),
        ]
        for index, (files, error) in enumerate(cases):
            with self.subTest(error=error, files=sorted(files)), tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(ValueError, error):
                    wheel_contents.cores(laid(Path(directory) / str(index), files))
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "holds no cad-core-<target> folder"):
                wheel_contents.cores(Path(directory))
            for target in ("linux-x86_64", "linux-aarch64"):
                core = Path(directory) / f"cad-core-{target}"
                core.mkdir()
                (core / "libcad.so").write_bytes(b"")
                (core / "platform").write_text("manylinux_2_28_x86_64\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "two folders for one platform"):
                wheel_contents.cores(Path(directory))

    def test_the_goldens_check_looks_where_the_engine_is(self):
        # The check that no engine test golden ships is a pattern over the wheel's listing: one that names a folder
        # the wheel has none of matches nothing, and the check passes whatever ships.
        import re

        script = (REPO_ROOT / "scripts/release/check-wheel-contents.sh").read_text(encoding="utf-8")
        (pattern,) = re.findall(r"shipped_goldens=\"\$\(grep -E '([^']+)' \"\$listing\"", script)
        folder = pattern.removeprefix("^").split("/.*", 1)[0]
        self.assertTrue((REPO_ROOT / "packages/cad/src" / folder / "__init__.py").is_file(),
                        f"{folder} is no package of cad's wheel")
        for name in (f"{folder}/formats_golden/stl.png", f"{folder}/kernel/golden_payload.json",
                     f"{folder}/render/still.png"):
            self.assertRegex(name, pattern)
        for name in (f"{folder}/kernel/memo.py", f"{folder}/static/environment.hdr", "cad/_static/viewer/logo.png"):
            self.assertNotRegex(name, pattern)

    def test_an_unbundled_source_cannot_pass_with_an_empty_wheel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "No bundled runtime"):
                wheel_contents.verify_runtime(root / "absent.whl", root)


if __name__ == "__main__":
    unittest.main()
