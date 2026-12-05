"""``cad push FILE... [--name NAME] [--share] [--no-source] [--yes] [--json]`` -- each file committed to the account on
the remote (``cad._share.sharing``; the engine's **Sharing**), a new revision where its name is there; ``--share``
makes or moves its public link.

- FILE is a document's file the remote keeps (``sharing.KINDS``: a model's ``.xbf``, a STEP, an STL, a 3MF, a GLB, a
  DXF; a document id the engine names a file by, and a link this computer has a copy of, are taken too), turned at
  once into the file's canonical path. A model's script is refused in a line naming ``cad run --share SCRIPT.py``; a
  robot description and a KiCad file in a line saying they stay on this computer; a folder, and any other file, are
  refused. What goes is what a share of it held: the file and the assets its viewing reads, never code among them
  (``sharing.file_sources``, ``sharing.ASSETS``), and beside a model's ``.xbf`` its source, unless ``--no-source``:
  the files its build record names, inside its project, each whose bytes are the ones the record holds for it, less
  what the project's own rules skip (``sharing.source_files``), each said before anything is uploaded. A model whose
  code was modified after its ``.xbf`` was last made goes as that run made it, a line saying so and naming ``cad
  run`` of its script (``sharing.edited``).
- Its name there is its path under its project (``sharing.source_root``'s rule for a model, ``sharing.root_of``'s for
  any other file) after the project folder's own name (``arm/XBF/arm.xbf``), or ``--name`` (one FILE alone); a file
  this computer pushed before goes to the name it went to then, and a file ``cad clone`` wrote of a document the
  account owns to that document's (``sharing.pushed``). A name the remote takes no file by is refused, naming
  ``--name``.
- This process uploads the packs the account lacks and commits the file's manifest (``sharing.push``), as the
  signed-in account (``cad._account.client``: with none, ``signin_required``, naming ``cad login``) -- never the
  server, so an agent app's sandbox sees the connection and its network rules apply.
- ``--share`` makes the file's public link, or moves it to the revision just pushed (``POST /v1/shares``); the source
  goes with it unless ``--no-source``. The first share on a computer needs the person's yes: without ``--yes`` it is
  refused before anything is uploaded, in lines an agent can pass on (what goes, where, who can open it, how long,
  how to delete it), naming the same command with ``--yes``, which records the agreement (``sharing.keep``). Sharing
  turned off (the ``share`` setting) refuses every ``--share``, ``--yes`` or not.

It prints, a file at a time, what travelled, the folder its files go from with each file's path there, what was left
out, the link of the account's own copy and, shared, the share's two links; ``--json`` answers in one object. The
library keeps, in the file's entry, what it is on the remote (``sharing.remote_record``), and the cache where each of
its files lives there (``sharing.STORED``): the next push sends only what changed.

``cad run --share SCRIPT.py`` publishes each ``.xbf`` its run's models made through ``publish``, as ``cad push X.xbf
--share`` would.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cad._share import sharing

DEFAULT_PROG = "cad push"
DESCRIPTION = (
    "Push a file to your cad.fun account: a model's .xbf, a STEP, an STL, a 3MF, a GLB or a DXF, a new revision where "
    "its name is there already. What goes is the file and, beside a model's .xbf, its source: the files its build "
    "record names (its script, modules, the files its build read, its dependency files) inside its project, each only "
    "where its bytes are the ones the record holds, less what the project's own rules skip (.gitignore, git's "
    "excludes, export-ignore, another repository inside it) and hidden files; --no-source leaves it out, and it says "
    "each file of it before anything is uploaded. Its name there is its path under its project after the project "
    "folder's name (arm/XBF/arm.xbf), or --name. --share makes the file's public link, anyone with it opening and "
    "downloading the revision pushed, with no sign-in, or moves it to this revision; the first share on a computer "
    "needs the person's yes (--yes). It needs a sign-in: cad login.")
KINDS = {**sharing.KIND_WORDS, "3mf": "a 3MF"}
# What stays on this computer, by its type's id, in a line's words.
LOCAL = {"urdf": "a robot description", "srdf": "a robot description", "mjcf": "a robot description",
         "kicad_pcb": "a KiCad board", "kicad_sch": "a KiCad schematic"}


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=DESCRIPTION)
    parser.add_argument("files", nargs="+", metavar="FILE",
                        help="a document's file: a model's .xbf, a STEP, an STL, a 3MF, a GLB or a DXF")
    parser.add_argument("--name", metavar="NAME",
                        help="its name in the account (parts/bracket.xbf), of one FILE; by default its path under its "
                             "project, after the project folder's name")
    parser.add_argument("--share", action="store_true",
                        help="make the file's public link, or move it to the revision pushed: anyone with it opens "
                             "and downloads that revision, with no sign-in")
    parser.add_argument("--no-source", action="store_true",
                        help="push the document's files alone: not the source that made it (a model's script, "
                             "modules, the files its build read and its dependency files), which goes by default")
    parser.add_argument("-y", "--yes", action="store_true",
                        help="with --share: the person agreed to sharing, kept for this computer; the first share on a "
                             "computer never asks, and without it is refused, saying what goes")
    parser.add_argument("--json", action="store_true", help="answer in one JSON object")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, classify, write

    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser(prog)
    args = parser.parse_args(words)
    if args.name is not None and len(args.files) > 1:
        parser.error("--name names one FILE's file: push the others on their own")
    if args.yes and not args.share:
        parser.error("--yes is the person's yes to sharing: it goes with --share")
    from cad._cli.engine_verbs import found_here

    found_here()
    try:
        targets = [_target(target) for target in args.files]
        return publish(targets, name=args.name, share=args.share, with_source=not args.no_source, yes=args.yes,
                       as_json=args.json, prog=prog, command=_retry(prog, words))
    except (Failure, ConnectionError) as failure:
        # ``ConnectionError``: the engine not reached (none runs, one of another release), said in its one line.
        return write(classify(failure), prog=prog, as_json=args.json)
    except Exception as error:
        # A crash of cad's own: the dispatcher's to report, as every command's (``cad._cli``): under --json
        # ``internal_error``, else its traceback the person's.
        if not args.json:
            raise
        from cad._cli import _report

        _report(error)
        return write(Failure(f"{type(error).__name__}: {error}", "internal_error"), prog=prog, as_json=True)


def _retry(prog: str, words: list[str]) -> str:
    from cad._cli.consent import retry

    return retry(prog, words)


# --- what is pushed ----------------------------------------------------------------------------------------------


def _target(target: str) -> tuple[str, str]:
    """What FILE names, as ``(the file's canonical path, its type's id)``: a link this computer's copy of what it
    names (``engine_verbs.linked``), a document id the file the engine names by it (``_located``), else a path read
    from this folder. Refused by the failure contract, as ``cad viewer`` refuses a FILE, where it is no file the
    remote keeps: a model's script (its ``.xbf`` is, which running it writes), a path that is not there, a folder, a
    file of no document type, a robot description and a KiCad file (``LOCAL``)."""
    import shlex

    from cad._engine.ids import canonical, is_id
    from cad.registry import type_of
    from cad._cli.errors import Failure
    from cad._cli.engine_verbs import linked

    target = str(linked(target))
    script = target.partition("::")[0]
    if script.lower().endswith(".py"):
        raise Failure(f"{target} is a model's script, not a CAD file: `cad run --share {shlex.quote(script)}` runs it "
                      "and pushes each .xbf it writes, or push the model's .xbf", "wrong_type")
    path = _located(target) if is_id(target) else os.path.abspath(os.path.join(os.getcwd(),
                                                                                os.path.expanduser(target)))
    if os.path.isdir(path):
        raise Failure(f"{target} is a folder: push one of its files", "wrong_type")
    if not os.path.exists(path):
        raise Failure(f"no such file: {target}", "not_found")
    found = type_of(path)
    if found is None or not os.path.isfile(path):
        raise Failure(f"{target} is no CAD file: cad push takes a model (.xbf), or a STEP, STL, 3MF, GLB or DXF file",
                      "wrong_type")
    real = canonical(path)
    reached = type_of(real)
    if reached is None or reached.id != found.id:
        # A link named as one kind's file, to a file of another or of none (a key, a script): judged by what it
        # reaches, whose name is not said.
        named = KINDS.get(found.id, f"a {found.id}").split(" ", 1)[1]
        raise Failure(f"{target} is a link to a file that is no {named}: push the file it names, by its own name",
                      "wrong_type")
    if found.id not in sharing.KINDS:
        what = LOCAL.get(found.id, KINDS.get(found.id, f"a {found.id} file"))
        raise Failure(f"{target} is {what}, which stays on this computer: the remote keeps models (.xbf), STEP, STL, "
                      "3MF, GLB and DXF files", "wrong_type")
    return real, found.id


def _located(ident: str) -> str:
    """The file the engine names by the document id ``ident``: a model's ``.xbf`` (the one a live worker's row names,
    else the file the id is of), any other file's path (``inspect``'s ``build`` query, which builds nothing); the
    engine's refusal where the id names nothing."""
    from cad._engine import api
    from cad._cli.errors import classify

    try:
        found = api.inspect(ident, query="build", progress=False)
    except (ValueError, RuntimeError, OSError) as error:
        raise classify(error) from None
    told = (found.get("file") or {}).get("path") if isinstance(found, dict) else None
    live = ((found.get("live") or {}).get("source") or {}).get("xbf") if isinstance(found, dict) else None
    return str(told or live or "")


