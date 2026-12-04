"""Each ``cad`` command that ran, counted (``cad._cli``: ``_count``; ``cad._cli.parser``: ``note``, ``noted``;
``cad._telemetry.recorder``'s ``command``, schema 14's): its words, the long names of the options its own parser
matched, and whether it failed by its exit status -- kept for a sender as a command's counts are, under every rule a
count goes by, and never a value, a positional, a path or a word the parser does not take, for every option of every
command, read off the commands' parsers. Every run here is on a state folder of its own."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cad
from cad import _cli as cli
from cad._cli import parser as cli_parser
from cad._cli import run as run_command
from cad._cli.integrations import OPERATIONS
from cad._telemetry import recorder as analytics
from cad._telemetry import send as telemetry_send
from cad.registry import DOCUMENT_TYPES

RELEASE = cad.__version__
# A release's process outside CI, its telemetry switches unset (``test_arrival``'s ``QUIET``).
QUIET = {"CAD_INSTALLATION_VERSION": RELEASE, "CI": "", "DO_NOT_TRACK": "", "CAD_TELEMETRY": "",
         analytics.NOTICE_ENV: "", "CAD_UPDATE_CHECK": "0", "CAD_API_URL": "http://127.0.0.1:9"}
# What a command line says that is the person's: never in a count. A folder and a file's name, a number given as a
# value, and a value of an option the parser does not take.
SECRET_FOLDER = "/home/ada-lovelace/bracket-secret-7f3a"
SECRET_NUMBER = "987654321"
SECRETS = ("bracket-secret-7f3a", "ada-lovelace", SECRET_NUMBER, "--made-up-option", "made-up-value")


def commands() -> list[str]:
    """Every command's words as the dispatcher names it (``cli.resolve``): each command of the table, and each
    integration's operation."""
    return [*cli._COMMANDS, *(f"{integration} {operation}" for integration, operation in OPERATIONS)]  # noqa: SLF001


def sources(words: str) -> list[list[str] | None]:
    """The command lines a command's parser is read for: a verb's once for each document type (its options are the
    type's, ``cad._cli.verbs.build_parser``), any other's once."""
    if words not in cli.VERB_COMMANDS:
        return [None]
    return [[f"{SECRET_FOLDER}/part{entry.extensions[0]}"] for entry in DOCUMENT_TYPES.values() if entry.extensions]


def parsers(found: argparse.ArgumentParser, path: tuple[str, ...] = ()):
    """``found`` and each parser of a subcommand under it, with the subcommands' words that choose it."""
    yield path, found
    for action in found._actions:  # noqa: SLF001 - argparse exposes no public view
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            for name, chosen in action.choices.items():
                yield from parsers(chosen, (*path, name))


def value(action: argparse.Action, source: str | None) -> list[str]:
    """What a command line gives for ``action``: a choice of its own, a number where it takes one, else a path of the
    person's; one where it takes any, as many as it takes a fixed number of."""
    if action.nargs == 0:
        return []
    if action.choices is not None:
        one = str(next(iter(action.choices)))
    elif action.type in (int, float):
        one = SECRET_NUMBER
    else:
        one = source or f"{SECRET_FOLDER}/value.step"
    return [one] * (action.nargs if isinstance(action.nargs, int) else 1)


def positionals(found: argparse.ArgumentParser, source: str | None) -> list[str]:
    """What a command line gives for each positional ``found`` takes: a choice of its own, else a path of the person's
    (the first its source, where the line names one)."""
    given: list[str] = []
    for action in found._actions:  # noqa: SLF001
        if action.option_strings or isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            continue
        if action.choices is not None:
            given.append(str(next(iter(action.choices))))
        else:
            given.append(source if source is not None and not given else f"{SECRET_FOLDER}/other{len(given)}.stl")
    return given


