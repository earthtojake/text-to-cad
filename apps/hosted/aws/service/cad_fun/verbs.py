"""The command's verbs as the service runs them: ``inspect``, ``snapshot``, ``export`` and ``dfm``, each with the
arguments its own parser takes, read off the command's one catalogue (``cad._mcp.catalog``, the hosted server's
tools) and never listed here. The API checks a task's arguments with it before it starts one; the function that
runs the task makes its command line with it.

What the service adds to a line is where a verb writes, which a hosted call does not say (the catalogue keeps a
destination for a computer's path): every file goes to ``OUT``, a folder of the run's scratch that no name of an
account's is, and is answered from there.
"""

from __future__ import annotations

import posixpath
from typing import Any

from cad._mcp.catalog import HOSTED_FORMATS, VERBS, Refused, catalog, command_line
from cad._viewer.kinds import FILE_KINDS

__all__ = ["FORMATS", "OUT", "Refused", "SOURCE", "VERBS", "kind_of", "words"]

#: The folder of a run's scratch its verb writes into.
OUT = ".out"
#: The formats an export writes: the document kinds an account keeps.
FORMATS = HOSTED_FORMATS
#: How a task names its document, said to one that names none.
SOURCE = "its id, its link (https://<host>/p/<id>) or its file's name in the account (parts/bracket.xbf)"
# The arguments that take JSON or a file of it and, on a command line, - for standard input: a task has none.
_NO_STANDARD_INPUT = ("job", "annotation")

catalog()  # read at import: what the catalogue is made from is then part of every package that holds this module


def kind_of(format_: str) -> str | None:
    """The document kind a file exported as ``format_`` is, or None for a format that is none."""
    return FILE_KINDS.get(f".{format_}")


def words(verb: str, arguments: dict[str, Any], placed: str) -> list[str]:
    """The command line of ``cad <verb>`` on the document whose own file is at ``placed`` in the run's folder, for a
    task's ``arguments`` (the hosted tool's, but its source): ``[verb, placed, where it writes, options...,
    "--json"]``. ``Refused`` in words for an argument the verb does not take, a required one missing, or a value of
    another type."""
    if verb not in VERBS:
        raise Refused(f"no verb {verb}: {', '.join(VERBS)}")
    if "source" in arguments or "dst" in arguments:
        raise Refused("a task names its document and its destination beside its arguments, not among them")
    for name in _NO_STANDARD_INPUT:
        if arguments.get(name) == "-":
            raise Refused(f"{name} is -: give the JSON itself: a task has no standard input")
    line = command_line(f"cad_{verb}", {**arguments, "source": placed}, "hosted")
    stem = posixpath.splitext(posixpath.basename(placed))[0]
    written: list[str] = []
    if verb == "snapshot":
        written = [f"--out={OUT}/"] if arguments.get("job") is not None else [f"{OUT}/{stem}.png"]
    elif verb == "export":
        written = [f"{OUT}/{stem}.{arguments['format']}"]
    positional = 2 if not written or not written[0].startswith("--") else len(line) - 1
    return [*line[:positional], *written, *line[positional:]]