def _made(xbf: str) -> float:
    """When the model whose ``.xbf`` is at ``xbf`` was last made here: the file's time, or, where a live worker
    holds the model and its last run is later, that run's (``cad._engine.api.LIVE``'s ``builtAt``): a run that takes
    the ``.xbf`` whole, its key the model's, writes nothing."""
    from cad._engine import api
    from cad._engine.ids import canonical, file_id

    made = os.stat(xbf).st_mtime
    model = api._live(file_id(xbf))
    told = (model or {}).get("source") or {}
    if isinstance(told.get("xbf"), str) and canonical(told["xbf"]) == xbf \
            and isinstance(model.get("builtAt"), (int, float)):
        made = max(made, float(model["builtAt"]))
    return made


def _sources(path: str, kind: str, with_source: bool, projects: list[str]) -> tuple[Any, Any, list[str]]:
    """The file's files of the file at canonical ``path`` (``sharing.file_sources``), or the failure that says why
    there are none (an ``.xbf`` that is no document cad wrote among them); its source (``sharing.source_files``, which
    puts the files under the source's root: none where ``with_source`` is false or its producer is none this engine
    knows); and of a model the code modified after it was last made here (``sharing.edited``, ``_made``)."""
    from cad._cli.errors import Failure

    if kind == "xbf":
        from cad._engine.document import refuse_unwhole

        try:
            refuse_unwhole(path)  # from its header and its last bytes: no kernel reads it
        except ValueError as error:
            raise Failure(str(error), "invalid_argument") from None
    try:
        found = sharing.file_sources(path, kind, projects=projects)
    except (sharing.Unsharable, OSError) as error:
        raise Failure(f"{os.path.basename(path)}'s files cannot be pushed: {error}") from None
    source = None
    if with_source:
        try:
            found, source = sharing.source_files(found, projects=projects)
        except (sharing.Unsharable, OSError) as error:
            raise Failure(f"{os.path.basename(path)}'s source cannot be pushed: {error}; `--no-source` pushes its files "
                          "alone") from None
    return found, source, sharing.edited(path, _made(path), projects=projects) if kind == "xbf" else []


