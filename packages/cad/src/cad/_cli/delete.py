"""``cad delete PATH [--json]``: what this computer keeps of a file, or of a project, forgotten -- and nothing of the
person's deleted: the file, and every file in a project's folder, stays exactly as it is. ``cad delete LINK [--yes]
[--json]``: the account's document on the remote deleted (below). A path is this computer's; a link is the
remote's.

``PATH`` is a file the home lists (``cad list``), there or gone, or a project's own folder (``home.forget``):

- **a file** leaves Recents, Starred and what its project's top folder leads with: its entry of the library goes
  whole (its star, when a page opened it, and this computer's record of what it is on a remote and of the link a
  clone took it from; the remote keeps its own), the ids its builds said go with it, so no read lists it again until
  a run writes it again, and so does the cache's folder of it (its count and picture, its kept checks, a board's kept
  exports). What is kept by a part's geometry, not by the file, stays for
  ``cad cache prune``. A file in a project's folder is listed there still, as the disk is; a page that opens it, a
  star or a run makes it known again.
- **a project's folder** is the home's Remove from CAD: the project forgotten, nothing in its folder changed, its
  files standalone again and in Recents as before.

Any other path names nothing this computer knows (``not_found``, exit 2): a file the library has no entry of, a
folder that is no project's own (one inside a project is that project's to list, never one to forget).

``LINK`` is a document's link (``<origin>/p/<id>``, as ``cad push`` and ``cad list --remote`` print it): the
signed-in account's document of it is deleted there (``DELETE /api/documents/<id>``, ``sharing.Account.delete``),
with its link, for anyone it was shared with too, and it cannot be undone. So it is read first and said -- its name
in the account, its link, whether it is shared -- and then asked, as every command that destroys asks
(``cad._cli.consent``): at a terminal the question, and elsewhere (an agent, a pipe, ``--json``) nothing without
``--yes``: ``confirmation_required``, exit 2, naming the same command with ``--yes``, which whoever runs it passes
once the person has said yes. No file of this computer's is touched: the file it was pushed from, or a clone of it,
stays. What this computer kept of a push as that document goes with it (``sharing.change``'s ``forget``: the
library's ``remote`` record of its id, in each file's entry that holds one), so the next push of such a file makes a
new document by the file's own name, and never commits to a name whose document is gone; the files are said
(``forgot``). A link that names no document of the account's is ``not_found`` (one shared by another account is its
owner's to delete); any other text with ``://`` in it is no link cad delete takes (``invalid_argument``).
``--json``: ``{"ok": true, "deleted": "document", "remote", "id", "link", "name", "shared", "forgot": [each file of
this computer's whose record of a push as it was dropped]}``.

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
SUMMARY = ("forget a file or a project on this computer (the file itself is never touched), or delete your "
           "cad.fun document by its link")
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
                    "as a project, its files in Recents as before. Given a document's link "
                    "(https://cad.fun/p/<id>, as cad push and cad list --remote print it), it deletes that "
                    "document of your account's on cad.fun instead, with its link, for anyone it was shared with "
                    "too: that cannot be undone, so it asks first, and where nobody can be asked it does nothing "
                    "without --yes. No file of this computer's is touched by either.")
    parser.add_argument("source", metavar="PATH|LINK",
                        help="a file the home lists (cad list), there or gone, or a project's own folder; or a "
                             "document's link, to delete it from your account")
    from cad._cli.consent import add_yes

    add_yes(parser, "delete the account's document a LINK names")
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
        from cad._engine.ids import is_id
        from cad._share import sharing

        # Its link where the record holds the document's id (a build before this protocol kept another).
        links = [sharing.Link(origin, found["remote"][origin]["id"]).view for origin in remotes
                 if isinstance(found["remote"][origin], dict) and is_id(found["remote"][origin].get("id"))]
        said.append(f"this computer's record of its push to {' and '.join(remotes)} too (the document there stays"
                    + (f": `cad delete {links[0]}` deletes it, and until then a push of the file under the same "
                       "name is its next version" if len(links) == 1 else "") + ")")
    if found.get("origin"):
        said.append("where it was cloned from too")
    if row["project"] is not None:
        said.append("its project's folder lists it still")
    return ", ".join(said) + ("; no file is there now" if row["gone"] else "; the file itself is untouched")


def document(named: str, *, yes: bool, as_json: bool, command: str) -> dict[str, Any]:
    """The account's document the link ``named`` names deleted on its remote (the module), once the person has said
    yes (``consent.confirm``): what was deleted. ``Failure`` for a text that is no document's link, a link that names
    no document of the account's, no sign-in, no yes, and in the remote's words where it refuses or does not
    answer."""
    from cad._account import client
    from cad._cli.consent import confirm
    from cad._cli.errors import Failure
    from cad._share import sharing

    link = sharing.link_of(named)
    if link is None:
        raise Failure(f"{named} is no document's link (<origin>/p/<id>) and no path: cad delete forgets a file or a "
                      "project of this computer by its path, and deletes a document of your account's by its link",
                      "invalid_argument")
    host = client.host(link.origin)
    account = sharing.Account(link.origin)
    try:
        try:
            read = account.read(link.id)
        except sharing.Refused as refusal:
            if refusal.status != 404:
                raise
            read = {}
        name = read.get("location")
        if not isinstance(name, str) or not name:
            # Its owner alone reads where a document is in the account: no such read, no document of this account's.
            raise Failure(f"{link.view} names no document of this account's on {host}"
                          + (": it is another account's, shared by its link, and its owner's to delete" if read
                             else ": `cad list --remote` lists them"), "not_found")
        shared = read.get("shared") is True
        confirm(f"deleting {name} ({link.view}) from {host}, which cannot be undone,",
                f"Delete it from {host}? This cannot be undone", yes=yes, as_json=as_json, command=command,
                preview=[f"{link.view} is your document {name} on {host}"
                         + (", shared: anyone with the link opens it" if shared else ", which only you open") + ".",
                         "Deleting it removes it from your account and ends its link"
                         + (" for everyone it was shared with" if shared else "")
                         + "; no file of this computer's is touched."])
        try:
            account.delete(link.id)
        except sharing.Refused as refusal:
            if refusal.status != 404:
                raise
            raise Failure(f"{link.view} was deleted already", "not_found") from None
    except sharing.Refused as refusal:
        raise Failure(f"{host} refused {refusal.what} ({refusal.status}): {refusal.error}"
                      + (f"; {refusal.hint}" if refusal.hint else "")) from None
    except (sharing.Unreachable, client.Unreachable) as error:
        from cad._cli.push import _unreached

        raise Failure(_unreached(link.origin, error)) from None
    # What this computer kept of a push as that document goes with it: a push of the file makes a new one.
    try:
        forgot = sharing.pushed_as(link)
        if forgot:
            sharing.keep(forget=link.view)
    except OSError as error:
        forgot = []
        print(f"{DEFAULT_PROG}: warning: this computer's record of the push could not be dropped "
              f"({error.strerror or error}): `cad delete PATH` forgets it", file=sys.stderr, flush=True)
    return {"deleted": "document", "remote": link.origin, "id": link.id, "link": link.view, "name": name,
            "shared": shared, "forgot": forgot}


def document_text(found: dict[str, Any]) -> str:
    """What was deleted on the remote, in one line, and that this computer's files are untouched."""
    from cad._account import client

    return (f"deleted {found['name']} from {client.host(found['remote'])}: {found['link']} opens nothing now"
            + (", for anyone it was shared with too" if found["shared"] else "")
            + (f"; this computer's record of pushing {' and '.join(found['forgot'])} as it is dropped (the file "
               f"{'is' if len(found['forgot']) == 1 else 's are'} untouched, and a push of "
               f"{'it' if len(found['forgot']) == 1 else 'one'} makes a new document)"
               if found["forgot"] else "; no file of this computer's was touched"))


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, write

    words = list(sys.argv[1:] if argv is None else argv)
    args = build_parser(prog).parse_args(words)
    named = args.source
    try:
        if "://" in named:
            from cad._cli.consent import retry

            found = document(named, yes=args.yes, as_json=args.json, command=retry(prog, words))
            print(json.dumps({"ok": True, **found}, ensure_ascii=False, separators=(",", ":")) if args.json
                  else document_text(found))
            return 0
        if args.yes:
            raise Failure("--yes is the person's yes to deleting an account's document, by its link: forgetting a "
                          "path asks nothing, and deletes nothing", "usage")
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
