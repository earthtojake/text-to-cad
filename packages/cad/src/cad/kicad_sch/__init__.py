"""``cad.kicad_sch``: the KiCad schematic document type (``cad.registry``), a saved KiCad schematic.

A ``.kicad_sch`` is an AUTHORED file, edited in KiCad, as text or in place by :func:`edit`, never a
document a model makes: the type has no decorator. A schematic is a hierarchy: its project's root sheet
(the ``<project>.kicad_sch`` beside the ``.kicad_pro``) and the sheets it places, each a file of its own.
:func:`edit` opens the saved schematic in KiCad's IPC API for a ``with`` block, the ``kicad`` integration's
(``cad.kicad._session``): its project's symbol libraries loaded, saved at the block's end when it was changed and
not at all when the block raises. A schematic is read the same way, through KiPy inside the block
(``s.get_symbols()``).

KiCad's outputs of it (a ``.pdf``, the ``.net`` netlist, a ``.csv`` BOM, its SVGs into a folder or a ``.zip``) are
``cad.export(schematic, dst)``, and KiCad's electrical rules check ``cad.kicad.erc`` (``cad kicad erc SCHEMATIC``),
each run by KiCad's own ``kicad-cli``, the ``kicad`` integration's (kicode, ``cad[kicad]``), as the board's are. cad
reads no schematic of its own since 0.12, draws no sheet and says nothing of one in one look: KiPy and KiCad's own
plot do (``cad run kicad-cli sch export png ...``), and the names that did (``read``, ``inspect``, ``snapshot``) say
so in one line (``REMOVED``).
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path

from typing import Any

from cad._internal.verbs import kicad_instead as _instead, kicad_read as _read

__all__ = ["edit"]

#: The names this type had and has no more (0.12), each answered by the line that says what does it now: an
#: ``ImportError``, which ``from cad.kicad_sch import ...`` passes on as it is (``__getattr__``).
REMOVED = {
    "read": f"cad.kicad_sch.read is no longer part of cad (removed in 0.12): {_read('kicad_sch')}: "
            "schematic.get_symbols(), ...",
    "inspect": f"cad.kicad_sch.inspect is no longer part of cad (removed in 0.12): {_instead('inspect', 'kicad_sch')}",
    "snapshot": f"cad.kicad_sch.snapshot is no longer part of cad (removed in 0.12): "
                f"{_instead('snapshot', 'kicad_sch')}",
}


def __getattr__(name: str) -> Any:
    if name in REMOVED:
        raise ImportError(REMOVED[name], name=f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def edit(schematic: Path | str) -> AbstractContextManager[Any]:
    """The schematic at ``schematic`` (its project's root sheet, or any sheet) open in KiCad, for a ``with``
    block: ``with kicad_sch.edit("design.kicad_sch") as s:`` hands the block KiPy's open schematic (kicode's
    ``kicode.schematic.Schematic``), through kicode's headless ``kicad-cli api-server``, its project's symbol
    libraries (its own ``sym-lib-table``) loaded first; a placement from a library the project does not list
    is refused in one line naming it. At the block's end the schematic is saved when it was changed, so a
    block that changes nothing leaves the file byte for byte; when the block raises, nothing is saved and the
    exception goes on. A schematic not there yet is made by KiCad, with its project, and saved. A
    ``kicad_pcb.edit`` of the same project inside the block shares its KiCad. Needs the kicad extra
    (``cad[kicad]``; ``cad run`` gives a script that calls it the extra)."""
    from cad.kicad._session import edit as editing

    return editing(schematic, "kicad_sch")


from cad._internal.document_type import bind as _bind  # noqa: E402

_bind(__name__)
