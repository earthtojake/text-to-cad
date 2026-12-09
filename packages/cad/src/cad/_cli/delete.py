"""``cad delete PATH [--yes] [--json]``: a file the home lists deleted from this computer's disk, with what cad
keeps of it, asked first; or a project un-listed, and nothing in its folder changed. ``cad delete LINK [--yes]
[--json]``: the account's document on the remote deleted (below). A path is this computer's; a link is the
remote's (``cad._cli.locate.locate``).

``PATH`` is a file the home lists (``cad list``), or a project's own folder (``home.named`` says which, ``home.remove``
does it):

- **a file** is deleted: the one file, where it really is (a file reached through a linked folder is the file that
  folder holds), removed from the disk -- not moved to the trash -- and what cad keeps of it forgotten with it: its
  entry of the library whole (its star, when a page opened it, and this computer's record of what it is on a remote
  and of the link a clone took it from; the remote keeps its own), the ids its builds said, and the cache's folder
  of it (its count and picture, its kept checks, a board's kept exports). No other file is touched: a model built
  from code is its ``.xbf`` alone, its script stays, and running it writes the model again. That cannot be undone,
  so the command says first exactly which file goes, by its real path, and then asks, as every command that
  destroys asks (``cad._cli.consent``): at a terminal the question, and elsewhere (an agent, a pipe, ``--json``)
  nothing without ``--yes``: ``confirmation_required``, exit 2, naming the same command with ``--yes``, which
  whoever runs it passes once the person has said yes.
- **a file that is gone already** (a starred one, which the home lists still) is forgotten: nothing is there to
  delete, so nothing is asked.
- **a project's folder** is never deleted: it is the home's Remove from CAD, the project un-listed, nothing in its
  folder changed, its files standalone again and in Recents as before. Nothing is asked, and the line says so.

Any other path names nothing the home lists (``not_found``, exit 2), and nothing is deleted: a file the library has
no entry of that no project's folder holds, a folder that is no project's own (one inside a project is that
project's to list). A file the home does not list is deleted where it is, by whoever keeps it.

``LINK`` is a document's link (``<origin>/p/<id>``, as ``cad push`` and ``cad list --remote`` print it): the
signed-in account's document of it is deleted there (``DELETE /api/documents/<id>``, ``sharing.Account.delete``),
with its link, for anyone it was shared with too, and it cannot be undone. So it is read first and said -- its name
in the account, its link, whether it is shared -- and then asked, by the same consent. No file of this computer's
is touched: the file it was pushed from, or a clone of it, stays. What this computer kept of a push as that
document goes with it (``sharing.change``'s ``forget``: the library's ``remote`` record of its id, in each file's
entry that holds one), so the next push of such a file makes a new document by the file's own name, and never
commits to a name whose document is gone; the files are said (``forgot``). A link that names no document of the
account's is ``not_found`` (one shared by another account is its owner's to delete); any other text with ``://`` in
it is no link cad delete takes (``invalid_argument``). ``--json``: ``{"ok": true, "deleted": "document", "remote",
"id", "link", "name", "shared", "forgot": [each file of this computer's whose record of a push as it was dropped]}``.

The viewer that runs does a path's for the command (``{"op": "delete"}``), as it keeps a push for ``cad push``: so a
shell whose sandbox may not write cad's folders needs no permission, what that viewer holds of the file goes too,
and its pages hear every place again at once. Where none answers, or one of a release that does not know the
request, this process does it, starting none; a viewer that runs then reads the library as this process left it,
at its next look. One line says what was deleted, by its real path, or what was un-listed and that nothing in it
changed; ``--json``: ``{"ok": true, "deleted": "file", "path": <the path removed>, "row": <its row as the home
listed it>, "cache": <whether the cache kept a folder of it>, "remote"?, "origin"?}``, ``{"ok": true, "forgot":
"file", "row", "cache", ...}`` for one that was gone already, or ``{"ok": true, "forgot": "project", "project": <the
project>}``. Exit 0 where it did, 2 for a path that names nothing the home lists and where it was not confirmed, 1
where the file could not be removed or the folders written, and where a person asked said no (``cad._cli.errors``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from typing import Any

DEFAULT_PROG = "cad delete"
SUMMARY = ("delete a file the home lists from this computer's disk (asked first), un-list a project (nothing in "
           "its folder changes), or delete your cad.fun document by its link")
# How long the viewer may take to answer: one that never answers is not waited on.
VIEWER_SECONDS = 10.0


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(
        prog=prog,
        description="Delete a file the home lists from this computer's disk: the one file, where it really is, "
                    "removed and not moved to the trash, with what cad keeps of it (its place in Recents and "
                    "Starred, its star, this computer's record of where it was pushed, its picture and kept "
                    "checks). No other file is touched: a model built from code is its .xbf alone, and running its "
                    "script writes it again. That cannot be undone, so it says exactly which file goes and asks "
                    "first, and where nobody can be asked it does nothing without --yes. A project's folder is "
                    "never deleted: the project is un-listed, and nothing in its folder changes. Given a "
                    "document's link (https://cad.fun/p/<id>, as cad push and cad list --remote print it), it "
                    "deletes that document of your account's on cad.fun instead, with its link, for anyone it was "
                    "shared with too, asked first the same way; no file of this computer's is touched by that.")
    parser.add_argument("source", metavar="PATH|LINK",
                        help="a file the home lists (cad list), or a project's own folder; or a document's link, "
                             "to delete it from your account")
    from cad._cli.consent import add_yes

    add_yes(parser, "delete the file a PATH names, or the account's document a LINK names,")
    parser.add_argument("--json", action="store_true", help="what was deleted (or the failure) as one JSON object")
    return parser


def _asked(path: str, look: bool) -> dict[str, Any] | None:
    """``home.named`` (``look``) or ``home.remove`` of the absolute ``path``, made by the viewer that runs where one
    answers that knows the request (the module), else in this process; None where the path names nothing the home
    lists. ``OSError`` in either's words where it could not."""
    from cad._engine import client
    from cad._viewer import home

    try:
        found = client.request({"op": "delete", "path": path, **({"look": True} if look else {})}, start=False,
                               timeout=VIEWER_SECONDS)
    except ConnectionError:
        found = None  # none this shell may reach, or one of another release: done here
    if not isinstance(found, dict) or str(found.get("failed", "")).startswith("unknown request"):
        return home.named(home.State(), path) if look else home.remove(home.State(), path)
    if found.get("ok") is not True:
        raise OSError(str(found.get("failed") or "the viewer did not answer it"))
    return found.get("named" if look else "removed")


