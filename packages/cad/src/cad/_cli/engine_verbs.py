"""The engine's verbs as commands -- a thin argparse over the functions of ``api`` -- and
ordinary Python scripts call decorated models explicitly.

    cad run SCRIPT.py                                the models the script explicitly calls
    cad export SRC DST [--as KIND] [--tolerance MM] [--angle DEG] [--zero STATE] [--json]   (the options: a
        model's, an xbf's, a STEP's)
    cad snapshot SRC OUT.png [--display MODE|exploded=A|JSON] [--camera PRESET|az:el|JSON|authored] [--grid]
        [--preview] [--pose NAME|NAME@SECONDS|JSON] [--annotation FILE|JSON|-] [--measurements FILE] [--width N]
        [--height N] [--size-profile P] [--json]
    cad snapshot --job PACKET|JSON|- [SRC] [--out DIR] [the same flags]
    cad server status [--json] | stop [--json]      (``cad._cli.server``, which starts it too)
    cad inspect DOC [REF] [--query Q] [--json]   what a document holds and its build closure, or what a ref names (``refs``)

SRC and DOC are a file or a link: an on-disk CAD file's path, its type by its suffix (``cad._cli.verbs``), a
model's the ``.xbf`` file it is saved as, which ``cad run SCRIPT.py`` prints; or a link. A script is never a
source: no verb imports or builds one. A path is on this computer, and so is a page of this computer's viewer, which
is the file it shows (``linked``); a cad.fun page is a document on cad.fun, and a verb given one runs there
(``cad._cli.remote``, which ``cad._cli.verbs`` hands it to before any verb here reads it): no file of this
computer's stands in for it, and a verb here that is handed one all the same refuses it (``linked``).

The ``cad`` command runs each verb by its name (``parser_for``, ``run``); the engine's own entry,
``python -m cad._cli.engine_verbs VERB ...``, takes the same verbs as subcommands (``main``). A verb's failure
is said once where its command ends (``answered``), by the ``cad`` command's one failure contract
(``cad._cli.errors``): its class sets the exit status with ``--json`` and without -- 2 for
a request refused by name before anything ran, 1 for one that failed --, and under ``--json`` it is
``{"ok": false, "error": ..., "reason": ...}`` on stdout, else its words on stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

from cad._engine import said as _said
from cad._cli.errors import Failure

__all__ = ["VERBS", "Failed", "answered", "build_parser", "linked", "main", "parser_for", "run",
           "inspect_main", "inspect_parser"]


def _source_help(document_type: str | None, generic: str) -> str:
    """What a type's command takes as its source: a file of its own kind (``generic`` for the engine's own
    command, which takes any)."""
    if document_type is None:
        return generic
    from cad.registry import DOCUMENT_TYPES

    entry = DOCUMENT_TYPES[document_type]
    if entry.held:
        return "the .xbf file a model is saved as, read as the file it is"
    return f"the {' or '.join(entry.extensions)} file"


def _meshes(document_type: str | None) -> bool:
    """Whether a type's export is a mesh's, to the other mesh kinds (no tolerance or angle: nothing is meshed)."""
    if document_type is None:
        return False
    from cad.registry import DOCUMENT_TYPES

    return DOCUMENT_TYPES[document_type].view == "mesh"


def _one_destination(parsed: argparse.Namespace) -> None:
    """``cad export`` writes one file, like ``cp``: a second DST is the command line's mistake, said by name."""
    destinations = list(getattr(parsed, "destinations", None) or [])
    if len(destinations) > 1:
        raise Failure(f"cad export writes one file, DST: run it once for each of {', '.join(destinations)}", "usage")


def _export_arguments(export: argparse.ArgumentParser, document_type: str | None = None) -> None:
    export.add_argument("source", metavar="SRC", help=_source_help(
        document_type, "an .xbf, a .step, or a mesh file (.glb, .stl, .3mf), which exports to the other two mesh "
                       "kinds") + _LINKED)
    if hasattr(export, "checks"):
        export.checks.append(_one_destination)
    export.usage = ("%(prog)s SRC DST [--as KIND] [--json]" if _meshes(document_type)
                    else "%(prog)s SRC DST [--as KIND] [--tolerance MM] [--angle DEG] [--zero STATE] [--json]")
    from cad._internal.verbs import MODEL_KINDS

    if _meshes(document_type):
        export.add_argument("destinations", nargs="+", metavar="DST",
                            help="one of the other mesh kinds (.glb, .stl, .3mf), holding what its format carries: "
                                 "one file, named (never a folder)")
        export.add_argument("--as", dest="as_", choices=tuple(MODEL_KINDS), metavar="KIND",
                            help="the kind DST is (glb, stl, 3mf): DST says it, and the two must agree")
        export.add_argument("--json", action="store_true", help="print what was written as JSON")
        return
    export.add_argument("destinations", nargs="+", metavar="DST",
                        help="the file to write, its format by its suffix: .step (or .stp), .glb, .stl, .3mf, .dxf (of "
                             "a planar document), .xbf (a copy of the document, never over its own file), .xml (MJCF, "
                             "its meshes in assets/ beside it) or .urdf (its meshes in meshes/ beside it): one file, "
                             "named (never a folder), the document as its code built it, checked (a DXF's drawing "
                             "too) before it is written: a refused export writes nothing")
    export.add_argument("--as", dest="as_", choices=tuple(MODEL_KINDS), metavar="KIND",
                        help="the kind DST is (step, glb, stl, 3mf, dxf, xbf, mjcf, urdf): DST says it, and the two "
                             "must agree")
    from cad._engine.export import MAX_ANGLE, MIN_ANGLE, MIN_TOLERANCE

    export.add_argument("--tolerance", type=float, metavar="MM",
                        help=f"mesh a .glb, an .stl or a .3mf to within this absolute tolerance, in mm (at least "
                             f"{MIN_TOLERANCE:g}), where it is finer than the viewer's quarter per cent of a part: "
                             "for a print whose fits are finer, or a picture whose curves are: DST a .glb, an .stl or "
                             "a .3mf")
    export.add_argument("--angle", type=float, metavar="DEG",
                        help=f"mesh a .glb, an .stl or a .3mf to within this angular deflection, in degrees ("
                             f"{MIN_ANGLE:g} to {MAX_ANGLE:g}, the viewer's own): small radii drawn in more segments; "
                             "DST a .glb, an .stl or a .3mf")
    export.add_argument("--zero", metavar="STATE",
                        help="take an .xml (MJCF) or a .urdf at this mechanism state: every body posed there and each "
                             "joint's value there its zero, its limits and the other states around it (as built "
                             "without it)")
    export.add_argument("--json", action="store_true",
                        help="print what was written as JSON, a robot description's with what it holds (robot)")


def _status_arguments(status: argparse.ArgumentParser) -> None:
    status.add_argument("--json", action="store_true", help="the viewer's, the workers' and the readers' state as JSON")


def _stop_arguments(stop: argparse.ArgumentParser) -> None:
    stop.add_argument("--workers", action="store_true",
                      help="stop the workers and the documents' readers alone, and leave the viewer running")
    stop.add_argument("--json", action="store_true", help="what was stopped as JSON")


