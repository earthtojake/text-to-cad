"""``cad <document_type> <operation> <file>``: every document type's commands, from the registry.

The shape is one for every type (``cad.registry``): the type's id, then one of the operations it
implements, then its file (or, for ``model``, a model's document id) -- ``cad xbf export arm.xbf
arm.step``, ``cad model export <id> arm.glb``, ``cad stl snapshot part.stl part.png``, ``cad srdf validate
robot.srdf --urdf robot.urdf``. ``export`` and ``snapshot`` are shared by every type that has them; the
others are named for what they do. Each operation has one result shape: ``export`` says the files it
wrote; ``dfm``, ``interference``, ``solve``, ``drc``, ``erc`` and ``validate`` their findings (each with a
severity, a code and a location; ``--json`` the ``cad.results.CheckResult``). A type's own options live with the
type.

A B-rep type's ``interference`` (``model``, ``xbf``, ``step``) is the check that no two parts of the document
share volume: ``cad model interference <id> --pose open --fit pin base``. The engine measures it, in a checks
process (``cad._internal.interference``); this command holds no kernel and needs none.

A 3D type's ``dfm`` (``model``, ``xbf``, ``step``, ``stl``, ``threemf``, ``glb``) is the manufacturing
check, and a DXF's the check of a sheet's cut file: ``cad step dfm part.step --process molding --pull -z``,
``cad model dfm <id> --process printing --candidates``, ``cad dxf dfm cut.dxf``. A B-rep's (a model, an xbf,
a STEP) and a DXF's are the build123d integration's, for cnc, sheet, molding or printing (a DXF: sheet); a
mesh's (STL, 3MF, GLB) the trimesh integration's, for printing (molding, CNC and sheet are judged on exact
geometry: a mesh asked for one is refused with the check to run instead). A B-rep's is the engine's: asked
from here, measured in the kernel process that holds the document. A DXF's and a mesh's run here when this
environment holds its integration, else in the environment that does -- for build123d the installation's
base, for trimesh the one the engine makes for ``cad[trimesh]`` (``cad_server._internal.integration_env``) --
and a call refused there is the command line's mistake as it is here (exit 2). The check's exit status is
its state (``_verdict``): 0 ok, 1 failed (an error, or with ``--strict`` a warning), 3 not checked -- nothing
was judged, or not all of it: a source that does not read or holds no solid, a family that could not be
measured, an engine that stopped or failed, a check that crashed -- and 2 the command line's mistake, as ever.
A B-rep
type's ``solve`` (``model``, ``xbf``, ``step``) is the stress study: ``cad step solve part.step`` lists the parts,
the pairs that touch and a part's faces a study names, and ``cad step solve part.step --study study.json --out
DIR`` solves it, writing its results into DIR; it runs here when this environment holds the kernel, netgen and
CalculiX, else in the environment of ``cad[build123d,calculix,netgen]``. Their ``ranges`` sweeps each joint of the
document's mechanism against its parts' surfaces and says where each stops (``cad step ranges arm.step``,
``cad model ranges <id> --step 0.5 --json``), writing nothing; it runs here when this environment holds the kernel,
else in the installation's base, which does. A KiCad
board's ``drc`` and a schematic's ``erc``, and their ``export``, are the kicad integration's, run the same
way: here when this process runs KiCad itself (``CAD_KICAD_CLI``, or kicode installed here), else in the
environment of ``cad[kicad]``. (A MuJoCo model's file is no document type: its check is the mujoco
integration's, ``cad mujoco check``, ``cad_server.cli.integrations``.) A GSL model's ``skill`` and ``eval`` are
gsl's own command lines, passed on as they are (the registry's ``Operation.command``): ``cad gsl skill --grep
blend`` is ``gsl skill --grep blend``, its output and exit code gsl's, run by the omega integration's runner of
``gsl`` (``cad.omega._command``, as ``cad run gsl`` runs it) with this environment's Python where it holds
omega-core, else with the Python of ``cad[omega]``'s environment, made on first need as ``validate``'s is.

``cad <type> --help`` lists the type's operations, worked out from the registry, and ``cad <type>
<operation> --help`` that operation's options. A file of another type is refused by name, before
anything runs: ``part.glb is a glb, not a stl: use cad glb snapshot``; a model's document id given to a
file's type, and a file given to ``model``, the same -- a check of the operation's parser (``_typed``), so
it is the command line's failure (``wrong_type``, exit 2) with ``--json`` and without
(``cad_server._internal.cli_errors``).

Each type's command is its own module (``cad_server.cli.<type>``), so ``python -m
cad_server.cli.step export ...`` runs what ``cad step export ...`` does. Dispatch stays lazy: the
engine and the checks import when an operation runs, never for ``--help``.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from cad.registry import DOCUMENT_TYPES, by_extension, help_text

__all__ = ["OPERATIONS", "build_parser", "operations_of", "type_main", "type_usage"]

# The engine's verbs that are operations (``cad_server.engine.cli.VERBS``), and the attribute of the
# parsed arguments each names its source by.
_ENGINE_SOURCES = {"export": "source", "snapshot": "document", "inspect": "document"}


def _urdf_parser(prog: str) -> argparse.ArgumentParser:
    """``cad urdf validate``'s parser, an ADAPTER's: ``--packages NAME=PATH`` repeats, a key/value map no
    signature derives (``cad_server._internal.cli_from_function``)."""
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST
    from cad_server._internal.cli_parser import parser as command_parser

    parser = command_parser(prog, description="Check one URDF robot description for conformance.")
    parser.add_argument("path", metavar="PATH", type=Path, help="The .urdf file to validate.")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as blocking.")
    parser.add_argument("--packages", action="append", default=[], metavar="NAME=PATH",
                        help="Resolve package://NAME/... mesh URIs against PATH. Repeatable.")
    parser.add_argument("--verbose", action="store_true", help="Narrate the target on stderr.")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="Print the result as one JSON line on stdout instead of human lines.")
    return parser


def _urdf_validate(argv: list[str], prog: str) -> int:
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST, call_verb

    parser = _typed(_urdf_parser(prog), "urdf", "validate", "path")
    parser.checks.append(lambda parsed: _refused_value(package_map, parsed.packages))  # type: ignore[attr-defined]
    args = parser.parse_args(argv)
    return call_verb(("cad.urdf", "validate"),
                     lambda validate: validate(args.path, strict=bool(args.strict), packages=package_map(args.packages),
                                         verbose=bool(args.verbose)),
                     prog=prog, as_json=bool(getattr(args, JSON_FLAG_DEST)), verbose=bool(args.verbose))


def package_map(entries: Sequence[str]) -> "dict[str, Path] | None":
    """``NAME=PATH`` pairs as the map ``cad.urdf.validate`` takes, or None for no roots; ``ArgumentRefused``
    (a ``ValueError``) naming ``--packages`` for one that is no such pair."""
    if not entries:
        return None
    from cad._internal.refused import ArgumentRefused

    roots: dict[str, Path] = {}
    for entry in entries:
        name, separator, raw = str(entry).partition("=")
        if not separator or not name.strip() or not raw.strip():
            raise ArgumentRefused(f"--packages expects NAME=PATH, got {entry!r}")
        roots[name.strip()] = Path(raw.strip()).expanduser()
    return roots


def _refused_value(check: Callable[..., object], *args: object) -> None:
    """``check(*args)``, an argument's own check, with the value it refuses by name (``ArgumentRefused``) the
    command line's failure (``invalid_argument``), said before anything runs."""
    from cad._internal.refused import ArgumentRefused
    from cad_server._internal.cli_errors import Failure

    try:
        check(*args)
    except ArgumentRefused as refused:
        raise Failure(str(refused), "invalid_argument") from None


