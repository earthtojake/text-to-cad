"""``Type``: the one interface every document type implements, and the values its methods take and answer.

A type's methods are grouped by what they are of:

* its **source code**: what a document is regenerated from (``sourced``, ``source``);
* the **document**: the files it is (``files``), the files a remote would take of it (``closure``, ``assets``,
  ``asset``) and its parameters (``parameters``);
* its **render artifacts**: what a backend makes of it for a page -- the pieces a page draws it from (``artifacts``,
  ``make``, ``later``, ``kept``, ``pieces``), its picture for the home (``pictured``, ``picture``), its count of parts
  (``count``) and the files a page downloads of it (``exports``, ``own``, ``export``);
* its **operations**: what the command's verbs run of it (``operation``, ``runner``, ``parser``), the forms of a
  verb that are its own (``usage``), what to say of a verb it lacks (``lacks``) and which of a verb's options only a
  run on this computer takes (``local_options``);
* this computer's **apps** that open its file (``apps``).

Every method has the answer of a type that is one file nothing is made of, so a type says only what it does: a type
with no picture writes no ``picture``. A method takes the document's own file (``Source``) and what asks its reader
(``Ask``) as arguments, so a type holds nothing of the backend that calls it: a computer's viewer and a remote's
function call the same method, each with its own.

What a type does not say is which backend keeps documents of it: that is declared once, for every type, in the
registry (``cad.registry.KEPT``, ``keeps``), and no method's answer stands for it.

Not every method is called yet. The viewer service and the hosted service call ``files``, ``pictured``, ``picture``,
``count``, ``exports``, ``own`` and ``export``; sharing (``cad._share.sharing``), the commands and the tools'
catalogue call ``sourced``, ``source``, ``closure``, ``assets``, ``asset`` and ``local_options``; the commands'
verbs call ``operation``, ``runner``, ``parser``, ``usage`` and ``lacks``; Open in (``cad._viewer.open_in``) calls
``apps``; the rest are declared here with their defaults, and what does each one's work until it is called is said where it is declared.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import posixpath
import stat as stat_module
from abc import ABC
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from cad._state.folder import stamp

__all__ = ["BACKEND", "PAGE", "PICTURE_SIZE", "PIECE_BYTES", "Artifact", "Ask", "Listing", "Made", "Refused", "Source",
           "Type", "file_stamp", "inside", "own_file", "together"]

#: Who draws a type's picture for the home (``Type.pictured``): the backend, by the type's ``picture``; or its page,
#: whose own reader draws the document and sends the picture.
BACKEND = "backend"
PAGE = "page"
#: A picture's size in pixels: the home card's 3:2 (``@cad/ui``'s library), twice what a wide screen draws.
PICTURE_SIZE = (480, 320)

#: What asks a document's reader: ``(path, request, told)``, the reader's answer and the bytes after it (None where
#: no reader could be had), each progress frame given to ``told`` first. A computer's viewer asks the file's reader,
#: else a process that reads it once (``cad._viewer.making.ask``); a remote's function asks the latter alone.
Ask = Callable[[Path, dict[str, Any], Callable[[dict[str, Any]], None]], "tuple[dict[str, Any], bytes] | None"]


class Source(NamedTuple):
    """A document's own file, as a backend has it: on a disk, or placed in a scratch folder. ``version``: the
    file's version there, where the caller holds one."""

    path: Path
    version: str | None = None


class Listing(NamedTuple):
    """A document's files now: ``files``, ``(name, path, version)`` each, its own first; ``facts``, what its page needs
    beside them (a robot's); ``looked``, every path the listing depends on."""

    files: tuple[tuple[str, str, str], ...]
    facts: dict[str, Any]
    looked: tuple[str, ...]

    @property
    def version(self) -> str:
        return together(self.files)


#: The most bytes one piece made for a page may be.
PIECE_BYTES = 256 * 2**20


class Artifact(NamedTuple):
    """One kind of piece a backend makes of a type for a page (``structure``, ``mesh``, ``elements``, ``drawing``),
    the most bytes one may be, and the integration its making needs on the install that makes it (None: our own
    code alone), as an operation names its own (``registry.Operation.integration``)."""

    kind: str
    most: int
    integration: str | None = None
    #: The piece a page reads first of a version: a read that carries it says a page shows the document at that
    #: version (``backend.Pieces.shown``).
    shows: bool = False
    #: The piece its type counts the document's parts from (``Type.count``), handed on with that word.
    counted: bool = False
    #: Made when a page first asks for one, the names asked meanwhile together, and not with the rest by the
    #: document's job (``Type.make_asked``): a part's whole element table, read at a page's first pick in the part.
    #: A backend that makes a version's pieces ahead makes every one of the kind as a making of its own, named by
    #: the kind (``Type.make``'s ``what``).
    asked: bool = False


