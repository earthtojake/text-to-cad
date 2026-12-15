"""cad's own update (``cad/_update/auto.py``, its helper ``auto_update_helper.py``, ``cad update auto``,
``cad plugin``, and the starts that meet a newer server): on by default, for a global install alone; ``on`` only for
one; no update without the feed or to an older release; the idle rule; the helper's command lines on POSIX and Windows,
and what it runs, in order, never a ``cad plugin`` command; the server's rule for that command (``plugin_catch_up``): once
where cad is newer than the release the plugin is up to date for, however cad got there, bounded; each ended attempt
counted once (``auto_update.report``); a start that joins a newer server; a start that failed still updating. No test
reaches the real feed or PyPI, or runs uv, and every one runs on a computer of its own (``Case``: a temporary home, a
PATH of its own stand-ins), so none is a mock away from the agent apps of the computer it runs on."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import cad
from cad._engine import client
from cad._internal import atomic_replace
from cad._engine.previous import version
from cad._update import newest as updates
from cad._update import auto as auto_update, updater as helper, check as update_check
from cad._state import file_lock
from cad._cli import auto_update as command, plugin as plugin_command
from tests.python.support.agent_apps import a_home_of_its_own

RECEIPT = '[tool]\nrequirements = [{ name = "cad" }]\nentrypoints = [{ name = "cad" }]\n'

# A process the switch spares, run by its own command up to the moment the worker runs uv, where it prints the compiled
# modules it has loaded from the environment's site-packages (``WorkerTest``): ``update``, ``cad update`` waiting on the
# worker; ``start``, a ``cad server start`` standing by while the update switches away from its release; ``check``,
# the hourly check beginning it. Only what reaches a server, the record or uv is stood in for.
SPARED = """import importlib.machinery, json, os, site, sys, sysconfig, types
from unittest import mock

# Only the packages folders: on Windows `getsitepackages` names `sys.prefix` too, whose `DLLs` holds the standard
# library's own compiled modules.
packages = tuple(os.path.normcase(os.path.realpath(folder)) + os.sep for folder in {
    *site.getsitepackages(), sysconfig.get_paths()["purelib"], sysconfig.get_paths()["platlib"]}
    if os.path.basename(os.path.normpath(folder)).lower() in ("site-packages", "dist-packages"))
seen = []


def compiled():
    seen.append(sorted(name for name, module in list(sys.modules.items())
                       if (getattr(module, "__file__", None) or "").endswith(tuple(importlib.machinery.EXTENSION_SUFFIXES))
                       and os.path.normcase(os.path.realpath(module.__file__)).startswith(packages)))


from cad._update import auto as auto_update
from cad._engine import client

which = sys.argv[1]
if which == "check":
    from cad._update import newest as updates
    from cad._update import check as update_check

    def trigger(*_arguments, **_options):
        compiled()
        return {"release": "9.9.9"}

    with mock.patch.object(updates, "feed"), mock.patch.object(auto_update, "due", return_value=object()), \
            mock.patch.object(auto_update, "trigger", trigger):
        code = update_check.main()
else:
    import cad._cli as cli
    from cad._cli import update

    def look(*_arguments):
        compiled()
        return None, {"at": 1.0, "outcome": "installed", "release": "9.9.9"}, None, False

    def leaving(*_arguments):
        compiled()
        return True

    patches = ([mock.patch.object(auto_update, "global_install", return_value=object()),
                mock.patch.object(client, "request", return_value={"ok": True, "updating": "9.9.9", "from": "0.1.0",
                                                                   "since": 0.0}),
                mock.patch.object(update, "look", look)] if which == "update" else
               [mock.patch.object(client, "make_way", return_value=None),
                mock.patch.object(client, "_spawn", return_value=types.SimpleNamespace(poll=lambda: 0, pid=1)),
                mock.patch.object(client, "_connect", lambda *_a, **_k: types.SimpleNamespace(
                    release="9.9.9", close=lambda: None) if seen else None),
                mock.patch.object(auto_update, "leaving", leaving)])
    for patch in patches:
        patch.start()
    try:
        code = cli.main(["update"] if which == "update" else ["server", "start"])
    except SystemExit as leaving_:
        code = leaving_.code
if code != 0 or not seen:
    sys.exit(f"{which}: exit {code}, the moment never reached")
print(json.dumps(seen[0]))
"""


BUILD = auto_update.build  # the real one: ``Case`` stands it in (``built``)


def built(uv, timeout=None):
    """``auto_update.build`` stood in: the newest release uv finds is the one the attempt underway is for (its
    record's ``release``, which PyPI named), or 0.2.0 where it names none (``latest``)."""
    named = (auto_update.last() or {}).get("release")
    named = "0.2.0" if named in (None, auto_update.LATEST) else named
    return named, 0, f"cad {named}\n"


class Phases(list):
    """The phases an attempt's record was given (``Beat.mark``'s stand-in), its other fields left out."""

    def append(self, phase=None, **_more) -> None:
        super().append(phase)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(__import__("shutil").rmtree, self.tmp, ignore_errors=True)
        self.state = self.tmp / "state"
        self.home = self.tmp / "home"
        self.tool = self.tmp / "tools" / "cad"  # a uv tool's environment
        self.tool.mkdir(parents=True)
        (self.tool / "uv-receipt.toml").write_text(RECEIPT, encoding="utf-8")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.uv = self.bin / ("uv.exe" if os.name == "nt" else "uv")
        self.uv.write_text("", encoding="utf-8")
        self.uv.chmod(0o755)
        # An engine folder of its own, where no server runs: the switches written here (``SwitchesTest``), never by
        # the server the runner started for this file (``ServerSwitchesTest`` starts one of its own).
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(__import__("shutil").rmtree, self.engine, ignore_errors=True)
        # A home of its own, and PATH the stand-ins alone: ``cad plugin`` is run here, and what it would find and
        # change, were a test's mock ever to miss, is this folder's and no agent app's.
        a_home_of_its_own(self, self.home, self.bin)
        for patch in (mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.state),
                                                   "CAD_RUNTIME_DIR": str(self.engine)}),
                      mock.patch.object(sys, "prefix", str(self.tool)),
                      mock.patch.object(cad, "__version__", "0.1.0"),
                      # The uv the update runs is the stand-in on PATH; its build of the worker's environment stood in
                      # (``built``).
                      mock.patch.object(updates, "checking", return_value=True),
                      # No command run here starts the hourly check's process (``UpdateCheckTest`` runs it).
                      mock.patch.object(update_check, "begin", return_value=False),
                      mock.patch.object(auto_update, "build", side_effect=built),
                      # The worker runs in no service's control group, wherever the tests run (``helper.leave``).
                      mock.patch.object(helper, "group", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)

    def feed(self, latest: str | None, lines: dict | None = None):
        """The feed as last read, ``{"latest", "lines"}`` (no ``lines``: a feed with ``latest`` alone)."""
        return mock.patch.object(updates, "feed", return_value=None if latest is None else
                                 {"latest": latest, **({"lines": lines} if lines is not None else {})})

    def cli(self, *argv: str, main=None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = (main or command.main)(list(argv))
            except SystemExit as leaving:
                code = leaving.code
        return code, out.getvalue(), err.getvalue()

    def kept(self) -> dict:
        return json.loads((self.state / "settings.json").read_text(encoding="utf-8"))


class GlobalInstallTest(Case):
    def test_a_global_install_is_one_uv_made_and_names_the_uv_it_builds_with(self) -> None:
        found = auto_update.global_install()
        self.assertEqual(found.prefix, self.tool)
        self.assertEqual(os.path.normcase(found.uv), os.path.normcase(str(self.uv)), "the person's")
        self.assertEqual(found.launcher, auto_update.tool_command(self.tool))
        with mock.patch.object(auto_update, "find_uv", return_value=None):
            self.assertIsNone(auto_update.global_install().uv, "a global install with no uv to build with")
        for receipt in (None, '[tool]\nrequirements = [{ name = "other" }, { name = "cad" }]\n', "not toml ["):
            with self.subTest(receipt=receipt):
                if receipt is None:
                    (self.tool / "uv-receipt.toml").unlink(missing_ok=True)
                else:
                    (self.tool / "uv-receipt.toml").write_text(receipt, encoding="utf-8")
                self.assertIsNone(auto_update.global_install())
        (self.tool / "uv-receipt.toml").write_text('[tool]\nrequirements = ["cad==0.1.0"]\n', encoding="utf-8")
        self.assertEqual(auto_update.uv_tool(), self.tool, "a receipt's requirement as a string")

    def test_a_release_counts_as_installed_only_with_its_metadata_and_its_record(self) -> None:
        """A ``cad-*.dist-info`` an uninstall left with only its licences, or one with no ``RECORD``, is no release
        installed (else the worker says ``current`` without running uv, and a server takes the environment for newer);
        ``whole=False`` counts it by its name alone. The newest whole one is the release held."""
        with tempfile.TemporaryDirectory(prefix="held-") as folder:
            packages = Path(folder)
            for name, files in (("cad-0.1.0.dist-info", ("METADATA", "RECORD")), ("cad-0.3.0.dist-info", ("METADATA",)),
                                ("cad-0.4.0.dist-info", ("RECORD",)), ("cad-0.5.0.dist-info", ("licenses/LICENSE",)),
                                ("cad-0.6.0.dist-info", ())):
                for file in files:
                    (packages / name / file).parent.mkdir(parents=True, exist_ok=True)
                    (packages / name / file).write_text("", encoding="utf-8")
                (packages / name).mkdir(exist_ok=True)
            self.assertEqual(auto_update.holds(packages), "0.1.0")
            self.assertEqual(auto_update.holds(packages, whole=False), "0.6.0")
            for name in ("METADATA", "RECORD"):
                (packages / "cad-0.1.0.dist-info" / name).unlink()
            self.assertIsNone(auto_update.holds(packages), "none whole")

    def test_what_uv_is_asked_for_is_always_the_newest_and_names_no_release(self) -> None:
        """No release is named and none bounded, a new major version included: ``cad@latest`` for the worker's
        environment (uv looks again, where a bare name would take what it built before), ``cad`` for the upgrade."""
        self.assertEqual((auto_update.NEWEST, auto_update.UPGRADE), ("cad@latest", "cad"))
        self.assertEqual(auto_update.from_cache("uv", auto_update.NEWEST, "cad", "--version"),
                         ["uv", "tool", "run", "--isolated", "--managed-python", "--from",
                          "cad@latest", "cad", "--version"])
        for known, version, chosen in (({"latest": "0.2.0"}, "0.1.0", "0.2.0"), ({"latest": "1.3.0"}, "0.1.0", "1.3.0"),
                                       ({"latest": "0.1.0"}, "0.1.0", None), ({"latest": "0.0.9"}, "0.1.0", None),
                                       ({"latest": "2.0.0", "lines": {"1": "1.9.0"}}, "1.4.2", "2.0.0"),
                                       (None, "0.1.0", None), ({"latest": "0.2.0"}, "0.1.0-dev.1", None)):
            with self.subTest(known=known, version=version):
                self.assertEqual(auto_update.choose(known, version), chosen)


class SwitchesTest(Case):
    def test_on_by_default_for_a_global_install_and_off_and_on_kept(self) -> None:
        self.assertEqual(auto_update.switches(), {"on": True}, "nothing kept: on")
        self.assertEqual(self.cli(), (0, "update auto: on\n", ""))
        self.assertEqual(self.cli("off"), (0, "update auto: off\n", ""))
        self.assertEqual(self.kept()["auto_update"], {"on": False})
        self.assertEqual(self.cli("status"), (0, "update auto: off\n", ""))
        self.assertEqual(self.cli("on"), (0, "update auto: on\n", ""))
        self.assertEqual(self.kept()["auto_update"], {"on": True})
        self.assertEqual(self.cli("on", "--installer")[0], 2, "no --installer any more")

    def test_a_cad_that_is_no_global_install_says_so_and_on_is_refused(self) -> None:
        (self.tool / "uv-receipt.toml").unlink()
        self.assertEqual(self.cli(), (0, f"{command.NOT_GLOBAL}\n", ""))
        code, out, err = self.cli("on")
        self.assertEqual((code, out, err), (1, "", f"cad update auto: {command.REFUSED}\n"))
        self.assertFalse((self.state / "settings.json").exists(), "nothing written")


    def test_an_off_kept_by_0_11_stands_until_cad_update_auto_on(self) -> None:
        """0.10.0 to 0.11.11 kept a person's off as ``updates.automatic: false`` in the same settings file: where
        ``auto_update.on`` was never chosen, cad updates nothing and says it is off, and why; ``on`` writes ``true``,
        which wins, and the earlier key stays as it was."""
        from cad._cli import doctor
        from cad._state.settings import update_section

        update_section(auto_update.EARLIER_SECTION, lambda kept: {**kept, auto_update.EARLIER_KEY: False})
        self.assertEqual(auto_update.switches(), {"on": False, "earlier": True})
        self.assertEqual(self.cli(), (0, f"update auto: off{command.EARLIER}\n", ""))
        self.assertIn(f"update auto off{command.EARLIER},", doctor._update()[1])
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertIsNone(auto_update.due(), "nothing updates itself")
        self.assertEqual(self.cli("on"), (0, "update auto: on\n", ""))
        self.assertEqual((self.kept()["auto_update"], self.kept()["updates"]), ({"on": True}, {"automatic": False}))
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertEqual(auto_update.due(), "0.2.0")

    def test_the_earlier_choice_counts_only_where_none_was_made_here_and_unreadable_is_on(self) -> None:
        self.state.mkdir(parents=True)
        settings = self.state / "settings.json"
        for new, old, on in ((None, False, False), (None, True, True), (None, None, True), (True, False, True),
                             (False, None, False), (False, True, False)):
            with self.subTest(new=new, old=old):
                settings.write_text(json.dumps({**({"auto_update": {"on": new}} if new is not None else {}),
                                                **({"updates": {"automatic": old}} if old is not None else {})}),
                                    encoding="utf-8")
                self.assertEqual(auto_update.switches()["on"], on)
        for broken in ("not json", '{"updates": "off"}', "[]"):
            with self.subTest(broken=broken):
                settings.write_text(broken, encoding="utf-8")
                self.assertEqual(auto_update.switches(), {"on": True})
        settings.unlink()
        settings.mkdir()  # there, and cannot be read
        self.assertEqual(auto_update.switches(), {"on": True})


class PluginSwitchTest(Case):
    def test_off_by_default_and_kept(self) -> None:
        self.assertFalse(auto_update.plugin_switch())
        run = lambda *argv: self.cli("update", "auto", *argv, main=plugin_command.main)  # noqa: E731
        self.assertEqual(run(), (0, "plugin update auto: off\n", ""))
        self.assertEqual(run("on"), (0, "plugin update auto: on\n", ""))
        self.assertEqual(self.kept()["plugin"], {"auto_update": True})
        self.assertEqual(run("status"), (0, "plugin update auto: on\n", ""))
        self.assertEqual(run("off"), (0, "plugin update auto: off\n", ""))
        self.assertEqual(self.kept()["plugin"], {"auto_update": False})
        self.assertEqual(self.kept().get("auto_update"), None, "cad's own switch untouched")

    def test_bare_cad_plugin_prints_its_help_and_refresh_does_nothing(self) -> None:
        code, out, err = self.cli(main=plugin_command.main)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("usage: cad plugin", out)
        self.assertEqual(self.cli("--refresh", main=plugin_command.main), (0, "", ""), "what 0.11.10's updater runs")
        from cad._cli import main as cad

        self.assertEqual(self.cli("plugin", "--refresh", main=cad), (0, "", ""))

    def test_a_run_of_the_command_here_would_see_a_computer_of_its_own(self) -> None:
        """What ``cad plugin install`` and ``cad plugin update`` take this computer to be (``computer.Here``), in a
        test of this file: a home in the test's folder, no command but the test's stand-ins, no app's folder named
        elsewhere. A run no mock stood in for finds no agent app, and changes nothing outside that folder."""
        from cad._plugin import apps, computer
        from tests.python.support.agent_apps import ELSEWHERE

        here = computer.Here()
        self.assertEqual((here.home, here.path_only), (self.home, True))
        places = [Path(folder) for folder in here.search_path().split(os.pathsep)]
        places += [here.config_home(), apps.claude_dir(here), apps.hermes_home(here), *here.state_dirs()]
        self.assertEqual([place for place in places if self.tmp not in place.parents], [])
        self.assertEqual([name for name in ELSEWHERE if name in os.environ], [])

    def test_a_run_a_server_began_has_a_deadline_and_a_hard_stop_and_a_person_s_neither(self) -> None:
        """``cad plugin install`` where this release's server began it (``CAD_PLUGIN_SERVER_RUN``) has
        ``RUN_SECONDS``, a hard stop armed for them before the run begins and let go as the command ends
        (``plugin_catch_up.HardStop``), and keeps how it ended in the server's record; typed by a person, or under the
        name an earlier release gives its server's run (``CAD_INSTALL_ATTEMPT``), it runs as long as it runs. What it runs, the
        deadline's effect and the stop's are ``tests/python/packages/cad/plugin/test_command.py``'s."""
        from cad._update import plugin_catch_up
        from cad._plugin import run

        self.assertIsNone(plugin_catch_up.deadline(), "a person's own run")
        with mock.patch.dict(os.environ, {plugin_catch_up.ATTEMPT_ENV: "7.0"}):
            self.assertIsNone(plugin_catch_up.deadline(), "an earlier release's server's run")
        plugin_catch_up.noted("0.0.1")
        plugin_catch_up._change(lambda found: {**found, "release": "0.1.0", "at": 7.0, "tries": 1,
                                               "outcome": "underway"})
        stopped = run.Facts(by=run.SERVER, outcome=run.FAILED, code=124, stopped=True)
        steps = mock.Mock()
        steps.install.return_value = stopped
        with mock.patch.dict(os.environ, {plugin_catch_up.SERVER_ENV: "7.0"}), \
                mock.patch.object(run, "install", steps.install), \
                mock.patch.object(plugin_catch_up, "HardStop", steps.HardStop):
            self.assertEqual(plugin_catch_up.deadline(), plugin_catch_up.RUN_SECONDS)
            self.assertEqual(self.cli("install", main=plugin_command.main)[0], 124)
        self.assertEqual([call[0] for call in steps.mock_calls],
                         ["HardStop", "install", "HardStop().over", "HardStop().cancel"])
        self.assertEqual(steps.HardStop.call_args.args, (float(plugin_catch_up.RUN_SECONDS),))
        self.assertEqual({name: value for name, value in steps.install.call_args.kwargs.items() if name != "going"},
                         {"prog": "cad plugin install", "seconds": float(plugin_catch_up.RUN_SECONDS)})
        found = plugin_catch_up.read()
        self.assertEqual((found["for"], found["outcome"], found["code"]), ("0.0.1", "failed", 124))
        # A crash lets the stop go too: no stop outlives its command.
        steps.reset_mock()
        steps.install.side_effect = RuntimeError("a mistake of ours")
        with mock.patch.dict(os.environ, {plugin_catch_up.SERVER_ENV: "7.0"}), \
                mock.patch.object(run, "install", steps.install), \
                mock.patch.object(plugin_catch_up, "HardStop", steps.HardStop), self.assertRaises(RuntimeError):
            plugin_command.main(["install"])
        self.assertEqual([call[0] for call in steps.mock_calls], ["HardStop", "install", "HardStop().cancel"])
        with mock.patch.object(run, "install", return_value=run.Facts(by=run.PERSON)) as ran, \
                mock.patch.object(plugin_catch_up, "HardStop") as stop:
            self.assertEqual(self.cli("update", main=plugin_command.main)[0], 0)
            self.assertEqual(self.cli("install", main=plugin_command.main)[0], 0)
            with mock.patch.dict(os.environ, {plugin_catch_up.ATTEMPT_ENV: "7.0"}):
                self.assertEqual(self.cli("install", main=plugin_command.main)[0], 0)
        self.assertEqual([call.kwargs["seconds"] for call in ran.call_args_list], [None] * 3)
        stop.assert_not_called()
        self.assertEqual(plugin_catch_up.read()["for"], "0.1.0", "ended with exit status 0: this cad's")

    def test_an_attempt_past_its_time_is_stopped_with_everything_it_started(self) -> None:
        """BRIDGE-ONLY. How the server stops an attempt of the hosted install command it began
        (``install_script._stop``): the command and what it started gone."""
        from cad._state.places import detached
        from cad._compat.bridge import install_script

        pids = self.tmp / "pids"
        stand_in = self.tmp / "hangs.py"
        stand_in.write_text("import os, subprocess, sys, time\n"
                            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
                            "with open(sys.argv[1] + '.part', 'w') as out:\n"
                            "    out.write(f'{os.getpid()} {child.pid}')\n"
                            "os.replace(sys.argv[1] + '.part', sys.argv[1])\n"
                            "time.sleep(600)\n", encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(stand_in), str(pids)], stdin=subprocess.DEVNULL, **detached())
        self.addCleanup(_end, process.pid)
        deadline = time.monotonic() + 60
        while not pids.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        own, child = map(int, pids.read_text(encoding="utf-8").split())
        whole = install_script._stop(process)
        self.assertTrue(_gone(own), "the command itself, always")
        if whole:
            self.assertTrue(_gone(child), "and what it started")
        else:  # a Windows session where taskkill is refused (no interactive logon): said, never claimed
            self.addCleanup(_end, child)

    def test_a_refused_or_hung_taskkill_still_ends_the_process_itself_and_says_so(self) -> None:
        """On Windows, in a session with no interactive logon (SSH, a service), ``taskkill /T`` answers "Access denied"
        and ends nothing: ``_stop`` then ends the process itself, within its bound, and says the tree was not
        stopped. taskkill is a stand-in here; the process is real."""
        from cad._compat.bridge import install_script

        refused = subprocess.CompletedProcess(["taskkill"], 1)
        for answer in ({"return_value": refused}, {"side_effect": subprocess.TimeoutExpired("taskkill", 1)},
                       {"side_effect": OSError("no taskkill")}):
            with self.subTest(answer=answer):
                sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
                self.addCleanup(_end, sleeper.pid)
                with mock.patch.object(install_script.subprocess, "run", **answer) as taskkill:
                    self.assertFalse(install_script._stop(sleeper, windows=True, seconds=10.0))
                self.assertEqual(taskkill.call_args.args[0][:4], ["taskkill", "/T", "/F", "/PID"])
                self.assertIsNotNone(sleeper.poll(), "the process itself ended, and waited for")

class ServerSwitchesTest(Case):
    """Where a server runs, ``cad update auto on|off`` and ``cad plugin update auto on|off`` have it keep the switches
    (``{"op": "auto_update"}``, ``{"op": "plugin_auto_update"}``), so a shell whose sandbox may not write the state
    folder (Codex's: ``settings.lock: Operation not permitted``) needs no permission; whether this cad may turn its
    updates on is judged here, for the cad the command runs from."""

    def test_the_server_keeps_the_switches_and_the_global_install_rule_is_this_command_s(self) -> None:
        from tests.python.support import viewer_service

        env = {**os.environ, "PATH": os.environ.get("PATH", ""), "CAD_UPDATE_CHECK": "0",
               "CAD_CACHE_DIR": str(self.tmp / "cache")}
        viewer_service.start(env, self.addCleanup)
        refused = PermissionError(1, "Operation not permitted", "settings.lock")
        with mock.patch.object(auto_update, "change", side_effect=refused), \
                mock.patch.object(auto_update, "change_plugin", side_effect=refused):
            self.assertEqual(self.cli("off"), (0, "update auto: off\n", ""))
            self.assertEqual(auto_update.switches(), {"on": False}, "kept by the server, in the state folder")
            self.assertEqual(self.cli("on"), (0, "update auto: on\n", ""))
            self.assertEqual(self.cli("update", "auto", "on", main=plugin_command.main),
                             (0, "plugin update auto: on\n", ""))
            self.assertTrue(auto_update.plugin_switch())
            (self.tool / "uv-receipt.toml").unlink()  # this command's cad is no global install: refused before the server
            code, out, err = self.cli("on")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("not a global install", err)
        self.assertTrue(auto_update.switches()["on"])

    def test_with_no_server_or_one_that_does_not_know_how_the_command_writes_them_itself(self) -> None:
        with mock.patch.object(client, "request", return_value={"failed": "unknown request 'auto_update'"}) as asked:
            self.assertEqual(self.cli("off"), (0, "update auto: off\n", ""))
        self.assertEqual(asked.call_args.args[0], {"op": "auto_update", "on": False})
        self.assertEqual(asked.call_args.kwargs["start"], False, "a switch never starts a server")
        self.assertIs(self.kept()["auto_update"]["on"], False)
        with mock.patch.object(client, "request", return_value={"failed": "unknown request 'plugin_auto_update'"}):
            self.assertEqual(self.cli("update", "auto", "on", main=plugin_command.main),
                             (0, "plugin update auto: on\n", ""))
        with mock.patch.object(client, "request", return_value={"ok": True, "switches": {"on": True,
                                                                                          "installer": False}}):
            self.assertEqual(self.cli("on"), (0, "update auto: on\n", ""), "a server of 0.11.x keeps it too")
        with mock.patch.object(client, "request", return_value={"failed": "could not save it: disk full"}):
            code, _out, err = self.cli("on")
        self.assertEqual(code, 1)
        self.assertIn("could not save the choice: could not save it: disk full", err)
        self.assertFalse(auto_update.switches()["on"], "the server's failure is said, never written over here")

    def test_the_server_refuses_what_is_no_switch(self) -> None:
        from cad._viewer.service import switch_auto_update, switch_plugin

        self.assertIn("failed", switch_auto_update({"op": "auto_update", "on": "yes"}))
        self.assertIn("failed", switch_plugin({"op": "plugin_auto_update"}))
        self.assertEqual(switch_auto_update({"op": "auto_update", "on": False, "installer": True, "ran_for": "0.1.0"}),
                         {"ok": True, "switches": {"on": False}}, "what an earlier command sends besides is not read")
        self.assertEqual(self.kept()["auto_update"], {"on": False})


class FindUvTest(Case):
    """The one uv cad runs everywhere (``base.find_uv``): where uv's installer puts it first, then PATH, then the uv
    that started cad and where other installers put it."""

    def find(self, environ, windows=False, beside=()):
        from cad._envs import base

        return base.find_uv(environ, windows=windows, beside=beside)

    def test_the_installers_folders_first_then_path(self) -> None:
        # On Windows ``shutil.which`` names the file with PATHEXT's case (``uv.EXE``): the same file.
        self.assertEqual(os.path.normcase(auto_update.find_uv() or ""), os.path.normcase(self.uv), "the one on PATH")
        home = self.tmp / "home"
        for folder, environ in ((home / ".local" / "bin", {}),
                                (self.tmp / "xdg", {"XDG_BIN_HOME": str(self.tmp / "xdg")}),
                                (self.tmp / "data" / "bin", {"XDG_DATA_HOME": str(self.tmp / "data" / "share")}),
                                (self.tmp / "own", {"UV_INSTALL_DIR": str(self.tmp / "own")}),
                                (self.tmp / "own" / "bin", {"UV_INSTALL_DIR": str(self.tmp / "own")})):
            with self.subTest(folder=folder):
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "uv").write_text("", encoding="utf-8")
                found = self.find({"PATH": str(self.bin), "HOME": str(home), **environ})
                self.assertEqual(found, str(folder / "uv"), "before the one on PATH")
                (folder / "uv").unlink()
        self.assertEqual(os.path.normcase(self.find({"PATH": str(self.bin), "HOME": str(home)})),
                         os.path.normcase(str(self.uv)), "else the one on PATH (Windows spells its suffix as PATHEXT does)")

    def test_none_found_is_one_line_that_names_the_fix(self) -> None:
        from cad._envs import base

        with self.assertRaises(base.Refused) as refused:
            self.find({"PATH": "", "HOME": str(self.tmp / "nowhere")})
        self.assertEqual(refused.exception.cause, "uv")
        self.assertIn("install uv", str(refused.exception))
        self.assertIn(auto_update.UV_INSTALL, str(refused.exception), "uv's own install command")
        self.assertIn("install command", str(refused.exception))
        self.assertNotIn("\n", str(refused.exception))
        with mock.patch.object(base, "find_uv", side_effect=base.Refused("none", "uv")):
            self.assertIsNone(auto_update.find_uv())
            self.assertIsNone(auto_update.global_install().uv)
            self.assertEqual(auto_update.blocked(auto_update.global_install()), "no_installer")

    def test_on_windows_it_is_uv_exe_in_the_profile_s_folders(self) -> None:
        profile = self.tmp / "profile"
        (profile / ".local" / "bin").mkdir(parents=True)
        (profile / ".local" / "bin" / "uv.exe").write_text("", encoding="utf-8")
        self.assertEqual(self.find({"PATH": "", "USERPROFILE": str(profile), "HOME": "/nowhere"}, windows=True),
                         str(profile / ".local" / "bin" / "uv.exe"))

    def test_where_neither_has_one_the_uv_that_started_cad_then_other_installers_folders(self) -> None:
        """A server an app started with a short PATH, or a uv another installer put: the uv that started this process
        (``UV``, as uvx sets it), one beside this Python (``pip install uv``), Cargo's; each only after PATH's."""
        home, scripts = self.tmp / "home", self.tmp / "scripts"
        for found, environ in ((self.tmp / "started" / "uv", {"UV": str(self.tmp / "started" / "uv")}),
                               (scripts / "uv", {}),
                               (home / ".cargo" / "bin" / "uv", {}),
                               (self.tmp / "cargo" / "bin" / "uv", {"CARGO_HOME": str(self.tmp / "cargo")})):
            with self.subTest(found=found):
                found.parent.mkdir(parents=True, exist_ok=True)
                found.write_text("", encoding="utf-8")
                environ = {"HOME": str(home), **environ}
                self.assertEqual(self.find({**environ, "PATH": ""}, beside=(str(scripts),)), str(found))
                after = self.find({**environ, "PATH": str(self.bin)}, beside=(str(scripts),))
                self.assertEqual(os.path.normcase(after), os.path.normcase(str(self.uv)), "after the one on PATH")
                found.unlink()

    def test_beside_is_this_python_s_scripts_folder_then_homebrew_s_off_windows(self) -> None:
        from cad._envs import base

        scripts, brew = self.tmp / "scripts", self.tmp / "brew"
        scripts.mkdir()
        brew.mkdir()
        environ = {"PATH": "", "HOME": str(self.tmp / "nowhere"), "USERPROFILE": str(self.tmp / "nowhere")}
        with mock.patch.object(base.sysconfig, "get_path", return_value=str(scripts)), \
                mock.patch.object(base, "HOMEBREW", (str(brew),)):
            (brew / "uv").write_text("", encoding="utf-8")
            self.assertEqual(base.find_uv(environ, windows=False), str(brew / "uv"), "Homebrew's")
            (scripts / "uv").write_text("", encoding="utf-8")
            self.assertEqual(base.find_uv(environ, windows=False), str(scripts / "uv"), "this Python's before it")
            (brew / "uv.exe").write_text("", encoding="utf-8")
            with self.assertRaises(base.Refused):
                base.find_uv(environ, windows=True)  # no Homebrew on Windows
            (scripts / "uv.exe").write_text("", encoding="utf-8")
            self.assertEqual(base.find_uv(environ, windows=True), str(scripts / "uv.exe"))

    def test_on_windows_winget_s_links_scoop_s_shims_and_cargo_s_and_never_a_batch_file_named_by_uv(self) -> None:
        from cad._envs import base

        profile = self.tmp / "profile"
        environ = {"PATH": "", "USERPROFILE": str(profile), "HOME": "/nowhere"}
        for found, more in ((profile / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "uv.exe", {}),
                            (self.tmp / "local" / "Microsoft" / "WinGet" / "Links" / "uv.exe",
                             {"LOCALAPPDATA": str(self.tmp / "local")}),
                            (profile / "scoop" / "shims" / "uv.exe", {}),
                            (self.tmp / "scoop" / "shims" / "uv.exe", {"SCOOP": str(self.tmp / "scoop")}),
                            (profile / ".cargo" / "bin" / "uv.exe", {})):
            with self.subTest(found=found):
                found.parent.mkdir(parents=True, exist_ok=True)
                found.write_text("", encoding="utf-8")
                self.assertEqual(self.find({**environ, **more}, windows=True), str(found))
                found.unlink()
        (self.tmp / "uv.cmd").write_text("", encoding="utf-8")
        with self.assertRaises(base.Refused):
            self.find({**environ, "UV": str(self.tmp / "uv.cmd")}, windows=True)

    def test_on_windows_a_batch_file_is_never_run_and_a_real_exe_on_path_is(self) -> None:
        """Windows runs a ``.cmd`` or ``.bat`` through cmd.exe, which reads the ``<`` and ``>`` of ``cad>=X,<N`` as
        redirections: where uv is on PATH only as one, it is not found; a real ``.exe`` of the same name is."""
        from cad._envs import base

        folder = self.tmp / "shims"
        folder.mkdir()
        exes: dict[str, str] = {}

        def which(name, path=None):  # Windows' own: PATHEXT's order, so a batch file where no .exe is there
            if name.endswith(".exe"):
                return exes.get(name)
            return {"uv": str(folder / "uv.cmd")}.get(name)

        environ = {"PATH": str(folder), "USERPROFILE": str(self.tmp / "profile"), "HOME": "/nowhere"}
        for name in ("uv.cmd", "uv.exe"):
            (folder / name).write_text("", encoding="utf-8")
        with mock.patch.object(base.shutil, "which", side_effect=which):
            with self.assertRaises(base.Refused):
                self.find(environ, windows=True)
            exes.update({"uv.exe": str(folder / "uv.exe")})
            self.assertEqual(self.find(environ, windows=True), str(folder / "uv.exe"))
            exes["uv.exe"] = str(folder / "uv.cmd")  # whatever names it, a batch file is never one
            with self.assertRaises(base.Refused):
                self.find(environ, windows=True)


PIPX_METADATA = {"main_package": {"package": "cad", "package_or_url": "cad", "package_version": "0.1.0"},
                 "pipx_metadata_version": "0.12"}


class PipxTest(Case):
    """cad installed by ``pipx install cad`` is no global install: cad updates only what ``uv tool install`` made, and
    says of any other how it is updated."""

    def test_a_cad_pipx_installed_does_not_update_itself_and_says_how_it_is_updated(self) -> None:
        from cad._cli import doctor, update as typed

        env = self.tmp / "pipx" / "venvs" / "cad"  # pipx's environment of cad
        env.mkdir(parents=True)
        (env / "pipx_metadata.json").write_text(json.dumps(PIPX_METADATA), encoding="utf-8")
        with mock.patch.object(sys, "prefix", str(env)), self.feed("0.2.0"), \
                mock.patch.object(auto_update.subprocess, "Popen") as popen:
            self.assertIsNone(auto_update.global_install())
            self.assertIsNone(auto_update.button(), "no button")
            self.assertFalse(auto_update.trigger("0.2.0"), "none begins")
            popen.assert_not_called()
            self.assertEqual(doctor._update()[1], "this cad is not a global install, so it never updates itself; "
                                                  "plugin update auto off")
        self.assertIn("`uv tool install cad` (after `pipx uninstall cad`, where pipx installed it)", typed.NOT_A_TOOL)
        with mock.patch.object(auto_update, "_said", return_value=str(self.tmp / "pipx" / "venvs")):
            self.assertIsNone(auto_update.installed_tool("uv"), "found from elsewhere, pipx's is none either")


class DueTest(Case):
    def test_every_condition_and_forward_only(self) -> None:
        with self.feed("0.2.0"):
            self.assertEqual(auto_update.due(), "0.2.0", "on with nothing kept")
        for latest in (None, "0.1.0", "0.0.9", "0.2.0-dev.1", "garbage"):  # no answer, the same, older, no release
            with self.subTest(latest=latest), self.feed(latest):
                self.assertIsNone(auto_update.due())
        with self.feed("0.2.0"):
            with mock.patch.object(updates, "checking", return_value=False):  # CAD_UPDATE_CHECK=0, CI
                self.assertIsNone(auto_update.due())
            with mock.patch.object(auto_update, "find_uv", return_value=None):
                self.assertIsNone(auto_update.due())
            (self.tool / "uv-receipt.toml").write_text(RECEIPT.replace('{ name = "cad" }',
                                                                       '{ name = "cad", specifier = "==0.1.0" }'),
                                                       encoding="utf-8")
            self.assertTrue(auto_update.pinned())
            self.assertEqual(auto_update.blocked(auto_update.global_install()), "pinned")
            self.assertIsNone(auto_update.due(), "a person's own pin: no automatic update")
            self.assertEqual(auto_update.asked(pypi=lambda: {"latest": "0.2.0"}), {"failed": (
                "cad is pinned to its release in uv's tool receipt (a `uv tool install cad==X`), so it does not "
                "update: to have cad update itself again, install it unpinned: `uv tool install --force cad`")})
            for specifier in ('"<1"', '">=0.11.12,<1"'):  # what cad's installers and earlier updates write
                (self.tool / "uv-receipt.toml").write_text(RECEIPT.replace(
                    '{ name = "cad" }', f'{{ name = "cad", specifier = {specifier} }}'), encoding="utf-8")
                self.assertFalse(auto_update.pinned(), specifier)
            (self.tool / "uv-receipt.toml").write_text(RECEIPT, encoding="utf-8")
            with mock.patch.object(sys, "prefix", str(self.tmp)):  # not a global install
                self.assertIsNone(auto_update.due())
            auto_update.change(False)
            self.assertIsNone(auto_update.due())

    def test_the_newest_release_whatever_its_major_and_never_back(self) -> None:
        """PyPI's newest release, a new major version too: due where it is newer, never where it is the same or
        older. What 0.11.12 to 0.11.18 kept of each major's newest (``lines``) is not read."""
        for case, latest, lines, due in (
                ("newer", "0.2.0", None, "0.2.0"), ("a new major version", "1.3.0", None, "1.3.0"),
                ("a new major, whatever an earlier release kept of this one", "1.3.0", {"0": "0.4.0", "1": "1.3.0"},
                 "1.3.0"),
                ("the same", "0.1.0", None, None), ("older", "0.0.9", {"0": "0.5.0"}, None)):
            with self.subTest(case=case), self.feed(latest, lines):
                self.assertEqual(auto_update.due(), due)

    def test_the_worker_is_told_the_release_uv_built_and_no_requirement(self) -> None:
        """What the worker is told names the release uv built, never a requirement or a bound; a cad that is no
        release begins none."""
        with mock.patch.object(auto_update.subprocess, "Popen") as popen:
            self.assertTrue(auto_update.trigger("9.0.0"))
        told = json.loads(popen.call_args.args[0][-1])
        self.assertEqual((told["target"], told["wanted"]), ("9.0.0", "9.0.0"), "a new major version as any release")
        self.assertNotIn("requirement", told)
        self.assertEqual(popen.call_args.args[0][:7], [str(self.uv), "tool", "run", "--isolated", "--managed-python",
                                                       "--from", "cad==9.0.0"],
                         "the worker runs from the very release uv built")
        with mock.patch.object(cad, "__version__", "0.1.0-dev.1"), \
                mock.patch.object(auto_update.subprocess, "Popen") as popen:
            (self.state / auto_update.RECORD).unlink(missing_ok=True)
            self.assertFalse(auto_update.trigger("0.2.0"), "no release to move on from: none begins")
        popen.assert_not_called()

    def test_the_feed_is_read_only_where_asked_and_a_failed_release_waits_its_hour(self) -> None:
        with self.feed("0.2.0") as feed:
            auto_update.due()
            auto_update.due(fetch=True)
        self.assertEqual([call.kwargs for call in feed.call_args_list], [{"fetch": False}, {"fetch": True}])
        record = self.state / auto_update.RECORD
        with self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            self.assertTrue(auto_update.trigger("0.2.0"))
            now = auto_update.last()["at"]
            self.assertEqual((auto_update.last()["tries"], auto_update.due(now=now)), (1, None), "underway")
            self.assertIsNone(auto_update.due(now=now + auto_update.LOST_SECONDS),
                              "its helper silent: lost, and the release waits the hour after its first try")
            self.assertEqual(auto_update.due(now=now + auto_update.HOUR), "0.2.0")
            auto_update._keep(record, {**auto_update.last(), "outcome": "failed"})
            self.assertIsNone(auto_update.due(now=now), "not by the server the failed update started")
            self.assertEqual(auto_update.due(now=now + auto_update.HOUR), "0.2.0", "an hour on")
            self.assertFalse(auto_update.trigger("0.2.0"), "a trigger asks the schedule again in the step that begins")
        with self.feed("0.2.1"):
            self.assertEqual(auto_update.due(now=now), "0.2.1", "a newer release starts afresh")

    def test_an_update_underway_under_any_name_holds_every_automatic_trigger_while_it_is_believed(self) -> None:
        record = self.state / auto_update.RECORD
        now = time.time()
        auto_update._keep(record, {"release": "latest", "wanted": "latest", "from": "0.1.0", "at": now, "tries": 1,
                                   "outcome": "underway", "asked": True})  # a typed `cad update`, of no release named
        with self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen") as popen, \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            self.assertIsNone(auto_update.due(now=now + 60), "underway, of another name")
            self.assertFalse(auto_update.trigger("0.2.0"), "nor begun by a trigger asked anyway")
            popen.assert_not_called()
            self.assertEqual(auto_update.due(now=now + auto_update.RETRY_SECONDS), "0.2.0",
                             "past the hour: a helper that died, no longer believed")


