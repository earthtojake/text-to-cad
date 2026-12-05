"""The state folder's one lock (``state``: ``places.state_dir``), which every change of a small file there holds, held
by the engine's lock between processes (``cad._engine.file_lock``: ``exclusive``, ``attempt``, which this module's
callers take from here too)."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from cad._engine.file_lock import attempt, exclusive

__all__ = ["STATE_LOCK", "attempt", "exclusive", "state"]

# The state folder's one lock: every read-change-write of a small file there -- the settings, the
# library of the files a person keeps, the install channels, the telemetry spool and the batches kept, the start of a telemetry sender --
# holds it (``state``), so none needs a lock file of its own. Named as cadgen 0.7 names the
# settings' lock, so a 0.7 still installed and this cadgen changing the settings exclude each other.
# Its time is when the last telemetry sender was started (``telemetry_send``): a command starts none
# within a window of it, as in 0.11.11 and earlier, which share the state folder. An arrival's sender
# starts at once whatever it says (a lock made a moment ago says nothing of a sender), then sets it.
STATE_LOCK = "settings.lock"

# The state folders' locks this thread holds now (``state``): a change that runs another under the same lock -- the
# library's read-change-write called from inside another -- joins the one it holds, as a second hold of the file
# from this process would wait for itself for good.
_HELD = threading.local()


@contextlib.contextmanager
def _joined(lock_path: Path, waiting: Callable[[], None] | None) -> Iterator[None]:
    held = _HELD.__dict__.setdefault("paths", set())
    key = str(lock_path)
    if key in held:
        yield
        return
    with exclusive(lock_path, waiting=waiting):
        held.add(key)
        try:
            yield
        finally:
            held.discard(key)


def state(folder: Path, *, waiting: Callable[[], None] | None = None) -> contextlib.AbstractContextManager[None]:
    """Hold the state folder's one lock (``STATE_LOCK`` in ``folder``), waiting for any other holder. Held by this
    thread already, it is joined, not waited for."""
    return _joined(folder / STATE_LOCK, waiting)