class Made(NamedTuple):
    """What a job that made a version's pieces says of it: the parts the version holds (``keys``; None for a type
    with no parts), what the mesh of each key a file's claims made of several geometries is kept by (``claimed``),
    and whether the file was in another version by then (``stale``: nothing was made)."""

    keys: frozenset[str] | None
    claimed: dict[str, str]
    stale: bool = False


class Refused(Exception):
    """What a type's reader will not make of a file: ``error`` in its words, and ``hint``; ``code`` where a page
    tells the refusal by one (``gsl_unavailable``); ``again``, the seconds after which it may be asked again where
    the refusal is not the file's (None: it stands until the file changes); ``integration``, the one that could
    not run on this install where that is why (``Type.unavailable``)."""

    def __init__(self, error: str, hint: str, code: str | None = None, again: float | None = None,
                 integration: str | None = None) -> None:
        super().__init__(error)
        self.error, self.hint, self.code, self.again, self.integration = error, hint, code, again, integration


def file_stamp(path: str) -> str | None:
    """A regular file's version (``state.stamp``), None for anything else or nothing."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return stamp(found) if stat_module.S_ISREG(found.st_mode) else None


def together(files) -> str:
    """The version of files together, ``(name, path, version)`` each: a digest of their names and versions."""
    lines = sorted(f"{name}\0{version}" for name, _path, version in files)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def inside(path: str, folder: str) -> bool:
    """Whether ``path`` is ``folder`` or below it (both real paths); not on another drive."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive, or one absolute and one not
        return False


def own_file(path: str, beside: Callable[[], Any] | None = None) -> Listing:
    """The listing of a document that is its own file at ``path`` and the files beside it it is drawn from
    (``beside``: what finds them, asked once its own file is found), each by its path from the document's folder,
    ``/`` between folders: every one looked at, those that are there listed, the document's own first.
    ``FileNotFoundError`` once its own file is gone."""
    own = file_stamp(path)
    if own is None:
        raise FileNotFoundError(f"No file at {path}")
    files = {os.path.basename(path): (path, own)}
    looked = [path]
    folder = os.path.dirname(path)
    for each in beside() if beside is not None else ():
        looked.append(each)
        version = file_stamp(each)
        if version is not None:
            files.setdefault(os.path.relpath(each, folder).replace(os.sep, "/"), (each, version))
    first, *rest = ((name, where, version) for name, (where, version) in files.items())
    return Listing((first, *sorted(rest)), {}, tuple(dict.fromkeys(looked)))


