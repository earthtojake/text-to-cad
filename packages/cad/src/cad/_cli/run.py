"""``cad run [--share [--no-source] [--yes]] [uv run's options] SCRIPT.py [ARGS] | -m MODULE [ARGS] | -c CODE |
COMMAND [ARGS]`` -- ``uv run``, with cad pinned at the device's release and the environment this command makes for
it.

It takes ``uv run``'s options and behaves as ``uv run`` does: a script's PEP 723 header (``# /// script``,
its ``dependencies`` and ``requires-python``), ``--with`` (repeated, or a comma-separated list),
``--with-editable``, ``--with-requirements``, ``-m``, ``--python``, the indexes and find-links, a uv project
around the working folder (or ``--project``, ``--no-project``), ``--directory``. An option it does not handle
itself is handed straight to uv (``base.find_uv``: the person's), which judges it, so ``cad run``
never drifts from uv; an option of uv's that takes a value is read from uv's own list (``VALUED``), and any
is taken as ``--option=value`` too.

cad adds two things:

- **The pin.** The environment holds ``cad[<integrations>]==<device release>`` (or the installation's
  source tree or wheel, ``base.Installation.requirement``). Its integrations are worked out from the
  program's imports (``cad._envs.scan``, ``extras.integrations``), or named outright by a header
  that names ``cad[...]``. A bare COMMAND an integration declares (``kicad-cli``: the registry's
  ``commands``) adds that integration, as ``--with cad[<integration>]`` would. A header or project that
  pins cad to another release is refused in one line; an unpinned ``cad`` is given the device's.
- **The environment.** This command makes it where it is not made, its lines said as they come, offline
  first from uv's cache (``cad._envs.extras``, the base for ``cad[build123d]`` alone: ``base``). It then
  runs the
  program with that environment's Python, in the caller's folder and environment, with the program's own
  folder last on its module search path, not first (the library's ``cad._internal.program``): a project's
  ``cad.py`` never stands in for the library. A script that does not parse is said as Python says it, and
  nothing is made for it, where this process's Python is on the environment's line (``_unparsed``). A script's worker (``cad._engine.workers``) is started by that
  Python as the program starts, never waited for, so its first model call finds the kernel loading or loaded.
  A COMMAND is the environment's own, never one on PATH; one an
  integration declares runs through the library's module for it (``cad.kicad._command``), in that
  environment's Python, headless in private homes, its arguments, stdio and exit code the tool's.

An integration whose tool is built for one Python alone (the registry's ``python``: ``import bpy``, the blender
integration's, 3.13) has its environment made on that line (``extras.on``: a Python uv manages, where the
engine's own is another), cad pinned in it beside any other integration the program uses, and the program run
as any other is. A ``--python`` or a header's ``requires-python`` that leaves that line out, and a platform the
tool has no build for, are refused in one line before anything is made (``_line``, ``extras.supported``); a
``--python`` that admits the line is narrowed to it (``extras.narrowed``): ``--python 3.13`` and ``--python
'>=3.12'`` make the one environment no ``--python`` makes, never another, nor one on a Python of another line.
Such a tool's own settings folders (the registry's ``homes``: ``BLENDER_USER_CONFIG`` and the rest) are folders
of cad's in the cache folder unless the caller set them (``_homes``): every run of cad's shares them, so what
one run writes there (an extension it installs, preferences it saves) is there for the next, and a person's own
preferences and add-ons never load into a run.

``--share`` (cad's own, before SCRIPT: no uv option is spelled so) publishes what the run made: after a run that
exits 0, each ``.xbf`` its models' calls made, or kept whole, this run (``cad._engine.model.RUN_MODELS``, a file the
program's process writes) is pushed and shared as ``cad push X.xbf --share`` pushes it (``cad._cli.push.publish``),
with its source unless ``--no-source``, one line each naming its link. Sharing on, the person's yes (``--yes``, the
first share on a computer) and a sign-in are asked before anything runs (``push.ready``); a run that fails shares
nothing, its exit code the command's. With ``--share`` the program runs as this process's child, never in its place.
Only a script names a model to keep: ``-c``, ``-m``, ``-`` and a COMMAND with ``--share`` are the command line's
mistake (exit 2).
"""

from __future__ import annotations

