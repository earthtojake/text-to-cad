"""The verb tools' one catalogue: ``cad_build``, ``cad_inspect``, ``cad_snapshot``, ``cad_export``, ``cad_dfm``,
``cad_list``, ``cad_delete``, ``cad_push`` and ``cad_clone``, each read off its command's own parser
(``cad._cli.verbs.build_parser``: every document type's options of the verb in one; ``cad._cli.build``'s,
``cad._cli.list_``'s, ``cad._cli.delete``'s, ``cad._cli.push``'s and ``cad._cli.clone``'s), for the two servers that
offer them -- ``local``, the ``cad mcp`` an agent app starts (``server.py``), and ``hosted``, the remote's MCP server
-- so neither describes a tool by hand and neither can drift from the command it runs. Five are local alone
(``LOCAL_ONLY``): ``cad_build`` builds a script of the computer's in the environment ``cad run`` makes for it there
(or, with ``remote``, sends its text to be built on the remote),
``cad_list`` reads what the viewer's home lists of the computer (or, asked, of the account), ``cad_delete`` deletes
a file of it from the disk or un-lists a project (or, given a link, deletes the account's document), and ``cad_push`` and ``cad_clone``
move a document between the computer and the account, one way each, which only the computer's side can do. The
hosted service has tools of its own by some of those names, an account's, which are no command's, so the catalogue
it takes holds the tools it offers alone (``as_json``).

A tool is its command: its name ``cad_<verb>``, its title the command (``cad inspect``), its description the verb's
summary and its forms (``verbs.SUMMARIES``, ``verbs.USAGES``), and one argument per positional and option of the
parser, each with the parser's own help, but ``--help`` and ``--json``, which every run gives; where that help
speaks of what a call has not, it says what the call does (a call has no standard input, and hosted no ``--out``:
``_NO_STANDARD_INPUT``, ``_JOB_FOLDER``). An option is the argument of its name (``--min-volume`` is
``min_volume``); one that is repeated is an array, one that takes N words an array of N, a switch a boolean. The
command's first positional, the file (``cad build``'s script and model, ``FILE.py::MODEL``; ``cad delete``'s path or
link; ``cad push``'s FILE, one a call), is ``source`` in every tool that takes one (``cad list`` takes a place of the
home, ``place``; ``cad clone`` a document's ``link``); the file a
local tool writes (``cad export``'s DST, ``cad snapshot``'s OUT.png), and the folder ``cad clone`` writes (its FOLDER,
which its tool requires: a call has no folder of its own to default to), is ``dst``. An argument is offered where it
means something (``servers``): a path of the computer's (``dst``, ``--out``, a robot description's ``--packages`` and
``--urdf``, a printer's settings file) and a KiCad file's ``--as`` locally alone, and hosted a source names a file of
the account's, and an export takes its ``format`` (``--as``'s kinds the account keeps) in place of a ``dst``. A local
tool whose source is a document's link runs its command on the remote, as the command does (``cad._cli.remote``):
the same tool, its arguments the same, what it writes written on the computer.

A tool answers its command's JSON, as its result's structured content and its text; ``cad_snapshot`` answers beside
it each picture the command drew, as MCP image content (``images``: a PNG, base64), so an agent that cannot open a
file of the computer that drew it still sees the picture. A result carries at most ``IMAGES["maxCount"]`` pictures,
each of at most ``IMAGES["maxBytes"]`` bytes of PNG (its base64 a third more, under the 5 MB an image most hosts
take); one past either is left out of the result, said in its text by its path, and is still the file it is.

``command_line`` turns a call's arguments into the command line the tool runs (``cad inspect SOURCE ... --json``),
refusing what the tool does not take in words (``Refused``); ``listed`` is a server's ``tools/list`` entries. ``python
-m cad._mcp.catalog --json`` prints the hosted server's tools as JSON (``as_json``). The hosted service's package
carries this module as it imports it, and its MCP server and its tasks read the tools off it (``listed("hosted")``,
``command_line``): there is no copy.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from cad import registry
from cad._documents import Table, local_options
from cad.registry import DOCUMENT_TYPES, KEPT
from cad._service.support import OPERATIONS, supported

__all__ = ["HOSTED_FORMATS", "IMAGES", "LOCAL_ONLY", "Refused", "SERVERS", "VERBS", "as_json", "catalog",
           "command_line", "listed", "tool"]

#: The servers that offer the verb tools: the ``cad mcp`` an agent app starts, and the remote's.
SERVERS = ("local", "hosted")
#: The commands that are tools, in the order a server lists them: the ones the MCP tools do on some backend
#: (``cad._service.support``). ``cad fea`` is none: a study's solve writes a folder of results on the computer that
#: runs it.
VERBS = tuple(name for name, found in OPERATIONS.items()
              if found.command and any(supported("mcp", server, None, name) for server in SERVERS))
#: The tools only the local server offers, with every argument: each that is no verb on a document, of which the
#: hosted server has a tool of its own, its account's. ``cad build`` builds a script of the computer's, ``cad list``
#: reads the home of the computer's viewer and ``cad delete`` deletes a file of it or un-lists a project, and ``cad
#: push`` and ``cad clone`` move a document between the computer and the account. A verb on a document is both
#: servers' wherever the MCP tools do it of the hosted service's documents.
LOCAL_ONLY = frozenset(name for name in VERBS
                       if name not in registry.VERBS or not supported("mcp", "hosted", None, name))
#: The kinds a hosted export writes: the document kinds an account keeps (``cad.registry.KEPT``), of ``--as``'s.
HOSTED_FORMATS = tuple(DOCUMENT_TYPES[kept].wire for kept in KEPT["hosted"])
#: The pictures a tool's result carries as image content beside its JSON (see the module): ``cad_snapshot``'s, each a
#: PNG, at most 8 of them and each at most 3 MiB.
IMAGES = {"mimeType": "image/png", "maxCount": 8, "maxBytes": 3 * 2**20}
_ANSWERS_IMAGES = frozenset({"snapshot"})

# What no tool takes: what every run gives (``--json``) and the parser's own help.
_UNTAKEN = frozenset({"-h", "--help", "--json"})
# Each verb's positionals by their parser's names, as its tools name them: the file is ``source`` in every tool, the
# file a local tool writes ``dst``.
_POSITIONALS = {"document": "source", "source": "source", "target": "source", "files": "source",
                "destinations": "dst", "out": "dst", "folder": "dst"}
# The positionals a tool requires that its command defaults: ``cad clone``'s FOLDER is ``./<name>`` in a shell's own
# folder, and a call has none.
_REQUIRED = frozenset({("clone", "dst")})
# The options a tool offers locally alone: where a verb writes on the computer that runs it, or a KiCad file's kind
# (``_HERE``); and each option the hosted server takes none of, read from the document types
# (``cad._documents.local_options``): one that names a path of the computer's or a check only a run there makes, and
# one that only types the account keeps none of take (a GSL model's own, ``cad.registry.KEPT``). The remote takes none
# of them (``cad._cli.remote``). Made when a verb's row is first read, never by importing this module.
_HERE = {"snapshot": frozenset({"--out"}), "export": frozenset({"--as"})}
_LOCAL_ONLY = Table(VERBS, lambda verb: frozenset({*_HERE.get(verb, ()), *local_options(verb, "hosted")}))
# What a source is to each server, said after (locally) or in place of (hosted) the parser's own words.
_LOCAL_SOURCE = "A path is absolute."
_LOCAL_SCRIPT = "The script by its absolute path, then ::MODEL (/work/bracket.py::bracket)."
_HOSTED_SOURCE = ("The document: its path in your account (parts/bracket.xbf) or a link (https://cad.fun/p/<id>: your "
                  "own document's or a share's).")
_LOCAL_DST = "An absolute path."
_HOSTED_FORMAT = "The format to export to; the answer says where to download the file."
# The parser's words a tool says otherwise: a call has no standard input (``cad snapshot``'s --job and --annotation
# take their JSON or a file of it, never -), and a job's picture that names no path goes into ``out`` locally, while
# hosted, where there is no ``out``, each picture is answered as an image.
_NO_STANDARD_INPUT = (", a file of it, or - to read it from standard input", " or a file of it")
_JOB_FOLDER = "each output at its path or, naming none, in --out"
_JOB_FOLDER_SAID = {"local": "each output at its path or, naming none, in out",
                    "hosted": "each output answered as an image"}
# What each tool does, by server: locally an export and a snapshot write the file their ``dst`` names, replacing one
# that is there; a list reads, the computer's home or, asked, the account's on the remote; a delete of a path deletes
# the file the home lists, with what cad keeps of it (a project's folder is only un-listed), and of a link deletes
# the account's document, neither of which can be undone; a push replaces the account's document of the file's name
# with the file as it is now, and may make it readable by anyone; a clone writes a folder that is not there yet,
# never over a file. Every local one but a list of the computer's own reaches the remote where it is asked to -- a
# verb given a document's link runs there, a build with ``remote`` builds there -- and says so (``openWorldHint``).
# Hosted every verb tool only reads the account's files.
_READS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_READS_ANY = {**_READS, "openWorldHint": True}
_WRITES = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": True}
_LISTS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}
_DELETES = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": True}
_PUSHES = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": True}
_CLONES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}
_ANNOTATIONS = {"build": _WRITES, "inspect": _READS_ANY, "snapshot": _WRITES, "export": _WRITES, "dfm": _READS_ANY,
                "list": _LISTS, "delete": _DELETES, "push": _PUSHES, "clone": _CLONES}
_OUTPUT = {"type": "object"}
# The tools that are a command of its own, no verb on a file, each with the module that holds its parser.
_COMMANDS = {"build": "cad._cli.build", "list": "cad._cli.list_", "delete": "cad._cli.delete",
             "push": "cad._cli.push", "clone": "cad._cli.clone"}


class Refused(ValueError):
    """A call's arguments a tool does not take, in words: what is missing, what it does not take, a value of another
    type, and what the tool takes."""


def _kind(action: argparse.Action) -> dict[str, Any]:
    """One value an action takes, as JSON Schema says it."""
    found: dict[str, Any] = {"type": {int: "integer", float: "number"}.get(action.type, "string")}
    if action.choices is not None:
        found["enum"] = [str(choice) for choice in action.choices]
    return found


def _schema(action: argparse.Action, verb: str) -> dict[str, Any]:
    """An action's argument, as JSON Schema says it, with its help as the parser says it (``reference``)."""
    from cad._cli.reference import _help, _jsonable, _repeatable

    if action.nargs == 0:
        schema: dict[str, Any] = {"type": "boolean"}
    else:
        schema = _kind(action)
        if isinstance(action.nargs, int) and action.nargs > 1:
            schema = {"type": "array", "items": schema, "minItems": action.nargs, "maxItems": action.nargs}
        if _repeatable(action):
            schema = {"type": "array", "items": schema}
        default = _jsonable(action.default)
        if default not in (None, "", []) and not isinstance(default, bool):
            schema["default"] = default
    words = _help(action, f"cad {verb}")
    return {**schema, "description": words} if words else schema