class RecordTest(Case):
    def test_a_tries_that_is_no_integer_counts_the_record_as_one_try_and_never_stops_an_update(self) -> None:
        """A record whose ``tries`` is null, a string, a float or a bool: never a check that raises (which would stop
        every update for good, only a claim replacing the record); the attempt it keeps is one try, and the next claim
        writes 2."""
        for tries in (None, "2", 1.0, True):
            with self.subTest(tries=tries):
                (self.state / auto_update.TRIED).unlink(missing_ok=True)
                auto_update._keep(self.state / auto_update.RECORD, {
                    "release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 5.0, "tries": tries,
                    "outcome": "failed", "ended": 6.0, "reported": True})
                self.assertEqual(auto_update.tries(10_000.0)["tried"]["0.2.0"]["tries"], 1)
                with self.feed("0.2.0", {"0": "0.2.0"}):
                    self.assertEqual(auto_update.due(now=10_000.0), "0.2.0")
                said, kept = auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=True)
                self.assertEqual((said, kept["tries"], auto_update.last()["tries"]), (auto_update.BEGUN, 2, 2))

    def test_tries_that_no_release_wrote_are_read_as_none_and_never_raise(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        for kept in ("garbage", "[]", json.dumps({"tried": [], "recent": {}, "seen": True}),
                     json.dumps({"tried": {"0.2.0": {"tries": "x", "at": "y", "first": None, "cause": 5}, "1": 7},
                                 "recent": ["z", None, 5.0, True]})):
            with self.subTest(kept=kept):
                (self.state / auto_update.TRIED).write_text(kept, encoding="utf-8")
                found = auto_update.tries(10.0)
                self.assertEqual(set(found), {"tried", "recent", "seen"})
                self.assertEqual(found["recent"], [5.0] if "z" in kept else [])
                self.assertIsNone(auto_update.next_try("0.2.0", found, 10.0), "nothing it can read holds one back")
                with self.feed("0.2.0", {"0": "0.2.0"}):
                    self.assertEqual(auto_update.due(now=10.0), "0.2.0")


class UnreadableRecordTest(Case):
    """A record another process is replacing cannot be read for a moment on Windows (``PermissionError``: a sharing
    violation or access denied): that is not the record's being none, which would let a second attempt begin."""

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(atomic_replace, "READ_PAUSES", (0.0, 0.0, 0.0))  # the waits are not what is tested
        patch.start()
        self.addCleanup(patch.stop)
        self.kept = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": time.time(), "tries": 1,
                     "beat": time.time(), "outcome": "underway", "phase": auto_update.WAITING, "asked": False}
        auto_update._keep(self.state / auto_update.RECORD, self.kept)
        self.reads = 0

    def refused(self, times: int | None, error: OSError):
        """``Path.read_text`` of the record failing ``times`` reads (every read: None) with ``error``."""
        real = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == auto_update.RECORD:
                self.reads += 1
                if times is None or self.reads <= times:
                    raise error
            return real(path, *args, **kwargs)

        return mock.patch.object(Path, "read_text", read_text)

    def test_a_record_refused_once_is_read_again_and_found(self) -> None:
        with self.refused(1, PermissionError(5, "Access is denied")):
            self.assertEqual(auto_update.last(), self.kept)
            self.assertEqual(self.reads, 2, "refused once, then read")
        self.reads = 0
        with self.refused(2, PermissionError(32, "The process cannot access the file")):
            self.assertEqual(auto_update.underway()["at"], self.kept["at"])

    def test_a_record_refused_throughout_is_none_to_a_reader_and_unreadable_to_a_strict_one(self) -> None:
        with self.refused(None, PermissionError(5, "Access is denied")):
            self.assertIsNone(auto_update.last())
            self.assertIsNone(auto_update.underway())
            with self.assertRaises(auto_update.Unreadable):
                auto_update.last(strict=True)
            with self.assertRaises(auto_update.Unreadable):
                auto_update.tries(strict=True)

    def test_a_record_refused_throughout_begins_no_second_attempt(self) -> None:
        for automatic in (True, False):
            with self.subTest(automatic=automatic), self.refused(None, PermissionError(5, "Access is denied")), \
                    mock.patch.object(auto_update.subprocess, "Popen") as popen:
                self.assertEqual(auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0",
                                                    automatic=automatic), (auto_update.NOT_YET, {}))
                self.assertIsNone(auto_update.trigger("0.2.0", automatic=automatic))
                popen.assert_not_called()
            self.assertEqual(auto_update.last(), self.kept, "the attempt underway is left as it was")

    def test_a_record_refused_once_joins_the_attempt_underway_and_begins_none(self) -> None:
        with self.refused(1, PermissionError(5, "Access is denied")):
            said, found = auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=False)
        self.assertEqual((said, found["at"]), (auto_update.UNDERWAY, self.kept["at"]))

    def test_no_record_is_none_as_before(self) -> None:
        (self.state / auto_update.RECORD).unlink()
        with self.refused(None, FileNotFoundError(2, "No such file")):
            self.assertIsNone(auto_update.last())
            self.assertIsNone(auto_update.last(strict=True))
            self.assertIsNone(auto_update.underway(strict=True))
            self.assertEqual(self.reads, 3, "each read once: a missing file is not read again")
        said, found = auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=True)
        self.assertEqual((said, found["tries"]), (auto_update.BEGUN, 1))


class ScheduleTest(Case):
    """The automatic update's schedule, on a clock of the test's own (no waiting): each release tried again after
    1, 2, 4, 8, 16, then 24 hours, never given up on; at most ``DAILY`` attempts in a day, of every release; kept by
    release, so two servers of two releases never set each other's count back; a typed update spending no automatic
    try. Each attempt's helper stands in as one that ended at once, failed."""

    START = 1_000_000.0

    def setUp(self) -> None:
        super().setUp()
        self.clock = [self.START]
        self.counted: list[dict] = []
        for patch in (mock.patch.object(auto_update.time, "time", lambda: self.clock[0]),
                      mock.patch.object(auto_update.subprocess, "Popen"),
                      mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True),
                      mock.patch("cad._telemetry.recorder.update", side_effect=lambda **kw: self.counted.append(kw))):
            patch.start()
            self.addCleanup(patch.stop)

    def check(self) -> bool:
        """The hourly check run as its process runs it (``update_check.main``): whether it began an attempt."""
        before = auto_update.last()
        self.assertEqual(update_check.main(), 0)
        found = auto_update.last()
        return found is not None and found != before

    def ended(self) -> None:
        """The attempt just begun, ended by its helper at once: failed, the network down."""
        auto_update._keep(self.state / auto_update.RECORD, {**auto_update.last(), "outcome": "failed",
                                                            "cause": "network", "ended": self.clock[0]})

    def tendings(self, hours: float, servers: tuple[str, ...] = ("0.1.0",), every: float = 600.0) -> list[tuple]:
        """``hours`` of each server tending itself in turn every ``every`` seconds, nothing in flight: ``(the server's
        release, the release its attempt was for, the hour it began since START, the try it was)`` for each begun."""
        begun = []
        until = self.clock[0] + hours * auto_update.HOUR
        while self.clock[0] < until:
            for version in servers:
                with mock.patch.object(cad, "__version__", version):
                    if self.check():
                        found = auto_update.last()
                        begun.append((version, found["wanted"], (found["at"] - self.START) / auto_update.HOUR,
                                      found["tries"]))
                        self.ended()
            self.clock[0] += every
        return begun

    def test_a_release_that_keeps_failing_waits_twice_as_long_each_time_up_to_a_day_and_is_never_given_up_on(self):
        with self.feed("0.2.0", {"0": "0.2.0"}):
            begun = self.tendings(100)
        # 1, 2, 4 and 8 hours after the tries before; the fifth waits for the day's first to be a day old (4 a day),
        # then 16 hours, then a day each.
        self.assertEqual([(hour, tries) for _v, _w, hour, tries in begun],
                         [(0, 1), (1, 2), (3, 3), (7, 4), (24, 5), (40, 6), (64, 7), (88, 8)])
        entry = auto_update.tries()["tried"]["0.2.0"]
        self.assertEqual((entry["tries"], entry["first"], entry["cause"]), (8, self.START, "network"))
        self.assertEqual(len(self.counted), 7, "each attempt before counted once, as the next began")
        with self.feed("0.2.1", {"0": "0.2.1"}):
            again = self.tendings(1)
        self.assertEqual([(wanted, tries) for _v, wanted, _h, tries in again], [("0.2.1", 1)],
                         "a newer release starts at none of its own")
        self.assertEqual(auto_update.tries()["tried"]["0.2.0"]["tries"], 8, "and leaves the one before as it was")

    def test_the_wait_before_each_try_and_the_day_s_limit(self) -> None:
        book = {"tried": {"0.2.0": {"tries": 3, "at": 100.0}}, "recent": [], "seen": None}
        self.assertEqual(auto_update.next_try("0.2.0", book, 100.0 + 60), 100.0 + 4 * auto_update.HOUR)
        self.assertIsNone(auto_update.next_try("0.2.0", book, 100.0 + 4 * auto_update.HOUR))
        self.assertIsNone(auto_update.next_try("0.2.0", book, 50.0), "a clock set back counts as long ago")
        self.assertIsNone(auto_update.next_try("0.3.0", book, 100.0), "another release: none of its own yet")
        book["tried"]["0.2.0"]["tries"] = 10 ** 9  # no try count makes the wait more than a day, nor slow to work out
        self.assertEqual(auto_update.next_try("0.2.0", book, 100.0), 100.0 + auto_update.DAY)
        book = {"tried": {}, "recent": [10.0, 20.0, 30.0, 40.0], "seen": None}
        self.assertEqual(auto_update.next_try("0.3.0", book, 50.0), 10.0 + auto_update.DAY,
                         "four begun in the day: the next once the first of them is a day old")

    def test_two_servers_of_two_releases_taking_turns_never_set_each_other_s_count_back(self) -> None:
        """Two servers on one state folder, of two releases (one left running in an engine folder no newer client
        reaches), each wanting the newest release, which fails every time: kept in the last attempt alone, each
        attempt of one set the other's count back, and each server began one at every tending, taking turns, with no
        end. Kept by the release wanted: the two share its one schedule, and the day's limit."""
        with self.feed("1.2.0"):
            begun = self.tendings(96, servers=("0.1.0", "1.0.0"))
        self.assertEqual({wanted for _v, wanted, _h, _t in begun}, {"1.2.0"}, "the newest, whatever each one's major")
        tried = [(hour, tries) for _v, _w, hour, tries in begun]
        self.assertEqual([tries for _hour, tries in tried], list(range(1, len(tried) + 1)), "never set back")
        for (before, tries), (after, _next) in zip(tried, tried[1:]):
            self.assertGreaterEqual(after - before, min(2 ** (tries - 1), 24), tried)
        self.assertGreaterEqual(len(tried), 6, "never given up on")
        self.assertEqual(auto_update.tries()["tried"]["1.2.0"]["tries"], len(tried))
        hours = [hour for _v, _w, hour, _t in begun]
        for hour in hours:
            self.assertLessEqual(len([other for other in hours if hour - 24 < other <= hour]), auto_update.DAILY,
                                 "at most four a day between them")

    def test_a_typed_update_spends_no_automatic_try_and_counts_among_the_day_s_attempts(self) -> None:
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertEqual(self.tendings(0.1), [("0.1.0", "0.2.0", 0.0, 1)])
            for typed in range(4):
                self.clock[0] += auto_update.HOUR
                found = auto_update.begin("0.2.0")
                self.assertEqual((found["asked"], found["tries"]), (True, 2), "the try it would be, none spent")
                self.ended()
            self.assertEqual(auto_update.tries()["tried"]["0.2.0"]["tries"], 1)
            self.assertEqual(len(auto_update.tries()["recent"]), 5)
            self.assertEqual(self.tendings(5), [], "five begun in the day: no automatic one")
            self.assertIsNotNone(auto_update.begin("0.2.0"), "a typed one always begins")
            self.ended()
            begun = self.tendings(24)
        second_typed = 600 + 2 * auto_update.HOUR  # the first tending moved the clock on ten minutes
        self.assertEqual(begun[0][2:], ((second_typed + auto_update.DAY) / auto_update.HOUR, 2),
                         "its second try once fewer than four began in the day")


class BeatTest(Case):
    """An attempt is underway while its helper beats (``beat``, every ``BEAT_SECONDS``), however long it runs, and
    lost once it has not for ``LOST_SECONDS``; a record a release before the beat kept is underway for its hour."""

    def test_underway_while_it_beats_and_lost_once_it_has_not_for_twenty_minutes(self) -> None:
        at = 1_000_000.0
        base = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": at, "tries": 1, "outcome": "underway"}
        for record, now, believed in (
                ({**base, "beat": at + 2 * 3600}, at + 2 * 3600 + 60, True),  # two hours in, still beating
                ({**base, "beat": at}, at + auto_update.LOST_SECONDS - 1, True),
                ({**base, "beat": at}, at + auto_update.LOST_SECONDS, False),
                ({**base, "beat": at + 10}, at, False),  # a clock set back counts as long ago
                ({**base, "beat": at + auto_update.LONGEST_SECONDS}, at + auto_update.LONGEST_SECONDS + 1, False),
                ({**base, "beat": "soon"}, at + 60, True),  # no beat it can read: a record of a release before it
                (base, at + auto_update.RETRY_SECONDS - 1, True),
                (base, at + auto_update.RETRY_SECONDS, False)):
            with self.subTest(record=record, now=now - at):
                auto_update._keep(self.state / auto_update.RECORD, record)
                self.assertEqual(auto_update.underway(now) is not None, believed)
                self.assertEqual(auto_update.cause(record, now), None if believed else "lost")
        auto_update._keep(self.state / auto_update.RECORD, {**base, "beat": time.time() - auto_update.LOST_SECONDS})
        self.assertEqual(auto_update.event(auto_update.last())["outcome"], "lost", "counted lost once silent")

    def test_the_helper_beats_while_it_runs_and_never_over_another_attempt_s_record(self) -> None:
        record = self.tmp / "auto-update.json"
        kept = {"release": "0.2.0", "at": 5.0, "beat": 5.0, "outcome": "underway"}
        record.write_text(json.dumps(kept), encoding="utf-8")
        told = {"record": str(record), "at": 5.0}
        beat = helper.Beat(told, every=0.01)
        until = time.monotonic() + 30
        # Read as the helper reads its record (``_record``), while the beat replaces it every hundredth of a second.
        while (helper._record(told) or kept).get("beat") == 5.0 and time.monotonic() < until:
            time.sleep(0.01)
        beat.stop()
        self.assertFalse(beat.thread.is_alive(), "no beat after stop: the outcome is the record's last word")
        found = json.loads(record.read_text(encoding="utf-8"))
        self.assertGreater(found["beat"], 5.0)
        self.assertEqual({**found, "beat": 5.0}, kept, "the beat alone changed")
        beat = helper.Beat(told, every=3600)  # beats by hand alone
        self.addCleanup(beat.stop)
        for other in ({**kept, "at": 6.0}, {**kept, "outcome": "failed"}):  # another attempt's, or this one ended
            record.write_text(json.dumps(other), encoding="utf-8")
            beat.mark()
            self.assertEqual(json.loads(record.read_text(encoding="utf-8")), other, "left as it was")
        record.write_text(json.dumps(kept), encoding="utf-8")
        beat.mark()
        self.assertGreater(json.loads(record.read_text(encoding="utf-8"))["beat"], 5.0)
        record.write_text(json.dumps({**kept, "at": 6.0}), encoding="utf-8")
        with mock.patch.object(helper, "update", return_value={"outcome": "failed", "at": 5.0}):
            helper.main({**told, "log": None})
        self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["at"], 6.0,
                         "an attempt begun since, the first taken for lost: its record is the newer one's")
        record.write_text(json.dumps(kept), encoding="utf-8")
        with mock.patch.object(helper, "update", return_value={"outcome": "failed", "at": 5.0}):
            helper.main({**told, "log": None})
        self.assertEqual(json.loads(record.read_text(encoding="utf-8")), {"outcome": "failed", "at": 5.0})

    def test_a_read_or_a_replace_of_the_record_refused_for_a_moment_is_waited_out_by_the_helper(self) -> None:
        # On Windows a reader that opens the record as another process renames over it is refused (``PermissionError``),
        # and so is that rename while a reader has the record open (``WinError 5``). Here every read and every rename
        # of the record is refused once, then let through, as a reader and a writer meet: the helper reads the record
        # as it is, never as none, and its beat and its outcome land.
        record = self.tmp / "auto-update.json"
        told = {"record": str(record), "at": 5.0}
        kept = {"release": "0.2.0", "at": 5.0, "beat": 5.0, "outcome": "underway"}
        real_open, real_replace = io.open, os.replace
        refused = {"read": 0, "replace": 0}

        def opened(file, mode="r", *args, **kwargs):
            if "r" in mode and isinstance(file, (str, os.PathLike)) and os.fspath(file) == str(record):
                refused["read"] += 1
                if refused["read"] % 2:
                    raise PermissionError(13, "Permission denied", os.fspath(file))
            return real_open(file, mode, *args, **kwargs)

        def replaced(source, target):
            if os.fspath(target) == str(record):
                refused["replace"] += 1
                if refused["replace"] % 2:
                    error = PermissionError(13, "Access is denied", os.fspath(target))
                    error.winerror = atomic_replace.WINDOWS_ACCESS_DENIED
                    raise error
            return real_replace(source, target)

        def read() -> dict:
            with real_open(record, encoding="utf-8") as handle:
                return json.load(handle)

        beat = helper.Beat(told, every=3600)  # beats by hand alone
        self.addCleanup(beat.stop)
        with mock.patch("builtins.open", opened), mock.patch.object(io, "open", opened), \
                mock.patch.object(atomic_replace.os, "replace", replaced), \
                mock.patch.object(helper, "update", return_value={"outcome": "failed", "at": 5.0}):
            record.write_text(json.dumps(kept), encoding="utf-8")
            self.assertEqual(helper._record(told), kept, "refused, then read: never none")
            beat.mark()
            self.assertGreater(read()["beat"], 5.0, "the beat replaced the record, refused once")
            other = {**kept, "at": 6.0}
            record.write_text(json.dumps(other), encoding="utf-8")
            helper.main({**told, "log": None})
            self.assertEqual(read(), other, "another attempt's record, refused at each read, is left as it was")
            record.write_text(json.dumps(kept), encoding="utf-8")
            helper.main({**told, "log": None})
            self.assertEqual(read(), {"outcome": "failed", "at": 5.0}, "this attempt's outcome kept, refused once")
        self.assertGreater(refused["read"], 4)
        self.assertGreater(refused["replace"], 2)

    def test_the_trigger_keeps_the_first_beat_and_a_lost_attempt_is_counted_once_by_the_next(self) -> None:
        counted: list[dict] = []
        with self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True), \
                mock.patch("cad._telemetry.recorder.update", side_effect=lambda **kw: counted.append(kw)):
            self.assertTrue(auto_update.trigger("0.2.0"))
            first = auto_update.last()
            self.assertGreaterEqual(first["beat"], first["at"], "beaten at the claim, and again as uv's build ended")
            auto_update._keep(self.state / auto_update.RECORD, {**first, "beat": first["at"] - auto_update.LOST_SECONDS,
                                                                "at": first["at"] - auto_update.HOUR})
            self.assertTrue(auto_update.begin("0.2.0") is not None)
        self.assertEqual([(kw["outcome"], kw["cause"]) for kw in counted], [("lost", "lost")])

    # A worker that runs, as a process of its own: its beat held back (none in the test's time), as a computer asleep
    # holds it back. It says it has begun, then waits to be ended.
    LIVING = ("import json, sys\n"
              "from cad._update import updater\n"
              "beat = updater.Beat(json.loads(sys.argv[1]), every=3600)\n"
              "print('begun', flush=True)\n"
              "sys.stdin.read()\n")

    def test_an_attempt_whose_worker_runs_is_underway_however_long_a_sleep_held_its_beat_back(self) -> None:
        """A computer asleep holds the worker's beat back: woken, the record's beat is as old as the sleep was long
        until the next, up to a minute later, and the hourly check, due by the wall clock, may run first. The
        attempt's lock, which the worker holds for its life (``alive``), keeps it underway: nothing counted ``lost``,
        no second attempt begun. Once the worker's process has ended, killed, the system lets the lock go: the attempt
        is lost, counted once, and the next begins, the lock's file removed."""
        from tests.python.support.paths import SOURCE_PATH

        counted: list[dict] = []
        record = self.state / auto_update.RECORD

        def check(at: float):  # the hourly check at ``at`` by the wall clock, which begins an update where one is due
            return (self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen"),
                    mock.patch.object(auto_update.time, "time", return_value=at),
                    mock.patch("cad._telemetry.recorder.update", side_effect=lambda **kw: counted.append(kw)))

        feed, popen, clock, sent = check(time.time())
        with feed, popen, clock, sent:
            self.assertTrue(auto_update.trigger("0.2.0"))
        first = auto_update.last()
        worker = subprocess.Popen([sys.executable, "-c", self.LIVING, json.dumps({"record": str(record),
                                                                                  "at": first["at"]})],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.addCleanup(worker.wait, 60)
        self.addCleanup(worker.kill)
        self.addCleanup(worker.stdout.close)
        self.addCleanup(worker.stdin.close)
        self.assertEqual(worker.stdout.readline().strip(), "begun")
        woken = first["beat"] + 2 * auto_update.HOUR  # two hours asleep: the beat as old, the next try due
        feed, popen, clock, sent = check(woken)
        with feed, popen as started, clock, sent:
            self.assertIsNone(auto_update.trigger("0.2.0"), "underway: its worker runs")
            self.assertIsNotNone(auto_update.underway(), "underway to every reader")
            self.assertIsNone(auto_update.cause(auto_update.last()))
            self.assertIsNone(auto_update.event(auto_update.last()), "not counted: it has not ended")
        started.assert_not_called()
        self.assertEqual((auto_update.last(), counted), (first, []), "no second attempt, nothing counted lost")
        self.assertTrue(auto_update.alive(first), "the worker's lock held")
        worker.kill()
        worker.wait(60)
        until = time.monotonic() + 30  # the system lets the lock go as the process ends: on Windows within moments
        while auto_update.alive(first) and time.monotonic() < until:
            time.sleep(0.05)
        feed, popen, clock, sent = check(woken + 60)
        with feed, popen, clock, sent:
            self.assertEqual(auto_update.cause(auto_update.last()), "lost", "its worker ended without a word")
            self.assertIsNotNone(auto_update.trigger("0.2.0"), "the next begins")
        self.assertEqual([(kw["outcome"], kw["cause"]) for kw in counted], [("lost", "lost")])
        self.assertNotEqual(auto_update.last()["at"], first["at"])
        self.assertFalse(auto_update.alive_lock(first["at"]).exists(), "the lock its killed worker left removed")

    def test_the_beat_holds_the_attempt_s_lock_for_the_worker_s_life_and_lets_it_go_as_it_stops(self) -> None:
        record = self.tmp / "auto-update.json"
        found = {"release": "0.2.0", "at": 5.0, "beat": 5.0, "outcome": "underway"}
        record.write_text(json.dumps(found), encoding="utf-8")
        told = {"record": str(record), "at": 5.0}
        lock = auto_update.alive_lock(5.0, self.tmp)
        self.assertEqual(lock.name, "auto-update-alive-5000.lock", "named by the attempt's begin in milliseconds")
        self.assertFalse(auto_update.alive(found, self.tmp))
        self.assertFalse(lock.exists(), "a reader that finds no lock makes none")
        beat = helper.Beat(told, every=3600)
        self.addCleanup(beat.stop)
        # Tried from another handle, as another process tries it.
        self.assertTrue(auto_update.alive(found, self.tmp), "held while the worker runs")
        self.assertFalse(auto_update.alive({**found, "at": 6.0}, self.tmp), "another attempt's is not")
        self.assertIsNone(helper.life_lock(told), "one holder at a time: a second goes by its beat alone")
        beat.stop()
        self.assertFalse(auto_update.alive(found, self.tmp), "let go as the beat stops, before the outcome is written")
        self.assertFalse(lock.exists(), "its file removed")
        self.assertIsNone(helper.life_lock({"record": str(record), "at": "soon"}), "no attempt it can name: none")
        seen: list[bool] = []

        def update(told, mark):
            seen.append(auto_update.alive(found, self.tmp))
            return {"outcome": "failed", "at": 5.0}

        with mock.patch.object(helper, "update", side_effect=update):
            helper.main({**told, "log": None})
        self.assertEqual((seen, lock.exists()), ([True], False), "held through the update, and let go at its end")

    def test_an_attempt_s_claim_removes_the_locks_no_process_holds(self) -> None:
        """A worker that was killed leaves its lock's file (its own end removes it): the next attempt's claim removes
        every one no process holds, and leaves one held (a worker taken for lost, silent past its six hours, that runs
        on) and every other file."""
        self.state.mkdir(parents=True, exist_ok=True)
        left, held = (self.state / auto_update.ALIVE.format(at=at) for at in (1000, 2000))
        other = self.state / "auto-update-alive-soon.lock"
        for path in (left, held, other):
            path.write_bytes(b"")
        with file_lock.exclusive(held), self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen"):
            self.assertTrue(auto_update.trigger("0.2.0"))
        self.assertEqual((left.exists(), held.exists(), other.exists()), (False, True, True))
        self.assertFalse(auto_update.alive_lock(auto_update.last()["at"]).exists(),
                         "the trigger's own let go and removed once uv's build ended")


class StaleServerTest(Case):
    """A server older than what its own environment runs, which is the release wanted already (another update, or
    one by hand, switched it after the server started): no attempt, no try spent."""

    def test_no_update_and_no_try_where_the_environment_runs_the_release_wanted_or_newer(self) -> None:
        for held, latest, due in (("0.2.0", "0.2.0", None), ("0.3.0", "0.2.0", None),
                                  ("1.0.2", "1.0.2", None),  # a new major version, there already
                                  ("0.1.5", "0.2.0", "0.2.0"),  # newer, not wanted
                                  ("0.1.0", "0.2.0", "0.2.0"),  # its own
                                  (None, "0.2.0", "0.2.0")):  # none it can read
            with self.subTest(held=held, latest=latest), self.feed(latest), \
                    mock.patch.object(auto_update, "installed", return_value=held):
                self.assertEqual(auto_update.due(), due)
                self.assertEqual(auto_update.stale(latest), due is None)
        self.assertFalse((self.state / auto_update.RECORD).exists(), "nothing begun")
        self.assertFalse((self.state / auto_update.TRIED).exists(), "no try spent")


class OlderRecordTest(Case):
    """Law 14, tier 3, both ways: an older release reads this one's record as it reads its own (``release``, ``at``,
    ``wanted``, ``tries``, ``outcome``: its rule stops trying a release once ``tries`` reaches its limit, and an attempt
    is underway for its hour); this release reads an older one's, which keeps no tries beside it and no beat."""

    def test_an_older_release_s_record_is_counted_once_and_read_by_its_own_rule(self) -> None:
        now = 1_000_000.0
        older = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "tries": 2,
                 "outcome": "failed", "installer": "uv", "asked": False, "cause": "network"}
        auto_update._keep(self.state / auto_update.RECORD, older)
        book = auto_update.tries(now + 60)
        self.assertEqual((book["tried"]["0.2.0"], book["recent"]),
                         ({"tries": 2, "first": now, "at": now, "cause": "network"}, [now]))
        self.assertEqual(auto_update.next_try("0.2.0", book, now + 60), now + 2 * auto_update.HOUR,
                         "its two tries count: the third waits two hours")
        auto_update._keep(self.state / auto_update.RECORD, {**older, "outcome": "underway", "at": now})
        self.assertIsNotNone(auto_update.underway(now + auto_update.RETRY_SECONDS - 1), "no beat: its hour")
        self.assertIsNone(auto_update.underway(now + auto_update.RETRY_SECONDS))
        auto_update._keep(self.state / auto_update.RECORD, {**older, "asked": True, "tries": 3})
        self.assertEqual(auto_update.tries(now + 60)["tried"], {}, "a typed one of its own: no automatic try")

    def test_an_older_release_s_attempt_between_this_one_s_is_counted_and_never_sets_the_count_back(self) -> None:
        """This release keeps its tries apart, which an older release never writes: its attempt in between (its
        record whole, with its own count: the record's ``tries``, one more than this one kept) is counted from the
        record, once, and every other release's count stays."""
        with self.feed("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True), \
                mock.patch("cad._telemetry.recorder.update"):
            self.assertTrue(auto_update.trigger("0.2.0"))
            mine = auto_update.last()
            self.assertLessEqual({"release", "wanted", "from", "at", "tries", "outcome"}, set(mine))
            self.assertEqual((type(mine["at"]), mine["tries"], mine["outcome"]), (float, 1, "underway"))
            book = json.loads((self.state / auto_update.TRIED).read_text(encoding="utf-8"))
            book["tried"]["1.0.0"] = {"tries": 5, "first": 1.0, "at": 2.0}
            auto_update._keep(self.state / auto_update.TRIED, book)
            # The older release's attempt: its record whole, in place of this one's.
            theirs = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": mine["at"] + 7200.0,
                      "tries": mine["tries"] + 1, "outcome": "failed"}
            auto_update._keep(self.state / auto_update.RECORD, theirs)
            for _ in range(2):
                found = auto_update.tries(theirs["at"] + 60)
                self.assertEqual((found["tried"]["0.2.0"]["tries"], found["tried"]["0.2.0"]["first"],
                                  found["tried"]["1.0.0"]["tries"], len(found["recent"])),
                                 (2, mine["at"], 5, 2), "counted once, whoever reads it")


class CauseOfARecordTest(Case):
    def test_a_record_s_cause_is_its_own_and_an_older_record_s_is_read_as_it_was_kept(self) -> None:
        """``cause`` is read where the record keeps one of the words; a record a release before it kept (no
        ``cause``) reads as it did -- its outcome and detail, and ``kept`` where the detail says the release that ran
        stayed --; an attempt still underway past its hour is ``lost``. Older releases read ``outcome`` as ever. Its
        event says the cause (``already`` where the environment held the release already, ``none`` where the record
        names none), and counts an attempt underway past its hour ``lost``."""
        base = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 1000.0, "tries": 1, "ended": 1010.0}
        for record, cause, sent in (
                ({**base, "outcome": "failed", "detail": "uv said no", "cause": "network"}, "network", ("failed", "network")),
                ({**base, "outcome": "failed", "detail": "uv said no"}, None, ("failed", "none")),
                ({**base, "outcome": "failed", "cause": "a word of a later release"}, None, ("failed", "none")),
                ({**base, "outcome": "current", "detail": "cad 0.1.0 is the newest release it may take"}, None,
                 ("current", "none")),
                ({**base, "outcome": "failed", "cause": "kept"}, None, ("failed", "none")),  # a word no longer kept
                ({**base, "outcome": "current", "detail": "cad 0.2.0 is installed"}, None, ("current", "already")),
                ({**base, "outcome": "current", "detail": "uv said"}, None, ("current", "none")),
                ({**base, "outcome": "installed"}, None, ("installed", None)),
                ({**base, "outcome": "underway"}, None, ("lost", "lost")),  # its hour long gone by the clock
                ({**base, "outcome": "underway", "at": 1000.0 - auto_update.RETRY_SECONDS}, "lost", ("lost", "lost")),
                ({**base, "outcome": "underway", "cause": "helper_crash"}, "helper_crash", ("lost", "helper_crash")),
                ({**base, "outcome": "underway", "at": time.time()}, None, None)):  # underway: nothing to count yet
            with self.subTest(record=record):
                auto_update._keep(self.state / auto_update.RECORD, record)
                found = auto_update.last()
                self.assertEqual(found, record, "read whole, a field it does not know included")
                self.assertEqual(auto_update.cause(found, now=1020.0 if record["at"] < 2000 else record["at"]), cause)
                counted = auto_update.event(found)
                self.assertEqual(None if counted is None else (counted["outcome"], counted["cause"]), sent)

    def test_a_silent_attempt_counted_by_the_release_it_was_for_is_installed(self) -> None:
        """A worker that went silent after the release it was for was installed and started (on Windows, ended with
        the agent's job) wrote no outcome; the cad that counts it runs that release, so it arrived: ``installed``, not
        ``lost``. Counted by any other cad -- the one it began from, or where the record names no release -- it stays
        ``lost``."""
        base = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 1000.0, "tries": 1,
                "outcome": "underway"}
        for running, record, sent in (
                ("0.2.0", base, ("installed", None)),
                ("0.2.0", {**base, "cause": "helper_crash"}, ("installed", None)),
                ("0.1.0", base, ("lost", "lost")),
                ("0.3.0", base, ("lost", "lost")),
                ("0.1.0", {**base, "release": "0.1.0"}, ("lost", "lost")),  # it began where it was going
                (auto_update.LATEST, {**base, "release": auto_update.LATEST}, ("lost", "lost")),
                ("0.2.0", {**base, "at": time.time()}, None)):  # still underway: nothing to count yet
            with self.subTest(running=running, record=record), \
                    mock.patch.object(cad, "__version__", running), \
                    mock.patch("cad._update.plugin_catch_up.last", return_value=None):
                counted = auto_update.event(record)
                self.assertEqual(None if counted is None else (counted["outcome"], counted["cause"]), sent)

    def test_a_landed_attempt_is_counted_installed_once_by_the_new_release(self) -> None:
        """``report`` sends the silent attempt that landed as ``installed``, from the release it was for, once."""
        record = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 1000.0, "tries": 1,
                  "outcome": "underway"}
        auto_update._keep(self.state / auto_update.RECORD, record)
        sent: list[dict] = []
        with mock.patch.object(cad, "__version__", "0.2.0"), \
                mock.patch("cad._update.plugin_catch_up.last", return_value=None), \
                mock.patch("cad._telemetry.recorder.update", side_effect=lambda **kw: sent.append(kw)):
            self.assertTrue(auto_update.report())
            self.assertFalse(auto_update.report(), "counted once")
        self.assertEqual([(kw["outcome"], kw["cause"], kw["earlier"]) for kw in sent], [("installed", None, "0.1.0")])


class SecondProcessTest(Case):
    """Starting an update is one step across processes: two processes that each start one at the same moment (two
    servers starting at once, each asking ``at_start``) begin one between them, the other none (automatic) or joining
    it (typed). Real processes, each with this test's computer, released together."""

    SCRIPT = """
import json, os, sys, time
from pathlib import Path
from unittest import mock
import cad
from cad._update import newest as updates
from cad._update import auto as auto_update
tool, go, out, automatic = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4] == "auto"
with mock.patch.object(sys, "prefix", str(tool)), mock.patch.object(cad, "__version__", "0.1.0"), \\
        mock.patch.object(updates, "checking", return_value=True), \\
        mock.patch.object(sys, "_base_executable", str(tool.parent / "python3"), create=True), \\
        mock.patch.object(auto_update, "build", return_value=("0.2.0", 0, "cad 0.2.0")), \\
        mock.patch.object(auto_update.subprocess, "Popen") as popen:
    while not go.exists():
        time.sleep(0.001)
    if automatic:
        began = auto_update.trigger("0.2.0") is not None
        found = auto_update.last()
    else:
        found = auto_update.begin("0.2.0")
        began = popen.called
out.write_text(json.dumps({"began": began, "helpers": popen.call_count, "at": (found or {}).get("at")}))
"""

    def race(self, kinds: tuple[str, str]) -> list[dict]:
        from tests.python.support.paths import repo_path

        go = self.tmp / "go"
        outs = [self.tmp / f"out{index}.json" for index in range(len(kinds))]
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(repo_path("packages/cad/src")), str(repo_path("."))]),
               "CAD_STATE_DIR": str(self.state)}
        processes = [subprocess.Popen([sys.executable, "-c", self.SCRIPT, str(self.tool), str(go), str(out), kind],
                                      env=env) for out, kind in zip(outs, kinds)]
        self.state.mkdir(parents=True, exist_ok=True)
        go.write_text("go", encoding="utf-8")
        for process in processes:
            self.assertEqual(process.wait(60), 0)
        return [json.loads(out.read_text(encoding="utf-8")) for out in outs]

    def test_two_servers_starting_at_once_begin_one_update(self) -> None:
        said = self.race(("auto", "auto"))
        self.assertEqual(sorted(found["began"] for found in said), [False, True], said)
        self.assertEqual(sum(found["helpers"] for found in said), 1, "one helper started between them")
        self.assertEqual((auto_update.last()["tries"], auto_update.last()["outcome"]), (1, "underway"))

    def test_a_typed_update_and_a_server_at_once_one_begins_and_the_typed_one_joins_it(self) -> None:
        said = self.race(("auto", "typed"))
        self.assertEqual(sum(found["helpers"] for found in said), 1, said)
        self.assertEqual(said[1]["at"], auto_update.last()["at"], "the typed one waits on the one attempt")


