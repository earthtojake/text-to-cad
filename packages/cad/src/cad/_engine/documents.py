"""Which process holds a model's document, and what is read of it there: the route a read of a model's ``.xbf``
takes before its file's reader (``cad._engine.readers``).

**Who holds it** (``holding``). A script's worker writes, in its ``state.json``, each model document its runs built
(``documents``: the document's id, its ``.xbf`` and the state its build left that file in). A document id a live
worker lists is that worker's while its ``.xbf`` is in that state (``written``): once another process rewrote the
file (git, a sync folder, a copy), the document is that file, until its script's next run writes it again. Read from
the record alone (``cad._engine.record``), by every process alike: a command, the viewer (``cad._viewer.live``).

**A read of it** (``read``): a still, an inspection, an element's facts or an export at the default mesh of the
``.xbf`` at a path is asked of the script's worker that holds its document (``worker_of``: a live one of this
release, the file there), as its ``read`` request (``worker.Serving``), which waits its turn in that worker's one
line -- behind a build under way, whose document it then reads -- and is answered from the document the worker's
build made, no file read. None where no worker holds it, the one that did is going or gone, or the file is another
process's by the time it is asked: the read is its file's reader's then (``readers.ask``).

**Inside a worker** a read never goes to a door. A script's worker answers a read of a document it holds in its own
process (``HERE``: a model's body that inspects or draws another model of its script), since its line is busy with
the very build that asks; and a process a worker or a reader started (``CAD_IN_WORKER``, ``CAD_ENGINE_READER``)
asks no worker, which may be waiting on it.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from cad._engine import record

__all__ = ["HERE", "NOT_HELD", "READS", "holding", "read", "worker_of", "written"]

# What is read of a document by the worker that holds it: ``holding.READS`` but for the document's kernel work,
# which its file's reader runs in its kernel process.
READS = ("snapshot", "inspect", "export")
# A worker's answer to a read of a document it does not hold as its file is now (``code``): the file's reader's.
NOT_HELD = "not_held"

#: In a script's worker, what answers a read of a document that worker holds, in this process
#: (``worker.Serving.read``: ``(ident, message, payload, send)``), set as it starts to serve. None in any other
#: process.
HERE: Callable[..., tuple[dict[str, Any], bytes]] | None = None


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
        row = (seen.state.get("documents") or {}).get(ident)
        if isinstance(row, dict) and isinstance(row.get("xbf"), str) and written(row):
            return seen, row
    return None


def worker_of(path: str | os.PathLike) -> record.Seen | None:
    """The script's worker that answers what is read of the ``.xbf`` at ``path``: the live one that holds its
    document (``holding``, by the file's id), of this release, the file there. None for any other file, and where
    none holds it."""
    from cad._engine.ids import file_id
    from cad._engine.previous import version

    path = Path(path)
    if path.suffix.lower() != ".xbf" or not path.is_file():
        return None
    found = holding(file_id(path))
    if found is None or (found[0].entry.record() or {}).get("release") != version():
        return None
    return found[0]


def read(path: str | os.PathLike, message: dict[str, Any],
         on_progress: Callable[[dict[str, Any]], None] = lambda _frame: None) -> tuple[dict[str, Any], bytes] | None:
    """``message`` (one of ``READS``, by its ``op``, as ``holding.Holding.answer`` reads it) asked of the script's
    worker that holds the document of the ``.xbf`` at ``path`` (the module docstring), each progress frame before its
    answer given to ``on_progress``: its answer and the bytes after it. None where no worker answers it: the read is
    its file's reader's."""
    from cad._compat import env as variables
    from cad._engine import workers
    from cad._engine.ids import file_id
    from cad._engine.worker import RETIRING

    if message.get("op") not in READS or Path(path).suffix.lower() != ".xbf":
        return None
    ident = file_id(path)
    if HERE is not None:
        answer, data = HERE(ident, message, b"", lambda frame, _payload=b"": on_progress(frame.get("progress") or {}))
        return None if answer.get("code") == NOT_HELD else (answer, data)
    if os.environ.get("CAD_ENGINE_READER") == "1" or variables.get("CAD_IN_WORKER") == "1":
        return None  # a process a worker or a reader started: that one may be waiting on it
    found = worker_of(path)
    worker = workers._dial(found.entry) if found is not None else None
    if worker is None:
        return None
    with worker:
        try:
            answer, data = worker.request({"op": "read", "document": ident, "read": message},
                                          lambda frame: on_progress(frame.get("progress") or {}))
        except workers.WorkerLost:
            return None
    # Not its document as the file is now (another process's rewrite since the record was read), or going: the file's.
    return None if answer.get("code") in (NOT_HELD, RETIRING) else (answer, data)
