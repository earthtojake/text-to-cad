"""The ``cad`` console script -- a subcommand dispatcher over the distribution's CLIs.

Three kinds of command. The verbs on a file: ``cad <verb> FILE``, its type by its suffix -- ``export``, ``inspect``,
``snapshot``, ``dfm`` and ``fea`` (``cad._cli.verbs``: ``cad export arm.xbf arm.step``, ``cad inspect
robot.urdf``), each running what the file's type does for it (``cad.registry.VERBS``). An integration's, a tool's own
operations on its files: ``cad <integration> <operation> FILE`` (``cad._cli.integrations``: ``cad kicad drc
board.kicad_pcb``, ``cad mujoco check robot.xml``), only for the integrations the registry gives operations. And the
commands that are no file's: ``viewer`` (a file or a folder on the viewer's page), the home's (``list``, what it
shows of this computer, and ``delete``, a file of it deleted or a project un-listed), ``build`` (a model of a script),
``run`` (a program, unlisted), the remote's (``login``,
``logout``, ``push`` and ``clone``),
the server's (``server``: ``start``, ``stop``, ``status``), the CAD app an agent app starts (``mcp``), and the
installation's (``requirement``, ``setup``, ``doctor``, ``cache``, ``telemetry``, ``update``, whose ``update auto`` is
cad's own switch, and ``plugin``). ``cad --help`` lists them all but ``_UNLISTED``'s.

A spelling the command had (``cad xbf export``, ``cad urdf validate``, ``cad kicad_pcb drc``, bare ``cad server``,
``cad orcaslicer presets``) runs nothing: it is answered in one line with the spelling it has now, or what to do
instead, exit 2 (``_hint``, one table: ``_RENAMED``, ``_BARE``, ``_OPERATIONS_NOW``, ``_KICAD_EXPORT`` and ``_GONE``).

A command that reaches the server holds it to its own release (``cad._engine.client.RELEASE``): one of another
release is refused in one line, but one that finds none, or an older one, while cad's own update switches releases
waits for the next (``client.SWITCHING``). The server's own commands are not held to it (``_ANY_RELEASE``). Every
command's client launches no server while cad's own update switches away from its release (``client.LEAVING``).

Every command holds the lock cad's own update switches under, shared, while it runs (``_in_use``,
``cad._update.in_use``), so the update replaces cad's files only once no command runs; and, but help, a
report and the commands that never do (``_UNCHECKED``), starts the hourly check for a newer release where it is due,
detached and never waited on (``cad._update.check``). A verb tool's command the CAD app runs (``main``'s ``app``)
starts none, and waits on another process a bounded time alone (``_for_app``).

A command whose words a person reads says, once, what CAD sends by default (``_tell``), and, after its own output and
at most once a day, that this cad has stayed behind a release though it updates itself (``_behind``), and
each of the project's notices for this cad (``_notices``, ``cad._update.notices``): each one line on stderr, never in a
command's output.

Every command but help and a report is counted for telemetry once, as it ends (``_count``; ``cad run`` as it hands its
process to its program, ``handing_over``): its words, the names of the options its own parser matched
(``cad._cli.parser.note``), never a value, and whether its exit status says it failed. A word that is no command's runs
nothing and counts nothing.

Every command is also reachable as ``python -m <module>``; this is the friendly front door, not a
second implementation. A command's parser lives in its own module and owns its arguments, so the
console and module entry points cannot drift.

**Dispatch is lazy on purpose.** Importing a CAD subcommand pulls in nanocct/build123d, which
costs seconds and needs the heavy dependency set installed. ``cad --help`` and an
unknown command must not pay for that, so the registry stores dotted module names as
strings and imports exactly the one being run. Do not hoist these to module-level imports
when adding commands.
"""

from __future__ import annotations

import sys as _sys

# uv's cad.exe runs `python cad.exe`, so the launcher (a zip) is sys.path[0]; once anything reads package metadata, this
# process holds it open, and Windows will not let the install command rename it out of uv's way. That one entry goes
# first, before anything reads: importing cad, which runs first, reads no metadata.
if _sys.path and _sys.path[0].replace("\\", "/").rsplit("/", 1)[-1].lower() == "cad.exe":
    del _sys.path[0]
del _sys

import importlib
import os
import sys

from cad.registry import ALIASES, DOCUMENT_TYPES, INSTEAD, INTEGRATIONS, no_longer
from cad._telemetry import observers as _observers

_observers.install()
del _observers

