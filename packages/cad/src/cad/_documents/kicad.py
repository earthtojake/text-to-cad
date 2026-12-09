"""``Kicad``: a file of a KiCad project, a board (``Board``) or a schematic (``Schematic``)."""

from __future__ import annotations

from typing import Any

from .base import PAGE, Listing, Type

__all__ = ["Board", "Kicad", "Schematic"]


class Kicad(Type):
    """A KiCad board or schematic: its own file and its project's (``cad._viewer.kicad_project``), which its page's
    own reader plots."""

    def files(self, path: str) -> Listing:
        """The document's project files: a board's and the ``.kicad_pro`` beside it; a schematic's every sheet and
        its root's ``.kicad_pro``. No facts beside them."""
        from cad._viewer import kicad_project

        return kicad_project.found(path, self.entry.id)

    def pictured(self) -> str | None:
        """Its page: the page's own reader plots a board or a schematic, so the page makes its picture and sends
        it."""
        return PAGE

    def closure(self, path: str, **roots: Any) -> Any:
        """Its project's files an import needs to open it and work on it (``cad._share.sharing.kicad_sources``):
        its project file, its project's own libraries, a board's 3D model files and rules, a schematic's sheets."""
        from cad._share import sharing

        return sharing.kicad_sources(path, self.entry.id, **roots)

    def assets(self) -> frozenset[str]:
        """The file, its project file, and its project's symbol libraries, the table that lists them by its whole
        name (KiCad gives it no suffix)."""
        return frozenset({*self.entry.extensions, ".kicad_pro", "sym-lib-table", ".kicad_sym", ".lib", ".dcm"})


class Board(Kicad):
    """A KiCad board."""

    def assets(self) -> frozenset[str]:
        """A board's too: its custom rules, its footprint libraries and their table, and its footprints' 3D
        models."""
        return super().assets() | {".kicad_dru", "fp-lib-table", ".kicad_mod", ".step", ".stp", ".wrl", ".wrz",
                                   ".igs", ".iges"}


class Schematic(Kicad):
    """A KiCad schematic."""