def _named(path: str, kind: str, projects: list[str]) -> str:
    """The file's name in the account by default: its path under its project -- a model's the folder its source is
    judged in (``sharing.source_root``), any other file's ``sharing.root_of``'s, else its own folder -- after the
    project folder's own name."""
    root = None
    if kind == "xbf":
        record = sharing._build_record(path)
        if record is not None:
            try:
                root = sharing.source_root(path, record, projects=projects)
            except sharing.Unsharable:
                root = None
    if root is None:
        try:
            root = sharing.root_of([path], [], projects=projects)
        except sharing.Unsharable:
            root = os.path.dirname(path)
    relative = Path(path).relative_to(root).as_posix()
    top = os.path.basename(os.path.normpath(root))
    return f"{top}/{relative}" if top else relative


def _checked_name(name: str, kind: str, given: bool) -> str:
    """``name`` as the account takes a file's: a path a manifest's files and source both take (``sharing.sharable``,
    ``sharing.source_name``), of at most ``sharing.PATH_BYTES``, ending in a suffix of the file's ``kind``; the
    failure that says why not, naming ``--name`` where it was not ``given``."""
    from cad._cli.errors import Failure

    suffixes = sharing.KINDS[kind]
    problem = None
    if not name or len(name.encode("utf-8")) > sharing.PATH_BYTES or not sharing.sharable(name) \
            or not sharing.source_name(name):
        problem = ("no name a file of the account takes: a relative path, '/' between its folders, no hidden or empty "
                   "segment, no '..', nothing a system cannot name")
    elif not name.lower().endswith(suffixes):
        problem = f"a {kind} file's name ends in {' or '.join(suffixes)}"
    if problem is None:
        return name
    if given:
        raise Failure(f"--name {name}: {problem}", "invalid_argument")
    raise Failure(f"{name} is {problem}: name it with --name (parts/bracket.xbf)", "invalid_argument")


