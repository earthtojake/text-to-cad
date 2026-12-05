"""What each document type does for the ``cad`` command's verbs: ``OPERATIONS``, every type's operation as a runner
of its command line, from the registry.

The verbs (``cad export SRC DST``, ``cad inspect FILE``, ``cad snapshot``, ``cad dfm``, ``cad fea``:
``cad._cli.verbs``) read a file's type from its suffix and hand its command line to the runner of what that
type does for them (``cad.registry.operation_for``). Each operation has one result shape: ``export`` says the files it
wrote; ``dfm``, ``interference``, ``solve``, ``ranges`` and ``validate`` their findings (each with a severity, a code
and a location; ``--json`` the ``cad.results.CheckResult``). A type's own options live with the type.

A B-rep type's ``interference`` (``xbf``, ``step``; ``cad inspect FILE --interference``) is the check that no two parts
of the document share volume: ``cad inspect arm.xbf --interference --pose open --fit pin base``. It is measured from
the file by the document's reader's kernel process, else in a process of the kernel's environment this command holds
to a check's limits (``cad._internal.interference``, ``cad._engine.api.check``); its own environment holds no kernel.

A 3D type's ``dfm`` (``xbf``, ``step``, ``stl``, ``threemf``, ``glb``) is the manufacturing
check, and a DXF's the check of a sheet's cut file: ``cad dfm part.step --process molding --pull -z``,
``cad dfm arm.xbf --process printing --candidates``, ``cad dfm cut.dxf``. A B-rep's (an xbf,
a STEP) and a DXF's are the build123d integration's, for cnc, sheet, molding or printing (a DXF: sheet); a
mesh's (STL, 3MF, GLB) the trimesh integration's, for printing (molding, CNC and sheet are judged on exact
geometry: a mesh asked for one is refused with the check to run instead). A B-rep's is measured from the file (a
model's, its ``.xbf``) by the document's reader's kernel process, else by this command in a process of the kernel's
environment, and the result kept for the same bytes answers the next check of them. A DXF's and a mesh's run here when this
environment holds its integration, else in the environment that does -- for build123d the installation's
base, for trimesh the one made for ``cad[trimesh]`` (``cad._envs.integration_env``) --
and a call refused there is the command line's mistake as it is here (exit 2). The check's exit status is
its state (``_verdict``): 0 ok, 1 failed (an error, or with ``--strict`` a warning), 3 not checked -- nothing
was judged, or not all of it: a source that does not read or holds no solid, a family that could not be
measured, a measuring process stopped at a limit or lost, a check that crashed -- and 2 the command line's
mistake, as ever.
A B-rep type's ``solve`` (``xbf``, ``step``; ``cad fea``) is the stress study: ``cad fea part.step`` lists the parts,
the pairs that touch and a part's faces a study names, and ``cad fea part.step --study study.json --out DIR`` solves
it, writing its results into DIR; it runs here when this environment holds the kernel, netgen and CalculiX, else in
the environment of ``cad[build123d,calculix,netgen]``. Their ``ranges`` (``cad inspect FILE --ranges``) sweeps each
joint of the document's mechanism against its parts' surfaces and says where each stops (``cad inspect arm.step
--ranges``, ``cad inspect arm.xbf --ranges --step 0.5 --json``), writing nothing; it runs in the document's reader's
kernel process, and with no reader here when this environment holds the kernel, else in the installation's base,
which does. A KiCad file's ``export``, and KiCad's own checks of
one (``cad kicad drc``, ``cad kicad erc``: the kicad integration's, ``cad._cli.integrations``, run by the
runners here), are the kicad integration's, run the same way: here when this process runs KiCad itself
(``CAD_KICAD_CLI``, or kicode installed here), else in the environment of ``cad[kicad]``.

A source that is not there is refused by name before anything runs (``no such file: part.stl``: ``not_found``), a
check of the operation's parser (``_typed``), so it is the command line's failure with ``--json`` and without
(``cad._cli.errors``). An ``xbf``'s file is the ``.xbf`` a model is saved as, as it is the
library's: ``cad inspect arm.xbf`` reads the file, and the library's functions tell an id from the file
themselves.

Dispatch stays lazy: the library's verbs and the checks import when an operation runs, never for ``--help``.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from cad.registry import DOCUMENT_TYPES, by_extension, help_text

__all__ = ["OPERATIONS", "build_parser", "flagged", "kicad_export", "kicad_rules", "operations_of", "source_word"]

# The engine's verbs that are operations (``cad._cli.engine_verbs.VERBS``), and the attribute of the
# parsed arguments each names its source by.
_ENGINE_SOURCES = {"export": "source", "snapshot": "document", "inspect": "document"}

def source_word(document_type: str) -> str:
    """What a type's runner takes, as a usage line says it: ``FILE``, or for ``xbf`` a document id or its
    saved file."""
    entry = DOCUMENT_TYPES[document_type]
    return f"FILE{entry.suffix}" if entry.held else "FILE"


def _urdf_parser(prog: str) -> argparse.ArgumentParser:
    """``cad inspect robot.urdf``'s parser, an ADAPTER's: ``--packages NAME=PATH`` repeats, a key/value map no
    signature derives (``cad._cli.from_function``)."""
    from cad._cli.from_function import JSON_FLAG_DEST
    from cad._cli.parser import parser as command_parser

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
    from cad._cli.from_function import JSON_FLAG_DEST, call_verb

    parser = _typed(_urdf_parser(prog), "urdf", "validate", "path")
    parser.checks.append(lambda parsed: _refused_value(package_map, parsed.packages))  # type: ignore[attr-defined]
    args = parser.parse_args(argv)
    return call_verb(("cad.urdf", "validate"),
                     lambda validate: validate(args.path, strict=bool(args.strict), packages=package_map(args.packages),
                                         verbose=bool(args.verbose)),
                     prog=prog, as_json=bool(getattr(args, JSON_FLAG_DEST)), verbose=bool(args.verbose))


def _gsl_validate(argv: list[str], prog: str) -> int:
    """``cad inspect part.gsl``: a GSL model's check (``cad.gsl.validate``), the omega integration's, run here where
    this environment holds it, else in the environment of ``cad[omega]`` (made on first need, refused by name on a
    platform omega-core has no build for), as an integration's own check runs (``cad._cli.integrations``). The check
    keeps the mesh that passes in the cache, where the viewer finds it (``cad.gsl._kept``)."""
    from cad._envs import integration_env

    target = ("cad.gsl", "validate")
    if integration_env.carries("omega"):
        return _checked("gsl", target, argv, prog)
    from cad._cli.from_function import JSON_FLAG_DEST, _call_arguments, _explicit_option_dests, _verb, emit, \
        generated_parser
    from cad.gsl import _made

    parser = _present(_typed(generated_parser(target, prog=prog), "gsl", "validate", _first_parameter(target)))
    parsed = parser.parse_args(argv)
    positional, keywords = _call_arguments(_verb(target), parsed, explicit_keywords=_explicit_option_dests(parser, argv))
    as_json = bool(getattr(parsed, JSON_FLAG_DEST))
    try:  # refused by name on a platform omega-core has no build for, before any making starts
        python = _gsl_environment(_told(prog))
    except _made.Unavailable as error:
        return _failed(as_json, prog, str(error))
    return emit(lambda: _gsl_elsewhere(python, positional, keywords), prog=prog, as_json=as_json,
                verbose=bool(getattr(parsed, "verbose", False)))


def _told(prog: str) -> Callable[[str], None]:
    """A line said on stderr as the command ``prog``'s."""
    return lambda line: print(f"{prog}: {line}", file=sys.stderr, flush=True)