def _generated(document_type: str, operation: str) -> Callable[[list[str], str], int]:
    """An operation whose options are its function's signature (``cad_server._internal.cli_from_function``)."""

    def run(argv: list[str], prog: str) -> int:
        return _checked(document_type, (f"cad.{document_type}", operation), argv, prog)

    return run


def _engine(verb: str, document_type: str) -> Callable[[list[str], str], int]:
    """An operation that is one of the engine's verbs, run for a source of this type."""

    def run(argv: list[str], prog: str) -> int:
        from cad_server.engine.cli import VERBS, answered, parser_for

        parser = _typed(parser_for(verb, prog, document_type=document_type), document_type, verb, _ENGINE_SOURCES[verb])
        return answered(VERBS[verb][2], parser.parse_args(argv), prog)

    return run


# --- a 3D type's manufacturing check, and a DXF's: build123d's for a B-rep and a DXF, trimesh's for a mesh ---


def pull_value(argv: list[str]) -> list[str]:
    """``--pull -z`` as ``--pull=-z``: argparse reads a value that starts with a dash as an option."""
    out: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--pull" and index + 1 < len(argv) and argv[index + 1].startswith("-"):
            out.append(f"--pull={argv[index + 1]}")
            index += 2
            continue
        out.append(token)
        index += 1
    return out


#: The exit status of a manufacturing check that did not judge what it was asked to (``_verdict``).
NOT_CHECKED = 3
# What a check's failure is not checked for, by the type that raised it, where it carries no ``reason`` of
# its own (the engine's errors do, from the release that gave them one).
_UNCHECKED = (("cad.engine.api", "Stopped", "engine_stopped"), ("cad.engine.api", "EngineError", "engine_failed"))


def _mistake(failure: Any, *, prog: str, as_json: bool) -> int:
    """The command line's mistake said by a manufacturing check, and its exit status (2): as every command
    says one (``cli_errors.write``), its ``--json`` document with ``"status": "usage"`` -- so each answer of the
    command, a result's, a check that did not run to its end and this, holds its state in the one field."""
    import json

    from cad_server._internal import cli_errors

    if not as_json:
        return cli_errors.write(failure, prog=prog, as_json=False)
    print(json.dumps({**cli_errors.document(failure), "status": "usage"}, separators=(",", ":")), flush=True)
    return failure.status


def _stated(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """A manufacturing check's ``parser``, whose ``--json`` document of a command line it refuses -- an option
    it does not take, a source of another type, a file that is not there -- says its state too (``_mistake``)."""
    said = parser.fail  # type: ignore[attr-defined]

    def fail(failure: Any, *, as_json: bool) -> None:
        if as_json:
            parser.exit(_mistake(failure, prog=parser.prog, as_json=True))
        said(failure, as_json=False)

    parser.fail = fail  # type: ignore[attr-defined]
    return parser


def _verdict(invoke: Callable[[], object], *, prog: str, as_json: bool, source: str) -> int:
    """A manufacturing check run and said, and its exit status, which is its state: 0 ``ok``, 1 ``failed``
    (the part: an error finding, or with ``--strict`` a warning), 3 ``not_checked`` -- the result's own
    (a source that does not read, a family not measured), or the check did not run to its end: the engine
    stopped, cancelled it or lost its worker, its environment gave no answer, it crashed. Never 1 for those:
    1 says the part fails. Under ``--json`` such a failure is the contract's document with ``"status":
    "not_checked"`` and its ``reason`` -- the engine's own (``error.reason``) where it gives one --; without,
    one line on stderr (``<prog>: NOT CHECKED (<reason>): <its words>``: no part failed, so nothing there says
    FAILED, and no frame of the command's is named) and ``NOT CHECKED <source>: <reason>`` on stdout. The
    command line's mistake (a value refused by name, a document the engine does not hold) stays exit 2, its
    ``--json`` document's ``status`` ``usage`` (``_mistake``)."""
    import json

    from cad_server._internal import cli_errors
    from cad_server._internal.cli_from_function import _report_crash, result_lines, result_payload

    try:
        result = invoke()
    except Exception as error:  # noqa: BLE001 - the CLI boundary: report, do not traceback
        _report_crash(error)
        failure = cli_errors.classify(error)
        if failure.status == cli_errors.USAGE:
            return _mistake(failure, prog=prog, as_json=as_json)
        reason = getattr(error, "reason", None)
        if not isinstance(reason, str) or not reason:
            reason = next((code for module, name, code in _UNCHECKED
                           if any(kind.__module__ == module and kind.__name__ == name for kind in type(error).__mro__)),
                          failure.reason)
        if as_json:
            print(json.dumps({**cli_errors.document(failure), "status": "not_checked", "reason": reason},
                             separators=(",", ":")), flush=True)
        else:
            # What stopped it, in its own words; a failure of no class the command knows says its type too.
            unknown = reason == "failed" and not type(error).__module__.startswith("cad_server.")
            words = f"{type(error).__name__}: {failure}" if unknown else str(failure)
            print(f"{prog}: NOT CHECKED ({reason}): {words}", file=sys.stderr, flush=True)
            print(f"NOT CHECKED {source}: {reason}", flush=True)
        return NOT_CHECKED
    lines = [json.dumps(result_payload(result), separators=(",", ":"))] if as_json else result_lines(result)
    try:
        for line in lines:
            print(line)
    except OSError as error:  # the answer not written: its own output failed (``cad_server.cli._output_failed``)
        if isinstance(error, BlockingIOError):
            raise
        from cad_server.cli import _output_failed

        return _output_failed(error, sys.stdout, prog)
    return {"ok": 0, "failed": 1}.get(getattr(result, "status", ""), NOT_CHECKED)


def _dfm(document_type: str) -> Callable[[list[str], str], int]:
    """``cad <type> dfm``: the library's manufacturing check (``cad.<type>.dfm``), its ``--process`` the
    type's -- cnc, sheet, molding or printing for a B-rep, printing for a mesh, sheet for a DXF.
    A B-rep's (a model, an xbf, a STEP) is asked of the engine, which measures it in the kernel process that
    holds the document (``cad.engine.api.check``). Where the engine measures nothing (none to reach, another
    release's), and for a DXF and a mesh, it runs here when this environment holds the type's integration
    (build123d for a B-rep and a DXF, trimesh for a mesh), else in the environment that holds it
    (``cad_server._internal.integration_env``), its options refused here first, before one is made. An xbf or a model given no ``--process`` is checked for the one
    its parts declare: the options every process shares are refused here, the rest in the integration once
    it has read the document, a refusal there said as one here (``integration_env.Refused``: exit 2). A STEP
    keeps no process, so one given none is refused here."""

    def run(argv: list[str], prog: str) -> int:
        from cad_server._internal import integration_env

        argv = pull_value(argv)
        refused = _exact_only(document_type, argv)
        if refused is not None:
            # Molding, CNC and sheet on a mesh: refused with the reason and the check to run instead, whatever else
            # is given -- another process's flags (``--pull``, ``--axes``) are not this mistake's to name.
            from cad._internal.manufacturing import options
            from cad._internal.refused import ArgumentRefused
            from cad_server._internal import cli_errors

            try:
                options(document_type, refused, {})
            except ArgumentRefused as error:
                return _mistake(cli_errors.classify(error), prog=prog, as_json="--json" in argv)
        target = (f"cad.{document_type}", "dfm")
        integration = DOCUMENT_TYPES[document_type].operation("dfm").integration
        if integration_env.carries(integration):
            return _checked_here(document_type, target, argv, prog)
        return _checked_elsewhere(document_type, target, integration, argv, prog)

    return run


def _interference_parser(document_type: str, prog: str) -> argparse.ArgumentParser:
    """``cad <type> interference``'s parser, an ADAPTER's: ``--fit`` repeats and takes two values, a pair
    no signature derives a flag for (``cad_server._internal.cli_from_function``), ``--sweep`` takes a name and
    two values, the library's ``{name: (from, to)}``, and ``--pose`` is read as snapshot's is."""
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST
    from cad_server._internal.cli_parser import parser as command_parser

    entry = DOCUMENT_TYPES[document_type]
    parser = command_parser(prog, description=entry.operation("interference").summary)
    parser.add_argument("document", metavar="ID" if not entry.has_file else "FILE",
                        help="the model's document id (cad run SCRIPT.py prints it)" if not entry.has_file
                        else f"the {entry.suffix} file")
    parser.add_argument("--pose", action="append", default=[], metavar="POSE",
                        help="a pose to check at beside as built, as snapshot's --pose takes one: a mechanism "
                             "state's name, a configuration sequence at a time of it (walk@0.6), or joint and "
                             "coupling values as JSON ('{\"elbow\": 45}'). Repeatable: the check takes the poses "
                             "it is given, and chooses none")
    parser.add_argument("--sweep", action="append", default=[], nargs=3, metavar=("JOINT", "FROM", "TO"),
                        help="a joint or a coupling (which moves the joints it couples) run from one value to "
                             "another, checked at a pose every --step and at the end, after the --pose poses: each "
                             "pair that shares volume says the runs of the sweep it does over (elbow 15 to 30)")
    parser.add_argument("--step", type=float, metavar="STEP",
                        help="the sweep's step: degrees for a turn, millimetres for a slide (default 1)")
    parser.add_argument("--fit", action="append", default=[], nargs=2, metavar=("A", "B"),
                        help="two parts meant to share volume (a press-fit pin, a bearing in its bore), each a "
                             "ref or a glob: their overlap is listed as a fit and is no overlap to fix. Repeatable")
    parser.add_argument("--min-volume", type=float, metavar="MM3",
                        help="a shared volume at or below this is none (default 0.001: the rounding along a face "
                             "where two parts touch)")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="Print the result as one JSON line on stdout instead of human lines.")
    return parser


