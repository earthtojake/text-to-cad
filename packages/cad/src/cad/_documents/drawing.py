"""``Drawing``: a flat drawing, a DXF."""

from __future__ import annotations

from .base import Ask, Source
from .engine import EngineFile, still

__all__ = ["Drawing"]


class Drawing(EngineFile):
    """A DXF: one file, which a page reads through the drawing made of it, pictured on its paper."""

    def picture(self, source: Source, ask: Ask) -> bytes | None:
        return still(source, ask, transparent=False)
