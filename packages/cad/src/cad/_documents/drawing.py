"""``Drawing``: a flat drawing, a DXF."""

from __future__ import annotations

from collections.abc import Mapping

from .base import Ask, Source
from .engine import EngineFile, still

__all__ = ["Drawing"]


class Drawing(EngineFile):
    """A DXF: one file, which a page reads through the drawing made of it, pictured on its paper."""

    def picture(self, source: Source, ask: Ask) -> bytes | None:
        return still(source, ask, transparent=False)

    def local_options(self, verb: str) -> Mapping[str, str]:
        """Its own check of a drawing (``cad inspect PLATE.dxf --strict``), which a remote, reading the file as
        the engine does, does not make."""
        return {"--strict": f"{self.entry.noun}'s own check"} if verb == "inspect" else {}