def _inspect_arguments(parser: argparse.ArgumentParser, document_type: str | None = None) -> None:
    parser.add_argument("--query", choices=("summary", "structure", "closure", "geometry", "build"),
                        help="inspect a summary and the closure (the default without REF); the structure: the summary "
                             "without its bounds, volume and masses, so nothing is measured, and the closure; the "
                             "closure alone; geometry (requires REF); or build metadata. Never builds a model or "
                             "meshes a part; a part's volume and box are measured once by the engine and kept for "
                             "its geometry")
    parser.add_argument("--json", action="store_true",
                        help="without REF, the summary (or the structure) and the closure as one JSON object (a "
                             "REF's answer is JSON)")
    parser.add_argument("document", help=_source_help(
        document_type, "an .xbf or a STEP; a GLB says its nodes, meshes and animations") + _LINKED)
    parser.add_argument("ref", nargs="?", help="[FILE#][OWNER/]ELEMENT or [FILE#]OWNER (cad._engine.refs; FILE a "
                                               "file or a link, as the document is): OWNER a "
                                               "part's or an assembly's label, or its occurrence path (hand/finger.2); "
                                               "ELEMENT an element name (f:..., e:..., v:...) or face N (edge, vertex). "
                                               "An element answers what the kernel measures of it, placed where its "
                                               "occurrence stands, and what made it; a part or an assembly its volume, "
                                               "mass and world bounds, a part its placement. Without it: what the document holds (its state, parts, "
                                               "bounds, volume, materials, joints, couplings, states, sequences, animations, "
                                               "parameters and declared files), then its build closure")


# What every verb that takes a document says of it, after the files it takes, in these words alone: a file or a
# link (``linked``).
_OWN_PAGE = "; or a link to a page of this computer's viewer (the link cad viewer prints): the file it shows"
_LINKED = (_OWN_PAGE + "; or a document's link (https://cad.fun/p/<id>): the document on cad.fun, where the command "
           "then runs, as the signed-in account (cad login), and answers here")


# A key as JSON with its double quotes taken out spells one: bare, after an object's opening or a comma.
_BARE_KEY = re.compile(r"[{,]\s*[A-Za-z_][A-Za-z0-9_]*\s*:")


def _unquoted(prog: str) -> Callable[[list[str]], None]:
    """The screen of a snapshot's words (``cli_parser``'s ``screens``): a packet given to ``--job`` or
    ``--annotation`` as JSON whose double quotes a shell took out -- Windows PowerShell 5.1 takes them out of
    every argument it passes a program, so ``--job '<packet>'`` arrives as ``{input:...}``, cut at its spaces --
    refused in one line saying so, and to pipe it in instead (``-``: standard input, which no shell rewrites so)."""

    def screen(tokens: list[str]) -> None:
        for at, token in enumerate(tokens):
            flag, equals, value = token.partition("=")
            if flag not in ("--job", "--annotation"):
                continue
            text = (value if equals else tokens[at + 1] if at + 1 < len(tokens) else "").strip()
            if not text.startswith(("{", "[")) or '"' in text or not _BARE_KEY.search(text):
                continue
            try:
                json.loads(text)
            except ValueError:
                rest = "" if flag == "--job" else " SRC OUT.png"
                raise Failure(f"{flag} got JSON with its double quotes taken out: Windows PowerShell 5.1 removes them "
                              f"from a program's arguments. Pipe the packet in instead: '<packet>' | {prog}{rest} "
                              f"{flag} -", "invalid_argument") from None

    return screen


def _snapshot_arguments(parser: argparse.ArgumentParser, document_type: str | None = None) -> argparse.ArgumentParser:
    from cad._engine import snapshot

    if hasattr(parser, "screens"):
        parser.screens.append(_unquoted(parser.prog))
    parser.usage = "%(prog)s SRC OUT.png [options] | --job PACKET [SRC] [--out DIR] [options]"
    parser.add_argument("document", metavar="SRC", nargs="?", help=_source_help(
        document_type, "a document (.xbf, .step), a mesh file (.glb, .stl, .3mf), a robot (.urdf, .srdf) or a "
                       "drawing (.dxf)")
        + _LINKED + "; with --job, drawn in place of every job's input")
    parser.add_argument("out", metavar="OUT.png", nargs="?",
                        help="the .png to write, or a folder (one that is there, or a path ending in a separator) to "
                             "write <SRC's stem>_<UTC time>.png into")
    parser.add_argument("--job", metavar="PACKET",
                        help="a Quick Edit packet, a job or a list of jobs: its JSON, a file of it, or - to read it "
                             "from standard input. Every picture its outputs name is drawn, each job's view as it was "
                             "-- its camera, display, hidden and isolated parts, pose -- with the packet's ink and "
                             "dimensions, at its output settings (padding, tightFrame, transparent, background, "
                             "renderScale, sizeProfile), each output at its path or, naming none, in --out; its input "
                             "(or a job's) a file or a link, as the source is; the other flags override every job")
    parser.add_argument("--out", metavar="DIR", dest="out_folder",
                        help="with --job, the folder each output that names no path is written into, as <its input's "
                             "stem>-<its label>.png (-2, -3 after it where two would share a name); the current "
                             "folder by default")
    parser.add_argument("--display", help="a mode (solid, shaded, parts, xray, hidden-line, wireframe), exploded=AMOUNT "
                                          "(the parts moved apart, 0 to 1; with a mode: hidden-line,exploded=0.6), edges=CLASS "
                                          "(the edges of one class alone: feature, tangent or seam; edges=feature "
                                          "draws no line where faces meet smoothly or a face closes on itself), or "
                                          "the display JSON object (mode, grid, camera, clip, exploded, edges, "
                                          "hidden, isolated: part refs the picture leaves out, or alone draws), or "
                                          "a JSON file of it; a drawing takes none. Every snapshot is drawn light")
    parser.add_argument("--grid", action="store_true", help="draw the measuring grid")
    parser.add_argument("--camera", help="a preset of the world's axes, Z up (iso, front: seen from -Y, back, "
                                         "left: from -X, right, top, bottom), azimuth:elevation, "
                                         "a camera JSON object (its position, target and orthographicHalfHeight in "
                                         "the viewer's scene coordinates, as a Quick Edit packet carries them: a "
                                         "document's or a GLB's mm, a robot's m, a 3MF's unit), or authored: the "
                                         "view --annotation's ink was drawn in, from its Quick Edit packet, exactly")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--size-profile", choices=sorted(snapshot.SIZE_PROFILES))
    parser.add_argument("--preview", action="store_true",
                        help="the viewer's Preview in place of a display mode: the model lit in a studio, in its "
                             "materials, on a floor with its shadow, in perspective (a job's: \"preview\": true)")
    parser.add_argument("--pose", help="a configuration's name (a robot's SRDF group state), a configuration "
                                       "sequence at a time of it (walk@0.6: where the viewer's playbar shows the "
                                       "mechanism then), or joint and coupling "
                                       "values as JSON ('{\"elbow\": 45}', '{\"curl\": 0.6}'; degrees, and a slide in "
                                       "the file's unit: a document's mm, a robot's m): the mechanism posed there; as "
                                       "built without it (a robot where the viewer opens it)")
    parser.add_argument("--annotation", metavar="FILE", help="the viewer's annotation, or the Quick Edit packet that "
                                                              "carries it -- its JSON, a file of it, or - to read it "
                                                              "from standard input --: its ink drawn over the model, "
                                                              "on the parts it was drawn on")
    parser.add_argument("--measurements", metavar="FILE", help="Measure's dimensions (a JSON list of {start, end, label, "
                                                                "color}; the points in the viewer's scene coordinates, "
                                                                "as --camera's lengths), drawn over the model")
    parser.add_argument("--json", action="store_true", help="print what was drawn and its timings as JSON")
    return parser