def _flag(action: argparse.Action) -> str:
    """An option's long name, which names its argument."""
    return max(action.option_strings, key=lambda text: (text.startswith("--"), len(text)))


def _described(schema: dict[str, Any], words: str, *, instead: bool = False) -> dict[str, Any]:
    """``schema`` with ``words`` after its description, or in its place."""
    said = schema.get("description")
    return {**schema, "description": words if instead or not said else f"{said}. {words}"}


def _servers(verb: str) -> list[str]:
    return ["local"] if verb in LOCAL_ONLY else list(SERVERS)


def _parser(verb: str) -> argparse.ArgumentParser:
    """``cad <verb>``'s own parser."""
    if verb in _COMMANDS:
        import importlib

        return importlib.import_module(_COMMANDS[verb]).build_parser()
    from cad._cli.verbs import build_parser

    return build_parser(verb)


def _arguments(verb: str) -> list[dict[str, Any]]:
    """The tool's arguments, read off ``cad <verb>``'s parser: positionals first, in the command's order, then its
    options; each ``{"name", "servers", "position" | "flag", "required", "schema"}``, one per server where the two
    say it differently."""
    both = _servers(verb)
    positionals: list[dict[str, Any]] = []
    options: list[dict[str, Any]] = []
    place_of = 0  # the next positional's place on the command line
    for action in _parser(verb)._actions:  # noqa: SLF001 - argparse exposes no public view
        if _UNTAKEN & set(action.option_strings) or action.help == argparse.SUPPRESS:
            continue
        schema = _schema(action, verb)
        if not action.option_strings:
            name = _POSITIONALS.get(action.dest, action.dest)
            # One value each: ``cad export``'s DST is one destination, though its parser reads more to refuse them.
            place = {"position": place_of, "required": bool(action.required) or (verb, name) in _REQUIRED}
            place_of += 1
            if name == "source" and verb in LOCAL_ONLY:
                positionals.append({"name": name, "servers": ["local"], **place,
                                    "schema": _described(schema, _LOCAL_SCRIPT if verb == "build" else _LOCAL_SOURCE)})
            elif name == "source":
                positionals.append({"name": name, "servers": ["local"], **place,
                                    "schema": _described(schema, _LOCAL_SOURCE)})
                positionals.append({"name": name, "servers": ["hosted"], **place,
                                    "schema": _described(schema, _HOSTED_SOURCE, instead=True)})
            elif name == "dst":
                positionals.append({"name": name, "servers": ["local"], **place,
                                    "schema": _described(schema, _LOCAL_DST)})
            else:
                positionals.append({"name": name, "servers": both, **place, "schema": schema})
            continue
        flag = _flag(action)
        name = flag.removeprefix("--").replace("-", "_")
        local = flag in _LOCAL_ONLY[verb]
        said = schema.get("description", "")
        if _NO_STANDARD_INPUT[0] in said:
            said = said.replace(*_NO_STANDARD_INPUT)
            schema = _described(schema, said, instead=True)
        if _JOB_FOLDER in said:  # a snapshot's --job: where a picture goes, by server
            for server in SERVERS:
                options.append({"name": name, "servers": [server], "flag": flag, "required": bool(action.required),
                                "schema": _described(schema, said.replace(_JOB_FOLDER, _JOB_FOLDER_SAID[server]),
                                                     instead=True)})
            continue
        options.append({"name": name, "servers": ["local"] if local else both, "flag": flag,
                        "required": bool(action.required), "schema": schema})
        if verb == "export" and flag == "--as":
            # Hosted, the export is a download of one of the kinds an account keeps, named by its format.
            kinds = [kind for kind in schema.get("enum", ()) if kind in HOSTED_FORMATS]
            options.append({"name": "format", "servers": ["hosted"], "flag": flag, "required": True,
                            "schema": {"type": "string", "enum": kinds, "description": _HOSTED_FORMAT}})
    return positionals + options


