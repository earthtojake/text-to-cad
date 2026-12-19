"""A kernel Windows refuses to load is named as Smart App Control, nowhere else.

nanocct's wheel ships its native modules (one per OCCT toolkit) unsigned, and Windows 11's
Smart App Control blocks them with a bare ``ImportError: DLL load failed while
importing _TKernel``. That message says nothing about who refused the load, and the
fix is a machine setting, not a reinstall -- so the CLI failure report and
``cad doctor`` say so. The hint must fire on exactly that shape: not on a
missing install, not on another module's loader failure, and never off Windows.
"""

from __future__ import annotations

import io
import sys
import unittest
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad._cli.errors import report_cli_error  # noqa: E402
from cad._envs.kernel_load_hint import SMART_APP_CONTROL_HINT, kernel_load_hint, native_load_hint, system_library_hint

REFUSED = "DLL load failed while importing _TKernel: Access is denied."


def _import_error(message: str, name: str | None = "nanocct._TKernel") -> ImportError:
    return ImportError(message, name=name)


class KernelLoadHintTest(unittest.TestCase):
    def test_a_refused_kernel_load_on_windows_names_smart_app_control(self) -> None:
        hint = kernel_load_hint(_import_error(REFUSED), platform="win32")
        self.assertIsNotNone(hint)
        for module in ("_TKBO", "_AddOns", "nanocct"):
            with self.subTest(module=module):
                self.assertEqual(kernel_load_hint(_import_error(f"DLL load failed while importing {module}: Access is "
                                                                f"denied."), platform="win32"), hint, "any of its modules")
        text = "\n".join(hint)
        self.assertIn("Smart App Control", text)
        self.assertIn("3077", text, "the Event Viewer id is what makes the cause verifiable")
        self.assertIn("WSL", text, "the workaround that keeps the protection on")

    def test_the_same_failure_off_windows_is_not_this(self) -> None:
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform):
                self.assertIsNone(kernel_load_hint(_import_error(REFUSED), platform=platform))

    def test_a_missing_install_is_not_a_refused_load(self) -> None:
        # ModuleNotFoundError is pip's problem and already has its own hint.
        missing = ModuleNotFoundError("No module named 'nanocct'", name="nanocct")
        self.assertIsNone(kernel_load_hint(missing, platform="win32"))

    def test_another_modules_loader_failure_is_not_this(self) -> None:
        other = _import_error("DLL load failed while importing _ssl: ...", name="_ssl")
        self.assertIsNone(kernel_load_hint(other, platform="win32"))

    def test_an_unrelated_import_error_is_not_this(self) -> None:
        self.assertIsNone(
            kernel_load_hint(_import_error("cannot import name 'x' from 'nanocct.gp'"), platform="win32")
        )

    def test_stderr_text_is_read_the_same_way(self) -> None:
        # ``cad doctor`` probes the kernel in a subprocess and only has its stderr.
        line = "ImportError: DLL load failed while importing _TKernel: Access is denied."
        self.assertIsNotNone(kernel_load_hint(line, platform="win32"))
        self.assertIsNone(kernel_load_hint(line, platform="linux"))
        self.assertIsNone(kernel_load_hint("ModuleNotFoundError: No module named 'nanocct'", platform="win32"))

    def test_a_missing_system_library_on_linux_names_it_and_opengl_s_package(self) -> None:
        # ``cad doctor`` on a slim container image: nanocct's OpenGL toolkit links against libGL.so.1, which it lacks.
        line = "ImportError: libGL.so.1: cannot open shared object file: No such file or directory"
        self.assertEqual(system_library_hint(line, platform="linux"),
                         ("hint: the CAD kernel needs Mesa's OpenGL library, libGL.so.1, which this system lacks "
                          "(Debian, Ubuntu: sudo apt-get install libgl1; Fedora: sudo dnf install mesa-libGL).",))
        for brought in ("libX11.so.6", "libexpat.so.1"):  # what a slim image's loader meets first: libgl1 brings them
            self.assertEqual(system_library_hint(line.replace("libGL.so.1", brought), platform="linux"),
                             (f"hint: the CAD kernel needs the system library {brought}, which this system lacks; "
                              "Mesa's OpenGL library brings it with the others the kernel needs (Debian, Ubuntu: sudo "
                              "apt-get install libgl1; Fedora: sudo dnf install mesa-libGL).",))
        self.assertIn("libXrender.so.1", system_library_hint(line.replace("libGL.so.1", "libXrender.so.1"),
                                                             platform="linux")[0])
        self.assertIsNone(system_library_hint(line, platform="darwin"))
        self.assertIsNone(system_library_hint("ModuleNotFoundError: No module named 'nanocct'", platform="linux"))

    def test_the_default_platform_is_the_running_one(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            self.assertIsNotNone(kernel_load_hint(_import_error(REFUSED)))
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIsNone(kernel_load_hint(_import_error(REFUSED)))

    def test_the_wider_hint_names_any_refused_native_module_and_keeps_the_kernel_s(self) -> None:
        # For a native module cad itself needed (the engine's pool needs _multiprocessing.pyd).
        refused = _import_error("DLL load failed while importing _multiprocessing: Access is denied.", "_multiprocessing")
        text = "\n".join(native_load_hint(refused, platform="win32") or ())
        self.assertIn("_multiprocessing", text)
        self.assertIn("3077", text)
        self.assertIn("WSL", text)
        self.assertEqual(native_load_hint(_import_error(REFUSED), platform="win32"), SMART_APP_CONTROL_HINT)
        self.assertIsNone(native_load_hint(refused, platform="linux"))
        self.assertIsNone(native_load_hint(ModuleNotFoundError("No module named '_multiprocessing'"), platform="win32"))
        self.assertIsNone(native_load_hint(_import_error("cannot import name 'x'"), platform="win32"))


class ReportCarriesTheHintTest(unittest.TestCase):
    """The CLI failure report is where an agent reads the ImportError."""

    def _report(self, exc: BaseException, platform: str) -> str:
        stream = io.StringIO()
        with mock.patch.object(sys, "platform", platform):
            code = report_cli_error(exc, tool="python model.py", stream=stream)
        self.assertEqual(1, code)
        return stream.getvalue()

    def test_a_refused_load_on_windows_is_explained_under_the_failure(self) -> None:
        text = self._report(_import_error(REFUSED), "win32")
        lines = text.splitlines()
        self.assertTrue(lines[0].endswith(f"FAILED: ImportError: {REFUSED}"), lines[0])
        self.assertIn("Smart App Control", text)
        self.assertLess(
            text.index("Smart App Control"), text.index("re-run with --verbose"),
            "the cause comes before the generic hint",
        )

    def test_other_failures_are_reported_as_before(self) -> None:
        text = self._report(_import_error(REFUSED), "linux")
        self.assertNotIn("Smart App Control", text)
        text = self._report(ValueError("bad radius"), "win32")
        self.assertNotIn("Smart App Control", text)


if __name__ == "__main__":
    unittest.main()
