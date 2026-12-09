"""A computer's backend of the API (``cad._service.backend``): what the API's handlers are answered from on this
computer, of its files. So far its pieces (``Pieces``)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable

from cad._documents import of
from cad._service import wire
from cad._service.backend import Bytes, Held
from cad._state.folder import stamp

from . import derived, exporting, making

__all__ = ["Pieces"]


class Pieces:
    """What pages draw of this computer's documents, and a document written as another format
    (``backend.Pieces``): the pieces this install's reader keeps (``store``: a ``derived.Store``, once a read asks
    for it), the jobs that make what it lacks of a document (``maker``: a ``making.Maker``, once a read asks for
    one) and the exports kept in the cache (``exporting``). A document's ``handle`` is its file's path. ``shown``:
    what the viewer service does of a document a page shows (``CadApp._shown``)."""

    answer_bytes = derived.ANSWER_BYTES

    def __init__(self, shown: Callable[..., None]) -> None:
        self.store: derived.Store | None = None
        self.maker: making.Maker | None = None
        self._shown = shown

    def kept(self) -> derived.Store:
        if self.store is None:
            self.store = derived.Store()
        return self.store

    def view(self, held: Held, version: str) -> tuple[derived.Store, making.Asked]:
        if self.maker is None:
            self.maker = making.Maker()
        return self.kept(), making.Asked(self.maker, Path(held.handle), version, held.version)

    def shown(self, held: Held, structure: bytes | None) -> None:
        self._shown(held.id, held.handle, held.kind, held.version, structure)

    def export(self, held: Held, format: str, version: str, saved: str) -> Bytes:  # noqa: A002 - the route's word
        from .http_app import PREVIEW_MARK

        path = Path(held.handle)
        if of(held.kind).own(format):
            found = os.stat(path)
            if stamp(found) != version:
                raise exporting.Moved(stamp(found))
            return wire.Stream(held.handle, exporting.TYPES[format], stamped=stamp)
        # A preview's are kept beside the file it is written to, and go with it.
        kept, data = exporting.export(held.id, path, format, version,
                                      path.parent / exporting.EXPORTS if PREVIEW_MARK in held.id else None)
        if kept is None:
            return wire.Blob(data, exporting.TYPES[format], version,
                             f'"{hashlib.blake2b(data, digest_size=16).hexdigest()}"')
        return wire.Stream(kept, exporting.TYPES[format], version)