class WhenTest(Case):
    def test_the_entry_point_runs_the_daemon_and_nothing_of_the_update_before_it(self) -> None:
        """What the start hands to the update, where one is due, is the daemon's own (``daemon.main``, ``StartTest``):
        the module the starter runs imports nothing of it."""
        from cad_server._internal import engine_daemon

        source = Path(engine_daemon.__file__).read_text(encoding="utf-8")
        self.assertNotIn("auto_update", source.split('"""', 2)[2], "nothing of the update before the daemon runs")
        self.assertFalse(hasattr(client, "UPDATING"))


class HelperCommandTest(Case):
    def test_its_command_line(self) -> None:
        found = auto_update.Global(self.tool, "/u/uv")
        line = auto_update.helper_command("0.2.0", now=5.0, version="0.1.0", record="/s/auto-update.json", install=found,
                                          log="/s/auto-update.log")
        # The Python of the environment uv runs it from, the worker as a module of it: the entry every later release
        # keeps. Its one argument short (Windows starts no process whose command line passes 32,767 characters).
        self.assertEqual(line[:4], ["python", "-P", "-m", "cad_server._internal.auto_update_helper"])
        self.assertLess(len(subprocess.list2cmdline(auto_update.from_cache("/u/uv", "cad==0.2.0", *line))), 4096)
        self.assertEqual(json.loads(line[4]), {
            "record": "/s/auto-update.json", "log": "/s/auto-update.log", "from": "0.1.0", "at": 5.0, "tries": 1,
            "wanted": "0.2.0", "asked": False, "start": True, "target": "0.2.0",
            "prefix": str(self.tool), "cad": str(auto_update.tool_command(self.tool)), "uv": "/u/uv", "spare": []})
        self.assertEqual(auto_update.tool_command(self.tool, windows=True), self.tool / "Scripts/cad.exe")
        told = json.loads(auto_update.helper_command(None, now=5.0, version="0.1.0", record="r", install=found,
                                                     asked=True)[-1])
        self.assertEqual((told["target"], told["wanted"]), (None, "latest"),
                         "no release named: counted as the newest, whatever it is")
        self.assertFalse({"installer", "pipx"} & set(told), "uv alone installs cad: nothing names who")
        self.assertNotIn("requirement", told, "what is installed is the installer's newest, never named here")
        # Run by uv from the release in its cache, never from the installed tool (``--isolated``).
        self.assertEqual(auto_update.from_cache("/u/uv", "cad==0.2.0", "cad", "--version"),
                         ["/u/uv", "tool", "run", "--isolated", "--managed-python", "--from",
                          "cad==0.2.0", "cad", "--version"])

    def triggered(self, **options) -> tuple[list[str], dict]:
        """A trigger with nothing underway (the record of one before it, underway, is taken away first): the worker's
        command line, from ``python`` on, and how it was started."""
        (self.state / auto_update.RECORD).unlink(missing_ok=True)
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/src", "VIRTUAL_ENV": str(self.tool), "KEEP": "1"}), \
                mock.patch.object(auto_update.subprocess, "Popen") as popen:
            self.assertTrue(auto_update.trigger("0.2.0", **options))
        (line,), env = popen.call_args
        self.assertEqual(line[:8], [str(self.uv), "tool", "run", "--isolated", "--managed-python",
                                     "--from", "cad==0.2.0", "python"], "the release uv built, from its cache")
        return line[7:], env

    def test_the_trigger_starts_it_detached_with_nothing_that_points_elsewhere_and_keeps_the_attempt(self) -> None:
        line, options = self.triggered()
        told = json.loads(line[-1])
        self.assertEqual(os.path.normcase(told["uv"]), os.path.normcase(self.uv))
        self.assertEqual(told["log"], str(self.state / auto_update.LOG), "the log beside the record")
        self.assertNotIn("PYTHONPATH", options["env"], "the worker runs the environment's own packages")
        self.assertNotIn("VIRTUAL_ENV", options["env"])
        self.assertEqual((options["env"]["KEEP"], options["env"]["CAD_STATE_DIR"]), ("1", str(self.state)),
                         "the state folder, the same for everything it runs")
        self.assertEqual(options["start_new_session" if os.name != "nt" else "creationflags"],
                         True if os.name != "nt" else 0x08000000 | 0x00000200 | 0x01000000)  # and out of the app's job
        self.assertEqual((auto_update.last()["outcome"], auto_update.last()["phase"]), ("underway", "waiting"))
        self.assertEqual(json.loads(line[-1])["prefix"], str(self.tool), "the environment it updates, from outside")
        (self.state / auto_update.RECORD).unlink()
        with mock.patch.object(auto_update.subprocess, "Popen", side_effect=OSError("no such file")):
            self.assertFalse(auto_update.trigger("0.2.1"))
        self.assertEqual((auto_update.last()["outcome"], auto_update.last()["detail"], auto_update.last()["cause"]),
                         ("failed", "the update's worker could not start: OSError: no such file", "helper_start"),
                         "a worker that never started holds nothing underway")
        self.assertIsNone(auto_update.underway())
        (self.state / auto_update.RECORD).unlink()
        for word, patch in (("no_installer", mock.patch.object(auto_update, "find_uv", return_value=None)),):
            with self.subTest(word=word), patch, mock.patch.object(auto_update.subprocess, "Popen") as popen:
                self.assertEqual(auto_update.blocked(auto_update.global_install()), word)
                self.assertFalse(auto_update.trigger("0.2.1"), "none begins")
                popen.assert_not_called()
                self.assertIsNone(auto_update.last(), "and nothing kept as underway")

    def test_the_worker_and_the_record_are_told_whether_it_was_typed_and_never_an_install(self):
        auto_update.change_plugin(True)  # the switch on: the worker runs no install command whatever it says
        for automatic in (True, False):
            with self.subTest(automatic=automatic):
                told = json.loads(self.triggered(automatic=automatic)[0][-1])
                self.assertEqual(told["asked"], not automatic)
                kept = auto_update.last()
                self.assertEqual((kept["asked"], kept["wanted"]), (not automatic, "0.2.0"))
                self.assertNotIn("installer", kept)
        (self.state / auto_update.RECORD).unlink()  # none underway, which `cad update` would join
        with mock.patch.object(auto_update.subprocess, "Popen") as popen:
            found = auto_update.begin("0.2.1")
        told = json.loads(popen.call_args.args[0][-1])
        self.assertEqual((found["release"], found["asked"], told["target"], told["start"]),
                         ("0.2.1", True, "0.2.1", True))

    def test_a_person_s_ask_during_the_build_stays_in_the_record_and_reaches_the_worker(self) -> None:
        # uv's build of the newest cad takes seconds or minutes, and the viewer's button first shows during it: a
        # person's ask then joins the attempt (``_claim`` marks its record ``asked``). What the trigger writes after
        # the build is the record as it is by then, never the copy its own claim returned.
        record = self.state / auto_update.RECORD

        def joined(named, code=0):
            def build(uv, timeout=None):
                said, found = auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=False)
                self.assertEqual((said, found["asked"]), (auto_update.UNDERWAY, True))
                return named, code, f"cad {named}\n" if named else "error: no network\n"
            return mock.patch.object(auto_update, "build", side_effect=build)

        with joined("0.2.0"), mock.patch.object(auto_update.subprocess, "Popen") as popen:
            kept = auto_update.trigger("0.2.0")
        told = json.loads(popen.call_args.args[0][-1])
        self.assertEqual((kept["asked"], auto_update.last()["asked"], told["asked"]), (True, True, True),
                         "the ask is in the record and in what the worker is told: it waits for no page")
        self.assertEqual((auto_update.last()["release"], auto_update.last()["outcome"], auto_update.last()["phase"]),
                         ("0.2.0", "underway", "waiting"))
        # The same where the attempt ends in the trigger: nothing newer built, no build at all, no worker started.
        for name, build, popen, ended in (
                ("current", joined("0.1.0"), mock.patch.object(auto_update.subprocess, "Popen"), "current"),
                ("unbuilt", joined(None, 2), mock.patch.object(auto_update.subprocess, "Popen"), "failed"),
                ("no worker", joined("0.2.0"),
                 mock.patch.object(auto_update.subprocess, "Popen", side_effect=OSError("no such file")), "failed")):
            with self.subTest(name=name):
                record.unlink()
                (self.state / auto_update.TRIED).unlink()  # no try of the release behind it: one is due
                with build, popen:
                    auto_update.trigger("0.2.0")
                self.assertEqual((auto_update.last()["outcome"], auto_update.last()["asked"]), (ended, True),
                                 "counted, and answered to the person who waits on it, as asked for")

    def test_an_attempt_taken_for_lost_during_the_build_writes_nothing_over_the_one_begun_since(self) -> None:
        # A build that outlasts ``LOST_SECONDS`` without a beat (a computer asleep) is taken for lost by another
        # process, which begins an attempt of its own: the record is that one's, and so is the worker.
        record = self.state / auto_update.RECORD

        def build(uv, timeout=None):
            auto_update._keep(record, {**auto_update.last(), "at": auto_update.last()["at"] + 1500.0, "tries": 2})
            return "0.2.0", 0, "cad 0.2.0\n"

        with mock.patch.object(auto_update, "build", side_effect=build), \
                mock.patch.object(auto_update.subprocess, "Popen") as popen:
            self.assertIsNone(auto_update.trigger("0.2.0"))
        popen.assert_not_called()
        self.assertEqual((auto_update.last()["tries"], auto_update.last()["outcome"]), (2, "underway"))

    def test_the_worker_is_told_whether_a_server_is_wanted_after_it(self) -> None:
        self.assertTrue(json.loads(self.triggered()[0][-1])["start"], "a server ran: it starts again")
        self.assertFalse(json.loads(self.triggered(automatic=False, start=False)[0][-1])["start"])

    def test_it_starts_outside_any_windows_app_package_by_the_release_uv_built(self) -> None:
        """uv builds the newest release's environment first (``build``), the record then names the release it built,
        and the worker runs from that very release; started by ``places.outside_package``. Where what uv finds is no
        newer than this release, the attempt ends ``current`` and nothing starts."""
        from cad._state import places

        with mock.patch.object(places, "outside_package") as started, \
                mock.patch.object(auto_update, "build", return_value=("0.4.2", 0, "cad 0.4.2\n")) as building:
            found = auto_update.begin(None, start=False)
        self.assertEqual(building.call_args.args, (str(self.uv),), "the newest, whatever it is: no release named")
        (line,), options = started.call_args
        self.assertEqual(line[:8], [str(self.uv), "tool", "run", "--isolated", "--managed-python",
                                     "--from", "cad==0.4.2", "python"])
        self.assertEqual(json.loads(line[-1])["target"], "0.4.2")
        self.assertEqual((found["release"], found["outcome"], options["cwd"]), ("0.4.2", "underway", str(self.state)))
        self.assertEqual(auto_update.last()["release"], "0.4.2", "the record names the release uv built")
        self.assertGreaterEqual(auto_update.last()["beat"], found["at"], "beaten as the build ended")
        self.assertEqual({key: options[key] for key in places.detached(breakaway=True)}, places.detached(breakaway=True),
                         "detached, and on Windows out of the job of the app that ran cad where it allows it")
        # PyPI named a release uv does not take (yanked since, hidden by a setting, not on the person's index yet):
        # the newest uv finds is this release or an older one, so nothing is touched and no worker starts.
        for newest in ("0.1.0", "0.0.9"):
            (self.state / auto_update.RECORD).unlink()
            with self.subTest(newest=newest), mock.patch.object(places, "outside_package") as started, \
                    mock.patch.object(auto_update, "build", return_value=(newest, 0, f"cad {newest}\n")):
                found = auto_update.begin("0.2.0", start=False)
                self.assertIsNone(auto_update.trigger("0.2.0"), "nor at a start: the server serves")
            started.assert_not_called()
            self.assertEqual((found["outcome"], found["release"], found["wanted"], "cause" in found, "phase" in found),
                             ("current", "0.1.0", "0.2.0", False, False))
            self.assertIn(f"cad 0.1.0 is the newest release uv finds (it built cad {newest})", found["detail"])
            self.assertIsNone(auto_update.underway())
            self.assertEqual(auto_update.event(found)["outcome"], "current")

    def test_the_attempt_beats_while_uv_builds_so_it_is_never_taken_for_lost_however_long_the_build_takes(self) -> None:
        """uv's build of the newest cad can take minutes (a slow connection, a cold cache), and no worker runs yet to
        beat: the trigger beats over the record meanwhile, so the attempt stays underway (``underway``) and no second
        begins, and it stops beating once the build has ended. Waiting, it keeps no viewer from starting
        (``leaving``): only a switch does."""
        seen: dict = {}

        def slow(uv, timeout=None):
            kept = auto_update.last()
            # Twenty-one minutes into the build, by the record: past ``LOST_SECONDS`` with no beat (a computer asleep
            # holds it back). The trigger holds the attempt's lock through the build, as the worker does after it.
            auto_update._keep(self.state / auto_update.RECORD, {**kept, "beat": kept["at"] - 21 * 60})
            seen["held"] = auto_update.alive(kept)
            seen["lapsed"] = auto_update.underway() is not None
            seen["beating"].mark()  # what the beat does each minute
            seen["underway"], seen["leaving"] = auto_update.underway() is not None, auto_update.leaving()
            seen["phase"] = auto_update.last()["phase"]
            return "0.2.0", 0, "cad 0.2.0\n"

        beating = auto_update._beating

        def started(record, kept):
            seen["beating"] = beating(record, kept)
            seen["stop"] = mock.Mock(wraps=seen["beating"].stop)
            seen["beating"].stop = seen["stop"]
            return seen["beating"]

        with mock.patch.object(auto_update.subprocess, "Popen"), mock.patch.object(auto_update, "build", side_effect=slow), \
                mock.patch.object(auto_update, "_beating", side_effect=started):
            self.assertTrue(auto_update.trigger("0.2.0"))
        self.assertEqual((seen["held"], seen["lapsed"], seen["underway"], seen["leaving"], seen["phase"]),
                         (True, True, True, False, "waiting"),
                         "its lock held, it is underway without a beat; beaten, it is underway by its beat too")
        seen["stop"].assert_called_once_with()
        self.assertFalse(seen["beating"].thread.is_alive(), "no beat of the trigger's once the worker has the attempt")
        self.assertFalse(auto_update.alive(auto_update.last()), "nor its lock: the worker takes the attempt's")

    def test_where_uv_cannot_build_the_release_the_attempt_fails_with_uv_s_cause_and_nothing_is_touched(self) -> None:
        """Offline, PyPI down, no such release: uv cannot build the worker's environment, so no worker starts and
        nothing of cad is touched (no server stopped: this one serves on); the attempt ends at once, ``failed`` with
        the cause uv's words tell, ``restored`` (the release before runs), and uv's words in the log."""
        said = ("  × No solution found when resolving tool dependencies:\n  ╰─▶ Because there is no version of "
                "cad==0.2.0 and you require cad==0.2.0, we can conclude that your requirements are unsatisfiable.\n")
        with mock.patch.object(auto_update.subprocess, "Popen") as popen, \
                mock.patch.object(auto_update, "build", return_value=(None, 1, said)):
            self.assertIsNone(auto_update.trigger("0.2.0"), "a start that would have been the update serves")
            popen.assert_not_called()
            kept = auto_update.last()
            self.assertEqual((kept["outcome"], kept["cause"], kept["restored"], "phase" in kept),
                             ("failed", "no_release", True, False))
            self.assertIsNone(auto_update.underway())
            self.assertIn("we can conclude", (self.state / auto_update.LOG).read_text(encoding="utf-8"))
            (self.state / auto_update.RECORD).unlink()
            found = auto_update.begin("0.2.0")
            self.assertEqual((found["outcome"], found["cause"]), ("failed", "no_release"), "said by `cad update`")
            popen.assert_not_called()
        self.assertEqual(auto_update.event(found)["outcome"], "restored")

    @unittest.skipIf(os.name == "nt", "the stand-in uv is a POSIX script")
    def test_the_build_is_uv_s_run_of_cad_s_version_from_its_cache(self) -> None:
        """``build`` runs ``cad --version`` from the newest release in uv's cache (``cad@latest``: uv looks again
        each time): the release it says, else uv's words."""
        uv = self.tmp / "uv-says"
        asked = self.tmp / "asked"
        uv.write_text(f'#!/bin/sh\necho "$@" > {asked}\n[ -n "$FAIL" ] && echo "error: offline" && exit 2\n'
                      'echo "cad 0.2.0"\n', encoding="utf-8")
        uv.chmod(0o755)
        self.assertEqual(BUILD(str(uv)), ("0.2.0", 0, "cad 0.2.0\n"))
        self.assertEqual(asked.read_text(encoding="utf-8").split(),
                         ["tool", "run", "--isolated", "--managed-python", "--from", "cad@latest",
                          "cad", "--version"])
        with mock.patch.dict(os.environ, {"FAIL": "1"}):
            self.assertEqual(BUILD(str(uv)), (None, 2, "error: offline\n"))
        self.assertEqual(BUILD(str(self.tmp / "no-uv"))[:2], (None, None))