def named(path: str) -> dict[str, Any] | None:
    """What the absolute ``path`` names of the home (``home.named``), nothing changed: what is said before asking."""
    return _asked(path, look=True)


def removed(path: str) -> dict[str, Any] | None:
    """The absolute ``path`` deleted, or un-listed, as ``home.remove`` does it."""
    return _asked(path, look=False)


def _model(row: dict[str, Any]) -> bool:
    """Whether a row is a model built from code: its ``.xbf``, which running its script writes again."""
    return row.get("kind") == "xbf"


def _pushed(remote: Any) -> list[str]:
    """The link of each document a file's ``remote`` record says it was pushed as."""
    from cad._engine.ids import is_id
    from cad._share import sharing

    # Its link where the record holds the document's id (a build before this protocol kept another).
    return [sharing.Link(origin, remote[origin]["id"]).view for origin in sorted(remote or {})
            if isinstance(remote[origin], dict) and is_id(remote[origin].get("id"))]


def plan(found: dict[str, Any], asked: str) -> list[str]:
    """What deleting the file ``found`` names (``home.named``) removes, said before the question: the real path that
    goes, first and alone on its line."""
    path = found["path"]
    lines = [f"{path} will be removed from this computer's disk. It is not moved to the trash, and this cannot be "
             "undone."]
    if os.path.normcase(os.path.normpath(asked)) != os.path.normcase(os.path.normpath(path)):
        lines.append(f"{asked} is that file, reached through a link: the file itself is what goes.")
    if _model(found["row"]):
        lines.append("It is a model's file alone: a script that built it stays, and running it writes the model again.")
    links = _pushed(found.get("remote"))
    lines.append("What cad keeps of it goes with it: its place in the home, its picture and its kept checks."
                 + (f" The document it was pushed as stays ({links[0]}): `cad delete {links[0]}` deletes that."
                    if len(links) == 1 else ""))
    return lines