# How the account a tool needs is signed in to, as its description says it: by the person, in a terminal, for no tool
# signs in. The CAD app runs no `cad` command a person types, and where none is installed `uvx` runs one: a sign-in
# is kept for the user, so either command's is every cad's of theirs.
SIGN_IN = "which the person makes in a terminal: `cad login`, or `uvx cad login` where no cad command is installed"


def _description(verb: str) -> str:
    if verb == "build":
        return ("Build one model of a script, in the environment `cad run` makes for it: the script is imported as a "
                "module (its `if __name__ == \"__main__\":` block does not run) and the model named is called, "
                "writing the files it declares. Runs `cad build` with --json and answers its JSON: the build's report "
                "(its files, among them the .xbf to show or read). Its forms: cad build FILE.py::MODEL; cad build "
                "FILE.py, for a script with one model (with several, nothing is built and the answer lists each "
                "one's address in models). With remote true the script is built on cad.fun instead, as the "
                "signed-in account (" + SIGN_IN + "): its text is sent and built there, the answer "
                "is the same report with the document the build committed to the account (document: its id, its "
                "name there, its version, whether it is new, its link) and the task that built it; name is the "
                "module's name in the account (parts/arm.py). It keeps the document named as the script, or as "
                "::MODEL, beside it: one the model names otherwise is kept only where out names it, by its name in "
                "the account (parts/plate.xbf), and a build refused for it says which. A remote build is one "
                "module, with no other file of its folder, and the packages cad.fun holds: it takes none of the "
                "environment's options, and a module that needs more is refused saying what (build it without "
                "remote, then cad_push the .xbf). "
                "Each option is the argument of its name (--with-editable is with_editable), one that repeats an "
                "array.")
    if verb == "list":
        return ("List what the viewer's home shows of this computer, a place at a time: recents (the files a page "
                "opened, a person starred or a run wrote, starred first, then the latest), starred, projects (the "
                "folders opened as projects), or a project's folder by its path. Runs `cad list` with --json and "
                "answers its JSON, the home's own read of the place: its rows (each a file's or a folder's: its id, "
                "kind, name, path, project, whether it is a folder or gone, its version, size, when it changed and "
                "was opened, whether it is starred, its picture and its count of parts), what a project's top folder "
                "leads with (recent), the projects, and whether the place held more than it lists (truncated). It "
                "reads this computer's files and starts no viewer. With remote true it lists your cad.fun account's "
                "documents instead (place recents, starred or projects there; it needs a sign-in, " + SIGN_IN + "): the "
                "same read, each row's path its link (which cad_clone, cad_delete and every tool's source take), "
                "with its name in the account (location) and whether anyone with the link reads it (shared). Its "
                "form: cad list [--remote] [PLACE] [-q WORDS]; --search is search.")
    if verb == "delete":
        return ("Delete a file from this computer's disk: the file the home lists (cad_list) that source names is "
                "removed where it really is, not moved to the trash, and it cannot be undone. Only that one file: a "
                "model built from code is its .xbf alone, its script stays, and running the script writes the model "
                "again. What cad keeps of the file goes with it: its place in Recents and Starred, its star, this "
                "computer's record of where it was pushed or cloned from (the remote keeps its own document), and "
                "what the cache kept of it (its picture and count of parts, its kept checks, a board's kept exports). "
                "Without yes it changes nothing and is refused (confirmation_required), and the refusal names the "
                "exact path that would be removed: ask the person first, naming that path, and pass yes true only "
                "once they have agreed. A file that is gone already is only forgotten, and a project's own folder is "
                "never deleted: the project is un-listed, nothing in the folder changes, and its files stay in "
                "Recents (neither needs yes). A file the home lists nowhere, and a folder that is no project's own, "
                "are refused (not_found) and nothing is deleted. Runs `cad delete` with --json and answers its JSON: "
                "what it deleted (the path removed, and the file's row as the home listed it) or un-listed. Given a "
                "document's link (https://cad.fun/p/<id>, as cad_push and cad_list with remote answer it) in place "
                "of a path, it deletes that document of the signed-in account's on cad.fun instead, with its link, "
                "for anyone it was shared with too, asked first the same way, and no file of this computer's is "
                "touched. Its forms: cad delete PATH [--yes]; cad delete LINK [--yes].")
    if verb == "push":
        return ("Upload a file of this computer's to the signed-in cad.fun account: a model's .xbf, a STEP, an STL, "
                "a 3MF, a GLB or a DXF (build a model's script first, cad_build, and push the .xbf it writes). It "
                "becomes the next version of the account's document of its name, or a new document; only the files "
                "the account lacks are uploaded. Beside a model's .xbf goes its source (the files its build record "
                "names, inside its project) unless no_source is true. Runs `cad push` with --json and answers its "
                "JSON: for each file its name in the account, the document's id, version and link, whether the push "
                "made it or changed it, whether it is shared, and what went. Only the account opens the link, signed "
                "in, unless the document is shared. share true makes it readable by anyone with its link, with no "
                "sign-in, as it is now and as each later push leaves it: the first share on a computer is refused "
                "(confirmation_required) with what would go, for you to ask the person, and yes true says they "
                "agreed. It needs a sign-in (" + SIGN_IN + "). Its form: cad push FILE [--name "
                "NAME] [--share] [--no-source] [--yes]; one file a call.")
    if verb == "clone":
        return ("Write the files of a cad.fun document into a new folder of this computer's: the signed-in "
                "account's own, or one shared by its link (no sign-in needed). A model's .xbf, to open, inspect, "
                "measure and export, and its source where the document holds it, only the files its build record "
                "names, byte for byte; a file document's file and its assets. It runs nothing and builds nothing. "
                "Runs `cad clone` with --json and answers its JSON: the folder, the document's file there, each "
                "file written, and of a model with its source its script, the `cad build` that builds it again "
                "(build) and a warning to read before running anything there: the source is its author's code. "
                "dst is the folder, one not there yet or an empty one. Its form: cad clone LINK FOLDER.")
    from cad._cli.verbs import SUMMARIES, USAGES

    summary = SUMMARIES[verb]
    forms = "; ".join(USAGES[verb])
    pictures = (f", and each picture it drew as an image (PNG; at most {IMAGES['maxCount']}, each at most "
                f"{IMAGES['maxBytes'] // 2**20} MiB, any other named in the text)" if verb in _ANSWERS_IMAGES else "")
    return (f"{summary[0].upper()}{summary[1:]}. Runs `cad {verb}` with --json and answers its JSON{pictures}. Its "
            f"forms: {forms}. Each option is the argument of its name (--min-volume is min_volume), one that repeats "
            "an array.")


