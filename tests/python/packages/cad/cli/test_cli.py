"""The ``cad`` console-script dispatcher.

The behaviour worth pinning is not the argument parsing — each subcommand owns that — but
the dispatch contract: every registered command resolves to a real ``main(argv)``, and
getting to the help text or an error never imports the CAD stack.
"""

import contextlib
import importlib
import io
import json
import subprocess
import sys
import unittest

from cad import _cli as cli

HEAVY = ("nanocct", "build123d", "ezdxf", "shapely")


class Registry(unittest.TestCase):
    def test_every_registered_command_resolves_to_a_callable_main(self):
        self.assertTrue(cli._COMMANDS, "the registry must not be empty")
        for name, (module_name, help_text) in cli._COMMANDS.items():
            with self.subTest(command=name):
                module = importlib.import_module(module_name)
                self.assertTrue(
                    callable(getattr(module, "main", None)),
                    f"{module_name} must expose a callable main() for 'cad {name}'",
                )
                self.assertTrue(help_text.strip(), f"{name} needs help text")

    def test_the_viewer_verbs_are_registered_and_lazy(self):
        # The viewer's backend is cad._viewer, reached through the front
        # door as a launcher for the shared engine. Registered by dotted module
        # name like everything else, so `cad --help` imports none of it.
        for name in ("viewer",):
            self.assertIn(name, cli._COMMANDS)
            module_name, _ = cli._COMMANDS[name]
            self.assertTrue(module_name.startswith("cad._cli.viewer"), module_name)

    def test_the_verbs_on_a_file_are_registered_and_listed(self):
        for name in ("export", "inspect", "snapshot", "dfm", "fea"):
            self.assertIn(name, cli._COMMANDS)
            self.assertNotIn(name, cli._UNLISTED)


