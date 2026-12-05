"""The facts a process of the library keeps for telemetry: plain files in the record (``<record>/facts/``), one
per fact, which the viewer sends by the person's settings and removes. Nothing here sends anything: a worker
holds no network, and its build's count waits on the disk.

A fact is ``{"kind", "at", "pid", "switches", ...}``: its kind (a ``build``), when, the process that kept it, the
telemetry switches of the environment it is counted for (``SWITCHES``: the caller's, which the sender reads as the
person's word) and its own fields. An environment that turns telemetry off (``DO_NOT_TRACK``, ``CAD_TELEMETRY=0``)
keeps none. At most ``KEPT`` wait at once: past them a fact is dropped, never the disk filled. A fact that cannot
be written is dropped too: it never fails what it counts.

The standard library alone.
"""

from __future__ import annotations

import itertools
import os
import time
from pathlib import Path
from typing import Any, Mapping

from cad._state import places

__all__ = ["FOLDER", "KEPT", "SWITCHES", "folder", "spool"]

FOLDER = "facts"
KEPT = 256
SWITCHES = ("DO_NOT_TRACK", "CAD_TELEMETRY")
_ON = {"1", "true", "yes", "on"}
_OFF = {"0", "false", "no", "off"}
_COUNT = itertools.count()


def folder() -> Path:
    """Where the facts wait: ``facts/`` in the record."""
    return places.engine_dir() / FOLDER


def refused(env: Mapping[str, str]) -> bool:
    """Whether ``env`` turns telemetry off: ``DO_NOT_TRACK`` on, or ``CAD_TELEMETRY`` off."""
    if str(env.get("DO_NOT_TRACK") or "").strip().lower() in _ON:
        return True
    return str(env.get("CAD_TELEMETRY") or "").strip().lower() in _OFF


def spool(kind: str, *, env: Mapping[str, str] | None = None, **fields: Any) -> Path | None:
    """One fact of ``kind`` kept for the person whose environment is ``env`` (this process's by default), with
    ``fields``: its file, or None where none was kept (telemetry off there, too many waiting, a folder refused)."""
    from cad._engine.record import write_json

    env = os.environ if env is None else env
    if refused(env):
        return None
    where = folder()
    try:
        where.mkdir(mode=0o700, exist_ok=True)
        with os.scandir(where) as found:
            if sum(1 for each in found if each.name.endswith(".json")) >= KEPT:
                return None
        path = where / f"{os.getpid()}-{next(_COUNT)}-{time.time_ns()}.json"
        write_json(path, {"kind": kind, "at": time.time(), "pid": os.getpid(),
                          "switches": {name: env[name] for name in SWITCHES if name in env}, **fields})
    except (OSError, TypeError, ValueError):
        return None
    return path