class _State(unittest.TestCase):
    """A state folder of this test's, telemetry told and on, no sender started, nothing else a command says."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="command-counted-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        environment = mock.patch.dict(os.environ, {**QUIET, "CAD_STATE_DIR": str(self.tmp / "state"),
                                                   "CAD_CACHE_DIR": str(self.tmp / "cache"),
                                                   "CAD_RUNTIME_DIR": str(self.tmp / "runtime")})
        environment.start()
        self.addCleanup(environment.stop)
        self.settings = analytics.settings_path()
        self.assertEqual(self.settings, self.tmp / "state" / "settings.json")
        self.assertTrue(analytics.notify(io.StringIO(), path=self.settings))
        self.started: list[Path] = []
        for patch in (mock.patch.object(telemetry_send, "_spawn", self.started.append),
                      mock.patch.object(cli, "_tell"), mock.patch.object(cli, "_behind"),
                      mock.patch.object(cli, "_notices")):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(cli_parser.note, None)

    def cad(self, *argv: str) -> object:
        """``cad ARGV`` in this process, its output and its exit taken: the status it ended with."""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                return cli.main(list(argv))
            except SystemExit as stop:
                return stop.code

    def counted(self) -> list[dict]:
        """The commands kept for a sender since the last look, each as its spool line keeps it; taken away. Nothing of
        a command line's but its words and its options' names is in any line."""
        spool = self.settings.with_name(analytics.SPOOL)
        lines = spool.read_text(encoding="utf-8").splitlines() if spool.exists() else []
        if spool.exists():
            spool.unlink()
        for secret in SECRETS:
            self.assertNotIn(secret, "\n".join(lines))
        return [run for line in lines for run in json.loads(line)["counts"].get("commands", [])]

    def sent(self) -> list[dict]:
        """The batches the sender would post of what is kept, taken as it takes them."""
        payloads: list[dict] = []
        telemetry_send.send(self.settings, send=lambda payload: payloads.append(payload) or True)
        return payloads


def parsed_as_its_main_does(command: str, module_name: str, rest: list[str]) -> int:
    """A command's run as far as its parser: the command line read by the parser its module's ``main`` reads it with
    (``cli.build_parser_for``, ``prog`` ``cad <words>``), as every command does before its work, and nothing more."""
    words, line = cli.resolve([command, *rest])
    cli.build_parser_for(words, line).parse_args(line)
    return 0


class EveryOptionOfEveryCommandTest(_State):
    """Read off the parsers: every option of every command's parser, and of each of its subcommands', given in each
    of its spellings with a value of the person's, is counted by its long name, the command by its words, and nothing
    else of the command line -- its values, its positionals, a word the parser does not take -- is kept or sent."""

    def test_each_option_is_counted_by_its_long_name_and_nothing_else_of_the_line(self) -> None:
        tried: set[tuple[str, str]] = set()
        with mock.patch.object(cli, "_run_module", parsed_as_its_main_does):
            for words in commands():
                self.assertRegex(words, analytics.COMMAND.pattern)
                for source_line in sources(words):
                    found = cli.build_parser_for(words, source_line)
                    if found is None:  # `run` and `mcp` read their own words: no parser, no options counted
                        self.assertIn(words, ("run", "mcp"))
                        continue
                    source = source_line[0] if source_line else None
                    for path, chosen in parsers(found):
                        for action in chosen._actions:  # noqa: SLF001
                            if not action.option_strings:
                                continue
                            name = cli_parser.long_name(action)
                            self.assertRegex(name, analytics.FLAG.pattern, f"cad {words}: {action.option_strings}")
                            for spelling in action.option_strings:
                                given = value(action, source)
                                lines = [[spelling, *given]]
                                if given and spelling.startswith("--") and action.nargs in (None, "?"):
                                    lines.append([f"{spelling}={given[0]}", *given[1:]])
                                for option in lines:
                                    argv = [*words.split(), *path, *positionals(chosen, source), *option,
                                            "--made-up-option", "made-up-value"]
                                    with self.subTest(argv=argv):
                                        status = self.cad(*argv)
                                        if isinstance(action, argparse._HelpAction) or words in cli._READ_ONLY:  # noqa: SLF001
                                            # Help, and a report: they write nothing, a count neither.
                                            self.assertEqual(self.counted(), [])
                                            continue
                                        [run] = self.counted()
                                        self.assertEqual(run, {"command": words, "flags": [name],
                                                               "failed": status not in (0, None)})
                                        tried.add((words, name))
        # Every option was tried: a verb's of every type, every subcommand's.
        self.assertGreater(len(tried), 80)
        self.assertGreater(len({name for _, name in tried}), 60)
        self.assertLessEqual({("cache", "--json"), ("server", "--yes"), ("export", "--as"), ("kicad drc", "--json"),
                              ("snapshot", "--camera"), ("server", "--rotate-token"), ("share", "--no-source")}, tried)

    def test_what_is_sent_of_each_is_the_command_and_its_option_names_alone(self) -> None:
        self.maxDiff = None
        with mock.patch.object(cli, "_run_module", parsed_as_its_main_does):
            self.cad("export", f"{SECRET_FOLDER}/part.step", f"{SECRET_FOLDER}/part.stl", "--as", "stl", "--json")
            self.cad("export", f"{SECRET_FOLDER}/part.step", f"--out={SECRET_FOLDER}/x", "--json")
            self.cad("cache", "prune", "--json", "--made-up-option", "made-up-value")
            self.cad("kicad", "drc", f"{SECRET_FOLDER}/board.kicad_pcb", "--json")
            self.cad("server", "-y")
            self.cad("server", "--rotate-token", "--yes")
        [batch] = self.sent()
        self.assertEqual((batch["schema"], batch["process"]), (14, "cli"))
        self.assertEqual([event for event in batch["events"]], [
            {"name": "command", "command": "cache", "flags": "--json", "count": 1, "failed": 1},
            {"name": "command", "command": "export", "flags": "--as,--json", "count": 1, "failed": 0},
            {"name": "command", "command": "export", "flags": "--json", "count": 1, "failed": 1},
            {"name": "command", "command": "kicad drc", "flags": "--json", "count": 1, "failed": 0},
            {"name": "command", "command": "server", "flags": "--rotate-token,--yes", "count": 1, "failed": 0},
            {"name": "command", "command": "server", "flags": "--yes", "count": 1, "failed": 0},
        ])
        for secret in SECRETS:
            self.assertNotIn(secret, json.dumps(batch))


class TheCommandsOwnParseTest(_State):
    """The parse noted is the command's own, as its module reads its line: the first by its parser, with its
    subcommands', and no other a process makes."""

    def test_a_command_s_own_main_is_counted_by_the_options_it_read(self) -> None:
        # Each run end to end, its module's own ``main``: those that fail do so before their work.
        self.assertEqual(self.cad("cache", "dir"), 0)
        self.assertEqual(self.cad("cache", "dir", "--json", f"{SECRET_FOLDER}/x"), 2)  # `dir` takes no --json
        self.assertEqual(self.cad("telemetry", "status"), 0)
        self.assertNotEqual(self.cad("kicad", "drc", f"{SECRET_FOLDER}/board.kicad_pcb", "--json"), 0)
        self.assertNotEqual(self.cad("export", f"{SECRET_FOLDER}/part.step", f"{SECRET_FOLDER}/part.stl", "--json"), 0)
        self.assertEqual(self.cad("login", "-h"), 0)  # help writes nothing: no count
        self.assertEqual(self.counted(), [
            {"command": "cache", "flags": [], "failed": False},
            {"command": "cache", "flags": [], "failed": True},
            {"command": "telemetry", "flags": [], "failed": False},
            {"command": "kicad drc", "flags": ["--json"], "failed": True},
            {"command": "export", "flags": ["--json"], "failed": True},
        ])

    def test_only_the_command_s_first_parse_by_its_own_parser_is_noted(self) -> None:
        # A command that reads another parser first (a tool's call the CAD app serves), then its own, then its own again.
        def run(command: str, module_name: str, rest: list[str]) -> int:
            other = cli_parser.parser("cad export")
            other.add_argument("--as")
            other.parse_args(["--as", "stl"])
            own = cli.build_parser_for("server")
            own.parse_args(["--rotate-token"])
            own.parse_args(["--yes"])
            return 0

        with mock.patch.object(cli, "_run_module", run):
            self.assertEqual(self.cad("server", "--yes"), 0)
        self.assertEqual(self.counted(), [{"command": "server", "flags": ["--rotate-token"], "failed": False}])

        # And none where it read none of its own (``cad mcp``, ``cad run``): the command alone.
        def serves(command: str, module_name: str, rest: list[str]) -> int:
            cli.build_parser_for("cache").parse_args(["prune", "--json"])
            return 0

        with mock.patch.object(cli, "_run_module", serves):
            self.assertEqual(self.cad("mcp"), 0)
        self.assertEqual(self.counted(), [{"command": "mcp", "flags": [], "failed": False}])

    def test_failed_is_the_exit_status_s_however_the_command_ends(self) -> None:
        for ending, failed in ((lambda: 0, False), (lambda: 3, True), (lambda: sys.exit(0), False),
                               (lambda: sys.exit(None), False), (lambda: sys.exit(2), True),
                               (lambda: sys.exit("refused"), True)):
            with self.subTest(failed=failed), mock.patch.object(cli, "_run_module", lambda *args: ending()):
                self.cad("status")
                self.assertEqual(self.counted(), [{"command": "status", "flags": [], "failed": failed}])
        for raised in (RuntimeError("a mistake of ours"), KeyboardInterrupt()):
            with self.subTest(raised=type(raised).__name__), mock.patch.object(cli, "_run_module", side_effect=raised), \
                    mock.patch.object(cli, "_report"), contextlib.suppress(RuntimeError):
                self.cad("status", "--json")
                self.assertEqual(self.counted(), [{"command": "status", "flags": [], "failed": True}])

    def test_no_command_is_counted_where_none_ran(self) -> None:
        # No command of cad's: an unknown word (the person's own, maybe a file's name), a spelling the command had, help
        # of all of them, the version. And what writes nothing: a command's help, a report.
        for argv in (["bracket-secret-7f3a.step"], ["xbf", "export"], ["kicad_pcb", "drc"], [], ["--help"],
                     ["--version"], ["delete"], ["export", "--help"], ["help", "cache"], ["cache", "prune", "-h"],
                     ["doctor"], ["doctor", "--json"]):
            with self.subTest(argv=argv), mock.patch.object(cli, "_run_module", return_value=0):
                self.cad(*argv)
                self.assertEqual(self.counted(), [])

    def test_nothing_is_kept_where_telemetry_is_off_or_the_person_was_not_told(self) -> None:
        with mock.patch.object(cli, "_run_module", return_value=0):
            for switch in ({"CAD_TELEMETRY": "0"}, {"DO_NOT_TRACK": "1"}, {"CI": "true"}):
                with self.subTest(switch=switch), mock.patch.dict(os.environ, switch):
                    self.cad("status")
                    self.assertEqual(self.counted(), [])
            analytics.choose(False, by="cli", path=self.settings, forget=lambda install: True)
            self.cad("status")
            self.assertEqual(self.counted(), [])
            self.settings.unlink()  # no answer, and never told
            self.cad("status")
            self.assertEqual(self.counted(), [])
            self.assertTrue(analytics.notify(io.StringIO(), path=self.settings))
            self.cad("status")
            self.assertEqual(self.counted(), [{"command": "status", "flags": [], "failed": False}])

    def test_a_count_that_cannot_be_kept_fails_nothing(self) -> None:
        with mock.patch.object(cli, "_run_module", return_value=0), \
                mock.patch("cad._telemetry.recorder.spool", side_effect=OSError("read only")):
            self.assertEqual(self.cad("status"), 0)
        with mock.patch.object(cli, "_run_module", return_value=0), \
                mock.patch("cad._cli.parser.noted", side_effect=RuntimeError("a mistake of ours")):
            self.assertEqual(self.cad("status"), 0)
        self.assertEqual(self.counted(), [])