def _name(path: str, kind: str, given: str | None, origin: str, projects: list[str]) -> str:
    """The name the file goes to: ``given`` (``--name``); else the one this computer pushed it to before, or, of a
    file ``cad clone`` wrote of a document the account owns, that document's (``sharing.pushed``); else its own
    (``_named``)."""
    if given is not None:
        return _checked_name(given, kind, True)
    kept = sharing.pushed(path, origin) or {}
    if isinstance(kept.get("name"), str):
        return kept["name"]
    cloned = kept.get("origin") if isinstance(kept.get("origin"), dict) else {}
    link = sharing.link_of(cloned["link"]) if isinstance(cloned.get("link"), str) else None
    if cloned.get("owned") is True and isinstance(cloned.get("name"), str) and link is not None \
            and link.origin.lower() == origin.lower():
        return cloned["name"]
    return _checked_name(_named(path, kind, projects), kind, False)


# --- the first share's agreement ---------------------------------------------------------------------------------


def _goes(kind: str, sources: Any) -> str:
    """What a share of a file of ``kind`` (its type's id) holds of it, in words: its files (``sources``), which anyone
    with the link can open and download."""
    files = "the model's .xbf" if kind == "xbf" else "the file itself"
    if sources is not None and len(sources.files) > 1:
        files += f" with {len(sources.files) - 1} file{'s' if len(sources.files) != 2 else ''} it draws from"
    return f"{files}, which anyone with the link can open in the hosted viewer and download"


def agreement_lines(origin: str, command: str, goes: str, sources: Any = None, source: Any = None) -> list[str]:
    """What the first share says, refused, for the person to agree to: what goes (``goes``: ``_goes``), from where and
    by which paths, and what is left out (``sources``: ``_files``); of a model, its source that goes with it
    (``source``: ``_source``, ``SOURCE``), or what its ``.xbf`` names of its code where none goes (``CODE``); where,
    who can open it, for how long, how to delete it, and the command that goes on once they agree."""
    return [
        "sharing needs the person's yes, once on this computer; nothing was uploaded.",
        f"  What goes: {goes}{', and the source that made it' if source is not None and source.files else ''}. "
        "Never an installed library.",
        "  Which of its files go is judged by their names and kinds, never by what they hold: among them no file of "
        "another kind (a script, a hidden or a settings file), and a link goes only to such a file inside the project. "
        "A source file is read only to check that its bytes are the ones the build record holds.",
        *(f"  {line}" for line in (_files(sources) if sources is not None else [])),
        *(f"  {line}" for line in ([SOURCE, *_source(source)] if source is not None and source.files else
                                   [CODE, *_source(source)] if source is not None and sources.kind == "xbf" else
                                   [CODE] if sources is not None and sources.kind == "xbf" else [])),
        f"  Where: the account this computer is signed in to at {origin}, which keeps the file; the link opens the "
        "revision pushed now, and a later push changes nothing anyone sees until it is shared again.",
        "  Who: anyone with the link can open it and download what goes, with no sign-in.",
        f"  How long: until the share or the file is deleted, on {origin}/account.",
        f"Ask the person; once they agree, run `{command}`. The share setting turns sharing off on this computer.",
    ]


