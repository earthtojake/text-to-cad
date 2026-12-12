"""``cad list [--remote] [PLACE] [-q WORDS] [--json]``: what the viewer's home shows of this computer, a place at a
time, or with ``--remote`` what the hosted home shows of the account (below). Of this computer it is read
by the home's own read (``cad._viewer.home.read``) from the files it is read from -- the library, the cache's notes
and the ids the runs said -- by this process: no viewer is asked and none is started, and a viewer that runs answers
its ``GET /api/home?place=<place>`` the same (``home``'s **With no application**).

``PLACE`` is one of the home's: ``recents`` (the default: the files a page opened, a person starred or a run wrote,
starred first, then the latest), ``starred``, ``projects`` (the folders opened as projects, and no rows), or a
project's folder -- by its path (``cad list ~/arm/parts``: the project it is in, ``home.place_of``) or by the home's
own name for it (``project/<id>[/<path below its root>]``, as a row's ``project`` spells it). One of the three names
is the place, never a folder of that name: ``./starred`` names the folder. ``-q WORDS`` (``--search``) is the home's
search of the place's documents.

``--json`` is the read's own JSON, unchanged (``{"place", "q", "rows", "recent", "projects", "truncated",
"revision"}``, each row the home's one row). Without it, the place is said first, then one row a line: a star where
the file is starred, its name (a folder's with ``/`` after it), its kind (``folder`` for a folder, ``-`` for a file
no page reads), when it changed (this computer's time; ``gone`` for a file the library keeps that is not there), and
where it is. A project's top folder then says the files it leads with (``recent``: the library's files below it); the
projects are a line each, by their folder. A last line says where a place held more than it lists.

``--remote`` reads the same home of the signed-in account on the remote instead (``GET /api/home?place=&q=`` there,
one API with the viewer's: ``cad._share.sharing.Account.home``), by this process, and prints it the same: ``--json``
the remote's read unchanged, else the same lines, the place said with the remote's host, each row's place its link
(``<origin>/p/<id>``, which ``cad clone`` and ``cad delete`` take) and then its name in the account (``location``),
with ``shared`` after it where anyone with the link reads it. ``PLACE`` is ``recents``, ``starred`` or ``projects``
there: an account has no folders of a computer's. It needs a sign-in (``signin_required``, naming ``cad login``).

Exit 0 where the place was read; 2 for a place that is none, a folder in no project, a project forgotten or a folder
gone (``not_found``), and a search of the projects (``invalid_argument``): ``cad._cli.errors``. Reading the home
knows the models the runs built since (``live.know_built``), as a page's read does; where the state folder cannot be
written (a sandbox), they are listed once a viewer has read them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from typing import Any

DEFAULT_PROG = "cad list"
SUMMARY = ("what the viewer's home lists of this computer: recents, starred, projects or a project's folder; "
           "--remote, of your cad.fun account")
# The home's places that are no folder's, as a line names each.
_NAMED = {"recents": "Recents", "starred": "Starred", "projects": "Projects"}


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(
        prog=prog,
        description="List what the viewer's home shows of this computer, a place at a time, read from the same files "
                    "by the same code as the home's own read: no viewer is asked, and none is started. One row a "
                    "line: a star where the file is starred, its name, its kind, when it changed and where it is. "
                    "--remote lists your cad.fun account's documents instead, the same way: each row's place is its "
                    "link, which cad clone and cad delete take, then its name in the account, and whether it is "
                    "shared; it needs a sign-in (cad login).")
    parser.add_argument("--remote", action="store_true",
                        help="list the signed-in account's documents on cad.fun, not this computer's files: PLACE is "
                             "recents, starred or projects there")
    parser.add_argument("place", metavar="PLACE", nargs="?", default="recents",
                        help="recents (the files a page opened, a person starred or a run wrote; starred first, then "
                             "the latest), starred, projects (the folders opened as projects), or a project's folder "
                             "by its path")
    parser.add_argument("-q", "--search", metavar="WORDS", default="",
                        help="only the place's documents whose name or path holds every word, whatever its case: of "
                             "a project's folder, the files anywhere below it")
    parser.add_argument("--json", action="store_true",
                        help="the home's read of the place as one JSON object, as the viewer's GET /api/home answers "
                             "it")
    return parser


def place(app: Any, given: str) -> str:
    """The home's place ``given`` names: one of its names as it is, else a folder's (``home.place_of``). ``Failure``
    for a word that is neither (``not_found``)."""
    from cad._cli.errors import Failure
    from cad._viewer.home import PLACES, parse_place, place_of

    if given in PLACES:
        return given
    if given.startswith("project/"):
        try:
            parse_place(given)
            return given
        except ValueError:
            pass  # a folder named so, then
    folder = os.path.abspath(os.path.expanduser(given))
    found = place_of(app, folder)
    if found is not None:
        return found
    if os.path.isdir(folder):
        raise Failure(f"{folder} is in no project: `cad viewer {folder}` opens it as one, and `cad list projects` "
                      "lists the projects", "not_found")
    raise Failure(f"{given} is no place of the home and no folder: cad list takes recents, starred, projects or a "
                  "project's folder", "not_found")


def _count(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def _when(seconds: Any) -> str:
    """A time as a row says it, to the minute, in this computer's time."""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds)) if isinstance(seconds, (int, float)) else "-"