def _gsl_environment(told: Callable[[str], None]) -> str:
    """The Python of ``cad[omega]``'s environment, made on first need, each line of its making said to ``told``;
    ``cad.gsl._made.Unavailable`` in one line where omega-core has no build for this platform (before any making
    starts) or the environment cannot be made."""
    from cad._envs import base, extras, integration_env
    from cad.gsl._made import Unavailable

    try:
        extras.supported(["omega"], base.Installation.here().arch)
        return integration_env.environment("omega", told)
    except (base.Refused, integration_env.Failed) as error:
        raise Unavailable(str(error)) from None


def _gsl_elsewhere(python: str, positional: Sequence[Any], keywords: dict[str, Any]) -> Any:
    """``cad.gsl.validate`` run by ``python`` (the omega integration's environment), its answer as a
    ``cad.results.CheckResult``; ``cad.gsl._made.Unavailable`` where it gave none."""
    from cad._envs import integration_env
    from cad.gsl._made import Unavailable
    from cad.results import CheckFinding, CheckResult

    try:
        found = integration_env.call(python, "gsl", "validate",
                                     [str(Path(value).expanduser().resolve()) for value in positional],
                                     {name: str(Path(value).expanduser().resolve()) if isinstance(value, Path) else value
                                      for name, value in keywords.items()})
    except integration_env.Failed as error:
        raise Unavailable(str(error)) from None
    return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                       findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                       summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})


def _gsl_check(path: Path, told: Callable[[str], None]) -> Any:
    """A GSL model's check as ``cad inspect`` runs it: here where this environment holds omega-core, else in
    ``cad[omega]``'s environment (``_gsl_environment``)."""
    from cad._envs import integration_env

    if integration_env.carries("omega"):
        from cad.gsl._check import validate

        return validate(path)
    return _gsl_elsewhere(_gsl_environment(told), [path], {})