import os
import platform
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROG = "cad run"
# The library's runner of a program: ``python ARGS``, the program's folder last on its module search path.
PROGRAM = "cad._internal.program"
USAGE = ("usage: cad run [--share [--no-source] [--yes]] [uv run's options] SCRIPT.py [ARGS...] | -m MODULE "
         "[ARGS...] | -c CODE [ARGS...] | COMMAND [ARGS...]\n")
# cad's own options of a run, read before uv's (``Plan.share``, ``with_source``, ``yes``).
SHARING = frozenset({"--share", "--no-source", "--yes"})
# uv run's options that take a value (uv 0.13's ``uv run --help``): the rest are flags. One uv adds later that
# takes one is given as ``--option=value``.
VALUED = frozenset({
    "--extra", "--no-extra", "--group", "--no-group", "--only-group", "--no-editable-package", "--env-file",
    "-w", "--with", "--with-editable", "--with-requirements", "--package", "--python-platform", "--index",
    "--default-index", "-i", "--index-url", "--extra-index-url", "-f", "--find-links", "--index-strategy",
    "--keyring-provider", "-P", "--upgrade-package", "--upgrade-group", "--resolution", "--prerelease",
    "--prerelease-package", "--fork-strategy", "--exclude-newer", "--exclude-newer-package",
    "--no-sources-package", "--reinstall-package", "--link-mode", "-C", "--config-setting",
    "--config-settings-package", "--no-build-isolation-package", "--no-build-package", "--no-binary-package",
    "--cache-dir", "--refresh-package", "-p", "--python", "--color", "--allow-insecure-host", "--directory",
    "--project", "--config-file",
})
# Options of uv's that only the making reads: an environment made once is never changed by them, and no key
# holds them.
TRANSIENT = frozenset({"-q", "--quiet", "-v", "--verbose", "--no-progress", "--color", "--offline", "-U", "--upgrade",
                       "-P", "--upgrade-package", "--upgrade-group", "--refresh", "--refresh-package", "--reinstall",
                       "--reinstall-package", "-n", "--no-cache", "--cache-dir"})
# Options of uv's whose value is a path, made absolute against the run's folder before the engine, which
# stands elsewhere, is handed them.
PATHS = frozenset({"-f", "--find-links", "--config-file", "--cache-dir"})
# uv's options for the Python an environment is made on, which ``uv venv`` takes.
PYTHON_OPTIONS = frozenset({"--managed-python", "--no-managed-python", "--no-python-downloads"})
# A project's lock, as uv reads it: ``--locked`` (refused where it is out of date) and ``--frozen`` (as it is).
LOCK_MODES = frozenset({"--locked", "--frozen"})
# A project's own options of what of it is installed: its extras and dependency groups, which a lock's export
# takes (with no lock, uv's pip interface takes the groups, of the project's ``pyproject.toml``).
PROJECT_OPTIONS = frozenset({"--no-extra", "--group", "--no-group", "--only-group", "--all-groups", "--no-dev",
                             "--only-dev", "--no-default-groups", "--package", "--all-packages", "--no-editable",
                             "--no-editable-package"})
# The no-ops: every environment ``cad run`` makes is its own, and never the project's ``.venv``.
NO_OPS = frozenset({"--isolated", "--no-env-file"})
# Each option's long spelling.
LONG = {"-w": "--with", "-i": "--index-url", "-f": "--find-links", "-P": "--upgrade-package", "-C": "--config-setting",
        "-p": "--python", "-q": "--quiet", "-v": "--verbose", "-U": "--upgrade", "-n": "--no-cache"}


class Usage(Exception):
    """A command line ``cad run`` does not read: its usage follows."""


@dataclass
class Plan:
    """A ``cad run`` command line, read (``parse``): what it runs, and what its environment is made of."""

    kind: str = ""  # "script", "module", "code" or "command"
    target: str = ""  # the script's path, the module's name, the code, the command
    args: list[str] = field(default_factory=list)
    with_: list[str] = field(default_factory=list)
    editable: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    python: str | None = None
    python_options: list[str] = field(default_factory=list)
    options: list[tuple[str, str | None]] = field(default_factory=list)  # uv's, to hand it, keyed
    transient: list[tuple[str, str | None]] = field(default_factory=list)  # uv's, only the making reads
    directory: str | None = None
    project: str | None = None
    no_project: bool = False
    extras: list[str] = field(default_factory=list)  # a project's extras (``--extra``)
    all_extras: bool = False
    lock_mode: list[str] = field(default_factory=list)  # ``--locked``, ``--frozen``
    project_options: list[tuple[str, str | None]] = field(default_factory=list)  # its groups and the rest
    env_file: list[str] = field(default_factory=list)
    share: bool = False  # ``--share``: what the run made pushed and shared once it exits 0
    with_source: bool = True  # not ``--no-source``
    yes: bool = False  # ``--yes``: the person's yes to sharing