def _interference(document_type: str) -> Callable[[list[str], str], int]:
    """``cad <type> interference``: the library's interference check (``cad.<type>.interference``), asked of
    the engine, which measures it in a checks process; this command holds no kernel and needs none. Its
    ``--fit`` takes two values a time, which no signature derives a flag for, so
    its parser is an adapter's; its exit status is a check's (``_verdict``): 0 clear, 1 parts share volume,
    3 none found but a pair unmeasured, 2 an option refused by name."""

    def run(argv: list[str], prog: str) -> int:
        from cad_server._internal.cli_from_function import JSON_FLAG_DEST

        args = _typed(_interference_parser(document_type, prog), document_type, "interference",
                      "document").parse_args(argv)

        def checked() -> Any:
            import importlib

            from cad._internal.refused import ArgumentRefused
            from cad.engine import snapshot

            # A pose as the command line writes one, read as snapshot's --pose is (a name, NAME@SECONDS, or JSON).
            try:
                poses = [snapshot.parse_pose(pose) for pose in args.pose]
            except snapshot.SnapshotRefused as refused:
                raise ArgumentRefused(str(refused)) from None
            # A sweep as the library takes one, {name: (from, to)}: more than one, or a value that is no number,
            # is refused by name.
            if len(args.sweep) > 1:
                raise ArgumentRefused("--sweep is one joint or coupling a check (a coupling moves the joints it "
                                      "couples), not " + " and ".join(name for name, _from, _to in args.sweep))
            sweep = None
            for name, *ends in args.sweep:
                try:
                    sweep = {name: tuple(float(end) for end in ends)}
                except ValueError:
                    raise ArgumentRefused(f"--sweep {name} runs between two numbers, not {' '.join(ends)}") from None
            function = getattr(importlib.import_module(f"cad.{document_type}"), "interference")
            return function(args.document, poses=poses, sweep=sweep, step=args.step,
                            fits=[tuple(fit) for fit in args.fit], min_volume=args.min_volume)

        return _verdict(checked, prog=prog, as_json=bool(getattr(args, JSON_FLAG_DEST)), source=str(args.document))

    return run


def _checked_here(document_type: str, target: tuple[str, str], argv: list[str], prog: str) -> int:
    """The check run in this process, which holds its integration: the library's function, called as the
    command calls it (``_command``: its refusals name the flags), its exit status the check's (``_verdict``)."""
    from cad_server._internal.cli_from_function import (JSON_FLAG_DEST, _call_arguments, _explicit_option_dests,
                                                        _verb, generated_parser)

    parser = _stated(_present(_typed(generated_parser(target, prog=prog), document_type, target[1],
                                     _first_parameter(target))))
    parsed = parser.parse_args(argv)
    function = _verb(target)
    positional, keywords = _call_arguments(function, parsed, explicit_keywords=_explicit_option_dests(parser, argv))
    return _verdict(lambda: function(*positional, _command=True, **keywords), prog=prog,
                    as_json=bool(getattr(parsed, JSON_FLAG_DEST)), source=str(positional[0]))


def _exact_only(document_type: str, argv: list[str]) -> str | None:
    """The process ``--process`` names (its last, as argparse reads it) where it is one a mesh type is never checked
    for (molding, CNC and sheet are judged on exact geometry), else None -- a B-rep's, a DXF's, a help asked for."""
    from cad._internal.manufacturing import BREP_TYPES, CUT_TYPES, PROCESSES, processes_for

    if document_type in (*BREP_TYPES, *CUT_TYPES) or "-h" in argv or "--help" in argv:
        return None
    named = None
    for index, token in enumerate(argv):
        if token == "--process" and index + 1 < len(argv):
            named = argv[index + 1]
        elif token.startswith("--process="):
            named = token.partition("=")[2]
    return named if named in PROCESSES and named not in processes_for(document_type) else None


def _checked_elsewhere(document_type: str, target: tuple[str, str], integration: str, argv: list[str],
                       prog: str) -> int:
    from cad._internal.manufacturing import BREP_TYPES, default_printer, options, through_engine
    from cad.results import CheckFinding, CheckResult
    from cad_server._internal import integration_env
    from cad_server._internal.cli_from_function import (JSON_FLAG_DEST, _call_arguments, _explicit_option_dests,
                                                        _verb, generated_parser)

    parser = _stated(_typed(generated_parser(target, prog=prog), document_type, target[1], "source"))
    parsed = parser.parse_args(argv)
    positional, keywords = _call_arguments(_verb(target), parsed, explicit_keywords=_explicit_option_dests(parser, argv))

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    def measured() -> CheckResult:
        given = {name: value for name, value in keywords.items() if name not in ("process", "candidates", "strict")}
        # No --process on a model or an xbf: the shared options are refused here, the process's in the
        # integration, which reads the document, takes its parts' declared process and resolves the rest for it;
        # what it refuses comes back with its reason (``integration_env.Refused``), the command line's mistake.
        process = keywords.get("process")
        options(document_type, process, given, candidates=bool(keywords.get("candidates")),
                printer_snapshot=default_printer(document_type, process, given))
        if document_type in BREP_TYPES:
            # A B-rep's check is the engine's, measured where it holds the document. Only where it measured
            # nothing -- none to reach, another release's -- is it this environment's to send elsewhere.
            found = through_engine(document_type, positional[0], keywords.get("process"), given,
                                   bool(keywords.get("candidates")), bool(keywords.get("strict")))
            if found is not None:
                return found
        python = integration_env.environment(integration, said)
        found = integration_env.call(python, document_type, target[1], [str(value) for value in positional],
                                     {**keywords, "_command": True})
        return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                           findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                           summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {},
                           status=str(found.get("status") or ""), reason=found.get("reason"))

    return _verdict(measured, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)), source=str(positional[0]))


