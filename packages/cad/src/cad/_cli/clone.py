"""``cad clone LINK [FOLDER]`` -- the files of a share, or of a document of the account's own, written into a folder
of this computer's, and the file added to its library with the link it came from (``cad._share.sharing``; the
engine's **Sharing**): ``cad push``'s match.

LINK is a page's link (``<origin>/p/<id>``): a share's, or its files' ``<origin>/p/<id>.zip``, or a document's of the
signed-in account's, which only the account tells apart from a share's, asked once (``_owner``); or an earlier share
service's link (``<origin>/<id>``) while it lives. This process downloads the link's zip (``sharing.download``:
``<origin>/p/<id>.zip``, ``<origin>/v1/documents/<id>/zip`` with the account's token, ``<origin>/<id>.zip``), as
``cad push`` uploads, so an agent app's sandbox sees the connection and its network rules apply; the server is never
asked. The account's token goes only to the origin it belongs to (``cad._account.client``: ``CAD_TOKEN`` to the
configured remote alone, a sign-in to the origin it was made with, over https or to this computer itself), so a link
to another origin is cloned as anyone's, and a redirect to another origin is followed without it. Its files go into
FOLDER (``./<its name>`` by default: the folder the zip holds), which is refused where it is there and holds anything,
and every entry is refused that would land outside it (an absolute path, a ``..``, a drive, a link:
``sharing.zip_entries``); a zip, or a FOLDER, that would write a version control's files (a ``.git``, its
name the zip's folder's too, or a repository's bare form) is refused whole, since a later command there, such as
``git status``, would run what their settings name (``sharing.controlled``, ``sharing.unsafe_folder``); so is a zip
holding any file that is neither an asset of its document's kind nor a file a source takes -- a hidden file, an
agent's settings or instructions, a file Python or a loader runs without reading it as text (compiled code, an
extension module, a library, a path file), a file Python runs at start-up (``sharing.Foreign``: no file cad pushes
holds one); they are written beside it first and moved in once all are whole, so a refused or broken zip leaves
nothing (``sharing.unpack``). The document is the file the zip names (``Cad-Share-Document``, ``sharing.download``),
there at once: a model's ``.xbf`` is read as any ``.xbf`` is, to open, inspect, measure and export. A model's source,
where the zip holds it, is written beside it where its project held it, so a person or an agent can read, build and
edit it, and only what the build record the ``.xbf`` holds names, byte for byte: a source file the record does not
name, or of other bytes than it holds, refuses the whole clone, and nothing is written (``sharing.checked_source``,
judged where the files are written before they are moved into place). What the record names that the zip holds not is
said, each path of it outside the folder never read. The source is the code of whoever pushed it: the command says
so, and that its matching the record proves only that its files are the ones a record the same person wrote names.
Nothing is run, and nothing is built: the next steps it prints are ``cad viewer FOLDER/<file>``, which shows the
document as it was pushed, and, of a model with its source, the ``cad run`` that builds it again, for the person to
run once they have read its code. The document goes into the library with its origin (``sharing.origin_record``):
the link, and whether the signed-in account owns it -- a document's link always, a share's where the account's shares
list it -- with the document's id and name there, so that a push of the file commits to that
document again (``cad push``, ``cad run --share``) and any other push makes a file of its own; asked of the running
server as ``cad push`` keeps a push, so that it is among the viewer's Recents and the link names it here wherever cad
takes a document (``sharing.copy_of``). ``--json`` answers in one object.

A share this computer pushed (``sharing.made_here``: its link in the library, its file still where it was pushed
from) is downloaded by no one: the command writes nothing, FOLDER included, and says where the file is, which is
where to work on it (``_local``).
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_PROG = "cad clone"
DESCRIPTION = (
    "Write the files of a share, or of a document of your account's, into a folder, as `cad push` sent them: a "
    "model's .xbf, to open, inspect, measure and export, and its source where the link holds it, to build and edit: "
    "only the files its .xbf's build record names, byte for byte; a file document's file and the assets it draws "
    "from. A zip holding any other file (one the record does not name or of other bytes, a hidden file, an agent's "
    "settings or instructions, a file Python or a loader runs unread) is refused whole and nothing is written. A "
    "source is its author's code: any command run in that folder runs it, and its matching the record proves only "
    "that it is what the record, also its author's, names; read it before running anything there. LINK is a share's "
    "link (https://cad.fun/p/<id>), its files' link (<link>.zip), your own document's (the same form, signed in), or "
    "an earlier share link (https://cad.fun/<id>) while it lives. It runs nothing: it says what it "
    "wrote, the command that shows it and, of a model with its source, the one that builds it again. It adds the "
    "file to the library with the link it came from, so it is among the viewer's Recents and the link names it here "
    "wherever cad takes a document; a push of a clone of your own document commits to that document again, any "
    "other makes a file of its own. A share this computer pushed is not downloaded: it says where its file is, to "
    "work on it there, and writes nothing.")


def build_parser(prog: str = DEFAULT_PROG):
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=DESCRIPTION)
    parser.add_argument("link", metavar="LINK",
                        help="a share's link, its files' link (.zip), your own document's link, or an earlier share "
                             "link")
    parser.add_argument("folder", nargs="?", metavar="FOLDER",
                        help="where its files go: a folder not there yet, or an empty one (default: ./<its name>); "
                             "not used for a share this computer pushed")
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


def _owner(link: Any, waiting: Any) -> tuple[Any, tuple[str, str] | None]:
    """What a link is, and of one the signed-in account owns, its document's id and its file's name there. A page's
    link (``/p/<id>``) is a share's or a document's of the account's own, which its address does not say: where the
    account is signed in to the link's origin (``client.signed_in``), one request asks it for its document of the id
    (``Remote.document_name``) -- a document (``kind`` ``document``), its owner's alone, its zip read with the
    account's token -- and of none, its shares (``GET /v1/shares``) for a share of its own. A sign-in that has ended
    or a token refused is said as such, naming ``cad login`` (``client.request``), and any other refusal of the first
    request, or no answer to it, is said too: never a share's download in its place. Signed out, nothing is asked: the
    link is a share, cloned as anyone's. The account is the link's origin's alone (``client.credential``):
    ``CAD_TOKEN`` where it is the configured remote, else a sign-in kept for it, and never over plain http to another
    computer; a link of any other origin is cloned as anyone's share, nothing of the account sent there."""
    from dataclasses import replace

    from cad._account import client
    from cad._cli.errors import Failure
    from cad._share import sharing

    if link.kind != "share" or not client.signed_in(link.origin):
        return link, None
    remote = sharing.Remote(link.origin, waiting)
    try:
        name = remote.document_name(link.id)
    except sharing.Unreachable as error:
        from cad._cli.push import _unreached

        raise Failure(_unreached(link.origin, error)) from None
    except sharing.Refused as refusal:
        raise Failure(f"{client.host(link.origin)} refused {refusal.what} ({refusal.status}): {refusal.error}"
                      + (f"; {refusal.hint}" if refusal.hint else "")) from None
    if name is not None:
        return replace(link, kind="document"), ((link.id, name) if name else None)
    try:
        _status, said = remote.ask("GET", "/shares", "the account's shares")
    except (sharing.Unreachable, sharing.Refused, Failure):
        return link, None
    for share in said.get("shares") or ():
        if isinstance(share, dict) and share.get("id") == link.id and isinstance(share.get("document"), str) \
                and isinstance(share.get("name"), str):
            return link, (share["document"], share["name"])
    return link, None


