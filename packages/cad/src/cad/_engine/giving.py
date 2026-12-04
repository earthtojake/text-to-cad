"""A script's worker hands each document its build wrote on to that file's reader, once the run is answered: the
description libcad saved the ``.xbf`` of and the parts the reader lacks, so the reader holds the file's new version
with no file read (``reading``'s door: ``lacking``, ``parts``, ``take``).

**What is handed** (``rows``): of a build answered ``done``, each document the run was asked for (the reports' roots,
never their child models) whose ``.xbf`` that build wrote (its report's file ``written``), saved by this process of a
description (``build.handed``: a model taken whole from its file holds none), whose file is still the size the build
wrote, and where the run's environment does not say ``CAD_READER=0``: its path, the state the build left the file in
(``ids.stamp``), the description, the keys of the parts it names, its build closure, and the bytes of the parts this
build gave libcad first (``document.fresh``).

**How** (``Giver``): on a thread of the worker's own (``cad-give``), never the line's, so a build asked meanwhile
runs at once and its run is answered first; per file only the newest version waits, and one the next build rewrote
before its turn is the reader's to refuse (``stale``). The thread dials the file's reader, or, where none is alive,
starts one where there is room (``readers.begin``: under the readers' cap, asking none to retire, and under the
memory rule's; with no room nothing is handed, and the file is read by the reader the next read starts), asks what
it ``lacking`` of the version (a reader just started holds nothing, and reads the file, which is it), and sends
the description with the parts it lacks, each in libcad's canonical form (``cad._libcad.canonical``: the reader keeps
it with no second read), in ``take``, or first in ``parts`` frames of ``PARTS_BYTES`` or ``PARTS_COUNT`` parts at most
where they do not fit. A reader that holds the version, or lacks a part this build did not make (one dropped since,
on both sides), is handed nothing more: it reads its file. Nothing waits on the hand-off; a worker that goes
(``stop``) drops what was to come.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

__all__ = ["Giver", "Row", "hand", "rows"]

# The most bytes, and parts, one frame carries; past them the parts go first, in ``parts`` frames.
PARTS_BYTES = 8 << 20
PARTS_COUNT = 256


@dataclass
class Row:
    """A version of one ``.xbf`` to hand to its reader (the module docstring)."""

    path: str
    version: str
    description: bytes
    keys: list[str]
    closure: str | None
    fresh: dict[str, bytes] = field(default_factory=dict)


def rows(reports: list[dict[str, Any]], fresh: dict[str, bytes]) -> list[Row]:
    """What of a build's ``reports`` is handed on (the module docstring); ``fresh`` the parts it gave libcad first, by
    key (``document.fresh``)."""
    from cad._engine import build
    from cad._engine.ids import stamp

    if os.environ.get("CAD_READER", "").strip() == "0":
        return []
    found = []
    for report in reports:
        xbf = (report.get("source") or {}).get("xbf")
        if not report.get("ok") or not xbf or not ((report.get("files") or {}).get(xbf) or {}).get("written"):
            continue
        made = build.handed(xbf)
        if made is None:
            continue
        description, keys, closure, size = made
        try:
            state = os.stat(xbf)
        except OSError:
            continue
        if state.st_size != size:
            continue  # rewritten since by another process: the file is the document, its reader's to read
        found.append(Row(str(Path(xbf).resolve()), stamp(state), description, keys, closure,
                         {key: fresh[key] for key in keys if key in fresh}))
    return found


def hand(row: Row) -> str:
    """``row`` handed to its file's reader, started where none is alive and there is room (the module docstring): what
    came of it -- ``taken``, ``holds``, ``read`` (a reader started, which read the file), ``no room``, ``lacks
    parts``, or the reader's refusal's code."""
    import cad._libcad

    from cad._engine import readers, record, workers

    reader = workers._dial(record.entry(readers.key(row.path), record.READERS))
    started = reader is None
    if started:
        reader = readers.begin(row.path)
    if reader is None:
        return "no room"
    with reader:
        answer, _ = reader.request({"op": "lacking", "version": row.version, "rule": "canonical", "keys": row.keys})
        if "done" not in answer:
            return str(answer.get("code") or "failed")
        if answer["done"].get("holds"):
            return "read" if started else "holds"
        lacking = [str(key) for key in answer["done"].get("lacking") or []]
        if any(key not in row.fresh for key in lacking):
            return "lacks parts"
        parts = [(key, cad._libcad.canonical(row.fresh[key])) for key in lacking]
        row.fresh = {}
        sent = 0
        while sent < len(parts):
            batch, size = [], 0
            for key, data in parts[sent:]:
                if batch and (size + len(data) > PARTS_BYTES or len(batch) >= PARTS_COUNT):
                    break
                batch.append((key, data))
                size += len(data)
            if sent + len(batch) == len(parts) and size + len(row.description) <= PARTS_BYTES:
                break  # the rest go with the description
            answer, _ = reader.request({"op": "parts", "version": row.version,
                                        "parts": [[key, len(data)] for key, data in batch]},
                                       payload=b"".join(data for _key, data in batch))
            if "done" not in answer:
                return str(answer.get("code") or "failed")
            sent += len(batch)
        rest = parts[sent:]
        answer, _ = reader.request({"op": "take", "version": row.version, "closure": row.closure,
                                    "description": len(row.description),
                                    "parts": [[key, len(data)] for key, data in rest]},
                                   payload=row.description + b"".join(data for _key, data in rest))
        if "done" not in answer:
            return str(answer.get("code") or "failed")
        return "taken" if answer["done"].get("taken") else "holds"


class Giver:
    """The thread that hands a worker's documents on (the module docstring): ``give`` queues a build's rows, the
    newest per file; ``stop`` drops what waits and ends it. ``told(row, outcome)`` hears what came of each."""

    def __init__(self, told: Callable[[Row, str], None] = lambda _row, _outcome: None) -> None:
        self.told = told
        self.waiting: "OrderedDict[str, Row]" = OrderedDict()
        self.changed = threading.Condition()
        self.stopped = False
        self.thread: threading.Thread | None = None

    def give(self, found: list[Row]) -> None:
        if not found:
            return
        with self.changed:
            if self.stopped:
                return
            for row in found:
                self.waiting.pop(row.path, None)
                self.waiting[row.path] = row
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="cad-give", daemon=True)
                self.thread.start()
            self.changed.notify_all()

    def stop(self) -> None:
        with self.changed:
            self.stopped = True
            self.waiting.clear()
            self.changed.notify_all()

    def _run(self) -> None:
        while True:
            with self.changed:
                while not self.waiting and not self.stopped:
                    self.changed.wait()
                if self.stopped:
                    return
                _path, row = self.waiting.popitem(last=False)
            try:
                outcome = hand(row)
            except Exception as error:  # noqa: BLE001 - a hand-off that fails leaves the file to be read
                outcome = f"failed: {type(error).__name__}: {error}"
            self.told(row, outcome)