def _snapshot(args: argparse.Namespace, prog: str = "cad snapshot") -> int:
    """``cad snapshot``: the verb run from its parsed flags (``snapshot.snapshot`` through ``api.snapshot``); a
    failure raised as ``Failed``, which the command says (``answered``)."""
    from cad._engine import snapshot

    _standard_input(args)
    args.document = linked(args.document, command=prog)
    if args.job is not None:
        return _snapshot_job(args, prog)
    if getattr(args, "out_folder", None) is not None:
        raise Failed(f"--out names the folder --job writes the pictures that name no path into; a snapshot of SRC "
                     f"writes OUT.png: give the folder as OUT ({os.path.join(args.out_folder, '')})", 2, "usage")
    if args.document is None or args.out is None:
        raise Failed("the following arguments are required: SRC, OUT.png (or --job PACKET)", 2, "usage")
    from cad._engine import api

    try:
        # The verb as a function (``api.snapshot``), which checks the flags as ``snapshot`` does.
        report = api.snapshot(Path(args.document), args.out, display=args.display, camera=args.camera, grid=args.grid,
                              preview=args.preview, pose=args.pose, width=args.width, height=args.height,
                              size_profile=args.size_profile, annotation=args.annotation,
                              measurements=args.measurements).report
    except snapshot.SnapshotRefused as error:
        raise _refusal(error) from None
    except ConnectionError:
        raise  # the engine not reached: its one line, as every verb says it (``answered``)
    except Exception as error:  # noqa: BLE001 - a failed render is the command's answer
        raise Failed(f"{type(error).__name__}: {error}") from None
    told_state(args.document, "drawing")
    print(json.dumps(report) if args.json else drawn_line(report, report["output"]))
    return 0


def drawn_line(report: dict[str, Any], path: Any) -> str:
    """The line ``cad snapshot`` says of a picture it wrote at ``path`` (``report``: what was drawn)."""
    return (f"wrote {os.fspath(path)} ({report['width']}x{report['height']}, {report['displayMode']}"
            f"{', preview' if report['preview'] else ''}) in {report['timings']['totalMs'] / 1000:.2f}s")


def _snapshot_job(args: argparse.Namespace, prog: str) -> int:
    """``cad snapshot --job PACKET [SRC] [--out DIR]``: every picture the job names (``api.snapshot(job=)``),
    each one that names no path in ``--out``, a line each saying the file it wrote; with ``--json``, ``{"ok": true,
    "pictures": [what each drew, its "output" the file]}``. Where no SRC is drawn in their place, the packet's input,
    and each job's, that is a page of this computer's viewer is the file it shows (``_linked_inputs``); and a job
    whose inputs are a document's link is drawn on the remote, its pictures written here (``remote.job_link``)."""
    import time

    from cad._engine import api, snapshot

    if args.out is not None:
        raise Failed(f"--job writes the pictures its outputs name, so it takes no OUT ({args.out}); --out DIR is the "
                     "folder of those that name no path", 2, "usage")
    try:
        job = snapshot.parse_job(args.job)
    except snapshot.SnapshotRefused as error:
        raise _refusal(error) from None
    if args.document is None:
        from cad._cli import remote

        link = remote.job_link(job)
        if link is not None:
            return remote.run("snapshot", args, link, prog)
        job = _linked_inputs(job)
    started = time.perf_counter()
    try:
        drawn = api.snapshot(args.document, job=job, folder=getattr(args, "out_folder", None), display=args.display,
                             camera=args.camera, grid=args.grid, preview=args.preview, pose=args.pose,
                             width=args.width, height=args.height, size_profile=args.size_profile,
                             annotation=args.annotation, measurements=args.measurements)
    except snapshot.SnapshotRefused as error:
        raise _refusal(error) from None
    except ConnectionError:
        raise  # the engine not reached: its one line, as every verb says it (``answered``)
    except Exception as error:  # noqa: BLE001 - a failed render is the command's answer
        raise Failed(f"{type(error).__name__}: {error}") from None
    if args.json:
        print(json.dumps({"ok": True, "pictures": [picture.report for picture in drawn],
                          "timings": {"totalMs": round((time.perf_counter() - started) * 1000)}}))
    else:
        for picture in drawn:
            print(drawn_line(picture.report, picture.path))
    return 0


def linked(text: str | None, *, ref: bool = False, command: str = "this command") -> str | None:
    """``text`` -- a document's name, or with ``ref`` a ref's -- as the file of this computer's it names: a link to a
    page of this server, the page ``cad viewer`` prints, is the file it shows (``_own_page``), a ``#<selector>`` after
    it kept. A document's link (a cad.fun page) names no file of this computer's: it is refused in one line that says
    so, with the clone that writes its files here (``remote.here``; ``command`` the one it names) -- the verbs that
    run on the remote take one before this is asked (``cad._cli.verbs``). Any other text, and None, as it is."""
    if text is None:
        return None
    if "://" not in str(text):  # no link of either kind: a name, as it is
        return str(text)
    from cad._cli import remote

    if remote.names(str(text)):
        raise remote.here(str(text), command, "a ref into the file it reads" if ref else
                          "a file of this computer's")
    return _own_page(str(text))


def _own_page(text: str) -> str:
    """``text`` as the file it shows where it is a link to a page of THIS server -- ``http://127.0.0.1:<port>/p/<id>?token=...``,
    the page ``cad viewer`` prints, or the ``/<id>`` of a release before it, which the server sends there -- with a
    ``#<selector>`` kept; any other text, and any other link, as it is. The page's id is where the file is found
    (``_located``), else the file this server was named by it (``cad viewer FILE`` with no page opened yet: its
    status's ``documents``), and a page of no file this computer knows is refused (``not_found``). The link's token is never
    read, kept or said. The server is asked its address only of a link of this computer's loopback with a document's
    page for its path, and never started for one: with none running, the link is no page of it."""
    from urllib.parse import urlsplit

    from cad._viewer.pages import document_of_page

    head, hashed, selector = text.strip().partition("#")
    try:
        parts = urlsplit(head)
        port = parts.port
    except ValueError:
        return text
    ident = document_of_page(parts.path)
    if parts.scheme not in ("http", "https") or parts.hostname not in ("127.0.0.1", "localhost", "::1") or port is None \
            or ident is None:
        return text
    from cad._engine.client import request

    try:
        answer = request({"op": "http"}, start=False)
    except OSError:  # no server answering, or one of another release: no page of it, and the verb says which
        return text
    served = urlsplit(str((answer or {}).get("url") or ""))
    if (served.scheme, served.port) != (parts.scheme, port):
        return text
    found = _located(ident)
    if found is None:  # a file this server was named whose page no browser opened yet, which the library has not
        try:
            listed = ((request({"op": "status"}, start=False) or {}).get("serving") or {}).get("documents") or []
        except OSError:
            listed = []
        found = next((str(row["path"]) for row in listed if isinstance(row, dict) and row.get("id") == ident
                      and os.path.isfile(str(row.get("path")))), None)
    if found is None:
        from cad._cli.errors import Failure

        raise Failure(f"{parts.scheme}://{parts.netloc}{parts.path} is a page of no file this computer holds", "not_found")
    return f"{found}#{selector}" if hashed else found


def _linked_inputs(found: Any) -> Any:
    """A packet, a job or a list of jobs (``snapshot.parse_job``) with its input, and each job's, that is a link to a
    page of this computer's viewer named by the file it shows (``linked``)."""

    def named(item: Any) -> Any:
        if isinstance(item, dict) and isinstance(item.get("input"), str):
            return {**item, "input": linked(item["input"])}
        return item

    if isinstance(found, list):
        return [named(job) for job in found]
    found = named(found)
    if isinstance(found, dict) and isinstance(found.get("jobs"), list):
        found = {**found, "jobs": [named(job) for job in found["jobs"]]}
    return found