class WorkerTest(unittest.TestCase):
    """What the worker does, in order, and what it keeps (``auto_update_helper.update``): a stand-in ``run`` for uv and
    the environment's ``cad`` command, over an environment of the test's own that holds ``installed`` (``0.1.0``; None:
    an upgrade stopped midway left it holding none whole). A server of ``serving`` answers, or none."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.prefix = self.tmp / "tools" / "cad"
        self.packages = self.prefix / ("Lib/site-packages" if os.name == "nt" else "lib/python3.14/site-packages")
        self.packages.mkdir(parents=True)
        self.told = {"record": str(self.tmp / "auto-update.json"), "log": str(self.tmp / "auto-update.log"),
                     "from": "0.1.0", "at": 1.0, "tries": 1, "wanted": "0.2.0", "asked": False,
                     "start": True, "target": "0.2.0", "prefix": str(self.prefix),
                     "cad": "cad", "uv": "uv", "spare": []}
        self.installed: str | None = "0.1.0"  # what the environment holds whole
        self.newest = "0.2.0"  # the newest release the installer takes: what its upgrade gets
        self.serving: str | None = "0.1.0"  # the release of the server that answers
        self.elsewhere = False  # that server runs from another environment
        self.upgrade = (0, "Updated cad v0.1.0 -> v0.2.0\n")  # uv's exit status and words
        self.midway = False  # the upgrade stops past a package's RECORD
        self.forced = (0, "Installed 1 executable: cad\n")  # uv's exit status and words for ``install --force``
        self.bin: Path | None = None  # uv's bin folder, where uv says it is
        self.starts = {"0.1.0": True, "0.2.0": True}  # whether a release's server starts
        self.gone = True  # whether a server stopped goes within the bound
        self.ran: list[list[str]] = []
        self.calls: list[tuple] = []
        self.phases: list[str] = Phases()
        self.visible = 0  # the pages of the viewer in view
        for patch in (mock.patch.object(helper, "answering", side_effect=self._answering),
                      mock.patch.object(helper, "visible", side_effect=lambda: self.visible),
                      mock.patch.object(client, "sweep", side_effect=self._sweep),
                      mock.patch.object(auto_update, "installed", side_effect=lambda prefix=None: self.installed),
                      # The worker runs from the release in uv's cache, never from the environment it updates.
                      mock.patch.object(sys, "prefix", str(self.tmp / "cache" / "cad")),
                      mock.patch.object(helper.places, "packaged", return_value=False),
                      mock.patch.object(helper, "group", return_value=None),  # in no service's group (``leave``)
                      mock.patch.object(helper, "UV_SYSTEM", ()), mock.patch.dict(os.environ)):
            patch.start()
            self.addCleanup(patch.stop)
        for name in [name for name in os.environ if name.startswith(("UV_", "SSL_CERT_"))]:  # this computer's
            del os.environ[name]
        os.environ.update(XDG_CONFIG_HOME=str(self.tmp / "config"), XDG_CONFIG_DIRS=str(self.tmp / "config"),
                          HOME=str(self.tmp), CAD_RUNTIME_DIR=str(self.tmp / "engine"))

    # --- the stand-ins -------------------------------------------------------------------------------------------

    def _answering(self):
        return None if self.serving is None else (self.serving, "/elsewhere" if self.elsewhere else str(self.prefix))

    def _sweep(self, *, stop, seconds=60.0, leave=None):
        """``client.sweep`` as the switch asks it (``auto_update_helper.stop``): the server stopped at once."""
        self.calls.append(("stop", self.serving))
        if not self.gone:
            raise ConnectionError("the cad viewer at door did not exit")
        self.serving = None
        return {"stopped": ["door"], "running": [], "removed": []}

    def cad(self, command, timeout):
        if command[1:] == ["tool", "dir", "--bin"]:
            return (0, f"{self.bin}\n") if self.bin else (2, "error: no tool folder")
        self.ran.append(list(command))
        if command[:4] == ["uv", "tool", "install", "--force"]:  # the repair: the environment made anew, whole
            code, said = self.forced
            if code == 0:
                for path in self.packages.glob("*.dist-info"):
                    path.rmdir()
                self.installed = self.newest
            return code, said
        if command[:3] == ["uv", "tool", "upgrade"]:
            self.assertNotIn("--reinstall", command, "nothing is installed again in place")
            code, said = self.upgrade
            if self.midway:
                self.installed = None
                (self.packages / "cad-0.1.0.dist-info").mkdir(exist_ok=True)  # its RECORD deleted, then a file held
            elif code == 0:
                wanted = command[3]  # ``cad``, the newest; the release before by name, on the way back
                self.installed = wanted[len("cad=="):] if wanted.startswith("cad==") else self.newest
            return code, said
        if command[0] == "uv":
            raise AssertionError(command)
        release = self.installed
        if command[1:] == ["--version"]:
            return (0, f"cad {release}\n") if self.starts.get(release) else (1, "ModuleNotFoundError: cad_server")
        if command[1:] == ["server", "start"]:
            if not self.starts.get(release):
                return 1, "cad server start: the cad viewer did not start: it exited with code 1"
            self.serving, self.elsewhere = release, False
            return 0, f"started the cad server (cad {release})\n"
        raise AssertionError(command)

    def update(self, **told):
        return helper.update({**self.told, **told}, run=self.cad, mark=self.phases.append)

    def commands(self) -> list[str]:
        return [" ".join(command[1:5] if command[0] == "uv" else command[1:]) for command in self.ran]

    # --- the tests -------------------------------------------------------------------------------------------------

    def test_the_server_stopped_at_once_then_cad_upgraded_in_place_and_its_server_started(self) -> None:
        found = self.update()
        self.assertEqual(self.commands(), ["tool upgrade cad", "server start"])
        self.assertEqual(self.calls, [("stop", "0.1.0")])
        self.assertEqual(found, {"release": "0.2.0", "outcome": "installed", "from": "0.1.0", "at": 1.0, "tries": 1,
                                 "ended": found["ended"], "detail": "cad 0.2.0 runs, upgraded in place by uv",
                                 "started": "started the cad server (cad 0.2.0)", "wanted": "0.2.0",
                                 "asked": False, "worker": cad.__version__})
        log = Path(self.told["log"]).read_text(encoding="utf-8")
        for said in ("cad's update, begun", "to 0.2.0, by uv", "$ uv tool upgrade cad", "exit 0 after",
                     "| Updated cad v0.1.0 -> v0.2.0", "$ cad server start", "stopped: gone", "ended ", ": installed"):
            self.assertIn(said, log)

    def test_with_no_server_wanted_the_command_confirms_the_release(self) -> None:
        self.serving = None
        found = self.update(start=False)
        self.assertEqual(self.commands(), ["tool upgrade cad", "--version"])
        self.assertEqual((found["outcome"], found["start"], self.calls, self.serving), ("installed", False, [], None))
        self.assertNotIn("started", found)
        self.installed = "0.1.0"
        self.assertEqual(self.update(start=True)["started"], "started the cad server (cad 0.2.0)",
                         "`start`: a server wanted though none ran")

    def test_nothing_newer_ends_current_and_its_server_runs_again(self) -> None:
        self.newest = "0.1.0"
        found = self.update(target=None)
        self.assertEqual(self.ran[0], ["uv", "tool", "upgrade", "cad"], "the newest, with no release named")
        self.assertEqual((found["release"], found["outcome"], found["detail"], self.serving),
                         ("0.1.0", "current", "cad 0.1.0 is the newest release it may take", "0.1.0"))
        self.assertEqual(auto_update.event(found)["cause"], "none")
        # A range in uv's receipt (an earlier release's ``cad>=X,<1``), or the environment's Python, holds cad back
        # from the release uv built: uv upgrades to nothing, and that is said, never a failure or a repair.
        self.ran.clear()
        found = self.update()
        self.assertEqual((self.commands(), found["outcome"], found["release"]),
                         (["tool upgrade cad", "server start"], "current", "0.1.0"))
        self.assertEqual(found["detail"], "cad 0.1.0 is the newest release this install takes, though uv built cad "
                                          "0.2.0: a range in uv's record of the install, or its Python, holds it back")
        # Held back from that release (``held``): said so, and not tried again by itself.
        self.assertEqual((found["cause"], auto_update.cause(found), auto_update.event(found)["cause"]),
                         ("held", "held", "held"))
        self.assertNotIn("cause", self.update(target=None), "nothing newer built: no cause")

    def test_a_failed_download_leaves_cad_as_it_was_and_says_why_from_uv_s_words(self) -> None:
        """uv downloads and prepares a release before it changes the environment: where that fails, nothing changed,
        the release before is checked as it is and its server started again, and no repair runs."""
        for words, cause in (("error: Failed to fetch: `https://pypi.org/simple/cad/`\n  Caused by: dns error",
                              "network"),
                             ("error: Failed to upgrade cad\n  Caused by: No space left on device (os error 28)",
                              "disk_full")):
            with self.subTest(cause=cause):
                self.ran.clear()
                self.serving, self.upgrade = "0.1.0", (2, words)
                found = self.update()
                self.assertEqual((found["outcome"], found["cause"], found["restored"], found["started"]),
                                 ("failed", cause, True, "started the cad server (cad 0.1.0)"))
                self.assertEqual(self.commands(), ["tool upgrade cad", "server start"], "no repair")
                self.assertEqual(self.installed, "0.1.0")
                self.assertEqual(auto_update.event(found)["outcome"], "restored")

    def test_a_release_that_does_not_start_goes_back_to_the_release_before_by_the_same_upgrade(self) -> None:
        """The way back is the switch run backwards (``uv tool upgrade "cad==<before>"``, its receipt untouched),
        never a reinstall in place."""
        self.starts["0.2.0"] = False
        found = self.update()
        self.assertEqual(self.commands(), ["tool upgrade cad", "server start", "tool upgrade cad==0.1.0",
                                           "server start"])
        self.assertEqual((found["outcome"], found["cause"], found["restored"], found["started"], self.installed),
                         ("failed", "start_failed", True, "started the cad server (cad 0.1.0)", "0.1.0"))
        self.assertTrue(found["detail"].startswith("cad 0.2.0 did not start: "), found["detail"])
        self.assertEqual(auto_update.event(found)["outcome"], "restored")

    def test_an_upgrade_stopped_midway_is_repaired_in_one_step_and_the_release_installed(self) -> None:
        """uv deletes the old files in the order of the package's RECORD and stops at the first it cannot delete: one
        stopped past the RECORD leaves a ``*.dist-info`` without it, which every later uv run fails on. The repair is
        one step, the install command's: ``uv tool install --force cad``, no release named (one would pin uv's
        receipt), which makes the environment anew -- nothing deleted by hand first, nothing reinstalled in place."""
        self.midway, self.upgrade = True, (2, "error: failed to remove file: The process cannot access the file "
                                              "because it is being used by another process. (os error 32)")
        found = self.update()
        self.assertEqual(self.commands(), ["tool upgrade cad", "tool install --force --managed-python",
                                           "server start"])
        self.assertIn(["uv", "tool", "install", "--force", "--managed-python", "--python", "3.14", "cad"], self.ran)
        self.assertEqual((found["outcome"], found["release"], found["started"], self.installed),
                         ("installed", "0.2.0", "started the cad server (cad 0.2.0)", "0.2.0"))
        self.assertIn("installed again by `uv tool install --force --managed-python --python 3.14 cad` after: "
                      "error: failed to remove file", found["detail"])
        self.assertEqual(self.phases[-1], "repairing")

    def test_where_the_repair_leaves_no_cad_that_runs_it_is_broken_and_says_to_install_again(self) -> None:
        self.midway, self.upgrade = True, (2, "error: (os error 32)")
        self.forced = (2, "error: failed to remove directory")
        found = self.update()
        self.assertEqual((found["outcome"], found["cause"], found["restored"]), ("failed", "broken", False))
        self.assertEqual(self.commands()[-1], "tool install --force --managed-python", "the last resort was tried")
        self.assertTrue(found["started"].startswith("not started: "))
        self.assertEqual(auto_update.advice("broken"), "install cad again: `uv tool install --force cad`")
        self.assertEqual(auto_update.event(found)["reason"], "put_back")

    def ordered(self, command, timeout):
        """``cad`` (the stand-in run), each upgrade noted among the calls, in its turn with the server's stop."""
        if command[:3] == ["uv", "tool", "upgrade"]:
            self.calls.append(("upgrade",))
        return self.cad(command, timeout)

    def supervising(self, restart="always"):
        """The server run by a systemd service whose policy is ``restart`` (``helper.supervisor``'s answer, as the
        worker keeps it): where that starts a stopped server again, the release installed answers once it is
        stopped."""
        self.restarts = restart in helper.RESTARTS
        sweep = client.sweep.side_effect

        def stopped(**options):
            done = sweep(**options)
            if self.restarts:
                self.serving = self.installed
            return done

        client.sweep.side_effect = stopped
        return {"unit": "cad.service", "restart": restart, "delay": 0.1}

    def test_where_systemd_runs_the_server_cad_is_upgraded_before_the_server_is_stopped(self) -> None:
        """The supervisor starts the server again as it stops, or ends a worker still in its group with it: off
        Windows, cad is upgraded first, so its start is of the new release. A worker that left the group awaits that
        start and joins it; elsewhere the server is stopped first, as ever, and the record says nothing new."""
        supervised = self.supervising()
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.update({**self.told, "supervised": supervised, "left": "cad.service"}, run=self.ordered,
                                  mark=self.phases.append)
        self.assertEqual(self.calls, [("upgrade",), ("stop", "0.1.0")])
        self.assertEqual(self.commands(), ["tool upgrade cad", "server start"])
        self.assertEqual((found["outcome"], found["supervised"], found["left"], self.serving),
                         ("installed", supervised, "cad.service", "0.2.0"))
        log = Path(self.told["log"]).read_text(encoding="utf-8")
        self.assertIn("systemd runs the server, as cad.service: Restart=always, which starts a stopped server again "
                      "(after 0.1 s); cad is upgraded before the server is stopped", log)
        self.assertIn("cad.service started cad 0.2.0's server again after", log)
        self.calls.clear()
        self.installed = self.serving = "0.1.0"
        stayed = "cad.service (systemd-run exited 1: Failed to connect to bus: No medium found)"
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.update({**self.told, "supervised": supervised, "stayed": stayed}, run=self.ordered,
                                  mark=self.phases.append)
        self.assertEqual((self.calls, found["outcome"], found["stayed"]),
                         ([("upgrade",), ("stop", "0.1.0")], "installed", stayed))
        self.assertIn(f"could not leave the control group of {stayed}: it ends with the server it stops",
                      Path(self.told["log"]).read_text(encoding="utf-8"))
        self.calls.clear()
        self.installed = self.serving = "0.1.0"
        self.restarts = False
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.update(self.told, run=self.ordered, mark=self.phases.append)
        self.assertEqual((self.calls, found["outcome"]), ([("stop", "0.1.0"), ("upgrade",)], "installed"))
        self.assertFalse({"supervised", "left", "stayed"} & set(found), "nothing new where systemd does not run it")

    def test_where_the_policy_starts_no_stopped_server_the_worker_starts_one_at_once(self) -> None:
        supervised = self.supervising("on-failure")
        with mock.patch.object(helper, "WINDOWS", False), \
                mock.patch.object(helper, "restarted", wraps=helper.restarted) as restarted:
            found = helper.update({**self.told, "supervised": supervised, "left": "cad.service"}, run=self.ordered,
                                  mark=self.phases.append)
        self.assertEqual((self.calls, found["outcome"], self.serving),
                         ([("upgrade",), ("stop", "0.1.0")], "installed", "0.2.0"))
        self.assertEqual(restarted.call_count, 1)
        log = Path(self.told["log"]).read_text(encoding="utf-8")
        self.assertIn("Restart=on-failure, which does not start a stopped server again", log)
        self.assertNotIn("server again after", log)
        self.assertNotIn("answered within", log)

    def test_on_windows_the_server_is_stopped_first_wherever_the_worker_runs(self) -> None:
        """Windows holds a running program's files: the server is stopped before the upgrade, as before."""
        with mock.patch.object(helper, "WINDOWS", True):
            supervised = {"unit": "cad.service", "restart": "always", "delay": 0.1}
            found = helper.switch({**self.told, "supervised": supervised, "stayed": "cad.service (no bus)"},
                                  self.ordered, helper.Log(None), system=FakeWindows({}))
        self.assertEqual((self.calls, found["outcome"]), ([("stop", "0.1.0"), ("upgrade",)], "installed"))

    def test_where_systemd_runs_the_server_it_runs_on_where_the_upgrade_changed_nothing(self) -> None:
        """Stopped, the server would come back as the release before (and end a worker still in its group with it):
        where uv failed and the environment is as it was, the server runs on, and the check joins it."""
        self.upgrade = (2, "error: Failed to fetch: `https://pypi.org/simple/cad/`\n  Caused by: dns error")
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.update({**self.told, "supervised": self.supervising(), "stayed": "cad.service (no bus)"},
                                  run=self.ordered, mark=self.phases.append)
        self.assertEqual(self.calls, [("upgrade",)], "never stopped")
        self.assertEqual((found["outcome"], found["cause"], found["restored"], self.installed),
                         ("failed", "network", True, "0.1.0"))

    def test_where_systemd_runs_the_server_the_way_back_installs_the_release_before_then_stops_the_new_one(self):
        """The new release's server, the supervisor's, did not pass its check: the release before is installed, and
        only then that server stopped, so the supervisor's next start is no start of the release that failed."""
        self.starts["0.2.0"] = False
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.update({**self.told, "supervised": self.supervising(), "left": "cad.service"},
                                  run=self.ordered, mark=self.phases.append)
        self.assertEqual(self.calls, [("upgrade",), ("stop", "0.1.0"), ("upgrade",), ("stop", "0.2.0")])
        self.assertEqual((found["outcome"], found["cause"], found["restored"], self.installed, self.serving),
                         ("failed", "start_failed", True, "0.1.0", "0.1.0"))

    def test_a_worker_that_stayed_and_only_replaces_the_server_marks_its_attempt_current(self) -> None:
        """Ended with the server it replaces, it leaves its attempt for the next server to settle: ``current``, as it
        would have said, never ``installed`` (``auto.settle``)."""
        self.installed, marks = "0.2.0", []
        found = helper.update({**self.told, "supervised": self.supervising(), "stayed": "cad.service (no bus)"},
                              run=self.cad, mark=lambda phase=None, **more: marks.append((phase, more)))
        self.assertEqual(found["outcome"], "current")
        [(phase, more)] = [mark for mark in marks if mark[0] == "switching"]
        self.assertTrue(more["current"])
        marks.clear()
        self.serving = "0.1.0"
        helper.update(self.told, run=self.cad, mark=lambda phase=None, **more: marks.append((phase, more)))
        self.assertNotIn("current", [mark for mark in marks if mark[0] == "switching"][0][1])

    def test_a_server_that_came_up_during_the_switch_is_stopped_before_the_new_one_starts(self) -> None:
        upgrade = self.cad

        def run(command, timeout):
            done = upgrade(command, timeout)
            if command[:3] == ["uv", "tool", "upgrade"]:
                self.serving = "0.1.0"  # a start of the release before, from a process the stop did not reach
            return done

        found = helper.update(self.told, run=run, mark=self.phases.append)
        self.assertEqual(self.calls, [("stop", "0.1.0"), ("stop", "0.1.0")])
        self.assertEqual((found["outcome"], self.serving), ("installed", "0.2.0"))

    def test_uv_failing_on_the_bin_command_alone_leaves_cad_upgraded_and_checked_as_such(self) -> None:
        """uv upgrades the environment, then writes the bin ``cad.exe``: a file in use there fails uv (exit 1) with
        the environment upgraded and whole, which is checked as an upgrade, never repaired."""
        upgrade = self.cad

        def run(command, timeout):
            done = upgrade(command, timeout)
            if command[:3] == ["uv", "tool", "upgrade"]:
                return 1, "error: Failed to install entrypoint\n  Caused by: (os error 32)"
            return done

        found = helper.update(self.told, run=run, mark=self.phases.append)
        self.assertEqual((found["outcome"], self.commands()), ("installed", ["tool upgrade cad", "server start"]))
        self.assertIn("uv exited 1 with cad 0.2.0 installed whole", Path(self.told["log"]).read_text(encoding="utf-8"))

    def test_a_server_still_there_after_the_stop_s_bound_is_replaced_all_the_same(self) -> None:
        self.gone = False
        found = self.update()
        self.assertEqual(found["outcome"], "installed")
        self.assertIn("still there, and the next start replaces it", Path(self.told["log"]).read_text(encoding="utf-8"))

    def test_inside_a_windows_app_package_it_refuses_and_touches_nothing(self) -> None:
        with mock.patch.object(helper.places, "packaged", return_value=True):
            found = self.update()
        self.assertEqual((found["outcome"], found["cause"], self.ran, self.calls, self.serving),
                         ("failed", "packaged", [], [], "0.1.0"))
        self.assertEqual(auto_update.advice("packaged"), "run `cad update` in a terminal (PowerShell opened from the "
                                                         "Start menu)")

    def test_an_environment_that_holds_the_release_already_is_left_and_an_older_server_replaced(self) -> None:
        self.installed = "0.2.0"
        found = self.update()
        self.assertEqual((found["outcome"], found["release"], found["detail"], found["started"]),
                         ("current", "0.2.0", "cad 0.2.0 is installed", "started the cad server (cad 0.2.0)"))
        self.assertEqual(self.commands(), ["server start"], "nothing upgraded")
        self.assertEqual(self.phases, ["switching"], "kept before the server stops: a command meanwhile waits")
        self.assertEqual(auto_update.event(found)["cause"], "already")
        for serving, elsewhere, replaced in (("0.2.0", False, False), ("0.2.0", True, True), (None, False, True)):
            with self.subTest(serving=serving, elsewhere=elsewhere):
                self.serving, self.elsewhere = serving, elsewhere
                self.ran.clear(), self.phases.clear()
                self.update()
                self.assertEqual(self.commands(), ["server start"] if replaced else [])
        self.serving = None
        self.ran.clear()
        self.assertEqual(self.update(start=False)["start"], False)
        self.assertEqual(self.ran, [], "none ran, none wanted")

    def test_on_windows_every_process_of_the_environment_stops_and_its_command_is_moved_aside_and_back(self) -> None:
        """The Windows steps, with Windows' calls a stand-in: the processes running from the environment stopped but
        those spared, uv's bin ``cad.exe`` moved aside before the upgrade, and a ``cad.exe`` there again after it (the
        environment's own where uv left none), the one moved aside removed."""
        scripts, folder = self.prefix / "Scripts", self.tmp / "bin"
        scripts.mkdir()
        folder.mkdir()
        (scripts / "cad.exe").write_bytes(b"new launcher")
        (folder / "cad.exe").write_bytes(b"old launcher")
        system = FakeWindows({1: (0, None), 50: (1, str(folder / "cad.exe")), 51: (50, str(scripts / "python.exe")),
                              52: (51, r"C:\uv\python\python.exe"), 60: (1, str(self.tmp / "cache" / "python.exe")),
                              70: (1, str(self.tmp / "elsewhere.exe"))}, folder=folder)
        upgrade = self.cad
        seen = {}

        def run(command, timeout):
            if command == ["uv", "tool", "dir", "--bin"]:
                return 0, f"{folder}\n"
            if command[:3] == ["uv", "tool", "upgrade"]:
                seen["at the upgrade"] = sorted(path.name for path in folder.iterdir())
            return upgrade(command, timeout)

        with mock.patch.object(helper, "WINDOWS", True), mock.patch.object(helper.os, "getpid", return_value=60):
            found = helper.switch({**self.told, "spare": []}, run, helper.Log(None), system=system)
        self.assertEqual(found["outcome"], "installed")
        self.assertEqual(system.ended, [[50, 51]], "the bin command and the environment's Python; never this worker, "
                         "which runs from uv's cache")
        self.assertEqual(system.watched, [[52]], "the Python a launcher started, which ends with it")
        self.assertEqual(seen["at the upgrade"], [".cad-60.exe.old"], "moved aside: a new `cad` fails at once")
        self.assertEqual(system.looks, [False, False], "the rename before the sweep, which looks until none is left")
        self.assertEqual((folder / "cad.exe").read_bytes(), b"new launcher", "the environment's own, copied there")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["cad.exe"], "the one moved aside removed")

    def test_a_file_held_by_a_process_of_cad_s_the_sweep_could_not_stop_is_cad_running_by_uv_s_first_error(self):
        """On Windows a process of the environment that outlives every look of the sweep (``stop_environment`` says
        which) and a uv refused a file: ``cad_running``, not a bare ``in_use``. The detail is uv's first error, its
        causes and the warning naming the file it could not remove, never the rollback's error uv prints after it."""
        folder = self.tmp / "bin"
        folder.mkdir()
        (folder / "cad.exe").write_bytes(b"old launcher")
        stubborn = FakeWindows({50: (1, str(self.prefix / "Scripts" / "python.exe"))})
        stubborn.end = lambda ending, watched, seconds: (stubborn.ended.append(list(ending)), list(ending))[1]
        self.upgrade = (2, "warning: Failed to remove `C:\\cad\\Lib\\site-packages\\cad\\_x.pyd`: The process "
                           "cannot access the file because it is being used by another process. (os error 32)\n"
                           "error: Failed to install: cad-0.2.0-py3-none-any.whl (cad==0.2.0)\n"
                           "  Caused by: failed to remove directory `C:\\cad\\Lib\\site-packages\\cad`: The "
                           "process cannot access the file because it is being used by another process. (os error 32)\n"
                           "error: Failed to roll back the tool environment\n"
                           "  Caused by: Access is denied. (os error 5)\n")

        def run(command, timeout):
            return (0, f"{folder}\n") if command == ["uv", "tool", "dir", "--bin"] else self.cad(command, timeout)

        with mock.patch.object(helper, "WINDOWS", True):
            found = helper.switch({**self.told, "spare": []}, run, helper.Log(None), system=stubborn)
        self.assertEqual((found["outcome"], found["cause"], found["restored"]), ("failed", "cad_running", True), found)
        self.assertEqual(len(stubborn.ended), helper.ROUNDS, "looked for each round, then left")
        self.assertTrue(found["detail"].startswith("warning: Failed to remove"), found["detail"])
        self.assertIn("Caused by: failed to remove directory", found["detail"])
        self.assertNotIn("roll back", found["detail"], "never the rollback's error after the first")
        # Every process stopped: the same words are a bare ``in_use``.
        with mock.patch.object(helper, "WINDOWS", True):
            found = helper.switch({**self.told, "spare": []}, run, helper.Log(None), system=FakeWindows({}))
        self.assertEqual(found["cause"], "in_use", found)

    def test_on_windows_a_cad_that_showed_after_the_last_look_and_held_a_file_is_swept_and_upgraded_once_more(self):
        """A ``cad`` Windows was still starting as the bin command was moved aside is among the processes only after
        the sweep's last look: the installer meets a file in use, with no process left by the sweep and the release
        before still whole. The sweep and the upgrade are run once more, and no more than once."""
        folder = self.tmp / "bin"
        folder.mkdir()
        (self.prefix / "Scripts").mkdir()
        (self.prefix / "Scripts" / "cad.exe").write_bytes(b"launcher")
        (folder / "cad.exe").write_bytes(b"launcher")
        late = {80: (1, str(self.prefix / "Scripts" / "cad.exe"))}
        system = FakeWindows({})
        upgrade, tried = self.cad, []
        denied = "error: failed to remove file `Scripts/cad.exe`: Access is denied. (os error 5)"

        def run(command, timeout):
            if command == ["uv", "tool", "dir", "--bin"]:
                return 0, f"{folder}\n"
            if command[:3] == ["uv", "tool", "upgrade"]:
                tried.append(sorted(system.table))
                if len(tried) == 1:
                    system.table.update(late)  # it shows now, holding the file
                    return 2, denied
            return upgrade(command, timeout)

        log = self.tmp / "switch.log"
        with mock.patch.object(helper, "WINDOWS", True), mock.patch.object(helper.os, "getpid", return_value=60):
            found = helper.switch({**self.told, "spare": []}, run, helper.Log(log), system=system)
        self.assertEqual((found["outcome"], found["release"]), ("installed", "0.2.0"), found)
        self.assertEqual((tried, system.ended), ([[], []], [[80]]), "stopped at the second sweep, then upgraded")
        self.assertIn("the upgrade is run once more", log.read_text(encoding="utf-8"))
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["cad.exe"])
        # Refused again: no third run, and the failure is the installer's own word.
        self.installed, self.serving = "0.1.0", "0.1.0"
        tried.clear()

        def refused(command, timeout):
            if command[:3] == ["uv", "tool", "upgrade"]:
                tried.append(1)
                return 2, denied
            return run(command, timeout)

        with mock.patch.object(helper, "WINDOWS", True), mock.patch.object(helper.os, "getpid", return_value=60):
            found = helper.switch({**self.told, "spare": []}, refused, helper.Log(None), system=FakeWindows({}))
        self.assertEqual((found["outcome"], found["cause"], found["restored"], len(tried)), ("failed", "denied", True, 2))
        # Elsewhere a refused file is no process's doing: one run.
        self.installed, self.serving = "0.1.0", "0.1.0"
        tried.clear()
        with mock.patch.object(helper, "WINDOWS", False):
            found = helper.switch({**self.told, "spare": []}, refused, helper.Log(None), system=FakeWindows({}))
        self.assertEqual((found["cause"], len(tried)), ("denied", 1))

    def test_on_windows_a_spared_starter_running_the_environment_s_own_cad_exe_never_holds_the_upgrade_back(self):
        """Something started the server by the environment's own ``Scripts\\cad.exe`` (the MCP transport does,
        ``cad._mcp.stdio.transport.installed``), and the start became the update: that command is spared and runs the file uv
        deletes, which Windows refuses (``Access is denied``, seen on a VM). It is moved aside before uv runs, as
        Windows lets a running program be renamed: uv finds none to delete and writes the new one; the one moved
        aside goes, or stays for the tidying where it still runs."""
        scripts, folder = self.prefix / "Scripts", self.tmp / "bin"
        scripts.mkdir()
        folder.mkdir()
        own = scripts / "cad.exe"
        own.write_bytes(b"old launcher")
        (folder / "cad.exe").write_bytes(b"old launcher")
        starter = {70: (1, str(own)), 71: (70, str(scripts / "python.exe")), 72: (71, r"C:\uv\python\python.exe")}
        system = FakeWindows(dict(starter))
        upgrade, seen = self.cad, {}

        def run(command, timeout):
            if command == ["uv", "tool", "dir", "--bin"]:
                return 0, f"{folder}\n"
            if command[:3] == ["uv", "tool", "upgrade"]:
                seen["own at the upgrade"] = sorted(path.name for path in scripts.iterdir())
                if own.exists():  # what Windows does to the program a running process runs
                    return 2, "error: Failed to upgrade cad\n  Caused by: failed to remove file " \
                              "`Scripts/cad.exe`: Access is denied. (os error 5)\n"
                own.write_bytes(b"new launcher")  # uv writes the new release's
            return upgrade(command, timeout)

        log = self.tmp / "switch.log"
        with mock.patch.object(helper, "WINDOWS", True), mock.patch.object(helper.os, "getpid", return_value=60):
            found = helper.switch({**self.told, "spare": [70, 71, 72]}, run, helper.Log(log), system=system)
        self.assertEqual((found["outcome"], found["release"]), ("installed", "0.2.0"), found)
        self.assertEqual(seen["own at the upgrade"], [".cad-60.exe.old"], "moved aside before uv ran")
        self.assertEqual(system.ended, [], "the starter spared, as before")
        self.assertEqual(own.read_bytes(), b"new launcher", "uv's new one kept")
        self.assertEqual(sorted(path.name for path in scripts.iterdir()), ["cad.exe"], "the one moved aside removed")
        self.assertEqual((folder / "cad.exe").read_bytes(), b"new launcher", "the bin one: the environment's new one")
        self.assertIn(f"{own} moved aside", log.read_text(encoding="utf-8"))

    def test_the_environment_s_own_command_is_put_back_where_the_installer_wrote_none_and_kept_where_it_runs(self):
        own = self.tmp / "Scripts" / "cad.exe"
        own.parent.mkdir()
        own.write_bytes(b"old launcher")
        log = helper.Log(None)
        self.assertIsNone(helper.own_back(own, None, log), "nothing moved: nothing to do")
        moved = helper.aside(own, log)
        self.assertIsNone(helper.own_back(own, moved, log), "uv failed before writing one: put back")
        self.assertEqual((own.read_bytes(), moved.exists()), (b"old launcher", False))
        moved = helper.aside(own, log)
        own.write_bytes(b"new launcher")
        self.assertIsNone(helper.own_back(own, moved, log), "uv wrote the new one: the old one removed")
        self.assertEqual((own.read_bytes(), moved.exists()), (b"new launcher", False))
        moved = helper.aside(own, log)
        own.write_bytes(b"newer launcher")
        with mock.patch.object(helper.os, "unlink", side_effect=PermissionError(13, "in use")):
            self.assertEqual(helper.own_back(own, moved, log), moved, "still run by a process: left for the tidying")
        self.assertEqual(own.read_bytes(), b"newer launcher")

    def test_where_the_win32_api_cannot_list_the_processes_powershell_does(self) -> None:
        """``listed``: PowerShell's ``Get-CimInstance Win32_Process`` read as the Toolhelp snapshot is, one process (an
        object, not a list) too; None where it fails or says no JSON. ``Windows.processes`` takes it where the snapshot
        raises, and raises that error where PowerShell cannot say either."""
        many = '[{"ProcessId":4,"ParentProcessId":0,"ExecutablePath":null},' \
               '{"ProcessId":50,"ParentProcessId":4,"ExecutablePath":"C:\\\\cad\\\\Scripts\\\\python.exe"}]'
        self.assertEqual(helper.listed(lambda command, timeout: (0, many)),
                         {4: (0, None), 50: (4, "C:\\cad\\Scripts\\python.exe")})
        self.assertEqual(helper.listed(lambda command, timeout: (0, '{"ProcessId":7,"ParentProcessId":1}')), {7: (1, None)})
        for said in ((1, "powershell: not found"), (0, "not json"), (0, '"text"'), (None, "FileNotFoundError: x")):
            with self.subTest(said=said):
                self.assertIsNone(helper.listed(lambda command, timeout, said=said: said))
        system = helper.Windows.__new__(helper.Windows)  # no kernel32 here
        system.snapshot = mock.Mock(side_effect=OSError(5, "Access is denied"))
        with mock.patch.object(helper, "listed", return_value={7: (1, None)}):
            self.assertEqual(system.processes(), {7: (1, None)})
        with mock.patch.object(helper, "listed", return_value=None), self.assertRaises(OSError):
            system.processes()

    def test_the_installer_s_first_error_is_why_it_failed(self) -> None:
        """``why``: the first ``error:`` line, the ``Caused by:`` lines under it, and before it each warning that names
        a file; with no ``error:`` line, the last line. ``cause_of`` reads the same, and all it printed where the
        first error names no cause it knows (pip's network warnings before its ``ERROR: Could not find``)."""
        said = ("Resolved 1 package\nwarning: something else entirely\nwarning: failed to remove file `a.pyd` (os "
                "error 32)\nerror: first\n  Caused by: deeper\nnot a cause\nerror: rollback\n")
        self.assertEqual(helper.why(said), "warning: failed to remove file `a.pyd` (os error 32) error: first "
                                           "Caused by: deeper")
        self.assertEqual(helper.why("  × No solution found\n  ╰─▶ Because cad==9 is not\n"), "╰─▶ Because cad==9 is not")
        self.assertEqual((helper.why(""), helper.first_error("no error here")), ("", ""))
        self.assertLessEqual(len(helper.why("error: " + "x" * 5000)), 1000)
        self.assertEqual(helper.cause_of(2, "error: Failed to fetch: `https://pypi.org/simple/cad/`\n  Caused by: "
                                            "tcp connect error\nerror: Failed to remove `RECORD`: Access is denied. "
                                            "(os error 5)\n"), "network", "the first error's, not the rollback's")
        pip = [said for cause, _code, said in CauseTest.SAID if cause == "network" and said.startswith("WARNING")][0]
        self.assertEqual(helper.cause_of(1, pip), "network", "all it printed where the first error tells nothing")

    @unittest.skipIf(os.name == "nt", "a link, as uv makes the command elsewhere than on Windows")
    def test_the_bin_command_a_failed_upgrade_took_out_is_linked_again(self) -> None:
        """uv takes the tool's commands out before it installs the release, and a run that fails after (a dist-info
        left without its RECORD) leaves none (measured, uv 0.11): the person's ``cad`` would be gone. The moment uv returns, it is a link to the environment's own again."""
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        own = self.prefix / "bin" / "cad"
        own.parent.mkdir()
        own.write_text("#!/bin/sh\n", encoding="utf-8")
        (self.bin / "cad").symlink_to(own)
        self.upgrade = (1, "error: Failed to upgrade cad\n  Caused by: failed to open file `RECORD`")
        cad = self.cad

        def run(command, timeout):
            if command[:3] == ["uv", "tool", "upgrade"]:
                (self.bin / "cad").unlink(missing_ok=True)
            return cad(command, timeout)

        found = helper.update(self.told, run=run, mark=self.phases.append)
        self.assertEqual((found["outcome"], found["restored"]), ("failed", True), found)
        self.assertEqual(os.readlink(self.bin / "cad"), str(own), "the release before runs again, by its command")
        # A link that is there is left as it is; a folder that is not there gets none, and the update goes on.
        self.upgrade = (0, "Updated cad v0.1.0 -> v0.2.0\n")
        self.assertEqual(helper.update(self.told, run=cad, mark=self.phases.append)["outcome"], "installed")
        self.assertEqual(os.readlink(self.bin / "cad"), str(own))
        self.installed, self.bin = "0.1.0", self.tmp / "elsewhere"
        self.assertEqual(helper.update(self.told, run=run, mark=self.phases.append)["outcome"], "installed")
        self.assertFalse(self.bin.exists())

    def test_the_moved_aside_command_is_put_back_where_none_can_be_copied(self) -> None:
        folder = self.tmp / "bin"
        folder.mkdir()
        command = folder / "cad.exe"
        command.write_bytes(b"old launcher")
        log = helper.Log(None)
        moved = helper.aside(command, log)
        self.assertEqual((moved.name, command.exists()), (f".cad-{os.getpid()}.exe.old", False))
        self.assertIsNone(helper.command_back(command, moved, self.prefix, log), "no Scripts/cad.exe to copy")
        self.assertEqual((command.read_bytes(), moved.exists()), (b"old launcher", False), "put back as it was")
        self.assertIsNone(helper.aside(command.with_name("none.exe"), log), "none there: nothing moved")

    def test_on_windows_the_processes_stopped_spare_those_waiting_and_are_looked_for_again(self) -> None:
        env, folder, base_python = self.tmp / "uv" / "tools" / "cad", self.tmp / ".local" / "bin", self.tmp / "py"
        command = folder / "cad.exe"
        scripts = env / "Scripts"
        table = {10: (1, str(folder / "cad.exe")), 11: (10, str(scripts / "python.exe")),  # `cad update`, waiting
                 12: (11, str(base_python)),
                 20: (1, str(self.tmp / "uv" / "cache" / "python.exe")), 21: (20, str(base_python)),  # this worker
                 30: (1, str(folder / ".cad-4.exe.old")),  # a command an earlier update moved aside, still running
                 31: (1, str(env / "Lib" / "site-packages" / "cad_ccx" / "ccx.exe")),
                 32: (31, str(self.tmp / "child.exe")),
                 40: (1, str(folder / "ruff.exe")), 41: (1, None), 43: (1, str(env) + "-other" + os.sep + "x.exe")}
        system = FakeWindows(table, later={42: (1, str(scripts / "cad.exe"))})
        log = helper.Log(str(self.tmp / "log"))
        with mock.patch.object(helper.os, "getpid", return_value=21):
            helper.stop_environment(env, command, [12], log, system)
        self.assertEqual(system.ended, [[30, 31], [42]], "looked for again until none is left")
        self.assertEqual(system.watched[0], [32], "what an ended one started directly, waited for")
        self.assertIn("stopped the processes running from cad's environment: 30", Path(self.tmp / "log").read_text(encoding="utf-8"))
        # Nothing found: nothing ended; a failing call never stops the update.
        quiet = FakeWindows({40: (1, str(folder / "ruff.exe"))})
        helper.stop_environment(env, command, [], log, quiet)
        self.assertEqual(quiet.ended, [])
        broken = mock.Mock(processes=mock.Mock(side_effect=OSError(5, "Access is denied")))
        helper.stop_environment(env, command, [], log, broken)
        self.assertIn("could not be stopped: OSError", Path(self.tmp / "log").read_text(encoding="utf-8"))

    def test_it_refuses_to_run_from_the_environment_it_would_replace(self) -> None:
        """The worker runs from the release in uv's cache: one run from the installed environment itself (its
        ``sys.prefix`` the tool's) changes nothing and says so; the hand-over of the bridge, which finds the release
        there already, is no switch and runs as before."""
        with mock.patch.object(sys, "prefix", str(self.prefix)):
            found = self.update()
            self.assertEqual((found["outcome"], found["cause"], self.ran, self.calls),
                             ("failed", "helper_start", [], []), found)
            self.assertIn("runs from the environment it would replace", found["detail"])
            self.installed = "0.2.0"
            self.assertEqual(self.update()["outcome"], "current", "the bridge's hand-over: nothing to replace")

    def test_the_processes_the_switch_spares_have_loaded_nothing_compiled_when_uv_runs(self) -> None:
        """On Windows the switch leaves three processes of the environment running while uv upgrades it (``spared``):
        the ``cad update`` that waits on the worker, a ``cad server start`` standing by for the next viewer, and the
        hourly check that began it (``update_check``). A compiled module one of them had loaded (numpy's or Pillow's ``.pyd``)
        could not be deleted, and would stop uv midway where that package changes. Each runs here by its real command
        (``cad._cli.main``, ``update_check.main``) up to the moment the worker runs uv -- ``cad update`` waiting
        on it (``update.look``), ``cad server start`` standing by for the next server (``auto_update.leaving``), the
        check beginning the update (``auto_update.trigger``) -- with the server, the update's own steps and uv out of
        the picture, and says which compiled modules it has loaded from the environment's site-packages: none."""
        from tests.python.support.paths import SOURCE_PATH

        engine = Path(tempfile.mkdtemp(prefix="eng-"))
        self.addCleanup(shutil.rmtree, engine, ignore_errors=True)
        for spared in ("update", "start", "check"):
            with self.subTest(spared):
                done = subprocess.run([sys.executable, "-c", SPARED, spared], capture_output=True, text=True,
                                      timeout=120, cwd=str(self.tmp),
                                      env={**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_RUNTIME_DIR": str(engine),
                                           "CAD_STATE_DIR": str(self.tmp / "state"), "CAD_UPDATE_CHECK": "0"})
                self.assertEqual((done.returncode, done.stdout.strip().splitlines()[-1:]), (0, ["[]"]),
                                 done.stdout + done.stderr)

    def test_the_worker_runs_as_a_module_of_the_environment_and_keeps_its_outcome(self) -> None:
        """A real process, as the trigger starts it, with an engine folder of its own: uv not there, so nothing is
        upgraded, nothing runs after, and the record says so."""
        state = self.tmp / "state"
        record = state / auto_update.RECORD
        state.mkdir()
        record.write_text(json.dumps({"release": "0.2.0", "at": 1.0, "outcome": "underway"}), encoding="utf-8")
        told = {**self.told, "record": str(record), "log": str(state / auto_update.LOG),
                "uv": str(self.tmp / "no-such-uv"), "cad": str(self.tmp / "no-such-cad"), "from": "0.0.1",
                "target": "99.0.0"}  # newer than the tests' own environment holds
        from tests.python.support.paths import SOURCE_PATH

        done = subprocess.run([sys.executable, "-P", "-m", "cad_server._internal.auto_update_helper", json.dumps(told)],
                              capture_output=True, text=True, timeout=120, cwd=str(self.tmp),
                              env={**os.environ, "CAD_STATE_DIR": str(state), "PYTHONPATH": SOURCE_PATH,
                                   "CAD_RUNTIME_DIR": str(self.tmp / "engine"),
                                   # No systemd-run to find: where the tests run in a service's control group, the
                                   # worker stays in it and this process is the worker (``helper.leave``).
                                   "PATH": str(self.tmp)})
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual((found["outcome"], found["cause"], found["at"]), ("failed", "broken", 1.0))
        self.assertIn("$ " + str(self.tmp / "no-such-uv"), (state / auto_update.LOG).read_text(encoding="utf-8"))

    def test_a_worker_that_raises_keeps_the_attempt_underway_marked_as_its_crash_and_logs_why(self) -> None:
        record = Path(self.told["record"])
        kept = {"release": "0.2.0", "at": 1.0, "beat": 1.0, "outcome": "underway", "phase": "switching"}
        record.write_text(json.dumps(kept), encoding="utf-8")
        with mock.patch.object(helper, "update", side_effect=KeyError("requirement")):
            helper.main(self.told)
        found = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual({**found, "beat": 1.0}, {**kept, "cause": "helper_crash", "detail": "KeyError: 'requirement'",
                                                  "phase": "waiting"},
                         "waiting from its first moment, whatever an earlier release's claim kept")
        self.assertIn("the worker stopped with an error", Path(self.told["log"]).read_text(encoding="utf-8"))
        self.assertEqual(auto_update.event({**found, "at": 0.0, "beat": 0.0})["cause"], "helper_crash")

    def test_the_phase_is_kept_by_the_beat_and_never_written_over_another_attempt_s(self) -> None:
        record = Path(self.told["record"])
        kept = {"release": "0.2.0", "at": 1.0, "beat": 1.0, "outcome": "underway", "phase": "switching"}
        record.write_text(json.dumps(kept), encoding="utf-8")
        beat = helper.Beat(self.told, every=3600)
        self.addCleanup(beat.stop)
        beat.mark()
        self.assertGreater(json.loads(record.read_text(encoding="utf-8"))["beat"], 1.0)
        record.write_text(json.dumps({**kept, "at": 2.0}), encoding="utf-8")
        beat.mark("switching")
        self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["beat"], 1.0, "another attempt's")

    def record(self, **fields) -> dict:
        """The attempt's record as the claim keeps it, underway (``auto_update._claim``)."""
        kept = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 1.0, "beat": 1.0, "tries": 1,
                "outcome": "underway", "phase": "switching", "installer": "uv", "asked": False, **fields}
        Path(self.told["record"]).write_text(json.dumps(kept), encoding="utf-8")
        return kept

    def kept(self) -> dict:
        return json.loads(Path(self.told["record"]).read_text(encoding="utf-8"))

    def test_the_last_write_keeps_a_person_s_ask_made_meanwhile(self) -> None:
        self.record(asked=True)
        with mock.patch.object(helper, "update", return_value={"release": "0.2.0", "at": 1.0, "outcome": "failed",
                                                               "asked": False}):
            helper.main({**self.told, "log": None})
        self.assertEqual(self.kept(), {"release": "0.2.0", "at": 1.0, "outcome": "failed", "asked": True})
        self.record(at=2.0)
        with mock.patch.object(helper, "update", return_value={"release": "0.2.0", "at": 1.0, "outcome": "failed"}):
            helper.main({**self.told, "log": None})
        self.assertEqual(self.kept()["at"], 2.0, "never over another attempt's record")

    def test_every_write_of_the_record_holds_the_state_folder_s_lock(self) -> None:
        """The record's read-change-write by the beat and the last write, each under the state folder's lock
        (``file_lock.state``, the claim's): what another process changed in between is never written back over."""
        from cad._state import file_lock

        lock = Path(self.told["record"]).parent / file_lock.STATE_LOCK
        held: list[bool] = []

        def keep(path, record):
            with file_lock.attempt(lock) as free:
                held.append(not free)
            Path(path).write_text(json.dumps(record), encoding="utf-8")

        with mock.patch.object(helper, "keep", side_effect=keep):
            self.record()
            beat = helper.Beat(self.told, every=3600)
            self.addCleanup(beat.stop)
            beat.mark("switching")
            with mock.patch.object(helper, "update", return_value={"release": "0.2.0", "at": 1.0, "outcome": "failed"}):
                helper.main({**self.told, "log": None})
        self.assertEqual(held, [True, True, True], "the beat, the worker's own first beat, the last write")

    def test_a_lock_that_cannot_be_taken_never_ends_the_attempt(self) -> None:
        """Where the state folder's lock cannot be taken (its file refused, the system's lock call failing), each write
        of the record is made without it (``helper.held``): the worker never dies of its record."""
        with mock.patch("cad._state.file_lock.state", side_effect=OSError(13, "Permission denied")):
            self.record()
            beat = helper.Beat(self.told, every=3600)
            self.addCleanup(beat.stop)
            beat.mark("switching")
            self.assertGreater(self.kept()["beat"], 1.0, "a beat written")
            with mock.patch.object(helper, "update", return_value={"release": "0.2.0", "at": 1.0, "outcome": "failed"}):
                helper.main({**self.told, "log": None})
            self.assertEqual(self.kept(), {"release": "0.2.0", "at": 1.0, "outcome": "failed"})

    def test_a_range_an_earlier_release_wrote_that_caps_the_major_is_replaced_by_installing_cad_over_it_in_place(self):
        """cad holds no major back, and ``uv tool upgrade cad`` keeps to uv's record: where uv built a release a major
        up and the record still carries the cap 0.11.12 to 0.11.18 wrote (``cad>=X,<N``, ``cad<N``), the upgrade
        leaves cad where it is, and the worker installs cad over the record in place (``uv tool install --upgrade
        cad``), which writes ``cad`` alone: an upgrade as any, nothing removed, no phase of its own. A range of the
        person's own (anything else) is kept: the attempt ends ``current`` and says a range holds it."""
        receipt = self.prefix / "uv-receipt.toml"
        over = ["uv", "tool", "install", "--upgrade", "--managed-python", "--python", "3.14", "cad"]
        self.assertEqual(helper.uncapping(self.told), over)
        upgrade, refused = self.cad, [None]

        def run(command, timeout):
            if command[:3] == ["uv", "tool", "upgrade"] and command[3] == "cad":  # uv keeps to its record
                self.ran.append(list(command))
                return 0, "Nothing to upgrade\n"
            if command == over:  # the record replaced, the newest taken, where the environment is
                self.ran.append(list(command))
                if refused[0]:
                    return refused[0]
                self.installed = self.newest
                receipt.write_text('[tool]\nrequirements = [{ name = "cad" }]\n', encoding="utf-8")
                return 0, "Installed 1 executable: cad\n"
            return upgrade(command, timeout)

        self.newest, self.starts["1.0.0"] = "1.0.0", True
        told = {**self.told, "target": "1.0.0", "wanted": "1.0.0"}
        for written in ('[{ name = "cad", specifier = ">=0.1.0, <1" }]', '[{ name = "cad", specifier = "<1" }]',
                        '["cad<1"]', '[{ name = "cad", specifier = "<1,>=0.1.0" }]'):
            with self.subTest(written=written):
                receipt.write_text(f"[tool]\nrequirements = {written}\n", encoding="utf-8")
                self.assertTrue(auto_update.capped(self.prefix))
                self.installed, self.serving = "0.1.0", "0.1.0"
                self.ran.clear(), self.phases.clear()
                found = helper.update(told, run=run, mark=self.phases.append)
                self.assertEqual((found["outcome"], found["release"], found["started"]),
                                 ("installed", "1.0.0", "started the cad server (cad 1.0.0)"), found)
                self.assertEqual(self.ran, [["uv", "tool", "upgrade", "cad"], over, ["cad", "server", "start"]],
                                 "no server of the release before in between, and cad never installed again whole")
                self.assertNotIn("repairing", self.phases, "an upgrade as any: nothing leaves the environment")
                self.assertFalse(auto_update.capped(self.prefix))
        # The person's own range, a pin, no range, another package first: kept, and said.
        for written in ('[{ name = "cad", specifier = "<0.13" }]', '[{ name = "cad", specifier = ">=0.1.0, <1, !=0.5.0" }]',
                        '[{ name = "cad", specifier = "==0.1.0" }]', '[{ name = "cad" }]', '["cad"]',
                        '[{ name = "other", specifier = "<1" }, { name = "cad" }]', "not toml ["):
            with self.subTest(kept=written):
                receipt.write_text(f"[tool]\nrequirements = {written}\n", encoding="utf-8")
                self.assertFalse(auto_update.capped(self.prefix))
        # The person's range that leaves the release out is read from the record before anything is stopped: the
        # viewer runs on, nothing is upgraded, and the attempt holds the release back (``held``).
        receipt.write_text('[tool]\nrequirements = [{ name = "cad", specifier = "<0.13" }]\n', encoding="utf-8")
        self.installed, self.serving = "0.1.0", "0.1.0"
        self.ran.clear(), self.calls.clear(), self.phases.clear()
        found = helper.update(told, run=run, mark=self.phases.append)
        self.assertEqual((found["outcome"], found["cause"], found["release"], self.commands(), self.calls,
                          self.serving), ("current", "held", "0.1.0", [], [], "0.1.0"), found)
        self.assertEqual(found["detail"], "cad 0.1.0 is the newest release this install takes: uv's record of it asks "
                                          "for cad<0.13, which leaves cad 1.0.0 out, and nothing was changed")
        self.assertNotIn("switching", self.phases)
        # A range it cannot read (a pre-release in it) is the upgrade's to find out: held all the same, after it.
        receipt.write_text('[tool]\nrequirements = [{ name = "cad", specifier = "<0.13.0rc1" }]\n', encoding="utf-8")
        self.installed, self.serving = "0.1.0", "0.1.0"
        self.ran.clear()
        found = helper.update(told, run=run, mark=self.phases.append)
        self.assertEqual((found["outcome"], found["cause"], self.commands()),
                         ("current", "held", ["tool upgrade cad", "server start"]), found)
        self.assertIn("a range in uv's record of the install, or its Python, holds it back", found["detail"])
        # Nothing newer was built: a cap changes nothing.
        capped = '[tool]\nrequirements = [{ name = "cad", specifier = "<1" }]\n'
        receipt.write_text(capped, encoding="utf-8")
        self.installed, self.serving, self.newest = "0.1.0", "0.1.0", "0.1.0"
        self.ran.clear()
        helper.update({**self.told, "target": "0.1.0", "wanted": "0.1.0"}, run=run, mark=self.phases.append)
        self.assertNotIn(over, self.ran)
        # uv refuses the install over the record and leaves cad whole: the release before runs, a failure restored.
        self.installed, self.serving, self.newest = "0.1.0", "0.1.0", "1.0.0"
        refused[0] = (2, "error: Failed to fetch: `https://pypi.org/simple/cad/`")
        self.ran.clear()
        found = helper.update(told, run=run, mark=self.phases.append)
        self.assertEqual((found["outcome"], found["restored"], self.serving), ("failed", True, "0.1.0"), found)
        self.assertNotIn("tool install --force --managed-python", self.commands())

    def test_a_log_that_cannot_be_written_never_stops_the_update(self) -> None:
        found = self.update(log=str(self.tmp / "no" / "such" / "folder" / "auto-update.log"))
        self.assertEqual(found["outcome"], "installed")

    def test_where_no_cad_runs_the_worker_installs_it_again_whole_once_nothing_of_it_runs(self) -> None:
        """The repair, the worker's own: the record's phase ``repairing`` first, on which the processes the switch
        spared leave the environment (``cad update`` says so and ends), waited for; then every process of it stopped,
        sparing none, and ``uv tool install --force cad`` (never one release): cad at the newest release, its server
        started."""
        self.midway, self.upgrade = True, (2, "error: (os error 32)")
        python = str(self.prefix / "Scripts" / "python.exe")
        system = FakeWindows({10: (1, python), 11: (1, python)})
        looks, cad = [], self.cad

        def gone(_seconds):  # `cad update` (10) leaves once the record says `repairing`; 11 never does
            looks.append(list(self.phases))
            system.table.pop(10, None)

        def run(command, timeout):
            if command[:4] == ["uv", "tool", "install", "--force"]:
                installs.append(list(system.ended))
            return cad(command, timeout)

        installs: list = []
        log = helper.Log(self.told["log"])
        with mock.patch.object(helper, "WINDOWS", True):
            back, _said = helper.reinstall({**self.told, "spare": [10]}, run, log, command=None, wanted=True,
                                           mark=self.phases.append, system=system, sleep=gone)
        self.assertEqual((back, self.phases, looks), ("0.2.0", ["repairing"], [["repairing"]]),
                         "the record said so first, then the spared one was waited for")
        self.assertEqual(installs, [[[11]]], "the one left stopped, sparing none, before the install")
        system = FakeWindows({10: (1, python)})
        with mock.patch.object(helper, "WINDOWS", True):
            helper.reinstall({**self.told, "spare": [10]}, run, log, command=None, wanted=True, mark=self.phases.append,
                             system=system, seconds=0.0, sleep=gone)
        self.assertEqual(system.ended, [[10]], "one still there past the wait: stopped")
        self.assertIn("still ran from cad's environment after 0 s", Path(self.told["log"]).read_text(encoding="utf-8"))
        # Through the whole update: the upgrade fails midway, the install again mends it.
        self.ran.clear()
        self.installed, self.phases[:] = "0.1.0", []
        found = self.update()
        self.assertIn(["uv", "tool", "install", "--force", "--managed-python", "--python", "3.14", "cad"], self.ran)
        self.assertEqual(self.phases[-1], "repairing")
        self.assertEqual((found["release"], found["outcome"], found["started"]),
                         ("0.2.0", "installed", "started the cad server (cad 0.2.0)"), found)
        self.assertIn('installed again by `uv tool install --force --managed-python --python 3.14 cad` after: ',
                      found["detail"])
        # Where it brings back the release before alone, that is a failure that restored it.
        self.installed, self.newest = "0.1.0", "0.1.0"
        found = self.update()
        self.assertEqual((found["outcome"], found["cause"], found["restored"]), ("failed", "in_use", True), found)


class FakeWindows:
    """Windows' process calls as ``auto_update_helper.stop_environment`` makes them: ``table`` the processes
    (``{pid: (parent, program)}``), ``later`` those that start once the first are ended; what was ended and waited
    for, kept."""

    def __init__(self, table, later=None, folder=None):
        self.table, self.later, self.ended, self.watched, self.looks = dict(table), dict(later or {}), [], [], []
        self.folder = folder  # uv's bin folder: at each look, whether its cad.exe is there

    def processes(self):
        if self.folder is not None:
            self.looks.append((self.folder / "cad.exe").exists())
        return dict(self.table)

    def end(self, ending, watched, seconds):
        self.ended.append(list(ending))
        self.watched.append(list(watched))
        for pid in [*ending, *watched]:
            self.table.pop(pid, None)
        self.table.update(self.later)
        self.later = {}
        return []


