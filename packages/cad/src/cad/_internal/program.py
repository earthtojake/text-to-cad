"""``python -P -m cad._internal.program ARGS``: ``python ARGS`` -- a script, ``-m MODULE`` or ``-c CODE`` --
with the program's own folder (the script's, as Python has it: off Windows, a link's is that of the file it names;
for a module or code, the working folder) LAST on the module search path, where Python puts it first.

So a project's module that bears the library's name -- a ``cad.py`` beside a model -- never stands in for
the library, and the program's own modules still import by their names. ``-P`` keeps the working folder
off the path from the interpreter's start. The server's ``run`` verb runs every program so, and the
engine's worker seats a model's folder the same way (``cad._engine.model.seat``).

A program written for cadgen 0.7 stops at its first import of a name 0.8 took out of ``cadgen``
(``build123d``, ``revolute``, ``read_scene``, ...): the failure is said as Python says it, then one line
naming the guide from 0.7 to 0.8 (``EARLIER``). One that stops at an import of ``OCP``, the kernel binding
build123d 0.14 ran on -- in its own process, or in a model's body its worker ran -- is said as Python says it,
then in one line naming nanocct, which build123d 0.15 runs on, and the guide (``KERNEL_MOVED``). One that stops at an import of a module of one of cad's
integrations its environment lacks -- in its own process, or in a model's body its worker ran -- is said as
Python says it, then in one line naming the extra that brings it (``cad._internal.integrations.missing``):
``cad run`` works a script's integrations out from its imports, and an import it cannot see (one made by
name at run time) is the script's header's to name. Nothing runs again. Whatever stops a program is said as
``python SCRIPT`` says it (``said``): its own frames, with none of this module's or runpy's before them.

``python -P -m cad._internal.program --build [--json] SCRIPT [MODEL]`` is ``cad build``'s program (``build``): the
script imported as a module, never as ``__main__``, so the block under ``if __name__ == "__main__":`` does not run,
and its one model named (``MODEL``, the function's name; left out where the script declares one) called as a
program's own call is, in its script's worker, its report said as a run says it, or with ``--json`` as one JSON
object. Exit 0 where it built, 1 where it failed, 2 where the command line names no model of the script.
"""

from __future__ import annotations

import os
import runpy
import sys
import types

USAGE = ("usage: python -P -m cad._internal.program SCRIPT [ARGS...] | -m MODULE [ARGS...] | -c CODE [ARGS...] "
         "| --build [--json] SCRIPT [MODEL]")


# The guide a program written for cadgen 0.7 is migrated by.
GUIDE = "https://github.com/earthtojake/text-to-cad/blob/main/docs/migrations/migrating-0.7-to-0.8.md"
EARLIER = f"A program written for cadgen 0.7 imports names 0.8 took out; migrate it: {GUIDE}"
# What a program that imports OCP, the kernel binding build123d 0.14 ran on, is told: no module stands in for it.
KERNEL_GUIDE = "https://github.com/earthtojake/text-to-cad/blob/main/docs/migrations/migrating-to-build123d-0.15.md"
KERNEL_MOVED = ("OCP is no longer installed: build123d 0.15 runs on nanocct, so import the same names from nanocct "
                f"(`from nanocct.gp import gp_Pnt`): {KERNEL_GUIDE}")


def earlier(error: BaseException) -> bool:
    """Whether ``error`` is an import from ``cadgen`` that failed: a name or a module 0.7 had."""
    name = getattr(error, "name", None) or ""
    return isinstance(error, ImportError) and (name == "cadgen" or name.startswith("cadgen."))


def last(folder: str) -> None:
    """``folder`` at the end of the module search path, moved there if the path holds it already."""
    while folder in sys.path:
        sys.path.remove(folder)
    sys.path.append(folder)


def main(argv: list[str]) -> None:
    if argv[:1] == ["--build"]:
        raise SystemExit(build(argv[1:]))
    if not argv or (argv[0] in ("-m", "-c") and len(argv) < 2) or (argv[0].startswith("-") and argv[0] not in ("-m", "-c")):
        raise SystemExit(USAGE)
    if argv[0] == "-m":
        last(os.getcwd())
        sys.argv = [argv[1], *argv[2:]]  # runpy names the module's file in argv[0], as ``python -m`` does
        runpy.run_module(argv[1], run_name="__main__", alter_sys=True)
    elif argv[0] == "-c":
        last(os.getcwd())
        sys.argv = ["-c", *argv[2:]]
        program = types.ModuleType("__main__")
        sys.modules["__main__"] = program
        exec(compile(argv[1], "<string>", "exec"), program.__dict__)  # noqa: S102 -- python -c, as asked
    else:
        # The folder Python gives a script: off Windows a link's is that of the file it names, on Windows its own.
        last(os.path.dirname(os.path.abspath(argv[0]) if os.name == "nt" else os.path.realpath(argv[0])))
        sys.argv = list(argv)
        runpy.run_path(argv[0], run_name="__main__")