def parse(argv: list[str]) -> Plan:
    """``cad run``'s command line (see the module): uv run's options up to what it runs -- a script, ``-m
    MODULE``, ``-c CODE``, ``python ...`` as ``uv run python ...`` takes it, or another command -- and its
    arguments after. ``Usage`` for a line that names nothing to run, or an option with no value."""
    plan = Plan()
    rest = list(argv)
    script_flag = False
    while rest:
        head = rest.pop(0)
        if head == "--":
            break
        if not head.startswith("-") or head == "-":
            rest.insert(0, head)
            break
        if head in ("-m", "--module"):
            if not rest:
                raise Usage("-m takes a module")
            plan.kind, plan.target, plan.args = "module", rest[0], rest[1:]
            return plan
        if head == "-c":
            if not rest:
                raise Usage("-c takes code")
            plan.kind, plan.target, plan.args = "code", rest[0], rest[1:]
            return plan
        if head in ("-s", "--script", "--gui-script"):
            script_flag = True
            continue
        if head in SHARING:
            plan.share = plan.share or head == "--share"
            plan.with_source = plan.with_source and head != "--no-source"
            plan.yes = plan.yes or head == "--yes"
            continue
        name, has, value = head.partition("=")
        if not has and name.startswith("-") and not name.startswith("--") and len(name) > 2 and name[:2] in VALUED:
            name, value, has = name[:2], name[2:], "="  # ``-pPYTHON``, ``-wpandas``
        if name in VALUED and not has:
            if not rest:
                raise Usage(f"{name} takes a value")
            value = rest.pop(0)
        given = value if (has or name in VALUED) else None
        _option(plan, LONG.get(name, name), given)
    if not rest:
        raise Usage("name a script, -m MODULE, -c CODE or a command")
    if rest[0] in ("-m", "-c") and len(rest) > 1:  # after ``--``
        plan.kind, plan.target, plan.args = {"-m": "module", "-c": "code"}[rest[0]], rest[1], rest[2:]
        return plan
    first, plan.args = rest[0], rest[1:]
    if not script_flag and re.fullmatch(r"python(3(\.\d+)?)?(\.exe)?", first.lower()):
        # ``cad run python SCRIPT``, as ``uv run python SCRIPT``: python's own arguments.
        inner = plan.args
        if inner[:1] == ["-m"] and len(inner) > 1:
            plan.kind, plan.target, plan.args = "module", inner[1], inner[2:]
        elif inner[:1] == ["-c"] and len(inner) > 1:
            plan.kind, plan.target, plan.args = "code", inner[1], inner[2:]
        elif inner and not inner[0].startswith("-"):
            plan.kind, plan.target, plan.args = "script", inner[0], inner[1:]
        else:
            raise Usage("cad run python takes a script, -m MODULE or -c CODE")
        return plan
    if script_flag or first.endswith((".py", ".pyw")) or os.path.isfile(first):
        plan.kind, plan.target = "script", first
    else:
        plan.kind, plan.target = "command", first
    return plan


def _missing(plan: Plan) -> str | None:
    """What a plan names that is not there, in words -- the folder ``--directory`` names, the script (read from
    that folder, as uv run reads it) -- or None for a plan whose inputs are there."""
    if plan.directory and not os.path.isdir(plan.directory):
        return f"no such folder: {plan.directory}"
    if plan.kind == "script" and not os.path.isfile(os.path.join(plan.directory or "", plan.target)):
        return f"no such file: {plan.target}"
    return None


