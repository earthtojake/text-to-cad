"""The ``cad`` command's reference is read off its parsers, and the documentation site's copy is it.

``cad._cli.reference`` walks every command the dispatcher answers and writes each one's usage,
description, arguments and options; the site renders its copy, so a command or an option that changes
fails here until the copy is regenerated, rather than leaving the page wrong.
"""

from __future__ import annotations

import re
import unittest

from cad import _cli as cli
from cad._cli.parser import parser as command_parser
from cad._cli import reference
from tests.python.support.paths import repo_path

COPY = repo_path("apps", "docs", "src", "lib", "docs", "cli-reference.generated.json")


class TheCopyIsTheCommand(unittest.TestCase):
    def test_the_docs_site_reads_the_commands_parsers(self) -> None:
        self.assertEqual(reference.as_docs_json(), COPY.read_text(encoding="utf-8"),
                         "regenerate: scripts/generated/regenerate.py")

    def test_no_command_s_help_names_a_process_cad_has_none_of(self) -> None:
        # The words of docs/design/README.md: a script's models are built by its worker and the one long-running
        # process is the viewer, so no help names a build daemon, an engine that runs (the engine is code) or a
        # server, but for `cad server`, the earlier spelling it keeps, which says builds need none.
        text = reference.as_docs_json()
        self.assertNotRegex(text, r"(?i)\bdaemon\b")
        self.assertNotRegex(text, r"(?i)\b(device|installation|computer)'s engine\b|\bengine (server|process)\b")
        self.assertNotRegex(re.sub(r"\bcad server\b|\bneed no server\b", "", text), r"(?i)\bserver\b")

    def test_every_command_cad_help_lists_is_in_it(self) -> None:
        from cad.registry import types_for
        from cad._cli.integrations import OPERATIONS as INTEGRATION_OPERATIONS
        from cad._cli.verbs import VERBS

        docs = reference.as_docs()
        verbs = {entry["command"]: entry for entry in docs["verbs"]}
        self.assertEqual(list(verbs), [f"cad {verb}" for verb in VERBS])
        for verb in VERBS:
            self.assertEqual(verbs[f"cad {verb}"]["types"], list(types_for(verb)))
        # Every type's options of a verb are in its entry: an SRDF's --urdf and a ranges' --joint are inspect's.
        options = {flag for option in verbs["cad inspect"]["options"] for flag in option["flags"]}
        self.assertLessEqual({"--query", "--interference", "--pose", "--fit", "--ranges", "--joint", "--strict",
                              "--packages", "--urdf"}, options)
        listed = {command["command"] for group in docs["integrations"] for command in group["operations"]} | {
            command["command"] for command in docs["commands"]} | set(verbs)
        answered = {f"cad {name}" for name in set(cli._COMMANDS) - cli._UNLISTED} | {
            f"cad {owner} {operation}" for owner, operation in INTEGRATION_OPERATIONS}
        self.assertLessEqual(answered, listed)
        # No spelling the command had is listed: a type's operations, serve, and an integration's operations it has
        # no more (``cli._GONE``).
        self.assertFalse({command for command in listed if command.split()[1] in
                          ("xbf", "step", "urdf", "kicad_pcb", "serve")})
        self.assertFalse(listed & {f"cad {owner} {operation}" for owner, operation in cli._GONE})
        # What else is there is a command's subcommand, after it: `cad server start` follows `cad server`.
        for command in sorted(listed - answered):
            self.assertIn(command.rsplit(" ", 1)[0], listed, command)
        self.assertLessEqual({"cad server start", "cad update auto", "cad plugin update auto", "cad kicad drc",
                              "cad kicad erc"}, listed)


class OneCommandsEntry(unittest.TestCase):
    def test_a_parser_becomes_its_entry(self) -> None:
        import argparse

        parser = command_parser("cad sample", description="Do the sample  thing.")
        parser.add_argument("source", metavar="SRC", help="the file")
        parser.add_argument("more", nargs="*", help="others")
        parser.add_argument("--mode", choices=["a", "b"], default="a", help="how (default: %(default)s)")
        parser.add_argument("--tag", action="append", metavar="TAG", help="a tag")
        parser.add_argument("--secret", help=argparse.SUPPRESS)
        either = parser.add_mutually_exclusive_group()
        either.add_argument("--json", action="store_true", help="JSON")
        either.add_argument("--quiet", action="store_true", help="nothing")
        self.assertEqual(reference.command_reference(parser, "cad sample", "a sample"), {
            "command": "cad sample", "summary": "a sample",
            "usage": "cad sample [--mode {a,b}] [--tag TAG] [--json | --quiet] SRC [more ...]",
            "description": "Do the sample thing.", "epilog": None,
            "arguments": [
                {"name": "SRC", "help": "the file", "choices": None, "optional": False, "repeatable": False},
                {"name": "more", "help": "others", "choices": None, "optional": True, "repeatable": True},
            ],
            "options": [
                {"flags": ["--mode"], "metavar": "{a,b}", "help": "how (default: a)", "choices": ["a", "b"],
                 "default": "a", "required": False, "repeatable": False},
                {"flags": ["--tag"], "metavar": "TAG", "help": "a tag", "choices": None, "default": None,
                 "required": False, "repeatable": True},
                {"flags": ["--json"], "metavar": None, "help": "JSON", "choices": None, "default": None,
                 "required": False, "repeatable": False},
                {"flags": ["--quiet"], "metavar": None, "help": "nothing", "choices": None, "default": None,
                 "required": False, "repeatable": False},
            ],
        })

    def test_shared_words_are_written_once(self) -> None:
        shared = reference._shared({"commands": [
            {"command": "cad a", "summary": "s", "description": "s", "options": [{"flags": ["--x"], "help": "h"}]},
            {"command": "cad b", "summary": "t", "description": "d", "options": [{"flags": ["--x"], "help": "h"}],
             "arguments": []},
        ]})
        self.assertEqual(shared, {"commands": [
            {"command": "cad a", "summary": "s", "options": [{"flags": ["--x"], "help": 0}]},
            {"command": "cad b", "summary": "t", "description": 1, "options": [{"flags": ["--x"], "help": 0}]},
        ], "texts": ["h", "d"]})


if __name__ == "__main__":
    unittest.main()