# name -> (module, "one-line help"). The module must expose ``main(argv)`` returning an
# exit code. Keep this list grouped as below and the help text under ~60 chars so
# ``cad --help`` stays a single readable column.
#
# A model builds by ``cad build <script>.py::<model>``, in the environment ``cad run`` makes for its script (``uv run``,
# cad pinned), the script imported and the one model called; running the script (``cad run``, unlisted, or a Python of
# its own) builds the models its program calls.
_COMMANDS: dict[str, tuple[str, str]] = {
    # The verbs on a file, its type by its suffix (``cad._cli.verbs``).
    "export": ("cad._cli.export", "write a file to DST: a file by its suffix, a folder or a .zip"),
    "inspect": ("cad._cli.inspect_", "what a document holds; a robot description's or a DXF's check; "
                                            "--interference, --ranges"),
    "snapshot": ("cad._cli.snapshot", "draw a file as the viewer does, into a PNG"),
    "dfm": ("cad._cli.dfm", "check that a part can be made, by CNC, sheet metal, molding or 3D printing"),
    "fea": ("cad._cli.fea", "a linear static stress study of a part or a bonded assembly"),
    # A page of the viewer's, which it starts where it is not running; the launcher exits.
    "viewer": ("cad._cli.viewer", "open a viewer page, starting the viewer where it is not running"),
    # The viewer's home, with no viewer: what it lists of this computer, read as the home reads it; and a file of it
    # deleted, asked first, or a project un-listed, no file of it touched.
    "list": ("cad._cli.list_", "what the viewer's home lists of this computer; --remote: of your cad.fun account"),
    "delete": ("cad._cli.delete", "delete a file the home lists, asked first; un-list a project; a link: delete that "
                                  "cad.fun document"),
    # What runs (the viewer, each script's worker and each document's reader), and stopping it.
    "status": ("cad._cli.status", "what runs: the viewer, each script's worker and each document's reader; who is signed in to cad.fun"),
    "stop": ("cad._cli.stop", "stop every script's worker, every document's reader and the viewer"),
    # Kept for earlier plugins and updaters: `cad server start` starts the viewer; then the CAD app an agent app's
    # plugin starts, which this process serves over MCP on stdio.
    "server": ("cad._cli.server", "kept for earlier releases: `cad server start` starts the viewer"),
    "mcp": ("cad._mcp.stdio.transport", "serve the CAD app to the agent app that starts it, over MCP on stdin and stdout"),
    # A model of a script built; and a program run, as uv run runs it (unlisted).
    "build": ("cad._cli.build", "build one model of a script (FILE.py::MODEL), in the environment cad run "
                                "makes for it"),
    "run": ("cad._cli.run", "run a script (or -m, -c) as uv run does, cad pinned at this device's release "
                                  "with the integrations its imports use"),
    # The installation: the requirement a Python of a program's own installs this device's cad by.
    "requirement": ("cad._cli.requirement", "print the exact cad requirement for a Python of a program's own"),
    "doctor": ("cad._cli.doctor", "report this cad, its folders, its kernel and the viewer; it changes nothing"),
    "cache": ("cad._cli.cache", "cad's cache: dir, prune (what no file and no release needs), clean "
                                    "(all of it)"),
    # BRIDGE-ONLY, never listed: what the updaters of 0.10.0 to 0.11.11 run of the release they bring
    # (``cad._compat.bridge.setup``).
    "setup": ("cad._compat.bridge.setup", "the bridge from releases 0.10.0 to 0.11.11"),
    # The remote, cad.fun: signing in to it and out of it (``cad._account``).
    "login": ("cad._cli.login", "sign in to cad.fun, by a code you allow in a browser"),
    "logout": ("cad._cli.logout", "sign out of cad.fun, the token removed from this computer"),
    # A file and the files it draws from uploaded to the account, by this process, and with --share readable by
    # anyone with its link; and a link's files downloaded, by this process, into a folder, its file then the library's.
    "push": ("cad._cli.push", "upload a file (a model by its .xbf) to your cad.fun account; --share: anyone with "
                              "its link can open it"),
    "clone": ("cad._cli.clone", "write a cad.fun document's files (your own, or one shared with you) into a folder, "
                                "running nothing"),
    "telemetry": ("cad._cli.telemetry", "show or change the usage stats and crash reports CAD sends: status, on, off"),
    "update": ("cad._cli.update", "update cad now to the newest release; "
                                     "`update auto`: whether it does so itself"),
    "plugin": ("cad._cli.plugin", "the plugin in your agent apps: `install` puts it in or updates it; "
                                        "`update auto`: whether cad's updates update it too"),
}
# Run, never listed: commands for programs, not people. `setup`, what the updaters of releases 0.10.0 to 0.11.11 run
# of the release they bring (and their `cad update`, the install command in install mode), gone with the bridge;
# `requirement` (the cad requirement a Python of a program's own installs), whose output a program reads; and `run`,
# which runs a program as it did, kept for the programs and skills that run one (`cad build` builds a model).
_UNLISTED = frozenset({"setup", "requirement", "run"})
#: The verbs on a file (``cad._cli.verbs``), in the order ``cad --help`` lists them.
VERB_COMMANDS = ("export", "inspect", "snapshot", "dfm", "fea")

# Each integration's command, by its name, for those with operations of their own on their tool's files:
# ``cad <integration> <operation>`` (``cad._cli.integrations``). A name is a type's, an integration's or a verb's,
# never two (``tests/python/packages/cad/test_registry.py``).
INTEGRATION_COMMANDS: dict[str, str] = {name: f"cad._cli.{name}" for name, entry in INTEGRATIONS.items()
                                        if entry.operations}