def _unparsed(plan: Plan, python: str) -> SyntaxError | None:
    """The ``SyntaxError`` Python stops the plan's script with before it runs a line -- asked once its scan found
    it does not parse (``Prepared.unparsed``) -- judged here where this process's Python is on the line the
    environment runs (``python``: the run's request, else the engine's own, ``base.kernel_python``), so its compiler
    says what the environment's would; the script named by its absolute path, as Python names it. None for a script
    that compiles, for a plan of no script, and where only the environment's own Python can judge (another line, a
    request by path or by range)."""
    import warnings

    if plan.kind != "script":
        return None
    found = re.fullmatch(r"(?:cpython@)?(\d+)\.(\d+)(?:\.\d+)?", python.strip())
    if found is None or (int(found[1]), int(found[2])) != sys.version_info[:2]:
        return None
    script = os.path.abspath(plan.target)
    try:
        with open(script, "rb") as handle:
            source = handle.read()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # the program's own run says any warning
            compile(source, script, "exec", dont_inherit=True)
    except SyntaxError as error:
        return error.with_traceback(None)  # Python's lines alone: no frame of this command's
    except (OSError, ValueError):
        return None
    return None


def _option(plan: Plan, name: str, value: str | None) -> None:
    """One of uv run's options, read into the plan: those cad reads itself, and the rest handed to uv."""
    from cad._envs import extras

    if name == "--with":
        named = extras.split(value or "")
        if not named:
            raise extras.Refused("--with takes a requirement: a name, a pin, extras, or a local path or wheel")
        plan.with_ += named
    elif name == "--with-editable":
        plan.editable.append(value or "")
    elif name == "--with-requirements":
        plan.files.append(value or "")
    elif name == "--python":
        plan.python = value
    elif name in PYTHON_OPTIONS:
        plan.python_options.append(name)
    elif name == "--directory":
        plan.directory = value
    elif name == "--project":
        plan.project = value
    elif name == "--no-project":
        plan.no_project = True
    elif name == "--extra":
        plan.extras.append(value or "")
    elif name == "--all-extras":
        plan.all_extras = True
    elif name in LOCK_MODES:
        plan.lock_mode.append(name)
    elif name in PROJECT_OPTIONS:
        plan.project_options.append((name, value))
    elif name == "--env-file":
        plan.env_file.append(value or "")
    elif name in NO_OPS:
        pass
    elif name in TRANSIENT:
        plan.transient.append((name, value))
    else:
        plan.options.append((name, value))


def _words(options: list[tuple[str, str | None]], folder: str) -> tuple[str, ...]:
    """Options as uv is handed them, one word each (``--index-url=https://...``), a path's absolute."""
    from cad._envs import extras

    found = []
    for name, value in options:
        if value is None:
            found.append(name)
            continue
        if name in PATHS and not extras._url(value):
            value = extras.absolute(value, folder)
        found.append(f"{name}={value}")
    return tuple(found)


def _env_file(paths: list[str]) -> None:
    """``--env-file``'s variables (``KEY=VALUE`` lines, ``export`` and quotes as dotenv writes them) put in this
    process's environment, which the program runs in, as ``uv run --env-file`` puts them in its."""
    from cad._envs import extras

    for path in paths:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError as error:
            raise extras.Refused(f"--env-file {path}: {error.strerror or error}") from None
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _eq, value = line.removeprefix("export ").partition("=")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            os.environ[name.strip()] = value


@dataclass
class Prepared:
    """What a plan's environment is made of (``prepare``): its spec, the header's ``requires-python``, the
    Python line one of its integrations is built for alone, with that integration's name
    (``extras.python_line``; None for none), and whether the script's scan found it does not parse."""

    spec: object
    wanted: str | None
    line: tuple[str, str] | None = None
    unparsed: bool = False


