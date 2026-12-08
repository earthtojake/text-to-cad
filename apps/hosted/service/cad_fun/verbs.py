"""The command's verbs as the service runs them: ``inspect``, ``snapshot``, ``export`` and ``dfm``, each with the
arguments its own parser takes, read off the command's one catalogue (``cad._mcp.catalog``, the hosted server's
tools) and never listed here. The API checks a task's arguments with it before it starts one; the MCP server lists
its verb tools from it (``listed``); the function that runs the task makes its command line with it.

What the service adds to a line is where a verb writes, which a hosted call does not say (the catalogue keeps a
destination for a computer's path): every file goes to ``OUT``, a folder of the run's scratch that no name of an
account's is, and is answered from there.
"""

from __future__ import annotations

import posixpath
from typing import Any

from cad._mcp import catalog as catalogue
from cad._mcp.catalog import HOSTED_FORMATS, Refused, catalog, command_line
from cad._viewer.kinds import FILE_KINDS

__all__ = ["FORMATS", "OUT", "Refused", "VERBS", "images", "kind_of", "listed", "words"]

#: The folder of a run's scratch its verb writes into.
OUT = ".out"
#: The formats an export writes: the document kinds an account keeps.
FORMATS = HOSTED_FORMATS
# The arguments that take JSON or a file of it and, on a command line, - for standard input: a task has none.
_NO_STANDARD_INPUT = ("job", "annotation")

#: The verbs the service runs: the command's that its catalogue offers hosted (a build is no verb on a document).
VERBS = tuple(entry["command"] for entry in catalog() if "hosted" in entry["servers"])


def listed() -> list[dict[str, Any]]:
    """The verb tools as the hosted server lists them (``tools/list``): the catalogue's own entries."""
    return catalogue.listed("hosted")


def images(verb: str) -> dict[str, Any] | None:
    """The pictures the verb's tool answers as image content (the catalogue's ``IMAGES``), or None for none."""
    entry = catalogue.tool(f"cad_{verb}")
    return entry["images"] if entry is not None else None


def kind_of(format_: str) -> str | None:
    """The document kind a file exported as ``format_`` is, or None for a format that is none."""
    return FILE_KINDS.get(f".{format_}")


def operand(placed: str) -> str:
    """The file at ``placed`` in the run's folder as a command reads it, whatever it is named: a document's file may
    be named ``--out=x.step`` (or be in a folder so named), which a command would read as an option, and
    ``./--out=x.step`` is the same file and no option."""
    return f"./{placed}" if placed.startswith("-") else placed


def words(verb: str, arguments: dict[str, Any], placed: str) -> list[str]:
    """The command line of ``cad <verb>`` on the document whose own file is at ``placed`` in the run's folder, for a
    task's ``arguments`` (the hosted tool's, but its source): ``[verb, placed, where it writes, options...,
    "--json"]``, ``placed`` as ``operand`` has it. ``Refused`` in words for an argument the verb does not take, a
    required one missing, or a value of another type."""
    if verb not in VERBS:
        raise Refused(f"no verb {verb}: {', '.join(VERBS)}")
    if "source" in arguments or "dst" in arguments:
        raise Refused("a task names its document and its destination beside its arguments, not among them")
    for name in _NO_STANDARD_INPUT:
        if arguments.get(name) == "-":
            raise Refused(f"{name} is -: give the JSON itself: a task has no standard input")
    line = command_line(f"cad_{verb}", {**arguments, "source": operand(placed)}, "hosted")
    stem = posixpath.splitext(posixpath.basename(placed))[0]
    written: list[str] = []
    if verb == "snapshot":
        written = [f"--out={OUT}/"] if arguments.get("job") is not None else [f"{OUT}/{stem}.png"]
    elif verb == "export":
        written = [f"{OUT}/{stem}.{arguments['format']}"]
    positional = 2 if not written or not written[0].startswith("--") else len(line) - 1
    return [*line[:positional], *written, *line[positional:]]