def _standard_input(args: argparse.Namespace) -> None:
    """``--job -`` or ``--annotation -``: the JSON standard input holds, read once (UTF-8), in its place."""
    asked = [name for name in ("job", "annotation") if getattr(args, name, None) == "-"]
    if not asked:
        return
    if len(asked) > 1:
        raise Failed("standard input is read once: give - to --job or to --annotation, not both", 2, "usage")
    flag, stream = f"--{asked[0]} -", sys.stdin
    if stream is None:
        raise Failed(f"{flag}: this command has no standard input to read", 2, "usage")
    data = stream.buffer.read() if hasattr(stream, "buffer") else stream.read().encode("utf-8")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Failed(f"{flag}: standard input is not UTF-8 text", 2) from None
    if not text.lstrip().startswith(("{", "[")):
        raise Failed(f"{flag}: standard input holds no JSON" + ("" if text.strip() else ": it is empty"), 2)
    setattr(args, asked[0], text)


def build_parser(prog: str = "python -m cad._cli.engine_verbs") -> argparse.ArgumentParser:
    """The engine's own command: its verbs as subcommands, each with its options."""
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog, description="Export, draw and inspect the engine's documents.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb, (help_text, arguments, _runner) in VERBS.items():
        arguments(verbs.add_parser(verb, help=help_text, description=help_text))
    return parser


def parser_for(verb: str, prog: str | None = None, *, document_type: str | None = None) -> argparse.ArgumentParser:
    """One verb's parser, as a command of its own (``cad export``, ``cad snapshot``, ...): for
    ``document_type``, its source said as that type's (a model's id, or a file of its kind), and a mesh's
    export without ``--tolerance`` or ``--angle``."""
    help_text, arguments, _runner = VERBS[verb]
    if document_type is not None and verb in ("export", "snapshot", "inspect"):
        from cad.registry import DOCUMENT_TYPES

        own = DOCUMENT_TYPES[document_type].operation(verb)
        help_text = own.summary if own is not None else help_text
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog or f"cad {verb}", description=help_text)
    if document_type is not None and verb in ("export", "snapshot", "inspect"):
        arguments(parser, document_type)  # type: ignore[call-arg]
    else:
        arguments(parser)
    return parser


def run(verb: str, argv: list[str] | None = None, prog: str | None = None) -> int:
    """One verb run as a command of its own: its arguments parsed by ``parser_for``."""
    prog = prog or f"cad {verb}"
    args = parser_for(verb, prog).parse_args(argv)
    return answered(VERBS[verb][2], args, prog)


class Failed(Failure):
    """A verb's failure, said once where its command ends (``answered``): its words, and its class --
    2, a request refused by name before anything ran (``invalid_argument`` unless ``reason`` names
    another: ``usage``, ``not_found``), or 1, one that failed (``failed``) -- which sets the status the
    command exits with, with ``--json`` and without (``cad._cli.errors``)."""

    def __init__(self, words: str, status: int = 1, reason: str | None = None) -> None:
        super().__init__(words, reason or ("invalid_argument" if status == 2 else "failed"))


def _refusal(error: BaseException) -> Failed:
    """A request the engine or a verb refused by name (a ``ValueError`` of its): exit 2, ``not_found`` for a
    document the engine does not hold (``classify``), else ``invalid_argument``."""
    from cad._cli.errors import classify

    found = classify(error)
    return Failed(str(error), 2, found.reason if found.reason == "not_found" else None)


def answered(runner: Callable[[argparse.Namespace, str], int], args: argparse.Namespace, prog: str) -> int:
    """A verb's run, and its failure said once by the contract (``cli_errors.write``): under ``--json``
    as ``{"ok": false, "error": ..., "reason": ...}`` on stdout -- the result's channel, so a caller reading
    stdout always finds an answer -- else its words on stderr; its class's status either way. A failure
    no verb expected is a crash, which the command reports: under ``--json`` said as ``internal_error``,
    exit 1, with no traceback; else raised as ever, its traceback the person's."""
    from cad._cli.errors import classify, write
    from cad._engine.atomic_replace import WriteFailed

    as_json = bool(getattr(args, "json", False))
    found_here()
    try:
        return runner(args, prog)
    except (Failure, ConnectionError, WriteFailed) as failure:
        # ``ConnectionError``: the engine not reached (none runs, one of another release, a folder refused),
        # said in its one line, never as a crash. ``WriteFailed``: a file the system refused as it was written (a
        # full disk): the work failed (``failed``, exit 1), in the line that names the file.
        return write(classify(failure), prog=prog, as_json=as_json)
    except Exception as error:
        if not as_json:
            raise
        from cad._cli import _report

        _report(error)
        return write(Failure(f"{type(error).__name__}: {error}", "internal_error"), prog=prog, as_json=True)


def found_here() -> None:
    """What the engine's verbs (``cad._engine.api``) ask of this command, set as it starts: where a handle's
    file is (``api.LOCATE``, ``_located``: the library's files, every one a page opened, then where a build said it wrote one), what a
live worker holds of a model (``api.LIVE``, from the workers' record) and the Python of the
    kernel's environment for a process whose own holds none (``api.KERNEL``: the installation's base, made here on
    first need, each line of its making said on stderr); and the part count of an xbf an export wrote
    (``api.WROTE``)."""
    from cad._engine import api

    def live(ident: str, parameters: bool = False) -> dict[str, Any] | None:
        from cad._viewer.live import LiveModels

        return LiveModels().model(ident, parameters)

    def kernel() -> str:
        from cad._envs import base

        try:
            return str(base.ensure(told=lambda line: print(line, file=sys.stderr, flush=True)).python)
        except base.Refused as refused:  # the work's failure, in the line that says what to do: no mistake of cad's
            raise Failed(str(refused)) from None

    def wrote(row: dict[str, Any]) -> None:
        # A model's own document written (the registry's ``held``: an .xbf) is counted in the cache's note of it
        # (``library.Notes.count``), as the engine counted the ones it wrote: its row says Part or Assembly without
        # the file ever being read.
        from cad.registry import DOCUMENT_TYPES

        entry = DOCUMENT_TYPES.get(row.get("kind")) if isinstance(row.get("kind"), str) else None
        if entry is not None and entry.held and type(row.get("parts")) is int and isinstance(row.get("path"), str):
            from cad._state.library import Notes

            Notes().count(row["path"], row["parts"])

    api.LOCATE, api.LIVE, api.KERNEL, api.WROTE = _located, live, kernel, wrote


def _located(ident: str) -> str | None:
    """The file of document ``ident``, where this computer finds it: the library's files, every one a page opened,
    then where a build said it wrote one (a live worker's); None where none is."""
    from cad._state.library import Library
    from cad._viewer.live import LiveModels

    library = Library()
    found = library.path_of(ident)
    if found is None:
        found = LiveModels().file_of(ident)  # a live worker's, else where a build said its id
        if found is not None:
            try:
                library.know(found)
            except OSError:
                pass
    return found


def told_state(source: Any, doing: str) -> None:
    """A model's ``.xbf``, said once on stderr once a verb has read it, when its last run failed, so the
    previous good build is read: from what a live worker holds of it (``api.LIVE``). The verb goes on: a
    notice, never a refusal, and nothing reruns."""
    from cad._engine.addresses import parts
    from cad._engine.ids import file_id

    named = parts(os.fspath(source))[0]
    if not named.lower().endswith(".xbf"):
        return
    from cad._engine import api

    model = api._live(file_id(Path(named).expanduser()))
    words = state_notice(model, doing, named) if isinstance(model, dict) else None
    if words:
        print(words, file=sys.stderr)


def state_notice(model: dict[str, Any], doing: str, named: str) -> str | None:
    """The words ``told_state`` says of a model document (a live worker's record), its ``.xbf`` ``named`` as the
    verb was given it, or None when its last run did not fail."""
    name = (model.get("source") or {}).get("name") or named
    if model.get("state") == "failed":
        program = (model.get("source") or {}).get("script")  # the script that defines it, never a caller
        fix = f"; fix {program} and run it again" if program else ""
        return f"the last run of {name} failed; {doing} its previous good build{fix}"
    return None