def prepare(plan: Plan, release: str, engine: str | None = None) -> Prepared:
    """The environment a plan runs in, as a spec (``extras.Spec``): its integrations (``extras.integrations``:
    a header's ``cad[...]``, else the program's imports, a project's and ``--with``'s), the header's packages
    -- or, with none, the uv project's --, ``--with``'s and the files and folders it names, uv's options and
    the Python: ``--python``'s, else the engine's own (its version ``engine``; this process's by default), else
    the line an integration is built for alone (``extras.on``). ``extras.Refused`` in one line for a header
    that does not read, cad pinned to another release than ``release``, a ``--python`` or a ``requires-python``
    that leaves out the line an integration is built for (``_line``), or a ``requires-python`` the engine's
    Python does not meet (with ``--python``, checked once the environment is made: ``run``)."""
    from cad._internal.integrations import for_command

    from cad._envs import extras, scan

    here = os.getcwd()
    script = Path(plan.target).resolve() if plan.kind == "script" else None
    found = extras.header(script) if script is not None else {}
    named = script.name if script is not None else "the program"
    given_cad: set[str] = set()
    with_: list[str] = []
    for item in plan.with_:
        extra = extras.pinned(item, release, f"--with {item}")
        if extra is None:
            with_.append(extras.normalized(item, here))
        else:
            given_cad.update(extra)
    header_cad: tuple[str, ...] | None = None
    declared: list[str] = []
    folder = str(script.parent) if script is not None else here
    for item in found.get("dependencies") or []:
        extra = extras.pinned(item, release, f"{named}'s header")
        if extra is None:
            declared.append(extras.normalized(item, folder))
        else:
            header_cad = tuple(sorted({*(header_cad or ()), *extra}))
    # A script with a header runs in its own environment, and any project around it is not read: uv run's way.
    project = None
    if not found and not plan.no_project:
        project = extras.project(here, extras.absolute(plan.project, here) if plan.project else None)
    project_cad: set[str] = set()
    editable = [extras.absolute(item, here) for item in plan.editable]
    files = [extras.absolute(item, here) for item in plan.files]
    options = list(_words(plan.options, here))
    lock: str | None = None
    lock_options: list[str] = []
    project_options = list(_words(plan.project_options, here))
    if project is not None:
        where = f"{Path(project.root).name}'s pyproject.toml"
        for item in project.dependencies:
            extra = extras.pinned(item, release, where)
            if extra is not None:
                project_cad.update(extra)
        found_lock = Path(project.root) / "uv.lock"
        if found_lock.is_file():
            # The locked set, exactly, as uv run installs it: exported by uv at the making, its cad refused here
            # when it is another release.
            lock = str(found_lock)
            extras.locked_cad(lock, release)
            lock_options = [*dict.fromkeys(plan.lock_mode), *(f"--extra={extra}" for extra in sorted(set(plan.extras))),
                            *(["--all-extras"] if plan.all_extras else []), *project_options]
        else:
            if plan.lock_mode:
                raise extras.Refused(f"{plan.lock_mode[0]}: {project.root} has no uv.lock to read")
            if project.packaged:
                extra_names = ",".join(sorted(set(plan.extras)))
                editable.append(f"{project.root}[{extra_names}]" if extra_names else project.root)
            else:
                files.append(str(Path(project.root) / "pyproject.toml"))
                options += [f"--extra={extra}" for extra in sorted(set(plan.extras))]
                options += ["--all-extras"] if plan.all_extras else []
            options += project_options  # uv's pip interface reads the project's groups itself
    # Where uv runs, so the uv configuration it reads is the run's (a project's, a uv.toml): the project's
    # folder, else the run's.
    folder = project.root if project is not None else here
    unparsed: set[Path] = set()  # what the scan passed over, as it does not parse

    def scanned() -> set[str]:
        # The import roots beside the program's own: its project's, and what ``PYTHONPATH`` names (as the
        # program's run reads it, against the working folder).
        roots = [project.root, str(Path(project.root) / "src")] if project is not None else []
        roots += [extras.absolute(item, here) for item in os.environ.get("PYTHONPATH", "").split(os.pathsep) if item]
        if plan.kind == "script":
            return scan.scan(script=script, roots=roots, unparsed=unparsed)
        if plan.kind == "module":
            return scan.scan(module=plan.target, cwd=here, roots=roots)
        if plan.kind == "code":
            return scan.scan(code=plan.target, cwd=here, roots=roots)
        declared = for_command(plan.target)  # a command an integration declares: ``kicad-cli``
        return {declared} if declared is not None else set()

    chosen = extras.integrations(header_cad=header_cad, given_cad=given_cad, project_cad=project_cad,
                                 scanned=scanned, requirements=[*with_, *declared,
                                                                *(project.dependencies if project else ())])
    given = (extras.absolute(plan.python, here) if plan.python and ("/" in plan.python or os.sep in plan.python)
             else plan.python)
    line = _line(named, chosen, plan.python, found.get("requires-python"))
    python, python_options = extras.on(chosen, engine or platform.python_version(), given, plan.python_options)
    spec = extras.Spec(
        integrations=chosen,
        requirements=tuple(sorted(set(with_ + declared))), editable=tuple(dict.fromkeys(editable)),
        files=tuple(dict.fromkeys(files)), options=tuple(options), python=python,
        python_options=python_options, environment=extras.uv_settings(),
        config=extras.uv_config(folder), lock=lock, lock_options=tuple(lock_options),
        transient=_words(plan.transient, here), folder=folder)
    return Prepared(spec, found.get("requires-python"), line, script is not None and script in unparsed)