# The commands the command had and has no more, each with the one that does it now: answered in one line, nothing
# run (``_hint``). None now: `cad server stop` and `cad server status` answer their one line themselves
# (``cad._cli.server``), as a form of a command kept.
_RENAMED: dict[str, str] = {}
# A command's bare form that ran something and runs nothing now, with what does it now and the words that make a
# command line no bare form: bare `cad server` (and `cad server --port N`), the server run in this process, which
# releases 0.10.0 to 0.11.11 told a person to run outside an agent's sandbox (``cad._cli.server`` asks it).
_BARE: dict[str, tuple[str, frozenset[str]]] = {
    "server": ("cad viewer", frozenset({"start", "stop", "status", "--rotate-token", "-h", "--help"}))}
# An integration's operations the command had that nothing in cad replaces, each with what to do instead: answered
# in one line, nothing run (``_hint``): `cad orcaslicer presets` and `complete`, which releases 0.11.12 to 0.11.22
# ran (from 0.11.16 unlisted, saying they were deprecated), for OrcaSlicer's own command line slices a project saved
# from its app.
_GONE: dict[tuple[str, str], str] = {
    ("orcaslicer", operation): "OrcaSlicer's own command line slices a project saved from the app (File > Save "
                               "Project) as it is, and from OrcaSlicer 2.5 the built-in presets are binary caches "
                               "this command cannot read" for operation in ("presets", "complete")}
# The commands the command had and has none in the place of (the migration guide): answered as any unknown command is,
# with no command named, for none is what they did (``_unknown``). (`cad delete`, which 0.11 deleted cad's own copy of
# a document by, is a command again, which deletes a file the home lists by its path, asked first.)
_REMOVED = frozenset({"serve"})
# A document type's operations as the command spelled them (``cad <type> <operation>``, ``cad model <operation>``),
# each with the verb that does it now.
_OPERATIONS_NOW: dict[str, str] = {
    "export": "cad export SRC DST", "snapshot": "cad snapshot FILE OUT.png", "inspect": "cad inspect FILE",
    "dfm": "cad dfm FILE", "interference": "cad inspect FILE --interference", "ranges": "cad inspect FILE --ranges",
    "solve": "cad fea FILE", "validate": "cad inspect FILE", "drc": "cad kicad drc BOARD",
    "erc": "cad kicad erc SCHEMATIC"}
# A KiCad file's export as the command spelled it (``cad kicad_pcb export``), and as it is now: the destination says what is written, ``--as`` naming it where the destination cannot.
_KICAD_EXPORT = "cad export FILE DST --as KIND"

_USAGE_HEAD = ("usage: cad <verb> FILE [args...] | cad <integration> <operation> FILE [args...]\n"
               "       | cad <command> [args...]\n\n")
_USAGE_TAIL = (
    "\nRun 'cad <verb> --help' for its forms and every file type's options ('cad <verb> FILE --help': that\n"
    "file's), 'cad <integration> --help' for an integration's operations, or 'cad <command> --help'.\n"
    "Each command is also available as 'python -m <module>'.\n"
)


def _command_lines(names) -> str:
    listed = sorted(set(names) - _UNLISTED - set(VERB_COMMANDS))
    width = max(len(name) for name in listed)
    return "\n".join(f"  {name.ljust(width)}  {_COMMANDS[name][1]}" for name in listed) + "\n"


def _verb_lines() -> str:
    """The verbs on a file, each with what it does."""
    width = max(len(name) for name in VERB_COMMANDS)
    return "\n".join(f"  {name.ljust(width)}  {_COMMANDS[name][1]}" for name in VERB_COMMANDS) + "\n"


def _type_lines() -> str:
    """The document types, the files the verbs take: each with its files and the verbs that take it
    (``cad.registry``); ``xbf`` a model's file."""
    from cad.registry import operation_for

    listed = dict(DOCUMENT_TYPES.items())
    width = max(len(name) for name in listed)
    verbs = {name: ", ".join(verb for verb in VERB_COMMANDS if operation_for(verb, name) is not None) for name in listed}
    verbs_width = max(len(text) for text in verbs.values())

    def takes(entry) -> str:
        return f"a model's {entry.suffix} file" if entry.held else ", ".join(entry.extensions)

    return "\n".join(f"  {name.ljust(width)}  {verbs[name].ljust(verbs_width)}  {entry.title}: {takes(entry)}"
                     for name, entry in listed.items()) + "\n"


def _integration_lines() -> str:
    """The integrations with operations of their own, each with them and the files each takes (``cad.registry``)."""
    listed = list(INTEGRATION_COMMANDS)
    width = max(len(name) for name in listed)
    ops = {name: ", ".join(INTEGRATIONS[name].operation_names) for name in listed}
    ops_width = max(len(text) for text in ops.values())

    def takes(entry) -> str:
        return "; ".join(f"{operation.summary.split(':')[0]} ({', '.join(entry.files_of(operation.name))})"
                         for operation in entry.operations)

    return "\n".join(f"  {name.ljust(width)}  {ops[name].ljust(ops_width)}  {takes(INTEGRATIONS[name])}"
                     for name in listed) + "\n"