class RunIsCountedAsItHandsOverTest(_State):
    """``cad run``'s process becomes its program's: counted as it hands over, on every platform alike, once; and
    where it refuses before that, as any command that failed."""

    def test_counted_once_as_the_program_starts(self) -> None:
        program = [sys.executable, "-c", "pass"]

        def run(command: str, module_name: str, rest: list[str]) -> int:
            return run_command._start(program)

        seen: list[list[dict]] = []

        def started(*args) -> int:
            seen.append(self.counted())  # what was kept by the moment the program starts
            return 5  # the program's own status, as Windows hands it back: the program's, never the command's

        with mock.patch.object(cli, "_run_module", run), mock.patch.object(run_command.os, "execv", started), \
                mock.patch("subprocess.call", started):
            self.cad("run", f"{SECRET_FOLDER}/model.py", "--json")
        self.assertEqual(seen, [[{"command": "run", "flags": [], "failed": False}]])
        self.assertEqual(self.counted(), [], "once")

    def test_a_run_refused_before_its_program_is_a_failed_run(self) -> None:
        self.assertEqual(self.cad("run", f"{SECRET_FOLDER}/missing.py"), 2)
        self.assertEqual(self.counted(), [{"command": "run", "flags": [], "failed": True}])
        # Run as its own module, no command of the dispatcher's runs: nothing.
        with mock.patch.object(run_command.os, "execv", lambda *args: None), \
                mock.patch("subprocess.call", lambda *args: 0):
            run_command._start([sys.executable, "-c", "pass"])
        self.assertEqual(self.counted(), [])