def _cells(row: dict[str, Any]) -> tuple[str, ...]:
    """A row's words: its star, its name, its kind, when it changed and where it is; and of an account's document
    (``--remote``: a row that says its ``location``), after its link, its name in the account and whether it is
    shared."""
    if row["folder"]:
        return " ", row["name"] + "/", "folder", "-", row["path"]
    cells = ("*" if row["starred"] else " ", row["name"], row["kind"] or "-",
             "gone" if row["gone"] else _when(row["updated"]), row["path"])
    if isinstance(row.get("location"), str):
        return (*cells, row["location"] + ("  shared" if row.get("shared") is True else ""))
    return cells


def _lines(cells: list[tuple[str, ...]]) -> list[str]:
    """Rows' words in columns, the last as long as it is."""
    widths = [max(len(row[at]) for row in cells) for at in range(len(cells[0]) - 1)] if cells else []
    return ["  ".join([*(word.ljust(width) for word, width in zip(row, widths)), row[-1]]) for row in cells]


def _held(rows: list[dict[str, Any]]) -> str:
    """What a list holds, counted: its folders, then its files."""
    folders = sum(1 for row in rows if row["folder"])
    files = len(rows) - folders
    said = ([_count(folders, "folder")] if folders else []) + ([_count(files, "file")] if files or not folders else [])
    return "no files" if not rows else ", ".join(said)


def text(answer: dict[str, Any], host: str | None = None) -> str:
    """A read of the home as lines (the module): the place first, then a row a line; ``host``, the remote's whose
    read it is, said with the place."""
    named, words = answer["place"], answer.get("q")
    matching = f' matching "{words}"' if words else ""
    on = f" on {host}" if host else ""
    if named == "projects":
        projects = answer["projects"]
        cells = [(" ", each["name"], "project", "missing" if each["missing"] else _when(each["opened"]), each["root"])
                 for each in projects]
        return "\n".join([f"Projects{on}: {len(projects) or 'none'}", *_lines(cells)]) + "\n"
    if named in _NAMED:
        head = _NAMED[named] + on
    else:
        ident, _, inside = named.removeprefix("project/").partition("/")
        project = next((each for each in answer["projects"] if each["id"] == ident), None)
        root = project["root"] if project is not None else ident
        head = f"{root}/{inside}" if inside else root
        if project is not None and project["missing"]:
            head += " (its folder is gone)"
    lines = [f"{head}{matching}: {_held(answer['rows'])}", *_lines([_cells(row) for row in answer["rows"]])]
    if answer["recent"]:
        lines += [f"recent below it: {_held(answer['recent'])}", *_lines([_cells(row) for row in answer["recent"]])]
    if answer.get("truncated"):
        lines.append("and more: the place holds more than it lists" + ("" if words else "; -q WORDS narrows it"))
    return "\n".join(lines) + "\n"


def remote(given: str, words: str) -> tuple[dict[str, Any], str]:
    """The remote's read of the place ``given`` names of the signed-in account's home (the module), and the
    remote's host. ``Failure`` for a place an account has none of, for no sign-in, and in the remote's words where it
    refuses or does not answer."""
    from cad._account import client
    from cad._cli.errors import Failure
    from cad._engine.ids import is_id
    from cad._share import sharing
    from cad._state.services import remote_url
    from cad._viewer.home import PLACES

    if given not in PLACES and not given.startswith("project/"):
        raise Failure(f"{given} is no place of an account's home: cad list --remote takes recents, starred or "
                      "projects", "not_found")
    origin = remote_url()
    try:
        answer = sharing.Account(origin).home(given, words)
    except sharing.Refused as refusal:
        raise Failure(f"{client.host(origin)}: {refusal.error}" + (f"; {refusal.hint}" if refusal.hint else ""),
                      {400: "invalid_argument", 404: "not_found"}.get(refusal.status, "failed")) from None
    except (sharing.Unreachable, client.Unreachable) as error:
        from cad._cli.push import _unreached

        raise Failure(_unreached(origin, error)) from None
    if not all(isinstance(answer.get(key), kind) for key, kind in (
            ("place", str), ("rows", list), ("recent", list), ("projects", list))) or not all(
            isinstance(row, dict) and {"name", "path", "kind", "folder", "starred", "gone", "updated"} <= set(row)
            and isinstance(row["name"], str) and isinstance(row["path"], str)
            for row in [*answer["rows"], *answer["recent"]]):
        raise Failure(f"{client.host(origin)} answered no read of a home")
    # Where a document is: its link at the origin this command asked, the one `cad clone` and `cad delete` take,
    # whatever address the remote knows itself by behind the one it is reached at.
    for row in [*answer["rows"], *answer["recent"]]:
        if is_id(row.get("id")):
            row["path"] = sharing.Link(origin, row["id"]).view
    return answer, client.host(origin)


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.errors import Failure, write
    from cad._viewer.home import State, read

    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.remote:
        try:
            answer, host = remote(args.place, args.search)
        except Failure as failure:
            return write(failure, prog=prog, as_json=args.json)
        sys.stdout.write(json.dumps(answer, ensure_ascii=False, separators=(",", ":")) + "\n" if args.json
                         else text(answer, host))
        return 0
    app = State()
    try:
        named = place(app, args.place)
        try:
            found = read(app, named, args.search)
        except ValueError as refused:
            raise Failure(str(refused), "invalid_argument") from None
        if found.answer is None:
            raise Failure(f"{found.nowhere}: `cad list projects` lists the projects", "not_found")
    except Failure as failure:
        return write(failure, prog=prog, as_json=args.json)
    sys.stdout.write(json.dumps(found.answer, ensure_ascii=False, separators=(",", ":")) + "\n" if args.json
                     else text(found.answer))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