# --- a B-rep type's stress study: read by the kernel, meshed by netgen, solved by CalculiX ------------------


def _solve(document_type: str) -> Callable[[list[str], str], int]:
    """``cad <type> solve SOURCE [--study STUDY --out DIR]``: the library's stress study
    (``cad.<type>.solve``), run here when this environment holds the kernel, netgen and CalculiX, else in the
    environment of ``cad[build123d,calculix,netgen]`` (``cad_server._internal.integration_env``), its options refused
    here first, before one is made."""

    def run(argv: list[str], prog: str) -> int:
        from cad._internal.fea.operation import INTEGRATION
        from cad_server._internal import integration_env
        from cad_server._internal.cli_from_function import _verb, generated_parser, run_cli

        target = (f"cad.{document_type}", "solve")
        if integration_env.carries(INTEGRATION):
            parser = _typed(generated_parser(target, prog=prog), document_type, "solve", "source")
            return run_cli(_verb(target), argv, prog=prog, parser=parser)
        return _solve_elsewhere(document_type, target, INTEGRATION, argv, prog)

    return run


def _solve_elsewhere(document_type: str, target: tuple[str, str], integration: str, argv: list[str], prog: str) -> int:
    from cad._internal.fea.operation import options
    from cad.results import FeaResult
    from cad_server._internal import integration_env
    from cad_server._internal.cli_from_function import (JSON_FLAG_DEST, _call_arguments, _explicit_option_dests,
                                                        _verb, emit, generated_parser)

    parser = _typed(generated_parser(target, prog=prog), document_type, target[1], "source")
    parsed = parser.parse_args(argv)
    positional, keywords = _call_arguments(_verb(target), parsed, explicit_keywords=_explicit_option_dests(parser, argv))

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    def studied() -> FeaResult:
        options(study=keywords.get("study"), out=keywords.get("out"), occurrence=keywords.get("occurrence"),
                deck=bool(keywords.get("deck")), paraview=bool(keywords.get("paraview")))
        python = integration_env.environment(integration, said)
        # Paths as absolute text: the runner's process reads them as the command would, in this folder; a model's
        # document id as it is.
        plain = {name: str(Path(value).expanduser().resolve()) if isinstance(value, Path) else value
                 for name, value in keywords.items()}
        sources = [str(value) if document_type == "model" else str(Path(value).expanduser().resolve())
                   for value in positional]
        found = integration_env.call(python, document_type, target[1], sources, plain)
        return FeaResult.from_data(found)

    return emit(studied, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)),
                verbose=bool(getattr(parsed, "verbose", False)), verbose_hint=True)


# --- the joint stops of a document with a mechanism: read, meshed and swept by the kernel ---------------------


def _ranges(document_type: str) -> Callable[[list[str], str], int]:
    """``cad <type> ranges SOURCE [--step S] [--clearance MM] [--joint NAME]``: the library's joint stops (``cad.<type>.ranges``),
    run here when this environment holds the kernel, else in the installation's base, which does
    (``cad_server._internal.integration_env``), its options refused here first."""

    def run(argv: list[str], prog: str) -> int:
        from cad._internal.ranges import INTEGRATION, RESOLUTION, StopsResult, options
        from cad.results import CheckFinding, CheckResult
        from cad_server._internal import integration_env
        from cad_server._internal.cli_from_function import (JSON_FLAG_DEST, _call_arguments, _explicit_option_dests,
                                                            _verb, emit, generated_parser, run_cli)

        target = (f"cad.{document_type}", "ranges")
        parser = _typed(generated_parser(target, prog=prog), document_type, "ranges", "source")
        if integration_env.carries(INTEGRATION):
            return run_cli(_verb(target), argv, prog=prog, parser=parser)
        parsed = parser.parse_args(argv)
        positional, keywords = _call_arguments(_verb(target), parsed,
                                               explicit_keywords=_explicit_option_dests(parser, argv))

        def said(line: str) -> None:
            print(f"{prog}: {line}", file=sys.stderr, flush=True)

        def swept() -> CheckResult:
            options(step=keywords.get("step", 1.0), clearance=keywords.get("clearance", RESOLUTION),
                    joint=tuple(keywords.get("joint") or ()))
            python = integration_env.environment(INTEGRATION, said)
            sources = [str(value) if document_type == "model" else str(Path(value).expanduser().resolve())
                       for value in positional]
            found = integration_env.call(python, document_type, "ranges", sources, keywords)
            return StopsResult(ok=bool(found["ok"]), path=Path(found["path"]),
                               findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                               summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})

        return emit(swept, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)),
                    verbose=bool(getattr(parsed, "verbose", False)), verbose_hint=False)

    return run


# --- the KiCad board's own operations: the kicad integration's, and the library's summary ---------------


def _board_parser(prog: str, operation: str) -> argparse.ArgumentParser:
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST
    from cad_server._internal.cli_parser import parser as command_parser

    descriptions = {
        "export": "Write a saved KiCad board's fabrication, assembly or 3D output with KiCad's kicad-cli, headless, "
                  "into a folder.",
        "inspect": "What a saved KiCad board holds: its format, thickness, size, layers, parts and nets.",
    }
    parser = command_parser(prog, description=descriptions[operation])
    parser.add_argument("board", metavar="BOARD", type=Path, help="the .kicad_pcb (its .kicad_pro beside it)")
    if operation == "export":
        from cad.kicad._export import EXPORTS

        parser.add_argument("--to", required=True, choices=EXPORTS,
                            help="what to write: gerbers and drill (a folder of files), pos (placement CSV), bom (the "
                                 "schematic's parts CSV), step and glb (3D), odb (ODB++ zip), ipc2581, pdf (a front and "
                                 "a back fabrication drawing) or dxf (the outline and holes)")
        parser.add_argument("-o", "--out", required=True, type=Path, metavar="DIR",
                            help="the folder to write into, made when missing")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="print the answer as one JSON line on stdout")
    return parser


def _runs_kicad_here() -> bool:
    """Whether this process runs KiCad itself (``CAD_KICAD_CLI`` names one, or kicode is installed here);
    else a board's DRC, a schematic's ERC and their exports run in the environment of ``cad[kicad]``."""
    from cad.kicad._program import carried

    return carried()


def _kicad_elsewhere(document_type: str, operation: str, args: list, kwargs: dict, prog: str) -> dict:
    """``cad.<document_type>.<operation>`` run in the environment of ``cad[kicad]``, made first when it is not."""
    from cad_server._internal import integration_env

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    return integration_env.call(integration_env.environment("kicad", said), document_type, operation, args, kwargs)


def _kicad_rules(document_type: str, operation: str) -> Callable[[list[str], str], int]:
    """A KiCad file's rules check (a board's ``drc``, a schematic's ``erc``), the kicad integration's: run here
    when this process runs KiCad, else in the environment of ``cad[kicad]``, its file refused here first."""

    def run(argv: list[str], prog: str) -> int:
        target = (f"cad.{document_type}", operation)
        if _runs_kicad_here():
            return _checked(document_type, target, argv, prog)
        from cad.results import CheckFinding, CheckResult
        from cad_server._internal.cli_from_function import JSON_FLAG_DEST, emit, generated_parser

        parsed = _typed(generated_parser(target, prog=prog), document_type, operation,
                        _first_parameter(target)).parse_args(argv)
        source = vars(parsed)[_first_parameter(target)]

        def checked() -> CheckResult:
            found = _kicad_elsewhere(document_type, operation, [str(Path(source).expanduser().resolve())], {}, prog)
            return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                               findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                               summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})

        return emit(checked, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)), verbose_hint=False)

    return run


