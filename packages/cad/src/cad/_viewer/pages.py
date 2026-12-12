"""A document's page in the viewer: its address, ``/p/<id>``, the one place cad spells it and reads it back (the web
client's is ``@cad/core``'s ``lib/documentPages.js``). The viewer service serves it (``http_app``), a launch prints it
(``app``, ``service``), and a command takes a link to one for its document (``cad._cli.engine_verbs``)."""

from __future__ import annotations

from cad._engine.ids import is_id

PAGE_PREFIX = "/p/"


def document_page(ident: str) -> str:
    """The path of the page of the document ``ident``: ``/p/<id>``."""
    return f"{PAGE_PREFIX}{ident}"


def document_of_page(path: str) -> str | None:
    """The document id a page's path names, or None: ``/p/<id>``, and the ``/<id>`` of a page of a release before
    this address, which the viewer service sends on to ``/p/<id>`` (``http_app.CadApp._serve_dist``)."""
    ident = path.removeprefix(PAGE_PREFIX) if path.startswith(PAGE_PREFIX) else path.removeprefix("/")
    return ident if is_id(ident) else None
