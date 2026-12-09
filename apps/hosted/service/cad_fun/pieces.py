"""What a page draws of a document, a document written as another file, and a document's picture for its row of the
home: ``GET /api/derived``, ``GET /api/documents/<id>/export`` and ``GET /api/documents/<id>/thumbnail``, answered as
a computer's viewer answers them (``cad/_viewer/http_app.py``, ``docs/design/wire-format.md``'s **What a page
draws**), from pieces the ``read`` function makes and the bucket keeps.

**The same code as a computer's.** The first two routes are the API's own handlers (``cad._service.app``'s
``read_pieces`` and ``export``, which a computer's viewer answers by too), over this service's pieces (``Pieces``,
which implements ``cad._service.backend``'s Protocol as a computer's does). An answer's bytes are
``cad._viewer.derived.answered``'s, and whether a piece the
store lacks is being made, is none or cannot be made is ``cad._viewer.making.Asked``'s: the two are given this
service's store and its maker (``_View``) where a computer's viewer gives them its disk cache and its reader. The
pieces themselves are made by the viewer's own code in a CAD function (``work/pieces.py``). What differs is where
they are kept, who makes them, and the version in a piece's name: the SHA-256 of the file's bytes, where a computer
says its file's time and size.

**Where they are kept**: under the account, beside its bytes and never among them,
``accounts/<account>/derived/<the file's SHA-256>/<maker>/<stem>/``:

* ``draw.pack`` and ``draw.json``: what a page draws (a model's structure and each part's mesh; a DXF's drawing),
  every piece end to end in the pack, each after its length, and where each is (``{"pieces": {"<kind>/<name>":
  [offset, length]}}``);
* ``elements.pack`` and ``elements.json``: every part's whole element table, what a pick in the part asks;
* ``export-<format>``: the file written as another;
* ``picture``: the document's picture (a PNG of a card's size, ``pictures.SIZE``), which is kept under a maker of
  its own, ``picture-<PICTURED>`` (``pictured``).

They are named by the bytes they were made of, so a new version of a document never reads a piece of the last one,
and two documents of the same bytes read the same pieces; by ``maker`` (what decides a piece's bytes: the mesh's,
the structure's and the facts' numbers, ``cad._engine.mesh_format``; the release, for a DXF's drawing), so a build of
the service that makes other bytes reads none an earlier one made, and still reads the pictures one drew, whose
maker has a number of its own; and by the name the file is read under (its stem, which a STEP's unnamed roots are
named by). An index is written last and never changed: a read finds every piece of a version or none.

**When they are made** (``committed``, ``_View``): every commit of a model or a drawing starts the making of what
its page draws, of its parts' element tables and of its picture, three tasks of the ``read`` function at once (a
drawing's two: it has no element tables; a mesh's one, its picture: a page draws a mesh from the file itself), so
the first page that opens it finds them or waits for no more than is left of them; a miss by its owner starts them
where nothing did (a document committed before the service drew any, pieces a sweep took, a build of the service
that makes other bytes). **A visitor** of a shared document starts what the commit would have, once
(``_View._visited``): each of them where nothing ever tried it, which is where the tasks table has no row of it (a
document shared and never opened by its owner, after a build of the service that makes other bytes); it runs on the
owner's seconds, as the commit's does. Where a row is there, whatever it says (being made, failed, lost, canceled),
a visitor starts nothing, so one costs an owner at most the makings its commit would have run, each once for as long
as its row is kept (a day); and where nothing is being made after that (the row of a making that ended without its
pieces, the owner's seconds of the hour spent, as many makings as the account has at once, its budget of what is
made full) the read is refused (501, which the page shows as a model not drawn here yet). An export is made when its
owner first asks for it, and kept; a visitor's asking writes none. **One making a version**: a row of the tasks
table (``pieces:<what>:...`` → its task) is written only where there is none, so however many pages ask at once, one
task runs; the making of a version a newer commit replaced is canceled (``drawn:<document>`` says which tasks a
document's last commit started). These tasks are the service's own: they are not counted among what the account runs
at once (``tasks.ACCOUNT_TASKS``). A making that failed is answered as a computer's viewer answers a document its
reader cannot read (422, its words), for as long as its task is kept; one the service lost (never started, an
internal failure) is started again after ``RETRY_SECONDS``, by its owner's read. A file larger than ``MAX_SOURCE``
is not read at all: 422, saying so.

**A document's picture and its count of parts** (``said``, ``noted``, ``shown``, ``picture``), for its row of the
home, as a computer's home has them (``cad/_viewer/pictures.py``): the picture is the one the viewer's own code
draws of the file for a computer's home (``pictures.asked``: the engine's still of the whole model, at a card's
size), of every kind it draws one of (its type's ``pictured``), made by the ``read`` function as one more making, under
the rules of the others (one a version, the account's seconds and its makings at once, its budget of what is made,
the sweep). A computer pictures a document when a page first shows it, since its home lists what was opened; this
home lists every document the account pushed, so the picture is started at the commit, with the rest, and where
that started none (the account's makings at once taken, its hour's seconds spent, a document committed before
pictures were drawn) by the page that shows the document: its owner's ``POST /api/home`` ``opened``, or a read of
its structure or its drawing (a visitor's only where nothing ever tried, as above). A picture that could not be drawn
is a card without one, and no error of the document's. The count is of part occurrences, read from the structure a
page draws the document from (its type's ``count``) once that is kept: of a type with a structure alone, and none of
a structure longer than ``STRUCTURE_BYTES``. Both are **said by the document's record**, so the home reads no object
of the bucket for a row: ``pictured`` (``{"version", "by", "at"}``: the bytes it is of, its maker, when it was
noted) and ``parts`` (``{"version", "count"}``), each written when what it says is kept (``settled``), or found kept
at a commit or by a page that shows the document (another document of the same bytes), and only while the
document's own file is still those bytes (``Store.change``'s ``own``). A row says them of the bytes the document is
now and of no others (``said``): its ``picture`` is a token that changes with the picture (when it was noted, in
milliseconds), which the picture's address carries, and a new version's row says neither until its own are kept.
Writing them is a change of the document in the account's feed, moving the places that list it, so a home's page
hears (the event socket's ``home``) and reads its rows again: a card fills in without a reload. ``GET
/api/documents/<id>/thumbnail`` answers the picture as a computer's viewer does (``image/png``, ``no-store``, the
headers of a file's raw bytes; 404 where the record says none of this version) to whoever may read the document,
and starts nothing. A page sends no picture here (``POST /api/home`` ``picture``): the kinds a page pictures itself
(a board, a schematic) are none the service keeps.

**How much is kept.** Of one version, a pack is at most ``PACK_LEAST`` or ``PACK_TIMES`` times its file's bytes, the
larger (measured: what a page draws of a STEP is about the file's own size, of an ``.xbf`` three times it, and the
element tables half of that again), an export at most ``tasks.MAX_DOCUMENT`` and a picture ``PICTURE_BYTES`` (and a
PNG of a card's size, or it is not kept): a function that left more left it for nothing (``too_large``). Of an
account, everything kept here is counted on its item (``Store.count_made``: each pack, index, export and picture as
it is kept, less what it replaced) and held to a budget the size of its documents' (``Store.making``): past it no
making is started (413, ``code`` ``too_large``, the numbers), and what one left that would pass it is not kept (the
making failed, ``too_large``, the same words). The sweep takes off what it deletes and sets the count right
(``sweeper.py``).

**An answer's size.** A function answers at most about 6 MB, so one answer here carries ``ANSWER_BYTES`` at most (a
computer's carries 32 MiB): the rest of a read is ``LATER``, which the page asks for next, as it does of any server.
A read's first piece is carried whatever its size (the wire's rule), so one larger than that is answered by a
``307`` to a link that reads the same answer from the bucket (``_composed``: the piece's frame copied out of its
pack, then ``LATER`` for each name after it), kept a day; the CAD app's page, which reaches no link, is answered the
bytes.

**What removes them** (``sweeper.py``): the sweep of an account takes the pieces of bytes no document of it names
any more (a version a commit left behind, a deleted document's) when it takes those bytes, a grace after the commit
or the delete, and those an earlier build of the service made (``kept``); an account's deletion takes everything
under ``accounts/<account>/``, and its rows here.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import traceback
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from typing import Any

from cad import __version__
from cad.hosted import (FACTS_VERSION, RAW_FILE_HEADERS, ApiError, Held, Stale, derived, document_types, exporting,
                        file_kind, making, meshed_by, pictures, service, structured_by, wire)

from .storage import LINK_SECONDS, OverMade, Store, blob_key, error_code
from .tasks import MAX_DOCUMENT, OUT, PIECES, SECONDS, TASK_SECONDS, Busy, _Refused, _Unread, temporary_key

__all__ = ["ANSWER_BYTES", "MADE", "MAX_SOURCE", "PACK_LEAST", "PACK_TIMES", "PICTURE",
           "PICTURED", "PICTURE_BYTES", "RETRY_SECONDS", "STRUCTURE_BYTES", "WHATS", "committed", "export", "folder",
           "kept", "maker", "noted", "picture", "pictured", "prefix", "read", "said", "settled", "shown"]

#: The number of what ``work/pieces.py`` leaves (its ``MADE``): moved on when that changes.
MADE = 1
#: What is made of a document a page draws, each a task of its own.
WHATS = ("draw", "elements")
#: A document's picture for its row of the home: a making of its own beside those, of every kind a computer's viewer
#: pictures (its type's ``pictured``).
PICTURE = "picture"
#: The number of the picture ``work/pieces.py`` leaves (its ``PICTURED``): moved on when that changes.
PICTURED = 1
#: The most a picture is, in bytes (a card's 480 by 320 is a few tens of thousands).
PICTURE_BYTES = 2**20
#: The largest structure read for a document's count of part occurrences.
STRUCTURE_BYTES = 32 * 2**20
#: The most bytes one answer carries: a function's answer is at most about 6 MB, and its bytes travel as base64.
ANSWER_BYTES = 4 * 2**20
#: The largest file pieces are made of, in bytes: what the ``read`` function reads within its memory and its time.
MAX_SOURCE = 256 * 2**20
#: The most one pack of a version is, in bytes: this, or so many times the file it was made of, the larger.
PACK_LEAST = 64 * 2**20
PACK_TIMES = 8
#: How long after a making the service lost another may be started.
RETRY_SECONDS = 60.0
#: How long an export's request waits for it to be written before it says to ask again.
EXPORT_WAIT = 20.0
#: The most an index is, in bytes and in pieces.
MAX_INDEX = 32 * 2**20
MAX_PIECES = 250_000
#: Where an answer too long for a function is written for its link (the bucket keeps ``tmp/`` a day).
COMPOSED = "tmp/answers/"
# The kinds of piece each making leaves, so a making is of the types with one of them (their ``artifacts``); a
# making's failures another may be started after.
_LEAVES = {"draw": ("structure", "mesh", "drawing"), "elements": ("elements",)}
_LOST = ("not_started", "internal_error", "error", "other_build", "failed")
# S3 copies a part of an object into another only where the part is at least this long (but an object's last).
_PART = 5 * 2**20
# Pieces of a pack this near are read as one range, of at most this many bytes; so many ranges at once.
_GAP, _RANGE, _READS = 256 * 1024, 8 * 2**20, 8
_LENGTH = struct.Struct("<I")
_LATER = _LENGTH.pack(derived.LATER)
_ELSEWHERE = "open it with cad on a computer"
# The indexes this instance read, by their keys: an index never changes. The pieces of them all, at most.
_INDEXES: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
_HELD = 400_000


def maker(dxf: bool = False) -> str:
    """What decides the bytes of the pieces a CAD function makes (``work/pieces.py``'s ``maker`` is the same, and one
    of another build's makes nothing): what a mesh's, a structure's and an element table's bytes follow; of a DXF's
    drawing, which no number of its own names, the release of cad."""
    named: list[Any] = [MADE, "drawing", __version__] if dxf else [MADE, meshed_by("native"), structured_by(),
                                                                   FACTS_VERSION]
    return hashlib.blake2b(json.dumps(named).encode("utf-8"), digest_size=8).hexdigest()


def pictured() -> str:
    """What decides a picture a CAD function draws (``work/pieces.py``'s ``pictured`` is the same): its own number
    and none of a piece's, so a build of the service that makes other pieces keeps the pictures an earlier one drew."""
    return f"picture-{PICTURED}"


def _by(what: str, name: str) -> str:
    """Who makes ``what`` of the file ``name``, as its folder and its row name it."""
    return pictured() if what == PICTURE else maker("drawing" in _pieces(name))


def _pieces(name: str) -> tuple[str, ...]:
    """The kinds of piece made of the file ``name`` for its page, as a computer's viewer makes them (its type's
    ``artifacts``); none of a file of no type, or of a type whose page reads its files alone."""
    kind = file_kind(name)
    return () if kind is None else document_types.of(kind).pieces_made()


def _one(what: str) -> bool:
    """Whether ``what`` is kept as one object (a picture, an export), not a pack and its index."""
    return what == PICTURE or what.startswith("export-")


def prefix(account: str) -> str:
    """Where the pieces of an account's documents are kept."""
    return f"accounts/{account}/derived/"


def _stem(name: str) -> str:
    return hashlib.blake2b(PurePosixPath(name).stem.encode("utf-8"), digest_size=8).hexdigest()


def folder(account: str, sha: str, name: str, what: str = "draw") -> str:
    """Where the pieces of the file ``name`` whose bytes are ``sha`` are kept (the module); with ``what``
    ``PICTURE``, where its picture is."""
    return f"{prefix(account)}{sha}/{_by(what, name)}/{_stem(name)}/"


def kept(key: str) -> tuple[str, bool] | None:
    """Of an object of an account's pieces, by its key after ``prefix``: the SHA-256 of the bytes it was made of, and
    whether this build of the service made it (one of an earlier build's is read by nothing); None for a key that is
    no piece's."""
    sha, _, rest = key.partition("/")
    made_by = rest.partition("/")[0]
    if len(sha) != 64 or not made_by:
        return None
    return sha, made_by in (maker(), maker(True), pictured())


def _row(what: str, sha: str, name: str) -> str:
    """The sort key of the row that says which task makes ``what`` of those bytes read under that name."""
    return f"pieces:{what}:{sha}:{_by(what, name)}:{_stem(name)}"


def _there(store: Store, key: str) -> int | None:
    """The size of the object ``key``, or None for none."""
    try:
        return int(store.s3.head_object(Bucket=store.bucket, Key=key)["ContentLength"])
    except Exception as error:  # noqa: BLE001 -- only S3's word for an object that is not there is taken
        if error_code(error) in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def _index(store: Store, key: str) -> dict[str, Any] | None:
    """The index at ``key`` (``{"pieces": {"<kind>/<name>": [offset, length]}, "keys"}``), or None for none: read
    once an instance."""
    at = (store.bucket, key)
    found = _INDEXES.get(at)
    if found is not None:
        _INDEXES.move_to_end(at)
        return found
    try:
        held = store.s3.get_object(Bucket=store.bucket, Key=key)
    except Exception as error:  # noqa: BLE001
        if error_code(error) in ("404", "NoSuchKey", "NotFound"):
            return None
        raise
    pieces = {name: (int(where[0]), int(where[1])) for name, where in json.loads(held["Body"].read())["pieces"].items()}
    found = {"pieces": pieces, "keys": frozenset(name[len("mesh/"):].rpartition("@")[0] for name in pieces
                                                 if name.startswith("mesh/"))}
    _INDEXES[at] = found
    while len(_INDEXES) > 1 and sum(len(each["pieces"]) for each in _INDEXES.values()) > _HELD:
        _INDEXES.popitem(last=False)
    return found


class _Gone(Stale):
    """A pack this instance read the index of is in the bucket no more (a sweep took it, with the bytes it was made
    of, and a document names those bytes again): the index is forgotten, and the read asks again how things stand."""


def _ranged(store: Store, pack: str, offset: int, length: int) -> bytes:
    """``length`` bytes at ``offset`` of the pack; ``_Gone`` where the pack is none."""
    try:
        held = store.s3.get_object(Bucket=store.bucket, Key=pack, Range=f"bytes={offset}-{offset + length - 1}")
    except Exception as error:  # noqa: BLE001
        if error_code(error) not in ("404", "NoSuchKey", "NotFound"):
            raise
        _INDEXES.pop((store.bucket, pack.removesuffix(".pack") + ".json"), None)
        raise _Gone(pack) from None
    return held["Body"].read()


def _words(error: dict[str, Any], name: str) -> tuple[str, str]:
    """A making's failure as a read refusing its document says it: ``error`` and ``hint``."""
    reason, said = error.get("reason"), error.get("json") if isinstance(error.get("json"), dict) else {}
    if reason == "unreadable" and isinstance(said.get("error"), str):
        return said["error"], str(said.get("hint") or "fix the file, or build its model again")
    if reason == "timeout":
        return (f"{name} takes longer to read than the hosted service gives a document ({SECONDS['read']} seconds)",
                _ELSEWHERE)
    if reason == "lost":
        return f"{name} could not be read here: its reader ran out of memory or of time", _ELSEWHERE
    if reason == "too_large":
        return str(error.get("message") or f"what a page draws of {name} is more than the hosted service keeps"), \
            _ELSEWHERE
    return f"{name} could not be read here: {error.get('message') or 'its reader failed'}", "open it again in a moment"


def state(tasks: Any, account: str, sha: str, name: str, what: str, sure: bool = False) -> tuple[str, Any]:
    """How ``what`` of the bytes ``sha`` read under ``name`` stands: ``("done", its index)`` (of an export or a
    picture, its key), ``("making", its task)``, ``("failed", (error, hint))`` or ``("none", None)``, where nothing
    makes it and another making may be started. ``sure``: an index this instance read before is looked for again,
    since a sweep may have taken it (what starts a making asks so; a read finds out as it reads the pack, ``_Gone``)."""
    key = folder(account, sha, name, what) + what
    if sure and not _one(what) and _there(tasks.store, key + ".json") is None:
        _INDEXES.pop((tasks.store.bucket, key + ".json"), None)

    def held() -> Any:
        return (key if _there(tasks.store, key) is not None else None) if _one(what) \
            else _index(tasks.store, key + ".json")

    found = held()
    if found is not None:
        return "done", found
    row = tasks.table.get(account=account, sk=_row(what, sha, name))
    task = tasks.get(account, row["task"]) if row is not None else None  # settled, where its function answered
    if task is None:
        return "none", None
    if task["state"] == "done":
        found = held()
        return ("done", found) if found is not None else ("none", None)
    if task["state"] in ("queued", "running"):
        return "making", task
    error = json.loads(task["error"]) if task.get("error") else {}
    if task["state"] == "canceled" or (error.get("reason") in _LOST
                                       and tasks.clock() - float(task.get("ended") or 0) >= RETRY_SECONDS):
        return "none", None
    return "failed", _words(error, PurePosixPath(name).name)


def _said(what: str, name: str) -> str:
    """``what`` of the file ``name``, as a refusal names it."""
    name = PurePosixPath(name).name
    if what == PICTURE:
        return f"the picture of {name}"
    return f"{name} written as {what.partition('-')[2]}" if what.startswith("export-") else \
        f"what a page {'asks' if what == 'elements' else 'draws'} of {name}"


def begin(tasks: Any, record: dict[str, Any], what: str, fresh: bool = False) -> dict[str, Any] | None:
    """The making of ``what`` of the document's own file started, a task of the ``read`` function's, where no other
    makes it: its task, or None where another began it meanwhile. ``fresh``: only where nothing ever tried it (no
    row of it is there), None otherwise. Refused (413, ``too_large``) where what was made of the account's documents
    is past its budget (the module's **How much is kept**)."""
    account, own = record["account"], record["files"][0]
    sk = _row(what, own["version"], own["name"])
    held = tasks.table.get(account=account, sk=sk)
    if held is not None and fresh:
        return None
    try:
        tasks.store.making(account, 0, _said(what, own["name"]))
    except OverMade as over:
        raise ApiError(413, str(over), _ELSEWHERE, code="too_large") from None
    ident, now = tasks.new_id(), tasks.clock()
    row = {"account": account, "sk": sk, "task": ident, "document": record["id"], "expires": int(now) + TASK_SECONDS}
    if not (tasks.table.put(row, "attribute_not_exists(#sk)", {"#sk": "sk"}) if held is None else
            tasks.table.put(row, "#task = :was", {"#task": "task"}, {":was": held["task"]})):
        return None
    arguments = {"what": what.partition("-")[0], "version": own["version"], "maker": _by(what, own["name"])}
    if what.startswith("export-"):
        arguments.update(format=what.partition("-")[2], document=record["id"])
    request = {"kind": PIECES, "what": what, "document": record["id"], "account": account, "name": own["name"],
               "version": record["version"], "size": int(own.get("size") or 0), "arguments": arguments}
    try:
        return tasks.start(account, PIECES, request, "cad:read", [(own["name"], own["version"])], counted=False,
                           ident=ident)
    except BaseException:
        tasks.table.delete({"account": account, "sk": sk}, "#task = :task", {"#task": "task"}, {":task": ident})
        raise


def _drawn(record: dict[str, Any]) -> tuple[str, ...]:
    """What is made of the document for its page: nothing of one no page draws from pieces, or too large to read."""
    own = record["files"][0]
    made = _pieces(own["name"])
    if int(own.get("size") or 0) > MAX_SOURCE:
        return ()
    return tuple(what for what in WHATS if any(piece in made for piece in _LEAVES[what]))


def _made_of(record: dict[str, Any]) -> tuple[str, ...]:
    """What is made of the document at its commit: what its page draws, then its picture, which is the first to
    wait where the account's makings at once are taken."""
    own = record["files"][0]
    kind = file_kind(own["name"])
    if kind is None or document_types.of(kind).pictured() != document_types.BACKEND \
            or int(own.get("size") or 0) > MAX_SOURCE:
        return _drawn(record)
    return (*_drawn(record), PICTURE)


def ensure(tasks: Any, record: dict[str, Any], started: list[str] | None = None) -> list[str]:
    """What a page draws and asks of the document's version, and its picture, each started where nothing makes it
    and it is not made: the tasks started (added to ``started`` as each is, so a caller knows them where a later
    one is refused)."""
    own, started = record["files"][0], [] if started is None else started
    for what in _made_of(record):
        if state(tasks, record["account"], own["version"], own["name"], what, sure=True)[0] == "none":
            task = begin(tasks, record, what)
            if task is not None:
                started.append(task["id"])
    return started


# --- what a document's row of the home says of it ------------------------------------------------------------------


def said(record: dict[str, Any]) -> dict[str, Any]:
    """What a document's row of the home says of its file as it is now (a computer's row's keys): ``picture``, a
    token that changes with its picture (what the picture's address carries), null where none is kept of this
    version; ``parts``, how many part occurrences it holds, null where that is not known."""
    sha = record["files"][0]["version"]
    drawn, parts = record.get("pictured") or {}, record.get("parts") or {}
    there = drawn.get("version") == sha and drawn.get("by") == pictured()
    return {"picture": str(round(float(drawn.get("at") or 0) * 1000)) if there else None,
            "parts": parts.get("count") if parts.get("version") == sha else None}


def _count(tasks: Any, account: str, sha: str, name: str) -> tuple[bool, int | None]:
    """Whether what a page draws of those bytes is made, and the count of part occurrences its structure says (a
    computer's viewer's: its type's ``count``); no count of a structure longer than ``STRUCTURE_BYTES``."""
    found, index = state(tasks, account, sha, name, "draw")
    if found != "done":
        return False, None
    where = next((at for piece, at in index["pieces"].items() if piece.startswith("structure/")), None)
    if where is None or where[1] > STRUCTURE_BYTES:
        return True, None
    try:
        return True, document_types.of(file_kind(name)).count(
            _ranged(tasks.store, folder(account, sha, name) + "draw.pack", *where))
    except _Gone:
        return False, None


def noted(tasks: Any, record: dict[str, Any], drawn: bool | None = None) -> dict[str, Any]:
    """The document's record brought up to what is kept of its file as it is now, for its row of the home (``said``):
    that there is a picture of it (``pictured``: the bytes it is of, who drew it, when it was noted) and its count of
    part occurrences (``parts``, from the structure a page draws it from), each written where the record does not
    say it of these bytes and the bucket holds what does. One change of the document, numbered in the account's
    feed as moving the places that list it, so a home's page hears and reads its rows again; written only while the
    document's own file is still those bytes. ``drawn``: whether its picture is kept, where the caller knows. The
    record as it is then."""
    account, own = record["account"], record["files"][0]
    sha, name = own["version"], own["name"]
    values: dict[str, Any] = {}
    if PICTURE in _made_of(record) and said(record)["picture"] is None and drawn is not False:
        if drawn or _there(tasks.store, folder(account, sha, name, PICTURE) + PICTURE) is not None:
            values["pictured"] = {"version": sha, "by": pictured(), "at": tasks.clock()}
    if "structure" in _pieces(name) and (record.get("parts") or {}).get("version") != sha:
        made, count = _count(tasks, account, sha, name)
        if made:
            values["parts"] = {"version": sha, "count": count}
    if not values:
        return record
    places = ["recents", "starred"] if record.get("starred") else ["recents"]
    return tasks.store.change(account, record["id"], values, places, own=sha) or record


def shown(tasks: Any, record: dict[str, Any], owner: bool) -> dict[str, Any]:
    """A page shows the document as it is now (its owner's page opened it, or a read found what it draws: a
    computer's viewer's ``_shown``): its picture started where nothing makes it and none is kept -- by a visitor's
    read only where nothing ever tried, as the pieces are -- and its record brought up to what is kept (``noted``).
    A picture is a nicety: whatever fails here is logged and no more. The record as it is then."""
    try:
        account, own = record["account"], record["files"][0]
        told = said(record)
        pictures_it = PICTURE in _made_of(record)
        counted = "structure" not in _pieces(own["name"]) \
            or (record.get("parts") or {}).get("version") == own["version"]
        if counted and (told["picture"] is not None or not pictures_it):
            return record
        drawn = None
        if pictures_it and told["picture"] is None:
            found = state(tasks, account, own["version"], own["name"], PICTURE)[0]
            drawn = found == "done"
            if found == "none":
                try:
                    begin(tasks, record, PICTURE, fresh=not owner)
                except ApiError as refused:  # the account's makings at once, its hour's seconds, its budget
                    print(f"no picture started of {record['id']}: {refused.error}", file=sys.stderr, flush=True)
        return noted(tasks, record, drawn)
    except Exception:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        return record


def _told(tasks: Any, account: str, ident: Any) -> None:
    """The document a making was started for, noted (``noted``) now that what it left is kept. Another document of
    the same bytes is noted when its page shows it (``shown``)."""
    try:
        record = tasks.store.document(str(ident))
        if record is not None and record.get("account") == account:
            noted(tasks, record)
    except Exception:  # noqa: BLE001 -- the making is done and kept: its row is brought up when a page shows it
        traceback.print_exc(file=sys.stderr)


def picture(app: Any, request: Any, response: Any, ident: str) -> None:
    """``GET /api/documents/<id>/thumbnail``: a computer's answer (``http_app._thumbnail``), the picture kept of the
    document's file as it is now, to whoever reads the document (its owner; anyone, where it is shared); 404 where
    its record says none of this version, or the bucket holds none. A read starts nothing."""
    record, _owner = app._readable(request, ident)
    own = record["files"][0]
    png = None
    if said(record)["picture"] is not None:
        try:
            key = folder(record["account"], own["version"], own["name"], PICTURE) + PICTURE
            held = app.store.s3.get_object(Bucket=app.store.bucket, Key=key)
            png = held["Body"].read() if int(held.get("ContentLength") or 0) <= PICTURE_BYTES else None
        except Exception as error:  # noqa: BLE001 -- only S3's word for an object that is not there is taken
            if error_code(error) not in ("404", "NoSuchKey", "NotFound"):
                raise
    if png is None:
        raise ApiError(404, f"no picture of {ident}", "a document's picture is drawn when it is committed, or when "
                       "a page shows it")
    response.send_bytes(200, png, "image/png", RAW_FILE_HEADERS)


def committed(tasks: Any, record: dict[str, Any]) -> None:
    """A commit's making (the module): the pieces of the document's new version started, and what its last commit
    started for another version asked to stop. Whatever fails here is logged and no more: the commit stands, and the
    page of its owner starts what this did not."""
    try:
        account, own = record["account"], record["files"][0]
        key = {"account": account, "sk": f"drawn:{record['id']}"}
        last = tasks.table.get(**key)
        if last is not None and last.get("sha") != own["version"]:
            for ident in last.get("tasks") or []:
                tasks.cancel(account, ident)
        started: list[str] = []
        try:
            ensure(tasks, record, started)
        except ApiError as refused:  # as many makings as the account has at once, or its hour's seconds spent
            print(f"{'not all' if started else 'nothing'} made at the commit of {record['id']}: {refused.error}",
                  file=sys.stderr, flush=True)
        if started or last is not None:
            tasks.table.put({**key, "sha": own["version"], "tasks": started,
                             "expires": int(tasks.clock()) + TASK_SECONDS})
        if len(started) < len(_made_of(record)):  # bytes something was made of already: its row says so at once
            noted(tasks, record)
    except Exception:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)


# --- what a task left -------------------------------------------------------------------------------------------


def settled(tasks: Any, account: str, ident: str, request: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
    """A making's result (``tasks.Tasks.settle``): what its function left under the task's prefix, checked as the
    account's own word (an index names pieces of its kind alone, each inside its pack; a pack no larger than one of
    its file is kept, and the account's budget of what is made not passed: the module's **How much is kept**) and
    kept where a read finds it, the index last; then counted on the account's item."""
    what, own = str(request["what"]), {"name": request["name"], "version": request["arguments"]["version"]}
    s3, bucket = tasks.store.s3, tasks.store.bucket
    base = folder(account, own["version"], own["name"], what) + what
    counted = [0]  # the bytes kept, less those of what they replaced

    def left(name: str, most: int) -> tuple[str, int, str]:
        key = temporary_key(account, ident, OUT + name)
        try:
            found = s3.head_object(Bucket=bucket, Key=key)
        except Exception as error:  # noqa: BLE001 -- only S3's word for an object that is not there is taken
            if error_code(error) not in ("404", "NoSuchKey", "NotFound"):
                raise
            raise _Unread(f"it wrote no {name}") from None
        size = int(found["ContentLength"])
        if size > most:
            raise _Refused({"reason": "too_large", "message": f"{_said(what, own['name'])} is {size} bytes: {most} "
                            "bytes at most are kept"})
        return key, size, str(found.get("ETag") or "")

    def room(size: int) -> None:
        try:
            tasks.store.making(account, size, _said(what, own["name"]))
        except OverMade as over:
            raise _Refused({"reason": "too_large", "message": str(over)}) from None

    def keep(source: str, etag: str, key: str, content_type: str, size: int) -> None:
        counted[0] += size - (_there(tasks.store, key) or 0)
        # The object as it was when its size was read, and no other: the task's form may write its key again for
        # as long as the form lasts, and what is kept is what was checked (412 else, and nothing is kept).
        try:
            s3.copy_object(Bucket=bucket, Key=key, CopySource={"Bucket": bucket, "Key": source},
                           CopySourceIfMatch=etag, ContentType=content_type, MetadataDirective="REPLACE")
        except Exception as error:  # noqa: BLE001 -- only S3's word for a source that changed is taken
            if error_code(error) not in ("PreconditionFailed", "412"):
                raise
            raise _Unread("what it wrote was written again after it answered") from None

    if what == PICTURE:
        source, size, etag = left("picture.png", PICTURE_BYTES)
        head = s3.get_object(Bucket=bucket, Key=source, Range="bytes=0-23")
        start = head["Body"].read()
        if str(head.get("ETag") or "") != etag:
            raise _Unread("what it wrote was written again after it answered")
        if start[:8] != b"\x89PNG\r\n\x1a\n" or start[12:16] != b"IHDR" \
                or struct.unpack(">II", start[16:24]) != tuple(pictures.SIZE):
            raise _Unread("its picture is no PNG of a card's size")
        room(size)
        keep(source, etag, base, "image/png", size)
        tasks.store.count_made(account, counted[0])
        _told(tasks, account, request.get("document"))
        return {"what": what, "bytes": size}
    if what.startswith("export-"):
        source, size, etag = left("export", MAX_DOCUMENT)
        room(size)
        keep(source, etag, base, exporting.TYPES[what.partition("-")[2]], size)
        tasks.store.count_made(account, counted[0])
        return {"what": what, "bytes": size}
    pack, size, etag = left(f"{what}.pack", max(PACK_LEAST, PACK_TIMES * int(request.get("size") or MAX_SOURCE)))
    index, _, _ = left(f"{what}.json", MAX_INDEX)
    room(size)
    try:
        listed = json.loads(s3.get_object(Bucket=bucket, Key=index)["Body"].read())["pieces"]
    except (ValueError, KeyError, TypeError):
        raise _Unread("its index is none") from None
    if type(listed) is not list or len(listed) > MAX_PIECES:
        raise _Unread("its index lists no pieces")
    pieces: dict[str, list[int]] = {}
    for each in listed:
        if not (type(each) is list and len(each) == 4 and each[0] in _LEAVES[what] and isinstance(each[1], str)
                and 0 < len(each[1]) <= derived.ID_LENGTH and type(each[2]) is int and type(each[3]) is int
                and _LENGTH.size <= each[2] and 0 <= each[3] < derived.LATER and each[2] + each[3] <= size):
            raise _Unread("its index names what is no piece of its pack")
        pieces[f"{each[0]}/{each[1]}"] = [each[2], each[3]]
    keep(pack, etag, base + ".pack", "application/octet-stream", size)
    listing = json.dumps({"made": MADE, "pieces": pieces}, separators=(",", ":")).encode("utf-8")
    counted[0] += len(listing) - (_there(tasks.store, base + ".json") or 0)
    s3.put_object(Bucket=bucket, Key=base + ".json", ContentType="application/json", Body=listing)
    # Counted, and the account queued for the sweep: what is kept is named by bytes a later commit may leave behind,
    # and the sweep takes it with those.
    tasks.store.count_made(account, counted[0])
    if what == "draw":
        _told(tasks, account, request.get("document"))  # its count of parts, for its row of the home
    return {"what": what, "pieces": len(pieces), "bytes": size}


# --- a read -------------------------------------------------------------------------------------------------------


class _Sized:
    """A piece an answer has no room for: its length, which is all ``derived.answered`` asks of it."""

    def __init__(self, length: int) -> None:
        self.length = length

    def __len__(self) -> int:
        return self.length


class _View:
    """One read's store and maker (the module): what ``derived.answered`` reads a document's pieces from, and what
    ``making.Asked`` asks whether one the store lacks is being made. Of the document's version now alone: a read of
    another finds none, and starts nothing."""

    def __init__(self, tasks: Any, record: dict[str, Any], owner: bool, fresh: bool, links: bool = True) -> None:
        self.tasks, self.record, self.owner, self.fresh = tasks, record, owner, fresh
        self.links = links  # whether a link reaches who asks: not the CAD app's page (``tunnel.py``)
        self.own = record["files"][0]
        self.base = folder(record["account"], self.own["version"], self.own["name"])
        self.states: dict[str, tuple[str, Any]] = {}
        self.read: dict[str, Any] = {}

    def state(self, what: str) -> tuple[str, Any]:
        if what not in self.states:
            self.states[what] = state(self.tasks, self.record["account"], self.own["version"], self.own["name"], what)
        return self.states[what]

    def where(self, kind: str, ident: str) -> tuple[str, int, int] | None:
        """Where piece ``ident`` of ``kind`` is: its pack, its offset there and its length; None for none."""
        derived.named(kind, ident)
        if not self.fresh:
            return None
        what = "elements" if kind == "elements" else "draw"
        found, index = self.state(what)
        entry = index["pieces"].get(f"{kind}/{ident}") if found == "done" else None
        return None if entry is None else (f"{self.base}{what}.pack", entry[0], entry[1])

    def fetch(self, kind: str, idents: list[str], most: int) -> None:
        """The pieces of ``idents`` one answer of ``most`` bytes carries, read from their pack: a range for each run
        of them, several at once. ``derived.answered``'s own rule says which: each in order while the answer has
        room, its first whatever its size."""
        wanted: list[tuple[str, str, int, int]] = []
        size = carried = 0
        for ident in idents:
            found = self.where(kind, ident)
            if found is None:
                size += _LENGTH.size
                continue
            if carried and size + _LENGTH.size + found[2] > most:
                self.read[ident] = _Sized(found[2])
                break
            wanted.append((ident, *found))
            size += _LENGTH.size + found[2]
            carried += 1
        runs: list[list[tuple[str, str, int, int]]] = []
        for each in sorted(wanted, key=lambda entry: (entry[1], entry[2])):
            last = runs[-1][-1] if runs else None
            if last is not None and last[1] == each[1] and each[2] - (last[2] + last[3]) <= _GAP \
                    and each[2] + each[3] - runs[-1][0][2] <= _RANGE:
                runs[-1].append(each)
            else:
                runs.append([each])

        def run(entries: list[tuple[str, str, int, int]]) -> None:
            first, end = entries[0][2], max(entry[2] + entry[3] for entry in entries)
            data = self._range(entries[0][1], first, end - first) if end > first else b""
            for ident, _pack, offset, length in entries:
                self.read[ident] = data[offset - first:offset - first + length]

        if len(runs) == 1:
            run(runs[0])
        elif runs:
            with ThreadPoolExecutor(max_workers=min(_READS, len(runs))) as pool:
                list(pool.map(run, runs))

    def _range(self, pack: str, offset: int, length: int) -> bytes:
        return _ranged(self.tasks.store, pack, offset, length)

    # What a read asks of a store (``backend.PieceStore``).

    def ready(self, kind: str, idents: list[str], most: int) -> Any:
        """The pieces one answer carries read from their pack (``fetch``); or, where its first is longer than a
        function's answer and a link reaches who asks, a link to the answer whole (``_composed``)."""
        first = self.where(kind, idents[0]) if idents else None
        if self.links and first is not None and _LENGTH.size * len(idents) + first[2] > ANSWER_BYTES:
            return wire.Link(_composed(self.tasks.store, *first, len(idents) - 1))
        self.fetch(kind, idents, most)
        return None

    def get(self, kind: str, ident: str, claimed: dict[str, str] | None = None) -> Any:
        found = self.where(kind, ident)
        if found is None:
            return None
        if ident not in self.read:
            self.read[ident] = self._range(*found) if found[2] else b""
        return self.read[ident]

    # What ``making.Asked`` and a read that waits ask of a maker (``backend.PieceMaker``).

    def clock(self) -> float:
        return self.tasks.clock()

    def wait(self, until: float) -> None:
        self.tasks.sleep(0.25)  # nothing tells a function that a task ended: it looks again in a moment

    def find(self, path: Path, version: str) -> Any:
        found, value = self.state("draw")
        if found == "none":
            return None
        made = making.Made(path, version)
        made.state = {"making": "making", "done": "done", "failed": "failed"}[found]
        if found == "done":
            made.keys = value["keys"]
        elif found == "failed":
            made.failure = value
        return made

    def make(self, path: Path, version: str) -> Any:
        found = self.find(path, version)
        if found is None:
            self.start("draw")
            found = self.find(path, version)
        if found is None:  # as many makings as the account has at once: "not yet", and the next read asks again
            found = making.Made(path, version)
            found.state = "making"
        return found

    def again(self, made: Any) -> bool:
        return False  # an index holds every piece of its version: one it lacks is none

    def table(self, path: Path, version: str, key: str) -> bool:
        found, value = self.state("elements")
        if found == "failed":
            raise making.Unmade(*value)
        if found == "none":
            self.start("elements")
        return found != "done"

    def start(self, asked: str) -> None:
        """What a page draws and asks of the document started, by a read that found ``asked`` (one of ``WHATS``) not
        made and not being made: its owner's starts whatever is not; a visitor's what nothing ever tried
        (``_visited``), and is refused where ``asked`` is not being made after that."""
        name, size = PurePosixPath(self.own["name"]).name, int(self.own.get("size") or 0)
        if not self.owner:
            if not self._visited(asked):
                raise ApiError(501, f"{name} is not drawn here yet: its owner's page draws it", _ELSEWHERE)
            return
        if size > MAX_SOURCE:
            raise ApiError(422, f"{name} is {size} bytes: the hosted service draws a document of {MAX_SOURCE} bytes "
                           "at most", _ELSEWHERE)
        try:
            ensure(self.tasks, self.record)
        except Busy:
            pass  # as many makings as the account has at once: the read answers "not yet", and the next asks again
        self.states.clear()

    def _visited(self, asked: str) -> bool:
        """A visitor's read (the module's **A visitor**): each of what the document's commit would have started is
        started where the tasks table has no row of it and it is not kept; whether ``asked`` is made or being made
        after that. What refuses a making (the owner's seconds of the hour spent, as many makings as the account has
        at once, its budget of what is made) starts none, and leaves no row."""
        account, own = self.record["account"], self.own
        for what in _made_of(self.record):
            if state(self.tasks, account, own["version"], own["name"], what, sure=True)[0] != "none":
                continue
            try:
                begin(self.tasks, self.record, what, fresh=True)  # nothing where a row of it is there
            except ApiError:
                break
        self.states.clear()
        return self.state(asked)[0] != "none"


class _Nothing:
    """The store of a read that names no document, or one no page draws from pieces: it holds none."""

    @staticmethod
    def ready(kind: str, idents: list[str], most: int) -> None:
        return None

    @staticmethod
    def get(kind: str, ident: str, claimed: dict[str, str] | None = None) -> None:
        derived.named(kind, ident)


def _composed(store: Store, pack: str, offset: int, length: int, after: int) -> str:
    """A link to one answer in the bucket: the piece at ``offset`` of ``pack`` in its frame, then ``LATER`` for each
    of the ``after`` names asked after it (the module's **An answer's size**)."""
    s3, bucket, key = store.s3, store.bucket, f"{COMPOSED}{uuid.uuid4().hex}"
    first, last, tail = offset - _LENGTH.size, offset + length - 1, _LATER * after
    frame = _ranged(store, pack, first, _LENGTH.size)
    if frame != _LENGTH.pack(length):
        raise RuntimeError("a pack's piece is not in its frame")
    if _LENGTH.size + length < _PART:
        body = _ranged(store, pack, first, _LENGTH.size + length)
        s3.put_object(Bucket=bucket, Key=key, Body=body + tail, ContentType="application/octet-stream")
    else:
        upload = s3.create_multipart_upload(Bucket=bucket, Key=key, ContentType="application/octet-stream")["UploadId"]
        try:
            copied = s3.upload_part_copy(Bucket=bucket, Key=key, UploadId=upload, PartNumber=1,
                                         CopySource={"Bucket": bucket, "Key": pack},
                                         CopySourceRange=f"bytes={first}-{last}")
            parts = [{"PartNumber": 1, "ETag": copied["CopyPartResult"]["ETag"]}]
            if tail:
                sent = s3.upload_part(Bucket=bucket, Key=key, UploadId=upload, PartNumber=2, Body=tail)
                parts.append({"PartNumber": 2, "ETag": sent["ETag"]})
            s3.complete_multipart_upload(Bucket=bucket, Key=key, UploadId=upload, MultipartUpload={"Parts": parts})
        except BaseException:
            s3.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload)
            raise
    return s3.generate_presigned_url("get_object", Params={
        "Bucket": bucket, "Key": key, "ResponseContentType": "application/octet-stream",
        "ResponseCacheControl": "no-store"}, ExpiresIn=LINK_SECONDS)


def _tasks(app: Any, what: str) -> Any:
    if app.tasks is None:
        raise ApiError(501, f"{what} is not offered by this deployment: it has no CAD functions",
                       "nothing to ask again: the deployment makes no pieces of a document")
    return app.tasks


class _Inline:
    """Bytes of the bucket answered themselves, to the CAD app's page, which reaches no link (``tunnel.py``: its
    ``at`` writes them, a range at a time where the page asks so)."""

    def __init__(self, at: Any, key: str, content_type: str, version: str) -> None:
        self.at, self.key, self.content_type, self.version = at, key, content_type, version

    def send(self, response: Any, headers: Any = ()) -> None:
        self.at(response, self.key, self.content_type, self.version)


class Pieces:
    """What pages draw of this service's documents, and a document written as another format: what the API's
    handlers of both are answered from here (``cad._service.backend``'s ``Pieces``), over ``app``. A document's
    ``handle`` is its record."""

    def __init__(self, app: Any) -> None:
        self.app = app

    @property
    def answer_bytes(self) -> int:
        return ANSWER_BYTES  # a function's answer, shorter than a computer's

    def kept(self) -> Any:
        return _Nothing()  # this service keeps a document's pieces, and none beside them

    def view(self, held: Held, version: str) -> tuple[Any, Any]:
        record = held.handle
        own = record["files"][0]
        view = _View(_tasks(self.app, "/api/derived"), record, held.owner, version == own["version"],
                     self.app.inline is None)
        return view, making.Asked(view, Path(own["name"]), version, own["version"])

    def shown(self, held: Held, structure: bytes | None) -> None:
        shown(self.app.tasks, held.handle, held.owner)  # its picture, and what its row of the home says

    def export(self, held: Held, format: str, version: str, saved: str) -> Any:  # noqa: A002 - the route's word
        """The bytes by a link to them: a document's own file where the format is its own, else the file the
        ``read`` function wrote of it, kept from its first asking. Its owner's asking starts it, and waits for it
        ``EXPORT_WAIT`` seconds; one not written by then is a 503 to ask again (``Retry-After``). A visitor reads
        what is kept, and starts nothing (403). The link names the file to save it as (``exporting.disposition``: a
        name's quotes, controls and letters past ASCII never reach the header as they are)."""
        app, record, name = self.app, held.handle, held.name
        account, own = record["account"], record["files"][0]
        if document_types.of(held.kind).own(format):
            key = blob_key(account, own["version"])
        else:
            tasks = _tasks(app, "a document's export")
            what = f"export-{format}"
            found, value = state(tasks, account, own["version"], own["name"], what)
            if found == "none":
                if not held.owner:
                    raise ApiError(403, f"{name} is not written as {format} here yet: its owner's page has it written",
                                   "download the file as it is, or ask its owner")
                if int(own.get("size") or 0) > MAX_SOURCE:
                    raise ApiError(422, f"{name} is {own['size']} bytes: the hosted service writes a document of "
                                   f"{MAX_SOURCE} bytes at most as another", _ELSEWHERE)
                found, value = "making", begin(tasks, record, what)
                if value is None:  # another asking began it meanwhile
                    found, value = state(tasks, account, own["version"], own["name"], what)
            if found == "making":
                tasks.wait(account, value["id"], EXPORT_WAIT)
                found, value = state(tasks, account, own["version"], own["name"], what)
            if found == "failed":
                raise ApiError(422, value[0], value[1])
            if found != "done":
                raise ApiError(503, f"{name} is still being written as {format}", "ask again in a moment",
                               [("retry-after", "2")])
            key = value
        if app.inline_at is not None:
            return _Inline(app.inline_at, key, exporting.TYPES[format], own["version"])
        link = app.store.s3.generate_presigned_url("get_object", Params={
            "Bucket": app.store.bucket, "Key": key, "ResponseContentType": exporting.TYPES[format],
            "ResponseContentDisposition": exporting.disposition(saved)}, ExpiresIn=LINK_SECONDS)
        return wire.Link(link, own["version"])


def _held(app: Any, request: Any, ident: str) -> Held:
    """Document ``ident`` as whoever asks may read it (``app._readable``: its refusals), its record its handle."""
    record, owner = app._readable(request, ident)
    own = record["files"][0]
    return Held(ident, file_kind(own["name"]), PurePosixPath(own["name"]).name, own["version"], owner, record)


def read(app: Any, request: Any, response: Any) -> None:
    """``GET /api/derived?kind=<kind>&id=<name>&id=...&doc=<id>&version=<version>``: the API's handler of it
    (``service.read_pieces``), over the pieces this service keeps of the document (the module)."""
    service.read_pieces(Pieces(app), request, response, find=lambda ident: _held(app, request, ident),
                        admit=lambda: app._asker(request))


def export(app: Any, request: Any, response: Any, ident: str) -> None:
    """``GET /api/documents/<id>/export?format=<format>&version=<version>``: the API's handler of it
    (``service.export``), over this service's pieces (``Pieces.export``)."""
    service.export(Pieces(app), request, response, ident, find=lambda ident: _held(app, request, ident))
