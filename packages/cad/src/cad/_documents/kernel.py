"""``Kernel``: the documents the CAD kernel reads, a model's ``.xbf`` and a STEP."""

from __future__ import annotations

from .base import Type

__all__ = ["Kernel"]


class Kernel(Type):
    """An ``.xbf`` or a STEP: one file, which a page reads through the pieces its reader makes of it."""
