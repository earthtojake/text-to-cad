"""``Drawing``: a flat drawing, a DXF."""

from __future__ import annotations

from .base import Type

__all__ = ["Drawing"]


class Drawing(Type):
    """A DXF: one file, which a page reads through the drawing made of it."""