def _omega_checked(operation: str) -> Callable[[list[str], str], int]:
    """A GSL model's operation (``validate``, ``export``), the omega integration's: its options its function's
    signature, run here where this environment holds omega-core (a checkout's), else in the environment of
    ``cad[omega]``, made on first need, its file refused here first. An export to an STL or a 3MF from there is
    written there as a GLB and converted here, by the engine's mesh export."""

    def run(argv: list[str], prog: str) -> int:
        from cad_server._internal.cli_from_function import (JSON_FLAG_DEST, _call_arguments, _explicit_option_dests,
                                                            _verb, emit, generated_parser)

        target = ("cad.gsl", operation)
        verb = _verb(target)
        parser = _present(_typed(generated_parser(target, prog=prog), "gsl", operation, _first_parameter(target)))
        parsed = parser.parse_args(argv)
        positional, keywords = _call_arguments(verb, parsed, explicit_keywords=_explicit_option_dests(parser, argv))
        positional = [value for value in positional if value is not None]
        return emit(lambda: _omega_result(operation, positional, keywords, prog), prog=prog,
                    as_json=bool(getattr(parsed, JSON_FLAG_DEST)), verbose=bool(getattr(parsed, "verbose", False)))

    return run


def _omega_result(operation: str, positional: list[Any], keywords: dict[str, Any], prog: str) -> Any:
    """``cad.gsl.<operation>(*positional, **keywords)``: here where this environment holds omega-core, else in
    ``cad[omega]``'s environment (an export to an STL or a 3MF written there as a GLB, converted here)."""
    import tempfile

    from cad.results import CheckFinding, CheckResult
    from cad_server._internal import integration_env

    if integration_env.carries("omega"):
        import cad.gsl

        return getattr(cad.gsl, operation)(*positional, **keywords)

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    def asked(arguments: list[Any]) -> CheckResult:
        found = integration_env.call(integration_env.environment("omega", said), "gsl", operation,
                                     [str(Path(value).expanduser().resolve()) for value in arguments], keywords)
        return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                           findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                           summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})

    out = Path(positional[1]) if operation == "export" and len(positional) > 1 else None
    if out is None or out.suffix.lower() not in (".stl", ".3mf"):
        return asked(positional)
    from cad.gsl import converted

    with tempfile.TemporaryDirectory(prefix="cad-gsl-") as folder:
        return converted(asked([positional[0], Path(folder) / f"{Path(positional[0]).stem}.glb"]), out)


def _passed_on_parser(document_type: str, operation: str, prog: str) -> argparse.ArgumentParser:
    """The parser of an operation that is its tool's own command line (``Operation.command``): every word is the
    tool's, so none is read as an option of cad's -- the parser takes no prefix character a word may start with,
    and no ``--help`` of its own, which is the tool's too."""
    from cad_server._internal.cli_parser import parser as command_parser

    found = DOCUMENT_TYPES[document_type].operation(operation)
    parser = command_parser(prog, description=f"{found.summary}. Its words are `{found.command}`'s, passed on as "
                                              f"they are: `{prog} --help` is `{found.command} --help`.",
                            prefix_chars="\0", add_help=False)
    parser.add_argument("arguments", nargs="*", metavar="ARG", help=f"`{found.command}`'s own")
    return parser


def _passed_on(document_type: str, operation: str) -> Callable[[list[str], str], int]:
    """``cad <type> <operation> ARGS`` for an operation that is its integration's own command line
    (``Operation.command``: ``cad gsl skill ARGS`` is ``gsl skill ARGS``): run by the integration's runner of its
    commands (``cad.<integration>._command``, as ``cad run`` runs one) with this environment's Python where it
    holds the integration, else with the Python of the integration's environment, made on first need
    (``integration_env``, as a GSL model's ``validate`` makes it). Its arguments, stdin, stdout, stderr and exit
    code are the tool's; an environment that cannot be made, or holds no such tool, is said in one line."""

    def run(argv: list[str], prog: str) -> int:
        import subprocess

        from cad._internal.integrations import INTEGRATIONS as RUNNABLE
        from cad.registry import INTEGRATIONS
        from cad_server._internal import cli_errors, integration_env

        found = DOCUMENT_TYPES[document_type].operation(operation)
        words = _passed_on_parser(document_type, operation, prog).parse_args(argv).arguments
        integration = INTEGRATIONS[found.integration]
        runner = RUNNABLE[integration.extra].runner

        def said(line: str) -> None:
            print(f"{prog}: {line}", file=sys.stderr, flush=True)

        try:
            python = (sys.executable if integration_env.carries(integration.name)
                      else integration_env.environment(integration.name, said))
        except Exception as error:  # noqa: BLE001 - the CLI boundary: said in one line, as validate says it
            return cli_errors.write(cli_errors.classify(error), prog=prog, as_json=False)
        sys.stdout.flush()
        try:
            child = subprocess.Popen([python, "-P", "-m", runner, "--prog", prog, *found.command.split(), *words])
        except OSError as error:
            said(f"cannot run {python}: {error.strerror or error}")
            return cli_errors.FAILED
        while True:
            try:
                return child.wait()
            except KeyboardInterrupt:  # the tool was interrupted too: its exit code is the command's
                continue

    return run


def _gsl_snapshot_parser(prog: str) -> argparse.ArgumentParser:
    from cad_server.engine.cli import parser_for

    parser = parser_for("snapshot", prog, document_type="gsl")
    parser.add_argument("--define", action="append", default=[], metavar="NAME=NUMBER",
                        help="a value for one of the model's top-level names, as name=number (r=6.5); repeat it for "
                             "several")
    parser.add_argument("--depth", type=int, metavar="N",
                        help="the mesher's octree depth (gsl's own is 9); one more halves the cell and takes about "
                             "four times as long")
    return parser


def _gsl_snapshot(argv: list[str], prog: str) -> int:
    """``cad gsl snapshot``: the model's checked mesh (``cad gsl export``'s, as a GLB named for the model, in a
    folder of its own) drawn by the engine's verb as a GLB's still is; a mesh that does not pass is drawn nowhere,
    its findings said as ``validate`` says them."""
    import tempfile

    from cad_server._internal.cli_from_function import emit
    from cad_server.engine.cli import VERBS, answered

    args = _typed(_gsl_snapshot_parser(prog), "gsl", "snapshot", "document").parse_args(argv)
    keywords = {"define": tuple(args.define), "depth": args.depth}
    del args.define, args.depth
    if args.document is None:
        return _failed(bool(args.json), prog, "a GSL model's still is of its own mesh: name the .gsl to draw (with "
                                              "--job, it is drawn in place of every job's input)", "invalid_argument")
    model = Path(args.document).expanduser().resolve()
    with tempfile.TemporaryDirectory(prefix="cad-gsl-") as folder:
        result = _omega_result("export", [model, Path(folder) / f"{model.stem}.glb"], keywords, prog)
        if not result.ok:
            return emit(lambda: result, prog=prog, as_json=bool(args.json), verbose=False)
        args.document = str(Path(folder) / f"{model.stem}.glb")
        return answered(VERBS["snapshot"][2], args, prog)


def _first_parameter(target: tuple[str, str]) -> str:
    import inspect

    from cad_server._internal.cli_from_function import _verb

    return next(iter(inspect.signature(_verb(target)).parameters))


def _checked(document_type: str, target: tuple[str, str], argv: list[str], prog: str) -> int:
    """A generated operation's run: its file, the function's first parameter as the parser read it (wherever
    it stands among the options: ``--urdf robot.urdf robot.srdf``), refused when it is another type's, and each
    file its options name refused when it is not there (``_present``)."""
    from cad_server._internal.cli_from_function import _verb, generated_parser, run_cli

    parser = _present(_typed(generated_parser(target, prog=prog), document_type, target[1], _first_parameter(target)))
    return run_cli(_verb(target), argv, prog=prog, parser=parser)


