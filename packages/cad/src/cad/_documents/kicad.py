"""``Kicad``: a KiCad board or schematic, a file of a KiCad project."""

from __future__ import annotations

from .base import Listing, Type

__all__ = ["Kicad"]


class Kicad(Type):
    """A KiCad board or schematic: its own file and its project's (``cad._viewer.kicad_project``), which its page's
    own reader plots."""

    def files(self, path: str) -> Listing:
        """The document's project files: a board's and the ``.kicad_pro`` beside it; a schematic's every sheet and
        its root's ``.kicad_pro``. No facts beside them."""
        from cad._viewer import kicad_project

        return kicad_project.found(path, self.entry.id)
