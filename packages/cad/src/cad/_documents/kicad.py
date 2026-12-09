"""``Kicad``: a file of a KiCad project, a board (``Board``) or a schematic (``Schematic``)."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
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

    def apps(self) -> tuple[str, ...]:
        """KiCad, the released one and a nightly."""
        return ("kicad", "kicad-nightly")

    def lacks(self, verb: str) -> str | None:
        """Of ``cad dfm``: a board or a schematic is no part to make, and KiCad checks it by its own rules, the
        operation of the kicad integration's that takes the type's file (``cad kicad drc``, ``cad kicad erc``)."""
        if verb != "dfm":
            return None
        from cad.registry import INTEGRATIONS

        check = next(operation.name for operation in INTEGRATIONS["kicad"].operations
                     if set(operation.files) & set(self.entry.extensions))
        return f"cad dfm checks that a part can be made; KiCad's own check of it is cad kicad {check}"

    def _described(self, export: Callable[..., Any], outputs: str) -> Callable[..., Any]:
        """``export``, a KiCad file's one operation, with its words: what the command's parser of it says."""
        export.__doc__ = (f"KiCad's ``to`` export of the saved {self.said} into the folder ``out``, as KiCad names "
                          "its files: what ``cad export`` writes from, then puts where its destination says "
                          f"(``cad.kicad._destination``). ``to`` is one of {outputs}. The result says the files "
                          "written and any warning. ``RuntimeError`` in KiCad's words when it fails.")
        export.__module__ = f"cad.{self.entry.id}"
        return export

    #: The file, in a word, as its export's parser names its source and its words say it.
    said = ""


class Board(Kicad):
    """A KiCad board."""

    def assets(self) -> frozenset[str]:
        """A board's too: its custom rules, its footprint libraries and their table, and its footprints' 3D
        models."""
        return super().assets() | {".kicad_dru", "fp-lib-table", ".kicad_mod", ".step", ".stp", ".wrl", ".wrz",
                                   ".igs", ".iges"}

    said = "board"

    def operation(self, name: str) -> Callable[..., Any]:
        """Its export: KiCad's outputs of the board into a folder, an ODB++ as its uncompressed tree too
        (``compressed``), a board's alone."""
        if name != "export":
            return super().operation(name)
        from cad.results import ExportResult

        def export(path: Path | str, to: str, out: Path | str, *, compressed: bool = True) -> ExportResult:
            from cad.kicad._export import export as run

            source = Path(path).expanduser()
            warned: list[str] = []
            written = run(source, str(to), Path(out).expanduser(), warn=warned.append, compressed=compressed)
            return ExportResult(path=source.resolve(), to=str(to), written=tuple(written), warnings=tuple(warned))

        return self._described(export, "``gerbers``, ``drill``, ``pos``, ``bom``, ``step``, ``glb``, ``odb``, "
                                       "``ipc2581``, ``pdf`` and ``dxf`` (``cad.kicad._export``'s table says what "
                                       "each writes; ``compressed`` false, an ODB++ as its uncompressed tree)")

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        from cad._cli import document_types as commands

        return commands.kicad_runner(self.entry.id, commands.board_parser, self.said) if name == "export" \
            else super().runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        from cad._cli import document_types as commands

        return commands.linked_source(commands.board_parser(prog, name))


class Schematic(Kicad):
    """A KiCad schematic."""

    said = "schematic"

    def operation(self, name: str) -> Callable[..., Any]:
        """Its export: KiCad's outputs of the schematic into a folder."""
        if name != "export":
            return super().operation(name)
        from cad.results import ExportResult

        def export(path: Path | str, to: str, out: Path | str) -> ExportResult:
            from cad.kicad._schematic import export as run

            source = Path(path).expanduser()
            written = run(source, str(to), Path(out).expanduser())
            return ExportResult(path=source.resolve(), to=str(to), written=tuple(written))

        return self._described(export, "``pdf`` (every sheet), ``svg`` (one a sheet), ``netlist`` (the one a board "
                                       "imports) and ``bom``")

    def runner(self, name: str) -> Callable[[list[str], str], int]:
        from cad._cli import document_types as commands

        return commands.kicad_runner(self.entry.id, commands.schematic_parser, self.said) if name == "export" \
            else super().runner(name)

    def parser(self, name: str, prog: str) -> argparse.ArgumentParser:
        from cad._cli import document_types as commands

        return commands.linked_source(commands.schematic_parser(prog, name))
