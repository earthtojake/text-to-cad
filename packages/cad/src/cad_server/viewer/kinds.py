"""The kinds of documents the engine's HTTP API names (a read's ``kind``, a row's), and the formats each exports.

Every document the pages read is of a kind, a lower-case word: a model's document is its ``.xbf``, kind
``xbf``, whether a live worker holds the build that wrote it or not; any other file's is named by its extension
(``FILE_KINDS``: a ``.stp`` is a ``step``). The kind is in no address: a document is read by its id (``http_app``,
``document_files``), and its kind says which reader its page reads it with. Open in names a file it offers by its
kind too (``export:<kind>``, and the apps that take it).
"""
from __future__ import annotations

import os

from cad.registry import DOCUMENT_TYPES

# A file's kind is its document type as the API spells it (``cad.registry``'s ``wire``: the id, but
# ``3mf`` for ``threemf``).
FILE_KINDS = {extension: entry.wire for entry in DOCUMENT_TYPES.values() for extension in entry.extensions}
# A model's document, its .xbf: built from code or opened from disk, one kind.
XBF = DOCUMENT_TYPES["xbf"].wire


def file_kind(path) -> str | None:
    """The kind of the file at ``path``, by its extension; None for a file no page reads."""
    return FILE_KINDS.get(os.path.splitext(str(path or ""))[1].lower())
