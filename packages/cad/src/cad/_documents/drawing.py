"""``Drawing``: a flat drawing, a DXF."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Any

from .base import PIECE_BYTES, Artifact, Ask, Made, Source
from .engine import EngineFile, job, still

__all__ = ["Drawing"]


class Drawing(EngineFile):
    """A DXF: one file, which a page reads through the drawing made of it, pictured on its paper."""

    def artifacts(self) -> tuple[Artifact, ...]:
        return (Artifact("drawing", PIECE_BYTES, shows=True),)

    def made_by(self) -> tuple[Any, ...]:
        """A drawing's bytes follow no number of their own: the release of cad that drew it."""
        from cad import __version__

        return ("drawing", __version__)

    def make(self, source: Source, what: str, ask: Ask, told: Callable[[dict[str, Any]], None]) -> Made:
        """Its drawing, which a process of its own draws: no reader holds a DXF."""
        return job(source, {"op": "drawing", "version": source.version}, ask, told)

    def later(self, source: Source, made: Made | None, kind: str, ident: str) -> bool:
        from cad._engine.giving import drawing_id

        return kind == "drawing" and ident == drawing_id(source.path, source.version)

    def kept(self, kind: str, ident: str, made: Made | None, parts: Any) -> bytes | None:
        """By the name a page asks for it by and the build of libcad that drew it (``giving.kept_drawing``)."""
        from cad._engine.giving import kept_drawing

        found = None if parts is None else parts.get(kept_drawing(ident))
        return None if found is None else found[0]

    def pieces(self, source: Source, version: str, made: Made, what: str,
               store: Any) -> Iterator[tuple[str, str, bytes | None]]:
        from cad._engine.giving import drawing_id

        yield "drawing", drawing_id(source.path, version), store.get("drawing", drawing_id(source.path, source.version))

    def picture(self, source: Source, ask: Ask) -> bytes | None:
        return still(source, ask, transparent=False)

    def local_options(self, verb: str) -> Mapping[str, str]:
        """Its own check of a drawing (``cad inspect PLATE.dxf --strict``), which a remote, reading the file as
        the engine does, does not make."""
        return {"--strict": f"{self.entry.noun}'s own check"} if verb == "inspect" else {}

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        """Its own check's reader is an integration's (ezdxf, build123d's): run where that is
        (``validated_runner``)."""
        if name == "validate":
            from cad._cli import document_types as commands

            return commands.validated_runner(self.entry.id, self.entry.operation(name).integration)
        return super().runner(name)

    def usage(self, verb: str) -> tuple[str, ...]:
        return ("cad inspect PLATE.dxf [--strict] [--json]",) if verb == "inspect" else ()
