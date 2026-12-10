"""The pieces a page draws a document from, a document's picture for the home, and a document written as another
file, made in a CAD function by the code a computer's viewer makes them with: a program of its own (``python -P
pieces.py <file> <request>``), run in a read's scratch folder on the document's own file (``read.KINDS``'s row
``pieces``).

``request`` (JSON) says ``what`` to make of the file, the ``version`` the service names the file by (the SHA-256 of
its bytes, which a page's names of its pieces carry) and the ``maker`` the service expects (``maker``, a picture's
``pictured``: one of another build makes nothing):

* ``draw``: what a page draws. Of an ``.xbf`` or a STEP, its structure and every part's mesh; of a DXF, its drawing;
* ``elements``: the whole element table of every part of an ``.xbf`` or a STEP: what a pick in the part asks;
* ``picture``: the home's picture of the file, the still a computer's viewer draws of it (``cad._viewer.pictures``);
* ``export`` (with ``format`` and ``document``): the file written as another, the bytes ``cad export`` writes.

**Made by the viewer's own code.** A computer's viewer makes these on a miss (``cad._viewer.making``) by asking a
process that reads the file once (``making.once``: ``python -m cad._engine.reading --once``), which keeps each piece
where a reader keeps its parts, and answers a read from there (``cad._viewer.derived.Store``). So does this: the job
is ``making.Maker``'s, asked through ``making.once``; each piece is then read through ``derived.Store`` by the name a
page asks a computer for it by, an export is ``cad._viewer.exporting.export``'s, and a picture is what a computer's
viewer has the file's type draw (its ``picture``, of ``cad.hosted``'s ``document_types``), asked of a process that
reads the file once. What differs is the version in a piece's name: a computer names a file's state by its time and
size (``ids.stamp``), the service by its bytes.

**What it leaves** in the run's output folder (``OUT``), which the function writes under the task's prefix and the
service keeps from there (``cad_fun.pieces``): ``<what>.pack``, every piece end to end, each after its length (four
bytes, little-endian: the frame ``/api/derived`` answers it in); and ``<what>.json``, ``{"made", "what", "version",
"pieces": [[kind, name, offset, length], ...]}``, where each piece's bytes are in the pack. An export leaves the one
file ``export``, a picture the one file ``picture.png``. Its last line of output is ``{"ok": true, ...}``, or
``{"ok": false, "reason", "error", "hint"}`` and exit status 1: ``unreadable`` for a file its reader refuses (the
words a computer's viewer answers), ``other_build`` for a request of another build's.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import sys
import time
from pathlib import Path
from typing import Any, NoReturn

__all__ = ["MADE", "OTHERS", "OUT", "PICTURED", "main", "maker", "pictured"]

#: The number of what this module leaves (the pack, its index, which pieces): moved on when that changes.
MADE = 1
#: The folder of a run's scratch it writes into (``verbs.OUT``).
OUT = ".out"
#: The number of the picture it leaves (its size, its framing, what it stands on): moved on when that changes.
PICTURED = 1
#: What a request asks beside a making of pieces (``draw``, or the kind of one its type makes at its asking).
OTHERS = ("picture", "export")
_LENGTH = struct.Struct("<I")


def maker(name: str) -> str:
    """What decides the bytes of the pieces made here of the file ``name`` (``cad_fun.pieces.maker`` is the same):
    this program's number and what its type says its pieces' bytes follow (``made_by``)."""
    from cad.hosted import document_types, file_kind

    kind = file_kind(name)
    named = [MADE, *(document_types.of(kind).made_by() if kind is not None else ())]
    return hashlib.blake2b(json.dumps(named).encode("utf-8"), digest_size=8).hexdigest()


def pictured() -> str:
    """What decides a picture made here (``cad_fun.pieces.pictured`` is the same): its own number, and none of a
    piece's, so a build that makes other pieces keeps the pictures an earlier one drew."""
    return f"picture-{PICTURED}"


def _refuse(reason: str, error: str, hint: str) -> NoReturn:
    print(json.dumps({"ok": False, "reason": reason, "error": error, "hint": hint}), flush=True)
    raise SystemExit(1)


def _job(path: Path, stamp: str, what: str) -> Any:
    """The viewer's job of the file's version (``making.Maker``), asked of a process that reads the file once: of
    ``elements``, every part's table in place of what a page draws (its type's ``make``)."""
    from cad.hosted import making

    maker_ = making.Maker(asking=making.once, jobs=1, what=what)
    job = maker_.make(path, stamp)
    while job.under_way:
        maker_.wait(time.monotonic() + 0.5)
    return job