class CauseTest(unittest.TestCase):
    """Why a build did not end well, one word (``auto_update_helper.CAUSES``), told from uv's own words, as it
    printed them, and from the system's own message for an error, as uv and Python wrap it on Windows."""

    # (the cause, the installer's exit status, all it printed)
    SAID = (
        ("no_release", 1, "  × No solution found when resolving dependencies:\n"
                          "  ╰─▶ Because only cad==0.1.0 is available and you require cad>=0.5.0,<1, we\n"
                          "      can conclude that your requirements are unsatisfiable.\n"),
        ("no_release", 1, "  × No solution found when resolving dependencies:\n"
                          "  ╰─▶ Because cad was not found in the package registry and you require\n"
                          "      cad>=0.5.0,<1, we can conclude that your requirements are unsatisfiable.\n"),
        ("python", 1, "  × No solution found when resolving dependencies:\n"
                      "  ╰─▶ Because only cad==0.2.0 is available and cad==0.2.0 requires Python\n"
                      "      >=3.99, we can conclude that cad==0.2.0 cannot be used.\n"
                      "      And because you require cad==0.2.0, we can conclude that your\n"
                      "      requirements are unsatisfiable.\n"),
        ("python", 1, "upgrading cad...\nERROR: Package 'cad' requires a different Python: 3.13.18 not in '>=3.99'\n"
                      "'/home/me/.local/pipx/venvs/cad/bin/python -m pip --no-input install --upgrade cad>=0.2.0,<1\n"
                      "cad -q' failed\n"),
        ("platform", 1, "  × No solution found when resolving dependencies:\n"
                        "  ╰─▶ Because only cad==0.3.0 is available and cad==0.3.0 has no wheels with a\n"
                        "      matching Python implementation tag (e.g., `cp313`), we can conclude that\n"
                        "      cad==0.3.0 cannot be used.\n"
                        "      And because you require cad==0.3.0, we can conclude that your\n"
                        "      requirements are unsatisfiable.\n\n"
                        "hint: You require CPython 3.13 (`cp313`), but we only found wheels for `cad` (v0.3.0) with "
                        "the following Python implementation tag: `cp399`"),
        ("offline", 1, "  × No solution found when resolving dependencies:\n"
                       "  ╰─▶ Because cad was not found in the cache and you require cad>=0.5.0,<1, we\n"
                       "      can conclude that your requirements are unsatisfiable.\n\n"
                       "hint: Packages were unavailable because the network was disabled. When the network is "
                       "disabled, registry packages may only be read from the cache."),
        ("network", 2, "error: Failed to fetch: `https://pypi.org/simple/cad/`\n"
                       "  Caused by: error sending request for url (https://pypi.org/simple/cad/)\n"
                       "  Caused by: client error (Connect)\n  Caused by: tcp connect error\n"
                       "  Caused by: Connection refused (os error 111)\n"),
        ("network", 2, "error: Failed to fetch: `https://pypi.org/simple/cad/`\n"
                       "  Caused by: error sending request for url (https://pypi.org/simple/cad/)\n"
                       "  Caused by: client error (Connect)\n  Caused by: tunnel error: unsuccessful\n"),
        ("network", 2, "error: Failed to fetch: `https://pypi.org/simple/cad/`\n"
                       "  Caused by: error sending request for url (https://pypi.org/simple/cad/)\n"
                       "  Caused by: client error (Connect)\n"
                       "  Caused by: invalid peer certificate: Other(OtherError(CaUsedAsEndEntity))\n"),
        ("network", 1, "WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) after "
                       "connection broken by 'NewConnectionError('<pip._vendor.urllib3.connection.HTTPConnection "
                       "object at 0x7fd5495a5160>: Failed to establish a new connection: [Errno 111] Connection "
                       "refused')': /simple/cad/\nERROR: Could not find a version that satisfies the requirement "
                       "cad<1,>=0.5.0 (from versions: none)\n"
                       "ERROR: No matching distribution found for cad<1,>=0.5.0\n"),
        ("disk_full", 2, "Resolved 1 package in 2ms\nerror: failed to write to file "
                         "`/home/me/.local/share/uv/tools/cad/bin/activate_this.py`: No space left on device (os "
                         "error 28)\n"),
        ("disk_full", 2, "error: failed to write to file `C:\\Users\\me\\AppData\\Roaming\\uv\\tools\\cad\\Lib\\"
                         "site-packages\\cad-0.2.0.dist-info\\RECORD`: There is not enough space on the disk. (os "
                         "error 112)\n"),
        ("disk_full", 1, "ERROR: Could not install packages due to an OSError: [Errno 28] No space left on device\n"),
        ("in_use", 2, "Installed 1 package in 3.20s\nerror: Failed to install entrypoint\n"
                      "  Caused by: failed to remove file `C:\\Users\\me\\.local\\bin\\cad.exe`: The process cannot "
                      "access the file because it is being used by another process. (os error 32)\n"),
        ("in_use", 1, "ERROR: Could not install packages due to an OSError: [WinError 32] The process cannot access "
                      "the file because it is being used by another process: 'C:\\\\Users\\\\me\\\\pipx\\\\venvs\\\\cad"
                      "\\\\Scripts\\\\cad.exe'\n"),
        ("denied", 2, "error: failed to remove directory `C:\\Users\\me\\AppData\\Roaming\\uv\\tools\\cad\\Lib\\"
                      "site-packages\\cad_server`: Access is denied. (os error 5)\n"),
        ("denied", 1, "ERROR: Could not install packages due to an OSError: [WinError 5] Access is denied: "
                      "'C:\\\\Users\\\\me\\\\pipx\\\\venvs\\\\cad\\\\Lib\\\\site-packages\\\\cad_server'\n"),
        ("denied", 2, "error: failed to create directory `/opt/uv/tools/cad`: Permission denied (os error 13)\n"),
        ("unknown", 1, "error: something nobody has seen before\n"),
        ("unknown", 1, ""),
    )

    def test_each_cause_the_installer_s_words_tell(self) -> None:
        for cause, code, said in self.SAID:
            with self.subTest(cause=cause, said=said[:60]):
                self.assertEqual(helper.classify(code, said), cause)
        told = {word for word, _code, _said in self.SAID}
        self.assertLessEqual(told, set(helper.CAUSES))
        self.assertIsNone(helper.classify(0, "Resolved 1 package in 1ms\nChecked 1 package in 0.06ms\n"))

    def test_a_command_that_never_ended_or_never_started_is_said_from_the_system_s_error(self) -> None:
        """Through the helper's own ``run``: a program that is not there, one that outlives its time."""
        self.assertEqual(helper.classify(*helper.run([str(Path(tempfile.gettempdir()) / "no-such-uv")], 5)),
                         "no_program")
        self.assertEqual(helper.classify(*helper.run([sys.executable, "-c", "import time; time.sleep(30)"], 0.5)),
                         "timeout")

    def test_every_cause_is_said_in_plain_words(self) -> None:
        self.assertEqual(set(auto_update.SAID), set(helper.CAUSES))
        self.assertEqual(len(helper.CAUSES), len(set(helper.CAUSES)))
        self.assertEqual(auto_update.in_words("network"), "uv could not reach the package index")
        self.assertNotIn("`", auto_update.in_words("no_switch"), "the words say what is wrong; ``advice``, what to do")

    def test_every_cause_has_one_line_that_says_what_to_do(self) -> None:
        """``advice``: a line for every cause the record keeps, the same for ``cad doctor``, ``cad update`` and the line
        a cad behind says; a reinstall names the one command and no other; no line asks or exclaims."""
        retries = "cad tries again by itself; `cad update` tries now"
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"CAD_STATE_DIR": folder}):
            for word in helper.CAUSES:
                with self.subTest(word=word):
                    line = auto_update.advice(word)
                    self.assertTrue(line and "\n" not in line and "please" not in line.lower() and "!" not in line)
                    self.assertEqual(line.count("`") % 2, 0)
                    commands = re.findall(r"`([^`]+)`", line)
                    self.assertLessEqual(set(commands), {"cad update", auto_update.UV_INSTALL, auto_update.REINSTALL},
                                         line)
                    self.assertLessEqual(len(commands), 1, "one command to run, at most")
            said = {word: auto_update.advice(word) for word in helper.CAUSES}
            self.assertEqual({word for word, line in said.items() if line == retries},
                             {"network", "timeout", "no_release", "in_use", "unknown", "helper_start", "helper_crash",
                              "lost"})
            self.assertEqual(said["denied"], f"give your user write access to cad's state folder ({Path(folder)}), "
                                             f"uv's tools and uv's cache, then {retries}")
            self.assertEqual(said["disk_full"], f"free room on the disk, then {retries}")
            self.assertEqual(said["offline"], "the update follows your uv settings: change uv's offline setting, then "
                                              "`cad update`")
            self.assertEqual(said["config_index"], "the update follows your uv settings: change the package index named "
                                                   "in uv's settings, then `cad update`")
            self.assertEqual(said["broken"], "install cad again: `uv tool install --force cad`")
            self.assertEqual(said["start_failed"], "nothing to do: cad went back to the release before and takes the "
                                                   "next release when it is out; `cad update` tries this one again")
            for word in ("no_installer", "no_program"):
                self.assertEqual(said[word], f"install uv: `{auto_update.UV_INSTALL}`",
                                 "cad is whole: only uv is missing")
            command = "uv tool install --force cad"
            self.assertEqual(auto_update.advice("no_switch"), f"install cad again: `{command}`")
            self.assertEqual(auto_update.advice("python"), "the release asks for a newer Python than "
                             f"this cad was installed on: install cad again: `{command}`")
            self.assertEqual(auto_update.advice("packaged"), "run `cad update` in a terminal (PowerShell "
                             "opened from the Start menu)")
        with self.assertRaises(KeyError):
            auto_update.advice("half_made")

    def test_the_installer_s_settings_are_found_by_name_and_never_read_for_their_value(self) -> None:
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        (home / ".config" / "uv").mkdir(parents=True)
        toml = home / ".config" / "uv" / "uv.toml"
        toml.write_text('exclude-newer = "2026-01-01T00:00:00Z"\n[[index]]\nurl = "https://mirror.example/simple"\n'
                        '[pip]\nindex-url = "https://other.example/simple"\n', encoding="utf-8")
        patch = mock.patch.object(helper, "UV_SYSTEM", ())  # none of this computer's own files
        patch.start()
        self.addCleanup(patch.stop)
        environ = {"HOME": str(home), "XDG_CONFIG_DIRS": str(home / "none"), "UV_NATIVE_TLS": "1", "PATH": "/x"}
        found = helper.settings(environ, windows=False)
        self.assertEqual(found, {"config_exclude": [f"exclude-newer ({toml})"], "config_index": [f"index ({toml})"],
                                 "config_tls": ["UV_NATIVE_TLS"]})
        self.assertNotIn("mirror.example", json.dumps(found), "names, never values")
        self.assertEqual(helper.settings({**environ, "UV_NO_CONFIG": "1"}, windows=False),
                         {"config_tls": ["UV_NATIVE_TLS"]})
        toml.write_text("not toml [", encoding="utf-8")
        self.assertEqual(helper.settings({"HOME": str(home), "XDG_CONFIG_DIRS": str(home)}, windows=False), {},
                         "a file that cannot be read holds nothing known")

    def test_a_setting_explains_a_cause_only_where_its_words_fit(self) -> None:
        tls, index = {"config_tls": ["SSL_CERT_FILE"]}, {"config_index": ["UV_INDEX_URL"]}
        certificate = "Caused by: invalid peer certificate: UnknownIssuer"
        mirror = "error: Failed to fetch: `https://mirror.example/simple/cad/`\n  Caused by: tcp connect error"
        for cause, said, found, then in (
                ("network", certificate, tls, "config_tls"), ("network", "tcp connect error", tls, "network"),
                ("network", certificate, {}, "network"), ("network", mirror, index, "config_index"),
                ("network", mirror.replace("mirror.example", "pypi.org"), index, "network"),
                ("no_release", "", index, "config_index"),
                ("no_release", "", {"config_exclude": ["UV_EXCLUDE_NEWER"]}, "config_exclude"),
                ("no_release", "", {"offline": ["UV_OFFLINE"]}, "offline"), ("in_use", "", index, "in_use"),
                ("python", "", index, "python"), ("unknown", "", index, "unknown")):
            with self.subTest(cause=cause, found=found, said=said[:30]):
                self.assertEqual(helper.refine(cause, said, found), then)


class LauncherTest(unittest.TestCase):
    """uv's ``cad.exe`` runs ``python cad.exe``: the launcher, a zip, is ``sys.path[0]``, and a process that reads
    package metadata through it holds it open, which Windows will not rename. Importing the command (``cad._cli``)
    takes it off."""

    def path_after_import(self, *argv: str) -> list[str]:
        from tests.python.support.paths import SOURCE_PATH

        done = subprocess.run([sys.executable, *argv], capture_output=True, text=True, timeout=120,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_launcher_is_taken_off_the_path_and_any_other_first_entry_left(self) -> None:
        import zipfile

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, folder, ignore_errors=True)
        for name, gone in (("CAD.EXE", True), ("OTHER.EXE", False)):  # cad's launcher, in any case; another program's
            program = folder / name
            with zipfile.ZipFile(program, "w") as archive:
                archive.writestr("__main__.py", "import json, sys\nimport cad._cli\nprint(json.dumps(sys.path))\n")
            path = self.path_after_import(str(program))
            self.assertEqual(str(program) not in path, gone, name)
            if not gone:
                self.assertEqual(path[0], str(program), "another program's zip keeps its first path entry")
        first = str(folder / "bin")
        script = f"import json, sys\nsys.path.insert(0, {first!r})\nimport cad._cli\nprint(json.dumps(sys.path))"
        self.assertEqual(self.path_after_import("-c", script)[0], first)


class JoinTest(unittest.TestCase):
    """Older meets newer: a start joins a newer server, never replaces it; a newer start replaces an older one."""

    def test_a_start_finds_a_newer_server_running_and_joins_it(self) -> None:
        newer = types.SimpleNamespace(release="999.0.0", close=lambda: None)
        with mock.patch.object(client, "_connect", return_value=newer), \
                mock.patch.object(client, "sweep", side_effect=AssertionError("never stopped")), \
                mock.patch.object(client, "_spawn", side_effect=AssertionError("never started")):
            said = client.start()
        self.assertEqual(said, f"the cad server (cad 999.0.0, newer than this cad {version()}) is already running")
        older = types.SimpleNamespace(release="0.0.1", close=lambda: None)
        with mock.patch.object(client, "_connect", return_value=older), \
                mock.patch.object(client, "_sandboxed", return_value=False), \
                mock.patch.object(client, "sweep") as sweep:
            self.assertIsNone(client.make_way())
        sweep.assert_called_once_with(stop=True, seconds=client.STOP_SECONDS, leave=version())

    def test_an_older_server_still_stopping_past_the_wait_is_said_in_one_line_with_what_to_do(self) -> None:
        """A server that ends its workers may take longer to go than a start waits: it was told to stop and is on its
        way, so the start says so and what to do, never the door's path (measured on a Mac: gone seconds after a
        ten-second wait gave up; the next start worked)."""
        older = types.SimpleNamespace(release="0.0.1", close=lambda: None)
        endpoint = client.places.Endpoint(client.places.address(), client.places.lock_path())
        with mock.patch.object(client.places, "endpoints", return_value=[endpoint]), \
                mock.patch.object(client, "_answering", return_value=True), \
                mock.patch.object(client, "_note_pages"), \
                mock.patch.object(client, "_connect", return_value=older), \
                mock.patch.object(client, "_exchange"), \
                mock.patch.object(client, "_sandboxed", return_value=False), \
                mock.patch.object(client, "wait_gone", return_value=False) as waited, \
                mock.patch.object(client, "_spawn", side_effect=AssertionError("never started")):
            with self.assertRaises(ConnectionError) as refused:
                client.start()
        self.assertEqual(str(refused.exception), client.STOPPING)
        self.assertEqual(client.STOPPING, "the cad viewer of an earlier release was told to stop and is still "
                                          "stopping: run `cad viewer` again in a few seconds")
        self.assertNotIn("door", client.STOPPING)
        self.assertEqual((waited.call_args.args[0], client.STOP_SECONDS), (20.0, 20.0))
        # `cad server stop`, and cad's update, which wait longer and by their own words, still hear sweep's.
        with mock.patch.object(client.places, "endpoints", return_value=[endpoint]), \
                mock.patch.object(client, "_answering", return_value=True), \
                mock.patch.object(client, "_note_pages"), \
                mock.patch.object(client, "_connect", return_value=older), \
                mock.patch.object(client, "_exchange"), \
                mock.patch.object(client, "wait_gone", return_value=False):
            with self.assertRaises(client.StillThere) as left:
                client.sweep(stop=True, seconds=60.0)
        self.assertIn("did not exit", str(left.exception))

    def test_starts_at_once_stop_the_older_server_alone_and_join_the_one_another_of_them_started(self) -> None:
        """Starts at the same moment all find an older server; one stops it and starts this release's. Another reaches
        the server after that -- before it would tell it to stop, or while it waits for the older one to go -- and
        joins the server it finds, of this release or a newer one: never told to stop, never waited on."""
        for moment in ("before the stop", "while the older one goes"):
            for theirs in (version(), "999.0.0"):
                serving = ["0.0.1"]  # the release of the server that answers now
                stopped: list[str] = []

                def connect(*_args, **_kwargs):
                    return types.SimpleNamespace(release=serving[0], close=lambda: None)

                def sandboxed() -> bool:  # asked between the start's look at the server and its stop
                    if moment == "before the stop":
                        serving[0] = theirs
                    return False

                def exchange(connection, message, **_kwargs):
                    stopped.append(connection.release)
                    if moment == "while the older one goes":
                        serving[0] = theirs  # the other start's server answers before this one sees none
                    return {"ok": True}

                with self.subTest(moment=moment, theirs=theirs), \
                        mock.patch.object(client, "_connect", side_effect=connect), \
                        mock.patch.object(client, "_answering", return_value=True), \
                        mock.patch.object(client, "_sandboxed", side_effect=sandboxed), \
                        mock.patch.object(client, "_note_pages"), \
                        mock.patch.object(client, "_exchange", side_effect=exchange), \
                        mock.patch.object(client, "_remove_dead", return_value=[]):
                    said = client.make_way()
                    self.assertEqual(stopped, [] if moment == "before the stop" else ["0.0.1"], "the older one alone")
                    self.assertEqual(said, f"the cad server (cad {version()}) is already running" if theirs == version()
                                     else f"the cad server (cad 999.0.0, newer than this cad {version()}) is already "
                                          "running")

    def test_cad_mcp_reaches_its_release_or_a_newer_one_and_a_cad_command_its_own_alone(self) -> None:
        def answering(release):
            return mock.patch.object(client, "_connect", return_value=mock.Mock(release=release))

        with mock.patch.object(client, "RELEASE", None), mock.patch.object(client, "AT_LEAST", "0.2.0"):
            for release in ("0.2.0", "0.3.0"):
                with answering(release):
                    self.assertEqual(client.connect().release, release)
            with answering("0.1.0"), self.assertRaises(client.OtherRelease):
                client.connect()
        with mock.patch.object(client, "RELEASE", "0.2.0"), answering("0.3.0"), \
                self.assertRaises(client.OtherRelease) as said:
            client.connect()
        self.assertEqual(str(said.exception), "cad here is 0.2.0; the running viewer is 0.3.0: install cad 0.3.0")


class FailedStartTest(Case):
    def test_a_start_that_fails_says_so_and_begins_no_update(self) -> None:
        """A viewer that does not start is said so and nothing more: no update follows from it (an earlier release
        updated where its start failed; the hourly check begins one now, outside any start)."""
        from cad._cli import server

        err = io.StringIO()
        with self.feed("0.2.0"), \
                mock.patch.object(client, "start", side_effect=ConnectionError("the cad viewer did not start")), \
                mock.patch.object(auto_update, "trigger") as trigger, \
                redirect_stderr(err), redirect_stdout(io.StringIO()):
            code = server.main(["start"])
        self.assertEqual(code, 1)
        trigger.assert_not_called()
        self.assertEqual(err.getvalue().splitlines(), ["cad server start: the cad viewer did not start"])

class AskedTest(Case):
    """``cad update`` as the server judges it (``auto_update.asked``) and begins it (``begin``): PyPI asked now, and
    none of the automatic limits -- the switch, the schedule (``next_try``) -- applies."""

    def asked(self, newest: str | None) -> dict:
        """``asked`` with PyPI's answer: ``newest`` its newest release (None: out of reach)."""
        return auto_update.asked(pypi=lambda: None if newest is None else {"latest": newest})

    def test_what_it_refuses_and_what_it_answers(self) -> None:
        auto_update.change(False)
        self.assertEqual(self.asked("0.2.0"), {"ok": True, "updating": "0.2.0", "from": "0.1.0"}, "the switch off")
        self.assertEqual(self.asked("0.1.0"), {"ok": True, "newest": "0.1.0"})
        self.assertEqual(self.asked("0.0.9"), {"ok": True, "newest": "0.1.0"}, "never back")
        self.assertEqual(self.asked(None), {"ok": True, "updating": None, "from": "0.1.0"},
                         "PyPI out of reach: the upgrade runs all the same")
        with mock.patch.object(updates, "checking", return_value=False):
            self.assertEqual(self.asked("0.2.0"), {"failed": auto_update.CHECK_OFF})
        with mock.patch.object(auto_update, "find_uv", return_value=None):
            self.assertEqual(self.asked("0.2.0"), {"failed": "uv cannot be found, so no update can begin: install uv: "
                                                             f"`{auto_update.UV_INSTALL}`"})
        with mock.patch.object(sys, "prefix", str(self.tmp)):
            self.assertEqual(self.asked("0.2.0"), {"failed": auto_update.NOT_THE_TOOL})
        with mock.patch.object(updates, "pypi", return_value={"latest": "0.3.0"}) as pypi:
            self.assertEqual(auto_update.asked()["updating"], "0.3.0")
        pypi.assert_called_once_with()

    def test_a_new_major_version_is_a_release_as_any_and_a_cad_that_is_no_release_updates_none(self) -> None:
        """PyPI's newest release (not yanked: ``updates.pypi``'s), a new major version too: nothing holds it back,
        and the answer names nothing beside it."""
        self.assertEqual(self.asked("1.0.0"), {"ok": True, "updating": "1.0.0", "from": "0.1.0"})
        with mock.patch.object(cad, "__version__", "1.4.2"):
            self.assertEqual(self.asked("2.0.0"), {"ok": True, "updating": "2.0.0", "from": "1.4.2"})
            self.assertEqual(self.asked("1.4.2"), {"ok": True, "newest": "1.4.2"})
        with mock.patch.object(cad, "__version__", "0.1.0-dev.1"):
            self.assertIn("no release", self.asked("0.2.0")["failed"])

    def test_begin_starts_one_attempt_counted_as_any_and_joins_the_one_underway(self) -> None:
        with mock.patch.object(auto_update.subprocess, "Popen") as popen, \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            first = auto_update.begin("0.2.0")
            self.assertEqual((first["release"], first["outcome"], first["tries"]), ("0.2.0", "underway", 1))
            self.assertEqual(auto_update.begin("0.2.0"), first, "joined, never a second at once")
            self.assertEqual(auto_update.begin("0.2.1"), first, "an attempt of another release underway: joined too")
            self.assertEqual(popen.call_count, 1)
            auto_update._keep(self.state / auto_update.RECORD, {**first, "outcome": "failed"})
            again = auto_update.begin("0.2.0")
            self.assertEqual((again["tries"], popen.call_count), (1, 2), "begun again at once: a typed one spends no "
                                                                         "automatic try")
            self.assertEqual((auto_update.tries()["tried"], len(auto_update.tries()["recent"])), ({}, 2),
                             "counted among the day's attempts alone")
            auto_update._keep(self.state / auto_update.RECORD, {**again, "beat": again["at"] - auto_update.LOST_SECONDS})
            self.assertEqual(auto_update.begin("0.2.0")["outcome"], "underway", "its helper silent: lost, and begun "
                                                                                "again")
            self.assertEqual(popen.call_count, 3)
            auto_update._keep(self.state / auto_update.RECORD, {**again, "outcome": "failed"})
            unknown = auto_update.begin(None)
            told = json.loads(popen.call_args.args[0][-1])
            self.assertEqual((unknown["release"], told["target"], told["wanted"]), ("0.2.0", "0.2.0", "latest"),
                             "PyPI out of reach: the newest release uv built, counted as whatever is newest")
        with mock.patch.object(auto_update, "_start", side_effect=OSError("the state folder is read-only")):
            auto_update._keep(self.state / auto_update.RECORD, {**again, "outcome": "failed"})
            self.assertIsNone(auto_update.begin("0.2.0"))


class ButtonTest(Case):
    """What the viewer's update button shows (``auto_update.button``): only where cad can update itself; the release
    it is behind, a new major version's too; an attempt of this release underway; the last one's
    failure, said by its cause, until it is put away (``dismiss``) or another attempt begins."""

    def keep(self, **record) -> dict:
        found = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": 1000.0, "tries": 1, "installer": "uv",
                 "asked": False, **record}
        auto_update._keep(self.state / auto_update.RECORD, found)
        return found

    def test_where_it_shows_and_what_it_offers(self) -> None:
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertEqual(auto_update.button(), {"version": "0.1.0", "latest": "0.2.0", "state": "idle"})
            auto_update.change(False)
            self.assertEqual(auto_update.button()["latest"], "0.2.0", "automatic updates off: a person can click")
            with mock.patch.object(updates, "checking", return_value=False):  # CAD_UPDATE_CHECK=0, CI
                self.assertIsNone(auto_update.button())
            with mock.patch.object(sys, "prefix", str(self.tmp)):  # not a global install
                self.assertIsNone(auto_update.button())
            with mock.patch.object(cad, "__version__", "0.1.0-dev.1"):
                self.assertIsNone(auto_update.button())
        for latest, offered in (("0.1.0", None), ("0.0.9", None), ("0.3.0", "0.3.0"), ("1.0.0", "1.0.0")):
            with self.subTest(latest=latest), self.feed(latest):
                self.assertEqual(auto_update.button()["latest"], offered, "the newest, a new major version too")
        with self.feed(None):
            self.assertEqual(auto_update.button()["latest"], None)

    def test_an_attempt_underway_and_one_that_failed(self) -> None:
        now = time.time()
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.keep(outcome="underway", at=now)
            self.assertEqual(auto_update.button(now=now + 5),
                             {"version": "0.1.0", "latest": "0.2.0", "state": "working", "at": now, "asked": False})
            self.keep(outcome="underway", at=now, phase="switching")
            self.assertNotIn("phase", auto_update.button(now=now + 5), "one step: the button says working alone")
            self.keep(outcome="underway", at=now, **{"from": "0.0.9"})
            self.assertEqual(auto_update.button(now=now + 5)["state"], "idle",
                             "another release's attempt: the one that installed this cad, its end not written yet")
            for word, said in (("in_use", "a file of cad's was in use by another program"),
                               ("network", "uv could not reach the package index"),
                               ("config_exclude", "a setting of uv's hides newer releases (exclude-newer)")):
                with self.subTest(word=word):
                    self.keep(outcome="failed", ended=now, cause=word, at=now)
                    self.assertEqual(auto_update.button(now=now + 5),
                                     {"version": "0.1.0", "latest": "0.2.0", "state": "failed", "at": now,
                                      "asked": False, "cause": word, "said": said})
            (self.state / auto_update.LOG).write_text("$ uv tool install --upgrade cad\n", encoding="utf-8")
            self.assertEqual(auto_update.button(now=now + 5)["log"], str(self.state / auto_update.LOG),
                             "the helper's log, where there is one")
            self.keep(outcome="failed", ended=now, cause="start_failed", restored=True, at=now, asked=True)
            self.assertEqual(auto_update.button(now=now + 5)["said"], "the new release did not start, so the "
                                                                      "release before runs again")
            self.keep(outcome="underway", at=now - auto_update.RETRY_SECONDS)
            self.assertEqual(auto_update.button(now=now)["cause"], "lost", "a record a release before the beat kept")
            self.keep(outcome="underway", at=now - 3 * auto_update.HOUR, beat=now - 60)
            self.assertEqual(auto_update.button(now=now)["state"], "working", "past the hour, its helper beating")
            self.keep(outcome="underway", at=now - 3 * auto_update.HOUR, beat=now - auto_update.LOST_SECONDS)
            self.assertEqual(auto_update.button(now=now)["cause"], "lost", "its helper silent")
            self.keep(outcome="underway", at=now, cause="helper_crash")
            self.assertEqual(auto_update.button(now=now + 5)["state"], "failed", "a helper that raised")
            self.keep(outcome="installed", ended=now, release="0.2.0", at=now)
            self.assertEqual(auto_update.button(now=now + 5)["state"], "idle")
        with self.feed("0.1.0", {"0": "0.1.0"}):
            self.assertEqual(auto_update.button(now=now + 5)["state"], "idle", "no longer behind: nothing to say")
        with self.feed("0.2.0", {"0": "0.2.0"}), mock.patch.object(auto_update, "stale", return_value=True) as stale:
            self.keep(outcome="failed", ended=now, cause="network", at=now)
            self.assertEqual(auto_update.button(now=now + 5)["state"], "idle",
                             "the environment holds the release already: a click restarts the server on it")
        self.assertEqual(stale.call_args.args[0], "0.2.0")

    def test_an_automatic_attempt_waiting_for_nothing_in_use_offers_the_button_and_a_click_joins_it(self) -> None:
        """Begun by the hourly check, an attempt waits for no page in view and no command running, however long:
        meanwhile the page offers the update as before (``idle``), and a click (a person's ask) joins the attempt,
        marking it ``asked``, so its worker waits for no page; it says ``working`` then, and once it switches."""
        now = time.time()
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.keep(outcome="underway", at=now - 10 * auto_update.HOUR, beat=now - 60, phase="waiting", asked=False)
            self.assertEqual(auto_update.button(now=now), {"version": "0.1.0", "latest": "0.2.0", "state": "idle"},
                             "waiting ten hours, its worker beating: no bound, nothing forced")
            with mock.patch.object(auto_update.subprocess, "Popen", side_effect=AssertionError("none begun")):
                state, joined = auto_update._claim(release="latest", wanted="0.2.0", version="0.1.0", automatic=False)
            self.assertEqual((state, joined["asked"], auto_update.last()["asked"]), (auto_update.UNDERWAY, True, True))
            self.assertEqual(auto_update.button(now=now)["state"], "working", "asked: it says so")
            again, _found = auto_update._claim(release="latest", wanted="0.2.0", version="0.1.0", automatic=True)
            self.assertEqual(again, auto_update.UNDERWAY, "the check finds it underway: none begun beside it")
            self.keep(outcome="underway", at=now - 10 * auto_update.HOUR, beat=now - 60, phase="switching",
                      switched=now - 60, asked=False)
            self.assertEqual(auto_update.button(now=now)["state"], "working", "switching: bound from its switch")
            self.keep(outcome="underway", at=now - 10 * auto_update.HOUR, beat=now - 60, phase="switching",
                      switched=now - auto_update.LONGEST_SECONDS - 1)
            self.assertEqual(auto_update.button(now=now)["cause"], "lost", "a switch past its bound")
            self.keep(outcome="underway", at=now - 10 * auto_update.HOUR, beat=now - auto_update.LOST_SECONDS - 1,
                      phase="waiting")
            self.assertEqual(auto_update.button(now=now)["cause"], "lost", "its worker silent, waiting or not")

    def test_a_failure_put_away_stays_away_until_another_attempt(self) -> None:
        now = time.time() - 100
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.keep(outcome="failed", ended=now, cause="disk_full", at=now)
            self.assertFalse(auto_update.dismiss(now - 1), "another attempt's: nothing put away")
            self.assertEqual(auto_update.button(now=now + 5)["state"], "failed")
            self.assertNotIn("dismissed", auto_update.button(now=now + 5))
            self.assertTrue(auto_update.dismiss(now))
            self.assertTrue(auto_update.last()["dismissed"])
            put = auto_update.button(now=now + 5)
            self.assertEqual((put["state"], put["cause"], put["dismissed"]), ("failed", "disk_full", True),
                             "still said, put away: behind its icon on every page")
            self.keep(outcome="underway", at=now + 10)
            self.assertFalse(auto_update.dismiss(now + 10), "an attempt underway has nothing to put away")
            self.keep(outcome="failed", ended=now + 20, cause="network", at=now + 10)
            self.assertEqual(auto_update.button(now=now + 30)["cause"], "network", "a new attempt's failure shows")
            self.assertNotIn("dismissed", auto_update.button(now=now + 30))