def _export(args: argparse.Namespace, prog: str) -> int:
    """``cad export SRC DST``: an ``.xbf``, a ``.step`` or a mesh file written
    to its destination (``api.export`` refuses any other source); with ``--json``, what was written
    as one JSON object."""
    from cad._internal.verbs import one_file
    from cad._engine import api
    from cad._engine.addresses import key
    from cad._engine.export import ExportRefused

    try:
        for destination in args.destinations:
            one_file(destination, getattr(args, "as_", None))
        written = api.export(args.source, *args.destinations, tolerance=getattr(args, "tolerance", None),
                             angle=getattr(args, "angle", None), zero=getattr(args, "zero", None),
                             log=lambda text: print(text, file=sys.stderr))
    except (ExportRefused, ValueError) as error:
        raise _refusal(error) from None
    except api.EngineError as error:
        raise Failed(str(error)) from None
    told_state(args.source, "exporting")
    if args.json:
        print(json.dumps({"ok": True, "source": str(key(args.source)),
                          "files": [{"path": str(row.path), "kind": row.kind, "bytes": row.bytes, "seconds": row.seconds,
                                     "written": row.written, **({"robot": row.robot} if row.robot else {})}
                                    for row in written]}))
        return 0
    _said.written(written)
    return 0


def inspect_parser(prog: str = "cad inspect") -> argparse.ArgumentParser:
    """``cad inspect``'s parser: a document, and a ref into it or none."""
    return parser_for("inspect", prog)


def inspect_main(argv: list[str] | None = None, prog: str = "cad inspect") -> int:
    """``cad inspect FILE.xbf``: the build closure the xbf holds; ``cad inspect FILE.xbf REF``: what the
    kernel measures of the elements a ref names, and what made each (``made_by``, from the record a model's
    build wrote in its ``.xbf``; null for a file that holds none)."""
    return run("inspect", argv, prog)


def _inspect(args: argparse.Namespace, prog: str) -> int:
    from cad._engine import api
    from cad._engine.addresses import parts

    # A page of this computer's viewer, as DOC or as a ref's FILE: the file it shows, a selector after it the same.
    args.document, args.ref = linked(args.document, command=prog), linked(args.ref, ref=True, command=prog)
    referred = args.ref is not None or parts(str(args.document))[1] is not None  # REF, or a FILE#REF's
    query = args.query or (None if referred else "summary")
    try:
        found = api.inspect(args.document, args.ref, query=query)
    except ValueError as error:
        raise _refusal(error) from None
    except api.EngineError as error:
        raise Failed(str(error)) from None
    told_state(args.document, "inspecting")
    inspect_said(found, query, args.json)
    return 0


def inspect_said(found: dict[str, Any], query: str | None, as_json: bool, *, rebuild: bool = True) -> None:
    """What ``cad inspect`` prints of what it found (``api.inspect``'s answer, for ``query``): the JSON, or of a
    summary its words and the document's build closure, then, with ``rebuild``, how to build it again from the
    files of this computer's the closure names (``_rebuild``: not said of a document that is on the remote)."""
    if "mesh" in found and not as_json:
        mesh = found["mesh"]
        print(plain(f"{mesh['path']}  a mesh (GLB)"))
        print(f"nodes       {mesh['nodes']}")
        print(f"meshes      {mesh['meshes']}")
        rows = [plain(f"{row['name']}  {_said.number(row['duration'])} s") for row in mesh["animations"]]
        print("animations" + "".join(f"\n  {row}" for row in rows) if rows else "animations  none")
        print("closure     none: a mesh carries none, only an .xbf does")
    elif query in ("summary", "structure") and not as_json:
        print(summary_text(found["summary"]))
        path = Path(str(found["summary"]["state"].get("path") or ""))
        if found["closure"] is None and path.suffix.lower() in (".step", ".stp"):
            print("closure     none: a STEP file carries none, only an .xbf does (a model's .xbf, inspected, has one)")
        elif found["closure"] is None:
            print("closure     none: no build of cad's wrote this document")
        else:
            print("closure")
            print(json.dumps(found["closure"], indent=2))
            if rebuild:
                _rebuild(found["closure"], path)
    else:
        print(json.dumps(found, indent=2))


def _rebuild(closure: dict, path: Path) -> None:
    """What ``cad inspect`` prints after an ``.xbf``'s closure: how to build that document again
    (``previous.recipe``), the files it reads each by its path here and whether it is there with
    the bytes the build recorded, which a person or an agent checks before running anything. Only
    the files in its project are read (``sharing.source_root``, as a push's source is judged;
    the ``.xbf``'s own folder where none is), each judged by its path's text first, and only a
    regular file; a path the record names outside it is said, never touched: a record can name any
    path, a device or a file of the person's among them."""
    from cad._engine import previous
    from cad._share import sharing

    if path.suffix.lower() != ".xbf":
        return
    try:
        within = sharing.source_root(str(path), closure) or str(path.parent)
    except sharing.Unsharable:
        within = str(path.parent)
    found = previous.recipe(closure, path.parent, within)
    if found is None:
        return
    print(f"rebuild     {found['build']}" if found["build"] is not None else
          f"rebuild     none here: its script lies outside {within} (its function {found['function']})")
    for entry in found["files"]:
        here = previous.bytes_digest(entry["path"])
        state = ("missing" if here is None else "unrecorded" if entry["sha256"] is None
                 else "as built" if here == entry["sha256"] else "changed since")
        print(f"  {state:<11} {entry['path']}")
    for row in found["outside"]:
        print(f"  {'outside':<11} {row['recorded']}  (outside {within}: not read)")


# Precision::Confusion: a joint value below it is the kernel's zero, and reads as one.
_KERNEL_ZERO = 1e-7


def _joint_value(value: Any) -> str:
    """A joint's value to the viewer's Position's precision -- whole from a hundred up, one decimal
    from ten, two below -- with no trailing zeros; ``0`` below the kernel's tolerance (a placement's
    round-off, ``-2.1e-31``), and a several-valued joint's values one after another."""
    if isinstance(value, dict):
        return ", ".join(f"{name} {_joint_value(item)}" for name, item in value.items())
    if isinstance(value, (list, tuple)):
        return " ".join(_joint_value(item) for item in value)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return str(value)
    if abs(value) < _KERNEL_ZERO:
        return "0"
    text = f"{value:.{0 if abs(value) >= 100 else 1 if abs(value) >= 10 else 2}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("-0", "") else text


#: The most parts a line of the summary names before it counts the rest (``--json`` names every one).
_PARTS_SHOWN = 4


def _parts(paths: list[str]) -> str:
    """Parts named on a summary's line: each, up to ``_PARTS_SHOWN``; past it, how many, the first few and how
    many more -- a vendor STEP's hundreds of screws would bury the screen."""
    if len(paths) <= _PARTS_SHOWN:
        return ", ".join(paths)
    shown = _PARTS_SHOWN - 1
    return f"{len(paths)} parts: {', '.join(paths[:shown])} and {len(paths) - shown} more"


# Why a parameter cannot be previewed at another value, in a line's words (``cad._engine.parameters.REASONS``).
_NOT_WRITABLE = {"no_worker": "read-only until its script runs again",
                 "shared": "read-only: declared in another file",
                 "expression": "read-only: no plain number of its own in the code"}


