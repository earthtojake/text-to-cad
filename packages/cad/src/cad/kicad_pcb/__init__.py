"""``cad.kicad_pcb``: the KiCad PCB document type (``cad.registry``), a saved KiCad board.

A ``.kicad_pcb`` is an AUTHORED file, edited in KiCad, as text or in place by :func:`edit`, never a
document a model makes: the type has no decorator. :func:`edit` opens the saved board in KiCad's IPC API for a
``with`` block, the ``kicad`` integration's (``cad.kicad._session``): the block gets KiPy's open board, which is saved
at its end when it was changed (made by KiCad when the file is not there yet) and not at all when the block raises.
A board is read the same way, through KiPy inside the block (``b.get_footprints()``, ``b.get_nets()``,
``b.get_tracks()``).

KiCad's fabrication, assembly and 3D outputs are ``cad.export(board, dst, as_=...)`` (``cad export BOARD DST [--as
KIND]``: ``board.step``, ``fab/gerbers/ --as gerbers``), and KiCad's design rule check ``cad.kicad.drc`` (``cad kicad
drc BOARD``), each run by KiCad's own ``kicad-cli``, the ``kicad`` integration's (kicode, ``cad[kicad]``). cad reads
no board of its own since 0.12, draws no still of one and says nothing of it in one look: KiPy and KiCad's own plot
and summary do (``cad run kicad-cli pcb export png ...``, ``pcb export stats ...``), and the names that did
(``read``, ``inside``, ``inspect``, ``snapshot``) say so in one line (``REMOVED``).
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path

from typing import Any

from cad._internal.verbs import kicad_instead as _instead, kicad_read as _read

__all__ = ["edit"]

#: The names this type had and has no more (0.12), each answered by the line that says what does it now: an
#: ``ImportError``, which ``from cad.kicad_pcb import ...`` passes on as it is (``__getattr__``).
REMOVED = {
    "read": f"cad.kicad_pcb.read is no longer part of cad (removed in 0.12): {_read('kicad_pcb')}: "
            "board.get_footprints(), board.get_nets(), board.get_tracks(), ...",
    "inside": f"cad.kicad_pcb.inside, the even-odd test of kicad_pcb.read's shapes, is no longer part of cad (removed "
              f"in 0.12): {_read('kicad_pcb')}",
    "inspect": f"cad.kicad_pcb.inspect is no longer part of cad (removed in 0.12): {_instead('inspect', 'kicad_pcb')}",
    "snapshot": f"cad.kicad_pcb.snapshot is no longer part of cad (removed in 0.12): "
                f"{_instead('snapshot', 'kicad_pcb')}",
}


def __getattr__(name: str) -> Any:
    if name in REMOVED:
        raise ImportError(REMOVED[name], name=f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def edit(board: Path | str) -> AbstractContextManager[Any]:
    """The board at ``board`` open in KiCad, for a ``with`` block: ``with kicad_pcb.edit("board.kicad_pcb") as
    b:`` hands the block KiPy's open board (kicode's ``kicode.board.Board``), through kicode's headless
    ``kicad-cli api-server``. At the block's end the board is saved when it was changed (KiCad's own modified
    state), so a block that changes nothing leaves the file byte for byte; when the block raises, nothing is
    saved and the exception goes on. A board not there yet is made by KiCad, with its project, and saved. A
    ``kicad_sch.edit`` of the same project inside the block shares its KiCad. A saved board is checked for the
    nets KiCad moved (it gives copper the net of a pad it overlaps): each track, via, copper shape or zone saved
    on another net than the block gave it, else the file had, is a warning on stderr and, after the block, one
    of ``b.net_changes`` (``kind``, ``id``, ``ref``, ``was``, ``now``, ``pad``, ``joined``). Needs the kicad extra
    (``cad[kicad]``; ``cad run`` gives a script that calls it the extra)."""
    from cad.kicad._session import edit as editing

    return editing(board, "kicad_pcb")


from cad._internal.document_type import bind as _bind  # noqa: E402

_bind(__name__)