class StartTest(Case):
    """cad updates itself at a person's ask and by the hourly check (``update_check.main``), never as a viewer starts
    nor in a tending's own process; the tries' schedule holds back a release that keeps failing. On a clock of the test's own; the worker stands in (``Popen``)."""

    T0 = 1_000_000.0

    def setUp(self) -> None:
        super().setUp()
        self.clock = [self.T0]
        self.known = {"latest": "0.2.0", "lines": {"0": "0.2.0"}}  # the version feed as last read
        self.popen = mock.Mock()
        self.counted: list[dict] = []
        for patch in (mock.patch.object(auto_update.time, "time", lambda: self.clock[0]),
                      mock.patch.object(auto_update.subprocess, "Popen", self.popen),
                      mock.patch.object(updates, "feed", side_effect=lambda **_options: self.known),
                      mock.patch("cad._telemetry.recorder.update", side_effect=lambda **kw: self.counted.append(kw))):
            patch.start()
            self.addCleanup(patch.stop)

    def told(self) -> dict:
        return json.loads(self.popen.call_args.args[0][-1])

    def check(self) -> dict | None:
        """The hourly check run as its process runs it (``update_check.main``): the attempt it began, or None."""
        from cad._update import check as update_check

        before = self.popen.call_count
        self.assertEqual(update_check.main(), 0)
        return auto_update.last() if self.popen.call_count > before else None

    def test_a_viewer_s_start_is_never_the_update_and_an_earlier_starter_s_line_still_starts_it(self) -> None:
        """Whoever starts it, a person or a command, with an earlier release's ``--starter`` or without: the viewer
        starts, and no update is begun by its start."""
        from cad._viewer import service

        err = io.StringIO()
        with mock.patch.object(service, "lock", return_value=None) as lock, \
                mock.patch.object(service, "_check") as check, redirect_stderr(err):
            self.assertEqual(service.main([], foreground=True), 0, "a person's own viewer")
            self.assertEqual(service.main(["--port", "4321"]), 0, "a port named")
            self.assertEqual(service.main([]), 0)
            self.assertEqual(service.main(["--starter", "4242"]), 0, "the line an earlier release's client runs")
        self.assertEqual((lock.call_count, auto_update.last(), self.popen.call_count), (4, None, 0))
        check.assert_not_called()  # the lock stood in returns before the service runs: the start itself begins none

    def test_the_check_begins_the_update_and_a_release_that_keeps_failing_is_tried_by_the_schedule_alone(self) -> None:
        begun = self.check()
        self.assertEqual((begun["outcome"], begun["phase"], begun["asked"]), ("underway", "waiting", False))
        told = self.told()
        self.assertEqual((told["target"], told["start"], told["asked"]), ("0.2.0", True, False))
        self.assertFalse(auto_update.switching() or auto_update.leaving(), "a viewer's start meanwhile starts it")
        auto_update._keep(self.state / auto_update.RECORD, {**begun, "outcome": "failed", "cause": "in_use",
                                                            "ended": self.clock[0] + 30})
        self.clock[0] += 120
        self.assertIsNone(self.check(), "the next check within the hour begins none")
        self.clock[0] = begun["at"] + auto_update.HOUR + 1
        again = self.check()
        self.assertEqual((again["release"], again["tries"]), ("0.2.0", 2))
        self.assertEqual(self.popen.call_count, 2)
        auto_update.change(False)
        self.clock[0] = again["at"] + 2 * auto_update.DAY
        self.assertIsNone(self.check(), "automatic updates off: the feed is read, and nothing is installed")

    def test_a_tending_starts_the_check_and_begins_no_update_itself(self) -> None:
        self.assertFalse(hasattr(auto_update, "tend"), "no update in the tending's own process")
        from cad._viewer import service

        source = Path(service.__file__).read_text(encoding="utf-8")
        tending = source.split("    def tend(self) -> None:", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("_check()", tending)
        self.assertNotIn("auto_update.trigger(", tending)

    def test_a_server_tidies_once_as_it_starts_and_never_while_an_update_is_underway(self) -> None:
        """Once for each server, with everything else a start does: as it starts, or, where the update that started
        it is still underway then, at the first tending after it has ended. Never on a timer."""
        import threading

        from cad._viewer.service import Service

        def server():
            return types.SimpleNamespace(draining=False, stopping=threading.Event(), tidied=False,
                                         catching=types.SimpleNamespace(tend=lambda told: None))

        underway = [None]
        with mock.patch.object(auto_update, "tidy") as tidy, mock.patch.object(auto_update, "report"), \
                mock.patch("cad._envs.base.tidy"), mock.patch("cad._compat.bridge.releases.tidy"), \
                mock.patch.object(auto_update, "underway", side_effect=lambda: underway[0]):
            first = server()
            Service.caught_up(first, starting=True)
            for _tending in range(5):
                Service.caught_up(first)
            self.assertEqual(tidy.call_count, 1, "at the start, and never again however long it runs")
            second = server()
            underway[0] = {"outcome": "underway"}
            Service.caught_up(second, starting=True)
            Service.caught_up(second)
            self.assertEqual(tidy.call_count, 1, "never while an update is underway")
            underway[0] = None
            Service.caught_up(second)
            Service.caught_up(second)
            self.assertEqual(tidy.call_count, 2, "at the first tending after it ended, once")

    def test_the_tidying_removes_on_windows_each_command_an_update_moved_aside(self) -> None:
        """uv's bin folder's and the environment's own Scripts folder's: the worker moves both aside."""
        folder, env = self.tmp / "uvbin", self.tmp / "env"
        folder.mkdir()
        (env / "Scripts").mkdir(parents=True)
        for name in (".cad-12.exe.old", ".cad-13.exe.old", "cad.exe", ".cad.exe.1-2.0.old"):
            (folder / name).write_bytes(b"")
        for name in (".cad-14.exe.old", "cad.exe", "python.exe"):
            (env / "Scripts" / name).write_bytes(b"")
        with mock.patch.object(auto_update, "tool_bin", return_value=folder), \
                mock.patch.object(auto_update, "uv_tool", return_value=env):
            self.assertEqual(auto_update.tidy(windows=False), [], "elsewhere nothing")
            self.assertEqual(sorted(auto_update.tidy(windows=True)),
                             sorted([str(folder / ".cad-12.exe.old"), str(folder / ".cad-13.exe.old"),
                                     str(env / "Scripts" / ".cad-14.exe.old")]))
        self.assertEqual(sorted(path.name for path in folder.iterdir()), [".cad.exe.1-2.0.old", "cad.exe"])
        self.assertEqual(sorted(path.name for path in (env / "Scripts").iterdir()), ["cad.exe", "python.exe"])
        with mock.patch.object(auto_update, "uv_tool", return_value=None):
            self.assertEqual(auto_update.tidy(windows=True), [], "no global install: nothing")


class ServerUpdateTest(Case):
    """The server's part of ``cad update`` (``Service.update``): the update begun at once, whatever is in flight; an
    attempt underway joined; what the command asks while it waits."""

    def test_begun_at_once_whatever_is_in_flight_and_an_attempt_underway_joined(self) -> None:
        """A typed update begins at once: its switch stops this server at once, whatever is in
        flight (the worker's ``stop``)."""
        from cad._viewer.service import Service

        fake = types.SimpleNamespace(working=lambda: True)
        ask = lambda request: Service.update(fake, request)  # noqa: E731
        # ``"major": true``: what a ``cad update --major`` of 0.11.12 to 0.11.18 sends, which nothing reads.
        for newest, major in (("0.2.0", False), (None, False), ("0.2.0", True)):
            judged = {"ok": True, "updating": newest, "from": "0.1.0"}
            begun = {"release": newest or "latest", "at": 5.0, "outcome": "underway"}
            with self.subTest(newest=newest, major=major), \
                    mock.patch.object(auto_update, "asked", return_value=judged) as asked, \
                    mock.patch.object(auto_update, "begin", return_value=begun) as begin, \
                    redirect_stderr(io.StringIO()) as err:
                self.assertEqual(ask({"op": "update", **({"major": True} if major else {})}),
                                 {**judged, "updating": newest or "latest", "since": 5.0})
            asked.assert_called_once_with()
            begin.assert_called_once_with(newest, waiting=None)
            self.assertIn("this viewer stops, what is in flight with it, and the next starts", err.getvalue())
        with mock.patch.object(auto_update, "asked", return_value={"ok": True, "updating": "0.2.0", "from": "0.1.0"}), \
                mock.patch.object(auto_update, "begin", return_value={"release": "0.2.0", "at": 5.0}) as begin, \
                redirect_stderr(io.StringIO()):
            ask({"op": "update", "pid": 4321})
        begin.assert_called_once_with("0.2.0", waiting=4321)  # the `cad update` waiting, which the switch spares
        self.assertEqual(ask({"op": "update", "begin": False})["waiting"], None, "none waits to begin")
        with mock.patch.object(auto_update, "asked", return_value={"ok": True, "updating": "0.2.0", "from": "0.1.0"}), \
                mock.patch.object(auto_update, "begin", return_value=None):
            self.assertEqual(ask({"op": "update"}),
                             {"failed": "the update could not begin, so cad 0.1.0 stays as it is"})
        with mock.patch.object(auto_update, "asked", return_value={"ok": True, "newest": "0.1.0"}):
            self.assertEqual(ask({"op": "update"}), {"ok": True, "newest": "0.1.0"})

    def test_a_real_server_answers_it_and_one_that_is_no_global_install_refuses(self) -> None:
        from tests.python.support import viewer_service
        from cad._cli import update as typed

        env = {**os.environ, "PATH": os.environ.get("PATH", ""), "CAD_UPDATE_CHECK": "0",
               "CAD_CACHE_DIR": str(self.tmp / "cache")}
        viewer_service.start(env, self.addCleanup)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = typed.main([])
        self.assertEqual((code, out.getvalue(), err.getvalue()), (1, "", f"cad update: {auto_update.NOT_THE_TOOL}\n"))
        looked = client.request({"op": "update", "begin": False}, start=False)
        self.assertEqual((looked["ok"], looked["last"], looked["waiting"]), (True, None, None))


class UpdateCommandTest(Case):
    """``cad update`` (``cad/_cli/update.py``): refused for a cad that is no global install, the one line with no
    server, an older server's answer; it waits and says how the update ended, on Windows as everywhere."""

    def typed(self, answer=None, *, raises: Exception | None = None, looks=(), argv=()):
        from cad._cli import update as typed

        def alive(running, record, waiting, told):
            """A look whose attempt underway is one whose worker beats: begun and beaten just now, by the clock the
            wait judges it by (one whose beat a test names is left as the test wrote it)."""
            if isinstance(record, dict) and record.get("outcome") == "underway" and "beat" not in record:
                record = {**record, "at": time.time(), "beat": time.time()}
            return running, record, waiting, told

        out, err = io.StringIO(), io.StringIO()
        looks = iter(alive(*look) for look in looks)
        with mock.patch.object(client, "request", return_value=answer, side_effect=raises) as request, \
                mock.patch.object(typed, "look", side_effect=lambda *_a: next(looks)), \
                mock.patch.object(typed.time, "sleep"), redirect_stdout(out), redirect_stderr(err):
            try:
                code = typed.main(list(argv))
            except SystemExit as leaving:
                code = leaving.code
        return code, out.getvalue(), err.getvalue(), request

    def test_a_new_major_version_is_said_as_any_release_and_nothing_else_is(self) -> None:
        """Nothing holds a new major version back and nothing is said of one: the newest release is the newest."""
        self.assertEqual(self.typed({"ok": True, "newest": "0.1.0"})[:3], (0, "cad 0.1.0 is the newest release\n", ""))
        answer = {"ok": True, "updating": "1.0.0", "from": "0.1.0", "since": 5.0}
        record = {"release": "1.0.0", "at": 5.0, "outcome": "installed", "started": "started"}
        code, out, err, request = self.typed(answer, looks=[("1.0.0", record, None, True)])
        self.assertEqual((code, out, err), (0, "cad 0.1.0 updated to 1.0.0\n", ""))
        self.assertEqual(request.call_args.args[0], {"op": "update", "pid": os.getpid()},
                         "asked of the server as it always is, with this process, which the switch spares")
        # PyPI named a release uv does not take (yanked since): uv's newest is this one, and the command says so.
        current = {**record, "release": "0.1.0", "outcome": "current"}
        self.assertEqual(self.typed(answer, looks=[("0.1.0", current, None, True)])[:3],
                         (0, "cad 0.1.0 is the newest release\n", ""))

    def test_major_is_no_option_and_the_help_says_the_rule(self) -> None:
        """``--major`` is no option: refused as any unknown option is, before anything is asked or written."""
        for argv in (["--major"], ["--major", "auto"], ["auto", "--major"], ["--major", "auto", "status"]):
            with self.subTest(argv=argv):
                code, out, err, request = self.typed(argv=argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("unrecognized arguments: --major", err)
                request.assert_not_called()
        self.assertFalse((self.state / "settings.json").exists(), "nothing written")
        code, out, _err, _request = self.typed(argv=["--help"])
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[:2], ["usage: cad update [-h]", "       cad update auto [{status,on,off}]"])
        self.assertIn("cad installs every newer release by itself.", " ".join(out.split()))
        self.assertNotIn("major", out)

    def test_refused_never_started_and_an_older_server_s_answer(self) -> None:
        from cad._cli import update as typed

        (self.tool / "uv-receipt.toml").unlink()
        code, out, err, request = self.typed()
        self.assertEqual((code, out, err), (1, "", f"cad update: {typed.NOT_A_TOOL}\n"))
        request.assert_not_called()
        (self.tool / "uv-receipt.toml").write_text(RECEIPT, encoding="utf-8")
        with mock.patch.object(client, "_sandboxed", return_value=True), \
                mock.patch.object(auto_update, "asked") as asked:
            self.assertEqual(self.typed(raises=client.NotRunning(client.NOT_RUNNING))[:3],
                             (1, "", f"cad update: {client.SANDBOXED}\n"), "a sandbox: no server, and no update here")
        asked.assert_not_called()
        self.assertEqual(self.typed({"failed": "unknown request 'update'"})[:3],
                         (1, "", f"cad update: {typed.OLD_SERVER}\n"))
        self.assertEqual(self.typed({"failed": auto_update.CHECK_OFF})[:3],
                         (1, "", f"cad update: {auto_update.CHECK_OFF}\n"))
        self.assertEqual(self.typed({"ok": True, "newest": "0.1.0"})[:3], (0, "cad 0.1.0 is the newest release\n", ""))
        self.assertEqual(self.typed()[3].call_args.args[0], {"op": "update", "pid": os.getpid()})

    def test_it_waits_for_the_attempt_and_says_how_it_ended(self) -> None:
        answer = {"ok": True, "updating": "0.2.0", "from": "0.1.0", "since": 5.0}
        underway = {"release": "0.2.0", "at": 5.0, "outcome": "underway"}
        earlier = {"release": "0.1.9", "at": 1.0, "outcome": "installed"}
        for record, ended in (({**underway, "outcome": "installed", "started": "started"},
                               (0, "cad 0.1.0 updated to 0.2.0\n", "")),
                              ({**underway, "outcome": "failed", "detail": "uv said no", "restored": True},
                               (1, "", "cad update: could not update cad 0.1.0 to 0.2.0: uv said no; cad 0.1.0 is "
                                       "running\n")),
                              ({**underway, "outcome": "installed", "started": "not started: it exited 1"},
                               (1, "", "cad update: cad 0.1.0 updated to 0.2.0, but the viewer did not start "
                                       "again: run `cad viewer`\n"))):
            with self.subTest(outcome=record["outcome"]):
                running = "0.2.0" if record["outcome"] == "installed" else "0.1.0"
                looks = [("0.1.0", earlier, "0.2.0", True), (None, underway, None, False),
                         (running, record, None, True)]
                self.assertEqual(self.typed(answer, looks=looks)[:3], ended)
        failed = {**underway, "outcome": "failed", "detail": "uv said no"}
        self.assertIn("; no viewer is running: run `cad viewer`",
                      self.typed(answer, looks=[(None, failed, None, False)])[2])
        self.assertEqual(self.typed(answer, looks=[("0.1.0", earlier, None, True)])[:3],
                         (1, "", "cad update: the update could not begin, so cad 0.1.0 stays as it is\n"))

    def test_with_no_server_it_updates_here_and_leaves_none_running(self) -> None:
        auto_update.change_plugin(True)  # the switch on: a typed update still never runs the install command
        none = client.NotRunning(client.NOT_RUNNING)
        with mock.patch.object(client, "_sandboxed", return_value=False), \
                mock.patch.object(updates, "pypi", return_value={"latest": "0.1.0", "lines": {"0": "0.1.0"}}):
            self.assertEqual(self.typed(raises=none)[:3], (0, "cad 0.1.0 is the newest release\n", ""))
        self.assertIsNone(auto_update.last(), "nothing begun")

        def looks():
            begun = auto_update.last()
            yield None, begun, None, False
            yield None, {**begun, "outcome": "installed", "start": False}, None, False

        with mock.patch.object(client, "_sandboxed", return_value=False), \
                mock.patch.object(updates, "pypi", return_value={"latest": "0.2.0", "lines": {"0": "0.2.0"}}), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True), \
                mock.patch.object(auto_update.subprocess, "Popen") as popen:
            seen = looks()
            self.assertEqual(self.typed(raises=none, looks=seen)[:3],
                             (0, "cad 0.1.0 updated to 0.2.0\n", "cad: updating cad 0.1.0 to cad 0.2.0\n"),
                             "said once on stderr as the record names it")
        told = json.loads(popen.call_args.args[0][-1])
        self.assertEqual((told["target"], told["start"], told["asked"]), ("0.2.0", False, True),
                         "no server started after it, a typed update")
        self.assertNotIn("then_install", told, "the helper never runs the install command")
        record = {"release": "0.2.0", "at": 5.0, "outcome": "failed", "detail": "uv said no", "start": False}
        self.assertEqual(self.typed({"ok": True, "updating": "0.2.0", "from": "0.1.0", "since": 5.0},
                                    looks=[(None, record, None, False)])[:3],
                         (1, "", "cad update: could not update cad 0.1.0 to 0.2.0: uv said no\n"),
                         "nothing said of a server none asked for")
        judged = {"ok": True, "updating": "0.2.0", "from": "0.1.0"}
        with mock.patch.object(client, "_sandboxed", return_value=False), \
                mock.patch.object(auto_update, "asked", return_value=judged), \
                mock.patch.object(auto_update, "begin", return_value=None):
            self.assertEqual(self.typed(raises=none)[:3],
                             (1, "", "cad update: the update could not begin, so cad 0.1.0 stays as it is\n"))

    def test_without_pypi_s_answer_it_says_what_the_upgrade_got(self) -> None:
        answer = {"ok": True, "updating": None, "from": "0.1.0", "since": 5.0}
        waiting = ("0.1.0", None, "latest", True)
        for record, said in (({"release": "0.2.0", "at": 5.0, "outcome": "installed", "started": "started"},
                              (0, "cad 0.1.0 updated to 0.2.0\n", "")),
                             ({"release": "0.1.0", "at": 5.0, "outcome": "current", "started": "started"},
                              (0, "cad 0.1.0 is the newest release\n", "")),
                             ({"release": "latest", "at": 5.0, "outcome": "failed", "detail": "no network"},
                              (1, "", "cad update: could not update cad 0.1.0 to the newest release: no network; cad "
                                      "0.1.0 is running\n"))):
            with self.subTest(outcome=record["outcome"]):
                self.assertEqual(self.typed(answer, looks=[waiting, ("0.1.0", record, None, True)])[:3], said)

    def test_a_failure_says_its_cause_what_to_do_and_where_the_log_is_in_one_line(self) -> None:
        answer = {"ok": True, "updating": "0.2.0", "from": "0.1.0", "since": 5.0}
        failed = {"release": "0.2.0", "at": 5.0, "outcome": "failed", "detail": "error: uv's last line"}
        log = self.state / auto_update.LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("cad's update, begun ...\n", encoding="utf-8")
        for record, line in (
                ({**failed, "cause": "network"},
                 "could not update cad 0.1.0 to 0.2.0, as uv could not reach the package index: cad tries again by "
                 f"itself; `cad update` tries now; its log: {log}"),
                ({**failed, "cause": "no_switch", "installer": "pipx"},  # a record 0.11.17 kept: the one command
                 f"could not update cad 0.1.0 to 0.2.0, as {auto_update.in_words('no_switch')}: install cad again: "
                 f"`uv tool install --force cad`; its log: {log}"),
                ({**failed, "cause": "start_failed", "restored": True, "detail": "cad 0.2.0 did not start: x"},
                 "could not update cad 0.1.0 to 0.2.0, as the new release did not start, so the release "
                 "before runs again (cad 0.1.0): nothing to do: cad went back to the release before and takes the "
                 f"next release when it is out; `cad update` tries this one again; its log: {log}"),
                ({**failed, "cause": "start_failed", "restored": False, "detail": "cad 0.2.0 did not start: x"},
                 "could not update cad 0.1.0 to 0.2.0, as the new release did not start, so the release "
                 "before runs again (cad 0.1.0), but its viewer did not start either: `cad viewer` starts it; "
                 f"its log: {log}")):
            with self.subTest(cause=record["cause"]):
                code, out, err, _request = self.typed(answer, looks=[("0.1.0", record, None, True)])
                self.assertEqual((code, out, err), (1, "", f"cad update: {line}\n"))
                self.assertNotIn("uv's last line", err, "uv's words only where there is no cause")
        log.unlink()
        self.assertEqual(self.typed(answer, looks=[("0.1.0", {**failed, "cause": "disk_full"}, None, True)])[2],
                         "cad update: could not update cad 0.1.0 to 0.2.0, as the disk is full: free room on the disk, "
                         "then cad tries again by itself; `cad update` tries now\n", "no log: none named")

    def test_a_release_uv_s_record_of_the_install_keeps_out_is_said_with_what_to_do_never_as_the_newest(self) -> None:
        # The newest release this install takes is not the newest release: the line says why the newer one did not
        # come and the one command that takes it, and ends 1.
        from cad._cli import update as typed

        answer = {"ok": True, "updating": "0.2.0", "from": "0.1.0", "since": 5.0}
        held = {"release": "0.1.0", "wanted": "0.2.0", "at": 5.0, "outcome": "current", "cause": "held",
                "start": False, "detail": "cad 0.1.0 is the newest release this install takes: x"}
        line = (f"as {auto_update.in_words('held')}: install cad again, which takes the newest release and keeps no "
                "range: `uv tool install --force cad`")
        self.assertEqual(self.typed(answer, looks=[("0.1.0", held, None, True)])[:3],
                         (1, "", f"cad update: could not update cad 0.1.0 to 0.2.0, {line}\n"))
        lines = []
        self.assertEqual(typed.ended({**held, "wanted": None}, "0.1.0", "0.1.0", lambda said: lines.append(said) or 1),
                         1, "PyPI not asked: no release named")
        self.assertEqual(lines, [f"could not update cad 0.1.0 to the newest release, {line}"])

    def test_the_update_is_said_once_as_it_switches(self) -> None:
        answer = {"ok": True, "updating": "0.2.0", "from": "0.1.0", "since": 5.0}
        switching = {"release": "0.2.0", "at": 5.0, "outcome": "underway", "phase": "switching"}
        installed = {**switching, "outcome": "installed", "started": "started"}
        looks = [("0.1.0", switching, None, True), (None, switching, None, False), ("0.2.0", installed, None, True)]
        self.assertEqual(self.typed(answer, looks=looks)[:3],
                         (0, "cad 0.1.0 updated to 0.2.0\n",
                          "cad: updating cad 0.1.0 to cad 0.2.0, then restarting the cad server\n"))
        looks = [(None, switching, None, False), (None, {**installed, "start": False}, None, False)]
        self.assertEqual(self.typed({**answer, "here": True}, looks=looks)[:3],
                         (0, "cad 0.1.0 updated to 0.2.0\n", "cad: updating cad 0.1.0 to cad 0.2.0\n"),
                         "no server running")

    def test_it_gives_up_waiting_after_half_an_hour(self) -> None:
        from cad._cli import update as typed

        said: list[str] = []
        clock = iter(range(0, 10_000, 100))
        # An attempt that is alive all the while: its worker beats (the time the record's times are judged by is
        # the test's own, a moment after its begin).
        underway = {"release": "0.2.0", "at": 5.0, "beat": 5.0, "phase": "waiting", "outcome": "underway"}
        code = typed.wait(lambda: (None, underway, None, False), "0.1.0",
                          5.0, said=lambda words: said.append(words) or 1, clock=lambda: float(next(clock)),
                          sleep=lambda _s: None, now=lambda: 6.0)
        self.assertEqual((code, said), (1, ["the update of cad 0.1.0 is still underway after 30 minutes: run "
                                            "`cad --version` later to see where it ended"]))

    def test_it_ends_on_an_attempt_whose_worker_died_and_says_so(self) -> None:
        # A worker that was killed writes nothing more: its record stays underway for good. The wait ends once the
        # attempt is no longer believed (no beat for ``LOST_SECONDS``), with the cause in words and what to do, never
        # after half an hour with "still underway"; and at once where the worker itself said it crashed.
        from cad._cli import update as typed

        underway = {"release": "0.2.0", "at": 5.0, "beat": 65.0, "phase": "waiting", "outcome": "underway"}
        for record, wall, looks in (
                (underway, [70.0, 600.0, 65.0 + auto_update.LOST_SECONDS], 3),
                ({**underway, "cause": "helper_crash", "detail": "ValueError: x"}, [70.0], 1)):
            with self.subTest(cause=record.get("cause", "lost")):
                said: list[str] = []
                times, seen = iter(wall), []
                code = typed.wait(lambda: seen.append(1) or ("0.1.0", record, None, True), "0.1.0", 5.0,
                                  said=lambda words: said.append(words) or 1, clock=lambda: 0.0,
                                  sleep=lambda _s: None, now=lambda: next(times))
                word = record.get("cause", "lost")
                self.assertEqual((code, len(seen)), (1, looks))
                self.assertEqual(said, [f"could not update cad 0.1.0 to 0.2.0, as {auto_update.in_words(word)}: "
                                        f"{auto_update.advice(word)}"])

    def test_an_install_again_whole_is_said_once_and_waited_for_but_on_windows_the_command_ends(self) -> None:
        """The worker installs cad again whole (``repairing``). ``cad update`` says so once and waits for how it ends,
        which it then says as any update's end. On Windows it says so and ends instead: its own process runs from the
        environment the worker installs again, and the worker waits for it to leave."""
        from cad._cli import update as typed

        switching = {"release": "0.2.0", "at": 5.0, "outcome": "underway", "phase": "switching"}
        repairing = {**switching, "phase": "repairing"}
        again = "cad: the update could not finish in place, so cad is being installed again"

        def waited(looks, windows):
            out, err, looked, said = io.StringIO(), io.StringIO(), iter(looks), []
            with redirect_stdout(out), redirect_stderr(err):
                code = typed.wait(lambda: next(looked), "0.1.0", 5.0, said=lambda words: said.append(words) or 1,
                                  sleep=lambda _s: None, windows=windows, now=lambda: 6.0)  # a moment after its begin
            return code, out.getvalue(), err.getvalue().splitlines(), said

        installed = {"release": "0.2.0", "at": 5.0, "outcome": "installed", "started": "started"}
        looks = [(None, switching, None, False), (None, repairing, None, False), (None, repairing, None, False),
                 ("0.2.0", installed, None, True)]
        self.assertEqual(waited(looks, windows=False),
                         (0, "cad 0.1.0 updated to 0.2.0\n",
                          ["cad: updating cad 0.1.0 to cad 0.2.0, then restarting the cad server", again], []),
                         "said once, then the real end, exit 0")
        broken = {"release": "0.2.0", "at": 5.0, "outcome": "failed", "cause": "broken", "restored": False}
        code, out, err, said = waited([(None, repairing, None, False), (None, broken, None, False)], windows=False)
        self.assertEqual((code, out, err), (1, "", [again]))
        self.assertIn("install cad again: `uv tool install --force cad`", said[0])
        code, out, err, said = waited([(None, switching, None, False), (None, repairing, None, False)], windows=True)
        self.assertEqual((code, out, len(err)), (1, "", 1), "the step alone: the command ends before the install")
        self.assertIn("the update of cad 0.1.0 could not finish in place, so cad is being installed again: "
                      "run `cad --version` in a few minutes to see where it ended", said[0])


class DoctorTest(Case):
    def test_doctor_shows_the_switches_the_install_uv_and_the_last_attempt(self) -> None:
        from cad._cli import doctor

        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "from": "0.1.0", "at": 0.0,
                                                            "outcome": "failed", "detail": "uv said no",
                                                            "restored": True})
        lines = {check["name"]: check["detail"] for check in (doctor._check(name, *how()) for name, how in
                 (("update", doctor._update), ("attempt", doctor._attempt)))}
        self.assertEqual(lines["update"], f"update auto on, plugin update auto off; a global install by uv ({self.tool})")
        auto_update.change(False)
        auto_update.change_plugin(True)
        (self.tool / "uv-receipt.toml").unlink()
        self.assertEqual(doctor._update()[1], "this cad is not a global install, so it never updates itself; plugin "
                                              "update auto on")
        self.assertRegex(lines["attempt"], r"^0\.1\.0 to 0\.2\.0 on \S+ \S+: failed \(uv said no\); cad 0\.1\.0 runs again$")

    def test_doctor_says_the_newest_release_pypi_names_and_the_switch_s_status_the_switch_alone(self) -> None:
        from cad._cli import doctor

        self.assertEqual(doctor._newest(), doctor._check("newest", doctor.INFO, "PyPI has not been read on "
                                                                               "this computer yet"))
        self.assertEqual(self.cli(), (0, "update auto: on\n", ""), "nothing to say without a read")
        # A new major version is named as any release is; what 0.11.12 to 0.11.18 kept of each major is not read.
        known = {"checked": time.time(), "feed": {"latest": "1.2.0", "lines": {"0": "0.3.0", "1": "1.2.0"}}}
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / updates.FILE).write_text(json.dumps(known), encoding="utf-8")
        with mock.patch.object(updates, "feed", wraps=updates.feed) as read:
            self.assertEqual(doctor._newest(), doctor._check(
                "newest", doctor.INFO, "cad 1.2.0 is the newest release PyPI names (asked less than a minute ago)"))
            self.assertEqual(self.cli(), (0, "update auto: on\n", ""), "the switch, and nothing of releases")
            self.assertEqual(self.cli("off"), (0, "update auto: off\n", ""))
        self.assertTrue(read.call_args_list and all(call.kwargs == {"fetch": False} for call in read.call_args_list),
                        "read as last kept, never fetched")

    def test_doctor_says_why_each_attempt_ended_as_it_did_and_where_its_log_is(self) -> None:
        """Each outcome's line: the installer's words whatever the outcome, and the cause in plain words, a warning
        where it failed, kept the release that ran, or was lost; then the log, where there is one."""
        from cad._cli import doctor

        now = time.time()
        base = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "tries": 1, "installer": "uv"}
        head = r"^0\.1\.0 to {release} on \S+ \S+: "
        in_use = ("Caused by: failed to remove file `C:\\Users\\me\\.local\\bin\\cad.exe`: The process cannot access "
                  "the file because it is being used by another process. (os error 32)")
        for record, status, said in (
                ({**base, "outcome": "installed", "detail": ""}, doctor.INFO, "installed$"),
                ({**base, "release": "0.1.5", "outcome": "installed", "detail": "it installed 0.1.5, not 0.2.0"},
                 doctor.INFO, r"installed \(it installed 0\.1\.5, not 0\.2\.0\)$"),
                ({**base, "outcome": "failed", "detail": "cad 0.2.0 did not start: x", "cause": "start_failed",
                  "restored": True}, doctor.WARNING,
                 r"failed \(cad 0\.2\.0 did not start: x\): the new release did not start, so the release "
                 r"before runs again; cad 0\.1\.0 runs again$"),
                ({**base, "release": "0.3.0", "outcome": "current", "detail": "cad 0.3.0 is installed"}, doctor.INFO,
                 r"current \(cad 0\.3\.0 is installed\)$"),
                ({**base, "outcome": "failed", "detail": in_use, "cause": "in_use", "restored": True}, doctor.WARNING,
                 r"failed \(Caused by: .+ \(os error 32\)\): a file of cad's was in use by another program; cad "
                 r"0\.1\.0 runs again$"),
                ({**base, "outcome": "failed", "detail": "uv said no", "cause": "network", "installer": "pipx"},
                 doctor.WARNING, r"failed \(uv said no\): uv could not reach the package index$"),
                ({**base, "outcome": "failed", "detail": "the update's worker could not start: OSError: x",
                  "cause": "helper_start"}, doctor.WARNING, r"failed \(.+\): the update's worker could not start$"),
                ({**base, "outcome": "underway"}, doctor.INFO, "underway$"),
                ({**base, "outcome": "underway", "at": now - auto_update.RETRY_SECONDS - 60}, doctor.WARNING,
                 r"underway: the update's worker ended without saying how$"),
                ({**base, "outcome": "underway", "cause": "helper_crash", "detail": "KeyError: 'upgrade'"},
                 doctor.WARNING, r"underway \(KeyError: 'upgrade'\): the update's worker stopped with an error$")):
            with self.subTest(record=record):
                auto_update._keep(self.state / auto_update.RECORD, record)
                found = doctor._attempt()
                self.assertEqual(found[0], status, found[1])
                self.assertRegex(found[1], head.format(release=re.escape(record["release"])) + said)
                # Under a warning, the one line that says what to do, by its cause.
                self.assertEqual(found[2:], ([auto_update.advice(auto_update.cause(record))],)
                                 if status == doctor.WARNING else ())
        log = self.state / auto_update.LOG
        log.write_text("cad's update, begun ...\n", encoding="utf-8")
        self.assertTrue(doctor._attempt()[1].endswith(f"; its log: {log}"))
        auto_update._keep(self.state / auto_update.RECORD, {**base, "outcome": "failed", "detail": "x",
                                                            "cause": "disk_full"})
        self.assertEqual(self.json_check("attempt")["status"], "warning")

    def json_check(self, name: str) -> dict:
        from cad._cli import doctor

        with mock.patch.object(doctor, "_probe_kernel", return_value=(doctor.KERNEL_OK, "/site/nanocct/__init__.py")):
            code, out, _err = self.cli("--json", main=doctor.main)
        return next(check for check in json.loads(out)["checks"] if check["name"] == name)

    def test_doctor_warns_where_the_release_the_feed_names_has_had_its_tries_or_no_update_can_begin(self) -> None:
        from cad._cli import doctor

        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / updates.FILE).write_text(json.dumps({"checked": time.time(), "feed": {
            "latest": "0.2.0", "lines": {"0": "0.2.0"}}}), encoding="utf-8")
        now = time.time()
        when = lambda at: time.strftime("%Y-%m-%d %H:%M", time.localtime(at))  # noqa: E731
        base = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "outcome": "failed",
                "detail": "uv said no", "installer": "uv"}
        auto_update._keep(self.state / auto_update.RECORD, {**base, "tries": 1, "outcome": "current",
                                                            "detail": "cad 0.2.0 is installed"})
        self.assertEqual(doctor._attempt(), (doctor.INFO, doctor._attempt()[1]), "one try: said, no warning")
        self.assertTrue(doctor._attempt()[1].endswith(
            f"; cad 0.2.0 has been tried 1 time by itself, and is tried again from {when(now + 3600)}: `cad update` "
            "tries it now"))
        auto_update._keep(self.state / auto_update.RECORD, {**base, "tries": 3, "cause": "unknown"})
        self.assertEqual(doctor._attempt(), (doctor.WARNING, doctor._attempt()[1], [auto_update.RETRIES]))
        self.assertTrue(doctor._attempt()[1].endswith(
            f": uv's output names no cause cad knows; cad 0.2.0 has been tried 3 times by itself, and is tried again "
            f"from {when(now + 4 * 3600)}: `cad update` tries it now"), "never given up on, each wait twice the last")
        auto_update._keep(self.state / auto_update.RECORD, {**base, "tries": 3, "at": now - 5 * 3600})
        self.assertIn("tried 3 times by itself, and is tried again at the next check", doctor._attempt()[1])
        (self.state / auto_update.RECORD).unlink()
        said = f"update auto on, plugin update auto off; a global install by uv ({self.tool})"
        self.assertEqual(doctor._update(), (doctor.INFO, said))
        with mock.patch.object(auto_update, "find_uv", return_value=None):
            self.assertEqual(doctor._attempt(), (doctor.INFO, "none"), "no update can begin: the update line's")
            self.assertEqual(doctor._update(), (doctor.WARNING, f"{said}; uv cannot be found, so no update can begin",
                                                [f"install uv: `{auto_update.UV_INSTALL}`"]))
            auto_update.change(False)
            self.assertEqual(doctor._update()[0], doctor.WARNING, "automatic updates off: cad update cannot either")
        self.assertEqual(doctor._attempt(), (doctor.INFO, "none"))

    def test_a_release_held_back_is_said_plainly_and_never_given_a_next_try(self) -> None:
        """A release whose last automatic try ended with its server not starting (``given_up``) is not tried again by
        itself: the attempt line says it is held back, never when it is tried next, and the line under it what to do."""
        from cad._cli import doctor

        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / updates.FILE).write_text(json.dumps({"checked": time.time(), "feed": {
            "latest": "0.2.0", "lines": {"0": "0.2.0"}}}), encoding="utf-8")
        auto_update._keep(self.state / auto_update.RECORD, {
            "release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": time.time(), "tries": 1, "installer": "uv",
            "outcome": "failed", "cause": "start_failed", "restored": True, "detail": "cad 0.2.0 did not start: x"})
        self.assertTrue(auto_update.given_up("0.2.0", auto_update.tries()))
        status, said, more = doctor._attempt()
        self.assertEqual(status, doctor.WARNING)
        self.assertTrue(said.endswith("; cad 0.1.0 runs again; cad 0.2.0 has been tried 1 time by itself, and is held "
                                      "back: its viewer did not start, so cad waits for the next release"), said)
        self.assertNotIn("tried again", said)
        self.assertEqual(more, ["nothing to do: cad went back to the release before and takes the next release when it "
                                "is out; `cad update` tries this one again"])
        # Held back by an earlier try though the record is now another's (a typed try that ended otherwise).
        auto_update._keep(self.state / auto_update.TRIED, auto_update._kept(auto_update.tries()))
        auto_update._keep(self.state / auto_update.RECORD, {
            "release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": time.time() + 1, "tries": 1,
            "installer": "uv", "asked": True, "outcome": "failed", "cause": "network", "detail": "uv said no"})
        status, said, more = doctor._attempt()
        self.assertIn("is held back", said)
        self.assertEqual(more, [auto_update.advice("start_failed")])
        # Held back by uv's record of the install, which keeps cad from the release: said so, and the reinstall under.
        auto_update._keep(self.state / auto_update.RECORD, {
            "release": "0.1.0", "wanted": "0.2.0", "from": "0.1.0", "at": time.time() + 2, "tries": 1,
            "installer": "uv", "outcome": "current", "cause": "held", "start": False, "detail": "cad 0.1.0 is it"})
        status, said, more = doctor._attempt()
        self.assertEqual(status, doctor.WARNING)
        self.assertIn("is held back: uv's record of this install keeps cad from it, so cad waits for the next release",
                      said)
        self.assertEqual(more, [auto_update.advice("held")])

    def test_the_fix_check_is_there_only_where_something_is_wrong_and_says_the_one_thing_to_do(self) -> None:
        from cad._cli import doctor

        def fix() -> list:
            with mock.patch.object(doctor, "_probe_kernel", return_value=(doctor.KERNEL_OK, "/site/nanocct/__init__.py")):
                _code, out, _err = self.cli("--json", main=doctor.main)
            checks = json.loads(out)["checks"]
            self.assertNotIn("fix", [check["name"] for check in checks[:-1]], "the last check alone")
            return [check for check in checks if check["name"] == "fix"]

        self.assertEqual(fix(), [], "all is well")
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "from": "0.1.0", "at": time.time(),
                                                            "outcome": "failed", "cause": "disk_full", "detail": "x",
                                                            "installer": "uv"})
        self.assertEqual(fix(), [{"name": "fix", "status": "warning",
                                  "detail": "free room on the disk, then cad tries again by itself; `cad update` tries "
                                            "now"}])
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "from": "0.0.9", "at": time.time(),
                                                            "outcome": "failed", "cause": "disk_full", "detail": "x"})
        self.assertEqual(fix(), [], "an attempt of another release is history")
        with mock.patch.object(auto_update, "find_uv", return_value=None):
            self.assertEqual([found["detail"] for found in fix()],
                             [f"install uv: `{auto_update.UV_INSTALL}`"])
        (self.state / auto_update.RECORD).unlink()
        # Behind for days by the rule of the line a command says: the record ``notice`` keeps, read, never written.
        (self.state / updates.FILE).write_text(json.dumps({"checked": time.time(), "feed": {
            "latest": "0.2.0", "lines": {"0": "0.2.0"}}}), encoding="utf-8")
        self.assertEqual(fix(), [], "never noted behind")
        self.assertFalse((self.state / auto_update.NOTICE).exists(), "the report writes nothing")
        auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.1.0", "behind": "0.2.0",
                                                            "since": time.time() - auto_update.DAY})
        self.assertEqual(fix(), [], "behind for a day")
        auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.1.0", "behind": "0.2.0",
                                                            "since": time.time() - auto_update.BEHIND_SECONDS})
        self.assertEqual([found["detail"] for found in fix()],
                         ["cad 0.2.0 is out and this cad has stayed behind it: `cad update` updates it"])
        auto_update.change(False)
        self.assertEqual(fix(), [], "automatic updates off: the release is the person's choice")

    def test_the_newest_line_says_when_the_feed_was_last_asked_for(self) -> None:
        from cad._cli import doctor

        for seconds, said in ((-5, ""), (0, " (asked less than a minute ago)"), (60, " (asked 1 minute ago)"),
                              (119 * 60, " (asked 119 minutes ago)"), (2 * 3600, " (asked 2 hours ago)"),
                              (47 * 3600, " (asked 47 hours ago)"), (3 * 86400 + 5, " (asked 3 days ago)")):
            with self.subTest(seconds=seconds):
                self.assertEqual(doctor._asked(1_000_000.0 - seconds, now=1_000_000.0), said)
        self.assertEqual(doctor._asked(None), "")
        self.assertIsNone(updates.asked(), "never asked on this computer")

    def test_doctor_shows_the_plugin_s_record(self) -> None:
        from cad._update import plugin_catch_up
        from cad._cli import doctor

        self.assertEqual(doctor._catch_up(), (doctor.INFO, "no record of the plugin being up to date on this "
                                                           "computer"))
        plugin_catch_up.noted("0.0.9")
        self.assertEqual(doctor._catch_up()[1], "the plugin is up to date for cad 0.0.9")
        plugin_catch_up._change(lambda found: {**found, "release": "0.1.0", "at": 0.0, "tries": 2,
                                               "outcome": "failed", "code": 1})
        self.assertRegex(doctor._catch_up()[1], r"^the plugin is up to date for cad 0\.0\.9; the last run, "
                                                r"for cad 0\.1\.0 on \S+ \S+: failed \(exit 1\), try 2 of 3$")
        plugin_catch_up._change(lambda found: {**found, "owed": "0.1.0"})
        self.assertRegex(doctor._catch_up()[1], r"^the plugin is up to date for cad 0\.0\.9; a run is owed for cad "
                                                r"0\.1\.0 \(the last did not go well\); the last run, ")


