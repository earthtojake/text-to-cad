"""The names earlier releases run cad's code by, each called by that name: ``python -m`` of a forwarder in
``cad_server._internal`` runs the code where it is now, with what it was given, and ``cad_server.__version__`` is cad's.

Releases already installed start these by name (the update's handshake, their clients' starters, the ``cad`` command
they wrote), and cannot be changed: a forwarder that stopped running its code would strand them.
"""

from __future__ import annotations

import json
import runpy
import sys
import unittest
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad  # noqa: E402
from cad._compat.bridge import proxy  # noqa: E402
from cad._update import updater  # noqa: E402
from cad._viewer import service  # noqa: E402


def run(module: str, *argv: str) -> object:
    """``python -m <module> <argv>``, in this process; its SystemExit's code, else None."""
    with mock.patch.object(sys, "argv", [module, *argv]):
        try:
            runpy.run_module(module, run_name="__main__", alter_sys=False)
        except SystemExit as exit:
            return exit.code
    return None


class Forwarders(unittest.TestCase):
    def test_the_update_helper_runs_the_updater_with_what_it_was_told(self) -> None:
        told = {"to": "9.9.9", "from": "9.9.8"}
        with mock.patch.object(updater, "main") as main:
            self.assertIsNone(run("cad_server._internal.auto_update_helper", json.dumps(told)))
        main.assert_called_once_with(told)

    def test_the_engine_daemon_runs_the_viewer_service_with_its_arguments(self) -> None:
        with mock.patch.object(service, "main", return_value=0) as main:
            self.assertEqual(run("cad_server._internal.engine_daemon", "--starter", "cad"), 0)
        main.assert_called_once_with(["--starter", "cad"])

    def test_the_proxy_runs_the_current_installation(self) -> None:
        with mock.patch.object(proxy, "main", return_value=3) as main:
            self.assertEqual(run("cad_server._internal.proxy", "--version"), 3)
        main.assert_called_once_with()

    def test_importing_a_forwarder_runs_nothing(self) -> None:
        with mock.patch.object(updater, "main") as helper, mock.patch.object(service, "main") as daemon, \
                mock.patch.object(proxy, "main") as current:
            for module in ("auto_update_helper", "engine_daemon", "proxy"):
                runpy.run_module(f"cad_server._internal.{module}", run_name=f"cad_server._internal.{module}")
        helper.assert_not_called()
        daemon.assert_not_called()
        current.assert_not_called()

    def test_a_module_of_cad_server_cli_answers_in_one_line_with_the_command_that_does_it_now(self) -> None:
        # 0.11 and earlier ran a command as ``python -m cad_server.cli.<type> <operation>``: run so now, it says what
        # runs it, in the line ``cad`` answers the same spelling with, and exits 2, with no traceback; imported, nothing.
        import os
        import subprocess
        import tempfile

        source = str(add_repo_path("packages/cad/src"))
        cases = {
            ("cad_server.cli.xbf", "export", "a.xbf", "a.step"):
                "cad: 'python -m cad_server.cli.xbf' is gone, and 'cad xbf export' is 'cad export SRC DST' now; "
                "'cad export --help' says its options",
            ("cad_server.cli", "step", "snapshot", "a.step", "a.png"):
                "cad: 'python -m cad_server.cli' is gone, and 'cad step snapshot' is 'cad snapshot FILE OUT.png' now; "
                "'cad snapshot --help' says its options",
            ("cad_server.cli.doctor",):
                "cad: 'python -m cad_server.cli.doctor' is gone: it is 'cad doctor' now; 'cad doctor --help' says its "
                "options",
            ("cad_server.cli.nothing",):
                "cad: 'python -m cad_server.cli.nothing' is gone: run the cad command; 'cad --help' lists the commands",
        }
        with tempfile.TemporaryDirectory() as state:
            env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, (source, os.environ.get("PYTHONPATH")))),
                   "CAD_STATE_DIR": state}
            for (module, *argv), line in cases.items():
                with self.subTest(module=module):
                    done = subprocess.run([sys.executable, "-m", module, *argv], capture_output=True, text=True,
                                          env=env, timeout=60)
                    self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", f"{line}\n"))
            done = subprocess.run([sys.executable, "-c", "import cad_server.cli"], capture_output=True, text=True,
                                  env=env, timeout=60)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_the_servers_version_is_cads(self) -> None:
        import cad_server

        self.assertEqual(cad_server.__version__, cad.__version__)
        with self.assertRaises(AttributeError):
            cad_server.nothing  # noqa: B018


if __name__ == "__main__":
    unittest.main()