def _present(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """A generated operation's ``parser`` (``cli_from_function``) with the check that each file one of its
    options names is there -- a ``Path`` option of a check is a file it reads (``cad srdf validate --urdf
    robot.urdf``) --, a file that is not there being the command line's failure (``not_found``), as the
    operation's own file is (``_typed``), said before anything runs. Only a generated parser's: a hand-written
    one's ``Path`` may be a folder to write (``cad kicad_pcb export -o DIR``)."""
    from cad_server._internal.cli_errors import Failure

    named = [action for action in parser._actions if action.option_strings and action.type is Path]  # noqa: SLF001

    def check(parsed: argparse.Namespace) -> None:
        for action in named:
            given = getattr(parsed, action.dest, None)
            if given is not None and not os.path.exists(os.path.expanduser(str(given))):
                raise Failure(f"{max(action.option_strings, key=len)} {given}: no such file", "not_found")

    if named:
        parser.checks.append(check)  # type: ignore[attr-defined]
    return parser


def _answer(as_json: bool, payload: dict, lines: list[str]) -> int:
    import json

    if as_json:
        print(json.dumps(payload, separators=(",", ":")))
    else:
        print("\n".join(lines))
    return 0


def _failed(as_json: bool, prog: str, words: str, reason: str = "failed") -> int:
    """A failure said by the contract (``cli_errors.write``): its words, the status its ``reason`` sets."""
    from cad_server._internal.cli_errors import Failure, write

    return write(Failure(words, reason), prog=prog, as_json=as_json)


def _kicad_export(document_type: str) -> Callable[[list[str], str], int]:
    """A KiCad file's export (``--to KIND -o DIR``), the kicad integration's: run here when this process runs
    KiCad, else in the environment of ``cad[kicad]``."""

    def run(argv: list[str], prog: str) -> int:
        from cad_server._internal.cli_from_function import JSON_FLAG_DEST

        parser = _board_parser if document_type == "kicad_pcb" else _schematic_parser
        named = "board" if document_type == "kicad_pcb" else "schematic"
        args = _typed(parser(prog, "export"), document_type, "export", named).parse_args(argv)
        given = getattr(args, named)
        as_json = bool(getattr(args, JSON_FLAG_DEST))
        source, out = Path(given).expanduser().resolve(), Path(args.out).expanduser().resolve()
        try:
            if _runs_kicad_here():
                import importlib

                done = importlib.import_module(f"cad.{document_type}").export(source, args.to, out)
                written, warnings = [str(path) for path in done.written], list(done.warnings)
            else:
                from cad_server._internal.integration_env import Failed

                try:
                    found = _kicad_elsewhere(document_type, "export", [str(source), args.to, str(out)], {}, prog)
                except Failed as error:
                    raise RuntimeError(str(error)) from None
                written = [str(path) for path in found.get("written") or ()]
                warnings = list(found.get("warnings") or ())
        except (RuntimeError, OSError, ValueError) as error:
            return _failed(as_json, prog, str(error))
        for line in warnings:
            print(f"{prog}: warning: {line}", file=sys.stderr)
        return _answer(as_json, {"ok": True, "to": args.to, "written": written, "warnings": warnings},
                       [f"wrote {path}" for path in written])

    return run


def _board_inspect(argv: list[str], prog: str) -> int:
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST

    args = _typed(_board_parser(prog, "inspect"), "kicad_pcb", "inspect", "board").parse_args(argv)
    as_json = bool(getattr(args, JSON_FLAG_DEST))
    if not args.board.is_file():
        return _failed(as_json, prog, f"no board {args.board}", "not_found")
    from cad.kicad_pcb import inspect

    try:
        board = inspect(args.board)
    except (OSError, ValueError) as error:
        return _failed(as_json, prog, f"{type(error).__name__}: {error}")
    size = board.get("size")
    counts = board.get("counts") or {}
    lines = [f"{board['file']}: KiCad {board['format'].get('generator_version') or board['format'].get('version')}"
             + (f", {size[0]:g} x {size[1]:g} mm" if size else "")
             + (f", {board['thickness']:g} mm thick" if board.get("thickness") else ""),
             "counts: " + ", ".join(f"{name} {value}" for name, value in counts.items()),
             "copper: " + ", ".join(board["layers"].get("copper") or [])]
    lines.append("parts:")
    lines += [f"  {part['ref']:<8} {part['value']}  {part['side']}  at {part['at'][0]:g}, {part['at'][1]:g}"
              for part in board.get("parts") or []]
    lines.append("nets:")
    lines += [f"  {net['name']:<12} {net['pads']} pads, {net['tracks']} tracks, {net['vias']} vias, {net['zones']} zones"
              for net in board.get("nets") or []]
    return _answer(as_json, board, lines)


# --- the KiCad schematic's own operations: the kicad integration's, the library's summary and still -----


def _schematic_parser(prog: str, operation: str) -> argparse.ArgumentParser:
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST
    from cad_server._internal.cli_parser import parser as command_parser

    if operation == "snapshot":
        from cad_server.engine.cli import parser_for

        parser = parser_for("snapshot", prog)
        parser.add_argument("--sheet", metavar="PATH",
                            help="the sheet to draw, by its path: / (the root, the default), /Power/; the same as "
                                 "--display '{\"sheet\": PATH}'")
        parser.add_argument("--border", action="store_true",
                            help="draw KiCad's page as printed: the page's edge and the drawing sheet's frame (off by "
                                 "default; the title block is drawn unless --display '{\"title\": false}')")
        return parser
    descriptions = {
        "export": "Write a saved KiCad schematic's outputs with KiCad's kicad-cli, headless, into a folder: a pdf of "
                  "every sheet, an svg per sheet, the netlist (the board imports it) or a BOM.",
        "inspect": "What a saved KiCad schematic holds: its sheets, parts and nets, read from its project's root; "
                   "with REF, what that reference names (#U3, #U3.7, #net:VBUS, #sheet:/Power/, #wire:<uuid>).",
    }
    parser = command_parser(prog, description=descriptions[operation])
    parser.add_argument("schematic", metavar="SCHEMATIC", type=Path,
                        help="the .kicad_sch (any sheet of its project: the whole hierarchy is read)")
    if operation == "export":
        from cad.kicad._schematic import EXPORTS

        parser.add_argument("--to", required=True, choices=EXPORTS, help="what to write: " + ", ".join(EXPORTS))
        parser.add_argument("-o", "--out", required=True, type=Path, metavar="DIR",
                            help="the folder to write into, made when missing")
    else:
        parser.add_argument("ref", metavar="REF", nargs="?", help="a reference to resolve: #U3, #U3.7, #net:GND")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="print the answer as one JSON line on stdout")
    return parser