class PluginCatchUpTest(Case):
    """The server's rule (``plugin_catch_up``): where the person's switch is on and this cad is newer than the release
    the plugin is up to date for, ``cad plugin install`` once, by this cad's own command, detached; bounded; however cad
    got newer; never where the check is off, a test said the server runs nothing, the cad is no global install or a
    development build, or the bridge owes its own run of the hosted install command."""

    def setUp(self) -> None:
        super().setUp()
        from cad._compat.bridge import install_script
        from cad._update import plugin_catch_up

        self.catch_up = plugin_catch_up
        # Not set and empty, the runner's way to say the server runs nothing by itself: here the rule is asked.
        patch = mock.patch.dict(os.environ, {install_script.INSTALLER_ENV: "the-install-command"})
        patch.start()
        self.addCleanup(patch.stop)
        self.told: list[str] = []

    def switch_on(self) -> None:
        """The switch on as an earlier setup left it, with no record (``change_plugin`` would write one)."""
        from cad._state.settings import update_section

        update_section(auto_update.PLUGIN_SECTION, lambda kept: {**kept, "auto_update": True})

    def begun(self, now: float | None = None):
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen:
            process = self.catch_up.begin(self.told.append, now=now)
        return process, popen

    def test_a_computer_never_up_to_date_is_owed_the_run_an_app_s_failure_left_and_tries_it_at_most_three_times(
            self) -> None:
        """No ``for`` ever (a fresh install), and a person's run where one app failed: that run marks this release as
        owed a run (``owed``), which the hosted install command's switch, told the run did not go well, leaves as it
        is and keeps no release by. The server, past its first minute, runs it as it would for a newer cad: once, then
        again an hour after each try began and not before, at most three runs for this release in all. A later run
        that goes well clears the mark and keeps the release; the switch turned on by hand does too."""
        self.switch_on()
        self.catch_up.ended(0, failed=True)  # a person's run: exit status 0, one app failed
        self.assertEqual(self.catch_up.read(), {"owed": "0.1.0"})
        auto_update.change_plugin(True, "0.1.0", note=False)  # the install command's switch, with CAD_INSTALL_FAILED=1
        self.assertEqual(self.catch_up.read(), {"owed": "0.1.0"})
        started, now = [0.0], [1_000_000.0]
        catcher = self.catch_up.Catcher(started=0.0, clock=lambda: started[0])
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen, mock.patch("time.time", lambda: now[0]):
            popen.return_value.poll.return_value = None
            started[0] = self.catch_up.START_SECONDS - 1
            self.assertFalse(catcher.tend(self.told.append), "never in the server's first minute")
            self.assertEqual(self.catch_up.read(), {"owed": "0.1.0"}, "nor taken as up to date")
            started[0] = self.catch_up.START_SECONDS
            for tries in range(1, self.catch_up.TRIES + 1):
                self.assertTrue(catcher.tend(self.told.append), tries)
                record = self.catch_up.read()
                self.assertEqual((record["release"], record["tries"], record["outcome"], "for" in record),
                                 ("0.1.0", tries, "underway", False))
                with mock.patch.dict(os.environ, {self.catch_up.SERVER_ENV: str(record["at"])}):
                    self.catch_up.ended(0, failed=True)  # the same app failed again
                popen.return_value.poll.return_value = 0
                now[0] += self.catch_up.RETRY_SECONDS - 1
                self.assertFalse(catcher.tend(self.told.append), "not within the hour")
                popen.return_value.poll.return_value = None
                now[0] += 1
            record = self.catch_up.read()
            self.assertEqual((record["owed"], record["outcome"], record["code"], record["tries"]),
                             ("0.1.0", "failed", 0, 3))
            self.assertFalse(catcher.tend(self.told.append))
            now[0] += 100 * self.catch_up.RETRY_SECONDS
            self.assertFalse(catcher.tend(self.told.append), "three runs for one release, then nothing more")
            self.assertEqual(popen.call_count, self.catch_up.TRIES)
        # A later run that goes well clears the mark and keeps this release.
        self.catch_up.ended(0)
        record = self.catch_up.read()
        self.assertEqual((record["for"], "owed" in record), ("0.1.0", False))
        self.assertFalse(self.catch_up.due())
        # The switch turned on by hand means "from this release on": the mark goes, the release is kept.
        self.catch_up.ended(1)
        self.assertEqual(self.catch_up.read()["owed"], "0.1.0")
        auto_update.change_plugin(True)
        record = self.catch_up.read()
        self.assertEqual((record["for"], "owed" in record), ("0.1.0", False))
        # A mark of an earlier release is owed by a newer cad too, until a run goes well.
        self.catch_up._change(lambda found: {"owed": "0.0.9"})
        self.assertTrue(self.catch_up.due())
        self.assertEqual(self.catch_up.read(), {"owed": "0.0.9"}, "a computer owed a run is not taken as up to date")

    def test_the_switch_off_runs_nothing_and_writes_nothing(self) -> None:
        self.assertFalse(self.catch_up.due())
        self.assertFalse((self.state / self.catch_up.RECORD).exists())

    def test_with_no_record_it_is_this_release_s_and_nothing_runs(self) -> None:
        self.switch_on()
        self.assertFalse(self.catch_up.due(), "never right after a fresh install, nor on a computer that had it on")
        self.assertEqual(self.catch_up.read(), {"for": "0.1.0"})
        self.assertFalse(self.catch_up.due())

    def test_a_newer_cad_runs_it_once_by_its_own_command_detached_its_output_logged(self) -> None:
        self.switch_on()
        self.catch_up.noted("0.0.9")
        self.assertTrue(self.catch_up.due())
        catcher = self.catch_up.Catcher(wait=0.0)  # a server started a while ago
        # A server started under an earlier release's run, or a hosted install command's way of saying a run ends
        # badly, passes neither on: its run is named by this release's own mark alone.
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen, \
                mock.patch.dict(os.environ, {"PYTHONPATH": "/src", self.catch_up.ATTEMPT_ENV: "6.0",
                                             self.catch_up.FAILED_ENV: "1"}):
            popen.return_value.poll.return_value = None  # still running
            self.assertTrue(catcher.tend(self.told.append))
            self.assertFalse(catcher.tend(self.told.append), "never a second while this server's run runs")
        (line,), options = popen.call_args
        self.assertEqual(line, [str(auto_update.tool_command(self.tool)), "plugin", "install"])
        self.assertEqual(self.told, ["cad 0.1.0 is newer than the one the plugin is up to date for: `cad plugin "
                                     "install` runs once now, in the background"])
        record = self.catch_up.read()
        self.assertEqual((record["for"], record["release"], record["tries"], record["outcome"]),
                         ("0.0.9", "0.1.0", 1, "underway"))
        self.assertEqual(options["env"][self.catch_up.SERVER_ENV], str(record["at"]))
        for name in ("PYTHONPATH", self.catch_up.ATTEMPT_ENV, self.catch_up.FAILED_ENV):
            self.assertNotIn(name, options["env"])
        self.assertEqual(Path(options["stdout"].name), self.state / auto_update.INSTALL_LOG)
        self.assertEqual(options["start_new_session" if os.name != "nt" else "creationflags"],
                         True if os.name != "nt" else 0x08000000 | 0x00000200)
        self.assertEqual(popen.call_count, 1)
        self.assertFalse(self.catch_up.due(), "underway: waited for, whichever server began it")
        with mock.patch.dict(os.environ, {self.catch_up.SERVER_ENV: str(record["at"])}):
            self.catch_up.ended(0)
        record = self.catch_up.read()
        self.assertEqual((record["for"], record["outcome"], record["code"]), ("0.1.0", "ok", 0))
        self.assertFalse(self.catch_up.due(), "up to date")
        self.assertEqual(self.catch_up.last("0.1.0"), "ok")

    def test_a_run_that_exited_without_saying_how_it_ended_is_kept_as_failed_with_its_exit_status(self) -> None:
        self.switch_on()
        self.catch_up.noted("0.0.9")
        catcher = self.catch_up.Catcher(wait=0.0)  # a server started a while ago
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen:
            popen.return_value.poll.return_value = None
            self.assertTrue(catcher.tend(self.told.append))
            popen.return_value.poll.return_value = 7  # it crashed before it could say
            self.assertFalse(catcher.tend(self.told.append), "and nothing again within the hour")
        record = self.catch_up.read()
        self.assertEqual((record["outcome"], record["code"], record["tries"]), ("failed", 7, 1))
        self.assertEqual(self.catch_up.last("0.1.0"), "failed")

    def test_a_server_begins_none_in_its_first_minute_and_one_once_it_has_passed(self) -> None:
        """A person's install command that updated cad restarted the server, and goes on to the plugin a moment later:
        the server's first minute (``START_SECONDS``, by its own monotonic clock from its start) is that command's."""
        self.switch_on()
        self.catch_up.noted("0.0.9")
        before = self.catch_up.read()
        clock = [5000.0]
        catcher = self.catch_up.Catcher(clock[0], clock=lambda: clock[0])
        self.assertEqual((catcher.wait, self.catch_up.START_SECONDS), (60.0, 60.0))
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen:
            popen.return_value.poll.return_value = None
            for seconds in (0.0, 1.0, self.catch_up.START_SECONDS - 0.5):
                clock[0] = 5000.0 + seconds
                self.assertFalse(catcher.tend(self.told.append), seconds)
            popen.assert_not_called()
            self.assertEqual(self.catch_up.read(), before, "nothing kept, no try spent")
            clock[0] = 5000.0 + self.catch_up.START_SECONDS
            self.assertTrue(catcher.tend(self.told.append))
        self.assertEqual(popen.call_count, 1)
        self.assertEqual((self.catch_up.read()["tries"], self.catch_up.read()["outcome"]), (1, "underway"))
        # Made with no start, it starts now, by the monotonic clock.
        fresh = self.catch_up.Catcher()
        self.assertLess(abs(fresh.started - time.monotonic()), 5.0)
        self.assertIs(fresh.clock, time.monotonic)

    def test_while_a_run_holds_the_lock_the_server_begins_none_and_keeps_nothing(self) -> None:
        """A person's run (or the hosted install command's) holds the lock: the server's tending begins nothing and
        leaves the record exactly as it was, so no try is spent; with the lock free and the plugin up to date for this
        release (that run kept it), still nothing; free and not up to date, one run."""
        from cad._state import file_lock

        self.switch_on()
        self.catch_up.noted("0.0.9")
        record = self.state / self.catch_up.RECORD
        before = record.read_bytes()
        catcher = self.catch_up.Catcher(wait=0.0)
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen:
            popen.return_value.poll.return_value = None
            with file_lock.exclusive(self.state / self.catch_up.LOCK):
                self.assertTrue(self.catch_up.due(), "the rule alone would run it")
                self.assertFalse(catcher.tend(self.told.append))
                self.assertFalse(catcher.tend(self.told.append), "at every tending while it is held")
                self.assertEqual(record.read_bytes(), before)
                self.assertEqual(self.told, [])
            popen.assert_not_called()
            self.catch_up.noted("0.1.0")  # that run ended well: up to date for this release
            after = record.read_bytes()
            self.assertFalse(catcher.tend(self.told.append))
            popen.assert_not_called()
            self.assertEqual(record.read_bytes(), after)
            self.catch_up.noted("0.0.9")  # free, and not up to date
            self.assertTrue(catcher.tend(self.told.append))
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(self.catch_up.read()["tries"], 1)

    def test_a_failed_run_is_tried_again_at_most_three_runs_each_an_hour_after_the_last_never_in_a_loop(self) -> None:
        self.switch_on()
        self.catch_up.noted("0.0.9")
        now = 1_000_000.0
        for tries in range(1, self.catch_up.TRIES + 1):
            with self.subTest(tries=tries):
                self.assertTrue(self.catch_up.due(now=now))
                self.begun(now=now)
                with mock.patch.dict(os.environ, {self.catch_up.SERVER_ENV: str(now)}):
                    self.catch_up.ended(1)
                self.assertEqual((self.catch_up.read()["tries"], self.catch_up.read()["outcome"]), (tries, "failed"))
                self.assertEqual(self.catch_up.read()["for"], "0.0.9", "a failure writes none")
                self.assertFalse(self.catch_up.due(now=now), "not by the same tending")
                self.assertFalse(self.catch_up.due(now=now + self.catch_up.RETRY_SECONDS - 1), "nor within the hour")
                now += self.catch_up.RETRY_SECONDS
        self.assertFalse(self.catch_up.due(now=now + 100 * self.catch_up.RETRY_SECONDS), "and never again")
        with mock.patch.object(cad, "__version__", "0.1.1"):
            self.assertTrue(self.catch_up.due(now=now), "a newer cad gets runs of its own")

    def test_two_servers_never_both_begin_and_a_run_underway_of_any_release_is_waited_for(self) -> None:
        """``due`` and ``begin`` are one step: ``begin`` asks the record again under the lock, so a server that asked
        ``due`` before another kept its run begins none; a newer cad waits for an older release's run underway, and
        begins none where a run ended well since it asked."""
        self.switch_on()
        self.catch_up.noted("0.0.9")
        now = 1_000_000.0
        self.assertTrue(self.catch_up.due(now=now), "both servers ask, and are told to run it")
        first, _popen = self.begun(now=now)
        self.assertIsNotNone(first)
        second, popen = self.begun(now=now + 1)
        self.assertIsNone(second, "the second begins none")
        popen.assert_not_called()
        self.assertEqual((self.catch_up.read()["at"], self.catch_up.read()["tries"]), (now, 1))
        with mock.patch.object(cad, "__version__", "0.2.0"):  # a newer cad, the older release's run underway
            self.assertFalse(self.catch_up.due(now=now + 60), "waited for")
            self.assertIsNone(self.begun(now=now + 60)[0])
            self.assertEqual(self.catch_up.read()["release"], "0.1.0")
            stale = now + self.catch_up.RETRY_SECONDS
            self.assertTrue(self.catch_up.due(now=stale), "a run begun an hour ago, never ended: no longer waited for")
            self.catch_up.noted("0.2.0")  # a run that ended well since `due` was asked (another server's)
            self.assertIsNone(self.begun(now=stale)[0], "up to date: none begun")
        self.assertEqual(self.catch_up.read()["release"], "0.1.0")

    def test_two_servers_of_two_releases_taking_turns_never_set_each_other_s_count_back(self) -> None:
        """Two servers on one state folder, one of an earlier release left running beside the newer one (another
        engine folder, which no newer client reaches), and an app's step that fails at every run: each run of one
        release came between the other's, and when only the last run was kept, each server began a run at every
        tending, taking turns, with no end. Counted for each release: one run each in the hour, at most ``TRIES``
        each for good."""
        self.switch_on()
        self.catch_up.noted("0.0.9")
        servers = {"0.1.0": self.catch_up.Catcher(wait=0.0), "0.1.1": self.catch_up.Catcher(wait=0.0)}
        now = [1_000_000.0]
        with mock.patch.object(self.catch_up.subprocess, "Popen") as popen, mock.patch("time.time", lambda: now[0]):
            popen.return_value.poll.return_value = 0  # each run ends as soon as it began (below)
            begun: list[str] = []

            def tendings(count: int) -> None:
                for _ in range(count):
                    for release, catcher in servers.items():
                        with mock.patch.object(cad, "__version__", release):
                            if catcher.tend(self.told.append):
                                begun.append(release)
                                record = self.catch_up.read()
                                # The run is the installed cad's command, the newer one: its app failed again.
                                with mock.patch.object(cad, "__version__", "0.1.1"), \
                                        mock.patch.dict(os.environ, {self.catch_up.SERVER_ENV: str(record["at"])}):
                                    self.catch_up.ended(0, failed=True)
                        now[0] += 15.0  # each server tends every 30 seconds

            tendings(60)  # half an hour of tendings
            self.assertEqual(sorted(begun), ["0.1.0", "0.1.1"], "one run of each release in the hour, no more")
            for _ in range(10):
                now[0] += self.catch_up.RETRY_SECONDS
                tendings(4)
        self.assertEqual((begun.count("0.1.0"), begun.count("0.1.1")), (self.catch_up.TRIES, self.catch_up.TRIES))
        self.assertEqual(popen.call_count, 2 * self.catch_up.TRIES)
        self.assertEqual(self.catch_up.read()["tried"]["0.1.1"]["tries"], self.catch_up.TRIES)

    def test_a_run_that_never_said_how_it_ended_counts_as_tried_and_failed(self) -> None:
        self.switch_on()
        self.catch_up.noted("0.0.9")
        process, popen = self.begun(now=1_000_000.0)
        self.assertIs(process, popen.return_value)
        self.assertFalse(self.catch_up.due(now=1_000_000.0 + 60))
        self.assertEqual(self.catch_up.last("0.1.0", now=1_000_000.0 + 60), "underway")
        later = 1_000_000.0 + self.catch_up.RETRY_SECONDS
        self.assertEqual(self.catch_up.last("0.1.0", now=later), "failed")
        self.assertTrue(self.catch_up.due(now=later))
        with mock.patch.object(self.catch_up.subprocess, "Popen", side_effect=OSError("no such file")):
            self.assertIsNone(self.catch_up.begin(self.told.append, now=later))
        record = self.catch_up.read()
        self.assertEqual((record["tries"], record["outcome"], record["code"]), (2, "failed", None))
        self.assertIn("`cad plugin install` could not start: no such file", self.told)

    def test_the_time_is_read_once_the_lock_is_held_so_a_run_begun_while_this_server_waited_is_waited_for(self) -> None:
        """Another server keeps its run while this one waits for the state folder's lock: this one's time, read once
        the lock is held, is after that run's, which is underway and waited for. Read before the lock, it would be
        before it, which counts as a clock set back, and a second run would begin."""
        import itertools

        self.switch_on()
        self.catch_up.noted("0.0.9")
        clock = itertools.count(1_000_000)
        real = self.catch_up._change

        def another_first(change):
            real(lambda kept: {**kept, "release": "0.1.0", "at": float(next(clock)), "tries": 1, "outcome": "underway"})
            return real(change)

        with mock.patch.object(self.catch_up.time, "time", side_effect=lambda: float(next(clock))), \
                mock.patch.object(self.catch_up, "_change", side_effect=another_first), \
                mock.patch.object(self.catch_up.subprocess, "Popen") as popen:
            self.assertFalse(self.catch_up.Catcher(wait=0.0).tend(self.told.append))
        popen.assert_not_called()
        self.assertEqual((self.catch_up.read()["tries"], self.catch_up.read()["outcome"]), (1, "underway"))

    def test_the_hard_stop_closes_the_run_s_record_and_ends_the_process_waiting_on_nothing(self) -> None:
        """``HardStop``, its time come (``_stop``, here by hand: the clock is the standard library's) and the
        process's end stood in for: a run still going is kept as stopped, says its last words once, and the process
        ends with 124 -- whatever those words wait on; a run that ended by itself says nothing twice; a command that
        is done is left alone. A whole command ended by it: ``plugin/test_command.py``."""
        import threading

        from cad._plugin import computer

        catch_up = self.catch_up
        self.assertEqual(catch_up.STOPPED, computer.STOPPED)
        underway = {"for": "0.0.9", "release": "0.1.0", "at": 7.0, "tries": 1, "outcome": "underway"}

        def stopped(stop) -> tuple:
            self.addCleanup(stop.cancel)
            with mock.patch.object(catch_up.os, "_exit") as gone:
                stop._stop()
            found = catch_up.read()
            return [call.args for call in gone.call_args_list], found["outcome"], found.get("code")

        with mock.patch.dict(os.environ, {catch_up.SERVER_ENV: "7.0"}):
            said: list[str] = []
            catch_up._change(lambda _found: dict(underway))
            stop = catch_up.HardStop(900.0, lambda: said.append(catch_up.read()["outcome"]))
            self.assertEqual(stop._timer.interval, 900.0 + catch_up.GRACE_SECONDS, "the deadline, and a short grace")
            self.assertTrue(stop._timer.daemon, "never what keeps the process from exiting")
            self.assertEqual(stopped(stop), ([(124,)], "failed", 124))
            self.assertEqual(said, ["failed"], "its last words, once the record is closed")
            # The run ended by itself: its record and its count are its own, and the stop only ends the process.
            catch_up._change(lambda _found: dict(underway))
            stop = catch_up.HardStop(900.0, lambda: said.append("twice"))
            stop.over()
            self.assertEqual(stopped(stop), ([(124,)], "underway", None))
            # The command is done: nothing is ended.
            stop = catch_up.HardStop(900.0, lambda: said.append("twice"))
            stop.cancel()
            self.assertEqual(stopped(stop), ([], "underway", None))
            self.assertTrue(stop._timer.finished.is_set())
            # What hangs may hold the state folder's lock, which closing the record waits on: that is not waited for.
            # The process ends, and the server that began the run keeps it as failed (``Catcher``).
            held = threading.Event()
            self.addCleanup(held.set)
            with mock.patch.object(catch_up, "ended", lambda _code: held.wait()), \
                    mock.patch.object(catch_up, "CLOSE_SECONDS", 0.0):
                self.assertEqual(stopped(catch_up.HardStop(900.0, lambda: said.append("late"))),
                                 ([(124,)], "underway", None))
        self.assertEqual(said, ["failed"])

    def test_however_cad_got_newer_a_typed_update_or_one_by_hand_the_server_catches_up(self) -> None:
        self.switch_on()
        self.catch_up.noted("0.1.0")
        self.assertFalse(self.catch_up.due())
        # `cad update` typed (or `uv tool upgrade cad`): the cad the server now runs is newer.
        with mock.patch.object(cad, "__version__", "0.2.0"):
            self.assertTrue(self.catch_up.due())
            self.begun()
            self.assertEqual(self.catch_up.read()["release"], "0.2.0")

    def test_never_where_the_check_is_off_a_test_says_so_no_global_install_a_development_build_or_the_bridge_owes_it(
            self) -> None:
        from cad._compat.bridge import install_script

        self.switch_on()
        self.catch_up.noted("0.0.9")
        self.assertTrue(self.catch_up.due())
        with mock.patch.object(updates, "checking", return_value=False):  # CAD_UPDATE_CHECK=0, CI
            self.assertFalse(self.catch_up.due())
        with mock.patch.dict(os.environ, {install_script.INSTALLER_ENV: ""}):  # a test's: the server runs nothing
            self.assertTrue(self.catch_up.silenced())
            self.assertFalse(self.catch_up.due())
        with mock.patch.dict(os.environ):  # the variable names the bridge's command: `cad plugin install` needs none
            del os.environ[install_script.INSTALLER_ENV]
            self.assertTrue(self.catch_up.due())
        with mock.patch.object(sys, "prefix", str(self.tmp)):  # not a global install
            self.assertFalse(self.catch_up.due())
        with mock.patch.object(cad, "__version__", "0.1.0-dev.20261118"):
            self.assertFalse(self.catch_up.due())
        # BRIDGE-ONLY: install mode owed is the bridge's one run; ended well, its command's last step wrote the record.
        install_script.owe("0.1.0")
        self.assertFalse(self.catch_up.due())
        record = install_script.read()
        install_script._write({**record, "state": install_script.DONE})
        auto_update.change_plugin(True, "0.1.0")  # `cad plugin update auto on`, the install command's last step
        self.assertFalse(self.catch_up.due(), "no second run after the bridge's")
        self.assertEqual(self.catch_up.read()["for"], "0.1.0")

    def test_the_bridge_s_run_done_with_an_app_failed_holds_nothing_back_and_leaves_a_run_owed(self) -> None:
        """BRIDGE-ONLY. While install mode is owed, its run is the computer's one; it is done once cad is installed,
        whatever the apps did, and where an app's step failed the plugin is then this rule's: held back no longer, and
        owed a run for the release install mode was owed for, though no run of the global install marked it (here the
        plugin's step ran a cad from uv's cache, or none could run it)."""
        from cad._compat.bridge import install_script

        self.switch_on()
        self.catch_up.noted("0.0.9")
        install_script.owe("0.1.0", now=1000.0)
        self.assertFalse(self.catch_up.due(), "held while install mode is owed")
        # An attempt begun at 1000.0 whose report says cad is there and an app's step failed.
        install_script._write({**install_script.read(), "attempts": 1, "first": 1000.0, "last": 1000.0,
                               "outcome": install_script.RUNNING})
        (self.state / install_script.REPORT).write_text(json.dumps({"setup": 0, "apps": {
            "claude": "installed", "gemini": "failed"}}), encoding="utf-8")
        self.assertFalse(self.catch_up.due(), "held while it runs")
        install_script.Carrier(began=0.0).tend("0.1.0", self.told.append, mono=10.0, wall=1100.0)
        self.assertEqual(install_script.read()["state"], install_script.DONE)
        self.assertEqual(self.catch_up.read(), {"for": "0.0.9", "owed": "0.1.0"})
        self.assertTrue(self.catch_up.due(), "the plugin is this rule's now")
        self.begun()
        self.assertEqual((self.catch_up.read()["release"], self.catch_up.read()["tries"]), ("0.1.0", 1))

    def test_turned_on_by_an_install_run_ending_badly_it_is_on_and_nothing_is_taken_as_up_to_date(self) -> None:
        """The hosted install command turns the switch on as its last step wherever cad is there, and says how its run
        is ending (``FAILED_ENV``), as it did for 0.11.12 and 0.11.13, which read it the same way: ending badly, the
        switch is on and ``for`` stays as it was, so the server runs the command again for this release; ending well,
        or typed by a person, ``for`` is this release. By the command itself and by the server alike."""
        from cad._viewer.service import switch_plugin

        self.catch_up.noted("0.0.9")  # an earlier run ended well, for 0.0.9
        for by_the_server in (False, True):
            with self.subTest(by_the_server=by_the_server):
                auto_update.change_plugin(False)
                self.catch_up._change(lambda found: {**found, "for": "0.0.9"})
                answer = (lambda request: switch_plugin(request)) if by_the_server else (lambda _r: {"failed":
                                                                                                    "unknown request"})
                with mock.patch.object(client, "request", side_effect=lambda request, **_o: answer(request)) as asked, \
                        mock.patch.dict(os.environ, {self.catch_up.FAILED_ENV: "1"}):
                    self.assertEqual(self.cli("update", "auto", "on", main=plugin_command.main),
                                     (0, "plugin update auto: on\n", ""))
                self.assertEqual(asked.call_args.args[0], {"op": "plugin_auto_update", "on": True, "release": "0.1.0",
                                                           "note": False})
                self.assertTrue(auto_update.plugin_switch())
                self.assertEqual(self.catch_up.read()["for"], "0.0.9", "nothing taken as up to date")
                self.assertTrue(self.catch_up.due(), "so the server runs the command again for this release")
                for ending in ("", None):  # ending well (the install command says so), or a person typing it
                    self.catch_up._change(lambda found: {**found, "for": "0.0.9"})
                    with mock.patch.object(client, "request", side_effect=lambda request, **_o: answer(request)) \
                            as asked, mock.patch.dict(os.environ, {} if ending is None else
                                                      {self.catch_up.FAILED_ENV: ending}):
                        if ending is None:
                            os.environ.pop(self.catch_up.FAILED_ENV, None)
                        self.cli("update", "auto", "on", main=plugin_command.main)
                    self.assertNotIn("note", asked.call_args.args[0])
                    self.assertEqual(self.catch_up.read()["for"], "0.1.0", "from this release on")
                # A cad that is no global install (the newest release, run from uv's cache) asks as a run ending
                # badly does: the switch, and nothing of its own release, which the installed cad may never reach.
                self.catch_up._change(lambda found: {**found, "for": "0.0.9"})
                with mock.patch.object(client, "request", side_effect=lambda request, **_o: answer(request)) as asked, \
                        mock.patch.object(sys, "prefix", str(self.tmp)), \
                        mock.patch.object(cad, "__version__", "9.0.0"):
                    self.assertTrue(plugin_command._keep(True, note=True))
                    self.catch_up.ended(0)
                self.assertEqual(asked.call_args.args[0], {"op": "plugin_auto_update", "on": True, "release": "9.0.0",
                                                           "note": False})
                self.assertEqual(self.catch_up.read()["for"], "0.0.9")
        # No record at all (a computer where no run ever ended well), the run ending badly: nothing written; the rule
        # for no record then takes this release as up to date, and the command runs once cad is newer.
        (self.state / self.catch_up.RECORD).unlink()
        with mock.patch.object(client, "request", return_value={"failed": "unknown request"}), \
                mock.patch.dict(os.environ, {self.catch_up.FAILED_ENV: "1"}):
            self.cli("update", "auto", "on", main=plugin_command.main)
        self.assertFalse((self.state / self.catch_up.RECORD).exists())

    def test_turning_it_on_takes_the_command_as_up_to_date_for_the_cad_that_asked(self) -> None:
        from cad._viewer.service import switch_plugin

        auto_update.change_plugin(True, "0.3.0")
        self.assertEqual(self.catch_up.read()["for"], "0.3.0")
        auto_update.change_plugin(False)
        self.assertEqual(self.catch_up.read()["for"], "0.3.0", "turned off: the record stays")
        self.assertEqual(switch_plugin({"op": "plugin_auto_update", "on": True, "release": "0.4.0"}),
                         {"ok": True, "on": True})
        self.assertEqual(self.catch_up.read()["for"], "0.4.0", "the asking cad's, not the server's")
        self.assertEqual(switch_plugin({"op": "plugin_auto_update", "on": True}), {"ok": True, "on": True})
        self.assertEqual(self.catch_up.read()["for"], "0.1.0", "an earlier command's: this server's")
        with mock.patch.object(client, "request", return_value={"failed": "unknown request"}) as asked:
            self.cli("update", "auto", "on", main=plugin_command.main)
        self.assertEqual(asked.call_args.args[0], {"op": "plugin_auto_update", "on": True, "release": "0.1.0"})

    def test_the_server_catches_up_then_counts_at_its_start_and_never_while_it_stops(self) -> None:
        import threading

        from cad._viewer.service import Service

        calls: list[str] = []
        stand_in = types.SimpleNamespace(draining=False, stopping=threading.Event(), tidied=float("-inf"),
                                         catching=types.SimpleNamespace(tend=lambda told: calls.append("catch up")))
        with mock.patch.object(auto_update, "report", side_effect=lambda: calls.append("count")):
            Service.caught_up(stand_in)
            stand_in.stopping.set()
            Service.caught_up(stand_in)
        self.assertEqual(calls, ["catch up", "count"])


class UpdateCountTest(Case):
    """Each ended attempt of cad's own update counted once (``auto_update.report``, ``event``): the event each kind of
    record makes, marked as counted, the one before a new attempt counted first, and the wait for the install
    command's run for the cad an update installed."""

    def setUp(self) -> None:
        super().setUp()
        from cad._update import plugin_catch_up

        self.catch_up = plugin_catch_up

    def ended(self, **fields) -> dict:
        record = {"release": "0.2.0", "from": "0.1.0", "at": 5.0, "tries": 1, "ended": 6.0, "outcome": "installed",
                  "detail": "uv said", "installer": "uv", "asked": False, **fields}
        auto_update._keep(self.state / auto_update.RECORD, record)
        return record

    def test_each_kind_of_record_is_the_event_it_makes(self) -> None:
        base = {"earlier": "0.1.0", "reason": None, "tries": 1, "installer": "uv", "asked": False, "plugin": "none",
                "cause": None}
        for fields, made in (
                ({}, {"outcome": "installed"}),
                ({"outcome": "current"}, {"outcome": "current", "cause": "none"}),
                ({"outcome": "current", "cause": "unknown"}, {"outcome": "current", "cause": "unknown"}),
                ({"outcome": "current", "detail": "cad 0.2.0 is installed"}, {"outcome": "current", "cause": "already"}),
                ({"outcome": "failed", "detail": "uv said no", "tries": 2, "cause": "disk_full"},
                 {"outcome": "failed", "reason": "upgrade", "tries": 2, "cause": "disk_full"}),
                ({"outcome": "failed", "detail": "it built cad 0.0.9, which it may not end on"},
                 {"outcome": "failed", "reason": "older", "cause": "none"}),
                # a release before's `--major` that did not cross: a newer release than the one that ran, never `older`
                ({"outcome": "failed", "detail": "it installed 0.1.5, not 1.0.0", "major": True},
                 {"outcome": "failed", "reason": "upgrade", "cause": "none"}),
                ({"outcome": "failed", "restored": True, "cause": "network"},
                 {"outcome": "restored", "reason": "upgrade", "cause": "network"}),
                ({"outcome": "failed", "restored": False}, {"outcome": "failed", "reason": "put_back", "cause": "none"}),
                ({"outcome": "failed", "cause": "helper_start"}, {"outcome": "failed", "reason": "upgrade",
                                                                  "cause": "helper_start"}),
                ({"asked": True, "installer": "pipx"}, {"outcome": "installed", "asked": True, "installer": "pipx"}),
                ({"installer": None, "asked": None}, {"outcome": "installed"}),  # kept before it named them: this cad's
                # Still underway past its hour: its helper died, with a word or without one.
                ({"outcome": "underway", "tries": 2, "asked": True}, {"outcome": "lost", "tries": 2, "asked": True,
                                                                      "cause": "lost"}),
                ({"outcome": "underway", "cause": "helper_crash"}, {"outcome": "lost", "cause": "helper_crash"}),
        ):
            with self.subTest(fields=fields):
                self.assertEqual(auto_update.event(self.ended(**fields)), {**base, **made})
        self.assertIsNone(auto_update.event({"release": "0.2.0", "at": time.time(), "outcome": "underway"}), "not ended")
        self.assertIsNone(auto_update.event({"release": "0.2.0", "at": time.time(), "outcome": "underway",
                                             "cause": "helper_crash"}), "held for its hour as any attempt underway")

    def test_a_newer_cad_s_count_says_how_the_install_command_s_run_for_it_went_and_waits_while_it_runs(self) -> None:
        record = self.ended()
        self.catch_up._change(lambda found: {**found, "release": "0.2.0", "at": time.time(), "tries": 1,
                                             "outcome": "underway"})
        self.assertIs(auto_update.event(record), auto_update.WAIT)
        with mock.patch("cad._telemetry.recorder.update") as counted, \
                mock.patch.object(cad, "__version__", "0.2.0"):  # a server of the release it installed
            self.assertFalse(auto_update.report(), "waits for it")
        counted.assert_not_called()
        for outcome in ("ok", "failed"):
            with self.subTest(outcome=outcome):
                self.catch_up._change(lambda found: {**found, "outcome": outcome})
                self.assertEqual(auto_update.event(record)["plugin"], outcome)
        self.catch_up._change(lambda found: {**found, "release": "0.1.9"})
        self.assertEqual(auto_update.event(record)["plugin"], "none", "none ran for it")
        self.assertEqual(auto_update.event(self.ended(outcome="current"))["plugin"], "none")

    def test_the_plugin_field_counts_only_a_run_begun_since_the_attempt_began(self) -> None:
        record = self.ended()  # the attempt began at 5.0
        self.catch_up._change(lambda found: {**found, "release": "0.2.0", "at": 4.0, "tries": 1, "outcome": "ok"})
        self.assertEqual(auto_update.event(record)["plugin"], "none", "a run begun before this attempt is another's")
        self.catch_up._change(lambda found: {**found, "at": 5.0})
        self.assertEqual(auto_update.event(record)["plugin"], "ok")

    def test_a_new_attempt_counts_the_one_before_even_while_its_install_command_runs(self) -> None:
        """No event is dropped: where the attempt before still waits for the install command's run for the cad it
        installed, a new attempt counts it as it stands, that run ``underway``."""
        self.ended()
        self.catch_up._change(lambda found: {**found, "release": "0.2.0", "at": time.time(), "tries": 1,
                                             "outcome": "underway"})
        with mock.patch("cad._telemetry.recorder.update") as counted, \
                mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            with mock.patch.object(cad, "__version__", "0.2.0"):  # a server of the release it installed
                self.assertFalse(auto_update.report(), "the server's own count waits for it")
            counted.assert_not_called()
            self.assertTrue(auto_update.trigger("0.2.1", automatic=False))
        counted.assert_called_once_with(earlier="0.1.0", outcome="installed", reason=None, tries=1, installer="uv",
                                        asked=False, plugin="underway", cause=None)
        from cad._telemetry import recorder as analytics

        self.assertEqual(analytics._update_event("0.1.0", "installed", None, 1, "uv", False, "underway")["plugin"],
                         "underway", "a word the sender keeps and sends")
        self.assertIsNone(analytics._update_event("0.1.0", "current", None, 1, "uv", False, "underway"))

    def test_the_sender_keeps_every_cause_of_each_outcome_and_no_other_word(self) -> None:
        """``cause`` (schema 13's) on every outcome but ``installed``, a word of that outcome's (``UPDATE_CAUSES``);
        none given, ``none`` (an update a release before it kept). Every word an attempt's record keeps is sent for
        one outcome or another."""
        from cad._telemetry import recorder as analytics

        def made(outcome: str, cause: object) -> dict | None:
            return analytics._update_event("0.1.0", outcome, "upgrade" if outcome in ("failed", "restored") else None,
                                           0 if outcome == "blocked" else 1, "uv", False, "none", cause)

        for outcome in sorted(analytics.UPDATE_OUTCOMES - {"installed"}):
            for cause in sorted(set().union(*analytics.UPDATE_CAUSES.values())):
                with self.subTest(outcome=outcome, cause=cause):
                    found = made(outcome, cause)
                    self.assertEqual(found is not None, cause in analytics.UPDATE_CAUSES[outcome])
                    if found is not None:
                        self.assertEqual(found["cause"], cause)
            for word in ("eaccess", "Failed to fetch: https://pypi.org/simple/cad/", "", 7, True, "NETWORK"):
                self.assertIsNone(made(outcome, word), (outcome, word))
        self.assertEqual(made("failed", None)["cause"], "none")
        self.assertIsNone(made("lost", None), "a lost attempt always says which")
        self.assertNotIn("cause", made("installed", None))
        self.assertIsNone(made("installed", "network"), "an update that installed a newer cad names none")
        self.assertEqual(set().union(*analytics.UPDATE_CAUSES.values()) - {"already", "none"}, set(helper.CAUSES))

    def test_counted_once_and_marked_so(self) -> None:
        self.ended(outcome="failed", detail="uv said no", restored=True)
        with mock.patch("cad._telemetry.recorder.update") as counted:
            self.assertTrue(auto_update.report())
            self.assertFalse(auto_update.report(), "once")
        counted.assert_called_once_with(earlier="0.1.0", outcome="restored", reason="upgrade", tries=1,
                                        installer="uv", asked=False, plugin="none", cause="none")
        self.assertTrue(auto_update.last()["reported"])
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "at": time.time(), "outcome": "underway"})
        with mock.patch("cad._telemetry.recorder.update") as counted:
            self.assertFalse(auto_update.report(), "underway: nothing ended yet")
        counted.assert_not_called()
        (self.state / auto_update.RECORD).unlink()
        self.assertFalse(auto_update.report(), "no attempt")

    def test_an_update_that_installed_a_newer_cad_is_counted_by_a_server_of_that_release_alone(self) -> None:
        """The count says the version that counted it (``analytics.source``): one of the release left -- a second
        server of it on the same state folder that the update did not stop -- or of any other would say the update
        arrived where it did not. Such a server leaves it for the new release's; an outcome that installed nothing
        newer is the release before's to count, which runs again."""
        self.ended()  # 0.1.0 to 0.2.0; this process is 0.1.0's
        with mock.patch("cad._telemetry.recorder.update") as counted:
            self.assertFalse(auto_update.report(), "the release left")
            with mock.patch.object(cad, "__version__", "0.1.5"):
                self.assertFalse(auto_update.report(), "another release")
            counted.assert_not_called()
            self.assertFalse(auto_update.last().get("reported"), "left for the release it installed")
            with mock.patch.object(cad, "__version__", "0.2.0"):
                self.assertTrue(auto_update.report())
        counted.assert_called_once_with(earlier="0.1.0", outcome="installed", reason=None, tries=1, installer="uv",
                                        asked=False, plugin="none", cause=None)
        self.ended(outcome="failed", detail="uv said no", restored=True)
        with mock.patch("cad._telemetry.recorder.update") as counted:
            self.assertTrue(auto_update.report(), "the release before runs again: its own count")
        counted.assert_called_once()

    def test_a_new_attempt_counts_the_one_before_it_replaces(self) -> None:
        self.ended(outcome="failed", detail="uv said no", release="0.2.0")
        with mock.patch("cad._telemetry.recorder.update") as counted, \
                mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            self.assertTrue(auto_update.trigger("0.2.1", automatic=False))
        counted.assert_called_once_with(earlier="0.1.0", outcome="failed", reason="upgrade", tries=1,
                                        installer="uv", asked=False, plugin="none", cause="none")
        self.assertEqual((auto_update.last()["release"], auto_update.last()["outcome"]), ("0.2.1", "underway"))

    def test_an_attempt_that_never_said_how_it_ended_is_counted_lost_once_past_its_hour(self) -> None:
        """Its helper died: the record stays underway. Held for its hour as any attempt underway, then counted once,
        ``lost``, by the server or by the attempt that takes its place."""
        now = time.time()
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0",
                                                            "at": now, "tries": 1, "outcome": "underway",
                                                            "installer": "uv", "asked": False})
        with mock.patch("cad._telemetry.recorder.update") as counted:
            self.assertFalse(auto_update.report(), "underway")
            with mock.patch.object(auto_update.time, "time", return_value=now + auto_update.RETRY_SECONDS):
                self.assertTrue(auto_update.report())
                self.assertFalse(auto_update.report(), "once")
        counted.assert_called_once_with(earlier="0.1.0", outcome="lost", reason=None, tries=1, installer="uv",
                                        asked=False, plugin="none", cause="lost")
        self.assertEqual(auto_update.last()["outcome"], "underway", "the record kept as it was, marked counted")
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0",
                                                            "at": now - auto_update.RETRY_SECONDS, "tries": 1,
                                                            "outcome": "underway", "cause": "helper_crash",
                                                            "installer": "uv"})
        with mock.patch("cad._telemetry.recorder.update") as counted, \
                mock.patch.object(auto_update.subprocess, "Popen"), \
                mock.patch.object(sys, "_base_executable", str(self.tmp / "python3"), create=True):
            self.assertTrue(auto_update.trigger("0.2.1", automatic=False))
        counted.assert_called_once_with(earlier="0.1.0", outcome="lost", reason=None, tries=1, installer="uv",
                                        asked=False, plugin="none", cause="helper_crash")


class BlockedCountTest(Case):
    """An automatic update that is due and cannot begin (``auto_update.blocked``) counted once for each release the
    feed calls for, from the release that runs (``auto_update._blocked``): ``blocked``, its cause, no try made."""

    def test_counted_once_for_each_release_and_never_where_none_is_due(self) -> None:
        with mock.patch.object(auto_update, "find_uv", return_value=None), \
                mock.patch("cad._telemetry.recorder.update") as counted:
            with self.feed("0.1.0"):
                self.assertIsNone(auto_update.due(), "nothing newer: none due, none counted")
            counted.assert_not_called()
            with mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.state)}):
                auto_update.change(False)
                with self.feed("0.2.0"):
                    self.assertIsNone(auto_update.due(), "off: no update is due, so none is blocked")
                auto_update.change(True)
            counted.assert_not_called()
            with self.feed("0.2.0"):
                for _ in range(3):
                    self.assertIsNone(auto_update.due())
                    self.assertIsNone(auto_update.due(fetch=True))
            counted.assert_called_once_with(earlier="0.1.0", outcome="blocked", tries=0, installer="uv", asked=False,
                                            cause="no_installer")
            kept = json.loads((self.state / auto_update.BLOCKED).read_text(encoding="utf-8"))
            self.assertEqual((kept["from"], kept["wanted"], kept["cause"]), ("0.1.0", "0.2.0", "no_installer"))
            with self.feed("0.2.1"):
                self.assertIsNone(auto_update.due())
                self.assertIsNone(auto_update.due())
            self.assertEqual(counted.call_count, 2, "once more for a newer release")
        self.assertFalse((self.state / auto_update.RECORD).exists(), "no attempt: nothing kept of one")
        with mock.patch("cad._telemetry.recorder.update") as counted, self.feed("0.2.2"), \
                mock.patch.object(auto_update, "pinned", return_value=True):
            self.assertIsNone(auto_update.due())
        counted.assert_called_once_with(earlier="0.1.0", outcome="blocked", tries=0, installer="uv", asked=False,
                                        cause="pinned")
        with mock.patch("cad._telemetry.recorder.update") as counted, self.feed("0.2.3"):
            self.assertEqual(auto_update.due(), "0.2.3", "one that can begin is due")
        counted.assert_not_called()

    def test_the_count_is_one_the_sender_keeps(self) -> None:
        from cad._telemetry import recorder as analytics

        self.assertIsNotNone(analytics._update_event("0.1.0", "blocked", None, 0, "uv", False, "none", "no_switch"))
        self.assertIsNone(analytics._update_event("0.1.0", "blocked", None, 1, "uv", False, "none", "no_switch"))


