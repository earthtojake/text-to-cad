"""``cad clone LINK [FOLDER]`` -- the files of a document on the remote, the account's own or one shared by its link,
written into a folder of this computer's, and the file added to its library with the link it came from
(``cad._share.sharing``; the engine's **Sharing**): ``cad push``'s match.

LINK is a document's link (``<origin>/p/<id>``). This process reads the document (``GET /api/documents/<id>``: its
files and its source, each by its name, its size and the SHA-256 of its bytes) and then each file
(``GET /api/documents/<id>/file?name=``, which redirects to a link that reads its bytes: ``sharing.written``), as
``cad push`` uploads, so an agent app's sandbox sees the connection and its network rules apply; the viewer service
is never asked. Signed in to the link's origin, it asks as the account, which reads its own documents and any shared
one; signed out, as anyone, who reads a shared one. The account's token goes only to the origin it belongs to
(``cad._account.client``: ``CAD_TOKEN`` to the configured remote alone, a sign-in to the origin it was made with,
over https or to this computer itself), so a link to another origin is cloned as anyone's, and the redirect to a
file's bytes, which is to another origin, is followed without it. Its files go into FOLDER (``./<its file's name,
less its suffix>`` by default), which is refused where it is there and holds anything, and every name the read lists
is refused that would land outside it (an absolute path, a ``..``, a drive: ``sharing.entries``); a document, or a
FOLDER, that would write a version control's files (a ``.git``, or a repository's bare form) is refused whole, since
a later command there, such as ``git status``, would run what their settings name (``sharing.controlled``,
``sharing.unsafe_folder``); so is a document listing any file that is neither an asset of its kind nor a file a
source takes -- a hidden file, an agent's settings or instructions, a file Python or a loader runs without reading
it as text (compiled code, an extension module, a library, a path file), a file Python runs at start-up
(``sharing.Foreign``: no file cad pushes holds one). Each file is kept only as the bytes its read names (their size,
their SHA-256); they are written beside FOLDER first and moved in once all are whole, so a refused or broken clone
leaves nothing (``sharing.written``). The document is its own file, the first the read lists, there at once: a
model's ``.xbf`` is read as any ``.xbf`` is, to open, inspect, measure and export. A model's source, where the
document holds it, is written beside it where its project held it, so a person or an agent can read, build and edit
it, and only what the build record the ``.xbf`` holds names, byte for byte: a source file the record does not name,
or of other bytes than it holds, refuses the whole clone, and nothing is written (``sharing.checked_source``, judged
where the files are written before they are moved into place). What the record names that the document holds not is
said, each path of it outside the folder never read. The source is the code of whoever pushed it: the command says
so, and that its matching the record proves only that its files are the ones a record the same person wrote names.
Nothing is run, and nothing is built: the next steps it prints are ``cad viewer FOLDER/<file>``, which shows the
document as it was pushed, and, of a model with its source, the ``cad build SCRIPT::MODEL`` that builds it again,
for the person to run once they have read its code. The document goes into the library with its origin
(``sharing.origin_record``): the link, and whether the signed-in account owns it -- its read says where it is in the
account (``location``) to its owner alone -- with the document's id and name there, so that a push of the file
commits to that document again and any other push goes to a name of its own; asked of the running viewer service as
``cad push`` keeps a push, so that it is among the viewer's Recents and the link names it here wherever cad takes a
document (``sharing.copy_of``). ``--json`` answers in one object.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_PROG = "cad clone"
DESCRIPTION = (
    "Write the files of a document on cad.fun into a folder, as `cad push` sent them: your own, signed in, or one "
    "shared by its link, with no sign-in. A model's .xbf, to open, inspect, measure and export, and its source where "
    "the document holds it, to build and edit: only the files its .xbf's build record names, byte for byte; a file "
    "document's file and the assets it draws from. A document listing any other file (one the record does not name or "
    "of other bytes, a hidden file, an agent's settings or instructions, a file Python or a loader runs unread) is "
    "refused whole and nothing is written. A source is its author's code: any command run in that folder runs it, and "
    "its matching the record proves only that it is what the record, also its author's, names; read it before running "
    "anything there. LINK is the document's link (https://cad.fun/p/<id>). It runs nothing and builds nothing: it "
    "says what it wrote, the command that shows it and, of a model with its source, the `cad build` that builds it "
    "again. It adds the file to the library with the link it came from, so it is among the viewer's Recents and the "
    "link names it here wherever cad takes a document; a push of a clone of your own document commits to that "
    "document again.")


def build_parser(prog: str = DEFAULT_PROG):
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=DESCRIPTION)
    parser.add_argument("link", metavar="LINK", help="a document's link: your own, or one shared with you")
    parser.add_argument("folder", nargs="?", metavar="FOLDER",
                        help="where its files go: a folder not there yet, or an empty one (default: ./<its file's "
                             "name, less its suffix>)")
    parser.add_argument("--json", action="store_true", help="answer in one JSON object")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, classify, write

    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        return _clone(args.link, args.folder, as_json=args.json, prog=prog)
    except Failure as failure:
        return write(classify(failure), prog=prog, as_json=args.json)
    except Exception as error:
        # A crash of cad's own: the dispatcher's to report, as every command's (``cad._cli``): under --json
        # ``internal_error``, else its traceback the person's.
        if not args.json:
            raise
        from cad._cli import _report

        _report(error)
        return write(Failure(f"{type(error).__name__}: {error}", "internal_error"), prog=prog, as_json=True)


def _refused_folder(folder: Path) -> None:
    """The failure of a FOLDER that is not one a clone writes into: a file, a folder that holds anything, and one
    whose files would make a later command there run what a version control's settings name
    (``sharing.unsafe_folder``: one in a ``.git``)."""
    from cad._share import sharing
    from cad._cli.errors import Failure

    unsafe = sharing.unsafe_folder(folder)
    if unsafe is not None:
        raise Failure(f"{unsafe}: cad clone writes no version control's files, so nothing was written",
                      "invalid_argument")
    if folder.is_dir():
        if any(folder.iterdir()):
            raise Failure(f"{folder} holds files already: clone into a new folder, or an empty one",
                          "invalid_argument")
    elif os.path.lexists(folder):
        raise Failure(f"{folder} is a file: clone into a new folder, or an empty one", "invalid_argument")


def _read(account: Any, link: Any) -> dict[str, Any]:
    """The document's read, or the failure that says why there is none: no document of the link's id that whoever
    asks may read (the account, its own and any shared; anyone, a shared one), a sign-in that ended, the remote's own
    refusal, or no answer."""
    from cad._account import client
    from cad._cli.errors import Failure
    from cad._share import sharing

    try:
        return account.read(link.id)
    except sharing.Refused as refusal:
        if refusal.status == 404 or (refusal.status == 401 and account.anyone):
            # To no one the remote answers 401 for a document that is not shared and for none alike.
            raise Failure(f"{link.view} names no document " + (
                "anyone can clone: it was deleted, its sharing was stopped, or its link names none. A document "
                "that is not shared is cloned by its owner, signed in: cad login" if account.anyone else
                "of this account's, and none that is shared: it was deleted, its sharing was stopped, or its link "
                "names none"), "not_found") from None
        if refusal.status == 401:
            raise client.signin_required(link.origin) from None
        raise Failure(f"{client.host(link.origin)} refused {refusal.what} ({refusal.status}): {refusal.error}"
                      + (f"; {refusal.hint}" if refusal.hint else "")) from None
    except sharing.Unreachable as error:
        from cad._cli.push import _unreached

        raise Failure(_unreached(link.origin, error)) from None


def _clone(given_link: str, given: str | None, *, as_json: bool, prog: str) -> int:
    from cad._account import client
    from cad._cli.errors import Failure
    from cad._engine import previous
    from cad._share import sharing

    link = sharing.link_of(given_link)
    if link is None:
        # Not said back: a mistyped link may still hold a document's id.
        raise Failure("that is no link cad clone takes: a document's link is <origin>/p/<id>, your own or one shared "
                      "with you", "invalid_argument")
    if given is not None:
        _refused_folder(Path(given))
    told = threading.Lock()

    def waiting(seconds: float) -> None:
        if told.acquire(blocking=False):
            print(f"{prog}: {link.origin} asks this computer to wait {seconds:.0f} seconds: waiting",
                  file=sys.stderr, flush=True)

    # As the account where this computer is signed in to the link's origin, which reads its own documents and any
    # shared one; else as anyone, who reads a shared one. Nothing of the account goes to another origin.
    account = sharing.Account(link.origin, waiting, anyone=not client.signed_in(link.origin))
    read = _read(account, link)
    shown = given if given is not None else "its folder"
    try:
        kind, document, found = sharing.entries(read)
        shown = os.path.abspath(given if given is not None else os.path.splitext(os.path.basename(document))[0])
        folder = Path(shown)
        if given is None:
            _refused_folder(folder)
        source = sorted(entry.path for entry in found if entry.source)
        checked: list[Any] = []
        written = sharing.written(account, link.id, found, folder, lambda stage: checked.append(
            sharing.checked_source(stage, document, kind, source)))
    except sharing.Foreign as error:
        raise Failure(f"the link's files cannot be cloned: {error}"
                      + (" (a document holds its file and that file's assets, and a model's source, which is what "
                         "its build record names, byte for byte, never a hidden file, settings, instructions, "
                         "or a file Python or a loader runs unread or at start-up), so cad pushed no such file; "
                         "nothing was written" if error.entry is not None else
                         "; nothing was written. A later release of cad may clone it (`cad update`), and its "
                         "link opens it in a browser")) from None
    except sharing.Unsafe as error:
        raise Failure(f"the link's files cannot be cloned: {error}, which would make a later command there, "
                      "such as git status, run what it names; nothing was written") from None
    except sharing.Damaged as error:
        raise Failure(f"the link's files did not arrive as a document's: {error}; nothing was written") from None
    except sharing.Refused as refusal:
        if refusal.status == 404:
            raise Failure(f"{link.view} changed or was deleted while it was cloned ({refusal.error}); nothing was "
                          "written: clone it again", "not_found") from None
        raise Failure(f"{client.host(link.origin)} refused {refusal.what} ({refusal.status}): {refusal.error}"
                      + (f"; {refusal.hint}" if refusal.hint else "") + "; nothing was written") from None
    except (sharing.Unreachable, client.Unreachable) as error:
        from cad._cli.push import _unreached

        raise Failure(_unreached(link.origin, error)) from None
    except OSError as error:
        raise Failure(f"could not write the link's files into {shown}: {error.strerror or error}") from None
    paths = [path for path, _size in written]
    # Its owner alone reads where a document is in the account: its name there, which a push of the file commits to.
    owned = read["location"] if isinstance(read.get("location"), str) and read["location"] else None
    file = os.path.join(shown, *document.split("/"))
    try:
        sharing.keep(origin=sharing.origin_record(link, file, name=owned))
    except OSError as error:
        print(f"{prog}: warning: this computer's library could not keep the clone ({error}), so the link "
              "names no copy of it here: name its files by their paths", file=sys.stderr, flush=True)
    built = checked[0] if checked and source else None
    step = [_command("viewer", file)]
    script = os.path.join(shown, *built["script"].split("/")) if built is not None and built["script"] else None
    build = build_command(script, built["function"]) if script is not None else None
    # What the record names that the document holds not, by where it would be here: a file of the folder in it, a
    # path that leaves it from the document's folder, as the record names it (``previous.recorded_path``).
    differs = None if built is None else [
        {**row, "path": os.path.join(shown, *row["path"].split("/")) if row["why"] == "missing"
         else previous.recorded_path(row["path"], os.path.dirname(file)) or row["path"]} for row in built["differs"]]
    size = sum(count for _path, count in written)
    name = os.path.basename(document)
    if as_json:
        print(json.dumps({"ok": True, "link": link.view, "owned": owned is not None,
                          **({"location": owned, "shared": read.get("shared") is True} if owned is not None else {}),
                          "version": read.get("version"), "folder": shown, "name": name,
                          "files": {"count": len(written) - len(source), "bytes": size,
                                    "paths": [os.path.join(shown, *path.split("/")) for path in paths]},
                          "file": file,
                          "source": None if not source else {
                              "count": len(source), "paths": [os.path.join(shown, *path.split("/")) for path in source],
                              "script": script,
                              "function": built["function"] if built is not None else None,
                              "differs": differs,
                              "build": build,
                              "warning": STRANGER},
                          "next": step}, separators=(",", ":")), flush=True)
        return 0
    from cad._cli.push import _size

    print(f"Cloned {name} into {shown}: {len(written)} file{'s' if len(written) != 1 else ''}, {_size(size)}; it is "
          f"{file}" + (f", and its source, {len(source)} file{'s' if len(source) != 1 else ''}" if source else ""),
          flush=True)
    if source and built is not None:
        if not differs:
            print(f"Its source matches the build record {file} holds: every file it names, byte for byte",
                  flush=True)
        else:
            said = ", ".join(f"{row['path']} ({'not in the document' if row['why'] == 'missing' else 'outside it'})"
                             for row in differs)
            print(f"Its source matches the build record {file} holds, byte for byte, but for what the document "
                  f"holds not: {said}", flush=True)
        print(STRANGER, flush=True)
    elif document.lower().endswith(".xbf"):
        print(f"The document holds no source: {file} is the model as its last build made it, to open, inspect, "
              "measure and export, with nothing to build or run", flush=True)
    if owned is not None:
        print(f"It is your own document, {owned}: a push of {file} commits its next version", flush=True)
    print(f"Next: {step[0]}" + (f"; to build it again, once its code is read, `{build}` (nothing was built or run: "
                                "it is the person's to run)" if build is not None else ""), flush=True)
    return 0


# What a clone of a model's source says of it, as plainly as it is: what the check against the record proves, and
# what not.
STRANGER = ("Its source is the code of whoever pushed it, and any command run in that folder runs it: a test runner, "
            "an install from its dependency files, and the `cad build` below, which first installs what its script's "
            "header and its project's pyproject.toml, uv.lock, uv.toml or requirements name, from wherever they point "
            "(a package index, a URL; a packaged project built by its own build backend), and only then runs the "
            "model's code. That it matches the build record proves only that its files are the ones the record names, "
            "a record whoever pushed it also wrote: read its code and those files before running anything there. A "
            "folder of it with an __init__.py is imported ahead of a .py of its name, and a module named like one of "
            "Python's own (json.py) ahead of that one.")


def _command(verb: str, path: str) -> str:
    """``cad <verb> PATH``, as a person pastes it into this platform's shell."""
    from cad._engine.said import COMMAND

    return f"{COMMAND} {verb} {subprocess.list2cmdline([path]) if os.name == 'nt' else shlex.quote(path)}"


def build_command(script: str, function: Any) -> str:
    """``cad build SCRIPT::MODEL``, the model the function a build record names (``function``); the script alone
    where it names none."""
    return _command("build", f"{script}::{function}" if isinstance(function, str) and function else script)


if __name__ == "__main__":
    raise SystemExit(main())