def _usage() -> str:
    return (_USAGE_HEAD + "verbs, on a file, its type by its suffix (cad <verb> FILE):\n" + _verb_lines()
            + "\nthe files they take, by document type:\n" + _type_lines()
            + "\nintegrations, a tool's own operations on its files (cad <integration> <operation> FILE):\n"
            + _integration_lines()
            + "\ncommands:\n" + _command_lines(_COMMANDS) + _USAGE_TAIL)


def resolve(argv: list[str]) -> tuple[str, list[str]] | None:
    """The command a command line names, as ``main`` dispatches it, and its arguments: ``("export", [...])`` for a
    verb or a command, ``("kicad drc", [...])`` for an integration's operation; None for none (a spelling the
    command had among them: ``_hint``)."""
    if argv[:1] and argv[0] in INTEGRATION_COMMANDS:
        from cad._cli.integrations import OPERATIONS as INTEGRATION_OPERATIONS

        if len(argv) > 1 and (argv[0], argv[1]) in INTEGRATION_OPERATIONS:
            return f"{argv[0]} {argv[1]}", argv[2:]
        return None
    if argv[:1] and argv[0] in _COMMANDS:
        return argv[0], argv[1:]
    return None


def build_parser_for(name: str, argv: list[str] | None = None):
    """The parser a resolved command (``resolve``) parses with, or None for one that builds its own: a verb's, with
    the command line ``argv`` its source's type's (``cad._cli.verbs.build_parser``)."""
    if name in VERB_COMMANDS:
        from cad._cli.verbs import build_parser as verb_parser

        return verb_parser(name, argv)
    if name not in _COMMANDS:  # an integration's operation (``kicad drc``, ``mujoco check``)
        integration, operation = name.split(" ", 1)
        from cad._cli.integrations import build_parser as integration_parser

        return integration_parser(integration, operation)
    builder = getattr(importlib.import_module(_COMMANDS[name][0]), "build_parser", None)
    return builder() if builder is not None else None


def _hint(argv: list[str]) -> str | None:
    """The one line that answers a spelling the command had, naming the one it has now (``cad export``: ``cad
    export SRC DST``), or None for a command line that is no such spelling."""
    word = argv[0]
    if word in _BARE and not _BARE[word][1] & set(argv[1:]):
        return (f"'cad {word}' is gone: the viewer is '{_BARE[word][0]}', what runs 'cad status', and 'cad stop' "
                "stops it")
    if word in _RENAMED:
        return f"'cad {word}' is '{_RENAMED[word]}' now; '{_RENAMED[word]} --help' says its options"
    if word in DOCUMENT_TYPES or word in ALIASES:
        operation = argv[1] if len(argv) > 1 else ""
        now = _OPERATIONS_NOW.get(operation)
        if word in ("kicad_pcb", "kicad_sch") and operation == "export":
            now = _KICAD_EXPORT
        said = no_longer(operation, word) if operation else None
        if said is not None:
            # What cad drew or read of a KiCad file until 0.12 (``cad snapshot``, ``cad inspect``): what does it now.
            instead = INSTEAD[DOCUMENT_TYPES[word].id][operation]
            return f"'cad {word} {operation}' runs nothing now: cad {said}; {instead}"
        if now is not None:
            verb = " ".join(now.split()[1:3]) if now.startswith("cad kicad") else now.split()[1]
            return f"'cad {word} {operation}' is '{now}' now; 'cad {verb} --help' says its options"
        return (f"'cad {word}' is no command now: a verb takes the file, its type by its suffix (cad export, cad "
                "inspect, cad snapshot, cad dfm, cad fea); 'cad --help' lists them")
    gone = _GONE.get((word, argv[1] if len(argv) > 1 else ""))
    if gone is not None:
        return f"'cad {word} {argv[1]}' is no command now: {gone}"
    return None


def _standard_streams() -> None:
    """The command's two streams: on Windows, UTF-8 where they go to a pipe or a file; everywhere, an unencodable
    character written as an escape instead of killing the write.

    Windows gives a CLI process a legacy code page for a stream that is no console (cp1252, ...), while whatever reads
    a command's output there -- an agent, a log, Git Bash -- reads UTF-8: a profile folder with an accent arrived
    broken. So such a stream is UTF-8 (``cad._internal.streams.switches``); a console is left as it is, as is every
    stream on other systems, and every reader of this release's output in this repository decodes UTF-8 (a reader
    that decoded the code page is why an earlier switch was reverted).

    The error HANDLER changes everywhere: a stream's encoding may still lack a character (a POSIX locale of ASCII,
    a path's undecodable bytes), and under strict handling one it cannot represent raises UnicodeEncodeError from
    the MESSAGE rather than from the work. What cannot be emitted degrades to a backslash-u escape, which a reader
    can decode, rather than to a question mark that destroys it.

    CLI ENTRY POINTS ONLY: these are process globals owned by whoever embedded
    us, so a library import must never touch them.
    """
    from cad._internal.streams import switches

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:  # a caller replaced it with a plain object
            continue
        try:
            reconfigure(errors="backslashreplace", **({"encoding": "utf-8"} if switches(stream) else {}))
        except (OSError, ValueError):  # detached or already closed
            pass


