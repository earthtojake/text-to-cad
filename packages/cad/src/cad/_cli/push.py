"""``cad push FILE... [--name NAME] [--share] [--no-source] [--yes] [--json]`` -- each file committed to the account on
the remote (``cad._share.sharing``; the engine's **Sharing**): the next version of the account's document of its
name, or a new one; ``--share`` makes it readable by anyone with its link.

- FILE is a document's file the remote keeps (``sharing.KINDS``: a model's ``.xbf``, a STEP, an STL, a 3MF, a GLB, a
  DXF; a link this computer has a copy of is taken too), turned at once into the file's canonical path. A model's
  script is refused in a line naming the ``cad build SCRIPT.py::MODEL`` that writes its ``.xbf``; a robot description
  and a KiCad file in a line saying they stay on this computer; a folder, and any other file, are refused. What goes
  is the file and the assets its viewing reads, never code among them (``sharing.file_sources``, ``sharing.ASSETS``),
  and beside a model's ``.xbf`` its source, unless ``--no-source``: the files its build record names, inside its
  project, each whose bytes are the ones the record holds for it, less what the project's own rules skip
  (``sharing.source_files``), each said before anything is uploaded. A model whose code was modified after its
  ``.xbf`` was last made goes as that build made it, a line saying so and naming the ``cad build`` of its script
  (``sharing.edited``).
- Its name there is its path under its project (``sharing.source_root``'s rule for a model, ``sharing.root_of``'s for
  any other file) after the project folder's own name (``arm/XBF/arm.xbf``), or ``--name`` (one FILE alone); a file
  this computer pushed before goes to the name it went to then, and a file ``cad clone`` wrote of a document the
  account owns to that document's (``sharing.pushed``). One name is one document of the account's: a push to a name
  that is there is its next version, whichever computer pushed the last. A name the remote takes no document by is
  refused, naming ``--name``.
- This process uploads each file whose bytes the account lacks, by a link the remote signs for it, and commits the
  document (``sharing.push``), as the signed-in account (``cad._account.client``: with none, ``signin_required``,
  naming ``cad login``) -- never the viewer service, so an agent app's sandbox sees the connection and its network
  rules apply.
- ``--share`` makes the document readable by anyone with its link, which is the document's own: sharing is a flag
  on it, so a later push of the file changes what they see, shared again or not, until the person stops sharing it
  or deletes it. So a push to a document that is shared already (``_before``: the one this computer pushed the file
  as, read first) is a share too, and is held to the same two rules. The first share on a computer needs the
  person's yes: without ``--yes`` it is refused before anything is uploaded, in lines an agent can pass on (what
  goes, where, who can open it, how long, how to end it), naming the same command with ``--yes``, which records the
  agreement (``sharing.keep``). Sharing turned off (the ``share`` setting) refuses every share, ``--yes`` or not.

It prints, a file at a time, what travelled, the folder its files go from with each file's path there, what was left
out, the document's link and who can open it; ``--json`` answers in one object. The library keeps, in the file's
entry, what it is on the remote (``sharing.remote_record``: the document's id, its name and the version pushed), so
its link names the file here and the next push goes to the same document. Nothing else is kept: the account says
which bytes it holds, each time, and only the others travel.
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
    "Push a file to your cad.fun account: a model's .xbf, a STEP, an STL, a 3MF, a GLB or a DXF, the next version of "
    "your document of its name, or a new document. What goes is the file and, beside a model's .xbf, its source: the "
    "files its build record names (its script, modules, the files its build read, its dependency files) inside its "
    "project, each only where its bytes are the ones the record holds, less what the project's own rules skip "
    "(.gitignore, git's excludes, export-ignore, another repository inside it) and hidden files; --no-source leaves "
    "it out, and it says each file of it before anything is uploaded. Only the files the account lacks are uploaded. "
    "Its name there is its path under its project after the project folder's name (arm/XBF/arm.xbf), or --name. It "
    "prints the document's link, which only you open, signed in, unless it is shared. --share shares it: anyone with "
    "its link opens and downloads it, with no sign-in, as it is now and as each later push leaves it, until you stop "
    "sharing it or delete it; the first share on a computer needs the person's yes (--yes), and so does a push to a "
    "document that is shared already. It needs a sign-in: cad login.")
KINDS = {**sharing.KIND_WORDS, "3mf": "a 3MF"}
# What stays on this computer, by its type's id, in a line's words.
LOCAL = {"urdf": "a robot description", "srdf": "a robot description", "mjcf": "a robot description",
         "kicad_pcb": "a KiCad board", "kicad_sch": "a KiCad schematic", "gsl": "a GSL model"}


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.engine_verbs import _OWN_PAGE
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=DESCRIPTION)
    parser.add_argument("files", nargs="+", metavar="FILE",
                        help="a document's file: a model's .xbf, a STEP, an STL, a 3MF, a GLB or a DXF" + _OWN_PAGE)
    parser.add_argument("--name", metavar="NAME",
                        help="its name in the account (parts/bracket.xbf), of one FILE; by default its path under its "
                             "project, after the project folder's name")
    parser.add_argument("--share", action="store_true",
                        help="share the document: anyone with its link opens and downloads it, with no sign-in, as "
                             "it is now and as each later push leaves it")
    parser.add_argument("--no-source", action="store_true",
                        help="push the document's files alone: not the source that made it (a model's script, "
                             "modules, the files its build read and its dependency files), which goes by default")
    parser.add_argument("-y", "--yes", action="store_true",
                        help="the person agreed to sharing, kept for this computer; the first share on a computer "
                             "(--share, or a push to a document that is shared already) never asks, and without it is "
                             "refused, saying what goes")
    parser.add_argument("--json", action="store_true", help="answer in one JSON object")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, classify, write

    words = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser(prog)
    args = parser.parse_args(words)
    if args.name is not None and len(args.files) > 1:
        parser.error("--name names one FILE's file: push the others on their own")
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
    """What FILE names, as ``(the file's canonical path, its type's id)``: a link to a page of this computer's viewer
    the file it shows (``engine_verbs.linked``), else a path read from this folder. A document's link is refused: it
    is in the account already, and a push takes a file of this computer's. Refused by the failure contract, as
    ``cad viewer`` refuses a FILE, where it is no file the remote keeps: a model's script (its ``.xbf`` is, which running it writes), a path that is not there, a folder, a
    file of no document type, a robot description, a KiCad file and a GSL model (``LOCAL``)."""
    from cad._engine.ids import canonical
    from cad.registry import type_of
    from cad._cli.errors import Failure
    from cad._cli import remote
    from cad._cli.engine_verbs import linked

    if remote.names(target):
        raise remote.here(target, "cad push", "a file of this computer's, and makes it the document's next version "
                          "by its name (--name)")
    target = str(linked(target))
    script = target.partition("::")[0]
    if script.lower().endswith(".py"):
        from cad._cli.clone import _command

        built = _command("build", target if "::" in target else f"{script}::MODEL")
        raise Failure(f"{target} is a model's script, not a CAD file: build the model (`{built}`), then push the "
                      ".xbf that writes", "wrong_type")
    path = os.path.abspath(os.path.join(os.getcwd(), os.path.expanduser(target)))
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
        raise Failure(f"{path}'s files cannot be pushed: {error}") from None
    source = None
    if with_source:
        try:
            found, source = sharing.source_files(found, projects=projects)
        except (sharing.Unsharable, OSError) as error:
            raise Failure(f"{path}'s source cannot be pushed: {error}; `--no-source` pushes its files "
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
    """``name`` as the account takes a document's: a path a document's files and source both take
    (``sharing.sharable``, ``sharing.source_name``), of at most ``sharing.PATH_BYTES``, ending in a suffix of the
    file's ``kind``; the failure that says why not, naming ``--name`` where it was not ``given``."""
    from cad._cli.errors import Failure

    suffixes = sharing.KINDS[kind]
    problem = None
    if not name or len(name.encode("utf-8")) > sharing.PATH_BYTES or not sharing.sharable(name) \
            or not sharing.source_name(name):
        problem = ("no name a document of the account takes: a relative path, '/' between its folders, no hidden or "
                   "empty segment, no '..', nothing a system cannot name")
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
    """What a shared document of ``kind`` (its type's id) holds, in words: its files (``sources``), which anyone with
    the link can open and download."""
    files = "the model's .xbf" if kind == "xbf" else "the file itself"
    if sources is not None and len(sources.files) > 1:
        files += f" with {len(sources.files) - 1} file{'s' if len(sources.files) != 2 else ''} it draws from"
    return f"{files}, which anyone with the link can open in the hosted viewer and download"


