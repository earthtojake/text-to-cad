"""``Drawing``: a flat drawing, a DXF."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from .base import PIECE_BYTES, Artifact, Ask, Source
from .engine import EngineFile, still

__all__ = ["Drawing"]


class Drawing(EngineFile):
    """A DXF: one file, which a page reads through the drawing made of it, pictured on its paper."""

    def artifacts(self) -> tuple[Artifact, ...]:
        return (Artifact("drawing", PIECE_BYTES),)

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