def _gsl_engine(verb: str) -> Callable[[list[str], str], int]:
    """``cad export part.gsl DST`` and ``cad snapshot part.gsl OUT.png``: the engine's verb of a mesh file, run on
    the model's kept mesh, checked first where the model changed since and refused where it fails its check
    (``cad.gsl._made``)."""

    def run(argv: list[str], prog: str) -> int:
        from cad._cli.engine_verbs import VERBS, Failed, answered, parser_for

        parser = _typed(parser_for(verb, prog, document_type="gsl"), "gsl", verb, _ENGINE_SOURCES[verb])

        def meshed(parsed: argparse.Namespace, prog: str) -> int:
            from cad.gsl import _made

            source = getattr(parsed, _ENGINE_SOURCES[verb])
            if source is None:  # a snapshot's --job with no SRC: each job's input as it is
                return VERBS[verb][2](parsed, prog)
            try:
                _made.mesh(source, _told(prog), _gsl_check)  # the check run as cad inspect runs it, said as ours
                if verb == "export":
                    return _gsl_export(parsed, source)
                with _made.staged(source, _told(prog)) as glb:
                    setattr(parsed, _ENGINE_SOURCES[verb], str(glb))
                    return VERBS[verb][2](parsed, prog)
            except (_made.CheckFailed, _made.Unavailable) as error:
                raise Failed(str(error)) from None

        return answered(meshed, parser.parse_args(argv), prog)

    return run


def _gsl_export(args: argparse.Namespace, source: str) -> int:
    """``cad export part.gsl DST``: the kept mesh written to DST (``cad.gsl._made.export``); with ``--json``, what
    was written, its source the model."""
    import json

    from cad._cli.engine_verbs import Failed, _refusal
    from cad._internal.verbs import one_file
    from cad._engine import api
    from cad._engine import said as _said
    from cad._engine.addresses import key
    from cad._engine.export import ExportRefused
    from cad.gsl import _made

    try:
        for destination in args.destinations:
            one_file(destination, getattr(args, "as_", None))
        rows = _made.export(source, *args.destinations, log=lambda text: print(text, file=sys.stderr))
    except (ExportRefused, ValueError) as error:
        raise _refusal(error) from None
    except api.EngineError as error:
        raise Failed(str(error)) from None
    if args.json:
        print(json.dumps({"ok": True, "source": str(key(source)),
                          "files": [{"path": str(row.path), "kind": row.kind, "bytes": row.bytes, "seconds": row.seconds,
                                     "written": row.written} for row in rows]}))
        return 0
    _said.written(rows, args.destinations)
    return 0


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
    from cad._cli.errors import Failure

    try:
        check(*args)
    except ArgumentRefused as refused:
        raise Failure(str(refused), "invalid_argument") from None


def _generated(document_type: str, operation: str) -> Callable[[list[str], str], int]:
    """An operation whose options are its function's signature (``cad._cli.from_function``)."""

    def run(argv: list[str], prog: str) -> int:
        return _checked(document_type, (f"cad.{document_type}", operation), argv, prog)

    return run


def _engine(verb: str, document_type: str) -> Callable[[list[str], str], int]:
    """An operation that is one of the engine's verbs, run for a source of this type."""

    def run(argv: list[str], prog: str) -> int:
        from cad._cli.engine_verbs import VERBS, answered, parser_for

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
# its own (an ``EngineError`` that gives one says it).
_UNCHECKED = (("cad._engine.api", "Stopped", "engine_stopped"), ("cad._engine.api", "EngineError", "engine_failed"))

# The packages of the server's code, the command's and the viewer's: a failure of a class of theirs is one this command
# knows.
_SERVERS = frozenset({"_cli", "_viewer", "_plugin", "_update", "_telemetry", "_share", "_envs", "_state", "_compat"})


