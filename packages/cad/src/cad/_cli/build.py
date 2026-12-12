"""``cad build FILE.py[::MODEL] [--json]``: one model of a script built, in the environment ``cad run`` makes for
the script, and its report said.

The environment is ``cad run``'s, made the same way and by the same code (``run.environment``): a script's
``# /// script`` header, the integrations its imports use, cad pinned at this device's release, and the options
here that ``uv run`` takes (``--with``, ``--python``, ``--project`` and the rest of ``build_parser``'s). Then the
environment's Python imports the script as a module, never as ``__main__`` -- so a block under ``if __name__ ==
"__main__":`` does not run -- and calls the one model named (``MODEL``: the function's name), as a program's own
call is: built in the script's worker, which stays as after a run, and its report said as a run says it, the run
line and what is under it, or with ``--json`` one JSON object (``cad._internal.program``'s ``--build``).

``::MODEL`` may be left out only where the script declares one model. Where it declares several, the address of
each, ``FILE.py::name``, is printed one a line and nothing is built (exit 2, ``usage``); a name that is none of
its models is refused in one line naming them (exit 2, ``invalid_argument``). One model a call: each model is
built by a call of its own.

``cad build --remote FILE.py[::MODEL] [--name NAME] [--out NAME] [--json]`` builds it on the remote instead, as the
signed-in account (``cad._cli.remote.build``): the module's text is sent, built there in the remote's own
environment, and its report said as here, then the document the build committed to the account and its link. It is
one module, with no other file of its folder and the packages the remote holds, so it takes none of the options that
make an environment on this computer; ``--name`` is the module's name in the account (its path under its project by
default, as ``cad push`` names a file), and ``--out`` the document the build makes there, where that is not the
script's own (named as the script, or as ``::MODEL``, beside it): the remote keeps no other, whatever the script's
code names. An interrupt cancels the build there, and says so.

Exit 0 where it built, 1 where the build (or the environment's making) failed, 2 for a command line the
script does not answer, 130 for an interrupt (``cad._cli.errors``).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence

DEFAULT_PROG = "cad build"
SUMMARY = "build one model of a script, in the environment cad run makes for it"
# The program the environment's Python runs: the script imported, its model called (``--build``).
PROGRAM = "cad._internal.program"


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(
        prog=prog, allow_abbrev=False,
        description="Build one model of a script and say its report, as a run of the script says it: the "
                    "environment is the one `cad run` makes for the script (its `# /// script` header, the "
                    "integrations its imports use, cad pinned at this device's release), the script is imported "
                    "as a module (its `if __name__ == \"__main__\":` block does not run) and the model named is "
                    "called. With several models and none named, each one's address is printed and nothing is "
                    "built.")
    parser.add_argument("target", metavar="FILE.py[::MODEL]",
                        help="the script, and the model to build (a function its decorators declare); the model "
                             "may be left out where the script declares one")
    parser.add_argument("--json", action="store_true", help="the report (or the failure) as one JSON object")
    parser.add_argument("--remote", action="store_true",
                        help="build it on cad.fun, as the signed-in account (cad login): the script's text is sent "
                             "and built there, its report said here, and the model's document committed to the "
                             "account, with its link. One module, with no other file of its folder, and the "
                             "packages cad.fun holds: it takes none of the environment's options. Ctrl-C cancels "
                             "the build there")
    parser.add_argument("--name", metavar="NAME",
                        help="with --remote, the module's name in the account (parts/arm.py), which names its "
                             "document beside it; by default its path under its project, as cad push names a file")
    parser.add_argument("--out", metavar="NAME",
                        help="with --remote, the document the build makes, by its name in the account "
                             "(parts/plate.xbf): for a model that names its own file (out=\"plate.xbf\") or is "
                             "named otherwise than its script. Without it a build there keeps the document named "
                             "as the script, or as ::MODEL, beside it, and no other")
    made = parser.add_argument_group("the environment, as uv run takes these options")
    made.add_argument("-w", "--with", dest="with_", action="append", default=[], metavar="REQUIREMENT",
                      help="a package more, as `uv run --with` takes it")
    made.add_argument("--with-editable", action="append", default=[], metavar="PATH",
                      help="a local package more, installed editable")
    made.add_argument("--with-requirements", action="append", default=[], metavar="FILE",
                      help="the packages a requirements file names, more")
    made.add_argument("-p", "--python", metavar="PYTHON", help="the Python the environment is made on")
    made.add_argument("--project", metavar="PATH", help="the project whose dependencies the environment holds")
    made.add_argument("--no-project", action="store_true", help="no project's dependencies, though one is found")
    made.add_argument("--extra", action="append", default=[], metavar="EXTRA", help="a project's extra")
    made.add_argument("--all-extras", action="store_true", help="every extra of the project")
    lock = made.add_mutually_exclusive_group()
    lock.add_argument("--locked", action="store_true", help="the project's lock, refused where it is out of date")
    lock.add_argument("--frozen", action="store_true", help="the project's lock as it is")
    made.add_argument("--env-file", action="append", default=[], metavar="FILE",
                      help="variables the program and its worker are given, a KEY=VALUE a line")
    return parser


def address(target: str) -> tuple[str, str | None]:
    """``FILE.py[::MODEL]`` read: the script and the model's name (None where none is given). ``ValueError`` for a
    ``::`` with no model's name after it, or a name no function can have."""
    script, has, name = target.rpartition("::") if "::" in target else (target, "", "")
    if has and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"{target} names no model after its ::, as FILE.py::MODEL names one (the function's name)")
    return script, (name if has else None)


