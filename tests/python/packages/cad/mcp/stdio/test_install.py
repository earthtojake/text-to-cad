"""``cad mcp`` run from uv's cache (an app's server line, ``uvx ... cad@<release> mcp``) on a computer with no global
cad installs cad once with uv, then starts the installed cad's viewer by its own command; with a global cad, or run from
anywhere else, it installs nothing. Where the install fails, the viewer is started by this process's Python, and why
goes to the log. Nothing is installed for real: uv's answers and the install are stand-ins, but for ``uv cache dir``, asked of the
real uv in a cache folder of the test's own."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._mcp.stdio import transport as serve
from cad._update import auto as auto_update, launch, tool_install

TOOL = Path("/tools/cad")


class Started(unittest.TestCase):
    """Which viewer ``cad mcp`` starts as it begins (``serve.viewer_command``), every outside step a stand-in."""

    def patch(self, target, name, **kwargs):
        patch = mock.patch.object(target, name, **kwargs)
        found = patch.start()
        self.addCleanup(patch.stop)
        return found

    def test_from_uv_s_cache_with_no_global_cad_it_installs_once_and_starts_the_installed_cad_s_viewer(self) -> None:
        found = self.patch(serve, "installed_tool", side_effect=[None, TOOL])
        self.patch(serve, "from_uv_cache", return_value=True)
        install = self.patch(tool_install, "install", return_value=["Installed 1 executable: cad"])
        with self.assertLogs("cad._mcp.stdio", "INFO") as logged:
            command, _environment = serve.viewer_command()
        install.assert_called_once_with(timeout=serve.INSTALL_SECONDS)
        self.assertEqual(found.call_count, 2, "asked again once installed")
        self.assertEqual(command, [str(auto_update.tool_command(TOOL)), "server", "start"])
        self.assertIn("INFO:cad._mcp.stdio:uv: Installed 1 executable: cad", logged.output)

    def test_with_a_global_cad_nothing_is_installed_and_its_own_command_starts_its_viewer(self) -> None:
        self.patch(serve, "installed_tool", return_value=TOOL)
        asked = self.patch(serve, "from_uv_cache", side_effect=AssertionError("not asked"))
        self.patch(tool_install, "install", side_effect=AssertionError("nothing is installed"))
        with mock.patch.dict(os.environ, {"VIRTUAL_ENV": "/elsewhere"}):
            command, environment = serve.viewer_command()
        asked.assert_not_called()
        self.assertEqual(command, [str(auto_update.tool_command(TOOL)), "server", "start"])
        self.assertFalse(set(environment) & set(auto_update._UNSET), "nothing of this environment is pointed at")

    def test_from_anywhere_but_uv_s_cache_nothing_is_installed_and_this_python_starts_the_viewer(self) -> None:
        self.patch(serve, "installed_tool", return_value=None)
        self.patch(serve, "from_uv_cache", return_value=False)
        self.patch(tool_install, "install", side_effect=AssertionError("nothing is installed"))
        command, _environment = serve.viewer_command()
        self.assertEqual(command, [sys.executable, "-P", "-c", serve._VIEWER])

    def test_an_install_that_fails_starts_the_viewer_by_this_python_and_says_why_in_the_log(self) -> None:
        for failed in (tool_install.Failed("error: Executable already exists: cad (use `--force` to overwrite)"),
                       None):  # uv said it installed, yet no cad is found
            with self.subTest(failed=failed):
                self.patch(serve, "installed_tool", return_value=None)
                self.patch(serve, "from_uv_cache", return_value=True)
                self.patch(tool_install, "install", **({"side_effect": failed} if failed else {"return_value": []}))
                with self.assertLogs("cad._mcp.stdio", "INFO") as logged:
                    command, _environment = serve.viewer_command()
                self.assertEqual(command[0], sys.executable)
                if failed:
                    self.assertIn(f"INFO:cad._mcp.stdio:could not install cad with uv: {failed}", logged.output)

    def test_a_viewer_that_cannot_start_is_silent_and_one_running_is_not_started_again(self) -> None:
        self.patch(serve, "door_open", return_value=True)
        started = self.patch(serve.subprocess, "Popen", side_effect=AssertionError("none is started"))
        serve.start_viewer()
        started.assert_not_called()
        self.patch(serve, "door_open", return_value=False)
        self.patch(serve, "viewer_command", return_value=(["/no/such/program"], {}))
        started.side_effect = OSError("no such program")
        serve.start_viewer()  # nothing raised, nothing said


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
            self.assertFalse(tool_install.from_uv_cache(sys.prefix))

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


class FromUvCache(unittest.TestCase):
    """Whether this process runs from uv's cache: its environment in the folder ``uv cache dir`` names, asked of the
    real uv with a cache folder of the test's own (``UV_CACHE_DIR``)."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="uvcache-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.uv = tool_install.find()
        if self.uv is None:
            raise AssertionError("uv is not found: cad depends on it")

    def test_an_environment_in_uv_s_cache_is_and_one_outside_it_is_not(self) -> None:
        cache = self.root / "cache"
        made = cache / "archive-v0" / "abc"  # where uvx makes the environment it runs
        made.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"UV_CACHE_DIR": str(cache)}):
            self.assertTrue(tool_install.from_uv_cache(str(made), self.uv))
            self.assertFalse(tool_install.from_uv_cache(str(self.root / "project" / ".venv"), self.uv))
            self.assertFalse(tool_install.from_uv_cache(sys.prefix, self.uv), "the tests' own Python")

    def test_either_answer_counts_where_uv_s_settings_name_another_cache(self) -> None:
        answers = {True: str(self.root / "plain"), False: str(self.root / "settings")}

        def run(command, timeout):
            return subprocess.CompletedProcess(command, 0, answers["--no-config" in command] + "\n", "")

        with mock.patch.object(tool_install, "_run", side_effect=run):
            for folder in answers.values():
                self.assertTrue(tool_install.from_uv_cache(str(Path(folder) / "archive-v0" / "x"), "uv"))
            self.assertFalse(tool_install.from_uv_cache(str(self.root / "elsewhere"), "uv"))
        with mock.patch.object(tool_install, "_run", side_effect=OSError("no uv")):
            self.assertFalse(tool_install.from_uv_cache(str(self.root), "uv"))


if __name__ == "__main__":
    unittest.main()