def agreement_lines(origin: str, command: str, goes: str, sources: Any = None, source: Any = None) -> list[str]:
    """What the first share says, refused, for the person to agree to: what goes (``goes``: ``_goes``), from where and
    by which paths, and what is left out (``sources``: ``_files``); of a model, its source that goes with it
    (``source``: ``_source``, ``SOURCE``), or what its ``.xbf`` names of its code where none goes (``CODE``); where,
    who can open it, for how long, how to end it, and the command that goes on once they agree."""
    return [
        "sharing needs the person's yes, once on this computer; nothing was uploaded.",
        f"  What goes: {goes}{', and the source that made it' if source is not None and source.files else ''}. "
        "Never an installed library.",
        "  Which of its files go is judged by their names and kinds, never by what they hold: among them no file of "
        "another kind (a script, a hidden or a settings file), and a link goes only to such a file inside the project. "
        "A source file is read only to check that its bytes are the ones the build record holds.",
        *(f"  {line}" for line in (_files(sources) if sources is not None else [])),
        *(f"  {line}" for line in ([SOURCE, *_source(source, sources.file)] if source is not None and source.files else
                                   [CODE, *_source(source, sources.file)] if source is not None
                                   and sources.kind == "xbf" else
                                   [CODE] if sources is not None and sources.kind == "xbf" else [])),
        f"  Where: the account this computer is signed in to at {origin}, which keeps the document. Its link is the "
        "document's own: it opens the document as it is, so each later push of the file changes what anyone with the "
        "link sees, for as long as it is shared.",
        "  Who: anyone with the link can open it and download what goes, with no sign-in.",
        f"  How long: until the person stops sharing it or deletes it, on its page at {origin} (`cad delete LINK` "
        "deletes it too).",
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


def ready(*, share: bool, yes: bool, origin: str, command: str, lines: list[str] | None = None,
          already: Sequence[str] = ()) -> None:
    """What a share needs before anything is uploaded (``share``: asked with ``--share``, or a push to a document that
    is shared already, ``already`` naming each such file's): sharing on, and the person's yes (recorded with ``yes``;
    refused without it in ``lines``, ``agreement_lines``' by default). Each refusal is the failure contract's. A push
    that shares nothing needs neither."""
    from cad._cli.errors import Failure

    if not share:
        return
    kept = sharing.settings()
    shared = (f"{', '.join(already)} {'is' if len(already) == 1 else 'are'} shared already, so a push changes what "
              "anyone with the link sees; ") if already else ""
    if not kept["on"]:
        raise Failure(f"{shared}sharing is off on this computer, so nothing was uploaded: the person turns it on in "
                      "the share setting" + (", or stops sharing the document on its page" if already else ""),
                      "declined")
    if not kept["agreed"]:
        if not yes:
            said = lines if lines is not None else agreement_lines(
                origin, command, "each file pushed, which anyone with its link can open in the hosted viewer and "
                "download")
            raise Failure("\n".join([*([shared.rstrip("; ") + "."] if already else []), *said]),
                          "confirmation_required", next=[command], user_action=True)
        try:
            sharing.keep(agree=True)
        except OSError as error:
            raise Failure(f"could not keep the person's agreement, so nothing was uploaded: {error}") from None


def signed_in(origin: str) -> None:
    """A sign-in to ``origin``, which every push needs (``cad._account.client.credential``: ``signin_required``
    naming ``cad login`` where there is none)."""
    from cad._account import client
    from cad._cli.errors import Failure

    try:
        client.credential(origin)
    except client.Unreachable as error:
        raise Failure(f"the sign-in to {client.host(origin)} could not be refreshed: {error}") from None


def _before(account: Any, path: str, name: str) -> dict[str, Any] | None:
    """The account's document the file at ``path`` goes to as ``name``, as it is before this push: the read of the
    one this computer pushed it as, or cloned as its owner (``sharing.pushed``), where it is the account's document
    of that name still; None where the library keeps none, where it is gone, or where it is of another name now (the
    push then goes to whichever document has the name, or makes one)."""
    from cad._account import client
    from cad._cli.errors import Failure
    from cad._engine.ids import is_id

    kept = sharing.pushed(path, account.origin) or {}
    cloned = kept.get("origin") if isinstance(kept.get("origin"), dict) else {}
    link = sharing.link_of(cloned["link"]) if isinstance(cloned.get("link"), str) else None
    ident = kept.get("id") if "origin" not in kept else (
        cloned.get("id") if cloned.get("owned") is True and link is not None
        and link.origin.lower() == account.origin.lower() else None)
    if not is_id(ident):
        return None
    try:
        read = account.read(ident)
    except (sharing.Unreachable, client.Unreachable) as error:
        raise Failure(_unreached(account.origin, error)) from None
    except sharing.Refused as refusal:
        if refusal.status == 404:
            return None
        raise _refused(refusal, path) from None
    return read if read.get("location") == name else None


# --- push --------------------------------------------------------------------------------------------------------


def publish(targets: list[tuple[str, str]], *, name: str | None = None, share: bool, with_source: bool, yes: bool,
            as_json: bool, prog: str, command: str) -> int:
    """Each of ``targets`` (``(canonical path, kind)``) pushed, and with ``share`` shared (see the module), said a file
    at a time or, ``as_json``, in one object."""
    from cad._state.services import remote_url

    origin = remote_url()
    projects = sharing.project_roots()
    gathered = []
    for path, kind in targets:
        sources, source, edited = _sources(path, kind, with_source, projects)
        gathered.append((path, kind, sources, source, edited, _name(path, kind, name, origin, projects)))
    signed_in(origin)
    account = sharing.Account(origin, _waiting(prog))
    before = [_before(account, path, named) for path, _kind, _sources_, _source_, _edited, named in gathered]
    already = [row[0] for row, read in zip(gathered, before) if read is not None and read.get("shared") is True]
    lines = None
    if (share or already) and not sharing.settings()["agreed"] and len(gathered) == 1:
        path, kind, sources, source, _edited, _named_ = gathered[0]
        lines = agreement_lines(origin, command, _goes(kind, sources), sources, source)
    ready(share=share or bool(already), yes=yes, origin=origin, command=command, lines=lines, already=already)
    answers = []
    for (path, kind, sources, source, edited, named), read in zip(gathered, before):
        answers.append(_one(account, path, kind, sources, source, edited, named, read, share=share,
                            as_json=as_json, prog=prog))
    if as_json:
        print(json.dumps({"ok": True, "remote": origin, "files": answers}, separators=(",", ":")), flush=True)
    return 0


def _one(account: Any, path: str, kind: str, sources: Any, source: Any, edited: list[str], name: str,
         before: dict[str, Any] | None, *, share: bool, as_json: bool, prog: str) -> dict[str, Any]:
    from cad._account import client
    from cad._cli.errors import Failure

    origin = account.origin
    # What of this computer's goes as source is said before anything is uploaded, on every push that sends any.
    listed = source is not None and bool(source.files)
    if listed:
        for line in _source(source, path):
            print(line if not as_json else f"{prog}: {line}", file=sys.stderr if as_json else sys.stdout, flush=True)
    try:
        pushed = sharing.push(account, name, sources, source, shared=True if share else None)
    except (sharing.Unreachable, client.Unreachable) as error:
        raise Failure(_unreached(origin, error)) from None
    except sharing.Refused as refusal:
        raise _refused(refusal, path) from None
    except (sharing.Unsharable, OSError) as error:
        raise Failure(f"{path} cannot be pushed: {error}") from None
    read = pushed.read
    named = read["location"] if isinstance(read.get("location"), str) and read["location"] else name
    link = sharing.Link(origin, read["id"]).view
    shared = read.get("shared") is True
    # Whether this push made the document, and whether it changed it: one read before it was there (the remote says
    # a document never changed since it was made is new, each time), and changed where its version is another now.
    known = before is not None and before.get("id") == read["id"]
    made = pushed.made and not known
    changed = True if made else before.get("version") != read["version"] if known else None
    unkept = None
    try:
        sharing.keep(remote=sharing.remote_record(path, origin, read["id"], named, read["version"]))
    except OSError as error:
        unkept = str(error)
    if unkept is not None:
        print(f"{prog}: warning: this computer's library could not keep the push ({unkept}): its link names no "
              "copy here", file=sys.stderr, flush=True)
    what = _what(kind, sources) + (f", and its source ({_count(len(source.files))})"
                                   if source is not None and source.files else "")
    if as_json:
        return {"path": path, "name": named, "id": read["id"], "version": read["version"], "link": link,
                "made": made, "changed": changed, "shared": shared,
                "sent": {"what": what, **pushed.travelled},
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
    state = ("a new document" if made else "its next version" if changed else "unchanged" if changed is False
             else "your document of that name")
    print(f"Pushed {path} to {client.host(origin)} as {named} ({state}): {what}; {_travelled(pushed)}.", flush=True)
    for line in _notes(sources, source, edited, path, listed=listed):
        print(line)
    print(f"Link: {link}   ({'shared: anyone with the link opens and downloads it' if shared else 'only you, signed in'})",
          flush=True)
    return {}


def _waiting(prog: str) -> Any:
    told = threading.Lock()

    def waiting(seconds: float) -> None:
        if told.acquire(blocking=False):
            print(f"{prog}: the remote asks this computer to wait {seconds:.0f} seconds before it sends more: "
                  "waiting", file=sys.stderr, flush=True)

    return waiting


def _unreached(origin: str, error: Exception) -> str:
    """What a request the remote did not answer whole says: its answer cut off part way (``sharing.Cut``), which
    another try may get whole; else that the network here does not reach it, which a sandbox may be why of: the
    remote's own host, and the one its files are stored at, which an upload's and a download's link names."""
    from urllib.parse import urlsplit

    if isinstance(error, sharing.Cut):
        return f"the transfer with the remote was cut off part way: {error}. Try again"
    host = urlsplit(origin).netloc or origin
    return (f"the network here does not reach the remote: {error}. Where a sandbox limits the hosts this shell may "
            f"reach, it must allow {host}, and the host its files are stored at, which its links for an upload and a "
            "download name")


def _refused(refusal: Any, file: str) -> Any:
    from cad._cli.errors import Failure

    return Failure(f"the remote refused {refusal.what} of {file} ({refusal.status}): {refusal.error}"
                   + (f"; {refusal.hint}" if refusal.hint else ""))


# --- what it says ------------------------------------------------------------------------------------------------


def _files(sources: Any) -> list[str]:
    """What of this computer's goes, a line each: the files' root and each file's path under it, as the document
    holds them; then the files left out, by why (``_left``)."""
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


def _build(xbf: str | None, script: str) -> str:
    """The command that builds the model at ``xbf`` again from ``script``: ``cad build SCRIPT::MODEL``, its model the
    function its build record names; the script alone where it names none."""
    from cad._cli.clone import build_command
    from cad._engine import previous

    try:
        told = (previous.of(Path(xbf)) or {}).get("source") or {} if xbf else {}
    except (OSError, UnicodeDecodeError, ValueError):
        told = {}
    return build_command(script, told.get("function"))


def _source(source: Any, xbf: str | None = None) -> list[str]:
    """What of this computer's goes as the source of the model at ``xbf``, a line each: its root and each file's path
    under it, as the document holds them beside its files; then the files of it left out, by why."""
    lines = [f"Its source, from {source.root}: {', '.join(file.path for file in source.files)}"] if source.files else []
    if source.withheld:
        lines.append(f"Its source does not go: {source.withheld}")
    for why, said in sharing.LEFT_OUT_SAID.items():
        paths = [path for path, reason in source.left_out if reason == why]
        if paths:
            lines.append(f"Of its source, {said}: {', '.join(paths)}"
                         + (f"; `{_build(xbf, source.file)}` makes the model again from them"
                            if why == "changed" and source.file else ""))
    return lines


def _count(files: int) -> str:
    return f"{files} file{'s' if files != 1 else ''}"


def _notes(sources: Any, source: Any, edited: list[str], path: str, *, listed: bool = False) -> list[str]:
    """What the file's files are, and are not, a line each: the files' root and their paths under it, the files left
    out, by why (``_files``); its source and what of it was left out (``_source``); of a model whose code was modified
    after it was last made (``edited``), that the push holds its last build, and the build that makes it again."""
    from cad._engine import previous

    lines = _files(sources) + (_source(source, path) if source is not None and not listed else [])
    if edited:
        try:
            told = (previous.of(Path(path)) or {}).get("source") or {}
        except (OSError, UnicodeDecodeError, ValueError):
            told = {}
        script = previous.absolute(told.get("path"), Path(os.path.dirname(path))) or edited[0]
        lines.append(f"Its code changed after {path} was last made ({', '.join(edited)}): the push "
                     "holds the model as that build made it"
                     + (", and of its source only the files as that build read them (each edited one left out)"
                        if source is not None and source.files else "")
                     + f"; to push the edit, build it (`{_build(path, script)}`), then push it again")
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
        return "nothing uploaded, the account holds every file of it"
    return f"{_count(files)}, {_size(size)} uploaded"


def _size(count: int) -> str:
    for unit, scale in (("MiB", 1024 * 1024), ("KiB", 1024)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


if __name__ == "__main__":
    raise SystemExit(main())
