"""``cad import LINK [FOLDER]`` -- the files of a shared file, written into a folder of this computer's, and the
file added to its library (``cad_server.sharing``; the engine's **Sharing**): the share's own command's match.

LINK is a share's view link (``<origin>/<id>``), its files' link (``<origin>/<id>.zip``), or its id alone, of the share
service ``CAD_SHARE_URL`` names (``https://cad.fun`` by default). This process downloads ``<origin>/<id>.zip``
(``sharing.download``), as ``cad share`` uploads, so an agent app's sandbox sees the connection and its network rules
apply; the server is never asked. Its files go into FOLDER (``./<its name>`` by default: the folder the zip holds),
which is refused where it is there and holds anything, and every entry is refused that would land outside it (an
absolute path, a ``..``, a drive, a link: ``sharing.zip_entries``); a share, or a FOLDER, that would write a version
control's files (a ``.git``, its name the zip's folder's too, or a repository's bare form) is refused whole, since a
later command there, such as ``git status``, would run what their settings name (``sharing.controlled``,
``sharing.unsafe_folder``); so is a share holding any file that is neither an asset of its document's kind nor a file
a source takes -- a hidden file, an agent's settings or instructions, a file Python or a loader runs without reading it
as text (compiled code, an extension module, a library, a path file), a file Python runs at start-up
(``sharing.Foreign``: no share cad makes holds one); they are written beside it first and moved in once all are whole,
so a refused or broken zip leaves nothing (``sharing.unpack``). The document is the file the zip names
(``Cad-Share-Document``, ``sharing.download``), there at once: a model's ``.xbf`` is read as any ``.xbf`` is, to open,
inspect, measure and export. A model's source, where the share holds it, is written beside it where its project held
it, so a person or an agent can read, build and edit it, and only what the build record the ``.xbf`` holds names, byte
for byte: a source file the record does not name, or of other bytes than it holds, refuses the whole import, and
nothing is written (``sharing.checked_source``, judged where the files are written before they are moved into place).
What the record names that the share holds not is said, each path of it outside the folder never read. The source is
the code of whoever shared it: the command says so, and that its matching the record proves only that its files are
the ones a record the same person wrote names. Nothing is run, and nothing is built: the next steps it prints are
``cad viewer FOLDER/<file>``, which shows the document as it was shared, and, of a model with its source, the ``cad
run`` that builds it again, for the person to run once they have read its code. The document goes into the library
with the link it came from (``sharing.import_record``), asked of the running server as ``cad share`` keeps a share, so
that it is among the viewer's Recents and the share's link names it here wherever cad takes a document
(``sharing.copy_of``). ``--json`` answers in one object.

A share this computer made (``sharing.made_here``: a live share of that origin and id in the library, whose file is
still where it was shared from) is downloaded by no one: the command writes nothing, FOLDER included, and says where
the file is, which is where to work on it (``_local``).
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

DEFAULT_PROG = "cad import"
DESCRIPTION = (
    "Write the files of a shared file into a folder, as `cad share` sent them: a model's .xbf, to open, inspect, "
    "measure and export, and its source where the share holds it, to build and edit: only the files its .xbf's build "
    "record names, byte for byte; a file document's file and the assets it draws from (a robot's meshes, a KiCad "
    "project's design files). A share holding any other file (one the record does not name or of other bytes, a "
    "hidden file, an agent's settings or instructions, a file Python or a loader runs unread) is refused whole and nothing is written. A "
    "source is its sharer's code: any command run in that folder runs it, and its matching the record proves only "
    "that it is what the record, also its sharer's, names; read it before running anything there. LINK is the share's link (https://cad.fun/<id>), its "
    "files' link (<link>.zip) or its id. It runs nothing: it says what it wrote, the command that shows it and, of a "
    "model with its source, the one that builds it again. It adds the shared file to the library with its link, so it "
    "is among the viewer's Recents and the share's link names it here wherever cad takes a document. A share this "
    "computer made is not downloaded: it says where its file is, to work on it there, and writes nothing.")


def build_parser(prog: str = DEFAULT_PROG):
    from cad_server._internal.cli_parser import parser as command_parser

    parser = command_parser(prog=prog, description=DESCRIPTION)
    parser.add_argument("link", metavar="LINK", help="the share's link, its files' link (.zip), or its id")
    parser.add_argument("folder", nargs="?", metavar="FOLDER",
                        help="where its files go: a folder not there yet, or an empty one (default: ./<its name>); "
                             "not used for a share this computer made")
    parser.add_argument("--json", action="store_true", help="answer in one JSON object")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad_server._internal.cli_errors import Failure, classify, write

    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        return _import(args.link, args.folder, as_json=args.json, prog=prog)
    except Failure as failure:
        return write(classify(failure), prog=prog, as_json=args.json)
    except Exception as error:
        # A crash of cad's own: the dispatcher's to report, as every command's (``cad_server.cli``): under --json
        # ``internal_error``, else its traceback the person's.
        if not args.json:
            raise
        from cad_server.cli import _report

        _report(error)
        return write(Failure(f"{type(error).__name__}: {error}", "internal_error"), prog=prog, as_json=True)


def _refused_folder(folder: Path) -> None:
    """The failure of a FOLDER that is not one an import writes into: a file, a folder that holds anything, and one
    whose files would make a later command there run what a version control's settings name
    (``sharing.unsafe_folder``: one in a ``.git``)."""
    from cad_server import sharing
    from cad_server._internal.cli_errors import Failure

    unsafe = sharing.unsafe_folder(folder)
    if unsafe is not None:
        raise Failure(f"{unsafe}: cad import writes no version control's files, so nothing was written",
                      "invalid_argument")
    if folder.is_dir():
        if any(folder.iterdir()):
            raise Failure(f"{folder} holds files already: import into a new folder, or an empty one",
                          "invalid_argument")
    elif os.path.lexists(folder):
        raise Failure(f"{folder} is a file: import into a new folder, or an empty one", "invalid_argument")


def _import(link: str, given: str | None, *, as_json: bool, prog: str) -> int:
    import zipfile

    from cad_server import sharing
    from cad_server._internal.api import share_url
    from cad_server._internal.cli_errors import Failure

    service = share_url()
    found = sharing.import_link(link, service)
    if found is None:
        # Not said back: a mistyped link may still hold a share's id or secret.
        raise Failure("that is no share's link: a share's link is <origin>/<id>, its files' <origin>/<id>.zip, and "
                      f"an id alone is one of {service}", "invalid_argument")
    origin, ident = found
    mine = sharing.made_here(origin, ident)
    if mine is not None:
        return _local(mine, given, as_json=as_json)
    if given is not None:
        _refused_folder(Path(given))
    told = threading.Lock()

    def waiting(seconds: float) -> None:
        if told.acquire(blocking=False):
            print(f"{prog}: the share service asks this computer to wait {seconds:.0f} seconds: waiting",
                  file=sys.stderr, flush=True)

    shown = given if given is not None else "its folder"
    with tempfile.TemporaryFile() as archive:
        try:
            document = sharing.download(origin, ident, archive, waiting=waiting)
        except sharing.Refused as refusal:
            if refusal.status == 404:
                raise Failure("This shared model has expired or was deleted.", "not_found") from None
            raise Failure(f"the share service refused {refusal.what} ({refusal.status}): {refusal.error}"
                          + (f"; {refusal.hint}" if refusal.hint else "")) from None
        except sharing.Unreachable as error:
            from cad_server.cli.share import _unreached

            raise Failure(_unreached(origin, error)) from None
        except sharing.Damaged as error:
            raise Failure(f"the share's files did not arrive as a share's zip: {error}") from None
        archive.seek(0)
        try:
            with zipfile.ZipFile(archive) as opened:
                top, kind, entries = sharing.zip_entries(opened, document)
                shown = given if given is not None else top
                folder = Path(shown)
                if given is None:
                    _refused_folder(folder)
                source = sorted(path for path, _info in entries if not sharing.asset(kind, path))
                checked: list[Any] = []
                written = sharing.unpack(opened, entries, folder, lambda stage: checked.append(
                    sharing.checked_source(stage, top, document, kind, source)))
        except sharing.Foreign as error:
            raise Failure(f"the share's files cannot be imported: {error}"
                          + (" (a share holds its file and that file's assets, and a model's source, which is what "
                             "its build record names, byte for byte, never a hidden file, settings, instructions, "
                             "or a file Python or a loader runs unread or at start-up), so cad made no such share; "
                             "nothing was written" if error.entry is not None else
                             "; nothing was written. A later release of cad may import it (`cad update`), and its "
                             "link opens it in a browser")) from None
        except sharing.Unsafe as error:
            raise Failure(f"the share's files cannot be imported: {error}, which would make a later command there, "
                          "such as git status, run what it names; nothing was written") from None
        except (zipfile.BadZipFile, sharing.Damaged) as error:
            raise Failure(f"the share's files did not arrive as a share's zip: {error}") from None
        except OSError as error:
            raise Failure(f"could not write the share's files into {shown}: {error.strerror or error}") from None
    paths = [path for path, _size in written]
    shared = document
    try:
        sharing.keep(imported=sharing.import_record(origin, ident, Path(folder, *shared.split("/"))))
    except OSError as error:
        print(f"{prog}: warning: this computer's library could not keep the import ({error}), so the share's link "
              "names no copy of it here: name its files by their paths", file=sys.stderr, flush=True)
    built = checked[0] if checked and source else None
    step = [_command("viewer", os.path.join(shown, *shared.split("/")))]
    script = os.path.join(shown, *built["script"].split("/")) if built is not None and built["script"] else None
    size = sum(count for _path, count in written)
    if as_json:
        print(json.dumps({"ok": True, "local": False, "folder": os.path.abspath(folder), "name": top,
                          "files": {"count": len(written) - len(source), "bytes": size, "paths": paths},
                          "file": shared,
                          "source": None if not source else {
                              "count": len(source), "paths": source,
                              "script": built["script"] if built is not None else None,
                              "function": built["function"] if built is not None else None,
                              "differs": built["differs"] if built is not None else None,
                              "run": _command("run", script) if script is not None else None,
                              "warning": STRANGER},
                          "next": step}, separators=(",", ":")), flush=True)
        return 0
    from cad_server.cli.share import _size

    print(f"Imported {top} into {shown}: {len(written)} file{'s' if len(written) != 1 else ''}, {_size(size)}; it is "
          f"{shared}" + (f", and its source, {len(source)} file{'s' if len(source) != 1 else ''}" if source else ""),
          flush=True)
    if source and built is not None:
        if not built["differs"]:
            print(f"Its source matches the build record {shared} holds: every file it names, byte for byte",
                  flush=True)
        else:
            said = ", ".join(f"{row['path']} ({'not in the share' if row['why'] == 'missing' else 'outside it'})"
                             for row in built["differs"])
            print(f"Its source matches the build record {shared} holds, byte for byte, but for what the share holds "
                  f"not: {said}", flush=True)
        print(STRANGER, flush=True)
    elif shared.lower().endswith(".xbf"):
        print(f"The share holds no source: {shared} is the model as its last run made it, to open, inspect, measure and "
              "export, with nothing to build or run", flush=True)
    print(f"Next: {step[0]}" + (f"; to build it again, once its code is read, `{_command('run', script)}` (nothing "
                                "was run: it is the person's to run)" if script is not None else ""), flush=True)
    return 0


# What an import of a model's source says of it, as plainly as it is: what the check against the record proves, and
# what not.
STRANGER = ("Its source is the code of whoever shared it, and any command run in that folder runs it: a test runner, "
            "an install from its dependency files, and the `cad run` below, which first installs what its script's "
            "header and its project's pyproject.toml, uv.lock, uv.toml or requirements name, from wherever they point "
            "(a package index, a URL; a packaged project built by its own build backend), and only then runs the "
            "model's code. That it matches the build record proves only that its files are the ones the record names, "
            "a record whoever shared it also wrote: read its code and those files before running anything there. A "
            "folder of it with an __init__.py is imported ahead of a .py of its name, and a module named like one of "
            "Python's own (json.py) ahead of that one.")


def _local(record: dict[str, Any], given: str | None, *, as_json: bool) -> int:
    """A share this computer made, its file where it was shared from (``sharing.made_here``'s ``record``): where the
    file is, and that nothing was downloaded or written, FOLDER (``given``) neither. The next step shows it there: the
    file is this computer's own."""
    own, name = record["document"]["path"], record["document"]["name"]
    step = [_command("viewer", own)]
    if as_json:
        print(json.dumps({"ok": True, "local": True, "name": name, "file": own, "ignored": given, "next": step},
                         separators=(",", ":")), flush=True)
        return 0
    print(f"{name} was shared from this computer: it is {own}. Nothing was downloaded"
          + (f", and {given} was not written" if given is not None else "") + "; work there.", flush=True)
    return 0


def _command(verb: str, path: str) -> str:
    """``cad <verb> PATH``, as a person pastes it into this platform's shell."""
    from cad._engine.said import COMMAND

    return f"{COMMAND} {verb} {subprocess.list2cmdline([path]) if os.name == 'nt' else shlex.quote(path)}"


if __name__ == "__main__":
    raise SystemExit(main())