def _uv_words(args: argparse.Namespace) -> list[str]:
    """The options given, as ``cad run``'s command line spells them (``run.parse`` reads them)."""
    words: list[str] = []
    for option, values in (("--with", args.with_), ("--with-editable", args.with_editable),
                           ("--with-requirements", args.with_requirements), ("--extra", args.extra),
                           ("--env-file", args.env_file)):
        for value in values:
            words += [option, value]
    for option, value in (("--python", args.python), ("--project", args.project)):
        if value is not None:
            words += [option, value]
    for option, given in (("--no-project", args.no_project), ("--all-extras", args.all_extras),
                          ("--locked", args.locked), ("--frozen", args.frozen)):
        if given:
            words.append(option)
    return words


def main(argv: Sequence[str] | None = None, prog: str = DEFAULT_PROG) -> int:
    from cad._cli import errors, run
    from cad._envs import base

    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))

    def failed(words: str, reason: str) -> int:
        return errors.write(errors.Failure(words, reason), prog=prog, as_json=args.json)

    if args.remote:
        from cad._cli import remote

        return remote.build(args, prog)
    if args.name is not None:
        return failed("--name is the module's name in the account, for a build there (--remote): a build on this "
                      "computer writes the files its model declares, beside the script", "usage")
    if args.out is not None:
        return failed("--out is the document a build makes in the account, for a build there (--remote): a build "
                      "on this computer writes the files its model declares (out=\"plate.xbf\")", "usage")

    try:
        script, name = address(args.target)
    except ValueError as error:
        return failed(str(error), "usage")
    if not os.path.isfile(script):
        return failed(f"no such file: {script}", "not_found")
    if not script.endswith(".py"):
        return failed(f"{script} is no Python script: cad build builds a model of a .py file (FILE.py::MODEL)",
                      "wrong_type")

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    try:
        plan = run.parse([*_uv_words(args), "--script", "--", script])
        env = run.environment(plan, said)
    except run.Unparsed as stopped:
        # The script cannot be compiled: Python's own words, and nothing made for a program that cannot start.
        if args.json:
            return failed(f"{type(stopped.error).__name__}: {stopped.error}", "failed")
        sys.__excepthook__(SyntaxError, stopped.error, None)
        return 1
    except (base.Refused, OSError) as refused:
        return failed(str(refused) if isinstance(refused, base.Refused) else f"{refused.strerror or refused}",
                      "failed")
    if name is not None:
        # The script's worker started by the environment's Python while the program imports the script, as a run
        # starts it (``workers.prestart``); with no model named the call may build nothing.
        from cad._engine import workers

        workers.prestart(script, env.python, dict(os.environ), env.prefix)
    command = [env.python, "-P", "-m", PROGRAM, "--build", *(["--json"] if args.json else []), script,
               *([name] if name is not None else [])]
    if sys.stdout is not None:  # None: started with its standard output closed
        sys.stdout.flush()
    return _started(command, prog)


def _started(command: list[str], prog: str) -> int:
    """``command`` run to its end, its exit status this command's: a child, not this process's place, so a caller
    that ends this process's group ends the program with it. An interrupt is the program's to say (it says it,
    and exits 130), so this command waits for it."""
    import subprocess

    try:
        child = subprocess.Popen(command)
    except OSError as error:
        print(f"{prog}: cannot run {command[0]}: {error.strerror or error}", file=sys.stderr, flush=True)
        return 1
    while True:
        try:
            code = child.wait()
        except KeyboardInterrupt:
            continue
        return code if code >= 0 else 128 - code  # killed by a signal: as a shell says it


if __name__ == "__main__":
    raise SystemExit(main())