class TheOptionsGivenAreArgparsesTest(unittest.TestCase):
    """``given`` reads a command line's options as the running Python's argparse does, with no abbreviation: each
    form of option, held against what argparse itself took (a parser whose options default to nothing, so that only
    an option given is in what it parsed)."""

    @staticmethod
    def made(**options: object) -> argparse.ArgumentParser:
        found = cli_parser.parser("cad example", **options)
        found.add_argument("-y", "--yes", action="store_true")
        found.add_argument("-v", "--verbose", action="count")
        found.add_argument("-o", "--out")
        found.add_argument("--layer", action="append")
        found.add_argument("--json", action="store_true")
        found.add_argument("rest", nargs="*")
        return found

    def test_each_form_names_what_argparse_took(self) -> None:
        for argv in (["--yes"], ["-y"], ["-yv"], ["-vv"], ["-yvv"], ["-ovalue"], ["-yovalue"], ["-yo", "x"],
                     ["-o=x"], ["--out=x"], ["--out", "x"], ["--out", "-1"], ["-o", "-"], ["--out=--json"],
                     ["--layer", "a", "--layer", "b"], ["--out x"], ["-1"], [f"{SECRET_FOLDER}/a.step", "--json"],
                     ["--", "--json", "-y"], ["--json", "--", "--yes"], ["-"], [], ["--yes", "--json", "-v", "x"]):
            with self.subTest(argv=argv):
                parsed, extras = self.made(argument_default=argparse.SUPPRESS).parse_known_args(argv)
                self.assertEqual(extras, [])
                found = self.made()
                took = {cli_parser.long_name(action) for action in found._actions  # noqa: SLF001
                        if action.option_strings and action.dest in vars(parsed) and action.dest != "help"}
                self.assertEqual(cli_parser.given(found, argv), took)

    def test_a_word_it_does_not_take_names_nothing(self) -> None:
        found = self.made()
        self.assertEqual(cli_parser.given(found, ["--made-up-option", "made-up-value", "-z", "-yz"]), {"--yes"})
        self.assertEqual(cli_parser.given(found, ["--ye", "--js", "-Y", "--out-file", "--json-x"]), set())

    def test_a_subcommand_s_words_are_its_own(self) -> None:
        found = cli_parser.parser("cad example")
        found.add_argument("--json", action="store_true")
        found.add_argument("-y", "--yes", action="store_true")
        commands = found.add_subparsers(dest="action")
        chosen = commands.add_parser("prune")
        chosen.add_argument("--json", action="store_true")
        chosen.add_argument("--older-than")
        self.assertEqual(cli_parser.given(found, ["-y", "prune", "--older-than", "3", "--yes"]), {"--yes"})
        self.assertEqual(cli_parser.given(chosen, ["--older-than", "3", "--json", "-y"]), {"--json", "--older-than"})
        cli_parser.note("cad example")
        self.addCleanup(cli_parser.note, None)
        found.parse_known_args(["--yes", "prune", "--older-than", SECRET_NUMBER, "--json"])
        self.assertEqual(cli_parser.noted(), ["--json", "--older-than", "--yes"])