class StartFailedRuleTest(Case):
    """A release whose last automatic try ended with its server not starting (``start_failed``: the release before
    runs again) is not tried again by itself; every other cause follows the schedule, and a typed update tries it."""

    def test_a_server_that_did_not_start_holds_its_release_back_from_the_automatic_update_alone(self) -> None:
        now = 1_000_000.0
        with self.feed("0.2.0", {"0": "0.2.0"}), mock.patch.object(auto_update.subprocess, "Popen"):
            for cause, due in (("start_failed", None), ("broken", "0.2.0"),
                               ("network", "0.2.0")):
                with self.subTest(cause=cause):
                    (self.state / auto_update.TRIED).unlink(missing_ok=True)
                    auto_update._keep(self.state / auto_update.RECORD, {
                        "release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "tries": 1,
                        "outcome": "failed", "cause": cause, "restored": True, "reported": True})
                    self.assertEqual(auto_update.due(now=now + 2 * auto_update.DAY), due)
                    self.assertEqual(auto_update.given_up("0.2.0", auto_update.tries(now)), due is None)
            said, _kept = auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=True)
            self.assertEqual(said, auto_update.BEGUN, "the last cause network: begun")
            auto_update._keep(self.state / auto_update.RECORD, {**auto_update.last(), "outcome": "failed",
                                                                "cause": "start_failed", "reported": True})
            self.assertEqual(auto_update._claim(release="0.2.0", wanted="0.2.0", version="0.1.0", automatic=True), (auto_update.NOT_YET, {}),
                             "asked again in the step that begins one")
            self.assertEqual(auto_update.begin("0.2.0")["outcome"], "underway", "`cad update` tries it")
        with self.feed("0.2.1", {"0": "0.2.1"}):
            self.assertEqual(auto_update.due(now=time.time() + 2 * auto_update.DAY), "0.2.1",
                             "the next release is tried by itself")

    def test_a_release_uv_s_record_of_the_install_keeps_out_is_held_back_as_one_whose_server_did_not_start(self):
        """``held``: the upgrade keeps to uv's record of the install, which leaves the release out, so a try of it
        again by itself would take nothing (and stop the viewer for it where the record could not tell first);
        ``cad update`` still tries it, and the next release is tried by itself."""
        now = 1_000_000.0
        held = {"release": "0.1.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "tries": 1, "outcome": "current",
                "cause": "held", "start": False, "reported": True}
        with self.feed("0.2.0", {"0": "0.2.0"}), mock.patch.object(auto_update.subprocess, "Popen"):
            for asked in (False, True):
                with self.subTest(asked=asked):
                    (self.state / auto_update.TRIED).unlink(missing_ok=True)
                    auto_update._keep(self.state / auto_update.RECORD, {**held, "asked": asked})
                    book = auto_update.tries(now + 2)
                    self.assertEqual((book["tried"]["0.2.0"]["tries"], book["tried"]["0.2.0"]["cause"]),
                                     (0 if asked else 1, "held"))
                    self.assertTrue(auto_update.given_up("0.2.0", book))
                    self.assertIsNone(auto_update.due(now=now + 2 * auto_update.DAY), "not days later either")
            self.assertEqual(auto_update.begin("0.2.0")["outcome"], "underway", "`cad update` tries it")
        with self.feed("0.2.1", {"0": "0.2.1"}):
            self.assertEqual(auto_update.due(now=time.time() + 2 * auto_update.DAY), "0.2.1",
                             "the next release is tried by itself")

    def test_a_person_s_own_update_that_ended_so_holds_the_release_back_as_an_automatic_try_does(self) -> None:
        """A typed update spends no try, and what it showed stands all the same: the server restored a moment ago is
        not stopped again for the same release."""
        now = 1_000_000.0
        typed = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": now, "tries": 1, "asked": True,
                 "outcome": "failed", "cause": "start_failed", "restored": True, "reported": True}
        with self.feed("0.2.0", {"0": "0.2.0"}), mock.patch.object(auto_update.subprocess, "Popen"):
            auto_update._keep(self.state / auto_update.RECORD, typed)
            book = auto_update.tries(now + 2)
            self.assertEqual(book["tried"]["0.2.0"], {"tries": 0, "first": now, "at": now, "cause": "start_failed"},
                             "no try spent")
            self.assertTrue(auto_update.given_up("0.2.0", book))
            self.assertIsNone(auto_update.due(now=now + 2), "not two seconds later")
            self.assertIsNone(auto_update.due(now=now + 2 * auto_update.DAY), "nor days later")
            self.assertIsNone(auto_update.waiting(now=now + 2), "never tried by itself: no next try to name")
            # Its automatic tries before stand as they were, and the cause is the release's now.
            auto_update._keep(self.state / auto_update.TRIED, {"tried": {"0.2.0": {
                "tries": 2, "first": now - 9000, "at": now - 5000, "cause": "network"}}, "recent": [], "seen": now - 5000})
            self.assertEqual(auto_update.tries(now + 2)["tried"]["0.2.0"],
                             {"tries": 2, "first": now - 9000, "at": now - 5000, "cause": "start_failed"})
            # Any other cause of a person's update changes nothing of the automatic one's.
            auto_update._keep(self.state / auto_update.RECORD, {**typed, "cause": "network"})
            self.assertFalse(auto_update.given_up("0.2.0", auto_update.tries(now + 2)))
            # Kept past the record: the next attempt, of whatever release, writes the tries with it.
            auto_update._keep(self.state / auto_update.RECORD, typed)
            (self.state / auto_update.TRIED).unlink()
            self.assertEqual(auto_update.begin("0.2.0")["outcome"], "underway", "`cad update` tries it again")
            kept = json.loads((self.state / auto_update.TRIED).read_text(encoding="utf-8"))
            self.assertEqual(kept["tried"]["0.2.0"]["cause"], "start_failed")


class NoticeTest(Case):
    """A global install with automatic updates on that has stayed behind a release for three days
    says so in one line on stderr after a command's own output, at most once a day (``auto_update.notice``, said by
    ``cad._cli``): never where cad is current, automatic updates are off, an update is underway, or a release
    came out less than three days ago; never on stdout; nothing where its record cannot be written. A clock of the
    test's own (``now=``)."""

    T0 = 1_000_000.0

    def notice(self, at: float) -> str | None:
        return auto_update.notice(now=self.T0 + at)

    def kept(self) -> dict:
        return json.loads((self.state / auto_update.NOTICE).read_text(encoding="utf-8"))

    def test_noted_first_said_three_days_later_and_then_once_a_day(self) -> None:
        day = auto_update.DAY
        line = "cad: cad 0.2.0 is out and this is 0.1.0: `cad update` updates it"
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertIsNone(self.notice(0), "the first time only the time is noted")
            self.assertEqual(self.kept(), {"from": "0.1.0", "behind": "0.2.0", "since": self.T0})
            for at in (60.0, day, 3 * day - 1):
                self.assertIsNone(self.notice(at), at)
            self.assertEqual(self.notice(3 * day), line)
            self.assertEqual(self.kept()["said"], self.T0 + 3 * day)
            self.assertIsNone(self.notice(3 * day + 1), "not within a day of the last time")
            self.assertIsNone(self.notice(4 * day - 1))
            self.assertEqual(self.notice(4 * day), line)
            self.assertEqual(self.notice(3.5 * day), line, "said later than now (a clock set back): long ago")
        with self.feed("0.2.1", {"0": "0.2.1"}):
            self.assertEqual(self.notice(5 * day), "cad: cad 0.2.1 is out and this is 0.1.0: `cad update` updates it",
                             "a newer release out meanwhile: behind all the same, since the first time")
        with self.feed("0.1.0", {"0": "0.1.0"}):
            self.assertIsNone(self.notice(6 * day), "current")
            self.assertFalse((self.state / auto_update.NOTICE).exists(), "afresh once current")
        with self.feed("0.2.0", {"0": "0.2.0"}):
            self.assertIsNone(self.notice(7 * day), "a release behind starts afresh")
            self.assertIsNone(self.notice(9 * day), "a healthy computer: a release out two days, nothing said")

    def test_commands_that_end_at_the_same_moment_say_it_once_between_them(self) -> None:
        # Two commands read the note before either wrote that the line was said: the one that takes the state
        # folder's lock second judges by the file as it is then, and says nothing.
        later = self.T0 + 3 * auto_update.DAY
        seen = {"from": "0.1.0", "behind": "0.2.0", "since": self.T0}
        auto_update._keep(self.state / auto_update.NOTICE, {**seen, "said": later})  # the other command, just now
        with self.feed("0.2.0", {"0": "0.2.0"}), \
                mock.patch.object(auto_update, "_lag", return_value=("0.1.0", "0.2.0", seen)):  # read before that
            self.assertIsNone(auto_update.notice(now=later + 1.0))
        self.assertEqual(self.kept(), {**seen, "said": later})

    def test_a_cad_updated_since_starts_afresh(self) -> None:
        with self.feed("0.3.0", {"0": "0.3.0"}):
            auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.0.9", "behind": "0.1.0", "since": 0.0})
            self.assertIsNone(self.notice(0))
            self.assertEqual(self.kept()["since"], self.T0)
            auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.1.0", "behind": "0.3.0",
                                                                "since": self.T0 + auto_update.DAY})
            self.assertIsNone(self.notice(0), "noted in the future (a clock set back): noted again, nothing said")
            self.assertEqual(self.kept()["since"], self.T0)

    def test_each_situation_s_line_names_both_releases_why_and_one_command(self) -> None:
        later = 3 * auto_update.DAY
        record = {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": self.T0, "tries": 1,
                  "installer": "uv", "outcome": "failed", "cause": "disk_full", "detail": "x"}
        with self.feed("0.2.0", {"0": "0.2.0"}):
            for situation, setup, line in (
                    ("failed", lambda: auto_update._keep(self.state / auto_update.RECORD, record),
                     "cad: this cad is 0.1.0 and has not been able to update itself to 0.2.0 (the disk is full): "
                     "free room on the disk, then cad tries again by itself; `cad update` tries now"),
                    ("lost", lambda: auto_update._keep(self.state / auto_update.RECORD, {
                        **record, "outcome": "underway", "cause": None, "at": self.T0 - 2 * auto_update.LOST_SECONDS,
                        "beat": self.T0 - 2 * auto_update.LOST_SECONDS}),
                     "cad: this cad is 0.1.0 and has not been able to update itself to 0.2.0 (the update's worker "
                     "ended without saying how): cad tries again by itself; `cad update` tries now"),
                    ("another release's attempt", lambda: auto_update._keep(self.state / auto_update.RECORD, {
                        **record, "from": "0.0.9"}),
                     "cad: cad 0.2.0 is out and this is 0.1.0: `cad update` updates it")):
                with self.subTest(situation):
                    (self.state / auto_update.NOTICE).unlink(missing_ok=True)
                    setup()
                    self.assertIsNone(self.notice(0))
                    self.assertEqual(self.notice(later), line)
            (self.state / auto_update.RECORD).unlink()
            for word, patch, line in (
                    ("no_installer", mock.patch.object(auto_update, "find_uv", return_value=None),
                     "cad: this cad is 0.1.0 and cannot update itself to 0.2.0 (uv cannot be found, so no update can "
                     f"begin): install uv: `{auto_update.UV_INSTALL}`"),
                    ("pinned", mock.patch.object(auto_update, "pinned", return_value=True),
                     f"cad: this cad is 0.1.0 and cannot update itself to 0.2.0 ({auto_update.in_words('pinned')}): "
                     "to have cad update itself again, install it unpinned: `uv tool install --force cad`")):
                with self.subTest(word), patch:
                    (self.state / auto_update.NOTICE).unlink(missing_ok=True)
                    self.assertIsNone(self.notice(0))
                    self.assertEqual(self.notice(later), line)

    def test_never_where_off_current_underway_or_no_global_install(self) -> None:
        later = 3 * auto_update.DAY
        auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.1.0", "behind": "0.2.0", "since": self.T0})
        before = self.kept()
        with self.feed("0.2.0", {"0": "0.2.0"}):
            auto_update.change(False)
            self.assertIsNone(self.notice(later), "automatic updates off: the release is the person's choice")
            auto_update.change(True)
            with mock.patch.object(updates, "checking", return_value=False):
                self.assertIsNone(self.notice(later), "the check turned off for this process")
            auto_update._keep(self.state / auto_update.RECORD, {
                "release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0", "at": self.T0 + later, "tries": 1,
                "outcome": "underway", "beat": self.T0 + later, "phase": "building"})
            self.assertIsNone(self.notice(later), "an update underway")
            (self.state / auto_update.RECORD).unlink()
            receipt = self.tool / "uv-receipt.toml"
            receipt.unlink()
            self.assertIsNone(self.notice(later), "no global install")
            receipt.write_text(RECEIPT, encoding="utf-8")
            self.assertEqual(self.kept(), before, "none of them wrote anything")
            with mock.patch.object(auto_update, "_keep", side_effect=OSError("read-only")):
                self.assertIsNone(self.notice(later), "a record it cannot write: nothing said, so never every command")
            self.assertTrue(self.notice(later))
        with self.feed("1.0.0"):
            self.assertIn("cad 1.0.0 is out and this is 0.1.0", self.notice(later + 2 * auto_update.DAY) or "",
                          "behind a new major version as behind any release")
        with self.feed(None):
            self.assertIsNone(self.notice(later + 3 * auto_update.DAY), "no feed read yet")
        with mock.patch.object(auto_update, "switches", side_effect=RuntimeError("x")):
            self.assertIsNone(self.notice(later), "never raises")

    def run_cad(self, *argv: str) -> tuple[int, str, str]:
        from cad import _cli as cli

        return self.cli(*argv, main=cli.main)

    def test_a_command_says_it_on_stderr_after_its_output_and_never_where_it_should_not(self) -> None:
        auto_update._keep(self.state / auto_update.NOTICE, {"from": "0.1.0", "behind": "0.2.0",
                                                            "since": time.time() - auto_update.BEHIND_SECONDS - 60})
        line = "cad: cad 0.2.0 is out and this is 0.1.0: `cad update` updates it"
        cache = Path(os.environ.get("CAD_CACHE_DIR") or self.tmp / "cache")
        with self.feed("0.2.0", {"0": "0.2.0"}), mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(cache)}):
            from cad._state.places import installation

            code, out, err = self.run_cad("--version")
            self.assertEqual((code, out), (0, f"cad {installation()}\n"))
            self.assertNotIn(line, err)
            for argv in (("cache", "dir", "--help"), ("cache", "dir", "--json"), ("doctor",), ("update", "auto", "status"),
                         ("telemetry",), ("requirement",)):
                with self.subTest(argv=argv), mock.patch("cad._cli.doctor._probe_kernel",
                                                         return_value=("ok", "/site/nanocct/__init__.py")):
                    _code, out, err = self.run_cad(*argv)
                    self.assertNotIn(line, out + err)
            with mock.patch("cad._cli._output_gone", return_value=True):
                self.assertNotIn(line, self.run_cad("cache", "dir")[2], "its output's reader gone")
            code, out, err = self.run_cad("cache", "dir")
            self.assertEqual((code, out), (0, f"{cache}\n"), "never on stdout")
            self.assertEqual(err.splitlines()[-1], line, "the last line on stderr, after the command's output")
            self.assertNotIn(line, self.run_cad("cache", "dir")[2], "once a day")
        auto_update._keep(self.state / auto_update.NOTICE, {**json.loads(
            (self.state / auto_update.NOTICE).read_text(encoding="utf-8")), "said": 0.0})
        with self.feed("0.2.0", {"0": "0.2.0"}):
            code, out, err = self.run_cad("cache", "nope")
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(err.splitlines()[-1], line, "whatever the command's exit status")


class SwitchingTest(Case):
    """While the worker switches releases (its record's ``phase``), a ``cad`` command that finds no server, or one
    older than its own release, waits for the next (``client.SWITCHING``); not otherwise, and never past
    ``SWITCH_SECONDS``."""

    def keep(self, **fields) -> None:
        now = time.time()
        auto_update._keep(self.state / auto_update.RECORD, {"release": "0.2.0", "wanted": "0.2.0", "from": "0.1.0",
                                                            "at": now, "beat": now, "tries": 1,
                                                            "outcome": "underway", **fields})

    def test_switching_is_the_attempt_underway_in_its_switching_phase(self) -> None:
        self.assertFalse(auto_update.switching(), "no record")
        self.keep(phase="building")
        self.assertFalse(auto_update.switching())
        self.keep(phase="switching")
        self.assertTrue(auto_update.switching())
        self.keep(phase="restoring")
        self.assertFalse(auto_update.switching(), "a phase this release never writes: its repair is the switch's")
        self.keep(phase="switching", outcome="installed")
        self.assertFalse(auto_update.switching(), "ended")
        self.keep(phase="switching", beat=time.time() - auto_update.LOST_SECONDS)
        self.assertFalse(auto_update.switching(), "lost: no longer believed")
        (self.state / auto_update.RECORD).write_text("not json", encoding="utf-8")
        self.assertFalse(auto_update.switching())

    def test_a_server_of_the_release_being_left_starts_none_while_the_update_switches(self) -> None:
        """``leaving``: between the server the update stopped and the next release's, a start of the release being
        left would take the next one's place, and be taken for the server the update waits to see gone."""
        from cad._viewer import service

        self.assertFalse(auto_update.leaving(), "no record")
        self.keep(phase="building")
        self.assertFalse(auto_update.leaving(), "nothing has stopped yet")
        self.keep(phase="switching")
        self.assertTrue(auto_update.leaving(), "this release (0.1.0) is the one being left")
        with mock.patch.object(cad, "__version__", "0.2.0"):
            self.assertFalse(auto_update.leaving(), "the next release's server is the one to start")
        with mock.patch.dict(os.environ, {auto_update.WORKER_ENV: json.dumps(auto_update.last()["at"])}):
            self.assertFalse(auto_update.leaving(), "the worker's own start of it, where its repair goes back to it")
        with mock.patch.dict(os.environ, {auto_update.WORKER_ENV: "1.5"}):
            self.assertTrue(auto_update.leaving(), "another attempt's worker")
        self.keep(phase="switching", beat=time.time() - auto_update.LEAVING_SECONDS - 1)
        self.assertFalse(auto_update.leaving(), "a worker that died holds no start back for long")
        self.keep(phase="switching", outcome="installed")
        self.assertFalse(auto_update.leaving(), "ended")
        (self.state / auto_update.RECORD).write_text("not json", encoding="utf-8")
        self.assertFalse(auto_update.leaving())
        # The server's start: none while leaving, and nothing taken; as ever otherwise.
        self.keep(phase="switching")
        err = io.StringIO()
        with mock.patch.object(service, "lock", side_effect=AssertionError("no lock is taken")), redirect_stderr(err):
            self.assertEqual(service.main([]), 0, "left at once, as where another daemon is up")
            self.assertEqual(err.getvalue(), "", "detached: nothing said")
            self.assertEqual(service.main([], foreground=True), 0)
        self.assertIn("cad is updating itself", err.getvalue())
        self.keep(phase="building")  # an earlier release's step before its switch
        with mock.patch.object(service, "lock", return_value=None) as lock:  # another daemon holds it: left as ever
            self.assertEqual(service.main([]), 0)
        lock.assert_called_once()
        with mock.patch.object(auto_update, "leaving", side_effect=RuntimeError("unreadable")), \
                mock.patch.object(service, "lock", return_value=None) as lock:
            self.assertEqual(service.main([]), 0, "what cannot be told is no reason not to start")
        lock.assert_called_once()

    def test_the_cad_command_sets_the_hook_where_it_holds_its_release(self) -> None:
        from cad import _cli as cli

        fake = types.SimpleNamespace(RELEASE=None, SWITCHING=None, LEAVING=None)
        cli._hold_to_release(fake)
        self.assertEqual((fake.RELEASE, fake.SWITCHING, fake.LEAVING), (version(), auto_update.switching, None))
        # Every command's client stands by for the update's switch, the server's own too: they start servers.
        cli._stand_by(fake)
        self.assertIs(fake.LEAVING, auto_update.leaving)

    def start(self, looks: list, *, leaving: list, exits: list) -> tuple[object, int]:
        """``client.start`` with stand-ins: ``looks``, the server that answers at each look (None: none; the last
        stays); ``leaving``, what the hook says at each ask (the last stays); ``exits``, how each daemon launched
        has left by the time it is asked (None: it runs on). What it returned or raised, and how many it launched.
        Each look is half a second of the clock."""
        clock, launched = [0.0], []
        answers, says = iter(looks), iter(leaving)
        last, said = [None], [False]

        def connect_(*_args, **_kwargs):
            last[0] = next(answers, last[0])
            return None if last[0] is None else mock.Mock(release=last[0])

        def leaving_() -> bool:
            said[0] = next(says, said[0])
            return said[0]

        def spawn(_port, _host=None):
            launched.append(mock.Mock(poll=mock.Mock(return_value=exits[min(len(launched), len(exits) - 1)])))
            return launched[-1]

        note = self.state / "failure.json"  # none is left: a daemon that leaves badly is said by its exit status
        note.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(client, "make_way", return_value=None), \
                mock.patch.object(client.places, "make_engine_dir"), \
                mock.patch.object(client.places, "folder_refusal", return_value=None), \
                mock.patch.object(client.places, "failure_path", return_value=note), \
                mock.patch.object(client, "_spawn", side_effect=spawn), \
                mock.patch.object(client, "_connect", side_effect=connect_), \
                mock.patch.object(client, "_another_s", return_value=False), \
                mock.patch.object(client, "LEAVING", leaving_), \
                mock.patch.object(client.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(client.time, "sleep", side_effect=lambda _s: clock.__setitem__(0, clock[0] + 0.5)):
            try:
                return client.start(), len(launched)
            except ConnectionError as error:
                return error, len(launched)

    def test_a_server_launched_again_once_the_lock_is_free_is_asked_the_same_port_and_address(self) -> None:
        """A daemon still stopping holds the lock, so the one a start launched leaves at once, well: the start launches
        another a second on, which binds what the start was asked (``cad viewer --port``, ``--host``) as the first
        would have."""
        clock, launched, last = [0.0], [], [None]
        answers = iter([None] * 5 + [version()])

        def connect_(*_args, **_kwargs):
            last[0] = next(answers, last[0])
            return None if last[0] is None else mock.Mock(release=last[0])

        def spawn(port, host=None):
            launched.append((port, host))
            return mock.Mock(poll=mock.Mock(return_value=0 if len(launched) == 1 else None), pid=1)

        note = self.state / "failure.json"
        note.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(client, "make_way", return_value=None), \
                mock.patch.object(client.places, "make_engine_dir"), \
                mock.patch.object(client.places, "folder_refusal", return_value=None), \
                mock.patch.object(client.places, "failure_path", return_value=note), \
                mock.patch.object(client, "_spawn", side_effect=spawn), \
                mock.patch.object(client, "_connect", side_effect=connect_), \
                mock.patch.object(client, "_another_s", return_value=False), \
                mock.patch.object(client, "LEAVING", None), \
                mock.patch.object(client.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(client.time, "sleep", side_effect=lambda _s: clock.__setitem__(0, clock[0] + 0.5)):
            said = client.start(port=8123, host="127.0.0.2")
        self.assertEqual(said, f"started the cad server (cad {version()})")
        self.assertEqual(launched, [(8123, "127.0.0.2")] * 2)

    def test_a_start_launches_nothing_while_the_update_switches_away_and_waits_for_its_server(self) -> None:
        """``client.start`` while ``leaving``: the next server is the update's to start. A daemon launched then runs
        whichever release the pointer names at that instant, and one of a release whose server does not start would
        fail the start a moment before the update goes back."""
        mine = version()
        # The daemon launched stood aside (it left at once, well); the update's server answers ten looks on: nothing
        # more was launched in those five seconds, and the start says cad updated itself.
        said, launched = self.start([None] * 10 + ["99.0.0"], leaving=[True], exits=[0])
        self.assertEqual((said, launched), (f"started the cad server (cad 99.0.0): cad updated itself from {mine} as "
                                            "the server started", 1))
        # A daemon that left badly during the switch (it ran the release that does not start) is no failure of this
        # start: the update went back, and the release before answers.
        said, launched = self.start([None] * 6 + [mine], leaving=[True] * 4 + [False], exits=[1])
        self.assertEqual(launched, 1, "the update's own start of the release before answered first")
        self.assertIn(f"(cad {mine})", str(said))
        self.assertNotIsInstance(said, ConnectionError)
        # The switch ended and left no server: a second later, and not before, this start launches its own again,
        # however the one before left; that one is judged as any is.
        said, launched = self.start([None] * 9 + [mine], leaving=[True] * 3 + [False], exits=[1, None])
        self.assertEqual((said, launched), (f"started the cad server (cad {mine})", 2))
        said, launched = self.start([None], leaving=[True] * 3 + [False], exits=[0, 1])
        self.assertEqual((str(said), launched), ("the cad viewer did not start: it exited with code 1", 2))
        # With no switch, as ever: a daemon that left badly is said at once, one that left well is launched again a
        # second on, and a newer server that answers was another start's.
        said, launched = self.start([None], leaving=[False], exits=[1])
        self.assertEqual((str(said), launched), ("the cad viewer did not start: it exited with code 1", 1))
        said, launched = self.start([None] * 5 + [mine], leaving=[False], exits=[0, None])
        self.assertEqual((said, launched), (f"started the cad server (cad {mine})", 2))
        said, launched = self.start([None, "99.0.0"], leaving=[False], exits=[None])
        self.assertEqual((said, launched), (f"the cad server (cad 99.0.0, newer than this cad {mine}) is already running", 1))
        # The daemon launched begins the update and runs on while uv builds the next release; the build, the upgrade
        # and the next server's start outlast a start's wait (a slow computer, a cold cache): waited for while the
        # update switches, and said as cad updating itself. With no switch, the same wait fails.
        looks = int(2 * (client.START_SECONDS + 30))
        said, launched = self.start([None] * looks + ["99.0.0"], leaving=[True], exits=[None])
        self.assertEqual((said, launched), (f"started the cad server (cad 99.0.0): cad updated itself from {mine} as "
                                            "the server started", 1))
        said, launched = self.start([None] * looks + ["99.0.0"], leaving=[False], exits=[None])
        self.assertEqual((str(said), launched), ("the cad viewer did not start", 1))
        # A hook that fails is no switch, and neither is none.
        def broken() -> bool:
            raise OSError("the state folder is refused")

        with mock.patch.object(client, "LEAVING", broken):
            self.assertFalse(client._leaving())  # noqa: SLF001
        with mock.patch.object(client, "LEAVING", None):
            self.assertFalse(client._leaving())  # noqa: SLF001

    def connect(self, answers: list, *, switching, release: str | None = "0.2.0", seconds: float = 5.0):
        """``client.connect`` with the servers that answer one look after another (the last stays) and the hook."""
        looks = iter(answers)
        last: list = [None]

        def connect_(*_args, **_kwargs):
            last[0] = next(looks, last[0])
            return None if last[0] is None else mock.Mock(release=last[0])

        with mock.patch.object(client, "RELEASE", release), mock.patch.object(client, "AT_LEAST", None), \
                mock.patch.object(client, "SWITCHING", switching), mock.patch.object(client, "SWITCH_SECONDS", seconds), \
                mock.patch.object(client, "_connect", side_effect=connect_) as dialled, \
                mock.patch.object(client.time, "sleep"):
            try:
                return client.connect(), dialled.call_count
            except ConnectionError as error:
                return error, dialled.call_count

    def test_a_command_waits_for_the_update_s_server_while_it_switches_and_not_otherwise(self) -> None:
        found, looks = self.connect([None, None, "0.2.0"], switching=lambda: True)
        self.assertEqual((found.release, looks), ("0.2.0", 3), "none, then the update's")
        found, looks = self.connect(["0.1.0", "0.1.0", "0.2.0"], switching=lambda: True)
        self.assertEqual((found.release, looks), ("0.2.0", 3), "the older one still going, then the update's")
        found, looks = self.connect([None], switching=lambda: False)
        self.assertEqual((type(found), looks), (client.NotRunning, 1), "no switch: said at once")
        found, looks = self.connect(["0.1.0"], switching=None)
        self.assertEqual((type(found), looks), (client.OtherRelease, 1), "no hook: as ever")
        found, looks = self.connect(["0.3.0"], switching=lambda: True)
        self.assertEqual((type(found), looks), (client.OtherRelease, 1), "a newer server is never waited on")
        ended = iter([True, True, False])
        found, looks = self.connect([None], switching=lambda: next(ended))
        self.assertEqual((type(found), looks), (client.NotRunning, 3), "the switch ended: whatever answers then")
        found, _looks = self.connect([None], switching=lambda: True, seconds=0.0)
        self.assertIs(type(found), client.NotRunning, "never past its bound")

        def broken() -> bool:
            raise OSError("the state folder is refused")

        found, looks = self.connect([None], switching=broken)
        self.assertEqual((type(found), looks), (client.NotRunning, 1), "a hook that fails is no switch")

    def test_a_command_of_the_release_before_that_meets_the_one_after_says_so_in_one_line(self) -> None:
        from cad._cli.errors import classify

        error = client.OtherRelease.met("0.2.0", "0.1.0")
        self.assertEqual((error.theirs, error.mine), ("0.2.0", "0.1.0"))
        with mock.patch.object(auto_update, "installed", return_value="0.2.0"):
            failure = classify(error)
        self.assertEqual((str(failure), failure.reason, failure.next),
                         ("cad updated itself to 0.2.0 while this command ran: run it again", "other_release", ()))
        for theirs, active in (("0.2.0", "0.1.0"), ("0.0.9", "0.0.9"), (None, None)):
            with self.subTest(theirs=theirs), mock.patch.object(auto_update, "installed", return_value=active):
                failure = classify(client.OtherRelease.met(theirs, "0.1.0"))
                self.assertEqual((str(failure), failure.next), (client._other(theirs, "0.1.0"), (client.START,)))


class CutShortTest(unittest.TestCase):
    """A request its server closed unanswered while cad's own update switches releases (``client._cut_short``): in a
    ``cad`` command, the next release's server is waited for and met as one of another release, which the command
    says as cad having updated itself while it ran; else the closed connection is said as it is."""

    def setUp(self) -> None:
        for patch in (mock.patch.object(client, "RELEASE", "0.1.0"), mock.patch.object(client, "SWITCH_SECONDS", 5.0),
                      mock.patch.object(client.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def closed(self) -> mock.Mock:
        connection = mock.MagicMock()
        connection.token = "t"  # on Windows a request carries its connection's token
        connection.__enter__.return_value = connection
        connection.reader = iter([])  # closed: nothing more to read
        return connection

    def test_a_request_the_switch_cut_short_meets_the_next_release_s_server(self) -> None:
        answers = iter([None, None, mock.Mock(release="0.2.0")])  # gone, then the next release's
        with mock.patch.object(client, "SWITCHING", lambda: True), \
                mock.patch.object(client, "_connect", side_effect=lambda *_a, **_k: next(answers)), \
                self.assertRaises(client.OtherRelease) as met:
            client._exchange(self.closed(), {"op": "status"})
        self.assertEqual((met.exception.theirs, met.exception.mine), ("0.2.0", "0.1.0"))
        from cad._cli.errors import classify

        with mock.patch.object(auto_update, "installed", return_value="0.2.0"):
            self.assertEqual(str(classify(met.exception)),
                             "cad updated itself to 0.2.0 while this command ran: run it again")

    def test_a_reset_connection_is_cut_short_too(self) -> None:
        connection = self.closed()
        connection.writer.write.side_effect = ConnectionResetError("reset")
        with mock.patch.object(client, "SWITCHING", lambda: True), \
                mock.patch.object(client, "_connect", return_value=mock.Mock(release="0.2.0")), \
                self.assertRaises(client.OtherRelease):
            client._exchange(connection, {"op": "status"})

    def test_said_as_it_is_with_no_switch_no_release_held_or_no_newer_server(self) -> None:
        cases = ((lambda: False, "0.1.0", mock.Mock(release="0.2.0")),  # no switch underway
                 (lambda: True, None, mock.Mock(release="0.2.0")),  # no command: no release held
                 (None, "0.1.0", mock.Mock(release="0.2.0")))  # nothing says
        for switching, release, found in cases:
            with self.subTest(release=release), mock.patch.object(client, "SWITCHING", switching), \
                    mock.patch.object(client, "RELEASE", release), \
                    mock.patch.object(client, "_connect", return_value=found) as connect, \
                    self.assertRaisesRegex(ConnectionError, "^the cad viewer closed the connection$"):
                client._exchange(self.closed(), {"op": "status"})
            connect.assert_not_called()
        # The switch went back, or ended with the release before still serving: nothing newer answers.
        ends = iter([True, True, False])
        with mock.patch.object(client, "SWITCHING", lambda: next(ends)), \
                mock.patch.object(client, "_connect", return_value=mock.Mock(release="0.1.0")), \
                self.assertRaises(ConnectionError) as said:
            client._exchange(self.closed(), {"op": "status"})
        self.assertNotIsInstance(said.exception, client.OtherRelease)


class TheServerStopsTest(unittest.TestCase):
    """The stop a switch asks (``client.sweep``, as ``cad server stop``), and the drain 0.11.11 and earlier ask
    (``{"op": "stop", "drain": true}``), which a server of this release still honours: a real server goes."""

    def test_a_real_server_stops_at_once_or_drains_as_asked_and_goes(self) -> None:
        from tests.python.support import viewer_service

        for drain in (False, True):
            with self.subTest(drain=drain):
                tmp = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
                engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
                self.addCleanup(shutil.rmtree, engine, ignore_errors=True)
                env = {**os.environ, "CAD_UPDATE_CHECK": "0", "CAD_STATE_DIR": str(tmp / "state"),
                       "CAD_CACHE_DIR": str(tmp / "cache"), "CAD_RUNTIME_DIR": str(engine)}
                with mock.patch.dict(os.environ, env):
                    viewer_service.start(env, self.addCleanup)
                    found = client._connect()
                    self.assertIsNotNone(found)
                    if drain:
                        self.assertEqual(client._exchange(found, {"op": "stop", "drain": True}),
                                         {"ok": True, "draining": True})
                        self.assertTrue(client.wait_gone(60.0))
                    else:
                        found.close()
                        self.assertEqual(len(client.sweep(stop=True, seconds=60.0)["stopped"]), 1)
                    self.assertIsNone(client._connect())


class HoldsBackTest(unittest.TestCase):
    """The requirement in uv's receipt that keeps cad from a release (``auto_update.holds_back``), read by the rules of
    Python's version specifiers for plain release numbers: the worker knows from it, before it stops anything, that
    the upgrade would take nothing. None where it lets the release in, is cad's own cap of a major, or cannot be read."""

    def test_a_range_or_pin_that_leaves_the_release_out_is_named_and_nothing_else_is(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            receipt = Path(root) / "uv-receipt.toml"
            for specifier, target, held in (
                    ("<0.12", "0.12.0", "cad<0.12"), ("<0.12", "0.11.23", None), ("<=0.12", "0.12.0", None),
                    ("<=0.12", "0.12.1", "cad<=0.12"), (">=0.11, <0.12", "0.12.0", "cad>=0.11,<0.12"),
                    ("~=0.11.0", "0.11.30", None), ("~=0.11.0", "0.12.0", "cad~=0.11.0"), ("~=0.11", "0.12.0", None),
                    ("~=0.11", "1.0.0", "cad~=0.11"), ("==0.11.*", "0.11.9", None),
                    ("==0.11.*", "0.12.0", "cad==0.11.*"), ("!=0.12.0", "0.12.0", "cad!=0.12.0"),
                    ("!=0.12.0", "0.12.1", None), ("!=0.12.*", "0.12.3", "cad!=0.12.*"),
                    ("==0.11.18", "0.12.0", "cad==0.11.18"), ("==0.12", "0.12.0", None), (">0.12", "0.12.0", "cad>0.12"),
                    # What it cannot read is the upgrade's to find out.
                    ("<0.13.0rc1", "0.13.0", None), ("===0.11.18", "0.12.0", None), ("<=0.12.*", "0.13.0", None),
                    ("~=1", "2.0.0", None), ("", "0.12.0", None)):
                with self.subTest(specifier=specifier, target=target):
                    receipt.write_text(f'[tool]\nrequirements = [{{ name = "cad", specifier = "{specifier}" }}]\n',
                                       encoding="utf-8")
                    self.assertEqual(auto_update.holds_back(root, target), held)
            # cad's own cap of a major is the worker's to replace; another package, no range, a requirement uv kept as
            # a string, a receipt that is not TOML: none.
            for written in ('[{ name = "cad", specifier = "<1" }]', '[{ name = "cad", specifier = ">=0.11.12,<1" }]',
                            '[{ name = "other", specifier = "<1" }]', '[{ name = "cad" }]', '["cad<0.12"]',
                            "not toml ["):
                with self.subTest(written=written):
                    receipt.write_text(f"[tool]\nrequirements = {written}\n", encoding="utf-8")
                    self.assertIsNone(auto_update.holds_back(root, "1.0.0"))
            receipt.write_text('[tool]\nrequirements = [{ name = "cad", specifier = "<0.12" }]\n', encoding="utf-8")
            for target in (None, "latest", "0.12"):
                self.assertIsNone(auto_update.holds_back(root, target), "no release named")
            receipt.unlink()
            self.assertIsNone(auto_update.holds_back(root, "1.0.0"), "no receipt")


def _end(pid: int) -> None:
    """Process ``pid`` ended where it still runs (a test's leftover); quiet where it is gone."""
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _gone(pid: int, within: float = 30.0) -> bool:
    """Whether process ``pid`` has exited, awaited for up to ``within`` s: on Windows by its own termination signal; on
    POSIX, gone or a zombie (its parent, stopped with it, no longer reaps it: in a container nothing may reap an
    orphan). No program is needed where it is not there (``_state``)."""
    if os.name == "nt":
        from tests.python.support.viewer_service import _windows_exited

        return _windows_exited(pid, int(within * 1000))
    deadline = time.monotonic() + within
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        state = _state(pid)
        if state is not None and (not state or state.startswith("Z")):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _state(pid: int) -> str | None:
    """The state of process ``pid`` as the system says it ('Z' a zombie), '' where it is no longer listed, None where
    nothing here can say: on Linux ``/proc/<pid>/stat``, its field after the closing parenthesis of the command name
    (which may itself hold spaces or parentheses); elsewhere ``ps`` where it is found (macOS). Some test jobs' Linux
    has no ``ps``."""
    if Path("/proc").is_dir():
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        fields = stat[stat.rfind(")") + 1:].split()
        return fields[0] if fields else ""
    ps = shutil.which("ps")
    if ps is None:
        return None
    return subprocess.run([ps, "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()


if __name__ == "__main__":
    unittest.main()