def _line(named: str, chosen: tuple[str, ...], python: str | None, wanted: str | None) -> tuple[str, str] | None:
    """The Python line one of the integrations ``chosen`` is built for alone, and that integration's name
    (``extras.python_line``: 3.13, blender's); None for none. ``extras.Refused`` in one line for a header's
    ``requires-python`` (``wanted``) no release of that line meets, or a ``--python`` that names another line
    (a version, as uv reads one, or a specifier; a path's is read once its environment is made: ``main``)."""
    from cad._envs import extras

    found = extras.python_line(chosen)
    if found is None:
        return None
    line, name = found
    if wanted:
        admitted = extras.admits_line(wanted, line)
        if admitted is None:
            raise extras.Refused(f"{named}'s requires-python, {wanted!r}, is no version specifier")
        if not admitted:
            raise extras.Refused(f"{named} requires Python {wanted}, and cad's {name} integration, which it uses, "
                                 f"runs on Python {line} alone")
    given = (python or "").strip()
    version = re.match(r"(?:c?python)?[-@]?(\d+\.\d+)(?:\.\d+)?(?:$|[-+])", given.lower())
    if given and (version is not None and version[1] != line
                  or version is None and given[0] in "<>=!~" and extras.admits_line(given, line) is False):
        raise extras.Refused(f"{named} uses cad's {name} integration, which runs on Python {line} alone: --python "
                             f"{given} is another; drop --python")
    return found


def _admitted(wanted: str | None, version: str, script: str, whose: str) -> None:
    """A header's ``requires-python`` met by the Python ``version`` (``whose``: cad's, the
    environment's), else ``extras.Refused`` in one line."""
    from cad._envs import extras

    if not wanted:
        return
    admitted = extras.admits(wanted, version)
    if admitted is None:
        raise extras.Refused(f"{script}'s requires-python, {wanted!r}, is no version specifier")
    if not admitted:
        raise extras.Refused(f"{script} requires Python {wanted}, and {whose} is {version}")


def _command(plan: Plan, python: str) -> list[str] | None:
    """What runs a plan with its environment's ``python``: a script, a module or code through the library's
    runner, the program's folder last on its path (``-P``, then ``PROGRAM``), never first; a command an
    integration declares through the library's module for it (``Integration.runner``), headless; any other
    command the environment's own file of that name. None for a command the environment lacks."""
    from cad._internal.integrations import INTEGRATIONS, for_command

    if plan.kind != "command":
        flag = {"module": ["-m"], "code": ["-c"], "script": []}[plan.kind]
        return [python, "-P", "-m", PROGRAM, *flag, plan.target, *plan.args]
    declared = for_command(plan.target)
    runner = INTEGRATIONS[declared].runner if declared is not None else None
    if runner is not None:
        return [python, "-P", "-m", runner, plan.target, *plan.args]
    folder = Path(python).parent
    found = next((folder / name for name in (plan.target, f"{plan.target}.exe") if (folder / name).is_file()), None)
    return [str(found), *plan.args] if found is not None else None


def _homes(names: tuple[str, ...], environ: dict[str, str]) -> dict[str, str]:
    """The private settings folders of the tools of the integrations ``names`` (the registry's ``homes``:
    Blender's ``BLENDER_USER_CONFIG`` and the rest), by the variable that names each, but one ``environ`` (the
    caller's) sets already: folders in the cache folder (``homes/<integration>``), else in the system's
    temporary folder where the cache cannot be written (an agent's sandbox). A run's program, and the worker
    that builds its models, start with them."""
    import tempfile

    from cad._state.places import cache_dir
    from cad.registry import INTEGRATIONS as REGISTERED

    found: dict[str, str] = {}
    for name in names:
        variables = [variable for variable in (REGISTERED[name].homes if name in REGISTERED else ())
                     if not environ.get(variable)]
        prefix = f"{name.upper()}_"
        for root in (cache_dir() / "homes" / name, Path(tempfile.gettempdir()) / f"cad-homes-{name}"):
            folders = {variable: root / variable.removeprefix(prefix).lower() for variable in variables}
            try:
                for folder in folders.values():
                    folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            found.update({variable: str(folder) for variable, folder in folders.items()})
            break
    return found