def _mistake(failure: Any, *, prog: str, as_json: bool) -> int:
    """The command line's mistake said by a manufacturing check, and its exit status (2): as every command
    says one (``cli_errors.write``), its ``--json`` document with ``"status": "usage"`` -- so each answer of the
    command, a result's, a check that did not run to its end and this, holds its state in the one field."""
    import json

    from cad._cli import errors as cli_errors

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
    (a source that does not read, a family not measured), or the check did not run to its end: its process
    stopped at a limit or lost, its environment gave no answer, it crashed. Never 1 for those:
    1 says the part fails. Under ``--json`` such a failure is the contract's document with ``"status":
    "not_checked"`` and its ``reason`` -- the error's own (``error.reason``) where it gives one --; without,
    one line on stderr (``<prog>: NOT CHECKED (<reason>): <its words>``: no part failed, so nothing there says
    FAILED, and no frame of the command's is named) and ``NOT CHECKED <source>: <reason>`` on stdout. The
    command line's mistake (a value refused by name, an id that names no document) stays exit 2, its
    ``--json`` document's ``status`` ``usage`` (``_mistake``)."""
    import json

    from cad._cli import errors as cli_errors
    from cad._cli.from_function import _report_crash, result_lines, result_payload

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
            module = type(error).__module__
            ours = module.startswith("cad_server.") or module.startswith("cad._") and module.split(".")[1] in _SERVERS
            unknown = reason == "failed" and not ours
            words = f"{type(error).__name__}: {failure}" if unknown else str(failure)
            print(f"{prog}: NOT CHECKED ({reason}): {words}", file=sys.stderr, flush=True)
            print(f"NOT CHECKED {source}: {reason}", flush=True)
        return NOT_CHECKED
    lines = [json.dumps(result_payload(result), separators=(",", ":"))] if as_json else result_lines(result)
    try:
        for line in lines:
            print(line)
    except OSError as error:  # the answer not written: its own output failed (``cad._cli._output_failed``)
        if isinstance(error, BlockingIOError):
            raise
        from cad._cli import _output_failed

        return _output_failed(error, sys.stdout, prog)
    return {"ok": 0, "failed": 1}.get(getattr(result, "status", ""), NOT_CHECKED)


def _dfm(document_type: str) -> Callable[[list[str], str], int]:
    """``cad dfm FILE``: the library's manufacturing check (``cad.dfm``), its ``--process`` the
    type's -- cnc, sheet, molding or printing for a B-rep, printing for a mesh, sheet for a DXF.
    A B-rep's (a model, an xbf, a STEP) is measured from its file by its document's reader's kernel process, else in
    a process of the kernel's environment, the result kept for the same bytes (``cad._engine.api.check``). A DXF's and a mesh's run here when this
    environment holds the type's integration
    (build123d for a B-rep and a DXF, trimesh for a mesh), else in the environment that holds it
    (``cad._envs.integration_env``), its options refused here first, before one is made. An xbf or a model given no ``--process`` is checked for the one
    its parts declare: the options every process shares are refused here, the rest in the integration once
    it has read the document, a refusal there said as one here (``integration_env.Refused``: exit 2). A STEP
    keeps no process, so one given none is refused here."""

    def run(argv: list[str], prog: str) -> int:
        from cad._envs import integration_env
        from cad._cli.engine_verbs import found_here

        found_here()
        argv = pull_value(argv)
        refused = _exact_only(document_type, argv)
        if refused is not None:
            # Molding, CNC and sheet on a mesh: refused with the reason and the check to run instead, whatever else
            # is given -- another process's flags (``--pull``, ``--axes``) are not this mistake's to name.
            from cad._internal.manufacturing import options
            from cad._internal.refused import ArgumentRefused
            from cad._cli import errors as cli_errors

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


#: The flag of ``cad inspect`` that picks each of its modes (``cad.registry.MODES``), and what it says.
FLAGS = {"interference": ("--interference", "the interference check: which parts share volume, as built and at "
                                            "each --pose"),
         "ranges": ("--ranges", "the joint stops: each joint swept against its parts' surfaces, where it stops each "
                                "way")}


def flagged(parser: argparse.ArgumentParser, mode: str | None) -> argparse.ArgumentParser:
    """``parser`` taking the flag of ``cad inspect``'s ``mode`` too (``--interference``, ``--ranges``), which picked
    it, so its usage and its help are the command's; ``parser`` as it is for no mode."""
    if mode is not None:
        flag, said = FLAGS[mode]
        parser.add_argument(flag, action="store_true", help=said)
    return parser


def _interference_parser(document_type: str, prog: str) -> argparse.ArgumentParser:
    """``cad inspect FILE --interference``'s parser, an ADAPTER's: ``--fit`` repeats and takes two values, a pair
    no signature derives a flag for (``cad._cli.from_function``), ``--sweep`` takes a name and
    two values, the library's ``{name: (from, to)}``, and ``--pose`` is read as snapshot's is."""
    from cad._cli.from_function import JSON_FLAG_DEST
    from cad._cli.parser import parser as command_parser

    entry = DOCUMENT_TYPES[document_type]
    parser = flagged(command_parser(prog, description=entry.operation("interference").summary), "interference")
    parser.add_argument("document", metavar="FILE",
                        help="the .xbf file a model is saved as, checked as the file it is" if entry.held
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
    """``cad inspect FILE --interference``: the library's interference check (``cad.inspect(source,
    interference=True)``), measured from the file by its document's reader's kernel process, else in a process of the
    kernel's environment (``cad._engine.api.check``);
    this command's own environment holds no kernel. Its ``--fit`` takes two values a time, which no signature derives a flag for, so its parser is an
    adapter's; its exit status is a check's (``_verdict``): 0 clear, 1 parts share volume,
    3 none found but a pair unmeasured, 2 an option refused by name."""

    def run(argv: list[str], prog: str) -> int:
        from cad._cli.from_function import JSON_FLAG_DEST
        from cad._cli.engine_verbs import found_here

        found_here()
        args = _typed(_interference_parser(document_type, prog), document_type, "interference",
                      "document").parse_args(argv)

        def checked() -> Any:
            import importlib

            from cad._internal.refused import ArgumentRefused
            from cad._engine import snapshot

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
    from cad._cli.from_function import JSON_FLAG_DEST, _call_arguments, _explicit_option_dests, _verb, generated_parser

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
    from cad._envs import integration_env
    from cad._cli.from_function import JSON_FLAG_DEST, _call_arguments, _explicit_option_dests, _verb, generated_parser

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
            # A B-rep's check is measured from the file in a process of the kernel's environment, or answered from
            # the result kept for the same bytes: never this command's integration environment.
            return through_engine(document_type, positional[0], keywords.get("process"), given,
                                  bool(keywords.get("candidates")), bool(keywords.get("strict")))
        python = integration_env.environment(integration, said)
        found = integration_env.call(python, document_type, target[1], [str(value) for value in positional],
                                     {**keywords, "_command": True})
        return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                           findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                           summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {},
                           status=str(found.get("status") or ""), reason=found.get("reason"))

    return _verdict(measured, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)), source=str(positional[0]))