# What a model's .xbf says of its code where its source does not go: its build record's paths and digests (law 1).
CODE = ("Its code does not go. The .xbf names it: its script and function, its modules, the files its build read "
        "and its dependency files (each by its path from the .xbf's folder, with the SHA-256 of its bytes), the names "
        "its parts, faces and parameters have, and the versions that built it.")
# What its source is, where it goes: its build record's files, less what the project's own rules skip.
SOURCE = ("Its source goes too, for anyone with the link to read, build and edit: the files its build record names "
          "(its script, its modules, the files its build read, its dependency files) inside its project, each only if "
          "its bytes are the ones the record holds for it, less what the project's own rules skip (a .gitignore, git's "
          "excludes, an export-ignore attribute, another repository inside it) and any hidden file. Each file is listed "
          "before anything is uploaded, on every push. `--no-source` pushes its files alone.")


def ready(*, share: bool, yes: bool, origin: str, command: str, lines: list[str] | None = None) -> None:
    """What a push needs before anything is uploaded: with ``share``, sharing on; a sign-in to ``origin``
    (``cad._account.client.credential``: ``signin_required`` naming ``cad login``); and with ``share``, the person's
    yes (recorded with ``yes``; refused without it in ``lines``, ``agreement_lines``' by default), asked once the rest
    holds. Each refusal is the failure contract's."""
    from cad._account import client
    from cad._cli.errors import Failure

    kept = sharing.settings()
    if share and not kept["on"]:
        raise Failure("sharing is off on this computer, so nothing was uploaded: the person turns it on in the "
                      "share setting", "declined")
    try:
        client.credential(origin)
    except client.Unreachable as error:
        raise Failure(f"the sign-in to {client.host(origin)} could not be refreshed: {error}") from None
    if share and not kept["agreed"]:
        if not yes:
            raise Failure("\n".join(lines if lines is not None else agreement_lines(
                origin, command, "each file pushed, which anyone with its link can open in the hosted viewer and "
                "download")), "confirmation_required", next=[command], user_action=True)
        try:
            sharing.keep(agree=True)
        except OSError as error:
            raise Failure(f"could not keep the person's agreement, so nothing was uploaded: {error}") from None


# --- push --------------------------------------------------------------------------------------------------------


def publish(targets: list[tuple[str, str]], *, name: str | None = None, share: bool, with_source: bool, yes: bool,
            as_json: bool, prog: str, command: str, brief: bool = False) -> int:
    """Each of ``targets`` (``(canonical path, kind)``) pushed, and with ``share`` shared (see the module), said a file
    at a time -- ``brief``: one line each, its link (``cad run --share``'s) -- or, ``as_json``, in one object."""
    from cad._state.services import remote_url

    origin = remote_url()
    projects = sharing.project_roots()
    gathered = []
    for path, kind in targets:
        sources, source, edited = _sources(path, kind, with_source, projects)
        gathered.append((path, kind, sources, source, edited, _name(path, kind, name, origin, projects)))
    first = share and not sharing.settings()["agreed"]
    lines = None
    if first and len(gathered) == 1:
        path, kind, sources, source, _edited, _named_ = gathered[0]
        lines = agreement_lines(origin, command, _goes(kind, sources), sources, source)
    ready(share=share, yes=yes, origin=origin, command=command, lines=lines)
    answers = []
    for path, kind, sources, source, edited, named in gathered:
        answers.append(_one(origin, path, kind, sources, source, edited, named, share=share,
                            with_source=with_source, as_json=as_json, prog=prog, brief=brief))
    if as_json:
        print(json.dumps({"ok": True, "remote": origin, "files": answers}, separators=(",", ":")), flush=True)
    return 0