class Dispatch(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_no_args_prints_usage_and_succeeds(self):
        code, out, _ = self._run([])
        self.assertEqual(code, 0)
        self.assertIn("usage: cad", out)
        self.assertIn("snapshot", out)

    def test_help_flags_print_usage(self):
        for flag in ("-h", "--help", "help"):
            with self.subTest(flag=flag):
                code, out, _ = self._run([flag])
                self.assertEqual(code, 0)
                self.assertIn("usage: cad", out)

    def test_version_flag_reports_the_distribution_version(self):
        from cad import __version__

        from unittest import mock

        from cad._compat.bridge import installations

        with mock.patch.dict("os.environ", {installations.NAME_ENV: ""}):
            code, out, _ = self._run(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f"cad {__version__}")

    def test_version_flag_names_a_development_installation_by_its_own_version(self):
        # Two installations are told apart: a dev install says its stamped name, as doctor's header does.
        from unittest import mock

        from cad._compat.bridge import installations

        with mock.patch.dict("os.environ", {installations.NAME_ENV: "0.8.0-dev.20261025032350"}):
            code, out, _ = self._run(["--version"])
        self.assertEqual((code, out.strip()), (0, "cad 0.8.0-dev.20261025032350"))

    def test_only_a_command_that_does_work_says_the_notice_and_none_adopts_an_earlier_state_folder(self):
        # `doctor` is a report: it writes nothing, as help does not; an answer in JSON says no notice.
        from unittest import mock

        from cad._state import places

        for argv, expected in ((["doctor"], []), (["export", "a.step", "a.glb"], ["tell"]), (["doctor", "--help"], []),
                               (["export", "-h"], []), (["help", "doctor"], []), (["export", "--help"], []),
                               (["kicad", "help"], []), (["export", "a.step", "a.glb", "--json"], []),
                               (["run", "a.py", "--help"], [])):
            with self.subTest(argv=argv):
                calls = []
                with mock.patch.object(places, "adopt_earlier", side_effect=lambda: calls.append("adopt") or []), \
                        mock.patch.object(cli, "_tell", side_effect=lambda: calls.append("tell")), \
                        mock.patch.object(cli, "_run", return_value=0):
                    self.assertEqual(self._run(argv)[0], 0)
                self.assertEqual(calls, expected)

    def test_help_leaves_the_state_folder_as_it_was(self):
        """Help, at any depth and by any of its three spellings, writes nothing -- no notice, no settings, not the
        hourly check's claim -- and says nothing but the help; an answer in JSON says and writes no notice either.
        A person's run (the last) is told, so the notice is live here and the state folder is where it would land.
        A command that is not help starts the hourly check, which claims its hour in the state folder and reads
        PyPI; its own tests hold it, so it is turned off for the runs after help's."""
        import os
        import tempfile

        from tests.python.support.paths import add_sources

        with tempfile.TemporaryDirectory() as folder:
            state = os.path.join(folder, "state")
            env = {key: value for key, value in os.environ.items()
                   if key not in ("CI", "DO_NOT_TRACK", "CAD_TELEMETRY", "CAD_TELEMETRY_NOTICE")}
            env.update({"PYTHONPATH": str(add_sources()), "CAD_STATE_DIR": state,
                        "CAD_CACHE_DIR": os.path.join(folder, "cache"), "CAD_RUNTIME_DIR": os.path.join(folder, "e"),
                        "CAD_LAUNCHER_DIR": os.path.join(folder, "bin"),
                        # A release's run: a checkout not told the version it runs as is a development build,
                        # which tells no one.
                        "CAD_INSTALLATION_VERSION": __import__("cad").__version__})

            def run(*argv):
                return subprocess.run([sys.executable, "-m", "cad._cli", *argv], cwd=folder, env=env,
                                      capture_output=True, text=True, encoding="utf-8", timeout=120)

            def held(*argv):
                done = run(*argv)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertFalse(os.path.exists(state), os.listdir(state) if os.path.exists(state) else None)

            for argv in (["doctor", "--help"], ["help", "doctor"], ["inspect", "-h"], ["export", "--help"],
                         ["help", "export"]):
                with self.subTest(argv=argv):
                    held(*argv)
            env["CAD_UPDATE_CHECK"] = "0"
            with self.subTest(argv=["status", "--json"]):
                held("status", "--json")
            done = run("cache", "dir")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("cad now sends usage stats", done.stderr)
            self.assertTrue(os.path.isfile(os.path.join(state, "settings.json")))

    def test_status_names_the_viewer_s_installation_and_each_worker(self):
        from cad._cli.engine_verbs import status_text

        text = status_text({"pid": 7, "up": 5, "installation": "0.8.0-dev.20261025032350"},
                           [{"script": "/w/tube.py", "pid": 8, "state": "idle", "rssMb": 512, "idle": 3, "watched": True}], 4)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("viewer  (no page served yet)  pid 7  cad 0.8.0-dev.20261025032350  up "),
                        text)
        self.assertEqual(lines[1], "workers   1 of 4")
        self.assertRegex(lines[2], r"^  /w/tube\.py +8 +idle .*watched$")
        self.assertTrue(status_text(None, [], 4).startswith("viewer    not running"))

    def test_status_says_how_long_a_build_has_run_never_idle_and_the_memory_read_from_outside(self):
        import os

        from cad._cli.engine_verbs import _measured, status_text

        from cad._engine.workers import own

        # Each row names its process as its record does: its id and when it started.
        building = {"script": "/w/arm.py", **own(), "state": "building", "rssMb": None, "idle": 75,
                    "busy": 75, "progress": None, "watched": False}
        reading = {"path": "/w/arm.xbf", **own(), "state": "reading", "rssMb": None, "idle": 3}
        _measured([building], [reading])
        self.assertIsInstance(building["rssMb"], int, "read from outside, where the state says none")
        lines = status_text(None, [building], 4, [reading], 4).splitlines()
        self.assertRegex(lines[2], r"^  /w/arm\.py +\d+ +building +\d+\.\d GB +for 1m$")
        self.assertRegex(lines[4], r"^  /w/arm\.xbf +\d+ +reading +\d+\.\d GB +for 3s$")

    def test_unknown_command_exits_two_and_names_it_on_stderr(self):
        # Named, with where the commands are listed: never the whole usage.
        code, out, err = self._run(["nope"])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "cad: unknown command 'nope'; 'cad --help' lists the commands\n")
        # At most one suggestion, never run; under --json the same failure as the contract's one document.
        code, out, err = self._run(["expotr", "--json"])
        self.assertEqual((code, err), (2, ""))
        self.assertEqual(json.loads(out), {"ok": False, "reason": "usage", "error": "unknown command 'expotr' (did you "
                                           "mean 'export'?); 'cad --help' lists the commands"})

    def test_a_spelling_the_command_had_runs_nothing_and_names_the_one_it_has_now(self):
        # Old command lines are answered, never run: one line naming the new spelling, exit 2 (usage), and under
        # --json that line as the contract's one document, nothing on stderr.
        from unittest import mock

        cases = {
            ("xbf", "export", "a.xbf", "a.step"): "'cad xbf export' is 'cad export SRC DST' now; 'cad export --help' says its options",
            ("model", "inspect", "a.xbf"): "'cad model inspect' is 'cad inspect FILE' now; 'cad inspect --help' says its options",
            ("step", "snapshot", "a.step", "a.png"): "'cad step snapshot' is 'cad snapshot FILE OUT.png' now; 'cad snapshot --help' says its options",
            ("stl", "dfm", "a.stl"): "'cad stl dfm' is 'cad dfm FILE' now; 'cad dfm --help' says its options",
            ("xbf", "interference", "a.xbf"): "'cad xbf interference' is 'cad inspect FILE --interference' now; 'cad inspect --help' says its options",
            ("step", "ranges", "a.step"): "'cad step ranges' is 'cad inspect FILE --ranges' now; 'cad inspect --help' says its options",
            ("step", "solve", "a.step"): "'cad step solve' is 'cad fea FILE' now; 'cad fea --help' says its options",
            ("urdf", "validate", "r.urdf"): "'cad urdf validate' is 'cad inspect FILE' now; 'cad inspect --help' says its options",
            ("srdf", "validate", "r.srdf"): "'cad srdf validate' is 'cad inspect FILE' now; 'cad inspect --help' says its options",
            ("kicad_pcb", "drc", "b.kicad_pcb"): "'cad kicad_pcb drc' is 'cad kicad drc BOARD' now; 'cad kicad drc --help' says its options",
            ("kicad_sch", "erc", "s.kicad_sch"): "'cad kicad_sch erc' is 'cad kicad erc SCHEMATIC' now; 'cad kicad erc --help' says its options",
            ("kicad_pcb", "export", "b.kicad_pcb", "--to", "step", "-o", "out"): "'cad kicad_pcb export' is 'cad export FILE DST --as KIND' now; 'cad export --help' says its options",
            ("step",): "'cad step' is no command now: a verb takes the file, its type by its suffix (cad export, cad inspect, cad snapshot, cad dfm, cad fea); 'cad --help' lists them",
        }
        for argv, line in cases.items():
            with self.subTest(argv=argv), mock.patch.object(cli, "_run", side_effect=AssertionError("ran")):
                self.assertEqual(self._run(list(argv)), (2, "", f"cad: {line}\n"))
                code, out, err = self._run([*argv, "--json"])
                self.assertEqual((code, err), (2, ""))
                self.assertEqual(json.loads(out), {"ok": False, "reason": "usage", "error": line})
        # The orcaslicer integration's operations it has no more answer with what to do instead, and run nothing.
        for operation in ("presets", "complete"):
            with self.subTest(operation=operation):
                code, _out, err = self._run(["orcaslicer", operation, "machine"])
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith(f"cad: 'cad orcaslicer {operation}' is no command now: OrcaSlicer's own "
                                               "command line"), err)
        # Bare `cad server`, which ran the server in its own process, runs nothing: the server's command asks the same
        # table, and starts, stops and rotates nothing.
        from cad._engine import client

        with mock.patch.object(client, "make_way", side_effect=AssertionError("ran")), \
                mock.patch.object(client, "start", side_effect=AssertionError("ran")):
            for argv in (["server"], ["server", "--port", "4000"]):
                with self.subTest(argv=argv):
                    self.assertEqual(self._run(argv), (2, "", "cad server: 'cad server' is gone: the viewer is 'cad viewer', "
                                                              "what runs 'cad status', and 'cad stop' stops it\n"))

    def test_a_spelling_the_command_had_says_to_bring_the_plugin_up_where_it_is_up_to_date_for_an_older_cad(self):
        # The plugin's record (``plugin_catch_up``) names the release it is up to date for: an older one than this cad
        # adds what brings it up to date to the same line; this cad's, or no record, adds nothing.
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock

        from cad._update import plugin_catch_up

        line = "'cad xbf export' is 'cad export SRC DST' now; 'cad export --help' says its options"
        with tempfile.TemporaryDirectory() as state, mock.patch.dict(os.environ, {"CAD_STATE_DIR": state}), \
                mock.patch.object(plugin_catch_up, "_version", return_value="0.12.0"), \
                mock.patch.object(cli, "_run", side_effect=AssertionError("ran")):
            record = Path(state) / plugin_catch_up.RECORD
            for kept, said in ((None, line), ("0.12.0", line),
                               ("0.11.22", f"{line}; cad 0.12.0 is newer than the one the plugin is up to date for: "
                                           "run `cad plugin install`")):
                with self.subTest(kept=kept):
                    if kept is not None:
                        record.write_text(json.dumps({"for": kept}), encoding="utf-8")
                    self.assertEqual(self._run(["xbf", "export", "a.xbf", "a.step"]), (2, "", f"cad: {said}\n"))
                    code, out, err = self._run(["xbf", "export", "a.xbf", "a.step", "--json"])
                    self.assertEqual((code, err, json.loads(out)["error"]), (2, "", said))

    def test_subcommand_argv_is_forwarded_untouched(self):
        """The dispatcher must not consume or reorder a subcommand's own flags."""
        seen = {}

        class FakeModule:
            @staticmethod
            def main(argv):
                seen["argv"] = argv
                return 7

        original = cli.importlib.import_module
        cli.importlib.import_module = lambda name: FakeModule
        self.addCleanup(setattr, cli.importlib, "import_module", original)
        code, _, _ = self._run(["doctor", "--port", "3245", "--", "-x"])
        self.assertEqual(code, 7)
        self.assertEqual(seen["argv"], ["--port", "3245", "--", "-x"])


class LazyImports(unittest.TestCase):
    """Help and error paths must stay cheap.

    Run in a subprocess: the CAD stack is almost certainly already imported in this test
    process, so an in-process check would pass no matter what the dispatcher does.
    """

    def _heavy_after(self, argv):
        code = (
            "import sys;"
            "from cad import _cli as cli;"
            f"cli.main({argv!r});"
            # A sentinel prefix, because the usage text itself lands on stdout too.
            f"print('HEAVY:' + ','.join(m for m in {HEAVY!r} if m in sys.modules))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        marked = [ln for ln in proc.stdout.splitlines() if ln.startswith("HEAVY:")]
        self.assertEqual(len(marked), 1, proc.stdout)
        return marked[0][len("HEAVY:"):]

    def test_help_does_not_import_the_cad_stack(self):
        self.assertEqual(self._heavy_after(["--help"]), "")

    def test_unknown_command_does_not_import_the_cad_stack(self):
        self.assertEqual(self._heavy_after(["nope"]), "")


if __name__ == "__main__":
    unittest.main()