def _schematic_inspect(argv: list[str], prog: str) -> int:
    from cad_server._internal.cli_from_function import JSON_FLAG_DEST

    args = _typed(_schematic_parser(prog, "inspect"), "kicad_sch", "inspect", "schematic").parse_args(argv)
    as_json = bool(getattr(args, JSON_FLAG_DEST))
    if not args.schematic.is_file():
        return _failed(as_json, prog, f"no schematic {args.schematic}", "not_found")
    from cad.kicad_sch import inspect

    try:
        found = inspect(args.schematic, args.ref)
    except (OSError, ValueError) as error:
        return _failed(as_json, prog, f"{type(error).__name__}: {error}")
    counts = found["counts"]
    lines = [f"{found['file']}: KiCad {found['format'].get('generator') or found['format'].get('version')}"
             + (f", in {found['root']}'s hierarchy" if found["root"] != found["file"] else ""),
             "counts: " + ", ".join(f"{name} {value}" for name, value in counts.items()), "sheets:"]
    lines += [f"  {sheet['path']:<16} page {sheet['page']:<4} {sheet['file']}  {sheet['symbols']} symbols"
              for sheet in found["sheets"]]
    lines.append("parts:")
    lines += [f"  {part['ref']:<8} {part['value']}  {part['footprint'] or '(no footprint)'}  on {part['sheet']}"
              for part in found["parts"]]
    lines.append("nets:")
    lines += [f"  {net['name']:<20} {', '.join(net['pins'])}" for net in found["nets"]]
    lines += [f"warning: {warning}" for warning in found["warnings"]]
    if "resolved" in found:
        import json

        lines.append(f"{args.ref}: {json.dumps(found['resolved'])}")
    return _answer(as_json, found, lines)


def _display_object(given: str | None, prog: str, as_json: bool, shape: str, *, mode: bool = False) -> dict | int:
    """A snapshot's ``--display`` as the object a flag of the type's folds into: its JSON, or the JSON file it
    names, or (``mode``: a board's) a mode's name; a failure's exit status when it is none of them. Refused as
    the snapshot refuses its own (``cad.engine.snapshot``): a file that is not there, and JSON that does not
    read, are the command line's, said before anything renders."""
    import json

    given = (given or "").strip()
    if mode and given and not given.startswith("{") and not given.endswith(".json"):
        return {"mode": given}
    if given.endswith(".json") and not Path(given).expanduser().is_file():
        return _failed(as_json, prog, f"--display {given}: no such file", "not_found")
    try:
        if given.endswith(".json"):
            given = Path(given).expanduser().read_text(encoding="utf-8")
        display = json.loads(given) if given else {}
    except (OSError, ValueError) as error:  # a JSON error, or a file that cannot be read as text
        return _failed(as_json, prog, f"--display is not JSON: {error}", "invalid_argument")
    if not isinstance(display, dict):
        return _failed(as_json, prog, f"--display is {shape}", "invalid_argument")
    return display


def _schematic_snapshot(argv: list[str], prog: str) -> int:
    """``cad kicad_sch snapshot``: the engine's verb, ``--sheet`` and ``--border`` folded into its display."""
    import json

    from cad_server.engine.cli import VERBS, answered

    args = _typed(_schematic_parser(prog, "snapshot"), "kicad_sch", "snapshot", "document").parse_args(argv)
    sheet, border = args.sheet, args.border
    del args.sheet, args.border
    if sheet is not None or border:
        display = _display_object(args.display, prog, bool(args.json),
                                  "a schematic's display object: {sheet, border, title}")
        if isinstance(display, int):
            return display
        display.update({**({"sheet": sheet} if sheet is not None else {}), **({"border": True} if border else {})})
        args.display = json.dumps(display)
    return answered(VERBS["snapshot"][2], args, prog)


def _board_snapshot_parser(prog: str) -> argparse.ArgumentParser:
    from cad_server.engine.cli import parser_for

    parser = parser_for("snapshot", prog, document_type="kicad_pcb")
    parser.add_argument("--window", metavar="X0,Y0,X1,Y1",
                        help="draw only this box of the board, filling the picture: two opposite corners in the "
                             "board's millimetres as KiCad shows them (y down; the box board.area(x0, y0, x1, y1) and "
                             "#@x10y5..x20y15 name), e.g. --window 40,60,80,90 (--window=-10,5,20,30 when the first is negative). With --width alone the height follows "
                             "the box's shape (and the width with --height alone); the same as --display "
                             "'{\"window\": [X0, Y0, X1, Y1]}'. Takes no --camera")
    return parser


def window_value(text: str) -> list[float]:
    """``--window X0,Y0,X1,Y1``: four numbers, the box in the board's millimetres; ``ValueError`` saying the form."""
    import math

    parts = [part.strip() for part in str(text).split(",")]
    try:
        numbers = [float(part) for part in parts] if len(parts) == 4 else None
    except ValueError:
        numbers = None
    if numbers is None or not all(math.isfinite(number) for number in numbers):
        raise ValueError(f"--window is X0,Y0,X1,Y1, four numbers in the board's millimetres (y down), e.g. "
                         f"40,60,80,90; not {text!r}")
    if numbers[0] == numbers[2] or numbers[1] == numbers[3]:
        raise ValueError(f"--window {text} has no area: its corners share an x or a y")
    return numbers


def _board_snapshot(argv: list[str], prog: str) -> int:
    """``cad kicad_pcb snapshot``: the engine's verb, ``--window`` folded into its display, and the picture's
    other side, when one is given alone, following the window's shape."""
    import json

    from cad_server.engine.cli import VERBS, answered

    args = _typed(_board_snapshot_parser(prog), "kicad_pcb", "snapshot", "document").parse_args(argv)
    window = args.window
    del args.window
    if window is not None:
        try:
            box = window_value(window)
        except ValueError as error:
            return _failed(bool(args.json), prog, str(error), "invalid_argument")
        if args.camera is not None:
            return _failed(bool(args.json), prog, "--window frames the still, so it takes no --camera: give one or "
                                                  "the other", "invalid_argument")
        display = _display_object(args.display, prog, bool(args.json),
                                  "a board's mode or its display object: {mode, side, layers, ..., window}", mode=True)
        if isinstance(display, int):
            return display
        display["window"] = box
        args.display = json.dumps(display)
        across, down = abs(box[2] - box[0]), abs(box[3] - box[1])
        if args.size_profile is None and (args.width is None) != (args.height is None):
            if args.height is None:
                args.height = max(16, round(args.width * down / across))
            else:
                args.width = max(16, round(args.height * across / down))
    return answered(VERBS["snapshot"][2], args, prog)


# A type's operations its own code runs, in place of the engine's verb of that name.
_OWN: dict[tuple[str, str], Callable[[list[str], str], int]] = {
    ("kicad_pcb", "drc"): _kicad_rules("kicad_pcb", "drc"),
    ("kicad_pcb", "export"): _kicad_export("kicad_pcb"),
    ("kicad_pcb", "inspect"): _board_inspect,
    ("kicad_pcb", "snapshot"): _board_snapshot,
    ("kicad_sch", "erc"): _kicad_rules("kicad_sch", "erc"),
    ("kicad_sch", "export"): _kicad_export("kicad_sch"),
    ("kicad_sch", "inspect"): _schematic_inspect,
    ("kicad_sch", "snapshot"): _schematic_snapshot,
    ("gsl", "validate"): _omega_checked("validate"),
    ("gsl", "export"): _omega_checked("export"),
    ("gsl", "snapshot"): _gsl_snapshot,
}


#: ``(type, operation) -> run(argv, prog)``: what each type implements, its registry entry's operations.
OPERATIONS: dict[tuple[str, str], Callable[[list[str], str], int]] = {}
for _entry in DOCUMENT_TYPES.values():
    for _name in _entry.operation_names:
        if (_entry.id, _name) in _OWN:
            OPERATIONS[(_entry.id, _name)] = _OWN[(_entry.id, _name)]
        elif _name in _ENGINE_SOURCES:
            OPERATIONS[(_entry.id, _name)] = _engine(_name, _entry.id)
        elif _name == "dfm" and getattr(_entry.operation(_name), "family", None) == "manufacturing":
            OPERATIONS[(_entry.id, _name)] = _dfm(_entry.id)
        elif _name == "interference":
            OPERATIONS[(_entry.id, _name)] = _interference(_entry.id)
        elif _name == "solve" and getattr(_entry.operation(_name), "integration", None) == "calculix":
            OPERATIONS[(_entry.id, _name)] = _solve(_entry.id)
        elif _name == "ranges":
            OPERATIONS[(_entry.id, _name)] = _ranges(_entry.id)
        elif (_entry.id, _name) == ("urdf", "validate"):
            OPERATIONS[(_entry.id, _name)] = _urdf_validate
        elif _entry.operation(_name).command:
            OPERATIONS[(_entry.id, _name)] = _passed_on(_entry.id, _name)
        else:
            OPERATIONS[(_entry.id, _name)] = _generated(_entry.id, _name)