def _named(source: Any) -> str:
    """A source as the library's runner in another environment takes it (``integration_env.call``): a file's
    path made absolute, as this folder reads it, and a document id its file's path where this command finds it
    (``cad._engine.api.LOCATE``), else as it is."""
    from cad._engine.ids import is_id

    if is_id(str(source)):
        from cad._engine import api
        from cad._cli.engine_verbs import found_here

        found_here()
        located = api._file_or_none(str(source))
        return str(located) if located is not None else str(source)
    return str(Path(source).expanduser().resolve())


# --- a B-rep type's stress study: read by the kernel, meshed by netgen, solved by CalculiX ------------------


def _solve(document_type: str) -> Callable[[list[str], str], int]:
    """``cad fea SOURCE [--study STUDY --out DIR]``: the library's stress study
    (``cad.fea``), run here when this environment holds the kernel, netgen and CalculiX, else in the
    environment of ``cad[build123d,calculix,netgen]`` (``cad._envs.integration_env``), its options refused
    here first, before one is made."""

    def run(argv: list[str], prog: str) -> int:
        from cad._internal.fea.operation import INTEGRATION
        from cad._envs import integration_env
        from cad._cli.from_function import _verb, generated_parser, run_cli

        target = (f"cad.{document_type}", "solve")
        if integration_env.carries(INTEGRATION):
            parser = _typed(generated_parser(target, prog=prog), document_type, "solve", "source")
            return run_cli(_verb(target), argv, prog=prog, parser=parser)
        return _solve_elsewhere(document_type, target, INTEGRATION, argv, prog)

    return run


def _solve_elsewhere(document_type: str, target: tuple[str, str], integration: str, argv: list[str], prog: str) -> int:
    from cad._internal.fea.operation import options
    from cad.results import FeaResult
    from cad._envs import integration_env
    from cad._cli.from_function import (
        JSON_FLAG_DEST,
        _call_arguments,
        _explicit_option_dests,
        _verb,
        emit,
        generated_parser,
    )

    parser = _typed(generated_parser(target, prog=prog), document_type, target[1], "source")
    parsed = parser.parse_args(argv)
    positional, keywords = _call_arguments(_verb(target), parsed, explicit_keywords=_explicit_option_dests(parser, argv))

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    def studied() -> FeaResult:
        options(study=keywords.get("study"), out=keywords.get("out"), occurrence=keywords.get("occurrence"),
                deck=bool(keywords.get("deck")))
        python = integration_env.environment(integration, said)
        # Paths as absolute text: the runner's process reads them as the command would, in this folder; a model's
        # document id as it is.
        plain = {name: str(Path(value).expanduser().resolve()) if isinstance(value, Path) else value
                 for name, value in keywords.items()}
        found = integration_env.call(python, document_type, target[1], [_named(value) for value in positional], plain)
        return FeaResult.from_data(found)

    return emit(studied, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)),
                verbose=bool(getattr(parsed, "verbose", False)), verbose_hint=True)


# --- the joint stops of a document with a mechanism: read, meshed and swept by the kernel ---------------------


def _ranges(document_type: str) -> Callable[[list[str], str], int]:
    """``cad inspect FILE --ranges [--step S] [--clearance MM] [--joint NAME]``: the library's joint stops
    (``cad.inspect(source, ranges=True)``), run by the document's reader's kernel process
    (``cad._engine.api.kernel_operation``); with no reader, here when this environment holds the kernel, else in the
    installation's base, which does (``cad._envs.integration_env``), its options refused here first."""

    def run(argv: list[str], prog: str) -> int:
        from cad._internal.ranges import INTEGRATION, RESOLUTION, StopsResult, options
        from cad._internal.refused import ArgumentRefused
        from cad._engine import api, readers
        from cad.results import CheckFinding, CheckResult
        from cad._envs import integration_env
        from cad._cli.from_function import (
            JSON_FLAG_DEST,
            _call_arguments,
            _explicit_option_dests,
            _verb,
            emit,
            generated_parser,
            run_cli,
        )
        from cad._cli.engine_verbs import found_here

        found_here()
        target = (f"cad.{document_type}", "ranges")
        parser = _typed(flagged(generated_parser(target, prog=prog), "ranges"), document_type, "ranges", "source")
        parsed = parser.parse_args(argv)
        positional, keywords = _call_arguments(_verb(target), parsed,
                                               explicit_keywords=_explicit_option_dests(parser, argv))
        named = [_named(value) for value in positional]
        document = Path(named[0]) if named and Path(named[0]).suffix.lower() in readers.DOCUMENTS else None
        try:
            options(step=keywords.get("step", 1.0), clearance=keywords.get("clearance", RESOLUTION),
                    joint=tuple(keywords.get("joint") or ()))
        except ArgumentRefused:
            document = None  # refused below, as ever, with no reader started for it
        carries = integration_env.carries(INTEGRATION)
        if carries and (document is None or readers.reach(document) is None):
            return run_cli(_verb(target), argv, prog=prog, parser=parser)

        def said(line: str) -> None:
            print(f"{prog}: {line}", file=sys.stderr, flush=True)

        def swept() -> CheckResult:
            options(step=keywords.get("step", 1.0), clearance=keywords.get("clearance", RESOLUTION),
                    joint=tuple(keywords.get("joint") or ()))
            answer = None if document is None else api.kernel_operation(document, document_type, "ranges", named,
                                                                        keywords)
            if answer is not None:
                found = integration_env.answered(answer)
            elif carries:
                found = dataclasses.asdict(_verb(target)(*positional, **keywords))
            else:
                python = integration_env.environment(INTEGRATION, said)
                found = integration_env.call(python, document_type, "ranges", named, keywords)
            return StopsResult(ok=bool(found["ok"]), path=Path(found["path"]),
                               findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                               summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})

        return emit(swept, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)),
                    verbose=bool(getattr(parsed, "verbose", False)), verbose_hint=False)

    return run