def text(found: dict[str, Any]) -> str:
    """What was deleted, or un-listed, in one line: the file by the path that was removed."""
    if found.get("forgot") == "project":
        project = found["project"]
        return (f"un-listed the project {project['name']} ({project['root']}): a project's folder is never deleted, "
                "nothing in it changed, and its files stay in Recents")
    row = found["row"]
    gone = "deleted" not in found
    lists = "Recents and Starred" if row["starred"] else "Recents"
    said = [f"forgot {row['path']}: no file was there to delete; off {lists}" if gone else
            f"deleted {found['path']}: the file is removed from this computer's disk, and off {lists}"]
    if found["cache"]:
        said.append("what the cache kept of it dropped")
    remotes = sorted(found.get("remote") or {})
    if remotes:
        links = _pushed(found["remote"])
        said.append(f"this computer's record of its push to {' and '.join(remotes)} too (the document there stays"
                    + (f": `cad delete {links[0]}` deletes it" if len(links) == 1 else "") + ")")
    if found.get("origin"):
        said.append("where it was cloned from too")
    if not gone and _model(row):
        said.append("a script that built it stays, and running it writes the model again")
    return ", ".join(said)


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
        raise Failure(f"{named} is no document's link (<origin>/p/<id>) and no path: cad delete deletes a file the "
                      "home lists by its path, un-lists a project by its folder, and deletes a document of your "
                      "account's by its link", "invalid_argument")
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
              f"({error.strerror or error}), so this computer still names the file as that document",
              file=sys.stderr, flush=True)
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


def path(given: str, *, yes: bool, as_json: bool, command: str) -> dict[str, Any]:
    """The file or the project the path ``given`` names deleted or un-listed (the module): a file that is there
    once the person has said yes (``consent.confirm``), by the real path the plan names. ``Failure`` for a path that
    names nothing the home lists, no yes, and where the file could not be removed."""
    from cad._cli.consent import confirm
    from cad._cli.errors import Failure

    asked = os.path.abspath(os.path.expanduser(given))
    try:
        found = named(asked)
    except OSError as error:
        raise Failure(f"could not read what the home lists of {asked}: {error.strerror or error}", "failed") from None
    if found is None:
        if os.path.isdir(asked):
            raise Failure(f"{asked} is a folder that is no project's own, and cad delete deletes no folder: it "
                          "deletes a file the home lists, and un-lists a project (`cad list projects`)", "not_found")
        raise Failure(f"{asked} is not a file the home lists, so it was not deleted: `cad list` lists what it does"
                      + ("; delete the file where it is" if os.path.exists(asked) else " (and no file is there)"),
                      "not_found")
    if found["what"] == "file" and found["there"]:
        confirm(f"deleting {found['path']} from this computer's disk, which cannot be undone,",
                f"Delete {found['path']}? This cannot be undone", yes=yes, as_json=as_json, command=command,
                preview=plan(found, asked.replace(os.sep, "/")))
    try:
        done = removed(asked)
    except OSError as error:
        raise Failure(f"could not delete {found.get('path') or asked}: {error.strerror or error}; nothing of it "
                      "was forgotten", "failed") from None
    if done is None:  # it left the home between the look and the yes
        raise Failure(f"{asked} is not a file the home lists now, so it was not deleted", "not_found")
    return done


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.consent import retry
    from cad._cli.errors import Failure, write
    from cad._cli.locate import There, locate

    words = list(sys.argv[1:] if argv is None else argv)
    args = build_parser(prog).parse_args(words)
    try:
        found = locate(args.source, command=prog)
        if isinstance(found, There) or "://" in found.path:
            # A document on a remote (a link of any origin an account is signed in to): the account's, deleted there.
            done = document(args.source, yes=args.yes, as_json=args.json, command=retry(prog, words))
            said = document_text(done)
        else:
            done = path(found.path, yes=args.yes, as_json=args.json, command=retry(prog, words))
            said = text(done)
    except Failure as failure:
        return write(failure, prog=prog, as_json=args.json)
    print(json.dumps({"ok": True, **done}, ensure_ascii=False, separators=(",", ":")) if args.json else said)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
