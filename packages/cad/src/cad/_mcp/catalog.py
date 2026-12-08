"""The verb tools' one catalogue: ``cad_build``, ``cad_inspect``, ``cad_snapshot``, ``cad_export``, ``cad_dfm``,
``cad_list`` and ``cad_delete``, each read off its command's own parser (``cad._cli.verbs.build_parser``: every
document type's options of the verb in one; ``cad._cli.build``'s, ``cad._cli.list_``'s and ``cad._cli.delete``'s),
for the two servers that offer them -- ``local``, the ``cad mcp`` an agent app starts (``server.py``), and ``hosted``,
the remote's MCP server -- so neither describes a tool by hand and neither can drift from the command it runs. Three
are local alone (``LOCAL_ONLY``): ``cad_build`` builds a script of the computer's in the environment ``cad run`` makes
for it there, ``cad_list`` reads what the viewer's home lists of the computer, and ``cad_delete`` forgets a file or a
project of it. The hosted service has tools of its own by those names, an account's, which are no command's, so the
copy it imports holds the tools it offers alone (``as_json``).

A tool is its command: its name ``cad_<verb>``, its title the command (``cad inspect``), its description the verb's
summary and its forms (``verbs.SUMMARIES``, ``verbs.USAGES``), and one argument per positional and option of the
parser, each with the parser's own help, but ``--help`` and ``--json``, which every run gives; where that help
speaks of what a call has not, it says what the call does (a call has no standard input, and hosted no ``--out``:
``_NO_STANDARD_INPUT``, ``_JOB_FOLDER``). An option is the argument of its name (``--min-volume`` is
``min_volume``); one that is repeated is an array, one that takes N words an array of N, a switch a boolean. The command's first positional, the file (``cad build``'s script and model, ``FILE.py::MODEL``; ``cad delete``'s path), is ``source`` in every tool that
takes one (``cad list`` takes a place of the home, ``place``); the file a
local tool writes (``cad export``'s DST, ``cad snapshot``'s OUT.png) is ``dst``. An argument is offered where it
means something (``servers``): a path of the computer's (``dst``, ``--out``, a robot description's ``--packages`` and
``--urdf``, a printer's settings file) and a KiCad file's ``--as`` locally alone, and hosted a source names a file of
the account's, and an export takes its ``format`` (``--as``'s kinds the account keeps) in place of a ``dst``.

A tool answers its command's JSON, as its result's structured content and its text; ``cad_snapshot`` answers beside
it each picture the command drew, as MCP image content (``images``: a PNG, base64), so an agent that cannot open a
file of the computer that drew it still sees the picture. A result carries at most ``IMAGES["maxCount"]`` pictures,
each of at most ``IMAGES["maxBytes"]`` bytes of PNG (its base64 a third more, under the 5 MB an image most hosts
take); one past either is left out of the result, said in its text by its path, and is still the file it is.

``command_line`` turns a call's arguments into the command line the tool runs (``cad inspect SOURCE ... --json``),
refusing what the tool does not take in words (``Refused``); ``listed`` is a server's ``tools/list`` entries. ``python
-m cad._mcp.catalog --json`` prints the whole catalogue as the JSON the hosted service's Worker imports, which
``scripts/generated/regenerate.py`` writes to the copy it keeps and a test holds to the parsers.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

__all__ = ["HOSTED_FORMATS", "IMAGES", "LOCAL_ONLY", "Refused", "SERVERS", "VERBS", "as_json", "catalog",
           "command_line", "listed", "tool"]

#: The servers that offer the verb tools: the ``cad mcp`` an agent app starts, and the remote's.
SERVERS = ("local", "hosted")
#: The commands that are tools, in the order a server lists them. ``cad fea`` is none: a study's solve writes a folder
#: of results on the computer that runs it.
VERBS = ("build", "inspect", "snapshot", "export", "dfm", "list", "delete")
#: The tools only the local server offers, with every argument: ``cad build`` builds a script of the computer's, ``cad
#: list`` reads the home of the computer's viewer and ``cad delete`` forgets a file or a project of it.
LOCAL_ONLY = frozenset({"build", "list", "delete"})
#: The kinds a hosted export writes: the document kinds an account keeps, of ``--as``'s.
HOSTED_FORMATS = ("step", "glb", "stl", "3mf", "dxf", "xbf")
#: The pictures a tool's result carries as image content beside its JSON (see the module): ``cad_snapshot``'s, each a
#: PNG, at most 8 of them and each at most 3 MiB.
IMAGES = {"mimeType": "image/png", "maxCount": 8, "maxBytes": 3 * 2**20}
_ANSWERS_IMAGES = frozenset({"snapshot"})

# What no tool takes: what every run gives (``--json``) and the parser's own help.
_UNTAKEN = frozenset({"-h", "--help", "--json"})
# Each verb's positionals by their parser's names, as its tools name them: the file is ``source`` in every tool, the
# file a local tool writes ``dst``.
_POSITIONALS = {"document": "source", "source": "source", "target": "source", "destinations": "dst", "out": "dst"}
# The options a tool offers locally alone: each names a path of the computer that runs it, or a KiCad file's kind.
_LOCAL_ONLY = {"inspect": frozenset({"--packages", "--urdf", "--strict"}), "snapshot": frozenset({"--out"}),
               "export": frozenset({"--as"}), "dfm": frozenset({"--printer"}), "build": frozenset(),
               "list": frozenset(), "delete": frozenset()}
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
# What each tool does to the computer it runs on, by server: locally an export and a snapshot write the file their
# ``dst`` names, replacing one that is there, and a delete changes what cad keeps of a file and destroys nothing of
# the person's (the file stays as it is); hosted every verb tool only reads the account's files.
_READS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_WRITES = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False}
_FORGETS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_ANNOTATIONS = {"build": _WRITES, "inspect": _READS, "snapshot": _WRITES, "export": _WRITES, "dfm": _READS,
                "list": _READS, "delete": _FORGETS}
_OUTPUT = {"type": "object"}
# The tools that are a command of its own, no verb on a file, each with the module that holds its parser.
_COMMANDS = {"build": "cad._cli.build", "list": "cad._cli.list_", "delete": "cad._cli.delete"}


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
            place = {"position": place_of, "required": bool(action.required)}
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


def _description(verb: str) -> str:
    if verb == "build":
        return ("Build one model of a script, in the environment `cad run` makes for it: the script is imported as a "
                "module (its `if __name__ == \"__main__\":` block does not run) and the model named is called, "
                "writing the files it declares. Runs `cad build` with --json and answers its JSON: the build's report "
                "(its files, among them the .xbf to show or read). Its forms: cad build FILE.py::MODEL; cad build "
                "FILE.py, for a script with one model (with several, nothing is built and the answer lists each "
                "one's address in models). Each option is the argument of its name (--with-editable is "
                "with_editable), one that repeats an array.")
    if verb == "list":
        return ("List what the viewer's home shows of this computer, a place at a time: recents (the files a page "
                "opened, a person starred or a run wrote, starred first, then the latest), starred, projects (the "
                "folders opened as projects), or a project's folder by its path. Runs `cad list` with --json and "
                "answers its JSON, the home's own read of the place: its rows (each a file's or a folder's: its id, "
                "kind, name, path, project, whether it is a folder or gone, its version, size, when it changed and "
                "was opened, whether it is starred, its picture and its count of parts), what a project's top folder "
                "leads with (recent), the projects, and whether the place held more than it lists (truncated). It "
                "reads this computer's files and starts no viewer. Its form: cad list [PLACE] [-q WORDS]; --search "
                "is search.")
    if verb == "delete":
        return ("Forget what this computer keeps of a file or of a project, and delete nothing: the file, and every "
                "file in a project's folder, stays exactly as it is. Of a file the home lists (cad_list), there or "
                "gone, it forgets its entry of the library -- so the file leaves Recents and Starred, with its star, "
                "when it was opened, and this computer's record of where it was pushed or cloned from (the remote "
                "keeps its own) -- and what the cache kept of it: its picture and count of parts, its kept checks, a "
                "board's kept exports. A file in a project's folder is listed there still, and opening, starring or "
                "building it makes it known again. Of a project's own folder it forgets the project: nothing in the "
                "folder changes, and its files stay in Recents. Runs `cad delete` with --json and answers its JSON: "
                "what it forgot, a file (its row as the home listed it) or a project. A path this computer keeps "
                "nothing of is refused (not_found). Its form: cad delete PATH.")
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


# --- the catalogue as the Worker reads it -------------------------------------------------------------------------

def as_json() -> str:
    """The catalogue as the file the hosted service's Worker imports: the tools it offers, never one the local
    server offers alone (``LOCAL_ONLY``)."""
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