# --- the KiCad board's own operation: its export, the kicad integration's ---------------------------------


def _board_parser(prog: str, operation: str) -> argparse.ArgumentParser:
    from cad.kicad._export import EXPORTS
    from cad._cli.from_function import JSON_FLAG_DEST
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog, description="Write a saved KiCad board's fabrication, assembly or 3D output with "
                                              "KiCad's kicad-cli, headless: what DST says, --as naming it where DST "
                                              "cannot.")
    parser.add_argument("board", metavar="BOARD", type=Path, help="the .kicad_pcb (its .kicad_pro beside it)")
    parser.add_argument("dst", metavar="DST",
                        help="where to write it: a .step (or .stp) or a .glb (its 3D), a .dxf (the outline and "
                             "holes), an .xml (IPC-2581) or a .csv (--as pos, the placement, or --as bom); or a "
                             "folder (ending in /, or one that is there: made when missing) or a .zip for the "
                             "Gerbers, the drill files, the ODB++ (a .zip is KiCad's compressed ODB++, a folder "
                             "its tree) or the PDF (a drawing of each side, the back mirrored), --as naming which")
    parser.add_argument("--as", dest="as_", choices=EXPORTS, metavar="KIND",
                        help="what to write, where DST cannot say it: gerbers, drill, odb or pdf into a folder or "
                             "a .zip; pos or bom into a .csv. Given where DST says it (step, glb, dxf, ipc2581), "
                             "the two must agree")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="print the answer as one JSON line on stdout")
    return parser


def _runs_kicad_here() -> bool:
    """Whether this process runs KiCad itself (``CAD_KICAD_CLI`` names one, or kicode is installed here);
    else a board's DRC, a schematic's ERC and their exports run in the environment of ``cad[kicad]``."""
    from cad.kicad._program import carried

    return carried()


def _kicad_elsewhere(owner: str, operation: str, args: list, kwargs: dict, prog: str) -> dict:
    """``cad.<owner>.<operation>`` (``cad.kicad.drc``, ``cad.kicad_pcb``'s export) run in the environment of
    ``cad[kicad]``, made first when it is not."""
    from cad._envs import integration_env

    def said(line: str) -> None:
        print(f"{prog}: {line}", file=sys.stderr, flush=True)

    return integration_env.call(integration_env.environment("kicad", said), owner, operation, args, kwargs)


def kicad_rules(operation: str, refuse: Callable[[str], None]) -> Callable[[list[str], str], int]:
    """KiCad's own check of a file, the kicad integration's (``cad kicad drc BOARD``, ``cad kicad erc SCHEMATIC``:
    ``cad.kicad.drc``, ``cad.kicad.erc``): run here when this process runs KiCad, else in the environment of
    ``cad[kicad]``, its file refused here first (``refuse``: one of another kind, by name; and one that is not there,
    ``not_found``)."""

    def run(argv: list[str], prog: str) -> int:
        target = ("cad.kicad", operation)
        from cad.results import CheckFinding, CheckResult
        from cad._cli.from_function import JSON_FLAG_DEST, emit, generated_parser, run_cli

        parser = generated_parser(target, prog=prog)
        named = _first_parameter(target)

        def check(parsed: argparse.Namespace) -> None:
            source = getattr(parsed, named, None)
            if source is not None:
                refuse(str(source))

        parser.checks.append(check)  # type: ignore[attr-defined]
        if _runs_kicad_here():
            from cad._cli.from_function import _verb

            return run_cli(_verb(target), argv, prog=prog, parser=parser)
        parsed = parser.parse_args(argv)
        source = vars(parsed)[named]

        def checked() -> CheckResult:
            found = _kicad_elsewhere("kicad", operation, [str(Path(source).expanduser().resolve())], {}, prog)
            return CheckResult(ok=bool(found["ok"]), path=Path(found["path"]),
                               findings=tuple(CheckFinding(**finding) for finding in found.get("findings") or ()),
                               summary=str(found.get("summary") or ""), measurements=found.get("measurements") or {})

        return emit(checked, prog=prog, as_json=bool(getattr(parsed, JSON_FLAG_DEST)), verbose_hint=False)

    return run


