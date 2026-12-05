"""The one parser every ``cad`` command reads its options by: ``parser(...)``, an ``argparse`` parser that
speaks the failure contract (``cli_errors``).

- **No abbreviation.** Only an option's full name and the aliases it declares are read (``allow_abbrev``
  off): adding an option can never change what a prefix of it meant, and ``--p`` is no ``--prune``.
- **One suggestion.** A choice it does not take gets the closest one (said here, in the words of Python 3.14's
  argparse, on every Python: argparse names none before 3.14 and, on 3.12, lists the choices bare), and an option
  it does not take the closest of its own (``unrecognized``), never more than one, never the word's opposite
  (``suggest``: ``uninstall`` is no typo of ``install``), and nothing is run on a guess.
- **Its usage errors are the contract's.** A command line it cannot read (``error``) is a ``usage``
  failure, exit 2: under ``--json`` -- when the parser takes ``--json``, or the subcommand the command line
  names does (``cad cache prune --json``), and the command line gives it -- its one JSON document on stdout and
  nothing else; without it, the usage and the error on stderr, as argparse says them.
- **Its checks are the command line's too.** ``checks`` run on what it read, before anything else does --
  a document type's file of another type, an input that is not there -- and a ``Failure`` one raises is said
  as a usage error is, with the exit status of its class.
- **Its screens read the words first.** ``screens`` take the command line's words before argparse reads them,
  for what a shell did to them that argparse would misread or refuse in other words (Windows PowerShell 5.1's
  JSON with its double quotes taken out, split at its spaces), and a ``Failure`` one raises is said as a
  check's is.
- **It notes which of its options a command line gave.** The command a process runs (``note``: the dispatcher
  names it by its parser's ``prog``) has its first parse noted, with the parses of the subcommands it chose: each
  of its own options the words give, read as argparse reads them with no abbreviation (``given``), by its long name
  whatever spelling gave it (``-y`` is ``--yes``), never its value, a positional or a word the parser does not take
  (``noted``). Telemetry counts the command by them (``cad._telemetry.recorder``'s ``command``).

Every parser of the ``cad`` command's is made here; a policy test holds that none is made otherwise.
"""

from __future__ import annotations

import argparse
import difflib
import sys
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from cad._cli.errors import Failure, wants_json, write

__all__ = ["Parser", "given", "long_name", "note", "noted", "parser", "suggest", "unrecognized"]

# What makes a word its opposite: a name that is the word with one of these put on or taken off is never suggested
# for it (``suggest``): ``cad plugin uninstall`` is not a typo of ``install``, nor ``--source`` of ``--no-source``.
_NEGATIONS = ("un", "de", "dis", "no-", "no")


class _Noted:
    """The parse ``note`` asked for, and the options its words gave it (see the module)."""

    def __init__(self) -> None:
        self.prog: str | None = None  # the prog of the parser whose parse is noted; None: none is
        self.depth = 0  # parses under way inside the noted one, itself included (a subcommand's runs inside it)
        self.names: set[str] | None = None  # the long names it matched; None until it begins

    def begin(self, found: argparse.ArgumentParser) -> bool:
        """Whether ``found``'s parse is noted: the first by the noted prog, or one inside it."""
        if self.depth:
            self.depth += 1
            return True
        if self.names is None and self.prog is not None and found.prog == self.prog:
            self.names, self.depth = set(), 1
            return True
        return False


_NOTED = _Noted()


def note(prog: str | None) -> None:
    """Note the next parse a parser of ``prog`` makes in this process (``noted``), and no other; None notes none."""
    _NOTED.prog, _NOTED.depth, _NOTED.names = prog, 0, None


def noted() -> list[str] | None:
    """The long names of the options the noted parse was given (``given``), sorted; None where no such parse began."""
    return None if _NOTED.names is None else sorted(_NOTED.names)


def long_name(action: argparse.Action) -> str:
    """An option's own name: its first long spelling (``--yes`` for ``-y, --yes``), else its first."""
    return next((name for name in action.option_strings if name.startswith("--")), action.option_strings[0])


def given(found: argparse.ArgumentParser, words: Sequence[str]) -> set[str]:
    """The long names (``long_name``) of ``found``'s own options that ``words`` give it, read as argparse reads a
    command line with no abbreviation: a word that is one of its option strings, or one of them and ``=`` a value
    (``--out=x``, ``-o=x``), or a cluster of its one-letter options, the last of which may take the rest as its value
    (``-yv``, ``-ovalue``). An option's value is never read as an option (argparse refuses a word that looks like one
    as a value), a positional is no option, and a subcommand's words (from its name on) and those after ``--`` are not
    ``found``'s. Only what the parser declares is read (its actions, never changed): a word it does not take names
    nothing."""
    options: dict[str, argparse.Action] = {}
    commands: set[str] = set()
    for action in found._actions:  # noqa: SLF001 - read only
        options.update(dict.fromkeys(action.option_strings, action))
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            commands.update(action.choices)
    names: set[str] = set()
    for word in words:
        if word == "--" or word in commands:
            break
        if len(word) < 2 or word[0] not in found.prefix_chars:
            continue
        action = options.get(word) or options.get(word.partition("=")[0])
        if action is not None:
            names.add(long_name(action))
            continue
        if word[1] in found.prefix_chars:
            continue
        for letter in word[1:]:  # a cluster of one-letter options: each takes no value, but the last may
            action = options.get(word[0] + letter)
            if action is None:
                break
            names.add(long_name(action))
            if action.nargs != 0:
                break
    return names


