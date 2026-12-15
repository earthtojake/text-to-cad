"""cad installed globally with uv (``cad._update.tool_install``), as the bridge an earlier release's updater runs installs
it: uv's own command, never forced, its refusal said in one line, bounded in time, and the ``cad`` command of 0.10.0 to
0.11.11 set aside for it. Nothing is installed for real: uv is a stand-in."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._update import launch, tool_install


class Install(unittest.TestCase):
    """The install itself: uv's own command, never forced, its refusal said in one line, and bounded in time. uv's bin
    folder is one of the test's own (``_bin``)."""

    def setUp(self) -> None:
        self.bin = Path(tempfile.mkdtemp(prefix="uvbin-")).resolve()
        self.addCleanup(shutil.rmtree, self.bin, True)
        patch = mock.patch.object(tool_install, "_bin", return_value=self.bin)
        patch.start()
        self.addCleanup(patch.stop)
        self.cad = self.bin / ("cad.exe" if os.name == "nt" else "cad")

    def test_the_command_is_uv_tool_install_of_the_newest_cad_with_cad_s_own_python_flags(self) -> None:
        """The newest release, whatever this cad's own: no release named and none bounded, so uv's receipt holds
        nothing back later; never forced."""
        self.assertEqual(tool_install.command("uv"),
                         ["uv", "tool", "install", "--managed-python", "--python", launch.PYTHON, "cad"])

    def run_as_uv(self, code: str, timeout: float = 60.0) -> list[str]:
        with mock.patch.object(tool_install, "command", return_value=[sys.executable, "-c", code]):
            return tool_install.install("uv", timeout=timeout)

    def test_what_uv_said_is_returned_and_a_refusal_is_its_error_line(self) -> None:
        said = self.run_as_uv("import sys; sys.stderr.write('Resolved 9 packages\\nInstalled 1 executable: cad\\n')")
        self.assertEqual(said, ["Resolved 9 packages", "Installed 1 executable: cad"])
        with self.assertRaises(tool_install.Failed) as refused:
            self.run_as_uv("import sys; sys.stderr.write(' + cad==1.0.0\\nerror: Executable already exists: cad (use "
                           "`--force` to overwrite)\\n'); sys.exit(2)")
        self.assertEqual(str(refused.exception), "error: Executable already exists: cad (use `--force` to overwrite)")

    def test_a_uv_that_hangs_is_stopped_at_its_bound(self) -> None:
        began = time.monotonic()
        with self.assertRaises(tool_install.Failed) as stopped:
            self.run_as_uv("import time; time.sleep(60)", timeout=0.5)
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual(str(stopped.exception), "uv did not finish within 0.5 s, and was stopped")

    def test_no_uv_is_a_failure_never_a_crash(self) -> None:
        with mock.patch.object(tool_install, "find", return_value=None):
            with self.assertRaises(tool_install.Failed):
                tool_install.install(timeout=1)

    # BRIDGE-ONLY: the cad command of 0.10.0 to 0.11.11 in uv's bin folder, which uv would refuse to replace.
    OLD = "#!/bin/sh\n# cad proxy: 3\nexec python -m cad_server._internal.proxy \"$@\"\n"

    def uv_that(self, code: int, writes: bool) -> str:
        """A stand-in uv: it notes whether a ``cad`` was in its way, writes uv's own where ``writes``, and exits
        ``code``."""
        return (f"import os, sys\nprint('in the way' if os.path.lexists({str(self.cad)!r}) else 'room')\n"
                + (f"open({str(self.cad)!r}, 'w').write('uv')\n" if writes else "")
                + ("sys.stderr.write('error: Executable already exists: cad\\n')\n" if code else "")
                + f"sys.exit({code})\n")

    def test_the_old_cad_command_is_set_aside_and_deleted_once_uv_installed_cad(self) -> None:
        self.cad.write_text(self.OLD, encoding="utf-8")
        self.assertTrue(tool_install.old_launcher(self.cad))
        self.assertEqual(self.run_as_uv(self.uv_that(0, writes=True)), ["room"], "out of uv's way while it ran")
        self.assertEqual(self.cad.read_text(encoding="utf-8"), "uv")
        self.assertEqual(sorted(os.listdir(self.bin)), [self.cad.name], "nothing left beside it")

    def test_the_old_cad_command_is_put_back_where_uv_failed(self) -> None:
        self.cad.write_text(self.OLD, encoding="utf-8")
        with self.assertRaises(tool_install.Failed):
            self.run_as_uv(self.uv_that(2, writes=False))
        self.assertEqual(self.cad.read_text(encoding="utf-8"), self.OLD, "put back: it still runs cad")
        self.assertEqual(sorted(os.listdir(self.bin)), [self.cad.name])
        with self.assertRaises(tool_install.Failed):
            self.run_as_uv("import time; time.sleep(60)", timeout=0.5)
        self.assertEqual(self.cad.read_text(encoding="utf-8"), self.OLD, "put back after uv was stopped too")

    def test_another_program_s_cad_is_never_moved(self) -> None:
        other = "#!/bin/sh\necho another cad\n"
        self.cad.write_text(other, encoding="utf-8")
        self.assertFalse(tool_install.old_launcher(self.cad))
        with self.assertRaises(tool_install.Failed) as refused:
            self.run_as_uv(self.uv_that(2, writes=False))
        self.assertEqual(str(refused.exception), "error: Executable already exists: cad")
        self.assertEqual(self.cad.read_text(encoding="utf-8"), other)
        self.assertEqual(sorted(os.listdir(self.bin)), [self.cad.name])


if __name__ == "__main__":
    unittest.main()
