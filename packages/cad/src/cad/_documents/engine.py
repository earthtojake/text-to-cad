"""``EngineFile``: what is made of a file the engine's reader reads, shared by the families whose files it reads.

The engine draws what it reads -- a model, a mesh, a drawing, a robot's description -- so each such type's picture is
one still of it (``still``), and what it is exported as is its reader's writing of it (``written``): the bytes ``cad
snapshot`` draws and ``cad export`` writes. Both ask the file's reader through what the backend gives (``Ask``), so
no process here reads a document.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from cad.registry import DOCUMENT_TYPES

from .base import BACKEND, PICTURE_SIZE, Ask, Refused, Source, Type

#: The option of a manufacturing check that names a file of this computer's (``Type.local_options``): a 3D type's.
PRINTER = {"--printer": "a printer's settings file of this computer's"}

#: The engine's verbs that are operations of the types it reads (``cad._cli.engine_verbs.VERBS``).
VERBS = ("export", "snapshot", "inspect")

__all__ = ["PRINTER", "VERBS", "EngineFile", "still", "written"]


def still(source: Source, ask: Ask, *, transparent: bool = True) -> bytes | None:
    """The picture of the file as it is now, drawn by its reader (its ``snapshot``): the one still, ``PICTURE_SIZE``,
    the model framed whole from the default direction on nothing, or on its paper where not ``transparent``. Its
    PNG's bytes, or None where the reader's answer holds none."""
    from cad._engine.snapshot import Still

    request = {"op": "snapshot", "stills": [Still(size=PICTURE_SIZE, transparent=transparent).as_json()]}
    found = ask(source.path, request, lambda _frame: None)
    if found is None:
        return None
    answer, data = found
    done = answer.get("done")
    if not isinstance(done, dict) or not done.get("lengths"):
        return None
    png = data[:int(done["lengths"][0])]
    return png if png.startswith(b"\x89PNG") else None


def written(source: Source, format: str, ask: Ask) -> bytes:  # noqa: A002 - the route's word
    """The file written as ``format`` (a type's id) by its reader: the bytes after its answer. ``Refused`` for an
    export the reader will not write; a ``RuntimeError`` for any other failure of it."""
    request: dict[str, Any] = {"op": "export",
                               "destinations": [f"{source.path.stem}{DOCUMENT_TYPES[format].suffix}"]}
    found = ask(source.path, request, lambda _frame: None)
    if found is None:
        raise RuntimeError("the document's reader failed:\nno reader could read the document")
    answer, data = found
    if "done" not in answer:
        said = str(answer.get("failed") or "it failed")
        if answer.get("code") == "refused":
            raise Refused(said, "fix the file, or export it with cad export to see why")
        raise RuntimeError(f"the document's reader failed:\n{said}")
    rows = answer["done"].get("rows") or []
    if len(rows) != 1 or rows[0].get("length") != len(data):
        raise RuntimeError("the document's reader answered no export")
    return data


class EngineFile(Type):
    """A type whose file the engine's reader reads: the backend pictures it with one still, and it is exported, as
    the formats its family names, by its reader."""

    def pictured(self) -> str | None:
        return BACKEND

    def picture(self, source: Source, ask: Ask) -> bytes | None:
        return still(source, ask)

    def export(self, source: Source, format: str, ask: Ask) -> bytes:  # noqa: A002
        if format not in self.exports() or self.own(format):
            known = ", ".join(each for each in self.exports() if not self.own(each)) or "nothing"
            raise ValueError(f"a {self.entry.wire} is written as {known}, not {format or 'nothing'}")
        return written(source, format, ask)

    def operation(self, name: str) -> Callable[..., Any]:
        """The engine's own verb of that name, which takes any file its reader reads; a manufacturing check
        (``dfm``), the one made for the type (``cad._internal.manufacturing``)."""
        if name in VERBS:
            from cad._engine import api

            return getattr(api, name)
        if name == "dfm":
            from cad._internal.manufacturing import dfm_for

            return dfm_for(self.entry.id)
        return super().operation(name)

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        from cad._cli import document_types as commands

        if name in VERBS:
            return commands.engine_runner(name, self.entry.id)
        if name == "dfm":
            return commands.dfm_runner(self.entry.id)
        return super().runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        if name in VERBS:
            from cad._cli.engine_verbs import parser_for

            return parser_for(name, prog, document_type=self.entry.id)
        return super().parser(name, prog)