def parameter(row: dict[str, Any]) -> str:
    """A parameter's line in ``summary_text``: its name, its value as the code spells it, its unit, its range and
    step, where it is declared, and why it is read-only where it is."""
    bounds = (f"{row['min'] if row.get('min') is not None else '-inf'} to "
              f"{row['max'] if row.get('max') is not None else 'inf'}"
              if row.get("min") is not None or row.get("max") is not None else "")
    said = [f"{row['name']}  {row['value']}" + (f" {row['unit']}" if row.get("unit") else "") + f"  {row['kind']}"]
    if bounds:
        said.append(bounds)
    if row.get("step") is not None:
        said.append(f"step {row['step']}")
    if row.get("source"):
        said.append(f"in {row['source']}")
    if not row.get("writable"):
        said.append(_NOT_WRITABLE.get(str(row.get("reason")), "read-only"))
    return ", ".join(said)


def summary_text(summary: dict[str, Any]) -> str:
    """``cad inspect DOC``'s first screen (``api._summary``): a line per fact the document
    holds, its lists one item per line under it; a fact it has none of says so. A line naming parts
    names a few and counts the rest (``_parts``; the JSON names every one). A structure
    (``--query structure``) has no measured line: no bounds, volume or masses."""
    import time

    lines = [str(summary["name"])]
    state = summary["state"]
    if state["state"] == "file":
        said = f"file {state.get('path')}"
    else:
        said = state["state"]
        if state.get("builtAt"):
            said += f", built {_span(time.time() - state['builtAt'])} ago"
    lines.append(f"state       {said}")
    parts = summary["parts"]
    lines.append(f"parts       {parts['occurrences']} in {parts['root']}"
                 + (f" ({parts['distinct']} distinct)" if parts["distinct"] != parts["occurrences"] else ""))
    measured = "volume" in summary  # the measured lines: a structure's summary has none
    if measured:
        bounds = summary.get("bounds")
        if bounds:
            size = " x ".join(_said.number(value) for value in bounds["size"])
            corner = ", ".join(_said.number(value) for value in bounds["min"])
            lines.append(f"bounds      {size} mm, from ({corner})")
        else:
            lines.append("bounds      none: no geometry")
        lines.append(f"volume      {_said.number(summary['volume'])} mm^3")
        if summary.get("inverted"):  # a solid inside out: its faces point inward, its volume below zero
            lines.append(f"inside out  {_parts(summary['inverted'])}: a solid whose faces point inward")
    if summary["materials"]:
        mass = summary.get("mass")
        lines.append("materials" + (f"   {_said.number(mass)} kg in all" if mass is not None else ""))
        for row in summary["materials"]:
            if not measured:
                lines.append(f"  {row['name']}: {_parts(row['parts'])}")
                continue
            weight = f"{_said.number(row['mass'])} kg" if row["mass"] is not None else "no density"
            lines.append(f"  {row['name']}: {weight}, {_parts(row['parts'])}")
        assigned = {part for row in summary["materials"] for part in row["parts"]}
        missing = [part for part in summary["unweighed"] if part not in assigned]
        if missing:
            lines.append(f"  no material: {_parts(missing)}")
    else:
        lines.append("materials   none set")
    declared = summary.get("declared")
    if declared:  # what the model declares a part or an assembly to weigh, as the robot description weighs it
        if declared.get("refused"):
            lines.append(f"declared    refused: {declared['refused']}")
        elif declared.get("mass") is not None:
            lines.append(f"declared    {_said.number(declared['declared'])} kg of {_said.number(declared['mass'])} kg "
                         f"in all; {_said.number(declared['computed'])} kg computed at the materials' densities")
        for row in declared.get("masses") or []:
            lines.append(f"  mass {row['path'] or row['name']}: {_said.number(row['grams'])} g")
        for row in declared.get("pointMasses") or []:
            lines.append(f"  point mass {row['name']} on {row['part']}: {_said.number(row['grams'])} g")
        if declared.get("scaled"):
            lines.append(f"  scaled to a declared mass: {_parts(declared['scaled'])}")
    if summary.get("untextured"):  # texture maps on a mesh with no UVs: drawn as the scalar look
        from cad._engine.document import untextured_maps

        lines.append("textures    not drawn yet: these parts wear their material's scalar look")
        lines.extend(f"  {row['part']}: {untextured_maps(row['materials'])}" for row in summary["untextured"])

    def listed(title: str, rows: list[str]) -> None:
        if not rows:
            lines.append(f"{title:<11} none")
            return
        lines.append(title)
        lines.extend(f"  {row}" for row in rows)

    def joint(row: dict[str, Any]) -> str:
        # A value's limits are [lower, upper], null on a side nothing bounds (``mechanism``): free where
        # neither is, an open side said as the mechanism's refusals say it (-inf, inf).
        units = row.get("units") or []
        ranges = []
        for at, limits in enumerate(row.get("range") or []):
            unit = units[at] if at < len(units) else ""
            if not limits or all(bound is None for bound in limits):
                ranges.append("free")
                continue
            lower, upper = limits
            ranges.append(f"{'-inf' if lower is None else _said.number(lower)} to "
                          f"{'inf' if upper is None else _said.number(upper)} {unit}".rstrip())
        built = row.get("asBuilt")
        as_built = "" if built is None else f", as built {_joint_value(built)}"
        return f"{row['name']}  {row['type']}  {'; '.join(ranges) or 'no range'}{as_built}"

    listed("joints", [joint(row) for row in summary["joints"]])

    def coupling(row: dict[str, Any]) -> str:
        joints = ", ".join(f"{joint['name']} {_said.number(joint['ratio'])}" if isinstance(joint["ratio"], (int, float))
                           else f"{joint['name']} {' '.join(_said.number(value) for value in joint['ratio'])}"
                           for joint in row["joints"])
        ratio = f", ratio {_said.number(row['ratio'])}" if row.get("ratio") is not None else ""
        return f"{row['name']}  {row['kind']}  {joints}{ratio}"

    listed("couplings", [coupling(row) for row in summary.get("couplings") or []])
    listed("states", [f"{row['name']}  " + ", ".join(f"{name} {_joint_value(value)}" for name, value in row["values"].items())
                      for row in summary["states"]])
    listed("sequences", [f"{row['name']}  {_said.number(row['duration'])} s" for row in summary["sequences"]])
    listed("animations", [f"{row['name']}  {_said.number(row['duration'])} s" for row in summary["animations"]])
    listed("parameters", [parameter(row) for row in summary.get("parameters") or []])
    # The files the model's decorators declare, not what an export wrote beside it: its live worker's to say. A
    # document read from its file says none of them, which the file does not record.
    if state["state"] != "file":
        listed("declared files", summary["files"])
    return "\n".join(plain(line) for line in lines)


# The control characters a name read from a file may carry (C0 but tab, DEL, C1), each shown as its
# escape: a terminal reads ESC and its kin as commands (clear the screen, write the clipboard).
_CONTROLS = {code: f"\\x{code:02x}" for code in (*range(0x00, 0x09), *range(0x0a, 0x20), *range(0x7f, 0xa0))}


def plain(text: str) -> str:
    """``text`` as a terminal may print it: names a document carries (a STEP's product, a GLB's
    node or animation, a material, a joint) are anyone's who wrote the file."""
    return text.translate(_CONTROLS)


