"""Where a command's argument is: ``locate(text)``, the one reading of it every command makes.

A command is given a document by one argument, and that text is one of two things:

- ``Here``: a file of this computer's. A path, as it was given (with the ``::<name>`` or ``#<selector>`` it carried),
  or a link to a page of THIS computer's viewer (``http://127.0.0.1:<port>/p/<id>?token=...``, what ``cad viewer``
  prints), which is the file that page shows.
- ``There``: a document on a remote. Its link (``<origin>/p/<id>``, of the remote this computer uses or of cad.fun:
  ``sharing.document_link``), with the ``#<selector>`` after it where it had one.

So no command decides for itself what a link is. One that runs on either asks ``locate`` and goes by what it is
given back (``cad inspect``, ``cad snapshot``, ``cad export``, ``cad dfm``, ``cad delete``, ``cad viewer``); one that
works on a file of this computer's alone asks ``here``, which refuses a document's link in one line that names the
clone that writes its files here (``cad fea``, ``cad push``, a ref's file); one that only needs to know whether a
text is on the remote asks ``there``, which asks nothing of any server.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from cad._cli.errors import Failure

if TYPE_CHECKING:
    from cad._share.sharing import Link

__all__ = ["FILE", "REF", "Here", "There", "here", "locate", "there"]

#: What a command that works on a file of this computer's takes, as its refusal of a document's link says it: a
#: file, or a ref into the file it reads.
FILE = "a file of this computer's"
REF = "a ref into the file it reads"


@dataclass(frozen=True)
class Here:
    """A file of this computer's: ``path`` as the command reads it, a ``::<name>`` or ``#<selector>`` kept."""

    path: str


@dataclass(frozen=True)
class There:
    """A document on a remote: its ``link``, the ``selector`` after it (None where it had none) and the remote's
    ``host`` as a person names it (``cad.fun``)."""

    link: "Link"
    selector: str | None
    host: str

    def refused(self, command: str, takes: str = FILE, *, said: str | None = None) -> Failure:
        """The refusal of this document by a command that works on a file of this computer's (``command``, which
        ``takes`` what; or ``said``, the sentence that refuses it, ``cad._service.support``'s): it is on the remote,
        and ``cad clone`` writes its files here."""
        clone = f"cad clone {self.link.view}"
        return Failure(f"{self.link.view} is a document on {self.host}, not a file of this computer's: "
                       f"{said or f'{command} takes {takes}'}. `{clone}` writes its files here", "wrong_type",
                       next=(clone,))


def there(text: object) -> There | None:
    """``text`` as the document on a remote it names, or None: no server is asked, and nothing is read."""
    if not isinstance(text, str) or "://" not in text:
        return None
    from cad._account import client
    from cad._share import sharing

    found = sharing.document_link(text)
    if found is None:
        return None
    link, selector = found
    return There(link, selector, client.host(link.origin))


def locate(text: str) -> Here | There:
    """Where ``text`` is (the module). A link to a page of this computer's viewer that shows no file this computer
    holds is refused (``not_found``); any other text that is no document's link is a path, as it is."""
    found = there(text)
    if found is not None:
        return found
    return Here(str(text) if "://" not in str(text) else _own_page(str(text)))


def here(text: str | None, *, command: str = "this command", takes: str = FILE) -> str | None:
    """``text`` as the file of this computer's it names (``Here.path``), for a command that works on one alone: a
    document's link is refused (``There.refused``, naming ``command`` and what it ``takes``, ``FILE`` or ``REF``).
    None, an argument that was not given, as it is."""
    if text is None:
        return None
    found = locate(str(text))
    if isinstance(found, There):
        raise found.refused(command, takes)
    return found.path


def _own_page(text: str) -> str:
    """``text`` as the file it shows where it is a link to a page of THIS server -- ``http://127.0.0.1:<port>/p/<id>?token=...``,
    the page ``cad viewer`` prints, or the ``/<id>`` of a release before it, which the server sends there -- with a
    ``#<selector>`` kept; any other text, and any other link, as it is. The page's id is where the file is found
    (``engine_verbs._located``), else the file this server was named by it (``cad viewer FILE`` with no page opened
    yet: its status's ``documents``), and a page of no file this computer knows is refused (``not_found``). The
    link's token is never read, kept or said. The server is asked its address only of a link of this computer's
    loopback with a document's page for its path, and never started for one: with none running, the link is no page
    of it."""
    from urllib.parse import urlsplit

    from cad._viewer.pages import document_of_page

    head, hashed, selector = text.strip().partition("#")
    try:
        parts = urlsplit(head)
        port = parts.port
    except ValueError:
        return text
    ident = document_of_page(parts.path)
    if parts.scheme not in ("http", "https") or parts.hostname not in ("127.0.0.1", "localhost", "::1") or port is None \
            or ident is None:
        return text
    from cad._cli.engine_verbs import _located
    from cad._engine.client import request

    try:
        answer = request({"op": "http"}, start=False)
    except OSError:  # no server answering, or one of another release: no page of it, and the verb says which
        return text
    served = urlsplit(str((answer or {}).get("url") or ""))
    if (served.scheme, served.port) != (parts.scheme, port):
        return text
    found = _located(ident)
    if found is None:  # a file this server was named whose page no browser opened yet, which the library has not
        try:
            listed = ((request({"op": "status"}, start=False) or {}).get("serving") or {}).get("documents") or []
        except OSError:
            listed = []
        found = next((str(row["path"]) for row in listed if isinstance(row, dict) and row.get("id") == ident
                      and os.path.isfile(str(row.get("path")))), None)
    if found is None:
        raise Failure(f"{parts.scheme}://{parts.netloc}{parts.path} is a page of no file this computer holds", "not_found")
    return f"{found}#{selector}" if hashed else found