def _pieces(path: Path, stamp: str, version: str, what: str, job: Any) -> Any:
    """Each piece of ``what`` the job made, ``(kind, the name a page of the service asks for it by, its bytes)``, read
    where the reader kept it by the name a computer's page asks for it by: its type's to list (``pieces``)."""
    from cad.hosted import derived, document_types, file_kind

    return document_types.of(file_kind(path)).pieces(document_types.Source(path, stamp), version, job.said, what,
                                                     derived.Store())


def _made(path: Path, asked: dict[str, Any], out: Path) -> dict[str, Any]:
    from cad.hosted import stamp as stamp_of

    what, version = asked["what"], asked["version"]
    began = time.monotonic()
    stamp = stamp_of(os.stat(path))
    job = _job(path, stamp, what)
    if job.state == "failed":
        _refuse("unreadable", *job.failure)
    if job.state != "done":
        _refuse("error", f"{path.name} changed while it was read", "ask again")
    read = time.monotonic()
    index: list[list[Any]] = []
    at = 0
    with open(out / f"{what}.pack", "wb") as pack:
        for kind, name, data in _pieces(path, stamp, version, what, job):
            if data is None:
                continue  # a piece the reader keeps none of is none here, as a computer's viewer answers it
            pack.write(_LENGTH.pack(len(data)))
            pack.write(data)
            index.append([kind, name, at + _LENGTH.size, len(data)])
            at += _LENGTH.size + len(data)
    (out / f"{what}.json").write_text(json.dumps({"made": MADE, "what": what, "version": version, "pieces": index},
                                                 separators=(",", ":")), encoding="utf-8")
    return {"pieces": len(index), "bytes": at, "parts": len(job.keys or ()),
            "seconds": {"read": round(read - began, 3), "pack": round(time.monotonic() - read, 3)}}


def _exported(path: Path, asked: dict[str, Any], out: Path) -> dict[str, Any]:
    from cad.hosted import exporting
    from cad.hosted import stamp as stamp_of

    began = time.monotonic()
    try:
        kept, data = exporting.export(str(asked["document"]), path, str(asked["format"]), stamp_of(os.stat(path)))
    except exporting.Refused as refused:
        _refuse("unreadable", refused.error, refused.hint)
    except exporting.Moved:
        _refuse("error", f"{path.name} changed while it was written", "ask again")
    except RuntimeError as error:
        _refuse("error", (str(error).strip().splitlines() or ["the export failed"])[-1], "ask again")
    target = out / "export"
    if kept is not None:
        shutil.move(str(kept), target)
    else:
        target.write_bytes(data)
    return {"bytes": target.stat().st_size, "seconds": {"read": round(time.monotonic() - began, 3)}}


def _drawn(path: Path, asked: dict[str, Any], out: Path) -> dict[str, Any]:
    """The file's picture, as a computer's viewer has one drawn where the file has no reader: by its type
    (``picture``), asked of a process that reads it once."""
    from cad.hosted import document_types, file_kind, making

    began = time.monotonic()
    answer: dict[str, Any] = {}

    def asking(read: Path, request: dict[str, Any], told: Any) -> Any:
        found = making.once(read, request, told)
        answer.update(found[0])
        return found

    kind = file_kind(path.name)
    png = None if kind is None else document_types.of(kind).picture(document_types.Source(path), asking)
    if png is None:
        said = (str(answer.get("failed") or "").strip().splitlines() or [f"no picture of {path.name} was drawn"])[-1]
        if answer.get("code") == "refused":
            _refuse("unreadable", said, "fix the file, or build its model again")
        _refuse("error", said, "ask again")
    (out / "picture.png").write_bytes(png)
    return {"bytes": len(png), "seconds": {"read": round(time.monotonic() - began, 3)}}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -P pieces.py FILE REQUEST (a CAD function's own, run for a task)", file=sys.stderr)
        return 2
    from cad.hosted import document_types, file_kind

    path, asked = Path(argv[0]).resolve(), json.loads(argv[1])
    what = asked.get("what")
    kind = file_kind(path.name)
    made = () if kind is None else document_types.of(kind).artifacts()
    makings = ("draw", *(each.kind for each in made if each.asked))  # its pieces: what a page draws, and each kind asked
    if what not in (*makings, *OTHERS) or not isinstance(asked.get("version"), str):
        _refuse("error", "a request says what to make, and the version of the file it is of", "ask again")
    ours = pictured() if what == "picture" else maker(path.name)
    if asked.get("maker") != ours:
        _refuse("other_build", f"this function's build makes {ours}, and the service asked for {asked.get('maker')}",
                "deploy the service's functions and its API from one commit")
    out = Path(OUT)
    out.mkdir(exist_ok=True)
    answer = _exported(path, asked, out) if what == "export" else _drawn(path, asked, out) if what == "picture" \
        else _made(path, asked, out)
    print(json.dumps({"ok": True, "what": what, **answer}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