def main(argv: list[str] | None = None, *, app: bool = False) -> int:
    """``cad`` with ``argv`` (None: this process's command line). ``app``: the command is a verb tool's the CAD app runs
    (``cad._mcp.server``'s ``_COMMAND``), its answer that tool's result (``_for_app``)."""
    whole = argv is None  # this process's own command line: one it may run again (``_in_use``)
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        code = _main(argv, whole=whole, app=app)
        if sys.stdout is not None:
            sys.stdout.flush()  # here, not as Python exits, where a closed pipe could only be complained about
        return code
    except OSError as error:
        from cad._telemetry.recorder import failed_output

        stream = failed_output(error)
        if stream is None:
            raise  # not its own output (a child's stdin, a file): a failure like any other
        return _output_failed(error, stream, "cad")
    except KeyboardInterrupt:
        # Ctrl-C: said in a word, never as a traceback, and the status a shell gives an interrupt
        # (``cad._cli.errors``: ``canceled``, 130). A build it waited for goes on in the
        # engine; the same command waits for it again.
        from cad._cli.errors import Failure, wants_json, write

        return write(Failure("canceled", "canceled"), prog="cad", as_json=wants_json(argv))


def _output_failed(error: OSError, stream: object, prog: str) -> int:
    """A write to this command's own output failed (``cad._telemetry.recorder.failed_output``): never a crash, so no
    traceback and no crash report. Its reader closed it (``cad ... | head``: EPIPE, or EINVAL, as Windows says a
    closed pipe or console; a socket's reader reset it, ECONNRESET): stopped quietly, as a CLI does on SIGPIPE, with
    the status a shell gives ``yes | head``.
    Any other failure of stdout (a full disk, a write that timed out) is said in one line on stderr, where that still
    takes it. Both streams then go to the null device: Python flushes them again as it exits, and would print that
    flush's own error.
    A command's answer that could not be written comes here from its writer (``cli_from_function.emit``,
    ``document_types._verdict``, the engine verbs' ``engine_verbs._answer``), which alone knows whose write failed
    where nothing is left in the stream for a flush to fail on -- written unbuffered (``-u``, ``PYTHONUNBUFFERED``)
    or in one write larger than its buffer -- and no ``poll`` can say (Windows)."""
    import errno
    import signal

    closed = isinstance(error, ConnectionError) or error.errno in (errno.EPIPE, errno.EINVAL)
    if not closed and stream is sys.stdout and sys.stderr is not None:
        try:
            print(f"{prog}: could not write its output: {error.strerror or error}", file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return 1
    for each in (sys.stdout, sys.stderr):
        try:
            os.dup2(devnull, each.fileno())
        except (AttributeError, OSError, ValueError):  # not a real file: nothing of the process's to quiet
            pass
    os.close(devnull)
    return 128 + signal.SIGPIPE if closed and hasattr(signal, "SIGPIPE") else 1


def _main(argv: list[str], *, whole: bool = False, app: bool = False) -> int:
    _standard_streams()

    if not argv or argv[0] in {"-h", "--help"}:
        sys.stdout.write(_usage())
        return 0
    if argv[0] == "help":  # `cad help export` is `cad export --help`, at any depth (`cad help kicad drc`)
        return _main([*argv[1:], "--help"]) if argv[1:] else _main([])

    if argv[0] in {"-V", "--version"}:
        # The version this is, as doctor's header says it: a development build's name (0.8.0-dev.<stamp>), else
        # the release's (``places.installation``).
        from cad._state.places import installation

        sys.stdout.write(f"cad {installation()}\n")
        return 0

    command, rest = argv[0], argv[1:]
    if command in INTEGRATION_COMMANDS:
        entry: tuple[str, str] | None = (INTEGRATION_COMMANDS[command], "")
    else:
        entry = _COMMANDS.get(command)
    if entry is None:
        return _unknown(command, rest)

    # Help does no work: it writes nothing and says nothing but the help. Nor does a report (`cad doctor`).
    helping = _asks_help(command, rest) or command in _READ_ONLY
    if app:
        _for_app()
    from cad._update.in_use import Switching

    try:
        held = _in_use(command, whole, app)
    except Switching:
        from cad._cli.errors import Failure, wants_json, write

        return write(Failure(_switching(command), "failed"), prog=f"cad {command}", as_json=wants_json(rest))
    try:
        if not helping and command not in _UNCHECKED and not app:
            from cad._update import check as update_check

            update_check.begin()
        return _command(command, entry, rest, helping)
    finally:
        if held is not None:
            held.release()


def _command(command: str, entry: tuple[str, str], rest: list[str], helping: bool) -> int:
    """The command run, with what is said before and after it (see the module), and counted as it ends (``_count``)
    -- but help and a report (``helping``), which write nothing."""
    global _counting

    if not helping:
        resolved = resolve([command, *rest])
        _counting = resolved[0] if resolved is not None else command
        from cad._cli.parser import note

        note(f"cad {_counting}")
    status: object = 1  # what ends the command by raising, but SystemExit, failed
    try:
        status = _said_and_run(command, entry, rest, helping)
        return status  # type: ignore[return-value]
    except SystemExit as stop:
        status = stop.code
        raise
    finally:
        _count(status)


# The command this process runs, by its words (``resolve``: ``export``, ``kicad drc``), until it is counted (``_count``).
_counting: str | None = None


def _count(status: object) -> None:
    """Count the command this process ran, once (`cad/_telemetry/recorder.py`'s ``command``): its words, the options
    its parse matched (``cad._cli.parser.noted``: names, never a value, a positional or a word its parser does not
    take), and whether it failed, by its exit status. Kept for a sender as a command's counts are
    (``recorder.hand_over``): nothing where telemetry is off or the person was not told yet. Never fails the command."""
    global _counting

    words, _counting = _counting, None
    if words is None:
        return
    try:
        from cad._cli.parser import noted
        from cad._telemetry.recorder import hand_over

        code = 0 if status is None else status if isinstance(status, int) else 1
        hand_over({"commands": [{"command": words, "flags": noted() or [], "failed": code != 0}]})
    except Exception:  # noqa: BLE001 - a count never fails the command it counts
        return


def handing_over() -> None:
    """This process becomes the program its command runs (``cad run``: ``cad._cli.run``), so its command is counted
    now, as one that ran: its own work, starting the program, is done, and what the program does is the program's."""
    _count(0)


def _said_and_run(command: str, entry: tuple[str, str], rest: list[str], helping: bool) -> int:
    """The command run, with what is said before and after it (see the module)."""
    # What a command says, once and before its work, is what CAD sends by default (`cad/_telemetry/recorder.py`)
    # -- to a person: an answer in JSON is a program's, so the notice waits for a later run a person reads, and
    # nothing is sent by default until it is said.
    from cad._cli.errors import wants_json

    told = command not in _UNTOLD and not helping and not wants_json(rest)
    if told:
        _tell()
    from cad._telemetry.attach import when

    when("cad._engine.client", _stand_by)  # as the client is imported, if it is: a command imports no more
    if command not in _ANY_RELEASE:
        when("cad._engine.client", _hold_to_release)
    behind = told and command not in _UNSAID_BEHIND
    try:
        code = _run(command, entry[0], rest)
    except SystemExit:  # a command that ends by SystemExit (its usage refused) ran all the same
        if behind:
            _behind()
            _notices()
        raise
    except Exception as error:
        from cad._telemetry.recorder import failed_output

        stream = failed_output(error)
        if stream is not None:  # a write to its own output failed (its reader gone, a disk full): no crash
            return _output_failed(error, stream, f"cad {command}")
        _report(error)
        if command == "run" or not wants_json(rest):  # `run`'s words are its program's: never its own --json
            raise  # its traceback the person's
        return _crashed(command, rest, error)
    if behind:
        _behind()
        _notices()
    return code


def _in_use(command: str, whole: bool, app: bool = False):
    """This command's hold on the lock cad's own update switches under (``in_use.hold``), but for the commands that
    never hold it (``in_use.UNHELD``) and those the update's worker runs (``auto_update.WORKER_ENV``): None where
    nothing is held. One that waited for the update's switch to end runs again from its start on macOS and Linux
    (``whole``: this process's own command line), so all of it runs on the release the switch installed and none of
    it on files of two releases; on Windows the switch stops every process of cad's environment, a command waiting
    among them. A verb tool's command the CAD app runs (``app``) waits ``in_use.APP_WAIT_SECONDS`` at most:
    ``in_use.Switching`` past them (``_switching`` says it)."""
    from cad._update import in_use
    from cad._update.auto import WORKER_ENV

    if command in in_use.UNHELD or os.environ.get(WORKER_ENV) is not None:
        return None
    waited: list[bool] = []
    held = in_use.hold(waiting=lambda: waited.append(True), seconds=in_use.APP_WAIT_SECONDS if app else None)
    if waited and held is not None and whole and os.name != "nt":
        held.release()
        try:
            for stream in (sys.stdout, sys.stderr):
                if stream is not None:  # None: started with it closed
                    stream.flush()
            os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
        except OSError:
            return in_use.hold()
    return held


def _switching(command: str) -> str:
    """What a verb tool's command the CAD app runs answers where cad's own update held its switch past the command's
    wait (``_in_use``): the switch is under way, in one line that says what to do."""
    from cad._update.in_use import APP_WAIT_SECONDS

    return (f"cad's own update is switching this computer's cad to another release, and cad {command} waited "
            f"{max(1, round(APP_WAIT_SECONDS))} s for it to end: try again in a minute")


def _for_app() -> None:
    """This process runs a verb tool's command for the CAD app (``main``'s ``app``): its answer is the tool's result,
    which an agent reads and its app waits a minute for at most, and the app may run where no `cad` command is
    installed. So it waits for another process making the base ``base.APP_WAIT_SECONDS`` at most (``base.WAIT``), its
    words of what to do name nothing of a `cad` command (``launch.APP``), and it starts no check for a newer release:
    the app's release is the one its agent app's server line pins. The commands' lock is waited for a bounded time too
    (``_in_use``)."""
    from cad._envs import base
    from cad._update import launch

    launch.APP = True
    base.WAIT = base.APP_WAIT_SECONDS


def _stand_by(client) -> None:
    """This command's client launches no server while cad's own update switches away from this release
    (``cad._engine.client.LEAVING``: ``auto_update.leaving``): the next server is the update's to start. Every
    command's, the server's own too (``cad server start``, ``cad mcp``), which are the ones that start one."""
    from cad._update.auto import leaving

    client.LEAVING = leaving


def _hold_to_release(client) -> None:
    """This command's client holds the server it reaches to this release (``cad._engine.client.RELEASE``), and waits
    for the next where cad's own update is switching releases (``client.SWITCHING``: ``auto_update.switching``)."""
    from cad._engine.previous import version
    from cad._update.auto import switching

    client.RELEASE = version()
    client.SWITCHING = switching


def _earlier(hint: str, rest: list[str]) -> int:
    """A spelling the command had, answered (``hint``, ``_hint``'s line), here or by the module an earlier release
    ran a command as: the command line's failure (``usage``, exit 2). Such a spelling most likely comes from an earlier
    release's instructions, so where the record says the plugin is up to date for an older cad
    (``plugin_catch_up.behind``: one small file read), the same line says what brings it up to date."""
    from cad._cli.errors import Failure, wants_json, write
    from cad._update.plugin_catch_up import behind

    later = behind()
    return write(Failure(hint if later is None else f"{hint}; {later}", "usage"), prog="cad", as_json=wants_json(rest))


def _unknown(word: str, rest: list[str]) -> int:
    """A command that is none of the table's: the command line's failure (``usage``, exit 2). A spelling the command
    had is answered with the one it has now (``_hint``); any other is named, with the one command it is closest to,
    if any, and where the commands are listed -- never the whole list."""
    from cad._cli.errors import Failure, wants_json, write
    from cad._cli.parser import suggest

    hint = _hint([word, *rest])
    if hint is not None:
        return _earlier(hint, rest)
    # Never a command whose bare form is itself an earlier spelling (``_BARE``), which runs nothing, and none for a
    # removed command (``_REMOVED``): a name a person typed on purpose is not a typo of another.
    close = None if word in _REMOVED else suggest(
        word, [*(name for name in _COMMANDS if name not in _UNLISTED and name not in _BARE), *INTEGRATION_COMMANDS])
    words = (f"unknown command {word!r}" + (f" (did you mean {close!r}?)" if close else "")
             + "; 'cad --help' lists the commands")
    return write(Failure(words, "usage"), prog="cad", as_json=wants_json(rest))


def _crashed(command: str, rest: list[str], error: Exception) -> int:
    """A crash past the command's own report, under ``--json``: its one JSON document (``internal_error``,
    exit 1) and no traceback, but with ``--verbose``, on stderr."""
    from cad._cli.errors import Failure, wants_verbose, write

    if wants_verbose(rest):
        import traceback

        traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)
    return write(Failure(f"{type(error).__name__}: {error}", "internal_error"), prog=f"cad {command}", as_json=True)