def catalog() -> list[dict[str, Any]]:
    """Every verb tool, read off its command's parser: ``{"name", "title", "command", "description", "servers",
    "annotations": {server: ...}, "outputSchema", "images", "arguments"}``, ``images`` the pictures its result
    carries as image content beside its JSON (``IMAGES``), or None."""
    return [{
        "name": f"cad_{verb}", "title": f"cad {verb}", "command": verb, "description": _description(verb),
        "servers": _servers(verb),
        "annotations": {"local": _ANNOTATIONS[verb], **({} if verb in LOCAL_ONLY else {"hosted": _READS})},
        "outputSchema": _OUTPUT,
        "images": dict(IMAGES) if verb in _ANSWERS_IMAGES else None,
        "arguments": _arguments(verb),
    } for verb in VERBS]


def tool(name: str) -> dict[str, Any] | None:
    """The catalogue's entry of the tool ``name``, else None."""
    return next((entry for entry in catalog() if entry["name"] == name), None)


def _offered(entry: dict[str, Any], server: str) -> list[dict[str, Any]]:
    return [argument for argument in entry["arguments"] if server in argument["servers"]]


def listed(server: str) -> list[dict[str, Any]]:
    """The verb tools as ``server`` lists them (``tools/list``): each its arguments there as its input schema."""
    if server not in SERVERS:
        raise ValueError(f"no server {server!r}: {', '.join(SERVERS)}")
    found = []
    for entry in catalog():
        if server not in entry["servers"]:
            continue
        arguments = _offered(entry, server)
        schema: dict[str, Any] = {"type": "object",
                                  "properties": {argument["name"]: argument["schema"] for argument in arguments},
                                  "additionalProperties": False}
        required = [argument["name"] for argument in arguments if argument["required"]]
        if required:
            schema["required"] = required
        found.append({"name": entry["name"], "title": entry["title"], "description": entry["description"],
                      "inputSchema": schema, "outputSchema": entry["outputSchema"],
                      "annotations": entry["annotations"][server]})
    return found