class RecorderTest(_State):
    """The recorder takes a command's count only in the shapes the receiver reads, and adds runs alike."""

    def test_a_command_is_counted_by_words_and_option_names_of_their_shapes_alone(self) -> None:
        good = [{"command": "export", "flags": ["--json", "--as"], "failed": False},
                {"command": "export", "flags": ["--as", "--json", "--json"], "failed": True},
                {"command": "kicad drc", "flags": [], "failed": False},
                {"command": "status", "flags": [f"--o{index:02}" for index in range(analytics.MAX_FLAGS)], "failed": False}]
        bad = [{"command": "export", "flags": [f"{SECRET_FOLDER}/part.step"], "failed": False},
               {"command": "export", "flags": ["--out=part.stl"], "failed": False},
               {"command": "export", "flags": ["-y"], "failed": False},
               {"command": "export", "flags": ["--JSON"], "failed": False},
               {"command": "export", "flags": "--json", "failed": False},
               {"command": "export", "flags": [7], "failed": False},
               {"command": "export", "flags": [f"--o{index:02}" for index in range(analytics.MAX_FLAGS + 1)],
                "failed": False},
               {"command": "export", "flags": [], "failed": 1},
               {"command": "export", "flags": []},
               {"command": f"export {SECRET_FOLDER}/part.step", "flags": [], "failed": False},
               {"command": "kicad drc board", "flags": [], "failed": False},
               {"command": "Export", "flags": [], "failed": False},
               {"command": None, "flags": [], "failed": False},
               "export"]
        sent: list[dict] = []
        recorder = analytics.Recorder(process="cli", path=self.settings, send=lambda payload: sent.append(payload) or True)
        recorder.take({"commands": good})
        for each in bad:
            recorder.take({"commands": [each]})
        recorder.take({"commands": "export"})
        # Past ``HANDED`` runs in one count, the rest are not taken: a command keeps its own, one.
        recorder.take({"commands": [{"command": "stop", "flags": [], "failed": False}] * (analytics.HANDED + 4)})
        recorder.flush()
        [batch] = sent
        self.assertEqual(batch["events"], [
            {"name": "command", "command": "export", "flags": "--as,--json", "count": 2, "failed": 1},
            {"name": "command", "command": "kicad drc", "flags": "", "count": 1, "failed": 0},
            {"name": "command", "command": "status",
             "flags": ",".join(f"--o{index:02}" for index in range(analytics.MAX_FLAGS)), "count": 1, "failed": 0},
            {"name": "command", "command": "stop", "flags": "", "count": analytics.HANDED, "failed": 0},
        ])
        self.assertNotIn("secret", json.dumps(batch))
        self.assertTrue(analytics.spool({"commands": good[:1]}, path=self.settings), "a command alone is worth keeping")


if __name__ == "__main__":
    unittest.main()
