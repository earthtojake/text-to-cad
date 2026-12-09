"""The API's handlers, each written once and answered over a backend (``backend``).

A handler reads the request, refuses what the API refuses of it in the API's own words, asks the backend for what
only it knows -- the document, its pieces, its bytes -- and writes the one answer. A computer's viewer service and
the hosted service both answer by these, each over its own backend, so a route says the same thing wherever it is
asked.

So far: what a page draws of a document (``read_pieces``: ``GET /api/derived``) and a document written as another
format (``export``: ``GET /api/documents/<id>/export``). ``find`` is how a service finds the document a request
names, as a ``backend.Held`` for whoever asks, with its own refusal of one that is none or not theirs.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Callable

from . import wire
from .backend import Bytes, Held, Pieces, Stale
from .wire import ApiError

__all__ = ["DRAWN", "export", "read_pieces"]

# The kinds of document a page draws from pieces: of any other, a read finds what is held under no document's name.
DRAWN = ("xbf", "step", "dxf")
_PIECES = "application/octet-stream"
# How often a read is made again from a new view, where what it read from moved meanwhile.
_AGAIN = 2


def read_pieces(pieces: Pieces, request, response, *, find: Callable[[str], Held],
                admit: Callable[[], object] | None = None) -> None:
    """``GET /api/derived?kind=<kind>&id=<name>&id=...[&doc=<id>&version=<version>]``: each piece of that kind by
    those names, in one answer (``derived.answer``: per name four bytes of length, little-endian, then the bytes;
    ``derived.NONE`` for one not held, ``derived.LATER`` for one to ask for again), as a page's one client of them
    reads it (``@cad/core``'s ``createDerivedClient``), no longer than the request asks (``derived.ANSWER_HEADER``)
    nor than the service carries (``Pieces.answer_bytes``). A read that names its document (``doc``) and the version
    of its file the page holds (``version``: the one it is in now, by default) has what the store lacks of it made
    (``making``): each such piece ``LATER`` until it is made, a read that would carry none of them waiting up to
    ``making.WAIT_SECONDS`` for one first; a document that cannot be read is a 422. One that names none, or one no
    page draws from pieces (``DRAWN``), reads what is held under no document's name (``Pieces.kept``); ``admit`` is
    who may ask where no document's read says so."""
    from cad._viewer import derived

    idents = request.query.get_all("id")
    if len(idents) > derived.IDS:
        raise ValueError("a read of the artifacts the viewer needs to draw the document names up to "
                         f"{derived.IDS} of them")
    kind = request.query.get("kind")
    if kind not in derived.KINDS:
        raise ValueError(f"an artifact the viewer needs to draw the document is one of {', '.join(derived.KINDS)}: "
                         f"{kind!r} is none")
    most = min(pieces.answer_bytes, derived.answer_bytes(request.headers.get(derived.ANSWER_HEADER)))
    ident = request.query.get("doc")
    if ident is None:
        if admit is not None:
            admit()
        held = None
    else:
        held = find(ident)
    if held is None or held.kind not in DRAWN:
        found: Bytes = wire.Blob(derived.answer(pieces.kept(), kind, idents, most), _PIECES)
    else:
        found = _pieces_of(pieces, held, kind, idents, most, request.query.get("version") or held.version or "")
    found.send(response)


def _pieces_of(pieces: Pieces, held: Held, kind: str, idents: list[str], most: int, version: str) -> Bytes:
    """The answer of a read that names its document (``read_pieces``)."""
    from cad._viewer import derived, making

    until, again = None, 0
    while True:
        store, asked = pieces.view(held, version)
        maker = asked.maker
        if until is None:
            until = maker.clock() + making.WAIT_SECONDS
        try:
            whole = store.ready(kind, idents, most)
            if whole is not None:
                return whole
            body, carried, coming = derived.answered(store, kind, idents, most, asked)
        except making.Unmade as unmade:
            raise ApiError(422, unmade.error, unmade.hint) from None
        except Stale:
            again += 1
            if again > _AGAIN:  # written again each time meanwhile: not this read's to mend
                raise
            continue
        if carried or not coming or maker.clock() >= until:
            if carried and kind in ("structure", "drawing") and held.version is not None and version == held.version:
                pieces.shown(held, store.get(kind, idents[0]) if kind == "structure" else None)
            return wire.Blob(body, _PIECES)
        maker.wait(until)


def export(pieces: Pieces, request, response, ident: str, *, find: Callable[[str], Held]) -> None:
    """``GET /api/documents/<id>/export?format=<format>&version=<version>``: the document written as ``format``,
    the bytes ``cad export`` writes, a format its type is exported as (``exports``), of the ``version`` of its own
    file the page shows, named as a file to save (``content-disposition``). Asked with the header alone, as a change is, though it changes nothing a
    page reads: a page of another site cannot have a service write a model as a file. A format the kind is not
    exported as is a 400; a file in another version now a 409 (``code`` ``moved``, the ``version`` it is in); one
    that cannot be written so a 422."""
    from cad._documents import of
    from cad._viewer import exporting

    if not request.header(wire.POST_GUARD_HEADER):
        raise ApiError(403, f"missing {wire.POST_GUARD_HEADER} header (an export is asked by the viewer's page "
                       "alone)", f"send '{wire.POST_GUARD_HEADER}: 1'")
    held = find(ident)
    format = request.query.get("format") or ""  # noqa: A001 - the route's word
    version = request.query.get("version") or ""
    if format not in of(held.kind).exports():
        known = ", ".join(of(held.kind).exports()) or "nothing"
        raise ApiError(400, f"a {held.kind} is exported as {known}, not {format or 'nothing'}", "ask for one of those")
    if not version:
        raise ValueError("an export names the version of the file it is of: ?version=<version>")
    saved = f"{PurePosixPath(held.name).stem}{exporting.SUFFIXES[format]}"
    try:
        if held.version is not None and version != held.version:
            raise exporting.Moved(held.version)
        found = pieces.export(held, format, version, saved)
        found.send(response, (*wire.RAW_FILE_HEADERS, ("content-disposition", exporting.disposition(saved))))
    except exporting.Moved as moved:
        raise ApiError(409, f"{held.name} changed: it is no longer the version asked of",
                       "export it again from the version on screen", code="moved", version=moved.version) from None
    except exporting.Refused as refused:
        raise ApiError(422, refused.error, refused.hint) from None
