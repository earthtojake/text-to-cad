"""The home's picture of each document a page shows, drawn by the engine (``Pictures``), and its count of part
occurrences (``count``).

One maker per kind: whoever draws a kind makes its picture. The engine draws, and pictures, what it reads (a model, a
mesh, a drawing, a robot's description: ``DRAWN``); a KiCad board or schematic is drawn by the page's own reader, so
the page makes its picture and sends it (``PAGE_DRAWN``, ``POST /api/home`` ``picture``, which is refused of any other
kind). A page counts nothing. The viewer service has a picture drawn of a document's file as it is now when a page shows it
-- opens it (``POST /api/home`` ``opened``), or reads what it draws of the file's version now (``/api/derived``, a file
of the document) -- once a version: by the document's reader where one can be had (its ``snapshot``, the stills
``cad snapshot`` draws, through ``making.ask``), else by a process of its own that reads the file once (``reading
--once``); never in the viewer's own process. The picture is ``SIZE``, the home card's 3:2 at twice the size a card is
drawn at, the model framed whole from the default direction on nothing (the card's own backdrop is behind it), a
drawing on its paper. It is kept in the cache's note of the file (``library.Notes.picture``) only while the file is
still that version, and every page's home is told (``refresh_home``).

The pictures are drawn one at a time, in the order asked, on one thread, each ``SETTLE`` seconds after it was asked so
the page's own reads of the document come first. A version pictured already, or a file the stills do not draw (a
KiCad board or schematic, which its page pictures), asks for none; a failure is left alone (a picture is a
nicety, and the next version asks again). Nothing is drawn once the viewer stops (``making.halt``).

A kernel document's count is read from its structure as its reader makes it for a page (``count``), once a version.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

__all__ = ["DRAWN", "PAGE_DRAWN", "SETTLE", "SIZE", "Pictures", "asked", "count", "draw", "occurrences", "taken"]

#: The picture's size in pixels: the home card's 3:2 (``@cad/ui``'s library), twice what a wide screen draws.
SIZE = (480, 320)
#: The kinds of file the stills draw (``snapshot.DOCUMENTS`` and ``FILES``), as ``kinds.FILE_KINDS`` names them.
DRAWN = frozenset({"xbf", "step", "stl", "3mf", "glb", "urdf", "srdf", "dxf"})
#: The kinds the page's own reader draws, and so pictures (``POST /api/home`` ``picture``): a KiCad board and schematic.
PAGE_DRAWN = frozenset({"kicad_pcb", "kicad_sch"})
#: How long after a picture is asked for it is drawn: the page's own reads of the document first.
SETTLE = 2.0
#: The versions remembered as asked for, so each is pictured once.
RECORDS = 256


def asked(kind: str) -> dict[str, Any]:
    """What a reader is asked for the picture of a file of ``kind`` (its ``snapshot``): the one still, ``SIZE``, the
    model on nothing, a drawing on its paper. Whoever draws a document's picture asks this."""
    from cad._engine.snapshot import Still

    return {"op": "snapshot", "stills": [Still(size=SIZE, transparent=kind != "dxf").as_json()]}


def taken(answer: dict[str, Any], data: bytes) -> bytes | None:
    """The picture in a reader's answer to ``asked`` and the bytes after it: its PNG's bytes, or None where the
    answer holds none."""
    done = answer.get("done")
    if not isinstance(done, dict) or not done.get("lengths"):
        return None
    png = data[:int(done["lengths"][0])]
    return png if png.startswith(b"\x89PNG") else None


def draw(path: Path, kind: str) -> bytes | None:
    """The picture of the file at ``path`` (of ``kind``) as it is now, drawn by its reader or a process of its own
    (``making.ask``): its PNG's bytes, or None where it was not drawn."""
    from . import making

    return taken(*making.ask(path, asked(kind), lambda _frame: None))


class Pictures:
    """The pictures asked for and drawn (see the module): ``want`` asks for one, ``notes`` (``library.Notes``) keeps
    each and ``told`` is called once one is kept. ``drawing`` draws one (``draw``), ``settle`` the pause before."""

    def __init__(self, notes: Any, told: Callable[[], None],
                 drawing: Callable[[Path, str], bytes | None] = draw, settle: float = SETTLE) -> None:
        self._notes = notes
        self._told = told
        self._drawing = drawing
        self._settle = settle
        self._lock = threading.Lock()
        self._asked: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._queue: OrderedDict[tuple[str, str], tuple[str, str, float]] = OrderedDict()
        self._thread: threading.Thread | None = None

    def want(self, ident: str, path: str, kind: str | None, version: str | None) -> bool:
        """The picture of document ``ident``'s file at ``path`` (of ``kind``) at ``version`` asked for, unless it
        was already, the note holds one of that version or the stills do not draw the kind. Whether it was asked."""
        if kind not in DRAWN or not version:
            return False
        key = (os.path.normcase(os.path.abspath(path)), version)
        with self._lock:
            if key in self._asked:
                return False
            self._asked[key] = None
            while len(self._asked) > RECORDS:
                self._asked.popitem(last=False)
        if "pictured" in self._notes.read(ident, version):
            return False
        with self._lock:
            self._queue[key] = (path, kind, time.monotonic() + self._settle)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="cad-pictures", daemon=True)
                self._thread.start()
        return True

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._thread = None
                    return
                (_key, version), (path, kind, at) = self._queue.popitem(last=False)
            time.sleep(max(0.0, at - time.monotonic()))
            try:
                self._picture(Path(path), kind, version)
            except Exception:  # noqa: BLE001 - a picture is a nicety: the next version asks again
                pass

    def _picture(self, path: Path, kind: str, version: str) -> None:
        from cad._state.folder import file_version

        if file_version(path) != version:
            return
        png = self._drawing(path, kind)
        # Kept only of the bytes drawn: a file written again while it was drawn is pictured by its next version.
        if png is not None and file_version(path) == version:
            self._notes.picture(str(path), png, version)
            self._told()


def occurrences(structure: bytes | None) -> int | None:
    """How many part occurrences a kernel document's ``structure`` holds (its ``instances``), the bytes its reader
    made for a page; None where they say none."""
    try:
        instances = json.loads(structure or b"null").get("instances")
    except (ValueError, AttributeError):
        return None
    return len(instances) if isinstance(instances, list) else None


def count(notes: Any, ident: str, path: str, version: str, structure: bytes | None) -> bool:
    """The count of part occurrences of document ``ident`` (its file at ``path``) at ``version`` kept in its note
    (``library.Notes.count``) from ``structure``, the bytes of its structure at that version as its reader made it
    (``occurrences``), where the note holds none of that version. Whether one was kept."""
    if structure is None or "parts" in notes.read(ident, version):
        return False
    found = occurrences(structure)
    if found is None:
        return False
    notes.count(path, found, version)
    return True