class Type(ABC):
    """One document type's implementation (the module docstring), of the type its registry entry names
    (``entry``: ``cad.registry.DOCUMENT_TYPES``). A family of types that behave alike is one class."""

    def __init__(self, entry: Any) -> None:
        self.entry = entry

    def __repr__(self) -> str:
        return f"<{type(self).__name__} of {self.entry.id}>"

    # --- source code: what the document is regenerated from --------------------------------------------------

    def sourced(self) -> bool:
        """Whether a document of the type names what made it, so that it has a source: a model's ``.xbf``, which
        holds its build record, and no other."""
        return False

    def source(self, closure: Any, **roots: Any) -> tuple[Any, Any | None]:
        """The source of the document whose files are ``closure`` (``closure``'s answer): what it is made from by
        code, as a remote takes it, and those files again at their paths under the source's root
        (``cad._share.sharing.Sources`` each; ``roots`` as ``closure`` takes them). The files as they are and None for
        a type with no source (``sourced``)."""
        return closure, None

    # --- the document: the files it is, and what a read says of it -------------------------------------------

    def files(self, path: str) -> Listing:
        """The files a page reads of the document at ``path``: its own, and whatever it is drawn from beside it;
        ``FileNotFoundError`` once its own file is gone."""
        return own_file(path)

    def closure(self, path: str, **roots: Any) -> Any:
        """The files a remote would take of the document at ``path`` (``cad._share.sharing.Sources``): the file, and
        every file its viewing reads, each an asset of the type (``asset``) at its path under the files' root
        (``roots``: ``home``, ``projects``, what bounds that root). The file alone unless a type says more. It says
        what a share of the document would hold, of every type: whether a backend keeps the type is the registry's
        to say (``cad.registry.keeps``), never read from this answer."""
        from cad._share import sharing

        return sharing.own_sources(path, self.entry.id)

    def assets(self) -> frozenset[str]:
        """What a share of a document of the type holds among its files, and nothing else: the file itself and the
        assets its own viewing reads, each by its suffix, or by its whole name where it has none. Never code. Its
        own file's suffixes unless a type says more."""
        return frozenset(self.entry.extensions)

    def asset(self, name: str) -> bool:
        """Whether a share of a document of the type holds the file at ``name`` (its path in the share, ``/``
        separated) among its files: its suffix, or its whole name, is one of ``assets``, in any case, and no segment
        of its path is hidden (begins with a ``.``: an agent's, an editor's or a shell's settings, a ``.envrc``) or
        names a stream (a ``:``). Nothing else is, code above all. It judges names, never contents: a file of a
        listed suffix goes whatever its bytes are, and is written as that kind's file, which nothing runs."""
        parts = name.replace("\\", "/").split("/")
        if any(not part or part.startswith(".") or ":" in part for part in parts):
            return False
        last = parts[-1].lower()
        allowed = self.assets()
        return last in allowed or posixpath.splitext(last)[1] in allowed

    def parameters(self, source: Source, live: dict[str, Any] | None) -> list[dict[str, Any]] | None:
        """The parameters a page shows of the document, as rows; None for a type with none. Not called yet: the
        services read a model's themselves."""
        return None

    # --- render artifacts: what a backend makes of it for a page ---------------------------------------------

    def artifacts(self) -> tuple[Artifact, ...]:
        """The kinds of piece a backend makes of the type for a page; none for a type whose page reads its files
        alone. The kinds a page may ask for are every type's (``cad._viewer.derived.KINDS``), and a read that
        names a document of a type with none is answered what is held under no document's name."""
        return ()

    def pieces_made(self) -> tuple[str, ...]:
        """The kinds of ``artifacts`` alone."""
        return tuple(each.kind for each in self.artifacts())

    def unavailable(self, kind: str, error: str, code: str, again: float) -> Refused:
        """The refusal of a piece of ``kind`` whose integration cannot run on this install (its artifact's
        ``integration``): ``error`` in the integration's own words, a hint that says it is no fault of the file's
        and names the integration and the extra that installs it (``registry.INTEGRATIONS``), ``code`` for a page
        to tell it by, and ``again``, the seconds before the integration is looked for once more."""
        from cad.registry import INTEGRATIONS

        needed = next(each.integration for each in self.artifacts() if each.kind == kind)
        if needed is None:
            raise ValueError(f"{self.entry.noun}'s {kind} needs no integration")
        extra = INTEGRATIONS[needed].extra
        return Refused(error, f"this is not the file's fault: its {kind} is made by cad's {needed} integration"
                              f"{f' (cad[{extra}])' if extra else ''}, which cannot run on this install, as the "
                              "error says", code, again, needed)

    def whole(self) -> bool:
        """Whether its pieces are made of every file the document is, so that the version a page names them by is
        the document's (its files' together, ``Listing.version``: a GSL model's field moves with each file the
        model reads), not its own file's alone."""
        return False

    def make(self, source: Source, what: str, ask: Ask, told: Callable[[dict[str, Any]], None]) -> Made:
        """The pieces ``what`` names made of the document's version (``source.version``) and kept, by one job asked
        of its reader (``ask``; each frame it says meanwhile given to ``told``): ``draw``, what a page draws of it
        (every artifact that is not ``asked``); or the kind of an ``asked`` artifact, every one of that kind. What
        the job says of the version; ``Refused`` where the reader could not read it. ``cad._viewer.making``'s
        ``Maker`` runs it, one a version and so many at once."""
        raise NotImplementedError(f"nothing is made of a {self.entry.id} for a page")

    def make_asked(self, source: Source, kind: str, idents: list[str], ask: Ask,
                   told: Callable[[dict[str, Any]], None]) -> None:
        """The pieces of ``kind``, an ``asked`` artifact, that ``idents`` name, made of the document's version and
        kept, asked of its reader together; ``Refused`` where the reader could not read it. ``Maker`` runs it for
        the names asked of a version while nothing else of the kind is being made of it."""
        raise NotImplementedError(f"nothing of a {self.entry.id} is made at its asking")

    def made_by(self) -> tuple[Any, ...]:
        """What decides the bytes made of a document of the type (its pieces, an export of it), beside the file's
        own: the numbers its reader's bytes follow. A backend that keeps what it made across builds of itself keeps
        it by this, so a build that makes other bytes makes them anew."""
        return ()

    def later(self, source: Source, made: Made | None, kind: str, ident: str) -> bool:
        """Whether ``ident`` names a piece of ``kind`` a job makes of this version: by the name the type gives the
        piece, and of a part the version holds as far as ``made`` says (None: no job has said). ``making.Asked``
        asks it of a piece the store lacks, and begins or joins the job."""
        return False

    def kept(self, kind: str, ident: str, made: Made | None, parts: Any) -> bytes | None:
        """Piece ``ident`` of ``kind`` where it is kept; None for none. ``parts``: the reader's own store of what it
        made (``cad._engine.render.kept.Parts``), None in an install with no reader, where a type that keeps its
        pieces there holds none. ``made``: what a job said of the document the read is of, where one did.
        ``derived.Store`` asks the type whose piece the kind is."""
        return None

    def pieces(self, source: Source, version: str, made: Made, what: str,
               store: Any) -> Iterator[tuple[str, str, bytes | None]]:
        """Each piece of ``what`` a job made (``make``), ``(kind, the name a page that holds ``version`` asks for it
        by, its bytes)``, read from ``store`` (``derived.Store``) where the reader kept it by the name the file's
        own version gives it (``source.version``): for a backend that packs them, the hosted service's CAD
        function."""
        return iter(())

    def pictured(self) -> str | None:
        """Who draws the document's picture for the home: ``BACKEND`` (``picture`` draws it), ``PAGE`` (its page's
        own reader draws it, and sends the picture), or None, a type with no picture."""
        return None

    def picture(self, source: Source, ask: Ask) -> bytes | None:
        """The document's picture, a PNG of ``PICTURE_SIZE``, drawn of its file as it is now; None where it was
        not drawn, and of a type the backend draws none of (``pictured``)."""
        return None

    def count(self, structure: bytes | None) -> int | None:
        """How many part occurrences the document holds, read from ``structure``, the bytes of the piece of that
        name made of it for a page; None where they say none, and of a type that has no parts."""
        return None

    def exports(self) -> tuple[str, ...]:
        """The formats a page downloads the document as, each by the id of the type it is written as."""
        return ()

    def own(self, format: str) -> bool:  # noqa: A002 - the route's word
        """Whether the document exported as ``format`` is its own file, as it is."""
        return False

    def export(self, source: Source, format: str, ask: Ask) -> bytes:  # noqa: A002
        """The document's file written as ``format`` (one of ``exports`` that is not its ``own``): the bytes ``cad
        export`` writes of it. ``Refused`` for one its reader will not write; a ``RuntimeError`` for any other
        failure of its reader's."""
        raise ValueError(f"a {self.entry.wire} is exported as nothing")

    # --- operations: the command's verbs ---------------------------------------------------------------------

    def operation(self, name: str) -> Callable[..., Any]:
        """The function that does operation ``name`` of the type's (one its registry entry names), which the
        library's one lookup finds here (``cad._internal.verbs.operation``): what the command's parser of it is
        made from and what the command runs. A check (``validate``) is the type's own module's
        (``cad.<type>._check``); a family says the rest of its own."""
        if name == "validate":
            import importlib

            return importlib.import_module(f"cad.{self.entry.id}._check").validate
        raise AttributeError(f"{self.entry.id} has no operation {name!r}")

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        """What runs operation ``name`` from a command line, ``run(argv, prog)`` (``cad._cli.document_types``
        makes each kind): unless a family says another, the one whose options are its function's signature, run
        in this process."""
        from cad._cli import document_types as commands

        return commands.signature_runner(self.entry.id, name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        """The parser of operation ``name``'s command line, as ``prog`` reads it: unless a family says another,
        its function's signature (``cad._cli.from_function``)."""
        from cad._cli import document_types as commands

        return commands.signature_parser(self.entry.id, name, prog)

    def usage(self, verb: str) -> tuple[str, ...]:
        """The forms of ``cad <verb>`` that are the type's own, a line each, as the verb's usage says them after
        its own (``cad._cli.verbs.USAGES``). None unless a type says some: the verb's own forms are every
        type's."""
        return ()

    def lacks(self, verb: str) -> str | None:
        """What to say of ``cad <verb>`` on a file of the type where the type has no operation of it and another
        command does its like, the rest of a refusal's line; None, the general refusal, unless a type says so."""
        return None

    def local_options(self, verb: str) -> Mapping[str, str]:
        """Of the options ``cad <verb>`` takes of a document of the type, the ones no run on a remote takes,
        whichever backend keeps the type: each names something of this computer's (a file, a folder), or a check
        only a run here makes; with what it is, in a refusal's words. None unless a type says some: every other
        option is a remote's argument of its name where the remote keeps the type, and this computer's alone where
        it keeps none of the types that take it (``cad._documents.local_options``, which reads both)."""
        return {}

    # --- this computer's apps ---------------------------------------------------------------------------------

    def apps(self) -> tuple[str, ...]:
        """The apps Open in offers the document's file to, by their ids (``cad._viewer.open_in.APPS``), in the
        menu's order: the ones that open a file of the type. None unless a type says some: the file manager and
        the operating system's own handler alone."""
        return ()
