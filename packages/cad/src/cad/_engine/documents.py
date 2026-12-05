"""Which live script's worker lists a model's document, read from the record alone (``cad._engine.record``).

A script's worker writes, in its ``state.json``, each model document its runs built (``documents``: the document's
id, its ``.xbf`` and the state its build left that file in). A document id a live worker lists is that worker's while
its ``.xbf`` is in that state (``written``): once another process rewrote the file (git, a sync folder, a copy), the
document is that file, until its script's next run writes it again. The viewer finds a live model by it
(``cad._viewer.live``): its parameters, its previews and the lease that keeps its worker. What is read of the
document (a still, an inspection, an element's facts, an export) is its file's, asked of that file's reader
(``cad._engine.readers``), never of the worker.
"""

from __future__ import annotations

import os
from typing import Any

from cad._engine import record

__all__ = ["holding", "written"]


def written(row: dict[str, Any]) -> bool:
    """Whether the ``.xbf`` a worker's row names is the file its build wrote: the same state (``ids.stamp``), or no
    file there at all (a model document whose file went is still its worker's)."""
    from cad._engine.ids import stamp

    try:
        return stamp(os.stat(row["xbf"])) == row.get("version")
    except OSError:
        return True


def holding(ident: str) -> tuple[record.Seen, dict[str, Any]] | None:
    """The live worker that lists document ``ident`` and its row there (``{xbf, version, name, generation}``), or
    None. A document is its worker's while its ``.xbf`` is the file that worker's build wrote (``version``): once
    another process rewrote it, the document is that file, as a page that follows the file on disk shows it, until
    its script's next run writes it again."""
    for seen in record.alive():
        if seen.state.get("state") == record.RETIRING:
            continue
        held = seen.state.get("documents")
        row = held.get(ident) if isinstance(held, dict) else None
        if isinstance(row, dict) and isinstance(row.get("xbf"), str) and written(row):
            return seen, row
    return None