def build(argv: list[str]) -> int:
    """``--build [--json] SCRIPT [MODEL]`` (see the module): the exit status. Under ``--json`` everything it says on
    stdout is one JSON object, a failure's as every ``cad`` command's is (``{"ok": false, "error", "reason"}``): a
    model not named or not the script's ``usage`` or ``invalid_argument``, exit 2; the script's own error, or the
    worker gone or refusing, ``failed``, exit 1, its frames on stderr; an interrupt ``canceled``, 130."""
    as_json = argv[:1] == ["--json"]
    words = argv[1:] if as_json else argv
    if len(words) not in (1, 2):
        raise SystemExit(USAGE)
    try:
        return _build(words[0], words[1] if len(words) == 2 else None, as_json)
    except KeyboardInterrupt as error:
        line = getattr(error, "cad_said", None)
        if not as_json:
            raise
        _answer({"ok": False, "error": line or "canceled", "reason": "canceled"})
        return 130
    except Exception as error:  # noqa: BLE001 - under --json, the one answer a caller reads
        if not as_json:
            raise
        if not getattr(error, "_told", False):
            said(error)
        line = fix(error) or (EARLIER if earlier(error) else None)
        words_ = getattr(error, "_said", None) or f"{type(error).__name__}: {error}"
        _answer({"ok": False, "error": f"{words_}; {line}" if line else words_, "reason": "failed"})
        return 1


def _build(script: str, name: str | None, as_json: bool) -> int:
    """``build``'s work: the script imported (``build.import_script``), its model chosen, and called as the program's
    own call is (``Model._called``)."""
    from pathlib import Path

    from cad._engine.build import BuildError, import_script
    from cad._engine.model import models_in

    path = Path(os.path.abspath(script))
    sys.argv = [script]
    try:
        module = import_script(path)
    except BuildError as error:
        return _refused(str(error), "invalid_argument", as_json)
    models = models_in(vars(module), path)
    shown = _shown(path)
    addresses = [f"{shown}::{model.name}" for model in models]
    if not models:
        return _refused(f"{shown} declares no model: a model is a function its decorators declare (@xbf, @step, ...)",
                        "invalid_argument", as_json)
    if name is None and len(models) > 1:
        return _refused(f"{shown} declares {len(models)} models: name one, cad build {shown}::MODEL", "usage", as_json,
                        addresses)
    chosen = next((model for model in models if name in (None, model.name)), None)
    if chosen is None:
        return _refused(f"{shown} has no model {name}: its models are {', '.join(addresses)}", "invalid_argument",
                        as_json)
    built = chosen._called(True, as_json=as_json)  # noqa: SLF001 - the program's own call, as ``Model.__call__`` makes it
    return 0 if built.ok else 1


def _shown(script: object) -> str:
    """A script as a build's report names it: relative to the working folder, with ``/`` on every platform."""
    from pathlib import Path

    try:
        return Path(os.path.relpath(str(script))).as_posix()
    except ValueError:  # Windows: another drive than the working folder's
        return str(script)


def _refused(words: str, reason: str, as_json: bool, models: list[str] | None = None) -> int:
    """A model the command line names that the script does not give: said as every ``cad`` command says a usage
    failure, exit 2 -- under ``--json`` one object with the script's ``models``, else the line on stderr and the
    models' addresses on stdout, one a line."""
    if as_json:
        _answer({"ok": False, "error": words, "reason": reason, **({"models": models} if models else {})})
    else:
        print(f"cad build: {words}", file=sys.stderr, flush=True)
        for address in models or ():
            print(address)
    return 2


def _answer(found: dict) -> None:
    import json

    print(json.dumps(found, separators=(",", ":")), flush=True)


def said(error: BaseException) -> None:
    """``error`` said as ``python SCRIPT`` says what stops it, by ``sys.excepthook``: its traceback from the program's
    own first frame, with none of this module's or runpy's before it (a script's ``SyntaxError`` has no frame of its
    own: Python's lines alone). A build's error the program's call reported already says its one line, or nothing
    (``model._told``)."""
    here = os.path.normcase(os.path.abspath(__file__))
    trace = error.__traceback__
    while trace is not None and (trace.tb_frame.f_code.co_filename == "<frozen runpy>"
                                 or os.path.basename(trace.tb_frame.f_code.co_filename) == "runpy.py"
                                 or os.path.normcase(os.path.abspath(trace.tb_frame.f_code.co_filename)) == here):
        trace = trace.tb_next
    sys.excepthook(type(error), error.with_traceback(trace), trace)


def fix(error: BaseException) -> str | None:
    """The one line naming the fix of a module a program stopped for want of: ``OCP``'s (``KERNEL_MOVED``), or the
    extra that brings one of an integration (``integrations.missing``); its own ``ModuleNotFoundError``, or a build's
    that its worker reported (an ``EngineError`` whose words carry Python's ``No module named '...'``). None for any
    other error."""
    import re

    from cad._internal.integrations import missing

    if isinstance(error, ImportError):
        name = error.name if isinstance(error, ModuleNotFoundError) else None
    else:
        named = re.search(r"ModuleNotFoundError: No module named '([A-Za-z0-9_.]+)'", str(error))
        name = named.group(1) if named else None
    if not name:
        return None
    if name.partition(".")[0] == "OCP":
        return KERNEL_MOVED
    return missing(ModuleNotFoundError(name=name))


if __name__ == "__main__":
    from cad._internal.streams import utf8

    utf8()  # the program's words are the command's: on Windows, UTF-8 to a pipe or a file, as the command's own
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt as error:
        said = getattr(error, "cad_said", None)
        if said is None:
            raise
        # Interrupted while its build runs in the script's worker: one line, which says where it goes on and how to
        # end it (``api._in_worker``), and the status a shell gives an interrupted command.
        print(said, file=sys.stderr)
        sys.exit(130)
    except ImportError as error:
        line = EARLIER if earlier(error) else fix(error)
        said(error)
        if line is not None:
            print(line, file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        line = fix(error)
        if line is None or not getattr(error, "_told", False):  # a told one's frames are said already
            said(error)
        if line is not None:
            print(line, file=sys.stderr)
        sys.exit(1)