def _clone(given_link: str, given: str | None, *, as_json: bool, prog: str) -> int:
    import zipfile

    from cad._engine import previous
    from cad._share import sharing
    from cad._cli.errors import Failure

    link = sharing.link_of(given_link)
    if link is None:
        # Not said back: a mistyped link may still hold a share's id.
        raise Failure("that is no link cad clone takes: a share's link, and your own document's, is <origin>/p/<id>, "
                      "a share's files' <origin>/p/<id>.zip, and an earlier share's <origin>/<id>", "invalid_argument")
    mine = sharing.made_here(link)
    if mine is not None:
        return _local(mine, link, given, as_json=as_json)
    if given is not None:
        _refused_folder(Path(given))
    told = threading.Lock()

    def waiting(seconds: float) -> None:
        if told.acquire(blocking=False):
            print(f"{prog}: {link.origin} asks this computer to wait {seconds:.0f} seconds: waiting",
                  file=sys.stderr, flush=True)

    from cad._account import client

    link, owned = _owner(link, waiting)
    token = client.credential(link.origin).token if link.kind == "document" else None
    shown = given if given is not None else "its folder"
    with tempfile.TemporaryFile() as archive:
        try:
            document = sharing.download(link, archive, token=token, waiting=waiting)
        except sharing.Refused as refusal:
            if refusal.status == 404:
                raise Failure(f"{link.view} is no document of this account's." if link.kind == "document" else
                              "This shared model has expired or was deleted." + (
                                  "" if link.kind == "legacy" or client.signed_in(link.origin) else
                                  " A document's own link is cloned by its owner, signed in: cad login."),
                              "not_found") from None
            if refusal.status == 401:
                raise client.signin_required(link.origin) from None
            raise Failure(f"{link.origin} refused {refusal.what} ({refusal.status}): {refusal.error}"
                          + (f"; {refusal.hint}" if refusal.hint else "")) from None
        except sharing.Unreachable as error:
            from cad._cli.push import _unreached

            raise Failure(_unreached(link.origin, error)) from None
        except sharing.Damaged as error:
            raise Failure(f"the link's files did not arrive as a share's zip: {error}") from None
        archive.seek(0)
        try:
            with zipfile.ZipFile(archive) as opened:
                top, kind, entries = sharing.zip_entries(opened, document)
                shown = os.path.abspath(given if given is not None else top)
                folder = Path(shown)
                if given is None:
                    _refused_folder(folder)
                source = sorted(path for path, _info in entries if not sharing.asset(kind, path))
                checked: list[Any] = []
                written = sharing.unpack(opened, entries, folder, lambda stage: checked.append(
                    sharing.checked_source(stage, top, document, kind, source)))
        except sharing.Foreign as error:
            raise Failure(f"the link's files cannot be cloned: {error}"
                          + (" (a share holds its file and that file's assets, and a model's source, which is what "
                             "its build record names, byte for byte, never a hidden file, settings, instructions, "
                             "or a file Python or a loader runs unread or at start-up), so cad pushed no such file; "
                             "nothing was written" if error.entry is not None else
                             "; nothing was written. A later release of cad may clone it (`cad update`), and its "
                             "link opens it in a browser")) from None
        except sharing.Unsafe as error:
            raise Failure(f"the link's files cannot be cloned: {error}, which would make a later command there, "
                          "such as git status, run what it names; nothing was written") from None
        except (zipfile.BadZipFile, sharing.Damaged) as error:
            raise Failure(f"the link's files did not arrive as a share's zip: {error}") from None
        except OSError as error:
            raise Failure(f"could not write the link's files into {shown}: {error.strerror or error}") from None
    paths = [path for path, _size in written]
    shared = document
    try:
        sharing.keep(origin=sharing.origin_record(link, Path(folder, *shared.split("/")),
                                                  document=owned[0] if owned else None,
                                                  name=owned[1] if owned else None))
    except OSError as error:
        print(f"{prog}: warning: this computer's library could not keep the clone ({error}), so the link "
              "names no copy of it here: name its files by their paths", file=sys.stderr, flush=True)
    built = checked[0] if checked and source else None
    file = os.path.join(shown, *shared.split("/"))
    step = [_command("viewer", file)]
    script = os.path.join(shown, *built["script"].split("/")) if built is not None and built["script"] else None
    # What the record names that the share holds not, by where it would be here: a file of the folder in it, a path
    # that leaves it from the document's folder, as the record names it (``previous.recorded_path``).
    differs = None if built is None else [
        {**row, "path": os.path.join(shown, *row["path"].split("/")) if row["why"] == "missing"
         else previous.recorded_path(row["path"], os.path.dirname(file)) or row["path"]} for row in built["differs"]]
    size = sum(count for _path, count in written)
    if as_json:
        print(json.dumps({"ok": True, "local": False, "link": link.view, "owned": owned is not None,
                          "folder": shown, "name": top,
                          "files": {"count": len(written) - len(source), "bytes": size,
                                    "paths": [os.path.join(shown, *path.split("/")) for path in paths]},
                          "file": file,
                          "source": None if not source else {
                              "count": len(source), "paths": [os.path.join(shown, *path.split("/")) for path in source],
                              "script": script,
                              "function": built["function"] if built is not None else None,
                              "differs": differs,
                              "run": _command("run", script) if script is not None else None,
                              "warning": STRANGER},
                          "next": step}, separators=(",", ":")), flush=True)
        return 0
    from cad._cli.push import _size

    print(f"Cloned {top} into {shown}: {len(written)} file{'s' if len(written) != 1 else ''}, {_size(size)}; it is "
          f"{file}" + (f", and its source, {len(source)} file{'s' if len(source) != 1 else ''}" if source else ""),
          flush=True)
    if source and built is not None:
        if not differs:
            print(f"Its source matches the build record {file} holds: every file it names, byte for byte",
                  flush=True)
        else:
            said = ", ".join(f"{row['path']} ({'not in the link' if row['why'] == 'missing' else 'outside it'})"
                             for row in differs)
            print(f"Its source matches the build record {file} holds, byte for byte, but for what the share holds "
                  f"not: {said}", flush=True)
        print(STRANGER, flush=True)
    elif shared.lower().endswith(".xbf"):
        print(f"The link holds no source: {file} is the model as its last run made it, to open, inspect, measure and "
              "export, with nothing to build or run", flush=True)
    if owned is not None:
        print(f"It is your own document, {owned[1]}: a push of {file} commits its next revision", flush=True)
    print(f"Next: {step[0]}" + (f"; to build it again, once its code is read, `{_command('run', script)}` (nothing "
                                "was run: it is the person's to run)" if script is not None else ""), flush=True)
    return 0