def _status(args: argparse.Namespace, _prog: str) -> int:
    """``cad status``: what runs -- the viewer (its page's address, process, release, how long it has run) and each
    script's worker the record lists (``engine.live.LiveModels.models``: its script, state, memory, how long since it
    was used, whether a page watches it), and each document's reader (``readers.listed``: its file, the same). Read
    from the record and the viewer's door; nothing is started, and nothing running is a line, never a failure. Then
    the remote's account (``cad._account.client.summary``), confirmed by it within 2 seconds at most, and whether
    sharing is on here and agreed to (``cad._share.sharing.settings``: the share setting, the first share's yes).
    Where the record's lock cannot be had (``record.refusal``: another process holds it, or its file cannot be
    opened), the record is read without it and the line under the workers' count says why, as for a refused folder."""
    from cad._engine import record
    from cad._engine.client import request, sweep
    from cad._viewer.live import LiveModels

    from cad._state import places

    _told_swept(sweep(stop=False))
    locked = record.refusal()  # waited for once: what follows reads without it where it cannot be had
    for kind, folder in ((record.WORKERS, places.workers_dir()), (record.READERS, places.readers_dir())):
        if folder.is_dir():  # a record to read: its dead entries removed first; none, nothing made
            try:
                record.sweep(kind=kind)
            except OSError:
                pass
    viewer = request({"op": "status"}, start=False)
    if isinstance(viewer, dict) and not viewer.get("ok", True):
        viewer = None
    workers = LiveModels().models()
    from cad._engine.readers import listed

    readers = listed()
    _not_answering(workers, readers)
    _measured(workers, readers)
    from cad._account.client import summary
    from cad._cli.status import account_text

    from cad._cli.status import sharing_text
    from cad._share.sharing import settings

    account, why = summary()
    shared = settings()
    from cad._engine.workers import record_refusal

    refused = record_refusal() or locked  # no worker or reader can start: said beside the count
    if args.json:
        print(json.dumps({"viewer": viewer, "workers": workers, "cap": record.worker_cap(), "readers": readers,
                          "readerCap": record.reader_cap(), "record": refused, "account": account,
                          "sharing": shared}, indent=2))
    else:
        print(status_text(viewer, workers, record.worker_cap(), readers, record.reader_cap(), refused))
        print(account_text(account, why))
        print(sharing_text(shared))
    return 0


# What ``cad status`` calls a member whose state says it is idle but that does not greet at its door.
NOT_ANSWERING = "not answering"


def _not_answering(workers: list[dict[str, Any]], readers: list[dict[str, Any]]) -> None:
    """Each member whose state says it is idle looked at (``workers.answers``, all at once): one that does not greet
    within a second is said ``not answering`` -- stopped, or hung -- never ``idle`` (``cad stop`` ends it)."""
    from concurrent.futures import ThreadPoolExecutor

    from cad._engine import record
    from cad._engine.workers import answers

    rows = [(row, record.entry(str(row["key"]), kind)) for kind, found in ((record.WORKERS, workers),
                                                                            (record.READERS, readers))
            for row in found if row.get("state") == "idle" and isinstance(row.get("key"), str)]
    if not rows:
        return
    with ThreadPoolExecutor(max_workers=min(16, len(rows))) as pool:
        said = list(pool.map(lambda pair: answers(pair[1]), rows))
    for (row, _item), answered in zip(rows, said):
        if not answered:
            row["state"] = NOT_ANSWERING


# What ``cad status`` calls a member whose entry is held though the process its record names is gone.
PROCESS_GONE = "process gone"


def _measured(*listed: list[dict[str, Any]]) -> None:
    """Each member's memory read from outside it now (``worker.footprint_mb``, the measure its ceiling is judged by),
    where the system says it: its state's is what it wrote when it was last idle, none during a first build, stale
    while it builds or retires. Only of the process its record names, by its id and its start (the row's ``pid`` and
    ``processStarted``, ``workers.runs``): an id the system has given to another process since is not that member's,
    and nothing is measured where the record says no start. A member whose process is gone -- something it started
    holds its entry still -- is said ``process gone`` (``cad stop`` ends what holds it)."""
    from cad._engine import worker
    from cad._engine.workers import identity, runs

    for rows in listed:
        for row in rows:
            pid, mark = identity(row)
            there = None if pid is None else runs(pid, mark)
            if there:
                found = worker.footprint_mb(pid)
                if found is not None:
                    row["rssMb"] = round(found)
            elif there is False:
                row["state"] = PROCESS_GONE


def _told_swept(swept: dict[str, list[str]]) -> None:
    """The stale files a sweep removed, on stderr (stdout is the answer's)."""
    for path in swept["removed"]:
        print(f"removed stale runtime file {path}", file=sys.stderr)


def _stop(args: argparse.Namespace, prog: str) -> int:
    """``cad stop``: every script's worker and every document's reader asked to retire (each finishes what it is
    doing, then exits), each one still there after the grace period (``workers.STOP_GRACE_SECONDS``) or that does not
    answer ended, with its children (``workers.stop_all``), and the viewer stopped, whatever release runs it, then
    any reader it started for a page meanwhile; ``--workers``, the workers and the readers alone. What was ended by force is said, a line each, and so is each
    one it could not end, which is the command's failure (exit 1): something of cad's still runs. Where the record's
    lock cannot be had (``record.refusal``: another process holds it, or its file cannot be opened), each member is
    found and stopped without it, and why is said: a failure too, since no run reaches a worker until it is had."""
    from cad._engine import readers, record, workers
    from cad._engine.client import sweep

    locked = record.refusal()  # waited for once: what follows does without it where it cannot be had
    stopped = workers.stop_all()
    read = readers.stop_all()
    swept: dict[str, list[str]] = {"stopped": [], "removed": []}
    if not args.workers:
        try:
            swept = sweep(stop=True)
        except ConnectionError as error:
            raise Failed(str(error)) from None
        _told_swept(swept)
        # A reader the viewer started for a page's read while the readers were stopped (``cad._viewer.making``): the
        # viewer is gone now, and starts none again.
        read += readers.stop_all()
    left = [stop_line(noun, row) for noun, found in (("worker", stopped), ("document reader", read))
            for row in found if row["left"]]
    if locked:
        left.append(locked)
    if args.json:
        rows = [{"kind": kind, **{name: row[name] for name in ("key", "pid", "name", "state", "answered", "ended",
                                                                "left")},
                 **({"why": row["why"]} if row.get("why") else {})}
                for kind, found in (("worker", stopped), ("reader", read)) for row in found]
        print(json.dumps({"ok": not left, **({"error": "; ".join(left), "reason": "failed"} if left else {}),
                          "stopped": swept["stopped"], "workers": [row["key"] for row in stopped],
                          "readers": [row["key"] for row in read], "ended": [row for row in rows if row["ended"]],
                          "left": [row for row in rows if row["left"]]}, indent=2))
        return 1 if left else 0
    for address in swept["stopped"]:
        print(f"stopped the viewer at {address}")
    for noun, found in (("worker", stopped), ("document reader", read)):
        went = [row for row in found if not row["ended"] and not row["left"]]
        if went:
            print(f"stopped {len(went)} {noun}{'' if len(went) == 1 else 's'}")
        for row in found:
            if row["ended"] or row["left"]:
                print(stop_line(noun, row))
    if not swept["stopped"] and not stopped and not read:
        print("nothing was running")
    if locked:
        print(left[-1])
    return 1 if left else 0


def stop_line(noun: str, row: dict[str, Any]) -> str:
    """``cad stop``'s line for a member it ended by force, or could not end (``workers.stop_all``'s row): for one
    left, why (the row's ``why``) and what ends it."""
    from cad._engine.workers import STOP_GRACE_SECONDS

    name = row.get("name") or row.get("key")
    if not row.get("answered"):
        why = "did not answer"
    elif row.get("state") in ("building", "previewing", "reading", "awaiting"):
        why = f"was still {row['state']} {STOP_GRACE_SECONDS:g} s after it was asked to stop"
    else:
        why = f"had not gone {STOP_GRACE_SECONDS:g} s after it was asked to stop"
    if row.get("left"):
        pid = row.get("pid")
        said = f"could not end the {noun} of {name} (pid {pid or 'unknown'}), which {why}"
        if row.get("why") == "unknown" and not pid:
            return (f"{said}: its record cannot be read, so nothing says which process it is, and cad signals none; "
                    f"end the process whose command names {row.get('key')} yourself")
        if row.get("why") == "unknown" and pid:
            return (f"{said}: its record does not say when its process started, so nothing says process {pid} is "
                    f"still it, and cad signals no process by its number alone; look at process {pid} and end it "
                    "yourself if it is cad's")
        if row.get("why") == "gone":
            return (f"{said}: process {pid} is gone, and a process it started, outside its process group, still "
                    "holds its entry; end that process yourself")
        return said
    return f"ended the {noun} of {name} (pid {row['pid']}) by force, which {why}: {row['ended']}"


