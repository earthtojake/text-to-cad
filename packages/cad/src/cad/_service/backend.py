"""What a service of the API answers from: the functions its backend implements.

The API's handlers are written once (``app``). What differs between a computer's viewer service and the hosted one
is what each handler reads and does, and that is a backend's: a computer's is its files and the readers this install
runs, the hosted service's an account's documents in its store and the CAD functions it asks. Each part of a backend
is a Protocol here -- the functions a handler calls, with what each takes and answers -- and a backend is whatever
implements them; no handler asks which backend it is over.

A backend (``Backend``) is its core parts, which every one has -- who asks (``Who``), who the service is
(``Server``), its documents (``Documents``, each found as a ``Held`` and listed as a ``Listed``), the pieces a page
draws one from, its picture and the document written as another format (``Pieces``, with the store and the maker one
read of them is answered by, ``PieceStore`` and ``PieceMaker``), the home (``Home``), the settings (``Settings``),
the events and the pages -- and its features, each a member that is None where a backend has none of it: a
computer's own actions (``Computer``), its apps (``OpenIn``), projects (``Projects``), a model built at other values
of its parameters (``Previews``), cad's update (``Update``), usage counted (``Usage``),
an account's documents (``Account``), CAD work as tasks (``Tasks``) and a person's feedback sent on (``Feedback``). A route of a feature a backend lacks is
refused in one place (``app.absent``). The bytes a backend answers are a ``Bytes``: ``wire.Stream``, ``wire.Blob``
and ``wire.Link``, or a backend's own.

Where a route's handler is written once, the Protocol says the functions it calls. Where a family is one
backend's alone so far, or its handler is not shared yet, its part answers its own routes: each such function takes
the request and the response (and the id its address names) and writes the one answer, as a handler does.

The standard library alone: a backend imports this, and it imports nothing of one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Protocol

__all__ = ["Account", "Backend", "Bytes", "Computer", "Documents", "Events", "Held", "Home", "Listed", "OpenIn",
           "Pages", "PieceMaker", "PieceStore", "Pieces", "Previews", "Projects", "Server", "Settings", "Stale", "Tasks", "Update", "Usage",
           "Who"]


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


@dataclass(frozen=True)
class Listed:
    """What a backend lists of a document for its read (``wire.read_of``): its ``version`` (its files' together),
    its ``files`` (``{"name", "size", "version"}`` each, its own first), its type's ``facts`` where it has any, the
    ``parameters`` it records (None: none), and what this backend knows of it beside, as the read's own keys
    (``more``: a computer's ``local``; an account's ``source``, and what its owner alone reads)."""

    version: str
    files: list
    facts: dict | None = None
    parameters: list | None = None
    more: dict = field(default_factory=dict)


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

    def table(self, path: Path, version: str, kind: str, ident: str) -> bool: ...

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

    def picture(self, held: Held) -> bytes | None:
        """The picture kept of ``held``'s file as it is now, a PNG; None where none is kept yet. A read starts
        nothing: a picture is drawn once a page shows the document (``shown``)."""

    def export(self, held: Held, format: str, version: str, saved: str) -> Bytes:  # noqa: A002 - the route's word
        """``held`` at ``version`` written as ``format``, a format its kind is exported as: the bytes ``cad export``
        writes. ``saved``: the name they are saved as, for an answer that must say it itself (a link).
        ``exporting.Moved`` where the file is in another version now, ``exporting.Refused`` where it cannot be
        written so, and an ``ApiError`` for what this backend refuses of its own (one not written yet: ask
        again)."""


# --- the core: what every backend has ---------------------------------------------------------------------------


class Who(Protocol):
    """Who asks, and whether they may."""

    def guard(self, request, response) -> bool:
        """What a backend answers before any route of the API, or refuses the request with: True where it wrote
        the answer (a computer's check of the ``Host`` it is asked as; a deployment's sign-in and report
        addresses)."""

    def admit(self, request, scope: str | None = None) -> Any:
        """Who asks, where they may: the asker, the backend's own, which a handler hands back to it and never
        reads. An ``ApiError`` where no one the backend knows asks (401), where they may not (403: ``scope`` is
        what the request needs where its route says so, else what its method does) or ask too often (429). A
        computer's one person always may."""


class Server(Protocol):
    """Who the service is."""

    #: The system of the computer the service is on (``darwin``, ``win32`` or ``linux``); None where it is no
    #: computer of the asker's.
    platform: str | None

    def facts(self) -> dict:
        """``{"instance", "identityToken", "release", "update", "notices"}``: what ``GET /api/server`` and the
        ``engine`` event say of the service."""

    def handover(self) -> dict | None:
        """What a page of an earlier release, left open while the service became this one, reads to reload
        (``GET /api/v1/server``); None where no such page reads this service."""

    def failed(self, error: Exception) -> Any:
        """A request failed with ``error``, which no route answered: what the backend does of it (counts it, logs
        it), and the ``wire.ApiError`` a mistake of the service's own is answered with, in as many of the
        error's words as whoever asks may read."""


class Documents(Protocol):
    """The documents a backend holds."""

    def find(self, request, ident: str) -> Held:
        """Document ``ident`` as whoever sent ``request`` may read it; an ``ApiError`` where no one the backend
        knows asks (401) or they may not, and the backend's 404 for one that is none or not theirs to read."""

    def mine(self, asker: Any, ident: str, gone: bool = False) -> Held:
        """Document ``ident``, ``asker``'s own, to change: the backend's 404 for one that is none or not theirs.
        ``gone``: one the backend still lists though its file is gone is found all the same."""

    def listing(self, held: Held, request) -> Listed:
        """What ``held``'s read says of it now (``Listed``), to whoever sent ``request``; the backend's 404 once it
        is gone."""

    def open(self, held: Held, name: str) -> Bytes | None:
        """The bytes of the file ``held``'s read lists as ``name``; None where it lists none of that name now."""

    def delete(self, asker: Any, held: Held) -> None:
        """``held`` deleted, with what the backend keeps of it: a computer's file removed from its disk, an
        account's document gone with its link. An ``ApiError`` for one this backend will not delete."""


class Home(Protocol):
    """The home: the documents a backend lists, a place at a time, and what a person says of one there."""

    def read(self, asker: Any, request, place: str, words: str) -> dict:
        """The read of ``place`` (``GET /api/home``'s answer), ``words`` a search of its documents; the 404 of a
        place that names nothing now."""

    def star(self, asker: Any, held: Held, on: bool, request) -> dict:
        """``held`` starred or not; its row as it is now."""

    def opened(self, asker: Any, held: Held, request) -> dict:
        """A page opened ``held``: what follows from that here (counted, its picture asked for); its row now."""

    def picture(self, asker: Any, held: Held, png: bytes, version: str, request) -> dict:
        """A page's own picture of ``held``, drawn of its file at ``version``, kept while the file is that
        version; its row now."""


class Settings(Protocol):
    """The settings of whoever asks."""

    def read(self, asker: Any) -> dict:
        """The settings as ``GET /api/settings`` answers them: every section, null for one this backend has none
        of."""

    def change(self, asker: Any, change: Any) -> dict:
        """The settings after ``change`` (a ``wire.SettingsChange``, checked, and of sections this backend has)
        is kept."""


class Events(Protocol):
    """What changes, said to the pages that watch it."""

    def socket(self, asker, request, response) -> None:
        """``GET /api/events``, its handshake admitted and well formed (the API's handler): the connection upgraded
        to a WebSocket and served to its end, each message read and each batch said by the wire's shapes
        (``wire.socket_said``, ``wire.Names``, ``wire.batch``). ``wire.no_socket()`` where this answer has no
        connection of its own to hand over."""


class Pages(Protocol):
    """The addresses outside the API: the viewer's page, and whatever else a backend serves."""

    def answer(self, request, response) -> None:
        """Answer a request whose address is none of the API's."""


# --- features: None where a backend has none of it --------------------------------------------------------------


class Feature(Protocol):
    """What every feature is: there or not (the backend's member is None), and, where it is, what it says of
    itself to a page."""

    def offers(self) -> dict:
        """The feature's descriptor in ``GET /api/server``'s ``features``, for whoever asks now: ``{}`` for one
        that is there and says nothing more."""


class Computer(Feature, Protocol):
    """A computer's own: files by their paths, a file manager, a clipboard, a chooser, the page's link. It says
    which of these it has (``offers``): ``pick``, ``pickAny``, ``reveal``, ``link``."""

    def by_path(self, path: str) -> Held:
        """The document the file at ``path`` is, known by its id from now on (``GET /api/documents?path=``); an
        ``ApiError`` for a path that names no CAD file."""

    def reveal(self, request, response) -> None:
        """``POST /api/local/reveal``."""

    def pick(self, request, response) -> None:
        """``POST /api/local/pick``."""

    def clipboard(self, request, response) -> None:
        """``POST /api/local/clipboard``."""

    def link(self, request, response) -> None:
        """``GET /api/local/link``."""


class OpenIn(Feature, Protocol):
    """A document's files opened in the apps a computer has."""

    def apps(self, request, response) -> None:
        """``GET /api/local/open-in?id=<id>``."""

    def open(self, request, response) -> None:
        """``POST /api/local/open``."""


class Projects(Feature, Protocol):
    """Folders opened as projects."""

    def add(self, request, response) -> None:
        """``POST /api/projects``."""

    def remove(self, request, response, ident: str) -> None:
        """``DELETE /api/projects/<id>``."""


class Previews(Feature, Protocol):
    """A model built at other values of its parameters, for one page."""

    def preview(self, held: Held, values: dict, page: str) -> dict:
        """``held`` at ``values``, built for ``page`` alone: ``{"preview": <its read and what it was built
        at>}``, ``{"preview": null}`` for values that are the document's, or ``{"superseded": true}``; an
        ``ApiError`` with its ``code`` where it is refused (``wire.PARAMETER_STATUS``)."""


class Update(Feature, Protocol):
    """cad's update of itself."""

    def run(self, request, response) -> None:
        """``POST /api/local/update``."""


class Usage(Feature, Protocol):
    """Usage counted."""

    def activity(self, request, response) -> None:
        """``POST /api/local/activity``."""


class Feedback(Feature, Protocol):
    """A person's report sent on to the project's API (``feedback``). Named in ``GET /api/server``'s features only to
    whoever may send one (``sends``), so a page shows Send feedback only where pressing it can work."""

    #: The API's base a report is posted to (its ``/feedback``).
    address: str
    #: The longest a report with screenshots is waited on at the API, in seconds (``feedback.send``): its
    #: ``SCREENSHOTS_TIMEOUT_SECONDS``, or less where the service is held to less.
    seconds: float

    def sends(self, request) -> bool:
        """Whether whoever sent ``request`` may send a report (None: no one is known to ask)."""

    def context(self, request) -> dict:
        """What the service adds to a person's report (``GET`` and ``POST /api/feedback``; ``feedback.context``):
        where it comes from (``source``: ``viewer``, a viewer's page, or ``app``, the CAD app's) and, where the
        service knows them, the release it runs (``version``), the platform and the agent app."""


class Account(Feature, Protocol):
    """Documents an account keeps: sent, committed, shared. It says the addresses a page of its service reaches the
    account at (``offers``): its ``home``, its own page (``manage``), ``signin`` and ``signout``, the ``report``
    form, the address a person writes to (``contact``), the ``guide`` to connecting an agent and where one is
    installed (``install``)."""

    def uploads(self, request, response) -> None:
        """``POST /api/uploads``."""

    def commit(self, request, response) -> None:
        """``POST /api/documents``."""

    def share(self, request, response, ident: str) -> None:
        """``POST /api/documents/<id>/share``."""


class Tasks(Feature, Protocol):
    """CAD work as tasks."""

    def start(self, request, response) -> None:
        """``POST /api/tasks``."""

    def read(self, request, response, ident: str) -> None:
        """``GET /api/tasks/<id>``."""

    def cancel(self, request, response, ident: str) -> None:
        """``DELETE /api/tasks/<id>``."""


class Backend(Protocol):
    """What a service of the API is answered from (the module)."""

    who: Who
    server: Server
    documents: Documents
    pieces: Pieces
    home: Home
    settings: Settings
    events: Events
    pages: Pages
    computer: Computer | None
    open_in: OpenIn | None
    projects: Projects | None
    previews: Previews | None
    update: Update | None
    usage: Usage | None
    account: Account | None
    tasks: Tasks | None
    feedback: Feedback | None
