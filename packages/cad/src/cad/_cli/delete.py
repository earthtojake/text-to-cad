"""``cad delete PATH [--json]``: what this computer keeps of a file, or of a project, forgotten -- and nothing of the
person's deleted: the file, and every file in a project's folder, stays exactly as it is.

``PATH`` is a file the home lists (``cad list``), there or gone, or a project's own folder (``home.forget``):

- **a file** leaves Recents, Starred and what its project's top folder leads with: its entry of the library goes
  whole (its star, when a page opened it, and this computer's record of what it is on a remote and of the link a
  clone took it from; the remote keeps its own), the ids its builds said go with it, so no read lists it again until
  a run writes it again, and so does the cache's folder of it (its count and picture, its kept checks, a board's kept
  exports, where the files of its last push live). What is kept by a part's geometry, not by the file, stays for
  ``cad cache prune``. A file in a project's folder is listed there still, as the disk is; a page that opens it, a
  star or a run makes it known again.
- **a project's folder** is the home's Remove from CAD: the project forgotten, nothing in its folder changed, its
  files standalone again and in Recents as before.

Any other path names nothing this computer knows (``not_found``, exit 2): a file the library has no entry of, a
folder that is no project's own (one inside a project is that project's to list, never one to forget). A link is no
path, and is refused by name (``invalid_argument``).

The viewer that runs forgets it for the command (``{"op": "forget"}``), as it keeps a push for ``cad push``: so a
shell whose sandbox may not write cad's folders needs no permission, what that viewer holds of the file goes too, and
its pages hear every place again at once. Where none answers, this process does it, starting none; a viewer that
runs another release, or one that does not know the request, reads the library as this process left it, at its next
look. One line says what was forgotten and that the file is untouched; ``--json``: ``{"ok": true, "forgot": "file",
"row": <its row as the home listed it>, "cache": <whether the cache kept a folder of it>, "remote"?, "origin"?}``,
or ``{"ok": true, "forgot": "project", "project": <the project>}``. Exit 0 where it forgot, 2 for a path that names
nothing known, 1 where the folders could not be written (``cad._cli.errors``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from typing import Any

DEFAULT_PROG = "cad delete"
SUMMARY = "forget a file or a project on this computer; the file itself is never touched"
# How long the viewer may take to forget: one that never answers is not waited on.
VIEWER_SECONDS = 10.0


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(
        prog=prog,
        description="Forget what this computer keeps of a file or of a project, and delete nothing: the file, and "
                    "every file in a project's folder, stays exactly as it is. A file leaves the home's Recents and "
                    "Starred, with its star and this computer's record of where it was pushed, and what the cache "
                    "kept of it (its picture and count, its kept checks) is dropped; a project's folder is forgotten "
                    "as a project, its files in Recents as before.")
    parser.add_argument("source", metavar="PATH",
                        help="a file the home lists (cad list), there or gone, or a project's own folder")
    parser.add_argument("--json", action="store_true", help="what was forgotten (or the failure) as one JSON object")
    return parser


def forgotten(path: str) -> dict[str, Any] | None:
    """``home.forget`` of the absolute ``path``, made by the viewer that runs where one answers that knows the
    request (the module), else in this process; None where the path names nothing known. ``OSError`` in either's
    words where it could not."""
    from cad._engine import client
    from cad._viewer import home

    try:
        found = client.request({"op": "forget", "path": path}, start=False, timeout=VIEWER_SECONDS)
    except ConnectionError:
        found = None  # none this shell may reach, or one of another release: forgotten here
    if not isinstance(found, dict) or str(found.get("failed", "")).startswith("unknown request"):
        return home.forget(home.State(), path)
    if found.get("ok") is not True:
        raise OSError(str(found.get("failed") or "the viewer did not forget it"))
    return found.get("forgotten")


def text(found: dict[str, Any]) -> str:
    """What was forgotten, in one line, and that the file is untouched."""
    if found["forgot"] == "project":
        project = found["project"]
        return (f"forgot the project {project['name']} ({project['root']}): nothing in its folder changed, and its "
                "files stay in Recents")
    row = found["row"]
    lists = "Recents and Starred" if row["starred"] else "Recents"
    said = [f"forgot {row['path']}: off {lists}"]
    if found["cache"]:
        said.append("what the cache kept of it dropped")
    remotes = sorted(found.get("remote") or {})
    if remotes:
        said.append(f"this computer's record of its push to {' and '.join(remotes)} too (the file there stays)")
    if found.get("origin"):
        said.append("where it was cloned from too")
    if row["project"] is not None:
        said.append("its project's folder lists it still")
    return ", ".join(said) + ("; no file is there now" if row["gone"] else "; the file itself is untouched")


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, write

    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))
    named = args.source
    try:
        if "://" in named:
            raise Failure(f"{named} is a link, not a path: cad delete forgets a file or a project of this computer, "
                          "by its path", "invalid_argument")
        path = os.path.abspath(os.path.expanduser(named))
        try:
            found = forgotten(path)
        except OSError as error:
            raise Failure(f"could not forget {path}: {error.strerror or error}", "failed") from None
        if found is None:
            if os.path.isdir(path):
                raise Failure(f"{path} is a folder that is no project's own: cad delete forgets a file the home "
                              "lists or a project (`cad list projects`)", "not_found")
            raise Failure(f"this computer keeps nothing of {path}: `cad list` lists what it knows"
                          + ("" if os.path.exists(path) else " (and no file is there)"), "not_found")
    except Failure as failure:
        return write(failure, prog=prog, as_json=args.json)
    print(json.dumps({"ok": True, **found}, ensure_ascii=False, separators=(",", ":")) if args.json else text(found))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
