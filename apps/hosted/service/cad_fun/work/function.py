"""The CAD functions' entries: ``build`` and ``read``, the two Lambda functions that run tasks, each invoked by the
API (asynchronously, the account its tenant) with the task and what it is given to work with (``carry.Grant``), and
answering under the task's own prefix of the bucket, where the service reads it (``tasks.Tasks.settle``).

An invocation marks its task started (one delivered twice, or canceled before it began, stops there), runs it
(``build.run``, ``read.run``), writes what the run made and then its answer, ``result.json``: ``{"state", "result",
"error", "timings"}``, the state ``done``, ``failed`` or ``canceled``. Its ``timings``:

* ``queued``: from the API's write of the task to this function's taking it (the invocation's wait, and an
  instance's start where none was warm);
* ``cold`` and ``init``: whether this instance was started for it, and then how long the process took to be ready;
* ``prepare``, ``run`` and ``keep``: placing the files, the command, and writing what it made;
* ``work``: the whole of it here, from taking the task to answering.

**What keeps an account's code from the service's own.** An instance serves one account, the function's tenant: an
invocation whose tenant is not its task's account is refused. An account's code runs as the function's own user
(a function has one), so it can read whatever this process holds; therefore this process holds nothing that is not
the account's own task's: no credential of the service's is used here (the function's role writes its log, and no
more), and everything comes and goes by the task's own links (``carry``). What this process answers is, for the
same reason, read by the service as the account's own word: it is checked there, and commits nothing itself.

One invocation is no account's: the warm-up (``{"warm": true}``, under the tenant ``warm.TENANT``), which a deploy
asks of each function so that its image is read before an account's first task waits for it (``warm``).
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from . import build as building
from . import read as reading
from . import warm as warming
from .carry import CANCEL, RESULT, STARTED, Carry, Grant
from .runs import Scratch

__all__ = ["RESERVE", "ROOT", "build", "handle", "read"]

#: Where a function's runs work: the one folder of an instance that is written.
ROOT = Path("/tmp/cad")
#: What each function keeps of its time for what follows a run (writing what it made, answering), in seconds.
RESERVE = {"build": 45.0, "read": 30.0}


def _age() -> float | None:
    """How long this process has run, in seconds (``/proc``); None where that cannot be read."""
    try:
        status = Path("/proc/self/stat").read_text(encoding="utf-8")
        started = int(status[status.rfind(")") + 2:].split()[19]) / os.sysconf("SC_CLK_TCK")
        return round(float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0]) - started, 3)
    except (OSError, ValueError, IndexError):
        return None


def handle(which: str, event: dict[str, Any], context: Any, *, scratch: Scratch, carry: Any,
           cold: dict[str, Any] | None = None, tenants: bool = False, sweep: bool = False,
           python: str = sys.executable, clock: Any = time.time) -> dict[str, Any]:
    """One invocation of the function ``which`` (the module). ``tenants``: refuse an invocation whose tenant is not
    the task's account; ``sweep``: a run that is stopped leaves no process of this user's at all (``runs``)."""
    if event.get("warm") is True:
        if tenants and getattr(context, "tenant_id", None) != warming.TENANT:
            return {"ran": False, "why": "a warm-up is no account's"}
        seconds = max(1.0, context.get_remaining_time_in_millis() / 1000 - RESERVE[which])
        return {**warming.run(which, scratch, seconds=seconds, python=python, sweep=sweep), **(cold or {"cold": False})}
    account, ident, kind, request = event.get("account"), event.get("task"), event.get("kind"), event.get("request")
    if not (isinstance(account, str) and isinstance(ident, str) and isinstance(kind, str)
            and isinstance(request, dict)):
        return {"ran": False, "why": "an invocation names its account, its task and what the task asks"}
    if tenants and getattr(context, "tenant_id", None) != account:
        return {"ran": False, "why": "the invocation's tenant is not the task's account"}
    grant = Grant.of(event)
    if carry.exists(grant.marks[STARTED]):
        return {"ran": False, "why": "the task was taken already"}
    scratch.fresh()
    carry.put(grant.upload, STARTED, b"{}", scratch.root / "tmp")
    began = time.monotonic()
    created = event.get("created")
    timings: dict[str, Any] = {"queued": round(max(0.0, clock() - created), 3) if isinstance(created, (int, float))
                               else None, **(cold or {"cold": False})}

    given = event.get("seconds")  # what the task's account has left of its hour, where that is less than ours

    def seconds() -> float:
        left = context.get_remaining_time_in_millis() / 1000 - RESERVE[which]
        if isinstance(given, (int, float)) and not isinstance(given, bool):
            left = min(left, given - (time.monotonic() - began))
        return max(1.0, left)

    def stopping() -> bool:
        try:
            return carry.exists(grant.marks[CANCEL])
        except OSError:
            return False  # not answered this time: asked again at the next

    try:
        if (kind == "build") != (which == "build"):
            raise ValueError(f"a {kind} is not the {which} function's")
        if stopping():
            state, result, error = "canceled", None, {"reason": "canceled",
                                                      "message": f"the {kind} was canceled before it began"}
        elif which == "build":
            state, result, error = building.run(scratch, carry, grant, request, seconds=seconds, stopping=stopping,
                                                timings=timings, python=python, sweep=sweep)
        else:
            state, result, error = reading.run(scratch, carry, grant, kind, request, seconds=seconds,
                                               stopping=stopping, timings=timings, python=python, sweep=sweep)
    except Exception as failure:  # noqa: BLE001 -- whatever fails here ends the task, said by its type alone
        traceback.print_exc()
        scratch.kill(sweep=sweep)
        state, result = "failed", None
        error = {"reason": "internal_error",
                 "message": f"the {kind} could not be run ({type(failure).__name__}): send it again"}
    timings["work"] = round(time.monotonic() - began, 3)
    answer = json.dumps({"state": state, "result": result, "error": error, "timings": timings},
                        separators=(",", ":")).encode("utf-8")
    (scratch.root / "tmp").mkdir(parents=True, exist_ok=True)  # a run that was stopped emptied the scratch
    carry.put(grant.upload, RESULT, answer, scratch.root / "tmp")
    print(json.dumps({"task": ident, "kind": kind, "state": state, "reason": (error or {}).get("reason"),
                      "timings": timings}), flush=True)
    return {"ran": True, "state": state}


_HELD: dict[str, Any] | None = None
_COLD: dict[str, Any] | None = None


def _held() -> dict[str, Any]:
    """The instance's own: its scratch and its calls, made once."""
    global _HELD, _COLD
    if _HELD is None:
        if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
            # An entry stops a run by ending every process of its user's and emptying /tmp: a function's, only.
            raise RuntimeError("the CAD functions' entries run in a function alone")
        _HELD = {"scratch": Scratch(ROOT), "carry": Carry()}
        _COLD = {"cold": True, "init": _age()}
    return _HELD


def _entry(which: str, event: dict[str, Any], context: Any) -> dict[str, Any]:
    global _COLD
    held = _held()
    cold, _COLD = _COLD, None
    return handle(which, event, context, cold=cold, tenants=True, sweep=True, **held)


def build(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The ``build`` function's entry."""
    return _entry("build", event, context)


def read(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The ``read`` function's entry."""
    return _entry("read", event, context)


if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    _held()  # made as the instance starts, before its first task