def description() -> str:
    """What ``cad run --help`` says after its usage line: the command has no parser of its own (uv judges its
    options), so this is its help."""
    from cad.registry import INTEGRATIONS

    lines = "".join(f" A script that imports {integration.modules[0]} gets the {name} integration, on Python "
                    f"{integration.python}, the one its tool is built for."
                    for name, integration in INTEGRATIONS.items() if integration.python and integration.modules)
    return ("Run a program as `uv run` does, with cad pinned at this device's release: a "
            "script's `# /// script` header names its own packages, and cad's integrations "
            "are worked out from its imports (a header naming `cad[...]` decides them); a "
            "command an integration declares (`kicad-cli`) gets that integration and runs "
            f"headless.{lines} The environment is made once, by this command, and "
            "used again. uv run's options are taken as uv takes them. --share, before the script: once the run "
            "exits 0, each .xbf its models made is pushed to your cad.fun account and shared, with its source "
            "unless --no-source, one line each naming its link; the first share on a computer needs the person's "
            "yes (--yes). A run that fails shares nothing.")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] in (["-h"], ["--help"]):
        sys.stdout.write(USAGE + "\n" + description() + "\n")
        return 0
    from cad._envs import base, extras

    def said(line: str) -> None:
        print(f"{PROG}: {line}", file=sys.stderr, flush=True)

    try:
        plan = parse(args)
    except Usage as usage:
        sys.stderr.write(f"{PROG}: {usage}\n{USAGE}")
        return 2
    except base.Refused as refused:
        said(str(refused))
        return 1
    if plan.share or not plan.with_source or plan.yes:
        if not plan.share:
            sys.stderr.write(f"{PROG}: --no-source and --yes go with --share\n{USAGE}")
            return 2
        if plan.kind != "script":
            sys.stderr.write(f"{PROG}: --share takes a script: only a script names a model to keep, never -c, -m, - "
                             f"or a command\n{USAGE}")
            return 2
    missing = _missing(plan)
    if missing is not None:
        # The command line's mistake (``cad._cli.errors``: exit 2, ``not_found``), said before
        # any environment is made, as uv run says it: never a traceback from the program's runner.
        said(missing)
        return 2
    command_line = _yes(args)
    if plan.share:
        refused = _ready(plan, command_line)
        if refused is not None:
            return refused
    try:
        if plan.directory:
            os.chdir(plan.directory)
        _env_file(plan.env_file)
        from cad._update.launch import PYTHON

        installation = base.Installation.here()
        prepared = prepare(plan, installation.release, PYTHON)
        spec = prepared.spec
        assert isinstance(spec, extras.Spec)
        stopped = _unparsed(plan, spec.python or base.kernel_python(installation)[2]) if prepared.unparsed else None
        if stopped is not None:
            # A script its scan could not read, said in Python's own words before anything is made for a program
            # that cannot start: no environment of none of its imports, and no worker.
            sys.__excepthook__(SyntaxError, stopped, None)
            return 1
        env = extras.ensure(installation, spec, told=said)
        # Its Python's version as the environment's marker says it (this process's own, where its own environment
        # is the base), checked against the script's ``requires-python`` and the line an integration is built for.
        version = str(extras.marker(env).get("python_version") or platform.python_version())
        script = Path(plan.target).name if plan.kind == "script" else "the program"
        line = prepared.line
        whose = ("cad's" if spec.python is None else f"the environment's (--python {spec.python})"
                 if plan.python or line is None else f"cad's {line[1]} integration's")
        _admitted(prepared.wanted, version, script, whose)
        if line is not None and not extras.admits(f"=={line[0]}.*", version):
            raise base.Refused(f"{script} uses cad's {line[1]} integration, which runs on Python {line[0]} "
                               f"alone, and {whose} is {version}")
        os.environ.update(_homes(spec.integrations, dict(os.environ)))
    except (base.Refused, OSError) as refused:
        said(str(refused) if isinstance(refused, base.Refused) else f"{refused.strerror or refused}")
        return 1
    command = _command(plan, env.python)
    if command is None:
        said(f"{plan.target} is no command of its environment: run a script, -m MODULE or -c CODE")
        return 2
    if plan.kind == "script":
        # The script's worker started by the environment's Python while the program starts, never waited for: its
        # first model call finds it loading the kernel, or loaded, or alive already (``cad._engine.workers.prestart``).
        from cad._engine import workers

        workers.prestart(plan.target, env.python, dict(os.environ), env.prefix)
    if sys.stdout is not None:  # None: started with its standard output closed, as some schedulers start a command
        sys.stdout.flush()
    if plan.share:
        return _shared(plan, command, command_line)
    return _start(command)