def main(argv: list[str] | None = None, prog: str = "python -m cad._cli.engine_verbs") -> int:
    """The engine's own command: ``VERB [args]``, every verb of ``VERBS``."""
    args = build_parser(prog).parse_args(argv)
    return answered(VERBS[args.verb][2], args, f"{prog} {args.verb}")


def _span(seconds: Any) -> str:
    """A span of time at a glance: ``41s``, ``4m``, ``2h10m``."""
    seconds = int(max(0.0, float(seconds or 0)))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours}h{minutes:02d}m" if minutes else f"{hours}h"


def _gb(megabytes: Any) -> str:
    """Megabytes as gigabytes, ``-`` for none: a member's state says what it will (``record.read_json``)."""
    if not isinstance(megabytes, (int, float)) or isinstance(megabytes, bool):
        return "-"
    return f"{float(megabytes) / 1024:.1f} GB"


def _named(path: Any, key: Any) -> str:
    """A member as ``cad status`` names it: its script's or its file's path, as its record says; else its key, said
    to be all that is known of it (``record.read_json``: a record that cannot be read is no record)."""
    if isinstance(path, str) and path:
        return path
    return f"{key} (its record cannot be read)"


def _port(serving: dict[str, Any]) -> str:
    """Where the served port came from, in words -- the default, ``--port``, ``CAD_VIEWER_PORT``
    or a roll from a held default -- as the serving line's parenthesis; nothing for an answer that
    does not say."""
    port, default = serving.get("port"), serving.get("defaultPort")
    if port is None or default is None:
        return ""
    if port == default:
        return " (the default port)"
    source = serving.get("portSource") or ""
    if source == "rolled":
        return f" (rolled from {default} because {serving.get('portBecause') or 'another process'} holds it)"
    return " (" + {"--port": "the port --port named", "CAD_ENGINE_PORT": "the port CAD_VIEWER_PORT names",
                   "handed": "the port pages were on before this viewer started"}.get(source, f"not the default {default}") + ")"


def workers_text(workers: list[dict[str, Any]], cap: Any) -> str:
    """The live workers against their count cap, as ``cad status`` (and ``cad doctor``) says them."""
    return f"workers   {len(workers)} of {cap}"


def status_text(viewer: dict[str, Any] | None, workers: list[dict[str, Any]], cap: Any,
                readers: list[dict[str, Any]] | None = None, reader_cap: Any = None, refused: str | None = None) -> str:
    """``cad status``'s lines: the viewer -- where it serves, its process and release, how long it has run, the apps
    that hold it -- or that none runs; then the workers against their cap and a line per worker: its script, its
    state (a build's last progress frame where it builds), its memory, how long since it was used and whether a page
    watches it; then, where any runs, the documents' readers against their cap, a line each: its file, the same.
    ``refused``: why the record folder cannot be used (``workers.record_refusal``), said under the workers' count, as
    every run then builds in its own process."""
    from cad._update.launch import COMMAND

    lines = []
    if viewer:
        serving = viewer.get("serving") or {}
        version = viewer.get("installation") or viewer.get("version")
        lines.append("  ".join(["viewer", serving.get("url") or "(no page served yet)", f"pid {viewer.get('pid')}",
                                *([f"{COMMAND} {version}"] if version else []), f"up {_span(viewer.get('up'))}",
                                *([f"held by {viewer['holders']} app server{'' if viewer['holders'] == 1 else 's'}"]
                                  if viewer.get("holders") else [])]))
        if serving:
            lines.append(f"  port {serving.get('port')}{_port(serving)}")
            lines.extend(f"  {said}" for said in (serving.get("portNotice") or "").splitlines())
        made = viewer.get("base") or {}
        if made.get("state") == "making":
            lines.append(f"  base   making the CAD kernel environment · {made.get('line') or ''} · "
                         f"{_span(made.get('seconds'))}")
        elif made.get("state") == "failed":
            lines.append(f"  base   the CAD kernel environment was not made: {made.get('error')}")
        if viewer.get("library"):
            from cad._state.library import said

            lines.append(said(viewer["library"]))
    else:
        lines.append("viewer    not running (`cad viewer` starts it)")
    lines.append(workers_text(workers, cap))
    if refused:
        lines.append(f"  no worker can start, so each run builds in its own process ({refused})")
    names = [_named(worker.get("script"), worker.get("key")) for worker in workers]
    width = max((len(name) for name in names), default=0)
    for worker, name in zip(workers, names):
        doing = str(worker.get("state") or "")
        frame = worker.get("progress")
        if doing == "building" and isinstance(frame, dict) and frame:
            from cad._engine.progress import describe

            doing = f"building {describe(frame)}"
        # A build or preview under way: how long it has run, never "idle".
        since = f"for {_span(worker['busy'])}" if worker.get("busy") is not None else f"idle {_span(worker.get('idle'))}"
        lines.append(f"  {name:<{width}}  {str(worker.get('pid') or '-'):>6}  {doing}  {_gb(worker.get('rssMb')):>7}  "
                     f"{since}" + ("  watched" if worker.get("watched") else ""))
    if readers:
        lines.append(f"readers   {len(readers)} of {reader_cap}")
        names = [_named(reader.get("path"), reader.get("key")) for reader in readers]
        width = max((len(name) for name in names), default=0)
        for reader, name in zip(readers, names):
            # A read under way began when it was last used: how long it has run, never "idle".
            since = "for" if reader.get("state") in ("reading", "awaiting") else "idle"
            lines.append(f"  {name:<{width}}  {str(reader.get('pid') or '-'):>6}  {reader.get('state') or ''}  "
                         f"{_gb(reader.get('rssMb')):>7}  {since} {_span(reader.get('idle'))}"
                         + ("  watched" if reader.get("watched") else ""))
    return "\n".join(lines)


# Each verb: its help, the function adding its arguments to a parser, and the function running it.
VERBS: dict[str, tuple[str, Callable[..., Any], Callable[[argparse.Namespace, str], int]]] = {
    "export": ("write an .xbf or a .step to STEP, GLB, STL, 3MF, DXF, xbf, MJCF or URDF files, by suffix; a GLB "
               "carries the document's motions as clips, a DXF draws a planar one, an MJCF and a URDF are its robot "
               "description",
               _export_arguments, _export),
    "snapshot": ("draw a document or a file the viewer opens as the viewer does, into a PNG", _snapshot_arguments,
                 _snapshot),
    "inspect": ("what a document holds -- its state, parts, bounds, volume, materials, joints, couplings, states, "
                "sequences, animations, parameters and declared files -- then its build closure (its source, modules, inputs "
                "and key); or what one thing a ref names is and what made it. Nothing is built or meshed",
                _inspect_arguments, _inspect),
    "status": ("what runs: the viewer, each script's worker with what it is doing, and each document's reader; and "
               "who is signed in to cad.fun",
               _status_arguments, _status),
    "stop": ("stop every script's worker, every document's reader and the viewer", _stop_arguments, _stop),
}


if __name__ == "__main__":
    sys.exit(main())
