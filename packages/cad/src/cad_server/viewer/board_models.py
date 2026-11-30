"""``GET /api/v1/documents/kicad_pcb/<id>/models``: a KiCad board's 3D models table, which its page's 3D view reads.

Each model the board's footprints name (``cad.kicad._models3d.model_names``, read from the board's text once per
revision of the file: its ``mtime_ns``, size and inode) is answered as this computer has it NOW
(``_models3d.resolve_models``: only ``stat``, ``realpath`` and ``isfile``, inside the folders it allows -- the board's
folder, KiCad's 3D library, ``CAD_KICAD_3DMODELS``; STEP alone -- on every request), so a model file added, edited or
removed is the next answer's: ``{"file", "document", "api", "stamp"}`` for a STEP it finds, by a document id the
engine's STEP routes serve its mesh by (``remember``: the table carries no path and the page asks for none; the
STEP's own document, as every document, names its file in its structure and its catalog entry), else ``{"file",
"missing": <reason>}``. Nothing is read but the board and nothing is written.

The board is the document's file, by its absolute path (``http_app`` resolves the id): a path that is not absolute,
or not a ``.kicad_pcb``, is 400, a missing file 404.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict

from .backend import absolute_path
from .scanner import node_basename

__all__ = ["HELD", "BoardModels"]

# The boards whose model names are kept, by path and revision.
HELD = 6


def _board(file_ref) -> str | None:
    """The absolute ``.kicad_pcb`` ``file_ref`` names, None for a 404; ``ValueError`` for a ref this route refuses."""
    if not file_ref:
        raise ValueError("a board's models are read from the absolute path of a .kicad_pcb")
    candidate = absolute_path(file_ref)
    if not candidate.lower().endswith(".kicad_pcb"):
        raise ValueError(f"a board's models are a .kicad_pcb's; {node_basename(candidate)} is not one")
    return candidate if os.path.isfile(candidate) else None


class BoardModels:
    """The models route's answers (see the module), and the model names of the last ``HELD`` boards read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._names: OrderedDict[tuple[str, tuple[int, int, int]], list[str]] = OrderedDict()

    def _model_names(self, board: str) -> list[str]:
        from cad.kicad._models3d import model_names

        found = os.stat(board)
        slot = (board, (found.st_mtime_ns, found.st_size, found.st_ino))
        with self._lock:
            names = self._names.get(slot)
            if names is not None:
                self._names.move_to_end(slot)
                return names
        with open(board, encoding="utf-8", errors="replace") as handle:
            names = model_names(handle.read())
        with self._lock:
            self._names[slot] = names
            while len(self._names) > HELD:
                self._names.popitem(last=False)
        return names

    def response(self, file_ref, remember) -> tuple[int, dict]:
        """``(status, body)``: the board's 3D models table as the files are now (see the module)."""
        from cad.kicad._models3d import resolve_models

        from .kinds import document_api

        board = _board(file_ref)
        if board is None:
            return 404, {"error": "Not found"}
        try:
            names = self._model_names(board)
        except OSError as error:
            return 400, {"error": f"{node_basename(board)} could not be read ({error}); "
                                  "check that it is a file this user may read"}
        table: dict[str, dict] = {}
        for name, answer in resolve_models(board, names).items():
            if answer.path is None:
                table[name] = {"file": answer.file, "missing": answer.reason}
                continue
            ident = remember(answer.path)
            table[name] = {"file": os.path.basename(answer.path), "document": ident, "api": document_api("step", ident),
                           "stamp": answer.stamp}
        return 200, {"models": table}