def _report(error: Exception) -> None:
    """A command that failed past its own reporting -- a crash of the server's -- kept for telemetry
    (``cad._telemetry.recorder.report``); the traceback is the person's, as ever."""
    try:
        from cad._telemetry.recorder import report
    except Exception:  # noqa: BLE001 - a crash report never adds a failure to one
        return
    report(error, "command", handled=False)


# Commands that reach a server of any release (``cad._engine.client.RELEASE``): the server's own -- which start this
# release's in place of another's, stop whichever runs, and say which runs --, `mcp`, which serves the CAD app at its own
# release, starts no server and must never be refused for one another release runs, those that only ask whether one
# runs, and which (`doctor`, `cache`), and
# `update auto` and `plugin`, whose switches are the person's, kept for every release, which any server that knows how
# keeps, and `update`, which any server that knows how carries out (one that does not is said), and whose next server
# is another.
_ANY_RELEASE = frozenset({"server", "mcp", "doctor", "cache", "update", "plugin"})
# Commands that never carry the analytics notice: the engine's server and `mcp`, writing nowhere a person reads;
# `telemetry`, which says it its own way; `setup`, which an updater of 0.11.11 and earlier runs with no person to read
# it, and `plugin`, which cad's own update runs with none, its output in a log, and which says it itself before a run
# of `install` a person reads (``cad._cli.plugin._tell``); `run`, which is only the python it runs,
# as the `cad` command's `run` is; and `requirement`, whose output a program reads.
_UNTOLD = frozenset({"server", "mcp", "telemetry", "setup", "plugin", "run", "requirement"})
# Commands that only report, and so write nothing a command's run writes (``_tell``).
_READ_ONLY = frozenset({"doctor"})
# Commands that never start the hourly check for a newer release (``update_check.begin``), beside help and
# ``_READ_ONLY``: `mcp`, which agent apps start from an environment of their own (the viewer it starts checks); `update`,
# which asks PyPI itself; and `setup`, the bridge's.
_UNCHECKED = frozenset({"mcp", "update", "setup"})
# Commands that never say this cad has stayed behind (``_behind``), nor a notice (``_notices``), beside those never
# told (``_UNTOLD``): `update`, which updates it, and `doctor`, which says both in its report; `server` and `mcp`,
# whose output a program reads; and `setup`, which no person reads.
_UNSAID_BEHIND = frozenset({"update", "doctor", "mcp", "server", "setup"})


