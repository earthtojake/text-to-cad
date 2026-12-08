"""Bounded, in-memory function timings of actual build execution, including cache hits."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

LIMIT = 20

# cProfile records every thread's calls on one stack (Python 3.12+ profiles through sys.monitoring,
# which is the interpreter's, not a thread's): a call another thread makes while a build is profiled is
# booked against the build's frames, and a function then shows more self time than cumulative time --
# 0.0 cumulative beside 0.12 s self, once. A thread that is inside a Python call when a profile starts, or
# that starts during one, unbalances its stack the same way: every later call of a function it left open
# counts as a recursive one, with no cumulative time. So while a profile records, the worker's own other
# threads (its request reader, its memory ceiling's watch) wait at ``quiet`` before they run any Python, the
# progress throttle starts no thread (``recording``), and the threads that load the kernel and say so
# (``worker.kernel``) are joined before a build starts. The threads that hand a build's documents on behind its
# answer (``giving``: ``cad-give``, one per file, and ``cad-pieces``, which writes what a page reads of them) run
# long beside the builds that follow, so each runs its Python in units (``unit``): a row's hand-off, a part's mesh,
# a structure written. A profile starts once the units under way have ended and the threads that ended theirs to
# leave are gone, and none starts while it records. The longest a profiled build waits so is one unit: a part's mesh
# or a structure, or a hand-off, whose dial waits ``workers.GREETING_SECONDS`` (5 s) at most, a reader's start
# ``workers.START_SECONDS`` (10 s), and each wait on its reader until the reader has said or taken nothing for
# ``giving.ANSWER_SECONDS`` (30 s). Known inexactness: a request's own connection is held to this only where it asks
# (``worker.request``), not while it waits for a frame, reads it, or waits for its answer, nor while the door greets
# a new one (``door``), so a request or a connection that comes from another caller while a build is profiled can
# still put its calls on the profile's stack.
_RECORDING = threading.RLock()  # a profiled build inside a profiled build (one thread) records on
_DEPTH = threading.local()
_UNITS: set[Any] = set()  # each thread's own lock, held through each of its units
_LEAVING: list[threading.Thread] = []  # threads past their last unit, on their way out
_GUARD = threading.Lock()


def quiet() -> threading.RLock:
    """Around Python work a thread other than the build's does: held off while a profile records. The lock
    itself, so waiting for it runs no Python of its own, and a thread that waits on it again and again can take
    it once. Taken before any other lock the work takes, so it never waits holding one the build needs."""
    return _RECORDING


def unit() -> Any:
    """A thread's own lock, for Python work it does in units beside the builds (``giving``'s threads), each long
    enough that holding ``quiet`` through it would hold every build's request behind it. A unit is begun inside
    ``quiet`` (``with held: own.acquire()``) and ended with ``own.release()``, and between two the thread makes no
    Python call: it waits in a lock, or sleeps. So a profile waits for the unit under way alone, a build that is not
    profiled never waits for one, and no unit begins while a profile records. Asked once, as the thread starts,
    where nothing records (its starter waits for it); a thread ends its last unit with ``leave``."""
    own = threading.Lock()
    with _GUARD:
        _UNITS.add(own)
    return own


def leave(own: Any) -> None:
    """Said inside a thread's last unit, before ``own.release()``: what it runs from there on, on its way out, is
    over before a profile starts (``Profile`` joins it)."""
    with _GUARD:
        _UNITS.discard(own)
        _LEAVING.append(threading.current_thread())


def recording() -> bool:
    """Whether this thread's build is being profiled now."""
    return getattr(_DEPTH, "value", 0) > 0


class Profile:
    """A class context manager: enabling in a generator introduces an unmatched return.

    builtins=False also matters: pybind11 returns can otherwise pop Python frames
    cProfile never pushed (Python 3.12+). Native time belongs to its Python caller. It records
    with the worker's other threads held at ``quiet``; a caller's own threads in an in-process
    build are the caller's to keep still.

    ``enable`` is given builtins=False as well: Python 3.14's ``enable`` takes the flag with a
    default of on, so a bare ``enable()`` records every builtin call the constructor left out.
    """

    def __init__(self, *, project: Path) -> None:
        import cProfile  # imported by a profiled build alone: every job's progress asks ``recording``

        self.project = project.resolve()
        self.profiler = cProfile.Profile(builtins=False)
        self.started = 0.0
        self.seconds = 0.0

    def __enter__(self) -> Profile:
        _RECORDING.acquire()
        # No unit begins from here; each under way is waited for, then each thread that left.
        with _GUARD:
            units = list(_UNITS)
        for own in units:
            own.acquire()
            own.release()
        with _GUARD:
            leaving = _LEAVING[:]
            del _LEAVING[:]
        for thread in leaving:
            thread.join()
        _DEPTH.value = getattr(_DEPTH, "value", 0) + 1
        self.started = time.perf_counter()
        self.profiler.enable(builtins=False)
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.profiler.disable()
        self.seconds = time.perf_counter() - self.started
        _DEPTH.value -= 1
        _RECORDING.release()

    def report(self) -> dict[str, Any]:
        import pstats

        rows = []
        project_rows = []
        for (filename, line, function), (primitive, calls, own, cumulative, _callers) in pstats.Stats(self.profiler).stats.items():
            if filename == __file__:
                continue
            row = {"file": filename, "line": line, "function": function, "calls": calls,
                   "primitive_calls": primitive, "self_seconds": own, "cumulative_seconds": cumulative}
            rows.append(row)
            path = Path(filename)
            if path.is_relative_to(self.project) and not {"site-packages", "dist-packages"}.intersection(path.parts):
                project_rows.append(row)
        # Tie-break by location so equal timings have a deterministic presentation.
        def ranked(items: list, key: str) -> list:
            return sorted(items, key=lambda row: (-row[key], row["file"], row["line"], row["function"]))[:LIMIT]

        return {"scope": "build_request", "mode": "actual_execution", "process": os.getpid(),
                "builtins": False, "seconds": self.seconds,
                "self_seconds": sum(row["self_seconds"] for row in rows), "function_count": len(rows),
                "limit": LIMIT, "project_cumulative": ranked(project_rows, "cumulative_seconds"),
                "top_self": ranked(rows, "self_seconds")}


def describe(profile: dict[str, Any]) -> str:
    """Human mirror of the report's two bounded tables, with scope and cache semantics."""
    lines = [f"  profile: actual build request, {profile['seconds']:.3f}s; cache hits preserved",
             "    cProfile adds overhead; native time is included in the calling Python function."]
    lines.append("    Replayed bodies and memo hits contain no timings for the work they skipped.")
    for title, field, seconds in (("project functions by cumulative time", "project_cumulative", "cumulative_seconds"),
                                  ("all functions by self time", "top_self", "self_seconds")):
        lines.append(f"    {title} (up to {profile['limit']}):")
        for row in profile[field]:
            lines.append(f"      {row[seconds]:9.4f}s  {row['calls']:8} calls  "
                         f"{row['file']}:{row['line']} {row['function']}")
        if not profile[field]:
            lines.append("      (none executed)")
    return "\n".join(lines)
