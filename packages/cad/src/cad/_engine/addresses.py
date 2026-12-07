"""Document names: an on-disk CAD file's path, and the id it is keyed by.

Every verb, tool and ref names a document by its file's path (a model's, its ``.xbf``); a link names one too,
read into its file before anything here sees it. A document's id (``ids``) is how the engine keys it within: a
handle's, a page's, the server's (``key`` and ``document_id`` take one as it is). A Python script is never a
document: nothing here reads, imports or builds one. A path is keyed by its canonical spelling
(``ids.canonical``); ``#owner/element`` selects geometry inside the document. Nothing here reads, builds, or
persists a model.
"""
from __future__ import annotations

import os
from pathlib import Path

from cad._engine.ids import canonical, file_id, is_id

__all__ = ["document_id", "is_id", "key", "parts", "web_link"]


def key(value: str | os.PathLike) -> Path | str:
    """A document's key: an id stays itself, a path is its canonical ``Path``."""
    text = os.fspath(value)
    if is_id(text):
        return text
    return Path(canonical(Path(text).expanduser()))


def document_id(value: str | os.PathLike) -> str:
    """The id of the document ``value`` names: an id itself, else the file's at that path."""
    text = os.fspath(value)
    return text if is_id(text) else file_id(Path(text).expanduser())


def parts(value: str | os.PathLike) -> tuple[str, str | None]:
    """``FILE#REF`` as ``(FILE, REF)`` as given, the ref None where there is none. A file's path may hold a
    ``#`` itself (a folder named ``project#1``): the file is the whole text where a file is there, else the
    longest part of it before a ``#`` that is one; a path that names no file ends at the first ``#``."""
    text = os.fspath(value)
    head, separator, ref = text.partition("#")
    if separator:
        at = len(text)
        while at >= 0:
            if os.path.isfile(os.path.expanduser(text[:at])):
                return text[:at], (text[at + 1:] if at < len(text) else None)
            at = text.rfind("#", 0, at)
    return head, ref if separator else None


def web_link(text: str) -> str | None:
    """``text`` as a refusal names it where it is a web link: by where it points, never by its query, which carries
    the server's token in a page's link; None for any other text."""
    if not text.lower().startswith(("http://", "https://")):
        return None
    from urllib.parse import urlsplit

    try:
        where = urlsplit(text)
        return f"{where.scheme}://{where.netloc.rpartition('@')[2]}{where.path}"
    except ValueError:
        return text.partition("?")[0].partition("#")[0]