def _asks_help(command: str, rest: list[str]) -> bool:
    """Whether a command line asks for its help -- ``-h`` or ``--help`` among its options, or a type's ``help``
    -- which its parser prints and exits on; for ``run``, only its own first word, since what follows is the
    program's."""
    from cad._cli.errors import options

    if command == "run":
        return rest[:1] in (["-h"], ["--help"])
    if command in INTEGRATION_COMMANDS and rest[:1] == ["help"]:
        return True
    return bool({"-h", "--help"} & set(options(rest)))


def _tell() -> None:
    """Say, once, what CAD's apps send by default (``cad._telemetry.recorder.notify``): one line on stderr,
    never in a command's output or its way."""
    try:
        from cad._telemetry.recorder import notify
    except Exception:  # noqa: BLE001 - the notice never fails the command it rides on
        return
    notify()


def _output_gone() -> bool:
    """Whether this command's own output has lost its reader: flushing it fails as ``main`` would see a write fail
    (``cad._telemetry.recorder.failed_output``)."""
    if sys.stdout is None:
        return False
    try:
        sys.stdout.flush()
    except OSError as error:
        from cad._telemetry.recorder import failed_output

        return failed_output(error) is not None
    except ValueError:  # closed by the command itself: nothing more is written to it
        return False
    return False


