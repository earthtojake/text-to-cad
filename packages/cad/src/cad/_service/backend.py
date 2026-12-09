"""What a service of the API answers from: the functions its backend implements.

The API's handlers are written once (``app``). What differs between a computer's viewer service and the hosted one
is what each handler reads and does, and that is a backend's: a computer's is its files and the readers this install
runs, the hosted service's an account's documents in its store and the CAD functions it asks. Each part of a backend
is a Protocol here -- the functions a handler calls, with what each takes and answers -- and a backend is whatever
implements them; no handler asks which backend it is over.

So far: the pieces a page draws a document from, and a document written as another format (``Pieces``, with the
store and the maker one read of them is answered by, ``PieceStore`` and ``PieceMaker``); a document as a backend
holds it (``Held``) and the bytes a backend answers (``Bytes``: ``wire.Stream``, ``wire.Blob`` and ``wire.Link``, or a
backend's own).

The standard library alone: a backend imports this, and it imports nothing of one.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Protocol

__all__ = ["Bytes", "Held", "PieceMaker", "PieceStore", "Pieces", "Stale"]


@dataclass(frozen=True)
class Held:
    """A document as a backend holds it, found for whoever asks: its ``id``, its file's ``kind`` and ``name``, the
    ``version`` its file is in now (None where the file cannot be read now), whether the asker is its ``owner`` (a
    computer's one person always is), and the backend's own ``handle`` of it (a computer's: its file's path; an
    account's: its record), which no handler reads."""

    id: str
    kind: str
    name: str
    version: str | None
    owner: bool = True
    handle: Any = None


class Bytes(Protocol):
    """Bytes a backend answers, by whatever way reaches the asker: a file streamed, bytes it holds, a link to
    them."""

    def send(self, response: Any, headers: Iterable[tuple[str, Any]] = ()) -> None:
        """The answer written: ``headers`` go with the bytes where this answer carries them itself."""


class Stale(Exception):
    """What a store answered from was replaced while it was read: the read is made again, from a new view."""


class PieceStore(Protocol):
    """The pieces one read is answered from, by the names a page gives them (``cad._viewer.derived``)."""

    def ready(self, kind: str, idents: list[str], most: int) -> Bytes | None:
        """Made ready for one answer of ``most`` bytes that carries ``idents``' pieces of ``kind`` in order: what
        the store would fetch one at a time, fetched together. A ``Bytes`` where the service cannot carry the
        answer's first piece in an answer of its own: the answer whole, another way. ``Stale`` where what it reads
        from moved."""

    def get(self, kind: str, ident: str, claimed: dict[str, str] | None = None) -> bytes | None:
        """Piece ``ident`` of ``kind``; None for none. ``claimed``: what the mesh of each key a file's claims made
        of several geometries is kept by (``making.Made.claimed``)."""


class PieceMaker(Protocol):
    """What makes the pieces a store lacks of a document's version: the jobs ``making.Asked`` asks after (``find``,
    ``make``, ``again``, ``table``: ``making.Maker`` says each), and the time a read waits for one by."""

    def find(self, path: Path, version: str) -> Any: ...

    def make(self, path: Path, version: str) -> Any: ...

    def again(self, made: Any) -> bool: ...

    def table(self, path: Path, version: str, key: str) -> bool: ...

    def clock(self) -> float:
        """The time now, as ``wait`` counts it."""

    def wait(self, until: float) -> None:
        """Until something is made or a job ends, or the time ``until``, whichever is first; a maker that hears of
        neither waits a moment."""


class Pieces(Protocol):
    """What pages draw of documents, and a document written as another format."""

    #: The most bytes one answer of pieces carries here (``derived.ANSWER_BYTES`` at most).
    answer_bytes: int

    def kept(self) -> PieceStore:
        """The pieces held under no document's name: what a read that names none is answered from."""

    def view(self, held: Held, version: str) -> tuple[PieceStore, Any]:
        """One read of the pieces of ``held``, a document pages draw from pieces, the page holding its ``version``:
        the store it is answered from, and what it asks whether a piece the store lacks is being made (a
        ``making.Asked`` over this backend's ``PieceMaker``, which begins what nothing made yet). Asked for again at
        each turn of a read that waits, so a view may hold what it read."""

    def shown(self, held: Held, structure: bytes | None) -> None:
        """A page shows ``held`` at the version it is in: what follows from that here (its picture drawn, its
        parts counted from ``structure``, its structure's bytes where the read was of one)."""

    def export(self, held: Held, format: str, version: str, saved: str) -> Bytes:  # noqa: A002 - the route's word
        """``held`` at ``version`` written as ``format``, a format its kind is exported as: the bytes ``cad export``
        writes. ``saved``: the name they are saved as, for an answer that must say it itself (a link).
        ``exporting.Moved`` where the file is in another version now, ``exporting.Refused`` where it cannot be
        written so, and an ``ApiError`` for what this backend refuses of its own (one not written yet: ask
        again)."""