# --- a call's command line ----------------------------------------------------------------------------------------

def _is(value: Any, kind: str) -> bool:
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str) or (isinstance(value, (int, float)) and not isinstance(value, bool))


def _word(value: Any) -> str:
    """One value as the command line says it: a number as JSON writes it."""
    return value if isinstance(value, str) else json.dumps(value)


def _value(name: str, value: Any, schema: dict[str, Any]) -> list[str]:
    """``value`` checked against ``schema``, as the words it is (one, or an array's)."""
    kind = schema["type"]
    if kind == "array":
        if not isinstance(value, list) or not (schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value))):
            count = schema.get("maxItems")
            raise Refused(f"{name} is an array" + (f" of {count}" if count is not None and count == schema.get("minItems")
                                                    else ""))
        return [word for item in value for word in _value(name, item, schema["items"])]
    if not _is(value, kind):
        raise Refused(f"{name} is {'an' if kind[0] in 'aeiou' else 'a'} {kind}, not {json.dumps(value)}")
    if "enum" in schema and _word(value) not in schema["enum"]:
        raise Refused(f"{name} is one of {', '.join(schema['enum'])}, not {_word(value)}")
    return [_word(value)]


def command_line(name: str, arguments: dict[str, Any], server: str = "local") -> list[str]:
    """The command line the tool ``name`` runs for a call's ``arguments`` on ``server``, after the program's name:
    ``[verb, positionals..., options..., "--json"]``, each option's value in its own word (``--query=summary``) so a
    value that starts with a dash is never read as an option. A null is an argument not given. ``Refused`` in words
    for a tool that is none, an argument it does not take, one it requires missing, or a value of another type."""
    entry = tool(name)
    if entry is None or server not in entry["servers"]:
        raise Refused(f"no tool {name}")
    offered = _offered(entry, server)
    given = {key: value for key, value in arguments.items() if value is not None}
    names = [argument["name"] for argument in offered]
    unknown = sorted(key for key in given if key not in names)
    missing = [argument["name"] for argument in offered if argument["required"] and argument["name"] not in given]
    if unknown or missing:
        said = ([f"missing {', '.join(missing)}"] if missing else []) + ([f"unknown {', '.join(unknown)}"] if unknown else [])
        required = [argument["name"] for argument in offered if argument["required"]]
        optional = [key for key in names if key not in required]
        takes = (f"{name} takes {' and '.join(required) or 'nothing'}"
                 + (f", optionally {', '.join(optional)}" if optional else ""))
        raise Refused(f"{name}: {'; '.join(said)}. {takes}.")
    positionals: list[str] = []
    options: list[str] = []
    for argument in offered:
        if argument["name"] not in given:
            continue
        value, schema = given[argument["name"]], argument["schema"]
        if "position" in argument:
            [word] = _value(argument["name"], value, schema)
            if word.startswith("-"):
                raise Refused(f"{argument['name']} starts with a dash: {word}")
            positionals.append(word)
        elif schema["type"] == "boolean":
            _value(argument["name"], value, schema)
            options += [argument["flag"]] if value else []
        elif schema["type"] == "array":  # a repeated option: the option once for each item
            _value(argument["name"], value, schema)
            for item in value:
                words = _value(argument["name"], item, schema["items"])
                options += ([f"{argument['flag']}={words[0]}"] if schema["items"]["type"] != "array"
                            else [argument["flag"], *words])
        else:
            [word] = _value(argument["name"], value, schema)
            options.append(f"{argument['flag']}={word}")
    return [entry["command"], *positionals, *options, "--json"]


# --- the catalogue as the hosted server reads it -----------------------------------------------------------------

def as_json() -> str:
    """The catalogue as the hosted service's MCP server reads it: the tools it offers, never one the local server
    offers alone (``LOCAL_ONLY``)."""
    return json.dumps({"tools": [entry for entry in catalog() if "hosted" in entry["servers"]]}, indent=1,
                      ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--json"]:
        sys.stdout.write(as_json())
        return 0
    sys.stderr.write("usage: python -m cad._mcp.catalog --json\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