def _behind() -> None:
    """Say, at most once a day and after the command's own output, that this cad has stayed behind a release
    though it updates itself (``auto_update.notice``): one line on stderr, the command line's counterpart of
    the viewer's update button. Never where the command's output has lost its reader (``main`` then stops quietly), and
    never a failure of the command it follows."""
    try:
        from cad._update.auto import notice

        if _output_gone():  # its output first, flushed; a reader gone is ``main``'s to handle
            return
        line = notice()
        if line:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()
    except Exception:  # noqa: BLE001 - the line never fails the command it follows
        return


def _notices() -> None:
    """Say, after the command's own output, each of the project's notices for this cad that no command said within a
    day (``cad._update.notices.lines``), whatever automatic updates are set to: one line on stderr each. Under
    ``_behind``'s rules: never where the command's output has lost its reader, and never a failure of the command it
    follows."""
    try:
        from cad._update.notices import lines

        if _output_gone():
            return
        said = lines()
        if said:
            sys.stderr.write("".join(line + "\n" for line in said))
            sys.stderr.flush()
    except Exception:  # noqa: BLE001 - the line never fails the command it follows
        return


def _run(command: str, module_name: str, rest: list[str]) -> int:
    # The engine's verbs this command runs are counted as a command's (`cad/_telemetry/observers.py`).
    from cad._telemetry import observers as engine_telemetry

    engine_telemetry.command = command
    _drain()
    return _run_module(command, module_name, rest)


def _drain() -> None:
    """The facts the library's processes left in the record -- a worker's builds, a build whose worker died under it
    -- counted now, by the person's settings (``engine_telemetry.drain_facts``), where any wait: a command reads one
    folder, imports nothing more where it is empty, and never fails for it."""
    try:
        from cad._engine import facts

        if not any(name.endswith(".json") for name in os.listdir(facts.folder())):
            return
    except (OSError, ImportError):
        return
    from cad._telemetry import observers as engine_telemetry

    engine_telemetry.drain_facts()


def _run_module(command: str, module_name: str, rest: list[str]) -> int:
    module = importlib.import_module(module_name)

    # Tell the parser which front door it was reached through, so
    # `cad kicad drc --help` says "cad kicad drc".
    # Not every command takes a name for its parser, hence the signature check rather
    # than a blanket keyword.
    import inspect  # only the dispatcher needs it; `--help` does not.

    if "prog" in inspect.signature(module.main).parameters:
        return int(module.main(rest, prog=f"cad {command}") or 0)
    return int(module.main(rest) or 0)