def _yes(args: list[str]) -> str:
    """The command line that was run, with ``--yes`` after its ``--share``: what a person runs to go on (cad's options
    come before the script, so ``--yes`` goes among them)."""
    import shlex

    at = args.index("--share") + 1 if "--share" in args else len(args)
    return shlex.join(["cad", "run", *args[:at], "--yes", *args[at:]])


def _ready(plan: Plan, command: str) -> int | None:
    """What ``--share`` needs before the run (``cad._cli.push.ready``): sharing on, the person's yes, a sign-in; the
    failure contract's exit code where any is missing, said as every command says it, else None."""
    from cad._cli import push
    from cad._cli.errors import Failure, classify, write
    from cad._state.services import remote_url

    origin = remote_url()
    goes = ("each model's .xbf the run makes" + (", and the source that made it (its script, its modules, the files "
                                                 "its build read, its dependency files) inside its project, each file "
                                                 "listed as it goes" if plan.with_source else "")
            + ", which anyone with its link can open in the hosted viewer and download")
    try:
        push.ready(share=True, yes=plan.yes, origin=origin, command=command,
                   lines=push.agreement_lines(origin, command, goes))
    except Failure as failure:
        return write(classify(failure), prog=PROG, as_json=False)
    return None


def _shared(plan: Plan, command: list[str], command_line: str) -> int:
    """The program run as this process's child, each model call adding its ``.xbf`` to a file of the run's
    (``RUN_MODELS``); once it exits 0, each ``.xbf`` there pushed and shared (``push.publish``), a line each. A run
    that fails, or does not start, shares nothing: its exit code is the command's."""
    import subprocess
    import tempfile

    from cad._cli import push
    from cad._cli.errors import Failure, classify, write
    from cad._engine.ids import canonical
    from cad._engine.model import RUN_MODELS

    with tempfile.TemporaryDirectory(prefix="cad-run-") as folder:
        sink = os.path.join(folder, "models.jsonl")
        try:
            code = subprocess.call(command, env={**os.environ, RUN_MODELS: sink})
        except OSError as error:
            print(f"{PROG}: cannot run {command[0]}: {error.strerror or error}", file=sys.stderr, flush=True)
            return 1
        except KeyboardInterrupt:
            code = 130
        if code != 0:
            print(f"{PROG}: the run exited {code}, so nothing was shared", file=sys.stderr, flush=True)
            return code
        made: list[str] = []
        try:
            with open(sink, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except OSError:
            lines = []
    import json

    for line in lines:
        try:
            path = json.loads(line).get("xbf")
        except (ValueError, AttributeError):
            continue
        if isinstance(path, str) and os.path.isfile(path) and canonical(path) not in made:
            made.append(canonical(path))
    if not made:
        print(f"{PROG}: the run made no model's .xbf, so nothing was shared: a model is shared by the .xbf its @xbf "
              "writes", file=sys.stderr, flush=True)
        return 0
    from cad._cli.engine_verbs import found_here

    found_here()
    try:
        return push.publish([(path, "xbf") for path in made], share=True, with_source=plan.with_source, yes=True,
                            as_json=False, prog=PROG, command=command_line, brief=True)
    except (Failure, ConnectionError) as failure:
        return write(classify(failure), prog=PROG, as_json=False)


def _start(command: list[str]) -> int:
    """Run ``command`` in this process's place (a child on Windows, which has no exec, and its exit code).
    A command that cannot start is said in one line and exits 1, on every platform. ``cad run`` is counted as it
    hands over (``cad._cli.handing_over``), on every platform alike: the process is the program's from here."""
    from cad._cli import handing_over

    handing_over()
    try:
        if os.name == "nt":
            import subprocess

            return subprocess.call(command)
        os.execv(command[0], command)
    except OSError as error:
        print(f"{PROG}: cannot run {command[0]}: {error.strerror or error}", file=sys.stderr, flush=True)
        return 1
    return 1  # not reached


if __name__ == "__main__":
    raise SystemExit(main())