del _entry, _name


def build_parser(document_type: str, operation: str, prog: str | None = None) -> argparse.ArgumentParser:
    """The parser of ``cad <type> <operation>``: its options, exactly as the command parses them."""
    prog = prog or f"cad {document_type} {operation}"
    if (document_type, operation) not in OPERATIONS:
        raise KeyError(f"cad {document_type} has no operation {operation!r}")
    if (document_type, operation) in (("kicad_pcb", "drc"), ("kicad_sch", "erc"), ("gsl", "export")):
        from cad_server._internal.cli_from_function import generated_parser

        return generated_parser((f"cad.{document_type}", operation), prog=prog)
    if document_type == "kicad_pcb" and operation in ("export", "inspect"):
        return _board_parser(prog, operation)
    if (document_type, operation) == ("kicad_pcb", "snapshot"):
        return _board_snapshot_parser(prog)
    if (document_type, operation) == ("gsl", "snapshot"):
        return _gsl_snapshot_parser(prog)
    if DOCUMENT_TYPES[document_type].operation(operation).command:
        return _passed_on_parser(document_type, operation, prog)
    if document_type == "kicad_sch":
        return _schematic_parser(prog, operation)
    if operation in _ENGINE_SOURCES:
        from cad_server.engine.cli import parser_for

        return parser_for(operation, prog, document_type=document_type)
    if document_type == "urdf":
        return _urdf_parser(prog)
    if operation == "interference":
        return _interference_parser(document_type, prog)
    from cad_server._internal.cli_from_function import generated_parser

    return generated_parser((f"cad.{document_type}", operation), prog=prog)


def operations_of(document_type: str) -> tuple[str, ...]:
    """The operations ``cad <type>`` takes, in the fixed order."""
    return tuple(name for name in DOCUMENT_TYPES[document_type].operation_names if (document_type, name) in OPERATIONS)


def _typed(parser: argparse.ArgumentParser, document_type: str, operation: str, attribute: str) -> argparse.ArgumentParser:
    """``parser`` (the command's, ``cad_server._internal.cli_parser``) with the check that the source it reads
    as ``attribute`` is the type's and is there (``_refuse_other_type``): a source of another type, and a file
    that is not there, are the command line's failures, said the same for every type before anything runs."""

    def check(parsed: argparse.Namespace) -> None:
        source = getattr(parsed, attribute, None)
        if source is not None:
            _refuse_other_type(document_type, operation, str(source))

    parser.checks.append(check)  # type: ignore[attr-defined]
    return parser


def _refuse_other_type(document_type: str, operation: str, source: str) -> None:
    """A source of another type, refused by name before anything runs (``Failure``, ``wrong_type``): a file
    of another type or of no type, a model's document id given to a file's type, a file given to ``model``;
    and a file of the type's that is not there (``not_found``), whichever the type."""
    from cad.engine.addresses import parts
    from cad.engine.ids import is_id
    from cad_server._internal.cli_errors import Failure

    def use(other: str) -> str:
        return f": use cad {other} {operation}" if (other, operation) in OPERATIONS else \
            f"; cad {other} takes {', '.join(operations_of(other))}"

    given = parts(source)[0]  # a FILE#REF's file, a path that holds a '#' itself (project#1/part.step) whole
    entry = DOCUMENT_TYPES[document_type]
    if is_id(given):
        if entry.has_file:
            raise Failure(f"{source} is a model's document id, not a {entry.suffix} file{use('model')}", "wrong_type")
        return
    script = given.partition("::")[0]
    if script.lower().endswith(".py"):
        # A model's script where its document is wanted: what builds the document, and what takes it.
        import shlex

        then = (f", which cad model {operation} takes" if ("model", operation) in OPERATIONS else "")
        raise Failure(f"{source} is a model's script, not {'a document id' if not entry.has_file else f'a {document_type} file'}"
                      f": `cad run {shlex.quote(script)}` builds its models and prints each one's id{then}", "wrong_type")
    suffix = Path(given).suffix
    found = by_extension(suffix) if suffix else None
    if found is not None and found.id != document_type:
        raise Failure(f"{source} is a {found.id}, not a {document_type}{use(found.id)}", "wrong_type")
    if not entry.has_file:
        raise Failure(f"cad model takes a model's document id (cad run SCRIPT.py prints it), not {source!r}",
                      "wrong_type")
    if found is None:
        from cad.registry import INTEGRATIONS

        # A tool's own file that is no document type (a MuJoCo model's .xml): its integration's command takes it.
        owner = next((item for item in INTEGRATIONS.values() if suffix.lower() in item.files), None)
        raise Failure(f"{source} is not a {document_type} file: cad {document_type} takes "
                      f"{' or '.join(entry.extensions)}"
                      + (f" (cad {owner.name} {owner.operation_names[0]} takes {' and '.join(owner.files)})"
                         if owner is not None else ""), "wrong_type")
    if not os.path.exists(os.path.expanduser(given)):
        raise Failure(f"no such file: {source}", "not_found")


def type_usage(document_type: str) -> str:
    """``cad <type> --help``: the type and its operations, from the registry."""
    what = "FILE" if DOCUMENT_TYPES[document_type].has_file else "ID"
    return (f"usage: cad {document_type} <operation> {what} [options]\n\n{help_text(document_type)}\n\n"
            f"Run 'cad {document_type} <operation> --help' for an operation's options.\n")


def type_main(document_type: str, argv: Sequence[str] | None = None, prog: str | None = None) -> int:
    """``cad <type> <operation> ...``: one operation of one type."""
    argv = list(sys.argv[1:] if argv is None else argv)
    prog = prog or f"cad {document_type}"
    if argv[:1] and argv[0] in {"-h", "--help", "help"}:
        sys.stdout.write(type_usage(document_type))
        return 0
    if not argv:
        return _no_operation(prog, document_type, f"cad {document_type} needs an operation", argv, usage=True)
    operation, rest = argv[0], argv[1:]
    run = OPERATIONS.get((document_type, operation))
    if run is None:
        from cad_server._internal.cli_parser import suggest

        close = suggest(operation, operations_of(document_type))
        return _no_operation(prog, document_type, f"cad {document_type} has no operation {operation!r}"
                             + (f" (did you mean {close!r}?)" if close else "")
                             + f"; it has {', '.join(operations_of(document_type))}; 'cad {document_type} --help' "
                               "says what each does", rest)
    return run(rest, f"{prog} {operation}")


def _no_operation(prog: str, document_type: str, problem: str, argv: list[str], *, usage: bool = False) -> int:
    """A type's command line that names none of its operations: the command line's failure (``usage``), said
    as an unknown command is (``cad_server.cli._unknown``) -- under ``--json`` its JSON document alone, else
    its line on stderr, the type's help after it only for a command line that names no operation at all
    (``usage``), never after one it does not have."""
    from cad_server._internal.cli_errors import Failure, wants_json, write

    if wants_json(argv) or not usage:
        return write(Failure(problem, "usage"), prog=prog, as_json=wants_json(argv))
    sys.stderr.write(f"{prog}: {problem}\n\n" + type_usage(document_type))
    return 2