def _first_parameter(target: tuple[str, str]) -> str:
    import inspect

    from cad._cli.from_function import _verb

    return next(iter(inspect.signature(_verb(target)).parameters))


def _checked(document_type: str, target: tuple[str, str], argv: list[str], prog: str) -> int:
    """A generated operation's run: its file, the function's first parameter as the parser read it (wherever
    it stands among the options: ``--urdf robot.urdf robot.srdf``), refused when it is another type's, and each
    file its options name refused when it is not there (``_present``)."""
    from cad._cli.from_function import _verb, generated_parser, run_cli

    parser = _present(_typed(generated_parser(target, prog=prog), document_type, target[1], _first_parameter(target)))
    return run_cli(_verb(target), argv, prog=prog, parser=parser)


def _present(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """A generated operation's ``parser`` (``cli_from_function``) with the check that each file one of its
    options names is there -- a ``Path`` option of a check is a file it reads (``cad inspect robot.srdf --urdf
    robot.urdf``) --, a file that is not there being the command line's failure (``not_found``), as the
    operation's own file is (``_typed``), said before anything runs. Only a generated parser's: a hand-written
    one's ``Path`` may be a file or a folder to write."""
    from cad._cli.errors import Failure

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
    from cad._cli.errors import Failure, write

    return write(Failure(words, reason), prog=prog, as_json=as_json)


def _kicad_export(document_type: str) -> Callable[[list[str], str], int]:
    """A KiCad file's export (``cad export FILE DST [--as KIND]``), the kicad integration's: where DST says, checked
    before KiCad runs (``cad.kicad._destination.resolve``: a refusal writes nothing); KiCad's export into a folder of
    its own, run here when this process runs KiCad, else in the environment of ``cad[kicad]``; then its files put
    where DST says (``place``)."""

    def run(argv: list[str], prog: str) -> int:
        from cad._internal.refused import ArgumentRefused
        from cad.kicad._destination import place, resolve, scratch
        from cad._cli.from_function import JSON_FLAG_DEST

        parser = _board_parser if document_type == "kicad_pcb" else _schematic_parser
        named = "board" if document_type == "kicad_pcb" else "schematic"
        args = _typed(parser(prog, "export"), document_type, "export", named).parse_args(argv)
        given = getattr(args, named)
        as_json = bool(getattr(args, JSON_FLAG_DEST))
        source = Path(given).expanduser().resolve()
        try:
            plan = resolve(document_type, source, args.dst, args.as_)
        except ArgumentRefused as refused:
            return _failed(as_json, prog, str(refused), "invalid_argument")
        try:
            with scratch() as folder:
                if _runs_kicad_here():
                    import importlib

                    done = importlib.import_module(f"cad.{document_type}").export(source, plan.kind, folder,
                                                                                    **plan.options)
                    written, warnings = list(done.written), list(done.warnings)
                else:
                    from cad._envs.integration_env import Failed

                    try:
                        found = _kicad_elsewhere(document_type, "export", [str(source), plan.kind, folder],
                                                 plan.options, prog)
                    except Failed as error:
                        raise RuntimeError(str(error)) from None
                    written, warnings = list(found.get("written") or ()), list(found.get("warnings") or ())
                placed = [str(path) for path in place(plan, written, folder)]
        except (RuntimeError, OSError, ValueError) as error:
            return _failed(as_json, prog, str(error))
        for line in warnings:
            print(f"{prog}: warning: {line}", file=sys.stderr)
        return _answer(as_json, {"ok": True, "as": plan.kind, "written": placed, "warnings": warnings},
                       [f"wrote {path}" for path in placed])

    return run


# --- the KiCad schematic's own operation: its export, the kicad integration's ----------------------------


def _schematic_parser(prog: str, operation: str) -> argparse.ArgumentParser:
    from cad.kicad._schematic import EXPORTS
    from cad._cli.from_function import JSON_FLAG_DEST
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog, description="Write a saved KiCad schematic's outputs with KiCad's kicad-cli, "
                                              "headless, what DST says: a PDF of every sheet, the netlist (the board "
                                              "imports it), a BOM, or an SVG per sheet.")
    parser.add_argument("schematic", metavar="SCHEMATIC", type=Path,
                        help="the .kicad_sch (any sheet of its project: the whole hierarchy is read)")
    parser.add_argument("dst", metavar="DST",
                        help="where to write it: a .pdf (every sheet), a .net (the netlist) or a .csv (the BOM); "
                             "or a folder (ending in /, or one that is there: made when missing) or a .zip for its "
                             "SVGs, one a sheet")
    parser.add_argument("--as", dest="as_", choices=EXPORTS, metavar="KIND",
                        help="what to write (pdf, svg, netlist or bom): DST says it, and the two must agree")
    parser.add_argument("--json", dest=JSON_FLAG_DEST, action="store_true",
                        help="print the answer as one JSON line on stdout")
    return parser


#: The KiCad files' exports, as ``cad export`` runs them.
kicad_export = {"kicad_pcb": _kicad_export("kicad_pcb"), "kicad_sch": _kicad_export("kicad_sch")}