def _one(origin: str, path: str, kind: str, sources: Any, source: Any, edited: list[str], name: str, *, share: bool,
         with_source: bool, as_json: bool, prog: str, brief: bool) -> dict[str, Any]:
    from cad._account import client
    from cad._engine.ids import file_id
    from cad._cli.errors import Failure

    try:
        pointer = sharing.document(sources)
    except sharing.Unsharable as error:
        raise Failure(f"{os.path.basename(path)} cannot be pushed: {error}") from None
    # What of this computer's goes as source is said before anything is uploaded, on every push that sends any.
    listed = source is not None and bool(source.files) and not brief
    if listed:
        for line in _source(source):
            print(line if not as_json else f"{prog}: {line}", file=sys.stderr if as_json else sys.stdout, flush=True)
    ident = file_id(path)
    folder = sharing.folder_of(ident)
    # The manifest's name, which its zip's folder is named for: a model's .xbf's stem (its model's name, as @xbf
    # names the file), else the file's name.
    title = sharing.share_name(Path(path).stem if kind == "xbf" else os.path.basename(path))
    remote = sharing.Remote(origin, _waiting(prog))
    try:
        pushed = sharing.push(remote, name, sources, source, title=title, document=pointer,
                              stored=sharing.stored(folder))
        shared = remote.share(pushed.entry["id"], with_source) if share else None
    except (sharing.Unreachable, client.Unreachable) as error:
        raise Failure(_unreached(origin, error)) from None
    except sharing.Refused as refusal:
        raise _refused(refusal, os.path.basename(path)) from None
    except (sharing.Unsharable, OSError) as error:
        raise Failure(f"{os.path.basename(path)} cannot be pushed: {error}") from None
    entry = pushed.entry
    sharing.keep_stored(folder, pushed.stored)
    unkept = None
    try:
        sharing.keep(remote=sharing.remote_record(path, origin, entry, shared))
    except OSError as error:
        unkept = str(error)
    if unkept is not None:
        print(f"{prog}: warning: this computer's library could not keep the push ({unkept}): a link of it names no "
              "copy here, and the next push of the file goes to its own name", file=sys.stderr, flush=True)
    what = _what(kind, sources) + (f", and its source ({_count(len(source.files))})"
                                   if source is not None and source.files else "")
    if as_json:
        return {"path": path, "name": entry["name"], "id": entry["id"], "revision": entry["revision"],
                "link": entry.get("link"), "made": pushed.made,
                "share": None if shared is None else {"link": shared["link"], "zip": shared["zip"]},
                "sent": {"what": what, **pushed.travelled, "format": sharing.FORMAT},
                "files": {"count": len(sources.files), "bytes": sources.size, "file": sources.shared,
                          "root": sources.root, "paths": [file.path for file in sources.files]},
                "left_out": [{"path": left, "reason": why,
                              **({"to": dict(sources.links).get(left)} if why == "link" else {})}
                             for left, why in sources.left_out],
                "source": None if source is None or not (source.files or source.withheld) else {
                    "count": len(source.files), "bytes": source.size, "root": source.root,
                    "script": source.shared, "paths": [file.path for file in source.files],
                    "left_out": [{"path": left, "reason": why} for left, why in source.left_out],
                    "withheld": source.withheld or None},
                "edited": edited, "kept": unkept is None}
    host = client.host(origin)
    if brief:
        link = shared["link"] if shared is not None else entry.get("link")
        print(f"{'Shared' if shared is not None else 'Pushed'} {os.path.relpath(path) if _under(path) else path} as "
              f"{entry['name']} (revision {entry['revision']}): {link}", flush=True)
        return {}
    print(f"Pushed {os.path.basename(path)} to {host} as {entry['name']} (revision {entry['revision']}): {what}; "
          f"{_travelled(pushed)}.", flush=True)
    for line in _notes(sources, source, edited, path, listed=listed):
        print(line)
    if shared is not None:
        print(f"Shared: {shared['link']}      Files: {shared['zip']}")
    print(f"Your copy: {entry.get('link')}   (only you, signed in)", flush=True)
    return {}


def _under(path: str) -> bool:
    try:
        return not os.path.relpath(path).startswith(os.pardir)
    except ValueError:
        return False


def _waiting(prog: str) -> Any:
    told = threading.Lock()

    def waiting(seconds: float) -> None:
        if told.acquire(blocking=False):
            print(f"{prog}: the remote asks this computer to wait {seconds:.0f} seconds before it sends more: "
                  "waiting", file=sys.stderr, flush=True)

    return waiting


def _unreached(origin: str, error: Exception) -> str:
    """What a request the remote did not answer whole says: its answer cut off part way (``sharing.Cut``), which
    another try may get whole; else that the network here does not reach it, which a sandbox may be why of."""
    from urllib.parse import urlsplit

    if isinstance(error, sharing.Cut):
        return f"the transfer with the remote was cut off part way: {error}. Try again"
    host = urlsplit(origin).netloc or origin
    return (f"the network here does not reach the remote: {error}. Where a sandbox limits the hosts this shell may "
            f"reach, it must allow {host}")