class Parser(argparse.ArgumentParser):
    """``argparse.ArgumentParser`` under the failure contract (see the module); ``checks`` each take the
    parsed namespace and raise ``Failure`` for one they refuse; ``screens``, the command line's words before
    they are read, the same."""

    def __init__(self, *args: Any, checks: Iterable[Callable[[argparse.Namespace], None]] = (),
                 screens: Iterable[Callable[[list[str]], None]] = (), **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)
        self.checks = list(checks)
        self.screens = list(screens)
        self._tokens: list[str] = []

    def _check_value(self, action: argparse.Action, value: Any) -> None:
        """A choice refused in Python 3.14's words, on every Python: the choices quoted (3.12 lists them bare) and
        the closest one named by ``suggest`` (argparse names none before 3.14, and from 3.14 names the closest even
        where it is the word's opposite)."""
        choices = action.choices
        if choices is None or value in (iter(choices) if isinstance(choices, str) else choices):
            return
        listed = ", ".join(repr(str(choice)) for choice in choices)
        close = (suggest(value, choices)
                 if isinstance(value, str) and all(isinstance(choice, str) for choice in choices) else None)
        maybe = f", maybe you meant {close!r}?" if close else ""
        raise argparse.ArgumentError(action, f"invalid choice: {str(value)!r}{maybe} (choose from {listed})")

    def parse_known_args(self, args: Sequence[str] | None = None, namespace: Any = None) -> Any:  # type: ignore[override]
        self._tokens = list(sys.argv[1:] if args is None else args)
        noting = _NOTED.begin(self)
        try:
            if noting and _NOTED.names is not None:
                _NOTED.names.update(given(self, self._tokens))
            for screen in self.screens:
                try:
                    screen(list(self._tokens))
                except Failure as failure:
                    self.fail(failure, as_json=self.answers_json())
            return super().parse_known_args(args, namespace)
        finally:
            if noting:
                _NOTED.depth -= 1

    def parse_args(self, args: Sequence[str] | None = None, namespace: Any = None) -> Any:  # type: ignore[override]
        parsed, extras = self.parse_known_args(args, namespace)
        if extras:  # what the subcommand it names does not take either: refused as that subcommand's options are
            self.fail(Failure(unrecognized(self.chosen(parsed) or self, extras), "usage"),
                      as_json=self.answers_json(parsed))
        for check in self.checks:
            try:
                check(parsed)
            except Failure as failure:
                self.fail(failure, as_json=self.answers_json(parsed))
        return parsed

    def json_dest(self) -> str | None:
        """The destination of this parser's ``--json``, or None for a parser that takes none."""
        for action in self._actions:
            if "--json" in action.option_strings:
                return action.dest
        return None

    def chosen(self, parsed: argparse.Namespace | None) -> Parser | None:
        """The parser of the subcommand ``parsed`` names (``cad cache prune``), or None for a parser that has none."""
        for action in self._actions:
            if isinstance(action, argparse._SubParsersAction) and parsed is not None:  # noqa: SLF001
                found = action.choices.get(getattr(parsed, action.dest, None))
                if isinstance(found, Parser):
                    return found.chosen(parsed) or found
        return None

    def answers_json(self, parsed: argparse.Namespace | None = None) -> bool:
        """Whether this command answers in JSON: it takes ``--json``, or the subcommand ``parsed`` names does, and its
        command line gave it (as ``parsed`` read it; else as its words name it, for a command line it could not
        read)."""
        dest = self.json_dest()
        if dest is None:
            chosen = self.chosen(parsed)
            return chosen is not None and chosen.answers_json(parsed)
        if parsed is not None:
            return bool(getattr(parsed, dest, False))
        return wants_json(self._tokens)

    def error(self, message: str) -> None:  # type: ignore[override]
        self.fail(Failure(message, "usage"), as_json=self.answers_json())

    def fail(self, failure: Failure, *, as_json: bool) -> None:
        """Say ``failure`` -- a usage error as argparse says one, without JSON -- and exit with its status."""
        if as_json:
            write(failure, prog=self.prog, as_json=True)
        elif failure.reason == "usage":
            self.print_usage(sys.stderr)
            sys.stderr.write(f"{self.prog}: error: {failure}\n")
        else:
            write(failure, prog=self.prog, as_json=False)
        self.exit(failure.status)


def parser(prog: str | None = None, **options: Any) -> Parser:
    """The parser of a ``cad`` command (``Parser``): ``argparse.ArgumentParser``'s options, and ``checks``."""
    return Parser(prog=prog, **options)


def suggest(word: str, names: Iterable[str]) -> str | None:
    """The one of ``names`` closest to ``word`` (``difflib``), or None when none is close or the closest is
    ``word``'s opposite (``_NEGATIONS``, an option's dashes aside): a suggestion, never run."""
    close = difflib.get_close_matches(word, sorted(set(names)), n=1)
    if not close:
        return None
    bare, name = word.lstrip("-"), close[0].lstrip("-")
    opposite = any(bare == negation + name or name == negation + bare for negation in _NEGATIONS)
    return None if opposite else close[0]


def unrecognized(found: argparse.ArgumentParser, extras: Sequence[str]) -> str:
    """argparse's words for arguments a parser does not take, and for the first that looks like an option,
    the one of its own it means: the one it is a prefix of when it is that of one alone (``--p``, which is
    never read as ``--prune``), else the closest (``suggest``)."""
    words = f"unrecognized arguments: {' '.join(extras)}"
    own = [name for name in found._option_string_actions if name.startswith("--")]  # noqa: SLF001
    for token in extras:
        if token.startswith("--") and len(token) > 2:
            stem = token.split("=", 1)[0]
            prefixed = [name for name in own if name.startswith(stem)]
            close = prefixed[0] if len(prefixed) == 1 else suggest(stem, own)
            if close:
                return f"{words} (did you mean {close}?)"
            break
    return words