# A type's operations its own code runs, in place of the engine's verb of that name.
_OWN: dict[tuple[str, str], Callable[[list[str], str], int]] = {
    ("kicad_pcb", "export"): kicad_export["kicad_pcb"],
    ("kicad_sch", "export"): kicad_export["kicad_sch"],
}


#: ``(type, operation) -> run(argv, prog)``: what each type implements, its registry entry's operations.
OPERATIONS: dict[tuple[str, str], Callable[[list[str], str], int]] = {}
for _entry in DOCUMENT_TYPES.values():
    for _name in _entry.operation_names:
        if (_entry.id, _name) in _OWN:
            OPERATIONS[(_entry.id, _name)] = _OWN[(_entry.id, _name)]
        elif _entry.id == "gsl" and _name in ("export", "snapshot"):
            OPERATIONS[(_entry.id, _name)] = _gsl_engine(_name)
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
        elif (_entry.id, _name) == ("gsl", "validate"):
            OPERATIONS[(_entry.id, _name)] = _gsl_validate
        else:
            OPERATIONS[(_entry.id, _name)] = _generated(_entry.id, _name)
del _entry, _name


def build_parser(document_type: str, operation: str, prog: str | None = None) -> argparse.ArgumentParser:
    """The parser of a type's operation, as the verb that runs it parses its command line (``prog``: ``cad
    export``, ...): its options, exactly as the command parses them."""
    prog = prog or f"cad {operation}"
    if (document_type, operation) not in OPERATIONS:
        raise KeyError(f"{document_type} has no operation {operation!r}")
    if document_type == "kicad_pcb":
        return _board_parser(prog, operation)
    if document_type == "kicad_sch":
        return _schematic_parser(prog, operation)
    if operation in _ENGINE_SOURCES:
        from cad._cli.engine_verbs import parser_for

        return parser_for(operation, prog, document_type=document_type)
    if document_type == "urdf":
        return _urdf_parser(prog)
    if operation == "interference":
        return _interference_parser(document_type, prog)
    from cad._cli.from_function import generated_parser

    return flagged(generated_parser((f"cad.{document_type}", operation), prog=prog),
                   "ranges" if operation == "ranges" else None)


def operations_of(document_type: str) -> tuple[str, ...]:
    """The operations a type has a runner of, in the fixed order."""
    return tuple(name for name in DOCUMENT_TYPES[document_type].operation_names if (document_type, name) in OPERATIONS)


def _typed(parser: argparse.ArgumentParser, document_type: str, operation: str, attribute: str) -> argparse.ArgumentParser:
    """``parser`` (the command's, ``cad._cli.parser``) with the check that the source it reads
    as ``attribute`` is the type's and is there (``_refuse_other_type``): a source of another type, and a file
    that is not there, are the command line's failures, said the same for every type before anything runs. A source
    that is a share's link is this computer's copy of it from then on, and refused where it has none
    (``engine.cli.linked``)."""

    def check(parsed: argparse.Namespace) -> None:
        source = getattr(parsed, attribute, None)
        if isinstance(source, str):
            from cad._cli.engine_verbs import linked

            # A share's link: this computer's copy of it, the file it shared or its import's (``engine.cli.linked``).
            source = linked(source)
            setattr(parsed, attribute, source)
        if source is not None:
            _refuse_other_type(document_type, operation, str(source))

    parser.checks.append(check)  # type: ignore[attr-defined]
    return parser


def _refuse_other_type(document_type: str, operation: str, source: str) -> None:
    """A source of another type, refused by name before anything runs (``Failure``, ``wrong_type``): a file
    of another type or of no type, a model's document id given to a file's type, a file given to ``xbf`` but its
    ``.xbf``; and a file of the type's that is not there (``not_found``), whichever the type. The verbs give each
    runner a source of its own type (``cad._cli.verbs``): this holds the runners to it."""
    from cad._engine.addresses import parts
    from cad._engine.ids import is_id
    from cad._cli.errors import Failure

    given = parts(source)[0]  # a FILE#REF's file, a path that holds a '#' itself (project#1/part.step) whole
    entry = DOCUMENT_TYPES[document_type]
    if is_id(given):
        if not entry.held:
            raise Failure(f"{source} is a model's document id, not a {entry.suffix} file", "wrong_type")
        return
    script = given.partition("::")[0]
    if script.lower().endswith(".py"):
        # A model's script where its document is wanted: what builds the document.
        import shlex

        raise Failure(f"{source} is a model's script, not a document: `cad run {shlex.quote(script)}` builds its "
                      "models, writes each one's .xbf and prints each one's id", "wrong_type")
    suffix = Path(given).suffix
    found = by_extension(suffix) if suffix else None
    if found is not None and found.id != document_type:
        raise Failure(f"{source} is a {found.id}, not a {document_type}", "wrong_type")
    if found is None:
        raise Failure(f"{source} is not a {document_type} file: it takes {' or '.join(entry.extensions)}", "wrong_type")
    if not os.path.exists(os.path.expanduser(given)):
        raise Failure(f"no such file: {source}", "not_found")