# What a clone of a model's source says of it, as plainly as it is: what the check against the record proves, and
# what not.
STRANGER = ("Its source is the code of whoever pushed it, and any command run in that folder runs it: a test runner, "
            "an install from its dependency files, and the `cad run` below, which first installs what its script's "
            "header and its project's pyproject.toml, uv.lock, uv.toml or requirements name, from wherever they point "
            "(a package index, a URL; a packaged project built by its own build backend), and only then runs the "
            "model's code. That it matches the build record proves only that its files are the ones the record names, "
            "a record whoever pushed it also wrote: read its code and those files before running anything there. A "
            "folder of it with an __init__.py is imported ahead of a .py of its name, and a module named like one of "
            "Python's own (json.py) ahead of that one.")


def _local(path: str, link: Any, given: str | None, *, as_json: bool) -> int:
    """A share this computer pushed, its file where it was pushed from (``sharing.made_here``): where the file is, and
    that nothing was downloaded or written, FOLDER (``given``) neither. The next step shows it there: the file is this
    computer's own."""
    step = [_command("viewer", path)]
    if as_json:
        print(json.dumps({"ok": True, "local": True, "link": link.view, "file": path, "ignored": given,
                          "next": step}, separators=(",", ":")), flush=True)
        return 0
    print(f"{link.view} was pushed from this computer: it is {path}. Nothing was downloaded"
          + (f", and {given} was not written" if given is not None else "") + "; work there.", flush=True)
    return 0


def _command(verb: str, path: str) -> str:
    """``cad <verb> PATH``, as a person pastes it into this platform's shell."""
    from cad._engine.said import COMMAND

    return f"{COMMAND} {verb} {subprocess.list2cmdline([path]) if os.name == 'nt' else shlex.quote(path)}"


if __name__ == "__main__":
    raise SystemExit(main())