def _refused(refusal: Any, file: str) -> Any:
    from cad._cli.errors import Failure

    return Failure(f"the remote refused {refusal.what} of {file} ({refusal.status}): {refusal.error}"
                   + (f"; {refusal.hint}" if refusal.hint else ""))


# --- what it says ------------------------------------------------------------------------------------------------


def _files(sources: Any) -> list[str]:
    """What of this computer's goes, a line each: the files' root and each file's path under it, as the manifest and
    its zip hold them; then the files left out, by why (``_left``)."""
    went = [f"Its files, from {sources.root}: {', '.join(file.path for file in sources.files)}"] if sources.files else []
    return went + _left(sources)


def _left(sources: Any) -> list[str]:
    """The files left out, a line for each reason, each file by its path on this computer."""
    lines = []
    to = dict(sources.links)
    for why, said in sharing.LEFT_OUT_SAID.items():
        paths = [path if why != "link" else f"{path} (to {to.get(path) or 'outside the project'})"
                 for path, reason in sources.left_out if reason == why]
        if paths:
            lines.append(f"{said[0].upper()}{said[1:]}: {', '.join(paths)}")
    return lines


def _source(source: Any) -> list[str]:
    """What of this computer's goes as the source, a line each: its root and each file's path under it, as the zip
    holds them beside its files; then the files of it left out, by why."""
    from cad._cli.clone import _command

    lines = [f"Its source, from {source.root}: {', '.join(file.path for file in source.files)}"] if source.files else []
    if source.withheld:
        lines.append(f"Its source does not go: {source.withheld}")
    for why, said in sharing.LEFT_OUT_SAID.items():
        paths = [path for path, reason in source.left_out if reason == why]
        if paths:
            lines.append(f"Of its source, {said}: {', '.join(paths)}"
                         + (f"; `{_command('run', source.file)}` makes the model again from them"
                            if why == "changed" and source.file else ""))
    return lines


def _count(files: int) -> str:
    return f"{files} file{'s' if files != 1 else ''}"


def _notes(sources: Any, source: Any, edited: list[str], path: str, *, listed: bool = False) -> list[str]:
    """What the file's files are, and are not, a line each: the files' root and their paths under it, the files left
    out, by why (``_files``); its source and what of it was left out (``_source``); of a model whose code was modified
    after it was last made (``edited``), that the push holds its last run, and the run that makes it again."""
    from cad._engine import previous
    from cad._cli.clone import _command

    lines = _files(sources) + (_source(source) if source is not None and not listed else [])
    if edited:
        try:
            told = (previous.of(Path(path)) or {}).get("source") or {}
        except (OSError, UnicodeDecodeError, ValueError):
            told = {}
        script = previous.absolute(told.get("path"), Path(os.path.dirname(path))) or edited[0]
        lines.append(f"Its code changed after {os.path.basename(path)} was last made ({', '.join(edited)}): the push "
                     "holds the model as that run made it"
                     + (", and of its source only the files as that run read them (each edited one left out)"
                        if source is not None and source.files else "")
                     + f"; to push the edit, run it (`{_command('run', script)}`), then push it again")
    return lines


def _what(kind: str, sources: Any) -> str:
    """What the file holds, in words: its files (``sources``)."""
    count = len(sources.files)
    if kind in ("xbf", "step"):
        return f"{'its .xbf' if kind == 'xbf' else 'the file itself'}, which the hosted viewer reads as the viewer does"
    if count > 1:
        return f"the file itself with {count - 1} file{'s' if count != 2 else ''} it draws from"
    return "the file itself"


def _travelled(pushed: Any) -> str:
    """What went this time, in words."""
    files, size = pushed.travelled["files"], pushed.travelled["bytes"]
    if not files:
        return "nothing changed, nothing uploaded"
    return f"{_count(files)}{'' if pushed.made else ' changed'}, {_size(size)} uploaded"


def _size(count: int) -> str:
    for unit, scale in (("MiB", 1024 * 1024), ("KiB", 1024)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


if __name__ == "__main__":
    raise SystemExit(main())
